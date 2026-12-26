"""Fix a blink from a burst neighbor, in linear RGB, before the grade.

The hero and the donor are already decoded. Alignment uses rigid skull
landmarks. The eye mask is the brow and the lower orbital rim. A failed
quality gate returns the original and does not write a file.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from aos_engine.faces import MASK_LANDMARKS, RIGID_LANDMARKS

ABORT = "Couldn't fix cleanly — use Swap Open-Eye"


def rigid_xy(landmarks) -> np.ndarray:
    points = np.asarray(landmarks, dtype=np.float64).reshape(-1, 3)
    picked = []
    for index in RIGID_LANDMARKS:
        if index < points.shape[0] and float(np.linalg.norm(points[index, :2])) > 1.0:
            picked.append(points[index, :2])
    if not picked:
        return np.zeros((0, 2), dtype=np.float32)
    return np.asarray(picked, dtype=np.float32)


def estimate_alignment(donor_xy, hero_xy) -> dict:
    """Map donor skull points onto the hero. Affine first, homography if it drifts."""
    import cv2

    src = np.asarray(donor_xy, dtype=np.float32).reshape(-1, 2)
    dst = np.asarray(hero_xy, dtype=np.float32).reshape(-1, 2)
    count = min(src.shape[0], dst.shape[0])
    if count < 3:
        return {"ok": False, "reason": "too few landmarks", "rms": None}
    src = src[:count]
    dst = dst[:count]
    affine, inliers = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=3.0)
    affine_rms = _affine_rms(src, dst, affine, inliers) if affine is not None else None
    if affine is not None and affine_rms is not None and affine_rms <= 1.5:
        return {"ok": True, "matrix": affine, "kind": "affine", "rms": affine_rms}
    if count < 4:
        return {"ok": False, "reason": "alignment", "rms": affine_rms}
    homography, hinliers = cv2.findHomography(src, dst, cv2.RANSAC, 3.0)
    homo_rms = _homography_rms(src, dst, homography, hinliers) if homography is not None else None
    if homography is not None and homo_rms is not None and homo_rms <= 1.5:
        return {"ok": True, "matrix": homography, "kind": "homography", "rms": homo_rms}
    return {"ok": False, "reason": "alignment", "rms": affine_rms if affine_rms is not None else homo_rms}


def _vision_pair(hero, donor, target, source, recheck):
    """Vision reports lid corners, without the forehead points of a full mesh."""
    import cv2

    # Both eyes must agree on a single similarity transform. A perspective
    # fit through four almost collinear corners can fold the entire patch.
    matrix, _ = cv2.estimateAffinePartial2D(source, target, method=cv2.LMEDS)
    if matrix is None or not np.isfinite(matrix).all():
        return _abort({"reason": "eye alignment"})
    predicted = source @ matrix[:, :2].T + matrix[:, 2]
    errors = np.linalg.norm(predicted - target, axis=1)
    widths = np.linalg.norm(target[1::2]-target[::2], axis=1)
    span = float(widths.mean())
    if (min(widths) < 6 or min(widths) < .55*max(widths)
            or errors.max() > max(1.5, .15*span)
            or not .65 < np.linalg.norm(matrix[:, 0]) < 1.55
            or abs(np.arctan2(matrix[1, 0], matrix[0, 0])) > .35):
        return _abort({"reason": "eye alignment"})
    # Work on the orbital area only. Keep the output outside both soft
    # ellipses identical to the base, including previously repaired people.
    pad = int(np.ceil(span + 32))
    x, y = np.maximum(0, np.floor(target.min(axis=0)).astype(int)-pad)
    right, bottom = np.minimum(hero.shape[1::-1], np.ceil(target.max(axis=0)).astype(int)+pad)
    base = hero[y:bottom, x:right]
    if not base.size:
        return _abort({"reason": "eye bounds"})
    yy, xx = np.ogrid[y:bottom, x:right]
    mask = np.zeros(base.shape[:2], dtype=np.float32)
    for (a, b), width in zip(target.reshape(2,2,2), widths):
        cx, cy = (a+b)/2
        u, v = (b-a)/width
        along = (xx-cx)*u + (yy-cy)*v
        across = (yy-cy)*u - (xx-cx)*v
        radius = np.hypot(along/(.83*width), across/(.50*width))
        fade = np.clip((1-radius)/.37, 0, 1)
        np.maximum(mask, fade*fade*(3-2*fade), out=mask)
    local = matrix.copy()
    local[:, 2] -= [x, y]
    inv = cv2.invertAffineTransform(local)
    my, mx = np.nonzero(mask)
    if len(mx) < 16:
        return _abort({"reason": "eye mask"})
    for row, size in zip(inv, donor.shape[1::-1]):
        coords = row[0]*mx + row[1]*my + row[2]
        if coords.min() < 4 or coords.max() >= size-4:
            return _abort({"reason": "source edge"})
    warped = _warp(donor, local, "affine", base.shape)
    ring = (mask > .02) & (mask < .4)
    if ring.sum() >= 12:
        # Match the surrounding skin, never the iris to the surrounding skin.
        warped += np.clip(np.median(base[ring]-warped[ring], axis=0), -.06, .06)
    patch = np.maximum(base + mask[..., None]*(warped-base), 0)
    result = hero.copy()
    result[y:bottom, x:right] = patch
    gate = quality_gate(base, patch, mask, recheck=(lambda _: recheck(result)) if recheck else None)
    if not gate["ok"]:
        return _abort(gate)
    h, w = hero.shape[:2]
    region = [(x+mx.min())/w, (y+my.min())/h, (np.ptp(mx)+1)/w, (np.ptp(my)+1)/h]
    return dict(ok=True, image=result, gate=gate, message="", M=matrix.tolist(), kind="affine",
                rms=float(np.sqrt(np.mean(errors**2))), mask_params={"region": list(map(float,region))})


def fix_blink_arrays(
    hero_linear,
    donor_linear,
    hero_landmarks,
    donor_landmarks,
    *,
    recheck=None,
    bbox=None,
) -> dict:
    """Blend the donor eyes onto the hero. ``ok`` is false when the gate aborts."""
    hero = _as_linear(hero_linear)
    donor = _as_linear(donor_linear)
    corners = [33, 133, 362, 263]
    pairs = [np.asarray(points, dtype=np.float32).reshape(-1, 3) for points in (hero_landmarks, donor_landmarks)]
    if any(len(rigid_xy(points)) == 4 for points in pairs):
        if not all(len(points) > 362 and np.isfinite(points[corners, :2]).all()
                   and (points[corners, :2] > 0).all() for points in pairs):
            return _abort({"reason": "missing eye corners"})
        return _vision_pair(hero, donor, pairs[0][corners, :2], pairs[1][corners, :2], recheck)
    # Coordinates already refer to each image's own pixel grid. The warp
    # accounts for differences in size as well as pose.
    alignment = estimate_alignment(rigid_xy(donor_landmarks), rigid_xy(hero_landmarks))
    if not alignment.get("ok"):
        return _abort(alignment)
    warped = _warp(donor, alignment["matrix"], alignment["kind"], hero.shape)
    mask, params = feather_mask(hero.shape, hero_landmarks, bbox)
    if float(mask.sum()) < 8:
        return _abort({"reason": "mask", "rms": alignment.get("rms")})
    matched = _match_ring(warped, hero, mask)
    blended = laplacian_blend(hero, matched, mask, levels=4)
    gate = quality_gate(hero, blended, mask, recheck=recheck)
    payload = {
        "ok": bool(gate["ok"]),
        "image": blended if gate["ok"] else None,
        "gate": gate,
        "message": "" if gate["ok"] else ABORT,
        "M": np.asarray(alignment["matrix"], dtype=np.float64).tolist(),
        "kind": alignment["kind"],
        "rms": alignment.get("rms"),
        "mask_params": params,
    }
    return payload


def quality_gate(hero, result, mask, *, recheck=None) -> dict:
    """Open eyes, seam energy, a single brow, and a small seam color step."""
    hero_f = _as_linear(hero)
    result_f = _as_linear(result)
    mask_f = np.asarray(mask, dtype=np.float32)
    if mask_f.ndim == 3:
        mask_f = mask_f[..., 0]
    ring = _seam_band(mask_f)
    hero_energy = _gradient_energy(hero_f, ring)
    result_energy = _gradient_energy(result_f, ring)
    if hero_energy <= 1e-8:
        ratio = 1.0 if result_energy <= 1e-6 else 99.0
    else:
        ratio = result_energy / hero_energy
    delta = _delta_e(hero_f, result_f, ring)
    brow = _double_brow(result_f, mask_f)
    if recheck is None:
        eye_open = 1.0
        eyes_ok = True
    else:
        eye_open = float(recheck(result_f))
        eyes_ok = eye_open >= 0.65
    checks = {
        "eye_open": eye_open,
        "eyes_ok": eyes_ok,
        "border_gradient": float(ratio),
        "border_ok": float(ratio) <= 1.3,
        "double_brow": bool(brow),
        "brow_ok": not brow,
        "delta_e": float(delta),
        "seam_ok": float(delta) < 3.0,
    }
    checks["ok"] = bool(checks["eyes_ok"] and checks["border_ok"] and checks["brow_ok"] and checks["seam_ok"])
    return checks


def feather_mask(shape, landmarks, bbox=None) -> tuple[np.ndarray, dict]:
    """Dilated, Gaussian-feathered convex hull of the brow and lower orbital rim."""
    import cv2

    height, width = int(shape[0]), int(shape[1])
    points = np.asarray(landmarks, dtype=np.float64).reshape(-1, 3)
    hull_pts = []
    for index in MASK_LANDMARKS:
        if index < points.shape[0] and float(np.linalg.norm(points[index, :2])) > 1.0:
            hull_pts.append(points[index, :2])
    canvas = np.zeros((height, width), dtype=np.uint8)
    params = {"dilate": 0, "sigma": 0.0, "region": [0.0, 0.0, 0.0, 0.0]}
    if len(hull_pts) >= 3:
        hull = cv2.convexHull(np.asarray(hull_pts, dtype=np.float32))
        cv2.fillConvexPoly(canvas, np.round(hull).astype(np.int32), 255)
        face_w = _face_width(bbox, hull_pts, width)
        dilate = max(1, int(round(0.06 * face_w)))
        sigma = max(0.6, 0.03 * face_w)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (dilate * 2 + 1, dilate * 2 + 1))
        canvas = cv2.dilate(canvas, kernel)
        radius = int(max(3, round(sigma * 4))) | 1
        canvas = cv2.GaussianBlur(canvas, (radius, radius), sigmaX=float(sigma))
        params = {"dilate": dilate, "sigma": round(float(sigma), 3), "region": [0.0, 0.0, 0.0, 0.0]}
    mask = canvas.astype(np.float32) / 255.0
    ys, xs = np.where(mask > 0.05)
    if xs.size:
        params["region"] = [
            round(float(xs.min() / width), 5),
            round(float(ys.min() / height), 5),
            round(float((xs.max() - xs.min() + 1) / width), 5),
            round(float((ys.max() - ys.min() + 1) / height), 5),
        ]
    return np.clip(mask, 0.0, 1.0), params


def laplacian_blend(hero, donor, mask, levels: int = 4) -> np.ndarray:
    """4-level Laplacian pyramid. The mask is 1 on the donor eyes."""
    import cv2

    hero_f = _as_linear(hero)
    donor_f = _as_linear(donor)
    mask_f = np.asarray(mask, dtype=np.float32)
    if mask_f.ndim == 2:
        mask_f = mask_f[..., None]
    if min(hero_f.shape[:2]) < 32:
        return np.clip(donor_f * mask_f + hero_f * (1.0 - mask_f), 0.0, None).astype(np.float32)
    multiple = 2 ** levels
    hero_p, height, width = _pad(hero_f, multiple)
    donor_p, _, _ = _pad(donor_f, multiple)
    mask_p, _, _ = _pad(np.repeat(mask_f, 3, axis=2) if mask_f.shape[2] == 1 else mask_f, multiple)
    gauss_h = [hero_p]
    gauss_d = [donor_p]
    gauss_m = [mask_p]
    for _ in range(levels):
        gauss_h.append(cv2.pyrDown(gauss_h[-1]))
        gauss_d.append(cv2.pyrDown(gauss_d[-1]))
        gauss_m.append(cv2.pyrDown(gauss_m[-1]))
    lap_h = []
    lap_d = []
    for level in range(levels):
        size = gauss_h[level].shape[:2]
        lap_h.append(gauss_h[level] - _up_to(gauss_h[level + 1], size))
        lap_d.append(gauss_d[level] - _up_to(gauss_d[level + 1], size))
    blended = gauss_d[-1] * gauss_m[-1] + gauss_h[-1] * (1.0 - gauss_m[-1])
    for level in range(levels - 1, -1, -1):
        size = lap_h[level].shape[:2]
        blended = _up_to(blended, size)
        blended = blended + lap_d[level] * gauss_m[level] + lap_h[level] * (1.0 - gauss_m[level])
    return np.clip(blended[:height, :width], 0.0, None).astype(np.float32)


def save_patch(image_linear, tif_path: Path, jpeg_path: Path) -> None:
    """16-bit linear TIFF plus a proof JPEG. The source RAW is not touched."""
    import cv2

    tif_path.parent.mkdir(parents=True, exist_ok=True)
    jpeg_path.parent.mkdir(parents=True, exist_ok=True)
    linear = np.clip(_as_linear(image_linear), 0.0, 1.0)
    u16 = np.round(linear * 65535.0).astype(np.uint16)
    if not cv2.imwrite(str(tif_path), cv2.cvtColor(u16, cv2.COLOR_RGB2BGR)):
        raise OSError("Could not save the repaired TIFF.")
    proof = np.clip(linear ** (1.0 / 2.2), 0.0, 1.0)
    u8 = np.round(proof * 255.0).astype(np.uint8)
    if not cv2.imwrite(str(jpeg_path), cv2.cvtColor(u8, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 90]):
        raise OSError("Could not save the repaired preview.")


def read_linear_tiff(path: str | Path) -> np.ndarray:
    import cv2

    raw = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise OSError(path)
    if raw.ndim == 2:
        raw = np.stack([raw, raw, raw], axis=-1)
    rgb = cv2.cvtColor(raw, cv2.COLOR_BGR2RGB)
    scale = 65535.0 if rgb.dtype == np.uint16 else 255.0
    return rgb.astype(np.float32) / scale


def _abort(detail: dict) -> dict:
    return {
        "ok": False,
        "image": None,
        "gate": {"ok": False, **{key: detail.get(key) for key in ("reason", "rms")}},
        "message": ABORT,
        "M": None,
        "mask_params": None,
    }


def _as_linear(image) -> np.ndarray:
    array = np.asarray(image, dtype=np.float32)
    if array.ndim == 2:
        array = np.stack([array, array, array], axis=-1)
    if array.shape[-1] == 4:
        array = array[..., :3]
    return np.ascontiguousarray(array)


def _warp(donor: np.ndarray, matrix, kind: str, shape) -> np.ndarray:
    import cv2

    height, width = int(shape[0]), int(shape[1])
    flags = cv2.INTER_LANCZOS4
    if kind == "homography":
        warped = cv2.warpPerspective(donor, np.asarray(matrix, dtype=np.float64), (width, height), flags=flags, borderMode=cv2.BORDER_REFLECT)
    else:
        warped = cv2.warpAffine(donor, np.asarray(matrix, dtype=np.float64), (width, height), flags=flags, borderMode=cv2.BORDER_REFLECT)
    return warped.astype(np.float32)


def _match_ring(donor: np.ndarray, hero: np.ndarray, mask: np.ndarray) -> np.ndarray:
    ring = (mask > 0.05) & (mask < 0.45)
    core = mask > 0.7
    if int(ring.sum()) < 16 or int(core.sum()) < 16:
        return donor
    matched = donor.copy()
    for channel in range(matched.shape[2]):
        src = donor[..., channel][core]
        ref = hero[..., channel][ring]
        src_std = float(src.std()) or 1.0
        ref_std = float(ref.std()) or 1.0
        matched[..., channel] = (donor[..., channel] - float(src.mean())) * (ref_std / src_std) + float(ref.mean())
    return matched.astype(np.float32)


def _face_width(bbox, hull_pts, width: int) -> float:
    if bbox and len(bbox) >= 3:
        box_w = float(bbox[2])
        if box_w <= 1.5:
            box_w *= width
        if box_w > 1:
            return box_w
    span = float(np.ptp(np.asarray(hull_pts)[:, 0]))
    return span if span > 1 else max(8.0, 0.2 * width)


def _pad(image: np.ndarray, multiple: int) -> tuple[np.ndarray, int, int]:
    height, width = image.shape[:2]
    pad_h = (multiple - height % multiple) % multiple
    pad_w = (multiple - width % multiple) % multiple
    if pad_h == 0 and pad_w == 0:
        return image, height, width
    padded = np.pad(image, ((0, pad_h), (0, pad_w), (0, 0)), mode="edge")
    return padded.astype(np.float32), height, width


def _up_to(image: np.ndarray, shape: tuple[int, int]) -> np.ndarray:
    import cv2

    up = cv2.pyrUp(image)
    return up[: shape[0], : shape[1]]


def _affine_rms(src, dst, matrix, inliers) -> float:
    hom = np.concatenate([src, np.ones((src.shape[0], 1), dtype=np.float32)], axis=1)
    warped = hom @ np.asarray(matrix, dtype=np.float64).T
    return _inlier_rms(warped, dst, inliers)


def _homography_rms(src, dst, matrix, inliers) -> float:
    import cv2

    warped = cv2.perspectiveTransform(src.reshape(-1, 1, 2), np.asarray(matrix, dtype=np.float64)).reshape(-1, 2)
    return _inlier_rms(warped, dst, inliers)


def _inlier_rms(warped, dst, inliers) -> float:
    mask = np.ones(len(dst), dtype=bool) if inliers is None else np.asarray(inliers).reshape(-1).astype(bool)
    if mask.shape[0] != len(dst) or not mask.any():
        mask = np.ones(len(dst), dtype=bool)
    error = np.linalg.norm(np.asarray(warped)[mask] - np.asarray(dst)[mask], axis=1)
    return float(np.sqrt(np.mean(error ** 2)))


def _seam_band(mask: np.ndarray) -> np.ndarray:
    """Feather ring, or the mask edge when the mask was not feathered."""
    import cv2

    ring = (mask > 0.05) & (mask < 0.85)
    if int(ring.sum()) >= 8:
        return ring
    solid = (mask > 0.5).astype(np.uint8)
    kernel = np.ones((5, 5), dtype=np.uint8)
    edge = cv2.dilate(solid, kernel) - cv2.erode(solid, kernel)
    return edge.astype(bool)


def _gradient_energy(image: np.ndarray, ring: np.ndarray) -> float:
    gray = image.mean(axis=2)
    gx = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    gy = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    energy = gx + gy
    if int(ring.sum()) < 8:
        return 0.0
    return float(energy[ring].mean())


def _delta_e(hero: np.ndarray, result: np.ndarray, ring: np.ndarray) -> float:
    import cv2

    if int(ring.sum()) < 8:
        return 0.0

    def lab(image: np.ndarray) -> np.ndarray:
        srgb = np.clip(image, 0.0, 1.0) ** (1.0 / 2.2)
        u8 = np.round(srgb * 255.0).astype(np.uint8)
        return cv2.cvtColor(u8, cv2.COLOR_RGB2LAB).astype(np.float32)

    diff = lab(hero)[ring] - lab(result)[ring]
    diff[:, 0] *= 100.0 / 255.0
    diff[:, 1:] *= 1.0
    return float(np.sqrt((diff ** 2).sum(axis=1)).mean())


def _double_brow(image: np.ndarray, mask: np.ndarray) -> bool:
    gray = image.mean(axis=2)
    gradient = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    weighted = gradient * mask
    rows = np.where(mask.max(axis=1) > 0.2)[0]
    if rows.size < 8:
        return False
    start = int(rows[0])
    stop = int(rows[0] + max(4, 0.45 * (rows[-1] - rows[0] + 1)))
    profile = weighted[start:stop].mean(axis=1)
    if profile.size < 6 or float(profile.max()) < 0.02:
        return False
    threshold = 0.55 * float(profile.max())
    gap = max(3, int(0.04 * image.shape[0]))
    peaks: list[int] = []
    for index in range(1, profile.size - 1):
        if profile[index] < threshold or profile[index] < profile[index - 1] or profile[index] < profile[index + 1]:
            continue
        if not peaks or index - peaks[-1] > gap:
            peaks.append(index)
    return len(peaks) >= 2
