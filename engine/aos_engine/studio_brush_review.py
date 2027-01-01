"""Revisit the exact soft strokes of the most recent face-light approval."""

import hashlib
import json
import secrets
import time

from . import studio_detail as detail
from . import studio_face_fill as fill
from . import studio_proofs as proofs
from .studio_edits import fingerprint
from .studio_light_review import _Reader

STALE = "This face edit has changed. Check the latest version before adjusting it."
MATCH = "This brush has a Camera Raw match. Keep the match or undo that edit before changing it."
STEPS = fill.LEVELS + fill.portrait_brush.RECOVERY_STOPS


def frames(plan):
    if 1 <= len(plan) <= 60 and all(
        p.get("local") and p.get("brushBase") for p in plan
    ):
        return [p["frame"] for p in plan]
    return []


def _latest(db, sid, token):
    if not isinstance(token, str) or not token:
        raise ValueError(STALE)
    row = db.query_one(
        "SELECT plan FROM studio_changes WHERE shoot=? AND token=?", (sid, token)
    )
    plan = json.loads(row["plan"]) if row else []
    ids = frames(plan)
    if not ids or len(set(ids)) != len(plan):
        raise ValueError(STALE)
    return dict(zip(ids, plan))


def _recipe(changes, sid, item, amount):
    fid = item["frame"]
    db = changes.e.db
    raw = db.query_one(
        "SELECT * FROM predictions WHERE shoot_id=? AND frame_id=?", (sid, fid)
    )
    if not raw or raw["local_json"] != item["new"] or fingerprint(raw) != item["after"]:
        raise ValueError(STALE)
    local = json.loads(item["new"])
    old = local[fill.KEY]
    fill._brush(old)
    if "adobe" in old:
        raise ValueError(MATCH)
    if not local.get("enabled", True):
        raise ValueError(STALE)
    levels = fill.SOFTEN if old["ev"] < 0 else STEPS
    steps = [level for level in levels if abs(level) < abs(old["ev"])]
    if not steps:
        raise ValueError(
            "This brush is already at its gentlest strength. You can undo the last edit."
        )
    ev = (
        steps[-1]
        if amount == "less"
        else min(steps, key=lambda v: abs(old["ev"] / 2 - v))
    )
    # Only the strength changes. No fresh face detection or coordinates from the caller.
    updated = {**local, fill.KEY: {**old, "ev": ev}}
    encoded = json.dumps(updated, allow_nan=False)
    return (
        raw,
        old,
        updated,
        {
            "frame": fid,
            "local": True,
            "old": item["new"],
            "new": encoded,
            "before": item["after"],
            "after": fingerprint(dict(raw, local_json=encoded)),
            "brushBase": item["brushBase"],
            "label": "Face light · reduced",
        },
    )


def _check(changes, db, sid, item):
    stamp = proofs._state(changes, db, sid, item["frame"], respect_kept=True)
    if stamp[0] != item["after"] or stamp[1] != item["brushBase"]:
        raise ValueError(STALE)


def _render(changes, sid, item, amount):
    fid = item["frame"]
    _check(changes, changes.e.db, sid, item)
    raw, old, local, update = _recipe(changes, sid, item, amount)
    current = proofs._baseline(changes, fid)
    proof = fill._render(changes, fid, local, local[fill.KEY])
    _check(changes, changes.e.db, sid, item)
    digest = (hashlib.sha256(current).digest(), hashlib.sha256(proof).digest())
    return raw, old, local[fill.KEY], update, current, proof, digest


def _preview(changes, sid, body, plan):
    fid, amount = body["frame"], body["amount"]
    if (
        set(body) != {"action", "token", "frame", "amount"}
        or fid not in plan
        or amount not in ("less", "half")
    ):
        raise ValueError("Choose a photo and a gentler brush.")
    item = plan[fid]
    table = changes.brush_options
    now = time.monotonic()
    for ticket, record in list(table.items()):
        if record["expires"] <= now or (
            record["sid"] == sid and record["frame"] == fid
        ):
            del table[ticket]
    raw, old, new, _, current, proof, digest = _render(changes, sid, item, amount)
    before, after = detail.oriented(current), detail.oriented(proof)
    if before.size != after.size:
        raise ValueError(STALE)
    frame = changes.e.get_frame(fid)
    plane = fill.coverage(frame, raw, old, before.size)
    bounds = plane.getbbox()
    if not bounds:
        raise ValueError("The brush is outside the current crop.")
    # Give the photographer context around the approved feathered footprint.
    x0, y0, x1, y1 = bounds
    edge = min(*plane.size, max(x1 - x0, y1 - y0) * 2)
    left = min(plane.width - edge, max(0, (x0 + x1 - edge) // 2))
    top = min(plane.height - edge, max(0, (y0 + y1 - edge) // 2))
    box = (
        left / plane.width,
        top / plane.height,
        (left + edge) / plane.width,
        (top + edge) / plane.height,
    )

    def crop(im):
        return detail.photo(
            im.crop(tuple(round(x * d) for x, d in zip(box, im.size * 2))), 432
        )

    result = {
        "frame": fid,
        "amount": amount,
        "old": old["ev"],
        "new": new["ev"],
        "current": detail.photo(before, 1100),
        "preview": detail.photo(after, 1100),
        "detail": crop(before),
        "afterDetail": crop(after),
        "mask": fill.mask_image(plane),
    }
    if digest[0] == digest[1] or result["detail"] == result["afterDetail"]:
        raise ValueError(
            "No visible change here. Keep this edit or try another strength."
        )
    if len(table) >= 240:
        del table[next(iter(table))]
    ticket = secrets.token_hex(20)
    table[ticket] = {
        "frame": fid,
        "sid": sid,
        "token": body["token"],
        "amount": amount,
        "digest": digest,
        "expires": time.monotonic() + 1200,
    }
    return {**result, "ticket": ticket}


def _apply(changes, sid, body, plan):
    choices = body["selected"]
    if (
        set(body) != {"action", "token", "selected", "confirm"}
        or body["confirm"] is not True
        or not isinstance(choices, list)
        or not 1 <= len(choices) <= len(plan)
    ):
        raise ValueError("Review each change before applying.")
    chosen = {}
    for choice in choices:
        if not isinstance(choice, dict) or set(choice) != {"frame", "ticket"}:
            raise ValueError(STALE)
        fid = choice["frame"]
        option = changes.brush_options.get(choice["ticket"])
        if (
            not option
            or fid not in plan
            or fid in chosen
            or option["frame"] != fid
            or option["sid"] != sid
            or option["token"] != body["token"]
            or option["expires"] <= time.monotonic()
        ):
            raise ValueError(STALE)
        chosen[fid] = option
    updates = []
    for fid, option in chosen.items():
        _, _, _, update, _, _, digest = _render(
            changes, sid, plan[fid], option["amount"]
        )
        if digest != option["digest"]:
            raise ValueError(STALE)
        updates.append(update)

    def verify(conn):
        db = _Reader(conn)
        if _latest(db, sid, body["token"]) != plan:
            raise ValueError(STALE)
        for fid in chosen:
            _check(changes, db, sid, plan[fid])

    token = secrets.token_hex(20)
    changes._write(sid, updates, token, False, False, verify=verify)
    return {
        "count": len(updates),
        "token": token,
        "frames": list(chosen),
        **(
            {"softened": True}
            if json.loads(updates[0]["new"])[fill.KEY]["ev"] < 0
            else {}
        ),
    }


def request(changes, sid, body):
    preview = body["action"] == "brushPreview"
    if not changes.e._preview_lock.acquire(timeout=4 if preview else 0):
        raise ValueError(proofs.BUSY)
    try:
        plan = _latest(changes.e.db, sid, body["token"])
        return (_preview if preview else _apply)(changes, sid, body, plan)
    finally:
        changes.e._preview_lock.release()
