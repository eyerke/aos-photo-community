"""Local portrait finishing over an existing personal edit.

Train only on registered, approved renders. The scene fit learns tone and
color, followed by a separate residual fit for each well-resolved face.
The saved model contains coefficients and no pixels or identity features.
"""
from __future__ import annotations

import uuid
from xml.etree import ElementTree as ET

import numpy as np

from .portrait_finish import CHANNELS, KNOTS

LUMA = np.array([.2126, .7152, .0722])
VERSION = 1


def _regions(image, boxes):
    h, w = image.shape[:2]
    result = []
    for x, y, width, height in boxes:
        if not np.isfinite([x, y, width, height]).all() or min(width*w, height*h) < 14:
            continue
        cx, cy = x+.5*width, y+.54*height
        if not (0 < cx < 1 and 0 < cy < 1 and max(width, height) <= 1):
            continue
        rx, ry = width*.70, height*.78
        # Cap the support symmetrically at image boundaries.
        rx, ry = min(cx, 1-cx, rx), min(cy, 1-cy, ry)
        if rx < .4*width or ry < .4*height:
            continue
        l, t = round((cx-.4*rx)*w), round((cy-.4*ry)*h)
        r, b = round((cx+.4*rx)*w), round((cy+.4*ry)*h)
        region = image[t:b, l:r].reshape(-1, 3)
        light = region @ LUMA
        red, green, blue = region.T
        valid = ((light > .14) & (light < .94) & (red-blue > .02)
                 & (red+ .03 > green) & (red-blue < .56))
        if valid.sum() < max(20, .18*len(light)):
            continue
        rgb = region[valid]
        stats = np.r_[np.percentile(rgb@LUMA, [20, 50, 85]), np.mean(rgb[:, 0]-rgb[:, 2]),
                      np.mean(light > .9), np.log(width*height)]
        result.append(((cx, cy, rx, ry), stats))
    return result


def _context(image, boxes, sliders, iso):
    rgb = np.asarray(image, float)/255.
    light = rgb@LUMA
    red, green, blue = rgb.transpose(2, 0, 1)
    hi = (light > .67) & (light < .95)
    mid = (light > .25) & (light < .65)
    regions = _regions(rgb, boxes)
    faces = [stats[1] for _, stats in regions]
    face = np.median(faces) if faces else .6
    # Include the distribution and position of bright areas. A window behind
    # a couple is a different exposure problem from an evenly lit group.
    h, w = light.shape
    center = light[h//4:3*h//4, w//4:3*w//4]
    sky = light[:h//4]
    hot = np.mean(light > .96)
    span = np.ptp(rgb, axis=2)
    def cast(mask):
        if mask.sum() < 100:
            return [0., 0.]
        return [np.median((red-blue)[mask]), np.median((green-.5*(red+blue))[mask])]
    vector = np.r_[np.percentile(light, [5, 25, 50, 75, 95]), light.std(),
                   (light < .16).mean(), hot, (red > .98).mean(), center.mean(), sky.mean(),
                   np.mean(span), cast(hi), cast(mid), face, face-light.mean(), bool(faces),
                   hot*(.65-face), sliders, np.log(max(iso, 50))]
    if vector.shape != (27,) or not np.isfinite(vector).all():
        raise ValueError("Invalid scene features")
    return vector, regions


def _curve_target(pre, base, target, skin):
    # Robust, regularized piecewise linear approximation to the spline. Model
    # exposure separately from chromatic differences to limit color casts.
    step = max(1, len(base)//4000)
    x, current, goal = (v[::step] for v in (pre, base, target))
    light = current @ LUMA
    weight = 1. + .8*((light > .68) & (light < .95)) + .5*skin[::step]
    residual = goal-current
    smooth = np.diff(np.eye(7), n=2, axis=0)[:, 1:-1]
    penalty = .025*np.eye(5)+.018*smooth.T@smooth
    curves = []
    for i in range(3):
        hats = np.column_stack([np.interp(x[:, i]*255., KNOTS[k-1:k+2], [0, 1, 0],
                                           left=0., right=0.) for k in range(1, 6)])
        y = residual[:, i]
        wt = weight
        for _ in range(3):
            xt = hats.T * (wt/wt.sum())
            coeff = np.linalg.solve(xt@hats+penalty, xt@y)
            wt = weight*.06/np.maximum(.06, abs(y-hats@coeff))
        curves.append(coeff)
    return np.clip(np.array(curves).ravel()*255, -26., 26.)


def _ridge(rows, strength):
    groups, x, y = zip(*rows)
    _, inv, sizes = np.unique(groups, return_inverse=True, return_counts=True)
    wt = 1/sizes[inv]
    wt /= wt.sum()
    x, y = np.array(x), np.array(y)
    mu, scale = wt@x, np.maximum(.015, x.std(0))
    z = np.clip((x-mu)/scale, -2, 2)
    center = wt@y
    xt = z.T*wt
    coef = np.linalg.solve(xt@z+np.eye(z.shape[1])*strength, xt@(y-center))
    return dict(mean=mu.tolist(), scale=scale.tolist(), offset=center.tolist(),
                weights=coef.tolist(), strength=strength, count=len(rows))


def _infer(head, x):
    z = np.clip((np.asarray(x)-head["mean"])/head["scale"], -2., 2.)
    value = head["offset"] + z@head["weights"]
    if not np.isfinite(value).all():
        raise ValueError("Invalid finish model")
    return value


def _tune(rows):
    shoots = sorted({r[0] for r in rows})
    if len(shoots) < 4 or len(rows) < 24:
        raise ValueError("Use at least 24 measurements across four shoots")
    losses = {}
    for strength in (.35, 1., 3., 10.):
        errors = []
        for hold in shoots:
            fit = _ridge([r for r in rows if r[0] != hold], strength)
            errors.append(np.mean([abs(_infer(fit, x)-y) for group,x,y in rows if group == hold]))
        losses[strength] = float(np.mean(errors))
    return _ridge(rows, min(losses, key=losses.get))


def _bounded(prediction, context):
    predicted = prediction.reshape(3, 5)
    common = predicted.mean(axis=0)
    color = np.clip(predicted-common, -9., 9.)
    # Permit a stronger reduction for clipped highlights than an increase.
    limit = np.array([5, 11, 14, 12, 8.])
    limit[-2:] *= 1.-.85*np.clip(context[7]/.13, 0, 1)
    lift = np.clip(common, [-7., -13., -19., -21., -17.], limit)
    delta = lift+.8*color
    # In high-key scenes keep the hue offset but taper any net lift near
    # white. Red alone can already be saturated on a sunlit face.
    risk = np.clip(max(context[7]/.10, context[8]/.18), 0., 1.)
    delta[:, -2:] -= risk*np.maximum(0., LUMA@delta[:, -2:])*[.25, .88]
    return np.clip(delta, -22., 18.)


def _face_inputs(stats, scene, gain):
    return np.r_[stats, scene[[2, 5, 6, 7, 11, 12, 16, 20, 26]], stats[1]-scene[2],
                 stats[1]-scene[16], gain]


def fit(rows):
    """Each item is (shoot ID, aligned sample dict). Exclude all test shoots."""
    scenes, faces = [], []
    for group, sample in rows:
        context, regions = _context(sample["img"], sample["boxes"], sample["sliders"], sample["iso"])
        pre, base, target, skin = (sample[k] for k in ("pre", "render", "target", "skin"))
        if (len(base) < 500 or pre.shape != base.shape or target.shape != base.shape
                or not all(np.isfinite(a).all() for a in (pre, base, target))):
            raise ValueError("Invalid registered pair")
        scenes.append((group, context, _curve_target(pre, base, target, skin)))
        for (cx, cy, rx, ry), stats in regions:
            u,v = sample["xy"].T
            inside = (((u-cx)/(.45*rx))**2+((v-cy)/(.42*ry))**2 < 1) & skin
            light = base[inside]@LUMA
            goal = target[inside]@LUMA
            valid = (light > .15) & (light < .94) & (goal > .12) & (goal < .96)
            if valid.sum() < 24:
                continue
            ev = 2.2*np.median(np.log2(goal[valid]/light[valid]))
            faces.append((group, context, stats, float(np.clip(ev, -.85, .85))))
    scene = _tune(scenes)
    # Cross-fit the scene correction so face training never sees its own
    # reference reflected in the global prediction.
    cross = {g: _ridge([row for row in scenes if row[0] != g], scene["strength"])
             for g in {row[0] for row in scenes}}
    subjects = []
    for group, context, stats, ev in faces:
        gain = _gain(_bounded(_infer(cross[group], context), context), stats[1])
        subjects.append((group, _face_inputs(stats, context, gain), np.array([ev-gain])))
    return dict(version=VERSION, scene=scene, face=_tune(subjects))


def _gain(delta, level):
    lift = np.interp(level*255, KNOTS, [0, *(LUMA@delta), 0])/255
    return 2.2*np.log2(max(.05, level+lift)/level)


def _protect_face(ev, stats, context, gain):
    """Require evidence of glare before applying a learned negative bias."""
    low, mid, high = stats[:3] * np.exp2(gain / 2.2)
    scene = context[2]
    # Shade against a bright background. Never try to map every complexion
    # to a fixed lightness. Keep contrasty silhouettes and speculars intact.
    if high < .76 and high-low < .35 and mid < .72:
        shade = np.clip((scene-mid-.03)/.18, 0., 1.)
        backlight = np.clip((scene-.42)/.19 + context[7]*3, 0., 1.)
        ev = max(ev, .12*shade*backlight*np.clip((.64-mid)/.14, 0., 1.))
    if ev < 0:
        glare = np.clip((high-.66)/.14, 0., 1.)
        flash = np.clip((mid-scene-.04)/.18, 0., 1.)
        ev *= max(glare, flash) * np.clip((mid-.40)/.16, 0., 1.)
        # The fitted offset includes a shared bias. Only apply it in full
        # with both unusually bright skin highlights and a dark background.
        ev *= .48 + .52*flash*glare
    if high > .82 or mid > .74 or stats[4] > .13:
        ev = min(ev, 0.)
    return round(float(np.clip(ev, -.48, .40)), 2)


def predict(model, image, boxes, sliders, iso, prior):
    if model.get("version") != VERSION:
        raise ValueError("Unsupported subject profile")
    context, regions = _context(image, boxes, sliders, iso)
    changes = _bounded(_infer(model["scene"], context), context)
    updated = dict(prior)
    for i,k in enumerate(CHANNELS):
        yy = np.asarray(prior[k])[:, 1] + np.r_[0, changes[i], 0]
        yy = np.clip(np.rint(yy), KNOTS-22, KNOTS+22)
        yy[1], yy[-2] = max(yy[1], 20), min(yy[-2], 240)
        for n in range(2, 6):
            yy[n] = max(yy[n], yy[n-1]+8)
        updated[k] = [[int(a), int(b)] for a,b in zip(KNOTS, yy)]
        changes[i] = yy[1:-1]-np.asarray(prior[k])[1:-1, 1]
    masks = []
    for ellipse, stats in sorted(regions, key=lambda r: -r[1][-1]):
        gain = _gain(changes, stats[1])
        val = _infer(model["face"], _face_inputs(stats, context, gain))[0]
        ev = _protect_face(val, stats, context, gain)
        x,y,rx,ry = ellipse
        if abs(ev) < .055 or any(((x-a)/(rx+c))**2+((y-b)/(ry+d))**2 < .35
                                 for a,b,c,d,_ in masks):
            continue
        masks.append((*ellipse, ev))
    return updated, masks


def _orient(ellipse, orientation):
    """Map a normalized sensor-frame ellipse to an upright preview."""
    x,y,a,b = ellipse
    if orientation in (5, 6, 7, 8):
        x,y,a,b = y,x,b,a
    if orientation in (2, 3, 6, 7):
        x = 1.-x
    if orientation in (3, 4, 7, 8):
        y = 1.-y
    return x,y,a,b


def _crs(element, **fields):
    from .xmp import _q
    for key, value in fields.items():
        element.set(_q("crs", key), str(value))


def write_masks(text, masks, orientation):
    """Add feathered exposure ellipses to a fresh prediction in sensor coordinates."""
    from .xmp import _description, _descriptions, _q, _register, _serialize
    if not masks:
        return text
    _register(text)
    root = ET.fromstring(text)
    for desc in _descriptions(root):
        if any(desc.find(_q("crs", k)) is not None for k in
               ("MaskGroupBasedCorrections", "CircularGradientBasedCorrections",
                "GradientBasedCorrections", "PaintBasedCorrections")):
            raise ValueError("Existing local corrections must be preserved")
    tag = ET.SubElement(_description(root), _q("crs", "MaskGroupBasedCorrections"))
    seq = ET.SubElement(tag, _q("rdf", "Seq"))
    for i, (*box, ev) in enumerate(masks, 1):
        x,y,a,b = _orient(box, {6: 8, 8: 6}.get(orientation, orientation))
        if not (0 < a <= min(x, 1-x)+1e-6 and 0 < b <= min(y, 1-y)+1e-6 and abs(ev) <= .5):
            raise ValueError("Invalid portrait correction")
        li = ET.SubElement(seq, _q("rdf", "li"))
        desc = ET.SubElement(li, _q("rdf", "Description"))
        _crs(desc, What="Correction", CorrectionActive="true", CorrectionAmount="1",
             CorrectionName=f"Studio Y · Face light {i}", CorrectionSyncID=uuid.uuid4().hex.upper(),
             LocalExposure2012=f"{ev/4:+.6f}")
        sub = ET.SubElement(desc, _q("crs", "CorrectionMasks"))
        items = ET.SubElement(sub, _q("rdf", "Seq"))
        element = ET.SubElement(items, _q("rdf", "li"))
        _crs(element, What="Mask/CircularGradient", MaskActive="true", MaskName="Face light",
             MaskBlendMode="0", MaskInverted="false", MaskSyncID=uuid.uuid4().hex.upper(),
             MaskValue="1", Version="2", Angle="0", Feather="80", Flipped="true",
             Top=f"{y-b:.8f}", Left=f"{x-a:.8f}", Right=f"{x+a:.8f}", Bottom=f"{y+b:.8f}")
    return _serialize(root)


def read_masks(text, orientation):
    """Recognize only our single, inside, unrotated exposure radials."""
    from .xmp import _description, _q
    desc = _description(ET.fromstring(text))
    tag = desc.find(_q("crs", "MaskGroupBasedCorrections"))
    if tag is None:
        return []
    result = []
    def field(node, key):
        return node.get(_q("crs", key), "")
    for node in tag.iter(_q("rdf", "Description")):
        if not field(node, "CorrectionName").startswith("Studio Y · Face light "):
            continue
        if field(node, "CorrectionActive").lower() != "true":
            continue
        entries = list(node.iter(_q("rdf", "li")))
        if len(entries) != 1:
            continue
        item = entries[0]
        if (field(item, "What") != "Mask/CircularGradient" or field(item, "MaskActive").lower() != "true"
                or field(item, "Flipped").lower() != "true" or field(item, "MaskInverted").lower() != "false"):
            continue
        try:
            if float(field(item, "Angle")) != 0 or float(field(item, "Feather")) != 80:
                continue
            ev = float(field(node, "LocalExposure2012"))*4*float(field(node, "CorrectionAmount"))
            l,t,r,b = (float(field(item, k)) for k in ("Left","Top","Right","Bottom"))
        except ValueError:
            continue
        if 0 <= l < r <= 1 and 0 <= t < b <= 1 and abs(ev) <= .5:
            box = _orient(((l+r)/2, (t+b)/2, (r-l)/2, (b-t)/2), orientation)
            result.append((*box, ev))
    return result


def apply_masks(image, masks):
    """Apply signed exposure on the upright, uncropped render, without stacking."""
    if not masks:
        return image
    h,w = image.shape[:2]
    field = np.zeros((h,w), np.float32)
    for x,y,a,b,ev in masks:
        left, top = max(0, int((x-a)*w)), max(0, int((y-b)*h))
        right, bottom = min(w, int((x+a)*w)+1), min(h, int((y+b)*h)+1)
        u = ((np.arange(left, right, dtype=np.float32)+.5)/w-x)/a
        v = ((np.arange(top, bottom, dtype=np.float32)+.5)/h-y)/b
        weight = np.clip((1.-np.hypot(v[:,None], u))/.8, 0., 1.)
        value = ev*weight*weight*(3-2*weight)
        region = field[top:bottom, left:right]
        np.copyto(region, value, where=abs(value)>abs(region))
    return np.minimum(image*np.exp2(field[...,None]/2.2), 1.)
