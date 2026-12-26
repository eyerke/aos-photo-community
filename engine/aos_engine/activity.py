"""Tie macOS idle sleep protection to synchronous engine work, including cancellations."""
from contextlib import contextmanager
import ctypes
from functools import lru_cache
from pathlib import Path
import sys


@lru_cache(maxsize=1)
def _native():
    if sys.platform != "darwin":
        return None
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2] /
                        "src-tauri/resources/engine/_internal"))
    try:
        lib = ctypes.CDLL(str(root / "libAOSFaces.dylib"))
        begin, end = lib.aos_begin_activity, lib.aos_end_activity
    except (AttributeError, OSError):
        return None
    begin.argtypes = [ctypes.c_char_p]
    begin.restype = ctypes.c_void_p
    end.argtypes = [ctypes.c_void_p]
    end.restype = None
    return begin, end


@contextmanager
def activity(reason):
    native = _native()
    token = native[0](reason.encode("utf-8")) if native else None
    try:
        yield
    finally:
        if token:
            native[1](token)
