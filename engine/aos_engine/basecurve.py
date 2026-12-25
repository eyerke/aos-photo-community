"""Per-camera base curve fitted to Sony's in-camera JPEG.

The fit is lift plus a shared monotonic LUT. There is no 3x3 color matrix.
Unknown cameras use the ILCE-7M3 curve.

Decode that the curve was fit against (see ``scripts/fit_basecurve.py``):

    raw.postprocess(use_camera_wb=True, user_sat=15360, user_black=512,
                    gamma=(1, 1), no_auto_bright=True, output_bps=16,
                    output_color=sRGB, half_size=..., user_flip=0,
                    demosaic_algorithm=LINEAR)
    lin = rgb.astype(float32) / 65535

    out = clip(interp(log2(max(lin * 2**baseline_ev, 2**-14)),
                      lut_x_log2_linear, lut), 0, 1)

``out`` is sRGB-encoded (the JPEG code value), not a gamma-2.2 encode.
The 4096-entry CSV is ``apply_curve(x)`` without the EV lift.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

FALLBACK_CAMERA = "ILCE-7M3"
_CURVE_DIR = Path(__file__).resolve().parent / "basecurves"
_FLOOR = np.float32(2.0**-14)

# Friendly names that show up in the UI and in older notes.
_ALIASES = {
    "ilce-7m3": "ILCE-7M3",
    "ilce-7rm2": "ILCE-7RM2",
    "a7 iii": "ILCE-7M3",
    "a7iii": "ILCE-7M3",
    "sony a7 iii": "ILCE-7M3",
    "a7r ii": "ILCE-7RM2",
    "a7rii": "ILCE-7RM2",
    "sony a7r ii": "ILCE-7RM2",
}


def canonical_camera(camera: str | None) -> str:
    text = (camera or "").strip()
    if not text:
        return FALLBACK_CAMERA
    key = text.lower()
    if key in _ALIASES:
        return _ALIASES[key]
    path = _CURVE_DIR / f"basecurve_{text}.json"
    if path.exists():
        return text
    return FALLBACK_CAMERA


@lru_cache(maxsize=8)
def load_curve(camera: str) -> dict:
    """JSON curve for a canonical model name. Missing files fall back to the A7 III."""
    name = camera if (_CURVE_DIR / f"basecurve_{camera}.json").exists() else FALLBACK_CAMERA
    path = _CURVE_DIR / f"basecurve_{name}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    lut = np.asarray(payload["lut"], dtype=np.float64)
    xs = np.asarray(payload["lut_x_log2_linear"], dtype=np.float64)
    if lut.shape != xs.shape or lut.size < 2:
        raise RuntimeError(f"base curve {path.name} has a mismatched LUT")
    if float(np.min(np.diff(xs))) <= 0:
        raise RuntimeError(f"base curve {path.name} x axis is not increasing")
    return {
        "camera": str(payload.get("camera") or name),
        "requested": camera,
        "fallback": name != camera,
        "baseline_ev": float(payload["baseline_ev"]),
        "ccm": None,
        "lut": lut,
        "xs": xs,
        "path": str(path),
    }


def curve_for(camera: str | None) -> dict:
    return load_curve(canonical_camera(camera))


def apply_log_lut(linear: np.ndarray, xs: np.ndarray, lut: np.ndarray) -> np.ndarray:
    """Interpolate the log2-domain LUT. Output is sRGB-encoded, not clipped."""
    flat = np.asarray(linear, dtype=np.float32).reshape(-1)
    lx = np.log2(np.maximum(flat, _FLOOR))
    encoded = np.interp(lx, xs, lut).astype(np.float32)
    return encoded.reshape(np.asarray(linear).shape)


def apply_base_render(linear: np.ndarray, camera: str | None = None) -> np.ndarray:
    """Baseline EV, then the fitted curve. No color matrix.

    ``linear`` is scene-linear sRGB with camera white balance already applied.
    The return value is sRGB-encoded in 0..1, the same domain as the camera JPEG.
    """
    if camera == "JPEG":
        # Camera tone and WB are already baked in. Invert only the sRGB EOTF.
        x = np.maximum(linear, 0)
        return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055).astype(np.float32)
    curve = curve_for(camera)
    lifted = np.maximum(linear.astype(np.float32), 0) * np.float32(2.0 ** curve["baseline_ev"])
    encoded = apply_log_lut(lifted, curve["xs"], curve["lut"])
    return np.clip(encoded, 0, 1).astype(np.float32)


def base_curve_manifest() -> dict:
    cameras = {}
    for name in (FALLBACK_CAMERA, "ILCE-7RM2"):
        curve = load_curve(name)
        cameras[name] = {
            "baseline_ev": curve["baseline_ev"],
            "lut_entries": int(curve["lut"].size),
            "ccm": None,
        }
    return {
        "fallback_camera": FALLBACK_CAMERA,
        "ccm": False,
        "replaces": ["gamma-2.2", "adobe-color-stand-in", "highlight-shoulder"],
        "exposure_policy": (
            "The camera baseline EV is applied once, in linear, inside the base curve. "
            "Exposure2012 is the photographer's Lightroom slider and is applied once, in linear, on top of that lift. "
            "The baseline is not subtracted from the slider and is not written into XMP."
        ),
        "cameras": cameras,
    }
