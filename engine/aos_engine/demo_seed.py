"""Import the checked-in sample shoot when a library has no shoots yet."""

from __future__ import annotations

import sys

from aos_engine.config import fixture_shoot_dir
from aos_engine.raw_decode import is_frame_file
from aos_engine.service import Engine


def seed_sample_if_empty() -> int:
    """Print what happened. A missing sample is not a setup failure."""
    try:
        engine = Engine()
        shoots = engine.list_shoots()
    except Exception as exc:
        print(f"Could not open the library: {exc}", file=sys.stderr)
        print("You can still import a folder from the app after ./start.sh.")
        return 0
    if shoots:
        print(f"Library already has {len(shoots)} shoot(s). Leaving them in place.")
        return 0
    folder = fixture_shoot_dir()
    frames = sorted(path for path in folder.iterdir() if is_frame_file(path)) if folder.is_dir() else []
    if not frames:
        print("No sample shoot was found in the tree.")
        print("In the app, paste a folder of raws, or click Try sample shoot on Import if the sample path is available.")
        return 0
    print(f"Importing the sample shoot from {folder} …")
    job = engine.create_job("import")
    try:
        result = engine.import_folder(str(folder), "Sample shoot", job["id"])
        engine.finish_job(job["id"], result)
    except Exception as exc:
        engine.fail_job(job["id"], str(exc))
        print(f"Could not import the sample shoot: {exc}", file=sys.stderr)
        print("You can still import a folder from the app. Click Try sample shoot to fill the sample path, or paste your own folder.")
        return 0
    print(f"Imported {result.get('imported', 0)} sample frame(s) as \"Sample shoot\".")
    return 0


def main() -> int:
    return seed_sample_if_empty()


if __name__ == "__main__":
    raise SystemExit(main())
