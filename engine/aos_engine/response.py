"""Fit a small, scene-conditioned native camera response on paired sRGB samples.

The shared response models saturated channels, the toe and the shoulder.
Only low-order terms vary with the body, lens and Develop controls. No
sample pixels, model paths or scene metadata are needed to reopen a sidecar.
"""
import numpy as np
import cv2

SIZE = 36
DYNAMIC = 14


def surround(rgb):
    """Low-frequency image light, evaluated at a fixed scale before tiling."""
    h, w = rgb.shape[:2]
    scale = min(1., 520/max(h, w))
    lo = cv2.resize(rgb, (max(1, round(w*scale)), max(1, round(h*scale))),
                    interpolation=cv2.INTER_AREA)
    light = cv2.cvtColor(np.clip(lo, 0, 1), cv2.COLOR_RGB2GRAY)
    return cv2.GaussianBlur(light, (0, 0), max(1., max(light.shape)*.035))


def features(rgb, r2, ambient):
    from .camera_finish import LUMA, basis
    rgb = np.clip(rgb, 0, 1)
    r, g, b = np.moveaxis(rgb, -1, 0)
    y = rgb @ LUMA
    a, c = r-g, b-g
    mid = 4*y*(1-y)
    chroma = np.maximum(np.abs(a), np.abs(c))
    diff = ambient-y
    extra = np.stack([np.abs(a), np.abs(c), a*c, a*chroma, c*chroma,
                      4*r*(1-r)-mid, 4*b*(1-b)-mid,
                      np.maximum(0, .25-y), np.maximum(0, y-.72),
                      np.maximum(0, r-.77), np.maximum(0, g-.77), np.maximum(0, b-.77),
                      np.maximum(0, .18-r), np.maximum(0, .18-g), np.maximum(0, .18-b),
                      mid*mid, diff, diff*mid, diff*y, diff*a, diff*c, r2*diff], axis=-1)
    return np.concatenate([basis(rgb, r2), extra], axis=-1)


def _context(frame, settings, cameras, lenses):
    from .camera_finish import _context
    base = _context(frame, settings)[1:]
    extra = [(settings.get('Shadows2012', 30)-30)/35,
             (settings.get('Highlights2012', -5)+5)/35,
             settings.get('Blacks2012', 0)/15, settings.get('Whites2012', 0)/15,
             (1e6/max(1800, settings['Temperature'])-180)/75,
             (settings['Tint']-10)/25]
    return np.clip(np.r_[base, extra, [float(frame['camera'] == c) for c in cameras],
                        [float(frame.get('lens') == s) for s in lenses]], -1.5, 1.5)


def fit(pairs, penalty=.00025, shrink=.001):
    """Pairs contain metadata, controls, RGB, radius², reference RGB, surround.

    Solve from equal-weighted frame moments. Robust pixel weights reduce
    sensitivity to residual movement and differences at clipped edges.
    """
    pairs = list(pairs)
    cameras = sorted({f['camera'] for f, *_ in pairs})
    supported = {}
    for c in cameras:
        names = [f.get('lens') for f, *_ in pairs if f['camera'] == c]
        if len(names) >= 12:
            supported[c] = sorted({s for s in names if s and names.count(s) >= 6})
    lenses = sorted({s for names in supported.values() for s in names})
    rows = []
    for f, v, rgb, r, target, surround_light in pairs:
        if f.get('lens') not in supported.get(f['camera'], []):
            continue
        x = features(rgb, r, surround_light).astype(float)
        a = _context(f, v, cameras, lenses)
        y = (target-rgb).astype(float)
        if not len(x) or not np.isfinite(x).all() or not np.isfinite(y).all() or not np.isfinite(a).all():
            raise ValueError('Invalid camera response sample')
        rows.append((x, a, y))
    if not rows:
        raise ValueError('No supported lens and camera pairs')
    n = SIZE + DYNAMIC*len(rows[0][1])
    reg = np.r_[np.full(SIZE, penalty), np.full(n-SIZE, shrink)]
    weights = np.zeros((n, 3))
    for _ in range(4):
        gram = np.diag(reg*len(rows))
        rhs = np.zeros_like(weights)
        for x, a, y in rows:
            coef = weights[:SIZE].copy()
            coef[:DYNAMIC] += np.tensordot(a, weights[SIZE:].reshape(len(a), DYNAMIC, 3), axes=1)
            wt = .045/np.maximum(.045, np.linalg.norm(y-x@coef, axis=1))
            xt = x.T * (wt/wt.sum())
            g, t = xt@x, xt@y
            gram[:SIZE, :SIZE] += g
            cross = (a[:, None, None]*g[None, :DYNAMIC]).reshape(-1, SIZE)
            gram[SIZE:, :SIZE] += cross
            gram[:SIZE, SIZE:] += cross.T
            gram[SIZE:, SIZE:] += np.kron(np.outer(a, a), g[:DYNAMIC, :DYNAMIC])
            rhs[:SIZE] += t
            rhs[SIZE:] += (a[:, None, None]*t[None, :DYNAMIC]).reshape(-1, 3)
        weights = np.linalg.solve(gram, rhs)
    return dict(cameras=cameras, lenses=lenses, supported=supported,
                weights=weights.round(8).tolist(), count=len(rows))


def freeze(model, frame, settings):
    if frame.get('lens') not in model['supported'].get(frame['camera'], []):
        return None
    a = _context(frame, settings, model['cameras'], model['lenses'])
    w = np.array(model['weights'], dtype=float)
    if w.shape != (SIZE+DYNAMIC*len(a), 3) or not np.isfinite(w).all():
        raise ValueError('Invalid camera response')
    w[:DYNAMIC] += np.tensordot(a, w[SIZE:].reshape(len(a), DYNAMIC, 3), axes=1)
    return np.clip(w[:SIZE], -2, 2).round(6).tolist()
