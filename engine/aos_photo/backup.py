"""Local, resumable two-destination photo backup. Originals are read only."""
from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from aos_engine.activity import activity
from aos_engine.raw_decode import JPEG_SUFFIXES, RAW_SUFFIXES

MEDIA = RAW_SUFFIXES | JPEG_SUFFIXES | {".xmp"}
BLOCK = 2 ** 20


class BackupError(Exception):
    pass


class Paused(Exception):
    pass


def _stamp(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        raise BackupError(f"Empty, linked or unavailable file · {path.name}")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _folder(value):
    if not isinstance(value, str) or not value.strip():
        raise BackupError("Choose three existing folders.")
    root = Path(value).expanduser().resolve(strict=True)
    if not root.is_dir() or root == root.parent:
        raise BackupError("Choose a folder inside a volume.")
    return root


def _key(value):
    return unicodedata.normalize("NFC", str(value)).casefold()


def _inventory(source, *, allow_empty=False):
    files, seen, ignored = [], set(), 0

    def fail(error):
        raise error

    for directory, children, names in os.walk(source, onerror=fail):
        children[:] = sorted(name for name in children if not name.startswith("."))
        for child in children:
            if (Path(directory) / child).is_symlink():
                raise BackupError(f"Linked folder · {child}. Choose the original folder.")
        for name in sorted(names):
            if name.startswith("."):
                continue
            path = Path(directory) / name
            if path.suffix.lower() not in MEDIA:
                ignored += 1
                continue
            relative = str(path.relative_to(source))
            key = _key(relative)
            if key in seen:
                raise BackupError(f"Names differ only by case or normalization · {relative}")
            seen.add(key)
            files.append((relative, _stamp(path)))
    if not files and not allow_empty:
        raise BackupError("No supported photos or XMP sidecars found.")
    return files, ignored


def _target(base, relative, create=False):
    current = base
    for part in Path(relative).parts[:-1]:
        current /= part
        if current.is_symlink():
            raise BackupError(f"Linked destination folder · {current}")
        if create:
            current.mkdir(exist_ok=True)
        if current.exists() and (not current.is_dir() or current.stat().st_dev != base.stat().st_dev):
            raise BackupError(f"Destination folder conflict · {current}")
    target = base / relative
    if target.is_symlink():
        raise BackupError(f"Linked destination file · {target}")
    return target


def _check_contents(folder, expected):
    if folder.is_symlink():
        raise BackupError(f"Linked destination folder · {folder}")
    if folder.exists():
        for name, _ in _inventory(folder, allow_empty=True)[0]:
            if name not in expected:
                raise BackupError(f"Unrelated file · {folder / name}. Choose a separate folder.")


def plan(source, destinations):
    if not isinstance(destinations, list) or len(destinations) != 2:
        raise BackupError("Choose a primary folder and a second folder.")
    source = _folder(source)
    roots = [_folder(d) for d in destinations]
    paths = [source, *roots]
    for i, a in enumerate(paths):
        for b in paths[:i]:
            if a.samefile(b) or a in b.parents or b in a.parents:
                raise BackupError("Choose separate folders outside each other.")
    files, ignored = _inventory(source)
    volumes = [p.stat().st_dev for p in paths]
    identity = [(p.stat().st_dev, p.stat().st_ino) for p in paths]
    expected = {name for name, _ in files}
    needed, outputs = Counter(), []
    for base in roots:
        _check_contents(base / source.name, expected)
        size = existing = 0
        for name, stamp in files:
            target = _target(base, str(Path(source.name) / name))
            if target.exists():
                other = _stamp(target)
                if other[:2] == stamp[:2] or other[2] != stamp[2]:
                    raise BackupError(f"Existing file conflict · {target}")
                existing += 1
            else:
                size += stamp[2]
        needed[base.stat().st_dev] += size
        outputs.append({"path": str(base / source.name), "bytes": size, "existing": existing,
                        "free": shutil.disk_usage(base).free})
    for base, output in zip(roots, outputs):
        if needed[base.stat().st_dev] > output["free"]:
            raise BackupError(f"Not enough free space · {base}")
    manifest = json.dumps([list(map(str, paths)), identity, files], ensure_ascii=True)
    summary = dict(source=str(source), destinations=list(map(str, roots)), outputs=outputs,
                   count=len(files), size=sum(s[2] for _, s in files), ignored=ignored,
                   same_volume=len(set(volumes)) < 3,
                   token=hashlib.sha256(manifest.encode()).hexdigest())
    return summary, files, identity


def _digest(path, cancel, writers=()):
    before = _stamp(path)
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        while True:
            if cancel.is_set():
                raise Paused
            data = reader.read(BLOCK)
            if not data:
                break
            digest.update(data)
            for writer in writers:
                writer.write(data)
    if _stamp(path) != before:
        raise BackupError(f"File changed while reading · {path}")
    return digest.hexdigest()


def _publish(temp, target):
    # Prefer atomic publication. Some Mac filesystems reject RENAME_EXCL.
    if sys.platform == "darwin":
        import ctypes
        rename = ctypes.CDLL(None, use_errno=True).renamex_np
        rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
        if rename(os.fsencode(temp), os.fsencode(target), 0x00000004):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(target))
    else:
        os.link(temp, target)
    fd = os.open(target.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _publish_exclusive(temp, target, expected, cancel):
    """exFAT fallback. Create exclusively and re-read before issuing a receipt."""
    with temp.open("rb") as src, target.open("xb", buffering=0) as dest:
        try:
            while chunk := src.read(BLOCK):
                if cancel.is_set():
                    raise Paused
                if dest.write(chunk) != len(chunk):
                    raise OSError(errno.EIO, "Incomplete backup write")
            timestamp = temp.stat().st_mtime_ns
            os.utime(dest.fileno(), ns=(timestamp, timestamp))
            os.fsync(dest.fileno())
            # exFAT assigns a new inode after the first data block is allocated.
            info = os.fstat(dest.fileno())
            check = _stamp(target)
            if (check[:2] != (info.st_dev, info.st_ino)
                    or _digest(target, cancel) != expected or _stamp(target) != check):
                raise BackupError(f"Verification failed · {target}")
            fd = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
            return check
        except Exception:
            try:
                if os.path.samestat(target.lstat(), os.fstat(dest.fileno())):
                    target.unlink()
            except OSError:
                pass
            raise


def _copy_pair(original, stamp, targets, cancel, progress):
    """Read the card once. Verify both byte streams before publishing new files."""
    with ExitStack() as cleanup:
        temporary = {}
        with ExitStack() as handles:
            writers = []
            for dest in targets:
                if not dest.exists():
                    fd, name = tempfile.mkstemp(prefix=".aos-copy-", suffix=".partial", dir=dest.parent)
                    temp = Path(name)
                    cleanup.callback(temp.unlink, missing_ok=True)
                    temporary[dest] = temp
                    writers.append(handles.enter_context(os.fdopen(fd, "wb")))
            expected = _digest(original, cancel, writers)
            for writer in writers:
                writer.flush()
                os.fsync(writer.fileno())
        ids = {stamp[:2]}
        checks = []
        for i, dest in enumerate(targets):
            progress(i)
            path = temporary.get(dest, dest)
            if dest in temporary:
                os.utime(path, ns=(stamp[3], stamp[3]))
            check = _stamp(path)
            if check[:2] in ids or _digest(path, cancel) != expected or check != _stamp(path):
                raise BackupError(f"Different contents · {dest}. Existing files were kept.")
            ids.add(check[:2])
            checks.append(check)
        if _stamp(original) != stamp:
            raise BackupError(f"Source changed · {original.name}")
        for i, dest in enumerate(targets):
            if cancel.is_set():
                raise Paused
            if dest in temporary:
                temp = temporary[dest]
                if _stamp(temp) != checks[i]:
                    raise BackupError(f"Destination changed · {dest}")
                try:
                    _publish(temp, dest)
                except OSError as exc:
                    if exc.errno not in (errno.ENOTSUP, errno.EOPNOTSUPP) or not temp.exists():
                        raise
                    checks[i] = _publish_exclusive(temp, dest, expected, cancel)
                temp.unlink(missing_ok=True)
            if _stamp(dest)[:4] != checks[i][:4]:
                raise BackupError(f"Destination changed · {dest}")
        return expected, temporary.keys()


@activity("AOS Photo - Verifying photo backups")
def execute(summary, files, identity, cancel, progress):
    source = Path(summary["source"])
    bases = [Path(p) for p in summary["destinations"]]
    receipts, verified = [], {}
    for name, stamp in files:
        if cancel.is_set():
            raise Paused
        original = source / name
        if _stamp(original) != stamp:
            raise BackupError(f"Source changed · {name}")
        targets = []
        for i, base in enumerate(bases):
            if (base.stat().st_dev, base.stat().st_ino) != identity[i + 1]:
                raise BackupError(f"Destination changed · {base}")
            targets.append(_target(base, str(Path(source.name) / name), True))
        progress(len(receipts), name, -1)
        digest, copied = _copy_pair(original, stamp, targets, cancel,
                                    lambda i: progress(len(receipts), name, i))
        for i, target in enumerate(targets):
            verified[target] = _stamp(target)
            receipts.append(dict(name=name, destination=i, size=stamp[2], sha256=digest, copied=target in copied))
    if _inventory(source)[0] != files:
        raise BackupError("The source folder changed. Review it again.")
    expected = {name for name, _ in files}
    for base in bases:
        _check_contents(base / source.name, expected)
    for path, check in verified.items():
        if cancel.is_set():
            raise Paused
        if _stamp(path) != check:
            raise BackupError(f"Destination changed · {path}")
    return receipts


class BackupManager:
    """One worker per local engine. Keep the manifest and final receipt across restarts."""

    def __init__(self, engine):
        self.db = engine.db
        self.lock = threading.Lock()
        self.active = None
        self.db.execute("""CREATE TABLE IF NOT EXISTS backup_runs(
            id TEXT PRIMARY KEY, state TEXT NOT NULL, summary TEXT NOT NULL,
            completed INTEGER DEFAULT 0, message TEXT, finished TEXT, receipts TEXT)""")
        self.db.execute("UPDATE backup_runs SET state='paused', message='Interrupted. Review and resume.' WHERE state='running'")

    def latest(self):
        row = self.db.query_one("SELECT id,state,summary,completed,message,finished FROM backup_runs ORDER BY rowid DESC LIMIT 1")
        if row:
            row["summary"] = json.loads(row["summary"])
        return row

    def start(self, body):
        if not self.lock.acquire(blocking=False):
            raise BackupError("A backup is already running.")
        try:
            summary, files, identity = plan(body.get("source"), body.get("destinations"))
            if body.get("token") != summary["token"]:
                raise BackupError("Folders or files changed. Review the backup again.")
            run = uuid.uuid4().hex
            cancel = threading.Event()
            self.active = (run, cancel)
            self.db.execute("INSERT INTO backup_runs(id,state,summary) VALUES (?,'running',?)",
                            (run, json.dumps(summary)))
            threading.Thread(target=self._work, args=(run, summary, files, identity, cancel),
                             name="aos-backup", daemon=True).start()
            return run
        except Exception:
            self.lock.release()
            raise

    def _work(self, run, summary, files, identity, cancel):
        last = None

        def progress(n, name, index):
            nonlocal last
            now = time.monotonic()
            if last is not None and now - last < .2:
                return
            last = now
            stage = {-1: "Reading", 0: "Checking primary", 1: "Checking second copy"}[index]
            self.db.execute("UPDATE backup_runs SET completed=?,message=? WHERE id=?", (n, f"{stage} · {name}", run))
        try:
            receipts = execute(summary, files, identity, cancel, progress)
            self.db.execute("""UPDATE backup_runs SET state='verified',completed=?,message='',
                             finished=?,receipts=? WHERE id=?""",
                            (len(receipts), datetime.now(timezone.utc).isoformat(), json.dumps(receipts), run))
        except Exception as exc:
            message = "Paused by request." if isinstance(exc, Paused) else str(exc)
            self.db.execute("UPDATE backup_runs SET state='paused',message=? WHERE id=?", (message, run))
        finally:
            self.lock.release()


def register_backups(app, guard):
    from fastapi import Depends, HTTPException, Query

    manager = BackupManager(app.state.engine)

    def checked(action):
        try:
            return action()
        except (BackupError, OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(409, detail=str(exc)) from exc

    @app.post("/backups/plan")
    def review(body: dict, engine=Depends(guard)):
        return checked(lambda: plan(body.get("source"), body.get("destinations"))[0])

    @app.post("/backups")
    def start(body: dict, engine=Depends(guard)):
        return {"id": checked(lambda: manager.start(body))}

    @app.get("/backups/latest")
    def latest(engine=Depends(guard)):
        return {"run": manager.latest()}

    @app.post("/backups/{run}/pause")
    def pause(run: str, engine=Depends(guard)):
        active = manager.active
        if active and active[0] == run:
            active[1].set()
        return {"run": manager.latest()}

    @app.get("/backups/{run}/receipt")
    def receipt(run: str, offset: int = Query(0, ge=0), search: str = "", engine=Depends(guard)):
        saved = manager.db.query_one("SELECT receipts FROM backup_runs WHERE id=? AND state='verified'", (run,))
        if not saved:
            raise HTTPException(404, detail="No verified receipt for this backup.")
        rows = json.loads(saved["receipts"])
        if search.strip():
            rows = [r for r in rows if _key(search.strip()) in _key(r["name"])]
        return {"total": len(rows), "items": rows[offset:offset + 50]}
