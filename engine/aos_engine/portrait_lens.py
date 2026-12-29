"""Small radial displacement fitted from corresponding image landmarks.

The map goes from a developed output pixel to its native input location.
Coefficients operate on squared radius normalized to the sensor diagonal.
"""
import cv2
import numpy as np


def valid(values):
    return (isinstance(values, list) and len(values) == 3 and
            all(type(v) in (int, float) and abs(v) <= .08 for v in values) and
            sum(map(abs, values)) <= .12)


def fit(samples):
    """Fit one lens from per-frame radius and fractional displacement pairs."""
    rows = []
    for radius, scale in samples:
        r, s = np.asarray(radius, float), np.asarray(scale, float)
        if r.shape != s.shape or r.ndim != 1:
            raise ValueError('Unpaired lens samples')
        ok = (r > .035) & (r <= 1) & (np.abs(s) < .045)
        if ok.sum() >= 20:
            rows.append((r[ok], s[ok]))
    if len(rows) < 6:
        return None
    r, y, weight = np.concatenate([np.stack([r, y, np.full_like(r, 1/len(r))])
                                    for r, y in rows], axis=1)
    if np.sum(r > .55) < 40:
        return None
    x = np.column_stack([np.ones_like(r), r, r*r])
    w = weight
    for _ in range(6):
        xt = x.T * w
        beta = np.linalg.solve(xt@x + np.eye(3)*.0001, xt@y)
        w = weight*.0015/np.maximum(.0015, np.abs(x@beta-y))
    result = beta.round(7).tolist()
    return result if valid(result) else None


def apply(image, values):
    """Map after local adjustments and before crop. Preserve full sensor orientation."""
    if not valid(values) or not any(values):
        return image
    h, w = image.shape[:2]
    if max(h, w) >= 32767:
        # OpenCV's remap implementation has a signed 16-bit dimension limit.
        return image
    a, b, c = values
    cx, cy = (w-1)/2, (h-1)/2
    x = np.arange(w, dtype=np.float32)-cx
    out = np.empty_like(image)
    for start in range(0, h, 96):
        end = min(start+96, h)
        y = (np.arange(start, end, dtype=np.float32)-cy)[:, None]
        r = (x*x+y*y)/max(1., cx*cx+cy*cy)
        k = 1.+np.clip(a+r*(b+r*c), -.035, .035)
        strip = cv2.remap(image, cx+x*k, cy+y*k, cv2.INTER_CUBIC,
                          borderMode=cv2.BORDER_REPLICATE)
        original = image[start:end]
        np.clip(strip, np.minimum(0., original), np.maximum(1., original), out=out[start:end])
    return out
