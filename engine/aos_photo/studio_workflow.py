"""One reviewed card at a time. A restart can never replay an interrupted import."""

import hashlib
import json
import plistlib
import subprocess
import sys
import threading
import time
from pathlib import Path

from aos_engine.portrait_desk import _replace
from aos_engine.studio_story import curate

from . import backup


def card_id(source):
    if sys.platform != "darwin":
        return None
    path = Path(source)
    if path.name.upper() != "DCIM" or path.parent.parent != Path("/Volumes"):
        return None
    try:
        info = plistlib.loads(
            subprocess.check_output(
                ["/usr/sbin/diskutil", "info", "-plist", str(path.parent)],
                timeout=4,
                stderr=subprocess.DEVNULL,
            )
        )
        if (
            info.get("Internal") is False
            and info.get("Removable") is True
            and info.get("MountPoint") == str(path.parent)
            and info.get("VolumeUUID")
        ):
            return info["VolumeUUID"]
    except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException):
        pass
    return None


def inspect(body):
    summary, files, identity = backup.plan(body.get("source"), body.get("destinations"))
    if (
        summary["same_volume"]
        or summary["drive_check"]["copies"] != "separate"
        or summary["drive_check"]["source_shares"]
    ):
        raise ValueError(
            "Choose two verified, independent backup drives separate from the source."
        )
    if not files or not any(
        Path(k).suffix.lower() in backup.RAW_SUFFIXES | backup.JPEG_SUFFIXES
        for k, _ in files
    ):
        raise ValueError("No supported photos found.")
    # A remount can change st_dev. Check the card UUID and persistent file identities instead.
    card = card_id(summary["source"])
    mode = body.get("mode")
    count = body.get("count")
    if (
        mode not in ("import", "cull", "edit", "story", "edit-story")
        or type(count) != int
        or not 1 <= count <= 100
    ):
        raise ValueError("Check the steps and story length.")
    facts = [
        summary["source"],
        summary["destinations"],
        identity[1:],
        card,
        mode,
        count,
        [[k, list(stamp[1:])] for k, stamp in files],
    ]
    stamp = hashlib.sha256(json.dumps(facts).encode()).hexdigest()
    return {
        "source": summary["source"],
        "destinations": summary["destinations"],
        "mode": mode,
        "count": count,
        "media": len(files),
        "ignored": summary["ignored"],
        "card": bool(card),
        "stamp": stamp,
    }, summary


class Workflows:
    def __init__(self, engine, manager, spawn):
        self.engine = engine
        self.manager = manager
        self.spawn = spawn
        self.file = engine.root / "Card workflow.json"
        self.lock = threading.RLock()
        if self.state()["status"] == "running":
            self.save(
                dict(
                    self.state(),
                    status="paused",
                    note="Interrupted. Check Backups and Shoots before retrying.",
                )
            )

    def state(self):
        with self.lock:
            return (
                json.loads(self.file.read_bytes())
                if self.file.exists()
                else {"status": "idle", "revision": 0}
            )

    def save(self, state):
        with self.lock:
            state = dict(state, revision=self.state()["revision"] + 1)
            _replace(self.file, json.dumps(state).encode())
            return state

    def configure(self, body):
        with self.lock:
            state = self.state()
            if (
                state["revision"] != body.get("revision")
                or state["status"] == "running"
            ):
                raise ValueError("Workflow changed. Refresh first.")
            if body.get("action") == "disable":
                return self.save({"status": "idle"})
            if state["status"] in ("waiting", "armed"):
                raise ValueError("Disable the current card trigger first.")
            if body.get("confirm") is not True or body.get("action") not in (
                "run",
                "arm",
            ):
                raise ValueError("Review the copy destinations first.")
            reviewed, summary = inspect(body)
            if reviewed["stamp"] != body.get("stamp"):
                raise ValueError("Files or drives changed. Review again.")
            if body["action"] == "arm":
                if not reviewed["card"]:
                    raise ValueError(
                        "Choose the DCIM folder on an identifiable removable card."
                    )
                return self.save(
                    {
                        "config": reviewed,
                        "status": "waiting",
                        "note": "Waiting for the card to eject.",
                    }
                )
            return self.launch(reviewed, summary)

    def poll(self):
        with self.lock:
            state = self.state()
            if state["status"] not in ("waiting", "armed"):
                return state
            rule = state["config"]
            if not Path(rule["source"]).parent.exists():
                if state["status"] == "waiting":
                    return self.save(
                        dict(
                            state,
                            status="armed",
                            note="Waiting for the reviewed card to return.",
                        )
                    )
                return state
            if state["status"] == "armed":
                try:
                    current, summary = inspect(rule)
                    if current == rule:
                        return self.launch(rule, summary)
                except (backup.BackupError, ValueError, OSError):
                    pass
                return self.save(
                    dict(
                        state,
                        status="paused",
                        note="Card or backup folders changed. Review the workflow again.",
                    )
                )
            return state

    def launch(self, rule, summary):
        def work(job):
            e = self.engine
            run = None

            def check():
                if e.is_cancelled(job):
                    active = self.manager.active
                    if run and active and active[0] == run:
                        active[1].set()
                    raise ValueError("Stopped")

            def mark(note, **changes):
                with self.lock:
                    self.save(dict(self.state(), note=note, **changes))

            try:
                check()
                run = self.manager.start(summary)
                mark("Verifying both copies…", receipt=run)
                while True:
                    check()
                    row = e.db.query_one(
                        "SELECT state FROM backup_runs WHERE id=?", (run,)
                    )
                    if row["state"] != "running":
                        break
                    time.sleep(0.4)
                primary = backup._primary(e.db, run)["path"]
                if any(
                    Path(s["path"]).resolve() == Path(primary) for s in e.list_shoots()
                ):
                    raise ValueError("Already imported")
                check()
                mark("Importing from the verified primary…")
                result = e.import_folder(primary, None, job)
                sid = result["shoot_id"]
                mark("Imported", shoot=sid)
                if result.get("skipped") or not result.get("imported"):
                    raise ValueError("Incomplete import")
                check()
                mode = rule["mode"]
                model = None
                if mode != "import":
                    mark("Culling the new shoot…")
                    cull = e.cull(sid, 0.5, 1, job)
                    if isinstance(cull, dict):
                        model = cull.get("culling_model")
                    check()
                if mode in ("edit", "edit-story"):
                    mark("Applying the starter edit…")
                    ids = e.db.query(
                        """SELECT f.id FROM frames f LEFT JOIN predictions p ON f.id=p.frame_id
                        WHERE f.shoot_id=? AND p.frame_id IS NULL AND f.pick=1 AND COALESCE(f.misfire,0)=0""",
                        (sid,),
                    )
                    if not ids:
                        raise ValueError("No unedited shortlisted photos")
                    e.edit(
                        sid,
                        "ey",
                        None,
                        job,
                        frame_ids=[r["id"] for r in ids],
                        unedited_only=True,
                    )
                    check()
                if mode in ("story", "edit-story"):
                    mark("Building the story…")
                    curate(e, sid, rule["count"], 0, lambda i, n: check())
                mark("Ready for review.", status="complete")
                result = {"shoot": sid, "receipt": run}
                if model:
                    result["culling_model"] = model
                return result
            except Exception:
                mark(
                    "Check Backups and Shoots before trying again. No automatic retry.",
                    status="paused",
                )
                raise

        self.save(
            {"config": rule, "status": "running", "note": "Checking backup folders…"}
        )
        try:
            job = self.spawn("workflow", None, work)
            return self.save(dict(self.state(), job=job["job_id"]))
        except Exception:
            self.save(
                dict(
                    self.state(), status="paused", note="Could not start the workflow."
                )
            )
            raise
