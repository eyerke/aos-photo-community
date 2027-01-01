"""Interactive neutrality checks on the current catalog render. No profile writes."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import secrets
import time

import numpy as np

from . import studio_detail, studio_proofs, studio_story
from .studio_edits import LIMITS, RANGES
from .studio_light_review import _Reader

CHANGED = "This photo changed. Reopen the color check."
TEMP, TINT = "Temperature", "Tint"
NEUTRAL = 0.045
NOTE = "Measurements are from the current rendered preview. Only use areas the photographer knows should be neutral. The edit affects the entire photo."


class SampleError(ValueError):
    """Fixed, photographer-facing guidance safe for an external preview."""


def points(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 2:
        raise ValueError("Choose one or two areas.")
    for p in value:
        if (
            not isinstance(p, dict)
            or set(p) != {"x", "y"}
            or any(type(x) not in (float, int) or not 0 <= x <= 1 for x in p.values())
        ):
            raise ValueError("Choose a spot inside the photo.")
    return value


def _snapshot(changes, sid, fid):
    if not isinstance(fid, str):
        raise TypeError(CHANGED)
    state = studio_proofs._state(changes, changes.e.db, sid, fid)
    raw = studio_proofs._baseline(changes, fid)
    if studio_proofs._state(changes, changes.e.db, sid, fid) != state:
        raise ValueError(CHANGED)
    version = hashlib.sha256(
        json.dumps(state, sort_keys=True).encode() + raw
    ).hexdigest()
    return state, raw, version


def source(changes, sid, fid, edge=1120):
    # The editor can briefly own the renderer immediately after an edit.
    # Retry just opening the image. Never requeue an approval or a write.
    for delay in (0, 0.15, 0.3, 0.45):
        if delay:
            time.sleep(delay)
        try:
            _, raw, version = _snapshot(changes, sid, fid)
            break
        except ValueError as exc:
            if str(exc) != studio_proofs.BUSY:
                raise
    else:
        raise ValueError(
            "Couldn’t open a color preview. Check the original and try again."
        )
    return {
        "version": version,
        "image": studio_detail.photo(studio_detail.oriented(raw), edge),
    }


def _sample(im, p):
    w, h = im.size
    x, y = round(p["x"] * (w - 1)), round(p["y"] * (h - 1))
    radius = max(4, round(min(w, h) * 0.014))
    patch = im.crop(
        (
            max(0, x - radius),
            max(0, y - radius),
            min(w, x + radius + 1),
            min(h, y + radius + 1),
        )
    )
    rgb = np.asarray(patch, dtype=float).reshape(-1, 3)
    valid = rgb[(rgb.min(axis=1) > 8) & (rgb.max(axis=1) < 249)]
    if len(valid) < max(20, len(rgb) * 0.75):
        raise SampleError(
            "Choose a spot with more detail, away from deep shadows or glare."
        )
    color = np.median(valid, axis=0)
    if not 36 <= color.mean() <= 232:
        raise SampleError("Try a lighter gray or a white area with visible detail.")
    ratios = valid / valid.mean(axis=1, keepdims=True)
    if (
        np.percentile(np.max(np.abs(ratios - np.median(ratios, axis=0)), axis=1), 80)
        > 0.105
    ):
        raise SampleError("That spot contains several colors. Choose a more even area.")
    if np.ptp(color) / color.mean() > 0.58:
        raise SampleError(
            "That spot is strongly colored. Try another white or gray object."
        )
    return [int(v) for v in np.rint(color)]


def _vector(rgb):
    color = np.asarray(rgb, dtype=float)
    return color / color.mean(axis=1, keepdims=True) - 1


def _score(vector):
    return np.ptp(vector, axis=1)


def _bounded(key, value, move):
    # Catalog values may have decimals while the two destination sliders
    # store integers. Bound the actual rounded movement in both directions.
    lo, hi = RANGES[key]
    limit = LIMITS[key]
    target = round(min(hi, max(lo, value + move)))
    if abs(target - value) > limit:
        move -= 1 if move > 0 else -1
    return move


def _conflict(vector):
    if len(vector) < 2:
        return False
    a, b = vector
    return bool(np.ptp(a - b) > 0.14 or (min(_score(vector)) > 0.04 and a @ b < 0))


def _fit(vector, probes):
    # Estimate the response of this specific photo including its saved curves
    # and grade. Fit small changes in units of the existing slider bounds.
    columns = []
    for key, delta, observed in probes:
        columns.append((observed - vector).ravel() * LIMITS[key] / delta)
    matrix = np.stack(columns, axis=1)
    lhs = matrix.T @ matrix + np.eye(len(columns)) * 0.00005
    solution = np.linalg.solve(lhs, -matrix.T @ vector.ravel())
    return {
        p[0]: round(float(np.clip(x, -1, 1)) * LIMITS[p[0]])
        for p, x in zip(probes, solution)
    }


def _compare(changes, sid, fid, raw, marks):
    image = studio_detail.oriented(raw)
    if len(marks) == 2 and math.dist(
        *[(p["x"] * image.width, p["y"] * image.height) for p in marks]
    ) < max(10, min(image.size) * 0.04):
        raise SampleError("Choose a second spot farther away.")
    colors = []
    for index, mark in enumerate(marks, start=1):
        try:
            colors.append(_sample(image, mark))
        except SampleError as exc:
            raise SampleError(f"Spot {index} · {exc}") from exc
    vector = _vector(colors)
    report = {"samples": colors, "options": []}
    if _conflict(vector):
        return dict(report, status="mixed")
    if max(_score(vector)) <= NEUTRAL:
        return dict(report, status="neutral")
    rows = changes.e.prediction(fid)["sliders"]
    knobs = {r["name"]: r for r in rows}
    if any(r.get("native_finish") for r in rows):
        return dict(report, status="protected")
    candidates = {}

    def render(moves):
        key = tuple(
            sorted(
                (k, _bounded(k, knobs[k]["value"], v)) for k, v in moves.items() if v
            )
        )
        if not key or key in candidates:
            return candidates.get(key)
        response = changes.preview(
            sid, {"scope": "frame", "frame": fid, "changes": dict(key)}, dry=True
        )
        data = base64.b64decode(response["proof"])
        after = studio_detail.oriented(data)
        if after.size != image.size:
            raise ValueError(CHANGED)
        try:
            samples = [_sample(after, p) for p in marks]
        except SampleError:
            candidates[key] = None
            return None
        item = (samples, _vector(samples), data, response["effective"])
        candidates[key] = item
        return item

    red, green, blue = vector.mean(axis=0)
    probes = []
    editable = False
    for key, step in (
        (TEMP, -480 if red > blue else 480),
        (TINT, 10 if green > 0 else -10),
    ):
        row = knobs.get(key)
        if (
            not row
            or row.get("locked")
            or row.get("override") is not None
            or str(row.get("source", "")).startswith("manual")
        ):
            continue
        editable = True
        lo, hi = RANGES[key]
        value = row["value"]
        delta = math.trunc(min(hi, max(lo, value + step)) - value)
        if not delta:
            continue
        test = render({key: delta})
        if test and test[3].get(key):
            probes.append((key, test[3][key], test[1]))
    if not editable:
        return dict(report, status="protected")
    if probes:
        moves = _fit(vector, probes)
        for strength in (1, 0.5):
            render({k: round(delta * strength) for k, delta in moves.items()})
    best = []
    old = _score(vector)
    risk = False
    for key, candidate in candidates.items():
        if candidate is None:
            continue
        samples, observed, data, effective = candidate
        new = _score(observed)
        # Every reference must improve, or remain near neutral. Even small
        # score changes can be caused by JPEG rounding, so require a margin.
        if np.any(new > np.maximum(NEUTRAL, old - 0.005)) or np.mean(old - new) < max(
            0.015, 0.1 * np.mean(old)
        ):
            continue
        if np.any((new > NEUTRAL) & ((observed * vector).sum(axis=1) < 0)):
            continue
        if studio_proofs.readings(raw, data)["reasons"]:
            risk = True
            continue
        best.append((float(np.mean(new)), dict(key), effective, samples, data))
    if not best:
        return dict(report, status="pressure" if risk else "uncertain")
    ranked = sorted(best, key=lambda r: r[0])
    winner = ranked[0]
    # A softer option must be measurably different and reduce the size of
    # every move without reversing direction or introducing a different move.
    softer = next(
        (
            alt
            for alt in ranked[1:]
            if alt[0] - winner[0] > 0.012
            and all(
                key in winner[1] and 0 < val / winner[1][key] <= 0.8
                for key, val in alt[1].items()
            )
        ),
        None,
    )
    for label, entry in (("balanced", winner), ("subtle", softer)):
        if entry:
            _, recipe, deltas, samples, data = entry
            report["options"].append(
                {
                    "name": label,
                    "samples": samples,
                    "changes": deltas,
                    "_recipe": recipe,
                    "_render": data,
                }
            )
    return dict(report, status="preview")


def compare(changes, sid, fid, version, marks, *, external=False):
    marks = points(marks)
    if not external:
        with studio_story.LOCK:
            changes.balance_revision += 1
            revision = changes.balance_revision
            changes.balance_options.clear()
    state, raw, current = _snapshot(changes, sid, fid)
    if version != current:
        raise ValueError(CHANGED)
    try:
        result = _compare(changes, sid, fid, raw, marks)
    except SampleError as exc:
        if not external:
            raise
        result = {
            "status": "resample",
            "samples": [],
            "options": [],
            "guidance": str(exc),
        }
    with studio_story.LOCK:
        if not external and changes.balance_revision != revision:
            raise ValueError(CHANGED)
        if studio_proofs._state(changes, changes.e.db, sid, fid) != state:
            raise ValueError(CHANGED)
        for entry in result["options"]:
            recipe = entry.pop("_recipe")
            data = entry.pop("_render")
            if external:
                continue
            entry["image"] = studio_detail.photo(studio_detail.oriented(data), 1120)
            ticket = secrets.token_hex(20)
            entry["ticket"] = ticket
            changes.balance_options[ticket] = (
                sid,
                fid,
                current,
                time.monotonic() + 600,
                recipe,
                hashlib.sha256(data).hexdigest(),
            )
    return result


def apply(changes, sid, fid, body):
    if (
        set(body) != {"action", "frame", "version", "ticket", "confirm"}
        or body["confirm"] is not True
    ):
        raise ValueError("Review this photo before applying white balance.")
    with studio_story.LOCK:
        record = changes.balance_options.pop(body["ticket"], None)
        if record:
            changes.balance_revision += 1
            revision = changes.balance_revision
            changes.balance_options.clear()
    if (
        not record
        or record[:3] != (sid, fid, body["version"])
        or record[3] <= time.monotonic()
    ):
        raise ValueError(CHANGED)
    state, _, version = _snapshot(changes, sid, fid)
    if version != record[2]:
        raise ValueError(CHANGED)
    plan = []
    changes.preview(
        sid,
        {"scope": "frame", "frame": fid, "changes": record[4]},
        dry=True,
        expected=record[5],
        collect=plan,
    )
    plan[0]["label"] = "White balance · sampled"

    def verify(conn):
        if (
            time.monotonic() >= record[3]
            or studio_proofs._state(changes, _Reader(conn), sid, fid) != state
        ):
            raise ValueError(CHANGED)

    token = secrets.token_hex(20)
    with changes.e._preview_lock, studio_story.LOCK:
        if revision != changes.balance_revision:
            raise ValueError(CHANGED)
        changes._write(sid, plan, token, False, False, verify=verify)
    return {"frames": [fid], "token": token, "count": 1}


def request(changes, sid, body):
    from . import studio_color_proof

    fid = body["frame"]
    if body["action"] in ("openXmp", "compareXmp", "matchXmpLight"):
        from . import studio_xmp_proof

        return studio_xmp_proof.request(changes, sid, body)
    if body["action"] == "compareColor":
        return studio_color_proof.proof(changes, sid, fid, body)
    if body["action"] in ("refineColor", "matchLight", "matchFaces"):
        return studio_color_proof.refine(changes, sid, fid, body)
    if body["action"] in ("useCameraColor", "useRefinedColor", "useBalancedLight", "useMatchedFaces", "resetColor"):
        return studio_color_proof.commit(changes, sid, fid, body)
    if body["action"] == "open" and set(body) == {"action", "frame"}:
        with studio_story.LOCK:
            changes.balance_revision += 1
            changes.balance_options.clear()
        result = source(changes, sid, fid)
        result["lightroomColor"] = studio_color_proof.status(changes.e, fid)
        return result
    if body["action"] == "compare" and set(body) == {
        "action",
        "frame",
        "version",
        "points",
    }:
        return compare(changes, sid, fid, body["version"], body["points"])
    if body["action"] == "apply":
        return apply(changes, sid, fid, body)
    raise ValueError("Choose a color check for one photo.")
