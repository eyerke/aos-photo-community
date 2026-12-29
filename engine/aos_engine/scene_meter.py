"""Local shot-by-shot check of the proposed RAW edit, before final guardrails.

This is a conservative fallback for unpersonalized edits. It never needs an
example photo or a catalog. Only the final Adobe slider values leave the meter.
"""
import math

import numpy as np

from .local_masks import _face_boxes
from .pipeline import apply_develop, kelvin_from_mired_delta


def _regions(rgb, light, faces):
    """Measure interior face detail and differences in light, never skin targets."""
    h, w = light.shape
    samples = []
    for x, y, right, bottom in _face_boxes(faces, w, h):
        dx, dy = right-x, bottom-y
        if min(dx, dy) < 14:
            continue
        region = np.s_[y+round(.2*dy):bottom-round(.17*dy),
                       x+round(.2*dx):right-round(.2*dx)]
        lum = light[region]
        lo, mid, hi = np.percentile(lum, [15, 55, 88])
        if hi-lo < .055 or mid < .09 or lo > .94:
            continue
        pixels = rgb[region][(lum >= lo) & (lum <= hi)]
        r, g, b = np.median(pixels, axis=0)
        samples.append((mid, hi, (r-b)/(.12+g), (g-.5*(r+b))/(.12+g)))
    return np.asarray(samples)


def _lighting(rgb, light, people):
    # Compare near-neutral areas across the frame. Never assume the entire
    # picture should be gray. Exclude dark noise and clipped whites.
    votes = []
    for stripe in np.array_split(np.arange(light.shape[0]), 3):
        for col in np.array_split(np.arange(light.shape[1]), 4):
            tile = rgb[stripe[0]:stripe[-1]+1, col[0]:col[-1]+1].reshape(-1, 3)
            ok = (tile.min(1) > .22) & (tile.max(1) < .94) & (np.ptp(tile, axis=1) < .17)
            if ok.sum() >= max(30, .12*len(tile)):
                r, g, b = np.median(tile[ok], axis=0)
                votes.append((r-b, g-.5*(r+b)))
    divided = len(people) >= 2 and (np.ptp(people[:, 2]) > .24 or np.ptp(people[:, 3]) > .09)
    if divided:
        return "split-faces"
    if len(votes) >= 4:
        low, high = np.percentile(votes, [20, 80], axis=0)
        if ((low[0] < -.04 and high[0] > .04) or (low[1] < -.025 and high[1] > .025)):
            return "mixed-light"
    return None


def measure(proof, sliders, meta, faces):
    """Return sparse, bounded changes and evidence tags for a display-space proof."""
    if min(proof.shape[:2]) < 32 or not np.isfinite(proof).all():
        return {}, []
    rgb = np.clip(proof, 0., 1.)
    light = rgb @ np.array([.2126, .7152, .0722], dtype=np.float32)
    floor, mid, bright, peak = np.percentile(light, (5, 50, 90, 99))
    if peak-floor < .1:
        return {}, []
    people = _regions(rgb, light, faces)
    mixed = _lighting(rgb, light, people)
    notes, changes = [], {}

    def add(key, amount):
        if key in sliders:
            value = round(float(sliders[key]+amount), 2 if key == "Exposure2012" else 0)
            if value != sliders[key]:
                changes[key] = value

    if mixed:
        notes.append("scene-"+mixed)
        # Limit the model's departure from known camera WB in split light.
        # Do not invent a white point or neutralize one person at another's expense.
        camera, proposed = meta.get("as_shot_temp"), sliders.get("Temperature")
        if camera and proposed and 2000 <= camera <= 50000 and proposed >= 2000:
            delta = 1e6/proposed - 1e6/camera
            if abs(delta) > 18:
                add("Temperature", kelvin_from_mired_delta(camera, math.copysign(18, delta))-proposed)
        tint = meta.get("as_shot_tint")
        if tint is not None and "Tint" in sliders:
            delta = sliders["Tint"]-tint
            if abs(delta) > 8:
                add("Tint", np.clip(delta, -8, 8)-delta)

    # A bright sky and nearly black person can be an intentional silhouette.
    # Require usable face detail and limit global EV to scenes with headroom.
    if len(people):
        subject = float(np.median(people[:, 0]))
        if subject < .18 and bright > .75:
            notes.append("scene-silhouette")
        elif .18 <= subject < .43 and bright-subject > .24:
            strength = min(1., (.43-subject)/.19)
            shadows = 10 if meta.get("iso", 0) >= 3200 else 20
            add("Shadows2012", max(0, min(shadows, 40-sliders.get("Shadows2012", 0)))*strength)
            if peak < .89 and people[:, 1].max() < .75 and not mixed:
                add("Exposure2012", .22*strength)
            notes.append("scene-backlit")
        elif np.median(people[:, 1]) > .95 and subject > .74:
            add("Highlights2012", -12)
            notes.append("scene-bright-faces")
    elif not faces and .08 < mid < .26 and .33 < bright < .66 and peak < .82:
        add("Exposure2012", min(.3, .5*math.log2(.26/mid)))
        notes.append("scene-low-light")
    return changes, notes


def refine(linear, sliders, meta, faces, locks):
    if linear is None or not linear.size or min(linear.shape[:2]) < 32:
        return sliders, []
    step = max(1, math.ceil(max(linear.shape[:2])/480))
    proof = apply_develop(linear[::step, ::step], sliders, meta.get("as_shot_temp") or 5500,
                          meta.get("as_shot_tint") or 0, camera=meta.get("camera"))
    changes, notes = measure(proof, sliders, meta, faces)
    return {**sliders, **{key: v for key, v in changes.items() if key not in locks}}, notes


def transfer_support(rows):
    """Count independent days per camera. Bursts cannot unlock cross-shoot WB."""
    from collections import Counter, defaultdict
    from datetime import datetime
    from statistics import median
    days = defaultdict(lambda: defaultdict(Counter))
    softness = defaultdict(list)
    for row in rows:
        signals = row["signals"]
        camera = signals.get("camera")
        for name in ("Texture", "Clarity2012"):
            if name in row["measured"] and name in row.get("detail", {}):
                softness[name].append(row["detail"][name])
        if not camera:
            continue
        try:
            day = datetime.fromisoformat(signals["captured_at"]).date()
        except (KeyError, TypeError, ValueError):
            continue
        for key in row["measured"]:
            if key in SCENE_CONTROLS:
                days[camera][key][day] += 1
    # Match the richer personal develop model's minimum coverage.
    supported = {camera: sorted(k for k, counts in controls.items()
                               if sum(counts.values()) >= 240 and sum(n >= 30 for n in counts.values()) >= 3)
                 for camera, controls in days.items()}
    return {"supported": supported,
            "softness": {k: median(v) for k, v in softness.items() if len(v) >= max(8, .8*len(rows))}}


SCENE_CONTROLS = frozenset(("Exposure2012", "Temperature", "Tint", "Highlights2012", "Shadows2012",
                            "Whites2012", "Blacks2012", "Contrast2012"))
