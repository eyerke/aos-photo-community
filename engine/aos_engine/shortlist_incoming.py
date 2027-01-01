"""Resolve a cull follow-up from the latest undo record, never from its thumbnails."""

import json
from hashlib import sha256

PREFIX = "added:"
STALE = "Those flags changed. Review the latest additions before editing."
UNAVAILABLE = "There’s no recent shortlist change to review in this shoot."


def _incoming(raw):
    try:
        record = json.loads(raw)
        if isinstance(record, dict) and "pairs" in record:
            # A prior undo nested under "previous" is not part of this change.
            ids = [b for _, b in record["pairs"] + record.get("additions", [])]
        else:
            changes = record["exchange"] if isinstance(record, dict) else record
            ids = [i for i, before, after in changes if after == 1 and before != 1]
        if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(
            ids
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ValueError(STALE) from None
    return ids


def _resolve(conn, sid, *, token=None, source=None):
    row = conn.execute(
        "SELECT token, snapshot FROM shortlist_history WHERE shoot_id=?", (sid,)
    ).fetchone()
    if not row:
        raise ValueError(STALE if source or token else UNAVAILABLE)
    revision = (
        PREFIX
        + sha256(json.dumps([sid, row["token"], row["snapshot"]]).encode()).hexdigest()
    )
    if (token is not None and token != row["token"]) or (
        source is not None and source != revision
    ):
        raise ValueError(STALE)
    ids = _incoming(row["snapshot"])
    if not ids:
        raise ValueError("The latest shortlist change didn’t add any photos.")
    if len(ids) > 1000:
        raise ValueError(
            "More than 1,000 photos were added. Choose a smaller set to edit."
        )
    # Read the entire cohort in capture order, rejecting any membership drift.
    expected = set(ids)
    ordered = [
        r["id"]
        for r in conn.execute(
            """SELECT id FROM frames WHERE shoot_id=? AND pick=1 AND NOT COALESCE(misfire,0)
               ORDER BY sort_index,id""",
            (sid,),
        )
        if r["id"] in expected
    ]
    if len(ordered) != len(ids):
        raise ValueError(STALE)
    return {"sourceScope": revision, "ids": ordered}


def recent(engine, sid, body):
    if body != {} and (
        set(body) != {"token"}
        or not isinstance(body["token"], str)
        or not body["token"]
    ):
        raise ValueError(STALE)
    with engine.db.transaction() as conn:
        return _resolve(conn, sid, token=body.get("token"))


def is_incoming(source):
    return isinstance(source, str) and source.startswith(PREFIX)


def verify(conn, sid, members, source):
    current = _resolve(conn, sid, source=source)
    if not members or not set(members).issubset(current["ids"]):
        raise ValueError(STALE)
