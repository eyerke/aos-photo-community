"""Non-destructive 4:5 framing for already developed and oriented photos."""
import math

import cv2
import numpy as np

from aos_engine.geometry import normalize_recipe, straighten_scale


def _bounds(frame, recipe, width, height):
    """Transform main face corners through the same turns, flips and straighten as Develop."""
    angle = math.radians(recipe["angle"]) if abs(recipe["angle"]) >= .05 else 0.
    c, s = math.cos(angle), math.sin(angle)
    ratio = (frame.get("width") or width) / (frame.get("height") or height)
    if recipe["rotation"] % 180:
        ratio = 1 / ratio
    if recipe.get("constrain"):
        span_y = straighten_scale(ratio, recipe["angle"])
        span_x = span_y * ratio
    else:
        span_x, span_y = abs(c)*ratio+abs(s), abs(s)*ratio+abs(c)
    for face in frame.get("faces") or []:
        box = face.get("bbox")
        if not face.get("main") or not box or len(box) != 4:
            continue
        x, y, w, h = box
        if not all(math.isfinite(n) for n in box) or min(w, h) <= 0:
            continue
        points = []
        for u, v in ((x, y), (x+w, y), (x+w, y+h), (x, y+h)):
            for _ in range(recipe["rotation"] // 90):
                u, v = v, 1-u
            u = (.5-u if recipe["flip_h"] else u-.5) * ratio
            v = .5-v if recipe["flip_v"] else v-.5
            points.append((.5 + (c*u-s*v)/span_x,
                           .5 + (s*u+c*v)/span_y))
        xs, ys = zip(*points)
        yield min(xs), min(ys), max(xs), max(ys)


def _fit(image):
    """Keep the full composition on white without allocating an oversized panorama canvas."""
    h, w = image.shape[:2]
    height = max(w, h)
    width = max(1, round(height * .8))
    scale = min(width / w, height / h)
    rw, rh = max(1, round(w * scale)), max(1, round(h * scale))
    if (rw, rh) != (w, h):
        image = cv2.resize(image, (rw, rh), interpolation=cv2.INTER_AREA)
    left, top = (width-rw)//2, (height-rh)//2
    canvas = np.full((height, width, 3), 255 if image.dtype == np.uint8 else 1, dtype=image.dtype)
    canvas[top:top+rh, left:left+rw] = image
    return canvas


def social_frame(image, frame, crop, mode="smart"):
    """Return pixels and a short explanation shared by preview and delivery."""
    if mode not in ("smart", "center", "fit"):
        raise ValueError("Unknown framing option")
    h, w = image.shape[:2]
    cw, ch = min(w, max(1, round(h*.8))), min(h, max(1, round(w/.8)))
    if (cw, ch) == (w, h):
        return image, "Already 4:5"
    recipe = normalize_recipe(crop)
    if mode == "fit":
        return _fit(image), "Full photo on white"
    horizontal = w > cw
    size, span = (w, cw) if horizontal else (h, ch)
    start = (size-span)//2
    reason = "Centered crop"
    if mode == "smart":
        if recipe["aspect"] not in ("original", "free") or recipe["crop"]:
            return _fit(image), "Existing crop preserved on white"
        boxes = list(_bounds(frame, recipe, w, h))
        if boxes:
            axis = 0 if horizontal else 1
            low = min(b[axis] for b in boxes)
            high = max(b[axis+2] for b in boxes)
            # Leave space above the head and at either edge, but never move
            # the subject farther than necessary from the original framing.
            margin = .06 * span
            headroom = margin
            if not horizontal:
                # A second person may be partly hidden behind the detected face.
                headroom = max(.10 * span, max((b[3]-b[1])*1.25*size for b in boxes))
            first = max(0, math.ceil(min(size, high*size+margin)-span))
            last = min(size-span, math.floor(max(0, low*size-headroom)))
            if first > last:
                return _fit(image), "Faces span the frame · full photo on white"
            start = max(first, min(start, last))
            reason = "Framed around detected faces"
    return (image[:, start:start+span] if horizontal else image[start:start+span]), reason
