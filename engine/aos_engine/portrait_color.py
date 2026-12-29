"""Personal skin response and portable selective color, in upright image space."""
import cv2
import numpy as np


def _features(rgb):
    r, g, b = np.moveaxis(rgb, -1, 0)
    light = .2126*r + .7152*g + .0722*b
    mid = 4*light*(1-light)
    return np.stack((mid, mid*(2*light-1), mid*(r-g), mid*(b-g)), axis=-1)


def _code(settings):
    return np.clip([1., (settings['Temperature']-5800)/2200, (settings['Tint']-10)/18], -1.4, 1.4)


def fit(samples):
    """Fit aligned native -> Camera Raw RGB pairs, equal mass per frame.

    Supply registered face samples in sRGB, with the same recipe in both
    renderers. The photographer's reference edit is never a renderer target.
    """
    xs, ys, weights = [], [], []
    for native, adobe, controls in samples:
        a, b = np.asarray(native, float), np.asarray(adobe, float)
        if (a.shape != b.shape or a.ndim != 2 or a.shape[1] != 3 or
                not all(np.all((v >= 0) & (v <= 1)) for v in (a, b))):
            raise ValueError('Invalid paired skin samples')
        if len(a) < 40:
            continue
        xs.append(np.kron(_code(controls), _features(a)))
        ys.append(b-a)
        weights.append(np.full(len(a), 1./len(a)))
    if len(xs) < 8:
        raise ValueError('Insufficient aligned faces')
    x, y = np.vstack(xs), np.vstack(ys)
    base = w = np.concatenate(weights)
    for _ in range(4):
        a = x.T*(w/w.sum())
        coeff = np.linalg.solve(a@x + .012*np.eye(12), a@y)
        error = np.linalg.norm(x@coeff-y, axis=1)
        w = base*np.minimum(1., .052/np.maximum(1.e-7, error))
    if not np.isfinite(coeff).all():
        raise ValueError('Invalid skin fit')
    return dict(version=1, count=len(xs), weights=coeff.reshape(3, 4, 3).round(7).tolist())


def valid(matrix):
    return (isinstance(matrix, list) and len(matrix) == 4 and
            all(isinstance(row, list) and len(row) == 3 and
                all(type(v) in (int, float) and abs(v) <= .3 for v in row) for row in matrix))


def freeze(model, settings):
    weights = model.get('weights')
    if (model.get('version') != 1 or not isinstance(weights, list) or
            len(weights) != 3 or not all(valid(m) for m in weights)):
        raise ValueError('Invalid portrait color model')
    matrix = np.tensordot(_code(settings), weights, axes=1)
    result = np.clip(matrix, -.3, .3).round(7).tolist()
    if not valid(result):
        raise ValueError('Invalid portrait color response')
    return result


def render(rgb, local, matrix):
    """Approximate measured local slider response. Only touch painted pixels."""
    selected = np.any(local != 0, axis=-1)
    if not selected.any():
        return
    v = np.clip(rgb[selected], 0., 1.)
    temp, tint, sat, face = local[selected].T
    r, g, b = v.T
    light = .2126*r + .7152*g + .0722*b
    mid = 4*light*(1-light)
    if matrix is not None and face.any():
        # Fade out neutral highlights and the blue end of the gamut.
        gate = np.clip((r-b+.025)*9, 0., 1.)*np.clip((r-g+.035)*14, 0., 1.)
        delta = np.clip(_features(v)@np.asarray(matrix, np.float32), -.085, .085)
        v += delta*(gate*face)[:, None]
    # RGB changes measured at +20 temp and +20 tint, scaled by midtone headroom.
    warm = np.array([11., 2., -11.], np.float32)
    magenta = np.array([3., -3., 1.], np.float32)
    v += (mid/(20*255))[:, None]*(temp[:, None]*warm + tint[:, None]*magenta)
    v += (v-light[:, None])*(sat/100)[:, None]
    rgb[selected] += v-np.clip(rgb[selected], 0., 1.)


def _faces(lab, boxes, person):
    h, w = person.shape
    long = max(h, w)
    result = []
    outside = lab[person < .08, 0]
    backdrop = np.percentile(outside, 70) if len(outside) > .04*h*w else 0.
    for x, y, a, b in sorted(boxes, key=lambda z: -z[2]*z[3]):
        if not np.isfinite([x, y, a, b]).all() or min(a*w, b*h) < 10 or max(a, b) > 1:
            continue
        u, v = x+.5*a, y+.53*b
        radius = min(.22, .72*max(a*w, b*h)/long)
        if not (0 < u < 1 and 0 < v < 1) or any(
                np.hypot((u-i)*w, (v-j)*h) < .76*(radius+r)*long for i,j,r in result):
            continue
        yy, xx = np.ogrid[:h, :w]
        center = (((xx/w-u)/(.36*a))**2 + ((yy/h-v)/(.38*b))**2 < 1)
        sample = lab[center & (person > .55)]
        if len(sample) < max(25, .5*center.sum()):
            continue
        l, red, yellow = sample.T
        # Use the face location to admit shaded and green-lit skin excluded
        # by a strictly warm hue classifier. Ignore deep shadows and speculars.
        ok = (l > 14) & (l < 94) & (red > -7) & (red < 44) & (yellow > -18) & (yellow < 56)
        if ok.sum() < .45*len(l):
            continue
        level, a_star, b_star = np.median(sample[ok], axis=0)
        if a_star < 2 and b_star < 3:
            continue
        temp = np.clip(4.5 + .86*max(0., 17-b_star) - 1.1*max(0., b_star-27), -10., 21.)
        tint = np.clip(.8*(12-a_star) - .24*temp, -9., 13.)
        sat = np.clip(-.65*max(0., a_star-24) - .45*max(0., b_star-34), -10., 0.)
        ev = -.007*max(0., level-50)
        if level < 48 and backdrop > level+20 and np.percentile(l, 90) < 78:
            ev = min(.24, (48-level)*.014, (backdrop-level-20)*.009)
        result.append((u, v, radius))
        yield ('Face', [(float(u), float(v))], float(radius),
               *(round(float(z), 3) for z in (ev, temp, tint, sat)))
        if len(result) == 16:
            break


def strokes(preview, fields, boxes, subject_ev, *, recovery=None):
    """Keep individual face casts separate from selective background density."""
    person, skin = fields
    h, w = person.shape
    if np.mean(person > .8) < .01:
        return []
    lab = cv2.cvtColor(preview.astype(np.float32)/255, cv2.COLOR_RGB2LAB)
    brushes = list(_faces(lab, boxes, person))
    density = 1.
    if recovery is not None:
        # Strong positive global exposure suggests recovery of a dark capture.
        # Avoid pulling the environment straight back down. A white seamless
        # backdrop needs no density adjustment or patterned brush texture.
        density = float(np.clip((1.38-recovery)/.54, 0., 1.))
        if density < .1:
            return brushes
        subject_ev *= density
    if np.mean(person < .1) < .04:
        return brushes
    # Guard even unresolved faces and uncertain matte edges against spill.
    protect = (person > .10).astype(np.uint8)
    face = (skin > .12).astype(np.uint8)
    for x, y, a, b in boxes:
        if np.isfinite([x, y, a, b]).all() and 0 < a <= 1 and 0 < b <= 1 and max(abs(x),abs(y)) <= 1:
            cv2.rectangle(face, (int(x*w), int(y*h)), (int((x+a)*w), int((y+b)*h)), 1, -1)
    step = max(1, round(max(w,h)/49))
    # A wider dab closes holes near the diagonals of a square sampling grid.
    reach = 1.16 if recovery is None else 1.55
    radius = reach*step/max(h,w)
    y, x = np.mgrid[step//2:h:step, step//2:w:step]
    def paint(name, mask, ev, temp=0, tint=0):
        points = list(zip(((x[mask]+.5)/w).tolist(), ((y[mask]+.5)/h).tolist()))
        if 5 <= len(points) <= 2500:
            brushes.append((name, points, radius, float(round(ev, 3)), float(temp), float(tint), 0.))
    if abs(subject_ev) >= .025:
        interior = ((person > .83) & (face == 0)).astype(np.uint8)
        paint('Subject', cv2.distanceTransform(interior, cv2.DIST_L2, 5)[y,x] > (step if recovery is None else reach*step), subject_ev)
    clear = cv2.distanceTransform(1-(protect | face), cv2.DIST_L2, 5)[y,x] > max(1.2, reach)*step
    light, red, yellow = np.moveaxis(cv2.GaussianBlur(lab, (0, 0), step*.48)[y, x], -1, 0)
    clear &= (light > 25) & (light < 96)
    foliage = clear & (red < -8) & (yellow > 13)
    blue = clear & (yellow < -6) & (np.abs(red) < 12)
    if recovery is not None:
        neutral = clear & (light > 80) & (np.hypot(red, yellow) < 10)
        clear &= ~neutral
        blue &= clear
    paint('Background', foliage, -.24*density, 0., 3.*density)
    paint('Background', blue, -.08*density, 6.*density, 0.)
    paint('Background', clear & ~foliage & ~blue, -.12*density, density, 0.)
    return brushes


def cast_matrix(frame, settings, sensor):
    """Compensate extreme magenta as-shot gains before the linear develop pass.

    R/B varies widely across daylight temperatures. The product of normalized
    red and blue is much more stable. Only correct an outlier if the recipe
    also calls for a substantial move away from that magenta illuminant.
    """
    levels = frame.get('wb_rggb')
    if frame.get('camera') != 'ILCE-7M3' or not levels or len(levels) != 4:
        return None
    r, g, h, b = map(float, levels)
    if not (0 < min(g,h) and np.isfinite([r,g,h,b]).all() and
            1.8 < r/g < 3.6 and 1.1 < b/h < 2.1):
        return None
    product = (r/g)*(b/h)
    strength = np.clip((product-3.94)/.43, 0., 1.)*np.clip((23-settings['Tint'])/15, 0., 1.)
    if strength < .1:
        return None
    m = np.asarray(sensor, float)
    if m.shape != (3, 3) or not np.isfinite(m).all() or np.linalg.cond(m) > 8:
        raise ValueError('Invalid sensor color space')
    gain = 1 + strength*(max(.87, np.sqrt(3.68/product))-1)
    correction = (m @ np.diag([gain, 1., gain]) @ np.linalg.inv(m)).round(7).tolist()
    if not valid_cast(correction):
        raise ValueError('Unsafe sensor transform')
    return correction


def valid_cast(correction):
    return (isinstance(correction, list) and len(correction) == 3 and
            all(isinstance(row, list) and len(row) == 3 and
                all(type(v) in (int, float) and abs(v) < 2 and abs(v-int(i == j)) <= .2
                    for j, v in enumerate(row)) for i, row in enumerate(correction)))


def linear_cast(image, rows):
    if not rows or not any(r.get('source') == 'xmp' for r in rows):
        return image
    matrix = (rows[0].get('native_finish') or {}).get('linear_cast')
    if not valid_cast(matrix):
        return image
    return cv2.transform(image, np.asarray(matrix, np.float32))


def recover(settings, meter):
    """Soften steep contrast only where a large lift still leaves dark midtones."""
    strength = np.clip((settings['Exposure2012']-2.05)/.85, 0., 1.)
    strength *= np.clip((.65-meter['mid'])/.2, 0., 1.)
    strength *= np.clip((.29-meter['white'])/.22, 0., 1.)
    if strength == 0 or meter['subject'] < .05:
        return settings
    def shift(key, delta):
        return int(np.clip(round(settings[key]+delta*strength), -100, 100))
    return dict(settings, Exposure2012=round(min(5., settings['Exposure2012']+.34*float(strength)), 2),
                Contrast2012=shift('Contrast2012', -13), Shadows2012=shift('Shadows2012', 17),
                Highlights2012=shift('Highlights2012', -10))


def background_gain(strip, developed, ev):
    """Replace display gamma gain with the response measured in Camera Raw.

    Only the selective density layer changes. Fit on registered background
    samples with and without the same exposure adjustment. The polynomial
    models change per stop, in display RGB. Fade at black and white so a
    masked edit cannot paint color onto a clipped neutral area.
    """
    mask = ev < 0.
    if not mask.any():
        return
    v = np.clip(strip[mask], 0., 1.)
    r, g, b = v.T
    y = .2126*r + .7152*g + .0722*b
    slope = np.array([[.1188, .1378, .0549], [.4278, .3908, .4076],
                      [-.4669, -.4472, -.3133], [.1698, -.0298, .1167],
                      [-.1514, -.1258, -.0612]], np.float32)
    x = np.column_stack((np.ones_like(y), y, y*y, r-y, b-y))
    amount = np.clip(ev[mask], -.5, 0.)[:, None]
    corrected = np.maximum(0., v + amount*np.clip(x@slope, 0., .35))
    blend = np.clip(np.minimum(y, 1-y)/.1, 0., 1.)
    developed[mask] += (corrected-v*np.exp2(amount/2.2))*blend[:, None]
