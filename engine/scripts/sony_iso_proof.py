"""Local neutral Camera Raw comparison on isolated, sidecar-free Sony RAW copies.

Run with python -m scripts.sony_iso_proof --camera-raw COPY.ARW ...
Requires idle Photoshop on macOS. Prints anonymous JSON lines. Never writes a
catalog, profile or sidecar beside the input. No application renderer imports this.
"""

import argparse
import json
import math
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image

from aos_engine import pipeline, raw_decode, studio_proof_regions, xmp
from aos_engine import studio_camera_raw as adobe
from aos_engine import studio_color_proof as color
from aos_engine import studio_transfer_light as light


def settings(tags):
    camera, iso, orientation = (
        raw_decode._pick(tags, key) for key in ("Model", "ISO", "Orientation")
    )
    if (
        camera not in ("ILCE-7M3", "ILCE-7RM2")
        or type(iso) is not int
        or not (iso in (50, 64, 80) or 100 <= iso <= 102400)
        or type(orientation) is not int
        or orientation not in (1, 3, 6, 8)
    ):
        raise ValueError("Unsupported metadata")
    neutral = dict.fromkeys(
        [
            "Exposure2012",
            "Shadows2012",
            "Highlights2012",
            "Whites2012",
            "Blacks2012",
            "Contrast2012",
            "Texture",
            "Clarity2012",
            "Vibrance",
            "Saturation",
        ],
        0,
    )
    packet = xmp.render_xmp(
        dict(neutral, Orientation=orientation, WhiteBalance="As Shot"), {}, "", ""
    )
    return camera, iso, min(0.0, math.log2(iso / 100)), packet


def measure(current, trial, reference):
    # Compare the same pixels. Never re-select faces or midtones for the trial.
    images = (reference, current, trial)
    ratio = current.width / current.height
    if any(abs(im.width / im.height / ratio - 1) > 0.015 for im in images):
        return {"aligned": False}
    size = tuple(round(384 * d / max(current.size)) for d in current.size)
    planes = [color._lab(im.resize(size, Image.Resampling.BOX)) for im in images]
    if not (method := color.registration(planes)):
        return {"aligned": False}
    mask = np.logical_and.reduce([(p[..., 0] > 12) & (p[..., 0] < 92) for p in planes])
    chroma = color._distance(planes, mask) if mask.mean() >= 0.25 else [None, None]
    regions = studio_proof_regions.regions(current)
    result = {
        "aligned": True,
        "registration": method,
        "midPercent": round(100 * float(mask.mean()), 1),
        "detected": None if regions is None else len(regions),
    }
    for im, key, ab in zip((current, trial), ("current", "trial"), chroma):
        result[key] = {
            **light.describe(im, reference, regions),
            "ab": None if ab is None else round(ab, 2),
        }
    return result


def run(path, *, inspect=None, full_stop=False):
    start = time.monotonic()
    if path.suffix.lower() != ".arw":
        raise ValueError("Expected Sony RAW")
    stamp = adobe.revision(path)
    camera, iso, ev, packet = settings(raw_decode.read_exif(path))
    if full_stop and ev < 0:
        ev = -1.0
    linear = raw_decode.render_linear(path, 1400)

    def preview(value):
        rgb = pipeline.apply_develop(linear, {"Exposure2012": value}, camera=camera)
        return Image.fromarray(pipeline.linear_to_uint8(rgb))

    current = preview(0)
    trial = preview(ev) if ev else current
    reference = adobe.render_one(path, stamp, packet)
    result = measure(current, trial, reference)
    if adobe.revision(path) != stamp:
        raise ValueError("Source changed")
    if inspect:
        inspect(current, trial, reference)
    return {
        "camera": camera,
        "iso": iso,
        "trialEV": round(ev, 4),
        "seconds": round(time.monotonic() - start, 2),
        **result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera-raw", action="store_true", required=True)
    parser.add_argument(
        "--full-stop",
        action="store_true",
        help="Test -1 EV instead of log2(ISO/100) below 100. ISO 100+ stays unchanged.",
    )
    parser.add_argument("copies", type=Path, nargs="+")
    args = parser.parse_args()
    failed = False
    for i, path in enumerate(args.copies, 1):
        try:
            result = run(path, full_stop=args.full_stop)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
            result = {"error": type(exc).__name__}
        print(json.dumps({"sample": i, **result}, allow_nan=False), flush=True)
        failed |= not result.get("aligned", False)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
