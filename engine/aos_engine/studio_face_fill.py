"""An explicit, per-frame exposure brush. No profile edits or client coordinates."""

import base64
import hashlib
import json
from io import BytesIO
from xml.etree import ElementTree as ET

import numpy as np
from PIL import Image

from . import geometry, portrait_brush, studio_detail, xmp
from . import studio_face_light as light
from .studio_edits import fingerprint

KEY = "studio_face_fill_v1"
LEVELS = (0.18, 0.32, 0.5)
# Reserved for highlight-limited previews. Keep normal search and the existing
# approval/refinement ladder stable for brushes that already work.
FINE = (0.08, 0.10)
# Negative brushes are available only through a separate, reviewed request.
# Always stay within the original portable Face brush limits.
SOFTEN = (-0.08, -0.14, -0.22)


def _checked_match(fill):
    # Persist the approved handoff separately. A later re-render in Studio
    # must use precisely the same brush as the original Studio preview.
    m = fill["adobe"]
    if (
        not isinstance(m, dict)
        or set(m)
        != {"v", "stops100", "before", "after", "firstBefore", "first", "target"}
        or any(type(v) is not int for v in m.values())
        or m["v"] != 1
        or not 1 <= m["stops100"] <= 50
        or m["stops100"] >= round(100 * fill["ev"])
        or not 0 <= m["before"] < m["after"] < m["first"] <= 255
        or not 0 <= m["firstBefore"] < m["first"]
        or abs(m["firstBefore"] - m["before"]) > 1
        or m["first"] - m["firstBefore"] - m["target"] < 3
        or not 2 <= m["target"] <= 255
        or m["after"] - m["before"] < 2
        or abs(m["after"] - m["before"] - m["target"]) > 2
        or m["first"] - m["before"] - m["target"] < 3
    ):
        raise ValueError("Check the saved Camera Raw brush.")
    return m["stops100"]


def _brush(fill):
    # Exactly one bounded stroke. A corrupt catalog must never become a
    # free-form XMP mask or a different adjustment.
    if not isinstance(fill, dict) or set(fill) - {"adobe"} != {
        "points",
        "radius",
        "ev",
    }:
        raise ValueError("Invalid face fill.")
    points, radius, ev = fill["points"], fill["radius"], fill["ev"]
    if (
        type(radius) not in (float, int)
        or type(ev) not in (float, int)
        or ev not in SOFTEN + FINE + LEVELS + portrait_brush.RECOVERY_STOPS
        or not isinstance(points, list)
        or len(points) != 3
        or any(
            not isinstance(p, list)
            or len(p) != 2
            or any(type(x) not in (float, int) for x in p)
            or not portrait_brush._valid(*p, radius, 0)
            for p in points
        )
    ):
        raise ValueError("Invalid face fill.")
    if "adobe" in fill:
        _checked_match(fill)
    name = "Face" if ev in SOFTEN + FINE + LEVELS else portrait_brush.RECOVERY
    return [(name, points, radius, ev)]


def handoff(local, *, readings):
    """Current recipe only. The readings describe approval, never a live Adobe check."""
    if not isinstance(local, dict) or KEY not in local:
        return None
    if not local.get("enabled", True):
        return {"enabled": False}
    fill = local[KEY]
    try:
        _brush(fill)
    except ValueError:
        return {"invalid": True}
    m = fill.get("adobe")
    result = {
        "enabled": True,
        "studioEV": fill["ev"],
        "xmpEV": m["stops100"] / 100 if m else fill["ev"],
        "matched": bool(m),
    }
    if m and readings:
        result["atApproval"] = {
            "studioGain": m["target"],
            "firstGain": m["first"] - m["firstBefore"],
            "matchedGain": m["after"] - m["before"],
        }
    return result


def render(image, local):
    return portrait_brush.apply(image, _brush(local[KEY]))


def overlay(changes, sid, recipe, size):
    """Show the actual feathered brush, independent of scene brightness."""
    frame, raw, _ = _source(changes, sid, recipe["frame"])
    return mask_image(coverage(frame, raw, recipe["fill"], size))


def coverage(frame, raw, fill, size):
    w, h = frame["width"], frame["height"]
    scale = min(1.0, 896 / max(w, h))
    gray = np.full((round(h * scale), round(w * scale), 3), 0.5, np.float32)
    painted = portrait_brush.apply(gray, _brush(fill))
    alpha = np.log2(painted * 2) * (2.2 / fill["ev"])
    mapped = geometry.apply_geometry(alpha, json.loads(raw.get("crop_json") or "{}"))
    plane = Image.fromarray(np.rint(mapped[:, :, 0] * 180).astype("uint8"))
    scale = min(1.0, 920 / max(size))
    return plane.resize(tuple(max(1, round(n * scale)) for n in size))


def mask_image(plane):
    mask = Image.new("RGBA", plane.size, (34, 224, 190, 0))
    mask.putalpha(plane)
    out = BytesIO()
    mask.save(out, format="PNG")
    return base64.b64encode(out.getvalue()).decode()


def sidecar(text, local, orientation):
    return _packet(text, local[KEY], orientation, None)


def _packet(text, fill, orientation, stops100):
    # The existing writer refuses all incoming masks. Never discard an
    # existing local edit, guess a sensor orientation or silently skip a fill.
    try:
        brushes = _brush(fill)
        if "adobe" in fill:
            stops100 = fill["adobe"]["stops100"]
        if stops100 is not None:
            if (
                type(stops100) is not int
                or not 1 <= stops100 <= 50
                or stops100 >= round(100 * fill["ev"])
            ):
                raise ValueError("Invalid Camera Raw strength.")
            brushes = [("Face", fill["points"], fill["radius"], stops100 / 100)]
        packet = portrait_brush.write(text, brushes, orientation)
        root = ET.fromstring(packet)
        xmp._description(root).set(xmp._q("aos", "StudioFaceFill"), "1")
        return xmp._serialize(root)
    except (ValueError, TypeError) as exc:
        raise OSError(
            "Cannot add face light. Check the existing masks and photo orientation."
        ) from exc


def refresh_draft(engine, fid, path, data):
    """Rebuild only a verified, unchanged Studio draft from its current recipe."""
    original = data.decode("utf-8")
    root = ET.fromstring(original)
    desc = xmp._description(root)
    marker = xmp._q("aos", "StudioFaceFill")
    if desc.get(marker) != "1":
        return original
    if not engine.db.query_one(
        "SELECT 1 FROM staged_packets WHERE frame_id=? AND destination=? AND digest=?",
        (fid, str(path), hashlib.sha256(data).hexdigest()),
    ):
        raise ValueError("This staged face correction changed.")
    group = desc.find(xmp._q("crs", portrait_brush.TAGS[0]))
    if group is None or len(list(group.iter(xmp._q("crs", "CorrectionMasks")))) != 1:
        raise ValueError("Check the previous face mask.")
    desc.remove(group)
    del desc.attrib[marker]
    return xmp._serialize(root)


def _placement(frame, crop, size, area):
    """Map the upright *displayed* face back onto the uncropped upright sensor.

    Pass a bounded XY coordinate field through the same transforms as the
    preview. The third channel identifies missing pixels after rotation.
    """
    w, h = frame.get("width"), frame.get("height")
    if (
        not w
        or not h
        or min(w, h) < 64
        or frame.get("orientation") not in range(1, 9)
        or frame.get("blink_patch")
        or (crop or {}).get("spots")
    ):
        raise ValueError("Check framing and repairs before using face light.")
    scale = min(1.0, 896 / max(w, h))
    w, h = round(w * scale), round(h * scale)
    y, x = np.ogrid[:h, :w]
    field = np.ones((h, w, 3), np.float32)
    field[:, :, 0] = (x + 0.5) / w
    field[:, :, 1] = (y + 0.5) / h
    mapped = geometry.apply_geometry(field, crop)
    mh, mw = mapped.shape[:2]
    if min(mw, mh) < 48 or abs(mw * size[1] / (mh * size[0]) - 1) > 0.018:
        raise ValueError("The preview framing changed. Check this photo again.")
    fw = (area["right"] - area["left"]) * mw
    fh = (area["bottom"] - area["top"]) * mh
    if min(fw, fh) < 10:
        raise ValueError("This face is too small for a precise adjustment.")
    radius = round(min(0.58 * fw, 0.54 * fh) / max(w, h), 8)
    points = []
    for t in (0.36, 0.52, 0.68):
        px = round((area["left"] + area["right"]) * 0.5 * mw - 0.5)
        py = round(area["top"] * mh + t * fh - 0.5)
        if not (0 <= px < mw and 0 <= py < mh) or mapped[py, px, 2] < 0.999:
            raise ValueError("Check the edge of the frame.")
        points.append([round(float(v), 8) for v in mapped[py, px, :2]])
    return {"points": points, "radius": radius}


def _source(changes, sid, fid):
    e = changes.e
    frame = e.get_frame(fid)
    raw = e.db.query_one(
        "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
    )
    if (
        not raw
        or not frame
        or frame.get("inbound_json")
        or frame.get("blink_patch")
        or any(row.get("native_finish") for row in json.loads(raw["sliders_json"]))
    ):
        raise ValueError("This photo has protected settings.")
    saved = json.loads(raw.get("local_json") or "{}") or {}
    if not isinstance(saved, dict) or not saved.get("enabled", True) or KEY in saved:
        raise ValueError("Check the existing local edit before adding face light.")
    local = {
        "subject": 0,
        "background": 0,
        "skin": 0,
        "face_light": 0,
        "enabled": True,
        **saved,
    }
    return frame, raw, local


def _render(changes, fid, local, fill):
    _brush(fill)
    proof = changes._proof(fid, "studio_local", fill["ev"], {**local, KEY: fill})
    if not proof:
        raise ValueError("Preview busy. Check this photo again.")
    return proof


def _spill(current, trial, area):
    # Sample pixels outside the soft brush footprint, including adjacent
    # background. This is a spill check, not background segmentation.
    w, h = current.size
    scale = min(1.0, 640 / max(w, h))
    w, h = max(1, round(w * scale)), max(1, round(h * scale))
    xmid = (area["left"] + area["right"]) * w * 0.5
    ymid = (area["top"] * 0.48 + area["bottom"] * 0.52) * h
    fw = (area["right"] - area["left"]) * w
    fh = (area["bottom"] - area["top"]) * h
    y, x = np.ogrid[:h, :w]
    distant = ((x + 0.5 - xmid) / (0.70 * fw)) ** 2 + (
        (y + 0.5 - ymid) / (0.80 * fh)
    ) ** 2 > 1
    if distant.mean() < 0.25:
        raise ValueError("Too little of the scene is visible to check the background.")

    def sample(im):
        return np.asarray(im.convert("L").resize((w, h)), np.int16)[distant]

    shift = np.abs(sample(trial) - sample(current))
    return round(float(np.mean(shift > 3)) * 100, 4)


def _new_channel_clips(current, trial, area):
    # A tiny highlight at a cheek or hairline can disappear in frame averages.
    # Check transitions on all three channels, including the corners of the box.
    original, proposed = (studio_detail.cut(im, area) for im in (current, trial))
    common = tuple(map(min, original.size, proposed.size))
    old, new = (
        np.asarray(im.resize(common, Image.Resampling.BOX))
        for im in (original, proposed)
    )
    return round(float(np.any((old < 248) & (new >= 252), axis=2).mean()) * 100, 4)


def _even_lift(current, trial, area):
    """Reject a narrow bright spot on an otherwise unlit face.

    Compare the center with fixed inner strips to either side. These are
    geometric samples, never a claim to have identified actual cheeks.
    """
    original, proposed = (studio_detail.cut(im, area) for im in (current, trial))
    size = tuple(map(min, original.size, proposed.size))
    if min(size) < 24:
        return False
    before, after = (
        np.asarray(im.convert("L").resize(size, Image.Resampling.BOX), np.int16)
        for im in (original, proposed)
    )
    diff = after - before
    w, h = size

    def median(x):
        return np.median(
            diff[
                round(h * 0.35) : round(h * 0.70), round(w * x) : round(w * (x + 0.16))
            ]
        )

    center = median(0.42)
    return bool(center >= 3 and min(median(0.23), median(0.61)) >= max(2, 0.3 * center))


def search(changes, sid, item, current, boxes, before, progress):
    fid, idx = item["id"], item["position"]
    frame, raw, local = _source(changes, sid, fid)
    placement = _placement(
        frame, json.loads(raw.get("crop_json") or "{}"), current.size, boxes[idx]
    )
    soften = item.get("kind") == "bright"
    levels = SOFTEN if soften else LEVELS
    meter = studio_detail.measure(current)["meter"]
    scale = min(1.0, 640 / max(current.size))
    base = light._highlight_plane(
        current, tuple(max(1, round(v * scale)) for v in current.size)
    )

    def test(ev, radius_scale=1.0):
        if progress:
            progress()
        fill = {**placement, "ev": ev}
        if radius_scale != 1.0:
            fill["radius"] = round(fill["radius"] * radius_scale, 8)
        proof = _render(changes, fid, local, fill)
        trial = studio_detail.oriented(proof)
        studio_detail.aligned(current, trial)
        after = [light.read(trial, area) for area in boxes]
        measured = studio_detail.measure(trial)["meter"]
        (_, utility), effect = light._grade(
            item["reason"], idx, before, after, meter, measured, manual_lift=not soften
        )
        protect = light._highlight_effect(base, trial, meter, measured)
        spill = _spill(current, trial, boxes[idx])
        if soften:
            # Reducing exposure cannot reconstruct lost detail. Keep it subtle,
            # reject any new shadow warning and avoid a dark spot on a face.
            dimmed = after[idx]
            if light.risks(
                [dimmed], light.surround(trial, boxes), "shade", [boxes[idx]]
            ):
                effect.update(preferred=False, caution="shadows")
            elif not _even_lift(trial, current, boxes[idx]):
                effect.update(preferred=False, caution="limited")
        if not soften:
            effect["newClips"] = _new_channel_clips(current, trial, boxes[idx])
        if protect["held"] or effect.get("newClips", 0) > 0.5:
            effect.update(preferred=False, caution="highlights")
        elif effect["otherShift"] > 2:
            effect.update(preferred=False, caution="faces")
        elif spill > 0.1:
            effect.update(preferred=False, caution="spill")
        recipe = {"frame": fid, "fill": fill}
        info = dict(
            control="faceFill",
            delta=ev,
            effective=ev,
            after=after[idx],
            tested=len(levels),
            meter=meter,
            trialMeter=measured,
            protection=protect,
            spill=spill,
            **effect,
        )
        return (effect["preferred"], utility), (recipe, proof, info)

    def protect_highlights(options):
        # The normal search must have failed. Retain the original blocked
        # preview if no contained, evenly distributed improvement is possible.
        best = max(options, key=lambda pair: pair[0])[1]
        info = best[2]
        if soften or info["preferred"] or info["caution"] != "highlights":
            return best
        # Never enlarge, recenter, stack, or intensify a held brush. Do not
        # retry a weak/flat result as if it were a containment failure.
        mild = next(c[2] for _, c in options if c[2]["effective"] == LEVELS[0])
        if mild["caution"] != "highlights":
            return best
        for ev, scale in (
            (LEVELS[0], 0.8),
            (FINE[0], 1.0),
            (FINE[1], 0.8),
            (LEVELS[0], 0.65),
        ):
            info["tested"] += 1
            _, candidate = test(ev, scale)
            _, proof, extra = candidate
            if (
                not extra["preferred"]
                or extra["otherShift"] > mild["otherShift"]
                or extra["spill"] > mild["spill"]
            ):
                continue
            trial = studio_detail.oriented(proof)
            if not _even_lift(current, trial, boxes[idx]):
                continue
            if light.risks([extra["after"]], None, "bright", [boxes[idx]]):
                continue
            extra.update(narrow=scale < 1, tested=info["tested"], highlightLimited=True)
            return candidate
        return best

    if soften or item["reason"] == "manual":
        # Start a personal request one step above minimum, allowing refinement.
        # With a warning, prefer the first option to actually clear it.
        options = []
        trials = (
            (levels[1], levels[0], levels[2]) if item["reason"] == "manual" else levels
        )
        for ev in trials:
            score, candidate = test(ev)
            options.append((score, candidate))
            info = candidate[2]
            if info["preferred"] and (
                item["reason"] == "manual"
                or not light.risks([info["after"]], None, "bright", [boxes[idx]])
            ):
                info["tested"] = len(options)
                return [candidate]
        return [protect_highlights(options)]

    options = list(map(test, levels))
    if not any(candidate[2]["preferred"] for _, candidate in options):
        # Never escalate a containment retry to stronger recovery.
        return [protect_highlights(options)]
    gentle = max(options, key=lambda pair: pair[0])[1]
    _, proof, info = gentle
    outside = light.surround(studio_detail.oriented(proof), boxes)
    cue = light.risks([info["after"]], outside, "all", [boxes[idx]])
    if not cue or cue[2] != "shade":
        return [gentle]

    # Keep the gentle proof intact. A second choice requires measurable
    # additional benefit at the same coordinates and stricter local protection.
    alternatives = []
    held = []
    # Only retry a smaller radius after a specific containment failure.
    # Never trade a safe full-width option for a more concentrated lift.
    tested = 0
    for narrow in (False, True):
        if narrow and (
            alternatives or not any(c in ("highlights", "spill", "faces") for c in held)
        ):
            break
        tested += len(portrait_brush.RECOVERY_STOPS)
        for ev in portrait_brush.RECOVERY_STOPS:
            _, candidate = test(ev, 0.8 if narrow else 1.0)
            _, pixels, extra = candidate
            trial = studio_detail.oriented(pixels)
            gain = extra["after"]["median"] - info["after"]["median"]
            remaining = light.risks(
                [extra["after"]], light.surround(trial, boxes), "all", [boxes[idx]]
            )
            if not extra["preferred"]:
                held.append(extra["caution"])
            elif remaining and remaining[2] != "shade":
                held.append("highlights")
            elif (
                extra["otherShift"] > info["otherShift"]
                or extra["spill"] > info["spill"]
            ):
                held.append("spill")
            elif gain < 3 or (narrow and not _even_lift(current, trial, boxes[idx])):
                held.append("limited")
            else:
                extra.update(narrow=narrow)
                # Use the lowest strength that resolves the warning. When it
                # persists, provide the largest guarded gain and show the warning.
                alternatives.append(
                    ((not remaining, 0 if not remaining else gain), candidate)
                )
    info["recoveryTested"] = tested
    if not alternatives:
        info["recoveryHeld"] = next((v for v in held if v != "limited"), "limited")
        return [gentle]
    best = max(alternatives, key=lambda pair: pair[0])[1]
    best[2]["tested"] = tested
    return [gentle, best]


def plan(changes, sid, recipe, digest):
    fid, fill = recipe["frame"], recipe["fill"]
    _, raw, local = _source(changes, sid, fid)
    proof = _render(changes, fid, local, fill)
    if hashlib.sha256(proof).hexdigest() != digest:
        raise ValueError("The face preview changed. Check again.")
    encoded = json.dumps({**local, KEY: fill}, allow_nan=False)
    return {
        "frame": fid,
        "local": True,
        "old": raw.get("local_json"),
        "new": encoded,
        "before": fingerprint(raw),
        "after": fingerprint(dict(raw, local_json=encoded)),
        "label": "Face light · Camera Raw lift matched"
        if "adobe" in fill
        else "Face light · soften"
        if fill["ev"] < 0
        else "Face light · soft brush",
    }
