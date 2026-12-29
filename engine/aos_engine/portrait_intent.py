"""Small corrections to the calibrated portrait prior, in exposure stops.

Use only measurements available at prediction time. The model learns from
previously registered Adobe renders and finished exports. No gallery metadata,
face coordinates or source paths are written into the fitted coefficients.
"""
from datetime import datetime

import numpy as np

from .portrait_scene import _ramp, _solve


def face_scale(boxes):
    """Largest resolved face, independent of the number of other subjects."""
    return max((float(np.sqrt(w*h)) for x, y, w, h in boxes
                if 0 < w <= 1 and 0 < h <= 1 and 0 <= x+w/2 <= 1 and 0 <= y+h/2 <= 1),
               default=0.)


def composition(info, boxes):
    size = face_scale(boxes)
    resolved = info['face'] is not None
    close = _ramp(size, .14, .36) if resolved else 0.
    coverage = info['person']
    # A missing face by itself is weak evidence. Look for a person in
    # context with an illuminated background, and room to preserve shadow.
    environment = (_ramp(coverage, .012, .07) * (1-_ramp(coverage, .24, .65))
                   * (1-_ramp(size, 0., .075)) * _ramp(info['backdrop'], 35, 60))
    return size, close, environment


def vector(info, boxes):
    # Anchor ordinary portraits at zero EV change. Estimate only the
    # composition-dependent residuals that transferred across shoots.
    return np.array([float(info['face'] is None), composition(info, boxes)[1]])


def fit(rows):
    """Choose conservative shrinkage by predicting one entire shoot at a time."""
    rows = list(rows)
    groups = np.asarray([r['shoot'] for r in rows])
    shoots = np.unique(groups)
    x = np.asarray([vector(r['comp'], r['boxes']) for r in rows])
    # The target is a signed change in L*. Keep human skin influential in
    # a close crop without teaching a single ideal complexion.
    y = []
    for row in rows:
        target = row['scene'][0]
        if row.get('face') is not None:
            close = composition(row['comp'], row['boxes'])[1]
            target += (.18+.22*close)*(row['face'][0]-target)
        y.append([target])
    y = np.asarray(y)
    if (len(shoots) < 5 or len(rows) < 30 or not np.isfinite(x).all()
            or not np.isfinite(y).all() or any(not s for s in shoots)):
        raise ValueError("Need finite portrait samples from at least five shoots")
    penalties = [.05, .2, .8, 3.]
    errors = []
    for shoot in shoots:
        test = groups == shoot
        preds = [x[test] @ _solve(x[~test], y[~test], groups[~test], p, intercept=False) for p in penalties]
        errors.append([np.mean(abs(y[test]-v)) for v in [*preds, np.zeros_like(y[test])]])
    losses = np.mean(errors, axis=0)
    best = int(np.argmin(losses[:-1]))
    # Fall back to the established global settings if the learned residual
    # fails to improve on zero on held-out shoots.
    weights = _solve(x, y, groups, penalties[best], intercept=False)[:, 0]
    if losses[best] >= losses[-1]:
        weights[:] = 0.
    return dict(version=1, count=len(y), shoots=len(shoots), penalty=penalties[best],
                weights=weights.round(7).tolist(), validation=losses.round(5).tolist())


def adjust(model, info, boxes, settings, suggested, gallery_ev=0., *, ev=11.):
    """Retain the 188 base, the 200 color cues and a bounded light correction."""
    weights = np.asarray(model['weights'], float)
    x = vector(info, boxes)
    if (model.get('version') != 1 or weights.shape != x.shape
            or not np.isfinite(weights).all() or not np.isfinite(x).all()
            or np.max(abs(weights)) > 80 or not np.isfinite(gallery_ev)):
        raise ValueError("Invalid portrait exposure model")
    result = settings.copy()
    if info['scene'] == 'flash':
        return result
    _, close, environment = composition(info, boxes)
    # Roughly 28 L* units per stop near a midtone. Shrink ambiguous changes
    # and allow a stronger response when framing supplies extra evidence.
    light = float(x @ weights)
    ambient = _ramp(ev, 7.5, 10.5)
    environment *= ambient*_ramp(info['warmth'], 3., 14.)
    delta = 0.
    if info['face'] is None:
        # Do not dim cool interiors or treat every failed detection as a
        # silhouette. Require environmental framing, daylight and warm tones.
        if light < 0:
            delta = environment*(max(light/28., -.20)
                                 - .15*_ramp(settings['Exposure2012'], .25, .95))
    else:
        face = info['face']
        # Bright skin against a dark background is a strong signal that the
        # global exposure is already high. Give the local brush headroom.
        hot_face = _ramp(face, 63., 74.)
        spot = hot_face*_ramp(-info['separation'], 12., 32.)
        confidence = max(hot_face, .85*(1.-ambient), .60*_ramp(info['hot'], .16, .38))
        if info['scene'] in ('backlit', 'shade', 'golden'):
            confidence *= .35
        confidence = max(spot, confidence)
        delta = min(0., suggested['Exposure2012']-settings['Exposure2012'])*confidence
        # Use the learned lift only when the close-up itself needs light.
        room = (1.-_ramp(face, 63., 75.))*(1.-spot)
        delta += np.clip(light/28., -.10, .21)*room*(.55+.45*close)
        if face < 52 and info['separation'] > 10:
            delta = max(-.02, delta)
    delta += float(np.clip(gallery_ev, -.095, .095))
    if delta > 0:
        delta *= 1.-.85*_ramp(info['hot'], .19, .48)
        if info['face'] is not None:
            delta *= 1.-_ramp(info['face'], 70., 85.)
    result['Exposure2012'] = round(float(np.clip(
        settings['Exposure2012']+np.clip(delta, -.39, .24), -5, 5)), 2)
    # Allow warmth in ambient light. Close-ups retain their original balance.
    amount = 1.-.30*close*ambient
    warmth = amount*(suggested['Temperature']-settings['Temperature'])
    warmth += 165*environment*_ramp(info['warmth'], 6., 19.)
    result['Temperature'] = int(np.clip(round(settings['Temperature']+warmth), 2000, 16000))
    result['Tint'] = round(settings['Tint']+amount*(suggested['Tint']-settings['Tint']))
    return result


def signature(frame, linear, boxes, values, sliders, flash=False):
    """Summarize nearby frames without holding the RAW or masks in memory."""
    from .calibrated_portrait import scene, predict
    try:
        when = datetime.fromisoformat(frame.get('captured_at') or '')
    except (TypeError, ValueError):
        return None
    if when.tzinfo or flash or not all(frame.get(k) for k in ('iso', 'aperture', 'shutter', 'camera')):
        return None
    v = scene(frame, linear, boxes, values)
    initial = predict(sliders, v)
    # Components of calibrated_portrait.scene: camera exposure value, median
    # and upper quantile of the prior, midtone color and highlights.
    return dict(time=when, body=frame.get('body_key') or frame['camera'], lens=frame.get('lens'),
                ev=float(v[14]), median=float(v[18]), high=float(v[20]),
                color=v[24:28], size=face_scale(boxes), count=min(len(boxes), 3),
                exposure=initial['Exposure2012'])


def corrections(signatures):
    """Use only close temporal and visual neighbors. Never cascade a change."""
    result = dict.fromkeys(signatures, 0.)
    ordered = sorted(((key, row) for key, row in signatures.items() if row is not None),
                     key=lambda t: (t[1]['time'], str(t[0])))
    start = 0
    for i, (key, row) in enumerate(ordered):
        while (row['time']-ordered[start][1]['time']).total_seconds() > 150:
            start += 1
        peers = []
        for j in range(start, len(ordered)):
            if j == i:
                continue
            other = ordered[j][1]
            dt = abs((row['time']-other['time']).total_seconds())
            if dt > 150:
                break
            if any(row[k] != other[k] for k in ('body', 'lens', 'count')):
                continue
            if (abs(row['size']-other['size']) > .055 or abs(row['ev']-other['ev']) > .42
                    or abs(row['median']-other['median']) > .105
                    or abs(row['high']-other['high']) > .10
                    or np.linalg.norm(row['color']-other['color']) > .12):
                continue
            # Account for camera exposure changes before smoothing the edit.
            shift = (other['exposure']-other['ev']) - (row['exposure']-row['ev'])
            if .025 < abs(shift) < .48:
                peers.append(shift)
        if peers:
            result[key] = float(np.clip(np.median(peers)*(.21 if len(peers) == 1 else .38),
                                        -.095, .095))
    return result
