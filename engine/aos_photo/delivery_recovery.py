"""Persist delivery intent before atomic publication. Never restart work automatically."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat


def _identity(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not info.st_size:
        raise ValueError("Expected a regular nonempty export.")
    return [info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size]


def validate_saved(result):
    """Do not silently adopt missing or replaced files on retry."""
    files = result.get("files", [])
    sizes = result.get("sizes", [])
    identities = result.get("identities", [])
    if len(files) != len(sizes) or len(files) != len(identities):
        raise ValueError("This receipt cannot be verified. Start a new export.")
    try:
        for name, identity, size in zip(files, identities, sizes):
            if not identity or _identity(Path(name)) != [*identity, size]:
                raise ValueError("Changed export.")
    except (OSError, ValueError) as exc:
        raise ValueError("A saved file changed or moved. Review the folder and start a new export.") from exc


class PublishedFiles:
    """Bind the receipt to the staged inode, never a later occupant of its name."""

    def __init__(self, previous, journal, check=None):
        self.check = check
        self.files = list(previous.get("files") or [])
        self.identities = list(previous.get("identities") or [])
        self.sizes = list(previous.get("sizes") or [])
        self.origins = list(previous.get("origins") or [None] * len(self.files))
        self.journal = journal
        self.candidate = None

    def before_link(self, key, paired=False, fingerprint=None):
        record = self.journal.before_link(key, paired, fingerprint) if self.journal else None

        def capture(temp, destination):
            if self.check:
                self.check(key[0])
            # A collision can call this repeatedly. Commit only the winning link.
            identity = record(temp, destination) if record else _identity(temp)
            self.candidate = (destination, identity, key[0])
        return capture

    def append(self, path):
        if not self.candidate or self.candidate[0] != path:
            raise ValueError("Missing export identity.")
        _, identity, fid = self.candidate
        self.candidate = None
        self.files.append(str(path))
        self.origins.append(fid)
        self.identities.append(identity[:3])
        self.sizes.append(identity[3])


class Journal:
    def __init__(self, db, job, connection, previous=None):
        self.db, self.job = db, job
        self.prior = previous
        # Preserve the earlier checkpoint even if a retry dies while queued.
        connection.execute("INSERT INTO delivery_runs(job, owner, plan) VALUES (?,?,?)",
                           (job, os.getpid(), json.dumps(previous) if previous else None))

    def start(self, plan):
        self.db.execute("UPDATE delivery_runs SET plan=? WHERE job=?", (json.dumps(plan), self.job))

        # From here on the new delivery may have published files.
        self.prior = None

    def restore_queued_retry(self):
        """A failed validation before start cannot have published any files."""
        if not self.prior:
            return False
        with self.db.transaction() as conn:
            cursor = conn.execute("""UPDATE jobs SET status='cancelled', step='recovered',
                message='Export changed before it could resume. Review the original settings.',
                result_json=? WHERE id=? AND result_json IS NULL AND status IN ('running','cancelled')""",
                (json.dumps(self.prior), self.job))
        return cursor.rowcount == 1

    def before_link(self, key, needs_sidecar=False, fingerprint=None):
        def record(temp, destination):
            # Both names refer to the same inode after a successful hard link.
            # Record each candidate before link(), including collision retries.
            identity = _identity(temp)
            entry = [*key, needs_sidecar, str(destination), identity, fingerprint]
            self.db.execute("INSERT INTO delivery_links(job, entry) VALUES (?,?)",
                            (self.job, json.dumps(entry)))
            return identity
        return record

    def close(self):
        with self.db.transaction() as conn:
            _clear(conn, self.job)


def _clear(conn, job):
    conn.execute("DELETE FROM delivery_links WHERE job=?", (job,))
    conn.execute("DELETE FROM delivery_runs WHERE job=?", (job,))


def _replay(conn, job, plan):
    validate_saved(plan)
    pending = {(fid, pid): stem for fid, pid, stem in plan["remaining"]}
    for row in conn.execute("SELECT entry FROM delivery_links WHERE job=? ORDER BY rowid", (job,)):
        fid, pid, needs_sidecar, name, identity, *extra = json.loads(row["entry"])
        path = Path(name)
        try:
            if _identity(path) != identity:
                continue  # Another writer won the filename. Never adopt its file.
        except (FileNotFoundError, ValueError):
            continue
        if (fid, pid) not in pending:
            continue
        plan.setdefault("origins", [None] * len(plan["files"])).append(fid)
        plan["files"].append(name)
        if "gallery_frames" in plan:
            plan["gallery_frames"].append(fid)
        plan["identities"].append(identity[:3])
        plan["sizes"].append(identity[3])
        if needs_sidecar:
            pending[fid, pid] = path.stem
            if extra and extra[0]:
                plan.setdefault("sidecar_fingerprints", {})[str(path.with_suffix(".xmp"))] = extra[0]
        else:
            plan.get("sidecar_fingerprints", {}).pop(name, None)
            del pending[fid, pid]
    plan.update(interrupted=True, skipped=[], low_space=False, cancelled=bool(pending), completed=plan["total"] - len(pending),
                count=len(plan["files"]), file_count=len(plan["files"]),
                remaining=[[fid, pid, stem] for (fid, pid), stem in pending.items()])
    if plan["plan"].get("gallery"):
        plan["gallery_folder"] = Path(plan["output_folder"]).name
    if not pending and plan["plan"].get("gallery"):
        plan["gallery_error"] = "Check the gallery folder after restart."
    return plan


def recover_deliveries(db):
    db.execute("CREATE TABLE IF NOT EXISTS delivery_runs(job TEXT PRIMARY KEY, owner INTEGER, plan TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS delivery_links(job TEXT, entry TEXT)")
    db.execute("CREATE INDEX IF NOT EXISTS delivery_by_job ON delivery_links(job)")
    if os.name != "posix":
        return
    for run in db.query("SELECT job,owner FROM delivery_runs"):
        try:
            os.kill(run["owner"], 0)
        except ProcessLookupError:
            pass
        except PermissionError:
            continue
        else:
            continue
        job = run["job"]
        with db.transaction() as conn:
            row = conn.execute("""SELECT plan FROM delivery_runs JOIN jobs ON jobs.id=delivery_runs.job
                WHERE job=? AND status IN ('running','cancelled') AND result_json IS NULL""", (job,)).fetchone()
            if row:
                try:
                    if not row["plan"]:
                        raise ValueError("Interrupted before export started. Start a new export.")
                    result = _replay(conn, job, json.loads(row["plan"]))
                except (OSError, ValueError, TypeError, KeyError):
                    conn.execute("""UPDATE jobs SET status='error',step='error',message=? WHERE id=?""",
                                 ("Interrupted export could not be verified. Check the folder before retrying.", job))
                else:
                    status = "cancelled" if result["remaining"] else "done"
                    conn.execute("""UPDATE jobs SET status=?,step='recovered',message=?,progress=?,result_json=?
                                    WHERE id=?""", (status, "Recovered after restart", result["completed"] / result["total"],
                                                    json.dumps(result), job))
            _clear(conn, job)
