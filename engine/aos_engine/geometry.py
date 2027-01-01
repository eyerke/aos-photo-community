"""Non-destructive crop, straighten, flips, and spot heal.

Heal spots are fractions of the cropped frame the preview shows. Orientation
and straighten run first, then the crop, then the heal. The raw file is never
written. Numpy and Pillow only.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from PIL import Image

ASPECTS: dict[str, tuple[float, float] | None] = {
    "original": None,
    "free": None,
    "1:1": (1.0, 1.0),
    "4:5": (4.0, 5.0),
    "5:7": (5.0, 7.0),
    "2:3": (2.0, 3.0),
    "3:2": (3.0, 2.0),
    "16:9": (16.0, 9.0),
}


def empty_recipe() -> dict[str, Any]:
    return {
        "aspect": "original",
        "portrait": False,
        "angle": 0.0,
        "rotation": 0,
        "flip_h": False,
        "flip_v": False,
        "crop": None,
        "spots": [],
        "user": False,
    }


def _clamp(value: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, float(value)))


def normalize_recipe(raw: dict | None) -> dict[str, Any]:
    """A recipe the renderer can apply. Unknown aspects become Original."""
    base = empty_recipe()
    if not isinstance(raw, dict):
        return base
    aspect = str(raw.get("aspect") or "original")
    if aspect not in ASPECTS:
        aspect = "original"
    rotation = int(raw.get("rotation") or 0) % 360
    if rotation not in {0, 90, 180, 270}:
        rotation = (round(rotation / 90) * 90) % 360
    crop = raw.get("crop")
    box = None
    if isinstance(crop, dict):
        left = _clamp(crop.get("left", 0), 0, 1)
        top = _clamp(crop.get("top", 0), 0, 1)
        right = _clamp(crop.get("right", 1), 0, 1)
        bottom = _clamp(crop.get("bottom", 1), 0, 1)
        if right - left > 0.01 and bottom - top > 0.01:
            box = {"left": left, "top": top, "right": right, "bottom": bottom}
    spots = []
    for spot in raw.get("spots") or []:
        if not isinstance(spot, dict):
            continue
        spots.append(
            {
                "id": str(spot.get("id") or len(spots) + 1),
                "x": _clamp(spot.get("x", 0.5), 0, 1),
                "y": _clamp(spot.get("y", 0.5), 0, 1),
                "r": _clamp(spot.get("r", 0.02), 0.004, 0.25),
                "feather": _clamp(spot.get("feather", 0.45), 0, 1),
                "sx": None if spot.get("sx") is None else _clamp(spot.get("sx"), 0, 1),
                "sy": None if spot.get("sy") is None else _clamp(spot.get("sy"), 0, 1),
            }
        )
    base.update(
        {
            "aspect": aspect,
            "portrait": bool(raw.get("portrait")),
            "angle": _clamp(raw.get("angle", 0), -45, 45),
            "rotation": rotation,
            "flip_h": bool(raw.get("flip_h")),
            "flip_v": bool(raw.get("flip_v")),
            "crop": box,
            "spots": spots,
            "user": bool(raw.get("user")),
        }
    )
    if raw.get("lightroom_angle") and abs(base["angle"]) >= .05:
        base["lightroom_angle"] = True
    # Old catalogs use the expanded rotation canvas.
    # Only opt in on a new straighten, never while reading a saved recipe.
    if raw.get("constrain") is True and abs(base["angle"]) >= .05:
        base["constrain"] = True
        # The delivery convention belongs to the edit. Never silently reframe
        # a previous proof when reopening its catalog or retrying an export.
        if type(raw.get("xmp_level")) is int and raw["xmp_level"] == 1:
            base["xmp_level"] = 1
    return base


def constrain_level(recipe: dict) -> None:
    """Opt a new straighten into centered leveling and its Adobe crop encoding."""
    recipe.update(constrain=True, xmp_level=1)


def straighten_scale(ratio: float, degrees: float) -> float:
    """Largest centered rectangle of the original aspect inside a turned photo."""
    angle = math.radians(abs(degrees))
    return 1.0 / (math.cos(angle) + math.sin(angle) * max(ratio, 1.0 / ratio))


def _straightened_size(width: int, height: int, degrees: float) -> tuple[int, int]:
    scale = straighten_scale(width / height, degrees)
    # Pillow expands symmetrically. Retain parity so the optical center is
    # unchanged and round inwards so no corner samples the black fill.
    def inside(n):
        return max(1, n - 2 * math.ceil(n * (1.0 - scale) / 2))
    return inside(width), inside(height)


def is_identity(recipe: dict | None) -> bool:
    item = normalize_recipe(recipe)
    full = item["crop"] is None or (
        item["crop"]["left"] <= 0.001
        and item["crop"]["top"] <= 0.001
        and item["crop"]["right"] >= 0.999
        and item["crop"]["bottom"] >= 0.999
    )
    return (
        item["aspect"] in {"original", "free"}
        and not item["portrait"]
        and abs(item["angle"]) < 0.05
        and item["rotation"] == 0
        and not item["flip_h"]
        and not item["flip_v"]
        and not item["spots"]
        and full
    )


def oriented_size(width: int, height: int, recipe: dict) -> tuple[int, int]:
    if int(recipe.get("rotation") or 0) % 180 == 90:
        return height, width
    return width, height


def crop_box(width: int, height: int, recipe: dict) -> tuple[int, int, int, int]:
    """Pixel box on the oriented frame. Right and bottom are exclusive."""
    recipe = normalize_recipe(recipe)
    width = max(1, int(width))
    height = max(1, int(height))
    ratio = ASPECTS[recipe["aspect"]]
    if recipe["aspect"] == "free" and recipe["crop"]:
        box = recipe["crop"]
        x0 = int(round(box["left"] * width))
        y0 = int(round(box["top"] * height))
        x1 = int(round(box["right"] * width))
        y1 = int(round(box["bottom"] * height))
    elif ratio is None:
        return 0, 0, width, height
    else:
        rw, rh = ratio
        if recipe["portrait"]:
            rw, rh = rh, rw
        target = rw / rh
        current = width / max(1, height)
        if current > target:
            crop_h = height
            crop_w = max(1, int(round(height * target)))
        else:
            crop_w = width
            crop_h = max(1, int(round(width / target)))
        x0 = max(0, (width - crop_w) // 2)
        y0 = max(0, (height - crop_h) // 2)
        x1 = min(width, x0 + crop_w)
        y1 = min(height, y0 + crop_h)
        return x0, y0, x1, y1
    x0 = min(max(0, x0), width - 1)
    y0 = min(max(0, y0), height - 1)
    x1 = min(width, max(x0 + 1, x1))
    y1 = min(height, max(y0 + 1, y1))
    return x0, y0, x1, y1


def crop_fractions(width: int, height: int, recipe: dict) -> dict[str, float | bool]:
    """Crop edges on the upright frame, plus the straighten angle."""
    recipe = normalize_recipe(recipe)
    ow, oh = oriented_size(width, height, recipe)
    cw, ch = _straightened_size(ow, oh, recipe["angle"]) if recipe.get("constrain") else (ow, oh)
    x0, y0, x1, y1 = crop_box(cw, ch, recipe)
    # Sidecar edges are relative to the oriented original, before leveling.
    dx, dy = (ow-cw)//2, (oh-ch)//2
    x0, x1, y0, y1 = x0+dx, x1+dx, y0+dy, y1+dy
    return {
        "CropLeft": x0 / ow,
        "CropTop": y0 / oh,
        "CropRight": x1 / ow,
        "CropBottom": y1 / oh,
        "CropAngle": recipe["angle"],
        "StraightenAngle": recipe["angle"],
        "HasCrop": True,
    }


def level_diagonal(width: int, height: int, orientation: int, angle: float) -> dict:
    """Inverse of portrait_preview_size for a new, centered, constrained level.

    Width and height in the catalog describe the upright photo. Adobe's two
    corners describe a diagonal in the original sensor axes. Projecting in
    display coordinates can produce the right aspect but the wrong zoom.
    """
    if (orientation not in (1, 3, 6, 8) or min(width, height) < 64
            or max(width, height) > 200000 or not .05 <= abs(angle) <= 45):
        return {}
    w, h = (height, width) if orientation in (6, 8) else (width, height)
    cw, ch = _straightened_size(w, h, angle)
    radians = math.radians(angle)
    c, s = math.cos(radians), math.sin(radians)
    dx, dy = (cw*c - ch*s) / w, (cw*s + ch*c) / h
    # Wide angles can reverse the two corners. Never clamp them to a
    # different crop or emit a degenerate rectangle.
    if not (.01 < dx <= 1 and .01 < dy <= 1):
        return {}
    return {
        "CropLeft": (1-dx)/2, "CropTop": (1-dy)/2,
        "CropRight": (1+dx)/2, "CropBottom": (1+dy)/2,
    }


def tiff_orientation(recipe: dict) -> int:
    """EXIF orientation for quarter-turns and axis flips. Straighten stays CropAngle.

    ``apply_geometry`` rotates first, then flips. The eight EXIF codes cover
    every combination of those two steps.
    """
    recipe = normalize_recipe(recipe)
    rot = recipe["rotation"]
    flip_h = recipe["flip_h"]
    flip_v = recipe["flip_v"]
    if rot == 0 and not flip_h and not flip_v:
        return 1
    if rot == 0 and flip_h and not flip_v:
        return 2
    if rot == 180 and not flip_h and not flip_v:
        return 3
    if rot == 0 and not flip_h and flip_v:
        return 4
    if rot == 180 and flip_h and not flip_v:
        return 4
    if rot == 180 and not flip_h and flip_v:
        return 2
    if rot == 90 and not flip_h and not flip_v:
        return 8
    if rot == 270 and not flip_h and not flip_v:
        return 6
    if rot == 90 and flip_h and not flip_v:
        return 7
    if rot == 270 and flip_h and not flip_v:
        return 5
    if rot == 90 and not flip_h and flip_v:
        return 5
    if rot == 270 and not flip_h and flip_v:
        return 7
    if flip_h and flip_v and rot == 0:
        return 3
    if flip_h and flip_v and rot == 180:
        return 1
    if flip_h and flip_v and rot == 90:
        return 6
    if flip_h and flip_v and rot == 270:
        return 8
    return 1


# Each entry is a counterclockwise rotation followed by an optional horizontal
# reflection. TIFF encodes the absolute transform from the stored sensor raster.
_TURNS = ((1, 8, 3, 6), (2, 7, 4, 5))


def compose_orientation(source: int | None, edit: int | None) -> int:
    """Apply the source EXIF transform first and a display-space edit second."""
    a = source if source in range(1, 9) else 1
    b = edit if edit in range(1, 9) else 1
    af = int(a in _TURNS[1])
    bf = int(b in _TURNS[1])
    # Moving a rotation past a reflection reverses the direction of the turn.
    turns = _TURNS[af].index(a) + (-1 if af else 1) * _TURNS[bf].index(b)
    return _TURNS[af ^ bf][turns % 4]


def relative_orientation(source: int | None, absolute: int | None) -> int:
    if absolute not in range(1, 9):
        return 1
    return next(edit for edit in range(1, 9) if compose_orientation(source, edit) == absolute)


def recipe_from_lightroom(sliders: dict, orientation: int | None = None) -> dict[str, Any]:
    recipe = empty_recipe()
    if "CropAngle" in sliders:
        recipe["angle"] = _clamp(sliders["CropAngle"], -45, 45)
    elif "StraightenAngle" in sliders:
        recipe["angle"] = _clamp(sliders["StraightenAngle"], -45, 45)
    if all(name in sliders for name in ("CropLeft", "CropTop", "CropRight", "CropBottom")):
        recipe["aspect"] = "free"
        recipe["crop"] = {
            "left": float(sliders["CropLeft"]),
            "top": float(sliders["CropTop"]),
            "right": float(sliders["CropRight"]),
            "bottom": float(sliders["CropBottom"]),
        }
    mapping = {
        2: {"flip_h": True},
        3: {"rotation": 180},
        4: {"flip_v": True},
        5: {"rotation": 90, "flip_v": True},
        6: {"rotation": 270},
        7: {"rotation": 90, "flip_h": True},
        8: {"rotation": 90},
    }
    extra = mapping.get(int(orientation) if orientation else 1)
    if extra:
        recipe.update(extra)
    if abs(recipe["angle"]) >= .05:
        recipe["lightroom_angle"] = True
    recipe["user"] = not is_identity(recipe)
    return normalize_recipe(recipe)


def _as_float(image: np.ndarray) -> np.ndarray:
    array = np.asarray(image)
    if array.ndim == 2:
        array = np.repeat(array[..., None], 3, axis=2)
    if array.dtype == np.uint8:
        array = array.astype(np.float32) / 255.0
    else:
        array = array.astype(np.float32)
        if float(np.nanmax(array)) > 1.5:
            array = array / 255.0
    return np.clip(array, 0, 1)


def _rotate_free(image: np.ndarray, degrees: float) -> np.ndarray:
    planes = []
    for channel in range(image.shape[2]):
        plane = Image.fromarray(np.ascontiguousarray(image[..., channel]), mode="F")
        turned = plane.rotate(degrees, resample=Image.BICUBIC, expand=True, fillcolor=0)
        planes.append(np.asarray(turned, dtype=np.float32))
    return np.clip(np.stack(planes, axis=-1), 0, 1)


def _patch_variance(image: np.ndarray, x: float, y: float, radius: float) -> float:
    h, w = image.shape[:2]
    r = max(1, int(round(radius)))
    x0 = int(round(x)) - r
    y0 = int(round(y)) - r
    if x0 < 0 or y0 < 0 or x0 + 2 * r >= w or y0 + 2 * r >= h:
        return 1e9
    patch = image[y0 : y0 + 2 * r, x0 : x0 + 2 * r]
    luma = 0.2126 * patch[..., 0] + 0.7152 * patch[..., 1] + 0.0722 * patch[..., 2]
    return float(luma.var())


def suggest_source(image: np.ndarray, x: float, y: float, radius: float) -> tuple[float, float]:
    """A nearby smooth patch. The spot itself is not a candidate."""
    h, w = image.shape[:2]
    best: tuple[float, float] | None = None
    best_score = 1e9
    for step in range(8):
        theta = step * math.pi / 4
        sx = x + math.cos(theta) * radius * 2.5
        sy = y + math.sin(theta) * radius * 2.5
        score = _patch_variance(image, sx, sy, radius)
        if score < best_score:
            best_score = score
            best = (sx, sy)
    if best is None:
        return min(w - 1.0, x + radius * 2.5), y
    return best


def _blend_spot(image: np.ndarray, spot: dict, companion: np.ndarray | None = None) -> None:
    h, w = image.shape[:2]
    long_side = float(max(h, w))
    radius = max(1.5, float(spot["r"]) * long_side)
    cx = float(spot["x"]) * (w - 1)
    cy = float(spot["y"]) * (h - 1)
    if spot.get("sx") is None or spot.get("sy") is None:
        sx, sy = suggest_source(image, cx, cy, radius)
    else:
        sx = float(spot["sx"]) * (w - 1)
        sy = float(spot["sy"]) * (h - 1)
    r = int(math.ceil(radius))
    feather = max(0.08, float(spot["feather"]))
    y0 = max(0, int(round(cy)) - r)
    y1 = min(h, int(round(cy)) + r + 1)
    x0 = max(0, int(round(cx)) - r)
    x1 = min(w, int(round(cx)) + r + 1)
    if y1 <= y0 or x1 <= x0:
        return
    yy = np.arange(y0, y1)[:, None]
    xx = np.arange(x0, x1)[None, :]
    dist = np.hypot(xx - cx, yy - cy) / radius
    edge = np.clip((1.0 - dist) / feather, 0, 1)
    alpha = (edge * edge * (3 - 2 * edge))[..., None].astype(np.float32)
    src_y = np.clip(np.rint(sy + (yy - cy)).astype(int), 0, h - 1)
    src_x = np.clip(np.rint(sx + (xx - cx)).astype(int), 0, w - 1)
    for layer in (image, companion):
        if layer is not None:
            borrowed = layer[src_y, src_x]
            layer[y0:y1, x0:x1] = layer[y0:y1, x0:x1] * (1 - alpha) + borrowed * alpha


def apply_geometry(image: np.ndarray, recipe: dict | None) -> np.ndarray:
    """Orient, straighten, crop, then heal. Identity recipes return a copy.

    A spot's x and y are fractions of the cropped preview, so a click on the
    Edit image lands on the same pixels the export uses.
    """
    work = _as_float(image)
    recipe = normalize_recipe(recipe)
    if is_identity(recipe):
        return work
    turns = recipe["rotation"] // 90
    if turns:
        work = np.rot90(work, k=turns)
    if recipe["flip_h"]:
        work = work[:, ::-1, :]
    if recipe["flip_v"]:
        work = work[::-1, :, :]
    if abs(recipe["angle"]) >= 0.05:
        h, w = work.shape[:2]
        # XMP CropAngle is counterclockwise. Historical native recipes
        # are clockwise and must retain their original appearance.
        sign = 1 if recipe.get("lightroom_angle") else -1
        work = _rotate_free(work, sign*float(recipe["angle"]))
        if recipe.get("constrain"):
            cw, ch = _straightened_size(w, h, recipe["angle"])
            x, y = (work.shape[1] - cw)//2, (work.shape[0] - ch)//2
            work = work[y:y+ch, x:x+cw]
        elif recipe.get("lightroom_angle"):
            # Imported fractions are on the original sensor canvas, not
            # Pillow's expanded rectangle. Keep black corners out of view.
            cw, ch = _straightened_size(w, h, recipe["angle"])
            x, y = (work.shape[1]-cw)//2, (work.shape[0]-ch)//2
            work = work[y:y+ch, x:x+cw]
            if recipe["crop"] and recipe["aspect"] == "free":
                box = recipe["crop"]
                for key, full, safe in (("left", w, cw), ("right", w, cw),
                                        ("top", h, ch), ("bottom", h, ch)):
                    box[key] = _clamp((box[key]*full-(full-safe)/2)/safe, 0, 1)
    work = np.ascontiguousarray(work)
    x0, y0, x1, y1 = crop_box(work.shape[1], work.shape[0], recipe)
    work = np.ascontiguousarray(work[y0:y1, x0:x1])
    for spot in recipe["spots"]:
        _blend_spot(work, spot)
    return work


def portrait_preview_size(width: int, height: int, recipe: dict, orientation: int) -> tuple[int, int] | None:
    """Resolve a centered portrait XMP on the upright review canvas.

    Camera Raw saves a diagonal in sensor coordinates. Resolve the diagonal
    along the leveled axes first. Constrain both axes by the same factor if
    a corner would fall outside the sensor. This is display-only geometry.
    """
    box = recipe.get("crop")
    if (not recipe.get("lightroom_angle") or recipe["aspect"] != "free" or not box
            or recipe.get("constrain") or recipe["rotation"] or recipe["flip_h"]
            or recipe["flip_v"] or recipe["spots"] or orientation not in (1, 3, 6, 8)
            or abs(box["left"] + box["right"] - 1) > 1e-6
            or abs(box["top"] + box["bottom"] - 1) > 1e-6):
        return None
    portrait = orientation in (6, 8)
    w, h = (height, width) if portrait else (width, height)
    angle = math.radians(recipe["angle"])
    c, s = math.cos(angle), math.sin(angle)
    dx = w * (box["right"] - box["left"])
    dy = h * (box["bottom"] - box["top"])
    cw, ch = c * dx + s * dy, c * dy - s * dx
    if min(cw, ch) < 2:
        return None
    scale = min(1., w / (cw*c + ch*abs(s)), h / (ch*c + cw*abs(s)))
    # Keep the optical center on the same half pixel as the original image.
    def inside(size, span):
        return max(1, size - 2 * math.ceil((size - span*scale) / 2))
    size = (inside(w, cw), inside(h, ch))
    return size[::-1] if portrait else size


def apply_portrait_preview(image: np.ndarray, recipe: dict | None, orientation: int) -> np.ndarray:
    """Show saved portrait framing without rewriting the recipe or the XMP."""
    h, w = image.shape[:2]
    item = normalize_recipe(recipe)
    size = portrait_preview_size(w, h, item, orientation)
    if size is None:
        return apply_geometry(image, item)
    turned = _rotate_free(_as_float(image), item["angle"])
    cw, ch = size
    left, top = (turned.shape[1] - cw)//2, (turned.shape[0] - ch)//2
    return np.ascontiguousarray(turned[top:top+ch, left:left+cw])


def apply_geometry_pair(image: np.ndarray, companion: np.ndarray, recipe: dict | None):
    """Keep an auxiliary color layer aligned, including automatic heal sources."""
    if image.shape != companion.shape:
        raise ValueError("Color layers must have matching dimensions.")
    normalized = normalize_recipe(recipe)
    spots = normalized.pop("spots")
    work = apply_geometry(image, normalized)
    layer = apply_geometry(companion, normalized)
    for spot in spots:
        _blend_spot(work, spot, layer)
    return work, layer
