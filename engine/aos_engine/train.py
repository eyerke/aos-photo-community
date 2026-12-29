"""LightGBM training for cull (LambdaRank) and per-slider develop values.

The fit uses every edit row. Rows without pixels still train the slider
regressors; their embedding slots are zero and `pixels_available` is 0.
Pairing is not a gate.

Shipped weights are fit on a synthetic fixture catalog, not on the photographer's
Lightroom catalogs. Those catalogs are not in this environment. The same
function refits when a real row set is passed in.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import lightgbm as lgb
import numpy as np

KEY_SLIDERS = [
    "Exposure2012",
    "Temperature",
    "Tint",
    "Contrast2012",
    "Highlights2012",
    "Shadows2012",
    "Whites2012",
    "Blacks2012",
    "Vibrance",
    "Saturation",
]

# Spans used to normalize mean absolute deviation for D-01.
SLIDER_SPANS = {
    "Exposure2012": 10.0,
    "Temperature": 10000.0,
    "Tint": 300.0,
    "Contrast2012": 200.0,
    "Highlights2012": 200.0,
    "Shadows2012": 200.0,
    "Whites2012": 200.0,
    "Blacks2012": 200.0,
    "Vibrance": 200.0,
    "Saturation": 200.0,
}

BRAIN_VERSION = "lgbm-fixture-1.0.0"
REAL_BRAIN_VERSION = "lgbm-personal-catalog-1.227.0"
# 16 engine image stats
# + 16 DINOv2 random-projection dims (not chunk means)
# + 16 OpenCLIP projection dims
# + 6 cull flags
# + 9 capture metadata
# + 4 shoot one-hot (sample_wedding, sample_portrait, sample_shoot, other)
# + 4 lighting-cluster dims (EV, hour, 2-d scene hash)
# + 2 as-shot white-balance dims (mired, known)
# + 3 duplicate-cluster dims (size, loser, nearest DINOv2 cosine)
FEATURE_WIDTH = 76
META_WIDTH = 9
PROJ_WIDTH = 16
RELATIVE_SLIDERS = ("Temperature", "Tint")
# LightGBM's Huber alpha is a residual threshold in label units, not a quantile.
# 0.9 Kelvin cannot move Temperature. These match the slider's own scale.
HUBER_ALPHA = {
    "Exposure2012": 0.5,
    "Temperature": 500.0,
    "Tint": 5.0,
    "Contrast2012": 12.0,
    "Highlights2012": 12.0,
    "Shadows2012": 12.0,
    "Whites2012": 6.0,
    "Blacks2012": 6.0,
    "Vibrance": 4.0,
    "Saturation": 4.0,
}
SHOOT_KEYS = ("sample_wedding", "sample_portrait", "sample_shoot")

_PROJ_RNG = np.random.default_rng(23)
_DINO_PROJ = _PROJ_RNG.normal(0, 1.0 / np.sqrt(384), size=(384, PROJ_WIDTH)).astype(np.float32)
_CLIP_PROJ = _PROJ_RNG.normal(0, 1.0 / np.sqrt(512), size=(512, PROJ_WIDTH)).astype(np.float32)


def shutter_seconds(value) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value) if float(value) > 0 else 0.0
    text = str(value).strip()
    if not text:
        return 0.0
    if "/" in text:
        left, right = text.split("/", 1)
        try:
            den = float(right)
            return float(left) / den if den else 0.0
        except ValueError:
            return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def camera_hash(name: str) -> np.ndarray:
    digest = hashlib.sha256((name or "unknown").strip().lower().encode()).digest()
    return np.array([(byte / 127.5) - 1.0 for byte in digest[:4]], dtype=np.float32)


def hour_fraction(captured) -> float:
    if not captured:
        return 0.0
    text = str(captured).replace("T", " ")
    parts = text.split(" ")
    if len(parts) < 2 or ":" not in parts[1]:
        return 0.0
    try:
        return int(parts[1].split(":", 1)[0]) / 24.0
    except ValueError:
        return 0.0


def metadata_vector(signals: dict) -> np.ndarray:
    """Capture metadata so a row with no pixels still has a real feature vector."""
    iso = float(signals.get("iso") or 0)
    log_iso = math.log2(iso) / 12.0 if iso > 0 else 0.0
    aperture = float(signals.get("aperture") or 0) / 16.0
    seconds = shutter_seconds(signals.get("shutter"))
    log_shutter = math.log2(seconds) / 20.0 if seconds > 0 else 0.0
    focal = float(signals.get("focal") or 0) / 200.0
    return np.concatenate(
        [
            np.array([log_iso, aperture, log_shutter, focal], dtype=np.float32),
            camera_hash(str(signals.get("camera") or "")),
            np.array([hour_fraction(signals.get("captured_at"))], dtype=np.float32),
        ]
    )


def pack_features(engine_features: list[float] | np.ndarray, dinov2: list[float], openclip: list[float], signals: dict) -> np.ndarray:
    base = np.zeros(16, dtype=np.float32)
    raw = np.asarray(engine_features, dtype=np.float32).reshape(-1)
    base[: min(16, raw.size)] = raw[:16]
    flags = np.array(
        [
            float(signals.get("blur") or 0),
            float(signals.get("eyes_closed") or 0),
            float(signals.get("duplicate") or 0),
            float(signals.get("sharpness") or 0),
            float(signals.get("exposure_bad") or 0),
            1.0 if signals.get("pixels_available", True) else 0.0,
        ],
        dtype=np.float32,
    )
    return np.concatenate(
        [
            base,
            _project(dinov2, 384, _DINO_PROJ),
            _project(openclip, 512, _CLIP_PROJ),
            flags,
            metadata_vector(signals or {}),
            shoot_one_hot(signals or {}),
            lighting_cluster(signals or {}),
            wb_features(signals or {}),
            cluster_features(signals or {}),
        ]
    )


def personal_scene_features(packed: np.ndarray) -> np.ndarray:
    """Stable inputs shared by RAW import, sidecar training and catalog validation.

    Version 1 keeps the model width but drops dimensions that vary with preview
    resolution, sensor decoding, embeddings, cull state and shoot name. Never
    apply this projection to legacy profiles or the shared culling ranker.
    """
    row = packed.copy()
    mean, low, middle, high = row[:4]
    red, blue = np.maximum(row[8:10], 0.01)
    # Lit highlights against a dark midtone, shadow depth, histogram asymmetry.
    row[4] = high - middle
    row[5] = middle - low
    row[7] = mean - middle
    # Separate amber/blue and green/magenta casts in the camera preview.
    row[13] = math.log2(red / blue)
    row[14] = math.log2(red * blue) / 2
    meta_start = 16 + 2 * PROJ_WIDTH + 6
    row[16:meta_start-1] = 0  # keep the pixel availability flag
    row[meta_start+META_WIDTH:-5] = 0
    row[-3:] = 0
    return row


def personal_capture_weights(rows: list[dict]) -> np.ndarray:
    """Diminishing influence per camera-minute and per shooting day."""
    from collections import Counter

    minutes, dates = [], []
    for index, row in enumerate(rows):
        info = row.get("signals") or {}
        stamp = str(info.get("captured_at") or "")
        # No timestamp is not evidence that two frames belong to a burst.
        dates.append(stamp[:10] if len(stamp) >= 10 else index)
        minutes.append((info.get("camera"), stamp[:16] if len(stamp) >= 16 else index))
    bursts, days = Counter(minutes), Counter(dates)
    weights = np.array([(max(1, bursts[m]/3) * max(1, days[d]/120)) ** -0.5
                        for m, d in zip(minutes, dates)], dtype=np.float32)
    return weights / weights.mean()


def _project(values, width: int, proj: np.ndarray) -> np.ndarray:
    """Fixed projection. Chunk means of a unit embedding collapse toward 0."""
    vector = np.zeros(width, dtype=np.float32)
    raw = np.asarray([] if values is None else values, dtype=np.float32).reshape(-1)
    count = min(width, raw.size)
    if count:
        vector[:count] = raw[:count]
    if count == 0 or float(np.abs(vector).sum()) == 0.0:
        return np.zeros(proj.shape[1], dtype=np.float32)
    return (vector @ proj).astype(np.float32)


def shoot_one_hot(signals: dict) -> np.ndarray:
    name = str(signals.get("catalog") or signals.get("shoot") or "").lower()
    vec = np.zeros(4, dtype=np.float32)
    for index, key in enumerate(SHOOT_KEYS):
        if key in name:
            vec[index] = 1.0
            return vec
    vec[3] = 1.0
    return vec


def lighting_cluster(signals: dict) -> np.ndarray:
    """EV and time bucket. The hash does not include slider labels."""
    from aos_engine.features import ev100

    shutter = signals.get("shutter")
    ev = ev100(
        signals.get("aperture"),
        None if shutter in (None, "") else str(shutter),
        int(signals["iso"]) if signals.get("iso") else None,
    )
    hour = hour_fraction(signals.get("captured_at"))
    ev_bucket = int(round(ev))
    hour_bucket = int(hour * 24.0) // 3
    catalog = str(signals.get("catalog") or signals.get("shoot") or "unknown").lower()
    digest = hashlib.sha256(f"{catalog}:{ev_bucket}:{hour_bucket}".encode()).digest()
    return np.array(
        [ev / 15.0, hour, (digest[0] / 127.5) - 1.0, (digest[1] / 127.5) - 1.0],
        dtype=np.float32,
    )


def wb_features(signals: dict) -> np.ndarray:
    known = 1.0 if signals.get("as_shot_known") else 0.0
    temp = float(signals.get("as_shot_temp") or 0.0)
    mired = (1_000_000.0 / temp) / 400.0 if known and temp > 0 else 0.0
    return np.array([mired, known], dtype=np.float32)


def cluster_features(signals: dict) -> np.ndarray:
    """DINOv2 duplicate cluster. Zeros when the frame has no embedding."""
    size = float(signals.get("dup_cluster_size") or 0) / 8.0
    loser = 1.0 if signals.get("dup_loser") else 0.0
    nearest = float(signals.get("dino_nn") or 0.0)
    return np.array([size, loser, nearest], dtype=np.float32)


def fit_exposure_prior(rows: list[dict]) -> dict | None:
    """Exposure falls as the embedded preview gets brighter.

    Fit on rows that actually have a preview. Missing luma is not zero:
    those rows fall back to the shoot mean at decode time.
    """
    luma_values: list[float] = []
    exposures: list[float] = []
    by_shoot: dict[str, list[float]] = {}
    everything: list[float] = []
    for row in rows:
        sliders = row.get("sliders") or {}
        if "Exposure2012" not in sliders:
            continue
        exposure = float(sliders["Exposure2012"])
        everything.append(exposure)
        catalog = str(row.get("catalog") or "")
        if catalog:
            by_shoot.setdefault(catalog, []).append(exposure)
        if not row.get("pixels_available"):
            continue
        raw_features = row.get("engine_features")
        features = np.asarray([] if raw_features is None else raw_features, dtype=np.float32).reshape(-1)
        if features.size < 1:
            continue
        luma = float(features[0])
        if luma <= 0.02:
            continue
        luma_values.append(luma)
        exposures.append(exposure)
    if len(luma_values) < 12:
        return None
    slope, intercept = np.polyfit(np.asarray(luma_values), np.asarray(exposures), 1)
    if float(slope) >= 0:
        return None
    return {
        "enabled": True,
        "slope": round(float(slope), 6),
        "intercept": round(float(intercept), 6),
        "n": len(luma_values),
        "shoot_means": {key: round(float(np.mean(values)), 4) for key, values in by_shoot.items() if values},
        "global_mean": round(float(np.mean(everything)), 4) if everything else 0.0,
    }


def exposure_prior_value(signals: dict, prior: dict | None) -> float | None:
    if not prior or not prior.get("enabled"):
        return None
    luma = signals.get("mean_luma")
    pixels = signals.get("pixels_available")
    if pixels and luma not in (None, "") and float(luma) > 0.02:
        return float(prior["intercept"]) + float(prior["slope"]) * float(luma)
    catalog = str(signals.get("catalog") or "")
    means = prior.get("shoot_means") or {}
    if catalog in means:
        return float(means[catalog])
    if prior.get("global_mean") is not None:
        return float(prior["global_mean"])
    return None


def as_shot_reference(signals: dict, name: str) -> float:
    if name == "Temperature":
        value = signals.get("as_shot_temp")
        return 5500.0 if value in (None, "") else float(value)
    if name == "Tint":
        value = signals.get("as_shot_tint")
        return 0.0 if value in (None, "") else float(value)
    return 0.0


def signal_source(row: dict) -> dict:
    signals = dict(row.get("signals") or {})
    for key in ("as_shot_temp", "as_shot_tint", "as_shot_known", "catalog"):
        if row.get(key) is not None and key not in signals:
            signals[key] = row[key]
        elif row.get(key) is not None:
            signals[key] = row[key]
    return signals


def temperature_mired_target(kelvin: float, signals: dict) -> float:
    """As-shot Temperature delta in mired, 1e6 / K. Not a Kelvin delta."""
    as_shot = as_shot_reference(signals, "Temperature")
    return 1.0e6 / max(float(kelvin), 1000.0) - 1.0e6 / max(float(as_shot), 1000.0)


def temperature_mired_absolute(raw: float, signals: dict) -> float:
    """Mired delta back to Kelvin. Clipped to 1500–71400 K."""
    as_shot = as_shot_reference(signals, "Temperature")
    mired = 1.0e6 / max(float(as_shot), 1000.0) + float(raw)
    mired = float(min(max(mired, 14.0), 667.0))
    return 1.0e6 / mired


def highlights_luma_adjustment(value: float, mean_luma: float, pull: float, threshold: float) -> float:
    """Lower a returned Highlights value when mean luma is above a cutoff.

    Applied after the span stretch. Shadows and Whites read the Highlights
    baseline, which does not get this pull.
    """
    if not pull:
        return float(value)
    return float(value) - float(pull) * max(float(mean_luma) - float(threshold), 0.0)


def highlights_iso_luma_adjustment(
    value: float,
    iso: float,
    mean_luma: float,
    pull: float,
    threshold: float,
    low: float = 640.0,
    high: float = 800.0,
) -> float:
    """Move Highlights when mean luma sits below a cutoff inside one ISO band.

    Applied after the ISO bands. Shadows and Whites read the Highlights
    baseline, which does not get this pull.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(threshold) - float(mean_luma), 0.0)


def highlights_entry_luma_adjustment(
    value: float,
    iso: float,
    mean_luma: float,
    pull: float,
    threshold: float,
    low: float = 100.0,
    high: float = 125.0,
) -> float:
    """Move Highlights when mean luma sits above a cutoff inside one ISO band.

    Applied after the ISO 640 luma pull. Shadows and Whites read the
    Highlights baseline, which does not get this pull.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(mean_luma) - float(threshold), 0.0)


def highlights_iso_clip_adjustment(
    value: float,
    iso: float,
    clip_hi: float,
    pull: float,
    threshold: float,
    low: float = 2000.0,
    high: float = 2500.0,
) -> float:
    """Move Highlights when highlight clip sits below a cutoff inside one ISO band.

    Applied after the luma pulls. Shadows and Whites read the Highlights
    baseline, which does not get this pull.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(threshold) - float(clip_hi), 0.0)


def highlights_highkey_adjustment(value: float, mean_luma: float, pull: float) -> float:
    """Lower a returned Highlights value on bright frames.

    The correction is applied after the focal blend. Chain inputs keep the
    unadjusted prediction, or the held Highlights file.
    """
    if not pull:
        return float(value)
    return float(value) - float(pull) * max(float(mean_luma) - 0.55, 0.0)


def highlights_low_adjustment(value: float, threshold: float, gain: float) -> float:
    """Raise a low Highlights prediction toward a threshold.

    Applied after the high-key pull. Shadows and Whites read the Highlights
    baseline, which does not get this pull.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value + float(gain) * (threshold - value)


def highlights_high_adjustment(value: float, threshold: float, gain: float) -> float:
    """Pull a high Highlights prediction down past a threshold.

    Applied after the low-tail pull. Shadows and Whites read the Highlights
    baseline, which does not get this pull.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value - float(gain) * (value - threshold)


def highlights_span_adjustment(value: float, threshold: float, gain: float) -> float:
    """Stretch a Highlights prediction further above a threshold.

    Applied after the high-tail pull. Shadows and Whites read the Highlights
    baseline, which does not get this stretch.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value + float(gain) * (value - threshold)


def highlights_band_adjustment(
    value: float,
    iso: float,
    pull: float,
    low: float = 640.0,
    high: float = 800.0,
) -> float:
    """Shift a returned Highlights value inside one ISO band.

    Applied after the floor pull. Shadows and Whites read the Highlights
    baseline, which does not get this offset.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull)


def exposure_band_adjustment(
    value: float,
    iso: float,
    pull: float,
    low: float = 640.0,
    high: float = 800.0,
) -> float:
    """Shift a returned Exposure value inside one ISO band.

    Applied after the focal blend. Highlights reads the Exposure baseline,
    which does not get this offset.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull)


def exposure_iso_luma_adjustment(
    value: float,
    iso: float,
    mean_luma: float,
    pull: float,
    threshold: float,
    low: float = 100.0,
    high: float = 125.0,
) -> float:
    """Raise Exposure when mean luma sits below a cutoff inside one ISO band.

    Applied after the ISO bands. Highlights reads the Exposure baseline,
    so it does not move.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(threshold) - float(mean_luma), 0.0)


def highlights_floor_adjustment(value: float, threshold: float, gain: float) -> float:
    """Raise a low Highlights prediction toward a threshold.

    Applied after the luma pull. Shadows and Whites read the Highlights
    baseline, which does not get this pull.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value + float(gain) * (threshold - value)


def tint_highiso_adjustment(value: float, iso: float, pull: float) -> float:
    """Raise a returned Tint value at ISO 1600 and above.

    The correction is applied after the blend. Whites reads the held Tint
    file, which does not get this offset.
    """
    if not pull or float(iso) < 1600.0:
        return float(value)
    return float(value) + float(pull)


def tint_scale_adjustment(value: float, scale: float, offset: float) -> float:
    """Shrink a returned Tint value and shift it.

    Applied after the high-ISO offset. Whites reads Tint_baseline.txt,
    which does not get this adjustment.
    """
    return float(scale) * float(value) + float(offset)


def tint_band_adjustment(
    value: float,
    iso: float,
    pull: float,
    low: float = 2500.0,
    high: float = 3200.0,
) -> float:
    """Shift a returned Tint value inside one ISO band.

    Applied after the scale. ISO from `low` up to but not including `high`.
    Whites reads Tint_baseline.txt, which does not get this offset.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull)


def tint_iso_luma_adjustment(
    value: float,
    iso: float,
    mean_luma: float,
    pull: float,
    threshold: float,
    low: float = 640.0,
    high: float = 800.0,
) -> float:
    """Move Tint when mean luma sits below a cutoff inside one ISO band.

    Applied after the Tint ISO bands. Whites reads the Tint baseline,
    which does not get this pull.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(threshold) - float(mean_luma), 0.0)


def tint_iso_tail_adjustment(
    value: float,
    iso: float,
    threshold: float,
    gain: float,
    low: float = 250.0,
    high: float = 320.0,
) -> float:
    """Pull a Tint prediction above a threshold inside one ISO band.

    Applied after the Tint ISO bands and the ISO 640 luma pull. Whites
    reads the Tint baseline, so it does not move.
    """
    if not gain:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value + float(gain) * (value - threshold)


def blacks_iso_adjustment(
    value: float,
    iso: float,
    mid_pull: float,
    high_pull: float,
    top_pull: float = 0.0,
    peak_pull: float = 0.0,
    clip_pull: float = 0.0,
    ultra_pull: float = 0.0,
) -> float:
    """Shift a returned Blacks value by ISO band.

    ISO 400 to 800 gets mid_pull. ISO 800 to 2000 gets mid_pull plus
    high_pull. ISO 2000 and above also gets top_pull. ISO 2500 and above
    also gets peak_pull. ISO 3200 and above also gets clip_pull. ISO 4000
    and above also gets ultra_pull. Nothing reads the scored Blacks head.
    """
    value = float(value)
    iso = float(iso)
    if not any((mid_pull, high_pull, top_pull, peak_pull, clip_pull, ultra_pull)):
        return value
    shift = 0.0
    if iso >= 400.0:
        shift += float(mid_pull)
    if iso >= 800.0:
        shift += float(high_pull)
    if iso >= 2000.0:
        shift += float(top_pull)
    if iso >= 2500.0:
        shift += float(peak_pull)
    if iso >= 3200.0:
        shift += float(clip_pull)
    if iso >= 4000.0:
        shift += float(ultra_pull)
    return value + shift


def shadows_luma_adjustment(value: float, mean_luma: float, pull: float, threshold: float) -> float:
    """Raise a returned Shadows value when mean luma is above a cutoff.

    Applied after the ISO bands. Whites reads the Shadows baseline, which
    does not get this pull.
    """
    if not pull:
        return float(value)
    return float(value) + float(pull) * max(float(mean_luma) - float(threshold), 0.0)


def blacks_luma_adjustment(value: float, mean_luma: float, pull: float, threshold: float) -> float:
    """Raise a returned Blacks value when mean luma is above a cutoff.

    Applied after the ISO-band offsets. Nothing reads the scored Blacks head.
    """
    if not pull:
        return float(value)
    return float(value) + float(pull) * max(float(mean_luma) - float(threshold), 0.0)


def blacks_band_adjustment(
    value: float,
    iso: float,
    pull: float,
    low: float = 125.0,
    high: float = 160.0,
) -> float:
    """Shift a returned Blacks value inside one ISO band.

    Applied after the cumulative ISO ladder. Nothing reads the scored Blacks head.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull)


def blacks_low_adjustment(value: float, threshold: float, gain: float) -> float:
    """Push a low Blacks prediction further below a threshold.

    Applied after the ISO-band offset. Nothing reads the scored Blacks head.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value - float(gain) * (threshold - value)


def temperature_cool_adjustment(kelvin: float, gain: float, threshold: float = 4500.0) -> float:
    """Make a cool Temperature prediction cooler.

    Applied to the returned Kelvin value. Tint and Shadows read the Kelvin
    baseline, which does not get this stretch.
    """
    if not gain:
        return float(kelvin)
    kelvin = float(kelvin)
    threshold = float(threshold)
    if kelvin >= threshold:
        return kelvin
    return kelvin - float(gain) * (threshold - kelvin)


def temperature_floor_adjustment(kelvin: float, threshold: float, gain: float) -> float:
    """Raise a very cool Temperature prediction toward a threshold.

    Applied after the cool stretch. Tint and Shadows read the Kelvin
    baseline, which does not get this pull.
    """
    if not gain:
        return float(kelvin)
    kelvin = float(kelvin)
    threshold = float(threshold)
    if kelvin >= threshold:
        return kelvin
    return kelvin + float(gain) * (threshold - kelvin)


def temperature_warm_adjustment(kelvin: float, threshold: float, gain: float) -> float:
    """Pull a warm Temperature prediction down toward a threshold.

    Applied after the cool stretch and the cold-tail pull. Tint and Shadows
    read the Kelvin baseline, which does not get this pull.
    """
    if not gain:
        return float(kelvin)
    kelvin = float(kelvin)
    threshold = float(threshold)
    if kelvin <= threshold:
        return kelvin
    return kelvin - float(gain) * (kelvin - threshold)


def temperature_body_adjustment(kelvin: float, threshold: float, gain: float) -> float:
    """Push a cool Temperature prediction further below a threshold.

    Applied after the cold-tail pull and the warm-tail pull. Tint and
    Shadows read the Kelvin baseline, which does not get this push.
    """
    if not gain:
        return float(kelvin)
    kelvin = float(kelvin)
    threshold = float(threshold)
    if kelvin >= threshold:
        return kelvin
    return kelvin - float(gain) * (threshold - kelvin)


def temperature_span_adjustment(kelvin: float, threshold: float, gain: float) -> float:
    """Stretch a warm Temperature prediction further above a threshold.

    Applied after the warm-tail pull. Tint and Shadows read the Kelvin
    baseline, which does not get this stretch.
    """
    if not gain:
        return float(kelvin)
    kelvin = float(kelvin)
    threshold = float(threshold)
    if kelvin <= threshold:
        return kelvin
    return kelvin + float(gain) * (kelvin - threshold)


def temperature_lift_adjustment(kelvin: float, threshold: float, gain: float) -> float:
    """Raise a cool Temperature prediction toward a threshold.

    Applied after the body push and the warm-body stretch. Tint and Shadows
    read the Kelvin baseline, which does not get this pull.
    """
    if not gain:
        return float(kelvin)
    kelvin = float(kelvin)
    threshold = float(threshold)
    if kelvin >= threshold:
        return kelvin
    return kelvin + float(gain) * (threshold - kelvin)


def temperature_iso_adjustment(
    kelvin: float,
    iso: float,
    pull: float,
    low: float = 400.0,
    high: float = 500.0,
) -> float:
    """Shift a returned Temperature value inside one ISO band.

    Applied after the cool-tail lift. Tint and Shadows read the Kelvin
    baseline, which does not get this offset.
    """
    if not pull:
        return float(kelvin)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(kelvin)
    return float(kelvin) + float(pull)


def temperature_clip_adjustment(kelvin: float, clip_hi: float, pull: float, threshold: float = 0.0) -> float:
    """Move a returned Temperature when highlight clip exceeds a cutoff.

    Applied after the ISO bands. Tint and Shadows read the Kelvin baseline,
    so they do not move.
    """
    if not pull:
        return float(kelvin)
    return float(kelvin) + float(pull) * max(float(clip_hi) - float(threshold), 0.0)


def temperature_iso_tail_adjustment(
    kelvin: float,
    iso: float,
    threshold: float,
    gain: float,
    low: float = 1250.0,
    high: float = 1600.0,
) -> float:
    """Stretch a Temperature prediction above a threshold inside one ISO band.

    Applied after the highlight-clip correction. Tint and Shadows read the
    Kelvin baseline, so they do not move.
    """
    if not gain:
        return float(kelvin)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(kelvin)
    kelvin = float(kelvin)
    threshold = float(threshold)
    if kelvin <= threshold:
        return kelvin
    return kelvin + float(gain) * (kelvin - threshold)


def temperature_iso_floor_adjustment(
    kelvin: float,
    iso: float,
    threshold: float,
    gain: float,
    low: float = 640.0,
    high: float = 800.0,
) -> float:
    """Raise a Temperature prediction below a threshold inside one ISO band.

    Applied after the ISO 1250 tail. Tint and Shadows read the Kelvin
    baseline, so they do not move.
    """
    if not gain:
        return float(kelvin)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(kelvin)
    kelvin = float(kelvin)
    threshold = float(threshold)
    if kelvin >= threshold:
        return kelvin
    return kelvin + float(gain) * (threshold - kelvin)


def temperature_iso_clip_adjustment(
    kelvin: float,
    iso: float,
    clip_lo: float,
    pull: float,
    threshold: float = 0.0,
    low: float = 1250.0,
    high: float = 1600.0,
) -> float:
    """Move Temperature when shadow clip exceeds a cutoff inside one ISO band.

    Applied after the ISO tails. Tint and Shadows read the Kelvin baseline,
    so they do not move.
    """
    if not pull:
        return float(kelvin)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(kelvin)
    return float(kelvin) + float(pull) * max(float(clip_lo) - float(threshold), 0.0)


def temperature_iso_hiclip_adjustment(
    kelvin: float,
    iso: float,
    clip_hi: float,
    pull: float,
    threshold: float = 0.0,
    low: float = 160.0,
    high: float = 200.0,
) -> float:
    """Move Temperature when highlight clip exceeds a cutoff inside one ISO band.

    Applied after the ISO floors. Tint and Shadows read the Kelvin baseline,
    so they do not move.
    """
    if not pull:
        return float(kelvin)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(kelvin)
    return float(kelvin) + float(pull) * max(float(clip_hi) - float(threshold), 0.0)


def temperature_iso_loclip_adjustment(
    kelvin: float,
    iso: float,
    clip_hi: float,
    pull: float,
    threshold: float = 0.0026351,
    low: float = 250.0,
    high: float = 320.0,
) -> float:
    """Move Temperature when highlight clip sits below a cutoff inside one ISO band.

    Applied after the ISO 160 highlight-clip pull. Tint and Shadows read the
    Kelvin baseline, so they do not move.
    """
    if not pull:
        return float(kelvin)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(kelvin)
    return float(kelvin) + float(pull) * max(float(threshold) - float(clip_hi), 0.0)


def contrast_low_adjustment(value: float, threshold: float, gain: float) -> float:
    """Raise a low Contrast prediction.

    Applied after the focal blend. Temperature reads the Contrast baseline
    and Shadows reads its own Contrast baseline, so neither moves.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value + float(gain) * (threshold - value)


def contrast_floor_adjustment(value: float, threshold: float, gain: float) -> float:
    """Raise a Contrast prediction that sits below a threshold.

    Applied after the high-tail stretch. Temperature and Shadows read
    baseline Contrast, so they do not move.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value + float(gain) * (threshold - value)


def contrast_cap_adjustment(value: float, threshold: float, gain: float) -> float:
    """Pull a Contrast prediction above a threshold back down.

    Applied after the floor pull. Temperature and Shadows read baseline
    Contrast, so they do not move.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value - float(gain) * (value - threshold)


def contrast_luma_adjustment(value: float, mean_luma: float, pull: float, threshold: float = 0.194) -> float:
    """Raise a returned Contrast value when mean luma sits below a cutoff.

    Applied after the crown pull. Temperature and Shadows read baseline
    Contrast, so they do not move.
    """
    if not pull:
        return float(value)
    return float(value) + float(pull) * max(float(threshold) - float(mean_luma), 0.0)


def contrast_iso_tail_adjustment(
    value: float,
    iso: float,
    threshold: float,
    gain: float,
    low: float = 160.0,
    high: float = 200.0,
) -> float:
    """Stretch a Contrast prediction above a threshold inside one ISO band.

    Applied after the low-luma pull. Temperature and Shadows read baseline
    Contrast, so they do not move.
    """
    if not gain:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value + float(gain) * (value - threshold)


def contrast_iso_clip_adjustment(
    value: float,
    iso: float,
    clip_hi: float,
    pull: float,
    threshold: float,
    low: float = 2000.0,
    high: float = 2500.0,
) -> float:
    """Move Contrast when highlight clip sits below a cutoff inside one ISO band.

    Applied after the ISO tail. Temperature and Shadows read baseline
    Contrast, so they do not move.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(threshold) - float(clip_hi), 0.0)


def contrast_iso_hiclip_adjustment(
    value: float,
    iso: float,
    clip_hi: float,
    pull: float,
    threshold: float = 0.0,
    low: float = 400.0,
    high: float = 500.0,
) -> float:
    """Move Contrast when highlight clip exceeds a cutoff inside one ISO band.

    Applied after the other Contrast pulls. Temperature and Shadows read
    baseline Contrast, so they do not move.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(clip_hi) - float(threshold), 0.0)


def contrast_iso_luma_adjustment(
    value: float,
    iso: float,
    mean_luma: float,
    pull: float,
    threshold: float,
    low: float = 2000.0,
    high: float = 2500.0,
) -> float:
    """Raise Contrast when mean luma sits below a cutoff inside one ISO band.

    Applied after the low-clip pull. Temperature and Shadows read baseline
    Contrast, so they do not move.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(threshold) - float(mean_luma), 0.0)


def contrast_iso_floor_adjustment(
    value: float,
    iso: float,
    threshold: float,
    gain: float,
    low: float = 100.0,
    high: float = 125.0,
) -> float:
    """Pull a Contrast prediction below a threshold inside one ISO band.

    Applied after the other Contrast pulls. Temperature and Shadows read
    baseline Contrast, so they do not move.
    """
    if not gain:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value + float(gain) * (threshold - value)


def contrast_clip_adjustment(value: float, clip_hi: float, pull: float, threshold: float = 0.008) -> float:
    """Raise a returned Contrast value when highlight clip exceeds a cutoff.

    Applied after the ISO bands. Temperature and Shadows read baseline
    Contrast, so they do not move.
    """
    if not pull:
        return float(value)
    return float(value) + float(pull) * max(float(clip_hi) - float(threshold), 0.0)


def contrast_band_adjustment(
    value: float,
    iso: float,
    pull: float,
    low: float = 640.0,
    high: float = 800.0,
) -> float:
    """Shift a returned Contrast value inside one ISO band.

    Applied after the cap pull. Temperature and Shadows read baseline
    Contrast, so they do not move.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull)


def contrast_tail_adjustment(value: float, threshold: float, gain: float) -> float:
    """Stretch a high Contrast prediction further above a threshold.

    Applied after the low-tail pull and the body pull. Temperature and
    Shadows read baseline Contrast, so they do not move.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value + float(gain) * (value - threshold)


def contrast_body_adjustment(value: float, threshold: float, gain: float) -> float:
    """Push a Contrast prediction that sits below a threshold further down.

    Applied after the low-tail pull. Temperature and Shadows read baseline
    Contrast, so they do not move.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value - float(gain) * (threshold - value)


def shadows_high_adjustment(value: float, threshold: float, gain: float) -> float:
    """Pull a high Shadows prediction down toward a threshold.

    Applied after the camera blend. Whites reads the Shadows baseline,
    which does not get this pull.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value - float(gain) * (value - threshold)


def shadows_tail_adjustment(value: float, threshold: float, gain: float) -> float:
    """Stretch a high Shadows prediction further above a threshold.

    Applied after the pull toward 29.75. Whites reads the Shadows baseline,
    which does not get this stretch.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value + float(gain) * (value - threshold)


def shadows_iso_tail_adjustment(
    value: float,
    iso: float,
    threshold: float,
    gain: float,
    low: float = 250.0,
    high: float = 320.0,
) -> float:
    """Pull a Shadows prediction above a threshold inside one ISO band.

    Applied after the other Shadows adjustments. Whites reads the Shadows
    baseline, which does not get this pull.
    """
    if not gain:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value + float(gain) * (value - threshold)


def shadows_iso_floor_adjustment(
    value: float,
    iso: float,
    threshold: float,
    gain: float,
    low: float = 2000.0,
    high: float = 2500.0,
) -> float:
    """Move a Shadows prediction below a threshold inside one ISO band.

    Applied after the other Shadows adjustments. Whites reads the Shadows
    baseline, which does not get this pull.
    """
    if not gain:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value + float(gain) * (threshold - value)


def shadows_iso_hiclip_adjustment(
    value: float,
    iso: float,
    clip_hi: float,
    pull: float,
    threshold: float = 0.0,
    low: float = 400.0,
    high: float = 500.0,
) -> float:
    """Move Shadows when highlight clip exceeds a cutoff inside one ISO band.

    Applied after the other Shadows adjustments. Whites reads the Shadows
    baseline, which does not get this pull.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull) * max(float(clip_hi) - float(threshold), 0.0)


def shadows_band_adjustment(
    value: float,
    iso: float,
    pull: float,
    low: float = 2500.0,
    high: float = 3200.0,
) -> float:
    """Shift a returned Shadows value inside one ISO band.

    Applied after the floor pull. Whites reads the Shadows baseline, which
    does not get this offset.
    """
    if not pull:
        return float(value)
    iso = float(iso)
    if iso < float(low) or iso >= float(high):
        return float(value)
    return float(value) + float(pull)


def shadows_floor_adjustment(value: float, threshold: float, gain: float) -> float:
    """Raise a low Shadows prediction toward a threshold.

    Applied after the mid pull. Whites reads the Shadows baseline, which
    does not get this pull.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value >= threshold:
        return value
    return value + float(gain) * (threshold - value)


def shadows_mid_adjustment(value: float, threshold: float, gain: float) -> float:
    """Pull a Shadows prediction above a threshold back down.

    Applied after the high-tail stretch. Whites reads the Shadows baseline,
    which does not get this pull.
    """
    if not gain:
        return float(value)
    value = float(value)
    threshold = float(threshold)
    if value <= threshold:
        return value
    return value - float(gain) * (value - threshold)


def slider_target(value: float, name: str, signals: dict, relative: bool, exposure_prior: dict | None = None) -> float:
    if relative and name in RELATIVE_SLIDERS:
        return float(value) - as_shot_reference(signals, name)
    if name == "Exposure2012":
        prior = exposure_prior_value(signals, exposure_prior)
        if prior is not None:
            return float(value) - prior
    return float(value)


def slider_absolute(value: float, name: str, signals: dict, relative: bool, exposure_prior: dict | None = None) -> float:
    if relative and name in RELATIVE_SLIDERS:
        return float(value) + as_shot_reference(signals, name)
    if name == "Exposure2012":
        prior = exposure_prior_value(signals, exposure_prior)
        if prior is not None:
            return float(value) + prior
    return float(value)


def synthetic_rows(n_groups: int = 16, per_group: int = 5, seed: int = 7) -> list[dict]:
    """Fixture catalog. About a quarter of the rows have sliders and no pixels."""
    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for group in range(n_groups):
        for index in range(per_group):
            pixels = not (index == per_group - 1 and group % 4 == 0)
            features = rng.normal(0, 1, size=16).astype(np.float32)
            features[0] = float(rng.uniform(0.15, 0.85))  # mean luma
            sharpness = float(rng.uniform(0.05, 1.0))
            blur = 1 if sharpness < 0.22 else 0
            if blur:
                sharpness = float(rng.uniform(0.0, 0.2))
            eyes_closed = 1 if rng.random() < 0.1 else 0
            duplicate = 1 if index == per_group - 1 and not blur else 0
            dinov2 = rng.normal(0, 1, size=384).tolist() if pixels else [0.0] * 384
            openclip = rng.normal(0, 1, size=512).tolist() if pixels else [0.0] * 512
            signals = {
                "blur": blur,
                "eyes_closed": eyes_closed,
                "duplicate": duplicate,
                "sharpness": sharpness,
                "exposure_bad": 1 if features[4] > 1.2 else 0,
                "pixels_available": pixels,
            }
            luma = float(features[0])
            sliders = {
                "Exposure2012": 0.35 + 0.9 * (0.5 - luma),
                "Temperature": 5200 + 800 * float(features[8]),
                "Tint": 8 + 6 * float(features[9]),
                "Contrast2012": 12 + 10 * float(features[15]),
                "Highlights2012": -20 + 15 * (luma - 0.5),
                "Shadows2012": 15 - 20 * (luma - 0.5),
                "Whites2012": 6 * float(features[2]),
                "Blacks2012": -8 * float(features[1]),
                "Vibrance": 10 + 8 * float(features[6]),
                "Saturation": 4 + 5 * float(features[6]),
            }
            relevance = 4
            if duplicate:
                relevance = 0
            elif blur:
                relevance = 0
            elif eyes_closed:
                relevance = 2
            elif sharpness < 0.45:
                relevance = 2
            rows.append(
                {
                    "group": group,
                    "features": pack_features(features, dinov2, openclip, signals),
                    "sliders": sliders,
                    "relevance": relevance,
                    "pixels_available": pixels,
                    "engine_features": features,
                    "signals": signals,
                }
            )
    return rows


def _base_curve_manifest() -> dict:
    from aos_engine.basecurve import base_curve_manifest

    return base_curve_manifest()


def train_models(
    dest: Path,
    rows: list[dict] | None = None,
    *,
    version: str | None = None,
    data_source: str | None = None,
    note: str | None = None,
    rounds: int | None = None,
    relative_wb: bool | None = None,
) -> dict:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    supplied = rows is not None
    rows = rows if rows is not None else synthetic_rows()
    if not rows:
        raise RuntimeError("Training needs at least one edit row.")
    slider_rows = [row for row in rows if row.get("sliders")]
    rank_rows = [row for row in rows if "relevance" in row]
    if not slider_rows:
        raise RuntimeError("Training needs at least one row with slider values.")
    if not rank_rows:
        rank_rows = slider_rows
    without_pixels = sum(1 for row in slider_rows if not row.get("pixels_available", True))
    source_hint = data_source or ("provided-rows" if supplied else "synthetic-fixture")
    if relative_wb is None:
        relative_wb = str(source_hint).startswith("personal-lightroom")
    boost_rounds = rounds if rounds is not None else (40 if source_hint in {None, "synthetic-fixture"} else 80)
    matrix = np.stack([row["features"] for row in slider_rows]).astype(np.float32)
    if matrix.shape[1] != FEATURE_WIDTH:
        raise RuntimeError(f"Feature width is {matrix.shape[1]}, expected {FEATURE_WIDTH}.")
    scene_fit = source_hint in ("personal-xmp", "personal-catalog") and len(slider_rows) >= 80
    if scene_fit:
        matrix = np.stack([personal_scene_features(row) for row in matrix])
        weights = personal_capture_weights(slider_rows)
        boost_rounds = max(boost_rounds, 80)
    exposure_prior = fit_exposure_prior(slider_rows) if str(source_hint).startswith("personal-lightroom") else None
    regressors = {}
    for name in KEY_SLIDERS:
        labels = np.array(
            [
                slider_target(
                    float(row["sliders"][name]),
                    name,
                    _signal_for_target(row),
                    relative_wb,
                    exposure_prior if name == "Exposure2012" else None,
                )
                for row in slider_rows
            ],
            dtype=np.float32,
        )
        fit_matrix = matrix
        dataset_kwargs = {}
        if source_hint in ("personal-xmp", "personal-catalog"):
            # A missing XMP value is not an instruction to move a slider to zero.
            measured = np.array([name in r.get("measured", r["sliders"]) for r in slider_rows])
            if measured.any():
                fit_matrix, labels = matrix[measured], labels[measured]
                if scene_fit:
                    dataset_kwargs["weight"] = weights[measured]
            else:
                # With no evidence use the established default, never infer it
                # from unrelated features such as the camera or capture hour.
                labels[:] = np.median(labels)
        # Pixel rows are ~74 of 1,914. Exposure already needed the extra weight
        # so the luma residual is not ignored. Contrast gets the same weight:
        # without it the full refit sits on shutter/shoot and the two sample_shoot
        # frames (and sample_portrait's 66/71) collapse toward the no-pixel mean.
        if exposure_prior and name in {"Exposure2012", "Contrast2012"}:
            dataset_kwargs["weight"] = np.array(
                [4.0 if row.get("pixels_available") else 1.0 for row in slider_rows],
                dtype=np.float32,
            )
        booster = lgb.train(
            {
                "objective": "huber",
                "alpha": HUBER_ALPHA[name],
                "learning_rate": 0.08,
                "num_leaves": 15,
                "min_data_in_leaf": max(8, min(40, len(labels)//80)) if scene_fit else 4,
                "verbosity": -1,
            },
            lgb.Dataset(fit_matrix, label=labels, **dataset_kwargs),
            num_boost_round=boost_rounds,
        )
        path = dest / f"{name}.txt"
        booster.save_model(str(path))
        regressors[name] = str(path.name)

    ranker = fit_ranker(rank_rows, rounds=boost_rounds)
    ranker.save_model(str(dest / "cull_lambdarank.txt"))
    source = source_hint
    manifest = {
        "version": version or (BRAIN_VERSION if source == "synthetic-fixture" else REAL_BRAIN_VERSION),
        "data_source": source,
        "note": note
        or (
            "Fit on fixture rows, not on the photographer's catalogs. Every row trains the sliders, including rows with no pixels."
            if source == "synthetic-fixture"
            else "Fit on the rows passed to train_models. Pairing was not a gate."
        ),
        **({"personal_scene_sliders": list(KEY_SLIDERS)} if scene_fit else {}),
        "relative_wb": bool(relative_wb),
        "relative_wb_sliders": list(RELATIVE_SLIDERS) if relative_wb else [],
        "exposure_prior": exposure_prior,
        "rows_total": len(rows),
        "rows_used_for_sliders": len(slider_rows),
        "rows_used_for_cull": len(rank_rows),
        "rows_without_pixels": without_pixels,
        "pairing_gate": False,
        "feature_width": FEATURE_WIDTH,
        "rounds": boost_rounds,
        "sliders": regressors,
        "cull": "cull_lambdarank.txt",
        "objective_sliders": "huber",
        "huber_alpha": HUBER_ALPHA,
        "objective_cull": "lambdarank",
        "embeddings": {"dinov2": 384, "openclip": 512},
        "core_llm": False,
        "base_curve": _base_curve_manifest(),
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _signal_for_target(row: dict) -> dict:
    signals = signal_source(row)
    raw_features = row.get("engine_features")
    features = np.asarray([] if raw_features is None else raw_features, dtype=np.float32).reshape(-1)
    if features.size:
        signals["mean_luma"] = float(features[0])
    signals["pixels_available"] = bool(row.get("pixels_available", signals.get("pixels_available")))
    return signals


def signals_from_frame(frame: dict, embedding: dict | None = None, catalog: str | None = None) -> dict:
    """The same signal dict training and prediction both pass to pack_features."""
    pixels = (embedding or {}).get("pixels_available", bool(frame.get("preview_path")))
    temp = frame.get("as_shot_temp")
    known = frame.get("as_shot_known")
    if known is None:
        known = 1 if temp else 0
    shoot = catalog if catalog is not None else (frame.get("catalog") or frame.get("shoot") or "")
    from aos_engine.faces import blink_signals

    packed = {
        "blur": frame.get("blur") or 0,
        "eyes_closed": 1 if frame.get("eyes") == "closed" else 0,
        "duplicate": 1 if frame.get("duplicate_of") else 0,
        "sharpness": min(1.0, float(frame.get("focus") or 0) / 80.0),
        "exposure_bad": 1 if frame.get("exposure_badge") in {"overexposed", "underexposed"} else 0,
        "pixels_available": pixels,
        "iso": frame.get("iso") or 0,
        "aperture": frame.get("aperture") or 0,
        "shutter": frame.get("shutter") or "",
        "focal": frame.get("focal") or 0,
        "camera": frame.get("camera") or "",
        "captured_at": frame.get("captured_at") or "",
        "catalog": shoot,
        "as_shot_temp": float(temp) if temp else 5500.0,
        "as_shot_tint": float(frame.get("as_shot_tint") or 0),
        "as_shot_known": int(known),
        "mean_luma": frame.get("mean_luma") or 0,
        "clip_hi": float(frame.get("clip_hi") or 0.0),
        "clip_lo": float(frame.get("clip_lo") or 0.0),
        "dup_cluster_size": frame.get("dup_cluster_size") or 0,
        "dup_loser": frame.get("dup_loser") or 0,
        "dino_nn": frame.get("dino_nn") or 0,
    }
    # Packed eyes_closed stays the binary alias. These four fields are not
    # part of the 76-wide slider vector.
    packed.update(blink_signals(frame))
    return packed


def fit_ranker(rows: list[dict], rounds: int = 80) -> lgb.Booster:
    """LambdaRank on rows that already carry a relevance grade and a feature vector."""
    ordered = sorted(
        [row for row in rows if "relevance" in row and row.get("features") is not None],
        key=lambda row: str(row.get("group") or ""),
    )
    if len(ordered) < 8:
        raise RuntimeError("Cull training needs at least 8 graded rows.")
    rank_x = np.stack([row["features"] for row in ordered]).astype(np.float32)
    relevance = np.array([int(row["relevance"]) for row in ordered], dtype=np.int32)
    groups: list[int] = []
    current = ordered[0]["group"]
    count = 0
    for row in ordered:
        if row["group"] != current:
            groups.append(count)
            current = row["group"]
            count = 0
        count += 1
    groups.append(count)
    return lgb.train(
        {
            "objective": "lambdarank",
            "metric": "ndcg",
            "learning_rate": 0.08,
            "num_leaves": 15,
            "min_data_in_leaf": 2,
            "verbosity": -1,
            "label_gain": ",".join(str(i) for i in range(5)),
        },
        lgb.Dataset(rank_x, label=relevance, group=groups),
        num_boost_round=rounds,
    )


def load_booster(path: Path) -> lgb.Booster:
    return lgb.Booster(model_file=str(path))
