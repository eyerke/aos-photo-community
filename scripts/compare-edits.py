"""Render matching XMP global controls through one decoder and tone pipeline."""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.features import as_shot_temp_tint
from aos_engine.pipeline import apply_develop, save_jpeg
from aos_engine.raw_decode import decode_metadata, render_linear
from aos_engine.xmp import NAMESPACES

KEYS = ("Temperature", "Tint", "Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012",
        "Whites2012", "Blacks2012", "Clarity2012", "Vibrance", "Saturation")


def controls(path):
    root = ET.parse(path)
    result = {}
    for desc in root.findall("./rdf:RDF/rdf:Description", NAMESPACES):
        for key in KEYS:
            tag = "{" + NAMESPACES["crs"] + "}" + key
            raw = desc.get(tag, desc.findtext(tag))
            if raw:
                result[key] = float(raw)
    if "Exposure2012" not in result or not all(np.isfinite(v) for v in result.values()):
        raise ValueError(f"Missing or invalid adjustments in {path.name}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("raws", "aos", "imagen", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    results = {}
    for path in sorted(args.raws.iterdir()):
        if path.suffix.lower() != ".arw":
            continue
        info = decode_metadata(path)
        temp, tint = as_shot_temp_tint(info.wb_rggb)
        linear = render_linear(path)
        pair = results[path.stem] = {}
        for label, directory in (("AOS", args.aos), ("Imagen", args.imagen)):
            sliders = controls(directory / (path.stem + ".xmp"))
            rgb = apply_develop(linear, sliders, temp, tint, camera=info.camera)
            save_jpeg(rgb, args.output / f"{path.stem}-{label}.jpg", quality=95)
            pair[label] = dict(sliders=sliders, mean_rgb=round(float(rgb.mean()), 4),
                               near_white_pct=round(float((rgb.min(2) >= .975).mean() * 100), 3))
    if not results:
        parser.error("No Sony RAW files found")
    (args.output / "metrics.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
