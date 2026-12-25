"""Scale an AI look from 0% to 150% without running the model again.

Intensity 1.0 is the predicted look. 0.0 is the neutral base (tone at 0,
white balance at the camera as-shot). Values between and above 1.0 lerp or
extrapolate each slider, then clamp to the Lightroom range. Temperature
moves in mired so a warm push stays even. Manual overrides stay put.
"""

from __future__ import annotations

import math
from typing import Any

from aos_engine.presets import RANGES

INTENSITY_MIN = 0.0
INTENSITY_MAX = 1.5
INTENSITY_DEFAULT = 1.0

NEUTRAL_TONE = {
    "Exposure2012": 0.0,
    "Contrast2012": 0.0,
    "Highlights2012": 0.0,
    "Shadows2012": 0.0,
    "Whites2012": 0.0,
    "Blacks2012": 0.0,
    "Texture": 0.0,
    "Clarity2012": 0.0,
    "Dehaze": 0.0,
    "Vibrance": 0.0,
    "Saturation": 0.0,
    "CropAngle": 0.0,
}


def parse_intensity(value: Any, default: float = INTENSITY_DEFAULT) -> float:
    """Finite intensity in 0..1.5. Raises ValueError on NaN, Inf, or junk."""
    if value is None or value == "":
        return float(default)
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Intensity needs a number from 0 to 1.5.") from exc
    if not math.isfinite(number):
        raise ValueError("Intensity needs a finite number from 0 to 1.5.")
    return float(min(INTENSITY_MAX, max(INTENSITY_MIN, number)))


def _finite(value: Any, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(number):
        return fallback
    return number


def _clamp_range(name: str, value: float) -> float:
    bounds = RANGES.get(name)
    if not bounds:
        return value
    return float(min(max(value, float(bounds[0])), float(bounds[1])))


def neutral_for(name: str, *, as_shot_temp: float = 5500.0, as_shot_tint: float = 0.0) -> float:
    if name == "Temperature":
        return _finite(as_shot_temp, 5500.0)
    if name == "Tint":
        return _finite(as_shot_tint, 0.0)
    return float(NEUTRAL_TONE.get(name, 0.0))


def scale_value(
    name: str,
    predicted: float,
    intensity: float,
    *,
    as_shot_temp: float = 5500.0,
    as_shot_tint: float = 0.0,
) -> float:
    """``neutral + intensity * (predicted - neutral)``, then the slider range."""
    amount = parse_intensity(intensity)
    target = _finite(predicted, neutral_for(name, as_shot_temp=as_shot_temp, as_shot_tint=as_shot_tint))
    if name == "Temperature":
        as_shot = max(2000.0, _finite(as_shot_temp, 5500.0))
        predicted_k = max(2000.0, target)
        as_mired = 1_000_000.0 / as_shot
        pred_mired = 1_000_000.0 / predicted_k
        mixed = as_mired + amount * (pred_mired - as_mired)
        mixed = min(500.0, max(20.0, mixed))
        return _clamp_range(name, 1_000_000.0 / mixed)
    base = neutral_for(name, as_shot_temp=as_shot_temp, as_shot_tint=as_shot_tint)
    return _clamp_range(name, base + amount * (target - base))


def apply_intensity_rows(
    rows: list[dict],
    intensity: float,
    *,
    as_shot_temp: float = 5500.0,
    as_shot_tint: float = 0.0,
    keep_manual: bool = True,
) -> list[dict]:
    """Rewrite ``value`` from the stored 100% ``predicted`` look."""
    amount = parse_intensity(intensity)
    for row in rows:
        name = str(row.get("name") or "")
        if not name:
            continue
        source = str(row.get("source") or "")
        if keep_manual and (row.get("locked") or source.startswith("manual") or source in {"xmp", "raw", "sync", "match-look"}):
            continue
        predicted = row.get("predicted", row.get("value", 0.0))
        scaled = scale_value(name, predicted, amount, as_shot_temp=as_shot_temp, as_shot_tint=as_shot_tint)
        if name == "Exposure2012":
            scaled = round(scaled, 4)
        elif name == "Temperature":
            scaled = round(scaled, 2)
        elif name != "Tint":
            scaled = round(scaled, 4)
        row["value"] = scaled
        row["intensity"] = amount
        if abs(amount - 1.0) > 1e-6:
            row["source"] = "intensity"
            row["override"] = None
        lo = float(row.get("band_lo") or scaled)
        hi = float(row.get("band_hi") or scaled)
        row["clamped"] = scaled < lo - 1e-6 or scaled > hi + 1e-6
    return rows
