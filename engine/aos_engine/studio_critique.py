"""A second look at one pending render. No identity, aesthetic score or training."""

import base64
import hashlib
import secrets

import cv2
import numpy as np

from . import studio_detail as detail
from . import studio_proofs as proofs
from . import (
    studio_sight,
    studio_story,
)
from .studio_edits import fingerprint

WHOLE = {"kind": "whole", "label": "Whole photo", "area": None}
NOTE = (
    "Same estimated areas in both rendered previews. Light is median display luma "
    "(0–255). Color is the shift in median Lab a/b, not a complexion target. "
    "Edges are percentages near black or white. Spread is the P90 minus P10 "
    "luma range. Compression means a narrower range, not proven loss of detail. "
    "Verify visually. A quiet result "
    "cannot establish image quality or RAW recovery."
)


def _read(image):
    rgb = np.asarray(image)
    light = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    # Whole-frame color averages can hide opposing shifts. Measure color in
    # each sample, without interpreting any particular color as correct.
    small = image.copy()
    small.thumbnail((320, 320))
    ab = cv2.cvtColor(np.asarray(small, np.float32) / 255, cv2.COLOR_RGB2LAB)[:, :, 1:]
    channels = rgb.reshape(-1, 3)
    low, high = channels <= 3, channels >= 252

    def counts(mask):
        return [int(mask.all(axis=1).sum()), *[int(n) for n in mask.sum(axis=0)]]

    low_light, middle, high_light = np.percentile(light, [10, 50, 90])
    return {
        "light": round(float(middle)),
        "spread": round(float(high_light - low_light), 1),
        "pixels": len(channels),
        "black": counts(low),
        "white": counts(high),
        "ab": np.median(ab, axis=(0, 1)),
    }


def _evidence(first, second, whole):
    issues = []
    count = first["pixels"]
    for end in ("white", "black"):
        for index, channel in enumerate(("RGB", "Red", "Green", "Blue")):
            old, new = first[end][index], second[end][index]
            # Ignore an isolated glint or a few rounded JPEG pixels in a crop.
            threshold = (
                (proofs.RGB_GROWTH if not index else proofs.CHANNEL_GROWTH)
                if whole
                else (2.5 if not index else 5.0)
            )
            if new - old >= max(16, count * threshold / 100):
                issues.append(
                    {
                        "end": end,
                        "channel": channel,
                        "was": round(old * 100 / count, 3),
                        "now": round(new * 100 / count, 3),
                    }
                )
    # Some renders roll off long before the histogram hits white. Look for
    # fading separation in a brightening patch, or the reverse in shadows.
    direction = second["light"] - first["light"]
    compressing = (
        not whole
        and count >= 144
        and first["spread"] >= 18
        and first["spread"] - second["spread"] >= max(8, first["spread"] * 0.3)
        and (
            (direction >= 6 and second["light"] >= 223)
            or (direction <= -6 and second["light"] <= 39)
        )
    )
    color = second["ab"] - first["ab"]
    return {
        "before": first["light"],
        "after": second["light"],
        "colorShift": round(float(np.linalg.norm(color)), 1),
        "redGreen": round(float(color[0]), 1) or 0,
        "yellowBlue": round(float(color[1]), 1) or 0,
        "edges": issues,
        "compressed": compressing,
        "spreadBefore": first["spread"],
        "spreadAfter": second["spread"],
    }


def _rank(row):
    result = row["proposed"]
    people = row["kind"] in ("face", "cheek")
    edges = result["edges"]
    if edges:
        biggest = max(e["now"] - e["was"] for e in edges)
        return (4 if people else 3, any(e["channel"] == "RGB" for e in edges), biggest)
    if result["compressed"]:
        return (
            4 if people else 3,
            False,
            result["spreadBefore"] - result["spreadAfter"],
        )
    delta = abs(result["after"] - result["before"])
    if people and result["colorShift"] >= 7:
        return (2, row["kind"] == "cheek", result["colorShift"])
    return (
        int(delta >= 8 or result["colorShift"] >= 7),
        people,
        max(delta, result["colorShift"]),
    )


def _improves(first, proposed, trial, whole):
    # Require every flagged edge to recede, including individual channels.
    # A competing new warning elsewhere vetoes even a strong local win.
    original = _evidence(first, proposed, whole)
    candidate = _evidence(first, trial, whole)
    if candidate["edges"] or candidate["compressed"]:
        return False
    if original["compressed"] and trial["spread"] - proposed["spread"] < 0.25 * (
        first["spread"] - proposed["spread"]
    ):
        return False
    if (
        np.linalg.norm(trial["ab"] - first["ab"])
        > np.linalg.norm(proposed["ab"] - first["ab"]) + 2
    ):
        return False
    if (
        abs(trial["light"] - first["light"])
        > abs(proposed["light"] - first["light"]) + 2
    ):
        return False
    n = first["pixels"]
    for end in ("black", "white"):
        for old, high, now in zip(first[end], proposed[end], trial[end]):
            if now > max(old, high) + max(1, n * proofs.MARGIN / 100):
                return False
    for issue in original["edges"]:
        end = issue["end"]
        index = ("RGB", "Red", "Green", "Blue").index(issue["channel"])
        excess = proposed[end][index] - first[end][index]
        if proposed[end][index] - trial[end][index] < max(
            excess * 0.1, n * proofs.MARGIN / 100
        ):
            return False
    return True


def _area(image, region):
    return detail.cut(image, region) if region else image


def _review_map(rows):
    """Pointers into this proposal only. A missing cheek must leave a gap."""
    cheeks = {
        entry["label"]: i for i, entry in enumerate(rows) if entry["kind"] == "cheek"
    }
    people = [
        {"face": i, "cheek": cheeks.get(entry["label"].replace("Face", "Cheek", 1))}
        for i, entry in enumerate(rows)
        if entry["kind"] == "face"
    ]
    # A deliberate shift in color or brightness alone is not a detail warning.
    risks = [
        i
        for i, row in enumerate(rows)
        if row["proposed"]["compressed"] or row["proposed"]["edges"]
    ]
    risks.sort(key=lambda i: _rank(rows[i]), reverse=True)
    return {"people": people, "detailRisks": risks}


def analyze(before, after, trial=None, *, images=False):
    current, proposed = map(detail.oriented, (before, after))
    if current.size != proposed.size:
        raise ValueError("Framing changed. Compare the two photos visually instead.")
    located = studio_sight.locate(current)
    rows, measured = [], []
    for entry in [WHOLE, *located["areas"]]:
        region = entry["area"]
        a, b = (_read(_area(pic, region)) for pic in (current, proposed))
        rows.append({**entry, "proposed": _evidence(a, b, region is None)})
        measured.append((a, b))
    result = {
        "areas": rows,
        "review": _review_map(rows),
        "unavailable": located["unavailable"],
        "note": NOTE,
        "attention": max(range(len(rows)), key=lambda i: _rank(rows[i])),
        "changed": detail.pixel_change(current, proposed),
    }
    if images:
        result["current"] = detail.photo(current, 1280)
        result["proposed"] = detail.photo(proposed, 1280)
    chosen = None
    if trial and any(
        row["proposed"]["edges"] or row["proposed"]["compressed"] for row in rows
    ):
        for scale in (0.5, 0.25):
            option = trial(scale)
            if not option:
                continue
            raw, recipe, approval = option
            alt = detail.oriented(raw)
            if (
                alt.size != current.size
                or not detail.pixel_change(current, alt)["percentChangedBy4"]
            ):
                continue
            candidate = [_read(_area(alt, row["area"])) for row in rows]
            if not all(
                _improves(a, b, c, i == 0)
                for i, ((a, b), c) in enumerate(zip(measured, candidate))
            ):
                continue
            for i, ((a, _), c) in enumerate(zip(measured, candidate)):
                rows[i]["gentle"] = _evidence(a, c, i == 0)
                for issue in rows[i]["proposed"]["edges"]:
                    index = ("RGB", "Red", "Green", "Blue").index(issue["channel"])
                    issue["gentle"] = round(
                        c[issue["end"]][index] * 100 / c["pixels"], 3
                    )
            result["alternative"] = {"strength": scale, "changes": recipe}
            if images:
                result["alternative"]["image"] = detail.photo(alt, 1280)
            chosen = approval
            break
    return result, chosen


def _scaled(changes, item, deltas, scale):
    # Scale the rendered endpoints, including fractional catalog starting
    # values. Scaling the requested delta first would round a second time.
    try:
        reduced = proofs._item(item, None, strength=scale)
        raw, actual = proofs._preview(changes, reduced)
    except ValueError:
        return None
    if not actual or any(
        k not in deltas or not 0 < v / deltas[k] < 1 for k, v in actual.items()
    ):
        return None
    return raw, actual, reduced


def agent(changes, sid, fid, recipe):
    stamp = proofs._state(changes, changes.e.db, sid, fid)
    original = proofs._baseline(changes, fid)
    body = {"frame": fid, "scope": "frame", "changes": recipe}
    data = changes.preview(sid, body, dry=True)
    shown = base64.b64decode(data["proof"])
    # Collect the dry plan only if a smaller render is needed. No edit token
    # or frame id is exposed to the agent. The chat proposal stays pending.
    plan = []

    def trial(scale):
        if not plan:
            changes.preview(
                sid,
                body,
                dry=True,
                expected=hashlib.sha256(shown).hexdigest(),
                collect=plan,
            )
        return _scaled(changes, plan[0], data["effective"], scale)

    report, _ = analyze(original, shown, trial)
    if "alternative" in report:
        report["alternative"]["effective"] = report["alternative"]["changes"]
    if stamp != proofs._state(changes, changes.e.db, sid, fid):
        raise ValueError(proofs.CHANGED)
    return dict(report, effective=data["effective"], applied=False)


def review(changes, sid, body):
    if set(body) != {"frame", "token", "action"} or not all(
        isinstance(v, str) for v in body.values()
    ):
        raise ValueError("Choose the current proposed photo.")
    fid, token = body["frame"], body["token"]
    e = changes.e

    def check():
        shown = changes.displayed(sid, token, fid)
        p = changes.pending[token]
        changes._check_reference(sid, p)
        studio_story.verify_group(e, sid, [fid], p["source"], p["story_version"])
        item = next(row for row in p["plan"] if row["frame"] == fid)
        if item.get("geometry") or item.get("restore"):
            raise ValueError("Compare framing or restored versions visually.")
        stamp = proofs._state(changes, e.db, sid, fid)
        if (
            item.get("mix")
            and stamp[2] != item["mix"]["old"]
            or item.get("grade")
            and stamp[2] != item["old"]
        ):
            raise ValueError(proofs.CHANGED)
        return p, item, shown, stamp

    with studio_story.LOCK:
        pending, item, shown, stamp = check()
        prior = pending.get("checked", {}).get(fid)
    base = proofs._baseline(changes, fid)
    sliders = not any(item.get(key) for key in ("grade", "local", "mix"))
    allowed = sliders and pending["scope"] == "frame" and len(pending["plan"]) == 1
    if sliders:
        rerender, deltas = proofs._preview(changes, item)
        if rerender != shown:
            raise ValueError("The displayed photo changed. Preview your edit again.")

    def trial(scale):
        return _scaled(changes, item, deltas, scale)

    report, alternative = analyze(base, shown, trial if allowed else None, images=True)
    with studio_story.LOCK:
        live, entry, now, end = check()
        if (
            live is not pending
            or item is not entry
            or now is not shown
            or stamp != end
            or pending.get("checked", {}).get(fid) is not prior
        ):
            raise ValueError(proofs.CHANGED)
        if alternative:
            pred = e.db.query_one(
                "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
            )
            if not pred or fingerprint(pred) != item["before"]:
                raise ValueError(proofs.CHANGED)
            alternative["after"] = fingerprint(
                dict(pred, sliders_json=alternative["new"])
            )
            alternative["label"] = "Studio adjustment · Gentler"
            key = secrets.token_hex(20)
            pending.setdefault("checked", {})[fid] = proofs._Check(
                key, alternative, stamp, {}, False
            )
            report["alternative"]["ticket"] = key
    return dict(report, frame=fid)
