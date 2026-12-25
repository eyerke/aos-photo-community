"""Core Image RAW render for macOS.

Opt-in render backend with AOS_RAW_BACKEND=ciraw when ``sys.platform == "darwin"`` and
``Quartz.CIRAWFilter`` imports. PyObjC (``pyobjc-framework-Quartz``) is an
optional extra, not a required dependency, so this Linux tree keeps rawpy.

Orientation checked against three Sony ARWs on Mac. Apple's
output image may already include a tone curve. ``apply_develop`` still runs
the fitted Sony curve on these pixels, which would double-tone if the
CIImage is display-referred. Neutral temperature and tint stay at the
file's as-shot values. Boost, local tone map, noise reduction, sharpness,
contrast, detail, and exposure are set to 0 when the filter exposes those
keys. The neutral Sony renders are brighter than the embedded JPEGs, so
LibRaw remains the calibrated default.

The culling focus check does not use this path. Bit depth, clip, and edge
risk still come from LibRaw's Bayer plane, and sharpness still reads the
preview JPEG.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

# Flip this only after a Mac run checks orientation, linearity, and ΔE.
NEEDS_MAC_VERIFICATION = True

_ZERO_KEYS = (
    "exposure",
    "boostAmount",
    "boostShadowAmount",
    "sharpnessAmount",
    "noiseReductionAmount",
    "noiseReductionContrastAmount",
    "noiseReductionDetailAmount",
    "noiseReductionSharpnessAmount",
    "luminanceNoiseReductionAmount",
    "colorNoiseReductionAmount",
    "contrastAmount",
    "detailAmount",
    "moireReductionAmount",
    "localToneMapAmount",
    "extendedDynamicRangeAmount",
)
_OFF_KEYS = ("draftModeEnabled", "lensCorrectionEnabled", "gamutMappingEnabled")



def ciraw_available() -> bool:
    """True only on macOS when PyObjC exports CIRAWFilter."""
    if sys.platform != "darwin" or os.environ.get("AOS_RAW_BACKEND") != "ciraw":
        return False
    try:
        import Quartz
    except ImportError:
        return False
    return hasattr(Quartz, "CIRAWFilter")


def render_backend() -> str:
    """``ciraw`` when the Mac gate is open, otherwise ``rawpy``."""
    return "ciraw" if ciraw_available() else "rawpy"


def render_ciraw(path: Path, *, full_resolution: bool, long_side: int | None) -> np.ndarray:
    """Decode one raw with CIRAWFilter. Float32 RGB, display orientation, ≥0.

    As-shot white balance is whatever neutralTemperature and neutralTint the
    file already carries. Those keys are not overwritten. The returned buffer
    is requested in extended linear sRGB. Whether that undoes Apple's photo
    tone curve, or only the encoding gamma, is the open Mac check.
    """
    if not ciraw_available():
        raise RuntimeError(
            "CIRAWFilter is the macOS render path and needs PyObjC "
            "(pyobjc-framework-Quartz). This process is not using it."
        )
    import Quartz
    from Foundation import NSURL

    url = NSURL.fileURLWithPath_(str(Path(path).resolve()))
    raw_filter = Quartz.CIRAWFilter.filterWithImageURL_(url)
    if raw_filter is None:
        raise RuntimeError(f"CIRAWFilter could not open {path}")
    keys = set(raw_filter.inputKeys() or [])
    for key in _ZERO_KEYS:
        if key in keys:
            raw_filter.setValue_forKey_(0.0, key)
    for key in _OFF_KEYS:
        if key in keys:
            raw_filter.setValue_forKey_(False, key)
    if "scaleFactor" in keys and not full_resolution and long_side:
        scale = _preview_scale(raw_filter, int(long_side))
        if scale is not None and scale < 0.999:
            raw_filter.setValue_forKey_(float(scale), "scaleFactor")
    image = raw_filter.outputImage()
    if image is None:
        raise RuntimeError(f"CIRAWFilter produced no image for {path}")
    rgb = _ciimage_to_rgb(image)
    if long_side is not None and max(rgb.shape[0], rgb.shape[1]) > int(long_side):
        from aos_engine.raw_decode import _resize_linear

        rgb = _resize_linear(rgb, int(long_side))
    return rgb


def _preview_scale(raw_filter, long_side: int) -> float | None:
    native = raw_filter.valueForKey_("nativeSize")
    if native is None:
        return None
    width = float(getattr(native, "width", 0) or 0)
    height = float(getattr(native, "height", 0) or 0)
    long_edge = max(width, height)
    if long_edge <= 1:
        return None
    return min(1.0, float(long_side) / long_edge)


def _linear_color_space():
    import Quartz

    for name in ("kCGColorSpaceExtendedLinearSRGB", "kCGColorSpaceLinearSRGB", "kCGColorSpaceSRGB"):
        constant = getattr(Quartz, name, None)
        if constant is None:
            continue
        space = Quartz.CGColorSpaceCreateWithName(constant)
        if space is not None:
            return space
    return None


def _ciimage_to_rgb(image) -> np.ndarray:
    import Quartz

    extent = image.extent()
    width = int(round(float(extent.size.width)))
    height = int(round(float(extent.size.height)))
    if width <= 0 or height <= 0:
        raise RuntimeError("CIRAWFilter image extent is empty")
    context = Quartz.CIContext.contextWithOptions_(None)
    bitmap = np.zeros((height, width, 4), dtype=np.float32)
    context.render_toBitmap_rowBytes_bounds_format_colorSpace_(
        image,
        bitmap,
        width * 16,
        extent,
        Quartz.kCIFormatRGBAf,
        _linear_color_space(),
    )
    # CIContext bitmap rows already match LibRaw display order on the Sony fixtures.
    rgb = np.ascontiguousarray(bitmap[:, :, :3])
    return np.maximum(rgb, 0.0)
