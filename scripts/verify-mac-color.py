"""Compare a 17-level Display P3 RGB cube with the Mac ColorSync reference."""
import argparse
import io
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageCms
import tifffile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.raw_decode import load_display_image, jpeg_linear
from aos_engine import display_p3
from aos_engine.basecurve import apply_base_render
from aos_engine.pipeline import save_tiff, srgb_to_linear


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
        if delta.max() > 2:
            raise ValueError("P3 to sRGB diverged from ColorSync")

    source = root / "srgb.png"
    Image.fromarray(pixels).save(source, icc_profile=(profiles / "sRGB Profile.icc").read_bytes())
    subprocess.run(["/usr/bin/sips", "-s", "format", "tiff", "--matchTo", profiles / "Display P3.icc",
                    source, "--out", reference], check=True, stdout=subprocess.DEVNULL)
    linear = jpeg_linear(pixels) @ display_p3.from_srgb().T
    save_tiff(apply_base_render(linear, "JPEG"), output, profile=display_p3.profile_bytes())
    with Image.open(reference) as ref, tifffile.TiffFile(output) as tif:
        data = tif.asarray()
        if data.dtype != np.uint16 or tif.pages[0].tags[34675].value != display_p3.profile_bytes():
            raise ValueError("Expected 16-bit Display P3 TIFF")
        delta = np.abs(data / 257 - np.asarray(ref.convert("RGB"), dtype=float)).max(axis=2)
        print("sRGB to P3 swatches", delta.size, "8-bit errors p50, p95, p99, max",
              np.percentile(delta, [50, 95, 99, 100]).round(3))
        if delta.max() > 2:
            raise ValueError("sRGB to P3 diverged from ColorSync")


def compare_raw_pair(standard, wide, inverse):
    """Compare at 16-bit precision before the 8-bit display conversion."""
    worst = 0.
    outside = over_two = 0
    for top in range(0, len(wide), 128):
        tile = slice(top, top+128)
        band = wide[tile].astype(np.float32) / 65535
        rgb = srgb_to_linear(band) @ inverse.T
        outside += int(((rgb < -.002) | (rgb > 1.002)).any(axis=2).sum())
        projected = apply_base_render(np.clip(rgb, 0, 1), "JPEG")
        diff = np.abs(projected - standard[tile].astype(np.float32)/65535) * 255
        worst = max(worst, float(diff.max()))
        over_two += int((diff.max(axis=2) > 2).sum())
    total = wide.size // 3
    print("16-bit projected max in 8-bit levels", round(worst, 4), "over two", over_two,
          "outside sRGB", outside, "of", total, flush=True)
    # Public fixtures with known out-of-gamut pixels only. Reject both visible divergence and collapsing
    # the wider TIFF to an sRGB image in a P3 container.
    if not outside or over_two:
        raise ValueError("Wide RAW delivery lost gamut or diverged from the archive")


def check_delivery(folder, *, raw=False):
    """Check a fresh, full-resolution archive + display-p3 delivery with matching stems."""
    profiles = {"archive": "srgb", "display-p3": "display p3"}
    normal, wide = [sorted((folder / preset).glob("*.tif")) for preset in profiles]
    if not normal or [p.name for p in normal] != [p.name for p in wide]:
        raise ValueError("Expected matching TIFFs in archive and display-p3 subfolders")
    inverse = np.linalg.inv(display_p3.from_srgb())
    for i, pair in enumerate(zip(normal, wide), 1):
        shape = None
        for preset, path in zip(profiles, pair):
            with tifffile.TiffFile(path) as tif:
                page = tif.pages[0]
                icc = page.tags[34675].value
                name = ImageCms.getProfileName(ImageCms.ImageCmsProfile(io.BytesIO(icc))).strip().lower()
                if (profiles[preset] not in name or page.dtype != np.uint16 or len(page.shape) != 3
                        or page.shape[2] != 3 or (shape is not None and page.shape != shape)):
                    raise ValueError(f"Pair {i} has the wrong profile, bit depth or dimensions")
                shape = page.shape
                if raw and preset == "archive":
                    standard = page.asarray()
                if preset == "display-p3":
                    if icc != display_p3.profile_bytes():
                        raise ValueError(f"Pair {i} differs from the installed Display P3 profile")
                    pixels = page.asarray()
                    if raw:
                        compare_raw_pair(standard, pixels, inverse)
                        del standard, pixels
                        continue
                    outside = 0
                    for top in range(0, len(pixels), 128):
                        band = pixels[top:top+128].astype(np.float32) / 65535
                        rgb = srgb_to_linear(band) @ inverse.T
                        outside += int(((rgb < -.002) | (rgb > 1.002)).any(axis=2).sum())
                    print("pair", i, "pixels outside sRGB", outside, "of", pixels.size // 3)
                    del pixels


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delivery", type=Path, help="Check matching sRGB and Display P3 TIFFs")
    parser.add_argument("--raw-check", action="store_true", help="Enforce public RAW projection and gamut checks")
    args = parser.parse_args()
    if args.raw_check and not args.delivery:
        parser.error("--raw-check needs --delivery")
    with tempfile.TemporaryDirectory(prefix="aos-colorsync-") as tmp:
        verify(Path(tmp))
    if args.delivery:
        check_delivery(args.delivery, raw=args.raw_check)
