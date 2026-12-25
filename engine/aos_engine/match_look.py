"""Reference-photo Match Look.

Reads a developed (or camera) frame, measures luminance, highlight and
shadow roll, white-balance bias, saturation, and contrast, then writes
bounded Lightroom-compatible slider targets for the chosen frames.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from aos_engine.presets import RANGES

MATCH_SLIDERS = (
    "Exposure2012",
    "Contrast2012",
    "Highlights2012",
    "Shadows2012",
    "Whites2012",
    "Blacks2012",
    "Temperature",
    "Tint",
    "Vibrance",
    "Saturation",
)


def _finite_image(image: np.ndarray) -> np.ndarray:
    array = np.asarray(image, dtype=np.float32)
    if array.ndim == 2:
        array = np.stack([array, array, array], axis=-1)
    if array.shape[-1] == 4:
        array = array[..., :3]
    work = np.nan_to_num(array, nan=0.0, posinf=1.0, neginf=0.0)
    peak = float(np.max(work)) if work.size else 0.0
    if peak > 1.5:
        work = work / 255.0
    return np.clip(work, 0.0, 1.0)


def tonal_stats(image: np.ndarray) -> dict[str, float]:
    """Mean/std luminance, highlight and shadow roll, WB bias, chroma, contrast."""
    rgb = _finite_image(image)
    if rgb.size == 0:
        rgb = np.zeros((1, 1, 3), dtype=np.float32)
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    flat = luma.reshape(-1)
    p05 = float(np.percentile(flat, 5))
    p50 = float(np.percentile(flat, 50))
    p95 = float(np.percentile(flat, 95))
    mean = float(flat.mean())
    std = float(flat.std())
    red = float(rgb[..., 0].mean())
    green = float(rgb[..., 1].mean())
    blue = float(rgb[..., 2].mean())
    chroma = float(np.mean(np.max(rgb, axis=2) - np.min(rgb, axis=2)))
    # Warm frames have more red than blue. Magenta frames lift red+blue over green.
    warmth = (red - blue) / max(red + blue, 1e-4)
    tint = ((red + blue) * 0.5 - green) / max(green, 1e-4)
    return {
        "mean_luma": mean,
        "std_luma": std,
        "p05": p05,
        "p50": p50,
        "p95": p95,
        "shadow_roll": p50 - p05,
        "highlight_roll": p95 - p50,
        "warmth": float(warmth),
        "tint_bias": float(tint),
        "chroma": chroma,
        "contrast": std,
        "red": red,
        "green": green,
        "blue": blue,
    }


def _clamp_slider(name: str, value: float) -> float:
    if not math.isfinite(value):
        value = 0.0
    lo, hi = RANGES.get(name, (-100.0, 100.0))
    return float(min(max(value, float(lo)), float(hi)))


def match_targets(
    reference: np.ndarray,
    target: np.ndarray,
    current: dict[str, float] | None = None,
    *,
    as_shot_temp: float = 5500.0,
    as_shot_tint: float = 0.0,
) -> dict[str, float]:
    """Bounded slider targets that move ``target`` toward ``reference``."""
    ref = tonal_stats(reference)
    src = tonal_stats(target)
    now = dict(current or {})
    exposure_now = float(now.get("Exposure2012", 0.0) or 0.0)
    contrast_now = float(now.get("Contrast2012", 0.0) or 0.0)
    highlights_now = float(now.get("Highlights2012", 0.0) or 0.0)
    shadows_now = float(now.get("Shadows2012", 0.0) or 0.0)
    whites_now = float(now.get("Whites2012", 0.0) or 0.0)
    blacks_now = float(now.get("Blacks2012", 0.0) or 0.0)
    temp_now = float(now.get("Temperature", as_shot_temp) or as_shot_temp)
    tint_now = float(now.get("Tint", as_shot_tint) or as_shot_tint)
    vibrance_now = float(now.get("Vibrance", 0.0) or 0.0)
    saturation_now = float(now.get("Saturation", 0.0) or 0.0)

    luma_ratio = (ref["mean_luma"] + 1e-3) / (src["mean_luma"] + 1e-3)
    exposure = exposure_now + float(np.clip(math.log2(luma_ratio), -1.25, 1.25))
    contrast = contrast_now + float(np.clip((ref["std_luma"] - src["std_luma"]) * 180.0, -28.0, 28.0))
    highlights = highlights_now + float(np.clip((src["p95"] - ref["p95"]) * 90.0, -35.0, 25.0))
    shadows = shadows_now + float(np.clip((ref["p05"] - src["p05"]) * -80.0 + (ref["shadow_roll"] - src["shadow_roll"]) * 40.0, -30.0, 35.0))
    whites = whites_now + float(np.clip((ref["p95"] - src["p95"]) * 70.0, -22.0, 22.0))
    blacks = blacks_now + float(np.clip((src["p05"] - ref["p05"]) * 70.0, -22.0, 18.0))
    temperature = temp_now + float(np.clip((ref["warmth"] - src["warmth"]) * 1800.0, -700.0, 700.0))
    tint = tint_now + float(np.clip((ref["tint_bias"] - src["tint_bias"]) * 40.0, -18.0, 18.0))
    chroma_delta = (ref["chroma"] - src["chroma"]) * 140.0
    vibrance = vibrance_now + float(np.clip(chroma_delta * 0.7, -22.0, 22.0))
    saturation = saturation_now + float(np.clip(chroma_delta * 0.45, -18.0, 18.0))

    return {
        "Exposure2012": round(_clamp_slider("Exposure2012", exposure), 2),
        "Contrast2012": round(_clamp_slider("Contrast2012", contrast)),
        "Highlights2012": round(_clamp_slider("Highlights2012", highlights)),
        "Shadows2012": round(_clamp_slider("Shadows2012", shadows)),
        "Whites2012": round(_clamp_slider("Whites2012", whites)),
        "Blacks2012": round(_clamp_slider("Blacks2012", blacks)),
        "Temperature": round(_clamp_slider("Temperature", temperature)),
        "Tint": round(_clamp_slider("Tint", tint)),
        "Vibrance": round(_clamp_slider("Vibrance", vibrance)),
        "Saturation": round(_clamp_slider("Saturation", saturation)),
    }


def stats_payload(stats: dict[str, float]) -> dict[str, float]:
    return {key: round(float(value), 5) for key, value in stats.items() if math.isfinite(float(value))}
