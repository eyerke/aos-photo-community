"""One durable, reversible settings transfer per shoot. Derived files refresh after commit."""
from __future__ import annotations

import json
import uuid

from fastapi import HTTPException


def _read(conn, shoot_id, fid):
    row = conn.execute(
        """SELECT f.filename, p.prediction_id, p.intensity, p.sliders_json, p.crop_json,
                  p.local_json, c.curves_json
           FROM frames f JOIN predictions p ON p.frame_id=f.id AND p.shoot_id=f.shoot_id
           LEFT JOIN edit_curves c ON c.frame_id=f.id WHERE f.shoot_id=? AND f.id=?""",
        (shoot_id, fid),
    ).fetchone()
    return dict(row) if row else None


def _write(conn, fid, state):
    conn.execute("UPDATE predictions SET sliders_json=?, crop_json=?, local_json=? WHERE frame_id=?",
                 (state["sliders_json"], state["crop_json"], state["local_json"], fid))
    if state["curves_json"] is None:
        conn.execute("DELETE FROM edit_curves WHERE frame_id=?", (fid,))
    else:
        conn.execute("INSERT OR REPLACE INTO edit_curves VALUES (?,?)", (fid, state["curves_json"]))


def _record(conn, shoot_id, source, action, changes):
    token = uuid.uuid4().hex
    conn.execute("INSERT OR REPLACE INTO transfer_history VALUES (?,?,?,?,?)",
                 (shoot_id, token, source, action, json.dumps(changes)))
    return {"token": token, "source": source, "action": action, "count": len(changes)}


def _refresh(engine, shoot_id, ids):
    warnings = []
    for fid in ids:
        try:
            if not engine._rerender(fid):
                warnings.append(fid)
        except Exception as exc:
            engine.log(f"Transfer preview failed for {fid}: {exc}")
            warnings.append(fid)
    files = []
    if ids:
        try:
            staged = engine.write_xmp(shoot_id, beside=False, frame_ids=set(ids), preserve_recipe=True)
            files = staged.get("files", [])
            warnings.extend(item["frame_id"] for item in staged.get("failures", []))
        except Exception as exc:
            engine.log(f"Transfer staging failed: {exc}")
            warnings.extend(ids)
    return {"applied": ids, "xmp_files": files, "refresh_failed": sorted(set(warnings))}


def apply_transfer(engine, shoot_id, source_id, targets, groups, slider_names, curves):
    changes = {}
    with engine.db.transaction() as conn:
        source = _read(conn, shoot_id, source_id)
        if not source:
            raise HTTPException(409, detail="Choose an edited source from this shoot.")
        values = {s["name"]: s["value"] for s in json.loads(source["sliders_json"])
                  if s["name"] in slider_names}
        if slider_names and not values:
            raise HTTPException(409, detail="Choose at least one slider to sync.")
        crop = json.loads(source["crop_json"] or "null")
        for fid in targets:
            old = _read(conn, shoot_id, fid)
            if not old:
                raise HTTPException(409, detail="Run AI edit on all selected photos before syncing.")
            new = old.copy()
            sliders = json.loads(old["sliders_json"])
            for row in sliders:
                name = row["name"]
                if name not in values or row.get("locked"):
                    continue
                value = float(values[name])
                value = round(value, 2) if name == "Exposure2012" else round(value)
                row.update(value=value, override=value, source="sync",
                           clamped=value < row["band_lo"] or value > row["band_hi"])
            if sliders != json.loads(old["sliders_json"]):
                new["sliders_json"] = json.dumps(sliders)
            if groups.get("tone_curve"):
                new["curves_json"] = source["curves_json"] or json.dumps(curves)
            if isinstance(crop, dict) and (groups.get("crop_straighten") or groups.get("heal")):
                current = json.loads(old["crop_json"] or "null") or {}
                recipe = dict(crop if groups.get("crop_straighten") else current)
                recipe["spots"] = (crop if groups.get("heal") else current).get("spots") or []
                new["crop_json"] = json.dumps(recipe)
            if groups.get("local_masks") and isinstance(json.loads(source["local_json"] or "null"), dict):
                # A reviewed brush belongs to the pictured face. Never paste
                # its coordinates onto a different frame, or erase theirs.
                from aos_engine.studio_face_fill import KEY
                from aos_engine.studio_color_proof import KEY as COLOR
                incoming = json.loads(source["local_json"])
                previous = json.loads(old["local_json"] or "null") or {}
                if KEY in incoming or KEY in previous or COLOR in incoming or COLOR in previous:
                    # Delivery white balance was proven for one RAW only.
                    if incoming.keys() == {COLOR}:
                        # No source masks to paste. Keep the target's masks.
                        incoming = previous.copy()
                    incoming.pop(COLOR, None)
                    if COLOR in previous:
                        incoming[COLOR] = previous[COLOR]
                    incoming.pop(KEY, None)
                    if KEY in previous:
                        incoming[KEY] = previous[KEY]
                        incoming["enabled"] = previous.get("enabled", True)
                    if incoming != previous:
                        new["local_json"] = json.dumps(incoming)
                else:
                    new["local_json"] = source["local_json"]
            if old != new:
                _write(conn, fid, new)
                changes[fid] = {"undo": old, "redo": new}
        history = _record(conn, shoot_id, source["filename"], "undo", changes) if changes else None
    return {**_refresh(engine, shoot_id, list(changes)), "history": history,
            "source_filename": source["filename"]}


def history(engine, shoot_id, token=None, reviewed=None):
    """A token requests execution. Recheck every destination under the same write lock."""
    with engine.db.transaction() as conn:
        row = conn.execute("SELECT * FROM transfer_history WHERE shoot_id=?", (shoot_id,)).fetchone()
        if token is not None and (not row or row["token"] != token):
            raise HTTPException(409, detail="Batch history changed. Reopen the review to continue.")
        if not row:
            return {"history": None}
        action = row["action"]
        opposite = "redo" if action == "undo" else "undo"
        changes = json.loads(row["changes_json"])
        eligible, skipped = {}, []
        for fid, pair in changes.items():
            if _read(conn, shoot_id, fid) == pair[opposite]:
                eligible[fid] = pair
            else:
                skipped.append(fid)
        if token is None:
            return {"history": {"token": row["token"], "source": row["source"], "action": action,
                                "count": len(changes), "eligible": list(eligible), "skipped": skipped}}
        if reviewed != list(eligible):
            raise HTTPException(409, detail="Photos changed. Reopen the review before continuing.")
        if not eligible:
            raise HTTPException(409, detail="All photos have newer edits or are unavailable. Nothing changed.")
        for fid, pair in eligible.items():
            _write(conn, fid, pair[action])
        result = _record(conn, shoot_id, row["source"], opposite, eligible)
    return {**_refresh(engine, shoot_id, list(eligible)), "history": result, "skipped": skipped}
