"""One file selection policy for the folder preview and the import job."""

from __future__ import annotations

import base64
import io
import json
import os
import subprocess
from collections import Counter
from pathlib import Path

from PIL import Image

from aos_engine.raw_decode import JPEG_SUFFIXES, is_frame_file, orient_image, to_srgb_image


def scan_folder(root: Path) -> tuple[list[Path], list[str], int]:
    raws, jpegs, excluded = [], [], []

    def check_root(error):
        if error.filename == str(root):
            raise error

    for directory, children, names in os.walk(root, onerror=check_root):
        children[:] = [name for name in children if not name.startswith(".")]
        parent = Path(directory)
        for name in names:
            if name.startswith("."):
                continue
            path = parent / name
            if is_frame_file(path):
                raws.append(path)
            elif path.is_file():
                if path.suffix.lower() in JPEG_SUFFIXES:
                    jpegs.append(path)
                else:
                    excluded.append(str(path.relative_to(root)))
    if raws:
        excluded.extend(str(path.relative_to(root)) for path in jpegs)
    return sorted(raws or jpegs), sorted(excluded), len(jpegs) if raws else 0


def _metadata(paths: list[Path]) -> dict:
    if not paths:
        return {}
    try:
        result = subprocess.run(
            ["exiftool", "-j", "-n", "-fast2", "-Model", "-Orientation", *(str(p.absolute()) for p in paths)],
            capture_output=True, timeout=5, check=False,
        )
        return {Path(row["SourceFile"]): row for row in json.loads(result.stdout)}
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        return {}


def _thumbnail(path: Path, orientation: int) -> str | None:
    """Use the embedded JPEG, with no RAW development or disk cache."""
    try:
        source = path
        if path.suffix.lower() not in JPEG_SUFFIXES:
            import rawpy

            with rawpy.imread(str(path)) as raw:
                thumb = raw.extract_thumb()
                if thumb.format != rawpy.ThumbFormat.JPEG:
                    return None
                source = io.BytesIO(thumb.data)
        with Image.open(source, formats=["JPEG"]) as image:
            embedded = image.getexif().get(274)
            if embedded and embedded != 1:
                orientation = embedded
            image.draft("RGB", (320, 320))
            image.thumbnail((320, 320))
            rgb = orient_image(to_srgb_image(image), orientation)
            output = io.BytesIO()
            # Strip source metadata, including location, before passing pixels to the UI.
            rgb.info.clear()
            rgb.save(output, format="JPEG", quality=85)
            return base64.b64encode(output.getvalue()).decode("ascii")
    except Exception:
        # A missing or corrupt embedded preview must never prevent import.
        return None


def inspect_folder(root: Path, previews: bool = False) -> dict:
    if not root.is_dir():
        raise FileNotFoundError(str(root))
    files, skipped, companion_count = scan_folder(root)
    sample = [files[i] for i in sorted({0, len(files) // 2, len(files) - 1})] if files and previews else []
    tags = _metadata(list(dict.fromkeys(files[:12] + sample)))
    cameras = list(dict.fromkeys(str(row["Model"]) for row in tags.values() if row.get("Model")))
    formats = Counter("JPEG" if p.suffix.lower() in JPEG_SUFFIXES else p.suffix[1:].upper() for p in files)
    pictures = []
    for path in sample:
        thumb = _thumbnail(path, tags.get(path.absolute(), {}).get("Orientation", 1))
        if thumb:
            pictures.append({"name": path.name, "jpeg": thumb})
    return {
        "count": len(files), "suffix": files[0].suffix[1:].upper() if files else "RAW",
        "formats": dict(formats), "cameras": cameras, "previews": pictures,
        "excluded": len(skipped), "excluded_jpegs": companion_count,
    }
