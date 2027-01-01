"""Deterministic auto-straighten and face-aware smart crop.

Straighten votes Canny edges through a probabilistic Hough transform, then
splits the lines into horizon and vertical-architecture families. The
native correction is clockwise (opposite the measured tilt), clamped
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

from aos_engine.geometry import constrain_level, normalize_recipe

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


def _sky_line(image: np.ndarray) -> tuple[float, float, bool] | None:
    """Measure sky boundaries in upright RGB. Positive tilt falls to the right.

    A backlit person can interrupt the line and waves can be stronger than
    the horizon. Require support in both outer thirds, with calm sky above.
    """
    import cv2

    h, w = image.shape[:2]
    if min(w, h) < 96 or not .4 <= h/w <= 2.5:
        return None
    height = round(360*h/w)
    small = cv2.resize(image, (360, height), interpolation=cv2.INTER_AREA)
    bands = small.astype(np.float32).reshape(height, 45, 8, 3).mean(axis=2)
    light = bands.mean(axis=2)
    sky = cv2.boxFilter(light, -1, (1, 20))
    variation = cv2.boxFilter(abs(light-np.roll(light, 3, axis=0)), -1, (1, 20))
    # In twilight or an underexposed frame the sky may be blue rather
    # than bright. Require the same calm, continuous band in either case.
    blue = cv2.boxFilter(bands[:, :, 2]-bands[:, :, 0], -1, (1, 20))
    sky_like = (sky > 155) | ((sky > 55) & (blue > 45))
    eligible = np.roll((variation < 2.8) & sky_like, 18, axis=0)
    eligible[:30] = False
    eligible[round(.65*height):] = False
    if not eligible[:, :14].any() or not eligible[:, -14:].any():
        return None

    # Evaluate only strips that can support a line, at 0.2 degree steps.
    columns = np.arange(45)
    degrees = np.arange(-6., 6.01, .2)
    shifts = np.rint(np.tan(np.radians(degrees[:, None]))*(columns-22)*8).astype(np.int32)
    best = None
    # Warm sky to cooler water can remain visible after luminance washes out.
    for channel, sigma, minimum in ((light, 1.5, .76), (bands[:, :, 0]-bands[:, :, 2], 4., .81)):
        smooth = cv2.GaussianBlur(channel, (3, 0), sigma)
        span = round(2*sigma)
        drop = np.roll(smooth, span, axis=0)-np.roll(smooth, -span, axis=0)
        peak = cv2.dilate(drop, np.ones((25, 1), np.uint8))
        strength = np.clip((drop-.5)/4, 0, 1) * eligible
        strength *= np.clip(drop/(np.maximum(peak, 0)+.15), 0, 1)**2
        if strength.max(axis=0).mean() < .5:
            continue
        # Keep the search within bounds even at the steepest angle.
        rows = np.arange(20, round(.65*height), dtype=np.int32)
        lines = strength[rows[None, :, None]+shifts[:, None, :], columns]
        ends = np.minimum(lines[:, :, :14].mean(axis=2), lines[:, :, -14:].mean(axis=2))
        score = .55*lines.mean(axis=2)+.45*ends
        k, j = np.unravel_index(score.argmax(), score.shape)
        confidence = float(score[k, j])
        if confidence < minimum or ends[k, j] < .6 or k in (0, len(degrees)-1):
            continue
        # Refine the discrete search by fitting subpixel edge centers.
        offsets = np.arange(-span, span+1)
        centers = rows[j]+shifts[k]
        weight = drop[centers[:, None]+offsets, columns[:, None]].clip(0)
        position = centers+(weight@offsets)/(weight.sum(axis=1)+1e-6)
        valid = lines[k, j] > .4
        slope = np.polyfit(columns[valid]*8, position[valid], 1)[0]
        measured = float(np.degrees(np.arctan(slope)))
        if abs(measured-degrees[k]) > .6 or abs(measured) > 6:
            continue
        if best and abs(best[0]-measured) > .8:
            return None
        if not best:
            best = measured, confidence, channel is light
    return best


def horizon_evidence(image: np.ndarray) -> tuple[float, float] | None:
    """Check the estimated level on a rotated proxy, without resampling the RAW."""
    import cv2

    result = _sky_line(image)
    if result is None:
        return None
    tilt, confidence, luminance_edge = result
    h, w = image.shape[:2]
    proxy = cv2.resize(image, (540, round(540*h/w)), interpolation=cv2.INTER_AREA)
    h, w = proxy.shape[:2]
    # A smaller second step avoids chasing texture in hazy transitions.
    for step in range(2):
        scale = math.cos(math.radians(tilt)) + abs(math.sin(math.radians(tilt)))*max(h/w, w/h)
        matrix = cv2.getRotationMatrix2D((w/2, h/2), tilt, scale)
        level = cv2.warpAffine(proxy, matrix, (w, h), borderMode=cv2.BORDER_REFLECT)
        residual = _sky_line(level)
        if residual is None:
            return None
        error, support, _ = residual
        if abs(error) > (1. if step == 0 else .35):
            return None
        confidence = min(confidence, support)
        if abs(error) < .05:
            break
        tilt += error*(.8 if step == 0 else .5)
    if not luminance_edge:
        # Sunset color can slope across a flat sky. A color transition
        # alone supports only a partial correction, never a large turn.
        tilt = float(np.clip(.5*tilt, -2., 2.))
        confidence *= .65
    return (tilt, confidence) if abs(tilt) <= 6 else None


def _broken_lines(gray, vertical):
    """Find a repeated slope despite interruptions from subjects and foliage."""
    import cv2
    h, w = gray.shape
    segments = cv2.createLineSegmentDetector().detect(gray)[0]
    if segments is None:
        return None
    x, y, u, v = segments.reshape(-1, 4).T
    angle = (np.degrees(np.arctan2(v-y, u-x))+45) % 90 - 45
    length = np.hypot(v-y, u-x)
    groups = []
    for axis in ((True, False) if vertical is None else (vertical,)):
        span = h if axis else w
        position = (x+u)/(2*w) if axis else (y+v)/(2*h)
        keep = ((abs(v-y) > abs(u-x)) == axis) & (length > .045*span) & (abs(angle) < 9)
        if keep.sum() < 3:
            continue
        # Length weighting suppresses tiny edges without letting a single
        # long shelf or frame border decide the direction of gravity.
        a, weight = angle[keep], (length[keep]/span)**1.6
        bins = np.arange(-6., 6.01, .1)
        votes = np.exp(-.5*((bins[:, None]-a)/.45)**2) @ weight
        peak = int(votes.argmax())
        support = abs(a-bins[peak]) < .75
        strength = float(votes[peak]/(weight.sum()+.04))
        extent = length[keep][support].sum()/span
        if (strength < .28 or extent < .65 or support.sum() < 3 or
                np.ptp(position[keep][support]) < .23):
            continue
        groups.append((float(np.average(a[support], weights=weight[support])),
                       strength, float(extent), axis))
    if not groups:
        return None
    if len(groups) == 2:
        if abs(groups[0][0]-groups[1][0]) > .7:
            return None
        return float(np.average([g[0] for g in groups], weights=[g[1] for g in groups])), None
    slope, strength, extent, axis = groups[0]
    if vertical is None and (strength < .56 or extent < 1.05):
        return None
    return slope, axis


def _bright_field_edge(gray: np.ndarray, pale: np.ndarray) -> tuple[float, float] | None:
    """Estimate the base of a distant dark band across a snow-covered field."""
    import cv2

    n = len(gray)
    if pale.mean() < .48 or pale[-n//6:].mean() < .35:
        return None

    def mean_over(values, length):
        return cv2.boxFilter(values.astype(np.float32), -1, (1, length))

    # A smooth bright foreground alone could be a wall. Require bright sky
    # above a dark band, and reject narrow bars such as distant railings.
    smooth = cv2.GaussianBlur(gray, (1, 11), 2.)
    plain = ((mean_over(pale, 29) > .85) &
             (mean_over(abs(gray - np.roll(gray, 3, axis=0)), 29) < 4.))
    sky = mean_over(pale, 29)
    sky[:14] = 0
    sky = cv2.dilate(sky, np.ones((155, 1), np.uint8), anchor=(0, 154))
    rise = np.roll(smooth, -4, axis=0) - np.roll(smooth, 4, axis=0)
    eligible = (np.roll(plain, -20, axis=0) & (np.roll(sky, 27, axis=0) > .65) &
                (np.roll(smooth, -4, axis=0) - np.roll(mean_over(gray, 14), 11, axis=0) > 18))
    peak = cv2.dilate(rise, np.ones((25, 1), np.uint8))
    signal = eligible * np.clip((rise - 8)/28, 0, 1) * np.clip(rise/np.maximum(peak, 1), 0, 1)**1.5
    signal[:max(50, round(.11*n))] = 0
    signal[-38:] = 0
    if signal.max(axis=0).mean() < .5:
        return None
    degrees = np.arange(-6., 6.01, .2)
    columns = np.arange(50)
    xs = (columns - 24.5)*8
    offsets = np.rint(np.tan(np.radians(degrees[:, None])) * xs).astype(int)
    rows = np.arange(32, n-25)
    lines = signal[rows[None, :, None] + offsets[:, None, :], columns]
    ends = np.minimum(lines[:, :, :15].mean(2), lines[:, :, -15:].mean(2))
    scores = .6*lines.mean(2) + .4*ends
    k, j = np.unravel_index(scores.argmax(), scores.shape)
    valid = lines[k, j] > .38
    if scores[k, j] < .55 or ends[k, j] < .55 or valid.sum() < 26:
        return None
    centers = rows[j] + offsets[k]
    delta = np.arange(-5, 6)
    weights = np.maximum(rise[centers[:, None] + delta, columns[:, None]], 0)
    y = centers + weights @ delta / (weights.sum(1) + 1e-6)
    slope = np.polyfit(xs[valid], y[valid], 1)[0]
    angle = float(np.degrees(np.arctan(slope)))
    if abs(angle) > 5.5 or np.std(y[valid] - slope*xs[valid]) > 1.1:
        return None
    return angle, float(scores[k, j])


def _field_roll(image: np.ndarray) -> float | None:
    """Check a white foreground horizon twice, even when a person obscures its center."""
    import cv2

    h, w = image.shape[:2]
    if min(h, w) < 128 or not .45 < h/w < 2.3:
        return None
    height = round(400*h/w)
    rgb = cv2.resize(image, (400, height), interpolation=cv2.INTER_AREA)

    def measure(proxy):
        bands = proxy.astype(np.float32).reshape(height, 50, 8, 3).mean(2)
        light = bands.mean(2)
        return _bright_field_edge(light, (light > 145) & (np.ptp(bands, axis=2) < 36))

    first = measure(rgb)
    if not first or abs(first[0]) < .8:
        return None
    tilt = first[0]
    scale = math.cos(math.radians(tilt)) + abs(math.sin(math.radians(tilt)))*max(h/w, w/h)
    matrix = cv2.getRotationMatrix2D((200, height/2), tilt, scale)
    second = measure(cv2.warpAffine(rgb, matrix, (400, height), borderMode=cv2.BORDER_REFLECT))
    if not second or abs(second[0]) > .35:
        return None
    return round(tilt + .5*second[0], 2)


def verified_roll(image: np.ndarray) -> float | None:
    """Verify a candidate rotation on an independently resampled upright proxy."""
    import cv2
    rgb, _ = _resize_long(_as_rgb_u8(image), 900)
    h, w = rgb.shape[:2]
    if min(h, w) < 128:
        return None
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    field = _field_roll(rgb)
    if field is not None:
        return field
    first = _broken_lines(gray, None)
    if not first or not .55 <= abs(first[0]) <= 4.5:
        return None
    tilt, axis = first
    if axis is not None and abs(tilt) < .9:
        return None
    scale = math.cos(math.radians(tilt)) + abs(math.sin(math.radians(tilt)))*max(h/w, w/h)
    matrix = cv2.getRotationMatrix2D((w/2, h/2), tilt, scale)
    corrected = cv2.warpAffine(gray, matrix, (w, h), borderMode=cv2.BORDER_REFLECT)
    second = _broken_lines(cv2.resize(corrected, None, fx=.83, fy=.83, interpolation=cv2.INTER_AREA), axis)
    if not second or abs(second[0]) > min(.35, .32*abs(tilt)):
        return None
    # Perspective can masquerade as roll on a single axis.
    return round((tilt + .5*second[0]) * (1. if axis is None else .78), 2)


def structural_roll(image: np.ndarray) -> float | None:
    """Estimate Lightroom roll from separated, mutually consistent straight edges.

    A single railing, a shoulder or the two sides of one doorpost do not
    establish camera roll. Require multiple independent positions and
    suppress ambiguous perspective and opposing vanishing lines.
    """
    import cv2
    rgb, _ = _resize_long(_as_rgb_u8(image), 960)
    h, w = rgb.shape[:2]
    if min(h, w) < 96:
        return None
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    segments = cv2.createLineSegmentDetector().detect(gray)[0]
    if segments is None:
        return None
    x, y, u, v = segments.reshape(-1, 4).T
    length = np.hypot(u-x, v-y)
    tilt = (np.degrees(np.arctan2(v-y, u-x)) + 45) % 90 - 45
    vertical = abs(v-y) > abs(u-x)
    votes = []
    for axis, position, span in ((vertical, (x+u)/(2*w), h),
                                 (~vertical, (y+v)/(2*h), w)):
        keep = axis & (length > .105*span) & (abs(tilt) < 9)
        if keep.sum() < 2:
            continue
        # Cap a line's influence and count parallel edges only once per strip.
        strips = {}
        for j in np.argsort(-length):
            if keep[j]:
                strips.setdefault(int(position[j]*16), j)
        ids = list(strips.values())
        center = _weighted_median(tilt[ids].tolist(), length[ids].tolist())
        support = [j for j in ids if abs(tilt[j]-center) <= .48]
        if len(support) < 2 or np.ptp(position[support]) < .18:
            continue
        strength = float(length[support].sum()/span)
        if strength < .45 or strength < .68*float(length[ids].sum()/span):
            continue
        votes.append((float(np.average(tilt[support], weights=length[support])),
                      strength, len(support), float(np.ptp(position[support]))))
    if not votes:
        return None
    if len(votes) == 1:
        angle, strength, count, spread = votes[0]
        if count < 3 or strength < 1.05 or spread < .4:
            return None
    else:
        if abs(votes[0][0]-votes[1][0]) > .65:
            return None
        angle = np.average([a for a, *_ in votes], weights=[s for _, s, *_ in votes])
    return round(float(angle), 2) if abs(angle) <= 5 else None


def level_evidence(rgb, camera_level=None, *, check_background=True):
    """Return a measured Lightroom angle, including credible evidence of zero."""
    from .level import measured_axes, corroborated_edge, interrupted_rows
    if type(camera_level) in (int, float) and abs(camera_level) <= 5:
        return float(camera_level), .92, "camera-level"
    horizon = horizon_evidence(rgb)
    if horizon:
        return *horizon, "measured-horizon"
    tilt = structural_roll(rgb)
    if tilt is not None:
        return tilt, .8, "measured-structure"
    axes = measured_axes(rgb)
    if axes:
        return axes[0], .8, "measured-"+axes[1]
    tilt = verified_roll(rgb)
    if tilt is not None:
        return tilt, .8, "measured-structure"
    tilt = interrupted_rows(rgb)
    if tilt is not None:
        return tilt, .68, "measured-rows"
    tilt = corroborated_edge(rgb)
    if tilt is not None:
        return tilt, .7, "vision-edge"
    if check_background:
        from .portrait_level import portrait_roll
        result = portrait_roll(rgb)
        if result is not None:
            return result[0], .6, result[1]
    return None


def detect_straighten(image: np.ndarray, *, min_confidence: float = STRAIGHTEN_MIN_CONFIDENCE,
                      camera_level=None) -> dict[str, Any]:
    """Horizon / vertical-line straighten. Angle is clockwise, clamped to ±7°."""
    empty = {"angle": 0.0, "confidence": 0.0, "apply": False, "tilt": 0.0, "lines": 0}
    try:
        import cv2
    except Exception:
        return empty
    rgb = _as_rgb_u8(image)
    if min(rgb.shape[:2]) < 8:
        return empty
    small, _scale = _resize_long(rgb, 800)
    evidence = level_evidence(rgb, camera_level)
    if evidence:
        tilt, confidence, source = evidence
        horizon = source == "measured-horizon"
        apply = confidence >= min_confidence and abs(tilt) >= (.1 if horizon else STRAIGHTEN_DEADZONE)
        return dict(angle=round(-tilt, 2) if apply else 0., tilt=round(tilt, 3),
                    confidence=round(confidence, 3), apply=apply, lines=1 if horizon else 3,
                    horizon=horizon, structural=not horizon, source=source)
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
    # High coverage alone can come from a shoulder or a sloped beach.
    # Do not let disagreeing axes vote for an invented middle angle.
    if len(families) == 2 and abs(families[0][0]-families[1][0]) > 2:
        confidence *= .4
    if spread > 2 or kept_length < .55*min(height, width):
        confidence *= .5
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
        # Imported and personal edits use counterclockwise XMP angles.
        direction = -1 if current.get("lightroom_angle") else 1
        current["angle"] = direction * float(straighten.get("angle") or 0)
        if not current["crop"] and not current["spots"]:
            constrain_level(current)
        current["user"] = True
    return normalize_recipe(current)


def recipe_with_crop(recipe: dict | None, crop: dict) -> dict[str, Any]:
    current = normalize_recipe(recipe)
    current["aspect"] = "free"
    current["crop"] = crop.get("crop") if isinstance(crop.get("crop"), dict) else crop
    current["user"] = True
    return normalize_recipe(current)
