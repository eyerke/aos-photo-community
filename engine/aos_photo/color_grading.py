"""Local 8-channel HSL mixer, 3-way color grading, vignette, and film grain.

Pixel work uses numpy and Pillow only. RAW files are never opened for write.
Lightroom Camera Raw tag helpers live here so XMP integration can land later
without changing the existing sidecar writer.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

import numpy as np
from PIL import Image

HSL_CHANNELS = ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")
HSL_CENTERS = {
    "Red": 0.0,
    "Orange": 30.0,
    "Yellow": 60.0,
    "Green": 120.0,
    "Aqua": 180.0,
    "Blue": 240.0,
    "Purple": 275.0,
    "Magenta": 315.0,
}
WHEEL_ZONES = ("shadows", "midtones", "highlights")
CRS_NS = "http://ns.adobe.com/camera-raw-settings/1.0/"

_CRS_ATTR = re.compile(
    r"""(?:crs:)?([A-Za-z][A-Za-z0-9]+)(?:\s*=\s*["']([^"']*)["']|>\s*([^<]+)\s*<)""",
)


def default_hsl() -> dict[str, dict[str, float]]:
    return {name: {"hue": 0.0, "sat": 0.0, "lum": 0.0} for name in HSL_CHANNELS}


def default_wheel() -> dict[str, float]:
    return {"hue": 0.0, "sat": 0.0, "lum": 0.0}


def default_settings(photo_id: str | None = None) -> dict[str, Any]:
    return {
        "hsl": default_hsl(),
        "grading": {
            "shadows": default_wheel(),
            "midtones": default_wheel(),
            "highlights": default_wheel(),
            "balance": 0.0,
            "blending": 50.0,
        },
        "vignette": {
            "amount": 0.0,
            "midpoint": 50.0,
            "feather": 50.0,
            "roundness": 0.0,
        },
        "grain": {
            "amount": 0.0,
            "size": 25.0,
            "roughness": 50.0,
            "seed": seed_for_photo(photo_id),
        },
    }


def seed_for_photo(photo_id: str | None) -> int:
    if not photo_id:
        return 1
    digest = hashlib.sha256(str(photo_id).encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 2_147_483_647 or 1


def _finite(value: Any, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(number):
        return fallback
    return number


def _clamp(value: Any, lo: float, hi: float, fallback: float) -> float:
    return float(min(hi, max(lo, _finite(value, fallback))))


def normalize_settings(raw: Mapping[str, Any] | None, photo_id: str | None = None) -> dict[str, Any]:
    base = default_settings(photo_id)
    if not isinstance(raw, Mapping):
        return base
    hsl_in = raw.get("hsl") if isinstance(raw.get("hsl"), Mapping) else {}
    for name in HSL_CHANNELS:
        row = hsl_in.get(name) if isinstance(hsl_in.get(name), Mapping) else {}
        base["hsl"][name] = {
            "hue": _clamp(row.get("hue"), -100, 100, 0),
            "sat": _clamp(row.get("sat"), -100, 100, 0),
            "lum": _clamp(row.get("lum"), -100, 100, 0),
        }
    grade_in = raw.get("grading") if isinstance(raw.get("grading"), Mapping) else {}
    for zone in WHEEL_ZONES:
        row = grade_in.get(zone) if isinstance(grade_in.get(zone), Mapping) else {}
        hue = _finite(row.get("hue"), 0.0) % 360.0
        base["grading"][zone] = {
            "hue": hue,
            "sat": _clamp(row.get("sat"), 0, 100, 0),
            "lum": _clamp(row.get("lum"), -100, 100, 0),
        }
    base["grading"]["balance"] = _clamp(grade_in.get("balance"), -100, 100, 0)
    base["grading"]["blending"] = _clamp(grade_in.get("blending"), 0, 100, 50)
    vig_in = raw.get("vignette") if isinstance(raw.get("vignette"), Mapping) else {}
    base["vignette"] = {
        "amount": _clamp(vig_in.get("amount"), -100, 100, 0),
        "midpoint": _clamp(vig_in.get("midpoint"), 0, 100, 50),
        "feather": _clamp(vig_in.get("feather"), 0, 100, 50),
        "roundness": _clamp(vig_in.get("roundness"), -100, 100, 0),
    }
    grain_in = raw.get("grain") if isinstance(raw.get("grain"), Mapping) else {}
    seed = grain_in.get("seed")
    base["grain"] = {
        "amount": _clamp(grain_in.get("amount"), 0, 100, 0),
        "size": _clamp(grain_in.get("size"), 0, 100, 25),
        "roughness": _clamp(grain_in.get("roughness"), 0, 100, 50),
        "seed": int(_clamp(seed, 1, 2_147_483_647, seed_for_photo(photo_id))),
    }
    return base


def settings_are_identity(settings: Mapping[str, Any]) -> bool:
    clean = normalize_settings(settings)
    for row in clean["hsl"].values():
        if any(abs(row[key]) > 1e-9 for key in ("hue", "sat", "lum")):
            return False
    for zone in WHEEL_ZONES:
        row = clean["grading"][zone]
        if row["sat"] > 1e-9 or abs(row["lum"]) > 1e-9:
            return False
    if abs(clean["vignette"]["amount"]) > 1e-9:
        return False
    if clean["grain"]["amount"] > 1e-9:
        return False
    return True


def _as_rgb(image: np.ndarray) -> np.ndarray:
    arr = np.asarray(image, dtype=np.float32)
    if arr.ndim == 2:
        arr = np.stack([arr, arr, arr], axis=-1)
    if arr.shape[-1] == 4:
        arr = arr[..., :3]
    if arr.max() > 1.5:
        arr = arr / 255.0
    return np.clip(arr, 0.0, 1.0).astype(np.float32)


def _srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _linear_to_srgb(rgb: np.ndarray) -> np.ndarray:
    clipped = np.clip(rgb, 0.0, None)
    return np.where(clipped <= 0.0031308, clipped * 12.92, 1.055 * np.power(clipped, 1.0 / 2.4) - 0.055).astype(
        np.float32
    )


def rgb_to_hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rgb = _as_rgb(rgb)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = np.max(rgb, axis=-1)
    mn = np.min(rgb, axis=-1)
    df = mx - mn
    hue = np.zeros_like(mx)
    safe = df > 1e-8
    rc = np.zeros_like(mx)
    gc = np.zeros_like(mx)
    bc = np.zeros_like(mx)
    rc[safe] = (mx[safe] - r[safe]) / df[safe]
    gc[safe] = (mx[safe] - g[safe]) / df[safe]
    bc[safe] = (mx[safe] - b[safe]) / df[safe]
    hue = np.where(safe & (mx == r), bc - gc, hue)
    hue = np.where(safe & (mx == g) & (mx != r), 2.0 + rc - bc, hue)
    hue = np.where(safe & (mx == b) & (mx != r) & (mx != g), 4.0 + gc - rc, hue)
    hue = np.mod(hue / 6.0, 1.0) * 360.0
    sat = np.where(mx > 1e-8, df / np.maximum(mx, 1e-8), 0.0)
    return hue.astype(np.float32), sat.astype(np.float32), mx.astype(np.float32)


def hsv_to_rgb(hue: np.ndarray, sat: np.ndarray, val: np.ndarray) -> np.ndarray:
    h = np.mod(hue, 360.0) / 60.0
    s = np.clip(sat, 0.0, 1.0)
    v = np.clip(val, 0.0, 1.0)
    i = np.floor(h).astype(np.int32)
    f = h - i
    p = v * (1.0 - s)
    q = v * (1.0 - s * f)
    t = v * (1.0 - s * (1.0 - f))
    i = np.mod(i, 6)
    rgb = np.zeros(hue.shape + (3,), dtype=np.float32)
    choices = (
        (v, t, p),
        (q, v, p),
        (p, v, t),
        (p, q, v),
        (t, p, v),
        (v, p, q),
    )
    for index, (cr, cg, cb) in enumerate(choices):
        mask = i == index
        rgb[..., 0] = np.where(mask, cr, rgb[..., 0])
        rgb[..., 1] = np.where(mask, cg, rgb[..., 1])
        rgb[..., 2] = np.where(mask, cb, rgb[..., 2])
    return rgb


def rgb_to_oklch(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    linear = _srgb_to_linear(_as_rgb(rgb))
    r, g, b = linear[..., 0], linear[..., 1], linear[..., 2]
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = np.cbrt(np.maximum(l, 0.0)), np.cbrt(np.maximum(m, 0.0)), np.cbrt(np.maximum(s, 0.0))
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b2 = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    C = np.sqrt(a * a + b2 * b2)
    H = np.mod(np.degrees(np.arctan2(b2, a)), 360.0)
    return L.astype(np.float32), C.astype(np.float32), H.astype(np.float32)


def oklch_to_rgb(L: np.ndarray, C: np.ndarray, H: np.ndarray) -> np.ndarray:
    hr = np.radians(H)
    a = C * np.cos(hr)
    b = C * np.sin(hr)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    b2 = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    linear = np.stack([r, g, b2], axis=-1)
    return np.clip(_linear_to_srgb(linear), 0.0, 1.0).astype(np.float32)


def channel_weights(hue_deg: np.ndarray) -> np.ndarray:
    """Smooth overlapping cosine weights for the eight Lightroom HSL bands."""
    hue = np.asarray(hue_deg, dtype=np.float32)
    centers = np.array([HSL_CENTERS[name] for name in HSL_CHANNELS], dtype=np.float32)
    # Half-width wide enough that neighbors overlap; cosine falloff avoids banding.
    half = np.array([34.0, 34.0, 42.0, 48.0, 48.0, 42.0, 38.0, 38.0], dtype=np.float32)
    delta = np.abs((hue[..., None] - centers + 180.0) % 360.0 - 180.0)
    t = np.clip(delta / half, 0.0, 1.0)
    raw = 0.5 * (1.0 + np.cos(np.pi * t))
    raw = np.where(delta >= half, 0.0, raw)
    total = np.sum(raw, axis=-1, keepdims=True)
    weights = np.divide(raw, np.maximum(total, 1e-8), out=np.zeros_like(raw), where=total > 1e-8)
    return weights.astype(np.float32)


def apply_hsl(rgb: np.ndarray, hsl: Mapping[str, Mapping[str, float]]) -> np.ndarray:
    src = _as_rgb(rgb)
    hue_adj = np.array([float(hsl[name]["hue"]) for name in HSL_CHANNELS], dtype=np.float32)
    sat_adj = np.array([float(hsl[name]["sat"]) for name in HSL_CHANNELS], dtype=np.float32)
    lum_adj = np.array([float(hsl[name]["lum"]) for name in HSL_CHANNELS], dtype=np.float32)
    if np.all(np.abs(hue_adj) < 1e-9) and np.all(np.abs(sat_adj) < 1e-9) and np.all(np.abs(lum_adj) < 1e-9):
        return src
    hsv_h, hsv_s, _hsv_v = rgb_to_hsv(src)
    weights = channel_weights(hsv_h)
    gate = np.clip(hsv_s / 0.06, 0.0, 1.0)[..., None]
    weights = weights * gate
    d_hue = np.sum(weights * (hue_adj * 0.30), axis=-1)
    d_sat = np.sum(weights * (sat_adj / 100.0), axis=-1)
    d_lum = np.sum(weights * (lum_adj / 100.0), axis=-1)
    L, C, H = rgb_to_oklch(src)
    H = np.mod(H + d_hue, 360.0)
    C = np.clip(C * (1.0 + d_sat), 0.0, 0.5)
    L = np.clip(L + d_lum * 0.22, 0.0, 1.0)
    return oklch_to_rgb(L, C, H)


def _smoothstep(edge0: float | np.ndarray, edge1: float | np.ndarray, x: np.ndarray) -> np.ndarray:
    denom = np.maximum(np.asarray(edge1, dtype=np.float32) - np.asarray(edge0, dtype=np.float32), 1e-6)
    t = np.clip((x - edge0) / denom, 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32)


def luma(rgb: np.ndarray) -> np.ndarray:
    src = _as_rgb(rgb)
    return (0.2126 * src[..., 0] + 0.7152 * src[..., 1] + 0.0722 * src[..., 2]).astype(np.float32)


def grading_masks(level: np.ndarray, balance: float, blending: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Luminance masks for shadows, midtones, and highlights.

    Balance shifts the split toward shadows (negative) or highlights (positive).
    Blending widens the overlap so the three zones crossfade instead of banding.
    """
    L = np.clip(np.asarray(level, dtype=np.float32), 0.0, 1.0)
    # Negative balance widens the shadow zone; positive balance widens highlights.
    pivot = 0.50 - (float(balance) / 100.0) * 0.22
    width = 0.12 + (float(blending) / 100.0) * 0.38
    shadows = 1.0 - _smoothstep(pivot - width, pivot, L)
    highlights = _smoothstep(pivot, pivot + width, L)
    midtones = np.clip(1.0 - np.maximum(shadows, highlights) + 0.35 * (1.0 - np.abs(L - pivot) / max(width, 1e-3)), 0.0, 1.0)
    total = np.maximum(shadows + midtones + highlights, 1e-6)
    return (shadows / total).astype(np.float32), (midtones / total).astype(np.float32), (highlights / total).astype(np.float32)


def _wheel_tint(hue: float, sat: float) -> np.ndarray:
    if sat <= 1e-9:
        return np.zeros(3, dtype=np.float32)
    rgb = hsv_to_rgb(np.array(hue, dtype=np.float32), np.array(sat / 100.0, dtype=np.float32), np.array(1.0, dtype=np.float32))
    return (rgb - 0.5).astype(np.float32)


def apply_color_grading(rgb: np.ndarray, grading: Mapping[str, Any]) -> np.ndarray:
    src = _as_rgb(rgb)
    shadows = grading["shadows"]
    midtones = grading["midtones"]
    highlights = grading["highlights"]
    active = any(zone["sat"] > 1e-9 or abs(zone["lum"]) > 1e-9 for zone in (shadows, midtones, highlights))
    if not active:
        return src
    L = luma(src)
    sm, mm, hm = grading_masks(L, float(grading.get("balance", 0.0)), float(grading.get("blending", 50.0)))
    out = src.copy()

    # Lift: shadow tint and luminance.
    sh_tint = _wheel_tint(float(shadows["hue"]), float(shadows["sat"]))
    out = out + sm[..., None] * sh_tint * 0.42
    out = out + sm[..., None] * (float(shadows["lum"]) / 100.0) * 0.28

    # Gamma: midtone luminance reshapes contrast around the pivot; tint rides the mask.
    mid_lum = float(midtones["lum"]) / 100.0
    gamma = float(np.clip(1.0 - mid_lum * 0.55, 0.35, 2.4))
    curved = np.power(np.clip(out, 1e-6, 1.0), gamma)
    out = out * (1.0 - mm[..., None]) + curved * mm[..., None]
    out = out + mm[..., None] * _wheel_tint(float(midtones["hue"]), float(midtones["sat"])) * 0.36

    # Gain: highlight tint and luminance.
    gain = 1.0 + (float(highlights["lum"]) / 100.0) * 0.40
    out = out * (1.0 + hm[..., None] * (gain - 1.0))
    out = out + hm[..., None] * _wheel_tint(float(highlights["hue"]), float(highlights["sat"])) * 0.38
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def apply_vignette(rgb: np.ndarray, vignette: Mapping[str, float]) -> np.ndarray:
    src = _as_rgb(rgb)
    amount = float(vignette.get("amount", 0.0))
    if abs(amount) < 1e-9:
        return src
    height, width = src.shape[:2]
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    nx = np.zeros_like(xx) if width <= 1 else (xx / (width - 1) - 0.5) * 2.0
    ny = np.zeros_like(yy) if height <= 1 else (yy / (height - 1) - 0.5) * 2.0
    circular = np.sqrt(nx * nx + ny * ny)
    rectangular = np.maximum(np.abs(nx), np.abs(ny))
    mix = (float(vignette.get("roundness", 0.0)) + 100.0) / 200.0
    radius = rectangular * (1.0 - mix) + circular * mix
    peak = float(np.max(radius)) if radius.size else 1.0
    radius = radius / max(peak, 1e-6)
    midpoint = float(vignette.get("midpoint", 50.0)) / 100.0
    feather = max(float(vignette.get("feather", 50.0)) / 100.0, 0.02)
    inner = np.clip(midpoint * 0.92, 0.0, 0.98)
    outer = np.clip(inner + feather * 0.85, inner + 0.02, 1.15)
    mask = _smoothstep(inner, outer, radius)
    strength = amount / 100.0
    if strength > 0:
        out = src * (1.0 - strength * mask[..., None])
    else:
        out = src + (1.0 - src) * (-strength) * mask[..., None]
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def _resize_plane(src: np.ndarray, out_h: int, out_w: int) -> np.ndarray:
    in_h, in_w = src.shape
    if in_h == out_h and in_w == out_w:
        return src.astype(np.float32)
    ys = (np.arange(out_h, dtype=np.float32) + 0.5) * in_h / out_h - 0.5
    xs = (np.arange(out_w, dtype=np.float32) + 0.5) * in_w / out_w - 0.5
    y0 = np.floor(ys).astype(np.int32)
    x0 = np.floor(xs).astype(np.int32)
    y1 = np.clip(y0 + 1, 0, in_h - 1)
    x1 = np.clip(x0 + 1, 0, in_w - 1)
    y0 = np.clip(y0, 0, in_h - 1)
    x0 = np.clip(x0, 0, in_w - 1)
    wy = np.clip(ys - y0, 0.0, 1.0)[:, None]
    wx = np.clip(xs - x0, 0.0, 1.0)[None, :]
    Ia = src[y0[:, None], x0[None, :]]
    Ib = src[y0[:, None], x1[None, :]]
    Ic = src[y1[:, None], x0[None, :]]
    Id = src[y1[:, None], x1[None, :]]
    top = Ia * (1.0 - wx) + Ib * wx
    bot = Ic * (1.0 - wx) + Id * wx
    return (top * (1.0 - wy) + bot * wy).astype(np.float32)


def apply_grain(rgb: np.ndarray, grain: Mapping[str, float]) -> np.ndarray:
    src = _as_rgb(rgb)
    amount = float(grain.get("amount", 0.0))
    if amount <= 1e-9:
        return src
    height, width = src.shape[:2]
    seed = int(grain.get("seed", 1)) or 1
    rng = np.random.default_rng(seed)
    size = float(grain.get("size", 25.0))
    roughness = float(grain.get("roughness", 50.0)) / 100.0
    long_side = max(height, width, 1)
    # Scale grain cells with resolution so a thumbnail and a full export share the same pattern.
    cell = max(1.0, (0.55 + (size / 100.0) * 5.4) * (long_side / 2048.0) * 2.15)
    grid_h = max(1, int(round(height / cell)))
    grid_w = max(1, int(round(width / cell)))
    coarse = rng.standard_normal((grid_h, grid_w)).astype(np.float32)
    fine = rng.standard_normal((height, width)).astype(np.float32)
    up = _resize_plane(coarse, height, width)
    mixed = up * (0.30 + 0.70 * (1.0 - roughness)) + fine * (0.18 + 0.82 * roughness)
    mixed = mixed / max(float(np.std(mixed)), 1e-5)
    level = luma(src)
    mid = 1.0 - np.abs(level - 0.5) * 1.4
    strength = (amount / 100.0) * 0.16
    out = src + mixed[..., None] * strength * np.clip(mid, 0.25, 1.0)[..., None]
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def apply_color_pipeline(rgb: np.ndarray, settings: Mapping[str, Any] | None, photo_id: str | None = None) -> np.ndarray:
    src = _as_rgb(rgb)
    clean = normalize_settings(settings, photo_id)
    if settings_are_identity(clean):
        return src
    # Hue weights have eight planes per pixel. Bound working memory on full RAWs.
    out = np.empty_like(src)
    rows = max(1, 262144 // max(1, src.shape[1]))
    for start in range(0, len(src), rows):
        tile = slice(start, start + rows)
        out[tile] = apply_color_grading(apply_hsl(src[tile], clean["hsl"]), clean["grading"])
    out = apply_vignette(out, clean["vignette"])
    out = apply_grain(out, clean["grain"])
    out = np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=0.0)
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def rgb_to_jpeg_bytes(rgb: np.ndarray, quality: int = 90) -> bytes:
    encoded = np.clip(_as_rgb(rgb), 0.0, 1.0)
    pixels = (encoded * 255.0 + 0.5).astype(np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(pixels, mode="RGB").save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue()


def load_rgb_from_path(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        rgb = image.convert("RGB")
        return (np.asarray(rgb, dtype=np.float32) / 255.0).astype(np.float32)


def sidecar_path(root: Path, shoot_id: str, photo_id: str) -> Path:
    folder = Path(root) / "color" / str(shoot_id)
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{photo_id}.json"


def load_sidecar(root: Path, shoot_id: str, photo_id: str) -> dict[str, Any]:
    path = sidecar_path(root, shoot_id, photo_id)
    if not path.is_file():
        return default_settings(photo_id)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_settings(photo_id)
    return normalize_settings(payload, photo_id)


def save_sidecar(root: Path, shoot_id: str, photo_id: str, settings: Mapping[str, Any]) -> dict[str, Any]:
    clean = normalize_settings(settings, photo_id)
    path = sidecar_path(root, shoot_id, photo_id)
    from aos_photo.snapshots import atomic_write_json
    atomic_write_json(path, clean)
    return clean


def reset_shoot_sidecars(root: Path, shoot_id: str) -> int:
    folder = Path(root) / "color" / str(shoot_id)
    if not folder.is_dir():
        return 0
    count = 0
    for path in folder.glob("*.json"):
        path.unlink()
        count += 1
    return count


def settings_to_xmp_tags(settings: Mapping[str, Any] | None, photo_id: str | None = None) -> dict[str, str]:
    clean = normalize_settings(settings, photo_id)
    tags: dict[str, str] = {}
    for name in HSL_CHANNELS:
        row = clean["hsl"][name]
        tags[f"HueAdjustment{name}"] = str(int(round(row["hue"])))
        tags[f"SaturationAdjustment{name}"] = str(int(round(row["sat"])))
        tags[f"LuminanceAdjustment{name}"] = str(int(round(row["lum"])))
    shadows = clean["grading"]["shadows"]
    highlights = clean["grading"]["highlights"]
    midtones = clean["grading"]["midtones"]
    tags["SplitToningShadowHue"] = str(int(round(shadows["hue"])))
    tags["SplitToningShadowSaturation"] = str(int(round(shadows["sat"])))
    tags["ColorGradeShadowLum"] = str(int(round(shadows["lum"])))
    tags["SplitToningHighlightHue"] = str(int(round(highlights["hue"])))
    tags["SplitToningHighlightSaturation"] = str(int(round(highlights["sat"])))
    tags["ColorGradeHighlightLum"] = str(int(round(highlights["lum"])))
    tags["ColorGradeMidtoneHue"] = str(int(round(midtones["hue"])))
    tags["ColorGradeMidtoneSat"] = str(int(round(midtones["sat"])))
    tags["ColorGradeMidtoneLum"] = str(int(round(midtones["lum"])))
    tags["SplitToningBalance"] = str(int(round(clean["grading"]["balance"])))
    tags["ColorGradeBlending"] = str(int(round(clean["grading"]["blending"])))
    tags["PostCropVignetteAmount"] = str(int(round(clean["vignette"]["amount"])))
    tags["PostCropVignetteMidpoint"] = str(int(round(clean["vignette"]["midpoint"])))
    tags["PostCropVignetteFeather"] = str(int(round(clean["vignette"]["feather"])))
    tags["PostCropVignetteRoundness"] = str(int(round(clean["vignette"]["roundness"])))
    tags["GrainAmount"] = str(int(round(clean["grain"]["amount"])))
    tags["GrainSize"] = str(int(round(clean["grain"]["size"])))
    tags["GrainFrequency"] = str(int(round(clean["grain"]["roughness"])))
    tags["GrainSeed"] = str(int(clean["grain"]["seed"]))
    return tags


def serialize_color_xmp(settings: Mapping[str, Any] | None, photo_id: str | None = None) -> str:
    tags = settings_to_xmp_tags(settings, photo_id)
    attrs = "\n".join(f'    crs:{name}="{value}"' for name, value in tags.items())
    return (
        '<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        '  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        f'    <rdf:Description xmlns:crs="{CRS_NS}"\n'
        f"{attrs}/>\n"
        "  </rdf:RDF>\n"
        "</x:xmpmeta>\n"
        '<?xpacket end="w"?>\n'
    )


def parse_color_xmp(text: str, photo_id: str | None = None) -> dict[str, Any]:
    found: dict[str, str] = {}
    for match in re.finditer(r'crs:([A-Za-z][A-Za-z0-9]+)="([^"]*)"', text or ""):
        found[match.group(1)] = match.group(2)
    if not found:
        for match in _CRS_ATTR.finditer(text or ""):
            found[match.group(1)] = match.group(2) if match.group(2) is not None else (match.group(3) or "")
    return xmp_tags_to_settings(found, photo_id)


def xmp_tags_to_settings(tags: Mapping[str, Any] | None, photo_id: str | None = None) -> dict[str, Any]:
    tags = tags or {}
    settings = default_settings(photo_id)
    for name in HSL_CHANNELS:
        settings["hsl"][name] = {
            "hue": _clamp(tags.get(f"HueAdjustment{name}"), -100, 100, 0),
            "sat": _clamp(tags.get(f"SaturationAdjustment{name}"), -100, 100, 0),
            "lum": _clamp(tags.get(f"LuminanceAdjustment{name}"), -100, 100, 0),
        }
    settings["grading"]["shadows"] = {
        "hue": _finite(tags.get("SplitToningShadowHue"), 0.0) % 360.0,
        "sat": _clamp(tags.get("SplitToningShadowSaturation"), 0, 100, 0),
        "lum": _clamp(tags.get("ColorGradeShadowLum"), -100, 100, 0),
    }
    settings["grading"]["highlights"] = {
        "hue": _finite(tags.get("SplitToningHighlightHue"), 0.0) % 360.0,
        "sat": _clamp(tags.get("SplitToningHighlightSaturation"), 0, 100, 0),
        "lum": _clamp(tags.get("ColorGradeHighlightLum"), -100, 100, 0),
    }
    settings["grading"]["midtones"] = {
        "hue": _finite(tags.get("ColorGradeMidtoneHue"), 0.0) % 360.0,
        "sat": _clamp(tags.get("ColorGradeMidtoneSat"), 0, 100, 0),
        "lum": _clamp(tags.get("ColorGradeMidtoneLum"), -100, 100, 0),
    }
    settings["grading"]["balance"] = _clamp(tags.get("SplitToningBalance"), -100, 100, 0)
    settings["grading"]["blending"] = _clamp(tags.get("ColorGradeBlending"), 0, 100, 50)
    settings["vignette"] = {
        "amount": _clamp(tags.get("PostCropVignetteAmount"), -100, 100, 0),
        "midpoint": _clamp(tags.get("PostCropVignetteMidpoint"), 0, 100, 50),
        "feather": _clamp(tags.get("PostCropVignetteFeather"), 0, 100, 50),
        "roundness": _clamp(tags.get("PostCropVignetteRoundness"), -100, 100, 0),
    }
    seed = tags.get("GrainSeed")
    settings["grain"] = {
        "amount": _clamp(tags.get("GrainAmount"), 0, 100, 0),
        "size": _clamp(tags.get("GrainSize"), 0, 100, 25),
        "roughness": _clamp(tags.get("GrainFrequency"), 0, 100, 50),
        "seed": int(_clamp(seed, 1, 2_147_483_647, seed_for_photo(photo_id))),
    }
    return settings


def source_preview_path(engine: Any, photo_id: str) -> Path | None:
    """Pick an existing developed JPEG or preview. Never writes a RAW."""
    pred = engine.review_prediction(photo_id) if hasattr(engine, "review_prediction") else None
    if pred and not pred.get("after_path") and (engine.get_frame(photo_id) or {}).get("blink_patch"):
        return None
    candidates: list[str | None] = []
    if pred:
        if pred.get("after_path"):
            base = Path(pred["after_path"]).with_name(f"{photo_id}-ungraded.jpg")
            if base.is_file():
                return base
            if Path(pred["after_path"]).is_file():
                return Path(pred["after_path"])
        candidates.append(pred.get("after_path"))
        candidates.append(pred.get("before_path"))
    if hasattr(engine, "full_preview"):
        candidates.append(engine.full_preview(photo_id))
    if hasattr(engine, "screen_preview"):
        candidates.append(engine.screen_preview(photo_id))
    frame = engine.get_frame(photo_id) if hasattr(engine, "get_frame") else None
    if frame:
        candidates.append(frame.get("preview_path"))
    for item in candidates:
        if item and Path(item).is_file():
            return Path(item)
    return None


def render_color_preview(engine: Any, photo_id: str, settings: Mapping[str, Any] | None) -> bytes:
    path = source_preview_path(engine, photo_id)
    if path is None:
        raise FileNotFoundError("Preview isn't available.")
    rgb = load_rgb_from_path(path)
    graded = apply_color_pipeline(rgb, settings, photo_id)
    return rgb_to_jpeg_bytes(graded, quality=90)


def clone_settings(settings: Mapping[str, Any]) -> dict[str, Any]:
    return deepcopy(normalize_settings(settings))
