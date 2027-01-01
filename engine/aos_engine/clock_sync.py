"""Read-only camera clock proposals for explicitly separated camera bodies.

The caller supplies disjoint groups from a single shoot. Camera model names
alone cannot distinguish two identical bodies. All offsets are in seconds.
"""

from datetime import datetime, timezone
import json
from statistics import median

import numpy as np

from .embeddings import DINO_DIM


def _observations(frames):
    rows = []
    for frame in frames:
        try:
            data = frame.get("embedding_json")
            if isinstance(data, str):
                data = json.loads(data)
            if not isinstance(data, dict) or data.get("dinov2_backend") != "onnx":
                continue
            if not data.get("pixels_available") or not frame.get("id"):
                continue
            vector = np.asarray(data["dinov2"], dtype=np.float32)
            if vector.shape != (DINO_DIM,) or not np.isfinite(vector).all():
                continue
            norm = np.linalg.norm(vector)
            if not np.isfinite(norm) or norm < 1e-6:
                continue
            stamp = datetime.fromisoformat(frame["captured_at"])
            if stamp.tzinfo is not None:
                stamp = stamp.astimezone(timezone.utc)
            rows.append((frame["id"], stamp, vector / norm))
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
    return rows


def _matches(left, right):
    # Only materialize a block of similarities, even for all-day weddings.
    target = np.stack([row[2] for row in right]).T
    best = {}
    for start in range(0, len(left), 64):
        scores = np.stack([row[2] for row in left[start:start + 64]]) @ target
        for i, row in enumerate(scores, start):
            winner = int(row.argmax())
            score = float(row[winner])
            row[winner] = -np.inf
            if score >= 0.85 and score - row.max() >= 0.05:
                best[i] = winner
    return best


def suggest_offset(reference, other):
    """Return an offset to ADD to other and review pairs, or abstain."""
    a, b = _observations(reference), _observations(other)
    if min(len(a), len(b)) < 3:
        return None
    ids = {row[0] for row in a + b}
    if len(ids) != len(a) + len(b) or len({row[1].tzinfo for row in a + b}) != 1:
        return None
    reverse = _matches(b, a)
    pairs = []
    for i, j in _matches(a, b).items():
        if reverse.get(j) == i:
            delta = (a[i][1] - b[j][1]).total_seconds()
            pairs.append((delta, i, j))
    if len(pairs) < 3:
        return None
    # A long event can accumulate seconds of clock error. Fit a line only
    # with evidence throughout the camera's timeline, never from one burst.
    first, last = min(row[1] for row in b), max(row[1] for row in b)
    span = (last-first).total_seconds()
    if span >= 7200 and len(pairs) >= 12:
        bins = [[] for _ in range(6)]
        for d, i, j in pairs:
            t = (b[j][1]-first).total_seconds()/span
            bins[min(5,int(t*6))].append((t,d))
        bins = [part for part in bins if len(part)>=2]
        if len(bins)>=5:
            points = [np.median(part,axis=0) for part in bins]
            xs, ys = np.array(points).T
            slope, intercept = np.polyfit(xs,ys,1)
            start, end = round(float(intercept)), round(float(intercept+slope))
            if xs[0]<.18 and xs[-1]>.82 and abs(end-start)>=3:
                residual = np.abs(ys - (intercept + slope*xs))
                if (max(abs(start),abs(end))>86400 or abs(slope)/span>.0005 or
                        residual.max()>.8):
                    return None
                good = sorted([(d,i,j) for d,i,j in pairs
                               if abs(d-intercept-slope*(b[j][1]-first).total_seconds()/span)<=1.5],
                              key=lambda row: b[row[2]][1])
                if len(good)<.9*len(pairs):
                    return None
                return {"offset_seconds":start,"end_seconds":end,
                        "pairs":[{"reference":a[i][0],"other":b[j][0],"seconds":d} for d,i,j in good]}
    center = median(pair[0] for pair in pairs)
    aligned = [pair for pair in pairs if abs(pair[0] - center) <= 2]
    if len(aligned) < 0.75 * len(pairs) or abs(center) > 86400:
        return None
    # Several consecutive exposures of one moment count as one anchor.
    anchors = []
    for pair in sorted(aligned, key=lambda p: a[p[1]][1]):
        if not anchors or (a[pair[1]][1] - a[anchors[-1][1]][1]).total_seconds() >= 30:
            anchors.append(pair)
    if len(anchors) < 3:
        return None
    return {
        "offset_seconds": round(median(pair[0] for pair in anchors)),
        "pairs": [{"reference": a[i][0], "other": b[j][0], "seconds": d}
                  for d, i, j in anchors],
    }


def _key(row):
    return (row["camera"] or "Unknown") + "/" + (row["body_key"] or "")


def _revision(rows):
    import hashlib
    return hashlib.sha256(json.dumps([list(row) for row in rows]).encode()).hexdigest()


def _timeline(conn, sid):
    return conn.execute("SELECT id,camera,body_key,captured_at,sort_index FROM frames "
                        "WHERE shoot_id=? ORDER BY id", (sid,)).fetchall()


def _stamp(text):
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValueError("Missing or invalid capture time. Check the camera metadata.") from None


def inspect_clocks(db, sid, reference=None, other=None):
    from .clock_gaps import inspect_series
    with db.transaction() as conn:
        rows = _timeline(conn, sid)
        history = conn.execute("SELECT 1 FROM clock_edits WHERE shoot_id=?", (sid,)).fetchone()
        groups = {}
        for row in rows:
            if row["camera"]:
                groups.setdefault(_key(row), []).append(row)
        cameras = [{"id": key, "model": group[0]["camera"], "identified": bool(group[0]["body_key"]),
                    "count": len(group), "ids": [r["id"] for r in sorted(group, key=lambda r: r["captured_at"] or "")]}
                   for key, group in sorted(groups.items())]
        result = dict(cameras=cameras, revision=_revision(rows), undo=bool(history), proposal=None, pairs=[])
        if len(cameras) < 2:
            result["warnings"] = inspect_series(conn, sid)
            return result
        reference = reference or cameras[0]["id"]
        other = other or next(c["id"] for c in cameras if c["id"] != reference)
        if reference not in groups or other not in groups or reference == other:
            raise ValueError("Choose two different camera bodies.")
        result["warnings"] = inspect_series(conn, sid, {reference, other})
        # Sample before loading embedding JSON. Keep the full timeline for manual pairing.
        def sample(key):
            ids = next(cam["ids"] for cam in cameras if cam["id"] == key)
            if len(ids) > 1500:
                ids = [ids[i] for i in np.linspace(0, len(ids) - 1, 1500, dtype=int)]
            observations = []
            for offset in range(0, len(ids), 400):
                batch = ids[offset:offset+400]
                marks = ",".join("?" for _ in batch)
                observations.extend(dict(r) for r in conn.execute(
                    f"SELECT id,captured_at,embedding_json FROM frames WHERE shoot_id=? AND id IN ({marks})",
                    (sid, *batch)))
            return observations
        a, b = sample(reference), sample(other)
    result.update(reference=reference, other=other)
    # One global shift cannot reconcile two time bases in the same file series.
    # Keep manual pairing and undo available, with no prefilled correction.
    proposal = None if result["warnings"] else suggest_offset(a, b)
    if proposal:
        pairs = proposal["pairs"]
        indices = np.linspace(0, len(pairs)-1, min(len(pairs),8), dtype=int)
        result.update(proposal=proposal["offset_seconds"], pairs=[pairs[i] for i in indices],
                      matches=len(pairs), end=proposal.get("end_seconds"))
    else:
        left, right = _observations(a), _observations(b)
        if left and right:
            matrix = np.stack([x[2] for x in left]) @ np.stack([x[2] for x in right]).T
            reverse = matrix.argmax(axis=0)
            for i, j in enumerate(matrix.argmax(axis=1)):
                if reverse[j] == i and matrix[i, j] >= .65:
                    result["pairs"].append(dict(reference=left[i][0], other=right[j][0],
                                                similarity=round(float(matrix[i, j]), 3)))
            result["pairs"] = sorted(result["pairs"], key=lambda p: -p["similarity"])[:8]
    return result


def change_clock(db, sid, body):
    from datetime import timedelta
    with db.transaction() as conn:
        rows = _timeline(conn, sid)
        if not rows or body.get("revision") != _revision(rows):
            raise ValueError("The timeline changed. Reopen camera sync.")
        if conn.execute("SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('queued','running')", (sid,)).fetchone():
            raise ValueError("Wait for processing to finish.")
        if body.get("undo") is True:
            saved = conn.execute("SELECT * FROM clock_edits WHERE shoot_id=? ORDER BY id DESC LIMIT 1", (sid,)).fetchone()
            if not saved or saved["revision"] != _revision(rows):
                raise ValueError("The timeline has changed since this sync.")
            changes = json.loads(saved["prior"])
            conn.execute("DELETE FROM clock_edits WHERE id=?", (saved["id"],))
        else:
            target, reference, seconds = body.get("other"), body.get("reference"), body.get("seconds")
            groups = {_key(r) for r in rows if r["camera"]}
            if target not in groups or reference not in groups or target == reference:
                raise ValueError("Select two different cameras.")
            if type(seconds) is not int or abs(seconds) > 86400:
                raise ValueError("Enter whole seconds within one day.")
            prior = [[r["captured_at"], r["sort_index"], r["id"]] for r in rows]
            end = body.get("end")
            if end is not None:
                clocks = [_stamp(r["captured_at"]) for r in rows if _key(r)==target]
                first = min(clocks)
                span = (max(clocks)-first).total_seconds()
                if (type(end) is not int or abs(end)>86400 or span<7200 or
                        abs(end-seconds)>span*.0005+1):
                    raise ValueError("Check the start and end clock corrections.")
            times = []
            for r in rows:
                stamp = _stamp(r["captured_at"])
                if _key(r) == target:
                    correction = seconds
                    if end is not None:
                        correction += (end-seconds)*(stamp-first).total_seconds()/span
                    stamp += timedelta(seconds=correction)
                times.append((stamp, r["sort_index"] or 0, r["id"],
                              stamp.isoformat() if _key(r) == target else r["captured_at"]))
            if len({stamp.tzinfo is None for stamp, *_ in times}) > 1:
                raise ValueError("Check inconsistent time zones before syncing.")
            changes = [(text, i, fid) for i, (_, _, fid, text) in enumerate(sorted(times))]
        conn.executemany("UPDATE frames SET captured_at=?, sort_index=? WHERE id=?", changes)
        if body.get("undo") is not True:
            conn.execute("INSERT INTO clock_edits(shoot_id,revision,prior) VALUES(?,?,?)",
                         (sid, _revision(_timeline(conn, sid)), json.dumps(prior)))
    return {"updated": len(changes)}
