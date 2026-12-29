"""Local scene metering for calibrated portraits.

Predict two different residuals. The personal target is the approved export
minus the incoming native edit. The rendering target is Camera Raw minus the
native preview at identical settings. Never learn style from renderer error.
"""
import cv2
import numpy as np


SCENES = ('flash', 'backlit', 'golden', 'interior', 'shade', 'overcast', 'daylight')
FEATURES = 26


def _ramp(value, low, high):
    return float(np.clip((value-low)/(high-low), 0., 1.))


def describe(lab, face, person, settings, iso, flash=False):
    """Common measurements for registered training pixels and upright previews."""
    l, a, b = lab.T
    if (len(l) < 40 or not np.isfinite(lab).all() or not np.isfinite(person).all()
            or face.shape != l.shape or person.shape != l.shape):
        raise ValueError("Expected aligned portrait pixels")
    bg = person < .12
    mid = (l > 20) & (l < 93)
    foreground = person > .70
    visible = face & (l > 10) & (l < 96)
    has_face = visible.sum() >= 25
    outside = lab[bg] if bg.mean() > .03 else lab
    light = np.percentile(l, [12, 50, 90])
    backdrop, green, warmth = np.median(outside, axis=0)
    skin, red, yellow = np.median(lab[visible], axis=0) if has_face else (57., 15., 18.)
    separation = backdrop-skin if has_face else 0.
    foliage = np.mean((a < -8) & (b > 14) & bg & mid)
    hot = np.mean(l > 91)
    neutral = (l > 60) & (l < 94) & (np.abs(a) < 8) & (np.abs(b) < 15)
    cast = np.median(b[neutral]) if neutral.mean() > .015 else 0.
    exposure, kelvin = settings['Exposure2012'], settings['Temperature']
    # Soft membership avoids a jump between two adjacent frames.
    scores = np.array([
        float(flash), _ramp(separation, 6, 29)*.8 + .2*_ramp(hot, .04, .3),
        _ramp(warmth, 17, 36)*_ramp(light[2], 65, 96)*(1-_ramp(foliage, .15, .5)),
        max(_ramp(iso, 350, 1800), _ramp(5200-kelvin, 200, 1650)),
        max(_ramp(foliage, .06, .4), _ramp(18-yellow, 3, 15) if has_face else 0.),
        (1-_ramp(light[2]-light[0], 48, 77))*(1-_ramp(abs(warmth), 6, 23)),
        .27])
    if flash:
        scores[1:] = 0.
    scores /= scores.sum()
    features = np.r_[1., (light-[20, 55, 90])/[21, 24, 17], hot*3,
                     (backdrop-56)/27, green/14, (warmth-15)/22, (skin-57)/16,
                     (red-15)/12, (yellow-18)/15, separation/30, foliage*3,
                     foreground.mean()*2, cast/9, (exposure-.8)/1.25, (kelvin-6100)/1800,
                     (settings['Tint']-9)/13, np.log2(max(1., iso)/200)/3, scores]
    if len(features) != FEATURES or not np.isfinite(features).all():
        raise ValueError("Invalid scene measurements")
    return dict(x=np.clip(features, -2., 2.), scene=SCENES[int(scores.argmax())],
                backdrop=backdrop, foliage=foliage, light=light, face=skin if has_face else None,
                red=red, yellow=yellow, hot=hot, separation=separation, cast=cast,
                person=float(foreground.mean()), warmth=float(warmth))


def _solve(x, y, groups, penalty, *, intercept=True):
    # Robust regression with equal weight per shoot, even for large bursts.
    _, indices, counts = np.unique(groups, return_inverse=True, return_counts=True)
    base = 1./counts[indices]
    reg = np.eye(x.shape[1])*penalty
    if intercept:
        reg[0, 0] = .01
    weights = base
    for _ in range(4):
        a = x.T*(weights/weights.sum())
        coef = np.linalg.solve(a@x+reg, a@y)
        error = np.linalg.norm(y-x@coef, axis=1)
        weights = base*np.minimum(1., 4.5/np.maximum(error, 1.e-7))
    return coef


def fit(rows):
    """Select shrinkage using held-out shoots. Persist coefficients only."""
    rows = list(rows)
    model = dict(version=1, count=len(rows), heads={})
    for name in ('scene', 'face', 'background', 'preview'):
        part = [r for r in rows if r.get(name) is not None]
        x = np.array([r['x'] for r in part], float)
        y = np.array([r[name] for r in part], float)
        groups = np.array([r['shoot'] for r in part])
        shoots = np.unique(groups)
        if (len(part) < 20 or len(shoots) < 4 or x.shape != (len(part), FEATURES)
                or y.shape != (len(part), 3) or not np.isfinite(x).all() or not np.isfinite(y).all()):
            raise ValueError('Insufficient aligned portrait examples')
        penalties = (.05, .25, 1., 4.)
        errors = []
        for shoot in shoots:
            test = groups == shoot
            pred = np.stack([x[test]@_solve(x[~test], y[~test], groups[~test], p)
                             for p in penalties], axis=1)
            errors.append(np.mean(np.abs(y[test, None, :]-pred), axis=0))
        best = penalties[int(np.argmin(np.mean(errors, axis=(0, 2))))]
        model['heads'][name] = dict(weights=_solve(x, y, groups, best).round(7).tolist(),
                                    count=len(part), shoots=len(shoots), penalty=best)
    return model


def predict(model, info):
    if model.get('version') != 1:
        raise ValueError('Unknown scene profile')
    out = {}
    for name in ('scene', 'face', 'background', 'preview'):
        weights = np.asarray(model['heads'][name]['weights'], float)
        if weights.shape != (FEATURES, 3) or not np.isfinite(weights).all() or np.max(abs(weights)) > 100:
            raise ValueError('Invalid scene weights')
        out[name] = np.clip(info['x']@weights, -12., 12.)
    return out


def measure(preview, fields, boxes, settings, iso, flash=False):
    person, _ = fields
    h, w = person.shape
    lab = cv2.cvtColor(preview.astype(np.float32)/255., cv2.COLOR_RGB2LAB)
    yy, xx = np.ogrid[:h, :w]
    face = np.zeros((h, w), bool)
    for x, y, a, b in boxes:
        if min(a*w, b*h) < 8 or not np.isfinite([x,y,a,b]).all():
            continue
        face |= ((xx/w-x-.5*a)/(.325*a))**2+((yy/h-y-.52*b)/(.39*b))**2 < 1
    return describe(lab.reshape(-1, 3), face.ravel(), person.ravel(), settings, iso, flash)


def calibrate(matrix, residual, *, gain=.42):
    """The third camera basis is 4Y(1-Y), preserving the black and white endpoints."""
    if not 0 <= gain <= 1:
        raise ValueError("Invalid midtone response gain")
    m = np.asarray(matrix, float).copy()
    m[2] = np.clip(m[2] + np.clip(residual*gain/100., -.032, .032), -2., 2.)
    return m.round(6).tolist()


def adjust(settings, info, prediction):
    """Spend only the shared part of the correction on the whole frame."""
    out = settings.copy()
    bright = info['hot']
    dark_subject = (info['face'] is not None and info['face'] < 51 and info['separation'] > 14)
    recovery = _ramp(settings['Exposure2012'], 1.2, 2.25)
    brightness, tint, warmth = prediction['scene']
    # Bias towards the prior for uncertain scenes and disagreement between
    # face and background. Retain small corrections around the middle tones.
    low_key = _ramp(55-info['light'][1], 5., 34.)
    dim = _ramp(59-info['face'], 0., 23.) if info['face'] is not None else 0.
    delta = np.clip(.24*brightness/25., -.095, .11)
    if dim:
        delta = max(delta, .105*dim*low_key)
    if info['scene'] in ('shade', 'golden', 'backlit'):
        delta = max(delta, -.015)
    if dark_subject:
        delta = max(delta, -.035)
    if delta < 0:
        delta *= 1.-recovery*.86
    else:
        delta *= 1.-_ramp(bright, .12, .4)
    # Preserve the dark environment of a brightly lit portrait. Let local
    # exposure do the rest rather than flattening the contrast of the scene.
    if info['face'] is not None:
        spotlight = _ramp(info['face'], 63, 78)*_ramp(-info['separation'], 14, 33)
        delta -= .15*spotlight*(1.-recovery)
    out['Exposure2012'] = round(float(np.clip(settings['Exposure2012']+delta, -5, 5)), 2)
    # Small reciprocal-temperature move. Keep intentional sunset/ambient colors.
    tungsten = _ramp(5250-settings['Temperature'], 0, 1150)
    excess = _ramp(info['yellow'], 23., 36.)
    cool = _ramp(15.-info['yellow'], 0., 12.)
    shift = np.clip(.30*warmth + 3.8*cool - 9*tungsten - 4*excess, -12., 6.)
    kelvin = 1.e6/(1.e6/settings['Temperature']-shift)
    out['Temperature'] = int(round(np.clip(kelvin, max(2000, settings['Temperature']-320),
                                                min(16000, settings['Temperature']+320))))
    out['Tint'] = int(round(np.clip(settings['Tint']+np.clip(tint*.45-2*tungsten, -3., 3.), -120, 120)))
    out['Highlights2012'] = int(np.clip(settings['Highlights2012']-round(
        4*_ramp(bright, .13, .46)), -100, 100))
    return out


def _face_controls(brush, lab, person, info, prediction, global_ev):
    name, points, radius, ev, temp, tint, sat = brush
    u, v = points[0]
    h, w = person.shape
    scale = max(w, h)*radius
    yy, xx = np.ogrid[:h, :w]
    inside = ((xx-u*w)**2+(yy-v*h)**2 < (.43*scale)**2) & (person > .60)
    samples = lab[inside]
    if len(samples) < 18:
        return brush
    l, red, yellow = np.median(samples, axis=0)
    # The learned correction is a residual on the earlier recipe. Keep the
    # complexion and meter each group member independently.
    shade = _ramp(info['backdrop']-l, 12, 35)
    headroom = 1-_ramp(np.percentile(samples[:,0], 90), 74, 91)
    if info['scene'] == 'flash':
        shade = 0.
    ev += .18*shade*_ramp(59-l, 2., 22.)*headroom
    if info['scene'] != 'flash':
        ev += .09*headroom*_ramp(61-l, 0., 17.)*_ramp(info['backdrop']-l, -15, 7)
    ev -= .06*_ramp(l, 70., 83.)
    ev -= .6*global_ev
    cool = _ramp(19-yellow, 1, 15)
    temp += .6*prediction['face'][2]*cool - .45*max(0., yellow-22)
    # Keep warmth in the rim light, but don't double it on faces. In open
    # shade, use a smaller correction and taper it on already bright skin.
    if info['scene'] == 'golden':
        ev += .125*(1-_ramp(l, 68., 81.))
        temp -= 7.*_ramp(yellow, 7., 17.)
    elif info['scene'] == 'shade':
        ev += .115*_ramp(69-l, 0., 12.)
        temp -= 4.5*_ramp(yellow, 11., 20.)
    tint += 1.25*max(0., 9-red)
    if ev > 0:
        ev *= headroom
    sat -= .34*max(0., red-20)
    return (name, points, radius, *_bounded(ev, temp, tint, sat))


def _bounded(ev, temp, tint, sat):
    return tuple(round(float(v), 3) for v in
                 np.clip([ev, temp, tint, sat], [-.46, -22, -18, -18], [.46, 23, 18, 15]))


def local_edits(preview, fields, boxes, brushes, info, prediction, global_ev, recovery, *, golden=0.):
    """Build disjoint grid centers and leave a guard band around uncertain edges."""
    person, skin = fields
    if np.mean(person > .8) < .01:
        return []
    lab = cv2.cvtColor(preview.astype(np.float32)/255., cv2.COLOR_RGB2LAB)
    result = [_face_controls(b, lab, person, info, prediction, global_ev)
              for b in brushes if b[0] == 'Face']
    h, w = person.shape
    step = max(1, round(max(w, h)/49))
    reach = step*1.54
    y, x = np.mgrid[step//2:h:step, step//2:w:step]
    protect = (skin > .08).astype(np.uint8)
    for u, v, a, b in boxes:
        if 0 < a <= 1 and 0 < b <= 1 and max(abs(u), abs(v)) <= 1:
            cv2.rectangle(protect, (int(u*w), int(v*h)), (int((u+a)*w), int((v+b)*h)), 1, -1)
    for _, points, radius, *_ in result:
        u,v = points[0]
        cv2.circle(protect, (round(u*w), round(v*h)), round(max(h,w)*radius), 1, -1)

    def interior(cover):
        mask = (cover & (protect == 0)).astype(np.uint8)
        return cv2.distanceTransform(mask, cv2.DIST_L2, 5)[y,x] > reach+1

    def paint(name, mask, ev, temp=0., tint=0., sat=0.):
        if mask.sum() < 5 or mask.sum() > 2500:
            return
        controls = _bounded(ev, temp, tint, sat)
        if not any(controls):
            return
        points = list(zip(((x[mask]+.5)/w).tolist(), ((y[mask]+.5)/h).tolist()))
        result.append((name, points, reach/max(w,h), *controls))

    l, a, b = np.moveaxis(cv2.GaussianBlur(lab, (0,0), .52*step)[y,x], -1, 0)
    neutral = np.hypot(a, b) < 14
    subject = interior(person > .83)
    # Bright neutral fabric is only a proxy for light clothing.
    textile = subject & neutral & (l > 76) & (l < 98)
    paint('Clothing', textile, -.12*_ramp(info['hot'], .025, .3))
    subject_ev = next((t[3] for t in brushes if t[0] == 'Subject'), 0.)
    paint('Subject', subject & ~textile & (l > 13) & (l < 78),
          subject_ev+.07*_ramp(info['separation'], 13., 38.)-.45*global_ev)
    clear = interior(person < .10)
    sky = clear & (y < h*.55) & (l > 73) & (l < 98) & (b < 6) & (a < 9)
    paint('Sky', sky, -.15*_ramp(info['hot'], .035, .32), 1.)
    clear &= ~sky & (l > 21) & (l < 96) & ~(neutral & (l > 82))
    foliage = clear & (a < -8) & (b > 13)
    blue = clear & (b < -6) & (np.abs(a) < 12)
    density = np.clip((1.45-recovery)/.63, 0., 1.)
    correction = np.clip(.27*prediction['background'][0]/24. - .50*global_ev, -.10, .09)
    if info['scene'] in ('shade', 'golden', 'backlit'):
        correction = max(correction, 0.)
    if info['face'] is not None:
        correction -= .11*_ramp(-info['separation'], 12, 34)*_ramp(info['face'], 60, 76)
    paint('Foliage', foliage, density*(-.21+correction), 0., 3.*density, -2.*density)
    paint('Background', blue, density*(-.07+correction), 5.*density)
    remaining = clear & ~foliage & ~blue
    golden *= 1.-_ramp(recovery, 1., 1.65)
    if golden > 0:
        # Keep sunset light away from skin, shirts, green foliage and sky.
        # Reserve only interior points so feathered dabs stay off the subject.
        amber = remaining & (a > -6) & (b > 16) & (l > 40) & (l < 91)
        if amber.sum() >= 5:
            paint('Background', amber, density*(-.105+correction), density+4.*golden,
                  golden, -3.*golden*_ramp(info['warmth'], 21., 36.))
            remaining &= ~amber
    paint('Background', remaining, density*(-.105+correction), density)
    return result


def plan(model, rgb, boxes, settings, iso, flash=False):
    from .portrait_regions import preview_regions
    preview, fields = preview_regions(rgb, boxes)
    info = measure(preview, fields, boxes, settings, iso, flash)
    prediction = predict(model, info)
    return info, prediction, adjust(settings, info, prediction)
