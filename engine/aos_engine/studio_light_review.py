"""Remember exact face-lighting decisions locally, without inferring preferences."""

from __future__ import annotations

import hashlib
import json
import secrets
from collections import deque
from contextlib import nullcontext
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image

from . import studio_detail, studio_sequence, studio_story

CONFLICT = "These lighting decisions changed. Check the lighting again."
MAX_GROUP = 6


def stamp(raw, recipe, item, area):
    # Deliberately exclude the path, sort order, stars and shortlist. Those still
    # invalidate a live job, but moving an unchanged edit between lists is safe.
    identity = [
        1,
        item["source"],
        recipe,
        item["reason"],
        item["position"],
        item["faces"],
        area,
        item["reading"],
        item["surround"],
    ]
    return hashlib.sha256(
        json.dumps(identity, sort_keys=True).encode() + raw
    ).hexdigest()


def decisions(e, sid):
    return {
        (r["frame_id"], r["stamp"]): r["receipt"]
        for r in e.db.query(
            "SELECT frame_id,stamp,receipt FROM studio_light_kept WHERE shoot_id=?",
            (sid,),
        )
    }


def receipt(e, sid, item):
    row = e.db.query_one(
        "SELECT receipt FROM studio_light_kept WHERE shoot_id=? AND frame_id=? AND stamp=?",
        (sid, item["id"], item["stamp"]),
    )
    return row["receipt"] if row else None


def context(image, boxes):
    # Measure the distribution of light around the people. Never match a face
    # or compare skin brightness. Expand boxes to avoid mixed boundary pixels.
    rgb = np.asarray(image.convert("RGB").resize((64, 64), Image.Resampling.BOX))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    use = np.ones_like(gray, bool)
    for b in boxes:
        use[
            max(0, int(b["top"] * 64) - 2) : int(b["bottom"] * 64) + 3,
            max(0, int(b["left"] * 64) - 2) : int(b["right"] * 64) + 3,
        ] = False
    # Watch the spread as well as the median. Warm ambient light and cooler
    # fill can have the same luma, and a white sky can dominate the crop.
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2Lab)
    middle = use & (lab[:, :, 0] >= 32) & (lab[:, :, 0] <= 240)
    if use.mean() < 0.3 or middle.mean() < 0.15:
        return None
    levels = np.percentile(gray[use], [10, 30, 50, 70, 90])
    color = np.percentile(lab[middle][:, 1:], [20, 50, 80], axis=0)
    return np.concatenate((levels, color.ravel()))


def relate(checks, scenes):
    """Link directly similar cues only. No chaining across a shoot or a camera switch."""
    recent = deque(maxlen=64)
    scores = [[] for _ in checks]
    for i in sorted(
        range(len(checks)), key=lambda j: scenes[checks[j]["id"]][0]["time"] or 0
    ):
        item = checks[i]
        row, levels = scenes[item["id"]]
        if levels is None or not row["camera"] or row["time"] is None:
            continue
        for j in reversed(recent):
            other, ref = scenes[checks[j]["id"]]
            gap = row["time"] - other["time"]
            if gap > 120:
                break
            if item["reason"] != checks[j]["reason"] or any(
                row[k] != other[k] for k in ("source", "camera", "lens")
            ):
                continue
            delta = np.abs(levels[:5] - ref[:5])
            color = np.linalg.norm((levels[5:] - ref[5:]).reshape(3, 2), axis=1)
            if (
                delta.mean() > 20
                or delta.max() > 45
                or color[1] > 11
                or color.max() > 22
            ):
                continue
            score = float(delta.mean() + color.mean()) + gap / 6
            scores[i].append((score, j))
            scores[j].append((score, i))
        recent.append(i)
    for item, options in zip(checks, scores):
        item["similar"] = [j for _, j in sorted(options)[: MAX_GROUP - 1]]


class _Reader:
    """Use the same SQLite snapshot for membership, recipes and the review write."""

    def __init__(self, conn):
        self.conn = conn

    def query(self, sql, args):
        return [dict(row) for row in self.conn.execute(sql, args)]

    def query_one(self, sql, args):
        row = self.conn.execute(sql, args).fetchone()
        return dict(row) if row else None


def review(changes, sid, report, anchor, body):
    from . import studio_face_light as light

    e = changes.e
    action = body["action"]
    index = body["index"]
    group = [index, *anchor.get("similar", [])]
    if "stamp" not in anchor:
        raise ValueError("Run a new face lighting check.")
    if action == "similar":
        photos = []
        for j in group:
            item = report["checks"][j]
            if receipt(e, sid, item):
                if j == index:
                    raise ValueError(CONFLICT)
                continue
            view = light.resolve(changes, sid, report, item, {"action": "open"})
            photos.append(
                {
                    "index": j,
                    "name": view["name"],
                    "crop": view["crop"],
                    "image": view["image"],
                }
            )
        return {"photos": photos}
    indices = body.get("indices")
    restoring = action == "restore"
    if (
        action not in ("keep", "restore")
        or body.get("confirm") is not True
        or not isinstance(indices, list)
        or not 1 <= len(indices) <= MAX_GROUP
        or any(type(j) is not int or j not in group for j in indices)
        or len(set(indices)) != len(indices)
        or indices[0] != index
        or (
            restoring
            and (not isinstance(body.get("receipt"), str) or not body["receipt"])
        )
    ):
        raise ValueError("Confirm only the photos in this lighting review.")
    items = [report["checks"][j] for j in indices]
    if not e._preview_lock.acquire(blocking=False):
        raise ValueError("Preview busy. Try again in a moment.")
    try:
        token = None if restoring else secrets.token_hex(16)
        for item in items:
            image = studio_detail.oriented(light.snapshot(e, sid, report, item))
            light.checked_region(image, report, item)
        # Don't run detectors while holding a write transaction. Re-check the
        # exact versions under the lock and roll back the entire group on error.
        story = report["scope"] == "story"
        with studio_story.LOCK if story else nullcontext(), e.db.transaction() as conn:
            live = SimpleNamespace(db=_Reader(conn), root=e.root)
            ids = [item["id"] for item in items]
            scoped = {
                r["id"]: r
                for r in studio_sequence._rows(live, sid, report["scope"], ids)
            }
            for item in items:
                fid = item["id"]
                if (
                    fid not in scoped
                    or studio_sequence._sample(live, scoped[fid])[1] != item["version"]
                ):
                    raise ValueError("A photo changed. Check the lighting again.")
                key = (sid, fid, item["stamp"])
                if restoring:
                    changed = conn.execute(
                        "DELETE FROM studio_light_kept WHERE shoot_id=? AND frame_id=? AND stamp=? AND receipt=?",
                        (*key, body["receipt"]),
                    )
                else:
                    changed = conn.execute(
                        "INSERT OR IGNORE INTO studio_light_kept(shoot_id,frame_id,stamp,receipt) VALUES(?,?,?,?)",
                        (*key, token),
                    )
                if changed.rowcount != 1:
                    raise ValueError(CONFLICT)
        return {"receipt": token, "indices": indices}
    finally:
        e._preview_lock.release()
