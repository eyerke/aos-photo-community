"""Export sizes, file names, and an optional watermark.

Built-in presets are the delivery sizes a shoot leaves with. A custom preset
is the same shape stored by the caller. Pixels stay in this process.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BUILTIN = [
    {
        "id": "print",
        "name": "Full-Res Print Delivery",
        "format": "jpeg",
        "quality": 95,
        "long_edge": None,
        "sharpen": 0.0,
        "xmp": False,
    },
    {
        "id": "web",
        "name": "Web / Client Gallery",
        "format": "jpeg",
        "quality": 88,
        "long_edge": 2048,
        "sharpen": 0.45,
        "xmp": False,
    },
    {
        "id": "social",
        "name": "Social / Quick Share",
        "format": "jpeg",
        "quality": 85,
        "long_edge": 1080,
        "sharpen": 0.35,
        "xmp": False,
    },
    {
        "id": "instagram",
        "name": "Instagram 4:5",
        "format": "jpeg",
        "quality": 90,
        "long_edge": 1350,
        "sharpen": 0.35,
        "aspect": "4:5",
        "xmp": False,
    },
    {
        "id": "archive",
        "name": "Archival 16-bit TIFF / Original + XMP",
        "format": "tiff",
        "quality": None,
        "long_edge": None,
        "sharpen": 0.0,
        "xmp": True,
    },
]

TEMPLATES = [
    "{original}",
    "{shoot}_{seq4}",
    "{date}_{shoot}_{seq3}",
]

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def preset_by_id(preset_id: str, custom: list[dict] | None = None) -> dict:
    for item in list(custom or []) + BUILTIN:
        if item.get("id") == preset_id:
            return dict(item)
    raise ValueError("This export preset is unavailable. Choose another preset.")


def selected_frames(frames, ids):
    """Preserve catalog order and never silently deliver a subset of a request."""
    if ids is None:
        return frames
    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or not i for i in ids):
        raise ValueError("Choose photos to export.")
    wanted = set(ids)
    selected = [frame for frame in frames if frame["id"] in wanted]
    if len(wanted) != len(ids) or len(selected) != len(ids):
        raise ValueError("The photo selection changed. Review it before exporting.")
    return selected


def safe_token(value: str) -> str:
    text = _SAFE.sub("-", (value or "").strip())
    return text.strip("-") or "photo"


def export_stem(template: str, *, original: str, shoot: str, seq: int, date: str, prefix: str = "") -> str:
    """Fill a naming template. A prefix is prepended when it is set."""
    chosen = template if template else "{original}"
    values = {
        "{original}": safe_token(Path(original).stem),
        "{shoot}": safe_token(shoot),
        "{seq4}": f"{int(seq):04d}",
        "{seq3}": f"{int(seq):03d}",
        "{date}": safe_token(date),
        "{prefix}": safe_token(prefix) if prefix else "",
    }
    stem = chosen
    for key, value in values.items():
        stem = stem.replace(key, value)
    stem = safe_token(stem.replace("__", "_"))
    if prefix and "{prefix}" not in chosen:
        stem = f"{safe_token(prefix)}_{stem}"
    return stem or "photo"


def limit_long_edge(image: np.ndarray, long_edge: int | None) -> np.ndarray:
    """Downsample in float so a delivery resize does not band the 8-bit preview."""
    if not long_edge or long_edge <= 0:
        return image
    height, width = image.shape[:2]
    longest = max(height, width)
    if longest <= long_edge:
        return image
    scale = long_edge / longest
    new_w = max(1, int(round(width * scale)))
    new_h = max(1, int(round(height * scale)))
    source = np.clip(np.asarray(image, dtype=np.float32), 0, 1)
    out = np.empty((new_h, new_w, source.shape[2]), dtype=np.float32)
    for channel in range(source.shape[2]):
        plane = Image.fromarray(np.ascontiguousarray(source[..., channel]), mode="F")
        resized = plane.resize((new_w, new_h), Image.Resampling.LANCZOS)
        out[..., channel] = np.asarray(resized, dtype=np.float32)
    return np.clip(out, 0, 1)


def sharpen_screen(image: np.ndarray, amount: float) -> np.ndarray:
    """A light unsharp mask for screen delivery. Print and TIFF stay soft."""
    if amount <= 0:
        return image
    from aos_engine.pipeline import _box_blur

    soft = _box_blur(np.clip(image, 0, 1), radius=1)
    return np.clip(image + np.float32(amount) * (image - soft), 0, 1).astype(np.float32)


def composite_stamp(image: np.ndarray, stamp: Image.Image, pos: tuple[int, int], opacity: float) -> np.ndarray:
    """Blend only the visible stamp area, retaining floating point photo samples."""
    result = image.copy()
    x, y = pos
    left, top = max(0, x), max(0, y)
    right, bottom = min(image.shape[1], x + stamp.width), min(image.shape[0], y + stamp.height)
    if right <= left or bottom <= top:
        return result
    rgba = np.asarray(stamp.crop((left-x, top-y, right-x, bottom-y)), dtype=np.float32) / 255
    region = result[top:bottom, left:right]
    region += (rgba[..., :3] - region) * (rgba[..., 3:] * opacity)
    return result


def apply_watermark(image: np.ndarray, mark: dict | None) -> np.ndarray:
    """Text or a PNG in a corner or the center. Opacity is 0–100, scale is 5–40%."""
    if not mark:
        return image
    text = str(mark.get("text") or "").strip()
    png = str(mark.get("png") or "").strip()
    if not text and not png:
        return image
    opacity = min(100.0, max(0.0, float(mark.get("opacity", 40)))) / 100.0
    scale = min(40.0, max(5.0, float(mark.get("scale", 12)))) / 100.0
    if opacity <= 0:
        return image
    height, width = image.shape[:2]
    if png and Path(png).is_file():
        logo = Image.open(png).convert("RGBA")
        target = max(8, int(min(width, height) * scale))
        logo.thumbnail((target, target), Image.Resampling.LANCZOS)
        stamp = logo
    else:
        target = max(12, int(min(width, height) * scale))
        draw = ImageDraw.Draw(Image.new("L", (1, 1)))
        try:
            font = ImageFont.load_default(size=target)
        except TypeError:
            font = ImageFont.load_default()
        stroke = draw.textbbox((0, 0), text, font=font)
        stamp = Image.new("RGBA", (stroke[2] - stroke[0] + 8, stroke[3] - stroke[1] + 8), (0, 0, 0, 0))
        ImageDraw.Draw(stamp).text((4 - stroke[0], 4 - stroke[1]), text, fill=(255, 255, 255, 255), font=font)
    anchor = str(mark.get("anchor") or "se")
    margin = int(min(width, height) * 0.03)
    if anchor == "center":
        pos = ((width - stamp.width) // 2, (height - stamp.height) // 2)
    elif anchor == "nw":
        pos = (margin, margin)
    elif anchor == "ne":
        pos = (width - stamp.width - margin, margin)
    elif anchor == "sw":
        pos = (margin, height - stamp.height - margin)
    else:
        pos = (width - stamp.width - margin, height - stamp.height - margin)
    return composite_stamp(image, stamp, pos, opacity)
