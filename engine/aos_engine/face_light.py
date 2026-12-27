"""Texture-preserving, per-face fill in developed RGB before crop and grading."""
from __future__ import annotations

import cv2
import numpy as np


def _portrait_finish(rgb: np.ndarray, corrected: np.ndarray, mask: np.ndarray, group: bool) -> np.ndarray:
    """Keep color in sunlit skin while protecting whites and saturated light."""
    r, g, b = rgb.transpose(2, 0, 1)
    # Use the original channel relationships for the gate. A fill or local
    # detail adjustment must never turn a neutral into a warm pixel.
    warm = np.clip((r - g - .018) / .085, 0, 1) * np.clip((g - b + .025) / .065, 0, 1)
    warm *= np.clip((r - b - .05) / .09, 0, 1)
    weight = mask * warm * np.clip((.52 - (r-b)) / .20, 0, 1)
    # Leave inky shadows and specular whites intact. A clipped red channel
    # still has useful detail in green and blue.
    weights = np.array([.2126, .7152, .0722], dtype=np.float32)
    y = corrected @ weights
    weight *= np.clip((y-.12) / .18, 0, 1) * np.clip((.95-y) / .12, 0, 1)
    sun = np.clip((y-.60) / .18, 0, 1)
    # A gain around encoded luma brightens saturated colors. Move the
    # neutral pivot towards the highlights using the slope of the display
    # transfer curve. The square-law approximation avoids three powers
    # per pixel and reduces lightness drift in the shadows.
    energy = np.square(corrected) @ weights
    pivot = (energy + .055*y) / np.maximum(y + .055, .001)
    floor = corrected.min(axis=2)
    peak = corrected.max(axis=2)
    shade = np.clip((.57-y)/.16, 0, 1)
    if group:
        # A sunlit partner and one in open shade can be meters apart.
        # Keep the group's light relationship and avoid a second roll-off.
        fill = np.clip((y-.45)/.12, 0, 1) * np.clip((.91-peak)/.14, 0, 1)
        drop = weight * (.004*shade - .007*fill)
    else:
        drop = weight * (.036*sun + .002*shade)
    drop = np.minimum(drop, np.maximum(0, floor))
    gain = weight * (.025 + .09*shade + .23*sun)
    gain = np.minimum(gain, np.maximum(0, .968 - peak + drop) / np.maximum(peak - pivot, .001))
    gain = np.minimum(gain, np.maximum(0, floor - drop) / np.maximum(pivot - floor, .001))
    return corrected - drop[..., None] + (corrected-pivot[..., None]) * gain[..., None]


def balance_faces(image: np.ndarray, faces: list[dict], amount: float, *, version: int = 1) -> np.ndarray:
    """Meter each main face separately. Overlapping masks never add two lifts."""
    if not faces or not np.isfinite(amount) or amount <= 0:
        return image
    height, width = image.shape[:2]
    output = weight_map = None
    boxes = set()
    for face in faces:
        if not face.get("main"):
            continue
        try:
            x, y, w, h = map(float, face.get("bbox") or ())
        except (TypeError, ValueError):
            continue
        if not np.isfinite([x, y, w, h]).all() or min(w, h) <= 0 or max(w, h) > 1:
            continue
        if x >= 1 or y >= 1 or x + w <= 0 or y + h <= 0 or min(w*width, h*height) < 10:
            continue
        boxes.add((x, y, w, h))
    group = len(boxes) > 1
    for x, y, w, h in sorted(boxes):
        cx, cy = (x + .5*w)*width, (y + .5*h)*height
        rx, ry = w*width, h*height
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
        gain = min(1., max(0., (diffuse-.06)/.16), max(0., (.98-diffuse)/.1))
        gain *= min(float(amount), 1.)
        if gain <= 0:
            continue
        # Estimate a cast only from colored midtones within the face. Use
        # relative channel separation so a white shirt cannot drive the meter.
        red, green, blue = pixels.T
        valid = (red > green+.025) & (red > blue+.05) & (light > .16)
        yellow = rose = 0.
        if np.std(light) > .012 and valid.sum() >= max(20, len(light)//5):
            rg, gb = np.median([red[valid]-green[valid], green[valid]-blue[valid]], axis=1)
            yellow = float(np.clip((gb-.5*rg-.013)/.045, 0, 1))
            rose = float(np.clip((.32*rg-gb-.018)/.07, 0, 1))
        # Meter the cheeks, avoiding the darker eye sockets and bright forehead.
        cheeks = ((np.abs(xx[None, :])-.19)/.12)**2 + ((yy[:, None]-.11)/.095)**2 < 1
        meter = float(np.median(light))
        if cheeks.sum() >= 12:
            meter = float(np.median(patch[cheeks] @ np.array([.2126, .7152, .0722], dtype=np.float32)))
        filled = meter + gain * .46 * meter * (1-diffuse) * np.clip((.74-diffuse)*3.2, 0, 1)
        low = float(np.clip((.412-filled)*18, 0, 1))
        mid = float(np.clip((filled-.395)*16, 0, 1))
        roll = float(np.clip((filled-.56)*8, 0, 1))
        fill_bias = .037*low - .016*mid + (.026 if group else -.017)*roll
        # Keep detail enhancement off tiny faces, where it would magnify
        # JPEG blocks. The padded strips avoid seams in large portraits.
        detail = np.clip((min(rx, ry)-70)/140, 0, 1) * np.clip((np.std(light)-.025)*16, 0, 1)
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
            # Roll back excessive midtone lift on bright faces without
            # remapping catchlights, white clothing or fully clipped pixels.
            bright = np.clip((luma-.68)*7, 0, 1)
            recovery = bright * np.clip((.96-luma)*7, 0, 1)
            support = np.clip((r-g-.05)*10, 0, 1)
            skin *= np.clip((chroma-.045)*16, 0, 1) * np.clip((.98-peak)*25 + (chroma-.12)*14, 0, 1)
            delta -= mask * skin * recovery * (.02+.065*support)
            if detail > 0:
                top = max(y0, start-9)
                area = image[top:min(stop+9, y1), x0:x1]
                gray = cv2.cvtColor(area, cv2.COLOR_RGB2GRAY)
                low = cv2.GaussianBlur(gray, (19, 19), 3)
                band = (gray-low)[start-top:stop-top]
                # A soft limit suppresses halos around glasses and hairlines.
                texture = .033 * np.tanh(band * 13)
                delta += mask * detail * texture * np.clip((.98-peak)*10, 0, 1)
                delta = np.maximum(delta, -(peak-chroma))
            # Preserve the hue of the underlying complexion. Avoid increasing
            # chroma on strongly saturated stage light and red makeup.
            saturation = mask * skin * .28 * np.maximum(shoulder, bright) * np.clip((.49-chroma)*6, 0, 1)
            saturation *= (1-yellow*.7) * (1-rose) * support
            saturation *= 1 - np.clip((g-b-.07)*14, 0, 1)*.7
            # Avoid yellow oversaturation as highlights are brought down.
            saturation *= 1 - bright * np.clip((g-b-.05)*15, 0, 1)
            if not group:
                rich = np.clip((chroma-.34)*12, 0, 1)
                saturation += rich * (mask * skin * .21 * shoulder *
                                      np.clip((.53-chroma)*5, 0, 1) - saturation)
            if group:
                saturation *= np.clip((.36-(r-g))*14, 0, 1)
            # Limit chroma in both directions so no channel clips.
            saturation = np.minimum(saturation, (1-peak-delta) / np.maximum(peak-luma, .001))
            saturation = np.minimum(saturation, (peak-chroma+delta) /
                                    np.maximum(luma-peak+chroma, .001))
            corrected = rgb + delta[..., None] + (rgb-luma[..., None])*saturation[..., None]
            # A small blue-axis adjustment offsets amber or magenta lighting.
            # Only shift pixels that agree with the local cast.
            cast = (yellow*np.clip((g-b)*9, 0, 1) - rose*np.clip((r-g)*7, 0, 1))
            cast = np.minimum(cast, .25) * support + bright * np.clip((g-b-.06)*10, 0, 1)*.37
            amber = np.clip((g-b-.10)*14, 0, 1) * np.clip((r-g-.245)*16, 0, 1)
            if group:
                cast = np.maximum(cast, amber)
            else:
                # Suppress overcorrection on rich golden complexions.
                cast = np.minimum(cast, np.clip((.32-chroma)*8, 0, 1))
            corrected[..., 2] += mask * skin * cast * .05
            # Extreme tungsten light can put both warm channels well above
            # blue. Ease the excess without desaturating lips or dark hair.
            tungsten = np.clip((g-b-.16)*9, 0, 1) * np.clip((r-b-.45)*8, 0, 1)
            corrected[..., 2] += .10 * mask * tungsten
            corrected[..., 0] -= .034 * mask * tungsten
            # Use the post-fill light level. A single group can contain both
            # open shade and direct sun. Ease filled midtones without raising
            # silhouettes, white fabric or specular color.
            level = luma + delta
            support_mid = mask * skin * np.clip((level-.09)*6, 0, 1)
            shift = fill_bias * support_mid * np.clip((.96-peak)*7, 0, 1)
            corrected += shift[..., None]
            # Restore muted warm color with a luminance-preserving gain.
            # Taper before saturated highlights or deep shadow clipping.
            vivid = support_mid * np.clip((.43-chroma)*7, 0, 1) * shoulder
            vivid *= np.clip((.18-(g-b))*8, 0, 1) * np.clip((.30-(r-g))*9, 0, 1)
            # Avoid a second boost on pixels already strongly corrected.
            vivid *= np.clip(1 - saturation*4.5, 0, 1)
            scale = np.minimum(.11*vivid, np.maximum(0, 1-corrected.max(axis=2)) / np.maximum(peak-luma, .001))
            scale = np.minimum(scale, np.maximum(0, corrected.min(axis=2)) / np.maximum(luma-peak+chroma, .001))
            corrected += (rgb-luma[..., None]) * scale[..., None]
            if version == 2:
                corrected = _portrait_finish(rgb, corrected, mask, group)
            output[start:stop, x0:x1][take] = np.clip(corrected[take], 0, 1)
            previous[take] = mask[take]
    return image if output is None else output
