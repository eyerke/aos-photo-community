"""Publish the same privacy-limited receipt for native Shortcuts file actions."""
from functools import lru_cache
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import threading
import time


@lru_cache(maxsize=1)
def query():
    # Share the exact export validation with the standalone helper. Read only
    # the packaged SQL, never run a shell or use an untrusted library file.
    script = Path(__file__).with_name("shortcut-status.sh")
    if not script.is_file():
        script = Path(__file__).resolve().parents[2] / "scripts/shortcut-status.sh"
    sql = script.read_text(encoding="utf-8").split("PRAGMA query_only=ON;\n", 1)[1].split("\nSQL\n", 1)[0]
    return sql.replace("'age_seconds',max(0,unixepoch()-unixepoch(updated_at))",
                       "'updated_at',unixepoch(updated_at)")


class StatusFile:
    def __init__(self, db):
        self.db = db
        self.folder = db.path.parent / "Automation"
        self.lock = threading.Lock()
        self.last = 0.

    def publish(self, *, force=False):
        # The side file is advisory. Failure must never interrupt the real job.
        with self.lock:
            if not force and time.monotonic() - self.last < .5:
                return
            self.last = time.monotonic()
            try:
                row = self.db.query_one("SELECT (" + query().rstrip().rstrip(";") + ") AS receipt")
                status = json.loads(row["receipt"])
                if set(status) not in ({"status"}, {"task","status","percent","updated_at"}):
                    return
                self.folder.mkdir(mode=0o700, exist_ok=True)
                if self.folder.is_symlink():
                    return
                with tempfile.NamedTemporaryFile(dir=self.folder, delete=False) as stream:
                    tmp = Path(stream.name)
                    try:
                        stream.write(json.dumps(status, separators=(",", ":")).encode())
                        stream.close()
                        os.replace(tmp, self.folder / "Status.json")
                    finally:
                        tmp.unlink(missing_ok=True)
            except (OSError, sqlite3.Error, ValueError, IndexError):
                return
