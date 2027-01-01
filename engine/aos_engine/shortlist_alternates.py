"""Compare whole captures inside a burst. Swaps preserve size, extras require a new total."""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from collections import defaultdict
from pathlib import Path

from .faces import eye_warning
from .shortlist import STALE


def _stamp(path):
    if not path:
        return None
    try:
        file = Path(path)
        st = file.stat()
        if file.is_file() and st.st_size:
            return [st.st_ino, st.st_size, st.st_mtime_ns]
    except (ValueError, OSError):
        pass
    return None


def _box(face):
    try:
        box = json.loads(face["bbox_json"])
        if (
            not isinstance(box, list)
            or len(box) != 4
            or not all(type(v) in (int, float) and math.isfinite(v) for v in box)
        ):
            return None
        x, y, w, h = box
        # Normalized preview coordinates. Allow only floating point roundoff at edges.
        if min(x, y) >= 0 and min(w, h) > 0 and max(x + w, y + h) <= 1.000001:
            return box
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def _eyes(frame, faces):
    values = {eye_warning(face["eye_open"]) for face in faces}
    if frame["eyes"] in ("closed", "partial") or values & {"closed", "partial"}:
        return "warning"
    if frame["eyes"] == "open" and values == {"open"}:
        return "open"
    return "none" if not faces and frame["eyes"] == "no_faces" else "unknown"


def _cue(f, g):
    source, destination = eye_warning(f["eye_open"]), eye_warning(g["eye_open"])
    if destination == "open" and source in ("partial", "closed"):
        return 0
    if destination == "open" and source == "unknown":
        return 1
    if (
        destination == source == "open"
        and (f["eye_sharp"] or 0) > 0
        and (g["eye_sharp"] or 0) > f["eye_sharp"] * 1.5
    ):
        return 2
    return 3


def _pair(left, right, faces, photos):
    # A track is a burst-local hint. Never infer identity from face order.
    a, b = left["id"], right["id"]
    sides = (faces[a], faces[b])
    counts = [sum(bool(f["main"]) for f in side) for side in sides]
    indexes = []
    for side in sides:
        keys = defaultdict(list)
        for i, f in enumerate(side):
            if f["person_key"]:
                keys[f["person_key"]].append(i)
        indexes.append({k: v[0] for k, v in keys.items() if len(v) == 1})

    tracks = []
    paired = [set(), set()]
    matches = []
    for key in indexes[0].keys() & indexes[1].keys():
        i, j = indexes[0][key], indexes[1][key]
        f, g = sides[0][i], sides[1][j]
        if not (f["box"] and g["box"]):
            continue
        rank = _cue(f, g) if f["main"] and g["main"] else 5
        matches.append((rank, key, i, j))

    def track(f, g):
        return {
            "boxes": [s["box"] if s else None for s in (f, g)],
            "eyes": [eye_warning(s["eye_open"]) if s else None for s in (f, g)],
        }

    matches.sort()
    for _, _, i, j in matches:
        paired[0].add(i)
        paired[1].add(j)
        tracks.append(track(sides[0][i], sides[1][j]))
    # Keep unmatched detections reachable, with the *other* capture at fit.
    for n, side in enumerate(sides):
        for i, f in enumerate(side):
            if f["box"] and i not in paired[n]:
                tracks.append(track(None, f) if n else track(f, None))

    matched = sum(rank < 5 for rank, *_ in matches)
    # Keep navigation stable. Gate the claim separately from the order of review.
    risk = matches[0][0] if matched else 3
    if photos[b]["eyes"] == "warning" or right["blur"]:
        risk = 4
    if not max(counts):
        status = "none"
    elif matched != max(counts):
        status = "unmatched"
    elif risk == 4:
        status = "warning"
    elif right["eyes"] == "cant_tell" or any(
        t["eyes"][1] != "open" for t in tracks[:matched]
    ):
        status = "uncertain"
    else:
        status = "complete"
    reason = ("eyes", "uncertain", "detail", "burst", "check")[risk]
    if status in ("unmatched", "uncertain"):
        reason = "check"
    return {
        "id": b,
        "reason": reason,
        "match": tracks[0]["boxes"] if matched else [],
        "tracks": tracks,
        "comparison": {
            "current": counts[0],
            "alternative": counts[1],
            "matched": matched,
            "status": status,
        },
    }, (risk, bool(right["duplicate_of"]), -right["cull_score"], b)


def _plan(conn, sid, target):
    if conn.execute(
        "SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('running','queued')", (sid,)
    ).fetchone():
        raise RuntimeError(
            "Wait for the current shoot task to finish before comparing alternatives."
        )
    rows = list(
        conn.execute(
            """SELECT id,filename,group_id,captured_at,pick,rating,user_pick,user_rating,locked_manual,
            cull_score,blur,eyes,misfire,duplicate_of,file_hash,preview_path,is_retouched_copy
            FROM frames WHERE shoot_id=? ORDER BY captured_at,filename,id""",
            (sid,),
        )
    )
    selected = {f["id"] for f in rows if f["pick"] == 1}
    if target is not None and target not in selected:
        raise RuntimeError(
            "Choose a flagged photo in this shoot to compare its alternatives."
        )
    faces = defaultdict(list)
    for face in conn.execute(
        """SELECT frame_id,person_key,main,bbox_json,eye_open,eye_sharp FROM faces
           WHERE shoot_id=? ORDER BY frame_id,main DESC,id""",
        (sid,),
    ):
        faces[face["frame_id"]].append(dict(face, box=_box(face)))
    groups = defaultdict(list)
    photos = {}
    stamps = {}
    for f in rows:
        fid = f["id"]
        if (
            not f["group_id"]
            or f["locked_manual"]
            or f["user_pick"] is not None
            or f["cull_score"] is None
            or f["misfire"]
            or f["is_retouched_copy"]
            or f["pick"] not in (-1, 1)
        ):
            continue
        stamp = _stamp(f["preview_path"])
        if not stamp:
            continue
        stamps[fid] = stamp
        photos[fid] = {
            "id": fid,
            "filename": f["filename"],
            "eyes": _eyes(f, faces[fid]),
            "faces": [f["box"] for f in faces[fid] if f["box"]],
            "soft": bool(f["blur"]),
            "similar": bool(f["duplicate_of"]),
            "time": f["captured_at"],
        }
        groups[f["group_id"]].append(f)
    proposals = []
    for members in groups.values():
        # Assign each alternate to the closest eligible flag in capture order.
        # Never propose the same substitute for several independent replacements.
        anchors = [i for i, f in enumerate(members) if f["pick"] == 1]
        if not anchors:
            continue
        candidates = defaultdict(list)
        cursor = 0
        for i, f in enumerate(members):
            if f["pick"] == 1:
                continue
            while cursor + 1 < len(anchors) and abs(anchors[cursor + 1] - i) < abs(
                anchors[cursor] - i
            ):
                cursor += 1
            anchor = members[anchors[cursor]]
            if target and anchor["id"] != target:
                continue
            candidates[anchor["id"]].append(_pair(anchor, f, faces, photos))
        for fid, pairs in candidates.items():
            pairs.sort(key=lambda p: p[1])
            proposals.append(
                (pairs[0][1][0], {"id": fid, "options": [p[0] for p in pairs]})
            )
    proposals.sort(key=lambda p: p[0])
    items = [item for _, item in proposals]
    used = {p["id"] for p in items} | {o["id"] for p in items for o in p["options"]}
    snapshot = [
        sid,
        target,
        [tuple(f) for f in rows],
        [face for group in faces.values() for face in group],
        stamps,
        items,
    ]
    revision = hashlib.sha256(
        json.dumps(snapshot, separators=(",", ":")).encode()
    ).hexdigest()
    return {
        "revision": revision,
        "flagged": len(selected),
        "pairs": items,
        "photos": {fid: photos[fid] for fid in used},
    }


def _named_plan(conn, sid, named, pinned):
    """Resolve within the entire shoot, including files hidden by filters or locks."""
    if (
        not isinstance(named, dict)
        or named.keys() != {"intent", "names"}
        or named["intent"] not in ("both", "replace")
        or not isinstance(named["names"], list)
        or len(named["names"]) != 2
        or any(
            not isinstance(name, str)
            or not 1 <= len(name) <= 255
            or name.strip() != name
            or name in (".", "..")
            or any(ch in name for ch in "/\\\x00")
            for name in named["names"]
        )
    ):
        raise ValueError("Name two photos from the same burst.")
    # Resolve stems only when the extension is omitted. Never prefer an
    # eligible row over a duplicate name, even on a different card.
    by_name = defaultdict(list)
    for row in conn.execute(
        "SELECT id,filename,pick FROM frames WHERE shoot_id=?", (sid,)
    ):
        filename = row["filename"] or ""
        for alias in {filename.casefold(), Path(filename).stem.casefold()}:
            by_name[alias].append(row)
    exact = []
    for name in named["names"]:
        matches = by_name.get(name.casefold(), [])
        if not matches:
            raise ValueError(
                "I couldn't find both filenames in this shoot. Check the names in Choose."
            )
        if len(matches) != 1:
            raise ValueError(
                "That name matches multiple photos. Use the full filename or compare in Choose."
            )
        exact.append(matches[0])
    a, b = exact
    if a["id"] == b["id"]:
        raise ValueError("Name two different photos.")
    if named["intent"] == "both":
        if a["pick"] == b["pick"] == 1:
            raise ValueError("Both photos are already flagged.")
        if b["pick"] == 1:
            a, b = b, a
    if a["pick"] != 1 or b["pick"] != -1:
        raise ValueError("Start with a flagged photo and a rejected alternative.")
    if pinned is not None and pinned != a["id"]:
        raise ValueError(
            "The attached photo and the named flag differ. Check the attachment."
        )
    return _single_plan(conn, sid, a["id"], b["id"], named["intent"])


def _single_plan(conn, sid, anchor, alternate, intent):
    plan = _plan(conn, sid, anchor)
    candidates = [
        o for p in plan["pairs"] for o in p["options"] if o["id"] == alternate
    ]
    if not candidates:
        raise ValueError(
            "These photos aren't an eligible pair. Check the burst and manual flags in Choose."
        )
    plan["pairs"] = [{"id": anchor, "options": candidates}]
    plan["photos"] = {fid: plan["photos"][fid] for fid in (anchor, alternate)}
    plan["revision"] = hashlib.sha256(
        json.dumps([plan["revision"], alternate, intent]).encode()
    ).hexdigest()
    return plan


def review(db, sid, body):
    target = body.get("frame")
    if target is not None and (not isinstance(target, str) or not target.strip()):
        raise ValueError("Choose one flagged photo.")
    action = body.get("action")

    def preview(conn):
        if "partner" in body:
            partner = body["partner"]
            if (
                not target
                or "named" in body
                or not isinstance(partner, dict)
                or partner.keys() != {"intent", "id"}
                or partner["intent"] not in ("both", "replace")
                or not isinstance(partner["id"], str)
            ):
                raise ValueError("Check the requested flag and alternative.")
            return _single_plan(conn, sid, target, partner["id"], partner["intent"])
        if "named" in body:
            return _named_plan(conn, sid, body["named"], target)
        return _plan(conn, sid, target)

    if action == "preview" and not body.keys() - {
        "action",
        "frame",
        "named",
        "partner",
    }:
        with db.transaction() as conn:
            return preview(conn)
    if (
        action != "apply"
        or body.keys()
        - {
            "action",
            "frame",
            "revision",
            "swaps",
            "additions",
            "flagged_after",
            "named",
            "partner",
        }
        or not body.get("revision")
    ):
        raise ValueError("Preview the alternatives before choosing photos.")
    swaps = body.get("swaps")
    additions = body.get("additions", [])
    if (
        not isinstance(swaps, list)
        or not isinstance(additions, list)
        or not (swaps or additions)
        or any(
            not isinstance(pair, list)
            or len(pair) != 2
            or not all(isinstance(i, str) and i for i in pair)
            for pair in swaps + additions
        )
    ):
        raise ValueError("Choose an original and an alternative for each change.")
    # Several additional expressions can be kept per flag, but that flag
    # can only be replaced once and each alternate can only be used once.
    changes = swaps + additions
    targets = {b for _, b in changes}
    if (
        len({a for a, _ in swaps}) != len(swaps)
        or len(targets) != len(changes)
        or any(a in targets for a, _ in changes)
    ):
        raise ValueError(
            "Use each alternative once and replace each flag at most once."
        )
    if (additions or "flagged_after" in body) and type(
        body.get("flagged_after")
    ) is not int:
        raise ValueError("Confirm the new total before adding photos.")
    with db.transaction() as conn:
        plan = preview(conn)
        choice = body.get("named") or body.get("partner")
        if choice and bool(additions) != (choice["intent"] == "both"):
            raise ValueError("Review the named change again before changing its type.")
        allowed = {
            (p["id"], other["id"]) for p in plan["pairs"] for other in p["options"]
        }
        after = plan["flagged"] + len(additions)
        if (
            body["revision"] != plan["revision"]
            or body.get("flagged_after", after) != after
            or any(tuple(pair) not in allowed for pair in changes)
        ):
            raise RuntimeError(STALE)
        token = uuid.uuid4().hex
        previous = conn.execute(
            "SELECT token,snapshot FROM shortlist_history WHERE shoot_id=?", (sid,)
        ).fetchone()
        snapshot = {"pairs": swaps}
        if additions:
            snapshot["additions"] = additions
        # Retain one preceding recorded shortlist. Never grow nested history.
        if previous and isinstance(json.loads(previous["snapshot"]), list):
            snapshot["previous"] = list(previous)
        conn.executemany(
            "UPDATE frames SET pick=? WHERE id=? AND shoot_id=?",
            [(-1, a, sid) for a, _ in swaps] + [(1, b, sid) for _, b in changes],
        )
        conn.execute(
            "INSERT OR REPLACE INTO shortlist_history VALUES (?,?,?)",
            (sid, token, json.dumps(snapshot)),
        )
        return {
            "undo": token,
            "swapped": len(swaps),
            "added": len(additions),
            "flagged": after,
        }


def undo_pairs(conn, sid, changes):
    if conn.execute(
        "SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('running','queued')", (sid,)
    ).fetchone():
        raise RuntimeError(
            "Wait for processing to finish before undoing the burst review."
        )
    # Keep the whole decision together, including the unchanged anchor of
    # a keep-both choice. A later manual decision protects its related flags.
    # Old pair-only receipts have no additions.
    replacements = dict(changes["pairs"])
    by_anchor = defaultdict(list)
    for a, b in changes["pairs"] + changes.get("additions", []):
        by_anchor[a].append(b)
    expected = {a: -1 if a in replacements else 1 for a in by_anchor}
    expected.update((b, 1) for group in by_anchor.values() for b in group)
    current = {}
    ids = list(expected)
    for start in range(0, len(ids), 350):
        page = ids[start : start + 350]
        params = ",".join("?" for _ in page)
        current.update(
            conn.execute(
                f"""SELECT id,pick FROM frames WHERE shoot_id=? AND id IN ({params})
                 AND COALESCE(locked_manual,0)=0 AND user_pick IS NULL""",
                (sid, *page),
            )
        )
    restored = 0
    for a, group in by_anchor.items():
        if any(current.get(fid) != expected[fid] for fid in [a, *group]):
            continue
        rollback = [(-1, b, sid) for b in group]
        if a in replacements:
            rollback.append((1, a, sid))
        conn.executemany("UPDATE frames SET pick=? WHERE id=? AND shoot_id=?", rollback)
        restored += len(rollback)
    skipped = 2 * len(replacements) + len(changes.get("additions", [])) - restored
    if not skipped and changes.get("previous"):
        conn.execute(
            "UPDATE shortlist_history SET token=?,snapshot=? WHERE shoot_id=?",
            (*changes["previous"], sid),
        )
    else:
        conn.execute("DELETE FROM shortlist_history WHERE shoot_id=?", (sid,))
    return {"restored": restored, "skipped": skipped}
