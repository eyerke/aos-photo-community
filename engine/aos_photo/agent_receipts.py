"""Recover a batch proposal after a lost reply. A receipt never grants write access."""

import hashlib
import json
import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException


@contextmanager
def storage():
    try:
        yield
    except (OSError, sqlite3.Error, ValueError):
        raise HTTPException(
            409, "Cannot verify the batch. Check local storage and review in Studio."
        ) from None


def snapshots(engine, sid, ids):
    """Catalog inputs only. No RAW, previews, original sidecars or destination reads."""
    if not sid or Path(sid).name != sid or sid == "..":
        raise ValueError("Invalid shoot")
    color = Path(engine.root) / "color" / sid
    if color.is_symlink() or color.parent.is_symlink():
        raise ValueError("Protected color folder")
    try:
        has_color = stat.S_ISDIR(color.stat().st_mode)
        if not has_color:
            raise ValueError("Invalid color directory")
    except FileNotFoundError:
        has_color = False
    result = {}
    for start in range(0, len(ids), 400):
        group = ids[start : start + 400]
        marks = ",".join("?" for _ in group)
        rows = engine.db.query(
            f"""SELECT f.id,f.file_hash,f.inbound_json,f.retouch_recipe_json,f.pick,f.misfire,
            p.frame_id,p.model_version,p.sliders_json,p.crop_json,p.local_json,c.curves_json
            FROM frames f LEFT JOIN predictions p ON p.frame_id=f.id AND p.shoot_id=f.shoot_id
            LEFT JOIN edit_curves c ON c.frame_id=f.id
            WHERE f.shoot_id=? AND f.id IN ({marks})""",
            (sid, *group),
        )
        for row in rows:
            fid = row["id"]
            path = color / (fid + ".json")
            if path.parent != color:
                raise ValueError("Protected color settings")
            stamp = hashlib.blake2b(
                json.dumps(row, sort_keys=True).encode(), digest_size=16
            )
            if not has_color:
                result[fid] = stamp.hexdigest()
                continue
            try:
                if not stat.S_ISREG(path.lstat().st_mode):
                    raise ValueError("Protected color settings")
                with path.open("rb") as source:
                    packet = source.read(1_048_577)
                    if len(packet) > 1_048_576:
                        raise ValueError("Unexpected color settings")
                    stamp.update(b"color" + packet)
            except FileNotFoundError:
                pass
            result[fid] = stamp.hexdigest()
    return result


def queue(engine, sid, session, batch, item, name):
    scope, stage, start, original = session["batches"][batch]
    ids = list(item["group"])
    ref = item.get("referenceFrame")
    if ref:
        ids.append(ref)
    with storage():
        stamps = snapshots(engine, sid, ids)
        if len(stamps) != len(ids):
            raise HTTPException(409, "Photos changed. Refresh the plan.")
        with engine.db.transaction() as db:
            db.execute(
                """INSERT INTO studio_batch_receipts
                (shoot, batch, operation, state, stamps, sample) VALUES(?,?,?,'waiting',?,?)""",
                (sid, batch, name, json.dumps(stamps), ref),
            )
            active = [entry[0] for entry in session.get("receipts", {}).values()]
            active.append(batch)
            marks = ",".join("?" for _ in active)
            db.execute(
                f"""DELETE FROM studio_batch_receipts WHERE shoot=? AND rowid NOT IN
                (SELECT rowid FROM studio_batch_receipts WHERE shoot=?
                ORDER BY (batch IN ({marks})) DESC, rowid DESC LIMIT 128)""",
                (sid, sid, *active),
            )
    session.setdefault("receipts", {})[item["id"]] = (
        batch,
        scope,
        stage,
        start,
        original,
        stamps,
        ref,
    )


def transition(engine, session, ident, *, review):
    receipts = session.get("receipts", {})
    entry = receipts.get(ident) if isinstance(ident, str) else None
    if not entry:
        return
    batch, scope, stage, start, original, stamps, ref = entry
    sid = session["shoot"]
    with storage():
        if review:
            from .agent_batches import partition

            current = partition(engine, sid, scope)[stage]
            if (
                current[start : start + len(original)] != original
                or (ref and ref not in current)
                or snapshots(engine, sid, list(stamps)) != stamps
            ):
                raise HTTPException(
                    409,
                    "Photos or edits changed. Dismiss this proposal and refresh the shoot.",
                )
        with engine.db.transaction() as db:
            cursor = db.execute(
                """UPDATE studio_batch_receipts SET state=?
                WHERE shoot=? AND batch=? AND state='waiting'""",
                ("opened" if review else "dismissed", sid, batch),
            )
            if review and cursor.rowcount != 1:
                raise HTTPException(409, "Refresh the shoot before reviewing.")
    del receipts[ident]
    return batch


def verify_starter(engine, sid, batch, ids):
    """Only a subset of the opened proposal can carry its receipt into approval."""
    stale = "This first edit request changed. Review a fresh selection."
    if not isinstance(batch, str) or not ids:
        raise HTTPException(409, stale)
    with storage():
        row = engine.db.query_one(
            """SELECT stamps FROM studio_batch_receipts WHERE shoot=? AND batch=?
            AND operation='propose_batch_first' AND state='opened' AND saved_count IS NULL""",
            (sid, batch),
        )
        if not row:
            raise HTTPException(409, stale)
        stamps = json.loads(row["stamps"])
        if not set(ids).issubset(stamps) or snapshots(engine, sid, ids) != {
            fid: stamps[fid] for fid in ids
        }:
            raise HTTPException(409, stale)


def status(engine, session, batch):
    sid = session["shoot"]
    with storage():
        row = engine.db.query_one(
            "SELECT operation,state,stamps,sample,saved_count FROM studio_batch_receipts WHERE shoot=? AND batch=?",
            (sid, batch),
        )
        if not row:
            return {
                "state": "unused" if batch in session.get("batches", {}) else "unknown"
            }
        state = row["state"]
        if state == "waiting" and not any(
            entry[0] == batch for entry in session.get("receipts", {}).values()
        ):
            state = "interrupted"
        stamps = json.loads(row["stamps"])
        now = snapshots(engine, sid, list(stamps))
        sample = row["sample"]
        result = {
            "state": state,
            "operation": row["operation"],
            "completion": "unverified",
        }
        if sample:
            result["sampleChanged"] = stamps.pop(sample) != now.get(sample)
        result["count"] = len(stamps)
        if row["saved_count"] is not None:
            result["saved"] = row["saved_count"]
            result["completion"] = (
                "saved" if row["saved_count"] == len(stamps) else "partial"
            )
        result["missing"] = sum(fid not in now for fid in stamps)
        result["changed"] = sum(
            fid in now and now[fid] != stamp for fid, stamp in stamps.items()
        )
        return result
