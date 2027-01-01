"""Explicit install of the optional local wedding model. Never reads the catalog."""
import argparse
import os
import sys
import tempfile
from pathlib import Path
from shutil import copyfileobj
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.wedding_moments import FILES, REVISION, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--offline", type=Path, help="Directory containing the four pinned files")
    args = parser.parse_args()
    if not args.data_dir.is_absolute() or not args.data_dir.is_dir():
        parser.error("Choose an existing absolute catalog directory")
    dest = args.data_dir.resolve() / "models" / "wedding-moments"
    if dest.is_symlink():
        raise SystemExit("Unexpected model symlink")
    if dest.exists():
        verify(dest)
        print("Wedding model already verified")
        return
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp) / "verified"
        folder.mkdir(mode=0o700)
        for name in FILES:
            prefix = "onnx/" if name.endswith(".onnx") else ""
            url = f"https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/{REVISION}/{prefix}{name}"
            source = (args.offline / name).open("rb") if args.offline else urlopen(url, timeout=120)
            with source, (folder / name).open("xb") as target:
                copyfileobj(source, target, length=1 << 20)
        verify(folder)
        os.rename(folder, dest)
    print("Verified local wedding model")


if __name__ == "__main__":
    main()
