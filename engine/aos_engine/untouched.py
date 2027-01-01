"""Publish new edits as one insert-only batch, without holding SQLite during render."""

import fcntl
import json
import os
import re
import stat
import tempfile
from datetime import UTC, datetime
from pathlib import Path

INSERT = """INSERT INTO predictions (frame_id, shoot_id, prediction_id, preset, model_version,
    sliders_json, guardrails_json, crop_json, before_path, after_path, created_at, local_json, intensity)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""

STALE = "A photo changed while editing. Reload the selection and try again."


def _revision(frame):
    inbound = frame["inbound_json"]
    if inbound and isinstance(inbound, str):
        try:
            inbound = json.loads(inbound)
        except ValueError:
            pass
    return (
        frame["path"],
        frame["file_hash"],
        frame["pick"],
        frame["misfire"],
        frame["rating"],
        frame["locked_manual"],
        frame["orientation"],
        inbound,
    )


def _now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def _lock(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _cleanup(folder, fd):
    # Only remove generated previews and interrupted atomic JPEG writes.
    # Never recurse into an unexpected file tree or follow links.
    for name in os.listdir(fd):
        if not re.fullmatch(
            r"frm_[a-f0-9]{12}(-[\w-]+)?-(before|after)(-plain)?\.jpg|\.aos-[\w-]+\.tmp",
            name,
        ):
            continue
        if stat.S_ISREG(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
            os.unlink(name, dir_fd=fd)
    if not os.listdir(fd) and os.path.samestat(os.fstat(fd), folder.lstat()):
        folder.rmdir()


def _discard(engine, folder, fd, interrupted):
    # Recheck the journal after acquiring the directory lock. Another process
    # may have committed the batch since startup enumerated pending work.
    with engine.db.transaction() as conn:
        pending = conn.execute(
            "SELECT * FROM pending_starter_batches WHERE token=?", (folder.name,)
        ).fetchone()
        if not pending or pending["shoot_id"] != folder.parent.name:
            return
        if interrupted:
            message = (
                "Editing stopped before saving. Review the selection and try again."
            )
            conn.execute(
                """UPDATE jobs SET status='error',step='interrupted',message=?,error=?,updated_at=?
                            WHERE id=? AND status='running'""",
                (message, message, _now(), pending["job_id"]),
            )
    # Retain the directory lock and journal during cleanup, but release the
    # SQLite writer lock before unlinking potentially thousands of files.
    if fd is not None:
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino) == (pending["device"], pending["inode"]):
            _cleanup(folder, fd)
    engine.db.execute(
        "DELETE FROM pending_starter_batches WHERE token=? AND shoot_id=?",
        (folder.name, folder.parent.name),
    )


def recover_pending(engine):
    for row in engine.db.query("SELECT token,shoot_id FROM pending_starter_batches"):
        sid, token = row["shoot_id"], row["token"]
        if not re.fullmatch(r"sht_[a-f0-9]{12}", sid) or not re.fullmatch(
            r"batch-[a-z0-9_]{8}", token
        ):
            continue
        folder = engine.root / "renders" / sid / token
        if folder.parent.is_symlink() or folder.parent.parent.is_symlink():
            continue
        fd = None
        try:
            try:
                fd = _lock(folder)
            except BlockingIOError:
                continue
            except FileNotFoundError:
                pass
            _discard(engine, folder, fd, True)
        except OSError as exc:
            engine.log(f"Starter recovery deferred: {exc}")
        finally:
            if fd is not None:
                os.close(fd)


class UntouchedBatch:
    def __init__(self, receipt=None):
        self.receipt = receipt
        self.folder = None
        self.rows = []
        self.fd = None
        self.published = False

    def begin(self, engine, sid, job):
        parent = engine.root / "renders" / sid
        parent.mkdir(parents=True, exist_ok=True)
        self.folder = Path(tempfile.mkdtemp(prefix="batch-", dir=parent))
        self.fd = _lock(self.folder)
        info = os.fstat(self.fd)
        engine.db.execute(
            "INSERT INTO pending_starter_batches(token,shoot_id,job_id,device,inode) VALUES (?,?,?,?,?)",
            (self.folder.name, sid, job, info.st_dev, info.st_ino),
        )

    def close(self, engine):
        if self.fd is not None:
            try:
                if not self.published:
                    _discard(engine, self.folder, self.fd, False)
            finally:
                os.close(self.fd)

    def publish(self, engine, sid, job, frames, result, preset):
        # Never replace the winning job's previews, even on a late conflict.
        with engine._first_edit_lock:
            with engine.db.transaction() as conn:
                if job:
                    state = conn.execute(
                        "SELECT status FROM jobs WHERE id=?", (job,)
                    ).fetchone()
                    if engine.is_cancelled(job) or (state and state[0] == "cancelled"):
                        return False
                    if not state or state[0] != "running":
                        raise RuntimeError(STALE)
                expected = {f["id"]: _revision(f) for f in frames}
                if (
                    len(self.rows) != len(expected)
                    or {r[0] for r in self.rows} != expected.keys()
                ):
                    raise RuntimeError(STALE)
                current = conn.execute(
                    """SELECT f.id, f.path, f.file_hash, f.pick, f.misfire, f.rating,
                              f.locked_manual, f.orientation, f.inbound_json FROM frames f
                       WHERE f.shoot_id=? AND NOT EXISTS
                       (SELECT 1 FROM predictions p WHERE p.frame_id=f.id)""",
                    (sid,),
                )
                if {
                    r["id"]: _revision(r) for r in current if r["id"] in expected
                } != expected:
                    raise RuntimeError(STALE)
                if not os.path.samestat(os.fstat(self.fd), self.folder.lstat()):
                    raise RuntimeError(STALE)
                if self.receipt is not None:
                    receipt = conn.execute(
                        """SELECT stamps FROM studio_batch_receipts WHERE shoot=? AND batch=?
                           AND operation='propose_batch_first' AND state='opened' AND saved_count IS NULL""",
                        (sid, self.receipt),
                    ).fetchone()
                    if (
                        not receipt
                        or not expected.keys() <= json.loads(receipt[0]).keys()
                    ):
                        raise RuntimeError(STALE)
                    conn.execute(
                        """UPDATE studio_batch_receipts SET saved_count=? WHERE shoot=? AND batch=?""",
                        (len(expected), sid, self.receipt),
                    )
                conn.executemany(INSERT, self.rows)
                conn.execute(
                    """UPDATE shoots SET status='edited' WHERE id=? AND status IN ('ingested','culled')""",
                    (sid,),
                )
                if preset is not None:
                    conn.execute(
                        "UPDATE shoots SET preset_id=?,preset_version=? WHERE id=?",
                        (preset["id"], preset["version"], sid),
                    )
                # The card workflow may still have a story to build.
                if job:
                    conn.execute(
                        """UPDATE jobs SET status='done',step='done',message='Done',progress=1,
                                result_json=?,updated_at=? WHERE id=? AND kind IN ('edit','studio-starter') AND shoot_id=?""",
                        (json.dumps(result), _now(), job, sid),
                    )
                if (
                    conn.execute(
                        "DELETE FROM pending_starter_batches WHERE token=? AND shoot_id=?",
                        (self.folder.name, sid),
                    ).rowcount
                    != 1
                ):
                    raise RuntimeError(STALE)
            self.published = True
        return True
