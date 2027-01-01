"""Display P3 print path. Read the installed profile, never bundle system ICC data."""
from __future__ import annotations

from functools import lru_cache
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps

PROFILE = Path("/System/Library/ColorSync/Profiles/Display P3.icc")


def profile_bytes() -> bytes:
    try:
        return PROFILE.read_bytes()
    except OSError as exc:
        raise ValueError("Display P3 needs the macOS Display P3 color profile.") from exc


@lru_cache(maxsize=2)
def _matrix(profile: bytes) -> np.ndarray:
    # Both ICC matrices map linear RGB to the same D50 connection space.
    def xyz(p):
        return np.column_stack((p.red_colorant[0], p.green_colorant[0], p.blue_colorant[0]))

    dest = ImageCms.ImageCmsProfile(io.BytesIO(profile)).profile
    matrix = np.linalg.solve(xyz(dest), xyz(ImageCms.createProfile("sRGB")))
    # Keep neutral values achromatic despite rounding in the ICC colorants.
    return (matrix / matrix.sum(axis=1, keepdims=True)).astype(np.float32)


def from_srgb() -> np.ndarray:
    return _matrix(profile_bytes())


def render_jpeg(path: Path) -> np.ndarray:
    """Full-resolution linear P3. Convert before any sRGB gamut clipping."""
    from aos_engine.raw_decode import jpeg_linear

    with Image.open(path) as source:
        embedded = source.info.get("icc_profile")
        image = ImageOps.exif_transpose(source)
        if not embedded:
            return jpeg_linear(np.asarray(image.convert("RGB"))) @ from_srgb().T
        target = profile_bytes()
        if embedded != target:
            try:
                image = ImageCms.profileToProfile(
                    image, ImageCms.ImageCmsProfile(io.BytesIO(embedded)),
                    ImageCms.ImageCmsProfile(io.BytesIO(target)), outputMode="RGB",
                )
            except (ImageCms.PyCMSError, ValueError, OSError) as exc:
                raise ValueError("Cannot convert this JPEG profile to Display P3.") from exc
        return jpeg_linear(np.asarray(image.convert("RGB")))

def raw_source(path: Path) -> np.ndarray:
    from aos_engine.raw_decode import _render_rawpy

    return _render_rawpy(path, half_size=False, retain_negative=True)


def raw_chroma(scene: np.ndarray, developed: np.ndarray, sliders: dict, temp: float, tint: float,
               *, camera: str | None = None) -> np.ndarray:
    """Reuse the decoded buffer for the fraction beyond each sRGB primary.

    A negative linear component is a real camera color outside sRGB. Store
    its magnitude relative to the brightest channel after white balance.
    This consumes scene in place and clips the developed buffer for masks.
    The positive, bounded result can follow the same crop and rotation.
    """
    from aos_engine import sony_white
    from aos_engine.pipeline import _finite_slider, _wb_gains, srgb_to_linear

    gains = _wb_gains(temp, _finite_slider(sliders, "Temperature", temp),
                      tint, _finite_slider(sliders, "Tint", tint))
    for top in range(0, len(scene), 128):
        band = scene[top:top+128]
        if sony_white.KEY in sliders:
            band[:] = sony_white.transform(band, sliders, camera)
        if band.min() < 0:
            band *= gains
            peak = np.maximum(np.maximum(band[..., 0], band[..., 1]), band[..., 2])
            np.divide(band, -np.maximum(peak, 1e-7)[..., None], out=band)
            np.clip(band, 0, 1, out=band)
        else:
            band.fill(0)
        # Contrast, clarity and saturation can also push colors outside
        # sRGB. Use the signed transfer function to recover that excess
        # without adding the same camera color twice.
        edit = developed[top:top+128]
        if edit.min() < 0:
            negative = (edit[..., 0] < 0) | (edit[..., 1] < 0) | (edit[..., 2] < 0)
            pixels = edit[negative]
            peak = srgb_to_linear(pixels.max(axis=1, keepdims=True))
            amount = srgb_to_linear(-pixels) / np.maximum(peak, 1e-7)
            band[negative] = np.maximum(band[negative], np.minimum(amount, 1))
            np.maximum(edit, 0, out=edit)
    return scene


def finish_raw(encoded: np.ndarray, excess: np.ndarray | None) -> np.ndarray:
    """Convert the finished sRGB edit to P3, retaining camera gamut at black.

    The camera LUT, local masks and creative grades all expect sRGB. Apply
    them once in that basis. Extend only channels at the dark end of the
    transfer function, fading to zero over one 8-bit code. Scale by
    remaining chroma so neutral edits and raised blacks stay intentional.
    Constrain the whole extension vector together at the P3 gamut boundary.
    """
    from aos_engine.basecurve import apply_base_render
    from aos_engine.pipeline import srgb_to_linear

    matrix = from_srgb().T
    for top in range(0, len(encoded), 128):
        band = encoded[top:top+128]
        linear = srgb_to_linear(band)
        wide = linear @ matrix
        if excess is not None:
            extra = excess[top:top+128]
            mask = (extra[..., 0] > 0) | (extra[..., 1] > 0) | (extra[..., 2] > 0)
            if mask.any():
                rgb = linear[mask]
                chroma = rgb.max(axis=1, keepdims=True) - rgb
                weight = np.maximum(1 - band[mask] * 255, 0)
                extension = (extra[mask] * chroma * weight) @ matrix
                base = wide[mask]
                scale = np.min(base / np.maximum(extension, 1e-12), axis=1, keepdims=True)
                wide[mask] = base - np.minimum(scale, 1) * extension
        band[:] = apply_base_render(np.clip(wide, 0, 1), "JPEG")
    return encoded
