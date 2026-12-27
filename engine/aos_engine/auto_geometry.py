"""Deterministic auto-straighten and face-aware smart crop.

Straighten votes Canny edges through a probabilistic Hough transform, then
splits the lines into horizon and vertical-architecture families. The
correction is the Lightroom CropAngle (opposite the measured tilt), clamped
to ±7°. Low-confidence or near-level frames stay at 0° so a clean shot is
never tilted.

Smart crop uses YuNet (or the existing face cascade) boxes, expands each
box for hair and chin, and places a preset window so those boxes stay
inside with balanced headroom. No faces falls back to a centered aspect
crop. Numpy, OpenCV, and the MIT YuNet weights only.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

import numpy as np

from aos_engine.geometry import normalize_recipe

STRAIGHTEN_LIMIT = 7.0
STRAIGHTEN_MIN_CONFIDENCE = 0.42
STRAIGHTEN_DEADZONE = 0.35
CROP_PRESETS = ("rule-of-thirds", "headshot", "4:5", "3:2", "1:1")
_PRESET_ASPECT = {
    "rule-of-thirds": None,
    "headshot": (4.0, 5.0),
    "4:5": (4.0, 5.0),
    "3:2": (3.0, 2.0),
    "1:1": (1.0, 1.0),
}


def _finite(value: float, fallback: float = 0.0) -> float:
    number = float(value)
    if not math.isfinite(number):
        return fallback
    return number


def _as_rgb_u8(image: np.ndarray) -> np.ndarray:
    array = np.asarray(image)
    if array.size == 0:
        return np.zeros((1, 1, 3), dtype=np.uint8)
    if array.ndim == 2:
        array = np.stack([array, array, array], axis=-1)
    if array.shape[-1] == 4:
        array = array[..., :3]
    work = np.nan_to_num(array.astype(np.float32), nan=0.0, posinf=1.0, neginf=0.0)
    if work.dtype != np.uint8:
        peak = float(np.max(work)) if work.size else 0.0
        if peak <= 1.5:
            work = np.clip(work, 0.0, 1.0) * 255.0
        else:
            work = np.clip(work, 0.0, 255.0)
    return np.ascontiguousarray(work.astype(np.uint8))


def _resize_long(image: np.ndarray, long_side: int = 800) -> tuple[np.ndarray, float]:
    height, width = image.shape[:2]
    longest = max(height, width, 1)
    if longest <= long_side:
        return image, 1.0
    scale = long_side / float(longest)
    import cv2

    resized = cv2.resize(image, (max(1, int(round(width * scale))), max(1, int(round(height * scale)))), interpolation=cv2.INTER_AREA)
    return resized, scale


def _line_angle(x1: float, y1: float, x2: float, y2: float) -> float:
    angle = math.degrees(math.atan2(y2 - y1, x2 - x1))
    while angle <= -90.0:
        angle += 180.0
    while angle > 90.0:
        angle -= 180.0
    return angle


def _weighted_median(values: list[float], weights: list[float]) -> float:
    if not values:
        return 0.0
    order = np.argsort(np.asarray(values, dtype=np.float64))
    sorted_values = np.asarray(values, dtype=np.float64)[order]
    sorted_weights = np.asarray(weights, dtype=np.float64)[order]
    cutoff = 0.5 * float(sorted_weights.sum())
    running = 0.0
    for value, weight in zip(sorted_values, sorted_weights):
        running += float(weight)
        if running >= cutoff:
            return float(value)
    return float(sorted_values[-1])


def detect_straighten(image: np.ndarray, *, min_confidence: float = STRAIGHTEN_MIN_CONFIDENCE) -> dict[str, Any]:
    """Horizon / vertical-line straighten. Angle is CropAngle, clamped to ±7°."""
    empty = {"angle": 0.0, "confidence": 0.0, "apply": False, "tilt": 0.0, "lines": 0}
    try:
        import cv2
    except Exception:
        return empty
    rgb = _as_rgb_u8(image)
    if min(rgb.shape[:2]) < 8:
        return empty
    small, _scale = _resize_long(rgb, 800)
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(gray, 50, 150)
    height, width = gray.shape
    min_length = max(18, int(round(min(height, width) * 0.12)))
    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180.0,
        threshold=max(28, min_length // 2),
        minLineLength=min_length,
        maxLineGap=max(8, min_length // 4),
    )
    if lines is None or len(lines) == 0:
        return empty

    horizontal: list[float] = []
    horizontal_w: list[float] = []
    vertical: list[float] = []
    vertical_w: list[float] = []
    total_length = 0.0
    kept_length = 0.0
    for item in lines[:, 0]:
        x1, y1, x2, y2 = (float(v) for v in item)
        length = math.hypot(x2 - x1, y2 - y1)
        if length < min_length:
            continue
        total_length += length
        angle = _line_angle(x1, y1, x2, y2)
        if abs(angle) <= 22.0:
            horizontal.append(angle)
            horizontal_w.append(length)
            kept_length += length
        elif abs(abs(angle) - 90.0) <= 22.0:
            tilt = angle - 90.0 if angle > 0 else angle + 90.0
            vertical.append(tilt)
            vertical_w.append(length)
            kept_length += length

    families: list[tuple[float, float, float]] = []
    if horizontal:
        tilt = _weighted_median(horizontal, horizontal_w)
        spread = float(np.average(np.abs(np.asarray(horizontal) - tilt), weights=np.asarray(horizontal_w)))
        families.append((tilt, float(sum(horizontal_w)), spread))
    if vertical:
        tilt = _weighted_median(vertical, vertical_w)
        spread = float(np.average(np.abs(np.asarray(vertical) - tilt), weights=np.asarray(vertical_w)))
        families.append((tilt, float(sum(vertical_w)), spread))
    if not families:
        return {**empty, "lines": int(len(lines))}

    weight_sum = sum(item[1] for item in families) or 1.0
    tilt = sum(item[0] * item[1] for item in families) / weight_sum
    spread = sum(item[2] * item[1] for item in families) / weight_sum
    coverage = kept_length / max(total_length, 1e-6)
    agreement = 1.0 / (1.0 + spread)
    confidence = float(np.clip(0.55 * coverage + 0.45 * agreement, 0.0, 1.0))
    tilt = _finite(tilt)
    crop_angle = float(np.clip(-tilt, -STRAIGHTEN_LIMIT, STRAIGHTEN_LIMIT))
    apply = confidence >= float(min_confidence) and abs(crop_angle) >= STRAIGHTEN_DEADZONE
    if not apply:
        crop_angle = 0.0
    return {
        "angle": round(crop_angle, 2),
        "confidence": round(confidence, 3),
        "apply": bool(apply),
        "tilt": round(tilt, 3),
        "lines": int(len(lines)),
    }


def _face_boxes(faces: Iterable[Any] | None, width: int, height: int) -> list[tuple[float, float, float, float]]:
    boxes = []
    for face in faces or []:
        bbox = face.bbox if hasattr(face, "bbox") else (face.get("bbox") if isinstance(face, dict) else None)
        if not bbox or len(bbox) < 4:
            continue
        x, y, w, h = (float(v) for v in bbox[:4])
        if max(x, y, w, h) > 1.5:
            x, y, w, h = x / max(width, 1), y / max(height, 1), w / max(width, 1), h / max(height, 1)
        if w <= 0 or h <= 0:
            continue
        boxes.append((x, y, w, h))
    return boxes


def detect_crop_faces(image: np.ndarray) -> list[dict[str, Any]]:
    """YuNet-first face boxes as normalized dicts. Empty list when none."""
    from aos_engine.faces import detect_faces

    rgb = _as_rgb_u8(image)
    found = detect_faces(rgb)
    if not found:
        return []
    return [{"bbox": list(face.bbox), "main": bool(face.main)} for face in found]


def _expand_head(box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    x, y, w, h = box
    top = 0.38 * h
    chin = 0.20 * h
    side = 0.14 * w
    left = max(0.0, x - side)
    top_y = max(0.0, y - top)
    right = min(1.0, x + w + side)
    bottom = min(1.0, y + h + chin)
    return left, top_y, max(0.01, right - left), max(0.01, bottom - top_y)


def _union(boxes: list[tuple[float, float, float, float]]) -> tuple[float, float, float, float]:
    left = min(box[0] for box in boxes)
    top = min(box[1] for box in boxes)
    right = max(box[0] + box[2] for box in boxes)
    bottom = max(box[1] + box[3] for box in boxes)
    return left, top, right - left, bottom - top


def _fit_aspect(width: int, height: int, aspect: tuple[float, float] | None, portrait_frame: bool) -> tuple[float, float]:
    if aspect is None:
        return float(width), float(height)
    aw, ah = aspect
    if portrait_frame and aw > ah:
        aw, ah = ah, aw
    target = aw / ah
    current = width / max(height, 1)
    if current > target:
        crop_h = float(height)
        crop_w = crop_h * target
    else:
        crop_w = float(width)
        crop_h = crop_w / target
    return max(1.0, crop_w), max(1.0, crop_h)


def _clamp_window(left: float, top: float, crop_w: float, crop_h: float, width: int, height: int) -> tuple[float, float, float, float]:
    crop_w = min(float(width), max(1.0, crop_w))
    crop_h = min(float(height), max(1.0, crop_h))
    left = min(max(0.0, left), float(width) - crop_w)
    top = min(max(0.0, top), float(height) - crop_h)
    return left, top, left + crop_w, top + crop_h


def smart_crop(
    image: np.ndarray,
    *,
    preset: str = "rule-of-thirds",
    faces: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Face-aware crop box in 0..1 fractions. Heads and chins stay inside."""
    rgb = _as_rgb_u8(image)
    height, width = rgb.shape[:2]
    name = str(preset or "rule-of-thirds")
    if name not in CROP_PRESETS:
        name = "rule-of-thirds"
    if faces is None:
        faces = detect_crop_faces(rgb)
    boxes = [_expand_head(box) for box in _face_boxes(faces, width, height)]
    aspect = _PRESET_ASPECT[name]
    portrait_frame = height > width
    crop_w, crop_h = _fit_aspect(width, height, aspect, portrait_frame)
    if name == "headshot":
        crop_w *= 0.86
        crop_h *= 0.86
        crop_w, crop_h = min(crop_w, float(width)), min(crop_h, float(height))

    if not boxes:
        left = (width - crop_w) / 2.0
        top = (height - crop_h) / 2.0
        x0, y0, x1, y1 = _clamp_window(left, top, crop_w, crop_h, width, height)
        return _crop_result(name, x0, y0, x1, y1, width, height, faces=0, kept=True)

    subject = _union(boxes)
    sx, sy, sw, sh = subject
    sub_l, sub_t = sx * width, sy * height
    sub_r, sub_b = (sx + sw) * width, (sy + sh) * height
    sub_cx = 0.5 * (sub_l + sub_r)
    # Grow the window until the expanded heads fit, without leaving the frame.
    need_w = max(crop_w, (sub_r - sub_l) * 1.04)
    need_h = max(crop_h, (sub_b - sub_t) * 1.08)
    if aspect is not None:
        aw, ah = aspect
        if portrait_frame and aw > ah:
            aw, ah = ah, aw
        target = aw / max(ah, 1e-6)
        if need_w / max(need_h, 1e-6) > target:
            need_h = need_w / target
        else:
            need_w = need_h * target
    crop_w = min(float(width), need_w)
    crop_h = min(float(height), need_h)

    headroom = 0.10 if name == "headshot" else 0.12
    top = sub_t - headroom * crop_h
    if name == "rule-of-thirds":
        # Eyes sit near the upper third. Face center is a stable stand-in.
        eye_y = sub_t + 0.38 * (sub_b - sub_t)
        top = eye_y - crop_h / 3.0
        left = sub_cx - crop_w / 2.0
        # Prefer the nearer vertical third when the subject is off-center.
        if sub_cx < width * 0.42:
            left = sub_cx - crop_w / 3.0
        elif sub_cx > width * 0.58:
            left = sub_cx - 2.0 * crop_w / 3.0
    else:
        left = sub_cx - crop_w / 2.0

    x0, y0, x1, y1 = _clamp_window(left, top, crop_w, crop_h, width, height)
    # If clamping cut a head, slide the window back over the subject.
    if sub_l < x0:
        x0, y0, x1, y1 = _clamp_window(sub_l, y0, crop_w, crop_h, width, height)
    if sub_r > x1:
        x0, y0, x1, y1 = _clamp_window(sub_r - crop_w, y0, crop_w, crop_h, width, height)
    if sub_t < y0:
        x0, y0, x1, y1 = _clamp_window(x0, sub_t, crop_w, crop_h, width, height)
    if sub_b > y1:
        x0, y0, x1, y1 = _clamp_window(x0, sub_b - crop_h, crop_w, crop_h, width, height)
    kept = sub_l >= x0 - 0.5 and sub_t >= y0 - 0.5 and sub_r <= x1 + 0.5 and sub_b <= y1 + 0.5
    return _crop_result(name, x0, y0, x1, y1, width, height, faces=len(boxes), kept=kept)


def _crop_result(preset: str, x0: float, y0: float, x1: float, y1: float, width: int, height: int, *, faces: int, kept: bool) -> dict[str, Any]:
    crop = {
        "left": round(float(x0) / max(width, 1), 6),
        "top": round(float(y0) / max(height, 1), 6),
        "right": round(float(x1) / max(width, 1), 6),
        "bottom": round(float(y1) / max(height, 1), 6),
    }
    recipe = normalize_recipe({"aspect": "free", "crop": crop, "user": True})
    return {
        "preset": preset,
        "crop": recipe["crop"],
        "recipe": recipe,
        "faces": int(faces),
        "heads_kept": bool(kept),
        "aspect": preset,
    }


def recipe_with_straighten(recipe: dict | None, straighten: dict) -> dict[str, Any]:
    current = normalize_recipe(recipe)
    if straighten.get("apply"):
        current["angle"] = float(straighten.get("angle") or 0)
        if not current["crop"] and not current["spots"]:
            current["constrain"] = True
        current["user"] = True
    return normalize_recipe(current)


def recipe_with_crop(recipe: dict | None, crop: dict) -> dict[str, Any]:
    current = normalize_recipe(recipe)
    current["aspect"] = "free"
    current["crop"] = crop.get("crop") if isinstance(crop.get("crop"), dict) else crop
    current["user"] = True
    return normalize_recipe(current)
