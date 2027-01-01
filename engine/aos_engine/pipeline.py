"""Develop pipeline: base preset + ONNX residual + consistency bands + guardrails.

The renderer is approximate (§9.4). Lightroom is the final renderer.
Pixel work is linear sRGB, camera white balance already applied by LibRaw.
"""

from __future__ import annotations

import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from aos_engine.basecurve import apply_base_render
from aos_engine.model import RESIDUAL_KEYS, StyleModel
from aos_engine.intensity import apply_intensity_rows, parse_intensity
from aos_engine.presets import LEARNED_SLIDERS, RANGES, legal_band

# TIFF and EXIF Software fields require 7-bit ASCII.
EXPORT_SOFTWARE = "Studio-Y Photo"

SLIDER_ORDER = [
    "Exposure2012",
    "Contrast2012",
    "Highlights2012",
    "Shadows2012",
    "Whites2012",
    "Blacks2012",
    "Texture",
    "Clarity2012",
    "Vibrance",
    "Saturation",
    "Temperature",
    "Tint",
    "CropAngle",
]


def _clamp(value: float, lo: float, hi: float) -> tuple[float, bool]:
    if value < lo:
        return lo, True
    if value > hi:
        return hi, True
    return value, False


def kelvin_from_mired_delta(as_shot_k: float, delta_mired: float) -> float:
    as_shot_k = max(2000.0, float(as_shot_k or 5500))
    mired = 1_000_000.0 / as_shot_k + float(delta_mired)
    mired = min(500.0, max(20.0, mired))
    return 1_000_000.0 / mired


def predict_frame(model: StyleModel, features: np.ndarray, preset: dict, meta: dict) -> dict:
    """One frame, before the shoot-level consistency pass."""
    base = preset["base_preset"]
    residuals = model.predict(features)
    residual_map = {key: float(residuals[i]) for i, key in enumerate(RESIDUAL_KEYS)}
    sliders: dict[str, float] = {}
    for name in (
        "Exposure2012",
        "Contrast2012",
        "Highlights2012",
        "Shadows2012",
        "Whites2012",
        "Blacks2012",
        "Texture",
        "Clarity2012",
        "Vibrance",
        "Saturation",
    ):
        base_v = float(base.get(name, 0) or 0)
        if name in LEARNED_SLIDERS:
            sliders[name] = base_v + residual_map.get(name, 0.0)
        else:
            sliders[name] = base_v
    as_shot = float(meta.get("as_shot_temp") or 5500)
    as_tint = float(meta.get("as_shot_tint") or 0)
    sliders["Temperature"] = kelvin_from_mired_delta(as_shot, residual_map["delta_mired"])
    sliders["Tint"] = as_tint + residual_map["delta_tint"]
    # Pull WB toward the body median a little so EY's warm/cool intent shows up
    # even when the As Shot estimate is rough (§6.3 per-body medians).
    body = str(meta.get("camera") or "")
    per_body = preset.get("targets", {}).get("white_balance", {}).get("per_body", {})
    if body in per_body:
        target_k = float(per_body[body]["temp_median_K"])
        target_tint = float(per_body[body]["tint_median"])
        sliders["Temperature"] = 0.45 * sliders["Temperature"] + 0.55 * target_k
        sliders["Tint"] = 0.45 * sliders["Tint"] + 0.55 * target_tint
    return {"raw": sliders, "residuals": residual_map}


def consistency_pass(frame_sliders: list[dict], preset: dict) -> list[dict]:
    """Shoot anchor = median, clamped to the shoot band, then per-frame bands. §9."""
    targets = preset.get("targets", {}).get("sliders", {})
    if not frame_sliders:
        return []
    anchors: dict[str, float] = {}
    for name, spec in targets.items():
        values = [row["raw"][name] for row in frame_sliders if name in row["raw"]]
        if not values:
            continue
        median = float(np.median(values))
        band = spec.get("shoot_anchor_band")
        if band:
            median, _ = _clamp(median, float(band[0]), float(band[1]))
        anchors[name] = median
    # Temperature anchor in Kelvin, then expressed back as a band around it.
    temps = [row["raw"]["Temperature"] for row in frame_sliders]
    temp_anchor = float(np.median(temps)) if temps else 5500.0
    tints = [row["raw"]["Tint"] for row in frame_sliders]
    tint_anchor = float(np.median(tints)) if tints else 0.0
    wb = preset.get("targets", {}).get("white_balance", {})
    frame_mired = float(wb.get("frame_band_mired") or 20)
    frame_tint = float(wb.get("frame_band_tint") or 6)

    adjusted = []
    for row in frame_sliders:
        raw = dict(row["raw"])
        flags: dict[str, bool] = {}
        for name, anchor in anchors.items():
            if name not in raw:
                continue
            width = targets.get(name, {}).get("frame_band_from_anchor")
            if width is None:
                continue
            lo, hi = anchor - float(width), anchor + float(width)
            raw[name], flags[name] = _clamp(raw[name], lo, hi)
        # Mired band around the shoot temperature anchor.
        mired_anchor = 1_000_000.0 / max(2000.0, temp_anchor)
        mired_value = 1_000_000.0 / max(2000.0, raw["Temperature"])
        mired_value, temp_clamped = _clamp(mired_value, mired_anchor - frame_mired, mired_anchor + frame_mired)
        raw["Temperature"] = 1_000_000.0 / mired_value
        raw["Tint"], tint_clamped = _clamp(raw["Tint"], tint_anchor - frame_tint, tint_anchor + frame_tint)
        flags["Temperature"] = temp_clamped
        flags["Tint"] = tint_clamped
        adjusted.append({**row, "anchored": raw, "anchor_values": {**anchors, "Temperature": temp_anchor, "Tint": tint_anchor}, "band_clamped": flags})
    return adjusted


def scene_consistency(frames: list[dict], prepared: list[dict], preset: dict) -> list[dict]:
    """Anchor exposure and WB locally, retaining shoot-wide creative contrast and color."""
    if len(frames) != len(prepared):
        raise ValueError("One prediction is required per photo")
    result = consistency_pass(prepared, preset)
    groups = {}
    for i, frame in enumerate(frames):
        key = (frame.get("scene_id") or frame.get("group_id"), frame.get("camera"))
        groups.setdefault(key, []).append(i)
    # Split large illuminant changes even when visual grouping joins indoor
    # and outdoor shots of the same composition. Mired is reciprocal Kelvin.
    for indices in groups.values():
        def mired(i):
            kelvin = frames[i].get("as_shot_temp") or prepared[i]["raw"]["Temperature"]
            return 1_000_000 / max(2000, float(kelvin))

        def bands_by(members, signal, span):
            bands = []
            for i in sorted(members, key=signal):
                if not bands or signal(i) - signal(bands[-1][0]) > span:
                    bands.append([])
                bands[-1].append(i)
            return bands

        def apply_band(band, names):
            local = consistency_pass([prepared[i] for i in band], preset)
            smoothed = sequence_smooth([frames[i] for i in band], local)
            for i, row in zip(band, smoothed):
                for field in ("anchored", "anchor_values", "band_clamped"):
                    for name in names:
                        if name in row[field]:
                            result[i][field][name] = row[field][name]

        def tint(i):
            value = frames[i].get("as_shot_tint")
            return float(value if value is not None else prepared[i]["raw"]["Tint"])

        # A flash can leave Kelvin unchanged while moving the midtones by
        # several stops. Keep WB shared, but anchor exposure independently.
        for illuminant in bands_by(indices, mired, 36):
            for band in bands_by(illuminant, tint, 16):
                apply_band(band, ("Temperature", "Tint"))
                measured = [i for i in band if frames[i].get("mean_luma") is not None]
                if len(measured) != len(band):
                    apply_band(band, ("Exposure2012",))
                    continue
                for light in bands_by(band, lambda i: float(frames[i]["mean_luma"]), 0.18):
                    apply_band(light, ("Exposure2012",))
    return result


def _jpeg_shadow_detail(luma: np.ndarray, sliders: dict) -> dict:
    """Recover dim interiors and clothing even when no face is big enough to meter."""
    # Count usable gradations separately from black borders and sensor noise.
    # The upper tail must contain a lit subject. Leave flat frames alone.
    mid, bright, peak = np.percentile(luma, (50, 95, 99))
    deep = float(np.mean((luma > .001) & (luma < .008)))
    if deep <= .06 or mid <= .001 or bright < .06:
        return sliders
    strength = min(1., (deep - .06) / .24)
    shadow = luma[(luma > .001) & (luma < .008)]
    spread = np.ptp(np.percentile(shadow, (10, 90)))
    strength *= float(np.clip((spread - .0005) / .002, 0, 1))
    if strength == 0:
        return sliders
    adjusted = dict(sliders)
    # Prefer opening low tones to lifting the entire shot. Allow extra
    # exposure only with measurable room above the brightest textured areas.
    room = float(np.clip(np.log2(.82 / max(.01, peak)), 0, 1))
    if room and mid < .04:
        adjusted["Exposure2012"] = max(sliders.get("Exposure2012", 0), strength * room)
    adjusted["Shadows2012"] = max(sliders.get("Shadows2012", 0), 65 * strength)
    adjusted["Blacks2012"] = max(sliders.get("Blacks2012", 0), 24 * strength)
    adjusted["Highlights2012"] = min(sliders.get("Highlights2012", 0), -32 * strength)
    return adjusted


def portrait_light(linear: np.ndarray, faces: list[dict], sliders: dict) -> dict:
    """Conservative JPEG fill from visible subject detail, independent of the backdrop."""
    regions = []
    distant = []
    h, w = linear.shape[:2]
    for face in faces:
        box = face.get("bbox")
        if not face.get("main") or not box or len(box) != 4:
            continue
        x, y, a, b = box
        size = min(a*w, b*h)
        if size < 12:
            continue
        crop = linear[max(0,int((y+.15*b)*h)):int((y+.85*b)*h),
                      max(0,int((x+.15*a)*w)):int((x+.85*a)*w)]
        if crop.size:
            samples = regions if size >= 32 else distant
            samples.append(float(np.percentile(_luma(crop), 80)))
    luma = _luma(linear[::4, ::4])
    if not regions:
        adjusted = _jpeg_shadow_detail(luma, sliders)
        # Wide ceremony shots often have no reliable individual meter.
        # Require agreement from multiple subjects against a bright background.
        if len(distant) >= 2 and max(distant) < .18 and np.percentile(luma, 95) > .55:
            adjusted = dict(adjusted)
            weight = float(np.clip((.18 - max(distant)) / .09, 0, 1))
            adjusted["Shadows2012"] = max(adjusted.get("Shadows2012", 0), 42 * weight)
            adjusted["Blacks2012"] = max(adjusted.get("Blacks2012", 0), 24 * weight)
            adjusted["Highlights2012"] = min(adjusted.get("Highlights2012", 0), -24 * weight)
        return adjusted
    adjusted = dict(sliders)
    # Use the diffuse highlights, not the mean complexion. Protect a couple
    # lit unevenly by limiting global exposure when one face is already bright.
    # A small extra fill is useful under a bright sky or in deep shade.
    # Keep the original diffuse-light target on evenly lit scenes.
    diffuse = float(np.median(regions))
    sky = float(np.percentile(luma, 95))
    backlight = float(np.clip((sky - diffuse - .12) / .4, 0, 1))
    target = .24 + .075 * backlight
    deficit = float(np.clip(np.log2(target / max(.02, diffuse)), 0, 2))
    headroom = float(np.clip((.65 - max(regions)) / .35, 0, 1))
    # Open textured low tones without raising true black or a dark backdrop
    # on its own. Sample the preview to bound work on large imports.
    low = np.mean((luma > 0) & (luma < .008))
    if low > .025:
        adjusted["Blacks2012"] = max(sliders.get("Blacks2012", 0), min(28., 180. * float(low)))
    # A backlit portrait can contain a bright cheek and very dark clothes.
    # Lift textured shadows separately where the entire lower quartile is
    # compressed. Keep stage lighting and silhouettes out of this correction.
    quarter, mid = np.percentile(luma, (25, 50))
    if .035 < mid < .18 and max(regions) < .65:
        compression = float(np.clip((.035 - quarter) / .025, 0, 1))
        if compression:
            adjusted["Shadows2012"] = max(adjusted.get("Shadows2012", 0), 48 * compression)
            adjusted["Highlights2012"] = min(sliders.get("Highlights2012", 0), -32 * compression)
    # If the face already has diffuse light, open the textured bottom end
    # without adding exposure to the face or lifting the black floor.
    detail = float(np.mean((luma > .001) & (luma < .008)))
    if detail > .01 and max(regions) < .55:
        # A suit can occupy only a few percent of a bright wedding frame.
        # A smooth ramp avoids a visible jump between adjacent compositions.
        weight = float(np.clip((detail - .01) / .035, 0, 1))
        adjusted["Blacks2012"] = max(adjusted.get("Blacks2012", 0), 28 * weight)
        adjusted["Shadows2012"] = max(adjusted.get("Shadows2012", 0), 44 * weight)
        adjusted["Highlights2012"] = min(adjusted.get("Highlights2012", 0), -18 * weight)
    if deficit > 0:
        adjusted["Exposure2012"] = max(sliders.get("Exposure2012", 0), .63 * deficit * headroom)
        adjusted["Shadows2012"] = max(adjusted.get("Shadows2012", 0), 25 * deficit)
        # Counterbalance the extra exposure in the upper tones only.
        rolloff = (22 + 10 * backlight) * deficit
        adjusted["Highlights2012"] = min(adjusted.get("Highlights2012", 0), -rolloff)
    return adjusted


def portrait_feedback(linear, sliders, meta, faces, bounds):
    """Meter a small developed proof. Return bounded, portable Lightroom adjustments."""
    from .local_masks import _face_boxes

    limits = np.asarray(bounds, dtype=float)
    if (not faces or limits.shape != (2, 3) or not np.isfinite(limits).all()
            or np.any(limits[0] > limits[1])):
        return {}
    h, w = linear.shape[:2]
    step = max(1, max(h, w)//640)
    proof = apply_develop(linear[::step, ::step], sliders, meta.get("as_shot_temp") or 5500,
                          meta.get("as_shot_tint") or 0, camera=meta.get("camera"))
    samples = []
    for x, y, end_x, end_y in _face_boxes(faces, proof.shape[1], proof.shape[0]):
        dx, dy = end_x-x, end_y-y
        if min(dx, dy) < 16:
            continue
        pixels = proof[y+round(.18*dy):y+round(.85*dy),
                       x+round(.18*dx):x+round(.82*dx)].reshape(-1, 3)
        light = pixels @ np.array([.2126, .7152, .0722])
        low, mid, high = np.percentile(light, [20, 55, 90])
        if mid < .08 or high-low < .045:
            continue
        r, g, b = np.median(pixels[(light >= low) & (light <= high)], axis=0)
        samples.append([mid, (r-b)/(g+.1), (g-(r+b)*.5)/(g+.1)])
    if not samples:
        return {}
    # A group counts once. Disagreement between faces is evidence against
    # applying a global white balance shift to the whole scene.
    med = np.median(samples, axis=0)
    delta = np.clip(med, limits[0], limits[1])-med
    floor, white = np.percentile(proof[::3, ::3].mean(axis=2), [3, 94])
    changes = {}
    def adjust(key, amount):
        if key in sliders and key in RANGES:
            value = round(float(np.clip(sliders[key]+amount, *RANGES[key])),
                          2 if key == "Exposure2012" else 0)
            if value != sliders[key]:
                changes[key] = value

    # Only lift shaded faces against a much brighter background. A high
    # black point and a bright subject instead suggest veiling flare.
    if delta[0] > .025 and white > .82 and white-med[0] > .38:
        adjust("Exposure2012", min(.6, 2.45*delta[0]))
        adjust("Highlights2012", -min(18, 85*delta[0]))
    elif delta[0] < -.02:
        haze = float(np.clip((floor-.19)*4, 0, 1))
        adjust("Exposure2012", max(-.8, 2.65*delta[0]-.29*haze))
        if haze:
            adjust("Blacks2012", -18*haze)
            adjust("Shadows2012", -12*haze)
    if med[0] < .88:
        # Use a wide dead band. Avoid trying to neutralize intentional
        # warmth or changing a subject's natural complexion.
        spread = np.ptp(samples, axis=0)
        # Mixed overhead and window light can leave the background blue
        # and the subjects amber. Let the subjects vote independently
        # on the two axes. Don't warm a whole group for one shaded face.
        def agree(axis):
            values = np.asarray(samples)[:, axis]
            edge = limits[int(delta[axis] < 0), axis]
            return np.mean((edge-values)*np.sign(delta[axis]) > 0) >= .75

        if abs(delta[1]) > .04 and spread[1] < .22 and agree(1):
            # Meter in reciprocal kelvin. A fixed 300 K correction has
            # several times the effect at tungsten WB as it does outdoors.
            current = float(sliders.get("Temperature", 0))
            if current >= 2000:
                shift = np.clip(54*delta[1], -12., 12.)
                wanted = 1e6/max(20., 1e6/current-shift)
                adjust("Temperature", np.clip(wanted-current, -460, 460))
        if abs(delta[2]) > .018 and spread[2] < .07 and agree(2):
            adjust("Tint", np.clip(-94*delta[2], -8, 8))
    return changes


def protect_face_highlights(linear, sliders, meta, faces):
    """Test the main face separately when sun and shade split a portrait."""
    from .local_masks import _face_boxes

    lift = float(sliders.get("Exposure2012", 0))
    if lift <= .1 or not faces or not linear.size:
        return 0.
    boxes = _face_boxes(faces, linear.shape[1], linear.shape[0])
    if not boxes:
        return 0.
    x, y, right, bottom = max(boxes, key=lambda b: (b[2]-b[0])*(b[3]-b[1]))
    w, h = right-x, bottom-y
    if min(w, h) < 24:
        return 0.
    # Ignore the bright background around hair, ears and the chin.
    step = max(1, max(w, h)//128)
    region = linear[y+round(.18*h):bottom-round(.18*h):step,
                    x+round(.18*w):right-round(.18*w):step]

    def trial(reduction):
        rgb = apply_develop(region, {**sliders, "Exposure2012": lift-reduction},
                            meta.get("as_shot_temp") or 5500, meta.get("as_shot_tint") or 0,
                            meta.get("camera"))
        return float(np.mean(rgb.min(axis=2) > .93)), np.percentile(rgb.mean(axis=2), [20, 90])

    whites, (shadow, bright) = trial(0.)
    if whites < .025 or bright < .9 or bright-shadow < .3:
        return 0.
    # Stop as soon as highlights recover. Do not chase speculars or
    # darken the whole portrait when the sensor has already clipped.
    maximum = min(.6, lift)
    for reduction in (maximum/3, 2*maximum/3, maximum):
        remaining, (_, high) = trial(reduction)
        if remaining < .01 and high < .9 and remaining < whites/2:
            return reduction
    return 0.


def protect_highlights(linear: np.ndarray, sliders: dict, meta: dict) -> float:
    """Reduce a predicted lift only when a trial render recovers white detail."""
    lift = float(sliders.get("Exposure2012", 0))
    if lift <= 0.05 or linear.size == 0:
        return 0.0
    step = max(1, max(linear.shape[:2]) // 192)
    sample = linear[::step, ::step]
    def clipped(ev):
        rendered = apply_develop(sample, {**sliders, "Exposure2012": ev},
                                 meta.get("as_shot_temp") or 5500,
                                 meta.get("as_shot_tint") or 0, meta.get("camera"))
        return float(np.mean(rendered.min(axis=2) >= 0.975))

    initial = clipped(lift)
    if initial < 0.015:
        return 0.0
    maximum = min(lift, 0.60)
    recovered = initial - clipped(lift - maximum)
    if recovered < 0.008:
        return 0.0
    for fraction in (0.33, 0.67):
        if initial - clipped(lift - fraction * maximum) >= 0.8 * recovered:
            return fraction * maximum
    return maximum


SEQUENCE_SLIDERS = ("Exposure2012", "Temperature", "Tint")


def sequence_smooth(frames: list[dict], adjusted: list[dict], blend: float = 0.55) -> list[dict]:
    """Pull exposure and white balance toward the lighting-group median.

    Frames that share a scene, or a burst when no scene is set, should not
    jump in warmth or brightness. Manual locks are applied later and are
    not rewritten here. A group of one frame is left alone.
    """
    if len(frames) != len(adjusted):
        return adjusted
    groups: dict[str, list[int]] = {}
    for index, frame in enumerate(frames):
        key = str(frame.get("scene_id") or frame.get("group_id") or "")
        if not key:
            continue
        groups.setdefault(key, []).append(index)
    weight = min(1.0, max(0.0, float(blend)))
    for indexes in groups.values():
        if len(indexes) < 2:
            continue
        for name in SEQUENCE_SLIDERS:
            values = []
            for index in indexes:
                raw = adjusted[index].get("anchored") or {}
                if name not in raw:
                    continue
                try:
                    number = float(raw[name])
                except (TypeError, ValueError):
                    continue
                if number == number and number not in {float("inf"), float("-inf")}:
                    values.append(number)
            if len(values) < 2:
                continue
            median = float(np.median(values))
            for index in indexes:
                raw = adjusted[index].get("anchored") or {}
                if name not in raw:
                    continue
                try:
                    current = float(raw[name])
                except (TypeError, ValueError):
                    continue
                if current != current:
                    raw[name] = median
                    continue
                raw[name] = (1.0 - weight) * current + weight * median
    return adjusted


def apply_guardrails(sliders: dict, meta: dict, preset: dict) -> tuple[dict, list[str]]:
    """§8.9 caps. Returns the guarded sliders and the list of rules that fired."""
    out = dict(sliders)
    notes: list[str] = []
    compressed = bool(meta.get("compressed"))
    bit_depth = int(meta.get("bit_depth") or 14)
    iso = int(meta.get("iso") or 0)
    camera = str(meta.get("camera") or "")
    edge = float(meta.get("edge_risk") or 0)
    if compressed and out.get("Highlights2012", 0) < -70:
        out["Highlights2012"] = -70
        notes.append("compressed-arw-highlights")
    if bit_depth == 12:
        # Only relax the generic cap for a camera and session with measured edits.
        limit = max(20, min(65, meta.get("personal_shadow_limit", 20)))
        if out.get("Shadows2012", 0) > limit:
            out["Shadows2012"] = limit
            notes.append("12bit-shadows")
        anchor = float(preset["base_preset"].get("Exposure2012", 0.4))
        if out.get("Exposure2012", 0) > anchor + 1.5:
            out["Exposure2012"] = anchor + 1.5
            notes.append("12bit-exposure")
    if edge > 0.005:
        if out.get("Shadows2012", 0) > 25:
            out["Shadows2012"] = 25
            notes.append("arw2-edge-shadows")
        # Clarity / Texture stay at the base. They already do for EY.
        notes.append("arw2-edge-risk")
    denoise_iso = 3200 if "7M3" in camera or "A7 III" in camera else 6400 if "7RM2" in camera else 6400
    if iso >= denoise_iso:
        notes.append("denoise-suggested")
    for name, (lo, hi) in RANGES.items():
        if name in out:
            capped, hit = _clamp(float(out[name]), float(lo), float(hi))
            out[name] = capped
            if hit:
                notes.append(f"range-{name}")
    return out, notes


def slider_rows(final: dict, anchors: dict, preset: dict, band_clamped: dict, guard_notes: list[str], locks: dict | None = None) -> list[dict]:
    targets = preset.get("targets", {}).get("sliders", {})
    locks = locks or {}
    rows = []
    for name in SLIDER_ORDER:
        if name not in final and name not in ("Temperature", "Tint", "CropAngle"):
            continue
        if name not in final:
            continue
        anchor = float(anchors.get(name, final[name]))
        if name == "Temperature":
            mired = 1_000_000.0 / max(2000.0, anchor)
            width = float(preset.get("targets", {}).get("white_balance", {}).get("frame_band_mired") or 20)
            lo = 1_000_000.0 / (mired + width)
            hi = 1_000_000.0 / max(20.0, mired - width)
            lo, hi = min(lo, hi), max(lo, hi)
        elif name == "Tint":
            width = float(preset.get("targets", {}).get("white_balance", {}).get("frame_band_tint") or 6)
            lo, hi = anchor - width, anchor + width
        else:
            spec = targets.get(name, {})
            width = spec.get("frame_band_from_anchor")
            if width is None:
                lo, hi = RANGES.get(name, (-100, 100))
            else:
                lo, hi = anchor - float(width), anchor + float(width)
        lo, hi = legal_band(name, lo, hi)
        value = round(float(final[name]), 4)
        # A guardrail can land past the style band. The slider has to be able to show that value.
        outside = value < float(lo) - 1e-6 or value > float(hi) + 1e-6
        if outside:
            lo, hi = min(float(lo), value), max(float(hi), value)
        locked = name in locks and locks[name].get("mode") == "lock"
        rows.append(
            {
                "name": name,
                "predicted": value,
                "anchor": round(anchor, 4),
                "band_lo": round(float(lo), 4),
                "band_hi": round(float(hi), 4),
                "clamped": bool(band_clamped.get(name)) or outside or any(note.endswith(name) for note in guard_notes),
                "override": None,
                "value": round(float(final[name]), 4),
                "source": "lock" if locked else "preset",
                "locked": locked,
            }
        )
    return rows


# the photographer's Exposure2012 is his Lightroom slider. The per-camera baseline EV
# lives in the fitted base curve and is applied once, there. This constant
# stays 0 so it is not a second lift stacked on that curve.
PROFILE_BASELINE_EV = 0.0
# Display-referred middle gray. The contrast slider pivots here, on the
# sRGB-encoded output of the base curve.
_MID_GRAY = float(0.18 ** (1.0 / 2.2))


def _planck_rgb(kelvin: float) -> np.ndarray:
    """Relative RGB of a blackbody, green-normalized. Tanner Helland's fit.

    Higher Kelvin is bluer. Lightroom's Temperature slider is the illuminant,
    so a higher value warms the picture once the gains are inverted.
    """
    temp = float(np.clip(kelvin, 1000.0, 40000.0)) / 100.0
    if temp <= 66.0:
        red = 255.0
        green = 99.4708025861 * np.log(temp) - 161.1195681661
        blue = 0.0 if temp <= 19.0 else 138.5177312231 * np.log(temp - 10.0) - 305.0447927307
    else:
        red = 329.698727446 * ((temp - 60.0) ** -0.1332047592)
        green = 288.1221695283 * ((temp - 60.0) ** -0.0755148492)
        blue = 255.0
    rgb = np.array([np.clip(red, 1.0, 255.0), np.clip(green, 1.0, 255.0), np.clip(blue, 1.0, 255.0)], dtype=np.float32)
    return rgb / rgb[1]


def _wb_gains(as_shot_temp: float, temp: float, as_shot_tint: float, tint: float) -> np.ndarray:
    """Gains on top of the camera white balance already baked into the render.

    ``gain = illuminant(as shot) / illuminant(requested)``, green-normalized,
    so raising Temperature adds red and removes blue. Positive Tint is
    magenta: red and blue up, green down, relative to the as-shot tint.
    """
    as_shot = _planck_rgb(as_shot_temp)
    requested = _planck_rgb(temp)
    gains = as_shot / np.maximum(requested, 1e-4)
    gains = gains / max(float(gains[1]), 1e-4)
    delta_tint = float(np.clip((tint - as_shot_tint) / 150.0, -1.5, 1.5))
    gains = gains * np.array([1.0 + 0.10 * delta_tint, 1.0 - 0.16 * delta_tint, 1.0 + 0.10 * delta_tint], dtype=np.float32)
    return np.clip(gains, 0.25, 4.0).astype(np.float32)


def _apply_whites(y: np.ndarray, whites: float) -> np.ndarray:
    """White point above display 0.62. Positive opens the top. Negative holds it.

    Values at and below the pivot stay put, so the top moves more than the mid.
    """
    amount = float(np.clip(whites / 100.0, -1.0, 1.0))
    if abs(amount) < 1e-6:
        return y
    pivot = np.float32(0.72)
    white_point = np.float32(max(1.0 - 0.55 * amount, float(pivot) + 0.04))
    above = np.maximum(y - pivot, 0)
    mapped = pivot + above * ((np.float32(1.0) - pivot) / (white_point - pivot))
    return np.where(y >= pivot, mapped, y)


def _apply_blacks(y: np.ndarray, blacks: float) -> np.ndarray:
    """Black point. Negative crushes the bottom. Positive lifts it.

    The weight is 1 at black and 0 at middle gray.
    """
    amount = float(np.clip(blacks / 100.0, -1.0, 1.0))
    if abs(amount) < 1e-6:
        return y
    weight = np.clip((np.float32(0.50) - y) / np.float32(0.50), 0, 1)
    return y + np.float32(amount * 0.36) * np.power(weight, 1.45)


def _apply_contrast(y: np.ndarray, contrast: float) -> np.ndarray:
    """Extra S-curve on the encoded image. 0 means only the fitted base curve."""
    amount = float(np.clip(contrast / 100.0, -1.0, 1.0))
    if abs(amount) < 1e-6:
        return y
    pivot = np.float32(_MID_GRAY)
    delta = y - pivot
    return y + np.float32(amount * 0.95) * delta * (1.0 - np.clip((np.abs(delta) / np.float32(0.58)) ** 2, 0, 1))


def _finite_slider(sliders: dict, name: str, default: float) -> float:
    """A missing, NaN, or infinite slider falls back to the default."""
    raw = sliders.get(name, default)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return float(default)
    if not np.isfinite(value):
        return float(default)
    return value


# Share a bounded pool across exports. Each worker only owns one strip of pixels.
_RENDER_WORKERS = min(6, os.cpu_count() or 1)
_RENDER_POOL = ThreadPoolExecutor(max_workers=_RENDER_WORKERS, thread_name_prefix="develop")


def apply_develop(
    linear: np.ndarray,
    sliders: dict,
    as_shot_temp: float = 5500.0,
    as_shot_tint: float = 0.0,
    camera: str | None = None,
    *,
    retain_negative: bool = False,
) -> np.ndarray:
    """Apply review sliders. Returns sRGB-encoded RGB in 0..1.

    Wide-gamut delivery can retain negative channels until gamut mapping.
    ``linear_to_uint8`` quantizes that encoding. The array is not scene-linear.
    Order:

    1. Temperature and Tint as gains relative to as-shot (camera WB is already in).
    2. Exposure2012, in linear. ``PROFILE_BASELINE_EV`` stays 0.
    3. Shadows and Highlights in linear, masked, before the base curve.
    4. The fitted base curve: per-camera baseline EV, then the monotonic LUT.
       That replaces the gamma-2.2 encode, the Adobe Color stand-in, and the
       highlight shoulder. The camera 3x3 is applied in the raw decode.
       Do not apply a second one here. Unknown cameras use the A7 III curve.
    5. Whites and Blacks as end-point moves, then the Contrast slider.
    6. Clarity, vibrance, saturation in the encoded image.
    """
    h, w = linear.shape[:2]
    radius = max(2, int(round(max(h, w) / 80)))
    if h * w < 1_800_000:
        return _develop_strip(linear, sliders, as_shot_temp, as_shot_tint, camera, radius, retain_negative)

    # Chained tone, texture and clarity blurs need their *combined* reach.
    # Keep the full photo's tone radius even for portrait-oriented strips.
    overlap = radius + 2 + 8
    # Spread a 2048px inspection preview across the existing pool too.
    # Larger exports use wider bands to limit overlap and scheduling costs.
    strip_pixels = 450_000 if max(h, w) <= 2048 else 2_000_000
    rows = max(192, strip_pixels // w)
    if max(h, w) <= 2048 and not any(
        _finite_slider(sliders, key, 0)
        for key in ("Highlights2012", "Shadows2012", "Texture", "Clarity2012")
    ):
        # Without local filters each pixel is independent. Avoid reprocessing
        # overlapping bands and a short tail after the first parallel pass.
        overlap = 0
        rows = (h + _RENDER_WORKERS - 1) // _RENDER_WORKERS
    result = np.empty(linear.shape, dtype=np.float32)

    def process(start):
        end = min(h, start + rows)
        lo, hi = max(0, start - overlap), min(h, end + overlap)
        strip = _develop_strip(linear[lo:hi], sliders, as_shot_temp, as_shot_tint, camera, radius, retain_negative)
        result[start:end] = strip[start-lo:end-lo]

    for _ in _RENDER_POOL.map(process, range(0, h, rows)):
        pass
    return result


def _develop_strip(linear, sliders, as_shot_temp, as_shot_tint, camera, radius, retain_negative=False):
    from . import sony_white

    # Only a frame-bound starter recipe can supply this extra transform.
    # Keep the shared linear cache unmodified, including overlapping strips.
    source = np.asarray(linear, dtype=np.float32)
    if sony_white.KEY in sliders:
        source = sony_white.transform(source, sliders, camera)
    x = np.maximum(source, 0)
    temp = _finite_slider(sliders, "Temperature", as_shot_temp)
    tint = _finite_slider(sliders, "Tint", as_shot_tint)
    gains = _wb_gains(float(as_shot_temp or 5500), temp, float(as_shot_tint or 0), tint)
    if not np.all(gains == 1):
        x *= gains.reshape(1, 1, 3)

    ev = float(np.clip(_finite_slider(sliders, "Exposure2012", 0), -5, 5)) + PROFILE_BASELINE_EV
    if ev:
        x *= np.float32(2.0**ev)

    shadows = _finite_slider(sliders, "Shadows2012", 0) / 100.0
    highlights = _finite_slider(sliders, "Highlights2012", 0) / 100.0
    if shadows or highlights:
        x = _local_tone(x, shadows, highlights, radius)

    y = apply_base_render(np.maximum(x, 0), camera)
    whites = _finite_slider(sliders, "Whites2012", 0)
    blacks = _finite_slider(sliders, "Blacks2012", 0)
    contrast = _finite_slider(sliders, "Contrast2012", 0)
    if camera == "JPEG":
        # Preserve texture in tuxedos and dresses. Unlike linear RAW data,
        # JPEG already has a display black point and a white point.
        if ev > 0 or highlights > 0 or np.max(gains) > 1.001:
            y = _highlight_shoulder(y, knee=.86)
        y = np.clip(y, 0, 1)
        if whites or blacks or contrast:
            gradient = (1 - y) * np.clip(blacks / 100., -1, 1) + y * np.clip(whites / 100., -1, 1)
            y += y * (1 - y) * gradient
            y += y * (1 - y) * (2*y - 1) * np.clip(contrast / 100., -1, 1)
    else:
        y = _apply_whites(y, whites)
        y = _apply_blacks(y, blacks)
        y = _apply_contrast(y, contrast)

    # Fine detail is distinct from the wider clarity pass. Limit the detail
    # layer so a high setting cannot introduce large halos at hard edges.
    texture = float(np.clip(_finite_slider(sliders, "Texture", 0), -100, 100)) / 100.0
    if texture:
        fine = y - _box_blur(y, radius=2)
        y = y + np.float32(texture * 0.5) * np.clip(fine, -0.12, 0.12)

    clarity = _finite_slider(sliders, "Clarity2012", 0) / 100.0
    if abs(clarity) > 0.01:
        small = _box_blur(np.clip(y, 0, 1.5), radius=8)
        y = y + np.float32(clarity * 0.45) * (y - small)

    vibrance = _finite_slider(sliders, "Vibrance", 0) / 100.0
    saturation = _finite_slider(sliders, "Saturation", 0) / 100.0
    if vibrance or saturation:
        luma_d = (0.2126 * y[..., 0] + 0.7152 * y[..., 1] + 0.0722 * y[..., 2])[..., None]
        chroma = y - luma_d
        sat_now = np.mean(np.abs(chroma), axis=2, keepdims=True)
        vib_mask = 1.0 - np.clip(sat_now * 3.0, 0, 1)
        gain = 1.0 + saturation * 0.85 + vibrance * 0.75 * vib_mask
        y = np.repeat(luma_d, 3, axis=2) if saturation <= -1 else luma_d + chroma * gain

    if camera != "JPEG":
        y = _highlight_shoulder(y)
    if retain_negative:
        y = np.minimum(y, 1).astype(np.float32)
    else:
        y = np.clip(y, 0, 1).astype(np.float32)
    curve_keys = ("ToneCurvePV2012", "ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue")
    if any(key in sliders for key in curve_keys):
        from aos_photo.curves import apply_tone_curves

        if retain_negative:
            # Curves operate on display values. Do not restore a negative
            # channel when the user has deliberately lifted its black point.
            mapped = apply_tone_curves(np.maximum(y, 0), sliders)
            y = np.where((mapped == 0) & (y < 0), y, mapped)
        else:
            y = apply_tone_curves(y, sliders)
    return y


def _luma(rgb: np.ndarray) -> np.ndarray:
    return 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]


def _local_tone(linear: np.ndarray, shadows: float, highlights: float, radius: int) -> np.ndarray:
    """Highlights and shadows on a blurred base, with detail put back.

    A per-pixel mask lifts a dark halo around a bright edge. The base layer
    follows the large-scale luminance, so texture stays and the edge does not
    glow. Neutral sliders skip this path.
    """
    luma = _luma(linear)
    log_luma = np.log(np.maximum(luma, 1e-4))[..., None]
    base = np.exp(_box_blur(log_luma, radius)[..., 0])
    detail = luma / np.maximum(base, 1e-4)
    toned = base
    if shadows:
        mask = np.clip((0.32 - base) / 0.32, 0, 1)
        toned = toned * (1.0 + np.float32(shadows * 1.15) * mask)
    if highlights:
        mask = np.clip((base - 0.50) / 0.70, 0, 1)
        toned = toned * (1.0 + np.float32(highlights * 0.80) * mask)
    scale = (toned * detail) / np.maximum(luma, 1e-4)
    return np.maximum(linear * scale[..., None], 0)


def _highlight_shoulder(encoded: np.ndarray, knee: float = 0.92) -> np.ndarray:
    """Roll encoded highlights toward white instead of clipping each channel."""
    knee = np.float32(knee)
    over = encoded > knee
    if not np.any(over):
        return encoded
    span = np.maximum(encoded - knee, 0)
    rolled = knee + (np.float32(1.0) - knee) * (1.0 - np.exp(-span / (np.float32(1.0) - knee)))
    return np.where(over, rolled, encoded).astype(np.float32)


def _box_blur(x: np.ndarray, radius: int) -> np.ndarray:
    # Match the original even-width kernel and replicated edges. A rolling
    # sum avoids the precision loss of subtracting large float32 prefix sums.
    import cv2

    r = max(1, int(radius))
    blurred = cv2.blur(x, (2*r, 2*r), anchor=(r-1, r-1), borderType=cv2.BORDER_REPLICATE)
    return blurred.reshape(x.shape)


def srgb_to_linear(encoded: np.ndarray) -> np.ndarray:
    """IEC sRGB EOTF. TIFF stores linear light of the encoded render."""
    e = np.clip(encoded.astype(np.float32), 0, 1)
    linear = np.where(
        e <= np.float32(0.04045),
        e / np.float32(12.92),
        np.power((e + np.float32(0.055)) / np.float32(1.055), np.float32(2.4)),
    )
    return linear.astype(np.float32)


def linear_to_uint8(encoded: np.ndarray) -> np.ndarray:
    """Quantize an sRGB-encoded 0..1 image. The base curve already encoded it."""
    return (np.clip(encoded, 0, 1) * 255.0 + 0.5).astype(np.uint8)


_SRGB_ICC: bytes | None = None


def srgb_icc() -> bytes:
    """IEC sRGB profile bytes. JPEGs from this pipeline are tagged sRGB."""
    global _SRGB_ICC
    if _SRGB_ICC is None:
        from PIL import ImageCms

        _SRGB_ICC = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    return _SRGB_ICC


def _atomic_image_path(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".aos-", suffix=".tmp")
    os.close(fd)
    return Path(name)


def _drop_temp(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def encode_jpeg(encoded: np.ndarray, destination, quality: int = 90) -> None:
    """Use the same JPEG encoding for temporary proofs and persisted previews."""
    image = Image.fromarray(linear_to_uint8(encoded), mode="RGB")
    options = dict(format="JPEG", quality=quality, icc_profile=srgb_icc(),
                   subsampling=0 if quality >= 95 else 2)
    try:
        image.save(destination, optimize=True, **options)
    except OSError as exc:
        # Pillow may exhaust its optimized buffer on a high-entropy 4:4:4 image.
        if exc.errno is not None or "broken data stream" not in str(exc):
            raise
        if hasattr(destination, "seek"):
            destination.seek(0)
            destination.truncate()
        image.save(destination, optimize=False, **options)


def save_jpeg(encoded: np.ndarray, path, quality: int = 90) -> None:
    path = Path(path)
    tmp = _atomic_image_path(path)
    try:
        encode_jpeg(encoded, tmp, quality)
        os.replace(tmp, path)
    except Exception:
        _drop_temp(tmp)
        raise


def save_tiff(encoded: np.ndarray, path, *, profile: bytes | None = None) -> None:
    """Store 16-bit channels already encoded for the specified profile (default sRGB)."""
    import tifffile

    path = Path(path)
    tmp = _atomic_image_path(path)
    try:
        pixels = np.empty(encoded.shape, dtype=np.uint16)
        for top in range(0, len(encoded), 256):
            band = encoded[top:top+256]
            pixels[top:top+256] = np.rint(np.clip(band, 0, 1) * 65535.0)
        tifffile.imwrite(tmp, pixels, photometric="rgb", compression="deflate",
                         iccprofile=profile or srgb_icc(), metadata=None, software=EXPORT_SOFTWARE)
        os.replace(tmp, path)
    finally:
        _drop_temp(tmp)


def apply_look_intensity(rows: list[dict], intensity: float, *, as_shot_temp: float = 5500.0, as_shot_tint: float = 0.0) -> list[dict]:
    """Scale predicted slider deltas. Used by the edit job and the intensity route."""
    return apply_intensity_rows(rows, parse_intensity(intensity), as_shot_temp=as_shot_temp, as_shot_tint=as_shot_tint)


def estimate_straighten(linear: np.ndarray) -> dict:
    """Lightweight horizon estimate. Apply only when confidence and angle match §8.10.

    This is not LSD. It is a gradient-orientation vote, gated the same way:
    write the angle only when confidence > 0.6 and 0.5° ≤ |angle| ≤ 5°.
    """
    luma = linear.mean(axis=2)
    gy, gx = np.gradient(luma)
    mag = np.hypot(gx, gy)
    thresh = np.percentile(mag, 92)
    strong = mag > max(float(thresh), 1e-4)
    if int(strong.sum()) < 50:
        return {"angle": 0.0, "confidence": 0.0, "apply": False}
    angles = np.degrees(np.arctan2(gy[strong], gx[strong]))
    # Edge orientation -> line angle.
    line = (angles + 90.0) % 180.0
    line = np.where(line > 90.0, line - 180.0, line)
    near = line[np.abs(line) < 12.0]
    if near.size < 30:
        return {"angle": 0.0, "confidence": float(near.size / max(1, line.size)), "apply": False}
    angle = float(np.median(near))
    confidence = float(near.size / line.size)
    apply = confidence > 0.6 and 0.5 <= abs(angle) <= 5.0
    # Native rotation is clockwise. The XMP writer converts to counterclockwise.
    return {"angle": round(-angle, 2), "confidence": round(confidence, 3), "apply": apply}
