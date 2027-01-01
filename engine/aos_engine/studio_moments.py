"""Search the current shoot by example. Read imported features only, never train."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import numpy as np

from .embeddings import DINO_DIM

WINDOW = 90
CHANGED = "The search changed. Check your examples and choose the photos again."
MISSING = "This photo needs a local preview and visual features from import."
MAX_RESULTS = 120


def _ids(values, maximum, minimum=0):
    if (
        not isinstance(values, list)
        or not minimum <= len(values) <= maximum
        or not all(isinstance(x, str) and x for x in values)
        or len(values) != len(set(values))
    ):
        raise ValueError("Choose distinct photos for this search.")
    return set(values)


def _vector(raw):
    try:
        data = json.loads(raw)
        if (
            not isinstance(data, dict)
            or data.get("dinov2_backend") != "onnx"
            or data.get("pixels_available") is not True
        ):
            return None
        a = np.asarray(data["dinov2"], dtype=np.float32)
        if a.shape != (DINO_DIM,) or not np.isfinite(a).all():
            return None
        norm = np.linalg.norm(a)
        if not np.isfinite(norm) or norm < 1e-6:
            return None
        return a / norm
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _seconds(a, b):
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()
    except (ValueError, TypeError, OverflowError):
        return None


def _camera(a, b):
    # Different models are evidence of different bodies. Matching model names
    # alone never establish that a photo came from a particular camera body.
    if a["body_key"] and b["body_key"]:
        return a["body_key"] != b["body_key"]
    x, y = [str(r["camera"] or "").strip().casefold() for r in (a, b)]
    if x and y and x != y and not {x, y} & {"unknown", "unknown camera"}:
        return True
    return None


def _snapshot(root, row):
    path = Path(row["preview_path"] or "")
    try:
        info = path.stat()
        if (
            not path.is_file()
            or not path.resolve().is_relative_to(root)
            or not info.st_size
        ):
            return None
        return (info.st_size, info.st_mtime_ns)
    except (OSError, RuntimeError):
        return None


def search(
    e, sid, *, frame, scope, mode, like=None, avoid=None, group=None, other=False
):
    if (
        scope not in ("shoot", "shortlist", "stars", "edited", "group")
        or mode not in ("moment", "similar")
        or type(other) is not bool
        or not isinstance(frame, str)
        or not frame
    ):
        raise ValueError("Choose a photo, a collection and a search mode.")
    pool = _ids(group, 1000, 1) if scope == "group" else None
    if group is not None and pool is None:
        raise ValueError("Choose a single collection.")
    positive = _ids([] if like is None else like, 3)
    negative = _ids([] if avoid is None else avoid, 3)
    if frame in positive | negative or positive & negative:
        raise ValueError("Choose different examples.")
    # Explicit handle pools cannot expand to a shoot. Fetch only those
    # imported descriptors, including the reference when it is outside scope.
    source = """SELECT f.id,f.camera,f.body_key,f.captured_at,f.pick,f.rating,f.misfire,
        f.preview_path,f.file_hash,f.embedding_json,p.prediction_id,p.sliders_json,p.local_json,
        p.crop_json,p.frame_id AS edited,f.inbound_json IS NOT NULL AND f.inbound_json<>'' AS protected
        FROM frames f LEFT JOIN predictions p ON p.frame_id=f.id AND p.shoot_id=f.shoot_id
        WHERE f.shoot_id=?"""
    if pool is None:
        clause = {
            "shoot": "1",
            "shortlist": "f.pick=1",
            "stars": "f.rating=5",
            "edited": "p.frame_id IS NOT NULL",
        }[scope]
        rows = e.db.query(source + f" AND (f.id=? OR {clause})", (sid, frame))
    else:
        ids = sorted(pool | {frame})
        rows = []
        for pos in range(0, len(ids), 450):
            chunk = ids[pos : pos + 450]
            rows.extend(
                e.db.query(
                    source + " AND f.id IN (" + ",".join("?" for _ in chunk) + ")",
                    (sid, *chunk),
                )
            )
        if len(rows) != len(ids):
            raise ValueError(CHANGED)
    base = next((r for r in rows if r["id"] == frame), None)
    if not base or base["pick"] == -1 or base["misfire"]:
        raise ValueError("Attach a photo you’re keeping from this shoot.")
    root = e.root.resolve()
    anchor = _vector(base["embedding_json"])
    snap = _snapshot(root, base)
    if anchor is None or snap is None:
        raise ValueError(MISSING)
    if mode == "moment" and _seconds(base["captured_at"], base["captured_at"]) is None:
        raise ValueError(
            "The reference has no usable capture time. Choose Similar photos instead."
        )
    evidence = hashlib.sha256()

    def add(row, snapshot):
        evidence.update(json.dumps([row, snapshot], sort_keys=True).encode())

    add(base, snap)
    add([sid, mode, scope, frame, other, sorted(positive), sorted(negative)], None)
    counts = {
        "excluded": 0,
        "unavailable": 0,
        "untimed": 0,
        "outside": 0,
        "cameraFiltered": 0,
    }
    vectors = {}
    meta = {}
    for row in sorted(rows, key=lambda r: r["id"]):
        fid = row["id"]
        if fid == frame:
            continue
        if row["pick"] == -1 or row["misfire"]:
            counts["excluded"] += 1
            continue
        cross = _camera(base, row)
        if other and cross is not True:
            counts["cameraFiltered"] += 1
            continue
        diff = _seconds(base["captured_at"], row["captured_at"])
        if mode == "moment" and (diff is None or abs(diff) > WINDOW):
            counts["untimed" if diff is None else "outside"] += 1
            continue
        v = _vector(row["embedding_json"])
        snapshot = _snapshot(root, row) if v is not None else None
        if snapshot is None:
            counts["unavailable"] += 1
            continue
        add(row, snapshot)
        vectors[fid] = v
        meta[fid] = {
            "id": fid,
            "seconds": round(diff, 2) if diff is not None else None,
            "otherCamera": cross is True,
            "edited": bool(row["edited"]),
            "protected": bool(row["protected"]),
        }
    if not (positive | negative) <= vectors.keys():
        raise ValueError(CHANGED)
    result = []
    if vectors:
        ids = list(vectors)
        matrix = np.stack(list(vectors.values()))
        direct = matrix @ anchor

        # Use examples only in this search. The original reference stays
        # dominant. A negative example must be closer than the positive
        # evidence to suppress an otherwise strong match.
        def best(keys):
            return np.max(
                matrix @ np.stack([vectors[k] for k in sorted(keys)]).T, axis=1
            )

        extra = best(positive) if positive else direct
        against = best(negative) if negative else None
        for i, fid in enumerate(ids):
            if fid in negative:
                continue
            similar = float(direct[i])
            positive_match = max(similar, float(extra[i]))
            seconds = meta[fid]["seconds"]
            distance = abs(seconds) if seconds is not None else None
            moment = mode == "moment"
            floor = 0.41 if moment else 0.59
            if fid not in positive and (
                similar < floor or (moment and distance > 30 and positive_match < 0.54)
            ):
                continue
            score = 0.68 * similar + 0.32 * float(extra[i])
            if against is not None and fid not in positive:
                margin = float(against[i]) - positive_match
                if margin > 0.035:
                    continue
                score -= max(0, 0.12 + margin) * 0.85
            if moment:
                score += 0.23 * (1 - distance / WINDOW) ** 2
            if fid in positive:
                score += 1
            result.append(
                (
                    round(score, 6),
                    distance if distance is not None else float("inf"),
                    fid,
                )
            )
    result.sort(key=lambda r: (-r[0], r[1], r[2]))
    return {
        "frame": frame,
        "mode": mode,
        "scope": scope,
        "edited": bool(base["edited"]),
        "total": len(rows) - 1,
        "compared": len(vectors),
        "matches": len(result),
        "items": [meta[k] for _, _, k in result[:MAX_RESULTS]],
        "revision": evidence.hexdigest(),
        **counts,
    }


def request(e, sid, body):
    if not isinstance(body, dict) or set(body) - {
        "action",
        "scope",
        "mode",
        "frame",
        "group",
        "like",
        "avoid",
        "other",
        "selected",
        "revision",
        "instruction",
    }:
        raise ValueError("Choose a search using this shoot.")
    action = body["action"]
    if action not in ("search", "check"):
        raise ValueError("Choose a search or check the selected photos.")
    report = search(
        e,
        sid,
        **{
            k: v
            for k, v in body.items()
            if k not in ("action", "revision", "selected", "instruction")
        },
    )
    if action == "search":
        if any(key in body for key in ("revision", "selected", "instruction")):
            raise ValueError("Check your selection before adjusting photos.")
        return report
    adjustment = {}
    if "instruction" in body:
        from .studio_language import selection_changes

        adjustment["changes"] = selection_changes(body["instruction"])
    selected = _ids(body.get("selected"), 60, 1)
    rows = [x for x in report["items"] if x["id"] in selected]
    if (
        body.get("revision") != report["revision"]
        or len(rows) != len(selected)
        or any(x["protected"] for x in rows)
        or (not adjustment and not report["edited"])
    ):
        raise ValueError(CHANGED)
    return {
        "group": [x["id"] for x in rows],
        "first": sum(not x["edited"] for x in rows),
        **adjustment,
    }
