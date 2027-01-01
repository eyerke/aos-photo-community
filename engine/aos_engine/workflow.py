"""A read-only overview for one shoot. Never open RAWs or scan a removable drive here."""
import hashlib
import json
import math


def workflow_detail(engine, shoot_id):
    shoot = engine.db.query_one("SELECT preset_id,preset_version FROM shoots WHERE id=?", (shoot_id,))
    if not shoot:
        return None
    # Read only recipes, capture flags and sequence identifiers. The proof sheet
    # still performs its separate on-disk checks at the photographer's request.
    rows = engine.db.query(
        """SELECT f.id,f.filename,f.pick,f.group_id,f.scene_id,f.misfire,f.eyes,f.exposure_badge,
                  f.preview_only,p.prediction_id,p.preset,p.sliders_json,p.crop_json,p.local_json,
                  (SELECT b.id FROM blink_patches b WHERE b.shoot_id=f.shoot_id AND
                   b.hero_frame_id=f.id AND b.undone_at IS NULL LIMIT 1) AS repair
           FROM frames f JOIN predictions p ON p.frame_id=f.id AND p.shoot_id=f.shoot_id
           WHERE f.shoot_id=? ORDER BY f.sort_index,f.filename,f.id""", (shoot_id,))
    frames = []
    presets = set()
    for row in rows:
        if row["preview_only"] or row["pick"] == -1:
            continue
        presets.add(row["preset"])
        warnings = []
        if row["repair"]:
            warnings.append("Check the eye repair.")
        elif row["eyes"] in ("closed", "partial"):
            warnings.append("Possible blink. Check the eyes in the original.")
        if row["misfire"]:
            warnings.append("Possible accidental capture.")
        if row["exposure_badge"] in ("underexposed", "overexposed"):
            warnings.append(f'The original was flagged as {row["exposure_badge"]}.')
        try:
            sliders = {s["name"]: s["value"] for s in json.loads(row["sliders_json"] or "[]")
                       if isinstance(s.get("value"), (float, int)) and math.isfinite(s["value"])}
        except (TypeError, ValueError, KeyError, AttributeError):
            sliders = {}
            warnings.append("Check this edit in the editor.")
        # A changed recipe or eye repair must not inherit a previous check.
        key = hashlib.sha256(json.dumps([row[k] for k in ("id", "prediction_id", "sliders_json",
                             "crop_json", "local_json", "repair")]).encode()).hexdigest()[:24]
        frames.append(dict(id=row["id"], filename=row["filename"], picked=row["pick"] == 1,
                           key=key, reasons=warnings, exposure=sliders.get("Exposure2012"),
                           temperature=sliders.get("Temperature"), tint=sliders.get("Tint"),
                           group=row["group_id"] or row["scene_id"] or "ungrouped"))
    preset_id, version = shoot["preset_id"], shoot["preset_version"]
    if len(presets) == 1:
        label = next(iter(presets))
        if label and "@" in label:
            preset_id, version = label.rsplit("@", 1)
    preset = engine.presets.get(preset_id or "ey", version) or {}
    profile = "Multiple profiles" if len(presets) > 1 else preset.get("display_name") or preset.get("name")
    return {"frames": frames, "profile": profile}
