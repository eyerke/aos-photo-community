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
from .backup_drives import drive_check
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
    drives = drive_check(volumes)
    manifest = json.dumps([list(map(str, paths)), identity, files, drives], ensure_ascii=True)
    summary = dict(source=str(source), destinations=list(map(str, roots)), outputs=outputs,
                   count=len(files), size=sum(s[2] for _, s in files), ignored=ignored,
                   same_volume=len(set(volumes)) < 3, drive_check=drives,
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


def _copy_pair(original, stamp, targets, cancel, progress, *, required_digest=None):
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
            if required_digest is not None and expected != required_digest:
                raise BackupError(f"Surviving copy changed · {original.name}")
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
        published = {}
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
            current = _stamp(dest)
            # Atomic rename/link may change ctime. Reused files must still
            # match every field from the read that established the digest.
            if current[:4] != checks[i][:4] or (dest not in temporary and current != checks[i]):
                raise BackupError(f"Destination changed · {dest}")
            published[dest] = current
        return expected, temporary.keys(), published


@activity("Studio—Y Photo - Verifying photo backups")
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
        digest, copied, published = _copy_pair(original, stamp, targets, cancel,
                                    lambda i: progress(len(receipts), name, i))
        for i, target in enumerate(targets):
            verified[target] = published[target]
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
    _seal_primary(summary, verified, identity[1:])
    return receipts


def _snapshot(entries):
    return hashlib.sha256(json.dumps(sorted(entries), ensure_ascii=True).encode()).hexdigest()


def _seal_primary(summary, verified, identities):
    """Bind the handoff to the exact files read during verification."""
    roots = list(map(Path, summary["destinations"]))
    folder = roots[0] / Path(summary["source"]).name
    entries = [(str(path.relative_to(folder)), stamp) for path, stamp in verified.items()
               if path.is_relative_to(folder)]
    if len(entries) != summary["count"]:
        raise BackupError("Incomplete primary copy.")
    summary["primary_snapshot"] = _snapshot(entries)
    for root, expected in zip(roots, identities):
        current = root.lstat()
        if (current.st_dev, current.st_ino) != expected:
            raise BackupError(f"Destination changed · {root}")


def _primary(db, run):
    saved = db.query_one("SELECT summary FROM backup_runs WHERE id=? AND state='verified'", (run,))
    if not saved:
        raise BackupError("Choose a verified backup receipt.")
    summary = json.loads(saved["summary"])
    expected = summary.get("primary_snapshot")
    if not expected:
        raise BackupError("Check both copies again before using this older receipt.")
    folder = Path(summary["destinations"][0]) / Path(summary["source"]).name
    try:
        before = folder.lstat()
        if not stat.S_ISDIR(before.st_mode) or folder.resolve(strict=True) != folder:
            raise BackupError("Invalid folder.")
        actual = _snapshot(_inventory(folder)[0])
        if actual == expected and os.path.samestat(before, folder.lstat()) and folder.resolve(strict=True) == folder:
            return {"path": str(folder)}
    except OSError as exc:
        raise BackupError("Primary copy unavailable. Reconnect the drive and try again.") from exc
    except (BackupError, RuntimeError):
        pass
    raise BackupError("Primary copy changed. Check both copies again or rebuild from a verified folder.")


def _audit_plan(db, run, destinations):
    saved = db.query_one("SELECT summary, receipts FROM backup_runs WHERE id=? AND state='verified'", (run,))
    if not saved:
        raise BackupError("Choose a verified backup receipt.")
    if not isinstance(destinations, list) or len(destinations) != 2:
        raise BackupError("Choose both destination folders.")
    roots = [_folder(d) for d in destinations]
    a, b = roots
    if a.samefile(b) or a in b.parents or b in a.parents:
        raise BackupError("Choose separate folders outside each other.")
    summary = json.loads(saved["summary"])
    folder = Path(summary["source"]).name
    if not folder or folder in {".", ".."}:
        raise BackupError("Invalid source folder in receipt.")
    if any(root / folder == Path(summary["source"]) for root in roots):
        raise BackupError("Choose the backup destinations, not the original card.")
    files = {}
    for row in json.loads(saved["receipts"]):
        name = row["name"]
        path = Path(name)
        key = (name, row["destination"])
        if (path.is_absolute() or ".." in path.parts or str(path) != name
                or path.suffix.lower() not in MEDIA or key in files):
            raise BackupError("Invalid path or repeated file in receipt.")
        files[key] = (row["size"], row["sha256"])
    names = sorted({key[0] for key in files})
    if (not names or len(names) != summary["count"] or len(files) != 2 * len(names)
            or any((name, 0) not in files or files[name, 0] != files.get((name, 1)) for name in names)):
        raise BackupError("The receipt does not contain two matching records per file.")
    devices = [root.stat().st_dev for root in roots]
    summary.pop("primary_snapshot", None)
    summary.pop("rebuild_of", None)
    summary.update(audit_of=summary.get("audit_of", run), destinations=list(map(str, roots)),
                   outputs=[dict(path=str(root / folder), bytes=0, existing=len(names), free=0) for root in roots],
                   same_volume=devices[0] == devices[1], drive_check=drive_check(devices))
    return summary, [(name, *files[name, 0]) for name in names]


@activity("Studio—Y Photo - Checking saved photo backups")
def _audit(summary, files, cancel, progress):
    """Read both destinations against the receipt without accessing the card."""
    roots = [Path(d) for d in summary["destinations"]]
    folder = Path(summary["source"]).name
    identity = [p.stat() for p in roots]
    verified, rows = {}, []
    for name, size, expected in files:
        identities = set()
        for i, root in enumerate(roots):
            if cancel.is_set():
                raise Paused
            progress(len(rows), name, i)
            if not os.path.samestat(root.lstat(), identity[i]):
                raise BackupError(f"Destination changed · {root}")
            target = _target(root, str(Path(folder) / name))
            try:
                check = _stamp(target)
            except FileNotFoundError as exc:
                # A missing volume must still use the reconnect path. A missing
                # file on a mounted destination needs a different recovery.
                if not os.path.samestat(root.lstat(), identity[i]):
                    raise BackupError(f"Destination changed · {root}") from exc
                copy = "primary" if i == 0 else "second"
                raise BackupError(
                    f"Missing from the {copy} backup · {name}. Check the destination folder "
                    "or rebuild from a complete copy."
                ) from exc
            if check[:2] in identities:
                raise BackupError(f"Both copies point to the same file · {name}")
            identities.add(check[:2])
            if check[2] != size or _digest(target, cancel) != expected or _stamp(target) != check:
                raise BackupError(f"Receipt mismatch · {target}. Existing files were kept.")
            verified[target] = check
            rows.append(dict(name=name, destination=i, size=size, sha256=expected, copied=False))
    # A checked primary can be opened as an entire shoot. Refuse unlisted
    # media that could otherwise enter the library under the wrong receipt.
    expected_names = {name for name, _, _ in files}
    for root in roots:
        _check_contents(root / folder, expected_names)
    for path, check in verified.items():
        if cancel.is_set():
            raise Paused
        if _stamp(path) != check:
            raise BackupError(f"Destination changed · {path}")
    _seal_primary(summary, verified, [(p.st_dev, p.st_ino) for p in identity])
    return rows


def _rebuild_plan(db, run, destinations):
    """Use a verified receipt to replace a lost drive without reading the card."""
    summary, files = _audit_plan(db, run, destinations)
    summary.pop("audit_of", None)
    summary.update(rebuild_of=run, ignored=0)
    original = Path(summary["source"])
    roots = [Path(path) for path in summary["destinations"]]
    folder = original.name
    expected = {name for name, _, _ in files}
    identities = []
    inventory = []
    for i, root in enumerate(roots):
        if original == root or original in root.parents or root / folder in original.parents:
            raise BackupError("Keep the replacement separate from the original card.")
        info = root.lstat()
        identities.append((info.st_dev, info.st_ino))
        _check_contents(root / folder, expected)
        missing = 0
        required = 0
        stamps = {}
        for name, size, _ in files:
            path = _target(root, str(Path(folder) / name))
            if not path.exists():
                if i == 0:
                    raise BackupError(f"Surviving copy is missing {name}. Choose a complete copy.")
                missing += 1
                required += size
                continue
            stamp = _stamp(path)
            if stamp[2] != size or (i and stamp[:2] == inventory[0][name][:2]):
                raise BackupError(f"Existing file conflict · {path}. Choose a separate folder.")
            stamps[name] = stamp
        inventory.append(stamps)
        free = shutil.disk_usage(root).free
        if required > free:
            raise BackupError(f"Not enough free space · {root}")
        summary["outputs"][i].update(bytes=required, existing=len(files)-missing, free=free)
    if not missing:
        raise BackupError("No missing files. Use Check without card to verify both copies.")
    manifest = json.dumps([run, summary["destinations"], identities, files, inventory, summary["drive_check"]], sort_keys=True)
    summary["token"] = hashlib.sha256(manifest.encode()).hexdigest()
    return summary, files, (identities, inventory)


@activity("Studio—Y Photo - Rebuilding a verified backup")
def _rebuild(summary, files, snapshot, cancel, progress):
    roots = [Path(path) for path in summary["destinations"]]
    folder = Path(summary["source"]).name
    identities, inventory = snapshot

    def locate(i, name, create=False):
        root = roots[i]
        info = root.lstat()
        if (info.st_dev, info.st_ino) != identities[i]:
            raise BackupError(f"Folder changed · {root}. Review again.")
        return _target(root, str(Path(folder) / name), create)

    # Validate every surviving file and every existing target before any writes.
    for name, _, expected in files:
        for i, stamps in enumerate(inventory):
            if cancel.is_set():
                raise Paused
            path = locate(i, name)
            if name not in stamps:
                if path.exists():
                    raise BackupError(f"File appeared · {path}. Review again.")
                continue
            progress(0, name, i)
            if (_stamp(path) != stamps[name] or _digest(path, cancel) != expected
                    or _stamp(path) != stamps[name]):
                raise BackupError(f"Receipt mismatch · {path}. No files were changed.")

    created = set()
    for n, (name, _, expected) in enumerate(files):
        if cancel.is_set():
            raise Paused
        if name in inventory[1]:
            continue
        progress(n, name, 2)
        source = locate(0, name)
        stamp = inventory[0][name]
        if _stamp(source) != stamp:
            raise BackupError(f"Surviving copy changed · {name}")
        dest = locate(1, name, True)
        if dest.exists():
            raise BackupError(f"File appeared · {dest}. Review again.")
        _, copied, _ = _copy_pair(source, stamp, [dest], cancel, lambda _: None, required_digest=expected)
        if dest in copied:
            created.add(name)

    # Check the final names and bytes, including previously present files.
    for i in range(2):
        locate(i, files[0][0])
    rows = _audit(summary, files, cancel, lambda n, name, i: progress(len(files) + n // 2, name, i))
    for row in rows:
        row["copied"] = row["destination"] == 1 and row["name"] in created
    return rows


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
            row["summary"].pop("primary_snapshot", None)
        return row

    def start(self, body, *, audit_of=None, rebuild_of=None):
        if not self.lock.acquire(blocking=False):
            raise BackupError("A backup is already running.")
        try:
            if rebuild_of is not None:
                summary, files, identity = _rebuild_plan(self.db, rebuild_of, body.get("destinations"))
                if summary["token"] != body.get("token"):
                    raise BackupError("Folders or files changed. Review the rebuild again.")
            elif audit_of is not None:
                summary, files = _audit_plan(self.db, audit_of, body.get("destinations"))
                identity = None
            else:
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
            stage = {-1: "Reading", 0: "Checking primary", 1: "Checking second copy", 2: "Rebuilding"}[index]
            self.db.execute("UPDATE backup_runs SET completed=?,message=? WHERE id=?", (n, f"{stage} · {name}", run))
        try:
            if summary.get("rebuild_of"):
                receipts = _rebuild(summary, files, identity, cancel, progress)
            elif identity is None:
                receipts = _audit(summary, files, cancel, progress)
            else:
                receipts = execute(summary, files, identity, cancel, progress)
            self.db.execute("""UPDATE backup_runs SET state='verified',completed=?,message='',
                             finished=?,receipts=?,summary=? WHERE id=?""",
                            (len(receipts), datetime.now(timezone.utc).isoformat(), json.dumps(receipts), json.dumps(summary), run))
        except Exception as exc:
            message = "Paused by request." if isinstance(exc, Paused) else str(exc)
            if isinstance(exc, OSError) and exc.errno in (errno.ENODEV, errno.ENOENT, errno.ENXIO, errno.ESTALE, errno.EIO):
                message = "A file or drive became unavailable. Reconnect the drives and retry."
            self.db.execute("UPDATE backup_runs SET state='paused',message=? WHERE id=?", (message, run))
        finally:
            self.lock.release()


def register_backups(app, guard):
    from fastapi import Depends, HTTPException, Query

    manager = BackupManager(app.state.engine)
    app.state.backups = manager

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

    @app.post("/backups/{run}/primary")
    def primary(run: str, engine=Depends(guard)):
        return checked(lambda: _primary(manager.db, run))

    @app.post("/backups/{run}/audit")
    def audit(run: str, body: dict, engine=Depends(guard)):
        return {"id": checked(lambda: manager.start(body, audit_of=run))}

    @app.post("/backups/{run}/rebuild/plan")
    def review_rebuild(run: str, body: dict, engine=Depends(guard)):
        return checked(lambda: _rebuild_plan(manager.db, run, body.get("destinations"))[0])

    @app.post("/backups/{run}/rebuild")
    def start_rebuild(run: str, body: dict, engine=Depends(guard)):
        return {"id": checked(lambda: manager.start(body, rebuild_of=run))}

    @app.get("/backups/history")
    def history(before: int | None = Query(None, gt=0), engine=Depends(guard)):
        # Cursor pagination keeps already displayed receipts stable when a
        # background check finishes. Never fetch the per-file JSON here.
        page = manager.db.query(
            "SELECT rowid AS cursor,id,summary,finished FROM backup_runs "
            "WHERE state='verified' AND (? IS NULL OR rowid < ?) ORDER BY rowid DESC LIMIT 11",
            (before, before))
        items = []
        for row in page[:10]:
            summary = json.loads(row["summary"])
            items.append(dict(id=row["id"], source=summary["source"], count=summary["count"],
                              destinations=summary["destinations"], finished=row["finished"],
                              rebuilt=bool(summary.get("rebuild_of")), checked=bool(summary.get("audit_of"))))
        return {"items": items, "next": page[9]["cursor"] if len(page) > 10 else None}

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
