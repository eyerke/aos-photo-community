"""Optional local finish profile. Fit only on registered, approved pairs.

Learn corrections in the space of editable XMP controls. A shared color
intensity plus three point curves preserve the original crop and detail edits.
The profile contains regression coefficients, never images or face locations.
"""
import numpy as np

KNOTS = np.array([0., 40., 88., 136., 182., 220., 255.])
CHANNELS = ("ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue")
VERSION = 1


def features(image, boxes, sliders):
    """Use baseline preview color and central facial regions, before cropping."""
    im = np.asarray(image, float) / 255.
    if im.ndim != 3 or im.shape[2] != 3 or not im.size:
        raise ValueError("Expected an RGB preview")
    light = im @ [.2126, .7152, .0722]
    h, w = light.shape
    faces = []
    for x, y, width, height in boxes:
        if min(width*w, height*h) < 11:
            continue
        l, r = np.clip(np.rint(w*np.array([x+.2*width, x+.8*width])), 0, w).astype(int)
        t, b = np.clip(np.rint(h*np.array([y+.23*height, y+.82*height])), 0, h).astype(int)
        if b > t and r > l:
            faces.append(np.median(light[t:b, l:r]))
    lit = im[(light > .68) & (light < .95)]
    cast = np.mean(lit, axis=0) if len(lit) > 100 else np.mean(im, axis=(0, 1))
    center = np.median(faces) if faces else .62
    return np.r_[np.percentile(light, [10, 50, 90]), light.std(), (light > .97).mean(),
                 np.ptp(im, axis=2).mean(), cast[0]-cast[2], cast[1]-cast.mean(),
                 center, bool(faces), sliders]


def _target(points):
    # Each row is the pre-calibration render, profile render, response to a
    # +12 vibrance/+5 saturation probe, aligned reference, and face flag.
    if points.ndim != 2 or points.shape[1] != 13 or len(points) < 300 or not np.isfinite(points).all():
        raise ValueError("Need registered RGB samples")
    step = max(1, len(points)//6500)
    p = points[::step]
    before, base, probe, target = np.split(p[:, :12], 4, axis=1)
    red, green, blue = base.T
    light = base @ [.2126, .7152, .0722]
    skin = (p[:, 12] > 0) & (red > blue) & (light > .15) & (light < .95)
    reds = (red-green > .13) & (red-blue > .11)
    lit = (light > .68) & (light < .96)
    priority = 1. + 1.4*lit + 2.*reds + min(35., .4/max(.001, skin.mean()))*skin
    # Approximate the editor's spline by linear hats for a stable small solve.
    design = np.zeros((len(p), 3, 16))
    design[:, :, 0] = (probe-base)/.04
    for channel in range(3):
        for k in range(1, len(KNOTS)-1):
            design[:, channel, 5*channel+k] = np.interp(
                before[:, channel]*255, KNOTS[k-1:k+2], [0, 1, 0], left=0, right=0)
    x = design.reshape(-1, 16)
    y = (target-base).ravel()
    penalty = np.eye(16)*.035
    penalty[0, 0] = .016
    smooth = np.diff(np.eye(7), n=2, axis=0)[:, 1:-1]
    penalty[1:, 1:] += np.kron(np.eye(3), smooth.T@smooth)*.014
    weights = priority
    for _ in range(4):
        wt = weights / weights.sum()
        xt = x.T * np.repeat(wt, 3)
        beta = np.linalg.solve(xt@x + penalty, xt@y)
        residual = np.linalg.norm((y-x@beta).reshape(-1, 3), axis=1)
        weights = priority * .1/np.maximum(.1, residual)
    return np.clip(beta, -.105, .105)


def fit(rows):
    """Rows contain a training-session ID, a scene vector and aligned samples."""
    groups, x, y = zip(*((group, vector, _target(points)) for group, vector, points in rows))
    x, y = np.array(x), np.array(y)
    if len(x) < 24 or len(set(groups)) < 3 or x.shape != (len(y), 16) or not np.isfinite(x).all():
        raise ValueError("Use at least 24 matched frames from three shoots")
    _, inv, count = np.unique(groups, return_inverse=True, return_counts=True)
    weights = 1/count[inv]
    weights /= weights.sum()
    mu = weights@x
    spread = np.maximum(x.std(axis=0), .01)
    z = np.clip((x-mu)/spread, -2., 2.)
    offset = weights@y
    xt = z.T*weights
    coeff = np.linalg.solve(xt@z+np.eye(x.shape[1])*4., xt@(y-offset))
    return dict(version=VERSION, pairs=len(x), shoots=len(count), mean=mu.tolist(),
                scale=spread.tolist(), offset=offset.tolist(), weights=coeff.tolist())


def predict(model, vector, values):
    if model.get("version") != VERSION:
        raise ValueError("Unknown finish model")
    x = (np.asarray(vector)-model["mean"])/model["scale"]
    raw = np.asarray(model["offset"]) + np.clip(x, -2., 2.)@model["weights"]
    if raw.shape != (16,) or not np.isfinite(raw).all():
        raise ValueError("Invalid finish model")
    strength = np.clip(raw[0]/.04, 0., 1.35)
    adjustments = {name: int(np.clip(round(values[name]+strength*step), -100, 100))
                   for name, step in (("Vibrance", 12), ("Saturation", 5))}
    # Protect deep shadows and whites. Keep the channel curves increasing.
    limit = np.array([5, 12, 16, 15, 9])
    shifts = np.clip(raw[1:].reshape(3, 5)*255, -limit, limit)
    for key, shift in zip(CHANNELS, shifts):
        adjustments[key] = [[int(a), int(round(a+b))] for a,b in zip(KNOTS, [0, *shift, 0])]
    return adjustments


def protect_highlights(adjustments, vector):
    """Pull the shoulder toward neutral on bright faces and already warm whites."""
    result = dict(adjustments)
    bright = np.clip((vector[8] - .62) / .14, 0., 1.) if vector[9] else 0.
    warm = np.clip((vector[6] + .01) / .13, 0., 1.)
    headroom = np.clip(vector[4] * 8., 0., 1.)
    curves = np.array([adjustments[k] for k in CHANNELS], float)
    shift = curves[:, :, 1] - KNOTS
    mean = shift.mean(0)
    shade = np.array([0, 0, .05, .25, .75, 1., 0])
    mix = np.array([0, 0, 0, .15, .7, 1., 0]) * (.4 + .6*warm)
    shift = (shift - mean)*(1.-mix) + mean*(1.-shade*np.maximum(.85*bright, .68*headroom))
    for key, values in zip(CHANNELS, shift):
        result[key] = [[int(a), int(round(a+b))] for a,b in zip(KNOTS, values)]
    return result


DIALS = ("warmth", "reds", "light", "contrast")
# Offsets in 8-bit curve coordinates at KNOTS. Keep black and white fixed.
BASIS = np.array([
    [[0, 0, 0, 2, 7, 6, 0], [0, 0, 0, 1, 1, 1, 0], [0, 0, 0, -3, -9, -8, 0]],
    [[0, 1, 5, 10, 8, 3, 0], [0, 0, -1, -2, -2, 0, 0], [0, 0, -1, -2, -2, 0, 0]],
    [[0, 1, 8, 15, 12, 4, 0]] * 3,
    [[0, -5, -7, 0, 6, 4, 0]] * 3,
], dtype=float)


def customize(adjustments, dials):
    if set(dials) != set(DIALS) or any(type(v) is not int or abs(v) > 100 for v in dials.values()):
        raise ValueError("Expected four integer dials in the range -100 to 100")
    offset = np.tensordot([dials[k]/100. for k in DIALS], BASIS, axes=1)
    result = dict(adjustments)
    for key, delta in zip(CHANNELS, offset):
        # Subject-aware curves can already extend past the manual dial
        # range. Preserve them at zero without allowing further excursions.
        base = np.array(adjustments[key])[:, 1]
        yy = np.clip(base + delta, np.minimum(base, KNOTS-16), np.maximum(base, KNOTS+16))
        idx = np.arange(len(yy))
        yy = np.maximum.accumulate(np.floor(yy+.5)-idx)+idx
        result[key] = [[int(x), int(y)] for x,y in zip(KNOTS, yy)]
    return result


def recipe(profile, vector, values):
    if profile.get("format") != "studio-y-finish-1":
        raise ValueError("Unsupported finish profile")
    settings = predict(profile["model"], vector, values)
    if profile.get("protect"):
        settings = protect_highlights(settings, vector)
    return customize(settings, profile["dials"])


def patch_sidecar(text, settings):
    """Export a fresh prediction only. Never overwrite a photographer's curves."""
    from .xmp import apply_develop, parse_tone_curves, parse_xmp_sliders
    if any(points != ["0, 0", "255, 255"] for points in parse_tone_curves(text, strict=True).values()):
        raise ValueError("Existing curve on this frame")
    updated = apply_develop(text, settings)
    updated = updated.replace('crs:ToneCurveName2012="Linear"', 'crs:ToneCurveName2012="Custom"')
    curves = parse_tone_curves(updated, strict=True)
    sliders = parse_xmp_sliders(updated)
    for key in CHANNELS:
        if curves.get(key) != [f"{x}, {y}" for x,y in settings[key]]:
            raise ValueError("Exported curve failed verification")
    for key in ("Vibrance", "Saturation"):
        if float(sliders[key]) != settings[key]:
            raise ValueError("Exported color settings failed verification")
    return updated
