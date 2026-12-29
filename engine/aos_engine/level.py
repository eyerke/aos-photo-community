"""Upright-image leveling. All estimates are Lightroom counterclockwise degrees."""
import math

import cv2
import numpy as np


def canon_level(tags):
    """ExifTool converts Canon's level to clockwise *camera* roll in degrees."""
    roll, pitch = tags.get("Canon:RollAngle"), tags.get("Canon:PitchAngle")
    if any(type(v) not in (float, int) or not math.isfinite(v) for v in (roll, pitch)):
        return None
    if abs(pitch) > 55 or abs(roll) > 180:
        return None
    # Match the actual orientation rather than folding every 90 degrees.
    # A stale orientation, mirrored input or deliberate Dutch angle is unsafe.
    nominal = {1: 0, 3: 180, 6: 90, 8: -90}.get(tags.get("IFD0:Orientation"))
    if nominal is None:
        return None
    angle = (nominal - roll + 180) % 360 - 180
    return round(angle, 2) if abs(angle) <= 5 else None


def _segments(gray):
    lines = cv2.createLineSegmentDetector(cv2.LSD_REFINE_NONE).detect(gray)[0]
    if lines is None:
        return None
    x, y, u, v = lines.reshape(-1, 4).T.astype(float)
    angle = (np.degrees(np.arctan2(v-y, u-x))+45) % 90 - 45
    return x, y, u, v, angle


def _shore(gray, lines):
    """Find a single long boundary, allowing a foreground subject to interrupt it.

    Require edge support at both ends, the same contrast polarity and a
    consistent subpixel slope. A strong patch on one side is insufficient.
    """
    h, w = gray.shape
    x, y, u, v, angle = lines
    mid = (y+v)*.5
    length = abs(u-x)/w
    ids = np.flatnonzero((length > .15) & (abs(angle) < 5.5) & (mid > h*.17) & (mid < h*.81))
    if not len(ids):
        return None
    # Averaging perpendicular to the edge reduces the influence of ripples.
    blur = cv2.GaussianBlur(gray, (5, 5), 1.1)
    dy = cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3, scale=.125)
    cols = np.linspace(.025*w, .975*w, 96).astype(int)
    best = []
    for j in ids[np.argsort(-length[ids])[:10]]:
        slope = (v[j]-y[j])/(u[j]-x[j])
        centers = y[j] + slope*(cols-x[j])
        ys = np.rint(centers).astype(int)[:, None] + np.arange(-4, 5)
        if ys.min() < 0 or ys.max() >= h:
            continue
        for sign in (1, -1):
            contrast = sign*dy[ys, cols[:, None]]
            peaks = contrast.max(axis=1)
            yes = peaks > max(2., np.percentile(peaks, 75)*.23)
            if yes.sum() < 55:
                continue
            weights = np.maximum(contrast, 0)**2
            actual = np.sum(ys*weights, axis=1)/(weights.sum(axis=1)+1e-8)
            for _ in range(2):
                a, b = np.polyfit(cols[yes], actual[yes], 1)
                residual = abs(actual-(a*cols+b))
                yes &= residual < 1.65
                if yes.sum() < 54:
                    break
            if (yes.sum() < 54 or min(yes[:26].sum(), yes[-26:].sum()) < 15
                    or np.median(residual[yes]) > .78):
                continue
            estimate = math.degrees(math.atan(a))
            if abs(estimate-angle[j]) <= .85:
                # A thin stripe has opposite edges but no sustained change
                # across it. It may be a slanting wire rather than water.
                edge = np.rint(a*cols+b).astype(int)
                if edge.min() < 9 or edge.max() >= h-9:
                    continue
                delta = gray[edge+8, cols].astype(float) - gray[edge-8, cols]
                if np.sum(yes & (sign*delta > 5)) >= 40:
                    best.append((float(length[j])*yes.sum(), estimate))
    if best:
        top = max(best)[0]
        angles = [a for support, a in best if support >= .6*top]
        if np.ptp(angles) < .7:
            return float(np.median(angles))
    return None


def _plumb(gray, lines):
    """Fit a vertical vanishing point by regressing line slope against position.

    Tilting the camera up or down makes the sides of a building converge.
    The intercept at the optical center estimates roll, even when neither
    side is itself vertical. One doorway edge must not dominate the fit.
    """
    h, w = gray.shape
    x, y, u, v, angle = lines
    length = abs(v-y)/h
    use = np.flatnonzero((length > .125) & (abs(angle) < 10))
    if len(use) < 3:
        return None
    position = ((x+u)*.5 + np.tan(np.radians(angle))*((y+v-h)*.5))/w - .5
    strips = {}
    for i in use[np.argsort(-length[use])]:
        strips.setdefault(round(position[i]*24), i)
    ids = list(strips.values())[:20]
    if len(ids) < 3:
        return None
    p, a, weight = position[ids], angle[ids], np.minimum(length[ids], .55)
    if weight.sum() < 1.05:
        return None
    fits = []
    for i, j in zip(*np.triu_indices(len(ids), 1)):
        if abs(p[j]-p[i]) < .25:
            continue
        slope = (a[j]-a[i])/(p[j]-p[i])
        if abs(slope) > 16:
            continue
        ok = abs(a-(a[i]+slope*(p-p[i]))) < .48
        strength = weight[ok].sum()
        if (ok.sum() < 3 or strength < max(1., .64*weight.sum())
                or p[ok].min() > -.06 or p[ok].max() < .06):
            continue
        _, center = np.polyfit(p[ok], a[ok], 1, w=np.sqrt(weight[ok]))
        fits.append((strength, center))
    if not fits:
        return None
    top = max(fits)[0]
    plausible = [v for score, v in fits if score >= .9*top]
    if np.ptp(plausible) < .7:
        return float(np.median(plausible))
    return None


def _axes(gray):
    lines = _segments(gray)
    if lines is None:
        return {}
    return {key: v for key, measure in (("boundary", _shore), ("verticals", _plumb))
            if (v := measure(gray, lines)) is not None}


def measured_axes(rgb):
    """Check the proposed angle a second time after leveling at another scale."""
    h, w = rgb.shape[:2]
    if min(h, w) < 160 or max(h, w) > 3*min(h, w):
        return None
    scale = min(1., 960/max(h, w))
    gray = cv2.cvtColor(cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA),
                        cv2.COLOR_RGB2GRAY)
    first = _axes(gray)
    if not first:
        gray = cv2.createCLAHE(clipLimit=2., tileGridSize=(8, 8)).apply(gray)
        first = _axes(gray)
    if not first or np.ptp(list(first.values())) > .7:
        return None
    tilt = float(np.mean(list(first.values())))
    if abs(tilt) > 5:
        return None
    h, w = gray.shape
    scale = math.cos(math.radians(tilt))+abs(math.sin(math.radians(tilt)))*max(w/h, h/w)
    matrix = cv2.getRotationMatrix2D((w/2, h/2), tilt, scale)
    fixed = cv2.warpAffine(gray, matrix, (w, h), borderMode=cv2.BORDER_REFLECT)
    second = _axes(cv2.resize(fixed, None, fx=.81, fy=.81, interpolation=cv2.INTER_AREA))
    if not second:
        second = _axes(fixed)
    common = first.keys() & second.keys()
    if not common or any(abs(v) > .38 for v in second.values()):
        # A zoom can crop the outer ends of a waterline. Re-measure on
        # the unrotated image at two scales before accepting it.
        if "boundary" in first:
            estimates = [_axes(cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))
                         .get("boundary") for k in (.66, .56)]
            if all(v is not None and abs(v-tilt) < .42 for v in estimates):
                return round(float(np.median([tilt, *estimates])), 2), "boundary"
        return None
    corrected = tilt+.5*float(np.mean([second[k] for k in common]))
    if abs(corrected) <= 5:
        return round(corrected, 2), "boundary" if "boundary" in common else "verticals"
    return None


def _vision_angle(rgb):
    """Optional local Vision second opinion. No paths or metadata leave the engine."""
    import sys
    if sys.platform != "darwin":
        return None
    try:
        import objc
        from Foundation import NSBundle, NSData
        with objc.autorelease_pool():
            if not NSBundle.bundleWithPath_("/System/Library/Frameworks/Vision.framework").load():
                return None
            handler = objc.lookUpClass("VNImageRequestHandler")
            request = objc.lookUpClass("VNDetectHorizonRequest")
            angles = []
            for image in (rgb, rgb[:, ::-1]):
                data = cv2.imencode(".png", cv2.cvtColor(image, cv2.COLOR_RGB2BGR),
                                    [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes()
                packet = NSData.dataWithBytes_length_(data, len(data))
                job = handler.alloc().initWithData_options_(packet, {})
                detector = request.alloc().init()
                job.performRequests_error_([detector], None)
                if not detector.results():
                    return None
                angles.append(math.degrees(detector.results()[0].angle()))
            if abs(sum(angles)) <= .65:
                return (angles[0]-angles[1])*.5
    except Exception:
        # Vision is optional on packaged and non-Mac builds.
        return None
    return None


def corroborated_edge(rgb):
    """Require two scales and agreement from Vision on both mirror views."""
    h, w = rgb.shape[:2]
    if min(h, w) < 300 or max(h, w) > min(h, w)*2.5:
        return None
    candidates = []
    for size in (720, 540):
        scale = size/max(h, w)
        gray = cv2.cvtColor(cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA),
                            cv2.COLOR_RGB2GRAY)
        lines = _segments(gray)
        if lines is None:
            return None
        x, y, u, v, angles = lines
        a, b = gray.shape
        length = np.maximum(abs(y-v)/a, abs(x-u)/b)
        dense = (abs(angles) < 7) & (length >= .32)
        votes = []
        for j in np.flatnonzero(dense):
            vertical = abs(x[j]-u[j]) < abs(y[j]-v[j])
            if not vertical and length[j] < .5:
                continue
            if not .55 <= abs(angles[j]) <= 6:
                continue
            # Avoid single thin wires, posts and borders.
            xx = np.linspace(x[j], u[j], 24).round().astype(int)
            yy = np.linspace(y[j], v[j], 24).round().astype(int)
            dx, dy = (9, 0) if vertical else (0, 9)
            if xx.min() < dx or xx.max() >= b-dx or yy.min() < dy or yy.max() >= a-dy:
                continue
            diff = gray[yy+dy, xx+dx].astype(float)-gray[yy-dy, xx-dx]
            if abs(np.median(diff)) >= 10:
                votes.append((vertical, angles[j]))
        if not votes:
            return None
        candidates.append(votes)
    matched = [(a+b)/2 for v, a in candidates[0] for u, b in candidates[1]
               if v == u and abs(a-b) < .55]
    if not matched or np.ptp(matched) > .8:
        return None
    angle = float(np.median(matched))
    vision = _vision_angle(rgb)
    if vision is None or abs(vision) > 6 or angle*vision <= 0 or abs(angle-vision) > max(1.2, abs(angle)):
        return None
    # A solitary edge is vulnerable to perspective. Apply only a partial turn.
    return round(float(np.clip(.72*angle, -3, 3)), 2)


def interrupted_rows(rgb):
    """Look for aligned horizontal texture on opposite sides of a portrait.

    A defocused brick wall can have no individually detectable segments.
    Shear a band-pass image across candidate angles and test correlation
    on both sides of the subject at three different window widths.
    """
    h, w = rgb.shape[:2]
    if min(h, w) < 180 or not .5 <= h/w <= 2:
        return None
    width = 240
    height = round(h*width/w)
    gray = cv2.cvtColor(cv2.resize(rgb, (width, height), interpolation=cv2.INTER_AREA),
                        cv2.COLOR_RGB2GRAY)
    blur = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.1)
    band = cv2.GaussianBlur(blur, (1, 15), 0)-blur
    band /= 1+cv2.blur(abs(band), (25, 15))
    angles = np.linspace(-5., 5., 51)
    x = np.linspace(0, width-1, 60).round().astype(int)
    d = np.tan(np.radians(angles[:, None]))*(x-width/2)
    base = np.floor(d).astype(int)
    fraction = (d-base).astype(np.float32)[:, None, :]
    y = np.arange(14, height-14)[None, :, None]+base[:, None, :]
    patch = band[y, x]*(1-fraction)+band[y+1, x]*fraction
    estimates = []
    for columns in (18, 12, 22):
        cross = patch[:, :, :columns].mean(2)*patch[:, :, -columns:].mean(2)
        scores = np.minimum(4., cross).mean(1)
        k = int(np.argmax(scores))
        if abs(angles[k]) > 3.4 or scores[k] < .018:
            return None
        if columns == 18:
            profile = cross[k]
            peaks = cv2.dilate(profile[:, None], np.ones((11, 1), np.uint8))[:, 0]
            ids = np.flatnonzero((profile == peaks) & (profile > .28))
            if len(ids) < 4:
                return None
            gaps = np.diff(ids)
            repeated = gaps.min() >= 8 and gaps.max() <= 1.16*gaps.min()
            if not repeated and (scores[k] < .03 or np.ptp(ids) < .32*height):
                return None
        estimates.append(angles[k])
    if np.ptp(estimates) > .5:
        return None
    # Sloped terrain and off-axis perspective both bias a single family.
    return round(.75*float(np.median(estimates)), 2)


def auto_camera_angle(roll, evidence=None):
    """Conservative automatic turn. Explicit Level retains the physical angle."""
    if not evidence:
        # Movement and intentional framing both affect the camera's reading.
        # Small tilts on a featureless background are particularly ambiguous.
        if abs(roll) < 1.2:
            return 0.
        return round(float(np.clip(roll*.5, -1.25, 1.25)), 2)
    visual, _, source = evidence
    if source in ("measured-verticals", "measured-horizon", "measured-structure"):
        if abs(visual) < .35:
            return 0.
        if abs(roll) < .75:
            # Prefer a modest, directly measured plumb line to a noisy sensor.
            return visual if abs(visual) <= 1. and abs(roll) >= .5 else 0.
        if visual*roll <= 0:
            return 0.
        magnitude = min(abs(visual), max(1.25, .75*abs(roll)))
    else:
        if abs(roll) < .5 or visual*roll <= 0:
            return 0.
        magnitude = min(.75*abs(roll), 1.5, abs(visual))
    return round(math.copysign(magnitude, roll), 2)
