"""Learn an editable color and contrast residual over an existing regional finish.

Training uses aligned pairs only. Inference sees an upright preview, the
previous edit and camera settings. The saved fit has no pixels or filenames.
"""
from __future__ import annotations

import numpy as np

from .portrait_finish import CHANNELS, KNOTS
from .region_profile import KEYS, _lab, _reds, _transform
from .subject_finish import LUMA, _infer, _tune

VERSION = 1


def _features(rgb, skin, sliders, iso):
    """Measure casts by tonal range, separating faces and high-chroma objects."""
    light = rgb @ LUMA
    span = np.ptp(rgb, axis=-1)
    mid = (light > .25) & (light < .68)
    high = (light > .68) & (light < .955)
    whites = high & (span < .22)
    face = skin > .4
    red = (_reds(rgb) > .42) & (skin < .10)

    def cast(mask):
        subset = rgb[mask]
        if len(subset) < 20:
            return np.zeros(3)
        r, g, b = np.median(subset, axis=0)
        return np.array([r-b, .5*(r+b)-g, np.mean(np.ptp(subset, axis=1))])

    v = np.r_[np.percentile(light, [5, 25, 50, 75, 95]), light.std(),
              (light > .95).mean(), (light < .09).mean(), span.mean(),
              cast(light < .25), cast(mid), cast(high), cast(whites), whites.mean(),
              cast(face), np.median(light[face]) if face.sum() >= 20 else .60,
              face.mean(), high.mean(), sliders, np.log(max(50, iso))]
    if v.shape != (35,) or not np.isfinite(v).all():
        raise ValueError("Invalid lighting features")
    return v, np.r_[v, cast(red), red.mean()]


def _prior(patch):
    c = np.asarray([patch[k] for k in CHANNELS], dtype=float)
    if (c.shape != (3, 7, 2) or not np.all(c[:, :, 0] == KNOTS)
            or not np.all(np.diff(c[:, :, 1], axis=1) > 0)
            or not np.all(c[:, [0, -1], 1] == [0, 255])):
        raise ValueError("Expected increasing profile curves with fixed endpoints")
    return c[:, :, 1]


def _basis(source, prior):
    # The input already includes the existing RGB curves. Locate samples
    # between those mapped knots to avoid applying the previous edit twice.
    return np.stack([np.column_stack([
        np.interp(source[:, j]*255, curve[k-1:k+2], [0., 1., 0.], left=0., right=0.)
        for k in range(1, 6)]) for j, curve in enumerate(prior)], axis=1)


def _curve_labels(hats, image, target, skin):
    lit = image @ LUMA
    priority = 1. + .8*skin + 1.2*((lit > .68) & (lit < .95))
    # Use corresponding pixels to fit hue, plus luminance quantiles to
    # preserve tonal separation when the reference has a different crop.
    diff = np.diff(np.eye(7), n=2, axis=0)[:, 1:-1]
    penalty = .018*np.eye(5) + .012*diff.T@diff
    levels = np.linspace(0., 1., 101)
    goal = np.quantile(target @ LUMA, levels)
    observed = np.quantile(lit, levels)
    tonal = np.interp(lit, observed, goal-observed)
    residual = target-image
    residual += (.32*(tonal-residual@LUMA))[:, None]
    shifts = []
    for j in range(3):
        x, y = hats[:, j], residual[:, j]
        weight = priority
        for _ in range(3):
            xt = x.T * (weight/weight.sum())
            coeff = np.linalg.solve(xt@x+penalty, xt@y)
            weight = priority/np.maximum(.045, np.abs(y-x@coeff))
        shifts.append(coeff)
    return np.clip(255*np.array(shifts), -30., 30.)


def _red_labels(rgb, target, person, skin, controls):
    # Solve for red hue and saturation *after* the curve estimate. Use the
    # measured response of both opponent channels, independent of brightness.
    use = (_reds(rgb) > .42) & (skin < .10) & (rgb.max(axis=1) > .20)
    if use.sum() < 22:
        return None
    data = (rgb[use], person[use], skin[use])
    def response(q):
        return _lab(_transform(*data, q))[:, 1:]
    base = response(controls)
    y = (_lab(target[use])[:, 1:]-base).ravel()
    cols = []
    for k in (5, 6):
        probe = controls.copy()
        probe[k] += 6.
        cols.append(((response(probe)-base)/6.).ravel())
    x = np.column_stack(cols)
    beta = np.zeros(2)
    for _ in range(3):
        w = 1./np.maximum(3., np.abs(y-x@beta))
        xt = x.T*(w/w.sum())
        beta = np.linalg.solve(xt@x+.004*np.eye(2), xt@y)
    return np.clip(beta, -24., 24.)


def measurement(group, sample, masks, regional, patch):
    """One registered development sample. Do not pass holdout references."""
    source, target = (np.asarray(sample[k], np.float32) for k in ("render", "target"))
    xy = np.asarray(sample["xy"])
    if (source.ndim != 2 or source.shape[1] != 3 or source.shape != target.shape
            or len(source) < 500 or xy.shape != (len(source), 2)
            or not all(np.isfinite(a).all() for a in (source, target, xy))
            or np.any(xy < 0.) or np.any(xy >= 1.)):
        raise ValueError("Invalid aligned color samples")
    selectors = np.arange(0, len(source), max(1, len(source)//4500))
    source, target = source[selectors], target[selectors]
    x, y = (xy[selectors]*masks[0].shape[::-1]).astype(int).T
    person, skin = (a[y, x] for a in masks)
    controls = np.array([regional[k] for k in KEYS], np.float32)
    rendered = _transform(source, person, skin, controls)
    scene, reds = _features(sample["img"].astype(np.float32)/255., masks[1],
                            sample["sliders"], sample["iso"])
    hats = _basis(source, _prior(patch))
    shift = _curve_labels(hats, rendered, target, skin)
    probe = np.clip(source+np.einsum("ijk,jk->ij", hats, shift)/255., 0., 1.).astype(np.float32)
    red = _red_labels(probe, target, person, skin, controls) if person.max() > .75 else None
    return group, scene, shift.ravel(), reds, red


def fit(rows):
    rows = list(rows)
    curves = _tune([(g, v, y) for g, v, y, _, _ in rows])
    reds = [(g, v, y) for g, _, _, v, y in rows if y is not None]
    return dict(version=VERSION, pairs=len(rows), shoots=len({r[0] for r in rows}),
                curves=curves, reds=_tune(reds) if len(reds) >= 24 and
                len({r[0] for r in reds}) >= 4 else None)


def _offset(raw, scene, *, tone, color, warmth, contrast):
    # Separate tonal changes from the color residual. Keep highlights
    # printable and limit changes in already deep low-key shadows.
    pred = np.asarray(raw).reshape(3, 5)
    value = LUMA @ pred
    tint = pred - value
    value = np.clip(tone*value, [-7, -12, -16, -12, -10], [9, 18, 22, 20, 12])
    flat = np.clip((.29-scene[5])/.11, 0., 1.)
    value += contrast*np.array([-4., -5., 1., 5., 2.])*flat
    if scene[26] > .001:
        risk = np.clip((scene[25]-.53)/.14, 0., 1.)
        value -= risk*np.maximum(0., value)*[0., .2, .68, .82, .55]
    value[:2] *= np.where(value[:2] < 0, np.clip(1.-2.*scene[7], .15, 1.), 1.)
    value[3:] -= np.maximum(0., value[3:])*np.clip(scene[6]/.20, 0., 1.)*[.42, .92]
    value[-1] = min(value[-1], 4.)
    tint = np.clip(color*tint, -11., 11.)
    # A strong common amber cast in the midtones and bright areas needs
    # neutralizing before any creative warmth. Do not neutralize a lone light.
    amber = min(scene[12], scene[15])
    if amber > .23 and scene[21] < .04 and scene[27] > .035:
        tint += color*min(1., (amber-.23)/.25)*np.outer([-6., 0., 19.], [.5, 1., 1., 1., .65])
    else:
        cool = np.clip((.075-scene[18])/.085, 0., 1.) if scene[21] > .01 else 0.
        tint += warmth*cool*np.outer([1., .15, -1.], [0., 0., .4, 2.2, 2.6])
    tint -= LUMA @ tint
    return np.clip(value+tint, -22., 26.)


def _protect_skin(source, person, skin, prior, shift, old, new):
    """Counter the response of the new curves inside the face mask.

    The target here is the prior model's predicted complexion. It needs
    neither a reference photo nor a generic skin color.
    """
    take = skin > .45
    if take.sum() < 24:
        return new
    step = max(1, int(take.sum())//1200)
    rgb, people, mask = (a[take][::step] for a in (source, person, skin))
    target = _lab(_transform(rgb, people, mask, old))
    delta = np.einsum("ijk,jk->ij", _basis(rgb, prior), shift)
    adjusted = np.clip(rgb+delta/255., 0., 1.).astype(np.float32)

    def response(controls):
        return _lab(_transform(adjusted, people, mask, controls))

    base = response(new)
    columns = []
    for k, size in ((2, .10), (3, 4.), (4, 4.)):
        test = new.copy()
        test[k] += size
        columns.append(((response(test)-base)/size).ravel())
    x = np.column_stack(columns)
    y = (target-base).ravel()
    xt = x.T/len(x)
    solution = np.linalg.solve(xt@x+np.diag([2., .002, .002]), xt@y)
    out = new.copy()
    out[2:5] += np.clip(solution, [-.2, -8., -8.], [.2, 8., 8.])
    out[2:5] = np.clip(out[2:5], [-.45, -17., -17.], [.45, 17., 17.])
    return out


def predict(model, preview, masks, sliders, iso, patch, regional):
    """Return a new RGB curve patch and red mixer, retaining independent masks."""
    if model.get("version") != VERSION:
        raise ValueError("Unsupported scene color model")
    scene, reds = _features(preview.astype(np.float32)/255., masks[1], sliders, iso)
    controls = model.get("gains", [1., 1., 1., 1., 1.])
    if (np.shape(controls) != (5,) or not np.isfinite(controls).all()
            or np.min(controls) < 0 or np.max(controls) > 1.5):
        raise ValueError("Invalid scene calibration")
    tone, color, warmth, contrast, red = controls
    shift = _offset(_infer(model["curves"], scene), scene, tone=tone, color=color,
                    warmth=warmth, contrast=contrast)
    curves = _prior(patch).copy()
    curves[:, 1:-1] += shift
    adjusted = dict(patch)
    for key, yy in zip(CHANNELS, curves):
        idx = np.arange(len(yy))
        vals = np.maximum.accumulate(np.minimum(np.rint(yy)-idx, 255.-idx[-1])) + idx
        adjusted[key] = [[int(x), int(y)] for x, y in zip(KNOTS, vals)]
    mixer = dict(regional)
    if (model.get("reds") and any(regional.values())
            and reds[-1]*preview.shape[0]*preview.shape[1] >= 25):
        h, s = _infer(model["reds"], reds)
        mixer["red_hue"] = int(np.clip(round(regional["red_hue"]+red*h), -12, 12))
        mixer["red_sat"] = int(np.clip(round(regional["red_sat"]+red*s), -22, 24))
    if any(regional.values()):
        changes = (_prior(adjusted)-_prior(patch))[:, 1:-1]
        old, new = (np.array([item[k] for k in KEYS], np.float32) for item in (regional, mixer))
        values = _protect_skin(preview.astype(np.float32)/255., *masks, _prior(patch),
                               changes, old, new)
        mixer.update(face=round(float(values[2]), 2), temperature=round(float(values[3])),
                     tint=round(float(values[4])))
    return adjusted, mixer
