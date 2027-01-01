"""Suggest an editable master curve from the RAW's embedded JPEG, on request."""
from __future__ import annotations

import base64
import io
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from aos_engine.pipeline import apply_develop
from aos_engine.raw_decode import RAW_SUFFIXES, _resize_linear, orient_image, render_camera
from aos_engine.sony_white import render_values
from aos_photo.color_grading import rgb_to_jpeg_bytes
from aos_photo.curves import CURVE_NAMES, apply_tone_curves

MASTER = "ToneCurvePV2012"


def _gray(rgb):
    return rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)


def _grid(rgb):
    return cv2.resize(rgb, (64, 44), interpolation=cv2.INTER_AREA)


def fit_curve(base, reference, curves):
    """Match midtone percentiles, then test spatial agreement on both halves."""
    original = apply_tone_curves(base, curves)
    target = _grid(reference)
    baseline = _grid(original)
    x, y = _gray(_grid(base)), _gray(target)
    if min(x.std(), y.std()) < .035 or np.corrcoef(x.ravel(), y.ravel())[0, 1] < .72:
        return None
    knots = [2, 10, 25, 40, 55, 70, 85, 95, 99]
    points = [[0, 0]]
    for a, b in zip(np.percentile(x, knots), np.percentile(y, knots)):
        code = round(float(a) * 255)
        if code < points[-1][0] + 10 or code > 245:
            continue
        # Limit movement and keep both endpoints fixed. Never reverse contrast.
        limit = min(44, code * .8, (255 - code) * .8)
        value = round(code + float(np.clip(255 * (b - a), -limit, limit)))
        points.append([code, max(points[-1][1] + 1, min(254, value))])
    points.append([255, 255])
    proposed = apply_tone_curves(base, {**curves, MASTER: points})
    goal = cv2.cvtColor(target, cv2.COLOR_RGB2LAB)

    def error(grid):
        return np.linalg.norm(cv2.cvtColor(grid, cv2.COLOR_RGB2LAB) - goal, axis=2)

    before, after = error(baseline), error(_grid(proposed))
    if (np.median(after) + 1 >= np.median(before)
            or np.percentile(after, 90) > np.percentile(before, 90) + .5
            or any(after[part].mean() > before[part].mean() for part in (slice(None, 22), slice(22, None)))
            or (proposed.max(axis=2) >= .998).mean() > (original.max(axis=2) >= .998).mean() + .01):
        return None
    return points, original, proposed


def suggest(engine, frame, pred, curves):
    path = Path(frame["path"])
    if frame.get("preview_only") or path.suffix.lower() not in RAW_SUFFIXES or not path.is_file():
        return None
    import rawpy

    try:
        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
        if thumb.format != rawpy.ThumbFormat.JPEG:
            return None
        with Image.open(io.BytesIO(thumb.data)) as jpg:
            jpg.thumbnail((640, 640))
            reference = orient_image(jpg.convert("RGB"), frame.get("orientation") or 1)
            reference = np.asarray(reference, dtype=np.float32) / 255
    except (OSError, ValueError, rawpy.LibRawError, Image.DecompressionBombError):
        return None
    linear = engine.edit_linear(frame)
    if linear is None:
        return None
    values = render_values(frame["id"], [v for v in pred["sliders"] if v["name"] not in CURVE_NAMES])
    base = apply_develop(_resize_linear(linear, 640), values, frame.get("as_shot_temp") or 5500,
                         frame.get("as_shot_tint") or 0, camera=render_camera(frame))
    outcome = fit_curve(base, reference, curves)
    if outcome is None:
        return None
    points, original, proposed = outcome

    def preview(pixels):
        return base64.b64encode(rgb_to_jpeg_bytes(pixels)).decode("ascii")

    return {"points": points, "current": preview(original), "suggested": preview(proposed)}
