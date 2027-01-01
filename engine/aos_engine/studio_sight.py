"""Ephemeral points of interest on an upright rendered image. No person IDs or training."""

from __future__ import annotations

import threading

import cv2
import numpy as np
from PIL import Image, ImageStat

from . import faces, portrait_regions, studio_detail, studio_landmarks

_VISION = threading.BoundedSemaphore(1)
_MAX_SIDE = 768
_LIMIT = 8
UNIT = (
    "Estimated rectangles on the upright preview. Labels describe possible areas, "
    "not identities, masks or confirmed clothing. Verify visually. Numbered faces "
    "run left to right within this image only. medianLight is median display luma "
    "from 0 to 255, not a skin target. Missing detections are inconclusive."
)


def _scene(rgb):
    """Classify the displayed bytes on the Mac, including an unsaved trial."""
    objc, q, handler, _ = portrait_regions._vision()
    with objc.autorelease_pool():
        request = objc.lookUpClass("VNClassifyImageRequest")
        data = cv2.cvtColor(rgb, cv2.COLOR_RGB2RGBA).tobytes()
        h, w = rgb.shape[:2]
        image = q.CIImage.imageWithBitmapData_bytesPerRow_size_format_colorSpace_(
            q.NSData.dataWithBytes_length_(data, len(data)),
            w * 4,
            (w, h),
            q.kCIFormatRGBA8,
            q.CGColorSpaceCreateDeviceRGB(),
        )
        run = handler.alloc().initWithCIImage_options_(image, {})
        req = request.alloc().init()
        if not run.performRequests_error_([req], objc.NULL) or not req.results():
            raise RuntimeError("Scene classification unavailable")
        return _scene_tags(
            {str(r.identifier()): float(r.confidence()) for r in req.results()}
        )


def _scene_tags(scores):
    # Borderline garment scores can change with JPEG resizing. Only let
    # corroborating scene evidence support them, never a bright object alone.
    tags = {key for key, value in scores.items() if value >= 0.35}
    if (
        scores.get("wedding_dress", 0) >= 0.30
        and scores.get("wedding", 0) >= 0.50
        and scores.get("clothing", 0) >= 0.50
    ):
        tags.add("wedding_dress")
    return tags


def _rect(x, y, w, h, width, height):
    x0, y0 = max(0, x), max(0, y)
    right, bottom = min(width, x + w), min(height, y + h)
    if right - x0 < 9 or bottom - y0 < 9:
        return None
    return {
        "left": x0 / width,
        "top": y0 / height,
        "right": right / width,
        "bottom": bottom / height,
    }


def _patch(mask, score, size, minimum):
    """Pick a well supported *box*, never a single extreme pixel."""
    height, width = mask.shape
    side = max(12, int(size) // 2 * 2)
    if side >= min(width, height):
        return None

    def average(x):
        return cv2.boxFilter(
            x.astype(np.float32), -1, (side, side), borderType=cv2.BORDER_CONSTANT
        )

    overlap = average(mask)
    viable = overlap >= minimum
    if not viable.any():
        return None
    rank = average(score * mask) + overlap * 0.16
    y, x = np.unravel_index(np.argmax(np.where(viable, rank, -1000)), rank.shape)
    return _rect(float(x) - side // 2, float(y) - side // 2, side, side, width, height)


def _eyes(face):
    # The detection backends return eye landmarks in upright pixel coordinates.
    points = getattr(face, "landmarks", None)
    if (
        points is None
        or getattr(face, "backend", "") in ("opencv", "cascade")
        or getattr(face, "extra", {}).get("eyes_unmeasured")
        or abs(getattr(face, "yaw", 0)) > 27
        or abs(getattr(face, "roll", 0)) > 23
    ):
        return None
    pair = np.array(
        [
            points[list(indices), :2].mean(axis=0)
            for indices in (faces.LEFT_EYE, faces.RIGHT_EYE)
        ]
    )
    if not np.isfinite(pair).all() or np.min(pair) <= 0:
        return None
    return pair[np.argsort(pair[:, 0])]


def _visible(rgb, boxes, matte):
    h, w = rgb.shape[:2]
    small = min(w, h)
    faces_in_view = []
    for index, coords in enumerate(boxes):
        if len(coords) != 4 or not np.isfinite(coords).all():
            continue
        left, top, fw, fh = (float(a) * b for a, b in zip(coords, (w, h, w, h)))
        if min(fw, fh) < max(17, small * 0.045) or max(fw, fh) > 3 * min(fw, fh):
            continue
        box = _rect(left, top, fw, fh, w, h)
        if not box:
            continue
        if matte is not None:
            inside = matte[
                int(max(0, top)) : int(top + fh), int(max(0, left)) : int(left + fw)
            ]
            if inside.size == 0 or inside.mean() < 0.45:
                continue
        faces_in_view.append((left, top, fw, fh, index))
    return faces_in_view


def _candidates(rgb, boxes, matte, tags, eye_pairs=(), patches=None, extras=()):
    h, w = rgb.shape[:2]
    small = min(w, h)
    if small < 32:
        return []
    y, x = np.ogrid[:h, :w]
    result = []

    def add(kind, label, box):
        if box:
            result.append({"kind": kind, "label": label, "area": box})

    faces_in_view = _visible(rgb, boxes, matte)
    patches = dict(patches or {})
    # Recovered rows already passed an independent person mask in the crop.
    # Keep them separate from the whole-scene matte and original eye indices.
    for i, (region, cheek) in enumerate(extras, len(boxes)):
        left, top, fw, fh = [float(z) * v for z, v in zip(region, (w, h, w, h))]
        if _rect(left, top, fw, fh, w, h):
            faces_in_view.append((left, top, fw, fh, i))
            patches[i] = cheek
    # Keep the largest faces, then give them a stable spatial order.
    best = sorted(faces_in_view, key=lambda r: -r[2] * r[3])[:_LIMIT]
    best.sort(key=lambda r: r[0] + 0.5 * r[2])
    cheeks = []
    lum = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    for n, (left, top, fw, fh, index) in enumerate(best, 1):
        suffix = " " + str(n) if len(best) > 1 else ""
        add("face", "Face" + suffix, _rect(left, top, fw, fh, w, h))
        # A contour can also contradict the two-eye estimate. Never fall back
        # to an eye offset in an area the detailed check explicitly rejected.
        if index in patches:
            if patches[index]:
                cheeks.append(("cheek", "Cheek" + suffix, patches[index]))
            continue
        # Geometry only. Sample the smoother of the two possible cheek boxes.
        # Do not use a color range or assume an ideal skin brightness.
        if index >= len(eye_pairs) or eye_pairs[index] is None:
            continue
        eyes = eye_pairs[index]
        across = eyes[1] - eyes[0]
        distance = float(np.linalg.norm(across))
        if not 0.25 * fw <= distance <= 0.55 * fw or abs(across[1]) > 0.42 * distance:
            continue
        down = np.array([-across[1], across[0]])
        side = distance * 0.38
        sides = []
        for eye, sign in zip(eyes, (-1, 1)):
            cx, cy = eye + 0.47 * down + sign * 0.055 * across
            if not (
                left + 0.13 * fw < cx < left + 0.87 * fw
                and top + 0.29 * fh < cy < top + 0.68 * fh
            ):
                continue
            box = _rect(
                float(cx) - side * 0.5, float(cy) - side * 0.5, side, side, w, h
            )
            if not box:
                continue
            ys = slice(int(box["top"] * h), int(box["bottom"] * h))
            xs = slice(int(box["left"] * w), int(box["right"] * w))
            if matte is not None and matte[ys, xs].mean() < 0.8:
                continue
            sides.append((float(lum[ys, xs].std()), box))
        if sides:
            noise, box = min(sides, key=lambda v: v[0])
            if noise < 0.11:
                cheeks.append(("cheek", "Cheek" + suffix, box))

    for item in cheeks:
        add(*item)
    if matte is None:
        return result
    high = rgb.max(axis=2).astype(np.float32)
    low = rgb.min(axis=2).astype(np.float32)
    chroma = (high - low) / 255
    subject = matte > 0.90
    if best:
        torso = np.zeros((h, w), dtype=bool)
        lower = np.zeros_like(torso)
        for left, top, fw, fh, _ in best:
            cx = left + 0.5 * fw
            torso |= (
                (abs(x - cx) < 1.6 * fw) & (y >= top + 1.23 * fh) & (y < top + 5.4 * fh)
            )
            lower |= (
                (abs(x - cx) < 1.6 * fw) & (y >= top + 1.75 * fh) & (y < top + 6 * fh)
            )
        for left, top, fw, fh, _ in faces_in_view:
            torso &= ~(
                (x > left - 0.3 * fw)
                & (x < left + 1.3 * fw)
                & (y > top - 0.65 * fh)
                & (y < top + 1.22 * fh)
            )
        fabric = torso & subject
        # Estimates are always labelled as patches, never garment recognition.
        side = min(0.145 * small, 0.85 * max(min(f[2:4]) for f in best))
        light = fabric & (lum > 0.68) & (chroma < 0.20)
        dark = fabric & (lum < 0.33) & (chroma < 0.26)
        if "wedding_dress" in tags:
            patch = _patch(light, lum + 0.2 * y / h, side, 0.83)
            if patch is None:
                # Under warm indoor lighting even the lightest cloth may be yellow.
                # Require a broad patch lower on the body, clear of faces and shoulders.
                red, green, blue = cv2.split(rgb.astype(np.float32))
                warm = (
                    fabric
                    & lower
                    & (lum > 0.55)
                    & (
                        (chroma < 0.17)
                        | (
                            (chroma < 0.51)
                            & (red >= green)
                            & (red - green < 46)
                            & (green >= blue)
                        )
                    )
                )
                patch = _patch(warm, lum, side * 0.85, 0.92)
            add("light", "Light fabric", patch)
        if tags & {"suit", "tuxedo"}:
            add("dark", "Dark fabric", _patch(dark & lower, 1 - lum, side, 0.86))

    outside = matte < 0.06
    if tags & {"sky", "blue_sky", "cloudy", "sky_cloudy"}:
        blue = rgb[:, :, 2].astype(np.float32) - rgb[:, :, 0]
        sky = (
            outside
            & (y < h * 0.4)
            & (
                ((lum > 0.52) & ((blue >= 0) | (chroma < 0.09)))
                | ((blue > 35) & (lum > 0.16))
            )
        )
        if "blue_sky" in tags and (sky & (blue > 35)).mean() > 0.02:
            sky &= blue > 20
        # A sky candidate must be connected to the upper edge, not an isolated wall.
        _, components = cv2.connectedComponents(sky.astype(np.uint8))
        top_labels = np.unique(components[: max(1, h // 24)])
        sky &= np.isin(components, top_labels)
        if sky[: max(1, h // 8)].mean() >= 0.14:
            add("sky", "Sky", _patch(sky, lum - 0.35 * (y / h), 0.16 * small, 0.94))
    if best and subject.mean() > 0.04 and outside.mean() > 0.07:
        # Vision can miss the train of a dress. Stay clear of the whole lower
        # silhouette under each face, even when the matte ends early.
        for left, top, fw, fh, _ in faces_in_view:
            outside &= ~((abs(x - left - 0.5 * fw) < 2.25 * fw) & (y > top + 0.5 * fh))
        add(
            "background",
            "Background",
            _patch(outside, lum - 0.25 * y / h, 0.165 * small, 0.98),
        )
    return result


def locate(image):
    """Local, optional analysis. Return no guessed center subject on missing evidence."""
    preview = image.copy()
    preview.thumbnail((_MAX_SIDE, _MAX_SIDE), Image.Resampling.LANCZOS)
    rgb = np.array(preview.convert("RGB"))
    unavailable = []
    eye_pairs = []
    with _VISION:
        try:
            found = faces.detect_faces(rgb)
            if found is None:
                unavailable.append("faces")
            # On upright previews inverted detections can be folds in fabric.
            upright = [f for f in found or [] if abs(getattr(f, "roll", 0)) < 80]
            boxes = [f.bbox for f in upright]
            eye_pairs = [_eyes(face) for face in upright]
        except (RuntimeError, OSError, ValueError, ImportError, cv2.error):
            boxes = []
            unavailable.append("faces")
        try:
            matte = portrait_regions.person_matte(rgb)
            if (
                matte.shape != rgb.shape[:2]
                or not np.isfinite(matte).all()
                or matte.min() < 0
                or matte.max() > 1.0001
            ):
                raise ValueError("Invalid person matte")
        except (
            RuntimeError,
            OSError,
            ValueError,
            ImportError,
            LookupError,
            AttributeError,
            cv2.error,
        ):
            matte = None
            unavailable.append("people")
        try:
            tags = _scene(rgb) if matte is not None else set()
            if matte is None:
                unavailable.append("scene")
        except (
            RuntimeError,
            OSError,
            ValueError,
            ImportError,
            LookupError,
            AttributeError,
            cv2.error,
        ):
            tags = set()
            unavailable.append("scene")
        patches, extras = {}, []
        if "faces" not in unavailable:
            try:
                accepted = {
                    row[4]: boxes[row[4]] for row in _visible(rgb, boxes, matte)
                }
                patches, extras = studio_landmarks.refine(
                    image, matte, accepted, tags, limit=_LIMIT
                )
            except (
                RuntimeError,
                OSError,
                ValueError,
                ImportError,
                LookupError,
                AttributeError,
                TypeError,
                cv2.error,
            ):
                # Optional Apple framework. Keep the original detector and
                # any measured eyes when the second pass is unavailable.
                pass
    areas = _candidates(rgb, boxes, matte, tags, eye_pairs, patches, extras)
    return {"areas": areas, "unavailable": unavailable}


def reading(image, area):
    crop = studio_detail.cut(image, area)
    return {
        "medianLight": int(ImageStat.Stat(crop.convert("L")).median[0]),
        **studio_detail.measure(crop),
    }


def report(image, *, thumbnails=False):
    data = locate(image)
    for entry in data["areas"]:
        entry["current"] = reading(image, entry["area"])
        if thumbnails:
            entry["image"] = studio_detail.photo(
                studio_detail.cut(image, entry["area"]), 96
            )
    return data


def track(report, original, candidate, key):
    """Use identical normalized rectangles across versions, even if a face gets darker."""
    studio_detail.aligned(original, candidate)
    for row in report["areas"]:
        try:
            row[key] = reading(candidate, row["area"])
        except ValueError:
            row[key] = None
