"""Fit a personal slider brain from raw files and Lightroom .xmp sidecars.

The result is a new directory. The shipped catalog head is not replaced.
When a graded cull ranker ships beside the engine, it is copied into the
personal directory so culling stays on that file.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from aos_engine.brains import shipped_brain_dir
from aos_engine.config import repo_root
from aos_engine.features import as_shot_temp_tint, features_from_preview
from aos_engine.raw_decode import decode_metadata, extract_preview, file_hash, is_frame_file
from aos_engine.train import KEY_SLIDERS, pack_features, signals_from_frame, train_models
from aos_engine.xmp import parse_xmp_sliders

MIN_FRAMES = 8
VERSION = "personal-style-1"
DATA_SOURCE = "personal-xmp"


def default_out_dir() -> Path:
    data = os.environ.get("AOS_DATA_DIR")
    root = Path(data) if data else repo_root() / "data"
    return root / "models" / "personal-style"


def _sidecar(raw: Path) -> Path | None:
    for name in (f"{raw.stem}.xmp", f"{raw.stem}.XMP"):
        candidate = raw.with_name(name)
        if candidate.is_file() and not candidate.name.startswith("._") and not candidate.name.startswith("."):
            return candidate
    return None


def find_pairs(folder: Path) -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = []
    if not folder.is_dir():
        return pairs
    for path in sorted(folder.rglob("*")):
        if not is_frame_file(path):
            continue
        sidecar = _sidecar(path)
        if sidecar is None:
            continue
        pairs.append((path, sidecar))
    return pairs


def _sliders(text: str, as_shot_temp: float, as_shot_tint: float) -> dict[str, float] | None:
    parsed = parse_xmp_sliders(text)
    if "Exposure2012" not in parsed and "Temperature" not in parsed:
        return None
    values: dict[str, float] = {}
    for name in KEY_SLIDERS:
        raw = parsed.get(name)
        if raw not in (None, ""):
            try:
                number = float(raw)
            except ValueError:
                number = None
            if number is not None and number == number and number not in {float("inf"), float("-inf")}:
                values[name] = number
                continue
        if name == "Temperature":
            values[name] = float(as_shot_temp)
        elif name == "Tint":
            values[name] = float(as_shot_tint)
        else:
            values[name] = 0.0
    return values


def _features(raw: Path, preview_dir: Path, cache: dict) -> tuple[list[float], dict, float, float, bool]:
    digest = file_hash(raw)
    cached = cache.get(digest)
    if cached is not None:
        return cached
    info = decode_metadata(raw)
    temp, tint = as_shot_temp_tint(info.wb_rggb)
    preview = preview_dir / f"{digest}.jpg"
    got = extract_preview(raw, preview)
    meta = info.to_dict()
    meta["as_shot_temp"] = temp
    if got and preview.is_file():
        engine_features = features_from_preview(str(preview), meta).tolist()
        pixels = True
    else:
        engine_features = [0.0] * 16
        pixels = False
    frame = {
        "iso": info.iso or 0,
        "aperture": info.aperture or 0,
        "shutter": info.shutter or "",
        "focal": info.focal or 0,
        "camera": info.camera or "",
        "captured_at": info.captured_at or "",
        "as_shot_temp": temp,
        "as_shot_tint": tint,
        "as_shot_known": 1 if info.wb_rggb else 0,
        "preview_path": str(preview) if pixels else None,
        "catalog": "personal",
    }
    signals = signals_from_frame(frame, embedding={"pixels_available": pixels}, catalog="personal")
    packed = (engine_features, signals, temp, tint, pixels)
    cache[digest] = packed
    return packed


def build_rows(folder: Path, preview_dir: Path) -> tuple[list[dict], int]:
    """Return training rows and the number of raw+xmp pairs that were skipped."""
    preview_dir.mkdir(parents=True, exist_ok=True)
    cache: dict = {}
    rows: list[dict] = []
    skipped = 0
    for index, (raw, sidecar) in enumerate(find_pairs(folder)):
        try:
            text = sidecar.read_text(encoding="utf-8", errors="replace")
            engine_features, signals, temp, tint, pixels = _features(raw, preview_dir, cache)
            sliders = _sliders(text, temp, tint)
        except Exception as exc:
            print(f"Skipping {raw.name}: {exc}", file=sys.stderr)
            skipped += 1
            continue
        if sliders is None:
            skipped += 1
            continue
        rows.append(
            {
                "group": "personal",
                "features": pack_features(engine_features, [], [], signals),
                "sliders": sliders,
                "relevance": index % 5,
                "pixels_available": pixels,
                "engine_features": engine_features,
                "signals": signals,
                "catalog": "personal",
            }
        )
    return rows, skipped


def _refuse_shipped(dest: Path) -> None:
    shipped = shipped_brain_dir().resolve()
    target = dest.resolve()
    if target == shipped or shipped in target.parents:
        raise RuntimeError(
            "Refusing to write into the shipped brain directory. "
            "Leave the output path unset, or pick a folder under your data directory."
        )


def _keep_shipped_cull(dest: Path, manifest: dict) -> dict:
    shipped = shipped_brain_dir() / "cull_lambdarank.txt"
    if shipped.is_file():
        shutil.copyfile(shipped, dest / "cull_lambdarank.txt")
        manifest["cull_source"] = "shipped"
        manifest["note"] = (
            "Slider values were fit on the raw and .xmp pairs you pointed at. "
            "Culling was left on the shipped ranker."
        )
    else:
        manifest["cull_source"] = "placeholder"
        manifest["note"] = (
            "Slider values were fit on the raw and .xmp pairs you pointed at. "
            "Culling was not graded, so the placeholder ranker was left in place."
        )
    return manifest


def train_personal(folder: Path, dest: Path | None = None) -> dict:
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        raise RuntimeError(f"That folder does not exist: {folder}")
    dest = Path(dest) if dest is not None else default_out_dir()
    _refuse_shipped(dest)
    preview_dir = dest / "_previews"
    rows, skipped = build_rows(folder, preview_dir)
    if len(rows) < MIN_FRAMES:
        raise RuntimeError(
            f"Found {len(rows)} edited raw file(s) with a Lightroom sidecar. "
            f"Need at least {MIN_FRAMES}. "
            "Each raw needs a sibling .xmp that includes Exposure or Temperature. "
            f"Skipped {skipped}."
        )
    manifest = train_models(
        dest,
        rows,
        version=VERSION,
        data_source=DATA_SOURCE,
        relative_wb=False,
        note="Personal slider fit.",
        rounds=40,
    )
    manifest = _keep_shipped_cull(dest, manifest)
    import json

    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    shutil.rmtree(preview_dir, ignore_errors=True)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="train-my-style",
        description="Train a personal slider brain from a folder of raw files and Lightroom .xmp sidecars.",
    )
    parser.add_argument("folder", nargs="?", help="Folder of shoots. Raws and .xmp sidecars can be nested.")
    parser.add_argument("--out", type=Path, default=None, help="Output directory. Defaults to the data directory.")
    args = parser.parse_args(argv)
    if not args.folder:
        parser.print_help()
        print("\nExample: ./scripts/train-my-style.sh /path/to/shoots", file=sys.stderr)
        return 2
    try:
        manifest = train_personal(Path(args.folder), args.out)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    dest = Path(args.out) if args.out is not None else default_out_dir()
    print(f"Trained a personal slider brain from {manifest.get('rows_used_for_sliders', 0)} photos.")
    print(f"Saved to: {dest}")
    if manifest.get("cull_source") == "shipped":
        print("Culling was left on the shipped ranker.")
    else:
        print("Culling was not graded. The placeholder ranker was left in place.")
    print()
    print("Restart AOS Photo with this brain:")
    print(f'  AOS_BRAIN_DIR="{dest}" ./start.sh')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
