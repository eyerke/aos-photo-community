"""Portrait Touch-Up pixel math.

Customer-facing copy says Portrait Touch-Up. This module is the compositor
and the offline layer builder: five tools, W3C Soft Light, and tapered
normal delta islands. No other retouch product is implemented here.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

# Locked product. Order is the bake order.
TOOL_IDS = ("acne", "smooth", "teeth", "eyes", "flyaways")
TOOL_LABELS = {
    "acne": "Acne Removal",
    "smooth": "Smooth Skin",
    "teeth": "Whiten Teeth",
    "eyes": "Eye Pop",
    "flyaways": "Hair Flyaways",
}
LAYER_FILES = (
    "Heal.png",
    "DodgeBurn_SoftLight.png",
    "WhiteTeeth.png",
    "EyePop.png",
    "StrayHairs.png",
)
LAYER_MODES = {
    "Heal.png": "normal",
    "DodgeBurn_SoftLight.png": "softLight",
    "WhiteTeeth.png": "normal",
    "EyePop.png": "normal",
    "StrayHairs.png": "normal",
}
DEFAULT_RECIPE = {
    "acne": {"enabled": True, "amount": 80},
    "smooth": {"enabled": True, "amount": 70},
    "teeth": {"enabled": True, "amount": 60},
    "eyes": {"enabled": True, "amount": 55},
    "flyaways": {"enabled": True, "amount": 75},
}
SMOOTH_PRESETS = (
    ("off", 0),
    ("light", 35),
    ("natural", 70),
    ("editorial", 100),
)
NEUTRAL_GRAY = 128


def soft_light_w3c(b: np.ndarray, s: np.ndarray) -> np.ndarray:
    """W3C Soft Light. ``s == 0.5`` is bit-for-bit identity."""
    base = np.asarray(b, dtype=np.float64)
    blend = np.asarray(s, dtype=np.float64)
    d = np.where(
        base <= 0.25,
        ((16.0 * base - 12.0) * base + 4.0) * base,
        np.sqrt(np.maximum(base, 0.0)),
    )
    return np.where(
        blend <= 0.5,
        base - (1.0 - 2.0 * blend) * base * (1.0 - base),
        base + (2.0 * blend - 1.0) * (d - base),
    )


def scale_softlight(s_raw: np.ndarray, opacity: float) -> np.ndarray:
    """Interpolate a Soft Light map toward neutral gray. ``s(w) = 0.5 + w * (s_raw - 0.5)``."""
    weight = float(opacity)
    raw = np.asarray(s_raw, dtype=np.float64)
    return 0.5 + weight * (raw - 0.5)


def decode_softlight_u8(channel: np.ndarray) -> np.ndarray:
    """Map stored gray to the blend coordinate. 128 is exactly 0.5, not 128/255."""
    return 0.5 + (np.asarray(channel, dtype=np.float64) - NEUTRAL_GRAY) / 255.0


def encode_softlight_u8(s: np.ndarray) -> np.ndarray:
    coded = np.round(NEUTRAL_GRAY + (np.asarray(s, dtype=np.float64) - 0.5) * 255.0)
    return np.clip(coded, 0, 255).astype(np.uint8)


def composite_retouch_layers(base_rgb_u8: np.ndarray, layers: list[dict]) -> np.ndarray:
    """Bake normal and softLight layers. Unchanged pixels stay the original bytes."""
    base_u8 = np.asarray(base_rgb_u8, dtype=np.uint8)
    if base_u8.ndim != 3 or base_u8.shape[-1] != 3:
        raise ValueError("base image must be RGB uint8")
    working = base_u8.astype(np.float64) / 255.0
    changed = np.zeros(base_u8.shape[:2], dtype=bool)
    for layer in layers:
        opacity = float(layer.get("opacity", 1.0))
        if opacity <= 0.0:
            continue
        rgba = np.asarray(layer["rgba"])
        if rgba.shape[:2] != base_u8.shape[:2]:
            raise ValueError("layer size does not match the base image")
        mode = layer.get("mode") or "normal"
        if mode == "softLight":
            s = scale_softlight(decode_softlight_u8(rgba[..., :3]), opacity)
            alpha = rgba[..., 3].astype(np.float64) / 255.0
            blended = soft_light_w3c(working, s)
            neutral = np.max(np.abs(s - 0.5), axis=-1) <= 1e-12
            use = (alpha > 0.0) & ~neutral
            if not np.any(use):
                continue
            a = alpha[..., None]
            working = np.where(use[..., None], working * (1.0 - a) + blended * a, working)
            changed |= use
            continue
        alpha = np.clip(rgba[..., 3].astype(np.float64) / 255.0 * opacity, 0.0, 1.0)
        use = alpha > 0.0
        if not np.any(use):
            continue
        src = rgba[..., :3].astype(np.float64) / 255.0
        a = alpha[..., None]
        working = np.where(use[..., None], working * (1.0 - a) + src * a, working)
        changed |= use
    baked = np.clip(np.round(working * 255.0), 0, 255).astype(np.uint8)
    baked[~changed] = base_u8[~changed]
    return baked


def _distance_inside(mask: np.ndarray) -> np.ndarray:
    region = (np.asarray(mask) > 0).astype(np.uint8)
    if not np.any(region):
        return np.zeros(region.shape, dtype=np.float64)
    return cv2.distanceTransform(region, cv2.DIST_L2, 3).astype(np.float64)


def encode_normal_island(base_u8: np.ndarray, healed_u8: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Normal RGBA island. Outer 3px converges to the base within 2 levels and alpha falls to 0."""
    base = np.asarray(base_u8, dtype=np.uint8)
    healed = np.asarray(healed_u8, dtype=np.uint8)
    dist = _distance_inside(mask)
    inside = dist > 0.0
    taper = np.clip(dist / 3.0, 0.0, 1.0)
    delta = healed.astype(np.float64) - base.astype(np.float64)
    change = delta * taper[..., None]
    perimeter = inside & (dist <= 3.0)
    if np.any(perimeter):
        change[perimeter] = np.clip(change[perimeter], -2.0, 2.0)
    rgb = base.astype(np.float64).copy()
    rgb[inside] = base.astype(np.float64)[inside] + change[inside]
    alpha = np.zeros(base.shape[:2], dtype=np.float64)
    alpha[inside] = np.clip(taper[inside], 0.0, 1.0) * 255.0
    rgba = np.zeros((*base.shape[:2], 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    rgba[..., 3] = np.clip(np.round(alpha), 0, 255).astype(np.uint8)
    rgba[~inside, :3] = base[~inside]
    rgba[~inside, 3] = 0
    return rgba


def skin_mask(rgb_u8: np.ndarray) -> np.ndarray:
    ycrcb = cv2.cvtColor(np.asarray(rgb_u8, dtype=np.uint8), cv2.COLOR_RGB2YCrCb)
    y = ycrcb[..., 0]
    cr = ycrcb[..., 1]
    cb = ycrcb[..., 2]
    return (y > 60) & (cr > 140) & (cr < 175) & (cb > 90) & (cb < 130)


def _face_region(shape: tuple[int, int], faces: list[dict]) -> np.ndarray:
    region = np.zeros(shape, dtype=np.uint8)
    height, width = shape
    for face in faces:
        x, y, w, h = [float(v) for v in face["bbox"]]
        pad_x = 0.08 * w
        pad_y = 0.08 * h
        x0 = max(0, int(np.floor(x - pad_x)))
        y0 = max(0, int(np.floor(y - pad_y)))
        x1 = min(width, int(np.ceil(x + w + pad_x)))
        y1 = min(height, int(np.ceil(y + h + pad_y)))
        region[y0:y1, x0:x1] = 1
    return region


def smooth_skin_layer(rgb_u8: np.ndarray, faces: list[dict] | None = None) -> np.ndarray:
    """Full-frame #808080 Soft Light map. Pores (r <= 2.5px) are not in the map."""
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    height, width = rgb.shape[:2]
    luma = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    fine = cv2.GaussianBlur(luma.astype(np.float64), (0, 0), 2.2)
    broad = cv2.GaussianBlur(luma.astype(np.float64), (0, 0), 12.0)
    band = fine - broad
    # A second blur at the pore cutoff keeps r <= 2.5px out of the map.
    deviation = cv2.GaussianBlur(np.clip(-band / 80.0, -0.12, 0.12), (0, 0), 2.2)
    skin = skin_mask(rgb)
    if faces:
        skin = skin & (_face_region((height, width), faces) > 0)
    dist = _distance_inside(skin)
    taper = np.clip(dist / 3.0, 0.0, 1.0)
    s = np.full((height, width), 0.5, dtype=np.float64)
    active = skin & (dist > 0.0)
    s[active] = 0.5 + deviation[active] * taper[active]
    gray = np.full((height, width), NEUTRAL_GRAY, dtype=np.uint8)
    gray[active] = encode_softlight_u8(s[active])
    gray[~active] = NEUTRAL_GRAY
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[..., 0] = gray
    rgba[..., 1] = gray
    rgba[..., 2] = gray
    rgba[..., 3] = 255
    return rgba


def _bbox_tuple(face: dict) -> tuple[int, int, int, int]:
    x, y, w, h = [float(v) for v in face["bbox"]]
    return int(np.floor(x)), int(np.floor(y)), int(np.ceil(w)), int(np.ceil(h))


def _mouth_polygon(face: dict, shape: tuple[int, int]) -> np.ndarray:
    mouth = face.get("mouth")
    if mouth is not None and len(mouth) >= 3:
        return np.asarray(mouth, dtype=np.int32).reshape(-1, 2)
    x, y, w, h = [float(v) for v in face["bbox"]]
    left = x + 0.36 * w
    right = x + 0.64 * w
    top = y + 0.64 * h
    bottom = y + 0.74 * h
    mid_x = (left + right) / 2.0
    return np.array(
        [[left, top], [mid_x, top + 0.01 * h], [right, top], [right - 0.04 * w, bottom], [mid_x, bottom + 0.01 * h], [left + 0.04 * w, bottom]],
        dtype=np.int32,
    )


def _eyes(face: dict) -> list[tuple[float, float, float, float]]:
    eyes = face.get("eyes")
    if eyes:
        return [(float(e[0]), float(e[1]), float(e[2]), float(e[3])) for e in eyes]
    x, y, w, h = [float(v) for v in face["bbox"]]
    rx = max(2.0, 0.07 * w)
    ry = max(2.0, 0.035 * h)
    cy = y + 0.40 * h
    return [(x + 0.35 * w, cy, rx, ry), (x + 0.65 * w, cy, rx, ry)]


def _polygon_mask(shape: tuple[int, int], polygon: np.ndarray) -> np.ndarray:
    mask = np.zeros(shape, dtype=np.uint8)
    if polygon.size == 0:
        return mask
    cv2.fillPoly(mask, [np.asarray(polygon, dtype=np.int32).reshape(-1, 1, 2)], 1)
    return mask


def enamel_mask(rgb_u8: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """Teeth pixels inside the dental-arch polygon. Lips, gums, and philtrum fail the gate."""
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    inside = _polygon_mask(rgb.shape[:2], polygon) > 0
    r = rgb[..., 0].astype(np.int16)
    g = rgb[..., 1].astype(np.int16)
    b = rgb[..., 2].astype(np.int16)
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    enamel = (luma >= 150) & (r <= g + 8) & (np.abs(r - g) <= 22) & (np.abs(g - b) <= 30) & (g >= 120)
    return inside & enamel


def _component_mask(binary: np.ndarray, min_area: int, max_area: int) -> np.ndarray:
    mask = binary.astype(np.uint8)
    count, labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    keep = np.zeros(mask.shape, dtype=bool)
    for label in range(1, count):
        area = int(stats[label, cv2.CC_STAT_AREA])
        if min_area <= area <= max_area:
            keep |= labels == label
    return keep


def acne_mask(rgb_u8: np.ndarray, faces: list[dict]) -> np.ndarray:
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    red = rgb[..., 0].astype(np.float32) - rgb[..., 1].astype(np.float32)
    local = red - cv2.GaussianBlur(red, (0, 0), 6.0)
    spots = (local > 16.0) & (red > 22.0) & (rgb[..., 0] > 90)
    spots = _component_mask(spots, 6, 90)
    if faces:
        spots &= _face_region(rgb.shape[:2], faces) > 0
        blocked = np.zeros(rgb.shape[:2], dtype=bool)
        for face in faces:
            blocked |= _polygon_mask(rgb.shape[:2], _mouth_polygon(face, rgb.shape[:2])) > 0
            for cx, cy, rx, ry in _eyes(face):
                eye = np.zeros(rgb.shape[:2], dtype=np.uint8)
                cv2.ellipse(eye, (int(round(cx)), int(round(cy))), (max(1, int(round(rx))), max(1, int(round(ry)))), 0, 0, 360, 1, -1)
                blocked |= eye > 0
        spots &= ~blocked
    return spots


def _restore_pore_grain(rgb_u8: np.ndarray, healed_u8: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Put r <= 2.5px grain from the original back onto the healed low frequency."""
    rgb = rgb_u8.astype(np.float64)
    healed = healed_u8.astype(np.float64)
    high = rgb - cv2.GaussianBlur(rgb, (0, 0), 2.2)
    low = cv2.GaussianBlur(healed, (0, 0), 2.2)
    restored = low + np.clip(high, -6.0, 6.0)
    out = healed.copy()
    on = mask > 0
    out[on] = restored[on]
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def acne_layer(rgb_u8: np.ndarray, faces: list[dict]) -> np.ndarray:
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    spots = acne_mask(rgb, faces)
    if not np.any(spots):
        return encode_normal_island(rgb, rgb, spots)
    healed = cv2.inpaint(rgb, spots.astype(np.uint8), 3, cv2.INPAINT_TELEA)
    healed = _restore_pore_grain(rgb, healed, spots)
    return encode_normal_island(rgb, healed, spots)


def teeth_layer(rgb_u8: np.ndarray, faces: list[dict]) -> np.ndarray:
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    enamel = np.zeros(rgb.shape[:2], dtype=bool)
    for face in faces:
        enamel |= enamel_mask(rgb, _mouth_polygon(face, rgb.shape[:2]))
    healed = rgb.astype(np.float64).copy()
    if np.any(enamel):
        healed[enamel, 0] = np.clip(healed[enamel, 0] - 10.0, 0, 255)
        healed[enamel, 1] = np.clip(healed[enamel, 1] + 6.0, 0, 255)
        healed[enamel, 2] = np.clip(healed[enamel, 2] + 22.0, 0, 255)
    healed_u8 = np.clip(np.round(healed), 0, 255).astype(np.uint8)
    return encode_normal_island(rgb, healed_u8, enamel)


def _eye_masks(shape: tuple[int, int], faces: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    eye = np.zeros(shape, dtype=np.uint8)
    iris = np.zeros(shape, dtype=np.uint8)
    for face in faces:
        for cx, cy, rx, ry in _eyes(face):
            center = (int(round(cx)), int(round(cy)))
            cv2.ellipse(eye, center, (max(1, int(round(rx))), max(1, int(round(ry)))), 0, 0, 360, 1, -1)
            cv2.ellipse(iris, center, (max(1, int(round(rx * 0.46))), max(1, int(round(ry * 0.55)))), 0, 0, 360, 1, -1)
    return eye > 0, iris > 0


def eyes_layer(rgb_u8: np.ndarray, faces: list[dict]) -> np.ndarray:
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    eye, iris = _eye_masks(rgb.shape[:2], faces)
    healed = rgb.astype(np.float64).copy()
    luma = 0.2126 * healed[..., 0] + 0.7152 * healed[..., 1] + 0.0722 * healed[..., 2]
    sclera = eye & ~iris & (luma >= 145)
    if np.any(sclera):
        neutral = (healed[sclera, 1] + healed[sclera, 2]) / 2.0
        healed[sclera, 0] = np.minimum(healed[sclera, 0], neutral + 6.0)
    iris_px = iris & (luma < 170)
    if np.any(iris_px):
        blur = cv2.GaussianBlur(luma, (0, 0), 1.1)
        detail = np.clip(luma - blur, -14.0, 14.0)
        healed[iris_px] = np.clip(healed[iris_px] + detail[iris_px, None] * 0.85, 0, 255)
    catch = iris & (luma >= 188)
    if np.any(catch):
        healed[catch] = np.clip(healed[catch] + 16.0, 0, 255)
    healed_u8 = np.clip(np.round(healed), 0, 255).astype(np.uint8)
    return encode_normal_island(rgb, healed_u8, eye)


def flyaway_mask(rgb_u8: np.ndarray, faces: list[dict]) -> np.ndarray:
    """1–3px directional ridges. Thicker hair mass is left alone."""
    gray = cv2.cvtColor(np.asarray(rgb_u8, dtype=np.uint8), cv2.COLOR_RGB2GRAY)
    kernels = ((9, 1), (1, 9), (7, 3), (3, 7))
    responses = [cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, k)) for k in kernels]
    blackhat = np.maximum.reduce(responses)
    median = cv2.medianBlur(gray, 5)
    thin = (blackhat >= 8) & (gray.astype(np.int16) + 6 < median.astype(np.int16))
    opened = cv2.morphologyEx(thin.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    thin = thin & (opened == 0)
    if faces:
        height, width = gray.shape
        near = np.zeros(gray.shape, dtype=np.uint8)
        for face in faces:
            x, y, w, h = [float(v) for v in face["bbox"]]
            x0 = max(0, int(x - 0.35 * w))
            y0 = max(0, int(y - 0.45 * h))
            x1 = min(width, int(x + w + 0.35 * w))
            y1 = min(height, int(y + h + 0.20 * h))
            near[y0:y1, x0:x1] = 1
        thin &= near > 0
    return thin


def flyaways_layer(rgb_u8: np.ndarray, faces: list[dict]) -> np.ndarray:
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    mask = flyaway_mask(rgb, faces)
    healed = rgb.astype(np.float64).copy()
    if np.any(mask):
        kernels = ((9, 1), (1, 9), (7, 3), (3, 7))
        responses = np.stack(
            [cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, k)) for k in kernels],
            axis=0,
        )
        winner = np.argmax(responses, axis=0)
        horizontal = mask & ((winner == 0) | (winner == 2))
        vertical = mask & ~horizontal
        up = np.roll(rgb, 4, axis=0).astype(np.float64)
        down = np.roll(rgb, -4, axis=0).astype(np.float64)
        left = np.roll(rgb, 4, axis=1).astype(np.float64)
        right = np.roll(rgb, -4, axis=1).astype(np.float64)
        healed[horizontal] = (up[horizontal] + down[horizontal]) / 2.0
        healed[vertical] = (left[vertical] + right[vertical]) / 2.0
    healed_u8 = np.clip(np.round(healed), 0, 255).astype(np.uint8)
    return encode_normal_island(rgb, healed_u8, mask)


def build_layer_pack(rgb_u8: np.ndarray, faces: list[dict]) -> dict[str, np.ndarray]:
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    return {
        "Heal.png": acne_layer(rgb, faces),
        "DodgeBurn_SoftLight.png": smooth_skin_layer(rgb, faces),
        "WhiteTeeth.png": teeth_layer(rgb, faces),
        "EyePop.png": eyes_layer(rgb, faces),
        "StrayHairs.png": flyaways_layer(rgb, faces),
    }


def recipe_opacity(recipe: dict | None) -> dict[str, float]:
    """Map the five controls onto layer opacity in 0..1. Unknown keys are ignored."""
    incoming = recipe or {}
    opacity = {}
    for tool, filename in zip(TOOL_IDS, LAYER_FILES, strict=True):
        default = DEFAULT_RECIPE[tool]
        row = incoming.get(tool) or {}
        if not isinstance(row, dict):
            row = {}
        enabled = bool(row.get("enabled", default["enabled"]))
        amount = float(row.get("amount", default["amount"]))
        amount = float(np.clip(amount, 0.0, 100.0))
        if tool == "smooth" and amount <= 0.0:
            enabled = False
        opacity[filename] = (amount / 100.0) if enabled else 0.0
    return opacity


def bake_recipe(base_rgb_u8: np.ndarray, layers: dict[str, np.ndarray], recipe: dict | None) -> np.ndarray:
    opacity = recipe_opacity(recipe)
    stack = [
        {"rgba": layers[name], "mode": LAYER_MODES[name], "opacity": opacity[name]}
        for name in LAYER_FILES
    ]
    return composite_retouch_layers(base_rgb_u8, stack)


def public_face(face: dict) -> dict[str, Any]:
    x, y, w, h = [round(float(v), 2) for v in face["bbox"]]
    return {
        "index": int(face["index"]),
        "bbox": [x, y, w, h],
        "detected": bool(face.get("detected", True)),
    }
