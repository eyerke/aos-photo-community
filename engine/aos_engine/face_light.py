"""Texture-preserving, per-face fill in developed RGB before crop and grading."""
from __future__ import annotations

import numpy as np


def balance_faces(image: np.ndarray, faces: list[dict], amount: float) -> np.ndarray:
    """Meter each main face separately. Overlapping masks never add two lifts."""
    if not faces or not np.isfinite(amount) or amount <= 0:
        return image
    height, width = image.shape[:2]
    output = weight_map = None
    for face in faces:
        box = face.get("bbox")
        if not face.get("main") or not box or len(box) != 4:
            continue
        x, y, w, h = box
        if not np.isfinite(box).all() or min(w, h) <= 0 or max(w, h) > 1:
            continue
        cx, cy = (x + .5*w)*width, (y + .5*h)*height
        rx, ry = w*width, h*height
        if min(rx, ry) < 10:
            continue
        x0, x1 = max(0, int(cx-rx)), min(width, int(cx+rx)+1)
        y0, y1 = max(0, int(cy-ry)), min(height, int(cy+ry)+1)
        if x1 <= x0 or y1 <= y0:
            continue
        # Estimate light from diffuse highlights, avoiding a fixed skin tone target.
        step = max(1, int(max(rx, ry) / 96))
        patch = image[y0:y1:step, x0:x1:step]
        xx = (np.arange(x0, x1, step)+.5-cx)/rx
        yy = (np.arange(y0, y1, step)+.5-cy)/ry
        pixels = patch[xx[None, :]**2 + yy[:, None]**2 < .32**2]
        if len(pixels) < 24:
            continue
        light = pixels @ np.array([.2126, .7152, .0722], dtype=np.float32)
        diffuse = float(np.percentile(light, 80))
        # Avoid boosting silhouettes, specular faces and heavily clipped light.
        gain = min(1., max(0., (diffuse-.06)/.16), max(0., (.87-diffuse)/.35))
        gain *= min(float(amount), 1.)
        if gain <= 0:
            continue
        if output is None:
            output = image.copy()
            weight_map = np.zeros((height, width), dtype=np.float32)
        # Bound working memory even on very large close-ups.
        u = ((np.arange(x0, x1, dtype=np.float32)+.5-cx)/rx)**2
        for start in range(y0, y1, 128):
            stop = min(start+128, y1)
            v = ((np.arange(start, stop, dtype=np.float32)+.5-cy)/ry)**2
            mask = np.clip((.66 - u[None, :] - v[:, None]) / .58, 0, 1)
            mask = gain * mask * mask * (3 - 2*mask)
            previous = weight_map[start:stop, x0:x1]
            take = mask > previous
            if not take.any():
                continue
            rgb = image[start:stop, x0:x1]
            r, g, b = rgb.transpose(2, 0, 1)
            luma = .2126*r + .7152*g + .0722*b
            peak = rgb.max(axis=2)
            # Broad chromatic support for warm skin. Keep neutral highlights,
            # deep hair, eye whites and highly saturated makeup protected.
            warm = np.clip((r-b+.015)/.095, 0, 1) * np.clip((r-g+.025)/.06, 0, 1)
            chroma = peak - rgb.min(axis=2)
            skin = warm * np.clip((.65-chroma)/.25, 0, 1)
            # Reserve extra headroom for the color adjustment. Taper fill on
            # already lit faces, even if a dark veil biases the face meter.
            shoulder = np.clip((.96-peak)*5, 0, 1)
            shade = np.clip((.74-diffuse)*3.2, 0, 1)
            delta = mask * (.4+.6*skin) * .46 * luma * (1-peak) * shade * shoulder
            # Preserve the hue of the underlying complexion. Avoid increasing
            # chroma on strongly saturated stage light and red makeup.
            saturation = mask * skin * .21 * shoulder * np.clip((.53-chroma)*5, 0, 1)
            # Limit chroma in both directions so no channel clips.
            saturation = np.minimum(saturation, (1-peak-delta) / np.maximum(peak-luma, .001))
            saturation = np.minimum(saturation, (peak-chroma+delta) /
                                    np.maximum(luma-peak+chroma, .001))
            corrected = rgb + delta[..., None] + (rgb-luma[..., None])*saturation[..., None]
            output[start:stop, x0:x1][take] = np.clip(corrected[take], 0, 1)
            previous[take] = mask[take]
    return image if output is None else output
