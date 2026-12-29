"""Read-only review of reopened portraits. Scores rank review effort, not probabilities."""
from datetime import datetime

import cv2
import numpy as np


def _lab(rgb):
    if (rgb.ndim != 3 or rgb.shape[-1] != 3 or rgb.dtype != np.uint8
            or min(rgb.shape[:2]) < 24):
        raise ValueError("Expected an upright RGB preview")
    scale = min(1., 480 / max(rgb.shape[:2]))
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(small.astype('f')/255, cv2.COLOR_RGB2Lab)


def _sample(lab, boxes):
    h, w = lab.shape[:2]
    faces = []
    for x, y, dx, dy in boxes:
        if not (0 <= x < x+dx <= 1 and 0 <= y < y+dy <= 1):
            continue
        x1, x2 = round((x+.22*dx)*w), round((x+.78*dx)*w)
        y1, y2 = round((y+.25*dy)*h), round((y+.75*dy)*h)
        patch = lab[y1:y2, x1:x2]
        if min(patch.shape[:2]) >= 4:
            # No face recognition or persistent face coordinates.
            faces.append(np.median(patch.reshape(-1, 3), axis=0))
    values = lab.reshape(-1, 3)
    return dict(light=float(np.median(values[:, 0])),
                high=float(np.percentile(values[:, 0], 90)),
                clipped=float((values[:, 0] > 98).mean()),
                color=np.median(values[:, 1:], axis=0).tolist(),
                faces=np.asarray(faces).tolist())


def inspect_frame(frame, before, after, boxes, sliders, flash=False):
    """Before and after share display orientation and precede the user's crop."""
    if before.shape != after.shape:
        raise ValueError("Mismatched review previews")
    raw, edit = [_sample(_lab(a), boxes) for a in (before, after)]
    ev, temp = (float(sliders[k]) for k in ('Exposure2012', 'Temperature'))
    if not (-5 <= ev <= 5 and 1800 <= temp <= 50000):
        raise ValueError("Invalid exposure or temperature")
    iso = frame.get('iso') or 0
    count = len(boxes)
    artificial = iso >= 800 and temp < 4500
    scene = ('flash' if flash else 'warm interior' if artificial else
             'low light' if iso >= 1600 else 'strong recovery' if ev >= 1.4 else 'ambient')
    result = dict(name=frame['filename'], camera=frame.get('camera'), lens=frame.get('lens'),
                  orientation=frame.get('orientation'),
                  time=frame.get('captured_at'), flash=bool(flash), scene=scene, iso=iso,
                  count=count, size=max((b[2] for b in boxes), default=0.),
                  exposure=ev, temperature=temp, raw=raw, edit=edit)
    result['flags'] = warnings(result)
    return result


def warnings(sample):
    """Recalculate review flags from measurements, leaving the recipe untouched."""
    raw, edit = sample['raw'], sample['edit']
    ev, iso, flash = sample['exposure'], sample['iso'], sample['flash']
    count = sample['count']
    faces = np.array(edit['faces'])
    artificial = iso >= 800 and sample['temperature'] < 4500
    flags = {}

    def flag(name, weight):
        flags[name] = weight

    lift = edit['light']-raw['light']
    if iso >= 800 and not flash and raw['high'] < 65 and lift >= 35:
        # A large change can come from tone curves as well as the EV slider.
        # Preserve the edit, but ask whether a dark room was intentional.
        flag("Check whether to preserve the dark room", 55)
    elif ev >= 1.45 and iso >= 800 and not flash:
        flag("Check room brightness after strong lift", 43)
    if edit['clipped'] > max(.065, raw['clipped']+.045):
        backlit = count < 2 and raw['high']-raw['light'] > 45 and lift > 22
        flag("Check bright detail", 32 if backlit else 22)
    if count >= 8:
        flag("Check individual faces in large group", 16)
    if count and len(faces) < min(count, 3):
        flag("Small faces need closer inspection", 18)
    if len(faces):
        l = faces[:, 0]
        if np.median(l) < 43 and edit['high']-np.median(l) > 36:
            flag("Subject in deep shade", 34)
        if np.median(l) > 81 or np.percentile(l, 90) > 90:
            flag("Check face highlights", 32)
        if len(l) >= 3 and np.ptp(l) > 26:
            flag("Uneven light across faces", 25)
        if artificial and (np.median(faces[:, 2]) > 25 or np.median(faces[:, 1]) > 28):
            flag("Check indoor color on faces", 33)
        if len(l) >= 2 and np.ptp(faces[:, 2]) > 21:
            flag("Mixed light across faces", 22)
    elif artificial:
        flag("Check indoor white balance", 18)
    if artificial and not flash:
        flag("High ISO under warm light", 13)
    return flags


def _time(row):
    try:
        return datetime.fromisoformat(row['time']).timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def _peers(a, b):
    # Compare only similar lighting and compositions. A switch from flash to
    # available light or a wide crowd to a portrait is not a consistency fault.
    if (not a['camera'] or not a['lens'] or
            any(a[k] != b[k] for k in ('camera', 'lens', 'flash')) or
            min(a['count'], 4) != min(b['count'], 4) or abs(a['size']-b['size']) > .075):
        return False
    x, y = a['raw'], b['raw']
    return (abs(x['light']-y['light']) <= 9 and abs(x['high']-y['high']) <= 10
            and np.linalg.norm(np.subtract(x['color'], y['color'])) < 8)


def _change(row, field):
    a, b = row['raw'], row['edit']
    if field == 'light':
        return b[field]-a[field]
    if field == 'color':
        return np.subtract(b[field], a[field])
    if a['faces'] and b['faces']:
        delta = np.subtract(b['faces'], a['faces'])
        return np.median(delta, axis=0)
    return None


def review_gallery(samples):
    """Compare changes, not absolute skin tones. Never cascade or write an edit."""
    if not samples or len({r['name'].casefold() for r in samples}) != len(samples):
        raise ValueError("Expected distinct images")
    ordered = sorted(((_time(r), r['name'], r) for r in samples if _time(r) is not None))
    start, peers = 0, {}
    for i, (time, name, row) in enumerate(ordered):
        while ordered[start][0] < time-90:
            start += 1
        neighbors = []
        for j in range(start, len(ordered)):
            when, other, candidate = ordered[j]
            if when > time+90:
                break
            if i != j and _peers(row, candidate):
                neighbors.append((abs(when-time), other, candidate))
        peers[name] = [t[2] for t in sorted(neighbors)[:8]]
    result = []
    for row in samples:
        adjacent = peers.get(row['name'], [])
        flags = warnings(row)
        if row.get('orientation') == 3:
            # Inverted camera metadata can also be a deliberate overhead shot.
            # Surface it for inspection without guessing a replacement rotation.
            flags['Check inverted camera orientation'] = 55
        drift = {}
        if len(adjacent) >= 2:
            for field in ('light', 'color', 'faces'):
                values = [_change(a, field) for a in adjacent]
                values = [v for v in values if v is not None]
                own = _change(row, field)
                if own is None or len(values) < 2:
                    continue
                delta = own-np.median(values, axis=0)
                if field == 'faces':
                    drift['face_light'] = round(float(delta[0]), 2)
                    drift['face_color'] = round(float(np.linalg.norm(delta[1:])), 2)
                else:
                    drift[field] = round(float(np.linalg.norm(delta)), 2)
            if drift.get('light', 0) > 8 or abs(drift.get('face_light', 0)) > 9:
                flags['Brightness jump in sequence'] = 34
            if drift.get('color', 0) > 7 or drift.get('face_color', 0) > 9:
                flags['Color jump in sequence'] = 34
        score = max(0, 100-sum(flags.values()))
        result.append(dict(name=row['name'], confidence=score, scene=row['scene'],
                           priority='First' if score <= 45 else 'Check' if score <= 76 else 'Routine',
                           reasons=list(flags), drift=drift, peers=[r['name'] for r in adjacent]))
    return sorted(result, key=lambda r: (r['confidence'], r['name']))
