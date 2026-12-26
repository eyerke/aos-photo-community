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


def render_full(path: Path) -> np.ndarray:
    """Full-resolution linear P3. Convert before any sRGB gamut clipping."""
    from aos_engine.raw_decode import JPEG_SUFFIXES, _render_rawpy, jpeg_linear

    if path.suffix.lower() not in JPEG_SUFFIXES:
        return _render_rawpy(path, half_size=False, output_matrix=from_srgb())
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
