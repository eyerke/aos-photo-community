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
from collections import Counter

from aos_engine.brains import shipped_brain_dir
from aos_engine.config import repo_root
from aos_engine.features import as_shot_temp_tint, features_from_preview
from aos_engine.raw_decode import decode_metadata, extract_preview, file_hash, is_frame_file, file_identity, content_hash
from aos_engine.train import KEY_SLIDERS, pack_features, signals_from_frame, train_models
from aos_engine.training_edits import from_xmp, local_file, read_sidecar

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
    try:
        parsed = from_xmp(text).values
    except ValueError:
        return None
    return _values(parsed, as_shot_temp, as_shot_tint)


def _values(parsed, as_shot_temp, as_shot_tint):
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
    key = file_identity(raw)
    cached = cache.get(key)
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
    signals["orientation"] = getattr(info, "orientation", 1)
    packed = (engine_features, signals, temp, tint, pixels)
    cache[key] = packed
    return packed


def _develop_sample(text, raw, preview_dir, signals):
    """Use the same upright preview for sidecars and embedded Lightroom edits."""
    from .personal_develop import describe, portrait_light_features, raw_level, sample

    try:
        preview = preview_dir / f"{file_hash(raw)}.jpg"
        orientation = signals.get("orientation", 1)
        develop = sample(text, describe(preview, orientation), signals)
        if develop:
            develop["level"] = raw_level(raw)
            develop["lighting"] = portrait_light_features(preview, orientation)
        return develop
    except (ValueError, OSError):
        return None  # Keep usable basic sliders when the preview is missing.


def _training_row(edit, raw, preview, cache):
    features, signals, temp, tint, pixels = _features(raw, preview, cache)
    if not pixels:
        return None
    return dict(group="personal", relevance=0, pixels_available=True, catalog="personal",
                features=pack_features(features, [], [], signals), engine_features=features,
                signals=signals, sliders=_values(edit.values, temp, tint),
                measured=sorted(edit.values), develop=_develop_sample(edit, raw, preview, signals),
                detail={k: edit.values[k] for k in ("Texture", "Clarity2012") if k in edit.values},
                local_adjustments=edit.local_adjustments,
                companion=any(raw.with_suffix(ext).is_file() for ext in (".acr", ".ACR")))


def build_rows(folder: Path, preview_dir: Path, *, holdout=None, validation=None, progress=None):
    """Reserve all originals from the validation shoot, including renamed copies."""
    preview_dir.mkdir(parents=True, exist_ok=True)
    cache, rows, reserved = {}, [], set()
    skipped = 0
    pairs = find_pairs(folder)
    uses = Counter((p.parent, p.stem.casefold()) for p, _ in pairs)
    held = Path(holdout).resolve() if holdout else None
    if held:
        if validation is None or held == folder.resolve() or not held.is_relative_to(folder.resolve()):
            raise ValueError("Choose a validation shoot inside the training folder.")
        for path in held.rglob("*"):
            if is_frame_file(path):
                if not local_file(path):
                    raise ValueError("Validation requires local originals.")
                reserved.add(content_hash(path))
        pairs.sort(key=lambda pair: not pair[0].resolve().is_relative_to(held))
    seen = set()
    for index, (raw, sidecar) in enumerate(pairs):
        if progress and index % max(1, len(pairs)//100) == 0:
            progress(.1+.7*index/len(pairs), f"Reading local RAWs · {index+1} of {len(pairs)}")
        target = validation if held and raw.resolve().is_relative_to(held) else rows
        try:
            if uses[(raw.parent, raw.stem.casefold())] != 1 or not local_file(raw):
                raise ValueError("Ambiguous or offline original")
            before = file_identity(raw), file_identity(sidecar)
            edit, _ = read_sidecar(sidecar)
            digest = content_hash(raw)
            if digest in seen or (held and (digest in reserved) != (target is validation)):
                skipped += 1
                continue
            row = _training_row(edit, raw, preview_dir, cache)
        except (ValueError, OSError, TypeError, OverflowError):
            skipped += 1
            continue
        if before != (file_identity(raw), file_identity(sidecar)):
            raise ValueError("Training inputs changed. Check the folder again.")
        if row is None:
            skipped += 1
            continue
        seen.add(digest)
        target.append(row)
    if held and not validation:
        raise ValueError("Choose an available folder for validation.")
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


def train_personal(folder: Path, dest: Path | None = None, *, revision=None, holdout=None, progress=None, version=VERSION, favorite_rows=None, finished=False) -> dict:
    import json
    import tempfile
    from . import catalog_style

    folder = Path(folder).expanduser()
    dest = Path(dest) if dest is not None else default_out_dir()
    _refuse_shipped(dest)
    if dest.is_symlink() or (dest.exists() and any(dest.iterdir()) and not (dest/"manifest.json").is_file()):
        raise RuntimeError("Choose an empty folder or an existing profile.")
    if dest.exists():
        allowed = {name+".txt" for name in KEY_SLIDERS} | {"cull_lambdarank.txt","manifest.json","personal-develop.json"}
        if any(p.name not in allowed or p.is_symlink() or not p.is_file() for p in dest.iterdir()):
            raise RuntimeError("Profile folder contains unrelated files. Choose an empty location.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as scratch:
        stage = Path(scratch) / "profile"
        preview = Path(scratch) / "previews"
        validation = []
        if finished:
            from .finished_edits import build
            rows, skipped = build(folder, preview, progress)
        elif favorite_rows is not None:
            rows, skipped = favorite_rows, 0
        elif revision:
            rows, validation, skipped = catalog_style.build(folder, preview, revision, holdout, progress)
        else:
            if not folder.is_dir():
                raise RuntimeError("Choose a folder of edited originals.")
            rows, skipped = build_rows(folder, preview, holdout=holdout, validation=validation, progress=progress)
        if len(rows) < MIN_FRAMES:
            raise RuntimeError(f"Found {len(rows)} usable edits. Need at least {MIN_FRAMES} for training. Skipped {skipped}.")
        if progress:
            progress(.82, "Training on "+str(len(rows))+" photos")
        source = "personal-catalog" if revision else DATA_SOURCE
        if finished:
            source = "personal-finished"
        manifest = train_models(stage, rows, version=version,
                                data_source="personal-favorites" if favorite_rows is not None else source,
                                relative_wb=False, note="Personal slider fit.", rounds=40)
        manifest = _keep_shipped_cull(stage, manifest)
        if any(r.get("develop") for r in rows):
            from .personal_develop import fit as fit_develop
            details = fit_develop(stage, [r.get("develop") for r in rows])
            if details:
                manifest["personal_develop"] = details
        if finished:
            from .finish_color import fit, session_calibrations
            manifest["session_finish"] = session_calibrations(rows)
            manifest["finish_color"] = fit(rows)
            manifest["note"] = "Local RAW and Lightroom JPEG pairs. Culling is unchanged."
        if revision:
            manifest["note"] = "Local Lightroom master edits. The shipped cull model is unchanged."
        manifest["validation"] = {"count":len(validation), "errors":catalog_style.score(stage, validation)}
        if not finished and favorite_rows is None:
            from .scene_meter import transfer_support
            manifest["coverage"] = {
                **transfer_support(rows),
                "measured": {name: sum(name in r["measured"] for r in rows) for name in KEY_SLIDERS},
                "upright_samples": sum(bool(r["develop"]) for r in rows),
                "local_adjustments_excluded": sum(r["local_adjustments"] for r in rows),
                "companion_files_seen": sum(r["companion"] for r in rows),
            }
        manifest["skipped"] = skipped
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if progress:
            progress(.93, "Saving verified profile")
        # Preserve the old profile if fitting or publishing the replacement fails.
        previous = dest.with_name(dest.name + ".previous")
        if previous.exists():
            raise RuntimeError("Previous training was interrupted. Check the saved profile before retrying.")
        if dest.exists():
            dest.rename(previous)
        try:
            stage.rename(dest)
        except OSError:
            if previous.exists():
                previous.rename(dest)
            raise
        if previous.exists():
            shutil.rmtree(previous)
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
    print("Restart Studio—Y Photo with this brain:")
    print(f'  AOS_BRAIN_DIR="{dest}" ./start.sh')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
