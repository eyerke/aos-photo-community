"""Rank possible warm shifts for review. Never generate edits or decode a RAW here."""

import hashlib
import json
import math
import re
from pathlib import Path

from . import sony_white, studio_color_proof
from .pipeline import _wb_gains

# Conservative suggestion on two Sony bodies. Three quarters of a stop in
# the red/blue gain ratio is an invitation to compare, never a pass/fail rate.
_REVIEW_GAP = 0.75


# Compare the planned indoor setting with the recorded sensor gains, without
# assuming that the native preview transform applies to a personalized edit.
_PERSONAL_REVIEW_GAP = 1 / 3


def _separation(frame, rows, temp, tint, *, personal=False):
    red, green, green2, blue = frame["wb_rggb"]
    shot, bias = frame["as_shot_temp"], frame["as_shot_tint"]
    if not (
        0 < green == green2
        and 1.4 < red / green < 2.9
        and 1.25 < blue / green < 3.2
        and blue > red
        and 3200 <= temp <= 7500
        and 4900 <= shot <= 9000
        and abs(tint) <= 100
        and abs(bias) <= 100
    ):
        return None

    # Approximate B/R gains at 3200 and 4500 K on these bodies. Extrapolation
    # into daylight is for ranking only. This does not predict Adobe pixels.
    mired = (1 / 3200 - 1 / temp) / (1 / 3200 - 1 / 4500)
    reference = 1.56 * (0.86 / 1.56) ** mired
    if personal:
        # No extrapolation or tint correction for this advisory. Never use
        # the estimated as_shot_temp as the camera's actual white balance.
        if temp > 4500 or any(sony_white.KEY in row for row in rows):
            return None
        return math.log2((blue / red) / reference)
    r, _, b = _wb_gains(shot, temp, bias, tint)
    stamp = rows[0].get(sony_white.KEY)
    if stamp is not None:
        # Apply the stored preview transform to a neutral patch. An existing
        # correction can already account for most of the apparent disagreement.
        delta = stamp["delta"]
        if (
            stamp["frame"] != frame["id"]
            or stamp["body"] != frame["camera"]
            or stamp["as_shot"] != shot
            # Render sliders round the prediction to hundredths of a kelvin.
            or not math.isclose(stamp["anchor"], temp, abs_tol=0.00501)
            or len(delta) != 3
            or any(
                len(row) != 3 or not all(abs(v) <= 0.65 for v in row) for row in delta
            )
        ):
            return None
        r = float(r) * (1 + sum(delta[0]))
        b = float(b) * (1 + sum(delta[2]))
    if not (r > 0 and b > 0):
        return None
    return math.log2((blue / red) / reference * float(b) / float(r))


def hint(frame, pred, revision):
    """Only offer comparison for supported auto edits with editable WB."""
    try:
        version = pred.get("model_version")
        personal = bool(re.fullmatch(r"personal-[a-f0-9]{12}", version or ""))
        if (
            frame.get("camera") not in ("ILCE-7M3", "ILCE-7RM2")
            or (not personal and version != "lgbm-personal-catalog-1.227.0")
            or pred.get("preset") != "ey@1.0.0"
            or frame.get("pick") == -1
            or any(
                frame.get(k)
                for k in (
                    "preview_only",
                    "misfire",
                    "inbound_json",
                    "blink_patch",
                    "is_retouched_copy",
                )
            )
            or Path(frame["path"]).suffix.lower() != ".arw"
            or (pred.get("local_json") and not isinstance(pred.get("local"), dict))
            or studio_color_proof.KEY in (pred.get("local") or {})
        ):
            return None
        rows = pred["sliders"]
        wb = {
            row["name"]: row for row in rows if row["name"] in ("Temperature", "Tint")
        }
        if len(wb) != 2 or any(
            row.get("source") not in ("preset", "intensity")
            or row.get("locked")
            or row.get("override") is not None
            for row in wb.values()
        ):
            return None
        if personal and (
            pred.get("intensity", 1) != 1
            or not isinstance(rows[0].get("personal_finish"), dict)
            or not rows[0]["personal_finish"]
            or any(row.get("source") != "preset" for row in wb.values())
        ):
            return None
        gap = _separation(
            frame, rows, wb["Temperature"]["value"], wb["Tint"]["value"], personal=personal
        )
        threshold = _PERSONAL_REVIEW_GAP if personal else _REVIEW_GAP
        if gap is None or not math.isfinite(gap) or gap < threshold:
            return None
        binding = studio_color_proof._binding(frame["id"], pred)
        if not binding or (not personal and any(
            row.get("personal_finish") or row.get("finish_color") for row in rows
        )):
            return None
        payload = [
            frame["shoot_id"],
            binding,
            revision,
            frame["camera"],
            frame["wb_rggb"],
            frame["as_shot_temp"],
            frame["as_shot_tint"],
            rows,
            pred.get("local"),
            pred.get("crop_json"),
        ]
        if personal:
            payload.append(version)
        token = hashlib.sha256(
            json.dumps(payload, sort_keys=True, allow_nan=False).encode()
        )
        return {"priority": round(gap, 4), "token": token.hexdigest()}
    except (
        ArithmeticError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
    ):
        # Incomplete or legacy EXIF must never interrupt a sidecar handoff.
        return None
