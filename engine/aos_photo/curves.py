"""Spline LUT tone curves for Lightroom PV2012 channels.

Points are Lightroom's 0..255 pairs. A linear curve is identity. Rendering
applies the RGB curve, then the per-channel Red, Green, and Blue curves.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

import numpy as np

CURVE_NAMES = (
    "ToneCurvePV2012",
    "ToneCurvePV2012Red",
    "ToneCurvePV2012Green",
    "ToneCurvePV2012Blue",
)

LINEAR_POINTS: list[tuple[int, int]] = [(0, 0), (255, 255)]

PRESETS: dict[str, list[tuple[int, int]]] = {
    "linear": list(LINEAR_POINTS),
    "medium-contrast": [(0, 0), (64, 52), (128, 128), (192, 204), (255, 255)],
    "strong-contrast": [(0, 0), (48, 28), (128, 128), (208, 228), (255, 255)],
    "matte-film": [(0, 18), (64, 72), (128, 132), (192, 196), (255, 236)],
}

CHANNEL_KEYS = {
    "luma": "ToneCurvePV2012",
    "rgb": "ToneCurvePV2012",
    "red": "ToneCurvePV2012Red",
    "green": "ToneCurvePV2012Green",
    "blue": "ToneCurvePV2012Blue",
}


def identity_curves() -> dict[str, list[list[int]]]:
    return {name: [[0, 0], [255, 255]] for name in CURVE_NAMES}


def parse_point(item) -> tuple[int, int]:
    if isinstance(item, str):
        left, right = item.split(",")
        x_value, y_value = float(left), float(right)
    else:
        x_value, y_value = float(item[0]), float(item[1])
    x_i = int(np.clip(round(x_value), 0, 255))
    y_i = int(np.clip(round(y_value), 0, 255))
    return x_i, y_i


def normalize_points(points: Iterable | None) -> list[tuple[int, int]]:
    parsed = [parse_point(item) for item in (points or [])]
    if not parsed:
        return list(LINEAR_POINTS)
    parsed.sort(key=lambda pair: pair[0])
    cleaned: list[tuple[int, int]] = []
    for x_i, y_i in parsed:
        if cleaned and cleaned[-1][0] == x_i:
            cleaned[-1] = (x_i, y_i)
        else:
            cleaned.append((x_i, y_i))
    if cleaned[0][0] != 0:
        cleaned.insert(0, (0, cleaned[0][1]))
    if cleaned[-1][0] != 255:
        cleaned.append((255, cleaned[-1][1]))
    if len(cleaned) == 1:
        cleaned = [(0, cleaned[0][1]), (255, cleaned[0][1])]
    return cleaned


def normalize_curves(raw: Mapping | None) -> dict[str, list[list[int]]]:
    curves = identity_curves()
    if not raw:
        return curves
    for name in CURVE_NAMES:
        if name in raw and raw[name] is not None:
            curves[name] = [[x_i, y_i] for x_i, y_i in normalize_points(raw[name])]
    aliases = {
        "luma": "ToneCurvePV2012",
        "rgb": "ToneCurvePV2012",
        "red": "ToneCurvePV2012Red",
        "green": "ToneCurvePV2012Green",
        "blue": "ToneCurvePV2012Blue",
    }
    for alias, name in aliases.items():
        if alias in raw and raw[alias] is not None:
            curves[name] = [[x_i, y_i] for x_i, y_i in normalize_points(raw[alias])]
    return curves


def is_identity(curves: Mapping | None) -> bool:
    normalized = normalize_curves(curves)
    for name in CURVE_NAMES:
        points = normalize_points(normalized[name])
        if points != LINEAR_POINTS:
            return False
    return True


def _monotone_tangents(xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    n = len(xs)
    delta = np.zeros(n - 1, dtype=np.float64)
    span = np.maximum(xs[1:] - xs[:-1], 1e-9)
    delta[:] = (ys[1:] - ys[:-1]) / span
    tangents = np.zeros(n, dtype=np.float64)
    tangents[0] = delta[0]
    tangents[-1] = delta[-1]
    for i in range(1, n - 1):
        if delta[i - 1] * delta[i] <= 0:
            tangents[i] = 0.0
        else:
            tangents[i] = 0.5 * (delta[i - 1] + delta[i])
    for i in range(n - 1):
        if abs(delta[i]) < 1e-12:
            tangents[i] = 0.0
            tangents[i + 1] = 0.0
            continue
        a = tangents[i] / delta[i]
        b = tangents[i + 1] / delta[i]
        mag = a * a + b * b
        if mag > 9.0:
            scale = 3.0 / np.sqrt(mag)
            tangents[i] = scale * a * delta[i]
            tangents[i + 1] = scale * b * delta[i]
    return tangents


def spline_lut(points: Sequence | None, size: int = 256) -> np.ndarray:
    """Monotone cubic Hermite LUT. Output is 0..1 for encoded 0..1 input."""
    cleaned = normalize_points(points)
    xs = np.array([p[0] for p in cleaned], dtype=np.float64)
    ys = np.array([p[1] for p in cleaned], dtype=np.float64)
    tangents = _monotone_tangents(xs, ys)
    samples = np.linspace(0.0, 255.0, size, dtype=np.float64)
    out = np.empty(size, dtype=np.float64)
    segment = 0
    last = len(xs) - 2
    for i, x_value in enumerate(samples):
        while segment < last and x_value > xs[segment + 1]:
            segment += 1
        x0, x1 = xs[segment], xs[segment + 1]
        y0, y1 = ys[segment], ys[segment + 1]
        h = max(x1 - x0, 1e-9)
        t = (x_value - x0) / h
        t2 = t * t
        t3 = t2 * t
        h00 = 2 * t3 - 3 * t2 + 1
        h10 = t3 - 2 * t2 + t
        h01 = -2 * t3 + 3 * t2
        h11 = t3 - t2
        out[i] = h00 * y0 + h10 * h * tangents[segment] + h01 * y1 + h11 * h * tangents[segment + 1]
    return np.clip(out / 255.0, 0.0, 1.0).astype(np.float32)


def _apply_lut_channel(channel: np.ndarray, lut: np.ndarray) -> np.ndarray:
    scaled = np.clip(channel, 0.0, 1.0) * np.float32(len(lut) - 1)
    lo = np.floor(scaled).astype(np.int32)
    hi = np.minimum(lo + 1, len(lut) - 1)
    frac = (scaled - lo).astype(np.float32)
    return lut[lo] * (1.0 - frac) + lut[hi] * frac


def apply_tone_curves(encoded: np.ndarray, curves: Mapping | None) -> np.ndarray:
    """Apply RGB then R/G/B spline LUTs to an encoded 0..1 image."""
    if encoded is None:
        return encoded
    image = np.asarray(encoded, dtype=np.float32)
    if image.ndim != 3 or image.shape[-1] < 3:
        return image
    normalized = normalize_curves(curves)
    if is_identity(normalized):
        return image
    out = image.copy()
    luma_lut = spline_lut(normalized["ToneCurvePV2012"])
    if normalize_points(normalized["ToneCurvePV2012"]) != LINEAR_POINTS:
        luma = 0.2126 * out[..., 0] + 0.7152 * out[..., 1] + 0.0722 * out[..., 2]
        mapped = _apply_lut_channel(luma, luma_lut)
        scale = mapped / np.maximum(luma, 1e-5)
        out[..., 0] *= scale
        out[..., 1] *= scale
        out[..., 2] *= scale
    for index, name in enumerate(("ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue")):
        if normalize_points(normalized[name]) == LINEAR_POINTS:
            continue
        out[..., index] = _apply_lut_channel(out[..., index], spline_lut(normalized[name]))
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def curves_to_xmp_points(curves: Mapping | None) -> dict[str, list[str]]:
    normalized = normalize_curves(curves)
    payload = {}
    for name in CURVE_NAMES:
        payload[name] = [f"{x_i}, {y_i}" for x_i, y_i in normalize_points(normalized[name])]
    return payload


def curves_from_xmp_map(parsed: Mapping | None) -> dict[str, list[list[int]]]:
    return normalize_curves(parsed or {})


def preset_curves(name: str, channel: str = "luma") -> dict[str, list[list[int]]]:
    key = str(name or "linear").strip().lower().replace(" ", "-")
    points = PRESETS.get(key) or PRESETS["linear"]
    curves = identity_curves()
    target = CHANNEL_KEYS.get(channel, "ToneCurvePV2012")
    curves[target] = [[x_i, y_i] for x_i, y_i in points]
    return curves
