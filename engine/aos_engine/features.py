"""Per-frame feature vector for the style head. §8.2, scaled for the stand-in ONNX model.

Names are stable. Index 0 is mean luma so a darker frame draws a higher exposure residual.
"""

from __future__ import annotations

import math

import numpy as np
from PIL import Image

FEATURE_NAMES = [
    "mean_luma",
    "p5",
    "p50",
    "p95",
    "clip_hi",
    "clip_lo",
    "saturation",
    "sharpness",
    "rg",
    "bg",
    "ev100",
    "log_iso",
    "ashot_mired_norm",
    "bit12",
    "compressed",
    "scene_contrast",
]


def as_shot_temp_tint(wb_rggb: list[float]) -> tuple[float, float]:
    """Approximate As Shot Temp/Tint from WB_RGGBLevels.

    §8.6.1 (empirical per-body polynomial) is pending measurement. This is a
    documented stand-in: daylight-ish multipliers land near 5200-6200 K, which
    is the right neighborhood for the EY per-body medians, not Adobe's matrix.
    """
    if len(wb_rggb) < 4:
        return 5500.0, 0.0
    red, green1, green2, blue = wb_rggb[:4]
    green = max(1.0, (green1 + green2) / 2.0)
    rg = red / green
    bg = blue / green
    # A7 III sample 2272/1024/1024/1800 -> rg 2.22, bg 1.76
    # A7R II sample 2640/1024/1024/1484 -> rg 2.58, bg 1.45 (spec §8.6.2)
    mired = 175.0 + (rg - 2.2) * 35.0 - (bg - 1.6) * 25.0
    mired = float(np.clip(mired, 40.0, 400.0))
    kelvin = 1_000_000.0 / mired
    tint = float(np.clip((rg - bg) * 3.0, -40.0, 40.0))
    return float(kelvin), tint


def catalog_exposure_to_physical(aperture, shutter) -> tuple[float | None, float | None]:
    """Lightroom's harvested EXIF stores APEX, not f-number and seconds.

    Av = log2(N²). Tv = log2(1/t). In this drop every shutter is Tv
    (about 2.3 to 13, which is 1/5s through 1/8000) and every aperture is Av
    (0.97 is f/1.4, 2.275 is f/2.2). Passing those numbers to ev100 as if
    they were f-number and seconds makes the exposure features disagree
    with a raw file's EXIF, and the full-refit brain then runs hot.
    """
    f_number = None
    seconds = None
    if aperture not in (None, ""):
        try:
            av = float(aperture)
        except (TypeError, ValueError):
            av = None
        if av is not None and av > 0:
            f_number = float(2.0 ** (av / 2.0))
    if shutter not in (None, ""):
        try:
            tv = float(shutter)
        except (TypeError, ValueError):
            tv = None
        if tv is not None:
            seconds = float(2.0 ** (-tv))
    return f_number, seconds


def ev100(aperture: float | None, shutter: str | None, iso: int | None) -> float:
    """EV100 = log2(N²/t) − log2(ISO/100). §8.2."""
    try:
        n = float(aperture or 0)
        t = float(shutter or 0)
        iso_v = float(iso or 0)
    except ValueError:
        return 0.0
    if n <= 0 or t <= 0 or iso_v <= 0:
        return 0.0
    return math.log2((n * n) / t) - math.log2(iso_v / 100.0)


def _laplacian_var(luma: np.ndarray) -> float:
    # 3x3 Laplacian without a scipy dependency.
    center = luma[1:-1, 1:-1]
    lap = (
        luma[:-2, 1:-1]
        + luma[2:, 1:-1]
        + luma[1:-1, :-2]
        + luma[1:-1, 2:]
        - 4.0 * center
    )
    return float(lap.var())


def features_from_preview(preview_path: str, meta: dict) -> np.ndarray:
    image = np.asarray(Image.open(preview_path).convert("RGB")).astype(np.float32) / 255.0
    # The embedded JPEG is display-referred. Treat it as a gamma image for stats.
    luma = 0.2126 * image[..., 0] + 0.7152 * image[..., 1] + 0.0722 * image[..., 2]
    mean = float(luma.mean())
    p5, p50, p95 = [float(v) for v in np.percentile(luma, [5, 50, 95])]
    clip_hi = float(meta.get("clip_hi") if meta.get("clip_hi") is not None else np.mean(luma > 0.98))
    clip_lo = float(meta.get("clip_lo") if meta.get("clip_lo") is not None else np.mean(luma < 0.02))
    mx = image.max(axis=2)
    mn = image.min(axis=2)
    sat = float(np.mean((mx - mn) / np.maximum(mx, 1e-4)))
    sharp = _laplacian_var(luma[::2, ::2])
    sharp_n = float(np.clip(sharp / 400.0, 0, 3))
    rg = float(image[..., 0].mean() / max(1e-4, image[..., 1].mean()))
    bg = float(image[..., 2].mean() / max(1e-4, image[..., 1].mean()))
    ev = ev100(meta.get("aperture"), meta.get("shutter"), meta.get("iso"))
    log_iso = math.log2(float(meta.get("iso") or 100))
    temp = float(meta.get("as_shot_temp") or 5500)
    mired_norm = (1_000_000.0 / temp) / 400.0
    bit12 = 1.0 if int(meta.get("bit_depth") or 14) == 12 else 0.0
    compressed = 1.0 if meta.get("compressed") else 0.0
    scene_contrast = float(np.clip((p95 - p5) * 2.0, 0, 3))
    return np.array(
        [
            mean,
            p5,
            p50,
            p95,
            clip_hi,
            clip_lo,
            sat,
            sharp_n,
            rg,
            bg,
            ev / 15.0,
            log_iso / 12.0,
            mired_norm,
            bit12,
            compressed,
            scene_contrast,
        ],
        dtype=np.float32,
    )


# Neutral base-render stats. Zeros when the frame was not rendered.
# 8 luma bins, 5 zone fractions, 5 zone means, shadow and highlight
# fractions, per-channel mean/median/std, scene contrast, saturation, rg, bg,
# and a presence flag.
BASE_RENDER_STATS = 34


def base_render_stats(encoded: np.ndarray | None) -> np.ndarray:
    """Histogram, zones, and color of the neutral base render.

    ``encoded`` is sRGB 0..1 from the fitted curve at Exposure 0 and as-shot
    white balance. A missing render is zeros, and the last value is 0.
    ISO and shutter stay in the metadata block; they are known without a render.
    """
    out = np.zeros(BASE_RENDER_STATS, dtype=np.float32)
    if encoded is None:
        return out
    image = np.clip(np.asarray(encoded, dtype=np.float32), 0, 1)
    if image.ndim != 3 or image.shape[2] != 3 or image.size == 0:
        return out
    luma = 0.2126 * image[..., 0] + 0.7152 * image[..., 1] + 0.0722 * image[..., 2]
    hist, _edges = np.histogram(luma, bins=8, range=(0.0, 1.0))
    hist = hist.astype(np.float32) / np.float32(max(1, luma.size))
    edges = (0.0, 0.2, 0.4, 0.6, 0.8, 1.01)
    fractions = []
    means = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (luma >= lo) & (luma < hi)
        fractions.append(float(mask.mean()))
        means.append(float(luma[mask].mean()) if bool(mask.any()) else 0.0)
    channels = []
    for channel in range(3):
        plane = image[..., channel]
        channels.extend([float(plane.mean()), float(np.median(plane)), float(plane.std())])
    p5, p95 = (float(v) for v in np.percentile(luma, [5, 95]))
    peak = image.max(axis=2)
    floor = image.min(axis=2)
    saturation = float(np.mean((peak - floor) / np.maximum(peak, 1e-4)))
    rg = float(image[..., 0].mean() / max(1e-4, float(image[..., 1].mean())))
    bg = float(image[..., 2].mean() / max(1e-4, float(image[..., 1].mean())))
    values = [
        *hist.tolist(),
        *fractions,
        *means,
        float(np.mean(luma < 0.15)),
        float(np.mean(luma > 0.85)),
        *channels,
        p95 - p5,
        saturation,
        rg,
        bg,
        1.0,
    ]
    if len(values) != BASE_RENDER_STATS:
        raise RuntimeError(f"base render stats are {len(values)}, expected {BASE_RENDER_STATS}")
    return np.asarray(values, dtype=np.float32)


def sharpness_score(preview_path: str) -> float:
    """Laplacian variance on 8-bit preview pixels. The cull blur gate uses this scale."""
    image = np.asarray(Image.open(preview_path).convert("L")).astype(np.float32)
    return _laplacian_var(image[::2, ::2])
