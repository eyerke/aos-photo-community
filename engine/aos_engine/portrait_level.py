"""Last-resort roll evidence for portraits with weak or interrupted backgrounds."""
import math
import sys

import cv2
import numpy as np

from .level import _vision_angle


def _seams(gray):
    """Track a soft light/dark band across the outer thirds of a studio wall.

    The middle is often entirely covered by a subject. Score both ends,
    then refit the cross-section at subpixel precision. Ignore noisy texture.
    """
    height = len(gray)
    blur = cv2.GaussianBlur(gray, (5, 5), 1.25)
    signal = blur - cv2.GaussianBlur(blur, (1, 19), 4)
    quiet = cv2.blur(abs(gray - blur), (13, 13)) < 1.8
    if quiet.mean() < .35:
        return
    x = np.r_[np.arange(8, 144, 6), np.arange(259, 395, 6)]
    half = len(x) // 2
    angles = np.arange(-4, 4.01, .2)
    y = np.arange(int(height * .16), int(height * .85))
    offsets = np.tan(np.radians(angles[:, None, None])) * (x - 200)
    rows = y[None, :, None] + np.rint(offsets).astype(int)
    smooth = quiet[rows, x]
    values = signal[rows, x]
    for sign in (1, -1):
        support = (sign * values > 1.6) & smooth
        weaker = np.minimum(support[:, :, :half].sum(2), support[:, :, half:].sum(2))
        score = support.sum(2) + weaker
        k, j = np.unravel_index(score.argmax(), score.shape)
        if score[k, j] < 35 or weaker[k, j] < 6 or k in (0, len(angles) - 1):
            continue
        good = support[k, j]
        samples = rows[k, j, good, None] + np.arange(-3, 4)
        peaks = sign * signal[samples, x[good, None]]
        weights = np.clip(peaks, 0, 12) ** 2
        center = (samples * weights).sum(1) / weights.sum(1)
        a, b = np.polyfit(x[good], center, 1)
        residual = abs(center - a * x[good] - b)
        tilt = math.degrees(math.atan(a))
        if abs(tilt - angles[k]) < .5 and np.percentile(residual, 85) <= 1.65:
            precise = (np.median(residual) <= .45 and np.percentile(residual, 85) < .9
                       and np.median(peaks.max(1)) < 6)
            yield tilt, precise


def _probe_tilt(rgb):
    """A true roll should change by the imposed turn, including in a mirror."""
    h, w = rgb.shape[:2]
    if cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).mean() < 115:
        lut = np.round(255 * (np.arange(256) / 255) ** .68).astype(np.uint8)
        rgb = cv2.LUT(rgb, lut)
    readings = []
    for turn in (-5., 5., -3.2, 3.2, -1.6, 1.6, 0.):
        # Zoom enough that Vision never sees black rotation borders.
        scale = 1 + abs(turn) * .033
        mat = cv2.getRotationMatrix2D((w / 2, h / 2), turn, scale)
        probe = cv2.warpAffine(rgb, mat, (w, h), borderMode=cv2.BORDER_REFLECT)
        estimate = _vision_angle(probe)
        if estimate is not None and math.isfinite(estimate):
            readings.append((turn, estimate + turn))
    if len(readings) < 2:
        return None
    turns, estimates = np.asarray(readings).T
    consistent = abs(estimates - np.median(estimates)) < .48
    count = int(consistent.sum())
    if count < max(2, .6 * len(readings)) or np.ptp(turns[consistent]) < 2.5:
        return None
    return float(np.median(estimates[consistent])), count


def portrait_roll(rgb):
    """Use partial corrections because a stable sloped edge can still be terrain."""
    h, w = rgb.shape[:2]
    if min(h, w) < 300 or not .5 <= h / w <= 2:
        return None
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.resize(gray, (400, round(h * 400 / w)), interpolation=cv2.INTER_AREA)
    if np.std(gray) < 9:
        return None
    seams = list(_seams(gray.astype(np.float32)))
    if seams and np.ptp([t for t, _ in seams]) > .8:
        return None
    if any(precise for _, precise in seams):
        tilt = float(np.mean([t for t, _ in seams]))
        return round(float(np.clip(.5 * tilt, -1.25, 1.25)), 2), "backdrop"
    if sys.platform != "darwin":
        return None
    scale = 384 / max(h, w)
    small = cv2.resize(rgb, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    probe = _probe_tilt(small)
    if probe is None:
        return None
    tilt, count = probe
    if seams:
        seam = float(np.mean([t for t, _ in seams]))
        if tilt * seam <= 0 or abs(tilt) > 5:
            return None
        tilt = math.copysign(min(abs(seam), abs(tilt)), tilt)
    # Bigger corrections cost more of the original frame. Without a seam,
    # three views of a slanted tree line are not enough to justify that crop.
    elif count < (4 if abs(tilt) > 2.5 else 3) or not 1 <= abs(tilt) <= 3.8:
        return None
    if abs(tilt) >= .7:
        return round(float(np.clip(.5 * tilt, -1.35, 1.35)), 2), "vision-consensus"
    return None
