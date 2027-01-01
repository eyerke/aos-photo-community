"""Compare bright-area detail on matched dry proofs. No masks, learning or writes."""

import base64
import hashlib

import cv2
import numpy as np

from . import studio_critique as critique
from . import studio_detail as detail
from . import studio_proofs as proofs
from . import studio_sight as sight

# Single-variable moves only. These are preview heuristics, not quality scores.
TRIALS = (
    ("Highlights2012", -30),
    ("Contrast2012", -10),
    ("Exposure2012", -0.1),
    ("Contrast2012", -20),
)
NOTE = (
    "Same-size rendered previews. Spread is the middle 80% luma range and texture is "
    "local variation at two blur scales. Neither proves recovered RAW detail. "
    "All adjustments affect the whole photo. Check the result visually."
)


def _reading(crop):
    light = np.asarray(crop.convert("L"), dtype=np.float32)
    soft = cv2.GaussianBlur(light, (0, 0), 1.2)
    residual = np.abs(soft - cv2.GaussianBlur(soft, (0, 0), 4))
    row = critique._read(crop)
    return {
        "median": row["light"],
        "spread": row["spread"],
        "texture": round(float(np.percentile(residual, 90)), 2),
    }


def _guard(before, after, candidate, regions):
    """Require separation AND structure. Do not reward a flat gray highlight."""
    if (
        before["spread"] < 4
        or before["texture"] < 0.55
        or after["spread"] - before["spread"] < max(3, 0.12 * before["spread"])
        or after["texture"] - before["texture"] < max(0.15, 0.08 * before["texture"])
    ):
        return "weak", None
    if not 0 <= before["median"] - after["median"] <= 16:
        return "brightness", None
    max_shift = None
    for entry, initial in regions:
        crop = critique._area(candidate, entry["area"])
        final = critique._read(crop)
        evidence = critique._evidence(initial, final, entry["area"] is None)
        if evidence["edges"] or evidence["compressed"]:
            return "otherDetail", None
        shift = abs(evidence["after"] - evidence["before"])
        if entry["kind"] in ("face", "cheek"):
            max_shift = max(max_shift or 0, shift)
            if shift > 6 or evidence["colorShift"] > 3:
                return "face", max_shift
        if entry["area"] is None and shift > 10:
            return "brightness", None
    return None, max_shift


def compare(changes, sid, fid, area, *, images=False, check=None):
    e = changes.e
    stamp = proofs._state(changes, e.db, sid, fid)
    current = detail.oriented(proofs._baseline(changes, fid))
    original = detail.cut(current, area)
    before = _reading(original)
    result = {"before": before, "attempts": [], "applied": False, "note": NOTE}

    def finished(hold=None):
        if stamp != proofs._state(changes, e.db, sid, fid):
            raise ValueError(proofs.CHANGED)
        if hold:
            result["hold"] = hold
        return result

    if min(original.size) < 24 or before["median"] < 200:
        return finished("area")
    if before["spread"] < 4 or before["texture"] < 0.55:
        return finished("flat")
    located = sight.report(current)
    regions = [
        (entry, critique._read(critique._area(current, entry["area"])))
        for entry in [
            critique.WHOLE,
            *located["areas"],
            {"kind": "target", "area": area},
        ]
    ]
    result["faces"] = sum(r["kind"] == "face" for r in located["areas"])
    result["unavailable"] = located["unavailable"]
    if "faces" in located["unavailable"]:
        return finished("vision")
    best = None
    for field, delta in TRIALS:
        if check:
            check()
        move = {field: delta}
        try:
            proof = changes.preview(
                sid, {"frame": fid, "scope": "frame", "changes": move}, dry=True
            )
        except ValueError:
            result["attempts"].append({"changes": move, "hold": "unavailable"})
            continue
        raw = base64.b64decode(proof["proof"])
        candidate = detail.oriented(raw)
        if candidate.size != current.size:
            raise ValueError("Preview dimensions changed. Compare again.")
        crop = detail.cut(candidate, area)
        after = _reading(crop)
        reason, shift = _guard(before, after, candidate, regions)
        trial = {
            "changes": move,
            "effective": proof["effective"],
            "after": after,
            "hold": reason,
            "faceShift": shift,
        }
        result["attempts"].append(trial)
        if reason:
            continue
        # Prefer the least movement in detected faces, then more separation.
        score = (shift or 0, -after["spread"], -after["texture"])
        if best is None or score < best:
            best = score
            result["suggestion"] = trial
            if images:
                sight.track(located, current, candidate, "trial")
                result["preview"] = {
                    "control": field,
                    "baseline": detail.display(original),
                    "originalFrame": detail.photo(current, 1600),
                    "originalWhole": detail.measure(current),
                    "options": [
                        {
                            "delta": delta,
                            "effective": proof["effective"][field],
                            "render": hashlib.sha256(raw).hexdigest(),
                            "frame": detail.photo(candidate, 1600),
                            "whole": detail.measure(candidate),
                            "change": detail.pixel_change(original, crop),
                            "details": [dict(row) for row in located["areas"]],
                            **detail.display(crop),
                        }
                    ],
                }
    if all(t["hold"] == "unavailable" for t in result["attempts"]):
        return finished("unavailable")
    return finished("noGain" if best is None else None)
