"""Optional per-brush exposure residuals for calibrated portraits.

Meter the rendered edit, including existing local adjustments. Only change the
exposure of an existing brush. The model stores no faces, pixels or locations.
"""
import cv2
import numpy as np

from . import portrait_brush

FEATURES = 13
LIMIT = {"face": .26, "background": .15}


def _core(shape, points, reach):
    dots = np.ones(shape, np.uint8)
    h, w = shape
    for u, v in points:
        dots[int(v*h), int(u*w)] = 0
    return cv2.distanceTransform(dots, cv2.DIST_L2, 5) <= .46*reach


def measure(preview, fields, brushes, skin_response, settings):
    """Yield brush index, class, features, highlight limit and training mask."""
    person, skin = fields
    if not any(b[0] == "Face" for b in brushes) or (person > .8).mean() < .01:
        return
    rgb = portrait_brush.apply(preview.astype(np.float32)/255., brushes, skin_response)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    light = lab[..., 0]
    outside = (person < .10) & (skin < .08)
    lo, mid, hi = np.percentile(light[::3, ::3], [10, 50, 90])
    backdrop = np.percentile(light[outside], 70) if outside.mean() > .04 else mid
    for i, (name, points, radius, ev, *_) in enumerate(brushes):
        if name not in ("Face", "Background", "Foliage"):
            continue
        face = name == "Face"
        core = _core(person.shape, points, radius*max(person.shape))
        valid = core & ((person > .65) if face else outside)
        if valid.sum() < max(24, .75*core.sum()):
            continue
        sample = lab[valid]
        level, red, yellow = np.median(sample, axis=0)
        low, high = np.percentile(sample[:, 0], [10, 90])
        if not 15 < level < 90:
            continue
        # Account for channel saturation as well as luminance on warm skin.
        peak = np.percentile(rgb[valid].max(axis=1), 90)
        room = min((96.-high)/9., (1.-peak)/.075)
        vector = [1., (level-58.)/20., (backdrop-level)/25., (mid-52.)/20.,
                  (hi-lo-55.)/25., (high-low-22.)/15., (red-9.)/14.,
                  (yellow-16.)/15., ev/.24, settings['Exposure2012']-.55,
                  (settings['Temperature']-5400)/1600., (hi-85.)/16., float(name == "Foliage")]
        yield (i, "face" if face else "background", np.clip(vector, -2.5, 2.5),
               float(np.clip(room, 0., 1.)), valid)


def _exposure(current, shift, room, limit):
    """Use the same dead band, headroom and total stroke budget in validation and editing."""
    delta = np.clip(shift, -limit, limit*room)
    changed = np.round(np.clip(current+delta, -.46, .46), 3)
    return np.where(abs(delta) < .015, current, changed)


def _guard(x, kind):
    """Reduce extra lift when earlier recovery or veiling light already fills shadows."""
    level, spread, contrast, local, global_ev = (
        58.+20*x[1], 55.+25*x[4], 22.+15*x[5], .24*x[8], .55+x[9])

    def ramp(value, start, end):
        return float(np.clip((value-start)/(end-start), 0., 1.))

    # Low scene contrast makes an extra stop especially costly in haze.
    confidence = ramp(spread, 46., 64.)
    if kind == "background":
        return max(.25, confidence)*(1.-ramp(global_ev, .7, 1.6))
    # Avoid treating natural complexion as evidence of underexposure.
    # Retain existing local corrections when shadows are already filled.
    budget = 1.-ramp(max(local, 0.)+.25*max(global_ev, 0.), .10, .26)
    return (confidence*budget*ramp(contrast, 11., 19.) *
            (1.-ramp(level, 64., 72.)))


def adjust(model, preview, fields, brushes, skin_response, settings):
    if model.get("version") != 1:
        raise ValueError("Unsupported portrait relighting version")
    weights = {}
    for kind in LIMIT:
        coef = np.asarray(model.get(kind), float)
        if coef.shape != (FEATURES,) or not np.all(np.abs(coef) <= 2):
            raise ValueError("Invalid portrait relighting coefficients")
        weights[kind] = coef
    result = list(brushes)
    for i, kind, x, room, _ in measure(preview, fields, brushes, skin_response, settings):
        name, points, radius, ev, *color = brushes[i]
        if model.get("protect_fill"):
            room *= _guard(x, kind)
        after = float(_exposure(ev, x @ weights[kind], room, LIMIT[kind]))
        if after != ev:
            result[i] = (name, points, radius, after, *color)
    return result


def sample(native, target, valid, mask):
    """Signed EV error from registered CIELAB lightness. Both planes use the same grid."""
    if native.shape != target.shape or valid.shape != native.shape or mask.shape != native.shape:
        raise ValueError("Expected registered lightness planes and masks")
    paired = mask & valid & (native > 12) & (target > 12) & (native < 95) & (target < 95)
    if paired.sum() < max(8, .5*mask.sum()):
        return None
    # In the cubic part of Lab, L* + 16 is proportional to Y**(1/3).
    shifts = 3.*np.log2((target[paired]+16.)/(native[paired]+16.))
    return max(-.55, min(.55, float(np.median(shifts))))


def fit(rows):
    """Fit sign and strength on whole-shoot folds, with separate face and backdrop weights.

    One row per matched brush. Weight each shoot equally and split each
    frame's weight among its regions so groups cannot overwhelm singles.
    The zero model remains a candidate for each control independently.
    """
    rows = list(rows)
    result = {"version": 1}
    report = {}
    for kind, limit in LIMIT.items():
        part = [r for r in rows if r["kind"] == kind]
        result[kind] = [0.]*FEATURES
        names = sorted({r["shoot"] for r in part})
        report[kind] = dict(shoots=len(names), regions=len(part))
        if len(names) < 5 or len(part) < 40:
            continue
        group = np.array([names.index(r["shoot"]) for r in part])
        frames = np.array([r["frame"] for r in part])
        x = np.asarray([r["x"] for r in part], float)
        y = np.array([r["ev"] for r in part], float)
        room = np.array([r["room"] for r in part], float)
        current = np.array([r["current"] for r in part], float)
        if (x.shape != (len(part), FEATURES) or not np.all(np.abs(x) <= 2.5)
                or any(v.shape != (len(part),) for v in (y, room, current, frames))
                or not np.all(np.abs(current) <= .46)
                or not np.all(np.abs(y) <= .55) or not np.all((room >= 0) & (room <= 1))):
            raise ValueError("Invalid relighting sample")
        weights = np.empty(len(part))
        for g in range(len(names)):
            use = group == g
            unique, idx, counts = np.unique(frames[use], return_inverse=True, return_counts=True)
            weights[use] = 1./(counts[idx]*len(unique))

        def solve(use, penalty):
            w = weights[use]
            a = x[use]
            return np.linalg.solve((a.T*w)@a + penalty*np.eye(FEATURES), (a.T*w)@y[use])

        base = best = float(np.average(abs(y), weights=weights))
        report[kind].update(before=base, after=base)
        for penalty in (16., 4., 1., .25):
            predicted = np.zeros_like(y)
            for g in range(len(names)):
                test = group == g
                predicted[test] = x[test] @ solve(~test, penalty)
            for gain in (.45, .7, 1.):
                shift = _exposure(current, gain*predicted, room, limit)-current
                error = float(np.average(abs(y-shift), weights=weights))
                if error < best and error < base*.99:
                    best = error
                    result[kind] = (gain*solve(group >= 0, penalty)).round(8).tolist()
                    report[kind].update(after=best, penalty=penalty, gain=gain)
    return result, report
