#!/usr/bin/env python3
"""Read a folder of raws and write cull features that need the embedded preview.

The folder is read-only. Previews are extracted into a temporary directory,
never beside the raws. Sharpness, the eye heuristic, and DINOv2 all come
from that embedded JPEG. There is no BlazeFace or face-landmark model in
this tree: eyes are the preview heuristic, and a face that is not in the
upper-middle of the frame comes back as cant_tell.

OpenCLIP weights are not shipped. That half of the embedding stays the
fixture projection even when DINOv2 ONNX is present. Neutral base-render
stats are not in this CSV. They need a develop render, not the camera JPEG.

Run from a checkout, on the machine that has the raws:

    cd engine
    PYTHONPATH=. ../.venv/bin/python ../scripts/extract_cull_features_mac.py \\
        /path/to/shoot --output /tmp/feat-<shoot>-<sub>.csv

Name the CSV ``feat-<shoot>-<sub>.csv``. ``<shoot>`` is the shoot id
(shoot-a, shoot-b, shoot-c) and ``<sub>`` is one folder piece with no
hyphen. The trainer joins that file to the rebuilt grades on shoot and stem.

DINOv2 uses engine/models/backbones/dinov2_vits14.onnx when that file is
on disk. Without it the dinov2 columns are the fixture projection and
embed_backend is fixture.
"""

from __future__ import annotations

import argparse
import csv
import sys
import tempfile
from pathlib import Path

RAW_SUFFIXES = {".arw", ".nef", ".nrw", ".cr2", ".cr3", ".raf", ".rw2", ".dng", ".orf"}

# These columns are empty until this script sees the embedded preview.
PREVIEW_COLUMNS = (
    "mean_luma",
    "p5",
    "p50",
    "p95",
    "clip_hi",
    "clip_lo",
    "saturation",
    "preview_sharpness",
    "rg",
    "bg",
    "scene_contrast",
    "sharpness_score",
    "blur",
    "eyes",
    "embed_backend",
)


def _engine_root() -> Path:
    root = Path(__file__).resolve().parents[1] / "engine"
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root


def refuse_output_inside_source(source: Path, output: Path) -> None:
    """The CSV must not be written into the folder being read."""
    source_real = source.resolve()
    output_real = output.resolve()
    if output_real == source_real or source_real in output_real.parents:
        raise SystemExit(f"Refusing to write {output} inside the read-only source {source}.")


def _rows(source: Path, preview_dir: Path) -> list[dict]:
    _engine_root()
    from aos_engine.cull import detect_eyes, score_frame
    from aos_engine.embeddings import DINO_DIM, embed_preview
    from aos_engine.features import FEATURE_NAMES, features_from_preview
    from aos_engine.raw_decode import extract_preview

    files = sorted(
        path for path in source.rglob("*") if path.is_file() and path.suffix.lower() in RAW_SUFFIXES
    )
    rows = []
    for index, path in enumerate(files):
        preview = preview_dir / f"{index:06d}.jpg"
        found = extract_preview(path, preview)
        record = {
            "path": str(path),
            "stem": path.stem,
            "preview_found": int(found),
            "eyes": "cant_tell",
            "sharpness_score": 0.0,
            "blur": 0,
            "embed_backend": "missing-pixels",
        }
        for name in FEATURE_NAMES:
            record[name] = 0.0
        for column in range(DINO_DIM):
            record[f"dino_{column}"] = 0.0
        if found:
            meta = {"iso": None, "aperture": None, "shutter": None}
            stats = features_from_preview(str(preview), meta)
            for name, value in zip(FEATURE_NAMES, stats.tolist(), strict=True):
                record[name] = round(float(value), 6)
            # ISO, shutter, white balance, and bit depth are not in the JPEG body.
            for name in ("ev100", "log_iso", "ashot_mired_norm", "bit12", "compressed"):
                record[name] = ""
            scored = score_frame({"preview_path": str(preview), "clip_hi": record["clip_hi"], "clip_lo": record["clip_lo"]})
            record["sharpness_score"] = round(float(scored["focus"]), 4)
            record["blur"] = int(scored["blur"])
            record["eyes"] = detect_eyes(str(preview))
            embedded = embed_preview(str(preview))
            record["embed_backend"] = embedded.get("backend") or ""
            for column, value in enumerate(embedded.get("dinov2") or []):
                record[f"dino_{column}"] = round(float(value), 6)
        record["preview_sharpness"] = record["sharpness"]
        rows.append(record)
        if (index + 1) % 50 == 0:
            print(f"previews {index + 1}/{len(files)}", flush=True)
    return rows


def write_csv(rows: list[dict], output: Path) -> None:
    _engine_root()
    from aos_engine.embeddings import DINO_DIM
    from aos_engine.features import FEATURE_NAMES

    fields = ["path", "stem", "preview_found", *FEATURE_NAMES, "preview_sharpness", "sharpness_score", "blur", "eyes", "embed_backend"]
    fields.extend(f"dino_{column}" for column in range(DINO_DIM))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Extract embedded-preview cull features. The source folder is not modified.")
    parser.add_argument("source", type=Path, help="Folder of raws. Read-only.")
    parser.add_argument("--output", type=Path, required=True, help="CSV to write. Must sit outside the source folder.")
    args = parser.parse_args(argv)
    source = args.source
    if not source.is_dir():
        raise SystemExit(f"{source} is not a directory.")
    refuse_output_inside_source(source, args.output)
    with tempfile.TemporaryDirectory(prefix="aos-cull-preview-") as temporary:
        rows = _rows(source, Path(temporary))
    write_csv(rows, args.output)
    print(f"wrote {len(rows)} rows to {args.output}", flush=True)


if __name__ == "__main__":
    main()
