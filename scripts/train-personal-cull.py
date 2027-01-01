"""Build a private candidate from explicit keep/reject manifests. Never auto-apply."""
import argparse
import json
import os
import tempfile
from pathlib import Path

from aos_engine.personal_cull import train


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", type=Path, required=True)
    ap.add_argument("shoot", type=Path, nargs="+")
    args = ap.parse_args()
    if not args.data_dir.is_absolute() or not (args.data_dir / "app.db").is_file():
        ap.error("Choose an existing absolute Studio catalog directory")
    profile = train([json.loads(p.read_bytes()) for p in args.shoot])
    dest = args.data_dir.resolve(strict=True) / "personal-cull"
    dest.mkdir(mode=0o700, exist_ok=True)
    revision = dest / (profile["revision"] + ".json")
    with tempfile.NamedTemporaryFile(dir=dest, mode="w", delete=False) as tmp:
        json.dump(profile, tmp, allow_nan=False)
    try:
        if not revision.exists():
            os.link(tmp.name, revision)
        elif json.loads(revision.read_bytes()) != profile:
            raise ValueError("Archived revision differs")
        os.replace(tmp.name, dest / "candidate.json")
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    print(profile["revision"])


if __name__ == "__main__":
    main()
