"""Recover roll from nearby Lightroom edits of the same scene, within one shoot."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime
from functools import lru_cache
import math
from pathlib import Path

import cv2
import numpy as np


def _features(rgb):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    if min(h, w) < 300 or not .5 <= h / w <= 2:
        return None
    scale = 720 / max(h, w)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    points, desc = cv2.SIFT_create(nfeatures=1200, contrastThreshold=.018).detectAndCompute(gray, None)
    if desc is None or len(points) < 20:
        return None
    return np.array([p.pt for p in points]), desc, np.array(gray.shape[::-1])


def _relative_turn(target, anchor):
    """Match anchor to target. In image coordinates clockwise drift increases CropAngle."""
    if target is None or anchor is None:
        return None
    t, td, dims = target
    a, ad, shape = anchor
    if np.any(shape != dims):
        return None
    pairs = cv2.BFMatcher().knnMatch(ad, td, k=2)
    matches = [u for u, v in pairs if u.distance < .74 * v.distance]
    if len(matches) < 20:
        return None
    src = a[[u.queryIdx for u in matches]]
    dst = t[[u.trainIdx for u in matches]]
    fit, mask = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=2.6, maxIters=800)
    if fit is None or not .85 <= math.hypot(*fit[:, 0]) <= 1.18:
        return None
    inside = mask.ravel() > 0
    if inside.sum() < 20 or inside.mean() < .4:
        return None
    src, dst = src[inside], dst[inside]
    pos = dst / dims
    # Reject matches confined to a face or a central moving subject.
    if np.ptp(pos, axis=0).max() < .4 or (np.max(abs(pos - .5), axis=1) > .31).sum() < 5:
        return None
    # Check the fitted turn on long baselines. Limit pairwise work for dense foliage.
    src, dst = src[:160], dst[:160]
    i, j = np.triu_indices(len(src), 1)
    far = np.linalg.norm(src[i] - src[j], axis=1) > 160
    if far.sum() < 8:
        return None
    i, j = i[far], j[far]

    def bearing(points):
        x, y = (points[i] - points[j]).T
        return np.degrees(np.arctan2(y, x))

    turns = (bearing(dst) - bearing(src) + 180) % 360 - 180
    angle = float(np.median(turns))
    fitted = math.degrees(math.atan2(fit[1, 0], fit[0, 0]))
    if abs(angle) > 5 or abs(angle - fitted) > .3 or np.median(abs(turns - angle)) > .3:
        return None
    return angle


def _time(frame):
    try:
        value = datetime.fromisoformat(frame["captured_at"])
        return (value - datetime(2000, 1, 1, tzinfo=value.tzinfo)).total_seconds()
    except (TypeError, ValueError, KeyError):
        return None


def _source_angle(frame):
    inbound = frame.get("inbound_json") or {}
    recipe = inbound.get("recipe") or {}
    if any(recipe.get(k) for k in ("rotation", "flip_h", "flip_v")):
        return None
    crop = inbound.get("crop_sliders") or {}
    angle = crop.get("CropAngle", crop.get("StraightenAngle"))
    if type(angle) in (int, float) and .1 <= abs(angle) <= 5:
        return angle
    return None


def _camera(frame):
    return frame.get("shoot_id"), frame.get("camera"), frame.get("body_key"), frame.get("orientation")


def scene_lookup(frames):
    """Make a bounded lookup per edit job. Never propagate model outputs or read adjacent files."""
    groups = defaultdict(list)
    for index, frame in enumerate(frames):
        angle = _source_angle(frame)
        if angle is not None and frame.get("preview_path") and frame.get("camera"):
            stamp = _time(frame)
            if stamp is not None:
                groups[_camera(frame)].append((stamp, index, angle))
    for items in groups.values():
        items.sort()

    @lru_cache(maxsize=12)
    def features(path):
        from .raw_decode import load_display_image
        try:
            return _features(np.asarray(load_display_image(Path(path)).convert("RGB")))
        except (OSError, ValueError, cv2.error):
            return None

    def lookup(frame, display):
        items = groups.get(_camera(frame))
        if not items or frame.get("inbound_json"):
            return None
        stamp = _time(frame)
        if stamp is None:
            return None
        lo = bisect_left(items, (stamp - 90,))
        hi = bisect_right(items, (stamp + 90, len(frames)))
        if lo == hi:
            return None
        target = _features(display)
        if target is None:
            return None
        votes = []
        for _, index, angle in sorted(items[lo:hi], key=lambda row: abs(row[0] - stamp))[:6]:
            other = frames[index]
            if other["id"] == frame["id"] or other["preview_path"] == frame.get("preview_path"):
                continue
            delta = _relative_turn(target, features(other["preview_path"]))
            if delta is not None:
                votes.append(angle + delta)
        if not votes or np.ptp(votes) > 1.3:
            return None
        center = float(np.median(votes))
        if .55 <= abs(center) <= 3.5:
            return round(float(np.clip(.7 * center, -1.5, 1.5)), 2)
        return None

    return lookup
