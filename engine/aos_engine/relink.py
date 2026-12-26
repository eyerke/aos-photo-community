"""Verify a whole shoot before changing catalog paths. Never modify originals."""
from __future__ import annotations

from pathlib import Path
import threading
import time

from aos_engine.raw_decode import content_hash, file_hash, file_identity
from aos_engine.xmp import find_sidecar


def _rows(conn, sid):
    return [tuple(row) for row in conn.execute(
        """SELECT id,path,file_hash,file_size FROM frames WHERE shoot_id=?
           AND COALESCE(is_retouched_copy,0)=0 ORDER BY id""", (sid,))]


def _snapshot(path):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Choose a folder containing real files, without symbolic links.")
    sidecar = find_sidecar(path)
    return file_identity(path), (str(sidecar), file_identity(sidecar)) if sidecar else None


class Relinker:
    """Small process-local previews. A restart always requires another check."""

    def __init__(self, engine):
        self.engine = engine
        self.lock = threading.Lock()
        self.plans = {}

    def check(self, sid, folder, job):
        root = Path(folder).expanduser().resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Choose the folder containing the originals.")
        with self.engine.db.transaction() as conn:
            old = Path(conn.execute("SELECT path FROM shoots WHERE id=?", (sid,)).fetchone()[0])
            rows = _rows(conn, sid)
        if not rows:
            raise ValueError("There are no originals to reconnect.")
        changes, issues, sidecars = [], [], set()
        for index, (fid, name, digest, size) in enumerate(rows):
            if self.engine.is_cancelled(job):
                return {}
            if index % 16 == 0:
                self.engine.update_job(job, progress=index / len(rows), message=f"Checking {index+1} of {len(rows)}")
            path = Path(name)
            try:
                relative = path.relative_to(old)
                if ".." in relative.parts:
                    raise ValueError
            except ValueError:
                raise ValueError("Some originals are outside this shoot folder.") from None
            target = root / relative
            try:
                stamp = _snapshot(target)
                if stamp[0][2] != size:
                    raise ValueError("Different size")
                if not (digest or "").startswith("sha256:"):
                    # Older catalogs only sampled the first MiB. Require an online baseline.
                    if not path.is_file():
                        raise ValueError("Reconnect the original drive to verify this older import")
                    source = file_identity(path)
                    if not digest or file_hash(path) != digest:
                        raise ValueError("Original no longer matches this catalog")
                    digest = content_hash(path) if path != target else None
                    if source != file_identity(path):
                        raise ValueError("Original changed during verification")
                actual = content_hash(target)
                if (digest and actual != digest) or _snapshot(target) != stamp:
                    raise ValueError("Contents differ or changed during verification")
                if stamp[1]:
                    sidecars.add(stamp[1][0])
                changes.append((target, stamp, actual, fid))
            except (OSError, RuntimeError, ValueError) as exc:
                reason = str(exc) if isinstance(exc, ValueError) else "Missing or unreadable file"
                issues.append(f"{relative}: {reason}")
        if not issues:
            with self.lock:
                if len(self.plans) >= 8:
                    self.plans.pop(next(iter(self.plans)))
                self.plans[job] = (sid, old, root, rows, changes, time.monotonic())
        return dict(folder=str(root), matched=len(changes), total=len(rows), issues=issues[:12],
                    sidecars=len(sidecars), same=old.absolute() == root)

    def apply(self, sid, job):
        with self.lock:
            plan = self.plans.get(job)
            if not plan or plan[0] != sid or time.monotonic() - plan[-1] > 900:
                raise ValueError("Check this folder again before reconnecting.")
            del self.plans[job]
        _, old, root, rows, changes, _ = plan
        check = self.engine.get_job(job)
        if not check or check["status"] != "done":
            raise ValueError("Folder verification is incomplete.")
        # Avoid holding SQLite's writer lock during filesystem access.
        for target, stamp, _, _ in changes:
            if _snapshot(target) != stamp:
                raise ValueError("A photo or sidecar changed. Check the folder again.")
        with self.engine.db.transaction() as conn:
            current = conn.execute("SELECT path FROM shoots WHERE id=?", (sid,)).fetchone()
            if not current or current[0] != str(old) or _rows(conn, sid) != rows:
                raise ValueError("The catalog changed. Check the folder again.")
            if conn.execute("SELECT 1 FROM jobs WHERE shoot_id=? AND status='running' AND kind!='relink'", (sid,)).fetchone():
                raise ValueError("Finish the active job before reconnecting.")
            conn.executemany("UPDATE frames SET path=?,file_hash=? WHERE id=?",
                             [(str(path), digest, fid) for path, _, digest, fid in changes])
            conn.execute("UPDATE shoots SET path=? WHERE id=?", (str(root), sid))
        return {"path": str(root), "count": len(rows)}
