"""Per-face Adobe exposure trials, measured against each person's Studio preview.

No identity model, skin target or recipe transfer between photos. Only the
approved XMP choice persists. The trial never changes Studio's rendering.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from xml.etree import ElementTree as ET

import numpy as np

from . import portrait_brush, studio_detail, xmp
from . import studio_camera_raw as adobe
from . import studio_face_fill as fill
from . import studio_face_light as faces
from . import studio_transfer_light as light

MARKER = xmp._q("aos", "StudioFaceMatch")
HOLD = "No local adjustment brought the faces closer without risking other detail."
PROTECTED = "Check the existing masks and orientation before matching faces."
MAX_FACES = 8


@dataclass(frozen=True)
class CurveProof:
    """Private parent for a second, optional comparison on a verified curve."""

    label: str
    settings: dict
    wb_hash: str
    offsets: tuple[int, ...]


def _curve(data):
    return {k: v for k, v in data.items() if k not in ("brushes", "geometry")}


def available(text, frame):
    if (
        frame.get("blink_patch")
        or frame.get("orientation") not in range(1, 9)
        or min(frame.get("width") or 0, frame.get("height") or 0) < 64
    ):
        return False
    return not any(
        MARKER in desc.attrib
        or any(
            desc.find(xmp._q("crs", key)) is not None
            or xmp._q("crs", key) in desc.attrib
            for key in portrait_brush.TAGS
        )
        for desc in xmp._descriptions(ET.fromstring(text))
    )


def possible(reading):
    offsets = (reading or {}).get("faces") or []
    return 1 <= len(offsets) <= MAX_FACES and any(abs(v) >= 8 for v in offsets)


def valid(data):
    if not isinstance(data, dict) or not {"geometry", "brushes"} <= data.keys():
        return False
    base = _curve(data)
    if "curve" in base:
        if not light._valid(base):
            return False
    elif set(base) != {"source", "base", "wb"} or not light.valid_baseline(base):
        return False
    g = data["geometry"]
    if (
        not isinstance(g, list)
        or len(g) != 3
        or any(type(v) is not int for v in g)
        or g[0] not in range(1, 9)
        or min(g[1:]) < 64
    ):
        return False
    brushes = data["brushes"]
    if not isinstance(brushes, list) or not 1 <= len(brushes) <= MAX_FACES:
        return False
    for b in brushes:
        if not isinstance(b, dict) or set(b) != {"points", "radius", "ev100"}:
            return False
        r, pts, v = b["radius"], b["points"], b["ev100"]
        if (
            type(r) not in (int, float)
            or type(v) is not int
            or not 4 <= abs(v) <= 50
            or not isinstance(pts, list)
            or len(pts) != 3
            or not all(
                isinstance(p, list)
                and len(p) == 2
                and all(type(x) in (int, float) for x in p)
                and portrait_brush._valid(*p, r, v / 100)
                for p in pts
            )
        ):
            return False
    return True


def geometry(frame):
    return [frame.get(k) for k in ("orientation", "width", "height")]


def packet(text, data):
    if not valid(data) or light._signature(text) != data["base"]:
        raise ValueError(light.STALE)
    brushes = [
        ("Face", b["points"], b["radius"], b["ev100"] / 100) for b in data["brushes"]
    ]
    base = (
        light.packet(text, _curve(data))
        if "curve" in data
        else light._baseline(text, data["wb"])
    )
    root = ET.fromstring(portrait_brush.write(base, brushes, data["geometry"][0]))
    desc = xmp._description(root)
    if MARKER in desc.attrib:
        raise ValueError(light.STALE)
    # portrait_brush creates fresh IDs. Only normalize this newly generated
    # group so the same approved packet stages identically on every retry.
    group = desc.find(xmp._q("crs", portrait_brush.TAGS[0]))
    seed = light._hash(json.dumps(data, sort_keys=True))
    for i, node in enumerate(group.iter()):
        for key in ("MaskSyncID", "CorrectionSyncID"):
            k = xmp._q("crs", key)
            if k in node.attrib:
                node.set(k, light._hash(f"{seed}.{key}.{i}")[:32].upper())
    desc.set(MARKER, str(len(brushes)))
    return xmp._serialize(root)


def refresh_draft(engine, fid, path, data, original):
    root = ET.fromstring(original)
    desc = xmp._description(root)
    if MARKER not in desc.attrib:
        return original
    if not engine.db.query_one(
        "SELECT 1 FROM staged_packets WHERE frame_id=? AND destination=? AND digest=?",
        (fid, str(path), hashlib.sha256(data).hexdigest()),
    ):
        raise ValueError("This staged face comparison changed.")
    group = desc.find(xmp._q("crs", portrait_brush.TAGS[0]))
    if group is None or desc.get(MARKER) not in {
        str(i) for i in range(1, MAX_FACES + 1)
    }:
        raise ValueError(PROTECTED)
    count = int(desc.get(MARKER))
    items = list(group.iter(xmp._q("crs", "CorrectionMasks")))
    if len(items) != count or len(portrait_brush.read(original, 1)) != count:
        raise ValueError(PROTECTED)
    desc.remove(group)
    del desc.attrib[MARKER]
    return xmp._serialize(root)


def _spill(before, after, boxes):
    # Measure both global spill and concentrated changes outside the dabs.
    size = tuple(max(1, round(768 * d / max(before.size))) for d in before.size)
    w, h = size
    y, x = np.ogrid[:h, :w]
    outside = np.ones((h, w), bool)
    for b in boxes:
        dx = ((x + 0.5) / w - (b["left"] + b["right"]) / 2) / (b["right"] - b["left"])
        dy = ((y + 0.5) / h - (b["top"] * 0.48 + b["bottom"] * 0.52)) / (
            b["bottom"] - b["top"]
        )
        outside &= (dx / 0.70) ** 2 + (dy / 0.80) ** 2 > 1
    if outside.mean() < 0.25:
        raise adobe.NoMatch(
            "There isn’t enough background to check the face adjustments."
        )
    a, b = [np.asarray(im.resize(size), np.int16) for im in (before, after)]
    delta = np.abs(a - b).max(axis=2)[outside]
    spill = round(float((delta > 3).mean() * 100), 4)
    if spill > 0.1 or (delta > 9).sum() > 12:
        raise adobe.NoMatch("The proposed brushes also changed the surrounding area.")
    return spill


def _quality(images, area, amount):
    """Return a reason to leave this specific area unchanged."""
    from . import studio_color_proof as color

    _, before, trial = images
    goal, old, new = [faces.read(im, area) for im in images]
    if not amount:
        if any(abs(new[k] - old[k]) > 2 for k in ("low", "median", "high")):
            return "Light on another face also changed."
        return None
    error = abs(old["median"] - goal["median"])
    if error - abs(new["median"] - goal["median"]) < max(4, 0.28 * error) or any(
        abs(new[k] - goal[k]) > abs(old[k] - goal[k]) + 5 for k in ("low", "high")
    ):
        return "The face brightness didn’t move close enough to Studio."
    if not fill._even_lift(*((before, trial) if amount > 0 else (trial, before)), area):
        return "The light change was uneven across a face."
    if (
        any(new[k] - old[k] > 0.5 for k in ("dark", "bright", "red"))
        or fill._new_channel_clips(before, trial, area) > 0.2
    ):
        return "The proposed brush could lose highlight or shadow detail."
    patches = [studio_detail.cut(im, area).resize((48, 48)) for im in images]
    a, b = [np.asarray(p) for p in patches[1:]]
    if np.any((a > 7) & (b < 4), axis=2).mean() > 0.002:
        return "The proposed brush could lose shadow color."
    y, x = np.ogrid[:48, :48]
    mask = ((x - 23.5) / 16) ** 2 + ((y - 25) / 16) ** 2 <= 1
    lab = [color._lab(patch) for patch in patches]
    old_gap, new_gap = color._distance(lab, mask)
    if new_gap > old_gap + 1.5:
        return "The proposed brush moved a face further from Studio’s color."
    return None


def _separate(placements, frame):
    """Shrink soft edges in a close group. Never cross adjacent dab footprints."""
    width, height = frame["width"], frame["height"]
    extent = max(width, height)
    scales = [1.0] * len(placements)
    for i, left in enumerate(placements):
        for j, right in enumerate(placements[:i]):
            distance = min(
                np.hypot((u - x) * width, (v - y) * height)
                for u, v in left["points"]
                for x, y in right["points"]
            )
            fraction = float(distance) / ((left["radius"] + right["radius"]) * extent)
            if fraction < 1.02:
                for index in (i, j):
                    scales[index] = min(scales[index], fraction * 0.98)
    for brush, scale in zip(placements, scales):
        brush["radius"] = round(brush["radius"] * scale, 8)
    # A narrower mask could cause a bright spot. Withhold both where the
    # centers are too close and still measure every face after rendering.
    return [v >= 0.66 and b["radius"] >= 0.002 for b, v in zip(placements, scales)]


def solve(
    inputs,
    wb,
    expected,
    check,
    frame,
    crop,
    subset=None,
    *,
    curve=None,
    original_hash=None,
    selected=None,
    regions=None,
):
    """Calibrate all candidate faces together, then verify the exact final packet."""
    from . import studio_color_proof as color

    _, image, path, stamp, text = inputs
    if not available(text, frame):
        raise adobe.NoMatch(PROTECTED)
    base = light.packet(text, curve.settings) if curve else light._baseline(text, wb)
    native = studio_detail.oriented(image)
    boxes = faces.regions(native)
    if regions is not None and boxes != regions:
        raise ValueError(light.STALE)
    if not boxes or len(boxes) > MAX_FACES:
        raise adobe.NoMatch(HOLD)
    try:
        placements = [fill._placement(frame, crop, native.size, box) for box in boxes]
    except ValueError as exc:
        raise adobe.NoMatch("Check the face size, crop and orientation first.") from exc
    current, before = adobe.render(path, stamp, text, base)
    if light._hash(studio_detail.photo(before, 1120)) != expected or (
        original_hash
        and light._hash(studio_detail.photo(current, 1120)) != original_hash
    ):
        raise ValueError(light.STALE)
    original = color.measure(
        native, (current, before), boxes, verify_level="StudioLevelV1" in text
    )
    if not possible(original.get("cameraLight")) or (
        wb != "current" and original["reason"] != "closer"
    ):
        raise adobe.NoMatch(HOLD)
    if original["trimmed"]:
        native, boxes = color._common_frame(native, before, boxes)
    offsets = original["cameraLight"]["faces"]
    if selected is not None and (
        subset is not None
        or not selected
        or not selected <= {i for i, v in enumerate(offsets) if abs(v) >= 8}
    ):
        raise ValueError(light.STALE)
    if curve:
        if tuple(offsets) != curve.offsets or curve.settings["source"] != stamp:
            raise ValueError(light.STALE)
        # The final packet must still qualify against BOTH the initial XMP
        # and the exact white balance from which the point curve was built.
        white = current
        if wb != "current":
            check()
            white, repeated = adobe.render(path, stamp, light._baseline(text, wb), base)
            if light._hash(studio_detail.photo(repeated, 1120)) != expected:
                raise ValueError(light.STALE)
        if light._hash(studio_detail.photo(white, 1120)) != curve.wb_hash:
            raise ValueError(light.STALE)
        mask = light.mix_mask(native, white, curve.settings["mix"])

    safe = _separate(placements, frame)

    def render(amounts):
        if not any(amounts):
            raise adobe.NoMatch(HOLD)
        data = (
            dict(curve.settings)
            if curve
            else {
                "wb": wb,
                "base": light._signature(text),
                "source": stamp,
            }
        )
        data["geometry"] = geometry(frame)
        data["brushes"] = [dict(p, ev100=v) for p, v in zip(placements, amounts) if v]
        check()
        repeated, trial = adobe.render(path, stamp, base, packet(text, data))
        if (
            trial.size != before.size
            or light._hash(studio_detail.photo(repeated, 1120)) != expected
        ):
            raise ValueError(light.STALE)
        return data, trial

    layout = light._hash(json.dumps([boxes, placements, offsets], sort_keys=True))
    if subset is not None:
        stamp_layout, amounts = subset
        if layout != stamp_layout or len(amounts) != len(boxes):
            raise ValueError(light.STALE)
    else:
        # A single temporary, bounded probe estimates each face's own response.
        moves = [
            (-22 if x > 0 else 22)
            if abs(x) >= 8 and safe[i] and (selected is None or i in selected)
            else 0
            for i, x in enumerate(offsets)
        ]
        _, probe = render(moves)
        tested = light.describe(native, probe, boxes).get("faces")
        if not tested or len(tested) != len(offsets):
            raise adobe.NoMatch(HOLD)
        amounts = []
        for off, ev, observed in zip(offsets, moves, tested):
            diff = observed - off
            if ev * diff <= 0 or not 4 <= abs(diff) <= 36:
                amounts.append(0)
            else:
                amounts.append(max(-50, min(50, round(-0.90 * off * ev / diff))))
    failure = HOLD
    for attempt in range(2):
        if not any(amounts):
            break
        data, trial = render(amounts)
        report = color.measure(native, (before, trial), boxes)
        if report["reason"] in ("framing", "detail", "detector"):
            raise adobe.NoMatch(HOLD)
        problems = [
            _quality((native, before, trial), area, ev)
            for area, ev in zip(boxes, amounts)
        ]
        if any(problems):
            failure = next(p for p in problems if p)
            if (
                subset is not None
                or attempt
                or any(p and not v for p, v in zip(problems, amounts))
            ):
                break
            # Keep a smaller already measured dose where its local checks
            # passed. Render the exact combination again to check interactions.
            keep = [
                v
                if not p
                else step
                if abs(step) < abs(v)
                and not _quality((native, before, probe), area, step)
                else 0
                for v, p, step, area in zip(amounts, problems, moves, boxes)
            ]
            amounts = (
                keep
                if any(keep)
                else [round(v * 0.6) if abs(v) >= 7 else 0 for v in amounts]
            )
            continue
        if report["risks"] or report["cameraGap"] > report["currentGap"] + 1:
            raise adobe.NoMatch(
                "Check the color and clipping before changing the light on faces."
            )
        if curve or wb != "current":
            from . import studio_color_match as match

            combined = color.measure(
                native,
                (current, trial),
                boxes,
                verify_level=original["trimmed"] or "StudioLevelV1" in text,
            )
            if (
                combined["reason"] in ("framing", "detail", "detector")
                or (wb != "current" and combined["reason"] != "closer")
                or combined["risks"]
                or (
                    curve
                    and not match._preserves_light(
                        native, (current, trial), boxes, combined
                    )
                )
            ):
                raise adobe.NoMatch(
                    "The combined result didn’t pass the original color and light checks."
                )
        if curve:
            try:
                light._judge((native, white, trial), boxes, mask)
            except adobe.NoMatch:
                # A brush can clear its own local check while using up the
                # remaining color tolerance of the underlying curve. Test a
                # smaller dose once. Never change a reviewed subset or relax
                # any comparison. The next pass must clear every check again.
                if attempt or subset is not None:
                    raise
                smaller = [round(v * 0.6) if abs(v) >= 7 else 0 for v in amounts]
                if not any(smaller):
                    raise
                amounts = smaller
                continue
            if (
                curve.label == "refined"
                and combined["cameraLight"]["gap"] >= combined["currentLight"]["gap"]
            ):
                raise adobe.NoMatch(
                    "The combined change lost the improvement in brightness."
                )
        spill = _spill(before, trial, [b for b, v in zip(boxes, amounts) if v])
        return (
            data,
            layout,
            {
                **({"curveSource": curve.label} if curve else {}),
                "before": report["currentLight"],
                "after": report["cameraLight"],
                "colorBefore": report["currentGap"],
                "colorAfter": report["cameraGap"],
                "amounts": amounts,
                "spill": spill,
                "camera": studio_detail.photo(trial, 1120),
                "crops": [
                    [faces._crop(im, area) for im in (native, before, trial)]
                    for area in boxes
                ],
            },
        )
    raise adobe.NoMatch(failure)
