"""Keep the preview, publication and one-level rollback of AI picks consistent."""
import hashlib
import json
import uuid

FIELDS = ("id", "filename", "pick", "locked_manual", "user_pick", "rating", "user_rating", "label",
          "cull_score", "eyes", "group_id", "scene_id", "duplicate_of", "misfire", "blur", "captured_at")
STALE = "The shoot changed. Refresh the shortlist before applying it."


def state(frames):
    return sorted(tuple(f[key] for key in FIELDS) for f in frames)


def has_eye_warning(frame):
    """A group shot can have a secondary blink even if the main subjects look up."""
    from aos_engine.faces import eye_warning
    return frame.get("eyes") in ("closed", "partial") or any(
        eye_warning(f.get("eye_open_score"), f.get("eyes_unmeasured")) in ("closed", "partial")
        for f in frame.get("faces") or []
    )


def uncertain_eyes(frame):
    """An unmeasured face can coexist with a warning on another person."""
    from aos_engine.faces import eye_warning
    return frame.get("eyes") == "cant_tell" or any(
        eye_warning(face.get("eye_open_score"), face.get("eyes_unmeasured")) == "unknown"
        for face in frame.get("faces") or []
    )


def target_guide(frames):
    """Estimate a *size*, independently of how the photographer ranks the set.

    Count one slot per unrepresented burst with a usable candidate. Do not
    promise a clean expression or guess how many moments unscored RAWs contain.
    """
    protected = 0
    covered = set()
    usable = set()
    unscored = ungrouped = 0
    eligible = 0
    for f in frames:
        group = f["group_id"]
        scored = f["cull_score"] is not None
        if not scored:
            unscored += 1
        if f["locked_manual"] or not scored:
            if f["pick"] == 1:
                protected += 1
                covered.add(group)
            continue
        if f["duplicate_of"] or f["misfire"]:
            continue
        eligible += 1
        if not group:
            ungrouped += 1
        elif not f["blur"] and not has_eye_warning(f):
            usable.add(group)
    additional = len(usable - covered)
    suggested = protected + additional
    return {
        "suggested": suggested if additional and not (unscored or ungrouped) else None,
        "additionalBursts": additional,
        "protected": protected,
        "maximum": protected + eligible,
        "unscored": unscored,
        "ungrouped": ungrouped,
    }


def percent_count(total, percent):
    """Nearest whole photo, ties up. Always keep at least one in a nonempty set."""
    if type(percent) is not int or not 1 <= percent <= 100:
        raise ValueError("Use a whole percentage from 1 to 100.")
    return max(1, (total * percent + 50) // 100) if total else 0


def eye_snapshot(frames):
    # _attach_faces preserves insertion order within each frame, including unknowns.
    return [(frame["id"], None if face.get("eyes_unmeasured") else face.get("eye_open_score"))
            for frame in sorted(frames, key=lambda f: f["id"]) for face in frame.get("faces") or []]


def publish(db, shoot_id, frames, chosen, options, preview, revision, *, add_only=False):
    original = state(frames)
    eyes = eye_snapshot(frames)
    signature = json.dumps([shoot_id, options, original, eyes, sorted(chosen)], separators=(",", ":"))
    token = hashlib.sha256(signature.encode()).hexdigest()
    if revision is not None and revision != token:
        raise RuntimeError(STALE)
    if preview:
        return token, None
    changes = []
    for f in frames:
        if f["locked_manual"] or f["cull_score"] is None:
            continue
        if add_only and f["id"] not in chosen:
            continue
        pick = 1 if f["id"] in chosen else -1
        if pick != f["pick"]:
            changes.append((f["id"], f["pick"], pick))
    undo = None
    with db.transaction() as conn:
        if add_only and (len(changes) != len(chosen) or conn.execute(
                "SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('queued','running')", (shoot_id,)).fetchone()):
            raise RuntimeError(STALE)
        rows = conn.execute(f"SELECT {','.join(FIELDS)} FROM frames WHERE shoot_id=?", (shoot_id,))
        if state(rows) != original:
            raise RuntimeError(STALE)
        current = conn.execute("SELECT frame_id,eye_open FROM faces WHERE shoot_id=? ORDER BY frame_id,id",
                               (shoot_id,))
        if [tuple(row) for row in current] != eyes:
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
        if isinstance(changes, dict):
            if "exchange" in changes:
                from .shortlist_exchange import undo_exchange
                return undo_exchange(conn, shoot_id, changes["exchange"])
            from .shortlist_alternates import undo_pairs
            return undo_pairs(conn, shoot_id, changes)
        restored = conn.executemany(
            """UPDATE frames SET pick=? WHERE id=? AND shoot_id=? AND pick=?
               AND COALESCE(locked_manual,0)=0""",
            [(prior, fid, shoot_id, after) for fid, prior, after in changes],
        ).rowcount
        conn.execute("DELETE FROM shortlist_history WHERE shoot_id=?", (shoot_id,))
    return {"restored": restored, "skipped": len(changes)-restored}
