"""Create a native Finder install window without requesting Finder automation."""
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

import dmgbuild

HERE = Path(__file__).resolve().parent
APP = "Studio—Y Photo.app"


def build(app: Path, destination: Path) -> None:
    if app.name != APP or not app.is_dir() or destination.suffix != ".dmg":
        raise ValueError("Expected Studio—Y Photo.app and an output .dmg")
    contents = app / "Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    icon = Path(info["CFBundleIconFile"]).with_suffix(".icns")
    with tempfile.TemporaryDirectory(prefix="studio-installer-") as tmp:
        background = Path(tmp) / "Welcome.pdf"
        subprocess.run(["/usr/bin/swift", HERE / "Artwork.swift",
                        HERE.parents[1] / "ui/public/welcome", background], check=True)
        dmgbuild.build_dmg(str(destination), app.stem, settings={
            "format": "UDZO",
            "files": [str(app)],
            "symlinks": {"Applications": "/Applications"},
            "icon": str(contents / "Resources" / icon),
            "background": str(background),
            "window_rect": ((160, 110), (800, 592)),
            "icon_size": 96,
            "text_size": 13,
            "icon_locations": {APP: (265, 375), "Applications": (535, 375)},
        })


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).absolute())
