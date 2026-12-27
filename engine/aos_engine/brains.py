"""Loaded LightGBM cull ranker and per-slider regressors."""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np

from aos_engine.features import BASE_RENDER_STATS
from aos_engine.train import (
    KEY_SLIDERS,
    BRAIN_VERSION,
    load_booster,
    pack_features,
    personal_scene_features,
    slider_absolute,
    temperature_mired_absolute,
    highlights_highkey_adjustment,
    highlights_luma_adjustment,
    highlights_iso_luma_adjustment,
    highlights_entry_luma_adjustment,
    highlights_iso_clip_adjustment,
    highlights_low_adjustment,
    highlights_high_adjustment,
    highlights_span_adjustment,
    highlights_floor_adjustment,
    highlights_band_adjustment,
    exposure_band_adjustment,
    exposure_iso_luma_adjustment,
    tint_highiso_adjustment,
    tint_scale_adjustment,
    tint_band_adjustment,
    tint_iso_luma_adjustment,
    tint_iso_tail_adjustment,
    blacks_iso_adjustment,
    blacks_low_adjustment,
    blacks_luma_adjustment,
    blacks_band_adjustment,
    temperature_cool_adjustment,
    temperature_floor_adjustment,
    temperature_warm_adjustment,
    temperature_body_adjustment,
    temperature_span_adjustment,
    temperature_lift_adjustment,
    temperature_iso_adjustment,
    temperature_clip_adjustment,
    temperature_iso_tail_adjustment,
    temperature_iso_floor_adjustment,
    temperature_iso_clip_adjustment,
    temperature_iso_hiclip_adjustment,
    temperature_iso_loclip_adjustment,
    contrast_low_adjustment,
    contrast_body_adjustment,
    contrast_tail_adjustment,
    contrast_floor_adjustment,
    contrast_cap_adjustment,
    contrast_clip_adjustment,
    contrast_luma_adjustment,
    contrast_iso_tail_adjustment,
    contrast_iso_clip_adjustment,
    contrast_iso_hiclip_adjustment,
    contrast_iso_luma_adjustment,
    contrast_iso_floor_adjustment,
    contrast_band_adjustment,
    shadows_high_adjustment,
    shadows_tail_adjustment,
    shadows_mid_adjustment,
    shadows_floor_adjustment,
    shadows_luma_adjustment,
    shadows_band_adjustment,
    shadows_iso_tail_adjustment,
    shadows_iso_floor_adjustment,
    shadows_iso_hiclip_adjustment,
    train_models,
)


def _hist_percentile(hist: np.ndarray, q: float) -> np.ndarray:
    """Interpolate a luma percentile from the 8-bin base-render histogram."""
    hist = np.asarray(hist, dtype=np.float64)
    total = hist.sum(axis=1)
    present = total > 0
    safe = np.divide(hist, np.maximum(total[:, None], 1e-12))
    cdf = np.cumsum(safe, axis=1)
    idx = np.argmax(cdf >= q, axis=1)
    rows = np.arange(hist.shape[0])
    cdf_hi = cdf[rows, idx]
    cdf_lo = np.where(idx == 0, 0.0, cdf[rows, idx - 1])
    frac = np.clip((q - cdf_lo) / np.maximum(cdf_hi - cdf_lo, 1e-12), 0.0, 1.0)
    edges = np.linspace(0.0, 1.0, 9)
    value = edges[idx] + frac * (edges[idx + 1] - edges[idx])
    return np.where(present, value, 0.0).astype(np.float32)


def _base_stats(row: np.ndarray, signals: dict | None) -> np.ndarray:
    raw = None if not signals else signals.get("base_stats")
    extra = np.zeros(BASE_RENDER_STATS, dtype=np.float32) if raw is None else np.asarray(raw, dtype=np.float32).reshape(-1)
    if extra.size != BASE_RENDER_STATS:
        return np.zeros(BASE_RENDER_STATS, dtype=np.float32)
    return extra


def _flat_iso(row: np.ndarray) -> np.ndarray:
    """(1 - saturation) * log ISO, and that value times the red/green cast.

    Saturation, red/green, and log ISO already sit in the packed vector.
    The product is what separates flat high-ISO frames.
    """
    sat = float(row[6]) if row.size > 11 else 0.0
    rg = float(row[8]) if row.size > 11 else 0.0
    log_iso = float(row[11]) if row.size > 11 else 0.0
    flat = (1.0 - sat) * log_iso
    return np.array([flat, (rg - 1.0) * flat], dtype=np.float32)


_CAMERA_BLEND = {
    "Highlights2012": ("highlights_camera_alpha", "highlights_camera_means"),
    "Shadows2012": ("shadows_camera_alpha", "shadows_camera_means"),
    "Blacks2012": ("blacks_camera_alpha", "blacks_camera_means"),
    "Contrast2012": ("contrast_camera_alpha", "contrast_camera_means"),
    "Exposure2012": ("exposure_camera_alpha", "exposure_camera_means"),
}


def _blend_group_key(signals: dict | None, group: str) -> str:
    """Match slider_cycle._group_key. ISO cuts are 400 and 1600."""
    payload = signals or {}
    camera = str(payload.get("camera") or "")
    if group == "camera":
        return camera
    focal = str(int(round(float(payload.get("focal") or 0))))
    if group == "focal":
        return focal
    if group == "camera_focal":
        return f"{camera}|{focal}"
    if group == "camera_iso":
        iso = float(payload.get("iso") or 0)
        bucket = "0" if iso < 400.0 else "1" if iso < 1600.0 else "2"
        return f"{camera}|{bucket}"
    return camera


def _blend_camera_prediction(manifest: dict, name: str, value: float, signals: dict | None) -> float:
    """Pull one returned slider toward a training-label mean.

    A missing group leaves the booster output unchanged. Chain inputs are
    blended separately, only when that head's own prediction is returned.
    `blends` overrides the older per-slider camera fields for that slider.
    """
    spec = (manifest.get("blends") or {}).get(name)
    if spec:
        alpha = spec.get("alpha")
        means = spec.get("means") or {}
        key = _blend_group_key(signals, str(spec.get("group") or "camera"))
        if not alpha or key not in means:
            return value
        return (1.0 - float(alpha)) * float(value) + float(alpha) * float(means[key])
    keys = _CAMERA_BLEND.get(name)
    if not keys:
        return value
    alpha = manifest.get(keys[0])
    means = manifest.get(keys[1]) or {}
    cam = str((signals or {}).get("camera") or "")
    if not alpha or cam not in means:
        return value
    return (1.0 - float(alpha)) * float(value) + float(alpha) * float(means[cam])


def slider_matrix(packed: np.ndarray, signals: dict | None, width: int, slider: str | None = None) -> np.ndarray:
    """Match one booster's width. Sliders can differ.

    76 is the packed vector. 78 is that vector plus the flat high-ISO pair,
    used by Tint. 79 is that same Tint vector plus the absolute Temperature
    prediction. 80 is that Tint vector plus (red/green - 1) times mean luma,
    then the absolute Temperature prediction. Inference predicts Temperature
    before Tint.
    110 appends the 34 neutral base-render stats.
    111 is three layouts. Blacks appends (red/green - 1) times the shadow-clip
    fraction. Temperature appends the absolute Contrast prediction.
    Any other slider appends the absolute Exposure prediction.
    112 is four layouts. Exposure and Contrast use the flat high-ISO pair.
    Whites and Shadows use predicted Exposure and predicted Highlights.
    One Temperature head uses predicted Contrast and predicted Shadows.
    The shipped Temperature head uses (red/green - 1) times mean luma, then
    predicted Contrast. The manifest field temperature_tail selects that
    tail. When temperature_contrast is baseline, that Contrast column is the
    head that does not read Exposure, and inference predicts that head before
    Temperature. Otherwise inference predicts the Contrast slider before
    Temperature, and Shadows before the older wider head. 113 is three layouts.
    Highlights uses those stats, then the flat high-ISO pair, then the absolute
    Exposure prediction. Contrast uses that same tail when it reads Exposure.
    Whites uses those stats, then predicted Exposure, predicted Highlights,
    and predicted Shadows.     114 is three layouts. The shipped Contrast head
    uses the flat pair, then highlight clip times mean luma, then predicted
    Exposure. Shadows uses those stats, the flat pair, then predicted Exposure, then predicted
    Highlights. Whites uses those stats, then predicted Exposure, predicted
    Highlights, predicted Shadows, and predicted Tint. When whites_shadows is
    baseline, that Shadows column is the head that does not read the
    Exposure-aware Contrast slider. 115 is Shadows with
    those stats, the flat pair, predicted Exposure, predicted Highlights, and
    predicted Contrast. 116 is that Shadows tail plus the absolute Temperature
    prediction. 117 is that same Shadows tail with (red/green - 1) times mean
    luma after the flat pair and before the four predictions. When
    shadows_contrast is baseline, that Contrast column is the head that does
    not read Exposure. When shadows_contrast_held is held, that Contrast
    column is the Exposure-aware head from before a Contrast loss change.
    The slider name chooses.
    A width-only read would feed Whites the wrong tail.
    """
    row = np.asarray(packed, dtype=np.float32).reshape(-1)
    if width == row.size:
        return row.reshape(1, -1)
    if width == row.size + 2 and slider == "Tint":
        return np.concatenate([row, _flat_iso(row)]).reshape(1, -1)
    if width == row.size + 3 and slider == "Tint":
        temp_key = "predicted_temperature"
        if signals and signals.get("tint_temperature") == "baseline":
            temp_key = "predicted_temperature_baseline"
        if not signals or signals.get(temp_key) is None:
            raise RuntimeError("Tint needs the predicted Temperature value.")
        temperature = np.array([float(signals[temp_key])], dtype=np.float32)
        return np.concatenate([row, _flat_iso(row), temperature]).reshape(1, -1)
    if width == row.size + 4 and slider == "Tint":
        temp_key = "predicted_temperature"
        if signals and signals.get("tint_temperature") == "baseline":
            temp_key = "predicted_temperature_baseline"
        if not signals or signals.get(temp_key) is None:
            raise RuntimeError("Tint needs the predicted Temperature value.")
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        product = np.array([(rg - 1.0) * luma], dtype=np.float32)
        temperature = np.array([float(signals[temp_key])], dtype=np.float32)
        return np.concatenate([row, _flat_iso(row), product, temperature]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS:
        return np.concatenate([row, _base_stats(row, signals)]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 1 and slider == "Blacks2012":
        # (red/green - 1) times the shadow-clip fraction. Not predicted Exposure.
        rg = float(row[8]) if row.size > 8 else 0.0
        clip = float(row[5]) if row.size > 5 else 0.0
        product = np.array([(rg - 1.0) * clip], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), product]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 2 and slider == "Blacks2012":
        if not signals or signals.get("predicted_exposure") is None:
            raise RuntimeError("Blacks needs the predicted Exposure value.")
        rg = float(row[8]) if row.size > 8 else 0.0
        clip = float(row[5]) if row.size > 5 else 0.0
        tail = np.array([(rg - 1.0) * clip, float(signals["predicted_exposure"])], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 1 and slider == "Temperature":
        if not signals or signals.get("predicted_contrast") is None:
            raise RuntimeError("Temperature needs the predicted Contrast value.")
        contrast = np.array([float(signals["predicted_contrast"])], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), contrast]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 1:
        if not signals or signals.get("predicted_exposure") is None:
            raise RuntimeError("This slider needs the predicted Exposure value.")
        exposure = np.array([float(signals["predicted_exposure"])], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), exposure]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 2 and slider in {"Whites2012", "Shadows2012"}:
        if not signals or signals.get("predicted_exposure") is None or signals.get("predicted_highlights") is None:
            raise RuntimeError("This slider needs the predicted Exposure and Highlights values.")
        tail = np.array(
            [float(signals["predicted_exposure"]), float(signals["predicted_highlights"])],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 2
        and slider == "Temperature"
        and signals
        and signals.get("temperature_tail") == "cast_luma"
    ):
        contrast_key = "predicted_contrast"
        if signals.get("temperature_contrast") == "baseline":
            contrast_key = "predicted_contrast_baseline"
        if signals.get(contrast_key) is None:
            raise RuntimeError("Temperature needs the predicted Contrast value.")
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        tail = np.array([(rg - 1.0) * luma, float(signals[contrast_key])], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 3
        and slider == "Temperature"
        and signals
        and signals.get("temperature_tail") == "cast_luma"
        and signals.get("temperature_log_luma")
    ):
        contrast_key = "predicted_contrast"
        if signals.get("temperature_contrast") == "baseline":
            contrast_key = "predicted_contrast_baseline"
        if signals.get(contrast_key) is None:
            raise RuntimeError("Temperature needs the predicted Contrast value.")
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        log_luma = float(np.log(max(rg, 1.0e-3)) * luma)
        tail = np.array([(rg - 1.0) * luma, float(signals[contrast_key]), log_luma], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 4
        and slider == "Temperature"
        and signals
        and signals.get("temperature_tail") == "cast_luma"
        and signals.get("temperature_log_luma")
    ):
        if signals.get("predicted_contrast_baseline") is None or signals.get("predicted_contrast") is None:
            raise RuntimeError("Temperature needs the baseline Contrast head and the scored Contrast prediction.")
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        log_luma = float(np.log(max(rg, 1.0e-3)) * luma)
        tail = np.array(
            [
                (rg - 1.0) * luma,
                float(signals["predicted_contrast_baseline"]),
                log_luma,
                float(signals["predicted_contrast"]),
            ],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 3
        and slider == "Temperature"
        and signals
        and signals.get("temperature_tail") == "cast_luma"
    ):
        contrast_key = "predicted_contrast"
        if signals.get("temperature_contrast") == "baseline":
            contrast_key = "predicted_contrast_baseline"
        if signals.get(contrast_key) is None or signals.get("predicted_tint") is None:
            raise RuntimeError("Temperature needs the predicted Contrast and Tint values.")
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        tail = np.array(
            [(rg - 1.0) * luma, float(signals[contrast_key]), float(signals["predicted_tint"])],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 2 and slider == "Temperature":
        if not signals or signals.get("predicted_contrast") is None or signals.get("predicted_shadows") is None:
            raise RuntimeError("Temperature needs the predicted Contrast and Shadows values.")
        tail = np.array(
            [float(signals["predicted_contrast"]), float(signals["predicted_shadows"])],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 4 and slider == "Shadows2012":
        if not signals or signals.get("predicted_exposure") is None or signals.get("predicted_highlights") is None:
            raise RuntimeError("Shadows needs the predicted Exposure and Highlights values.")
        tail = np.array(
            [float(signals["predicted_exposure"]), float(signals["predicted_highlights"])],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 5 and slider == "Shadows2012":
        if (
            not signals
            or signals.get("predicted_exposure") is None
            or signals.get("predicted_highlights") is None
            or signals.get("predicted_contrast") is None
        ):
            raise RuntimeError("Shadows needs the predicted Exposure, Highlights, and Contrast values.")
        tail = np.array(
            [
                float(signals["predicted_exposure"]),
                float(signals["predicted_highlights"]),
                float(signals["predicted_contrast"]),
            ],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 6 and slider == "Shadows2012":
        if (
            not signals
            or signals.get("predicted_exposure") is None
            or signals.get("predicted_highlights") is None
            or signals.get("predicted_contrast") is None
            or signals.get("predicted_temperature") is None
        ):
            raise RuntimeError("Shadows needs the predicted Exposure, Highlights, Contrast, and Temperature values.")
        tail = np.array(
            [
                float(signals["predicted_exposure"]),
                float(signals["predicted_highlights"]),
                float(signals["predicted_contrast"]),
                float(signals["predicted_temperature"]),
            ],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 7 and slider == "Shadows2012":
        highlights_key = "predicted_highlights"
        if signals and signals.get("shadows_highlights") == "baseline":
            highlights_key = "predicted_highlights_baseline"
        if not signals or signals.get("predicted_exposure") is None or signals.get(highlights_key) is None:
            raise RuntimeError("Shadows needs the predicted Exposure and Highlights values.")
        contrast_key = "predicted_contrast"
        if signals.get("shadows_contrast") == "baseline":
            contrast_key = "predicted_contrast_baseline"
        elif signals.get("shadows_contrast_held") == "held":
            contrast_key = "predicted_contrast_held"
        if signals.get(contrast_key) is None:
            raise RuntimeError("Shadows needs the predicted Contrast value.")
        temp_key = "predicted_temperature"
        if signals.get("shadows_contrast") == "baseline" and signals.get("shadows_baseline_temperature") == "baseline":
            temp_key = "predicted_temperature_baseline"
        elif signals.get("shadows_temperature") == "baseline" and signals.get("shadows_contrast") != "baseline":
            temp_key = "predicted_temperature_baseline"
        if signals.get(temp_key) is None:
            raise RuntimeError("Shadows needs the predicted Temperature value.")
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        product = np.array([(rg - 1.0) * luma], dtype=np.float32)
        tail = np.array(
            [
                float(signals["predicted_exposure"]),
                float(signals[highlights_key]),
                float(signals[contrast_key]),
                float(signals[temp_key]),
            ],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), product, tail]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 8
        and slider == "Shadows2012"
        and signals
        and signals.get("tone_spread") == "p50_p01"
    ):
        highlights_key = "predicted_highlights"
        if signals.get("shadows_highlights") == "baseline":
            highlights_key = "predicted_highlights_baseline"
        if signals.get("predicted_exposure") is None or signals.get(highlights_key) is None:
            raise RuntimeError("Shadows needs the predicted Exposure and Highlights values.")
        contrast_key = "predicted_contrast"
        if signals.get("shadows_contrast") == "baseline":
            contrast_key = "predicted_contrast_baseline"
        elif signals.get("shadows_contrast_held") == "held":
            contrast_key = "predicted_contrast_held"
        if signals.get(contrast_key) is None:
            raise RuntimeError("Shadows needs the predicted Contrast value.")
        temp_key = "predicted_temperature"
        if signals.get("shadows_contrast") == "baseline" and signals.get("shadows_baseline_temperature") == "baseline":
            temp_key = "predicted_temperature_baseline"
        elif signals.get("shadows_temperature") == "baseline" and signals.get("shadows_contrast") != "baseline":
            temp_key = "predicted_temperature_baseline"
        if signals.get(temp_key) is None:
            raise RuntimeError("Shadows needs the predicted Temperature value.")
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        product = np.array([(rg - 1.0) * luma], dtype=np.float32)
        tail = np.array(
            [
                float(signals["predicted_exposure"]),
                float(signals[highlights_key]),
                float(signals[contrast_key]),
                float(signals[temp_key]),
            ],
            dtype=np.float32,
        )
        stats = _base_stats(row, signals)
        hist = np.asarray(stats[:8], dtype=np.float64).reshape(1, -1)
        spread = np.array([float(_hist_percentile(hist, 0.50)[0] - _hist_percentile(hist, 0.01)[0])], dtype=np.float32)
        return np.concatenate([row, stats, _flat_iso(row), product, tail, spread]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 3 and slider == "Whites2012":
        shadows_key = "predicted_shadows"
        if signals and signals.get("whites_shadows") == "baseline":
            shadows_key = "predicted_shadows_baseline"
        if (
            not signals
            or signals.get("predicted_exposure") is None
            or signals.get("predicted_highlights") is None
            or signals.get(shadows_key) is None
        ):
            raise RuntimeError("Whites needs the predicted Exposure, Highlights, and Shadows values.")
        tail = np.array(
            [
                float(signals["predicted_exposure"]),
                float(signals["predicted_highlights"]),
                float(signals[shadows_key]),
            ],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 4 and slider == "Whites2012":
        shadows_key = "predicted_shadows"
        if signals and signals.get("whites_shadows") == "baseline":
            shadows_key = "predicted_shadows_baseline"
        tint_key = "predicted_tint"
        if signals and signals.get("whites_tint") == "baseline":
            tint_key = "predicted_tint_baseline"
        if (
            not signals
            or signals.get("predicted_exposure") is None
            or signals.get("predicted_highlights") is None
            or signals.get(shadows_key) is None
            or signals.get(tint_key) is None
        ):
            raise RuntimeError("Whites needs the predicted Exposure, Highlights, Shadows, and Tint values.")
        tail = np.array(
            [
                float(signals["predicted_exposure"]),
                float(signals["predicted_highlights"]),
                float(signals[shadows_key]),
                float(signals[tint_key]),
            ],
            dtype=np.float32,
        )
        return np.concatenate([row, _base_stats(row, signals), tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 3 and slider == "Highlights2012":
        if not signals or signals.get("predicted_exposure") is None:
            raise RuntimeError("Highlights needs the predicted Exposure value.")
        exposure = np.array([float(signals["predicted_exposure"])], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), exposure]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 4 and slider == "Highlights2012":
        if not signals or signals.get("predicted_exposure") is None:
            raise RuntimeError("Highlights needs the predicted Exposure value.")
        stats = _base_stats(row, signals)
        luma = float(signals.get("mean_luma") or 0.0)
        product = np.array([float(stats[19]) * luma], dtype=np.float32)
        exposure = np.array([float(signals["predicted_exposure"])], dtype=np.float32)
        return np.concatenate([row, stats, _flat_iso(row), product, exposure]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 5
        and slider == "Highlights2012"
        and signals
        and signals.get("highlights_log_luma")
    ):
        exposure_key = "predicted_exposure"
        if signals.get("highlights_exposure") == "scored":
            exposure_key = "predicted_exposure_scored"
        if signals.get(exposure_key) is None:
            raise RuntimeError("Highlights needs the predicted Exposure value.")
        stats = _base_stats(row, signals)
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        product = np.array([float(stats[19]) * luma], dtype=np.float32)
        exposure = np.array([float(signals[exposure_key])], dtype=np.float32)
        log_luma = np.array([float(np.log(max(rg, 1.0e-3)) * luma)], dtype=np.float32)
        return np.concatenate([row, stats, _flat_iso(row), product, exposure, log_luma]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 6
        and slider == "Highlights2012"
        and signals
        and signals.get("highlights_spread") == "p90_p10"
    ):
        exposure_key = "predicted_exposure"
        if signals.get("highlights_exposure") == "scored":
            exposure_key = "predicted_exposure_scored"
        if signals.get(exposure_key) is None:
            raise RuntimeError("Highlights needs the predicted Exposure value.")
        stats = _base_stats(row, signals)
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        product = np.array([float(stats[19]) * luma], dtype=np.float32)
        exposure = np.array([float(signals[exposure_key])], dtype=np.float32)
        log_luma = np.array([float(np.log(max(rg, 1.0e-3)) * luma)], dtype=np.float32)
        hist = np.asarray(stats[:8], dtype=np.float64).reshape(1, -1)
        spread = np.array([float(_hist_percentile(hist, 0.90)[0] - _hist_percentile(hist, 0.10)[0])], dtype=np.float32)
        return np.concatenate([row, stats, _flat_iso(row), product, exposure, log_luma, spread]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 5 and slider == "Highlights2012":
        if (
            not signals
            or signals.get("predicted_exposure") is None
            or signals.get("predicted_contrast") is None
        ):
            raise RuntimeError("Highlights needs the predicted Exposure and Contrast values.")
        stats = _base_stats(row, signals)
        luma = float(signals.get("mean_luma") or 0.0)
        product = np.array([float(stats[19]) * luma], dtype=np.float32)
        tail = np.array(
            [float(signals["predicted_exposure"]), float(signals["predicted_contrast"])],
            dtype=np.float32,
        )
        return np.concatenate([row, stats, _flat_iso(row), product, tail]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 3 and slider == "Contrast2012":
        if not signals or signals.get("predicted_exposure") is None:
            raise RuntimeError("Contrast needs the predicted Exposure value.")
        exposure = np.array([float(signals["predicted_exposure"])], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), exposure]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 4 and slider == "Contrast2012":
        if not signals or signals.get("predicted_exposure") is None:
            raise RuntimeError("Contrast needs the predicted Exposure value.")
        luma = float(signals.get("mean_luma") or 0.0)
        clip = float(row[4]) if row.size > 4 else 0.0
        product = np.array([clip * luma], dtype=np.float32)
        exposure = np.array([float(signals["predicted_exposure"])], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), product, exposure]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 5 and slider == "Contrast2012":
        if not signals or signals.get("predicted_exposure") is None:
            raise RuntimeError("Contrast needs the predicted Exposure value.")
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        clip = float(row[4]) if row.size > 4 else 0.0
        product = np.array([clip * luma], dtype=np.float32)
        exposure = np.array([float(signals["predicted_exposure"])], dtype=np.float32)
        log_luma = np.array([float(np.log(max(rg, 1.0e-3)) * luma)], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), product, exposure, log_luma]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 6
        and slider == "Contrast2012"
        and signals
        and signals.get("tone_spread") == "p50_p01"
    ):
        if signals.get("predicted_exposure") is None:
            raise RuntimeError("Contrast needs the predicted Exposure value.")
        stats = _base_stats(row, signals)
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        clip = float(row[4]) if row.size > 4 else 0.0
        product = np.array([clip * luma], dtype=np.float32)
        exposure = np.array([float(signals["predicted_exposure"])], dtype=np.float32)
        log_luma = np.array([float(np.log(max(rg, 1.0e-3)) * luma)], dtype=np.float32)
        hist = np.asarray(stats[:8], dtype=np.float64).reshape(1, -1)
        spread = np.array([float(_hist_percentile(hist, 0.50)[0] - _hist_percentile(hist, 0.01)[0])], dtype=np.float32)
        return np.concatenate([row, stats, _flat_iso(row), product, exposure, log_luma, spread]).reshape(1, -1)
    if (
        width == row.size + BASE_RENDER_STATS + 7
        and slider == "Contrast2012"
        and signals
        and signals.get("tone_spread") == "p50_p01"
    ):
        if signals.get("predicted_exposure") is None:
            raise RuntimeError("Contrast needs the predicted Exposure value.")
        if signals.get("predicted_temperature_baseline") is None:
            raise RuntimeError("Contrast needs the Kelvin Temperature prediction.")
        stats = _base_stats(row, signals)
        luma = float(signals.get("mean_luma") or 0.0)
        rg = float(row[8]) if row.size > 8 else 0.0
        clip = float(row[4]) if row.size > 4 else 0.0
        product = np.array([clip * luma], dtype=np.float32)
        exposure = np.array([float(signals["predicted_exposure"])], dtype=np.float32)
        log_luma = np.array([float(np.log(max(rg, 1.0e-3)) * luma)], dtype=np.float32)
        hist = np.asarray(stats[:8], dtype=np.float64).reshape(1, -1)
        spread = np.array([float(_hist_percentile(hist, 0.50)[0] - _hist_percentile(hist, 0.01)[0])], dtype=np.float32)
        temperature = np.array([float(signals["predicted_temperature_baseline"])], dtype=np.float32)
        return np.concatenate(
            [row, stats, _flat_iso(row), product, exposure, log_luma, spread, temperature]
        ).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 3 and slider == "Exposure2012":
        luma = float(signals.get("mean_luma") or 0.0) if signals else 0.0
        clip = float(row[4]) if row.size > 4 else 0.0
        product = np.array([clip * luma], dtype=np.float32)
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row), product]).reshape(1, -1)
    if width == row.size + BASE_RENDER_STATS + 2:
        return np.concatenate([row, _base_stats(row, signals), _flat_iso(row)]).reshape(1, -1)
    raise RuntimeError(f"Slider booster expects {width} features, packed vector is {row.size}.")


def shipped_brain_dir() -> Path:
    """Catalog head shipped with the engine. Sibling of the aos_engine package."""
    return Path(__file__).resolve().parents[1] / "models" / "brains"


def _manifest_of(path: Path) -> dict | None:
    file = path / "manifest.json"
    if not file.is_file():
        return None
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _same_dir(left: Path, right: Path) -> bool:
    try:
        return left.resolve() == right.resolve()
    except OSError:
        return False


def _is_synthetic(manifest: dict) -> bool:
    return manifest.get("data_source") == "synthetic-fixture" or manifest.get("version") == BRAIN_VERSION


def resolve_brain_dir(root: Path) -> Path:
    """Where prediction reads a brain.

    ``AOS_BRAIN_DIR`` wins. Otherwise a fresh data directory uses the shipped
    catalog head. A synthetic fixture already sitting in the data directory
    yields to that head, so the first launch of an older build does not stick.
    Any other manifest in the data directory is a local refit and wins.
    ``AOS_BRAIN_SOURCE=fixture`` forces the data directory, which then trains
    the synthetic brain when it is empty.
    """
    override = os.environ.get("AOS_BRAIN_DIR")
    if override:
        return Path(override)
    from . import profile_store
    state = profile_store.read(Path(root))
    source = state["source"]
    if source in ("personal", "previous") and state[source]:
        personal = Path(root) / "models" / state[source]
        if _manifest_of(personal) is not None:
            return personal
    if source:
        shipped = shipped_brain_dir()
        if _manifest_of(shipped) is not None:
            return shipped
    data_brain = Path(root) / "models" / "brains"
    if os.environ.get("AOS_BRAIN_SOURCE") == "fixture":
        return data_brain
    shipped = shipped_brain_dir()
    shipped_manifest = _manifest_of(shipped)
    data_manifest = _manifest_of(data_brain)
    if data_manifest is not None:
        if _is_synthetic(data_manifest) and shipped_manifest is not None:
            return shipped
        return data_brain
    if shipped_manifest is not None:
        return shipped
    return data_brain


def writable_brain_dir(root: Path) -> Path:
    """Where a refit or discard may write. Never the shipped tree."""
    override = os.environ.get("AOS_BRAIN_DIR")
    if override and not _same_dir(Path(override), shipped_brain_dir()):
        return Path(override)
    return Path(root) / "models" / "brains"


class Brain:
    def __init__(self, root: Path, *, verified_dir: Path | None = None):
        self.root = Path(root)
        self.dir = verified_dir or resolve_brain_dir(self.root)
        self.version = BRAIN_VERSION
        self.manifest: dict = {}
        self.regressors = {}
        self.contrast_baseline = None
        self.contrast_shadows_baseline = None
        self.exposure_baseline = None
        self.shadows_baseline = None
        self.temperature_baseline = None
        self.highlights_baseline = None
        self.tint_baseline = None
        self.ranker = None
        if verified_dir is None:
            self.ensure()
        elif (self.dir / "manifest.json").is_file():
            self._load()
        else:
            raise RuntimeError("The profile is incomplete.")

    def ensure(self) -> dict:
        try:
            return self._load()
        except Exception:
            fallback = writable_brain_dir(self.root)
            fallback.mkdir(parents=True, exist_ok=True)
            self.dir = fallback
            if not (fallback / "manifest.json").exists():
                train_models(fallback)
            return self._load()

    def _load(self) -> dict:
        manifest_path = self.dir / "manifest.json"
        if not manifest_path.exists():
            self.manifest = train_models(self.dir)
        else:
            self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.version = self.manifest.get("version") or BRAIN_VERSION
        self.regressors = {name: load_booster(self.dir / f"{name}.txt") for name in KEY_SLIDERS}
        self.contrast_baseline = None
        if self.manifest.get("temperature_contrast") == "baseline":
            self.contrast_baseline = load_booster(self.dir / "Contrast2012_baseline.txt")
        self.contrast_shadows_baseline = None
        if self.manifest.get("shadows_contrast") == "held":
            self.contrast_shadows_baseline = load_booster(self.dir / "Contrast2012_shadows_baseline.txt")
        self.exposure_baseline = None
        self.exposure_highlights_baseline = None
        if self.manifest.get("exposure_hold") == "baseline":
            self.exposure_baseline = load_booster(self.dir / "Exposure2012_baseline.txt")
        if self.manifest.get("highlights_exposure_hold") == "pre_clip":
            self.exposure_highlights_baseline = load_booster(self.dir / "Exposure2012_highlights_baseline.txt")
        self.shadows_baseline = None
        if self.manifest.get("whites_shadows") == "baseline":
            self.shadows_baseline = load_booster(self.dir / "Shadows2012_baseline.txt")
        self.temperature_baseline = None
        if self.manifest.get("tint_temperature") == "baseline" or self.manifest.get("shadows_temperature") == "baseline":
            self.temperature_baseline = load_booster(self.dir / "Temperature2012_baseline.txt")
        self.highlights_baseline = None
        if self.manifest.get("highlights_hold") == "baseline":
            self.highlights_baseline = load_booster(self.dir / "Highlights2012_baseline.txt")
        self.tint_baseline = None
        if self.manifest.get("whites_tint") == "baseline":
            self.tint_baseline = load_booster(self.dir / "Tint_baseline.txt")
        self.ranker = load_booster(self.dir / "cull_lambdarank.txt")
        return self.manifest

    def uses_base_stats(self) -> bool:
        if not self.regressors:
            return False
        packed = pack_features([], [], [], {"pixels_available": False})
        return any(int(model.num_feature()) >= packed.size + BASE_RENDER_STATS for model in self.regressors.values())

    def discard(self) -> dict:
        target = writable_brain_dir(self.root)
        if target.exists() and not _same_dir(target, shipped_brain_dir()):
            for path in target.glob("*"):
                if path.is_file():
                    path.unlink()
        self.dir = resolve_brain_dir(self.root)
        return {"discarded": True, "path": str(target)}

    def refit(self, rows: list[dict] | None = None) -> dict:
        self.dir = writable_brain_dir(self.root)
        self.manifest = train_models(self.dir, rows)
        return self.ensure()

    def predict_sliders(self, engine_features, embedding: dict, signals: dict | None = None) -> dict[str, float]:
        row = pack_features(
            engine_features,
            embedding.get("dinov2") or [],
            embedding.get("openclip") or [],
            signals or {"pixels_available": embedding.get("pixels_available", True)},
        )
        # Each slider may retain its prior model if a refit regresses on validation.
        scene_sliders = self.manifest.get("personal_scene_sliders", ())
        scene_row = personal_scene_features(row) if scene_sliders else row
        relative = bool(self.manifest.get("relative_wb"))
        signals = dict(signals or {})
        raw_features = np.asarray([] if engine_features is None else engine_features, dtype=np.float32).reshape(-1)
        if raw_features.size and not signals.get("mean_luma"):
            signals["mean_luma"] = float(raw_features[0])
        prior = self.manifest.get("exposure_prior")
        order = list(KEY_SLIDERS)
        tail = self.manifest.get("temperature_tail")
        if tail:
            signals["temperature_tail"] = tail
        if self.manifest.get("temperature_log_luma"):
            signals["temperature_log_luma"] = True
        if self.manifest.get("highlights_log_luma"):
            signals["highlights_log_luma"] = True
        if self.manifest.get("highlights_spread") == "p90_p10":
            signals["highlights_spread"] = "p90_p10"
        if self.manifest.get("tone_spread") == "p50_p01":
            signals["tone_spread"] = "p50_p01"
        if self.manifest.get("highlights_exposure") == "scored":
            signals["highlights_exposure"] = "scored"
        temp_width = int(self.regressors["Temperature"].num_feature())
        cast_luma = temp_width == row.size + BASE_RENDER_STATS + 2 and tail == "cast_luma"
        hold_contrast = self.manifest.get("temperature_contrast") == "baseline"
        if hold_contrast:
            if self.contrast_baseline is None:
                raise RuntimeError("Temperature needs the baseline Contrast head.")
            signals["temperature_contrast"] = "baseline"
            baseline_width = int(self.contrast_baseline.num_feature())
            baseline_raw = float(self.contrast_baseline.predict(slider_matrix(row, signals, baseline_width, slider="Contrast2012"))[0])
            signals["predicted_contrast_baseline"] = slider_absolute(baseline_raw, "Contrast2012", signals, relative, None)
        if self.manifest.get("tint_temperature") == "baseline":
            signals["tint_temperature"] = "baseline"
        if self.manifest.get("shadows_temperature") == "baseline":
            signals["shadows_temperature"] = "baseline"
        if self.manifest.get("shadows_baseline_temperature") == "baseline":
            signals["shadows_baseline_temperature"] = "baseline"
        if self.temperature_baseline is not None:
            if signals.get("predicted_contrast_baseline") is None:
                raise RuntimeError("The Kelvin Temperature head needs the baseline Contrast prediction.")
            baseline_width = int(self.temperature_baseline.num_feature())
            baseline_raw = float(
                self.temperature_baseline.predict(slider_matrix(row, signals, baseline_width, slider="Temperature"))[0]
            )
            signals["predicted_temperature_baseline"] = slider_absolute(baseline_raw, "Temperature", signals, relative, None)
        if temp_width == row.size + BASE_RENDER_STATS + 4 and tail == "cast_luma":
            # Scored Contrast reads the Kelvin baseline, which is already
            # predicted, and Exposure's baseline is filled when Exposure runs.
            # Temperature reads that unblended Contrast prediction.
            order.remove("Contrast2012")
            order.insert(order.index("Temperature"), "Contrast2012")
        if (temp_width == row.size + BASE_RENDER_STATS + 1 or cast_luma) and not hold_contrast:
            order.remove("Temperature")
            order.insert(order.index("Contrast2012") + 1, "Temperature")
        elif temp_width == row.size + BASE_RENDER_STATS + 2 and not cast_luma:
            order.remove("Temperature")
            order.insert(order.index("Shadows2012") + 1, "Temperature")
        tint_width = int(self.regressors["Tint"].num_feature())
        if tint_width == row.size + 3 or tint_width == row.size + 4:
            order.remove("Tint")
            # Scored Temperature can read Tint. Tint itself reads the Kelvin
            # Temperature head, which is already predicted, so Tint goes first.
            if temp_width == row.size + BASE_RENDER_STATS + 3 and tail == "cast_luma":
                order.insert(order.index("Temperature"), "Tint")
            else:
                order.insert(order.index("Temperature") + 1, "Tint")
        predicted: dict[str, float] = {}
        mired = self.manifest.get("temperature_space") == "mired"
        for name in order:
            model_row = scene_row if name in scene_sliders else row
            raw = float(self.regressors[name].predict(slider_matrix(model_row, signals, int(self.regressors[name].num_feature()), slider=name))[0])
            if name == "Temperature" and mired:
                value = temperature_mired_absolute(raw, signals)
            else:
                value = slider_absolute(
                    raw,
                    name,
                    signals,
                    relative,
                    prior if name == "Exposure2012" else None,
                )
            predicted[name] = value
            if name == "Exposure2012":
                signals["predicted_exposure_scored"] = value
                signals["predicted_exposure"] = value
                if self.exposure_baseline is not None:
                    baseline_width = int(self.exposure_baseline.num_feature())
                    baseline_raw = float(
                        self.exposure_baseline.predict(
                            slider_matrix(row, signals, baseline_width, slider="Exposure2012")
                        )[0]
                    )
                    signals["predicted_exposure"] = slider_absolute(
                        baseline_raw, "Exposure2012", signals, relative, prior
                    )
                if self.exposure_highlights_baseline is not None:
                    # Highlights keeps the exposure head from before the clip column.
                    held_width = int(self.exposure_highlights_baseline.num_feature())
                    held_raw = float(
                        self.exposure_highlights_baseline.predict(
                            slider_matrix(row, signals, held_width, slider="Exposure2012")
                        )[0]
                    )
                    signals["predicted_exposure_scored"] = slider_absolute(
                        held_raw, "Exposure2012", signals, relative, prior
                    )
            if name == "Temperature":
                signals["predicted_temperature"] = value
            if name == "Tint":
                signals["predicted_tint"] = value
                if self.tint_baseline is not None:
                    if signals.get("predicted_temperature_baseline") is None:
                        raise RuntimeError("The baseline Tint head needs the Kelvin Temperature prediction.")
                    signals["whites_tint"] = "baseline"
                    baseline_width = int(self.tint_baseline.num_feature())
                    baseline_raw = float(
                        self.tint_baseline.predict(
                            slider_matrix(row, signals, baseline_width, slider="Tint")
                        )[0]
                    )
                    signals["predicted_tint_baseline"] = slider_absolute(
                        baseline_raw, "Tint", signals, relative, None
                    )
            if name == "Contrast2012":
                signals["predicted_contrast"] = value
                if self.contrast_shadows_baseline is not None:
                    if signals.get("predicted_exposure") is None:
                        raise RuntimeError("The Shadows Contrast head needs Exposure.")
                    signals["shadows_contrast_held"] = "held"
                    baseline_width = int(self.contrast_shadows_baseline.num_feature())
                    baseline_raw = float(
                        self.contrast_shadows_baseline.predict(
                            slider_matrix(row, signals, baseline_width, slider="Contrast2012")
                        )[0]
                    )
                    signals["predicted_contrast_held"] = slider_absolute(
                        baseline_raw, "Contrast2012", signals, relative, None
                    )
            if name == "Highlights2012":
                if self.highlights_baseline is not None:
                    if signals.get("predicted_exposure") is None:
                        raise RuntimeError("The baseline Highlights head needs Exposure.")
                    baseline_width = int(self.highlights_baseline.num_feature())
                    baseline_raw = float(
                        self.highlights_baseline.predict(
                            slider_matrix(row, signals, baseline_width, slider="Highlights2012")
                        )[0]
                    )
                    signals["predicted_highlights_baseline"] = slider_absolute(
                        baseline_raw, "Highlights2012", signals, relative, None
                    )
                    if self.manifest.get("whites_highlights") == "scored":
                        signals["predicted_highlights"] = value
                        signals["shadows_highlights"] = "baseline"
                    else:
                        signals["predicted_highlights"] = signals["predicted_highlights_baseline"]
                else:
                    signals["predicted_highlights"] = value
                if self.shadows_baseline is not None:
                    temp_ready = signals.get("predicted_temperature") is not None
                    if signals.get("shadows_baseline_temperature") == "baseline":
                        temp_ready = signals.get("predicted_temperature_baseline") is not None
                    if (
                        signals.get("predicted_exposure") is None
                        or not temp_ready
                        or signals.get("predicted_contrast_baseline") is None
                    ):
                        raise RuntimeError(
                            "Whites needs the baseline Shadows head, and that head needs Exposure, Highlights, the baseline Contrast, and Temperature."
                        )
                    signals["shadows_contrast"] = "baseline"
                    baseline_width = int(self.shadows_baseline.num_feature())
                    baseline_raw = float(
                        self.shadows_baseline.predict(
                            slider_matrix(row, signals, baseline_width, slider="Shadows2012")
                        )[0]
                    )
                    signals.pop("shadows_contrast", None)
                    signals["predicted_shadows_baseline"] = slider_absolute(
                        baseline_raw, "Shadows2012", signals, relative, None
                    )
                    signals["whites_shadows"] = "baseline"
            if name == "Shadows2012":
                signals["predicted_shadows"] = value
            # The blend is the value returned for this slider. Chain inputs
            # above keep the unblended prediction, or the baseline head.
            predicted[name] = _blend_camera_prediction(self.manifest, name, predicted[name], signals)
            if name == "Highlights2012" and self.manifest.get("highlights_highkey_pull"):
                predicted[name] = highlights_highkey_adjustment(
                    predicted[name],
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["highlights_highkey_pull"],
                )
            if name == "Highlights2012" and self.manifest.get("highlights_low_gain"):
                predicted[name] = highlights_low_adjustment(
                    predicted[name],
                    self.manifest.get("highlights_low_threshold", -4.4),
                    self.manifest["highlights_low_gain"],
                )
            if name == "Highlights2012" and self.manifest.get("highlights_high_gain"):
                predicted[name] = highlights_high_adjustment(
                    predicted[name],
                    self.manifest.get("highlights_high_threshold", -5.6),
                    self.manifest["highlights_high_gain"],
                )
            if name == "Highlights2012" and self.manifest.get("highlights_span_gain"):
                predicted[name] = highlights_span_adjustment(
                    predicted[name],
                    self.manifest.get("highlights_span_threshold", -9.2),
                    self.manifest["highlights_span_gain"],
                )
            if name == "Highlights2012" and self.manifest.get("highlights_luma_pull"):
                predicted[name] = highlights_luma_adjustment(
                    predicted[name],
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["highlights_luma_pull"],
                    self.manifest.get("highlights_luma_threshold", 0.5),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_floor_gain"):
                predicted[name] = highlights_floor_adjustment(
                    predicted[name],
                    self.manifest.get("highlights_floor_threshold", -27.2),
                    self.manifest["highlights_floor_gain"],
                )
            if name == "Highlights2012" and self.manifest.get("highlights_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_band_pull"],
                    self.manifest.get("highlights_band_low", 640.0),
                    self.manifest.get("highlights_band_high", 800.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_peak_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_peak_pull"],
                    self.manifest.get("highlights_peak_low", 3200.0),
                    self.manifest.get("highlights_peak_high", 12800.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_low_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_low_band_pull"],
                    self.manifest.get("highlights_low_band_low", 200.0),
                    self.manifest.get("highlights_low_band_high", 250.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_base_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_base_band_pull"],
                    self.manifest.get("highlights_base_band_low", 160.0),
                    self.manifest.get("highlights_base_band_high", 200.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_entry_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_entry_band_pull"],
                    self.manifest.get("highlights_entry_band_low", 100.0),
                    self.manifest.get("highlights_entry_band_high", 125.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_open_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_open_band_pull"],
                    self.manifest.get("highlights_open_band_low", 80.0),
                    self.manifest.get("highlights_open_band_high", 100.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_quarter_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_quarter_band_pull"],
                    self.manifest.get("highlights_quarter_band_low", 125.0),
                    self.manifest.get("highlights_quarter_band_high", 160.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_upper_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_upper_band_pull"],
                    self.manifest.get("highlights_upper_band_low", 500.0),
                    self.manifest.get("highlights_upper_band_high", 640.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_wide_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_wide_band_pull"],
                    self.manifest.get("highlights_wide_band_low", 320.0),
                    self.manifest.get("highlights_wide_band_high", 400.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_step_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_step_band_pull"],
                    self.manifest.get("highlights_step_band_low", 250.0),
                    self.manifest.get("highlights_step_band_high", 320.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_high_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_high_band_pull"],
                    self.manifest.get("highlights_high_band_low", 1600.0),
                    self.manifest.get("highlights_high_band_high", 2000.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_top_band_pull"):
                predicted[name] = highlights_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["highlights_top_band_pull"],
                    self.manifest.get("highlights_top_band_low", 2500.0),
                    self.manifest.get("highlights_top_band_high", 3200.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_iso_luma_pull"):
                predicted[name] = highlights_iso_luma_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["highlights_iso_luma_pull"],
                    self.manifest.get("highlights_iso_luma_threshold", 0.303),
                    self.manifest.get("highlights_iso_luma_low", 640.0),
                    self.manifest.get("highlights_iso_luma_high", 800.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_entry_luma_pull"):
                predicted[name] = highlights_entry_luma_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["highlights_entry_luma_pull"],
                    self.manifest.get("highlights_entry_luma_threshold", 0.591),
                    self.manifest.get("highlights_entry_luma_low", 100.0),
                    self.manifest.get("highlights_entry_luma_high", 125.0),
                )
            if name == "Highlights2012" and self.manifest.get("highlights_top_clip_pull"):
                predicted[name] = highlights_iso_clip_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["highlights_top_clip_pull"],
                    self.manifest.get("highlights_top_clip_threshold", 0.000035),
                    self.manifest.get("highlights_top_clip_low", 2000.0),
                    self.manifest.get("highlights_top_clip_high", 2500.0),
                )
            if name == "Exposure2012" and self.manifest.get("exposure_band_pull"):
                predicted[name] = exposure_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["exposure_band_pull"],
                    self.manifest.get("exposure_band_low", 640.0),
                    self.manifest.get("exposure_band_high", 800.0),
                )
            if name == "Exposure2012" and self.manifest.get("exposure_low_band_pull"):
                predicted[name] = exposure_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["exposure_low_band_pull"],
                    self.manifest.get("exposure_low_band_low", 160.0),
                    self.manifest.get("exposure_low_band_high", 200.0),
                )
            if name == "Exposure2012" and self.manifest.get("exposure_high_band_pull"):
                predicted[name] = exposure_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["exposure_high_band_pull"],
                    self.manifest.get("exposure_high_band_low", 1600.0),
                    self.manifest.get("exposure_high_band_high", 2000.0),
                )
            if name == "Exposure2012" and self.manifest.get("exposure_top_band_pull"):
                predicted[name] = exposure_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["exposure_top_band_pull"],
                    self.manifest.get("exposure_top_band_low", 2500.0),
                    self.manifest.get("exposure_top_band_high", 3200.0),
                )
            if name == "Exposure2012" and self.manifest.get("exposure_mid_band_pull"):
                predicted[name] = exposure_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["exposure_mid_band_pull"],
                    self.manifest.get("exposure_mid_band_low", 400.0),
                    self.manifest.get("exposure_mid_band_high", 500.0),
                )
            if name == "Exposure2012" and self.manifest.get("exposure_peak_band_pull"):
                predicted[name] = exposure_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["exposure_peak_band_pull"],
                    self.manifest.get("exposure_peak_band_low", 3200.0),
                    self.manifest.get("exposure_peak_band_high", 12800.0),
                )
            if name == "Exposure2012" and self.manifest.get("exposure_open_band_pull"):
                predicted[name] = exposure_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["exposure_open_band_pull"],
                    self.manifest.get("exposure_open_band_low", 80.0),
                    self.manifest.get("exposure_open_band_high", 100.0),
                )
            if name == "Exposure2012" and self.manifest.get("exposure_hundred_luma_pull"):
                predicted[name] = exposure_iso_luma_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["exposure_hundred_luma_pull"],
                    self.manifest.get("exposure_hundred_luma_threshold", 0.16567),
                    self.manifest.get("exposure_hundred_luma_low", 100.0),
                    self.manifest.get("exposure_hundred_luma_high", 125.0),
                )
            if name == "Tint" and self.manifest.get("tint_highiso_pull"):
                predicted[name] = tint_highiso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_highiso_pull"],
                )
            if name == "Tint" and (
                self.manifest.get("tint_scale", 1.0) != 1.0 or self.manifest.get("tint_offset")
            ):
                predicted[name] = tint_scale_adjustment(
                    predicted[name],
                    self.manifest.get("tint_scale", 1.0),
                    self.manifest.get("tint_offset") or 0.0,
                )
            if name == "Tint" and self.manifest.get("tint_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_band_pull"],
                    self.manifest.get("tint_band_low", 2500.0),
                    self.manifest.get("tint_band_high", 3200.0),
                )
            if name == "Tint" and self.manifest.get("tint_mid_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_mid_pull"],
                    self.manifest.get("tint_mid_low", 640.0),
                    self.manifest.get("tint_mid_high", 800.0),
                )
            if name == "Tint" and self.manifest.get("tint_upper_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_upper_band_pull"],
                    self.manifest.get("tint_upper_band_low", 2000.0),
                    self.manifest.get("tint_upper_band_high", 2500.0),
                )
            if name == "Tint" and self.manifest.get("tint_high_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_high_band_pull"],
                    self.manifest.get("tint_high_band_low", 1600.0),
                    self.manifest.get("tint_high_band_high", 2000.0),
                )
            if name == "Tint" and self.manifest.get("tint_low_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_low_band_pull"],
                    self.manifest.get("tint_low_band_low", 320.0),
                    self.manifest.get("tint_low_band_high", 400.0),
                )
            if name == "Tint" and self.manifest.get("tint_next_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_next_band_pull"],
                    self.manifest.get("tint_next_band_low", 800.0),
                    self.manifest.get("tint_next_band_high", 1000.0),
                )
            if name == "Tint" and self.manifest.get("tint_peak_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_peak_band_pull"],
                    self.manifest.get("tint_peak_band_low", 3200.0),
                    self.manifest.get("tint_peak_band_high", 12800.0),
                )
            if name == "Tint" and self.manifest.get("tint_open_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_open_band_pull"],
                    self.manifest.get("tint_open_band_low", 80.0),
                    self.manifest.get("tint_open_band_high", 100.0),
                )
            if name == "Tint" and self.manifest.get("tint_entry_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_entry_band_pull"],
                    self.manifest.get("tint_entry_band_low", 100.0),
                    self.manifest.get("tint_entry_band_high", 125.0),
                )
            if name == "Tint" and self.manifest.get("tint_ultra_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_ultra_band_pull"],
                    self.manifest.get("tint_ultra_band_low", 12800.0),
                    self.manifest.get("tint_ultra_band_high", 25600.0),
                )
            if name == "Tint" and self.manifest.get("tint_base_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_base_band_pull"],
                    self.manifest.get("tint_base_band_low", 200.0),
                    self.manifest.get("tint_base_band_high", 250.0),
                )
            if name == "Tint" and self.manifest.get("tint_wide_band_pull"):
                predicted[name] = tint_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["tint_wide_band_pull"],
                    self.manifest.get("tint_wide_band_low", 1000.0),
                    self.manifest.get("tint_wide_band_high", 1250.0),
                )
            if name == "Tint" and self.manifest.get("tint_mid_luma_pull"):
                predicted[name] = tint_iso_luma_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["tint_mid_luma_pull"],
                    self.manifest.get("tint_mid_luma_threshold", 0.293),
                    self.manifest.get("tint_mid_luma_low", 640.0),
                    self.manifest.get("tint_mid_luma_high", 800.0),
                )
            if name == "Tint" and self.manifest.get("tint_span_tail_gain"):
                predicted[name] = tint_iso_tail_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("tint_span_tail_threshold", 6.0),
                    self.manifest["tint_span_tail_gain"],
                    self.manifest.get("tint_span_tail_low", 250.0),
                    self.manifest.get("tint_span_tail_high", 320.0),
                )
            if name == "Blacks2012" and (
                self.manifest.get("blacks_iso_mid_pull")
                or self.manifest.get("blacks_iso_high_pull")
                or self.manifest.get("blacks_iso_top_pull")
            ):
                predicted[name] = blacks_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("blacks_iso_mid_pull") or 0.0,
                    self.manifest.get("blacks_iso_high_pull") or 0.0,
                )
            if name == "Blacks2012" and self.manifest.get("blacks_low_gain"):
                predicted[name] = blacks_low_adjustment(
                    predicted[name],
                    self.manifest.get("blacks_low_threshold", -5.4),
                    self.manifest["blacks_low_gain"],
                )
            if name == "Blacks2012" and self.manifest.get("blacks_luma_pull"):
                predicted[name] = blacks_luma_adjustment(
                    predicted[name],
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["blacks_luma_pull"],
                    self.manifest.get("blacks_luma_threshold", 0.49),
                )
            if name == "Blacks2012" and (
                self.manifest.get("blacks_iso_top_pull")
                or self.manifest.get("blacks_iso_peak_pull")
                or self.manifest.get("blacks_iso_clip_pull")
                or self.manifest.get("blacks_iso_ultra_pull")
            ):
                predicted[name] = blacks_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    0.0,
                    0.0,
                    self.manifest.get("blacks_iso_top_pull") or 0.0,
                    self.manifest.get("blacks_iso_peak_pull") or 0.0,
                    self.manifest.get("blacks_iso_clip_pull") or 0.0,
                    self.manifest.get("blacks_iso_ultra_pull") or 0.0,
                )
            if name == "Blacks2012" and self.manifest.get("blacks_entry_band_pull"):
                predicted[name] = blacks_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["blacks_entry_band_pull"],
                    self.manifest.get("blacks_entry_band_low", 125.0),
                    self.manifest.get("blacks_entry_band_high", 160.0),
                )
            if name == "Blacks2012" and self.manifest.get("blacks_base_band_pull"):
                predicted[name] = blacks_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["blacks_base_band_pull"],
                    self.manifest.get("blacks_base_band_low", 100.0),
                    self.manifest.get("blacks_base_band_high", 125.0),
                )
            if name == "Blacks2012" and self.manifest.get("blacks_span_band_pull"):
                predicted[name] = blacks_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["blacks_span_band_pull"],
                    self.manifest.get("blacks_span_band_low", 160.0),
                    self.manifest.get("blacks_span_band_high", 200.0),
                )
            if name == "Blacks2012" and self.manifest.get("blacks_high_band_pull"):
                predicted[name] = blacks_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["blacks_high_band_pull"],
                    self.manifest.get("blacks_high_band_low", 1600.0),
                    self.manifest.get("blacks_high_band_high", 2000.0),
                )
            if name == "Blacks2012" and self.manifest.get("blacks_half_band_pull"):
                predicted[name] = blacks_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["blacks_half_band_pull"],
                    self.manifest.get("blacks_half_band_low", 500.0),
                    self.manifest.get("blacks_half_band_high", 640.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_cool_gain"):
                predicted[name] = temperature_cool_adjustment(
                    predicted[name],
                    self.manifest["temperature_cool_gain"],
                    self.manifest.get("temperature_cool_threshold", 4500.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_floor_gain"):
                predicted[name] = temperature_floor_adjustment(
                    predicted[name],
                    self.manifest.get("temperature_floor_threshold", 3550.0),
                    self.manifest["temperature_floor_gain"],
                )
            if name == "Temperature" and self.manifest.get("temperature_warm_gain"):
                predicted[name] = temperature_warm_adjustment(
                    predicted[name],
                    self.manifest.get("temperature_warm_threshold", 8020.0),
                    self.manifest["temperature_warm_gain"],
                )
            if name == "Temperature" and self.manifest.get("temperature_body_gain"):
                predicted[name] = temperature_body_adjustment(
                    predicted[name],
                    self.manifest.get("temperature_body_threshold", 4780.0),
                    self.manifest["temperature_body_gain"],
                )
            if name == "Temperature" and self.manifest.get("temperature_span_gain"):
                predicted[name] = temperature_span_adjustment(
                    predicted[name],
                    self.manifest.get("temperature_span_threshold", 6890.0),
                    self.manifest["temperature_span_gain"],
                )
            if name == "Temperature" and self.manifest.get("temperature_lift_gain"):
                predicted[name] = temperature_lift_adjustment(
                    predicted[name],
                    self.manifest.get("temperature_lift_threshold", 3660.0),
                    self.manifest["temperature_lift_gain"],
                )
            if name == "Temperature" and self.manifest.get("temperature_iso_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_iso_pull"],
                    self.manifest.get("temperature_iso_low", 400.0),
                    self.manifest.get("temperature_iso_high", 500.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_peak_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_peak_pull"],
                    self.manifest.get("temperature_peak_low", 3200.0),
                    self.manifest.get("temperature_peak_high", 12800.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_mid_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_mid_pull"],
                    self.manifest.get("temperature_mid_low", 1250.0),
                    self.manifest.get("temperature_mid_high", 1600.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_base_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_base_band_pull"],
                    self.manifest.get("temperature_base_band_low", 250.0),
                    self.manifest.get("temperature_base_band_high", 320.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_band_pull"],
                    self.manifest.get("temperature_band_low", 640.0),
                    self.manifest.get("temperature_band_high", 800.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_upper_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_upper_band_pull"],
                    self.manifest.get("temperature_upper_band_low", 500.0),
                    self.manifest.get("temperature_upper_band_high", 640.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_entry_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_entry_band_pull"],
                    self.manifest.get("temperature_entry_band_low", 125.0),
                    self.manifest.get("temperature_entry_band_high", 160.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_ultra_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_ultra_band_pull"],
                    self.manifest.get("temperature_ultra_band_low", 12800.0),
                    self.manifest.get("temperature_ultra_band_high", 25600.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_open_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_open_band_pull"],
                    self.manifest.get("temperature_open_band_low", 80.0),
                    self.manifest.get("temperature_open_band_high", 100.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_high_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_high_band_pull"],
                    self.manifest.get("temperature_high_band_low", 2000.0),
                    self.manifest.get("temperature_high_band_high", 2500.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_low_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_low_band_pull"],
                    self.manifest.get("temperature_low_band_low", 200.0),
                    self.manifest.get("temperature_low_band_high", 250.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_step_band_pull"):
                predicted[name] = temperature_iso_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["temperature_step_band_pull"],
                    self.manifest.get("temperature_step_band_low", 1600.0),
                    self.manifest.get("temperature_step_band_high", 2000.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_clip_pull"):
                predicted[name] = temperature_clip_adjustment(
                    predicted[name],
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["temperature_clip_pull"],
                    self.manifest.get("temperature_clip_threshold", 0.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_mid_tail_gain"):
                predicted[name] = temperature_iso_tail_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("temperature_mid_tail_threshold", 5938.6),
                    self.manifest["temperature_mid_tail_gain"],
                    self.manifest.get("temperature_mid_tail_low", 1250.0),
                    self.manifest.get("temperature_mid_tail_high", 1600.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_band_floor_gain"):
                predicted[name] = temperature_iso_floor_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("temperature_band_floor_threshold", 3999.2),
                    self.manifest["temperature_band_floor_gain"],
                    self.manifest.get("temperature_band_floor_low", 640.0),
                    self.manifest.get("temperature_band_floor_high", 800.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_base_tail_gain"):
                predicted[name] = temperature_iso_tail_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("temperature_base_tail_threshold", 5649.7),
                    self.manifest["temperature_base_tail_gain"],
                    self.manifest.get("temperature_base_tail_low", 250.0),
                    self.manifest.get("temperature_base_tail_high", 320.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_mid_clip_pull"):
                predicted[name] = temperature_iso_clip_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("clip_lo") or 0.0),
                    self.manifest["temperature_mid_clip_pull"],
                    self.manifest.get("temperature_mid_clip_threshold", 0.0),
                    self.manifest.get("temperature_mid_clip_low", 1250.0),
                    self.manifest.get("temperature_mid_clip_high", 1600.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_low_floor_gain"):
                predicted[name] = temperature_iso_floor_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("temperature_low_floor_threshold", 6665.1),
                    self.manifest["temperature_low_floor_gain"],
                    self.manifest.get("temperature_low_floor_low", 200.0),
                    self.manifest.get("temperature_low_floor_high", 250.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_span_clip_pull"):
                predicted[name] = temperature_iso_hiclip_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["temperature_span_clip_pull"],
                    self.manifest.get("temperature_span_clip_threshold", 0.0),
                    self.manifest.get("temperature_span_clip_low", 160.0),
                    self.manifest.get("temperature_span_clip_high", 200.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_base_clip_pull"):
                predicted[name] = temperature_iso_loclip_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["temperature_base_clip_pull"],
                    self.manifest.get("temperature_base_clip_threshold", 0.0026351),
                    self.manifest.get("temperature_base_clip_low", 250.0),
                    self.manifest.get("temperature_base_clip_high", 320.0),
                )
            if name == "Temperature" and self.manifest.get("temperature_entry_floor_gain"):
                predicted[name] = temperature_iso_floor_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("temperature_entry_floor_threshold", 5043.6),
                    self.manifest["temperature_entry_floor_gain"],
                    self.manifest.get("temperature_entry_floor_low", 125.0),
                    self.manifest.get("temperature_entry_floor_high", 160.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_low_gain"):
                predicted[name] = contrast_low_adjustment(
                    predicted[name],
                    self.manifest.get("contrast_low_threshold", 36.0),
                    self.manifest["contrast_low_gain"],
                )
            if name == "Contrast2012" and self.manifest.get("contrast_body_gain"):
                predicted[name] = contrast_body_adjustment(
                    predicted[name],
                    self.manifest.get("contrast_body_threshold", 59.5),
                    self.manifest["contrast_body_gain"],
                )
            if name == "Contrast2012" and self.manifest.get("contrast_tail_gain"):
                predicted[name] = contrast_tail_adjustment(
                    predicted[name],
                    self.manifest.get("contrast_tail_threshold", 48.25),
                    self.manifest["contrast_tail_gain"],
                )
            if name == "Contrast2012" and self.manifest.get("contrast_floor_gain"):
                predicted[name] = contrast_floor_adjustment(
                    predicted[name],
                    self.manifest.get("contrast_floor_threshold", 37.0),
                    self.manifest["contrast_floor_gain"],
                )
            if name == "Contrast2012" and self.manifest.get("contrast_cap_gain"):
                predicted[name] = contrast_cap_adjustment(
                    predicted[name],
                    self.manifest.get("contrast_cap_threshold", 39.75),
                    self.manifest["contrast_cap_gain"],
                )
            if name == "Contrast2012" and self.manifest.get("contrast_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_band_pull"],
                    self.manifest.get("contrast_band_low", 640.0),
                    self.manifest.get("contrast_band_high", 800.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_peak_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_peak_pull"],
                    self.manifest.get("contrast_peak_low", 3200.0),
                    self.manifest.get("contrast_peak_high", 12800.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_mid_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_mid_pull"],
                    self.manifest.get("contrast_mid_low", 1250.0),
                    self.manifest.get("contrast_mid_high", 1600.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_high_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_high_band_pull"],
                    self.manifest.get("contrast_high_band_low", 1600.0),
                    self.manifest.get("contrast_high_band_high", 2000.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_top_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_top_band_pull"],
                    self.manifest.get("contrast_top_band_low", 2000.0),
                    self.manifest.get("contrast_top_band_high", 2500.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_upper_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_upper_band_pull"],
                    self.manifest.get("contrast_upper_band_low", 2500.0),
                    self.manifest.get("contrast_upper_band_high", 3200.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_low_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_low_band_pull"],
                    self.manifest.get("contrast_low_band_low", 320.0),
                    self.manifest.get("contrast_low_band_high", 400.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_entry_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_entry_band_pull"],
                    self.manifest.get("contrast_entry_band_low", 125.0),
                    self.manifest.get("contrast_entry_band_high", 160.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_base_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_base_band_pull"],
                    self.manifest.get("contrast_base_band_low", 80.0),
                    self.manifest.get("contrast_base_band_high", 100.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_clip_pull"):
                predicted[name] = contrast_clip_adjustment(
                    predicted[name],
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["contrast_clip_pull"],
                    self.manifest.get("contrast_clip_threshold", 0.008),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_span_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_span_band_pull"],
                    self.manifest.get("contrast_span_band_low", 250.0),
                    self.manifest.get("contrast_span_band_high", 320.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_core_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_core_band_pull"],
                    self.manifest.get("contrast_core_band_low", 400.0),
                    self.manifest.get("contrast_core_band_high", 500.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_wide_band_pull"):
                predicted[name] = contrast_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["contrast_wide_band_pull"],
                    self.manifest.get("contrast_wide_band_low", 160.0),
                    self.manifest.get("contrast_wide_band_high", 200.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_crown_gain"):
                predicted[name] = contrast_cap_adjustment(
                    predicted[name],
                    self.manifest.get("contrast_crown_threshold", 64.3),
                    self.manifest["contrast_crown_gain"],
                )
            if name == "Contrast2012" and self.manifest.get("contrast_luma_pull"):
                predicted[name] = contrast_luma_adjustment(
                    predicted[name],
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["contrast_luma_pull"],
                    self.manifest.get("contrast_luma_threshold", 0.194),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_wide_tail_gain"):
                predicted[name] = contrast_iso_tail_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("contrast_wide_tail_threshold", 51.90),
                    self.manifest["contrast_wide_tail_gain"],
                    self.manifest.get("contrast_wide_tail_low", 160.0),
                    self.manifest.get("contrast_wide_tail_high", 200.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_top_clip_pull"):
                predicted[name] = contrast_iso_clip_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["contrast_top_clip_pull"],
                    self.manifest.get("contrast_top_clip_threshold", 0.000031),
                    self.manifest.get("contrast_top_clip_low", 2000.0),
                    self.manifest.get("contrast_top_clip_high", 2500.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_top_luma_pull"):
                predicted[name] = contrast_iso_luma_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["contrast_top_luma_pull"],
                    self.manifest.get("contrast_top_luma_threshold", 0.195),
                    self.manifest.get("contrast_top_luma_low", 2000.0),
                    self.manifest.get("contrast_top_luma_high", 2500.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_entry_luma_pull"):
                predicted[name] = contrast_iso_luma_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["contrast_entry_luma_pull"],
                    self.manifest.get("contrast_entry_luma_threshold", 0.248),
                    self.manifest.get("contrast_entry_luma_low", 125.0),
                    self.manifest.get("contrast_entry_luma_high", 160.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_band_luma_pull"):
                predicted[name] = contrast_iso_luma_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["contrast_band_luma_pull"],
                    self.manifest.get("contrast_band_luma_threshold", 0.277),
                    self.manifest.get("contrast_band_luma_low", 640.0),
                    self.manifest.get("contrast_band_luma_high", 800.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_hundred_floor_gain"):
                predicted[name] = contrast_iso_floor_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("contrast_hundred_floor_threshold", 45.412),
                    self.manifest["contrast_hundred_floor_gain"],
                    self.manifest.get("contrast_hundred_floor_low", 100.0),
                    self.manifest.get("contrast_hundred_floor_high", 125.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_hundred_clip_pull"):
                predicted[name] = contrast_iso_clip_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["contrast_hundred_clip_pull"],
                    self.manifest.get("contrast_hundred_clip_threshold", 0.0022357),
                    self.manifest.get("contrast_hundred_clip_low", 100.0),
                    self.manifest.get("contrast_hundred_clip_high", 125.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_core_clip_pull"):
                predicted[name] = contrast_iso_hiclip_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["contrast_core_clip_pull"],
                    self.manifest.get("contrast_core_clip_threshold", 0.0),
                    self.manifest.get("contrast_core_clip_low", 400.0),
                    self.manifest.get("contrast_core_clip_high", 500.0),
                )
            if name == "Contrast2012" and self.manifest.get("contrast_entry_floor_gain"):
                predicted[name] = contrast_iso_floor_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("contrast_entry_floor_threshold", 40.834),
                    self.manifest["contrast_entry_floor_gain"],
                    self.manifest.get("contrast_entry_floor_low", 125.0),
                    self.manifest.get("contrast_entry_floor_high", 160.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_high_gain"):
                predicted[name] = shadows_high_adjustment(
                    predicted[name],
                    self.manifest.get("shadows_high_threshold", 29.75),
                    self.manifest["shadows_high_gain"],
                )
            if name == "Shadows2012" and self.manifest.get("shadows_tail_gain"):
                predicted[name] = shadows_tail_adjustment(
                    predicted[name],
                    self.manifest.get("shadows_tail_threshold", 53.25),
                    self.manifest["shadows_tail_gain"],
                )
            if name == "Shadows2012" and self.manifest.get("shadows_mid_gain"):
                predicted[name] = shadows_mid_adjustment(
                    predicted[name],
                    self.manifest.get("shadows_mid_threshold", 37.7),
                    self.manifest["shadows_mid_gain"],
                )
            if name == "Shadows2012" and self.manifest.get("shadows_floor_gain"):
                predicted[name] = shadows_floor_adjustment(
                    predicted[name],
                    self.manifest.get("shadows_floor_threshold", 35.6),
                    self.manifest["shadows_floor_gain"],
                )
            if name == "Shadows2012" and self.manifest.get("shadows_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_band_pull"],
                    self.manifest.get("shadows_band_low", 2500.0),
                    self.manifest.get("shadows_band_high", 3200.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_low_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_low_band_pull"],
                    self.manifest.get("shadows_low_band_low", 250.0),
                    self.manifest.get("shadows_low_band_high", 320.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_upper_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_upper_band_pull"],
                    self.manifest.get("shadows_upper_band_low", 2000.0),
                    self.manifest.get("shadows_upper_band_high", 2500.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_base_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_base_band_pull"],
                    self.manifest.get("shadows_base_band_low", 200.0),
                    self.manifest.get("shadows_base_band_high", 250.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_entry_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_entry_band_pull"],
                    self.manifest.get("shadows_entry_band_low", 100.0),
                    self.manifest.get("shadows_entry_band_high", 125.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_peak_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_peak_band_pull"],
                    self.manifest.get("shadows_peak_band_low", 3200.0),
                    self.manifest.get("shadows_peak_band_high", 12800.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_mid_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_mid_band_pull"],
                    self.manifest.get("shadows_mid_band_low", 640.0),
                    self.manifest.get("shadows_mid_band_high", 800.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_open_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_open_band_pull"],
                    self.manifest.get("shadows_open_band_low", 80.0),
                    self.manifest.get("shadows_open_band_high", 100.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_luma_pull"):
                predicted[name] = shadows_luma_adjustment(
                    predicted[name],
                    float(signals.get("mean_luma") or 0.0),
                    self.manifest["shadows_luma_pull"],
                    self.manifest.get("shadows_luma_threshold", 0.55),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_high_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_high_band_pull"],
                    self.manifest.get("shadows_high_band_low", 1600.0),
                    self.manifest.get("shadows_high_band_high", 2000.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_span_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_span_band_pull"],
                    self.manifest.get("shadows_span_band_low", 320.0),
                    self.manifest.get("shadows_span_band_high", 400.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_early_band_pull"):
                predicted[name] = shadows_band_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest["shadows_early_band_pull"],
                    self.manifest.get("shadows_early_band_low", 125.0),
                    self.manifest.get("shadows_early_band_high", 160.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_low_tail_gain"):
                predicted[name] = shadows_iso_tail_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("shadows_low_tail_threshold", 41.84),
                    self.manifest["shadows_low_tail_gain"],
                    self.manifest.get("shadows_low_tail_low", 250.0),
                    self.manifest.get("shadows_low_tail_high", 320.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_upper_floor_gain"):
                predicted[name] = shadows_iso_floor_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    self.manifest.get("shadows_upper_floor_threshold", 38.872),
                    self.manifest["shadows_upper_floor_gain"],
                    self.manifest.get("shadows_upper_floor_low", 2000.0),
                    self.manifest.get("shadows_upper_floor_high", 2500.0),
                )
            if name == "Shadows2012" and self.manifest.get("shadows_core_clip_pull"):
                predicted[name] = shadows_iso_hiclip_adjustment(
                    predicted[name],
                    float(signals.get("iso") or 0.0),
                    float(signals.get("clip_hi") or 0.0),
                    self.manifest["shadows_core_clip_pull"],
                    self.manifest.get("shadows_core_clip_threshold", 0.0),
                    self.manifest.get("shadows_core_clip_low", 400.0),
                    self.manifest.get("shadows_core_clip_high", 500.0),
                )
        clean = {}
        for name, value in predicted.items():
            try:
                number = float(value)
            except (TypeError, ValueError):
                number = 0.0
            if number != number or number in {float("inf"), float("-inf")}:
                number = 5500.0 if name == "Temperature" else 0.0
            clean[name] = number
        return clean

    def rank_scores(self, inputs: list[tuple]) -> list[float]:
        """Run one LightGBM prediction per batch, keeping scores in frame order."""
        if not inputs or self.ranker is None:
            return [0.0] * len(inputs)
        matrix = np.stack([pack_features(features, emb.get("dinov2") or [],
                                         emb.get("openclip") or [], signals)
                           for features, emb, signals in inputs])
        values = np.asarray(self.ranker.predict(matrix), dtype=np.float64)
        return np.where(np.isfinite(values), values, 0.0).tolist()

    def rank_score(self, engine_features, embedding: dict, signals: dict) -> float:
        return self.rank_scores([(engine_features, embedding, signals)])[0]
