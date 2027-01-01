"""Compare neighboring previews in one shoot. A difference is a review cue, never a target style."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, deque
from datetime import datetime
from io import BytesIO

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import studio_detail, studio_edits, studio_story

# OpenCV's byte Lab encodes L* at 255/100. These are preview units, not stops.
AXES = ("light", "tint", "warmth")
STEPS = np.array([13.0, 5.0, 6.0])
FIELDS = ("Exposure2012", "Tint", "Temperature")
AMOUNTS = ((0.20, 0.35, 0.50), (4, 7, 10), (180, 380, 600))
NOTE = (
    "Local estimates from similar nearby previews. Positive differences mean lighter, more magenta or warmer. "
    "Units are median differences in approximate display Lab. A two-photo difference has no preferred side. "
    "Inspect the framing, people and light before choosing a change. No edit was applied."
)


def describe(raw):
    with Image.open(BytesIO(raw)) as im:
        im.draft("RGB", (112, 112))
        image = ImageOps.exif_transpose(im).convert("RGB")
        aspect = image.width / image.height
        small = np.asarray(image.resize((36, 36), Image.Resampling.BOX))
    lab = cv2.cvtColor(small, cv2.COLOR_RGB2Lab).astype(np.float32)
    # Smooth the alignment image, retaining color tiles for the measurements.
    lab = cv2.GaussianBlur(lab, (3, 3), 0.6)
    gray = cv2.GaussianBlur(lab[:, :, 0], (5, 5), 0.9)
    return {
        "aspect": aspect,
        "lab": lab,
        "gray": gray,
        "mono": float(np.abs(lab[:, :, 1:] - 128).mean()) < 1.4,
    }


def align(a, b):
    """Estimate a small global movement from relative luminance. No full-size images."""
    if abs(a["aspect"] / b["aspect"] - 1) > 0.065 or a["mono"] != b["mono"]:
        return
    ga = a["gray"][3:-3, 3:-3]
    if ga.std() < 13 or b["gray"].std() < 13:
        return
    score = cv2.matchTemplate(b["gray"], ga, cv2.TM_CCOEFF_NORMED)
    _, corr, _, (x, y) = cv2.minMaxLoc(score)
    if corr < 0.72:
        return
    # Similar repeating shapes can produce a false match for a mirrored
    # composition. A substantially stronger reflected match is a veto.
    mirror = cv2.matchTemplate(b["gray"], ga[:, ::-1], cv2.TM_CCOEFF_NORMED)
    if float(mirror.max()) > corr + 0.065:
        return
    start = np.array([[1, 0, x - 3], [0, 1, y - 3]], np.float32)
    mat = start
    if corr < 0.998:
        try:
            _, motion = cv2.findTransformECC(
                a["gray"],
                b["gray"],
                start.copy(),
                cv2.MOTION_AFFINE,
                (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 20, 1e-4),
                None,
                3,
            )
            if (
                np.isfinite(motion).all()
                and np.abs(motion[:, :2] - np.eye(2)).max() < 0.105
                and abs(motion[0, 1] + motion[1, 0]) < 0.075
                and abs(motion[0, 0] - motion[1, 1]) < 0.07
                and np.abs(motion[:, 2]).max() <= 5
            ):
                mat = motion
        except cv2.error:
            pass

    def warp(image):
        return cv2.warpAffine(
            image, mat, (36, 36), flags=cv2.WARP_INVERSE_MAP | cv2.INTER_LINEAR
        )[3:33, 3:33]

    aa = a["lab"][3:33, 3:33]
    bb = warp(b["lab"])
    ok = (
        (aa[:, :, 0] > 15)
        & (aa[:, :, 0] < 244)
        & (bb[:, :, 0] > 15)
        & (bb[:, :, 0] < 244)
    )
    if ok.mean() < 0.45:
        return
    # The alignment must hold across the overlap and cannot depend on flat sky.
    ea = ga[ok]
    eb = warp(b["gray"])[ok]
    if min(ea.std(), eb.std()) < 12:
        return
    score = float(np.corrcoef(ea, eb)[0, 1])
    if score < 0.78:
        return
    delta = aa - bb
    med = np.median(delta[ok], axis=0)
    agree = (
        ok
        & (np.abs(delta[:, :, 0] - med[0]) < 22)
        & (np.abs(delta[:, :, 1:] - med[1:]).max(axis=2) < 12)
    )
    tiles = agree.reshape(3, 10, 3, 10).mean(axis=(1, 3))
    if (tiles > 0.35).sum() < 6 or agree.sum() < 0.51 * ok.sum():
        return
    return bb, ok, score, warp


def offset(a, alignment):
    bb, ok, _, sample = alignment
    delta = sample(a["lab"]) - bb
    med = np.median(delta[ok], axis=0)
    if a["mono"]:
        med[1:] = 0
    return med


def registration(a, b):
    # A subject crossing one edge can leave a usable overlap in just one
    # direction. Preserve that coordinate system if the user swaps sides.
    forward = align(a, b)
    if forward:
        return *forward[:3], lambda lab: lab[3:33, 3:33]
    reverse = align(b, a)
    if reverse:
        return b["lab"][3:33, 3:33], *reverse[1:]


def difference(a, b):
    match = registration(a, b)
    if match is not None:
        return offset(a, match), match[2]


def renderer_difference(native: bytes, adobe: bytes):
    """Same edit, two preview paths. No profile, rating or slider inference."""
    first, second = describe(native), describe(adobe)
    match = registration(first, second)
    if match is None:
        return {"aligned": False, "reason": "Insufficient matching detail or different framing."}
    reference, valid, correlation, sample = match
    pixels = sample(first["lab"])
    shifts = (pixels - reference) / np.array([2.55, 1., 1.])
    if first["mono"]:
        shifts[..., 1:] = 0

    def reading(mask):
        return dict(zip(AXES, np.median(shifts[mask], axis=0).round(1).tolist()))

    result = {
        "aligned": True,
        "direction": "native minus Adobe display in approximate Lab. Preview differences only, never slider targets.",
        "correlation": round(correlation, 3),
        "sampledPercent": round(100 * valid.mean()),
        "overall": reading(valid),
    }
    for name, region in (("shadows", reference[..., 0] < 45 * 2.55),
                         ("highlights", reference[..., 0] > 70 * 2.55)):
        mask = valid & region
        # Do not quote a tonal region represented by only a handful of tiles.
        if mask.sum() >= 0.1 * valid.size:
            result[name] = reading(mask)
    return result


def _time(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _near(a, b):
    if (
        a["source"] != b["source"]
        or a["camera"] != b["camera"]
        or a["lens"] != b["lens"]
    ):
        return False
    if a["focal"] and b["focal"] and abs(a["focal"] / b["focal"] - 1) > 0.12:
        return False
    same = any(
        a[k] and a[k] not in ("ungrouped", "unknown") and a[k] == b[k]
        for k in ("group_id", "scene_id")
    )
    if a["time"] is None or b["time"] is None:
        return bool(same)
    return abs(a["time"] - b["time"]) <= (150 if same else 75)


def _issue(frame, links):
    if not links:
        return
    # Each vote is an actual matched view. Reject contradictory neighbors and
    # do not let one differing frame turn all of its neighbors into outliers.
    links = sorted(links, key=lambda item: -item[2])[:6]
    values = np.array([entry[1] for entry in links])
    center = np.median(values, axis=0)
    k = int(np.argmax(np.abs(center) / STEPS))
    magnitude = abs(center[k]) / STEPS[k]
    if magnitude < 1:
        return
    support = [
        i
        for i, (_, diff, corr) in enumerate(links)
        if abs(diff[k] - center[k]) <= max(STEPS[k] * 0.65, abs(center[k]) * 0.33)
        and abs(diff[k]) >= 0.8 * STEPS[k]
        and np.sign(diff[k]) == np.sign(center[k])
    ]
    pair = len(links) == 1
    if pair:
        if links[0][2] < 0.90 or magnitude < 1.2:
            return
    elif len(support) < max(2, len(links) * 0.66):
        return
    refs = [links[i][0] for i in support][:2]
    if not refs:
        return
    return {
        "frames": [frame] + refs,
        "axis": AXES[k],
        "difference": round(float(center[k]) / (2.55 if k == 0 else 1), 1),
        "support": len(support),
        "neighbors": len(links),
        "strength": round(float(magnitude), 3),
        "pair": pair,
    }


def _rows(e, sid, scope, ids=None):
    if scope == "group" and (not ids or len(ids) > 60):
        raise ValueError("Choose the exact photos for this review.")
    if scope == "photo" and (not ids or len(ids) != 1):
        raise ValueError("Choose one photo for this lighting check.")
    if scope not in (
        "shoot",
        "story",
        "edited",
        "shortlist",
        "stars",
        "photo",
        "group",
    ):
        raise ValueError(
            "Choose a shoot, story, shortlist, five-star photos or edited photos."
        )
    rows = e.db.query(
        """SELECT f.id,f.shoot_id,f.preview_path,f.camera,f.lens,f.body_key,f.focal,f.captured_at,
      f.scene_id,f.group_id,f.pick,f.rating,f.misfire,f.sort_index,
      CASE WHEN f.inbound_json IS NULL OR f.inbound_json='' THEN 0 ELSE 1 END protected,
      p.frame_id AS edited FROM frames f LEFT JOIN predictions p ON p.frame_id=f.id AND p.shoot_id=f.shoot_id
      WHERE f.shoot_id=? ORDER BY f.captured_at,f.sort_index,f.id""",
        (sid,),
    )
    if ids is not None:
        wanted = set(ids)
        rows = [f for f in rows if f["id"] in wanted]
        if len(rows) != len(ids):
            raise ValueError("Choose distinct photos from this shoot.")
    if scope == "story":
        selected = set(studio_story.read(e, sid).get("selected", []))
        if ids is not None and not set(ids) <= selected:
            raise ValueError("Choose photos in this story.")
        rows = [r for r in rows if r["id"] in selected]
    if scope == "group" and any(
        not r["edited"] or r["pick"] == -1 or r["misfire"] for r in rows
    ):
        raise ValueError(
            "The proposed photos changed. Choose edited photos you are keeping."
        )
    if scope == "edited":
        rows = [r for r in rows if r["edited"]]
    if scope == "shortlist":
        rows = [r for r in rows if r["pick"] == 1]
    if scope == "stars":
        rows = [r for r in rows if r["rating"] == 5]
    for f in rows:
        f["source"] = (
            "story" if scope == "story" else "edit" if f["edited"] else "camera"
        )
        f["time"] = _time(f["captured_at"])
        f["camera"] = f["body_key"] or f["camera"]
    return rows


def _sample(e, f):
    raw, key, _ = _capture(e, f)
    return raw, key


def _capture(e, f, *, refresh=False):
    sid = f["shoot_id"]
    fid = f["id"]
    if f["source"] == "story":
        raw = studio_detail.story_image(e, sid, fid)
    else:
        try:
            path = studio_story.paths(e, f, refresh=False)
        except ValueError:
            # A lighting scan may repopulate previews invalidated by an edit
            # or undo. Never hydrate a cloud original to do it.
            if not refresh or f["source"] != "edit":
                raise
            from pathlib import Path

            from .training_edits import local_file

            frame = e.get_frame(fid)
            if (
                not frame
                or frame.get("blink_patch")
                or not local_file(Path(frame["path"]))
            ):
                raise
            path = studio_story.paths(e, f, refresh=True)
        raw = path.read_bytes()
    pred = e.db.query_one(
        "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
    )
    if bool(pred) != bool(f["edited"]):
        raise ValueError("The edit changed.")
    recipe = studio_edits.fingerprint(pred) if pred and f["source"] == "edit" else None
    key = hashlib.sha256(
        json.dumps([f, recipe], sort_keys=True).encode() + raw
    ).hexdigest()
    return raw, key, recipe


def _style_break(trio):
    """Only a lone monochrome-looking edit between two aligned color edits.

    A deliberate B&W treatment is common. Never turn this into a WB proposal.
    """
    (left, a), (middle, b), (right, c) = trio
    if not b["mono"] or a["mono"] or c["mono"]:
        return False
    if not all(row["source"] == "edit" and row["time"] is not None
               for row, _ in trio):
        return False
    if not (_near(left, middle) and _near(middle, right) and _near(left, right)):
        return False
    if min(float(np.abs(view["lab"][:, :, 1:] - 128).mean())
           for view in (a, c)) < 5:
        return False
    # Use luma only for geometry. Never relax the color guard in align().
    def gray(view):
        lab = view["lab"].copy()
        lab[:, :, 1:] = 128
        return dict(view, lab=lab, mono=True)

    for ref in (a, c):
        match = registration(gray(b), gray(ref))
        if match is None or match[2] < 0.90:
            return False
    return True


def _resolve_conflicts(items, links):
    """Opposing targets that cite each other are ambiguous, not two fixes."""
    targets = {i["frames"][0]: i for i in items if not i["pair"]}
    held = set()
    pairs = []
    for fid, item in targets.items():
        for other in item["frames"][1:]:
            opposite = targets.get(other)
            if (not opposite or other in held or fid in held
                    or fid not in opposite["frames"][1:] or item["axis"] != opposite["axis"]
                    or item["difference"] * opposite["difference"] >= 0):
                continue
            held.update((fid, other))
            link = next(link for link in links[fid] if link[0] == other)
            pair = _issue(fid, [link])
            if pair:
                pairs.append(pair)
    return [i for i in items if i["frames"][0] not in held] + pairs


def scan(e, sid, scope, ids=None, progress=None, *, observe=None, observe_links=None, observe_sample=None):
    rows = _rows(e, sid, scope, ids)
    counts = Counter()
    skipped = []
    recent = deque(maxlen=24)
    trio = deque(maxlen=3)
    style = []
    links = {}
    info = {}
    for i, f in enumerate(rows):
        if progress:
            progress(i, len(rows))
        fid = f["id"]
        if f["pick"] == -1 or f["misfire"]:
            trio.clear()
            skipped.append(fid)
            continue
        try:
            raw, version = _sample(e, f)
            sample = describe(raw)
        except (ValueError, RuntimeError, OSError, cv2.error):
            trio.clear()
            counts["missing"] += 1
            continue
        counts[f["source"]] += 1
        info[fid] = {
            "id": fid,
            "version": version,
            "source": f["source"],
            "editable": f["source"] == "edit" and not f["protected"],
        }
        if observe_sample:
            observe_sample(f, sample)
        trio.append((f, sample))
        if len(trio) == 3 and _style_break(trio):
            style.append([trio[j][0]["id"] for j in (1, 0, 2)])
        links[fid] = []
        for other, view in recent:
            if not _near(f, other):
                continue
            result = difference(sample, view)
            if result is not None:
                change, corr = result
                links[fid].append((other["id"], change, corr))
                links[other["id"]].append((fid, -change, corr))
        recent.append((f, sample))
    if progress:
        progress(len(rows), len(rows))
    if observe:
        for fid, neighbors in links.items():
            observe(fid, info[fid]["version"], bool(neighbors))
    if observe_links:
        observe_links(links)
    items = [r for fid, neighbors in links.items() if (r := _issue(fid, neighbors))]
    items = _resolve_conflicts(items, links)
    already_flagged = {i["frames"][0] for i in items if not i["pair"]}
    seen = set()
    checks = []
    for item in sorted(items, key=lambda r: (r["pair"], -r["strength"])):
        frames = item["frames"]
        if item["pair"]:
            # A pair is symmetric. Do not single out a stable reference or
            # present the same difference twice.
            if frames[1] in already_flagged or frozenset(frames) in seen:
                continue
            seen.add(frozenset(frames))
        item["frames"] = [info[k] for k in frames]
        checks.append(item)
    return {
        "scope": scope,
        "total": len(rows),
        "read": len(links),
        "skipped": len(skipped),
        "missing": counts["missing"],
        "compared": sum(bool(v) for v in links.values()),
        "edited": counts["edit"],
        "camera": counts["camera"],
        "story": counts["story"],
        "checks": checks,
        "styleBreaks": style,
    }


def _step(axis, diff):
    i = AXES.index(axis)
    return FIELDS[i], [value * (-1 if diff > 0 else 1) for value in AMOUNTS[i]]


def completed(e, sid, body):
    """Resolve rows from a completed job. Never take recipe, IDs or versions from the client."""
    key, sep, part = body["job"].partition(":")
    job = e.get_job(key)
    index = body["index"]
    error = "Run the lighting check for this shoot again."
    if not job or job["shoot_id"] != sid or job["status"] != "done":
        raise ValueError(error)
    report = job["result"]
    if sep and part in ("faces", "nearby") and job["kind"] == "studio-gallery":
        report = report[part]
    elif not sep and job["kind"] == "studio-gallery-fixes":
        if body.get("action") not in ("lightOption", "applyLights", "cameraRaw"):
            raise ValueError(error)
    elif sep or job["kind"] != "studio-lighting":
        raise ValueError(error)
    if type(index) is not int or not 0 <= index < len(report["checks"]):
        raise ValueError(error)
    return report, report["checks"][index]


def inspect(changes, sid, body):
    if body["action"] in ("lightOption", "applyLights", "cameraRaw"):
        from . import studio_light_set

        return studio_light_set.request(changes, sid, body)
    report, item = completed(changes.e, sid, body)
    if report.get("care") in ("face", "faceDim"):
        raise ValueError("Review this face brush on its own.")
    if "mode" in report:
        from . import studio_face_light

        if body.get("swap", False) is not False:
            raise ValueError("Open the original face check.")
        if body["action"] in ("keep", "restore", "similar"):
            from . import studio_light_review

            return studio_light_review.review(changes, sid, report, item, body)
        return studio_face_light.resolve(changes, sid, report, item, body)
    return _inspect(changes, sid, report, item, body)


def agent_preview(changes, sid, ids, axis, progress):
    """A new, handle-scoped check. A mismatch never silently broadens the comparison."""
    report = scan(changes.e, sid, "edited", ids, progress)
    for item in report["checks"]:
        group = [f["id"] for f in item["frames"]]
        if item["axis"] != axis or set(group) != set(ids):
            continue
        swap = ids[0] != group[0]
        if not item["pair"] and swap:
            continue
        return _inspect(
            changes, sid, report, item, {"action": "try", "swap": swap}, agent=True
        )
    raise ValueError("These catalog photos no longer support the comparison.")


def _inspect(changes, sid, report, item, body, *, agent=False):
    e = changes.e
    frames = item["frames"]
    change_side = body.get("swap", False)
    if type(change_side) is not bool or (change_side and not item["pair"]):
        raise ValueError("Choose the photo to compare.")
    if change_side:
        frames = frames[::-1]
    axis = item["axis"]
    diff = item["difference"] * (-1 if change_side else 1)
    key, amounts = _step(axis, diff)
    if not e._preview_lock.acquire(blocking=False):
        raise ValueError("Preview busy. Try again in a moment.")
    try:
        ids = [r["id"] for r in frames]
        rows = {r["id"]: r for r in _rows(e, sid, report["scope"], ids)}
        raw = []
        for frame in frames:
            if frame["id"] not in rows:
                raise ValueError("The selection changed. Check the lighting again.")
            data, version = _sample(e, rows[frame["id"]])
            if version != frame["version"]:
                raise ValueError("A photo changed. Check the lighting again.")
            raw.append(data)
        target = frames[0]
        recipe = {
            "frame": target["id"],
            "scope": "frame",
            "control": key,
            "delta": amounts[0],
        }
        action = body["action"]
        if action == "open":
            return {
                "frames": [
                    {
                        "id": fid,
                        "name": e.get_frame(fid)["filename"],
                        "image": studio_detail.photo(studio_detail.oriented(data), 960),
                    }
                    for fid, data in zip(ids, raw)
                ],
                "editable": target["editable"],
                "source": target["source"],
                "axis": axis,
                "difference": diff,
                "control": key,
                "delta": amounts[0],
            }
        if not target["editable"]:
            raise ValueError("Compare an editable catalog photo first.")
        if action == "review" and isinstance(body.get("render"), str):
            slot = body.get("slot", 0)
            if type(slot) is not int or not 0 <= slot < len(amounts):
                raise ValueError("Choose a rendered version.")
            recipe["delta"] = amounts[slot]
            return changes.preview(sid, recipe, expected=body["render"])
        if action != "try":
            raise ValueError("Choose a lighting preview first.")
        current = studio_detail.oriented(raw[0])
        i = AXES.index(axis)
        # Keep the same pixels in both readings. A second alignment on the
        # rendered trial could make a correction look better by shifting the sample.
        base = describe(raw[0])
        refs = [registration(base, describe(r)) for r in raw[1:]]

        from . import studio_sight

        if any(match is None for match in refs):
            raise ValueError("These frames no longer align. Check the lighting again.")

        def gaps(sample):
            return np.median(
                [offset(sample, match) for match in refs], axis=0
            ) / np.array([2.55, 1, 1])

        original = gaps(base)
        meter = studio_detail.measure(current)
        details = studio_sight.report(current)

        def score(slot):
            value = amounts[slot]
            data, effective = studio_detail.versions(
                changes, sid, target["id"], {"trial": {key: value}}, raw[0]
            )
            variant = data["trial"]
            adjustment = effective["trial"].get(key, 0)
            trial = studio_detail.oriented(variant)
            studio_detail.aligned(current, trial)
            whole = studio_detail.measure(trial)
            studio_sight.track(details, current, trial, "trial")
            rows = [dict(row) for row in details["areas"]]
            measured = gaps(describe(variant))
            # Prefer the smallest useful step. Penalize growth at either tonal
            # limit, changing other color axes and large jumps on face areas.
            impact = max(
                [
                    abs(r["current"]["medianLight"] - r["trial"]["medianLight"])
                    for r in rows
                    if r["kind"] == "face" and r["trial"]
                ]
                or [0]
            )
            increase = {
                channel: max(
                    [0]
                    + [
                        a - b
                        for a, b in zip(
                            whole["meter"][channel], meter["meter"][channel]
                        )
                    ]
                )
                for channel in ("Red", "Green", "Blue", "RGB")
            }
            spill = max(np.delete(abs(measured) - abs(original), i))
            penalty = (
                max(0, spill - 0.5)
                + 2 * increase["RGB"]
                + 0.3 * max(increase.values())
                + max(0, impact - 10) * 0.2
                + slot * 0.32
            )
            loss = abs(measured[i]) + penalty
            return float(loss), {
                "render": hashlib.sha256(variant).hexdigest(),
                "slot": slot,
                "delta": value,
                "effective": adjustment,
                "before": round(float(original[i]), 1),
                "after": round(float(measured[i]), 1),
                "current": meter,
                "whole": whole,
                "details": rows,
                "image": studio_detail.photo(trial, 960),
            }

        attempts = []
        for slot in range(len(amounts)):
            try:
                attempt = score(slot)
            except ValueError:
                if slot == 0:
                    raise
                break
            if any(
                prev[1]["effective"] == attempt[1]["effective"] for prev in attempts
            ):
                break
            attempts.append(attempt)
            if abs(attempt[1]["after"]) < 0.5:
                break
        loss, selected = min(attempts, key=lambda pair: pair[0])
        if agent:
            selected["control"] = key
            selected["axis"] = axis
            selected["_originals"] = dict(zip(ids, raw))
        return {
            **selected,
            "tested": len(attempts),
            "preferred": bool(abs(original[i]) - loss >= 0.45),
        }
    finally:
        e._preview_lock.release()
