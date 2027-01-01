"""Dry RAW light study. Never send an experimental brush to the catalog or XMP."""

from __future__ import annotations

import base64
import json
import math
import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops

from . import geometry, portrait_brush
from . import studio_detail as detail
from . import studio_face_fill as brush
from . import studio_highlights as hi
from . import studio_proofs as proofs
from . import studio_sight as sight

_STOPS = (-0.2, -0.33, -0.5)
_SLOT = threading.BoundedSemaphore(1)


def _linear_brush(linear, position, stops):
    """Re-use the portable dab shape, undo display gamma on gain alone."""
    if stops not in _STOPS:
        raise ValueError("Unsupported highlight trial.")
    dab = ("Clothing", position["points"], position["radius"], stops)
    # All channels share a single exposure. Never allocate three identical
    # full-resolution gain planes or modify the cached linear source.
    field = portrait_brush.apply(np.full_like(linear[..., :1], 0.5), [dab])
    field *= 2
    np.power(field, 2.2, out=field)
    return linear * field


def _band(photo):
    light = np.asarray(photo.convert("L"), dtype=np.float32)
    return cv2.GaussianBlur(light, (0, 0), 1.2) - cv2.GaussianBlur(light, (0, 0), 4)


def _support(original, candidate):
    """Look for stronger *existing* signed detail, not new edges from a mask."""
    a, b = _band(original), _band(candidate)
    strong = np.abs(a) >= max(0.55, np.percentile(np.abs(a), 75))
    if strong.sum() < max(64, a.size * 0.05):
        return 0.0
    return round(float(np.median(b[strong] / a[strong])), 3)


def _confine(current, trial, area):
    """Feather within the confirmed rectangle even after cropping and rotation."""
    if current.size != trial.size:
        raise ValueError(proofs.CHANGED)
    a, b = (np.asarray(detail.cut(im, area), np.float32) for im in (current, trial))
    h, w = a.shape[:2]
    y, x = np.ogrid[:h, :w]
    edge = np.minimum(np.minimum(x, w - 1 - x), np.minimum(y, h - 1 - y))
    t = np.minimum(1, edge.astype(np.float32) / max(4, min(w, h) * 0.12))
    patch = a + (b - a) * (t * t * (3 - 2 * t))[..., None]
    out = current.copy()
    out.paste(
        Image.fromarray(np.rint(patch).astype(np.uint8)),
        (math.floor(area["left"] * out.width), math.floor(area["top"] * out.height)),
    )
    return out


def _shared_crop(photo, area):
    reduced = photo.copy()
    reduced.thumbnail((768, 768))
    return detail.photo(detail.cut(reduced, area), 448)


# A geometric warning only. A clear score cannot establish visual quality.
_BOX_STEP = 5


def _box_step(a, b):
    """Measure a broad, four-sided dark patch introduced by an adjustment.

    Work on the signed change so a rectangular object already in the scene
    cannot trigger this by itself. Require opposing transitions along both axes.
    """
    if a.size != b.size:
        raise ValueError(proofs.CHANGED)
    if min(a.size) < 8:
        return 0.0
    delta = np.asarray(a.convert("L"), np.float32) - np.asarray(
        b.convert("L"), np.float32
    )

    def opposing(v):
        h, w = v.shape
        stride = max(2, round(0.075 * min(h, w)))
        # A transition must extend over roughly three quarters of the strip.
        # Compare the inner width to avoid letting a corner dominate an edge.
        v = v[:, w // 8 : w - w // 8]
        step = v[stride:] - v[:-stride]
        top = np.percentile(step[: h // 3], 25, axis=1).max()
        bottom = np.percentile(-step[-(h // 3) :], 25, axis=1).max()
        return min(top, bottom)

    return float(max(0, min(opposing(delta), opposing(delta.T))))


def _shared_evidence(images):
    """Check exactly the JPEGs an agent receives, including resampling losses."""
    a, b = (detail.oriented(base64.b64decode(item)) for item in images)
    before, after = hi._reading(a), hi._reading(b)
    gain = _support(a, b)
    reason, _ = hi._guard(before, after, b, [])
    boundary = _box_step(a, b)
    if min(a.size) < 24:
        reason = "tooSmall"
    elif gain < 1.08:
        reason = "weak"
    elif boundary >= _BOX_STEP:
        reason = "visibleBoundary"
    return {
        "size": list(a.size),
        "before": before,
        "after": after,
        "alignedGain": gain,
        "boxStep": boundary,
        "hold": reason,
    }


def _assess(current, trial, area, faces):
    if trial.size != current.size:
        raise ValueError(proofs.CHANGED)
    a, b = (detail.cut(im, area) for im in (current, trial))
    before, after = hi._reading(a), hi._reading(b)
    support = _support(a, b)
    # Compare only face crops. A full 42 MP signed difference tensor
    # otherwise costs hundreds of MB even when there are no faces.
    face = None
    for box in faces:
        delta = ImageChops.difference(detail.cut(current, box), detail.cut(trial, box))
        face = max(face or 0, *(high for _, high in delta.getextrema()))
    spill = brush._spill(current, trial, area)
    reason, _ = hi._guard(before, after, trial, [])
    boundary = _box_step(a, b)
    if face and face > 1:
        reason = "face"
    elif spill > 0:
        reason = "spill"
    elif support < 1.08:
        reason = "weak"
    elif boundary >= _BOX_STEP:
        reason = "visibleBoundary"
    return {
        "after": after,
        "alignedGain": support,
        "boxStep": boundary,
        "faceMax": face,
        "spillPercent": spill,
        "hold": reason,
    }


def _render(engine, frame, pred, source, crop):
    pixels = geometry.apply_geometry(engine._develop_review(frame, pred, source), crop)
    graded = engine._grade(frame, pixels)
    # Bound float scratch for the conversion, including in offline RAW checks.
    out = np.empty(graded.shape, dtype=np.uint8)
    for y in range(0, len(out), 128):
        block = graded[y : y + 128]
        if not np.isfinite(block).all():
            raise ValueError("Unable to measure this preview.")
        out[y : y + 128] = np.rint(np.clip(block, 0, 1) * 255)
    return Image.fromarray(out)


def compare(changes, sid, fid, area, *, check, images=False):
    """One cached, oriented RAW preview at a time, with a bound on peak memory."""
    if not _SLOT.acquire(blocking=False):
        raise ValueError(proofs.BUSY)
    try:
        return _compare(changes, sid, fid, area, check, images)
    finally:
        _SLOT.release()


def _compare(changes, sid, fid, area, check, images):
    from .raw_decode import RAW_SUFFIXES

    e = changes.e
    check()
    stamp = proofs._state(changes, e.db, sid, fid)
    frame, raw, _ = brush._source(changes, sid, fid)
    if (
        frame.get("preview_only")
        or Path(frame["path"]).suffix.lower() not in RAW_SUFFIXES
    ):
        raise ValueError("Choose a locally cached RAW.")
    linear = e._linear(frame, cache_only=True)
    if linear is None or max(linear.shape[:2]) > 2048 or not np.isfinite(linear).all():
        raise ValueError("This photo needs a local RAW preview.")
    pred = e.prediction(fid)
    if not pred:
        raise ValueError(proofs.CHANGED)
    crop = json.loads(raw.get("crop_json") or "{}")

    def render(source):
        check()
        return _render(e, frame, pred, source, crop)

    current = render(linear)
    sample = detail.cut(current, area)
    before = hi._reading(sample)
    result = {
        "before": before,
        "attempts": [],
        "selectedStops": None,
        "applied": False,
        "experimental": True,
        "evidence": {
            "previewSize": list(current.size),
            "fullResolution": "untested",
            "adobe": "untested",
        },
        "note": "Preview-scale contrast only. Do not infer fine texture or print detail. No applicable recipe or XMP. "
        "Aligned gain measures existing edges. No detected face means unknown.",
    }
    if min(sample.size) < 24 or before["median"] < 200:
        result["hold"] = "area"
    elif before["spread"] < 4 or before["texture"] < 0.55:
        result["hold"] = "flat"
    else:
        position = brush._placement(frame, crop, current.size, area)
        located = sight.report(current)
        if "faces" in located["unavailable"]:
            result["hold"] = "vision"
        else:
            faces = [row["area"] for row in located["areas"] if row["kind"] == "face"]
            result["faces"] = len(faces)
            for stops in _STOPS:
                check()
                trial = _confine(
                    current, render(_linear_brush(linear, position, stops)), area
                )
                evidence = _assess(current, trial, area, faces)
                result["attempts"].append(dict(stops=stops, **evidence))
                if not evidence["hold"]:
                    result["selectedStops"] = stops
                    if images:
                        result["_images"] = [
                            _shared_crop(im, area) for im in (current, trial)
                        ]
                        result["evidence"]["sharedCrops"] = _shared_evidence(
                            result["_images"]
                        )
                        result["order"] = ["current", "local simulation"]
                    break
            else:
                result["hold"] = (
                    "visibleBoundary"
                    if any(t["hold"] == "visibleBoundary" for t in result["attempts"])
                    else "noGain"
                )
    check()
    if stamp != proofs._state(changes, e.db, sid, fid):
        raise ValueError(proofs.CHANGED)
    return result
