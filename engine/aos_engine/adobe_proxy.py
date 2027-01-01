"""Disposable Adobe DNGs for unedited viewing. Never substitute them for a source."""
from __future__ import annotations

from contextlib import contextmanager, suppress
import io
import re
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import threading

from PIL import Image

from .raw_decode import RAW_SUFFIXES, atomic_write_bytes, file_identity, finalize_preview

BATCH = 12
EDGE = 1440
_SIGNATURE = ('anchor apple generic and identifier "com.adobe.DNGConverter" '
              'and certificate leaf[subject.OU] = "JQ525L2MZD"')


_verification = threading.Lock()
_verified = {}


def _trusted(app, binary):
    # A deep signature check takes several seconds. Reuse it only for this
    # process and the same bundle, executable, manifest and resource seal.
    paths = (app, binary, app / "Contents/Info.plist", app / "Contents/_CodeSignature/CodeResources")
    with _verification:
        identity = tuple(file_identity(p) for p in paths)
        if _verified.get(app) == identity:
            return True
        result = subprocess.run(
            ["/usr/bin/codesign", "--verify", "--strict", "-R=" + _SIGNATURE, str(app)],
            capture_output=True, timeout=20,
        )
        if result.returncode or identity != tuple(file_identity(p) for p in paths):
            return False
        _verified[app] = identity
        return True


def converter():
    if sys.platform != "darwin" or os.environ.get("AOS_ADOBE_PREVIEWS") == "0":
        return None
    for parent in (Path("/Applications"), Path.home() / "Applications",
                   Path.home() / "Library/Application Support/imagenai/Compress"):
        app = parent / "Adobe DNG Converter.app"
        binary = app / "Contents/MacOS/Adobe DNG Converter"
        try:
            if not binary.is_file() or binary.resolve() != binary or not os.access(binary, os.X_OK):
                continue
            if _trusted(app, binary):
                return binary
        except (OSError, subprocess.TimeoutExpired):
            continue
    return None


def _convert(binary, sources, out, cancelled, *, edge=EDGE):
    # DNG 1.7 may embed JPEG XL. Keep a full JPEG instead of the 256px thumbnail.
    size = ["-lossy", "-side", str(edge)] if edge else []
    command = [str(binary), "-c", "-cr13", "-dng1.6", *size,
               "-p2", "-d", str(out), *map(str, sources)]
    deadline = time.monotonic() + 15 + 4 * len(sources)
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as proc:
        try:
            while proc.poll() is None:
                if cancelled():
                    return
                if time.monotonic() >= deadline:
                    raise TimeoutError("DNG preparation timed out")
                time.sleep(0.01 if edge is None else 0.1)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
        # One unsupported camera may fail the batch. Validate each output independently.


def _read(dng):
    import rawpy

    if dng.is_symlink() or not dng.is_file() or not 1024 < dng.stat().st_size < 32 * 1024**2:
        return None
    with rawpy.imread(str(dng)) as raw:
        thumb = raw.extract_thumb()
        if thumb.format != rawpy.ThumbFormat.JPEG:
            return None
        with Image.open(io.BytesIO(thumb.data)) as image:
            if image.format != "JPEG" or not 1024 <= max(image.size) <= EDGE:
                return None
            if image.size != (raw.sizes.width, raw.sizes.height):
                return None
            image.load()
        return thumb.data


def _stage(path, dest):
    # Copy only the RAW to avoid Adobe reading an adjacent XMP or writing near a source.
    # Use an APFS clone when possible. Cross-volume cards require a real copy.
    if sys.platform == "darwin" and path.stat().st_dev == dest.parent.stat().st_dev:
        if subprocess.run(["/bin/cp", "-cX", str(path.absolute()), str(dest)],
                          capture_output=True, timeout=12).returncode == 0:
            return
    shutil.copyfile(path, dest)


@contextmanager
def _workspace(root):
    # Only reclaim files we can identify in our own abandoned batch directories.
    # Locks are released by the OS even if the engine dies during conversion.
    import fcntl

    for stale in root.glob(".adobe-*"):
        if stale.is_symlink() or not stale.is_dir() or not (stale / ".lease").is_file():
            continue
        with suppress(OSError), (stale / ".lease").open("rb") as lease:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if lease.read(32) != b"studio-y-dng-v1":
                continue
            for folder, allowed in ((stale, RAW_SUFFIXES | {".xmp", ".jpg"}), (stale / "out", {".dng"})):
                if folder.is_symlink() or not folder.is_dir():
                    continue
                for item in folder.iterdir():
                    if re.fullmatch(r"frame[0-9]{3}", item.stem) and item.suffix.lower() in allowed:
                        item.unlink()
            if (stale / "out").is_dir():
                (stale / "out").rmdir()
            (stale / ".lease").unlink()
            stale.rmdir()
    with tempfile.TemporaryDirectory(prefix=".adobe-", dir=root) as directory:
        work = Path(directory)
        with (work / ".lease").open("xb") as lease:
            fcntl.flock(lease, fcntl.LOCK_EX)
            lease.write(b"studio-y-dng-v1")
            lease.flush()
            yield work


class ImportPreviews:
    def __init__(self, root, cancelled):
        self.root = root
        self.cancelled = cancelled
        self.binary = None
        self.checked = False
        self.ready = {}
        self.count = 0
        self.requested = 0
        self.issue = None

    @property
    def status(self):
        if not self.requested:
            return "not_needed"
        if self.count == self.requested:
            return "ready"
        if self.count:
            return "partial"
        return self.issue or "fallback"

    def prepare(self, paths):
        self.ready.clear()
        candidates = [p for p in paths if p.suffix.lower() in RAW_SUFFIXES - {".dng"}]
        self.requested += len(candidates)
        if not candidates:
            return
        try:
            if not self.checked:
                self.checked = True
                self.binary = converter()
                if not self.binary:
                    self.issue = "unavailable"
            if not self.binary or self.cancelled():
                return
            if shutil.disk_usage(self.root).free < 8 * 1024**3 + sum(
                    p.stat().st_size for p in candidates):
                self.issue = "low_space"
                return
            with _workspace(self.root) as work:
                out = work / "out"
                out.mkdir()
                staged = {}
                for index, path in enumerate(candidates):
                    if self.cancelled():
                        return
                    try:
                        identity = file_identity(path)
                        if path.is_symlink() or not 1024 < identity[2] <= 512 * 1024**2:
                            continue
                        source = work / f"frame{index:03}{path.suffix.lower()}"
                        _stage(path, source)
                        if source.stat().st_size == identity[2] and identity == file_identity(path):
                            staged[source] = (path, identity)
                    except OSError:
                        continue
                if not staged or self.cancelled():
                    return
                _convert(self.binary, staged, out, self.cancelled)
                for source, (path, identity) in staged.items():
                    if self.cancelled():
                        return
                    try:
                        jpeg = _read(out / (source.stem + ".dng"))
                        if jpeg:
                            self.ready[path] = (identity, jpeg)
                    except Exception:
                        continue  # Bad/missing proxy must never reject a camera original.
        except (OSError, subprocess.SubprocessError):
            self.binary = None  # Avoid repeating a stalled converter for an entire wedding.
            self.issue = "fallback"

    def publish(self, path, before, preview, orientation):
        item = self.ready.pop(path, None)
        if not item or item[0] != before:
            return
        target = preview.with_suffix(".adobe.jpg")
        pending = target.with_suffix(".pending")
        try:
            atomic_write_bytes(pending, item[1])
            finalize_preview(pending, orientation, EDGE)
            if file_identity(path) == before:
                os.replace(pending, target)
                self.count += 1
        except Exception:
            pass  # Native preview remains authoritative and usable.
        finally:
            with suppress(OSError):
                pending.unlink(missing_ok=True)


def working_preview(native):
    if native and Path(native).name.startswith("frm_") and Path(native).suffix == ".jpg":
        candidate = Path(native).with_suffix(".adobe.jpg")
        if not candidate.is_symlink() and candidate.is_file():
            return str(candidate)
    return native
