"""Conservative portrait lighting on an upright preview.

Recheck small faces when a crowded scene loses the person matte. A second
detection on the developed image and local image evidence must agree. Keep
the existing editable brush format and never save detections in the model.
"""
from collections import defaultdict

import cv2
import numpy as np

from . import portrait_brush
from .portrait_scene import _ramp


def night(settings, info, iso):
    """Recover dim tungsten interiors without raising point highlights globally."""
    if info["scene"] == "flash" or info["face"] is None:
        return settings
    strength = (_ramp(iso, 800, 2200)*_ramp(4400-settings["Temperature"], 0, 1150)
                *_ramp(55-info["light"][1], 0, 25)*_ramp(70-info["face"], 0, 19)
                *_ramp(1.65-settings["Exposure2012"], 0, 1.0))
    if strength < .08:
        return settings
    out = dict(settings)
    # Keep lit faces and the brighter parts of the venue from clipping.
    room = _ramp(96-info["light"][2], 0, 24)
    out["Exposure2012"] = round(min(5., settings["Exposure2012"]+.24*strength*room), 2)
    out["Shadows2012"] = min(100, round(settings["Shadows2012"]+13*strength))
    out["Highlights2012"] = max(-100, round(settings["Highlights2012"]-6*strength))
    return out


def _centers(boxes, width, height):
    for x, y, w, h in boxes:
        if not (0 <= x < x+w <= 1 and 0 <= y < y+h <= 1):
            continue
        a, b = w*width, h*height
        if min(a, b) < 8 or max(a, b) > min(width, height)*.32:
            continue
        yield (x+w*.5)*width, (y+h*.51)*height, min(a, b)


def _confirmed(boxes, check, shape):
    """Match distinct centers one to one, without relying on detection order."""
    h, w = shape
    other = list(_centers(check, w, h))
    seen = []
    for x, y, width in sorted(_centers(boxes, w, h), key=lambda b: -b[2]):
        candidates = [(np.hypot(x-u, y-v)/min(width, size), j)
                      for j, (u, v, size) in enumerate(other) if .65*width < size < 1.55*width]
        if not candidates:
            continue
        error, j = min(candidates)
        if error > .28:
            continue
        u, v, size = other.pop(j)
        entry = ((x+u)/2, (y+v)/2, min(width, size))
        if all(np.hypot(x-i, y-k) > .55*(width+r) for i, k, r in seen):
            seen.append(entry)
    return seen


def _recheck(preview):
    from .faces import detect_faces
    return [face.bbox for face in detect_faces(preview) or []]


def _rescue(preview, lab, boxes, result, settings, iso):
    h, w = lab.shape[:2]
    confirmed = _confirmed(boxes, _recheck(preview), (h, w))
    if len(confirmed) < 3:
        return
    # Fallback uses only a compact interior patch, never an inferred body mask.
    broad = np.percentile(lab[::3, ::3, 0], 85)
    tungsten = _ramp(iso, 900, 2200)*_ramp(4300-settings["Temperature"], 0, 1250)
    groups = defaultdict(list)
    for x, y, width in confirmed:
        k = max(1, round(.19*width))
        patch = lab[int(y)-k:int(y)+k+1, int(x)-k:int(x)+k+1]
        if patch.size < 27:
            continue
        l, a, b = np.median(patch, axis=(0, 1))
        low, high = np.percentile(patch[..., 0], [10, 90])
        if high-low < 3 or not (17 < l < 74 and -6 < a < 49 and -15 < b < 79):
            continue
        shade = _ramp(broad-l, 10, 32)
        warmth = tungsten*_ramp(b, 25, 51)
        lift = max(.21*shade, .19*warmth)*_ramp(74-l, 0, 16)*_ramp(89-high, 0, 13)
        if lift < .035:
            continue
        # Quantize similar dabs so crowded groups can share a correction.
        radius = max(3., round(.49*width/2)*2.)
        controls = (round(radius/max(w, h), 6), round(lift/.04)*.04,
                    round(-8*warmth), round(-6*warmth))
        groups[controls].append((x/w, y/h))
    if sum(map(len, groups.values())) < 2:
        return
    for (radius, ev, temp, sat), points in sorted(groups.items(), key=lambda pair: -len(pair[1])):
        if len(result) >= 24:
            break
        # Exposure-only groups should not activate a second skin color transform.
        color = (temp, 0., sat) if temp or sat else ()
        result.append(("Face", points, radius, ev, *color))


def adjust(model, preview, fields, boxes, brushes, skin_response, settings, iso):
    if model.get("version") != 1:
        raise ValueError("Unsupported portrait fill version")
    result = list(brushes)
    existing = [i for i, brush in enumerate(brushes) if brush[0] == "Face"]
    if not existing and (len(boxes) < 4 or len(brushes) >= 24):
        return result
    rgb = portrait_brush.apply(preview.astype(np.float32)/255., brushes, skin_response)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    if not existing:
        _rescue(preview, lab, boxes, result, settings, iso)
        return result
    # Re-meter the finished face. Limit stacked fill rather than target a
    # fixed skin brightness, especially after a strong global recovery.
    person = fields[0]
    h, w = person.shape
    yy, xx = np.ogrid[:h, :w]
    for i in existing:
        name, points, radius, ev, *color = brushes[i]
        x, y = points[0]
        core = ((xx-x*w)**2+(yy-y*h)**2 < (.43*radius*max(w, h))**2) & (person > .65)
        if core.sum() < 18:
            continue
        high = np.percentile(lab[..., 0][core], 90)
        peak = np.percentile(rgb[core].max(axis=1), 92)
        recovery = _ramp(settings["Exposure2012"], .4, 1.55)
        budget = .17-.15*recovery
        cut = .7*max(0., ev-budget)*_ramp(high, 48, 71)
        cut += min(.14, max(0., ev))*max(_ramp(high, 75, 88), _ramp(peak, .94, 1.))
        cut = min(max(0., ev), cut)
        if color:
            yellow = np.median(lab[..., 2][core])
            cast = _ramp(iso, 900, 2300)*_ramp(4400-settings["Temperature"], 0, 1200)
            cast *= _ramp(yellow, 28, 50)
            color[0] = max(-22., round(color[0]-8.*cast, 3))
            color[2] = max(-18., round(color[2]-6.*cast, 3))
        result[i] = (name, points, radius, round(float(ev-cut), 3), *color)
    return result
