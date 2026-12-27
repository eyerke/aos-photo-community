"""Portable proof gallery. Only an opaque delivery code and published names travel."""
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import quote

from PIL import Image

from aos_engine.exporting import publish_unique
from aos_engine.pipeline import _atomic_image_path
from aos_photo.gallery_page import PAGE


def match_favorites(db, shoot_id: str, text: str) -> dict:
    if not isinstance(text, str) or len(text) > 2_000_000:
        raise ValueError("Use a Studio Y favorites list under two million characters.")
    lines = [line.strip() for line in text.strip("\ufeff").splitlines() if line.strip()]
    header = re.fullmatch(r"Studio Y favorites / ([0-9a-f]{24}) / ([1-9][0-9]{0,5})", lines[0] if lines else "")
    if not header:
        raise ValueError("Paste the complete list including the Studio Y favorites line.")
    names = lines[1:]
    if len(names) != int(header[2]) or len(set(names)) != len(names):
        raise ValueError("The list has missing or repeated photos. Copy it again from the gallery.")
    # Never match a bare filename across deliveries, even within one shoot.
    rows = db.query(
        """SELECT result_json FROM jobs WHERE shoot_id=? AND kind='export' AND status='done'
           AND json_extract(result_json, '$.gallery_code')=?
           AND json_extract(result_json, '$.gallery') IS NOT NULL LIMIT 2""",
        (shoot_id, header[1]),
    )
    if len(rows) != 1:
        raise ValueError("No matching gallery in this shoot. Open the shoot that exported it.")
    receipt = json.loads(rows[0]["result_json"])
    files, frames = receipt["files"], receipt["gallery_frames"]
    lookup = {Path(path).name: fid for path, fid in zip(files, frames)}
    if (len(lookup) != len(files) or len(set(frames)) != len(files) or len(frames) != len(files)
            or any(name not in lookup for name in names)):
        raise ValueError("The filenames don’t match this delivery. Copy the original list again.")
    return {"matches": [{"id": lookup[name], "name": name} for name in names]}


def write_gallery(folder: Path, files: list[str], title: str, *, code: str | None = None) -> Path:
    cards = []
    for name in files:
        path = Path(name)
        if path.parent != folder or path.suffix.lower() != ".jpg" or not path.is_file() or path.is_symlink():
            raise ValueError("A gallery image is missing or outside this delivery.")
        with Image.open(path) as image:
            width, height = image.size
        label = escape(path.stem)
        cards.append(
            f'<article data-name="{escape(path.name)}" data-ratio="{width / height:.6f}">'
            f'<button class="view" aria-label="View {label}"><img loading="lazy" decoding="async" '
            f'width="{width}" height="{height}" src="{quote(path.name)}" alt="">'
            f'<span>{label}</span></button>'
            f'<button class="heart" aria-label="Favorite {label}" aria-pressed="false">'
            '<svg aria-hidden="true"><use href="#heart"/></svg></button></article>'
        )
    if not cards:
        raise ValueError("No JPEGs to review.")
    content = {"title": escape(title), "code": escape(code or ""), "cards": "".join(cards)}
    doc = re.sub(r"@(title|code|cards)@", lambda match: content[match[1]], PAGE)
    dest = folder / "Gallery.html"
    tmp = _atomic_image_path(dest)
    try:
        tmp.write_text(doc, encoding="utf-8")
        return publish_unique(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
