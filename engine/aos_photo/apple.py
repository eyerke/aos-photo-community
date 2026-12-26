"""Optional macOS tools. Resolve targets in the catalog, never from client paths."""
import ctypes
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import sys
import threading
import unicodedata

from fastapi import Depends, HTTPException
from PIL import Image, ImageOps

_scan = threading.Lock()


@lru_cache(maxsize=1)
def _bridge():
    if sys.platform != "darwin":
        return None
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2] /
                        "src-tauri/resources/engine/_internal"))
    try:
        fn = ctypes.CDLL(str(root / "libAOSFaces.dylib")).aos_photo_suggestions
    except (OSError, AttributeError):
        return None
    fn.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    fn.restype = ctypes.c_int
    return fn


def _clean(items, labels=False):
    unique = {}
    for item in items:
        if labels:
            item = item.replace("_", " ")
        for part in item.split(","):
            value = unicodedata.normalize("NFC", " ".join(part.split()))
            if not 1 <= len(value) <= 80 or not any(c.isalnum() for c in value):
                continue
            if any(unicodedata.category(c).startswith("C") for c in value):
                continue
            if labels and value.casefold() in {"adult", "child", "baby", "man", "woman", "boy", "girl", "male", "female"}:
                continue
            unique.setdefault(value.casefold(), value)
    return list(unique.values())[:8 if labels else 24]


def analyze(bridge, preview):
    with Image.open(preview) as source:
        source.thumbnail((2048, 2048))
        image = ImageOps.exif_transpose(source).convert("RGB")
        output = ctypes.create_string_buffer(65536)
        size = bridge(image.tobytes(), image.width, image.height, output, len(output))
    if not 0 < size <= len(output):
        raise ValueError("No response from Vision")
    payload = json.loads(output.raw[:size])
    return {"labels": _clean(payload["labels"], True), "text": _clean(payload["text"])}


def _finder():
    return sys.platform == "darwin" and Path("/usr/bin/open").is_file()


def register_apple(app, guard):
    @app.get("/native/features")
    def features(engine=Depends(guard)):
        return {"vision": _bridge() is not None, "finder": _finder()}

    @app.post("/frames/{frame_id}/apple-vision")
    def scan(frame_id: str, engine=Depends(guard)):
        bridge = _bridge()
        if bridge is None:
            raise HTTPException(503, "Apple Vision is unavailable on this device.")
        if not _scan.acquire(blocking=False):
            raise HTTPException(409, "Another photo is being analyzed. Try again shortly.")
        try:
            preview = engine.full_preview(frame_id)
            if not preview:
                raise HTTPException(404, "Photo preview unavailable. Reconnect the original and retry.")
            return analyze(bridge, preview)
        except (OSError, ValueError, KeyError, Image.DecompressionBombError):
            raise HTTPException(422, "Vision couldn’t read this preview. Try another photo.") from None
        finally:
            _scan.release()

    @app.post("/frames/{frame_id}/reveal")
    def reveal(frame_id: str, engine=Depends(guard)):
        if not _finder():
            raise HTTPException(503, "Finder is unavailable on this device.")
        row = engine.db.query_one("SELECT path FROM frames WHERE id=?", (frame_id,))
        target = Path(row["path"]) if row else None
        if not target or not target.is_absolute() or not target.is_file():
            raise HTTPException(404, "Original unavailable. Check the drive or folder.")
        try:
            subprocess.run(["/usr/bin/open", "-R", str(target)], check=True, timeout=8,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            raise HTTPException(502, "Finder couldn’t reveal the original.") from None
        return {"revealed": True}
