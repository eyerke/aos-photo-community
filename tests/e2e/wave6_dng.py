"""Write a mixed-orientation Linear DNG shoot for Wave 6 visual tests."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "engine" / "tests"))

from test_linear_dng import write_linear_dng  # noqa: E402

SPECS = [
    ("portrait-2x3.dng", 800, 1200, 1),
    ("portrait-4x5.dng", 960, 1200, 1),
    ("vertical-9x16.dng", 540, 960, 1),
    ("square-1x1.dng", 900, 900, 1),
    ("landscape-3x2.dng", 1200, 800, 1),
    ("pano-21x9.dng", 1680, 720, 1),
    ("exif6-landscape-pixels.dng", 1200, 800, 6),
    ("exif8-landscape-pixels.dng", 1200, 800, 8),
    ("tiny-120x80.dng", 120, 80, 1),
]


def main() -> None:
    dest = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/wave6-shoot")
    dest.mkdir(parents=True, exist_ok=True)
    for name, width, height, orientation in SPECS:
        write_linear_dng(dest / name, width, height, orientation)
    print(dest)


if __name__ == "__main__":
    main()
