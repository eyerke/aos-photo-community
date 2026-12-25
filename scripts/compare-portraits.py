"""Compare original JPEGs to matching Imagen-edited copies offline.

Run with engine/.venv/bin/python and ExifTool. Only nine global sliders
are replayed, through AOS for both recipes. This cannot score taste,
white balance, proprietary profiles, local masks or native Adobe output.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.faces import detect_faces
from aos_engine.pipeline import apply_develop, save_jpeg
from aos_engine.raw_decode import JPEG_SUFFIXES, render_linear
from aos_engine.service import Engine

FIELDS = ("Exposure2012", "Contrast2012", "Highlights2012", "Shadows2012",
          "Whites2012", "Blacks2012", "Clarity2012", "Saturation", "Vibrance")


def metadata(folder):
    records = subprocess.check_output([
        "exiftool", "-j", "-n", "-ext", "jpg", "-ext", "jpeg", "-ImageDataHash",
        *["-XMP-crs:" + key for key in FIELDS], str(folder.resolve()),
    ])
    return {Path(row.pop("SourceFile")).name: row for row in json.loads(records)}


def measure(rgb, faces):
    y = rgb @ np.array([.2126, .7152, .0722])
    h, w = y.shape
    regions = []
    for face in faces:
        if face.main:
            x, top, a, b = face.bbox
            roi = y[max(0, int((top + b*.16)*h)):int((top + b*.84)*h),
                    max(0, int((x + a*.16)*w)):int((x + a*.84)*w)]
            if roi.size:
                regions.append(float(np.median(roi)))
    return dict(face=round(float(np.median(regions)), 3) if regions else None,
                white=round(100 * float((y > .985).mean()), 3),
                black=round(100 * float((y < .015).mean()), 3))


def compare(engine, folder, imagen, output):
    job = engine.create_job("import", None)
    shoot = engine.prepare_shoot(str(folder), "public", job["id"], "ey", "edit")
    frames = sorted(engine.list_frames(shoot["shoot_id"]), key=lambda f: f["filename"])
    if {f["filename"] for f in frames} != set(imagen):
        raise ValueError("Incomplete AOS import")
    rows, seen = [], set()
    for f in frames:
        name = f["filename"]
        ref = imagen[name]
        digest = ref["ImageDataHash"]
        pred = engine.prediction(f["id"])
        sliders = {s["name"]: s["value"] for s in pred["sliders"]}
        linear = render_linear(folder / name, long_side=960)
        source = apply_develop(linear, {}, camera="JPEG")
        faces = detect_faces((source * 255).astype(np.uint8)) or []
        row = dict(name=name, repeated=digest in seen, group=f["group_id"],
                   duplicate=f["duplicate_of"], pick=f["pick"], rating=f["rating"])
        seen.add(digest)
        row["controls"] = {}
        for label, recipe in (("source", None), ("aos", sliders), ("imagen", ref)):
            controls = {k: float(recipe[k]) for k in FIELDS} if recipe else {}
            if not all(np.isfinite(v) for v in controls.values()):
                raise ValueError(f"Invalid adjustment on {name}")
            row["controls"][label] = controls
            rgb = apply_develop(linear, controls, camera="JPEG") if controls else source
            row[label] = measure(rgb, faces)
            save_jpeg(rgb, output / f"{label}-{name}", quality=94)
        rows.append(row)
    (output / "benchmark.json").write_text(json.dumps(rows, indent=2))
    unique = [r for r in rows if not r["repeated"]]
    print(f"{len(rows)} files, {len(unique)} unique JPEG streams")
    for key in ("white", "black", "face"):
        for label in ("source", "aos", "imagen"):
            values = [r[label][key] for r in unique if r[label][key] is not None]
            if values:
                print(key, label, len(values), round(float(np.mean(values)), 4))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("originals", "imagen", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    originals, imagen = metadata(args.originals), metadata(args.imagen)
    if not originals or originals.keys() != imagen.keys():
        parser.error("Expected identical, nonempty JPEG filename sets")
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "samples"
        folder.mkdir()
        for name, record in originals.items():
            if not record.get("ImageDataHash") or record["ImageDataHash"] != imagen[name].get("ImageDataHash"):
                parser.error(f"Image stream mismatch for {name}")
            if Path(name).suffix.lower() not in JPEG_SUFFIXES or not all(k in imagen[name] for k in FIELDS):
                parser.error(f"Incomplete JPEG recipe for {name}")
            (folder / name).write_bytes((args.originals / name).read_bytes())
        compare(Engine(Path(tmp) / "library"), folder, imagen, args.output)


if __name__ == "__main__":
    main()
