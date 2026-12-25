"""sRGB tagging on the JPEG the export pipeline writes."""

from pathlib import Path

import numpy as np
from PIL import Image

from aos_engine.pipeline import save_jpeg, srgb_icc


def test_save_jpeg_is_srgb_quality_90(tmp_path: Path):
    linear = np.full((40, 80, 3), 0.25, dtype=np.float32)
    dest = tmp_path / "frame.jpg"
    save_jpeg(linear, dest, quality=90)
    image = Image.open(dest)
    assert image.size == (80, 40)
    assert image.info.get("icc_profile")
    assert image.info["icc_profile"][:20] == srgb_icc()[:20]
