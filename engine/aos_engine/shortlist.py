"""Keep the preview, publication and one-level rollback of AI picks consistent."""
import hashlib
import json
import uuid

FIELDS = ("id", "filename", "pick", "locked_manual", "user_pick", "rating", "user_rating", "label",
          "cull_score", "eyes", "group_id", "scene_id", "duplicate_of", "misfire", "blur")
STALE = "The shoot changed. Refresh the shortlist before applying it."


def state(frames):
    return sorted(tuple(f[key] for key in FIELDS) for f in frames)


def publish(db, shoot_id, frames, chosen, options, preview, revision):
    original = state(frames)
    signature = json.dumps([shoot_id, options, original, sorted(chosen)], separators=(",", ":"))
    token = hashlib.sha256(signature.encode()).hexdigest()
    if revision is not None and revision != token:
        raise RuntimeError(STALE)
    if preview:
        return token, None
    changes = []
    for f in frames:
        if f["locked_manual"] or f["cull_score"] is None:
            continue
        pick = 1 if f["id"] in chosen else -1
        if pick != f["pick"]:
            changes.append((f["id"], f["pick"], pick))
    undo = None
    with db.transaction() as conn:
        rows = conn.execute(f"SELECT {','.join(FIELDS)} FROM frames WHERE shoot_id=?", (shoot_id,))
        if state(rows) != original:
            raise RuntimeError(STALE)
        if changes:
            undo = uuid.uuid4().hex
            conn.executemany("UPDATE frames SET pick=? WHERE id=? AND shoot_id=?",
                             [(new, fid, shoot_id) for fid, _, new in changes])
            conn.execute("INSERT OR REPLACE INTO shortlist_history VALUES (?, ?, ?)",
                         (shoot_id, undo, json.dumps(changes)))
    return token, undo


def undo_last(db, shoot_id, token):
    with db.transaction() as conn:
        row = conn.execute("SELECT token,snapshot FROM shortlist_history WHERE shoot_id=?", (shoot_id,)).fetchone()
        if not row or row["token"] != token:
            raise RuntimeError("This shortlist is no longer current. Refresh the shoot.")
        changes = json.loads(row["snapshot"])
        restored = conn.executemany(
            """UPDATE frames SET pick=? WHERE id=? AND shoot_id=? AND pick=?
               AND COALESCE(locked_manual,0)=0""",
            [(prior, fid, shoot_id, after) for fid, prior, after in changes],
        ).rowcount
        conn.execute("DELETE FROM shortlist_history WHERE shoot_id=?", (shoot_id,))
    return {"restored": restored, "skipped": len(changes)-restored}
