"""Pro export presets, naming templates, resize, sharpen, and watermark.

Built-in delivery sizes stay in this module. Custom presets are a JSON file
under the library root. Pixels stay in this process. RAW files are read for
decode and metadata copy; they are never opened for write.
"""

from __future__ import annotations

import errno
import hashlib
import json
import shutil
import os
import re
import secrets
import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from aos_photo.delivery_recovery import PublishedFiles, validate_saved
from aos_photo.gallery import write_gallery
from aos_engine import display_p3
from aos_engine.activity import activity
from aos_engine.exporting import delivery_metadata, export_image, publish_unique
from aos_engine.export_presets import composite_stamp, selected_frames
from aos_engine.geometry import apply_geometry, apply_geometry_pair, is_identity, normalize_recipe
from aos_engine.framing import social_frame
from aos_engine.pipeline import _atomic_image_path, apply_develop
from aos_engine.raw_decode import JPEG_SUFFIXES, normalize_raf, render_camera, render_full

BUILTIN = [
    {
        "id": "print",
        "name": "Full-Res Print JPEG",
        "format": "jpeg",
        "quality": 95,
        "resize_mode": "none",
        "long_edge": None,
        "short_edge": None,
        "percent": None,
        "sharpen": "off",
        "icc": "srgb",
        "xmp": False,
        "builtin": True,
    },
    {
        "id": "web",
        "name": "Web Delivery 2048px",
        "format": "jpeg",
        "quality": 85,
        "resize_mode": "long_edge",
        "long_edge": 2048,
        "short_edge": None,
        "percent": None,
        "sharpen": "standard",
        "icc": "srgb",
        "xmp": False,
        "builtin": True,
    },
    {
        "id": "social",
        "name": "Social 4:5",
        "format": "jpeg",
        "quality": 88,
        "resize_mode": "long_edge",
        "long_edge": 1350,
        "short_edge": None,
        "percent": None,
        "sharpen": "low",
        "aspect": "4:5",
        "icc": "srgb",
        "xmp": False,
        "builtin": True,
    },
    {
        "id": "archive",
        "name": "Archival 16-bit TIFF",
        "format": "tiff",
        "quality": None,
        "resize_mode": "none",
        "long_edge": None,
        "short_edge": None,
        "percent": None,
        "sharpen": "off",
        "icc": "srgb",
        "xmp": False,
        "builtin": True,
    },
    {
        "id": "xmp",
        "name": "Lightroom XMP Sidecars",
        "format": "xmp",
        "quality": None,
        "resize_mode": "none",
        "long_edge": None,
        "short_edge": None,
        "percent": None,
        "sharpen": "off",
        "icc": None,
        "xmp": True,
        "builtin": True,
    },
]

if display_p3.PROFILE.is_file():
    archive = next(item for item in BUILTIN if item["id"] == "archive")
    BUILTIN.append({**archive, "id": "display-p3", "name": "Wide-gamut print", "icc": "display-p3"})


def _profile(fmt, value):
    if value in (None, "srgb"):
        return None if fmt == "xmp" else "srgb"
    if value != "display-p3" or fmt != "tiff":
        raise ValueError("Display P3 requires a 16-bit TIFF preset.")
    display_p3.profile_bytes()
    return value


TEMPLATES = [
    "{original}",
    "{shoot}_{seq:04d}",
    "{date}_{shoot}_{seq:04d}",
    "{original}_{preset}",
    "{shoot}_{rating}_{seq:04d}",
]

SHARPEN = {
    "off": 0.0,
    "low": 0.28,
    "standard": 0.48,
    "high": 0.78,
}

PLACEMENTS = {
    "bottom right": "se",
    "bottom left": "sw",
    "bottom center": "s",
    "center": "center",
    "se": "se",
    "sw": "sw",
    "s": "s",
    "br": "se",
    "bl": "sw",
    "bc": "s",
}

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
_SEQ = re.compile(r"\{seq(?::0?(\d+)d)?\}")
_PROGRESS: dict[str, dict] = {}
_PROGRESS_LOCK = threading.Lock()
RAW_SUFFIXES = {".arw", ".cr2", ".cr3", ".nef", ".nrw", ".raf", ".dng", ".rw2", ".orf", ".sr2", ".pef", ".srw"}


def builtin_ids() -> set[str]:
    return {item["id"] for item in BUILTIN}


def preset_by_id(preset_id: str, custom: list[dict] | None = None) -> dict:
    for item in list(custom or []) + BUILTIN:
        if item.get("id") == preset_id:
            return dict(item)
    raise KeyError(preset_id)


def safe_token(value: str) -> str:
    text = _SAFE.sub("-", (value or "").strip())
    return text.strip("-._") or "photo"


def export_stem(
    template: str,
    *,
    original: str,
    shoot: str,
    seq: int,
    date: str,
    rating: int | str | None = 0,
    preset: str = "",
) -> str:
    """Fill a naming template. Unknown braces are dropped after substitution."""
    chosen = template if template else "{original}"
    seq_n = max(0, int(seq))
    rating_text = "0" if rating in (None, "") else str(int(rating) if str(rating).isdigit() else rating)

    def seq_replace(match: re.Match[str]) -> str:
        width = int(match.group(1) or 0)
        if width > 12:
            raise ValueError("Use up to 12 digits for the sequence number.")
        return f"{seq_n:0{width}d}" if width else str(seq_n)

    stem = _SEQ.sub(seq_replace, chosen)
    values = {
        "{original}": safe_token(Path(original).stem),
        "{shoot}": safe_token(shoot),
        "{date}": safe_token(date),
        "{rating}": safe_token(rating_text),
        "{preset}": safe_token(preset) if preset else "",
        "{seq4}": f"{seq_n:04d}",
        "{seq3}": f"{seq_n:03d}",
    }
    for key, value in values.items():
        stem = stem.replace(key, value)
    stem = safe_token(stem.replace("__", "_"))
    return stem or "photo"


def preview_name(
    template: str,
    *,
    original: str = "IMG_0001.ARW",
    shoot: str = "Shoot",
    seq: int = 1,
    date: str = "20261024",
    rating: int | str | None = 0,
    preset: str = "print",
    suffix: str = ".jpg",
) -> str:
    stem = export_stem(
        template,
        original=original,
        shoot=shoot,
        seq=seq,
        date=date,
        rating=rating,
        preset=preset,
    )
    ext = suffix if suffix.startswith(".") else f".{suffix}"
    return f"{stem}{ext}"


def unique_path(dest: Path) -> Path:
    """Never overwrite. Collisions become name-2, name-3, …"""
    dest = Path(dest)
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    index = 2
    while True:
        candidate = dest.with_name(f"{stem}-{index}{suffix}")
        if not candidate.exists():
            return candidate
        index += 1


def crop_aspect(image: np.ndarray, aspect: str | None) -> np.ndarray:
    """Center-crop to an aspect such as 4:5. Original pixels stay unstretched."""
    if not aspect or ":" not in str(aspect):
        return image
    wide, tall = str(aspect).split(":", 1)
    try:
        target = float(wide) / float(tall)
    except (TypeError, ValueError, ZeroDivisionError):
        return image
    if target <= 0:
        return image
    height, width = image.shape[:2]
    current = width / max(height, 1)
    if abs(current - target) < 0.002:
        return image
    if current > target:
        new_w = max(1, int(round(height * target)))
        left = max(0, (width - new_w) // 2)
        return image[:, left : left + new_w]
    new_h = max(1, int(round(width / target)))
    top = max(0, (height - new_h) // 2)
    return image[top : top + new_h, :]


def resize_image(
    image: np.ndarray,
    *,
    mode: str | None = None,
    long_edge: int | None = None,
    short_edge: int | None = None,
    percent: float | None = None,
    allow_upscale: bool = False,
) -> np.ndarray:
    """Resize by long edge, short edge, or percent. Upscale only when asked."""
    height, width = image.shape[:2]
    chosen = (mode or "none").lower().replace("-", "_")
    scale = 1.0
    if chosen in {"long_edge", "long"} and long_edge:
        longest = max(height, width)
        scale = float(long_edge) / float(longest)
    elif chosen in {"short_edge", "short"} and short_edge:
        shortest = min(height, width)
        scale = float(short_edge) / float(shortest)
    elif chosen in {"percent", "percentage"} and percent:
        scale = float(percent) / 100.0
    elif long_edge and chosen in {"none", ""}:
        longest = max(height, width)
        if longest > int(long_edge) or allow_upscale:
            scale = float(long_edge) / float(longest)
    if scale <= 0:
        return image
    if scale > 1.0 and not allow_upscale:
        return image
    if abs(scale - 1.0) < 1e-6:
        return image
    new_w = max(1, int(round(width * scale)))
    new_h = max(1, int(round(height * scale)))
    if new_w == width and new_h == height:
        return image
    if new_w * new_h > max(120_000_000, width * height) or max(new_w, new_h) > 65535:
        raise ValueError("Requested output is too large. Reduce the resize value.")
    method = cv2.INTER_AREA if scale < 1 else cv2.INTER_LANCZOS4
    resized = cv2.resize(image, (new_w, new_h), interpolation=method)
    return np.clip(resized, 0, 1, out=resized)


def sharpen_level(name: str | float | int | None) -> float:
    if name is None or name is False:
        return 0.0
    if isinstance(name, (int, float)) and not isinstance(name, bool):
        return max(0.0, float(name))
    key = str(name).strip().lower()
    if key in SHARPEN:
        return SHARPEN[key]
    try:
        return max(0.0, float(key))
    except ValueError:
        return 0.0


def sharpen_output(image: np.ndarray, level: str | float | int | None) -> np.ndarray:
    """Subtle unsharp mask. Off leaves the frame untouched."""
    amount = sharpen_level(level)
    if amount <= 0:
        return image
    percent = int(round(min(180.0, max(20.0, amount * 160.0))))
    radius = 1.1 if amount < 0.6 else 1.4
    detail = cv2.GaussianBlur(image, (0, 0), radius)
    np.subtract(image, detail, out=detail)
    for start in range(0, image.shape[0], 256):
        strip = detail[start:start+256]
        strip[np.abs(strip) < 2 / 255] = 0
    detail *= percent / 100
    detail += image
    return np.clip(detail, 0, 1, out=detail)


def _font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
    )
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size=max(8, int(size)))
    try:
        return ImageFont.load_default(size=max(8, int(size)))
    except TypeError:
        return ImageFont.load_default()


def apply_watermark(image: np.ndarray, mark: dict | None) -> np.ndarray:
    """Subtle text watermark. Opacity is clamped to 5–80% when a mark is drawn."""
    if not mark:
        return image
    text = str(mark.get("text") or "").strip()
    if not text:
        return image
    opacity = float(mark.get("opacity", 28))
    opacity = min(80.0, max(5.0, opacity)) / 100.0
    scale = min(40.0, max(4.0, float(mark.get("scale", 12)))) / 100.0
    margin_pct = min(12.0, max(0.5, float(mark.get("margin", 3)))) / 100.0
    height, width = image.shape[:2]
    target = max(12, int(min(width, height) * scale))
    font = _font(target)
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    bbox = draw.textbbox((0, 0), text, font=font)
    stamp_w = max(1, bbox[2] - bbox[0] + 8)
    stamp_h = max(1, bbox[3] - bbox[1] + 8)
    stamp = Image.new("RGBA", (stamp_w, stamp_h), (0, 0, 0, 0))
    ImageDraw.Draw(stamp).text((4 - bbox[0], 4 - bbox[1]), text, fill=(255, 255, 255, 255), font=font)
    raw_anchor = str(mark.get("placement") or mark.get("anchor") or "Bottom Right")
    anchor = PLACEMENTS.get(raw_anchor.strip().lower(), "se")
    margin = int(min(width, height) * margin_pct)
    if anchor == "center":
        pos = ((width - stamp.width) // 2, (height - stamp.height) // 2)
    elif anchor == "sw":
        pos = (margin, height - stamp.height - margin)
    elif anchor == "s":
        pos = ((width - stamp.width) // 2, height - stamp.height - margin)
    else:
        pos = (width - stamp.width - margin, height - stamp.height - margin)
    return composite_stamp(image, stamp, pos, opacity)


_preset_lock = threading.RLock()


class PresetStore:
    """Custom export presets on disk as JSON. Built-ins are never deleted."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.path = self.root / "export-presets.json"

    def load_custom(self) -> list[dict]:
        if not self.path.is_file():
            return []
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        rows = payload.get("custom") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            return []
        return [dict(row) for row in rows if isinstance(row, dict) and row.get("id")]

    def save_custom(self, rows: list[dict]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps({"custom": rows}, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def list_all(self) -> dict:
        custom = self.load_custom()
        return {
            "builtin": [dict(item) for item in BUILTIN],
            "custom": custom,
            "templates": list(TEMPLATES),
            "sharpen": list(SHARPEN),
            "placements": ["Bottom Right", "Bottom Left", "Bottom Center", "Center"],
        }

    def upsert(self, body: dict) -> dict:
        with _preset_lock:
            return self._save(body)

    def _save(self, body: dict) -> dict:
        name = str(body.get("name") or "").strip()
        if not name:
            raise ValueError("A preset needs a name.")
        preset_id = str(body.get("id") or "").strip()
        if preset_id in builtin_ids():
            raise ValueError("Built-in presets stay as they are.")
        if not preset_id:
            preset_id = "custom-" + safe_token(name).lower()
            if any(item["id"] == preset_id for item in self.load_custom()):
                raise ValueError("A preset already uses this name. Choose another name.")
        fmt = str(body.get("format") or "jpeg").lower()
        if fmt in {"jpg", "jpeg"}:
            fmt = "jpeg"
        elif fmt in {"tif", "tiff"}:
            fmt = "tiff"
        elif fmt == "xmp":
            fmt = "xmp"
        else:
            raise ValueError("Export format is jpeg, tiff, or xmp.")
        item = {
            "id": preset_id,
            "name": name,
            "format": fmt,
            "quality": None if fmt != "jpeg" else int(body.get("quality") or 90),
            "resize_mode": str(body.get("resize_mode") or ("long_edge" if body.get("long_edge") else "none")),
            "long_edge": int(body["long_edge"]) if body.get("long_edge") else None,
            "short_edge": int(body["short_edge"]) if body.get("short_edge") else None,
            "percent": float(body["percent"]) if body.get("percent") else None,
            "allow_upscale": body.get("allow_upscale") is True,
            "sharpen": str(body.get("sharpen") or "off"),
            "aspect": str(body["aspect"]) if body.get("aspect") else None,
            "icc": _profile(fmt, body.get("icc")),
            "xmp": bool(body.get("xmp") or fmt == "xmp"),
            "builtin": False,
        }
        custom = [row for row in self.load_custom() if row.get("id") != preset_id]
        custom.append(item)
        self.save_custom(custom)
        return item

    def delete(self, preset_id: str) -> dict:
        with _preset_lock:
            return self._delete(preset_id)

    def _delete(self, preset_id: str) -> dict:
        if preset_id in builtin_ids():
            raise ValueError("Built-in presets cannot be deleted.")
        custom = self.load_custom()
        kept = [row for row in custom if row.get("id") != preset_id]
        if len(kept) == len(custom):
            raise KeyError(preset_id)
        self.save_custom(kept)
        return {"deleted": preset_id, "custom": kept}


def set_progress(job_id: str, **fields) -> dict:
    with _PROGRESS_LOCK:
        row = dict(_PROGRESS.get(job_id) or {})
        row.update(fields)
        row["job_id"] = job_id
        _PROGRESS[job_id] = row
        return dict(row)


def clear_progress(job_id: str) -> None:
    with _PROGRESS_LOCK:
        _PROGRESS.pop(job_id, None)


def get_progress(job_id: str) -> dict | None:
    with _PROGRESS_LOCK:
        row = _PROGRESS.get(job_id)
        return dict(row) if row else None


def _open_raw_readonly(path: Path) -> None:
    """Confirm the RAW can be read. The handle is closed before decode."""
    raw = Path(path)
    if raw.suffix.lower() not in RAW_SUFFIXES:
        return
    with raw.open("rb") as handle:
        handle.read(16)


def _render_developed(engine, frame: dict, *, wide=False) -> np.ndarray | None:
    pred = engine.prediction(frame["id"])
    if not pred:
        return None
    raw_path = Path(frame["path"])
    _open_raw_readonly(raw_path)
    linear = None
    wide_raw = wide and raw_path.suffix.lower() not in JPEG_SUFFIXES
    excess = None
    patch = engine.db.query_one(
        "SELECT id, out_path FROM blink_patches WHERE hero_frame_id=? AND undone_at IS NULL ORDER BY created_at DESC LIMIT 1",
        (frame["id"],),
    )
    if (patch or {}).get("id") != (frame.get("blink_patch") or {}).get("id"):
        raise ValueError("Eye repair changed. Start a new export.")
    if patch and patch.get("out_path") and Path(patch["out_path"]).is_file():
        try:
            from aos_engine.blinkfix import read_linear_tiff

            linear = read_linear_tiff(patch["out_path"])
            if wide and not wide_raw:
                linear = linear @ display_p3.from_srgb().T
        except OSError:
            linear = None
    if patch and linear is None:
        raise OSError("Repair unavailable. Restore or undo it in Cull.")
    if linear is None and frame.get("preview_only"):
        return None
    if linear is None:
        if wide_raw:
            linear = display_p3.raw_source(raw_path)
            excess = linear
        else:
            linear = display_p3.render_jpeg(raw_path) if wide else render_full(raw_path)
        normalize_raf(linear, frame.get("raf_ev"))
    from aos_engine.sony_white import render_values

    values = render_values(frame["id"], pred.get("sliders"), engine._develop_values(frame["id"], pred))
    rendered = apply_develop(
        linear,
        values,
        frame.get("as_shot_temp") or 5500,
        frame.get("as_shot_tint") or 0,
        camera=render_camera(frame),
        retain_negative=excess is not None,
    )
    recipe = pred.get("crop") if isinstance(pred.get("crop"), dict) else None
    if excess is not None:
        display_p3.raw_chroma(excess, rendered, values, frame.get("as_shot_temp") or 5500,
                              frame.get("as_shot_tint") or 0, camera=render_camera(frame))
    del linear
    rendered = engine._apply_local(rendered, pred, frame)
    if excess is not None and not is_identity(recipe):
        rendered, excess = apply_geometry_pair(rendered, excess, recipe)
    else:
        rendered = apply_geometry(rendered, recipe)
    graded = engine._grade(frame, rendered)
    return display_p3.finish_raw(graded, excess) if wide_raw else graded


def _preset_resize(preset: dict, override: dict | None) -> dict:
    body = dict(override or {})
    mode = body.get("mode") or body.get("resize_mode") or preset.get("resize_mode") or "none"
    return {
        "mode": mode,
        "long_edge": body.get("long_edge", preset.get("long_edge")),
        "short_edge": body.get("short_edge", preset.get("short_edge")),
        "percent": body.get("percent", preset.get("percent")),
        "allow_upscale": bool(body.get("allow_upscale", preset.get("allow_upscale", False))),
    }


def _sidecar_text(engine, shoot_id, frame):
    result = engine.write_xmp(shoot_id, delivery_frame=frame)
    if result.get("failures"):
        raise OSError(result["failures"][0]["error"])
    return result.get("text")


def _image_link(receipt, key, fingerprint):
    record = receipt.before_link(key, bool(fingerprint), fingerprint)

    def check(tmp, candidate):
        if fingerprint and any(os.path.lexists(candidate.with_suffix(ext)) for ext in (".xmp", ".XMP")):
            return False
        record(tmp, candidate)

    return check


def _copy_xmp(engine, shoot_id: str, frame: dict, dest_dir: Path, stem: str, before_link=None,
              *, paired=False, text=None, expected=None) -> Path | None:
    if text is None:
        text = _sidecar_text(engine, shoot_id, frame)
    if not text:
        return None
    if expected and hashlib.sha256(text.encode()).hexdigest() != expected:
        raise ValueError("Edits changed after the image was saved. Start a new paired export.")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{stem}.xmp"
    tmp = _atomic_image_path(dest)
    try:
        tmp.write_text(text, encoding="utf-8")
        if paired:
            # After image publication the stem is fixed, including on retry.
            if before_link:
                before_link(tmp, dest)
            try:
                os.link(tmp, dest)
            except FileExistsError as exc:
                raise ValueError(f"{dest.name} already exists. Review the sidecar before retrying.") from exc
            return dest
        return publish_unique(tmp, dest, before_link)
    finally:
        tmp.unlink(missing_ok=True)


# Keep room for the catalog, job checkpoint and other applications.
EXPORT_RESERVE = 1024**3


def delivery_storage(root: Path) -> dict:
    target = Path(root) / "exports"
    try:
        free = shutil.disk_usage(target if target.is_dir() else root).free
    except OSError:
        free = None  # Some remote volumes cannot report capacity.
    return {"free_bytes": free, "reserve_bytes": EXPORT_RESERVE}


def _check_space(root: Path, staging_bytes: int = 0) -> None:
    storage = delivery_storage(root)
    if storage["free_bytes"] is not None and storage["free_bytes"] < EXPORT_RESERVE + staging_bytes:
        raise OSError(errno.ENOSPC, "Insufficient space for export")


@activity("Studio—Y Photo - Delivering photos")
def requested_presets(root, body):
    if "frame_ids" in body and body["frame_ids"] is None:
        raise ValueError("Missing photo selection.")
    keys = [key for key in ("preset_ids", "presets", "preset") if key in body]
    if len(keys) > 1:
        raise ValueError("Specify one set of export presets.")
    ids = body[keys[0]] if keys else ["print"]
    if isinstance(ids, str):
        ids = [ids]
    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or not i for i in ids):
        raise ValueError("Choose an export preset.")
    custom = PresetStore(root).load_custom()
    try:
        return [preset_by_id(item, custom) for item in dict.fromkeys(ids)]
    except KeyError as exc:
        raise ValueError("This export preset is unavailable. Choose another preset.") from exc


def preflight_delivery(engine, shoot_id, body):
    """Check before queueing so a bad request cannot supersede a resumable job."""
    settings = requested_presets(engine.root, body)
    frames = engine.db.query("SELECT id FROM frames WHERE shoot_id=? ORDER BY sort_index,filename,id", (shoot_id,))
    if not frames:
        raise ValueError("Choose photos to export.")
    selected_frames(frames, body.get("frame_ids"))
    if body.get("frame_ids") is None:
        # Freeze the original scope even if more photos arrive before the worker runs.
        body = {**body, "frame_ids": [f["id"] for f in frames]}
    return body, settings


def run_delivery(engine, shoot_id: str, body: dict, job_id: str | None = None, *, journal=None, queued_settings=None) -> dict:
    """Export one or more presets. Each preset writes to its own folder."""
    previous = {}
    if body.get("resume_job"):
        previous = engine.get_job(str(body["resume_job"])) or {}
        if (previous.get("shoot_id") != shoot_id or previous.get("kind") != "export"
                or previous.get("status") not in {"done", "cancelled"}):
            raise ValueError("This export cannot be resumed.")
        previous = previous.get("result") or {}
        if not previous.get("remaining") or "plan" not in previous:
            raise ValueError("No unfinished files to export.")
        validate_saved(previous)
        body = previous["plan"]
    presets = previous.get("settings") or requested_presets(engine.root, body)
    if queued_settings is not None and queued_settings != presets:
        raise ValueError("An export preset changed. Review the settings before exporting.")
    metadata = delivery_metadata(body)
    if not metadata.include_source and any(p["format"] == "xmp" or p.get("xmp") for p in presets):
        raise ValueError("Remove XMP sidecars to omit source metadata.")
    if metadata.packet and all(p["format"] == "xmp" for p in presets):
        raise ValueError("Choose a JPEG or TIFF preset to embed IPTC fields.")
    for preset in presets:
        _profile(preset["format"], preset.get("icc"))
    frames = engine.list_frames(shoot_id)
    start = body.get("sequence_start", 1)
    limit = body.get("jpeg_max_bytes")
    if type(start) is not int or not 1 <= start <= 999999999:
        raise ValueError("Invalid start number.")
    if limit is not None and (type(limit) is not int or not 100000 <= limit <= 100000000):
        raise ValueError("JPEG limit must be between 0.1 and 100 MB.")
    frame_ids = body.get("frame_ids")
    frames = selected_frames(frames, frame_ids)
    shoot = engine.get_shoot(shoot_id) or {}
    date = str(shoot.get("shot_at") or "")[:10].replace("-", "") or "undated"
    template = str(body.get("template") or "{original}")
    output_mode = str(body.get("output_mode") or "subfolder")
    watermark = body.get("watermark") if isinstance(body.get("watermark"), dict) else None
    resize_override = body.get("resize") if isinstance(body.get("resize"), dict) else None
    sharpen_override = body.get("sharpen")
    export_root = Path(engine.root) / "exports" / shoot_id
    studio_delivery = "studio_delivery" in body
    if studio_delivery:
        from .studio_delivery import publication_check, verify
        expected = {}
        export_root = verify(engine, shoot_id, body, previous, expected=expected)
        if [f["id"] for f in frames] != frame_ids:
            raise ValueError("Selection changed. Review the export again.")
        if not previous:
            export_root.mkdir(mode=0o700, parents=True, exist_ok=False)
        output_mode = "plain" if len(presets) == 1 else "subfolder"
    else:
        export_root.mkdir(parents=True, exist_ok=True)
    framing = body.get("framing", "smart")
    overrides = body.get("framing_overrides", {})
    if not isinstance(overrides, dict) or any(m not in ("smart", "fit", "center") for m in overrides.values()):
        raise ValueError("Invalid per-photo framing")
    if framing not in ("smart", "fit", "center"):
        raise ValueError("Unknown framing option")
    gallery = body.get("gallery") is True
    if gallery:
        if len(presets) != 1 or presets[0]["format"] != "jpeg" or presets[0].get("xmp"):
            raise ValueError("Choose one JPEG preset without sidecars for a gallery.")
        if not frames:
            raise ValueError("Choose photos for the gallery.")
        if studio_delivery:
            folder = export_root
        elif previous:
            folder = Path(previous["output_folder"])
            if folder.parent != export_root or folder.is_symlink() or not folder.is_dir():
                raise ValueError("The original gallery folder is unavailable.")
        else:
            # Reserve a fresh folder so unrelated earlier exports never travel with a gallery.
            stem = safe_token(shoot.get("name") or "Shoot")[:80] + "-Proofs"
            number = 1
            while True:
                folder = export_root / (stem if number == 1 else f"{stem}-{number}")
                try:
                    folder.mkdir()
                    break
                except FileExistsError:
                    number += 1
        export_root = folder
        output_mode = "gallery"
    order = previous.get("order") or [frame["id"] for frame in frames]
    # A completed variant must never be paired with a different repair on resume.
    repairs = {f["id"]: f["blink_patch"]["id"] for f in frames if f.get("blink_patch")}
    if previous and repairs != previous.get("repairs", {}):
        raise ValueError("Eye repairs changed. Start a new export to keep the set consistent.")
    by_id = {frame["id"]: frame for frame in frames}
    pending = {(item[0], item[1]): item[2] for item in previous.get("remaining", [])}
    if not previous:
        pending = {(fid, preset["id"]): None for fid in order for preset in presets}
    if any(fid not in by_id for fid, _ in pending):
        raise ValueError("A photo in this export is no longer in the shoot.")
    total = max(1, len(order) * len(presets))
    completed = total - len(pending)
    check = publication_check(engine, shoot_id, expected, export_root) if studio_delivery else None
    receipt = PublishedFiles(previous, journal, check)
    written = receipt.files
    # Record actual publication order. A retry may fill a gap in the middle of
    # a batch, so neither sequence numbers nor sorting can recover this later.
    proof = {}
    if gallery and (not written or previous.get("gallery_code")):
        proof = {"gallery_code": previous.get("gallery_code") or secrets.token_hex(12),
                 "gallery_frames": list(previous.get("gallery_frames", []))}
        if len(proof["gallery_frames"]) != len(written):
            raise ValueError("Incomplete gallery receipt. Start a new delivery.")
    skipped: list[dict] = []
    cancelled = False
    low_space = False

    fingerprints = dict(previous.get("sidecar_fingerprints", {}))
    # Keep eligible sRGB JPEGs on the same path across cancel, restart and retry.
    # Files that need Studio-only edits still use the native developer.
    use_adobe = previous.get("use_adobe")
    if use_adobe is None:
        from aos_engine.adobe_proxy import converter
        use_adobe = any(p["format"] == "jpeg" and (p.get("icc") or "srgb") == "srgb"
                        for p in presets) and converter() is not None
    if journal:
        journal.start(dict(plan=body, repairs=repairs, use_adobe=use_adobe, **proof, sidecar_fingerprints=fingerprints, settings=presets, order=order, total=total,
                           output_folder=str(export_root), files=written, origins=receipt.origins,
                           sizes=previous.get("sizes", []), identities=previous.get("identities", []),
                           remaining=[[fid, pid, stem] for (fid, pid), stem in pending.items()]))

    def tick(filename: str, preset_name: str) -> None:
        message = f"{completed} / {total} · {filename} · {preset_name}"
        payload = {
            "completed": completed,
            "total": total,
            "current_filename": filename,
            "preset_name": preset_name,
            "output_folder": str(export_root),
            "file_count": len(written),
            "status": "running",
            "message": message,
        }
        if job_id:
            set_progress(job_id, **payload)
            engine.update_job(
                job_id,
                progress=completed / total,
                step="export",
                message=message,
            )

    if job_id:
        set_progress(
            job_id,
            completed=0,
            total=total,
            current_filename="",
            preset_name=presets[0]["name"],
            output_folder=str(export_root),
            file_count=0,
            status="running",
            message=f"0 / {total}",
        )

    for index, fid in enumerate(order, start=1):
        frame = by_id.get(fid)
        # Develop once per photo and keep only this frame across delivery variants.
        master = None
        master_space = None
        for preset in presets:
            key = (fid, preset["id"])
            if key not in pending:
                continue
            folder = export_root / safe_token(preset["id"]) if output_mode not in {"suffix", "gallery", "plain"} or len(presets) > 1 else export_root
            filename = str(frame.get("filename") or frame["id"])
            if job_id and engine.is_cancelled(job_id):
                cancelled = True
                break
            tick(filename, preset["name"])
            stem = export_stem(
                template,
                original=filename,
                shoot=str(shoot.get("name") or "shoot"),
                seq=index+start-1,
                date=date,
                rating=frame.get("rating") or 0,
                preset=preset["id"],
            )
            if output_mode == "suffix" and "{preset}" not in template:
                stem = f"{stem}_{safe_token(preset['id'])}"
            try:
                _check_space(engine.root)
                folder.mkdir(parents=True, exist_ok=True)
                if preset.get("format") == "xmp" or pending[key]:
                    stem = pending[key] or stem
                    paired = bool(pending[key])
                    sidecar = str(folder / f"{stem}.xmp")
                    record = receipt.before_link(key)
                    if paired:
                        path = _copy_xmp(engine, shoot_id, frame, folder, stem, record,
                                         paired=True, expected=fingerprints.get(sidecar))
                    else:
                        path = _copy_xmp(engine, shoot_id, frame, folder, stem, record)
                    if path and paired:
                        fingerprints.pop(sidecar, None)
                    if path is None:
                        skipped.append({"frame_id": frame["id"], "filename": filename, "preset": preset["id"], "error": "not edited"})
                    else:
                        receipt.append(path)
                        del pending[key]
                else:
                    space = preset.get("icc") or "srgb"
                    # A JPEG working render must never feed a later 16-bit TIFF.
                    output_kind = (space, preset.get("format") == "tiff")
                    if master is None or output_kind != master_space:
                        # Keep one full-resolution render at a time. A failed
                        # decode must never reuse pixels from the other space.
                        master = None
                        if use_adobe and output_kind == ("srgb", False):
                            from aos_engine.adobe_develop import print_pixels
                            master = print_pixels(engine, frame, require_converter=True)
                        if master is None:
                            master = (_render_developed(engine, frame, wide=True)
                                      if space == "display-p3" else _render_developed(engine, frame))
                        master_space = output_kind
                    rendered = master
                    if rendered is None:
                        skipped.append({"frame_id": frame["id"], "filename": filename, "preset": preset["id"], "error": "not edited"})
                    else:
                        aspect = preset.get("aspect")
                        if aspect:
                            current = normalize_recipe((engine.prediction(fid) or {}).get("crop"))
                            if aspect == "4:5":
                                rendered, _ = social_frame(rendered, frame, current, overrides.get(fid, framing))
                            elif is_identity(current) or (current["aspect"] in {"original", "free"} and not current["crop"]):
                                rendered = crop_aspect(rendered, str(aspect))
                        resize = _preset_resize(preset, resize_override)
                        rendered = resize_image(
                            rendered,
                            mode=str(resize.get("mode") or "none"),
                            long_edge=int(resize["long_edge"]) if resize.get("long_edge") else None,
                            short_edge=int(resize["short_edge"]) if resize.get("short_edge") else None,
                            percent=float(resize["percent"]) if resize.get("percent") else None,
                            allow_upscale=bool(resize.get("allow_upscale")),
                        )
                        level = sharpen_override if sharpen_override not in (None, "") else preset.get("sharpen")
                        rendered = sharpen_output(rendered, level)
                        rendered = apply_watermark(rendered, watermark)
                        fmt = "tiff" if preset.get("format") == "tiff" else "jpeg"
                        ext = "tif" if fmt == "tiff" else "jpg"
                        dest = folder / f"{stem}.{ext}"
                        quality = int(preset.get("quality") or 95)
                        # TIFF holds three 16-bit channels. Allow for the temporary
                        # copy created during metadata transfer as well.
                        if fmt == "tiff":
                            _check_space(engine.root, rendered.size * 4)
                        text = _sidecar_text(engine, shoot_id, frame) if preset.get("xmp") else None
                        if preset.get("xmp") and not text:
                            raise ValueError("Could not prepare the matching XMP sidecar.")
                        fingerprint = hashlib.sha256(text.encode()).hexdigest() if text else None
                        profile = display_p3.profile_bytes() if space == "display-p3" else None
                        path = export_image(rendered, Path(frame["path"]), dest, fmt, quality=quality,
                                            **({"max_bytes": limit} if limit and fmt == "jpeg" else {}),
                                            **({"metadata": metadata} if metadata.packet or not metadata.include_source else {}),
                                            tiff_profile=profile, preserve_existing=True,
                                            before_link=_image_link(receipt, key, fingerprint))
                        receipt.append(path)
                        if proof:
                            proof["gallery_frames"].append(fid)
                        if preset.get("xmp"):
                            pending[key] = path.stem
                            sidecar = str(path.with_suffix(".xmp"))
                            fingerprints[sidecar] = fingerprint
                            extra = _copy_xmp(engine, shoot_id, frame, folder, path.stem,
                                              receipt.before_link(key),
                                              paired=True, text=text)
                            fingerprints.pop(sidecar, None)
                            if not extra:
                                raise OSError("Could not stage the XMP sidecar")
                            receipt.append(extra)
                        del pending[key]
                        del rendered
            except Exception as exc:
                if isinstance(exc, OSError) and exc.errno in (errno.ENOSPC, errno.EDQUOT):
                    low_space = True
                    break
                skipped.append({"frame_id": frame["id"], "filename": filename, "preset": preset["id"], "error": str(exc) or "could not write"})
            completed += 1
            tick(filename, preset["name"])
            if job_id and engine.is_cancelled(job_id):
                cancelled = True
                break
        if cancelled or low_space:
            break

    result = {
        "sizes": receipt.sizes,
        "identities": receipt.identities,
        "origins": receipt.origins,
        "low_space": low_space,
        "cancelled": cancelled,
        "files": written,
        "count": len(written),
        "file_count": len(written),
        "skipped": skipped,
        "output_folder": str(export_root),
        "presets": [item["id"] for item in presets],
        "completed": completed,
        "total": total,
    }
    validate_saved(result)
    if gallery:
        result.update(proof)
        result["gallery_folder"] = export_root.name
        if not pending and not cancelled:
            try:
                result["gallery"] = str(write_gallery(export_root, written, shoot.get("name") or "Photos",
                                                      code=proof.get("gallery_code")))
            except (OSError, ValueError) as exc:
                result["gallery_error"] = str(exc)
            validate_saved(result)
    if pending:
        result.update(plan=body, repairs=repairs, use_adobe=use_adobe, settings=presets, order=order, sidecar_fingerprints=fingerprints,
                      remaining=[[fid, pid, stem] for (fid, pid), stem in pending.items()])
    if job_id:
        status = "cancelled" if cancelled else "done"
        message = (
            f"Cancelled after {len(written)} files"
            if cancelled
            else f"{len(written)} files in {export_root}"
        )
        if low_space:
            message = "Export paused. Free up space and resume."
        set_progress(
            job_id,
            completed=completed,
            total=total,
            current_filename="",
            preset_name="",
            output_folder=str(export_root),
            file_count=len(written),
            status=status,
            message=message,
            result=result,
        )
        if cancelled:
            engine.update_job(
                job_id,
                status="cancelled",
                step="cancelled",
                message=message,
                result_json=json.dumps(result),
                progress=completed / total,
            )
    return result
