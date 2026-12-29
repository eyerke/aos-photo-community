"""Learn portable RGB curve corrections from registered, finished photos.

Operate on the existing subject-aware render. Only compact scene statistics
are fitted. A face's darkness alone never triggers backlight recovery.
"""
import numpy as np

from .portrait_finish import CHANNELS, KNOTS
from .subject_finish import LUMA, _context, _infer, _regions, _tune

VERSION = 1


def features(image, boxes, sliders, iso):
    if image.ndim != 3 or image.shape[2] != 3 or min(image.shape[:2]) < 16 or image.dtype != np.uint8:
        raise ValueError("Expected a byte RGB preview")
    context, regions = _context(image, boxes, sliders, iso)
    light = image @ LUMA / 255
    h, w = light.shape
    core = light[h//3:5*h//6, w//3:2*w//3]
    surround = np.concatenate([light[:h//3].ravel(), light[h//3:, :w//5].ravel(),
                               light[h//3:, -w//5:].ravel()])
    # Look for a dark subject against a broad bright area. Suppress a single
    # light source, on-camera flash and tiny distant faces.
    bright = np.mean(surround > .80)
    level = np.percentile(core, 38)
    faces = [stats for _, stats in regions]
    if faces:
        largest = max(v[-1] for v in faces)
        primary = np.array([v for v in faces if v[-1] >= largest-1.4])
        subject = np.median(primary[:, 1])
        high = np.max(primary[:, 2])
    else:
        subject, high = level, np.percentile(core, 85)
    gap = np.percentile(surround, 65) - subject
    score = (np.clip((bright-.06)/.29, 0, 1) * np.clip((gap-.10)/.32, 0, 1)
             * np.clip((.60-subject)/.24, 0, 1))
    if not faces:
        score *= .42
    return np.r_[context, bright, level, subject, high, gap, score]


def _recovery_strength(image, boxes, vector):
    """Require joint evidence of underexposure before changing a portrait."""
    bright, core, subject, high, _, score = vector[-6:]
    if not vector[18]:
        return 0.
    regions = _regions(image.astype(float)/255., boxes)
    largest = max(v[-1] for _, v in regions)
    levels = [v[1] for _, v in regions if v[-1] >= largest-1.4]
    # Don't turn different complexions into an exposure problem.
    if np.ptp(levels) > .19 or high > .79 or subject >= .64:
        return 0.
    # A white backdrop can surround an evenly exposed portrait. If facial
    # midtones are already present, require corroboration in the foreground
    # or in the shadow distribution before lifting the whole frame.
    if subject >= .45 and core >= .45 and vector[2] > .55 and vector[6] < .10:
        return 0.
    shade = np.clip((.62-subject)/.16, 0., 1.)
    # A dark scene with a bright sky can have most of its background
    # below the shadow threshold. Account for these open-shade portraits.
    open_shade = np.clip((.54-vector[2])/.20, 0., 1.) * np.clip(bright/.20, 0., 1.)
    evidence = max(score, .85*open_shade*shade)
    if high > .68 or core > .60:
        evidence *= .25
    return float(evidence) if evidence >= .12 else 0.


def _target(sample):
    rgb, goal = sample["render"], sample["target"]
    skin = sample["skin"]
    if (rgb.ndim != 2 or rgb.shape[1] != 3 or rgb.shape != goal.shape
            or len(rgb) < 500 or skin.shape != (len(rgb),) or skin.dtype != bool
            or not np.isfinite(rgb).all() or not np.isfinite(goal).all()):
        raise ValueError("Invalid aligned RGB measurements")
    light = rgb @ LUMA
    error = goal-rgb
    change = error @ LUMA
    # Give central face pixels extra weight without relying on them in dark
    # regions where the face detector can include hair and clothing.
    valid = skin & (light > .12) & (light < .9)
    weight = 1 + valid * min(16, .25*len(light)/max(1, valid.sum()))
    out = []
    for x in KNOTS[1:-1]:
        band = np.maximum(0., 1.-abs(light-x/255)/.20)*weight
        center = 0.
        for _ in range(4):
            robust = band/np.maximum(.05, abs(change-center))
            center = (change @ robust)/(20+robust.sum())
        out.append(np.clip(center, -.16, .24))
    warmth = error[:, 0]-error[:, 2]
    for lo, hi in ((.22, .65), (.65, .91)):
        region = (light > lo) & (light < hi) & (np.ptp(rgb, axis=1) < .27)
        out.append(np.clip(np.median(warmth[region]), -.08, .08) if region.sum() >= 80 else 0.)
    return np.array(out)*255


def fit(rows):
    training = [(group, features(d["img"], d["boxes"], d["sliders"], d["iso"]), _target(d))
                for group, d in rows]
    return dict(version=VERSION, shoots=len({r[0] for r in training}), head=_tune(training))


def recover(model, image, boxes, sliders, iso, prior):
    if model.get("version") != VERSION:
        raise ValueError("Unsupported backlight profile")
    vector = features(image, boxes, sliders, iso)
    result = _infer(model["head"], vector)
    if result.shape != (7,):
        raise ValueError("Invalid backlight model")
    bright, core, _, high, _, _ = vector[-6:]
    strength = _recovery_strength(image, boxes, vector)
    if not strength:
        return dict(prior)
    # Reserve the strongest lift for genuinely separated foregrounds. A
    # partial lift also preserves intentional silhouettes and deep blacks.
    lift = np.clip(result[:5]*.70, [-3,-4,-5,-5,-5], [7,13,16,12,6])
    exposed = np.clip((high-.62)/.15, 0., 1.)
    sky = np.clip((vector[7]-.11)/.19, 0., 1.) * np.clip((.52-core)/.21, 0., 1.)
    score = min(1., strength*(1.+1.65*sky)) * (1.-.90*exposed)
    lift -= np.maximum(lift, 0.) * exposed * [.12, .55, .92, .84, .65]
    # A deep shadow in the centre corroborates the face measurement.
    depth = np.clip((.39-core)/.25, 0., 1.) * np.clip((bright-.35)/.4, 0., 1.)
    lift = np.maximum(lift, score*(1.+.48*depth)*np.array([37,48,42,24,3]))
    # Taper near an already bright face or a white dress, retain the light
    # and dark endpoints, and preserve separation in the midtones.
    risk = max(np.clip(vector[7]/.18, 0, 1), np.clip((bright-.40)/.4, 0, 1))
    lift[3:] -= np.maximum(lift[3:], 0.) * risk * [.50, .90]
    cast = vector[12]
    warmth = np.clip(.45*result[5:] + [1.5, 1.5], -4., 7.)
    warmth[1] = min(warmth[1], np.clip((.14-cast)*46, 0, 5))
    warm = np.interp(KNOTS, [0, 45, 128, 205, 255], [0, 0, *warmth, 0])
    color = np.outer([.78, -.12, -.44], warm)
    delta = np.r_[0., lift, 0.] + color
    out = dict(prior)
    for channel, key in enumerate(CHANNELS):
        values = np.asarray(prior[key], dtype=float)
        if (values.shape != (7, 2) or not np.array_equal(values[:, 0], KNOTS)
                or not np.isfinite(values).all()):
            raise ValueError("Expected seven calibrated curve points")
        y = values[:, 1]
        # Compose in the previous output space, not the input space.
        points = np.rint(y+np.interp(y, KNOTS, delta[channel]))
        lo = [0, 17, 61, 108, 154, 193, 255]
        hi = [0, 87, 146, 184, 218, 242, 255]
        points = np.clip(points, lo, hi)
        for i in range(1, 6):
            points[i] = max(points[i], points[i-1]+12)
        out[key] = [[int(x), int(v)] for x, v in zip(KNOTS, points)]
    # Avoid pushing already saturated reds on skin or stage lighting.
    # Distinguish an already saturated red from a clipped neutral sky.
    red = image[:, :, 0].astype(float)/255
    hot_red = np.mean((red > .95) & (red-image[:, :, 1]/255. > .16))
    headroom = np.clip(1.-hot_red/.07, 0, 1) * np.clip((.36-vector[11])/.18, 0, 1)
    out["Vibrance"] = int(min(100, prior["Vibrance"]+round(5*headroom)))
    # Lifting a low RGB value also reduces channel separation. Restore
    # some of that contrast without adding yellow to pale highlights.
    color_loss = np.clip((lift[1]-lift[3])/24, 0., 1.)
    out["Saturation"] = int(min(100, prior["Saturation"]+round((4+7*color_loss)*headroom)))
    return out
