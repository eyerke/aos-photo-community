"""Camera-specific, bounded color residuals for local finished-edit profiles."""
from collections import defaultdict

import cv2
import numpy as np


def correspondences(render, target):
    """Return matched color samples from two renders, accounting for crops and roll."""
    detector = cv2.SIFT_create(nfeatures=1000)
    def describe(image):
        return detector.detectAndCompute(cv2.cvtColor(image, cv2.COLOR_RGB2GRAY), None)
    a, x = describe(render)
    b, y = describe(target)
    if x is None or y is None or min(len(x), len(y)) < 12:
        return None
    matches = [m for m, n in cv2.BFMatcher().knnMatch(x, y, k=2) if m.distance < .72*n.distance]
    if len(matches) < 12:
        return None
    points = np.float32([a[m.queryIdx].pt for m in matches])
    other = np.float32([b[m.trainIdx].pt for m in matches])
    matrix, good = cv2.estimateAffinePartial2D(points, other, ransacReprojThreshold=3)
    if matrix is None or good.sum() < max(10, .55*len(matches)):
        return None
    h, w = render.shape[:2]
    if cv2.contourArea(cv2.convexHull(points[good.ravel() != 0])) < .025*h*w:
        return None
    yy, xx = np.mgrid[3:h-3:6, 3:w-3:6]
    dst = cv2.transform(np.stack((xx, yy), axis=-1).astype(np.float32), matrix)
    valid = ((dst[..., 0] >= 3) & (dst[..., 0] < target.shape[1]-3)
             & (dst[..., 1] >= 3) & (dst[..., 1] < target.shape[0]-3))
    left = cv2.GaussianBlur(render, (7, 7), 1.5)[yy, xx].astype(np.float32)/255
    right = cv2.remap(cv2.GaussianBlur(target, (7, 7), 1.5), dst, None, cv2.INTER_LINEAR).astype(np.float32)/255
    valid &= np.abs(left-right).max(axis=2) < .28
    if valid.sum() < 500:
        return None
    stride = max(1, int(valid.sum())//1500)
    return left[valid][::stride][:1500], right[valid][::stride][:1500]


def sample(raw, final, settings, signals):
    from .pipeline import apply_develop
    from .raw_decode import jpeg_display_pixels, render_linear
    linear = render_linear(raw, long_side=640)
    image = apply_develop(linear, settings, signals["as_shot_temp"], signals["as_shot_tint"], signals["camera"])
    return correspondences(np.rint(image*255).astype(np.uint8), jpeg_display_pixels(final, 640))


def _basis(rgb):
    r, g, b = np.moveaxis(rgb, -1, 0)
    light = .2126*r + .7152*g + .0722*b
    mid = 4*light*(1-light)
    return np.stack((np.ones_like(light), light, mid, mid*(2*light-1), r-g, b-g,
                     (r-g)*mid, (b-g)*mid), axis=-1)


def _context(temp, neutral):
    return np.clip((1e6/max(2000, neutral) - 1e6/max(2000, temp))/80, -1.25, 1.25)


def fit(rows):
    """Regularized robust regression. Retain coefficients, never images or points."""
    groups = defaultdict(list)
    for row in rows:
        pair = row.pop("colors", None)
        if pair is not None:
            groups[row["signals"]["camera"]].append((row, pair))
    result = {}
    for camera, group in groups.items():
        if len(group) < 8:
            continue
        inputs, targets = [], []
        for row, (rgb, final) in group:
            wb = _context(row["sliders"]["Temperature"], row["signals"]["as_shot_temp"])
            x = _basis(rgb)
            inputs.append(np.hstack((x, wb*x)))
            targets.append(final-rgb)
        x, y = np.vstack(inputs).astype(float), np.vstack(targets).astype(float)
        weight = np.ones((len(x), 1))
        for _ in range(4):
            xt = (x*weight).T
            coefficients = np.linalg.solve(xt@x + np.eye(x.shape[1])*len(x)*.001, xt@y)
            error = np.abs(y-x@coefficients).max(axis=1, keepdims=True)
            weight = .035/np.maximum(.035, error)
        result[camera] = {"pairs": len(group), "weights": coefficients.round(7).tolist()}
    return result


def freeze(manifest, camera, temperature, neutral):
    model = manifest.get("finish_color", {}).get(camera)
    if model:
        weights = np.asarray(model["weights"])
        return (weights[:8]+_context(temperature, neutral)*weights[8:]).round(7).tolist()


def chroma_only(weights, temperature, neutral):
    """Keep metered luminance and attenuate casts beyond the fitted WB range."""
    matrix = np.asarray(weights, dtype=float)
    luma = matrix @ np.array([.2126, .7152, .0722])
    # The model's WB basis saturates at 100 mired. Do not apply a full
    # residual when mixed artificial lighting needs a much larger shift.
    shift = abs(1e6/max(2000, neutral) - 1e6/max(2000, temperature))
    strength = min(1., (100/max(1., shift))**2)
    return ((matrix-luma[:, None])*strength).round(7).tolist()


def apply(image, weights, intensity):
    matrix = np.asarray(weights, dtype=np.float32)
    if matrix.shape != (8, 3) or not np.isfinite(matrix).all() or intensity <= 0:
        return image
    out = np.empty_like(image)
    # Limit scratch space on full-resolution RAWs and preserve signed P3 headroom.
    for i in range(0, len(image), 128):
        band = image[i:i+128]
        delta = cv2.transform(_basis(np.clip(band, 0, 1)), matrix.T)
        mapped = band + np.clip(delta, -.14, .14)*min(1., intensity)
        out[i:i+128] = np.clip(mapped, np.minimum(0, band), np.maximum(1, band))
    return out


def session_calibrations(rows):
    """Optional local rendering corrections grouped by date and ISO range."""
    groups = defaultdict(list)
    for row in rows:
        signals = row.get("signals", {})
        date = str(signals.get("captured_at") or "")[:10]
        if len(date) != 10 or row.get("colors") is None:
            continue
        bucket = "high_iso" if (signals.get("iso") or 0) >= 800 else "standard"
        groups[(date, bucket)].append(dict(row))
    sessions = {}
    pooled = fit([dict(r) for pairs in groups.values() for r in pairs])
    for (date, bucket), pairs in groups.items():
        cameras = fit(pairs)
        if cameras:
            # Small lighting groups can exaggerate green or magenta. Shrink
            # their color transform toward the broader camera calibration.
            for camera, model in cameras.items():
                weight = min(1., model["pairs"]/30.)
                if weight < 1 and camera in pooled:
                    mixed = (weight*np.asarray(model["weights"]) +
                             (1-weight)*np.asarray(pooled[camera]["weights"]))
                    model["weights"] = mixed.round(7).tolist()
            sessions.setdefault(date, {})[bucket] = cameras
    return sessions


def frame_calibration(manifest, frame, camera):
    """Keep the existing camera calibration outside measured sessions."""
    date = str(frame.get("captured_at") or "")[:10]
    bucket = "high_iso" if (frame.get("iso") or 0) >= 800 else "standard"
    models = manifest.get("session_finish", {}).get(date, {}).get(bucket, {})
    return {"finish_color": models} if camera in models else manifest
