"""A local, opt-in camera and lens calibration for portrait profiles.

Fit residuals from two aligned, uncropped renders with identical Develop settings.
Coordinates are normalized to the optical centre before any crop or rotation.
Only a small bounded per-frame transform travels in the Studio Y namespace.
"""
from collections import defaultdict

import cv2
import numpy as np

from . import response

SIZE = 14
LUMA = np.array([.2126, .7152, .0722], np.float32)


def radius2(h, w, start=0, stop=None):
    """Squared optical radius, 1 at the corners, invariant to quarter turns."""
    x = (np.arange(w, dtype=np.float32) + .5) * 2 - w
    y = (np.arange(start, h if stop is None else stop, dtype=np.float32) + .5) * 2 - h
    return (x*x + (y*y)[:, None]) / (h*h + w*w)


def basis(rgb, r2):
    red, green, blue = np.moveaxis(rgb, -1, 0)
    y = rgb @ LUMA
    mid = 4*y*(1-y)
    return np.stack([np.ones_like(y), y, mid, (2*y-1)*mid,
                     red-green, blue-green, (red-green)*mid, (blue-green)*mid,
                     r2, r2*y, r2*mid, r2*mid*(2*y-1), r2*r2, r2*r2*mid], axis=-1)


def _context(frame, settings):
    temp = max(1800, settings['Temperature'])
    neutral = max(1800, frame.get('as_shot_temp') or 5500)
    return np.clip([1, (1e6/neutral-1e6/temp)/75,
                    (settings['Tint']-(frame.get('as_shot_tint') or 0))/30,
                    (settings['Exposure2012']-1)/1.5,
                    (settings['Contrast2012']-45)/35,
                    np.log2(max(1, frame.get('aperture') or 2)/2)], -1.5, 1.5)


def fit(pairs):
    """Robust residual fit per camera. Shrink lens-specific terms toward the body fit.

    Each entry is (frame, settings, sampled native RGB, radius squared, Adobe RGB).
    Input colors are display-referred sRGB in 0..1. No pixels retained.
    """
    grouped = defaultdict(list)
    for f, v, rgb, r2, ref in pairs:
        grouped[f['camera']].append((f, v, rgb, r2, ref))
    result = {}
    for camera, group in grouped.items():
        if len(group) < 12:
            continue
        names = [row[0].get('lens') for row in group]
        lenses = sorted({s for s in names if s and names.count(s) >= 6})
        features, targets = [], []
        for f, v, rgb, r2, ref in group:
            q = basis(rgb, r2)
            context = np.r_[_context(f, v), [float(f.get('lens') == s) for s in lenses]]
            features.append((q[:, None, :] * context[None, :, None]).reshape(len(q), -1))
            targets.append(ref-rgb)
        x, y = np.vstack(features), np.vstack(targets)
        wt = np.ones(len(x))
        penalty = np.repeat([.00018, .001, .002, .001, .0015, .001]+[.00065]*len(lenses), SIZE)
        for _ in range(4):
            xt = (x * (wt/wt.sum())[:, None]).T
            coefficients = np.linalg.solve(xt@x + np.diag(penalty), xt@y)
            wt = .055 / np.maximum(.055, np.linalg.norm(y-x@coefficients, axis=1))
        result[camera] = dict(count=len(group), lenses=lenses,
                              weights=coefficients.reshape(-1, SIZE, 3).round(7).tolist())
    return result


def freeze(model, frame, settings):
    body = model.get(frame.get('camera'))
    if not body or frame.get('lens') not in body['lenses']:
        return None
    lens = [float(frame['lens'] == s) for s in body['lenses']]
    w = np.asarray(body['weights'])
    if w.shape != (6+len(lens), SIZE, 3) or not np.isfinite(w).all():
        raise ValueError('Invalid camera calibration')
    transform = np.tensordot(np.r_[_context(frame, settings), lens], w, axes=1)
    return np.clip(transform, -2, 2).round(6).tolist()


def valid(matrix):
    return isinstance(matrix, list) and len(matrix) in (SIZE, response.SIZE) and all(
        isinstance(row, list) and len(row) == 3 and
        all(type(x) in (float, int) and abs(x) <= 2 for x in row) for row in matrix)


def apply(image, matrix):
    if not valid(matrix):
        return image
    h, w = image.shape[:2]
    out = np.empty_like(image)
    weights = np.asarray(matrix, dtype=np.float32).T
    light = response.surround(image) if len(matrix) == response.SIZE else None
    # Keep the expanded color basis bounded on very wide full-resolution images.
    step = 96 if light is None else max(1, min(96, 160000//w))
    for start in range(0, h, step):
        b = image[start:start+step]
        r2 = radius2(h, w, start, start+len(b))
        if light is None:
            features = basis(np.clip(b, 0, 1), r2)
        else:
            y = (np.arange(start, start+len(b), dtype=np.float32)+.5)*light.shape[0]/h-.5
            x = (np.arange(w, dtype=np.float32)+.5)*light.shape[1]/w-.5
            local = cv2.remap(light, *np.meshgrid(x, y), cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_REPLICATE)
            features = response.features(b, r2, local)
        delta = cv2.transform(features, weights)
        out[start:start+len(b)] = np.clip(b + np.clip(delta, -.22, .27),
                                           np.minimum(0, b), np.maximum(1, b))
    return out
