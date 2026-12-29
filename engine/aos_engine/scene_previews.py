"""Bounded, local contact sheets derived from verified portrait previews."""
from functools import lru_cache
import io
import json
import threading

import numpy as np
from PIL import Image

from . import xmp
from .faces import calibrated_faces, detect_faces
from .portrait_desk import _file, _folder, _hash, _replace, _sidecar

# The cache is private to the library. Never put face coordinates on disk.
_LIMIT = 512 * 1024**2
_RENDER = threading.BoundedSemaphore(2)


def cache_path(desk, source, record):
    raw = _file(_folder(source) / record["name"])
    side = xmp.find_sidecar(raw)

    def stamp(path):
        s = _file(path).stat()
        return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns

    identity = ["scene-v1", record["raw"], record["xmp"], stamp(raw), stamp(side) if side else None]
    key = _hash(json.dumps(identity).encode())
    return desk.reviews / ".scene-previews" / (key + ".webp")


def trim(cache):
    if not cache.exists():
        return
    files = []
    for p in _folder(cache).glob("*.webp"):
        if p.is_symlink() or len(p.stem) != 64 or any(c not in "0123456789abcdef" for c in p.stem):
            continue
        try:
            s = p.stat()
            files.append((s.st_mtime_ns, s.st_size, p))
        except FileNotFoundError:
            pass
    used = 0
    for _, size, path in sorted(files, reverse=True):
        used += size
        if used > _LIMIT:
            path.unlink(missing_ok=True)


def store(cache, image):
    cache.parent.mkdir(mode=0o700, exist_ok=True)
    _folder(cache.parent)
    with Image.open(io.BytesIO(image)) as frame:
        frame.thumbnail((720, 720), Image.Resampling.LANCZOS)
        data = io.BytesIO()
        frame.save(data, format="WEBP", quality=87, method=2)
    _replace(cache, data.getvalue())


def fetch(desk, key, record):
    source = desk.source(key)
    if not source:
        raise ValueError("Reconnect the originals")
    _sidecar(desk.folder(key), record)
    path = cache_path(desk, source, record)
    if path.parent.is_symlink():
        raise ValueError("Unsafe preview folder")
    with _RENDER:
        if path.exists():
            return _file(path).read_bytes()
        image = desk.preview(key, record["raw"], "after")
        if desk.source(key) != source or cache_path(desk, source, record) != path:
            raise ValueError("Original changed")
        store(path, image)
        return _file(path).read_bytes()


@lru_cache(maxsize=128)
def measure(data):
    """All measurements are display relative. No identity or recognition."""
    with Image.open(io.BytesIO(data)) as frame:
        rgb = np.asarray(frame.convert("RGB"))
    from .portrait_review import _lab, _sample

    with calibrated_faces():
        faces = detect_faces(rgb) or []
    boxes = sorted((tuple(map(float, f.bbox)) for f in faces), key=lambda b: -b[2]*b[3])
    stats = _sample(_lab(rgb), boxes)
    face = np.median(stats["faces"], axis=0).tolist() if stats["faces"] else None
    return dict(light=round(stats["light"], 2), high=round(stats["high"], 2),
                clip=round(stats["clipped"], 4), color=stats["color"],
                face=face, boxes=boxes)
