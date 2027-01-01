"""One file selection policy for the folder preview and the import job."""

from __future__ import annotations

import base64
import io
import json
import os
import stat
import subprocess
from collections import Counter
from pathlib import Path
from dataclasses import dataclass

from PIL import Image

from aos_engine.raw_decode import JPEG_SUFFIXES, RAW_SUFFIXES, orient_image, to_srgb_image


@dataclass
class Inventory:
    files: list[Path]
    reasons: dict[str, str]
    companions: list[str]


def inventory(root: Path, include_pairs: bool = False) -> Inventory:
    """Only unambiguous same-folder, same-stem names are suggested pairs."""
    raws, jpegs = [], []
    reasons = {}

    def check_root(error):
        if not error.filename or Path(error.filename) == root:
            raise error
        reasons[str(Path(error.filename).relative_to(root))] = "Folder unavailable"

    for directory, children, names in os.walk(root, onerror=check_root):
        children[:] = [name for name in children if not name.startswith(".")]
        parent = Path(directory)
        for name in names:
            if name.startswith("."):
                continue
            path = parent / name
            ext = path.suffix.lower()
            relative = str(path.relative_to(root))
            if ext not in RAW_SUFFIXES and ext not in JPEG_SUFFIXES:
                reasons[relative] = "Sidecar" if ext == ".xmp" else "Other file"
                continue
            try:
                info = path.stat()
            except OSError:
                reasons[relative] = "File unavailable"
                continue
            if not stat.S_ISREG(info.st_mode):
                reasons[relative] = "Other file"
            elif not info.st_size:
                reasons[relative] = "Empty file"
            elif ext in RAW_SUFFIXES:
                raws.append(path)
            else:
                jpegs.append(path)

    def key(path):
        return path.parent, path.stem.casefold()

    raw_counts = Counter(map(key, raws))
    jpeg_counts = Counter(map(key, jpegs))
    companions = []
    files = list(raws)
    for path in jpegs:
        if raw_counts[key(path)] == jpeg_counts[key(path)] == 1:
            relative = str(path.relative_to(root))
            companions.append(relative)
            if not include_pairs:
                reasons[relative] = "Paired JPEG"
                continue
        files.append(path)
    return Inventory(sorted(files), reasons, sorted(companions))


def scan_folder(root: Path) -> tuple[list[Path], list[str], int]:
    report = inventory(root)
    return report.files, sorted(report.reasons), len(report.companions)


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


def _thumbnail(path: Path, orientation: int, edge: int) -> str | None:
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
            image.draft("RGB", (edge, edge))
            image.thumbnail((edge, edge))
            rgb = orient_image(to_srgb_image(image), orientation)
            output = io.BytesIO()
            # Strip source metadata, including location, before passing pixels to the UI.
            rgb.info.clear()
            rgb.save(output, format="JPEG", quality=85)
            return base64.b64encode(output.getvalue()).decode("ascii")
    except Exception:
        # A missing or corrupt embedded preview must never prevent import.
        return None


def inspect_folder(root: Path, previews: bool = False, *, large_previews: bool = False) -> dict:
    if not root.is_dir():
        raise FileNotFoundError(str(root))
    report = inventory(root)
    files = report.files
    sample = [files[i] for i in sorted({0, len(files) // 2, len(files) - 1})] if files and previews else []
    tags = _metadata(list(dict.fromkeys(files[:12] + sample)))
    cameras = list(dict.fromkeys(str(row["Model"]) for row in tags.values() if row.get("Model")))
    formats = Counter("JPEG" if p.suffix.lower() in JPEG_SUFFIXES else p.suffix[1:].upper() for p in files)
    pictures = []
    for path in sample:
        # Only the import contact sheet needs a Retina-sized lead image.
        # Keep the passive scan and the original small preview contract cheap.
        edge = (512 if pictures else 960) if large_previews else 320
        thumb = _thumbnail(path, tags.get(path.absolute(), {}).get("Orientation", 1), edge)
        if thumb:
            pictures.append({"name": path.name, "jpeg": thumb})
    return {
        "count": len(files), "suffix": files[0].suffix[1:].upper() if files else "RAW",
        "formats": dict(formats), "cameras": cameras, "previews": pictures,
        "excluded": len(report.reasons), "excluded_jpegs": len(report.companions),
        "pair_examples": report.companions[:5],
        "unavailable": sum(reason in ("Folder unavailable", "File unavailable", "Empty file")
                           for reason in report.reasons.values()),
    }
