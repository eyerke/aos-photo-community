"""Make room for explicit omissions without rebuilding a shortlist."""

import json
import uuid
from collections import defaultdict

from . import shortlist, studio_story

STALE = "The shortlist changed. Check for missed photos again."
NO_ROOM = "I couldn’t make enough room without losing coverage or protected photos. Try fewer photos or add flags instead."


def _story(engine, sid):
    try:
        chosen = studio_story.read(engine, sid).get("selected", [])
        if not isinstance(chosen, list) or not all(isinstance(i, str) for i in chosen):
            raise ValueError
        return set(chosen)
    except (OSError, AttributeError, ValueError):
        raise ValueError("Check the saved story before replacing flags.") from None


def _protected(conn, sid):
    return {
        r[0]
        for r in conn.execute(
            """SELECT frame_id FROM overrides WHERE shoot_id=?
           UNION SELECT frame_id FROM studio_light_kept WHERE shoot_id=?
           UNION SELECT frame_id FROM shoot_covers WHERE shoot_id=?""",
            (sid, sid, sid),
        )
    }


def _available(frames, times, protected):
    # Only consider extras with a retained, usable alternative in the SAME
    # burst, scene and time slot. A new addition can never be that anchor.
    buckets = defaultdict(list)
    for f in frames:
        key = f["group_id"], f["scene_id"], times[f["id"]]
        if (
            f["pick"] == 1
            and all(key)
            and f["cull_score"] is not None
            and not f["is_retouched_copy"]
            and not f["misfire"]
            and not f["duplicate_of"]
        ):
            buckets[key].append(f)

    def safe(f):
        return not (
            f["blur"]
            or shortlist.has_eye_warning(f)
            or f["exposure_badge"] in ("underexposed", "overexposed")
        )

    def fixed(f):
        return (
            f["id"] in protected
            or f["locked_manual"]
            or f["user_pick"] is not None
            or f["user_rating"] is not None
            or f["rating"] == 5
        )

    extras = []
    for group in buckets.values():
        if len(group) < 2:
            continue
        anchor = max(
            (f for f in group if safe(f)),
            default=None,
            key=lambda f: (
                bool(fixed(f)),
                not shortlist.uncertain_eyes(f),
                f["cull_score"],
                f["id"],
            ),
        )
        if anchor:
            for f in group:
                if f is not anchor and not fixed(f):
                    extras.append((safe(f), f["cull_score"], f["id"], anchor["id"]))
    # A warning is a reason to inspect an extra, not a verdict on the picture.
    return sorted(extras)


def _check_idle(conn, sid):
    if conn.execute(
        "SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('queued','running')", (sid,)
    ).fetchone():
        raise RuntimeError("Wait for processing to finish before changing flags.")


def exchange(
    engine, sid, revision, frames, times, additions, approval, leaving, preserve
):
    by_id = {f["id"]: f for f in frames}
    if any(by_id[i]["user_pick"] is not None for i in additions):
        raise ValueError(
            "A suggested photo already has a manual decision. Check the cull again."
        )
    with studio_story.LOCK:
        story = _story(engine, sid)
        with engine.db.transaction() as conn:
            _check_idle(conn, sid)
            # Recheck all inputs under the same write lock used to publish.
            extra = ("is_retouched_copy", "exposure_badge")
            fields = ",".join((*shortlist.FIELDS, *extra))
            rows = list(
                conn.execute(f"SELECT {fields} FROM frames WHERE shoot_id=?", (sid,))
            )
            if shortlist.state(rows) != shortlist.state(frames) or any(
                bool(r["is_retouched_copy"]) != by_id[r["id"]]["is_retouched_copy"]
                or r["exposure_badge"] != by_id[r["id"]]["exposure_badge"]
                for r in rows
            ):
                raise ValueError(STALE)
            eyes = conn.execute(
                "SELECT frame_id,eye_open FROM faces WHERE shoot_id=? ORDER BY frame_id,id",
                (sid,),
            )
            if [tuple(r) for r in eyes] != shortlist.eye_snapshot(frames):
                raise ValueError(STALE)
            available = _available(frames, times, story | _protected(conn, sid))
            choices = available[: len(additions)]
            if len(choices) != len(additions):
                raise ValueError(STALE if approval else NO_ROOM)
            # Replay the photographer’s vetoes in order. A veto may only
            # replace its own row, never silently shift the other comparisons.
            for n, fid in enumerate(preserve, start=len(additions)):
                slot = next((i for i, row in enumerate(choices) if row[2] == fid), None)
                if slot is None:
                    raise ValueError(STALE)
                if n >= len(available):
                    raise ValueError(STALE if approval else NO_ROOM)
                choices[slot] = available[n]
            released = [row[2] for row in choices]
            retained = [row[3] for row in choices]
            before = sum(f["pick"] == 1 for f in frames)
            token, _ = shortlist.publish(
                engine.db,
                sid,
                frames,
                set(additions),
                ("exchange-v1", revision, additions, released, retained, preserve),
                True,
                approval,
            )
            undo = None
            if approval is not None:
                if leaving != released:
                    raise ValueError(STALE)
                undo = uuid.uuid4().hex
                changes = [(i, by_id[i]["pick"], 1) for i in additions] + [
                    (i, 1, -1) for i in released
                ]
                conn.executemany(
                    "UPDATE frames SET pick=? WHERE id=? AND shoot_id=?",
                    [(new, i, sid) for i, _, new in changes],
                )
                conn.execute(
                    "INSERT OR REPLACE INTO shortlist_history VALUES (?,?,?)",
                    (sid, undo, json.dumps({"exchange": changes})),
                )
    return {
        "approval": token,
        "ids": additions,
        "leaving": released,
        **({"preserve": preserve} if preserve else {}),
        "retained": retained,
        "before": before,
        "after": before,
        "undo": undo,
    }


def undo_exchange(conn, sid, changes):
    """Restore the exact prior values together, including neutral and NULL."""
    _check_idle(conn, sid)
    current = dict(
        conn.execute(
            """SELECT id,pick FROM frames WHERE shoot_id=? AND COALESCE(locked_manual,0)=0
           AND user_pick IS NULL""",
            (sid,),
        )
    )
    if any(current.get(i) != new for i, _, new in changes):
        raise RuntimeError("A flag in this swap changed. No photos were restored.")
    conn.executemany(
        "UPDATE frames SET pick=? WHERE id=? AND shoot_id=?",
        [(old, i, sid) for i, old, _ in changes],
    )
    conn.execute("DELETE FROM shortlist_history WHERE shoot_id=?", (sid,))
    return {"restored": len(changes), "skipped": 0}
