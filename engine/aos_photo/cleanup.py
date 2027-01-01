"""Optional local finishing passes. Candidate dust marks never select themselves."""

import cv2
import numpy as np


def denoise(rgb, strength):
    """Filter color more than luminance. Overlap stripes to keep peak RAM bounded."""
    if not strength:
        return rgb
    out = np.empty_like(rgb)
    mix = strength / 100
    for start in range(0, len(rgb), 512):
        low, high = max(0, start - 8), min(len(rgb), start + 520)
        patch = rgb[low:high]
        y, cr, cb = cv2.split(cv2.cvtColor(patch, cv2.COLOR_RGB2YCrCb))
        # Use local differences for range weights rather than smoothing across edges.
        light = cv2.bilateralFilter(y, 5, 6 + mix * 27, 1.7)
        red = cv2.bilateralFilter(cr, 7, 8 + mix * 32, 2.4)
        blue = cv2.bilateralFilter(cb, 7, 8 + mix * 32, 2.4)
        smooth = cv2.cvtColor(cv2.merge((light, red, blue)), cv2.COLOR_YCrCb2RGB)
        merged = cv2.addWeighted(patch, 1 - mix, smooth, mix, 0)
        out[start : start + 512] = merged[start - low : start - low + 512]
    return out


def dust_candidates(rgb):
    """Find small dark, round blemishes in otherwise smooth areas. No removal here."""
    h, w = rgb.shape[:2]
    scale = min(1, 1600 / max(w, h))
    if min(w, h) * scale < 64:
        return []
    if scale < 1:
        rgb = cv2.resize(
            rgb, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA
        )
    h, w = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0.8)
    residual = cv2.subtract(
        cv2.GaussianBlur(gray, (0, 0), max(2.5, min(w, h) * 0.007)), gray
    )
    mask = cv2.threshold(residual, 10, 255, cv2.THRESH_BINARY)[1]
    _count, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    items = []
    # Examine at most 500 compact components, including in highly textured scenes.
    sizes = stats[1:, 2:4]
    possible = (
        np.flatnonzero(
            (sizes.min(axis=1) >= 2) & (sizes.max(axis=1) <= max(6, 0.034 * min(h, w)))
        )
        + 1
    )
    for i in possible[np.argsort(-stats[possible, 4])[:500]]:
        x, y = centers[i]
        dx, dy, area = stats[i, 2:]
        r = max(dx, dy) / 2
        if (
            min(dx, dy) < r
            or area < 0.46 * dx * dy
            or min(x, y, w - x, h - y) < 3 * r + 2
        ):
            continue
        left, top = int(x - 3 * r), int(y - 3 * r)
        crop = gray[top : int(y + 3 * r + 1), left : int(x + 3 * r + 1)]
        yy, xx = np.ogrid[: crop.shape[0], : crop.shape[1]]
        distance = np.hypot(xx + left - x, yy + top - y)
        ring = crop[(distance > 1.6 * r) & (distance < 2.8 * r)]
        middle = crop[distance <= max(0.65 * r, 1)]
        if not middle.size or not ring.size or ring.std() > 6:
            continue
        contrast = float(np.median(ring) - float(np.median(middle)))
        if not 13 <= contrast <= 145:
            continue
        items.append(
            (
                contrast / (2 + ring.std()),
                {
                    "x": float(x / (w - 1)),
                    "y": float(y / (h - 1)),
                    "radius": float(max(0.002, (r * 1.38 + 1) / min(h, w))),
                },
            )
        )
    return [spot for _, spot in sorted(items, key=lambda item: -item[0])[:24]]


def soften(rgb, strength):
    """Edge-aware skin finish only within detected faces. Preserve eyes, lips and fine texture."""
    from aos_engine.local_masks import detect_mask_faces, skin_mask

    h, w = rgb.shape[:2]
    scale = min(1, 1400 / max(h, w))
    small = (
        cv2.resize(
            rgb, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA
        ).astype(np.float32)
        / 255
    )
    faces = detect_mask_faces(small)
    if not faces:
        raise ValueError("No clear face")
    matte = skin_mask(small, faces)
    output = rgb.copy()
    changed = False
    for face in faces:
        x, y, fw, fh = face["bbox"]
        a, b = max(0, round(x * w)), max(0, round(y * h))
        c, d = min(w, round((x + fw) * w)), min(h, round((y + fh) * h))
        if min(c - a, d - b) < 40:
            continue
        region = rgb[b:d, a:c]
        part = matte[
            round(b * scale) : round(d * scale), round(a * scale) : round(c * scale)
        ]
        if not part.size or part.mean() < 0.08:
            continue
        mask = cv2.resize(part, (c - a, d - b), interpolation=cv2.INTER_LINEAR)
        v, u = np.ogrid[-1 : 1 : (d - b) * 1j, -1 : 1 : (c - a) * 1j]
        # Protect the eyelids, brows and mouth even when the color estimate includes them.
        eyes = np.hypot((abs(u) - 0.38) / 0.43, (v + 0.25) / 0.26)
        mouth = np.hypot(u / 0.56, (v - 0.5) / 0.23)
        weight = (
            mask
            * np.clip((1 - np.hypot(u, v)) * 5, 0, 1)
            * np.clip((np.minimum(eyes, mouth) - 0.78) * 3, 0, 1)
        )
        if weight.max() < 0.2:
            continue
        smooth = cv2.bilateralFilter(region, 9, 26, 3.2)
        output[b:d, a:c] = np.clip(
            np.rint(
                region
                + (smooth.astype(np.float32) - region)
                * weight[..., None]
                * (strength * 0.007)
            ),
            0,
            255,
        )
        changed = True
    if not changed:
        raise ValueError("No reliable skin region")
    return output


def filtered(rgb, look, amount):
    from .curves import PRESETS, spline_lut

    if look == "none" or not amount:
        return rgb
    curve = {
        "matte": "matte-film",
        "noir": "strong-contrast",
        "punch": "medium-contrast",
    }.get(look, "linear")
    lut = spline_lut(PRESETS[curve]) * 255
    # Keep white and black neutral for the warm and cool print looks.
    tint = 4 * (lut / 255) * (1 - lut / 255)
    offsets = {"amber": (11, 3, -10), "slate": (-9, 2, 12)}.get(look, (0, 0, 0))
    table = (
        np.clip(np.rint(lut[:, None] + tint[:, None] * offsets), 0, 255)
        .astype(np.uint8)
        .reshape(256, 1, 3)
    )
    source = (
        cv2.cvtColor(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
        if look == "noir"
        else rgb
    )
    return cv2.addWeighted(
        rgb, 1 - amount / 100, cv2.LUT(source, table), amount / 100, 0
    )
