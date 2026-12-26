"""Compare a 17-level Display P3 RGB cube with the Mac ColorSync reference."""
import io
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageCms
import tifffile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.raw_decode import load_display_image
from aos_engine.pipeline import save_tiff


def verify(root):
    profiles = Path("/System/Library/ColorSync/Profiles")
    values = np.linspace(0, 255, 17).round().astype(np.uint8)
    pixels = np.stack(np.meshgrid(values, values, values, indexing="ij"), axis=-1).reshape(17, 289, 3)
    source, reference, output = root / "p3.png", root / "reference.tif", root / "print.tif"
    Image.fromarray(pixels).save(source, icc_profile=(profiles / "Display P3.icc").read_bytes())
    subprocess.run(["/usr/bin/sips", "-s", "format", "tiff", "--matchTo", profiles / "sRGB Profile.icc", source, "--out", reference],
                   check=True, stdout=subprocess.DEVNULL)
    save_tiff(np.asarray(load_display_image(source), dtype=float) / 255, output)
    with Image.open(reference) as ref, tifffile.TiffFile(output) as tif:
        data = tif.asarray()
        if data.dtype != np.uint16 or data.shape != pixels.shape:
            raise ValueError("Expected 16-bit RGB TIFF with unchanged dimensions")
        for profile in (ref.info["icc_profile"], tif.pages[0].tags[34675].value):
            if "srgb" not in ImageCms.getProfileName(ImageCms.ImageCmsProfile(io.BytesIO(profile))).lower():
                raise ValueError("Missing sRGB profile")
        delta = np.abs(data / 257 - np.asarray(ref.convert("RGB"), dtype=float)).max(axis=2)
        print("swatches", delta.size, "max-channel error in 8-bit levels",
              "median, p95, p99, max", np.percentile(delta, [50, 95, 99, 100]).round(3))
        print("swatches above two levels", np.count_nonzero(delta > 2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="aos-colorsync-") as tmp:
        verify(Path(tmp))
