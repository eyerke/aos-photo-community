"""Optional RAW reference and highlight protection for personal portraits.

Convert the sensor's as-shot gains to Camera Raw coordinates separately
from predicting an artistic white balance. No finished photographs are
used to learn the sensor conversion.
"""
import numpy as np

from .portrait_scene import _ramp


def _features(levels, daylight):
    # Normalizing by the daylight triplet matters even within a camera model.
    # The two log ratios separate the red-blue and green-magenta axes.
    try:
        gains = np.asarray(levels, float)
        white = np.asarray(daylight.split() if isinstance(daylight, str) else daylight, float)
    except (TypeError, ValueError):
        return None
    if (gains.shape != (4,) or white.shape != (3,)
            or not all(np.all((v > 0) & (v < 1.e6)) for v in (gains, white))):
        return None
    r, g, h, b = np.log(gains)-np.log(white[[0, 1, 1, 2]])
    u, v = r-b, r+b-g-h
    if abs(u) > 2 or abs(v) > 1:
        return None
    return np.array([1., u, v, u*u, u*v, v*v, u**3])


def fit(rows):
    """Fit reciprocal temperature and tint using paired RAW metadata."""
    groups = {}
    for row in rows:
        x = _features(row['levels'], row['daylight'])
        k, t = row['target']
        if (x is None or not row['camera'] or not row['shoot']
                or not 2000 <= k <= 16000 or not -120 <= t <= 120):
            raise ValueError("Invalid camera neutral sample")
        groups.setdefault(row['camera'], []).append((x, [1.e6/k, t], row['shoot']))
    if not groups:
        raise ValueError("No camera neutral samples")
    cameras = {}
    for camera, data in groups.items():
        features, targets, shoots = zip(*data)
        if len(data) < 12 or len(set(shoots)) < 3:
            raise ValueError("Need 12 neutral samples across three shoots per camera")
        # The cubic temperature term is poorly constrained for small bodies of data.
        size = 7 if len(data) >= 60 else 5
        x = np.array(features)[:, :size]
        if np.linalg.matrix_rank(x) < size:
            raise ValueError("Insufficient range of white balances")
        w = np.linalg.solve(x.T@x + 1.e-5*np.eye(size), x.T@targets)
        axes = x[:, 1:3]
        cameras[camera] = dict(weights=w.round(9).tolist(), count=len(data),
                               limits=[axes.min(0).tolist(), axes.max(0).tolist()])
    return dict(version=1, cameras=cameras)


def neutral(model, frame):
    """Return Kelvin and tint, declining missing or out-of-range metadata."""
    if model.get('version') != 1:
        raise ValueError("Invalid camera balance version")
    spec = model['cameras'].get(frame['camera'])
    x = _features(frame.get('wb_rggb'), frame.get('wb_daylight'))
    if not spec or x is None:
        return None
    w = np.asarray(spec['weights'], float)
    limits = np.asarray(spec['limits'], float)
    if (w.shape not in ((5, 2), (7, 2)) or not np.isfinite(w).all()
            or abs(w).max() > 1.e4 or limits.shape != (2, 2)
            or not np.isfinite(limits).all() or (limits[0] > limits[1]).any()):
        raise ValueError("Invalid camera balance coefficients")
    pad = np.array([.065, .045])
    if (x[1:3] < limits[0]-pad).any() or (x[1:3] > limits[1]+pad).any():
        return None
    reciprocal, tint = x[:len(w)] @ w
    if 62.5 <= reciprocal <= 500 and -120 <= tint <= 120:
        return 1.e6/reciprocal, float(tint)
    return None


def reference(linear, boxes, settings, frame):
    """Meter a neutral native development independently of the style transform."""
    import cv2
    from .pipeline import apply_develop
    from .portrait_scene import measure
    from .raw_decode import render_camera

    h, w = linear.shape[:2]
    scale = min(1., 480/max(h, w))
    reduced = cv2.resize(linear, (max(1, round(w*scale)), max(1, round(h*scale))),
                         interpolation=cv2.INTER_AREA)
    image = apply_develop(reduced, {}, camera=render_camera(frame))
    preview = np.rint(np.clip(image*255, 0, 255)).astype(np.uint8)
    # Only the face and luminance measurements are used from this pass.
    fields = (np.zeros(preview.shape[:2], np.float32), None)
    return measure(preview, fields, boxes, settings, frame.get('iso') or 100)


def adjust(settings, info, raw, camera, ev):
    """Return editable controls and strength of the separate sunset brush."""
    out = settings.copy()
    if info['scene'] == 'flash' or camera is None:
        return out, 0.
    daylight = _ramp(ev, 6., 9.)
    golden = daylight*_ramp(info['warmth'], 11., 25.)*_ramp(info['light'][2], 57., 80.)
    golden *= 1.-_ramp(info['foliage'], .10, .38)
    face, start = info['face'], raw['face']
    k, tint = camera
    shift = 1.e6/k-1.e6/settings['Temperature']
    # Large differences under tungsten or very orange faces are evidence
    # that the learned style doubled the ambient cast. Small differences
    # are common under intentional warm lighting. Preserve those.
    # A well-lit stage can have daylight-like EV even at 3200 K.
    ambient = 1.-_ramp(ev, 8.5, 11.) if info['scene'] == 'interior' else 1.-daylight
    indoor = ambient*_ramp(4800-k, 200, 1050)
    golden *= 1.-indoor
    amber = _ramp(info['yellow'], 28., 38.) if face is not None else 0.
    trust = indoor*max(_ramp(shift, 27., 49.), amber*_ramp(shift, 5., 20.))
    if face is not None:
        trust *= _ramp(info['yellow'], 8., 22.)
    # A color estimate from a face lifted several stops is unreliable.
    # Do not replace the prior white balance in deep recovery.
    recovery = _ramp(settings['Exposure2012'], 1.05, 1.65)
    if start is not None:
        trust *= 1.-recovery*(1.-_ramp(start, 25., 45.))
    tungsten = trust
    # A near-neutral bright area and a warm face give a second, weaker
    # check in daylight. Do not neutralize a golden background.
    cast = _ramp(info['cast'], 5., 10.)*_ramp(shift, 2., 11.)
    if face is not None:
        # Preserve intentional sunset warmth when the starting camera
        # neutral is cool and the style intentionally warms daylight.
        cast *= _ramp(k, 4300., 4900.)*(1.-indoor)
        trust = max(trust, .54*cast*_ramp(face, 64., 74.)*(1.-golden)
                    *_ramp(settings['Exposure2012'], .12, .47))
    change = np.clip(shift, -85., 85.)*trust
    out['Temperature'] = int(round(1.e6/(1.e6/settings['Temperature']+change)))
    out['Tint'] = int(round(settings['Tint']+trust*np.clip(tint-settings['Tint'], -30., 30.)))
    # A white sky alone is never a reason to reduce exposure. Compare
    # the original subject against its proposed rendition before backing off.
    if start is not None and face is not None:
        ready = _ramp(start, 45., 58.)
        pressure = _ramp(face, 66., 78.)
        fallback = ready*pressure*_ramp(face-start, 5., 15.)
    elif start is None and face is None:
        fallback = _ramp(raw['light'][1], 46., 68.)*_ramp(info['hot'], .19, .47)
    else:
        fallback = 0.
    # If the base recipe is already taking light away, don't double it.
    lift = _ramp(settings['Exposure2012'], .06, .46)
    lit = 0. if face is None else _ramp(face, 76., 84.)*_ramp(start or 0., 56., 65.)
    fallback *= max(lift, lit) if settings['Exposure2012'] > 0 else 0.
    if info['scene'] == 'golden':
        fallback *= .40+.60*lit
    # Preserve dark faces and the photographer's softness and color controls.
    safe = _ramp(min(face, start+15), 54., 68.) if face is not None and start is not None else fallback
    highlights = lift*safe*_ramp(info['hot']-raw['hot'], .08, .32)
    cut = min(.36, fallback*(.10+.38*max(settings['Exposure2012'], 0.)))
    if tungsten:
        # Cooling the cast already removes some light. At high recovery,
        # a strong disagreement without a resolved face often indicates a
        # dark venue with small pools of light. Retain the atmosphere.
        cut *= 1.-.6*tungsten
        if face is None and start is None:
            cut = max(cut, .42*tungsten*_ramp(settings['Exposure2012'], .85, 1.5))
    out['Exposure2012'] = round(max(-5., settings['Exposure2012']-cut), 2)
    out['Contrast2012'] = round(settings['Contrast2012']*(1.-.16*fallback))
    out['Highlights2012'] = max(-100, round(settings['Highlights2012']-8.*highlights))
    out['Whites2012'] = max(-100, round(settings['Whites2012']-3.*highlights))
    return out, golden
