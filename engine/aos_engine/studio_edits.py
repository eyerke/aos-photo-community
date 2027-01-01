"""Scoped, reversible changes to catalog recipes only. No feedback or XMP writes."""

import base64
import json
import math
import secrets
import threading
import time
from hashlib import sha256

from PIL import Image

from aos_photo import color_grading as grade

from . import look_library as looks
from . import studio_lineage, studio_match, studio_profiles
from . import studio_story as story
from .presets import RANGES

LIMITS = {
    "Exposure2012": 0.75,
    "Temperature": 800,
    "Tint": 12,
    "Contrast2012": 25,
    "Highlights2012": 35,
    "Shadows2012": 35,
    "Vibrance": 20,
    "Texture": 20,
    "Clarity2012": 20,
    "Saturation": 15,
}


def fingerprint(pred):
    return sha256(
        json.dumps(
            {k: v for k, v in pred.items() if k not in ("after_path", "before_path")},
            sort_keys=True,
        ).encode()
    ).hexdigest()


def slider_moves(targets, deltas):
    """Apply validated moves to a private copy of a recipe, with catalog rounding."""
    before_values, after_values = {}, {}
    for name, delta in deltas.items():
        target = targets[name]
        before = float(target["value"])
        lo, hi = RANGES[name]
        after = round(
            min(hi, max(lo, before + delta)), 2 if name == "Exposure2012" else 0
        )
        before_values[name] = before
        after_values[name] = after
        if abs(before - after) >= 0.001:
            target.pop("individual_value", None)
            target.update(
                value=after,
                override=after,
                source="manual-after",
                clamped=not target["band_lo"] <= after <= target["band_hi"],
            )
    return before_values, after_values


def comparison_stamp(proof):
    """Compare Studio JPEGs across engine restarts without touching the image."""
    # LittleCMS creates our sRGB profile once per process. Only its ICC header
    # creation time (six 16-bit fields) may differ. Require our exact single
    # APP2 segment, including every other profile byte, before omitting that time.
    if proof.startswith(b"\xff\xd8"):
        from .pipeline import srgb_icc

        profile = srgb_icc()
        marker = b"ICC_PROFILE\x00\x01\x01"
        segment = (
            b"\xff\xe2" + (len(profile) + len(marker) + 2).to_bytes(2, "big") + marker
        )
        pos = proof.find(segment, 2, 128)
        if pos >= 0:
            start = pos + len(segment)
            icc = proof[start : start + len(profile)]
            if icc[:24] == profile[:24] and icc[36:] == profile[36:]:
                digest = sha256(memoryview(proof)[: start + 24])
                digest.update(memoryview(proof)[start + 36 :])
                return digest.hexdigest()
    return sha256(proof).hexdigest()


class Changes:
    def __init__(self, engine, library):
        self.e = engine
        self.library = library
        self.pending = {}
        self._proof_ready = threading.Condition()
        self._proof_turns = []
        self.light_options = {}
        self.brush_options = {}
        self.balance_options = {}
        self.color_choice = None
        self.xmp_comparison = None
        self.xmp_offer = None
        self.xmp_generation = 0
        self.balance_revision = 0
        studio_lineage.setup(engine.db)
        engine.db.execute("""CREATE TABLE IF NOT EXISTS studio_changes(
            shoot TEXT PRIMARY KEY, token TEXT NOT NULL, plan TEXT NOT NULL)""")

        engine.db.execute("""CREATE TABLE IF NOT EXISTS studio_prior(
            seq INTEGER PRIMARY KEY, shoot TEXT NOT NULL, token TEXT NOT NULL, plan TEXT NOT NULL)""")

        engine.db.execute("""CREATE TABLE IF NOT EXISTS studio_color_recovery(
            shoot TEXT PRIMARY KEY, frame TEXT NOT NULL, original TEXT NOT NULL, replacement TEXT NOT NULL)""")
        for row in engine.db.query("SELECT shoot FROM studio_color_recovery"):
            try:
                self._recover(row["shoot"])
            except (ValueError, OSError):
                pass  # Keep evidence, never block launch or overwrite damaged files.

    def _recover(self, sid):
        # Cleared atomically with the undo record. After interruption only
        # restore our exact write, and never clobber later Color panel work.
        with self.e._preview_lock, self.e.db.transaction() as db:
            row = db.execute(
                "SELECT * FROM studio_color_recovery WHERE shoot=?", (sid,)
            ).fetchone()
            if row:
                fid = row["frame"]
                original, replacement = (
                    json.loads(row["original"]),
                    json.loads(row["replacement"]),
                )
                # Legacy single color changes have a nonempty frame id. A
                # profile stages a dictionary of all writes in one journal.
                if fid:
                    original, replacement = {fid: original}, {fid: replacement}
                for key, prior in original.items():
                    if self._read_grade(sid, key) == replacement[key]:
                        grade.save_sidecar(self.e.root, sid, key, prior)
                        db.execute(
                            "UPDATE predictions SET after_path=NULL WHERE frame_id=? AND shoot_id=?",
                            (key, sid),
                        )
                db.execute("DELETE FROM studio_color_recovery WHERE shoot=?", (sid,))

    def targets(self, sid, fid, scope, group=None):
        frame = self.e.get_frame(fid)
        if not frame or frame["shoot_id"] != sid:
            raise ValueError("Choose a photo in this shoot.")
        rows = self.e.db.query(
            """SELECT id,scene_id,pick,rating,misfire FROM frames
           WHERE shoot_id=? ORDER BY sort_index,id""",
            (sid,),
        )
        chosen = (
            set(story.read(self.e, sid).get("selected", []))
            if scope == "story"
            else set()
        )

        members = set()
        if scope == "group":
            if (
                not isinstance(group, list)
                or not 1 <= len(group) <= 1000
                or any(not isinstance(k, str) for k in group)
                or len(set(group)) != len(group)
            ):
                raise ValueError("Check your photo selection.")
            members = set(group)

        def eligible(r):
            if r["pick"] == -1 or r["misfire"]:
                return False
            return (
                scope == "group"
                and r["id"] in members
                or scope == "frame"
                and r["id"] == fid
                or scope == "story"
                and r["id"] in chosen
                or scope == "scene"
                and frame.get("scene_id")
                and r["scene_id"] == frame["scene_id"]
                or scope == "shortlist"
                and r["pick"] == 1
                or scope == "stars"
                and r["rating"] == 5
                or scope == "shoot"
            )

        result = [r["id"] for r in rows if eligible(r)]
        if members and members != set(result):
            raise ValueError("These photos changed. Check your selection again.")
        if fid not in result or len(result) > 1000:
            raise ValueError(
                "Choose a non-rejected example in this group of up to 1,000 photos."
            )
        return [fid] + [r for r in result if r != fid]

    def _proof(self, *args, **kwargs):
        # Let a chat request run between two agent renders (and vice versa).
        # Only explicit Studio proofs participate. Slider previews still drop
        # immediately on contention, and no catalog or engine lock is held here.
        ticket = object()
        with self._proof_ready:
            if len(self._proof_turns) >= 2:
                return None
            self._proof_turns.append(ticket)
        try:
            with self._proof_ready:
                if not self._proof_ready.wait_for(
                    lambda: self._proof_turns[0] is ticket, timeout=1.5
                ):
                    return None
            proof = self.e.adjustment_proof(*args, **kwargs)
            if proof is not None:
                return proof
            return self.e.adjustment_proof(*args, studio_sample=True, **kwargs)
        finally:
            with self._proof_ready:
                self._proof_turns.remove(ticket)
                self._proof_ready.notify_all()

    def revise(self, sid, body):
        """Re-render a variation from the saved edit, never from a prior JPEG."""
        fields = {"action", "frame", "token"}
        if (
            set(body) not in (fields | {"take"}, fields | {"changes"})
            or not isinstance(body["token"], str)
            or not isinstance(body["frame"], str)
        ):
            raise ValueError("Choose a preview or a change to this edit.")
        with story.LOCK:
            previous = self.pending.get(body["token"])
            if (
                not previous
                or previous.get("draft")
                or previous.get("tone")
                or not previous.get("takes")
                or previous["sid"] != sid
                or previous["expiry"] <= time.monotonic()
                or previous["shown"][0] != body["frame"]
            ):
                raise ValueError("Reopen the preview for this photo.")
            takes = previous["takes"]
            if "take" in body:
                index = body["take"]
                if type(index) is not int or not 1 <= index <= len(takes):
                    raise ValueError("Choose one of the numbered previews.")
                recipe = takes[index - 1]
            else:
                recipe = body["changes"]
                if len(takes) >= 8 and recipe not in takes:
                    raise ValueError(
                        "Choose from these eight previews or start a new comparison."
                    )
            request = {
                "frame": body["frame"],
                "changes": recipe,
                "scope": previous["scope"],
                "group": previous["targets"],
                "sourceScope": previous["source"],
                "storyVersion": previous["story_version"],
                "preserve": previous.get("preserve", []),
            }
            parent = (previous, previous["shown"])
        return self.preview(sid, request, parent=parent)

    def _validate_revision(self, sid, parent, ids, plan):
        # Called under the pending-preview lock, after rendering. A sample change,
        # another request or a catalog edit can all race the renderer.
        prior, shown = parent
        changed = "The photos or edits changed. Check the selection again."
        if (
            next(iter(self.pending.values()), None) is not prior
            or prior["shown"] is not shown
            or prior["expiry"] <= time.monotonic()
            or prior["targets"] != ids
            or self.targets(sid, ids[0], prior["scope"], ids) != ids
            or [(p["frame"], p["before"]) for p in prior["plan"]]
            != [(p["frame"], p["before"]) for p in plan]
        ):
            raise ValueError(changed)
        story.verify_group(self.e, sid, ids, prior["source"], prior["story_version"])
        # Recheck all members in bounded reads, including the ones not on screen.
        for start in range(0, len(plan), 250):
            part = plan[start : start + 250]
            keys = tuple(item["frame"] for item in part)
            rows = self.e.db.query(
                "SELECT p.* FROM predictions p JOIN frames f ON p.frame_id=f.id "
                "WHERE p.shoot_id=? AND f.shoot_id=? AND COALESCE(f.inbound_json,'') = '' "
                "AND p.frame_id IN (" + ",".join("?" for _ in keys) + ")",
                (sid, sid, *keys),
            )
            if {r["frame_id"]: fingerprint(r) for r in rows} != {
                p["frame"]: p["before"] for p in part
            }:
                raise ValueError(changed)

    def preview(
        self,
        sid,
        body,
        *,
        dry=False,
        expected=None,
        collect=None,
        parent=None,
        reopening=None,
        resuming=None,
        tone=None,
        prior_tone=None,
    ):
        e = self.e
        fid, scope = body["frame"], body["scope"]
        # Apply constraints to the final, per-image recipe. Removing moves in
        # the UI alone would still allow the profile or reference to add them.
        preserve = body.get("preserve", [])
        if (
            not isinstance(preserve, list)
            or len(preserve) > len(LIMITS)
            or any(not isinstance(k, str) or k not in LIMITS for k in preserve)
            or len(set(preserve)) != len(preserve)
            or preserve
            and body.get("control") not in ("reference", "profile", None)
        ):
            raise ValueError("Choose settings to keep for a look or slider preview.")
        holds = set(preserve)
        choices = None
        if "proofVersions" in body:
            from .studio_proofs import saved_choices

            if (
                (scope != "group" and not resuming)
                or dry
                or parent
                or "control" in body
            ):
                raise ValueError("Choose a group and a saved slider comparison.")
            choices = saved_choices(body["proofVersions"], body.get("changes"), holds)
        if (
            holds
            and parent
            and isinstance(body.get("changes"), dict)
            and holds.intersection(body["changes"])
        ):
            raise ValueError(
                "That setting is protected. Start a new preview to change it."
            )
        ids = self.targets(sid, fid, scope, body.get("group"))
        if parent is not None:
            if set(ids) != set(parent[0]["targets"]):
                raise ValueError("Check the selection again.")
            # Keep the original scope anchor even after looking at another sample.
            ids = parent[0]["targets"]
        from . import shortlist_incoming

        source = body.get("sourceScope")
        version_guard = body.get("storyVersion")
        if source is not None or version_guard is not None:
            if scope != "group":
                raise ValueError("Choose a group to use that selection.")
            story.verify_group(e, sid, ids, source, version_guard)
            # Specialty tools have their own proof formats. Never shed the source
            # binding by routing a receipt into a tool that cannot carry it.
            if shortlist_incoming.is_incoming(source) and not (
                "changes" in body or body.get("control") in ("profile", "reference")
            ):
                raise ValueError("Choose a slider adjustment, profile or reference.")
        if (
            body.get("control")
            in ("grain", "vignette", *("color" + c for c in grade.HSL_CHANNELS))
            and "changes" not in body
        ):
            return self._effect(sid, body, ids, dry)
        if (
            body.get("control") in ("subject", "background", "skin", "portrait")
            and "changes" not in body
        ):
            return self._local(sid, body, ids, dry, expected=expected)
        if body.get("control") in ("crop", "straighten") and "changes" not in body:
            return self._geometry(sid, body, ids, dry)
        if body.get("control") == "history" and not dry:
            return studio_lineage.preview(self, sid, body)
        exceptions = body.get("perPhoto", {})
        if not isinstance(exceptions, dict) or (
            exceptions
            and (
                scope != "group"
                or body.get("control") != "profile"
                or not set(exceptions).issubset(ids)
                or any(
                    not isinstance(tweak, dict)
                    or not tweak
                    or any(
                        field not in LIMITS
                        or type(amount) not in (int, float)
                        or not 0 < abs(amount) <= LIMITS[field]
                        for field, amount in tweak.items()
                    )
                    for tweak in exceptions.values()
                )
            )
        ):
            raise ValueError("Choose specific adjustments within the reviewed group.")
        profile = {}
        omitted_finish = False
        label = None
        if body.get("control") == "profile":
            profile = studio_profiles.at_strength(
                studio_profiles.lookup(e.root, body["profileId"]),
                body.get("strength", 100),
            )
            item = next(
                v
                for v in studio_profiles.catalog(e.root)
                if v["id"] == body["profileId"]
            )
            label = (
                f"{item['name']} · v{item['version']} · {body.get('strength', 100)}%"
            )
            if holds and "grade" in profile:
                # HSL, wheel, grain and vignette together are not an independent
                # slider change. A selective match never copies this payload.
                profile.pop("grade")
                omitted_finish = True
            extras = body.get("extras", {})
            if not isinstance(extras, dict) or any(
                k not in LIMITS
                or type(v) not in (int, float)
                or not 0 < abs(v) <= LIMITS[k]
                for k, v in extras.items()
            ):
                raise ValueError("Check additional profile changes.")
            if "changes" in profile:
                moves = {k: v for k, v in profile["changes"].items() if k not in holds}
                for k, v in extras.items():
                    if k in holds:
                        continue
                    moves[k] = round(moves.get(k, 0) + v, 2)
                    if abs(moves[k]) > LIMITS[k]:
                        raise ValueError(
                            "That would exceed the adjustment range. Try a smaller change."
                        )
                body = {"changes": {k: v for k, v in moves.items() if v}}
            else:
                body = {"control": "reference", "extras": extras}
        reference_guard = None
        reference = body.get("control") == "reference"
        version = None
        if reference:
            if body.get("referenceFrame"):
                reference_frame = e.get_frame(body["referenceFrame"])
                if (
                    not reference_frame
                    or reference_frame["shoot_id"] != sid
                    or reference_frame["id"] in ids
                    or not e.prediction(reference_frame["id"])
                ):
                    raise ValueError("Choose a different edited photo in this shoot.")
                pixels = story.paths(e, reference_frame).read_bytes()
                reference_guard = self._reference(sid, reference_frame["id"], pixels)
                body = dict(body, image=base64.b64encode(pixels).decode())
            with looks.LOCK:
                if profile:
                    target_look, strength = profile["signature"], profile["strength"]
                else:
                    target_look, strength = studio_match.read(body, self.library)
                if body.get("referenceId"):
                    version = self.library.current()["version"]
            extras = body.get("extras", {})
            if not isinstance(extras, dict) or any(
                k not in LIMITS
                or type(v) not in (float, int)
                or not 0 < abs(v) <= LIMITS[k]
                for k, v in extras.items()
            ):
                raise ValueError("Choose small changes to go with this photo.")
        if holds and "changes" in body and not body["changes"]:
            raise ValueError("There are no changes outside the protected settings.")
        match = body.get("control") == "match"
        refs = self.library.current() if match else None
        if "changes" in body:
            deltas = body["changes"]
            if (
                "control" in body
                or "delta" in body
                or not isinstance(deltas, dict)
                or not deltas
            ):
                raise ValueError("Use one set of adjustments.")
        else:
            deltas = (
                {"Exposure2012": 0}
                if match or reference
                else {body["control"]: body["delta"]}
            )
        for name, value in deltas.items():
            if (
                name not in LIMITS
                or name not in RANGES
                or type(value) not in (float, int)
                or abs(value) > LIMITS[name]
                or not math.isfinite(value)
                or (not value and not match and not reference)
            ):
                raise ValueError(
                    "Choose a valid, nonzero adjustment within the slider limits."
                )
        if holds and not reference:
            deltas = {k: v for k, v in deltas.items() if k not in holds}
            if not deltas:
                raise ValueError("There are no changes outside the protected settings.")
        if any(holds.intersection(extra) for extra in exceptions.values()):
            raise ValueError(
                "A correction conflicts with the protected settings. Review this set again."
            )
        control = next(iter(deltas))
        if match:
            # Use only already approved, local copies for semantic matching.
            for ref in refs["photos"]:
                self.library.image(ref["id"])
                ref["tags"] = story.describe(self.library.root / (ref["id"] + ".jpg"))[
                    "tags"
                ]
        recent = None
        if scope == "frame" and (not dry or reopening is not None):
            row = e.db.query_one(
                "SELECT plan FROM studio_changes WHERE shoot=?", (sid,)
            )
            if row:
                recent = next(
                    (p for p in json.loads(row["plan"]) if p["frame"] == fid), None
                )
        plan = []
        example = {}
        skipped = {"protected": 0, "unavailable": 0, "unchanged": 0, "weak": 0}
        baseline = deltas
        if tone:
            from . import studio_proofs, studio_tone

            if (
                set(ids) != set(tone["matches"])
                or scope != "group"
                or control != tone["spec"]["control"]
            ):
                raise ValueError(studio_tone.STALE)
            # Keep the scan's ranking in the review. The target guard still
            # uses catalog order so the same group can be checked on commit.
            ranked = list(tone["matches"])
        for key in ranked if tone else ids:
            deltas = baseline
            if tone:
                studio_tone.verify(
                    tone,
                    key,
                    studio_proofs._state(self, e.db, sid, key, respect_kept=True),
                )
                move = tone["matches"][key]["delta"]
                if (
                    type(move) not in (float, int)
                    or not 0 < abs(move) <= LIMITS[control]
                ):
                    raise ValueError(studio_tone.STALE)
                deltas = {control: move}
            frame = e.get_frame(key)
            raw = e.db.query_one(
                "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (key, sid)
            )
            if not raw:
                skipped["unavailable"] += 1
                continue
            rows = json.loads(raw["sliders_json"])
            hint = {}
            if reference:
                try:
                    with Image.open(story.paths(e, frame)) as im:
                        deltas, weak = studio_match.estimate(
                            studio_match.signature(im),
                            target_look,
                            strength,
                            light_only={
                                "Temperature",
                                "Tint",
                                "Vibrance",
                                "Saturation",
                                "Texture",
                                "Clarity2012",
                            }
                            <= holds,
                        )
                except (ValueError, OSError):
                    if key == fid and scope != "group":
                        raise
                    skipped["unavailable"] += 1
                    continue
                for name, delta in extras.items():
                    lim = LIMITS[name]
                    value = round(
                        min(lim, max(-lim, deltas.get(name, 0) + delta)),
                        2 if name == "Exposure2012" else 0,
                    )
                    if value:
                        deltas[name] = value
                    else:
                        deltas.pop(name, None)
                if holds:
                    deltas = {k: v for k, v in deltas.items() if k not in holds}
                    if not deltas and scope == "frame":
                        raise ValueError(
                            "This reference has no usable changes outside the protected settings."
                        )
                if weak and scope != "frame":
                    skipped["weak"] += 1
                    continue
                if not deltas:
                    if key == fid and scope != "group":
                        raise ValueError(
                            "These photos are already close at this strength. Try a different reference."
                        )
                    skipped["unchanged"] += 1
                    continue
                hint = {"weak": weak}
            if key in exceptions:
                deltas = dict(deltas)
                for field, amount in exceptions[key].items():
                    adjusted = round(
                        deltas.get(field, 0) + amount,
                        2 if field == "Exposure2012" else 0,
                    )
                    if abs(adjusted) > LIMITS[field]:
                        raise ValueError(
                            "That would exceed the adjustment range. Try a smaller change."
                        )
                    if adjusted:
                        deltas[field] = adjusted
                    else:
                        deltas.pop(field, None)
            # A direct follow-up may revisit only the sliders changed by the
            # last approved Studio edit, provided no other writer intervened.
            owned = set()
            if (
                recent
                and recent["after"] == fingerprint(raw)
                and not recent.get("local")
                and not recent.get("geometry")
                and not recent.get("grade")
                and not recent.get("restore")
            ):
                previous = {r["name"]: r["value"] for r in json.loads(recent["old"])}
                owned.update(
                    r["name"] for r in rows if previous.get(r["name"]) != r["value"]
                )
                owned.update(recent.get("owned", []))
            targets = {r["name"]: r for r in rows if r["name"] in deltas}
            if (
                frame.get("inbound_json")
                or any(r.get("native_finish") for r in rows)
                or targets.keys() != deltas.keys()
                or any(
                    t.get("locked")
                    or (
                        t["name"] not in owned
                        and (
                            t.get("override") is not None
                            or str(t.get("source")).startswith("manual")
                        )
                    )
                    for t in targets.values()
                )
            ):
                skipped["protected"] += 1
                continue
            if match:
                try:
                    p = story.paths(e, frame)
                    tags = story.describe(p)["tags"]
                    with Image.open(p) as im:
                        hint = looks.recommendation(im, refs["photos"], tags)
                    if hint["weak"] and scope != "frame":
                        skipped["weak"] += 1
                        continue
                    deltas = {"Exposure2012": hint["exposure"]}
                except (ValueError, OSError):
                    skipped["unavailable"] += 1
                    continue
            if holds.intersection(deltas):
                raise ValueError(
                    "This would change protected settings. Preview another look."
                )
            before_values, after_values = slider_moves(targets, deltas)
            if before_values == after_values:
                skipped["unchanged"] += 1
                continue
            mix = None
            if "grade" in profile:
                old = self._read_grade(sid, key)
                if old != grade.default_settings(key):
                    skipped["protected"] += 1
                    continue
                mix = {
                    "old": old,
                    "new": studio_profiles.grade_for(profile["grade"], key),
                }
            encoded = json.dumps(rows, allow_nan=False)
            plan.append(
                {
                    "frame": key,
                    **({"mix": mix} if mix else {}),
                    "label": (
                        label + " · Fine-tuned"
                        if label and key in exceptions
                        else label
                    )
                    or (
                        "Matched a reference"
                        if reference or match
                        else "Studio adjustment"
                    ),
                    "owned": sorted(owned),
                    "old": raw["sliders_json"],
                    "new": encoded,
                    "before": fingerprint(raw),
                    "after": fingerprint(dict(raw, sliders_json=encoded)),
                }
            )
            # A reviewed group may start with a locked photo or weak match.
            # Preview an eligible member and tell the client exactly which one.
            if key == fid or (not example and not dry and scope == "group"):
                control = next(iter(deltas))
                example = dict(
                    before=before_values[control],
                    after=after_values[control],
                    previous=before_values,
                    proposed=after_values,
                    **hint,
                )
                if (scope == "group" or parent is not None) and not dry:
                    example["sample"] = key
        if exceptions and not set(exceptions).issubset(p["frame"] for p in plan):
            raise ValueError(
                "A corrected photo is unavailable, unchanged or protected. Review the set again."
            )
        if tone and not example:
            return {"count": 0, "tone": studio_tone.summary(tone), "skipped": skipped}
        if not example:
            raise ValueError(
                "No change for the example. Choose an edited photo without an imported, locked or manual adjustment. For a weak match, try just one photo."
            )
        sample = example.get("sample", fid)
        if parent is not None and sample != fid:
            raise ValueError("This variation no longer includes the photo on screen.")
        mix = next(item.get("mix") for item in plan if item["frame"] == sample)
        if mix:
            proof = self._proof(
                sample,
                control,
                example["after"],
                example["proposed"],
                studio_color=mix["new"],
            )
        elif len(example["proposed"]) > 1:
            proof = self._proof(sample, control, example["after"], example["proposed"])
        else:
            proof = self._proof(sample, control, example["after"])
        if not proof:
            raise ValueError("Preview busy. Try again in a moment.")
        if expected is not None:
            digest = (
                comparison_stamp(proof)
                if reopening is not None
                else sha256(proof).hexdigest()
            )
            if digest != expected:
                raise ValueError(
                    "The rendered edit changed. Compare the options again."
                )
        if dry:
            # Internal only. A light set re-renders each approved slider proof
            # through this exact path without replacing the chat's pending plan.
            if collect is not None:
                if expected is None or scope != "frame" or len(plan) != 1:
                    raise ValueError("Review this photo again.")
                collect.extend(plan)
            return {
                "before": example["before"],
                "after": example["after"],
                "effective": {
                    name: round(value - example["previous"][name], 3)
                    for name, value in example["proposed"].items()
                    if value != example["previous"][name]
                },
                "proof": base64.b64encode(proof).decode(),
            }
        return self._save(
            sid,
            ids,
            scope,
            plan,
            refs["version"] if match else version,
            control,
            proof,
            dict(
                example,
                _skipped=skipped,
                **({"finishOmitted": True} if omitted_finish else {}),
            ),
            preserve=preserve,
            source=source,
            story_version=version_guard,
            reference_guard=reference_guard,
            recipe=None if match or reference or profile else baseline,
            choices=choices,
            parent=parent,
            reopening=reopening,
            resuming=resuming,
            tone=tone,
            prior_tone=prior_tone,
        )

    def _effect(self, sid, body, ids, dry):
        from copy import deepcopy

        key = body["control"]
        fid = ids[0]
        delta = body["delta"]
        e = self.e
        frame = e.get_frame(fid)
        raw = e.db.query_one(
            "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
        )
        if (
            body["scope"] != "frame"
            or not raw
            or frame.get("inbound_json")
            or any(r.get("native_finish") for r in json.loads(raw["sliders_json"]))
        ):
            raise ValueError(
                "Try this effect on one edited photo without protected settings."
            )
        if (
            type(delta) not in (float, int)
            or not 0 < abs(delta) <= 50
            or key == "grain"
            and delta < 0
        ):
            raise ValueError("Try a smaller amount.")
        old = self._read_grade(sid, fid)
        new = deepcopy(old)
        channel = key.removeprefix("color")
        field = "sat" if channel != key else "amount"
        section = new["hsl"][channel] if channel != key else new[key]
        if section[field]:
            raise ValueError(
                "There is already a change here. Use Color to fine-tune it."
            )
        section[field] = delta
        proof = self._proof(fid, "studio_grade", delta, new)
        if not proof:
            raise ValueError("Preview busy. Try again in a moment.")
        if dry:
            return {"proof": base64.b64encode(proof).decode()}
        item = {
            "grade": True,
            "frame": fid,
            "old": old,
            "new": new,
            "before": fingerprint(raw),
            "after": fingerprint(raw),
        }
        return self._save(
            sid,
            ids,
            "frame",
            [item],
            None,
            key,
            proof,
            {"before": 0, "after": delta, "effect": True},
        )

    def _read_grade(self, sid, fid):
        path = grade.sidecar_path(self.e.root, sid, fid)
        if path.is_symlink():
            raise ValueError("This photo has protected color settings.")
        if path.exists():
            raw = json.loads(path.read_bytes())
            if not isinstance(raw, dict) or grade.normalize_settings(raw, fid) != raw:
                raise ValueError("Review existing color settings first.")
            return raw
        return grade.default_settings(fid)

    def _geometry(self, sid, body, ids, dry):
        from .auto_geometry import (
            detect_straighten,
            recipe_with_crop,
            recipe_with_straighten,
            smart_crop,
        )

        fid = ids[0]
        e = self.e
        frame = e.get_frame(fid)
        control = body["control"]
        raw = e.db.query_one(
            "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
        )
        if (
            body["scope"] != "frame"
            or not raw
            or frame.get("inbound_json")
            or any(r.get("native_finish") for r in json.loads(raw["sliders_json"]))
        ):
            raise ValueError("Choose one edited photo without protected settings.")
        old = json.loads(raw.get("crop_json") or "{}") or {}
        if (
            old.get("user")
            or old.get("spots")
            or old.get("crop")
            or old.get("rotation")
            or old.get("flip_h")
            or old.get("flip_v")
        ):
            raise ValueError(
                "There’s already a custom crop or repair. Open Crop to keep working on it."
            )
        image = e._frame_display(frame)
        if control == "straighten":
            measured = detect_straighten(image, camera_level=frame.get("camera_level"))
            if not measured.get("apply"):
                raise ValueError(
                    "I can’t find a clear tilt. I’ve left the photo alone."
                )
            new = recipe_with_straighten(old, measured)
            if abs(new["angle"] - old.get("angle", 0)) < 0.05:
                raise ValueError("This photo already looks level.")
        else:
            measured = smart_crop(image, preset="rule-of-thirds")
            new = recipe_with_crop(old, measured)
            if not new.get("crop") or measured.get("heads_kept") is False:
                raise ValueError("I couldn’t find a safe crop. Try cropping by hand.")
        proof = self._proof(fid, "studio_geometry", 0, new)
        if not proof:
            raise ValueError("Preview busy. Try again in a moment.")
        if dry:
            return {"proof": base64.b64encode(proof).decode()}
        encoded = json.dumps(new, allow_nan=False)
        item = {
            "frame": fid,
            "geometry": True,
            "old": raw.get("crop_json"),
            "new": encoded,
            "before": fingerprint(raw),
            "after": fingerprint(dict(raw, crop_json=encoded)),
        }
        return self._save(
            sid,
            ids,
            "frame",
            [item],
            None,
            control,
            proof,
            {
                "before": old.get("angle", 0),
                "after": new.get("angle", 0),
                "geometry": True,
            },
        )

    def _local(self, sid, body, ids, dry, *, expected=None):
        from io import BytesIO

        import numpy as np

        from .local_masks import detect_mask_faces, skin_mask, subject_mask

        control = body["control"]
        delta = body["delta"]
        if (
            body["scope"] != "frame"
            or type(delta) not in (float, int)
            or not 0 < delta <= 1
        ):
            raise ValueError("Try this change on a single photo first.")
        fid = ids[0]
        e = self.e
        frame = e.get_frame(fid)
        raw = e.db.query_one(
            "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
        )
        if (
            not raw
            or frame.get("inbound_json")
            or any(r.get("native_finish") for r in json.loads(raw["sliders_json"]))
        ):
            raise ValueError(
                "Choose an edited catalog photo without protected settings."
            )
        local = json.loads(raw.get("local_json") or "{}")
        fields = ("subject", "background") if control == "portrait" else (control,)
        if not local.get("enabled", True) or any(local.get(k) for k in fields):
            raise ValueError(
                "This photo has its own local adjustment. Open Edit to fine-tune it."
            )
        with Image.open(story.paths(e, frame)) as im:
            pixels = np.asarray(im.convert("RGB"), dtype=np.float32) / 255
            faces = detect_mask_faces(pixels)
            if not faces:
                raise ValueError(
                    "I couldn’t identify a face reliably. Try another frame or ask to brighten the entire photo."
                )
        proposed = {
            "face_light": 0,
            "subject": 0,
            "background": 0,
            "skin": 0,
            "enabled": True,
        }
        proposed.update(local)
        proposed.update({key: delta for key in fields})
        proof = self._proof(fid, "studio_local", delta, proposed)
        if not proof:
            raise ValueError("Preview busy. Try again in a moment.")
        if expected is not None and sha256(proof).hexdigest() != expected:
            raise ValueError("The rendered edit changed. Compare the options again.")
        if dry:
            return {"proof": base64.b64encode(proof).decode()}
        # This overlay is an aid for reviewing the proposed soft region,
        # estimated on the existing display preview, not an exported mask.
        mask = (
            skin_mask(pixels, faces)
            if control == "skin"
            else subject_mask(pixels, faces)
        )
        if control == "background":
            mask = 1 - mask
        alpha = Image.fromarray((np.clip(mask, 0, 1) * 165).astype(np.uint8))
        alpha.thumbnail((1024, 1024))
        overlay = Image.new("RGBA", alpha.size, (35, 219, 192, 0))
        overlay.putalpha(alpha)
        buffer = BytesIO()
        overlay.save(buffer, format="PNG")
        encoded = json.dumps(proposed, allow_nan=False)
        item = {
            "frame": fid,
            "local": True,
            "old": raw.get("local_json"),
            "new": encoded,
            "before": fingerprint(raw),
            "after": fingerprint(dict(raw, local_json=encoded)),
        }
        return self._save(
            sid,
            ids,
            "frame",
            [item],
            None,
            control,
            proof,
            {
                "before": 0,
                "after": delta,
                "local": True,
                "mask": base64.b64encode(buffer.getvalue()).decode(),
            },
        )

    def _reference(self, sid, key, pixels=None):
        pred = self.e.db.query_one(
            "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (key, sid)
        )
        if not pred:
            raise ValueError("The reference edit changed. Compare it again.")
        if pixels is None:
            pixels = story.paths(
                self.e, {"id": key, "shoot_id": sid}, refresh=False
            ).read_bytes()
        return (
            key,
            fingerprint(pred),
            sha256(pixels).hexdigest(),
            self._read_grade(sid, key),
        )

    def _check_reference(self, sid, p):
        guard = p.get("reference_guard")
        if guard and self._reference(sid, guard[0]) != guard:
            raise ValueError("The reference edit changed. Compare it again.")

    def _save(
        self,
        sid,
        ids,
        scope,
        plan,
        version,
        control,
        proof,
        example,
        *,
        source=None,
        story_version=None,
        reference_guard=None,
        recipe=None,
        choices=None,
        parent=None,
        preserve=None,
        reopening=None,
        resuming=None,
        tone=None,
        prior_tone=None,
    ):
        for item in plan:
            item.setdefault(
                "label",
                {
                    "grain": "Film grain",
                    "vignette": "Vignette",
                    "crop": "Crop",
                    "straighten": "Level horizon",
                    "subject": "Subject light",
                    "background": "Background light",
                    "skin": "Skin texture",
                    "portrait": "Portrait light",
                }.get(control, "Color adjustment"),
            )
        skipped = example.pop("_skipped", {})
        samples = (
            self._samples(sid, plan)
            if (tone or len(plan) > 1) and example.get("proposed")
            else []
        )
        token = secrets.token_hex(20)
        with story.LOCK:
            if prior_tone is not None and (
                not any(v is prior_tone for v in self.pending.values())
                or prior_tone["expiry"] <= time.monotonic()
            ):
                raise ValueError("This preview was replaced. Check the light again.")
            variations = {"preserve": list(preserve)} if preserve else {}
            expiry = time.monotonic() + 600
            if parent is not None:
                self._validate_revision(sid, parent, ids, plan)
                expiry = parent[0]["expiry"]
            if recipe:
                previous = parent[0] if parent else {}
                if reopening is not None:
                    previous, verify = reopening
                    verify(plan)
                takes = list(previous.get("takes", []))
                if recipe not in takes:
                    takes.append(dict(recipe))
                index = takes.index(recipe)
                variations.update(takes=takes, take=index + 1)
                if scope == "frame" and len(plan) == 1:
                    # Save only the comparison inputs and a check on each rendering.
                    # Nothing here can authorize a write or identify a preview file.
                    prints = list(previous.get("prints", []))
                    digest = comparison_stamp(proof)
                    if index == len(prints):
                        prints.append(digest)
                    elif index < len(prints):
                        prints[index] = digest
                    if len(prints) == len(takes):
                        variations.update(base=plan[0]["before"], prints=prints)
            # Keep borrowed version numbers separate from subsequent revisions
            # in this chat. A new revision starts using the local comparison.
            if samples and recipe:
                if not choices and len(takes) > 1:
                    choices = {"take": index + 1, "takes": takes}
                if choices:
                    variations["proofVersions"] = {
                        "take": choices["take"],
                        "available": [
                            i for i, move in enumerate(choices["takes"], 1) if move
                        ],
                    }
            if resuming:
                resuming[1](ids, plan)
            self.pending = {
                token: {
                    **variations,
                    **({"draft": resuming[0]} if resuming else {}),
                    "tone": tone,
                    "choices": choices,
                    "expiry": expiry,
                    "sid": sid,
                    "targets": ids,
                    "samples": samples,
                    "shown": (example.get("sample", ids[0]), proof),
                    "source": source,
                    "story_version": story_version,
                    "reference_guard": reference_guard,
                    "scope": scope,
                    "plan": plan,
                    "version": version,
                }
            }
        if tone:
            from . import studio_tone

            variations["tone"] = studio_tone.summary(tone)
        return dict(
            token=token,
            count=len(plan),
            total=len(ids),
            samples=samples,
            skipped=skipped,
            control=control,
            frames=[p["frame"] for p in plan],
            proof=base64.b64encode(proof).decode(),
            **variations,
            **example,
        )

    def _samples(self, sid, plan):
        # Include the anchor. Then cover different light, cameras and moments
        # without decoding any more originals until the photographer asks.
        ids = [item["frame"] for item in plan]
        if len(ids) <= 5:
            return ids
        records = {
            r["id"]: r
            for r in self.e.db.query(
                "SELECT id,camera,iso,as_shot_temp,scene_id,sort_index FROM frames WHERE shoot_id=?",
                (sid,),
            )
        }

        def distance(a, b):
            iso = abs(math.log2(max(a["iso"] or 100, 1) / max(b["iso"] or 100, 1)))
            wb = abs((a["as_shot_temp"] or 5000) - (b["as_shot_temp"] or 5000))
            return (
                min(1, iso / 4)
                + min(1, wb / 1800)
                + 0.6 * (a["camera"] != b["camera"])
                + 0.5 * (a["scene_id"] != b["scene_id"])
                + abs((a["sort_index"] or 0) - (b["sort_index"] or 0))
                / max(1, len(records))
            )

        ids.sort(key=lambda k: (records[k]["sort_index"] or 0, k))
        selected = [ids[0]]
        rest = ids[1:]
        while len(selected) < 5:
            nxt = max(
                rest,
                key=lambda key: min(
                    distance(records[key], records[other]) for other in selected
                ),
            )
            selected.append(nxt)
            rest.remove(nxt)
        return selected

    def sample(self, sid, token, fid):
        """Inspect another pending result without taking over or committing the approval."""

        def check():
            p = self.pending.get(token)
            if (
                not p
                or p["expiry"] < time.monotonic()
                or p["sid"] != sid
                or not p.get("samples")
                or not any(item["frame"] == fid for item in p["plan"])
            ):
                raise ValueError("Review this selection again.")
            self._check_reference(sid, p)
            story.verify_group(
                self.e, sid, p["targets"], p.get("source"), p.get("story_version")
            )
            item = next(i for i in p["plan"] if i["frame"] == fid)
            raw = self.e.db.query_one(
                "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
            )
            f = self.e.get_frame(fid)
            if (
                not raw
                or not f
                or f.get("inbound_json")
                or f["pick"] == -1
                or f["misfire"]
                or fingerprint(raw) != item["before"]
                or (
                    item.get("mix") and self._read_grade(sid, fid) != item["mix"]["old"]
                )
            ):
                raise ValueError("This photo changed. Preview the set again.")
            return item

        with story.LOCK:
            item = check()
        before = {r["name"]: r["value"] for r in json.loads(item["old"])}
        proposed = {
            r["name"]: r["value"]
            for r in json.loads(item["new"])
            if before[r["name"]] != r["value"]
        }
        control = next(iter(proposed))
        kwargs = {"studio_color": item["mix"]["new"]} if item.get("mix") else {}
        proof = self._proof(fid, control, proposed[control], proposed, **kwargs)
        if not proof:
            raise ValueError("Preview busy. Try again in a moment.")
        with story.LOCK:
            check()
            self.pending[token]["shown"] = (fid, proof)
        return {
            "sample": fid,
            "before": before[control],
            "after": proposed[control],
            "previous": {k: before[k] for k in proposed},
            "proposed": proposed,
            "proof": base64.b64encode(proof).decode(),
        }

    def displayed(self, sid, token, fid):
        with story.LOCK:
            pending = self.pending.get(token)
            if (
                not pending
                or pending["sid"] != sid
                or pending["expiry"] < time.monotonic()
                or pending["shown"][0] != fid
            ):
                raise ValueError("Reopen the comparison for this photo.")
            item = next((i for i in pending["plan"] if i["frame"] == fid), None)
            row = self.e.db.query_one(
                "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
            )
            if not item or not row or item["before"] != fingerprint(row):
                raise ValueError("This photo changed. Reopen the comparison.")
            return pending["shown"][1]

    def histogram(self, sid, token, fid):
        from .studio_find import inspect, limits

        proof = self.displayed(sid, token, fid)
        data = inspect(self.e, sid, fid, proposed=proof)
        try:
            data["baseline"] = limits(inspect(self.e, sid, fid, refresh=False))
        except (ValueError, OSError, RuntimeError):
            # The proposed render is still measurable while the catalog preview refreshes.
            pass
        with story.LOCK:
            if self.displayed(sid, token, fid) is not proof:
                raise ValueError("Reopen the comparison for this photo.")
        return data

    def undo_info(self, sid):
        row = self.e.db.query_one(
            "SELECT token,plan FROM studio_changes WHERE shoot=?", (sid,)
        )
        if not row:
            return None
        from . import studio_brush_review

        plan = json.loads(row["plan"])
        frames = studio_brush_review.frames(plan)
        return {
            "token": row["token"],
            "count": len(plan),
            **({"brushFrames": frames} if frames else {}),
        }

    def commit(self, sid, token, undo=False, *, reviewed=None):
        e = self.e
        with e._preview_lock, story.LOCK, looks.LOCK:
            if not undo:
                pending = self.pending.get(token, {})
                if reviewed is None and (pending.get("draft") or pending.get("tone")):
                    raise ValueError(
                        "Review the saved photos individually before applying."
                    )
                p = self.pending.pop(token, None)
                if (
                    not p
                    or p["sid"] != sid
                    or (
                        p.get("review_until", p["expiry"])
                        if reviewed is not None
                        else p["expiry"]
                    )
                    <= time.monotonic()
                    or self.targets(sid, p["targets"][0], p["scope"], p["targets"])
                    != p["targets"]
                    or (
                        p["version"] is not None
                        and p["version"] != self.library.current()["version"]
                    )
                ):
                    raise ValueError("Selection or library changed. Preview again.")
                self._check_reference(sid, p)
                story.verify_group(
                    e, sid, p["targets"], p.get("source"), p.get("story_version")
                )
                plan = p["plan"]
            from . import shortlist_incoming

            verify = None
            if reviewed is not None:
                from . import studio_proofs

                if undo:
                    raise ValueError("Undo restores the entire reviewed set.")
                plan, verify = studio_proofs.reviewed(self, sid, p, reviewed)
            if not undo and shortlist_incoming.is_incoming(p.get("source")):
                check_review = verify

                def verify(db):
                    shortlist_incoming.verify(db, sid, p["targets"], p["source"])
                    if check_review is not None:
                        check_review(db)

            if undo:
                row = e.db.query_one(
                    "SELECT plan FROM studio_changes WHERE shoot=? AND token=?",
                    (sid, token),
                )
                if not row:
                    raise ValueError("Already undone or superseded.")
                plan = json.loads(row["plan"])
            mixes = {
                item["frame"]: item if item.get("grade") else item["mix"]
                for item in plan
                if item.get("grade") or item.get("mix")
            }
            color = bool(mixes)
            if color:
                self._recover(sid)
                original = {
                    key: m["new" if undo else "old"] for key, m in mixes.items()
                }
                replacement = {
                    key: m["old" if undo else "new"] for key, m in mixes.items()
                }
                if any(
                    self._read_grade(sid, key) != old for key, old in original.items()
                ):
                    raise ValueError("Color settings changed. Preview again.")
                e.db.execute(
                    "INSERT INTO studio_color_recovery VALUES(?,?,?,?)",
                    (sid, "", json.dumps(original), json.dumps(replacement)),
                )
            try:
                self._write(sid, plan, token, undo, color, verify=verify)
            except Exception:
                if color:
                    self._recover(sid)
                raise
            return {
                "count": len(plan),
                "frames": [item["frame"] for item in plan],
                "undo": self.undo_info(sid),
            }

    def _write(self, sid, plan, token, undo, color, *, verify=None):
        e = self.e
        with e.db.transaction() as db:
            if verify is not None:
                verify(db)
            if (
                undo
                and not db.execute(
                    "SELECT 1 FROM studio_changes WHERE shoot=? AND token=?",
                    (sid, token),
                ).fetchone()
            ):
                raise ValueError("Already undone or superseded.")
            if color:
                db.execute("DELETE FROM studio_color_recovery WHERE shoot=?", (sid,))
            for item in plan:
                args = (item["frame"], sid)
                pred = db.execute(
                    "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?",
                    args,
                ).fetchone()
                frame = db.execute(
                    "SELECT pick,misfire,inbound_json FROM frames WHERE id=? AND shoot_id=?",
                    args,
                ).fetchone()
                if (
                    not pred
                    or not frame
                    or frame["inbound_json"]
                    or (not undo and (frame["pick"] == -1 or frame["misfire"]))
                    or fingerprint(dict(pred)) != item["after" if undo else "before"]
                ):
                    raise ValueError("A photo changed. No settings were overwritten.")
                studio_lineage.record(
                    db,
                    sid,
                    item,
                    dict(pred),
                    self._read_grade(sid, item["frame"]),
                    undo,
                    len(plan),
                )
                if item.get("grade") or item.get("mix"):
                    m = item.get("mix", item)
                    if (
                        self._read_grade(sid, item["frame"])
                        != m["new" if undo else "old"]
                    ):
                        raise ValueError("Color settings changed. Preview again.")
                    grade.save_sidecar(
                        e.root, sid, item["frame"], m["old" if undo else "new"]
                    )
                if item.get("restore"):
                    fields = item["old" if undo else "new"]
                    db.execute(
                        "UPDATE predictions SET sliders_json=?,local_json=?,crop_json=?,after_path=NULL WHERE frame_id=? AND shoot_id=?",
                        (*(fields[k] for k in studio_lineage.FIELDS), *args),
                    )
                    continue
                if item.get("grade"):
                    db.execute(
                        "UPDATE predictions SET after_path=NULL WHERE frame_id=? AND shoot_id=?",
                        args,
                    )
                    continue
                db.execute(
                    (
                        "UPDATE predictions SET crop_json=?,after_path=NULL WHERE frame_id=? AND shoot_id=?"
                        if item.get("geometry")
                        else "UPDATE predictions SET local_json=? WHERE frame_id=? AND shoot_id=?"
                        if item.get("delivery_only")
                        else "UPDATE predictions SET local_json=?,after_path=NULL WHERE frame_id=? AND shoot_id=?"
                        if item.get("local")
                        else "UPDATE predictions SET sliders_json=?,after_path=NULL WHERE frame_id=? AND shoot_id=?"
                    ),
                    (item["old" if undo else "new"], *args),
                )
            if undo:
                db.execute("DELETE FROM studio_changes WHERE shoot=?", (sid,))
                prior = db.execute(
                    "SELECT seq,token,plan FROM studio_prior WHERE shoot=? ORDER BY seq DESC LIMIT 1",
                    (sid,),
                ).fetchone()
                if prior:
                    db.execute(
                        "INSERT INTO studio_changes VALUES(?,?,?)",
                        (sid, prior[1], prior[2]),
                    )
                    db.execute("DELETE FROM studio_prior WHERE seq=?", (prior[0],))
            else:
                db.execute(
                    "INSERT INTO studio_prior(shoot,token,plan) SELECT shoot,token,plan FROM studio_changes WHERE shoot=?",
                    (sid,),
                )
                # Bound history by count and by size for large weddings.
                db.execute(
                    """DELETE FROM studio_prior WHERE seq IN (
                SELECT seq FROM (SELECT seq, row_number() OVER w AS n,
                sum(length(plan)) OVER w AS used FROM studio_prior WHERE shoot=?
                WINDOW w AS (ORDER BY seq DESC)) WHERE n>11 OR used>33554432)""",
                    (sid,),
                )
                db.execute(
                    "INSERT OR REPLACE INTO studio_changes VALUES(?,?,?)",
                    (sid, token, json.dumps(plan)),
                )
        # Undo must not revive a previous approval to change a face brush.
        self.brush_options = {
            k: v for k, v in self.brush_options.items() if v["sid"] != sid
        }
