"""Adobe development of private working copies. Never mutate a prediction."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
import struct
import hashlib
import io
import math
import os
import shutil
import subprocess
import threading
from pathlib import Path
from weakref import WeakValueDictionary
from xml.etree import ElementTree

from PIL import Image

from . import adobe_proxy as proxy
from .raw_decode import atomic_write_bytes, content_hash, file_identity
from .training_edits import local_file

_slots = threading.BoundedSemaphore(2)
_active_locks = WeakValueDictionary()
_lock_guard = threading.Lock()
_EDGE = 2048


def _render_lock(engine, kind, key):
    # Only callers sharing a frame publication or the exact proof should
    # wait for one another. Hold a strong reference through acquisition and
    # release. Idle entries disappear with the last waiter, even on error.
    identity = (id(engine), kind, key)
    with _lock_guard:
        lock = _active_locks.get(identity)
        if lock is None:
            lock = _active_locks[identity] = threading.Lock()
        return lock


def _canonical_packet(text):
    # Match both disk and in-memory proofs on the complete XML, including
    # crops, masks and nested profiles. Never reduce it to global sliders.
    return ElementTree.canonicalize(text, with_comments=True)


def _plan(engine, fid):
    frame = engine.get_frame(fid)
    if not frame or frame.get("blink_patch") or frame.get("preview_only") or frame.get("inbound_json"):
        return None
    raw = Path(frame.get("path") or "")
    if raw.suffix.lower() not in proxy.RAW_SUFFIXES - {".dng"}:
        return None
    pred = engine.prediction(fid)
    # Studio-only masks must never disappear from the edited view.
    if not pred or pred.get("local") or raw.is_symlink() or not local_file(raw):
        return None
    identity = file_identity(raw)
    if not 1024 < identity[2] <= 512 * 1024**2 or identity[2] != frame.get("file_size"):
        return None
    if not str(frame.get("file_hash")).startswith("sha256:"):
        return None
    text = engine.write_xmp(frame["shoot_id"], delivery_frame=frame).get("text")
    if not text or len(text) > 2**20:
        return None
    # A first handoff can reorder XML attributes on the next merge. Retain
    # the actual packet for conversion and compare semantic content for reuse.
    canonical = _canonical_packet(text)
    orientation = frame.get("orientation") or 1
    digest = hashlib.sha256(str((identity, frame["file_hash"], orientation, canonical)).encode()).hexdigest()
    target = engine.root / "renders" / frame["shoot_id"] / f"{fid}-adobe-v4-{digest}.jpg"
    return raw, frame["file_hash"], text, target, orientation


def _current(engine, fid, plan):
    """A sidecar merge can reorder attributes while development is in flight."""
    latest = _plan(engine, fid)
    # Only the packet's serialization may differ. The target already binds
    # canonical XMP, file identity, source digest, orientation and cache version.
    return latest is not None and latest[:2] == plan[:2] and latest[3:] == plan[3:]


def _recipe(xml):
    root = ElementTree.fromstring(xml)
    ns = "{http://ns.adobe.com/camera-raw-settings/1.0/}"
    rdf = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
    keys = ("WhiteBalance", "Exposure2012", "Temperature", "Tint", "Contrast2012", "Saturation",
            "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012",
            "Texture", "Clarity2012", "Vibrance")
    # A Look, mask or history entry may carry its own copy of a slider.
    # Only the outer recipe describes the current global adjustment.
    graph = root if root.tag == rdf + "RDF" else root.find(rdf + "RDF")
    nodes = graph.findall(rdf + "Description") if graph is not None else [root]
    values = {}
    for node in nodes:
        for key in keys:
            name = ns + key
            fields = [child.text or "" for child in node.findall(name)]
            if name in node.attrib:
                fields.append(node.attrib[name])
            for field in fields:
                # As Shot deliberately omits Kelvin and tint. Adobe resolves
                # both values in the DNG, so verify the mode independently.
                if key == "WhiteBalance":
                    mode = field.strip()
                    if not mode or values.get(key, mode) != mode:
                        raise ValueError("Missing or conflicting white balance mode.")
                    values[key] = mode
                    continue
                value = float(field)
                if not math.isfinite(value) or (key in values and values[key] != value):
                    raise ValueError("Invalid or conflicting global adjustment.")
                values[key] = value
    return values


def _embedded_xmp(path):
    """Read tag 700 directly from a classic TIFF IFD0 in a staged Adobe DNG."""
    with path.open("rb") as stream:
        header = stream.read(8)
        if len(header) != 8 or header[:4] not in (b"II*\0", b"MM\0*"):
            return None
        endian = "<" if header[:2] == b"II" else ">"
        stream.seek(struct.unpack_from(endian + "I", header, 4)[0])
        count = stream.read(2)
        if len(count) != 2:
            return None
        entries = struct.unpack(endian + "H", count)[0]
        if not 0 < entries <= 4096:
            return None
        table = stream.read(entries * 12)
        if len(table) != entries * 12:
            return None
        for tag, kind, size, offset in struct.iter_unpack(endian + "HHII", table):
            if tag == 700 and kind == 1 and 4 < size <= 2**20:
                stream.seek(offset)
                data = stream.read(size)
                return data if len(data) == size else None
    return None


def _extract(dng, packet, *, full=False):
    import rawpy

    if not dng.is_file() or dng.is_symlink() or not 1024 < dng.stat().st_size < (768 if full else 48) * 1024**2:
        return None
    # A converter that silently ignored the sidecar can still return a valid DNG.
    embedded = _embedded_xmp(dng)
    if not embedded:
        result = subprocess.run(["exiftool", "-b", "-XMP", str(dng)], capture_output=True, timeout=5)
        if result.returncode or not result.stdout:
            return None
        embedded = result.stdout
    try:
        expected = _recipe(packet)
        if "Exposure2012" not in expected:
            return None
        actual = _recipe(embedded)
    except (ElementTree.ParseError, ValueError):
        return None
    if any(actual.get(k) != v for k, v in expected.items()):
        return None
    with rawpy.imread(str(dng)) as raw:
        thumb = raw.extract_thumb()
        if thumb.format != rawpy.ThumbFormat.JPEG:
            return None
        # A cropped Adobe preview is smaller than the sensor plane.
        with Image.open(io.BytesIO(thumb.data)) as image:
            if image.format != "JPEG":
                return None
            if full:
                # Refuse a thumbnail or a Smart Preview masquerading as a print master.
                size = max(raw.sizes.width, raw.sizes.height)
                if not _EDGE < max(image.size) <= size * 1.1:
                    return None
            elif not 768 <= max(image.size) <= _EDGE:
                return None
            # The caller decodes and validates the JPEG before returning pixels.
        return thumb.data


def _sensor_fits(engine, size):
    return shutil.disk_usage(engine.root).free >= 8 * 1024**3 + 4 * size


def _display_target(engine, plan):
    target = plan[3]
    # A full-quality cache hit requires no conversion workspace, even on
    # a nearly full disk. Only consult the smaller proof under pressure.
    if not target.is_symlink() and engine._preview_size(target):
        return target
    if _sensor_fits(engine, plan[0].stat().st_size):
        return target
    return target.with_name(target.stem + "-reduced.jpg")


def _render(engine, fid, plan, binary, target, changed):
    obsolete = False

    def superseded():
        nonlocal obsolete
        if not obsolete and changed.is_set():
            # Clear before reading so a second commit during validation
            # signals again. The same recipe can survive a redundant save.
            changed.clear()
            obsolete = not _current(engine, fid, plan)
        return obsolete

    data = _transient(engine, fid, plan, binary, plan[2], full=False,
                      require_sensor=target == plan[3], cancelled=superseded)
    if not data or not _current(engine, fid, plan):
        return None
    atomic_write_bytes(target, data)
    # Only evict old derivatives of this frame, never the native edit or user files.
    for old in target.parent.glob(f"{fid}-adobe-v4-*.jpg"):
        if old != target and not old.is_symlink() and old.stat().st_mtime < target.stat().st_mtime - 60:
            old.unlink(missing_ok=True)
    return str(target)


def preview(engine, fid, *, cached_only=False):
    """Cache only the saved 2048-pixel edit. Never publish a draft or export here."""
    try:
        plan = _plan(engine, fid)
        if not plan:
            return None
        target = _display_target(engine, plan)
        if target.is_file() and not target.is_symlink() and engine._preview_size(target):
            return str(target)
        if cached_only:
            return None
        with _render_lock(engine, "publish", fid):
            target = _display_target(engine, plan)
            if target.is_file() and not target.is_symlink() and engine._preview_size(target):
                return str(target) if _current(engine, fid, plan) else None
            # Only one publisher owns this frame. Subscribe before the
            # current-plan check to cover a commit during converter startup.
            ahead = getattr(engine, "review_ahead", None)
            changed = ahead.watch(fid) if ahead is not None else threading.Event()
            binary = proxy.converter()
            if binary and _current(engine, fid, plan):
                return _render(engine, fid, plan, binary, target, changed)
    except Exception as exc:
        engine.log(f"Adobe display preview unavailable: {type(exc).__name__}")
    return None


_cache_lock = threading.Lock()


@dataclass
class _Draft:
    adjustment: tuple[str, float]
    stop: threading.Event = field(default_factory=threading.Event)
    users: int = 0


_draft_lock = threading.Lock()


@contextmanager
def _latest(engine, fid, control, value):
    # Only cancel superseded interactive work. Identical requests can share
    # the proof lock, and a saved render or print never inherits this event.
    with _draft_lock:
        active = vars(engine).setdefault("_active_drafts", {})
        request = active.get(fid)
        if request is None or request.adjustment != (control, value):
            if request is not None:
                request.stop.set()
            request = active[fid] = _Draft((control, value))
        request.users += 1
    try:
        yield request.stop.is_set
    finally:
        with _draft_lock:
            request.users -= 1
            if not request.users and active.get(fid) is request:
                del active[fid]


def _transient(engine, fid, plan, binary, packet, *, full, cancelled=None, require_sensor=False,
               draft=False):
    """Share exact display proofs across pause and save, never with print."""
    if full:
        return _develop(engine, fid, plan, binary, packet, full=True)
    raw, expected, _, _, orientation = plan
    # The saved packet can change while the identical draft is rendering.
    # A changed source, renderer or XMP must always miss.
    source = file_identity(raw)
    renderer = file_identity(binary) if isinstance(binary, Path) else binary
    key = (fid, raw, source, expected, orientation, binary, renderer,
           hashlib.sha256(_canonical_packet(packet).encode()).digest())
    with _render_lock(engine, "proof", key):
        if cancelled and cancelled():
            return None
        with _cache_lock:
            cache = vars(engine).setdefault("_adobe_proofs", OrderedDict())
            data = cache.get(key)
            if data is not None:
                cache.move_to_end(key)
        if data is None:
            # Only sensor-size conversions can seed another request.
            sensor_size = _sensor_fits(engine, source[2])
            # Always lock the packet before taking a converter slot. Cache
            # hits and waiters for the same packet need no converter capacity.
            if not _slots.acquire(timeout=0.25 if draft else None):
                raise RuntimeError("Display renderer busy.")
            try:
                if cancelled and cancelled():
                    return None
                data = _develop(engine, fid, plan, binary, packet, full=False,
                                require_sensor=require_sensor or sensor_size, cancelled=cancelled)
            finally:
                _slots.release()
            if cancelled and cancelled():
                return None
            if not data or file_identity(raw) != source:
                return None
            if sensor_size:
                with _cache_lock:
                    cache[key] = data
                    while len(cache) > 12 or sum(map(len, cache.values())) > 16 * 1024**2:
                        cache.popitem(last=False)
        if not _current(engine, fid, plan):
            raise ValueError("The edit changed during Adobe development.")
        return data


def _display_resize(image, edge):
    """Parallelize large Adobe displays only. Keep the same Lanczos sampling grid."""
    from concurrent.futures import ThreadPoolExecutor
    from .raw_decode import _resize_display

    long, short = sorted(image.size, reverse=True)
    if image.mode != "RGB" or long <= edge or short * long < 12_000_000:
        return _resize_display(image, edge)
    small = max(1, round(short * (edge / long)))
    # Fractional box boundaries introduce rounding errors. Split the short
    # axis only, preserving Pillow's pass order for tall portrait images.
    limit = min(5, (os.cpu_count() or 1) // 2)
    count = next((n for n in range(limit, 1, -1) if short % n == small % n == 0), 1)
    if count == 1:
        return _resize_display(image, edge)
    portrait = image.height > image.width
    source, dest = short // count, small // count
    image.load()  # finish lazy JPEG decoding before concurrent reads

    def resize(i):
        start = i * source
        box = ((start, 0, start + source, long) if portrait
               else (0, start, long, start + source))
        size = (dest, edge) if portrait else (edge, dest)
        return image.resize(size, Image.Resampling.LANCZOS, box=box)

    result = Image.new("RGB", (small, edge) if portrait else (edge, small))
    with ThreadPoolExecutor(max_workers=count, thread_name_prefix="display-resize") as pool:
        for i, band in enumerate(pool.map(resize, range(count))):
            result.paste(band, (i * dest, 0) if portrait else (0, i * dest))
    return result


def _develop(engine, fid, plan, binary, packet, *, full, require_sensor=False, cancelled=None):
    """One uncached conversion. A draft never replaces the saved view."""
    from .raw_decode import orient_image, to_srgb_image, orientation_transpose

    raw, expected, _, _, orientation = plan
    # Downsampling the mosaic before development changes local tone and white
    # balance. Develop at sensor size first, then reduce the displayed JPEG.
    available = shutil.disk_usage(engine.root).free - 8 * 1024**3
    size = raw.stat().st_size
    sensor_size = available >= size * 4
    if available < size or ((full or require_sensor) and not sensor_size):
        return None
    with proxy._workspace(engine.root) as folder:
        source = folder / ("frame000" + raw.suffix.lower())
        out = folder / "out"
        out.mkdir()
        proxy._stage(raw, source)
        if content_hash(source) != expected:
            raise ValueError("Source changed during Adobe development.")
        source.with_suffix(".xmp").write_text(packet, encoding="utf-8")
        if cancelled and cancelled():
            return None
        proxy._convert(binary, [source], out, cancelled or (lambda: False),
                       edge=None if sensor_size else _EDGE)
        if cancelled and cancelled():
            return None
        data = _extract(out / "frame000.dng", packet, full=sensor_size)
        if not data and full:
            raise ValueError("Could not verify the full Adobe render against the edit.")
        if not data or (cancelled and cancelled()):
            return None
        if full:
            import numpy as np
            with Image.open(io.BytesIO(data)) as image:
                tag = image.getexif().get(274)
                pixels = orient_image(to_srgb_image(image), tag if tag and tag != 1 else orientation)
                result = np.asarray(pixels, dtype=np.float32)
                result *= np.float32(1 / 255)
        else:
            from .pipeline import srgb_icc
            # Keep the full decode and Lanczos reduction. Skip a redundant
            # RGB copy on untagged previews and encode once, entirely in RAM.
            with Image.open(io.BytesIO(data)) as image:
                tag = image.getexif().get(274)
                if tag in (None, 0, 1):
                    tag = orientation
                rgb = image if image.mode == "RGB" and not image.info.get("icc_profile") else to_srgb_image(image)
                if tag and orientation_transpose(tag) is not None:
                    rgb = orient_image(rgb, tag)
                display = _display_resize(rgb, _EDGE)
                buf = io.BytesIO()
                display.save(buf, "JPEG", quality=90, optimize=False, icc_profile=srgb_icc())
                result = buf.getvalue()
        if full and not _current(engine, fid, plan):
            raise ValueError("The edit changed during Adobe development.")
        return result


def print_pixels(engine, frame, *, require_converter=False):
    """Full-sized sRGB JPEG only. TIFF and P3 must retain the native high-bit pipeline."""
    fid = frame["id"]
    plan = _plan(engine, fid)
    if not plan or plan[0] != Path(frame["path"]):
        return None
    binary = proxy.converter()
    if not binary:
        if require_converter:
            raise ValueError("Adobe DNG Converter is unavailable. Restore it and resume, or start a new export.")
        return None
    with _slots:
        pixels = _transient(engine, fid, plan, binary, plan[2], full=True)
        if require_converter and pixels is None:
            # Full development declined for lack of sensor-size working space.
            import errno
            raise OSError(errno.ENOSPC, "Free space for full Adobe development and resume.")
        return pixels


def slider(engine, fid, control, value):
    """Refine one paused adjustment. Return no proof on contention or stale work."""
    from .service import RANGES, SLIDER_ORDER
    if control not in SLIDER_ORDER or control == "CropAngle":
        return None
    with _latest(engine, fid, control, value) as cancelled:
        plan = _plan(engine, fid)
        if not plan:
            return None
        binary = proxy.converter()
        if not binary:
            return None
        frame = engine.get_frame(fid)
        pred = engine.prediction(fid)
        row = next((r for r in pred["sliders"] if r["name"] == control), None)
        if not row or row.get("locked"):
            raise ValueError("This slider is unavailable.")
        lo, hi = RANGES[control]
        amount = min(hi, max(lo, value))
        row.update(value=amount, override=amount, source="manual-after")
        with engine._sidecar_lock:
            packet = engine._write_xmp(frame["shoot_id"], False, None, delivery_frame=frame,
                                       draft_prediction=pred).get("text")
        if not packet:
            return None
        try:
            result = _transient(engine, fid, plan, binary, packet, full=False, cancelled=cancelled, draft=True)
        except subprocess.SubprocessError as exc:
            raise RuntimeError("Adobe preview timed out.") from exc
        if not result or cancelled():
            raise RuntimeError("Adobe preview unavailable.")
        return result


class ReviewAhead:
    """Desktop-only. Coalesce navigation and prepare one saved neighbour at a time."""

    def __init__(self, engine):
        from concurrent.futures import ThreadPoolExecutor
        self.engine = engine
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="review-ahead")
        self.lock = threading.Lock()
        self.latest = None
        self.position = None
        self.backward = False
        self.pending = None
        self.closed = False
        self.publishers = WeakValueDictionary()
        # Check the Adobe signature during host startup, before the first edit.
        self.pool.submit(proxy.converter)

    def focus(self, frame):
        if not frame or not frame.get("id") or frame.get("sort_index") is None:
            return
        with self.lock:
            if self.closed:
                return
            token = object()
            self.latest = token
            if self.pending is not None:
                self.pending.cancel()
            position = (frame["shoot_id"], frame["sort_index"], frame["filename"], frame["id"])
            # Reopening the same frame after a save must preserve direction.
            if not self.position or position[0] != self.position[0]:
                self.backward = False
            elif position != self.position:
                self.backward = position < self.position
            self.position = position
            self.pending = self.pool.submit(self._prepare, token, *position, self.backward)

    def watch(self, fid):
        """Only in-flight saved displays need a wakeup. Never drafts or print."""
        with self.lock:
            signal = self.publishers[fid] = threading.Event()
            return signal

    def saved(self, shoot, fid):
        """Overlap a committed slider's Adobe proof with its native fallback.

        Share navigation's single pending slot. Don't speculate on neighbouring
        frames during a drag or change the user's browsing direction.
        """
        with self.lock:
            if self.closed:
                return
            signal = self.publishers.get(fid)
            if signal is not None:
                signal.set()
            token = object()
            self.latest = token
            if self.pending is not None:
                self.pending.cancel()
            self.pending = self.pool.submit(self._saved, token, shoot, fid)

    def _saved(self, token, shoot, fid):
        try:
            if token is not self.latest or not proxy.converter():
                return
            frame = self.engine.get_frame(fid)
            if frame and frame["shoot_id"] == shoot and token is self.latest:
                preview(self.engine, fid)
        except Exception as exc:
            self.engine.log(f"Saved proof skipped: {type(exc).__name__}")

    def _prepare(self, token, shoot, index, name, fid, backward):
        try:
            if token is not self.latest or not proxy.converter():
                return
            # Use exactly the same ordering as list_frames, even on tied names.
            op, direction = ("<", "DESC") if backward else (">", "ASC")
            row = self.engine.db.query_one(
                f"""SELECT id FROM frames WHERE shoot_id=? AND
                    (sort_index,filename,id) {op} (?,?,?)
                    ORDER BY sort_index {direction},filename {direction},id {direction} LIMIT 1""",
                (shoot, index, name, fid))
            for target in (fid, row["id"] if row else None):
                if token is not self.latest or not target:
                    return
                # Never queue an unbounded set of RAWs or read a different shoot.
                current = self.engine.get_frame(target)
                if current and current["shoot_id"] == shoot and token is self.latest:
                    preview(self.engine, target)
        except Exception as exc:
            self.engine.log(f"Review preparation skipped: {type(exc).__name__}")

    def close(self):
        with self.lock:
            self.closed = True
            self.latest = None
        self.pool.shutdown(wait=True, cancel_futures=True)
