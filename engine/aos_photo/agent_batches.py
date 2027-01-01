"""Session-local shoot partitions. Batch tickets authorize proposals only."""

import secrets

from fastapi import HTTPException

from aos_engine import studio_story


def partition(engine, sid, scope):
    story = None
    if scope == "story":
        story = {fid: i for i, fid in enumerate(studio_story.read(engine, sid).get("selected", []))}
    rows = engine.db.query(
        """SELECT id, pick, rating, misfire, inbound_json IS NOT NULL AND inbound_json != '' AS imported,
        EXISTS(SELECT 1 FROM predictions p WHERE p.frame_id=f.id AND p.shoot_id=f.shoot_id) AS edited
        FROM frames f WHERE shoot_id=? ORDER BY sort_index,filename,id""",
        (sid,),
    )
    groups = {"first": [], "edited": [], "protected": [], "excluded": []}
    if story is not None:
        rows.sort(key=lambda row: story.get(row["id"], len(story)))
    for row in rows:
        if scope == "shortlist" and row["pick"] != 1:
            continue
        if scope == "stars" and row["rating"] != 5:
            continue
        if story is not None and row["id"] not in story:
            continue
        if row["pick"] == -1 or row["misfire"]:
            key = "excluded"
        elif row["imported"]:
            key = "protected"
        else:
            key = "edited" if row["edited"] else "first"
        groups[key].append(row["id"])
    return groups


def prepare(engine, sid, session, scope, handle):
    groups = partition(engine, sid, scope)
    counts = {key: len(ids) for key, ids in groups.items()}
    tickets = {}
    batches = []
    for stage in ("first", "edited"):
        ids = groups[stage]
        for start in range(0, len(ids), 1000):
            group = ids[start : start + 1000]
            ticket = secrets.token_hex(12)
            tickets[ticket] = (scope, stage, start, group)
            samples = sorted({0, len(group) // 2, len(group) - 1})
            batches.append(
                {
                    "batch": ticket,
                    "stage": stage,
                    "count": len(group),
                    "offset": start,
                    "samples": [handle(group[i]) for i in samples],
                }
            )
    session["batches"] = tickets
    return {
        "scope": scope,
        "total": sum(counts.values()),
        "counts": counts,
        "batches": batches,
    }


def expand(engine, sid, session, name, args, handle, resolve):
    ticket = session.get("batches", {}).get(args["batch"])
    if not ticket:
        raise HTTPException(409, "Prepare the shoot again.")
    scope, stage, start, group = ticket
    if (stage == "first") != (name == "propose_first_edits"):
        raise HTTPException(409, "Check the batch stage.")
    current = partition(engine, sid, scope)[stage]
    if current[start : start + len(group)] != group:
        raise HTTPException(409, "The selection changed. Prepare the shoot again.")
    if "reference" in args:
        ref = resolve(args["reference"])
        if ref not in current:
            raise HTTPException(409, "Choose an edited sample within this scope.")
        group = [fid for fid in group if fid != ref]
    if not group:
        raise HTTPException(409, "Choose targets other than the sample.")
    targets = set(group)
    if any(not targets.isdisjoint(item.get("group") or []) for item in session["pending"]):
        raise HTTPException(409, "Review overlapping proposals first.")
    return {
        **{k: v for k, v in args.items() if k != "batch"},
        "photos": [handle(fid) for fid in group],
    }
