"""Learn editable scene settings separately from the local renderer calibration."""
from xml.etree import ElementTree as ET

import cv2
import numpy as np

from . import camera_finish, portrait_brush, subject_finish
from .xmp import (_description, _descriptions, _q, _register, _serialize, apply_develop,
                  write_native_finish)

DYNAMIC = ('Exposure2012', 'Temperature', 'Tint', 'Contrast2012', 'Highlights2012',
           'Shadows2012', 'Blacks2012', 'Whites2012')
STYLE = ('Texture', 'Clarity2012', 'Vibrance', 'Saturation')
BOUNDS = [(-5, 5), (2000, 16000), (-120, 120)] + [(-100, 100)]*5
SCALES = np.array([.36, 530, 7, 12, 12, 15, 5, 5])
OPTICS = {'AutoLateralCA': '1', 'LensProfileEnable': '1', 'LensProfileSetup': 'LensDefaults',
          'LensProfileDistortionScale': '100', 'LensProfileVignettingScale': '100'}


def scene(frame, linear, boxes, values):
    """Meter subject, ambient light and white balance before any style correction."""
    from .pipeline import apply_develop as render
    from .raw_decode import render_camera
    h, w = linear.shape[:2]
    scale = 520 / max(h, w)
    im = cv2.resize(linear, (max(1, round(w*scale)), max(1, round(h*scale))),
                    interpolation=cv2.INTER_AREA)
    neutral = frame.get('as_shot_temp') or 5500
    tint = frame.get('as_shot_tint') or 0
    rgb = render(im, values, neutral, tint, camera=render_camera(frame))
    y = rgb @ subject_finish.LUMA
    mid = rgb[(y > .20) & (y < .65)]
    hi = rgb[(y > .68) & (y < .95)]
    def cast(patch):
        r, g, b = np.mean(patch if len(patch) >= 60 else rgb.reshape(-1, 3), axis=0)
        return [r-b, g-.5*(r+b)]
    f = subject_finish._regions(rgb, boxes)
    skin = np.median([s[:4] for _, s in f], axis=0) if f else [.35, .53, .69, .12]
    inner = camera_finish.radius2(*y.shape) < .22
    iso = max(1, frame.get('iso') or 100)
    shutter = max(.00001, float(frame.get('shutter') or .005))
    aperture = max(1, frame.get('aperture') or 2.)
    vector = np.r_[[values[k] for k in DYNAMIC], neutral, tint, 1e6/neutral,
                   np.log2(iso/100), np.log2(shutter), aperture,
                   np.log2(100*aperture**2/iso/shutter), frame.get('focal') or 50,
                   np.percentile(y, [5, 30, 50, 80, 95]), y.std(), np.mean(y > .96),
                   np.mean(y[inner])-np.mean(y[~inner]) if inner.any() and not inner.all() else 0,
                   cast(mid), cast(hi), skin, min(5, len(f)), skin[1]-y.mean()]
    if not np.isfinite(vector).all():
        raise ValueError("Invalid scene measurement")
    return vector


def fit(rows):
    """Ridge models predict both absolute settings and errors in the personal prior.

    Choose the blend independently for each slider on held-out shoots. A
    median is preferable to predictions for controls the photographer rarely varies.
    """
    x = np.stack([r['vector'] for r in rows])
    y = np.array([[r['target'][k] for k in DYNAMIC] for r in rows], float)
    groups = np.array([r['shoot'] for r in rows])
    if len(rows) < 24 or len(set(groups)) < 3 or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError('Use at least 24 finite examples from three shoots')
    def train(a, b):
        center, scale = a.mean(axis=0), np.maximum(1e-5, a.std(axis=0))
        z = np.column_stack([np.ones(len(a)), np.clip((a-center)/scale, -3., 3.)])
        bank = []
        for offset in (False, True):
            residual = b-a[:, :len(DYNAMIC)] if offset else b
            for penalty in (.08, .5):
                coef = []
                for target, cap in zip(residual.T, SCALES):
                    weight = np.ones(len(a))
                    for _ in range(3):
                        xt = z.T*weight
                        reg = np.diag([0]+[penalty*len(a)]*a.shape[1])
                        beta = np.linalg.solve(xt@z+reg, xt@target)
                        weight = np.minimum(1., cap/np.maximum(1e-7, abs(z@beta-target)))
                    coef.append(beta)
                bank.append(np.array(coef).T)
        return dict(center=center.tolist(), scale=scale.tolist(), median=np.median(b, axis=0).tolist(),
                    coefficients=np.array(bank).round(8).tolist())
    folded = []
    for group in sorted(set(groups)):
        test = groups == group
        m = train(x[~test], y[~test])
        candidates = np.stack([_choices(m, v) for v in x[test]])
        folded.append(np.abs(candidates-y[test, None, :]).mean(axis=0))
    loss = np.mean(folded, axis=0)
    weights = np.exp(-12*(loss-loss.min(axis=0))/SCALES)
    model = train(x, y)
    model.update(count=len(x), shoots=len(folded), weights=(weights/weights.sum(axis=0)).tolist(),
                 style={k:int(round(np.median([r['target'][k] for r in rows]))) for k in STYLE})
    return model


def _choices(model, vector):
    z = np.r_[1., np.clip((vector-model['center'])/model['scale'], -3., 3.)]
    pred = z @ np.asarray(model['coefficients'])
    prior = vector[:len(DYNAMIC)]
    pred[2:] += prior
    return np.vstack([prior, model['median'], pred])


def predict(model, vector):
    estimates = np.sum(_choices(model, vector)*np.asarray(model['weights']), axis=0)
    if estimates.shape != (len(DYNAMIC),) or not np.isfinite(estimates).all():
        raise ValueError("Invalid portrait prediction")
    settings = {}
    for j, (k, val, (lo, hi)) in enumerate(zip(DYNAMIC, estimates, BOUNDS)):
        if j < 3:
            limit = (.72, 1450, 19)[j]
            val = np.clip(val, vector[j]-limit, vector[j]+limit)
        val = float(np.clip(val, lo, hi))
        settings[k] = round(val, 2) if j == 0 else round(val)
    return dict(settings, **model['style'])


def face_light(rgb, boxes):
    """Relight only resolved faces and avoid stacked, clipped or tiny effects."""
    h, w = rgb.shape[:2]
    result = []
    for (x, y, a, b), stats in sorted(subject_finish._regions(rgb, boxes),
                                       key=lambda region: -region[1][-1]):
        radius = min(.19, max(a*w, b*h)/max(w, h))
        if radius < .024 or any(np.hypot((x-u)*w, (y-v)*h) < .75*(r+radius)*max(w,h)
                                for u, v, r, _ in result):
            continue
        # Only damp obvious highlights, never push every complexion to one tone.
        lift = (.50-stats[1])*.84 if stats[1] < .5 else (.74-stats[1])*.88
        if .5 <= stats[1] <= .74 or abs(lift) < .052:
            continue
        if lift > 0 and stats[2] > .83:
            continue
        result.append((float(x), float(y), float(radius), round(float(np.clip(lift, -.2, .24)), 3)))
        if len(result) >= 16:
            break
    return result


def packet(text, settings, matrix, brushes, orientation, *, radial=None, skin_response=None,
           linear_cast=None, finish_color=None):
    """Only for a fresh prediction. Embedded lens corrections stay under Adobe control."""
    text = apply_develop(text, settings)
    _register(text)
    root = ET.fromstring(text)
    if any(any(node.get(_q('crs', k)) is not None or node.find(_q('crs', k)) is not None
               for k in (*OPTICS, 'LensProfileName', 'LensProfileDigest', 'LensProfileFilename'))
           for node in _descriptions(root)):
        raise ValueError('Existing lens corrections must be preserved')
    for k, v in OPTICS.items():
        _description(root).set(_q('crs', k), v)
    text = portrait_brush.write(_serialize(root), brushes, orientation)
    native = dict(optics=matrix) if matrix is not None else {}
    if finish_color is not None:
        w = np.asarray(finish_color, float)
        if matrix is None or w.shape != (8, 3) or not np.all(np.abs(w) <= .45):
            raise ValueError("Invalid native portrait color finish")
        native["finish_color"] = w.round(6).tolist()
    if linear_cast is not None:
        native["linear_cast"] = linear_cast
    if skin_response is not None:
        native["skin_response"] = skin_response
    if radial is not None:
        from .portrait_lens import valid
        if not valid(radial) or matrix is None:
            raise ValueError("Invalid radial calibration")
        native["radial"] = radial
    return write_native_finish(text, [{'source': 'xmp', 'native_finish':native}], 1.)


def strokes(rgb, boxes, region_model, values, iso, *, selective=False, recovery=None, measured=None):
    """Sample separate subject and background strokes. Avoid Adobe's AI-cache dependency."""
    from .portrait_regions import preview_regions
    from .region_profile import predict as region_predict
    preview, fields = measured if measured is not None else preview_regions(rgb, boxes)
    person, skin = fields
    h, w = person.shape
    keys = ("Exposure2012", "Temperature", "Tint", "Contrast2012", "Shadows2012", "Highlights2012")
    values = region_predict(region_model, preview, fields, [values[k] for k in keys], iso)
    if selective:
        from .portrait_color import strokes as selective_strokes
        ev = float(np.clip(.48*values['subject'], -.12, .14))
        return selective_strokes(preview, fields, boxes, ev, recovery=recovery)
    brushes = []
    if np.mean(person > .80) > .01 and np.mean(person < .15) > .04:
        # Camera Raw does not consistently invert a mask consisting of brush dabs.
        # Feather two disjoint grids away from uncertain boundaries instead.
        for name, coverage in (('Subject', person), ('Background', 1.-person)):
            ev = round(float(np.clip(.48*values[name.lower()], -.12, .14)), 3)
            if abs(ev) < .025:
                continue
            step = max(1, round(max(w,h)/55))
            confidence = cv2.GaussianBlur(coverage, (0, 0), step*.65)
            y, x = np.mgrid[step//2:h:step, step//2:w:step]
            valid = confidence[y,x] > .85
            if name == 'Subject':
                valid &= skin[y,x] < .35
            points = list(zip(((x[valid]+.5)/w).tolist(), ((y[valid]+.5)/h).tolist()))
            if 5 <= len(points) <= 2500:
                brushes.append((name, points, .031, ev))
    for x, y, radius, ev in face_light(rgb, boxes):
        brushes.append(('Face', [(x,y)], radius, ev))
    return brushes


def recipe(model, frame, x, boxes, values, flash=False, gallery_ev=0.):
    """Shared RAW-only prediction path for the batch tool and regression runs."""
    from .pipeline import apply_develop
    from .raw_decode import render_camera as _render_camera

    if 'scene_model' in model and model.get('version') != 2:
        raise ValueError("Scene profiles require a calibrated camera response")
    if 'intent' in model and 'scene_model' not in model:
        raise ValueError("Portrait intent requires a scene model")
    if 'balance' in model and 'intent' not in model:
        raise ValueError("Portrait balance requires an exposure model")
    if 'relight' in model and 'balance' not in model:
        raise ValueError("Local relighting requires portrait balance")
    if 'fill' in model and 'relight' not in model:
        raise ValueError("Fill protection requires a relighting model")
    vector = scene(frame, x, boxes, values)
    settings = predict(model['sliders'], vector)

    def develop(controls):
        return apply_develop(x, controls, frame.get("as_shot_temp") or 5500,
                             frame.get("as_shot_tint") or 0, camera=_render_camera(frame))

    raw = x
    golden = 0.
    matrix = camera_finish.freeze(model['optics'], frame, settings)
    if matrix is None:
        raise ValueError("This camera and lens have not been calibrated")
    native = develop(settings)
    radial = None
    if model['version'] == 2:
        from . import portrait_light, response
        from .portrait_regions import preview_regions

        # Meter in the same space used to learn the residuals, then develop
        # again from linear camera data. Never stack the two color transforms.
        old = camera_finish.apply(native, matrix)
        preview, (person, _) = preview_regions(old, boxes)
        meter = portrait_light.meter(preview.astype(np.float32)/255, boxes, person, frame)
        adjusted = portrait_light.balance(settings, meter, model['lighting'])
        if model.get('adaptive_exposure'):
            from . import portrait_color
            adjusted = portrait_color.recover(adjusted, meter)
        if adjusted != settings:
            settings = adjusted
            native = develop(settings)
        matrix = response.freeze(model['response'], frame, settings)
        radial = model['radial'][frame['camera']][frame['lens']]
        if matrix is None:
            raise ValueError("Missing native response calibration")
    cast = None
    recovery = settings['Exposure2012'] if model.get('adaptive_exposure') else None
    if 'sensor_space' in model:
        from . import portrait_color
        cast = portrait_color.cast_matrix(frame, settings, model['sensor_space'].get(frame['camera']))
        if cast is not None:
            x = cv2.transform(x, np.asarray(cast, np.float32))
            native = develop(settings)
    rgb = camera_finish.apply(native, matrix)
    iso = frame.get('iso') or 100
    mode = None
    if 'scene_model' in model:
        from . import portrait_scene
        info, prediction, adjusted = portrait_scene.plan(model['scene_model'], rgb, boxes, settings, iso, flash)
        mode = info['scene']
        if 'intent' in model:
            from . import portrait_intent
            adjusted = portrait_intent.adjust(model['intent'], info, boxes,
                                               settings, adjusted, gallery_ev, ev=vector[14])
        if 'balance' in model:
            from . import portrait_balance
            neutral = portrait_balance.neutral(model['balance'], frame)
            reference = portrait_balance.reference(raw, boxes, settings, frame)
            adjusted, golden = portrait_balance.adjust(adjusted, info, reference, neutral, vector[14])
            if 'fill' in model and not flash:
                from . import portrait_fill
                adjusted = portrait_fill.night(adjusted, info, iso)
        global_ev = adjusted['Exposure2012']-settings['Exposure2012']
        settings = adjusted
        matrix = response.freeze(model['response'], frame, settings)
        if matrix is None:
            raise ValueError("Missing native response for the scene adjustment")
        gain = model.get('intent', {}).get('preview_gain', .42)
        matrix = portrait_scene.calibrate(matrix, prediction['preview'], gain=gain)
        rgb = camera_finish.apply(develop(settings), matrix)
    skin_response = None
    if 'portrait_color' in model:
        from . import portrait_color
        skin_response = portrait_color.freeze(model['portrait_color'], settings)
    measured = preview_regions(rgb, boxes) if mode else None
    brushes = strokes(rgb, boxes, model['regions'], settings, iso,
                      selective=skin_response is not None, recovery=recovery, measured=measured)
    if mode:
        preview, fields = measured
        brushes = portrait_scene.local_edits(preview, fields, boxes, brushes, info, prediction,
                                             global_ev, settings['Exposure2012'], golden=golden)
        if 'relight' in model and not flash:
            from . import portrait_relight
            brushes = portrait_relight.adjust(model['relight'], preview, fields, brushes,
                                               skin_response, settings)
            if 'fill' in model:
                from . import portrait_fill
                brushes = portrait_fill.adjust(model['fill'], preview, fields, boxes, brushes,
                                               skin_response, settings, iso)
    if not any(b[0] == 'Face' for b in brushes):
        skin_response = None
    return settings, matrix, brushes, radial, skin_response, cast, mode
