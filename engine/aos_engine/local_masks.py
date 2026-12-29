"""Halo-free local subject, background, and skin adjustments.

Masks start from YuNet (or cascade) face boxes, grow into a person region,
and are refined with a guided filter so the edge follows luminance rather
than a hard box. Subject lift, background darken/desaturate, and a gentle
skin warmth/smooth all stay inside those masks. OpenCV and numpy only.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

import numpy as np

DEFAULT_LOCAL = {
    "face_light": 0.,
    "subject": 0.18,
    "background": 0.16,
    "skin": 0.22,
    "enabled": True,
}


def _finite_rgb(image: np.ndarray) -> np.ndarray:
    array = np.asarray(image, dtype=np.float32)
    if array.ndim == 2:
        array = np.stack([array, array, array], axis=-1)
    if array.shape[-1] == 4:
        array = array[..., :3]
    work = np.nan_to_num(array, nan=0.0, posinf=1.0, neginf=0.0)
    peak = float(np.max(work)) if work.size else 0.0
    if peak > 1.5:
        work = work / 255.0
    return np.clip(work, 0.0, 1.0).astype(np.float32)


def _luma(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def guided_filter(guide: np.ndarray, src: np.ndarray, radius: int, eps: float = 1e-4) -> np.ndarray:
    """He guided filter. ``guide`` and ``src`` are 2-D float images."""
    import cv2

    guide_f = np.asarray(guide, dtype=np.float32)
    src_f = np.asarray(src, dtype=np.float32)
    r = max(1, int(radius))
    ksize = (2 * r + 1, 2 * r + 1)
    mean_i = cv2.boxFilter(guide_f, cv2.CV_32F, ksize, normalize=True)
    mean_p = cv2.boxFilter(src_f, cv2.CV_32F, ksize, normalize=True)
    mean_ip = cv2.boxFilter(guide_f * src_f, cv2.CV_32F, ksize, normalize=True)
    mean_ii = cv2.boxFilter(guide_f * guide_f, cv2.CV_32F, ksize, normalize=True)
    var_i = mean_ii - mean_i * mean_i
    cov_ip = mean_ip - mean_i * mean_p
    a = cov_ip / (var_i + float(eps))
    b = mean_p - a * mean_i
    mean_a = cv2.boxFilter(a, cv2.CV_32F, ksize, normalize=True)
    mean_b = cv2.boxFilter(b, cv2.CV_32F, ksize, normalize=True)
    out = mean_a * guide_f + mean_b
    return np.clip(np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=0.0), 0.0, 1.0)


def _face_boxes(faces: Iterable[Any] | None, width: int, height: int) -> list[tuple[int, int, int, int]]:
    boxes = []
    for face in faces or []:
        bbox = face.bbox if hasattr(face, "bbox") else (face.get("bbox") if isinstance(face, dict) else None)
        if not bbox or len(bbox) < 4:
            continue
        x, y, w, h = (float(v) for v in bbox[:4])
        if max(x, y, w, h) <= 1.5:
            x, y, w, h = x * width, y * height, w * width, h * height
        x0 = int(np.clip(round(x), 0, width - 1))
        y0 = int(np.clip(round(y), 0, height - 1))
        x1 = int(np.clip(round(x + w), x0 + 1, width))
        y1 = int(np.clip(round(y + h), y0 + 1, height))
        boxes.append((x0, y0, x1, y1))
    return boxes


def detect_mask_faces(image: np.ndarray) -> list[dict[str, Any]]:
    from aos_engine.faces import detect_faces

    rgb = (_finite_rgb(image) * 255.0 + 0.5).astype(np.uint8)
    found = detect_faces(rgb)
    if not found:
        return []
    return [{"bbox": list(face.bbox)} for face in found]


def subject_mask(image: np.ndarray, faces: Iterable[Any] | None = None) -> np.ndarray:
    """Soft person mask. Empty faces yield a gentle center-weighted fallback."""
    rgb = _finite_rgb(image)
    height, width = rgb.shape[:2]
    mask = np.zeros((height, width), dtype=np.float32)
    boxes = _face_boxes(faces if faces is not None else detect_mask_faces(rgb), width, height)
    if boxes:
        for x0, y0, x1, y1 in boxes:
            fw, fh = max(1, x1 - x0), max(1, y1 - y0)
            cx = 0.5 * (x0 + x1)
            cy = y0 + 0.55 * fh
            rx = 0.85 * fw
            ry = 2.15 * fh
            yy, xx = np.ogrid[:height, :width]
            ellipse = ((xx - cx) / max(rx, 1.0)) ** 2 + ((yy - cy) / max(ry, 1.0)) ** 2
            mask = np.maximum(mask, np.clip(1.15 - ellipse, 0.0, 1.0).astype(np.float32))
    else:
        yy, xx = np.ogrid[:height, :width]
        cx, cy = (width - 1) / 2.0, (height - 1) / 2.0
        rx, ry = max(width * 0.28, 1.0), max(height * 0.38, 1.0)
        ellipse = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2
        mask = np.clip(1.05 - ellipse, 0.0, 1.0).astype(np.float32)
    radius = max(2, int(round(max(height, width) / 90)))
    return guided_filter(_luma(rgb), mask, radius=radius, eps=2e-4)


def skin_mask(image: np.ndarray, faces: Iterable[Any] | None = None) -> np.ndarray:
    """Skin chroma inside face boxes, edge-aware filtered."""
    import cv2

    rgb = _finite_rgb(image)
    height, width = rgb.shape[:2]
    ycrcb = cv2.cvtColor((rgb * 255.0).astype(np.uint8), cv2.COLOR_RGB2YCrCb)
    cr = ycrcb[..., 1].astype(np.float32)
    cb = ycrcb[..., 2].astype(np.float32)
    chroma = ((cr >= 133) & (cr <= 173) & (cb >= 77) & (cb <= 127)).astype(np.float32)
    boxes = _face_boxes(faces if faces is not None else detect_mask_faces(rgb), width, height)
    region = np.zeros((height, width), dtype=np.float32)
    if boxes:
        for x0, y0, x1, y1 in boxes:
            pad_x = int(round(0.12 * (x1 - x0)))
            pad_y = int(round(0.18 * (y1 - y0)))
            xa, ya = max(0, x0 - pad_x), max(0, y0 - pad_y)
            xb, yb = min(width, x1 + pad_x), min(height, y1 + pad_y)
            region[ya:yb, xa:xb] = 1.0
        chroma = chroma * region
    else:
        chroma *= 0.35
    radius = max(2, int(round(max(height, width) / 110)))
    return guided_filter(_luma(rgb), chroma, radius=radius, eps=1.5e-4)


def portrait_detail(image, faces, texture, clarity):
    """Reduce fine luminance variation inside cheeks while preserving strong edges."""
    strength = min(.65, -texture/35., -clarity/28.)
    if not faces or strength <= 0:
        return image
    out = image
    for x, y, right, bottom in _face_boxes(faces, image.shape[1], image.shape[0]):
        h, w = bottom-y, right-x
        if min(w, h) < 36:
            continue
        face = image[y:bottom, x:right]
        luma = _luma(face)
        radius = min(12, max(2, round(min(w, h)/52)))
        base = guided_filter(luma, luma, radius, eps=.0025)
        yy, xx = np.ogrid[:h, :w]
        ellipse = ((xx/w-.5)/.48)**2 + ((yy/h-.5)/.5)**2
        mask = np.clip((1-ellipse)*3, 0, 1).astype(np.float32)
        mask *= skin_mask(face, [{"bbox": [0, 0, 1, 1]}])
        delta = np.clip(base-luma, -.035, .035) * mask * strength
        # Preserve the original color differences and any wide-gamut headroom.
        if out is image:
            out = image.copy()
        out[y:bottom, x:right] = face + delta[..., None]
    return out


def normalize_local(raw: dict | None) -> dict[str, Any]:
    base = dict(DEFAULT_LOCAL)
    if not isinstance(raw, dict):
        return base
    for key in ("subject", "background", "skin", "face_light"):
        if key in raw:
            try:
                value = float(raw[key])
            except (TypeError, ValueError):
                value = base[key]
            if not math.isfinite(value):
                value = 0.0
            base[key] = float(np.clip(value, 0.0, 1.0))
    if "enabled" in raw:
        base["enabled"] = bool(raw["enabled"])
    return base


def apply_local_adjustments(
    image: np.ndarray,
    recipe: dict | None = None,
    faces: Iterable[Any] | None = None,
) -> np.ndarray:
    """Lift the subject, ease the background, warm and smooth skin. No halo."""
    rgb = _finite_rgb(image)
    settings = normalize_local(recipe)
    if not settings.get("enabled", True):
        return rgb
    if rgb.shape[0] < 2 or rgb.shape[1] < 2:
        return rgb
    subject_amt = float(settings["subject"])
    bg_amt = float(settings["background"])
    skin_amt = float(settings["skin"])
    if max(subject_amt, bg_amt, skin_amt) <= 1e-4:
        return rgb
    detected = list(faces) if faces is not None else detect_mask_faces(rgb)
    if max(subject_amt, bg_amt) > 1e-4:
        subject = subject_mask(rgb, detected)
    out = rgb

    if subject_amt > 1e-4:
        lift = 1.0 + subject_amt * 0.22
        out = out * (1.0 - subject[..., None] * (1.0 - lift))
        # Keep the lift from blowing already-bright skin.
        out = np.minimum(out, rgb + subject_amt * 0.18)

    if bg_amt > 1e-4:
        luma = _luma(out)[..., None]
        darkened = out * (1.0 - bg_amt * 0.20)
        muted = luma + (darkened - luma) * (1.0 - bg_amt * 0.28)
        mix = (1.0 - subject[..., None]) * bg_amt
        out = out * (1.0 - mix) + muted * mix

    if skin_amt > 1e-4:
        import cv2

        skin = skin_mask(rgb, detected)
        if not np.any(skin):
            return np.clip(out, 0.0, 1.0)
        warm = out.copy()
        warm[..., 0] = np.clip(warm[..., 0] * (1.0 + 0.045 * skin_amt), 0, 1)
        warm[..., 2] = np.clip(warm[..., 2] * (1.0 - 0.030 * skin_amt), 0, 1)
        # Bound the neighborhood at native resolution. With automatic diameter,
        # OpenCV grew the work per pixel quadratically with the long edge.
        smooth = cv2.bilateralFilter(
            (np.clip(warm, 0, 1) * 255.0).astype(np.uint8),
            d=15, sigmaColor=18 + 20 * skin_amt, sigmaSpace=5,
        )
        smooth_f = smooth.astype(np.float32) / 255.0
        mix = (skin * skin_amt)[..., None]
        out = out * (1.0 - mix) + (0.55 * warm + 0.45 * smooth_f) * mix

    return np.clip(np.nan_to_num(out, nan=0.0, posinf=1.0, neginf=0.0), 0.0, 1.0).astype(np.float32)


def halo_score(before: np.ndarray, after: np.ndarray, mask: np.ndarray) -> float:
    """Mean absolute luma jump across the mask edge. Lower is cleaner."""
    a = _luma(_finite_rgb(before))
    b = _luma(_finite_rgb(after))
    edge = np.abs(np.gradient(np.asarray(mask, dtype=np.float32))[0]) + np.abs(np.gradient(np.asarray(mask, dtype=np.float32))[1])
    band = edge > 0.04
    if not np.any(band):
        return 0.0
    return float(np.mean(np.abs(b[band] - a[band])))
