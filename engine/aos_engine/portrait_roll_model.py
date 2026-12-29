"""Local, optional portrait roll calibration. Angles use Lightroom's CCW convention.

The extractor sees only the upright camera preview and lens metadata. No date,
frame identifier, previous prediction or develop values are model inputs.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np

from .level import _vision_angle

VERSION = 1
NAME = "portrait-roll.json"


def _peak(angles, weights, width):
    """Measure the dominant edge family without a sharp cutoff at zero."""
    good = (abs(angles) < 10) & (weights > 0)
    if not good.any():
        return [0.] * 4
    values = angles[good]
    wt = weights[good]
    bins = np.rint((values + 10) * 5).astype(int)
    hist = np.bincount(bins, weights=wt, minlength=101)
    density = np.convolve(hist, np.exp(-.5 * (np.arange(-20, 21) * .2 / width) ** 2), 'same')
    best = np.argmax(density)
    center = (best - 50) * .2
    # A tie between opposite modes is ambiguous.
    if np.ptp(np.flatnonzero(density > .95 * density[best])) > 5 * width * 2:
        center = 0.
    local = wt * np.exp(-.5 * ((values - center) / width) ** 2)
    return [np.average(values, weights=local), density[best] / wt.sum(),
            np.average(values, weights=wt), math.log1p(wt.sum())]


def _structure(gray):
    """Compare sharp lines with soft gradients away from a central subject."""
    h, w = gray.shape
    out = []
    lines = cv2.createLineSegmentDetector(cv2.LSD_REFINE_NONE).detect(gray)[0]
    if lines is None:
        out.extend([0.] * 16)
    else:
        x, y, u, v = lines.reshape(-1, 4).T.astype(float)
        angle = (np.degrees(np.arctan2(v-y, u-x)) + 45) % 90 - 45
        vertical = abs(y-v) > abs(x-u)
        outer = (abs(x+u-w) > .42*w) | (abs(y+v-h) > .65*h)
        for axis, span in ((vertical, h), (~vertical, w)):
            size = np.hypot(v-y, u-x) / span
            weight = (size > .035) * axis * np.minimum(size, .35) ** 1.7
            out.extend(_peak(angle, weight, .65))
            out.extend(_peak(angle, weight * outer, 1.2))
    for sigma in (1.5, 4.):
        smooth = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), sigma)
        dx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0)[8:-8:2, 8:-8:2]
        dy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1)[8:-8:2, 8:-8:2]
        # Estimate an axis from a neighborhood, including defocused edges.
        def average(a):
            return cv2.boxFilter(a, -1, (13, 13))
        a, b, c = average(dx*dx), average(dy*dy), average(dx*dy)
        energy = np.maximum(a + b, 0)
        coherence = np.hypot(a-b, 2*c) / (energy + 1)
        tilt = (.5*np.degrees(np.arctan2(2*c, a-b)) + 45) % 90 - 45
        edge = np.abs(np.linspace(-1, 1, dx.shape[1])) > .38
        weight = np.minimum(energy ** .5, 50) * coherence**6
        for axis in (a > b, a <= b):
            out.extend(_peak(tilt, weight * axis, 1.5))
            out.extend(_peak(tilt, weight * axis * edge, 1.5))
    return out


def _probes(rgb):
    h, w = rgb.shape[:2]
    angles = []
    for turn in (0., -3.2, 3.2, -1.6, 1.6):
        mat = cv2.getRotationMatrix2D((w/2, h/2), turn, 1 + abs(turn)*.036)
        sample = cv2.warpAffine(rgb, mat, (w, h), borderMode=cv2.BORDER_REFLECT)
        value = _vision_angle(sample)
        if value is not None and math.isfinite(value) and abs(value+turn) < 10:
            angles.append(value + turn)
    if not angles:
        return [0.] * 5
    mid = np.median(angles)
    return [mid, np.mean(angles), len(angles), np.median(abs(np.array(angles)-mid)), np.ptp(angles)]


def describe(rgb, focal=0):
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError("Expected an upright 8-bit RGB preview")
    h, w = rgb.shape[:2]
    if min(h, w) < 240 or not .5 <= w/h <= 2:
        return None
    s = 540 / max(h, w)
    image = cv2.resize(rgb, (round(w*s), round(h*s)), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    proxy = cv2.resize(rgb, (round(w*s*384/540), round(h*s*384/540)), interpolation=cv2.INTER_AREA)
    if gray.mean() < 115:
        proxy = cv2.LUT(proxy, np.round(255*(np.arange(256)/255)**.68).astype('uint8'))
    visual = _structure(gray) + _probes(proxy)
    visual.extend([w/h, float(focal or 0), gray.mean(), gray.std(), cv2.Laplacian(gray, cv2.CV_32F).std()])
    return np.array(visual, dtype=np.float64)


def _inputs(x, geometry=None):
    """Canonicalize both views so flipping the image reverses the answer."""
    if x.ndim != 2 or x.shape[1] != 58 or not np.isfinite(x).all():
        raise ValueError("Invalid portrait roll features")
    signed = [i for i in range(48) if i % 4 in (0, 2)] + [48, 49]
    # Split horizontal, vertical and horizon votes. Agreement and the
    # strength of the winning axis matter as much as the proposed angle.
    signs = x[:, signed]
    votes = x[:, :48:4]
    fields = [x, abs(signs), np.median(votes, 1)[:, None], np.std(votes, 1)[:, None]]
    signed.append(58 + signs.shape[1])
    if geometry is not None:
        if geometry.shape != (len(x), 6) or not np.isfinite(geometry).all():
            raise ValueError("Expected paired geometry measurements")
        left, u, p, right, v, q = geometry.T
        mid = (left + right) / 2
        paired = np.stack([mid, abs(mid), abs(left-right), (u+v)/2, np.maximum(u, v),
                           (p+q)/2, abs(p-q), abs(mid-x[:, 48]), mid/(.5+(u+v)/2)], axis=1)
        start = sum(t.shape[1] for t in fields)
        signed.extend([start, start + 8])
        fields.append(paired)
    direct = np.column_stack(fields)
    flipped = direct.copy()
    flipped[:, signed] *= -1
    return np.vstack((direct, flipped))


def _fit_heads(x, y, groups, geometry):
    import lightgbm as lgb
    both = _inputs(x, geometry)
    # Avoid learning a single long wedding's distribution.
    _, inv, counts = np.unique(groups, return_inverse=True, return_counts=True)
    weights = 1 / np.sqrt(counts[inv])
    weights = weights / weights.mean()
    data = lgb.Dataset(both, label=np.r_[y, -y], weight=np.tile(weights, 2), free_raw_data=False)
    data_params = dict(learning_rate=.055, min_data_in_leaf=26, feature_fraction=.72,
                       bagging_fraction=.8, bagging_freq=1, lambda_l2=8., num_threads=2,
                       force_col_wise=True, verbosity=-1)
    return [lgb.train(dict(data_params, seed=seed, num_leaves=leaves, objective=objective),
                      data, num_boost_round=70)
            for seed, leaves, objective in ((17, 7, 'regression'), (23, 12, 'huber'),
                                             (71, 9, 'regression_l1'))]


def _estimate(models, x, geometry):
    both = _inputs(x, geometry)
    out = np.stack([model.predict(both, num_threads=1) for model in models], axis=1)
    return (out[:len(x)] - out[len(x):]) / 2


def _accept(heads, threshold):
    # Unanimous direction is essential. Reduce the weight of a lone
    # overconfident estimate and abstain on large disagreement.
    turn = np.median(heads, axis=1)
    safe = ((np.min(heads, axis=1) * np.max(heads, axis=1) > 0)
            & (np.ptp(heads, axis=1) < .8) & (abs(turn) >= threshold))
    return np.where(safe, np.round(np.clip(turn, -1.5, 1.5), 2), 0.)


def fit(x, y, groups, geometry=None):
    """Calibrate the abstention threshold using only out-of-shoot predictions."""
    x, y, groups = np.asarray(x, float), np.asarray(y, float), np.asarray(groups)
    geometry = None if geometry is None else np.asarray(geometry, float)
    if (len(x) < 120 or y.shape != (len(x),) or groups.shape != y.shape
            or not np.isfinite(y).all() or np.max(abs(y)) > 5 or len(np.unique(groups)) < 3):
        raise ValueError("Need at least 120 explicit angles within five degrees from three shoots")
    _inputs(x, geometry)
    out = np.empty((len(x), 3))
    # Assign entire sessions, including their reflected copies, to the same fold.
    _, idx = np.unique(groups, return_inverse=True)
    for k in np.unique(idx % 5):
        hold = idx % 5 == k
        models = _fit_heads(x[~hold], y[~hold], groups[~hold],
                            None if geometry is None else geometry[~hold])
        out[hold] = _estimate(models, x[hold], None if geometry is None else geometry[hold])
    # Penalize a new error more than missing an equal-sized improvement.
    def cost(threshold):
        pred = _accept(out, threshold)
        loss = abs(pred - y) - abs(y)
        return float(np.mean(loss + .75*np.maximum(loss, 0)))
    threshold = min((.4, .5, .6, .75, .9, 1.1), key=cost)
    if cost(threshold) >= 0:
        raise ValueError("No threshold improved held-out shoot predictions")
    models = _fit_heads(x, y, groups, geometry)
    return dict(version=VERSION, geometry=geometry is not None, threshold=threshold,
                rows=len(x), shoots=len(np.unique(groups)), validation_cost=cost(threshold),
                models=[model.model_to_string() for model in models])


class PortraitRoll:
    def __init__(self, payload):
        import lightgbm as lgb
        if (payload.get("version") != VERSION or type(payload.get("geometry")) is not bool
                or len(payload["models"]) != 3 or not .4 <= payload["threshold"] <= 1.1):
            raise ValueError("Unsupported portrait roll calibration")
        self.geometry = payload["geometry"]
        self.threshold = payload["threshold"]
        self.models = [lgb.Booster(model_str=s) for s in payload["models"]]
        if any(m.num_feature() != (95 if self.geometry else 86) for m in self.models):
            raise ValueError("Unexpected calibration dimensions")

    @classmethod
    def load(cls, brain):
        if (getattr(brain, "manifest", None) or {}).get("portrait_roll") is not True:
            return None
        path = Path(brain.dir) / NAME
        if path.is_symlink() or not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text())
            # The packaged editor has no external geometry runtime.
            if not isinstance(payload, dict) or payload.get("geometry") is not False:
                return None
            return cls(payload)
        except (KeyError, OSError, ValueError, TypeError, RuntimeError):
            return None

    def predict(self, x, geometry=None):
        if self.geometry != (geometry is not None):
            raise ValueError("This model requires its original feature set")
        measurements = None if geometry is None else np.asarray(geometry, float)
        return _accept(_estimate(self.models, np.asarray(x, float), measurements), self.threshold)

    def suggest(self, rgb, focal=0, *, measure=None):
        """Withhold a turn when a required measurement is unavailable."""
        if self.geometry and measure is None:
            return None
        x = describe(rgb, focal)
        if x is None or x[-2] < 9 or not np.isfinite(x).all():
            return None
        extra = None
        if self.geometry:
            values = np.asarray(measure(rgb), float)
            if values.shape != (6,) or not np.isfinite(values).all():
                return None
            extra = values[None]
        angle = float(self.predict(x[None], extra)[0])
        return angle or None


def corroborated_turn(geometry_turn, native_turn, visual_turn=0.0):
    """Conservative research policy for unlocked frames with no camera roll.

    A visual estimate takes priority as the corroborating vote. Native and
    geometry models share inputs, so agreement alone cannot establish gravity.
    Zero means leave this frame for review.
    """
    other = visual_turn or native_turn
    if not geometry_turn or not other:
        return 0.
    if (.75 <= abs(geometry_turn) <= 1.5 and geometry_turn * other > 0
            and abs(other - geometry_turn) <= .5):
        return float(geometry_turn)
    return 0.
