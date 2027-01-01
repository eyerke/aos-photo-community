"""Additional local evidence for Studio's render review, separate from culling and profiles."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

from . import faces, portrait_regions

_MAX_SIDE = 1440
_PARTS = ("leftEye", "rightEye", "nose", "outerLips", "faceContour")


@dataclass
class Outline:
    box: tuple[float, float, float, float]
    quality: float
    yaw: float
    roll: float
    parts: dict[str, np.ndarray]


@lru_cache(maxsize=1)
def _request():
    objc, _, _, _ = portrait_regions._vision()
    request = objc.lookUpClass("VNDetectFaceLandmarksRequest")
    # Quartz-only builds load Vision at runtime. This selector returns pointCount
    # CGPoints owned by the region. Copy just that many inside the autorelease pool.
    objc.registerMetaDataForSelector(
        b"VNFaceLandmarkRegion2D",
        b"pointsInImageOfSize:",
        {"retval": {"c_array_of_variable_length": True}},
    )
    return request


def _observe(rgb):
    objc, q, handler, _ = portrait_regions._vision()
    h, w = rgb.shape[:2]
    result = []
    with objc.autorelease_pool():
        request = _request().alloc().init()
        data = cv2.cvtColor(rgb, cv2.COLOR_RGB2RGBA).tobytes()
        image = q.CIImage.imageWithBitmapData_bytesPerRow_size_format_colorSpace_(
            q.NSData.dataWithBytes_length_(data, len(data)),
            w * 4,
            (w, h),
            q.kCIFormatRGBA8,
            q.CGColorSpaceCreateDeviceRGB(),
        )
        run = handler.alloc().initWithCIImage_options_(image, {})
        if not run.performRequests_error_([request], objc.NULL):
            return []
        for face in request.results() or ():
            marks = face.landmarks()
            b = face.boundingBox()
            if not marks or min(b.size.width * w, b.size.height * h) < 24:
                continue
            box = (
                b.origin.x,
                1 - b.origin.y - b.size.height,
                b.size.width,
                b.size.height,
            )
            parts = {}
            for key in _PARTS:
                region = getattr(marks, key)()
                if region is None or not 4 <= region.pointCount() <= 128:
                    break
                points = region.pointsInImageOfSize_((w, h))
                if points is None:
                    break
                parts[key] = np.array(
                    [(p.x, h - p.y) for p in points[: region.pointCount()]]
                )
            if len(parts) == len(_PARTS):
                result.append(
                    Outline(
                        box,
                        float(marks.confidence()),
                        float(np.degrees(face.yaw() or 0)),
                        float(np.degrees(face.roll() or 0)),
                        parts,
                    )
                )
    return result


def _overlap(a, b):
    x, y, w, h = a
    u, v, s, t = b
    area = max(0, min(x + w, u + s) - max(x, u)) * max(0, min(y + h, v + t) - max(y, v))
    return area / max(w * h, s * t, 1e-9)


def _cheek(outline, gray, matte):
    """Search below a measured eye, clear of the nose, lips and jaw. Never target a color."""
    h, w = gray.shape
    x, y, fw, fh = np.array(outline.box) * [w, h, w, h]
    size = min(fw, fh)
    parts = outline.parts
    if (
        size < 50
        or abs(outline.yaw) > 50
        or abs(outline.roll) > 35
        or outline.quality < 0.80
        or any(not np.isfinite(p).all() for p in parts.values())
    ):
        return None
    eyes = np.array([parts[k].mean(axis=0) for k in _PARTS[:2]])
    eyes = eyes[np.argsort(eyes[:, 0])]
    span = eyes[1] - eyes[0]
    distance = np.linalg.norm(span)
    if not 0.26 * fw <= distance <= 0.56 * fw or abs(span[1]) > 0.58 * distance:
        return None
    across = span / distance
    down = np.array([-across[1], across[0]])
    middle = eyes.mean(axis=0)
    gap = (parts["outerLips"].mean(axis=0) - middle) @ down
    if not 0.26 * fh <= gap <= 0.57 * fh:
        return None

    # Rasterize within this face only. Erode once by the entire sample footprint
    # plus a margin so even the corners stay off eyes, nose, lips and silhouette.
    l, t = max(0, int(x)), max(0, int(y))
    r, b = min(w, int(x + fw)), min(h, int(y + fh))
    side = max(9, int(size * 0.067) * 2 + 1)
    if min(r - l, b - t) < side * 4:
        return None
    allowed = np.zeros((b - t, r - l), np.uint8)
    for key in reversed(_PARTS):
        points = parts[key] - [l, t]
        if np.abs(points).max() > 2 * max(fw, fh):
            return None
        cv2.fillConvexPoly(
            allowed,
            cv2.convexHull(np.rint(points).astype(np.int32)),
            int(key == "faceContour"),
        )
    allowed[matte[t:b, l:r] < 0.80] = 0
    kernel = side + 2 * max(1, round(0.025 * size))
    valid = cv2.erode(
        allowed,
        np.ones((kernel, kernel), np.uint8),
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    yy, xx = np.nonzero(valid)
    if not len(xx):
        return None
    coords = np.column_stack((xx + l, yy + t))
    pos = coords - middle
    v = pos @ down / gap
    horizontal = np.abs(pos @ across)
    # Favor the more exposed cheek on a turned head. Stay below the eyes and
    # above the smile. A textured patch may be hair, glasses or a shadow edge.
    cost = ((v - 0.58) * gap) ** 2 + (horizontal - (distance / 2 + 0.045 * fw)) ** 2
    choices = np.flatnonzero(
        (v >= 0.45)
        & (v <= 0.68)
        & (horizontal >= 0.15 * fw)
        & (horizontal <= 0.36 * fw)
        & (cost < (0.145 * size) ** 2)
    )
    if not len(choices):
        return None
    roi = gray[t:b, l:r].astype(np.float32)

    def average(a):
        return cv2.blur(a, (side, side))[yy[choices], xx[choices]]

    variance = np.maximum(0, average(roi**2) - average(roi) ** 2)
    # A narrow glasses rim or a few strands of hair can cross an otherwise
    # even patch. Prefer smooth gradients, including in shade. Take no sample
    # if every position has strong local edges.
    contrast = cv2.morphologyEx(roi, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    crossings = average((contrast >= 44).astype(np.float32))
    # A softly focused rim can be several pixels wide and pass the sharp-edge
    # check. Closing at the sample scale detects the dark line between its sides.
    span = max(7, side // 2 | 1)
    smoothed = cv2.GaussianBlur(roi, (5, 5), 0.8)
    dips = cv2.morphologyEx(
        smoothed, cv2.MORPH_BLACKHAT, np.ones((span, span), np.uint8)
    )
    lines = average((dips > 18).astype(np.float32))
    score = np.where(
        (variance < 27**2) & (crossings < 0.025) & (lines < 0.04),
        cost[choices] / size**2 + variance / 60000 + average(contrast**2) / 200000,
        np.inf,
    )
    if not np.isfinite(score).any():
        return None
    cx, cy = coords[choices[np.argmin(score)]]
    left, top = int(cx) - side // 2, int(cy) - side // 2
    return {
        "left": left / w,
        "top": top / h,
        "right": (left + side) / w,
        "bottom": (top + side) / h,
    }


def _usable(f):
    return (
        np.isfinite((*f.box, f.yaw, f.roll, f.quality)).all()
        and min(f.box[2:]) > 0
        and abs(f.roll) < 70
        and f.quality >= 0.70
    )


def _close_up(rgb, box):
    """Recheck a missed YuNet candidate with Vision on a crop including the torso."""
    h, w = rgb.shape[:2]
    x, y, fw, fh = np.array(box) * [w, h, w, h]
    edge = min(h, w, int(max(184, 7 * max(fw, fh))))
    left = int(np.clip(x + 0.5 * fw - 0.5 * edge, 0, w - edge))
    top = int(np.clip(y + fh - 0.35 * edge, 0, h - edge))
    view = rgb[top : top + edge, left : left + edge].copy()
    matches = []
    for f in _observe(view):
        if not _usable(f) or f.quality < 0.78 or abs(f.roll) > 35:
            continue
        l, t, bw, bh = f.box
        rect = (
            (left + l * edge) / w,
            (top + t * edge) / h,
            bw * edge / w,
            bh * edge / h,
        )
        if (
            min(l, t, 1 - l - bw, 1 - t - bh) >= 0
            and min(bw, bh) * edge >= 24
            and _overlap(rect, box) >= 0.47
        ):
            matches.append((f, rect))
    if len(matches) != 1:
        return None
    f, rect = matches[0]
    support = portrait_regions.person_matte(view)
    l, t, bw, bh = f.box
    inside = support[
        int(edge * t) : int(edge * (t + bh)), int(edge * l) : int(edge * (l + bw))
    ]
    if (
        support.shape != (edge, edge)
        or not inside.size
        or not np.isfinite(inside).all()
        or inside.min() < 0
        or inside.max() > 1.0001
        or inside.mean() < 0.65
    ):
        return None
    patch = _cheek(f, cv2.cvtColor(view, cv2.COLOR_RGB2GRAY), support)
    if patch:
        patch = {
            key: (left + v * edge) / w
            if key in ("left", "right")
            else (top + v * edge) / h
            for key, v in patch.items()
        }
    return rect, patch


def _missed(rgb, seen, limit):
    """At most three independent crop checks, only for scenes with evidence of people."""
    h, w = rgb.shape[:2]
    found = faces._yunet_faces(rgb) or []
    attempts = 0
    for other in sorted(found, key=lambda f: -f.bbox[2] * f.bbox[3]):
        if attempts >= 3 or len(seen) >= limit:
            break
        x, y, fw, fh = other.bbox
        if (
            not np.isfinite(other.bbox).all()
            or min(fw * w, fh * h) < 24
            or min(x, y, 1 - x - fw, 1 - y - fh) < 0
            or abs(other.roll) > 55
            or any(_overlap(other.bbox, b) > 0.15 for b in seen)
        ):
            continue
        attempts += 1
        match = _close_up(rgb, other.bbox)
        if match and all(_overlap(match[0], b) < 0.15 for b in seen):
            seen.append(match[0])
            yield match


def refine(image, matte, accepted, tags, *, limit):
    """Match by geometry on this one upright image. No cross-frame identity or history."""
    if (
        matte is None
        or max(image.size) <= max(matte.shape)
        or not accepted
        and "people" not in tags
    ):
        return {}, []
    detail = image.copy()
    detail.thumbnail((_MAX_SIDE, _MAX_SIDE), Image.Resampling.LANCZOS)
    rgb = np.array(detail.convert("RGB"))
    h, w = rgb.shape[:2]
    patches = {}
    if accepted:
        outlines = [f for f in _observe(rgb) if _usable(f)]
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        support = cv2.resize(matte, (w, h), interpolation=cv2.INTER_LINEAR)
        for f in sorted(outlines, key=lambda f: (-f.box[2] * f.box[3], f.box[0]))[
            : limit * 2
        ]:
            ratios = {i: _overlap(f.box, box) for i, box in accepted.items()}
            i = max(ratios, key=ratios.get)
            if ratios[i] < 0.55:
                continue
            if sum(r > 0.30 for r in ratios.values()) > 1 or i in patches:
                patches[i] = None
                continue
            region = _cheek(f, gray, support)
            # A shifted detection must not move the sample outside its parent face.
            x, y, fw, fh = accepted[i]
            if region and not (
                region["left"] >= x
                and region["right"] <= x + fw
                and region["top"] >= y
                and region["bottom"] <= y + fh
            ):
                region = None
            patches[i] = region
    extras = []
    if "people" in tags and len(accepted) < limit:
        extras = list(_missed(rgb, list(accepted.values()), limit))
    return patches, extras
