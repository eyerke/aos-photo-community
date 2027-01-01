"""Additional metering areas for the one-photo XMP proof only.

Profile views can support a brightness comparison without supporting eye
analysis, a skin adjustment, or a brush. Never feed these into those paths.
"""

import math

import numpy as np

from . import studio_face_light, studio_sight


def _overlap(a, b):
    width = min(a["right"], b["right"]) - max(a["left"], b["left"])
    height = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
    if min(width, height) <= 0:
        return 0
    return (
        width
        * height
        / max((r["right"] - r["left"]) * (r["bottom"] - r["top"]) for r in (a, b))
    )


def _boxes(faces, transform, width, height):
    for face in faces:
        x, y, w, h = face.bbox
        if transform == "mirror":
            x = 1 - x - w
        elif transform == "left":
            x, y, w, h = 1 - y - h, x, h, w
        if not all(map(math.isfinite, (x, y, w, h, face.roll))):
            continue
        roll = face.roll - (90 if transform == "left" else 0)
        if abs((roll + 180) % 360 - 180) > 100:
            continue
        if min(x, y, 1 - x - w, 1 - y - h) < 0.008:
            continue
        short, long = sorted((w * width, h * height))
        if short < max(36, 0.045 * min(width, height)) or long > 2 * short:
            continue
        yield {"left": x, "top": y, "right": x + w, "bottom": y + h}


def regions(image):
    primary = studio_face_light.regions(image)
    if primary is None or max(image.size) < 768:
        return primary
    rgb = np.asarray(image)
    views = []
    with studio_sight._VISION:
        for name, pixels in (
            ("upright", rgb),
            ("mirror", rgb[:, ::-1]),
            ("left", np.rot90(rgb)),
        ):
            found = studio_sight.faces._vision_faces(pixels)
            boxes = _boxes(found or [], name, *image.size)
            # Vision can reverse two people on identical pixels. Sort before
            # deduplication so the retained region and its index are stable.
            views.append(
                sorted(
                    boxes, key=lambda b: (b["left"], b["top"], b["right"], b["bottom"])
                )
            )

    # Preserve all existing targets and their order. Do not let two boxes
    # from the same detector pass corroborate one another.
    result = list(primary)
    for i, view in enumerate(views[:-1]):
        for area in view:
            if any(_overlap(area, old) >= 0.25 for old in result):
                continue
            if any(
                _overlap(area, other) >= 0.60
                for later in views[i + 1 :]
                for other in later
            ):
                result.append(area)
    return result
