"""Inspect one rendered photograph at a time. No identity, complexion or style model."""

from __future__ import annotations

import base64
import hashlib
from collections import Counter

import cv2
import numpy as np
from PIL import Image

from . import studio_detail, studio_light_review, studio_sight
from . import studio_sequence as sequence

NOTE = (
    "One cue per photo, measured inside estimated face regions on the current upright preview. "
    "No identity or comparison between people. Estimated regions may be wrong. "
    "Levels are display luma from 0 to 255. Edge coverage is a percentage. "
    "A cue can be intentional. Missing evidence is inconclusive. Inspect before suggesting an edit."
)
MODES = ("all", "shade", "bright")
STEPS = {
    "shade": (
        ("subject", 0.45),
        ("subject", 0.85),
        ("Shadows2012", 16),
        ("Shadows2012", 32),
    ),
    "bright": (
        ("Highlights2012", -18),
        ("Highlights2012", -34),
        ("Exposure2012", -0.16),
        ("Exposure2012", -0.32),
    ),
}


def _supported(box, reflected):
    """Fallback boxes must appear in approximately the same place in a mirrored pass."""
    x, y, w, h = box
    for face in reflected:
        u, v, a, b = face.bbox
        u = 1 - u - a
        overlap = max(0, min(x + w, u + a) - max(x, u)) * max(
            0, min(y + h, v + b) - max(y, v)
        )
        if overlap > 0.6 * max(w * h, a * b):
            return True
    return False


def regions(image):
    """Use the detail check's detector and size limits without running a scene classifier."""
    view = image.copy()
    view.thumbnail((768, 768), Image.Resampling.LANCZOS)
    rgb = np.asarray(view)
    with studio_sight._VISION:
        found = studio_sight.faces.detect_faces(rgb)
        reflected = []
        if found and any(f.backend in ("yunet", "cascade") for f in found):
            reflected = studio_sight.faces.detect_faces(rgb[:, ::-1])
    if found is None or reflected is None:
        return None
    boxes = []
    for f in found:
        x, y, w, h = f.bbox
        if (
            abs(f.roll) >= 55
            or abs(f.yaw) > 52
            or min(x, y, 1 - x - w, 1 - y - h) < 0.008
        ):
            continue
        if f.backend in ("yunet", "cascade") and not _supported(f.bbox, reflected):
            continue
        boxes.append(f.bbox)
    return [
        x["area"]
        for x in studio_sight._candidates(rgb, boxes, None, set())
        if x["kind"] == "face"
    ]


def read(image, area):
    # Avoid spill from a white wall, dark hair or clothing at the corners of a box.
    patch = np.asarray(studio_detail.cut(image, area))
    h, w = patch.shape[:2]
    y, x = np.ogrid[:h, :w]
    rgb = patch[
        (((x + 0.5) / w - 0.5) / 0.335) ** 2 + (((y + 0.5) / h - 0.53) / 0.34) ** 2 <= 1
    ]
    if len(rgb) < 64:
        raise ValueError("The face is too small to measure.")
    gray = cv2.cvtColor(rgb.reshape(-1, 1, 3), cv2.COLOR_RGB2GRAY)
    low, mid, upper, top = np.percentile(gray, (15, 50, 75, 90))

    def pct(mask):
        return round(float(mask.mean()) * 100, 2)

    return {
        "dark": pct(rgb.max(axis=1) <= 12),
        "bright": pct(rgb.min(axis=1) >= 245),
        "red": pct(rgb[:, 0] >= 252),
        "low": round(float(low)),
        "median": round(float(mid)),
        "upper": round(float(upper)),
        "high": round(float(top)),
    }


def surround(image, boxes):
    """Sample bright context after excluding every face box. No background segmentation claim."""
    small = image.copy()
    small.thumbnail((384, 384))
    gray = np.asarray(small.convert("L"))
    h, w = gray.shape
    mask = np.ones_like(gray, bool)
    for b in boxes:
        mask[
            int(b["top"] * h) : int(np.ceil(b["bottom"] * h)),
            int(b["left"] * w) : int(np.ceil(b["right"] * w)),
        ] = False
    return round(float(np.percentile(gray[mask], 85))) if mask.mean() >= 0.2 else None


def risks(stats, outside, mode, boxes):
    """Rank highlight pressure and deep shadow evidence, never closeness to a skin value."""
    results = []
    sizes = [(b["right"] - b["left"]) * (b["bottom"] - b["top"]) for b in boxes]
    for i, r in enumerate(stats):
        # A guest in the distance should not drive a whole-frame exposure change.
        # Keep smaller areas for trial side-effect checks.
        if sizes[i] < 0.35 * max(sizes):
            continue
        # Broad channel clipping can appear in saturated stage lighting too.
        if mode in ("all", "bright") and (
            r["bright"] >= 3 or (r["red"] >= 22 and r["high"] >= 220)
        ):
            severity = max(r["bright"] / 5, r["red"] / 25)
            results.append(
                (severity, i, "bright", "white" if r["bright"] >= 3 else "red")
            )
        if mode in ("all", "shade"):
            gap = outside - r["upper"] if outside is not None else 0
            if r["dark"] >= 6 and r["low"] <= 30 and r["upper"] <= 95:
                results.append((r["dark"] / 6, i, "shade", "black"))
            elif (
                outside is not None
                and outside >= 162
                and gap >= 105
                and r["low"] <= 56
                and r["high"] <= 128
            ):
                results.append((gap / 85, i, "shade", "backlight"))
    return max(results, default=None)


def brush_target(stats, outside, mode, boxes, requested=False):
    cue = risks(stats, outside, mode, boxes)
    if cue or not (requested and boxes and mode in ("bright", "shade")):
        return cue
    # A personal preference is not a warning. Don't add light to an already
    # stressed face. In a group, leave other eligible regions selectable.
    for index, (reading, area) in enumerate(zip(stats, boxes)):
        if mode == "bright" or not risks([reading], outside, "bright", [area]):
            return (0, index, mode, "manual")
    return None


def inspect_image(image, mode):
    boxes = regions(image)
    if boxes is None:
        return None
    stats = [read(image, a) for a in boxes]
    outside = surround(image, boxes) if boxes else None
    return boxes, stats, outside, risks(stats, outside, mode, boxes)


def scan(
    e,
    sid,
    scope,
    mode,
    ids=None,
    progress=None,
    *,
    refresh=False,
    observe=None,
    observe_region=None,
    requested=False,
):
    if mode not in MODES:
        raise ValueError("Choose shadows, highlights or both.")
    if requested and (
        scope != "photo" or mode not in ("bright", "shade") or not ids or len(ids) != 1
    ):
        raise ValueError("Choose one photo to adjust its face light.")
    rows = sequence._rows(e, sid, scope, ids)
    counts = Counter()
    checks = []
    scenes = {}
    for index, row in enumerate(rows):
        if progress:
            progress(index, len(rows))
        if row["pick"] == -1 or row["misfire"]:
            counts["skipped"] += 1
            continue
        try:
            raw, version, recipe = sequence._capture(e, row, refresh=refresh)
            image = studio_detail.oriented(raw)
        except (OSError, RuntimeError, ValueError):
            counts["missing"] += 1
            continue
        counts["read"] += 1
        try:
            viewed = inspect_image(image, mode)
        except (ImportError, cv2.error, RuntimeError, ValueError, OSError):
            viewed = None
        if observe:
            observe(row["id"], version, viewed is not None)
        if viewed is None:
            counts["unavailable"] += 1
            continue
        boxes, stats, outside, cue = viewed
        if not boxes:
            continue
        if observe_region and len(boxes) == 1 and row["source"] == "edit":
            observe_region(row, image, boxes[0])
        counts["measured"] += 1
        counts["regions"] += len(boxes)
        if requested and not cue:
            cue = brush_target(stats, outside, mode, boxes, True)
        if cue:
            rank, position, kind, reason = cue
            checks.append(
                {
                    "id": row["id"],
                    "source": row["source"],
                    "version": version,
                    "editable": row["source"] == "edit" and not row["protected"],
                    "rank": round(rank, 3),
                    "kind": kind,
                    "reason": reason,
                    "position": position,
                    "area": boxes[position],
                    "faces": len(boxes),
                    "otherAreas": [
                        {
                            "position": n,
                            "reading": r,
                            "concern": risk[3]
                            if (risk := risks([r], outside, mode, [boxes[n]]))
                            else None,
                        }
                        for n, r in enumerate(stats)
                        if n != position
                    ],
                    "reading": stats[position],
                    "surround": outside,
                }
            )
            item = checks[-1]
            item["stamp"] = studio_light_review.stamp(
                raw, recipe, item, boxes[position]
            )
            scenes[row["id"]] = (row, studio_light_review.context(image, boxes))
    if progress:
        progress(len(rows), len(rows))
    checks.sort(key=lambda item: -item["rank"])
    stored = studio_light_review.decisions(e, sid)
    for item in checks:
        item["kept"] = stored.get((item["id"], item["stamp"]))
    studio_light_review.relate(checks, scenes)
    return {
        **{
            k: counts[k]
            for k in (
                "read",
                "skipped",
                "missing",
                "unavailable",
                "measured",
                "regions",
            )
        },
        "scope": scope,
        "mode": mode,
        "total": len(rows),
        "checks": checks,
    }


def _grade(reason, index, before, after, meter, trial_meter, *, manual_lift=False):
    """Evaluate a bounded change on the *same* pixels. Do not equalize different people's faces."""
    old = before[index]
    new = after[index]
    shade = reason in ("backlight", "black") or (reason == "manual" and manual_lift)
    gain = (new["median"] - old["median"]) * (1 if shade else -1)
    relief = (
        0
        if reason in ("backlight", "manual")
        else old[{"black": "dark", "white": "bright", "red": "red"}[reason]]
        - new[{"black": "dark", "white": "bright", "red": "red"}[reason]]
    )
    changes = [
        abs(x["median"] - y["median"])
        for j, (x, y) in enumerate(zip(before, after))
        if j != index
    ]
    peak = max(changes, default=0)
    # The watched area has to benefit. Gains elsewhere can't make it pass.
    penalty = 0
    caution = None
    edge = 1 if shade else 0
    increases = {
        k: max(0, trial_meter[k][edge] - meter[k][edge])
        for k in ("RGB", "Red", "Green", "Blue")
    }
    penalty += increases["RGB"] * 8 + max(increases.values()) * 2 + 0.2 * peak
    if increases["RGB"] > 0.2 or max(increases.values()) > 0.65:
        caution = "highlights" if shade else "shadows"
    if peak > 12 or any(
        y["bright"] - x["bright"] > 1
        or y["dark"] - x["dark"] > 1
        or y["red"] - x["red"] > 3
        for x, y in zip(before, after)
    ):
        caution = "faces"
    if gain > 20 or gain < 3 or (reason not in ("backlight", "manual") and relief < 1):
        caution = caution or "limited"
    utility = min(gain, 11) + min(relief, 12) * 0.3 - penalty
    if utility < 2:
        caution = caution or "limited"
    return (caution is None, utility), {
        "preferred": caution is None,
        "caution": caution,
        "otherShift": peak,
    }


def _crop(image, b):
    """Show context around the measured oval, keeping the original aspect ratio."""
    w = b["right"] - b["left"]
    h = b["bottom"] - b["top"]
    area = {
        "left": max(0, b["left"] - 0.38 * w),
        "right": min(1, b["right"] + 0.38 * w),
        "top": max(0, b["top"] - 0.40 * h),
        "bottom": min(1, b["bottom"] + 0.40 * h),
    }
    return studio_detail.photo(studio_detail.cut(image, area), 320)


def _highlight_plane(image, size):
    # The minimum channel matches the near-white indicator in Studio. Compare
    # the same locations on a common grid as well as native-resolution counts.
    return np.asarray(image.convert("RGB").resize(size, Image.Resampling.BOX)).min(
        axis=2
    )


def _highlight_effect(base, trial, meter, trial_meter):
    """Detect local losses even when other parts of the image move away from white."""
    height, width = base.shape
    candidate = _highlight_plane(trial, (width, height))
    new_white = (base < 250) & (candidate >= 252)
    area = float(np.mean(new_white) * 100)
    increase = trial_meter["RGB"][1] - meter["RGB"][1]
    channel = max(trial_meter[c][1] - meter[c][1] for c in ("Red", "Green", "Blue"))
    return {
        "newWhite": round(area, 5),
        "whiteChange": round(increase, 5),
        "channelChange": round(channel, 5),
        "held": area > 0.05 or increase > 0.02 or channel > 0.15,
    }


def _search(
    changes,
    sid,
    fid,
    item,
    current,
    boxes,
    before,
    progress,
    *,
    control_filter=None,
    sliders_only=False,
    steps=None,
    guard_highlights=False,
):
    meter = studio_detail.measure(current)["meter"]
    idx = item["position"]
    attempts = []
    base = None
    if guard_highlights:
        scale = min(1.0, 640 / max(current.size))
        base = _highlight_plane(
            current, tuple(max(1, round(v * scale)) for v in current.size)
        )
    for control, delta in steps or STEPS[item["kind"]]:
        if (control_filter is not None and control != control_filter) or (
            sliders_only and control == "subject"
        ):
            continue
        if progress:
            progress()
        recipe = {"frame": fid, "scope": "frame", "control": control, "delta": delta}
        try:
            dry = changes.preview(sid, recipe, dry=True)
            proof = base64.b64decode(dry["proof"])
            trial = studio_detail.oriented(proof)
            studio_detail.aligned(current, trial)
            after = [read(trial, area) for area in boxes]
        except ValueError:
            # Protected or unavailable controls must never be replaced by a write.
            continue
        effective = dry.get("effective", {}).get(control, delta)
        trial_meter = studio_detail.measure(trial)["meter"]
        score, effect = _grade(item["reason"], idx, before, after, meter, trial_meter)
        if base is not None:
            protection = _highlight_effect(base, trial, meter, trial_meter)
            effect["protection"] = protection
            if protection["held"]:
                score = (False, score[1])
                effect.update(preferred=False, caution="highlights")
        attempts.append(
            (
                score,
                recipe,
                proof,
                dict(
                    effective=effective,
                    control=control,
                    delta=delta,
                    after=after[idx],
                    meter=meter,
                    trialMeter=trial_meter,
                    **effect,
                ),
            )
        )
    if not attempts:
        raise ValueError(
            "No supported preview is available for this edit. Check the photo in Edit."
        )
    # Keep the best valid strength for each tool. The photographer can choose
    # a portable adjustment even when a Studio-only trial scores better.
    best = {}
    for _, recipe, proof, info in sorted(attempts, key=lambda a: a[0], reverse=True):
        best.setdefault(
            recipe["control"], (recipe, proof, dict(info, tested=len(attempts)))
        )
    return list(best.values())


def snapshot(e, sid, report, item):
    fid = item["id"]
    rows = sequence._rows(e, sid, report["scope"], [fid])
    if len(rows) != 1:
        raise ValueError("The selection changed. Check the lighting again.")
    raw, version, recipe = sequence._capture(e, rows[0])
    if (
        version != item["version"]
        or "area" not in item
        or studio_light_review.stamp(raw, recipe, item, item["area"])
        != item.get("stamp")
    ):
        raise ValueError("The photo changed. Check the lighting again.")
    return raw


def checked_region(current, report, item):
    state = inspect_image(current, report["mode"])
    if (
        state
        and not state[3]
        and report.get("care") in ("face", "faceDim")
        and report["scope"] == "photo"
    ):
        boxes, stats, outside, _ = state
        state = (
            boxes,
            stats,
            outside,
            brush_target(stats, outside, report["mode"], boxes, True),
        )
    if not state or not state[3]:
        raise ValueError("I can’t confirm the face area. Check the lighting again.")
    boxes, before, outside, (_, index, kind, reason) = state
    if (index, kind, reason, len(boxes), before[index], outside, boxes[index]) != (
        item["position"],
        item["kind"],
        item["reason"],
        item["faces"],
        item["reading"],
        item["surround"],
        item["area"],
    ):
        raise ValueError("The face estimate changed. Check the lighting again.")
    area = boxes[index]
    return boxes, before, index, reason, area


def resolve(changes, sid, report, item, body, *, agent=False, progress=None):
    e = changes.e
    fid = item["id"]
    if not e._preview_lock.acquire(blocking=False):
        raise ValueError("Preview busy. Try again in a moment.")
    try:
        current = studio_detail.oriented(snapshot(e, sid, report, item))
        boxes, before, index, reason, area = checked_region(current, report, item)
        kept = studio_light_review.receipt(e, sid, item)
        if kept and body["action"] != "open":
            raise ValueError(
                "The photographer kept this light. Return it to review first."
            )
        if body["action"] == "open":
            return {
                "id": fid,
                "name": e.get_frame(fid)["filename"],
                "kept": kept,
                "image": studio_detail.photo(current, 1100),
                "crop": _crop(current, area),
                "area": area,
            }
        if not item["editable"] or body["action"] not in ("try", "review"):
            raise ValueError("Choose an editable catalog photo first.")
        choices = _search(
            changes,
            sid,
            fid,
            item,
            current,
            boxes,
            before,
            progress,
            control_filter=body.get("control") if body["action"] == "review" else None,
            sliders_only=agent and body.get("method") == "sliders",
        )
        recipe, proof, info = choices[0]
        snapshot(e, sid, report, item)
        trial = studio_detail.oriented(proof)
        if agent:
            return dict(
                info,
                area=area,
                reading=before[index],
                reason=reason,
                faces=len(boxes),
                position=index,
                _images=[studio_detail.photo(view, 576) for view in (current, trial)],
            )
        digest = hashlib.sha256(proof).hexdigest()
        if body["action"] == "review":
            if (
                not info["preferred"]
                or body.get("render") != digest
                or body.get("control") != recipe["control"]
                or body.get("delta") != recipe["delta"]
            ):
                raise ValueError("Review the recommended preview again first.")
            return changes.preview(sid, recipe, expected=digest)

        def option(choice):
            _, data, effect = choice
            view = studio_detail.oriented(data)
            return dict(
                effect,
                image=studio_detail.photo(view, 1100),
                crop=_crop(view, area),
                render=hashlib.sha256(data).hexdigest(),
            )

        result = option(choices[0])
        if len(choices) > 1:
            result["alternative"] = option(choices[1])
        return result
    finally:
        e._preview_lock.release()
