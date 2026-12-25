"""LightGBM brains, D-01, embeddings, and the D-15 surface that does not need a raw file."""

import json

import numpy as np
from PIL import Image

from aos_engine.brains import Brain, _blend_camera_prediction, resolve_brain_dir, shipped_brain_dir, slider_matrix
from aos_engine.features import BASE_RENDER_STATS
from aos_engine.consistency import d01_score
from aos_engine.cull import detect_eyes, heuristic_rank_score, mark_duplicates, pick_groups
from aos_engine.embeddings import CLIP_DIM, DINO_DIM, embed_preview, resolve_embedding
from aos_engine.train import blacks_iso_adjustment, blacks_low_adjustment, blacks_luma_adjustment, blacks_band_adjustment, contrast_body_adjustment, contrast_cap_adjustment, contrast_clip_adjustment, contrast_iso_tail_adjustment, contrast_iso_clip_adjustment, contrast_iso_hiclip_adjustment, contrast_iso_luma_adjustment, contrast_iso_floor_adjustment, contrast_luma_adjustment, contrast_band_adjustment, contrast_floor_adjustment, contrast_low_adjustment, contrast_tail_adjustment, highlights_floor_adjustment, highlights_band_adjustment, exposure_band_adjustment, exposure_iso_luma_adjustment, highlights_high_adjustment, highlights_highkey_adjustment, highlights_low_adjustment, highlights_luma_adjustment, highlights_iso_luma_adjustment, highlights_entry_luma_adjustment, highlights_iso_clip_adjustment, highlights_span_adjustment, pack_features, shadows_floor_adjustment, shadows_luma_adjustment, shadows_band_adjustment, shadows_iso_tail_adjustment, shadows_iso_floor_adjustment, shadows_iso_hiclip_adjustment, shadows_high_adjustment, shadows_mid_adjustment, shadows_tail_adjustment, synthetic_rows, temperature_body_adjustment, temperature_cool_adjustment, temperature_floor_adjustment, temperature_clip_adjustment, temperature_iso_adjustment, temperature_iso_tail_adjustment, temperature_iso_floor_adjustment, temperature_iso_clip_adjustment, temperature_iso_hiclip_adjustment, temperature_iso_loclip_adjustment, temperature_lift_adjustment, temperature_span_adjustment, temperature_warm_adjustment, tint_highiso_adjustment, tint_scale_adjustment, tint_band_adjustment, tint_iso_luma_adjustment, tint_iso_tail_adjustment


def test_packaged_dinov2_is_the_apache_vit_s14():
    import hashlib
    from pathlib import Path

    import onnx

    folder = shipped_brain_dir().parent / "backbones"
    path = folder / "dinov2_vits14.onnx"
    assert path.is_file()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "83141175ec78b4ff9a2bb58a4c7c264ba0054d1c2e122e5a8114b79a8d4179ea"
    )
    license_text = (folder / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in license_text
    assert "Version 2.0" in license_text
    model = onnx.load(str(path), load_external_data=False)
    output = model.graph.output[0]
    dims = [dim.dim_value for dim in output.type.tensor_type.shape.dim]
    assert output.name == "last_hidden_state"
    assert dims[1:] == [257, 384]
    assert Path(folder / "NOTICE").is_file()


def test_fresh_data_dir_loads_the_shipped_catalog_brain(tmp_path, monkeypatch):
    monkeypatch.delenv("AOS_BRAIN_DIR", raising=False)
    monkeypatch.delenv("AOS_BRAIN_SOURCE", raising=False)
    brain = Brain(tmp_path)
    assert brain.version == "lgbm-personal-catalog-1.227.0"
    assert brain.manifest["data_source"] == "personal-lightroom"
    assert brain.manifest["recipe"] == "contrast_entry_floor"
    assert brain.manifest["highlights_spread"] == "p90_p10"
    assert brain.manifest["tone_spread"] == "p50_p01"
    assert brain.manifest["blends"]["Exposure2012"]["group"] == "focal"
    assert brain.manifest["blends"]["Exposure2012"]["alpha"] == 0.05
    assert set(brain.manifest["blends"]["Exposure2012"]["means"]) == {"35", "55", "85"}
    assert brain.manifest["contrast_rounds"] == 270
    assert brain.manifest["temperature_rounds"] == 333
    assert brain.manifest["temperature_bagging"] == 0.95
    assert brain.manifest["temperature_bagging_seed"] == 42
    assert brain.manifest["blends"]["Highlights2012"]["group"] == "focal"
    assert brain.manifest["blends"]["Highlights2012"]["alpha"] == 0.18
    assert set(brain.manifest["blends"]["Highlights2012"]["means"]) == {"35", "55", "85"}
    assert brain.manifest["shadows_camera_alpha"] == 0.08
    assert len(brain.manifest["shadows_camera_means"]) == 2
    assert brain.manifest["blends"]["Blacks2012"]["group"] == "camera_focal"
    assert brain.manifest["blends"]["Blacks2012"]["alpha"] == 0.21
    assert "ILCE-7RM2|55" not in brain.manifest["blends"]["Blacks2012"]["means"]
    assert brain.manifest["blends"]["Whites2012"]["group"] == "camera_iso"
    assert brain.manifest["blends"]["Whites2012"]["alpha"] == 0.125
    assert set(brain.manifest["blends"]["Whites2012"]["means"]) == {
        "ILCE-7M3|0", "ILCE-7M3|1", "ILCE-7M3|2",
        "ILCE-7RM2|0", "ILCE-7RM2|1", "ILCE-7RM2|2",
    }
    assert brain.manifest["blends"]["Contrast2012"]["group"] == "focal"
    assert brain.manifest["blends"]["Contrast2012"]["alpha"] == 0.17
    assert set(brain.manifest["blends"]["Contrast2012"]["means"]) == {"35", "55", "85"}
    assert brain.manifest["blends"]["Tint"]["group"] == "camera_focal"
    assert brain.manifest["blends"]["Tint"]["alpha"] == 0.17
    tint_means = set(brain.manifest["blends"]["Tint"]["means"])
    assert tint_means == {"ILCE-7M3|35", "ILCE-7M3|55", "ILCE-7M3|85", "ILCE-7RM2|35", "ILCE-7RM2|85"}
    assert brain.manifest["exposure_rounds"] == 1040
    assert brain.manifest["contrast_bagging"] == 0.90
    assert brain.manifest["contrast_bagging_seed"] == 42
    assert brain.manifest["shadows_num_leaves"] == 19
    assert brain.manifest["shadows_learning_rate"] == 0.055
    assert brain.manifest["shadows_rounds"] == 221
    assert brain.manifest["highlights_exposure"] == "scored"
    assert brain.manifest["highlights_log_luma"] is True
    assert brain.manifest["exposure_colsample"] == 0.42
    assert brain.manifest["exposure_reg_lambda"] == 0.5
    assert brain.manifest["exposure_bagging"] == 0.76
    assert brain.manifest["exposure_bagging_seed"] == 42
    assert brain.manifest["exposure_hold"] == "baseline"
    assert brain.exposure_baseline is not None
    assert brain.exposure_baseline.num_feature() == 112
    assert brain.manifest["highlights_exposure_hold"] == "pre_clip"
    assert brain.exposure_highlights_baseline is not None
    assert brain.exposure_highlights_baseline.num_feature() == 112
    assert brain.regressors["Exposure2012"].num_feature() == 113
    assert brain.manifest["contrast_log_luma"] is True
    assert brain.manifest["contrast_colsample"] == 0.5
    assert brain.manifest["shadows_contrast"] == "held"
    assert brain.contrast_shadows_baseline is not None
    assert brain.contrast_shadows_baseline.num_feature() == 114
    assert brain.manifest["temperature_log_luma"] is True
    assert brain.manifest["blacks_reg_lambda"] == 2.0
    assert brain.manifest["blacks_rounds"] == 94
    assert brain.manifest["highlights_reg_lambda"] == 8.0
    assert brain.manifest["highlights_min_data"] == 8
    assert brain.manifest["highlights_rounds"] == 170
    assert brain.manifest["highlights_highkey_pull"] == 44.0
    assert brain.manifest["tint_highiso_pull"] == 4.2
    assert tint_highiso_adjustment(1.0, 1600, 4.2) == 5.2
    assert tint_highiso_adjustment(1.0, 800, 4.2) == 1.0
    assert brain.manifest["temperature_cool_gain"] == 0.08
    assert brain.manifest["temperature_cool_threshold"] == 6200.0
    assert temperature_cool_adjustment(4000.0, 0.2) == 3900.0
    assert temperature_cool_adjustment(5000.0, 0.2) == 5000.0
    assert temperature_cool_adjustment(5000.0, 0.08, 6200.0) == 4904.0
    assert brain.manifest["contrast_low_gain"] == 2.5
    assert brain.manifest["contrast_low_threshold"] == 36.0
    assert contrast_low_adjustment(30.0, 36.0, 2.5) == 45.0
    assert contrast_low_adjustment(40.0, 36.0, 2.5) == 40.0
    assert brain.manifest["shadows_high_gain"] == 0.056
    assert brain.manifest["shadows_high_threshold"] == 29.75
    assert abs(shadows_high_adjustment(40.0, 29.75, 0.056) - (40.0 - 0.056 * 10.25)) < 1e-9
    assert shadows_high_adjustment(20.0, 29.75, 0.056) == 20.0
    assert brain.manifest["contrast_body_gain"] == 0.09
    assert brain.manifest["contrast_body_threshold"] == 59.5
    assert abs(contrast_body_adjustment(50.0, 59.5, 0.09) - (50.0 - 0.09 * 9.5)) < 1e-9
    assert contrast_body_adjustment(60.0, 59.5, 0.09) == 60.0
    assert brain.manifest["highlights_low_gain"] == 0.134
    assert brain.manifest["highlights_low_threshold"] == -4.4
    assert abs(highlights_low_adjustment(-10.0, -4.4, 0.134) - (-10.0 + 0.134 * 5.6)) < 1e-9
    assert highlights_low_adjustment(-4.0, -4.4, 0.134) == -4.0
    assert brain.manifest["highlights_high_gain"] == 4.6
    assert brain.manifest["highlights_high_threshold"] == -5.6
    assert abs(highlights_high_adjustment(-4.0, -5.6, 4.6) - (-4.0 - 4.6 * 1.6)) < 1e-9
    assert highlights_high_adjustment(-8.0, -5.6, 4.6) == -8.0
    assert brain.manifest["shadows_tail_gain"] == 0.5
    assert brain.manifest["shadows_tail_threshold"] == 53.25
    assert shadows_tail_adjustment(55.0, 53.25, 0.5) == 55.875
    assert shadows_tail_adjustment(50.0, 53.25, 0.5) == 50.0
    assert brain.manifest["contrast_tail_gain"] == 0.23
    assert brain.manifest["contrast_tail_threshold"] == 48.25
    assert abs(contrast_tail_adjustment(50.0, 48.25, 0.23) - (50.0 + 0.23 * 1.75)) < 1e-9
    assert contrast_tail_adjustment(40.0, 48.25, 0.23) == 40.0
    assert brain.manifest["shadows_mid_gain"] == 0.044
    assert brain.manifest["shadows_mid_threshold"] == 37.7
    assert abs(shadows_mid_adjustment(40.0, 37.7, 0.044) - (40.0 - 0.044 * 2.3)) < 1e-9
    assert shadows_mid_adjustment(30.0, 37.7, 0.044) == 30.0
    assert brain.manifest["contrast_floor_gain"] == 0.65
    assert brain.manifest["contrast_floor_threshold"] == 37.0
    assert abs(contrast_floor_adjustment(34.0, 37.0, 0.65) - (34.0 + 0.65 * 3.0)) < 1e-9
    assert contrast_floor_adjustment(40.0, 37.0, 0.65) == 40.0
    assert brain.manifest["temperature_floor_gain"] == 0.72
    assert brain.manifest["temperature_floor_threshold"] == 3550.0
    assert abs(temperature_floor_adjustment(3000.0, 3550.0, 0.72) - (3000.0 + 0.72 * 550.0)) < 1e-6
    assert temperature_floor_adjustment(4000.0, 3550.0, 0.72) == 4000.0
    assert brain.manifest["temperature_warm_gain"] == 0.32
    assert brain.manifest["temperature_warm_threshold"] == 8020.0
    assert abs(temperature_warm_adjustment(8500.0, 8020.0, 0.32) - (8500.0 - 0.32 * 480.0)) < 1e-6
    assert temperature_warm_adjustment(7000.0, 8020.0, 0.32) == 7000.0
    assert brain.manifest["shadows_floor_gain"] == 1.4
    assert brain.manifest["shadows_floor_threshold"] == 35.6
    assert abs(shadows_floor_adjustment(34.0, 35.6, 1.4) - (34.0 + 1.4 * 1.6)) < 1e-9
    assert shadows_floor_adjustment(40.0, 35.6, 1.4) == 40.0
    assert brain.manifest["temperature_body_gain"] == 0.084
    assert brain.manifest["temperature_body_threshold"] == 4780.0
    assert abs(temperature_body_adjustment(4000.0, 4780.0, 0.084) - (4000.0 - 0.084 * 780.0)) < 1e-6
    assert temperature_body_adjustment(5000.0, 4780.0, 0.084) == 5000.0
    assert brain.manifest["contrast_cap_gain"] == 0.032
    assert brain.manifest["contrast_cap_threshold"] == 39.75
    assert abs(contrast_cap_adjustment(50.0, 39.75, 0.032) - (50.0 - 0.032 * 10.25)) < 1e-9
    assert contrast_cap_adjustment(30.0, 39.75, 0.032) == 30.0
    assert brain.manifest["temperature_span_gain"] == 0.06
    assert brain.manifest["temperature_span_threshold"] == 6890.0
    assert abs(temperature_span_adjustment(7500.0, 6890.0, 0.06) - (7500.0 + 0.06 * 610.0)) < 1e-6
    assert temperature_span_adjustment(6000.0, 6890.0, 0.06) == 6000.0
    assert brain.manifest["highlights_span_gain"] == 0.16
    assert brain.manifest["highlights_span_threshold"] == -9.2
    assert abs(highlights_span_adjustment(-8.0, -9.2, 0.16) - (-8.0 + 0.16 * 1.2)) < 1e-9
    assert highlights_span_adjustment(-10.0, -9.2, 0.16) == -10.0
    assert brain.manifest["temperature_lift_gain"] == 0.26
    assert brain.manifest["temperature_lift_threshold"] == 3660.0
    assert abs(temperature_lift_adjustment(3000.0, 3660.0, 0.26) - (3000.0 + 0.26 * 660.0)) < 1e-6
    assert temperature_lift_adjustment(4000.0, 3660.0, 0.26) == 4000.0
    assert brain.manifest["highlights_luma_pull"] == 14.0
    assert brain.manifest["highlights_luma_threshold"] == 0.5
    assert abs(highlights_luma_adjustment(10.0, 0.7, 14.0, 0.5) - (10.0 - 14.0 * 0.2)) < 1e-9
    assert highlights_luma_adjustment(10.0, 0.4, 14.0, 0.5) == 10.0
    assert abs(brain.manifest["highlights_iso_luma_pull"] + 39.50) < 1e-12
    assert abs(brain.manifest["highlights_iso_luma_threshold"] - 0.303) < 1e-12
    assert brain.manifest["highlights_iso_luma_low"] == 640.0
    assert brain.manifest["highlights_iso_luma_high"] == 800.0
    assert abs(highlights_iso_luma_adjustment(10.0, 640, 0.203, -39.50, 0.303, 640.0, 800.0) - (10.0 - 39.50 * 0.1)) < 1e-9
    assert highlights_iso_luma_adjustment(10.0, 640, 0.303, -39.50, 0.303, 640.0, 800.0) == 10.0
    assert highlights_iso_luma_adjustment(10.0, 640, 0.5, -39.50, 0.303, 640.0, 800.0) == 10.0
    assert highlights_iso_luma_adjustment(10.0, 800, 0.1, -39.50, 0.303, 640.0, 800.0) == 10.0
    assert abs(brain.manifest["highlights_entry_luma_pull"] + 137.8) < 1e-12
    assert abs(brain.manifest["highlights_entry_luma_threshold"] - 0.591) < 1e-12
    assert brain.manifest["highlights_entry_luma_low"] == 100.0
    assert brain.manifest["highlights_entry_luma_high"] == 125.0
    assert abs(highlights_entry_luma_adjustment(10.0, 100, 0.691, -137.8, 0.591, 100.0, 125.0) - (10.0 - 137.8 * 0.1)) < 1e-9
    assert highlights_entry_luma_adjustment(10.0, 100, 0.591, -137.8, 0.591, 100.0, 125.0) == 10.0
    assert highlights_entry_luma_adjustment(10.0, 100, 0.4, -137.8, 0.591, 100.0, 125.0) == 10.0
    assert highlights_entry_luma_adjustment(10.0, 125, 0.8, -137.8, 0.591, 100.0, 125.0) == 10.0
    assert brain.manifest["highlights_top_clip_pull"] == 172167.0
    assert abs(brain.manifest["highlights_top_clip_threshold"] - 0.000035) < 1e-12
    assert brain.manifest["highlights_top_clip_low"] == 2000.0
    assert brain.manifest["highlights_top_clip_high"] == 2500.0
    assert abs(highlights_iso_clip_adjustment(10.0, 2000, 0.0, 172167.0, 0.000035, 2000.0, 2500.0) - (10.0 + 172167.0 * 0.000035)) < 1e-6
    assert highlights_iso_clip_adjustment(10.0, 2000, 0.000035, 172167.0, 0.000035, 2000.0, 2500.0) == 10.0
    assert highlights_iso_clip_adjustment(10.0, 2500, 0.0, 172167.0, 0.000035, 2000.0, 2500.0) == 10.0
    assert highlights_iso_clip_adjustment(10.0, 1600, 0.0, 172167.0, 0.000035, 2000.0, 2500.0) == 10.0
    assert abs(brain.manifest["shadows_low_tail_gain"] + 0.679) < 1e-12
    assert abs(brain.manifest["shadows_low_tail_threshold"] - 41.84) < 1e-12
    assert brain.manifest["shadows_low_tail_low"] == 250.0
    assert brain.manifest["shadows_low_tail_high"] == 320.0
    assert abs(shadows_iso_tail_adjustment(51.84, 250, 41.84, -0.679, 250.0, 320.0) - (51.84 - 0.679 * 10.0)) < 1e-9
    assert shadows_iso_tail_adjustment(41.84, 250, 41.84, -0.679, 250.0, 320.0) == 41.84
    assert shadows_iso_tail_adjustment(50.0, 320, 41.84, -0.679, 250.0, 320.0) == 50.0
    assert shadows_iso_tail_adjustment(50.0, 200, 41.84, -0.679, 250.0, 320.0) == 50.0
    assert abs(brain.manifest["shadows_upper_floor_gain"] + 14.8653) < 1e-12
    assert abs(brain.manifest["shadows_upper_floor_threshold"] - 38.872) < 1e-12
    assert brain.manifest["shadows_upper_floor_low"] == 2000.0
    assert brain.manifest["shadows_upper_floor_high"] == 2500.0
    assert abs(shadows_iso_floor_adjustment(28.872, 2000, 38.872, -14.8653, 2000.0, 2500.0) - (28.872 - 14.8653 * 10.0)) < 1e-6
    assert shadows_iso_floor_adjustment(38.872, 2000, 38.872, -14.8653, 2000.0, 2500.0) == 38.872
    assert shadows_iso_floor_adjustment(50.0, 2000, 38.872, -14.8653, 2000.0, 2500.0) == 50.0
    assert shadows_iso_floor_adjustment(20.0, 2500, 38.872, -14.8653, 2000.0, 2500.0) == 20.0
    assert abs(brain.manifest["shadows_core_clip_pull"] + 59.8347) < 1e-12
    assert brain.manifest["shadows_core_clip_threshold"] == 0.0
    assert brain.manifest["shadows_core_clip_low"] == 400.0
    assert brain.manifest["shadows_core_clip_high"] == 500.0
    assert abs(shadows_iso_hiclip_adjustment(10.0, 400, 0.01, -59.8347, 0.0, 400.0, 500.0) - (10.0 - 59.8347 * 0.01)) < 1e-9
    assert shadows_iso_hiclip_adjustment(10.0, 400, 0.0, -59.8347, 0.0, 400.0, 500.0) == 10.0
    assert shadows_iso_hiclip_adjustment(10.0, 500, 0.01, -59.8347, 0.0, 400.0, 500.0) == 10.0
    assert shadows_iso_hiclip_adjustment(10.0, 320, 0.01, -59.8347, 0.0, 400.0, 500.0) == 10.0
    assert brain.manifest["highlights_floor_gain"] == 2.15
    assert brain.manifest["highlights_floor_threshold"] == -27.2
    assert abs(highlights_floor_adjustment(-30.0, -27.2, 2.15) - (-30.0 + 2.15 * 2.8)) < 1e-9
    assert highlights_floor_adjustment(-20.0, -27.2, 2.15) == -20.0
    assert brain.manifest["blacks_iso_mid_pull"] == 0.74
    assert brain.manifest["blacks_iso_high_pull"] == -0.66
    assert blacks_iso_adjustment(1.0, 200, 0.74, -0.66) == 1.0
    assert blacks_iso_adjustment(1.0, 400, 0.74, -0.66) == 1.74
    assert abs(blacks_iso_adjustment(1.0, 800, 0.74, -0.66) - 1.08) < 1e-9
    assert brain.manifest["blacks_low_gain"] == 0.05
    assert brain.manifest["blacks_low_threshold"] == -5.4
    assert abs(blacks_low_adjustment(-8.0, -5.4, 0.05) - (-8.0 - 0.05 * 2.6)) < 1e-9
    assert blacks_low_adjustment(-4.0, -5.4, 0.05) == -4.0
    assert brain.manifest["blacks_iso_top_pull"] == 0.52
    assert abs(blacks_iso_adjustment(1.0, 2000, 0.74, -0.66, 0.52) - 1.6) < 1e-9
    assert blacks_iso_adjustment(1.0, 800, 0.74, -0.66, 0.52) == 1.08
    assert brain.manifest["blacks_iso_peak_pull"] == -1.4
    assert abs(blacks_iso_adjustment(1.0, 2500, 0.74, -0.66, 0.52, -1.4) - 0.2) < 1e-9
    assert blacks_iso_adjustment(1.0, 2000, 0.74, -0.66, 0.52, -1.4) == 1.6
    assert brain.manifest["blacks_iso_clip_pull"] == -8.8
    assert abs(blacks_iso_adjustment(1.0, 3200, 0.74, -0.66, 0.52, -1.4, -8.8) - (0.2 - 8.8)) < 1e-9
    assert abs(blacks_iso_adjustment(1.0, 2500, 0.74, -0.66, 0.52, -1.4, -8.8) - 0.2) < 1e-9
    assert brain.manifest["blacks_luma_pull"] == 2.9
    assert brain.manifest["blacks_luma_threshold"] == 0.49
    assert abs(blacks_luma_adjustment(1.0, 0.69, 2.9, 0.49) - (1.0 + 2.9 * 0.2)) < 1e-9
    assert blacks_luma_adjustment(1.0, 0.4, 2.9, 0.49) == 1.0
    assert brain.manifest["blacks_iso_ultra_pull"] == 10.4
    assert abs(blacks_iso_adjustment(1.0, 4000, 0.74, -0.66, 0.52, -1.4, -8.8, 10.4) - 1.8) < 1e-9
    assert abs(blacks_iso_adjustment(1.0, 3200, 0.74, -0.66, 0.52, -1.4, -8.8, 10.4) - (0.2 - 8.8)) < 1e-9
    assert abs(brain.manifest["blacks_entry_band_pull"] + 0.6267) < 1e-12
    assert brain.manifest["blacks_entry_band_low"] == 125.0
    assert brain.manifest["blacks_entry_band_high"] == 160.0
    assert abs(blacks_band_adjustment(1.0, 125, -0.6267, 125.0, 160.0) - (1.0 - 0.6267)) < 1e-9
    assert blacks_band_adjustment(1.0, 100, -0.6267, 125.0, 160.0) == 1.0
    assert blacks_band_adjustment(1.0, 160, -0.6267, 125.0, 160.0) == 1.0
    assert abs(brain.manifest["blacks_base_band_pull"] - 0.3035) < 1e-12
    assert brain.manifest["blacks_base_band_low"] == 100.0
    assert brain.manifest["blacks_base_band_high"] == 125.0
    assert abs(blacks_band_adjustment(1.0, 100, 0.3035, 100.0, 125.0) - 1.3035) < 1e-9
    assert blacks_band_adjustment(1.0, 80, 0.3035, 100.0, 125.0) == 1.0
    assert blacks_band_adjustment(1.0, 125, 0.3035, 100.0, 125.0) == 1.0
    assert abs(brain.manifest["blacks_span_band_pull"] + 0.51) < 1e-12
    assert brain.manifest["blacks_span_band_low"] == 160.0
    assert brain.manifest["blacks_span_band_high"] == 200.0
    assert abs(blacks_band_adjustment(1.0, 160, -0.51, 160.0, 200.0) - (1.0 - 0.51)) < 1e-9
    assert blacks_band_adjustment(1.0, 125, -0.51, 160.0, 200.0) == 1.0
    assert blacks_band_adjustment(1.0, 200, -0.51, 160.0, 200.0) == 1.0
    assert abs(brain.manifest["blacks_high_band_pull"] + 0.82) < 1e-12
    assert brain.manifest["blacks_high_band_low"] == 1600.0
    assert brain.manifest["blacks_high_band_high"] == 2000.0
    assert abs(blacks_band_adjustment(1.0, 1600, -0.82, 1600.0, 2000.0) - (1.0 - 0.82)) < 1e-9
    assert blacks_band_adjustment(1.0, 1250, -0.82, 1600.0, 2000.0) == 1.0
    assert blacks_band_adjustment(1.0, 2000, -0.82, 1600.0, 2000.0) == 1.0
    assert abs(brain.manifest["blacks_half_band_pull"] + 0.92) < 1e-12
    assert brain.manifest["blacks_half_band_low"] == 500.0
    assert brain.manifest["blacks_half_band_high"] == 640.0
    assert abs(blacks_band_adjustment(1.0, 500, -0.92, 500.0, 640.0) - (1.0 - 0.92)) < 1e-9
    assert blacks_band_adjustment(1.0, 400, -0.92, 500.0, 640.0) == 1.0
    assert blacks_band_adjustment(1.0, 640, -0.92, 500.0, 640.0) == 1.0
    assert brain.manifest["tint_scale"] == 0.963
    assert brain.manifest["tint_offset"] == -0.12
    assert abs(tint_scale_adjustment(10.0, 0.963, -0.12) - 9.51) < 1e-9
    assert brain.manifest["tint_band_pull"] == -14.4
    assert brain.manifest["tint_band_low"] == 2500.0
    assert brain.manifest["tint_band_high"] == 3200.0
    assert tint_band_adjustment(10.0, 2500, -14.4) == -4.4
    assert tint_band_adjustment(10.0, 2000, -14.4) == 10.0
    assert tint_band_adjustment(10.0, 3200, -14.4) == 10.0
    assert brain.manifest["shadows_band_pull"] == 8.7
    assert brain.manifest["shadows_band_low"] == 2500.0
    assert brain.manifest["shadows_band_high"] == 3200.0
    assert shadows_band_adjustment(10.0, 2500, 8.7) == 18.7
    assert shadows_band_adjustment(10.0, 2000, 8.7) == 10.0
    assert shadows_band_adjustment(10.0, 3200, 8.7) == 10.0
    assert brain.manifest["contrast_band_pull"] == -12.35
    assert brain.manifest["contrast_band_low"] == 640.0
    assert brain.manifest["contrast_band_high"] == 800.0
    assert abs(contrast_band_adjustment(10.0, 640, -12.35) - (10.0 - 12.35)) < 1e-9
    assert contrast_band_adjustment(10.0, 500, -12.35) == 10.0
    assert contrast_band_adjustment(10.0, 800, -12.35) == 10.0
    assert brain.manifest["highlights_band_pull"] == 7.7
    assert brain.manifest["highlights_band_low"] == 640.0
    assert brain.manifest["highlights_band_high"] == 800.0
    assert abs(highlights_band_adjustment(10.0, 640, 7.7) - 17.7) < 1e-9
    assert highlights_band_adjustment(10.0, 500, 7.7) == 10.0
    assert highlights_band_adjustment(10.0, 800, 7.7) == 10.0
    assert brain.manifest["exposure_band_pull"] == 0.253
    assert brain.manifest["exposure_band_low"] == 640.0
    assert brain.manifest["exposure_band_high"] == 800.0
    assert abs(exposure_band_adjustment(1.0, 640, 0.253) - 1.253) < 1e-9
    assert exposure_band_adjustment(1.0, 500, 0.253) == 1.0
    assert exposure_band_adjustment(1.0, 800, 0.253) == 1.0
    assert abs(brain.manifest["exposure_low_band_pull"] + 0.1965) < 1e-12
    assert brain.manifest["exposure_low_band_low"] == 160.0
    assert brain.manifest["exposure_low_band_high"] == 200.0
    assert abs(exposure_band_adjustment(1.0, 160, -0.1965, 160.0, 200.0) - (1.0 - 0.1965)) < 1e-9
    assert exposure_band_adjustment(1.0, 125, -0.1965, 160.0, 200.0) == 1.0
    assert exposure_band_adjustment(1.0, 200, -0.1965, 160.0, 200.0) == 1.0
    assert abs(brain.manifest["exposure_high_band_pull"] + 0.263) < 1e-12
    assert brain.manifest["exposure_high_band_low"] == 1600.0
    assert brain.manifest["exposure_high_band_high"] == 2000.0
    assert abs(exposure_band_adjustment(1.0, 1600, -0.263, 1600.0, 2000.0) - (1.0 - 0.263)) < 1e-9
    assert exposure_band_adjustment(1.0, 1250, -0.263, 1600.0, 2000.0) == 1.0
    assert exposure_band_adjustment(1.0, 2000, -0.263, 1600.0, 2000.0) == 1.0
    assert abs(brain.manifest["exposure_top_band_pull"] + 0.1915) < 1e-12
    assert brain.manifest["exposure_top_band_low"] == 2500.0
    assert brain.manifest["exposure_top_band_high"] == 3200.0
    assert abs(exposure_band_adjustment(1.0, 2500, -0.1915, 2500.0, 3200.0) - (1.0 - 0.1915)) < 1e-9
    assert exposure_band_adjustment(1.0, 2000, -0.1915, 2500.0, 3200.0) == 1.0
    assert exposure_band_adjustment(1.0, 3200, -0.1915, 2500.0, 3200.0) == 1.0
    assert abs(brain.manifest["exposure_mid_band_pull"] - 0.1126) < 1e-12
    assert brain.manifest["exposure_mid_band_low"] == 400.0
    assert brain.manifest["exposure_mid_band_high"] == 500.0
    assert abs(exposure_band_adjustment(1.0, 400, 0.1126, 400.0, 500.0) - 1.1126) < 1e-9
    assert exposure_band_adjustment(1.0, 320, 0.1126, 400.0, 500.0) == 1.0
    assert exposure_band_adjustment(1.0, 500, 0.1126, 400.0, 500.0) == 1.0
    assert abs(brain.manifest["exposure_peak_band_pull"] - 0.2475) < 1e-12
    assert brain.manifest["exposure_peak_band_low"] == 3200.0
    assert brain.manifest["exposure_peak_band_high"] == 12800.0
    assert abs(exposure_band_adjustment(1.0, 3200, 0.2475, 3200.0, 12800.0) - 1.2475) < 1e-9
    assert exposure_band_adjustment(1.0, 2500, 0.2475, 3200.0, 12800.0) == 1.0
    assert exposure_band_adjustment(1.0, 12800, 0.2475, 3200.0, 12800.0) == 1.0
    assert abs(brain.manifest["exposure_open_band_pull"] - 0.285) < 1e-12
    assert brain.manifest["exposure_open_band_low"] == 80.0
    assert brain.manifest["exposure_open_band_high"] == 100.0
    assert abs(exposure_band_adjustment(1.0, 80, 0.285, 80.0, 100.0) - 1.285) < 1e-9
    assert exposure_band_adjustment(1.0, 50, 0.285, 80.0, 100.0) == 1.0
    assert exposure_band_adjustment(1.0, 100, 0.285, 80.0, 100.0) == 1.0
    assert abs(brain.manifest["exposure_hundred_luma_pull"] - 5.0838) < 1e-12
    assert abs(brain.manifest["exposure_hundred_luma_threshold"] - 0.16567) < 1e-12
    assert brain.manifest["exposure_hundred_luma_low"] == 100.0
    assert brain.manifest["exposure_hundred_luma_high"] == 125.0
    assert abs(exposure_iso_luma_adjustment(1.0, 100, 0.06567, 5.0838, 0.16567, 100.0, 125.0) - (1.0 + 5.0838 * 0.1)) < 1e-9
    assert exposure_iso_luma_adjustment(1.0, 100, 0.16567, 5.0838, 0.16567, 100.0, 125.0) == 1.0
    assert exposure_iso_luma_adjustment(1.0, 100, 0.4, 5.0838, 0.16567, 100.0, 125.0) == 1.0
    assert exposure_iso_luma_adjustment(1.0, 125, 0.0, 5.0838, 0.16567, 100.0, 125.0) == 1.0
    assert brain.manifest["shadows_low_band_pull"] == -2.8
    assert brain.manifest["shadows_low_band_low"] == 250.0
    assert brain.manifest["shadows_low_band_high"] == 320.0
    assert abs(shadows_band_adjustment(10.0, 250, -2.8, 250.0, 320.0) - 7.2) < 1e-9
    assert shadows_band_adjustment(10.0, 200, -2.8, 250.0, 320.0) == 10.0
    assert shadows_band_adjustment(10.0, 320, -2.8, 250.0, 320.0) == 10.0
    assert brain.manifest["highlights_peak_pull"] == 11.9
    assert brain.manifest["highlights_peak_low"] == 3200.0
    assert brain.manifest["highlights_peak_high"] == 12800.0
    assert abs(highlights_band_adjustment(1.0, 3200, 11.9, 3200.0, 12800.0) - 12.9) < 1e-9
    assert highlights_band_adjustment(1.0, 2500, 11.9, 3200.0, 12800.0) == 1.0
    assert highlights_band_adjustment(1.0, 12800, 11.9, 3200.0, 12800.0) == 1.0
    assert brain.manifest["contrast_peak_pull"] == -19.75
    assert brain.manifest["contrast_peak_low"] == 3200.0
    assert brain.manifest["contrast_peak_high"] == 12800.0
    assert abs(contrast_band_adjustment(10.0, 3200, -19.75, 3200.0, 12800.0) - (10.0 - 19.75)) < 1e-9
    assert contrast_band_adjustment(10.0, 2500, -19.75, 3200.0, 12800.0) == 10.0
    assert contrast_band_adjustment(10.0, 12800, -19.75, 3200.0, 12800.0) == 10.0
    assert brain.manifest["tint_mid_pull"] == 7.25
    assert brain.manifest["tint_mid_low"] == 640.0
    assert brain.manifest["tint_mid_high"] == 800.0
    assert abs(tint_band_adjustment(10.0, 640, 7.25, 640.0, 800.0) - 17.25) < 1e-9
    assert tint_band_adjustment(10.0, 500, 7.25, 640.0, 800.0) == 10.0
    assert tint_band_adjustment(10.0, 800, 7.25, 640.0, 800.0) == 10.0
    assert abs(brain.manifest["tint_mid_luma_pull"] + 65.3) < 1e-12
    assert abs(brain.manifest["tint_mid_luma_threshold"] - 0.293) < 1e-12
    assert brain.manifest["tint_mid_luma_low"] == 640.0
    assert brain.manifest["tint_mid_luma_high"] == 800.0
    assert abs(tint_iso_luma_adjustment(10.0, 640, 0.193, -65.3, 0.293, 640.0, 800.0) - (10.0 - 65.3 * 0.1)) < 1e-9
    assert tint_iso_luma_adjustment(10.0, 640, 0.293, -65.3, 0.293, 640.0, 800.0) == 10.0
    assert tint_iso_luma_adjustment(10.0, 640, 0.5, -65.3, 0.293, 640.0, 800.0) == 10.0
    assert tint_iso_luma_adjustment(10.0, 800, 0.1, -65.3, 0.293, 640.0, 800.0) == 10.0
    assert brain.manifest["tint_span_tail_gain"] == -1.0
    assert brain.manifest["tint_span_tail_threshold"] == 6.0
    assert brain.manifest["tint_span_tail_low"] == 250.0
    assert brain.manifest["tint_span_tail_high"] == 320.0
    assert tint_iso_tail_adjustment(8.0, 250, 6.0, -1.0, 250.0, 320.0) == 6.0
    assert tint_iso_tail_adjustment(6.0, 250, 6.0, -1.0, 250.0, 320.0) == 6.0
    assert tint_iso_tail_adjustment(4.0, 250, 6.0, -1.0, 250.0, 320.0) == 4.0
    assert tint_iso_tail_adjustment(8.0, 320, 6.0, -1.0, 250.0, 320.0) == 8.0
    assert brain.manifest["temperature_iso_pull"] == 200.0
    assert brain.manifest["temperature_iso_low"] == 400.0
    assert brain.manifest["temperature_iso_high"] == 500.0
    assert temperature_iso_adjustment(5000.0, 400, 200.0) == 5200.0
    assert temperature_iso_adjustment(5000.0, 320, 200.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 500, 200.0) == 5000.0
    assert brain.manifest["temperature_peak_pull"] == -1106.0
    assert brain.manifest["temperature_peak_low"] == 3200.0
    assert brain.manifest["temperature_peak_high"] == 12800.0
    assert temperature_iso_adjustment(5000.0, 3200, -1106.0, 3200.0, 12800.0) == 3894.0
    assert temperature_iso_adjustment(5000.0, 2500, -1106.0, 3200.0, 12800.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 12800, -1106.0, 3200.0, 12800.0) == 5000.0
    assert brain.manifest["temperature_mid_pull"] == 199.0
    assert brain.manifest["temperature_mid_low"] == 1250.0
    assert brain.manifest["temperature_mid_high"] == 1600.0
    assert temperature_iso_adjustment(5000.0, 1250, 199.0, 1250.0, 1600.0) == 5199.0
    assert temperature_iso_adjustment(5000.0, 1000, 199.0, 1250.0, 1600.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 1600, 199.0, 1250.0, 1600.0) == 5000.0
    assert brain.manifest["temperature_base_band_pull"] == -77.0
    assert brain.manifest["temperature_base_band_low"] == 250.0
    assert brain.manifest["temperature_base_band_high"] == 320.0
    assert temperature_iso_adjustment(5000.0, 250, -77.0, 250.0, 320.0) == 4923.0
    assert temperature_iso_adjustment(5000.0, 200, -77.0, 250.0, 320.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 320, -77.0, 250.0, 320.0) == 5000.0
    assert brain.manifest["temperature_band_pull"] == -88.0
    assert brain.manifest["temperature_band_low"] == 640.0
    assert brain.manifest["temperature_band_high"] == 800.0
    assert temperature_iso_adjustment(5000.0, 640, -88.0, 640.0, 800.0) == 4912.0
    assert temperature_iso_adjustment(5000.0, 500, -88.0, 640.0, 800.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 800, -88.0, 640.0, 800.0) == 5000.0
    assert brain.manifest["temperature_upper_band_pull"] == 233.0
    assert brain.manifest["temperature_upper_band_low"] == 500.0
    assert brain.manifest["temperature_upper_band_high"] == 640.0
    assert temperature_iso_adjustment(5000.0, 500, 233.0, 500.0, 640.0) == 5233.0
    assert temperature_iso_adjustment(5000.0, 400, 233.0, 500.0, 640.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 640, 233.0, 500.0, 640.0) == 5000.0
    assert brain.manifest["temperature_entry_band_pull"] == -58.0
    assert brain.manifest["temperature_entry_band_low"] == 125.0
    assert brain.manifest["temperature_entry_band_high"] == 160.0
    assert temperature_iso_adjustment(5000.0, 125, -58.0, 125.0, 160.0) == 4942.0
    assert temperature_iso_adjustment(5000.0, 100, -58.0, 125.0, 160.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 160, -58.0, 125.0, 160.0) == 5000.0
    assert brain.manifest["temperature_ultra_band_pull"] == 583.0
    assert brain.manifest["temperature_ultra_band_low"] == 12800.0
    assert brain.manifest["temperature_ultra_band_high"] == 25600.0
    assert temperature_iso_adjustment(5000.0, 12800, 583.0, 12800.0, 25600.0) == 5583.0
    assert temperature_iso_adjustment(5000.0, 3200, 583.0, 12800.0, 25600.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 25600, 583.0, 12800.0, 25600.0) == 5000.0
    assert brain.manifest["temperature_open_band_pull"] == -152.0
    assert brain.manifest["temperature_open_band_low"] == 80.0
    assert brain.manifest["temperature_open_band_high"] == 100.0
    assert temperature_iso_adjustment(5000.0, 80, -152.0, 80.0, 100.0) == 4848.0
    assert temperature_iso_adjustment(5000.0, 50, -152.0, 80.0, 100.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 100, -152.0, 80.0, 100.0) == 5000.0
    assert brain.manifest["temperature_high_band_pull"] == -48.0
    assert brain.manifest["temperature_high_band_low"] == 2000.0
    assert brain.manifest["temperature_high_band_high"] == 2500.0
    assert temperature_iso_adjustment(5000.0, 2000, -48.0, 2000.0, 2500.0) == 4952.0
    assert temperature_iso_adjustment(5000.0, 1600, -48.0, 2000.0, 2500.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 2500, -48.0, 2000.0, 2500.0) == 5000.0
    assert brain.manifest["temperature_low_band_pull"] == 22.0
    assert brain.manifest["temperature_low_band_low"] == 200.0
    assert brain.manifest["temperature_low_band_high"] == 250.0
    assert temperature_iso_adjustment(5000.0, 200, 22.0, 200.0, 250.0) == 5022.0
    assert temperature_iso_adjustment(5000.0, 160, 22.0, 200.0, 250.0) == 5000.0
    assert temperature_iso_adjustment(5000.0, 250, 22.0, 200.0, 250.0) == 5000.0
    assert abs(brain.manifest["temperature_clip_pull"] + 707.079) < 1e-12
    assert brain.manifest["temperature_clip_threshold"] == 0.0
    assert abs(temperature_clip_adjustment(5000.0, 0.01, -707.079, 0.0) - (5000.0 - 707.079 * 0.01)) < 1e-9
    assert temperature_clip_adjustment(5000.0, 0.0, -707.079, 0.0) == 5000.0
    assert temperature_clip_adjustment(5000.0, 0.0, 0.0, 0.0) == 5000.0
    assert abs(brain.manifest["temperature_mid_tail_gain"] - 0.755) < 1e-12
    assert abs(brain.manifest["temperature_mid_tail_threshold"] - 5938.6) < 1e-12
    assert brain.manifest["temperature_mid_tail_low"] == 1250.0
    assert brain.manifest["temperature_mid_tail_high"] == 1600.0
    assert abs(temperature_iso_tail_adjustment(6038.6, 1250, 5938.6, 0.755, 1250.0, 1600.0) - (6038.6 + 0.755 * 100.0)) < 1e-9
    assert temperature_iso_tail_adjustment(5938.6, 1250, 5938.6, 0.755, 1250.0, 1600.0) == 5938.6
    assert temperature_iso_tail_adjustment(7000.0, 1600, 5938.6, 0.755, 1250.0, 1600.0) == 7000.0
    assert temperature_iso_tail_adjustment(7000.0, 1000, 5938.6, 0.755, 1250.0, 1600.0) == 7000.0
    assert brain.manifest["temperature_band_floor_gain"] == 1.0
    assert abs(brain.manifest["temperature_band_floor_threshold"] - 3999.2) < 1e-12
    assert brain.manifest["temperature_band_floor_low"] == 640.0
    assert brain.manifest["temperature_band_floor_high"] == 800.0
    assert abs(temperature_iso_floor_adjustment(3899.2, 640, 3999.2, 1.0, 640.0, 800.0) - 3999.2) < 1e-9
    assert temperature_iso_floor_adjustment(3999.2, 640, 3999.2, 1.0, 640.0, 800.0) == 3999.2
    assert temperature_iso_floor_adjustment(5000.0, 640, 3999.2, 1.0, 640.0, 800.0) == 5000.0
    assert temperature_iso_floor_adjustment(3000.0, 800, 3999.2, 1.0, 640.0, 800.0) == 3000.0
    assert temperature_iso_floor_adjustment(3000.0, 500, 3999.2, 1.0, 640.0, 800.0) == 3000.0
    assert abs(brain.manifest["temperature_base_tail_gain"] + 0.221) < 1e-12
    assert abs(brain.manifest["temperature_base_tail_threshold"] - 5649.7) < 1e-12
    assert brain.manifest["temperature_base_tail_low"] == 250.0
    assert brain.manifest["temperature_base_tail_high"] == 320.0
    assert abs(temperature_iso_tail_adjustment(5749.7, 250, 5649.7, -0.221, 250.0, 320.0) - (5749.7 - 0.221 * 100.0)) < 1e-9
    assert temperature_iso_tail_adjustment(5649.7, 250, 5649.7, -0.221, 250.0, 320.0) == 5649.7
    assert temperature_iso_tail_adjustment(6000.0, 320, 5649.7, -0.221, 250.0, 320.0) == 6000.0
    assert temperature_iso_tail_adjustment(6000.0, 200, 5649.7, -0.221, 250.0, 320.0) == 6000.0
    assert abs(brain.manifest["temperature_mid_clip_pull"] + 3985.8) < 1e-12
    assert brain.manifest["temperature_mid_clip_threshold"] == 0.0
    assert brain.manifest["temperature_mid_clip_low"] == 1250.0
    assert brain.manifest["temperature_mid_clip_high"] == 1600.0
    assert abs(temperature_iso_clip_adjustment(5000.0, 1250, 0.01, -3985.8, 0.0, 1250.0, 1600.0) - (5000.0 - 3985.8 * 0.01)) < 1e-6
    assert temperature_iso_clip_adjustment(5000.0, 1250, 0.0, -3985.8, 0.0, 1250.0, 1600.0) == 5000.0
    assert temperature_iso_clip_adjustment(5000.0, 1600, 0.01, -3985.8, 0.0, 1250.0, 1600.0) == 5000.0
    assert temperature_iso_clip_adjustment(5000.0, 1000, 0.01, -3985.8, 0.0, 1250.0, 1600.0) == 5000.0
    assert abs(brain.manifest["temperature_low_floor_gain"] - 0.177) < 1e-12
    assert abs(brain.manifest["temperature_low_floor_threshold"] - 6665.1) < 1e-12
    assert brain.manifest["temperature_low_floor_low"] == 200.0
    assert brain.manifest["temperature_low_floor_high"] == 250.0
    assert abs(temperature_iso_floor_adjustment(6565.1, 200, 6665.1, 0.177, 200.0, 250.0) - (6565.1 + 0.177 * 100.0)) < 1e-9
    assert temperature_iso_floor_adjustment(6665.1, 200, 6665.1, 0.177, 200.0, 250.0) == 6665.1
    assert temperature_iso_floor_adjustment(7000.0, 200, 6665.1, 0.177, 200.0, 250.0) == 7000.0
    assert temperature_iso_floor_adjustment(6000.0, 250, 6665.1, 0.177, 200.0, 250.0) == 6000.0
    assert abs(brain.manifest["temperature_span_clip_pull"] - 2753.54) < 1e-12
    assert brain.manifest["temperature_span_clip_threshold"] == 0.0
    assert brain.manifest["temperature_span_clip_low"] == 160.0
    assert brain.manifest["temperature_span_clip_high"] == 200.0
    assert abs(temperature_iso_hiclip_adjustment(5000.0, 160, 0.01, 2753.54, 0.0, 160.0, 200.0) - (5000.0 + 2753.54 * 0.01)) < 1e-6
    assert temperature_iso_hiclip_adjustment(5000.0, 160, 0.0, 2753.54, 0.0, 160.0, 200.0) == 5000.0
    assert temperature_iso_hiclip_adjustment(5000.0, 200, 0.01, 2753.54, 0.0, 160.0, 200.0) == 5000.0
    assert temperature_iso_hiclip_adjustment(5000.0, 100, 0.01, 2753.54, 0.0, 160.0, 200.0) == 5000.0
    assert abs(brain.manifest["temperature_base_clip_pull"] - 49171.77) < 1e-12
    assert abs(brain.manifest["temperature_base_clip_threshold"] - 0.0026351) < 1e-12
    assert brain.manifest["temperature_base_clip_low"] == 250.0
    assert brain.manifest["temperature_base_clip_high"] == 320.0
    assert abs(temperature_iso_loclip_adjustment(5000.0, 250, 0.0, 49171.77, 0.0026351, 250.0, 320.0) - (5000.0 + 49171.77 * 0.0026351)) < 1e-4
    assert temperature_iso_loclip_adjustment(5000.0, 250, 0.0026351, 49171.77, 0.0026351, 250.0, 320.0) == 5000.0
    assert temperature_iso_loclip_adjustment(5000.0, 250, 0.01, 49171.77, 0.0026351, 250.0, 320.0) == 5000.0
    assert temperature_iso_loclip_adjustment(5000.0, 320, 0.0, 49171.77, 0.0026351, 250.0, 320.0) == 5000.0
    assert abs(brain.manifest["temperature_entry_floor_gain"] - 1.8854) < 1e-12
    assert abs(brain.manifest["temperature_entry_floor_threshold"] - 5043.6) < 1e-12
    assert brain.manifest["temperature_entry_floor_low"] == 125.0
    assert brain.manifest["temperature_entry_floor_high"] == 160.0
    assert abs(temperature_iso_floor_adjustment(4943.6, 125, 5043.6, 1.8854, 125.0, 160.0) - (4943.6 + 1.8854 * 100.0)) < 1e-6
    assert temperature_iso_floor_adjustment(5043.6, 125, 5043.6, 1.8854, 125.0, 160.0) == 5043.6
    assert temperature_iso_floor_adjustment(6000.0, 125, 5043.6, 1.8854, 125.0, 160.0) == 6000.0
    assert temperature_iso_floor_adjustment(4000.0, 160, 5043.6, 1.8854, 125.0, 160.0) == 4000.0
    assert brain.manifest["highlights_low_band_pull"] == -1.36
    assert brain.manifest["highlights_low_band_low"] == 200.0
    assert brain.manifest["highlights_low_band_high"] == 250.0
    assert abs(highlights_band_adjustment(10.0, 200, -1.36, 200.0, 250.0) - (10.0 - 1.36)) < 1e-9
    assert highlights_band_adjustment(10.0, 160, -1.36, 200.0, 250.0) == 10.0
    assert highlights_band_adjustment(10.0, 250, -1.36, 200.0, 250.0) == 10.0
    assert abs(brain.manifest["highlights_base_band_pull"] - 2.45) < 1e-12
    assert brain.manifest["highlights_base_band_low"] == 160.0
    assert brain.manifest["highlights_base_band_high"] == 200.0
    assert abs(highlights_band_adjustment(10.0, 160, 2.45, 160.0, 200.0) - 12.45) < 1e-9
    assert highlights_band_adjustment(10.0, 125, 2.45, 160.0, 200.0) == 10.0
    assert highlights_band_adjustment(10.0, 200, 2.45, 160.0, 200.0) == 10.0
    assert abs(brain.manifest["highlights_entry_band_pull"] + 0.752) < 1e-12
    assert brain.manifest["highlights_entry_band_low"] == 100.0
    assert brain.manifest["highlights_entry_band_high"] == 125.0
    assert abs(highlights_band_adjustment(10.0, 100, -0.752, 100.0, 125.0) - (10.0 - 0.752)) < 1e-9
    assert highlights_band_adjustment(10.0, 80, -0.752, 100.0, 125.0) == 10.0
    assert highlights_band_adjustment(10.0, 125, -0.752, 100.0, 125.0) == 10.0
    assert brain.manifest["highlights_open_band_pull"] == 10.8
    assert brain.manifest["highlights_open_band_low"] == 80.0
    assert brain.manifest["highlights_open_band_high"] == 100.0
    assert abs(highlights_band_adjustment(10.0, 80, 10.8, 80.0, 100.0) - 20.8) < 1e-9
    assert highlights_band_adjustment(10.0, 50, 10.8, 80.0, 100.0) == 10.0
    assert highlights_band_adjustment(10.0, 100, 10.8, 80.0, 100.0) == 10.0
    assert abs(brain.manifest["highlights_quarter_band_pull"] - 0.93) < 1e-12
    assert brain.manifest["highlights_quarter_band_low"] == 125.0
    assert brain.manifest["highlights_quarter_band_high"] == 160.0
    assert abs(highlights_band_adjustment(10.0, 125, 0.93, 125.0, 160.0) - 10.93) < 1e-9
    assert highlights_band_adjustment(10.0, 100, 0.93, 125.0, 160.0) == 10.0
    assert highlights_band_adjustment(10.0, 160, 0.93, 125.0, 160.0) == 10.0
    assert abs(brain.manifest["highlights_upper_band_pull"] - 1.43) < 1e-12
    assert brain.manifest["highlights_upper_band_low"] == 500.0
    assert brain.manifest["highlights_upper_band_high"] == 640.0
    assert abs(highlights_band_adjustment(10.0, 500, 1.43, 500.0, 640.0) - 11.43) < 1e-9
    assert highlights_band_adjustment(10.0, 400, 1.43, 500.0, 640.0) == 10.0
    assert highlights_band_adjustment(10.0, 640, 1.43, 500.0, 640.0) == 10.0
    assert abs(brain.manifest["highlights_wide_band_pull"] - 1.39) < 1e-12
    assert brain.manifest["highlights_wide_band_low"] == 320.0
    assert brain.manifest["highlights_wide_band_high"] == 400.0
    assert abs(highlights_band_adjustment(10.0, 320, 1.39, 320.0, 400.0) - 11.39) < 1e-9
    assert highlights_band_adjustment(10.0, 250, 1.39, 320.0, 400.0) == 10.0
    assert highlights_band_adjustment(10.0, 400, 1.39, 320.0, 400.0) == 10.0
    assert brain.manifest["contrast_mid_pull"] == 2.77
    assert brain.manifest["contrast_mid_low"] == 1250.0
    assert brain.manifest["contrast_mid_high"] == 1600.0
    assert abs(contrast_band_adjustment(10.0, 1250, 2.77, 1250.0, 1600.0) - 12.77) < 1e-9
    assert contrast_band_adjustment(10.0, 1000, 2.77, 1250.0, 1600.0) == 10.0
    assert contrast_band_adjustment(10.0, 1600, 2.77, 1250.0, 1600.0) == 10.0
    assert brain.manifest["contrast_high_band_pull"] == -4.16
    assert brain.manifest["contrast_high_band_low"] == 1600.0
    assert brain.manifest["contrast_high_band_high"] == 2000.0
    assert abs(contrast_band_adjustment(10.0, 1600, -4.16, 1600.0, 2000.0) - (10.0 - 4.16)) < 1e-9
    assert contrast_band_adjustment(10.0, 1250, -4.16, 1600.0, 2000.0) == 10.0
    assert contrast_band_adjustment(10.0, 2000, -4.16, 1600.0, 2000.0) == 10.0
    assert brain.manifest["highlights_high_band_pull"] == 2.33
    assert brain.manifest["highlights_high_band_low"] == 1600.0
    assert brain.manifest["highlights_high_band_high"] == 2000.0
    assert abs(highlights_band_adjustment(10.0, 1600, 2.33, 1600.0, 2000.0) - 12.33) < 1e-9
    assert highlights_band_adjustment(10.0, 1250, 2.33, 1600.0, 2000.0) == 10.0
    assert highlights_band_adjustment(10.0, 2000, 2.33, 1600.0, 2000.0) == 10.0
    assert brain.manifest["contrast_top_band_pull"] == -2.3
    assert brain.manifest["contrast_top_band_low"] == 2000.0
    assert brain.manifest["contrast_top_band_high"] == 2500.0
    assert abs(contrast_band_adjustment(10.0, 2000, -2.3, 2000.0, 2500.0) - (10.0 - 2.3)) < 1e-9
    assert contrast_band_adjustment(10.0, 1600, -2.3, 2000.0, 2500.0) == 10.0
    assert contrast_band_adjustment(10.0, 2500, -2.3, 2000.0, 2500.0) == 10.0
    assert brain.manifest["highlights_top_band_pull"] == -2.66
    assert brain.manifest["highlights_top_band_low"] == 2500.0
    assert brain.manifest["highlights_top_band_high"] == 3200.0
    assert abs(highlights_band_adjustment(10.0, 2500, -2.66, 2500.0, 3200.0) - (10.0 - 2.66)) < 1e-9
    assert highlights_band_adjustment(10.0, 2000, -2.66, 2500.0, 3200.0) == 10.0
    assert highlights_band_adjustment(10.0, 3200, -2.66, 2500.0, 3200.0) == 10.0
    assert brain.manifest["contrast_upper_band_pull"] == 2.7
    assert brain.manifest["contrast_upper_band_low"] == 2500.0
    assert brain.manifest["contrast_upper_band_high"] == 3200.0
    assert abs(contrast_band_adjustment(10.0, 2500, 2.7, 2500.0, 3200.0) - 12.7) < 1e-9
    assert contrast_band_adjustment(10.0, 2000, 2.7, 2500.0, 3200.0) == 10.0
    assert contrast_band_adjustment(10.0, 3200, 2.7, 2500.0, 3200.0) == 10.0
    assert abs(brain.manifest["contrast_low_band_pull"] - 4.195) < 1e-12
    assert brain.manifest["contrast_low_band_low"] == 320.0
    assert brain.manifest["contrast_low_band_high"] == 400.0
    assert abs(contrast_band_adjustment(10.0, 320, 4.195, 320.0, 400.0) - 14.195) < 1e-9
    assert contrast_band_adjustment(10.0, 250, 4.195, 320.0, 400.0) == 10.0
    assert contrast_band_adjustment(10.0, 400, 4.195, 320.0, 400.0) == 10.0
    assert abs(brain.manifest["contrast_entry_band_pull"] - 1.475) < 1e-12
    assert brain.manifest["contrast_entry_band_low"] == 125.0
    assert brain.manifest["contrast_entry_band_high"] == 160.0
    assert abs(contrast_band_adjustment(10.0, 125, 1.475, 125.0, 160.0) - 11.475) < 1e-9
    assert contrast_band_adjustment(10.0, 100, 1.475, 125.0, 160.0) == 10.0
    assert contrast_band_adjustment(10.0, 160, 1.475, 125.0, 160.0) == 10.0
    assert brain.manifest["contrast_base_band_pull"] == -16.5
    assert brain.manifest["contrast_base_band_low"] == 80.0
    assert brain.manifest["contrast_base_band_high"] == 100.0
    assert contrast_band_adjustment(10.0, 80, -16.5, 80.0, 100.0) == 10.0 - 16.5
    assert contrast_band_adjustment(10.0, 50, -16.5, 80.0, 100.0) == 10.0
    assert contrast_band_adjustment(10.0, 100, -16.5, 80.0, 100.0) == 10.0
    assert abs(brain.manifest["contrast_clip_pull"] - 19.35) < 1e-12
    assert brain.manifest["contrast_clip_threshold"] == 0.008
    assert abs(contrast_clip_adjustment(10.0, 0.028, 19.35, 0.008) - (10.0 + 19.35 * 0.02)) < 1e-9
    assert contrast_clip_adjustment(10.0, 0.008, 19.35, 0.008) == 10.0
    assert contrast_clip_adjustment(10.0, 0.0, 19.35, 0.008) == 10.0
    assert abs(brain.manifest["contrast_span_band_pull"] + 1.46) < 1e-12
    assert brain.manifest["contrast_span_band_low"] == 250.0
    assert brain.manifest["contrast_span_band_high"] == 320.0
    assert abs(contrast_band_adjustment(10.0, 250, -1.46, 250.0, 320.0) - (10.0 - 1.46)) < 1e-9
    assert contrast_band_adjustment(10.0, 200, -1.46, 250.0, 320.0) == 10.0
    assert contrast_band_adjustment(10.0, 320, -1.46, 250.0, 320.0) == 10.0
    assert abs(brain.manifest["contrast_core_band_pull"] - 1.76) < 1e-12
    assert brain.manifest["contrast_core_band_low"] == 400.0
    assert brain.manifest["contrast_core_band_high"] == 500.0
    assert abs(contrast_band_adjustment(10.0, 400, 1.76, 400.0, 500.0) - 11.76) < 1e-9
    assert contrast_band_adjustment(10.0, 320, 1.76, 400.0, 500.0) == 10.0
    assert contrast_band_adjustment(10.0, 500, 1.76, 400.0, 500.0) == 10.0
    assert abs(brain.manifest["contrast_wide_band_pull"] - 1.04) < 1e-12
    assert brain.manifest["contrast_wide_band_low"] == 160.0
    assert brain.manifest["contrast_wide_band_high"] == 200.0
    assert abs(contrast_band_adjustment(10.0, 160, 1.04, 160.0, 200.0) - 11.04) < 1e-9
    assert contrast_band_adjustment(10.0, 125, 1.04, 160.0, 200.0) == 10.0
    assert contrast_band_adjustment(10.0, 200, 1.04, 160.0, 200.0) == 10.0
    assert abs(brain.manifest["contrast_crown_gain"] - 0.40) < 1e-12
    assert abs(brain.manifest["contrast_crown_threshold"] - 64.3) < 1e-12
    assert abs(contrast_cap_adjustment(74.3, 64.3, 0.40) - 70.3) < 1e-9
    assert contrast_cap_adjustment(64.3, 64.3, 0.40) == 64.3
    assert contrast_cap_adjustment(50.0, 64.3, 0.40) == 50.0
    assert abs(brain.manifest["contrast_luma_pull"] - 30.099) < 1e-12
    assert abs(brain.manifest["contrast_luma_threshold"] - 0.194) < 1e-12
    assert abs(contrast_luma_adjustment(10.0, 0.094, 30.099, 0.194) - (10.0 + 30.099 * 0.1)) < 1e-9
    assert contrast_luma_adjustment(10.0, 0.194, 30.099, 0.194) == 10.0
    assert contrast_luma_adjustment(10.0, 0.5, 30.099, 0.194) == 10.0
    assert abs(brain.manifest["contrast_wide_tail_gain"] - 0.783) < 1e-12
    assert abs(brain.manifest["contrast_wide_tail_threshold"] - 51.90) < 1e-12
    assert brain.manifest["contrast_wide_tail_low"] == 160.0
    assert brain.manifest["contrast_wide_tail_high"] == 200.0
    assert abs(contrast_iso_tail_adjustment(61.90, 160, 51.90, 0.783, 160.0, 200.0) - (61.90 + 0.783 * 10.0)) < 1e-9
    assert contrast_iso_tail_adjustment(51.90, 160, 51.90, 0.783, 160.0, 200.0) == 51.90
    assert contrast_iso_tail_adjustment(70.0, 200, 51.90, 0.783, 160.0, 200.0) == 70.0
    assert contrast_iso_tail_adjustment(70.0, 125, 51.90, 0.783, 160.0, 200.0) == 70.0
    assert abs(brain.manifest["contrast_top_clip_pull"] + 347817.0) < 1e-9
    assert abs(brain.manifest["contrast_top_clip_threshold"] - 0.000031) < 1e-12
    assert brain.manifest["contrast_top_clip_low"] == 2000.0
    assert brain.manifest["contrast_top_clip_high"] == 2500.0
    assert abs(contrast_iso_clip_adjustment(10.0, 2000, 0.0, -347817.0, 0.000031, 2000.0, 2500.0) - (10.0 - 347817.0 * 0.000031)) < 1e-6
    assert contrast_iso_clip_adjustment(10.0, 2000, 0.000031, -347817.0, 0.000031, 2000.0, 2500.0) == 10.0
    assert contrast_iso_clip_adjustment(10.0, 2500, 0.0, -347817.0, 0.000031, 2000.0, 2500.0) == 10.0
    assert contrast_iso_clip_adjustment(10.0, 1600, 0.0, -347817.0, 0.000031, 2000.0, 2500.0) == 10.0
    assert brain.manifest["contrast_top_luma_pull"] == 192.0
    assert abs(brain.manifest["contrast_top_luma_threshold"] - 0.195) < 1e-12
    assert brain.manifest["contrast_top_luma_low"] == 2000.0
    assert brain.manifest["contrast_top_luma_high"] == 2500.0
    assert abs(contrast_iso_luma_adjustment(10.0, 2000, 0.095, 192.0, 0.195, 2000.0, 2500.0) - (10.0 + 192.0 * 0.1)) < 1e-9
    assert contrast_iso_luma_adjustment(10.0, 2000, 0.195, 192.0, 0.195, 2000.0, 2500.0) == 10.0
    assert contrast_iso_luma_adjustment(10.0, 2000, 0.4, 192.0, 0.195, 2000.0, 2500.0) == 10.0
    assert contrast_iso_luma_adjustment(10.0, 2500, 0.0, 192.0, 0.195, 2000.0, 2500.0) == 10.0
    assert abs(brain.manifest["contrast_entry_luma_pull"] + 96.3) < 1e-12
    assert abs(brain.manifest["contrast_entry_luma_threshold"] - 0.248) < 1e-12
    assert brain.manifest["contrast_entry_luma_low"] == 125.0
    assert brain.manifest["contrast_entry_luma_high"] == 160.0
    assert abs(contrast_iso_luma_adjustment(10.0, 125, 0.148, -96.3, 0.248, 125.0, 160.0) - (10.0 - 96.3 * 0.1)) < 1e-9
    assert contrast_iso_luma_adjustment(10.0, 125, 0.248, -96.3, 0.248, 125.0, 160.0) == 10.0
    assert contrast_iso_luma_adjustment(10.0, 125, 0.4, -96.3, 0.248, 125.0, 160.0) == 10.0
    assert contrast_iso_luma_adjustment(10.0, 160, 0.1, -96.3, 0.248, 125.0, 160.0) == 10.0
    assert abs(brain.manifest["contrast_band_luma_pull"] - 51.4) < 1e-12
    assert abs(brain.manifest["contrast_band_luma_threshold"] - 0.277) < 1e-12
    assert brain.manifest["contrast_band_luma_low"] == 640.0
    assert brain.manifest["contrast_band_luma_high"] == 800.0
    assert abs(contrast_iso_luma_adjustment(10.0, 640, 0.177, 51.4, 0.277, 640.0, 800.0) - (10.0 + 51.4 * 0.1)) < 1e-9
    assert contrast_iso_luma_adjustment(10.0, 640, 0.277, 51.4, 0.277, 640.0, 800.0) == 10.0
    assert contrast_iso_luma_adjustment(10.0, 640, 0.4, 51.4, 0.277, 640.0, 800.0) == 10.0
    assert contrast_iso_luma_adjustment(10.0, 800, 0.1, 51.4, 0.277, 640.0, 800.0) == 10.0
    assert abs(brain.manifest["contrast_hundred_floor_gain"] - 0.43689) < 1e-12
    assert abs(brain.manifest["contrast_hundred_floor_threshold"] - 45.412) < 1e-12
    assert brain.manifest["contrast_hundred_floor_low"] == 100.0
    assert brain.manifest["contrast_hundred_floor_high"] == 125.0
    assert abs(contrast_iso_floor_adjustment(35.412, 100, 45.412, 0.43689, 100.0, 125.0) - (35.412 + 0.43689 * 10.0)) < 1e-9
    assert contrast_iso_floor_adjustment(45.412, 100, 45.412, 0.43689, 100.0, 125.0) == 45.412
    assert contrast_iso_floor_adjustment(50.0, 100, 45.412, 0.43689, 100.0, 125.0) == 50.0
    assert contrast_iso_floor_adjustment(30.0, 125, 45.412, 0.43689, 100.0, 125.0) == 30.0
    assert abs(brain.manifest["contrast_hundred_clip_pull"] + 959.2511) < 1e-12
    assert abs(brain.manifest["contrast_hundred_clip_threshold"] - 0.0022357) < 1e-12
    assert brain.manifest["contrast_hundred_clip_low"] == 100.0
    assert brain.manifest["contrast_hundred_clip_high"] == 125.0
    assert abs(contrast_iso_clip_adjustment(10.0, 100, 0.0, -959.2511, 0.0022357, 100.0, 125.0) - (10.0 - 959.2511 * 0.0022357)) < 1e-6
    assert contrast_iso_clip_adjustment(10.0, 100, 0.0022357, -959.2511, 0.0022357, 100.0, 125.0) == 10.0
    assert contrast_iso_clip_adjustment(10.0, 100, 0.01, -959.2511, 0.0022357, 100.0, 125.0) == 10.0
    assert contrast_iso_clip_adjustment(10.0, 125, 0.0, -959.2511, 0.0022357, 100.0, 125.0) == 10.0
    assert abs(brain.manifest["contrast_core_clip_pull"] + 75.7586) < 1e-12
    assert brain.manifest["contrast_core_clip_threshold"] == 0.0
    assert brain.manifest["contrast_core_clip_low"] == 400.0
    assert brain.manifest["contrast_core_clip_high"] == 500.0
    assert abs(contrast_iso_hiclip_adjustment(10.0, 400, 0.01, -75.7586, 0.0, 400.0, 500.0) - (10.0 - 75.7586 * 0.01)) < 1e-9
    assert contrast_iso_hiclip_adjustment(10.0, 400, 0.0, -75.7586, 0.0, 400.0, 500.0) == 10.0
    assert contrast_iso_hiclip_adjustment(10.0, 500, 0.01, -75.7586, 0.0, 400.0, 500.0) == 10.0
    assert contrast_iso_hiclip_adjustment(10.0, 320, 0.01, -75.7586, 0.0, 400.0, 500.0) == 10.0
    assert abs(brain.manifest["contrast_entry_floor_gain"] - 4.82865) < 1e-12
    assert abs(brain.manifest["contrast_entry_floor_threshold"] - 40.834) < 1e-12
    assert brain.manifest["contrast_entry_floor_low"] == 125.0
    assert brain.manifest["contrast_entry_floor_high"] == 160.0
    assert abs(contrast_iso_floor_adjustment(30.834, 125, 40.834, 4.82865, 125.0, 160.0) - (30.834 + 4.82865 * 10.0)) < 1e-6
    assert contrast_iso_floor_adjustment(40.834, 125, 40.834, 4.82865, 125.0, 160.0) == 40.834
    assert contrast_iso_floor_adjustment(50.0, 125, 40.834, 4.82865, 125.0, 160.0) == 50.0
    assert contrast_iso_floor_adjustment(20.0, 160, 40.834, 4.82865, 125.0, 160.0) == 20.0
    assert brain.manifest["shadows_upper_band_pull"] == 1.65
    assert brain.manifest["shadows_upper_band_low"] == 2000.0
    assert brain.manifest["shadows_upper_band_high"] == 2500.0
    assert abs(shadows_band_adjustment(10.0, 2000, 1.65, 2000.0, 2500.0) - 11.65) < 1e-9
    assert shadows_band_adjustment(10.0, 1600, 1.65, 2000.0, 2500.0) == 10.0
    assert shadows_band_adjustment(10.0, 2500, 1.65, 2000.0, 2500.0) == 10.0
    assert brain.manifest["tint_upper_band_pull"] == 3.1
    assert brain.manifest["tint_upper_band_low"] == 2000.0
    assert brain.manifest["tint_upper_band_high"] == 2500.0
    assert abs(tint_band_adjustment(10.0, 2000, 3.1, 2000.0, 2500.0) - 13.1) < 1e-9
    assert tint_band_adjustment(10.0, 1600, 3.1, 2000.0, 2500.0) == 10.0
    assert tint_band_adjustment(10.0, 2500, 3.1, 2000.0, 2500.0) == 10.0
    assert brain.manifest["shadows_base_band_pull"] == -1.37
    assert brain.manifest["shadows_base_band_low"] == 200.0
    assert brain.manifest["shadows_base_band_high"] == 250.0
    assert abs(shadows_band_adjustment(10.0, 200, -1.37, 200.0, 250.0) - (10.0 - 1.37)) < 1e-9
    assert shadows_band_adjustment(10.0, 160, -1.37, 200.0, 250.0) == 10.0
    assert shadows_band_adjustment(10.0, 250, -1.37, 200.0, 250.0) == 10.0
    assert abs(brain.manifest["shadows_entry_band_pull"] - 0.923) < 1e-12
    assert brain.manifest["shadows_entry_band_low"] == 100.0
    assert brain.manifest["shadows_entry_band_high"] == 125.0
    assert abs(shadows_band_adjustment(10.0, 100, 0.923, 100.0, 125.0) - 10.923) < 1e-9
    assert shadows_band_adjustment(10.0, 80, 0.923, 100.0, 125.0) == 10.0
    assert shadows_band_adjustment(10.0, 125, 0.923, 100.0, 125.0) == 10.0
    assert abs(brain.manifest["shadows_peak_band_pull"] + 7.126) < 1e-12
    assert brain.manifest["shadows_peak_band_low"] == 3200.0
    assert brain.manifest["shadows_peak_band_high"] == 12800.0
    assert abs(shadows_band_adjustment(10.0, 3200, -7.126, 3200.0, 12800.0) - (10.0 - 7.126)) < 1e-9
    assert shadows_band_adjustment(10.0, 2500, -7.126, 3200.0, 12800.0) == 10.0
    assert shadows_band_adjustment(10.0, 12800, -7.126, 3200.0, 12800.0) == 10.0
    assert abs(brain.manifest["shadows_mid_band_pull"] - 1.278) < 1e-12
    assert brain.manifest["shadows_mid_band_low"] == 640.0
    assert brain.manifest["shadows_mid_band_high"] == 800.0
    assert abs(shadows_band_adjustment(10.0, 640, 1.278, 640.0, 800.0) - 11.278) < 1e-9
    assert shadows_band_adjustment(10.0, 500, 1.278, 640.0, 800.0) == 10.0
    assert shadows_band_adjustment(10.0, 800, 1.278, 640.0, 800.0) == 10.0
    assert abs(brain.manifest["shadows_open_band_pull"] + 5.86) < 1e-12
    assert brain.manifest["shadows_open_band_low"] == 80.0
    assert brain.manifest["shadows_open_band_high"] == 100.0
    assert abs(shadows_band_adjustment(10.0, 80, -5.86, 80.0, 100.0) - (10.0 - 5.86)) < 1e-9
    assert shadows_band_adjustment(10.0, 50, -5.86, 80.0, 100.0) == 10.0
    assert shadows_band_adjustment(10.0, 100, -5.86, 80.0, 100.0) == 10.0
    assert abs(brain.manifest["shadows_luma_pull"] - 33.5) < 1e-12
    assert brain.manifest["shadows_luma_threshold"] == 0.55
    assert abs(shadows_luma_adjustment(10.0, 0.75, 33.5, 0.55) - (10.0 + 33.5 * 0.2)) < 1e-9
    assert shadows_luma_adjustment(10.0, 0.55, 33.5, 0.55) == 10.0
    assert shadows_luma_adjustment(10.0, 0.40, 33.5, 0.55) == 10.0
    assert abs(brain.manifest["shadows_high_band_pull"] - 1.75) < 1e-12
    assert brain.manifest["shadows_high_band_low"] == 1600.0
    assert brain.manifest["shadows_high_band_high"] == 2000.0
    assert abs(shadows_band_adjustment(10.0, 1600, 1.75, 1600.0, 2000.0) - 11.75) < 1e-9
    assert shadows_band_adjustment(10.0, 1250, 1.75, 1600.0, 2000.0) == 10.0
    assert shadows_band_adjustment(10.0, 2000, 1.75, 1600.0, 2000.0) == 10.0
    assert abs(brain.manifest["shadows_span_band_pull"] + 2.41) < 1e-12
    assert brain.manifest["shadows_span_band_low"] == 320.0
    assert brain.manifest["shadows_span_band_high"] == 400.0
    assert abs(shadows_band_adjustment(10.0, 320, -2.41, 320.0, 400.0) - (10.0 - 2.41)) < 1e-9
    assert shadows_band_adjustment(10.0, 250, -2.41, 320.0, 400.0) == 10.0
    assert shadows_band_adjustment(10.0, 400, -2.41, 320.0, 400.0) == 10.0
    assert abs(brain.manifest["shadows_early_band_pull"] + 0.82) < 1e-12
    assert brain.manifest["shadows_early_band_low"] == 125.0
    assert brain.manifest["shadows_early_band_high"] == 160.0
    assert abs(shadows_band_adjustment(10.0, 125, -0.82, 125.0, 160.0) - (10.0 - 0.82)) < 1e-9
    assert shadows_band_adjustment(10.0, 100, -0.82, 125.0, 160.0) == 10.0
    assert shadows_band_adjustment(10.0, 160, -0.82, 125.0, 160.0) == 10.0
    assert brain.manifest["tint_high_band_pull"] == 3.59
    assert brain.manifest["tint_high_band_low"] == 1600.0
    assert brain.manifest["tint_high_band_high"] == 2000.0
    assert abs(tint_band_adjustment(10.0, 1600, 3.59, 1600.0, 2000.0) - 13.59) < 1e-9
    assert tint_band_adjustment(10.0, 1250, 3.59, 1600.0, 2000.0) == 10.0
    assert tint_band_adjustment(10.0, 2000, 3.59, 1600.0, 2000.0) == 10.0
    assert abs(brain.manifest["tint_low_band_pull"] + 3.126) < 1e-12
    assert brain.manifest["tint_low_band_low"] == 320.0
    assert brain.manifest["tint_low_band_high"] == 400.0
    assert abs(tint_band_adjustment(10.0, 320, -3.126, 320.0, 400.0) - (10.0 - 3.126)) < 1e-9
    assert tint_band_adjustment(10.0, 250, -3.126, 320.0, 400.0) == 10.0
    assert tint_band_adjustment(10.0, 400, -3.126, 320.0, 400.0) == 10.0
    assert abs(brain.manifest["tint_next_band_pull"] + 6.76) < 1e-12
    assert brain.manifest["tint_next_band_low"] == 800.0
    assert brain.manifest["tint_next_band_high"] == 1000.0
    assert abs(tint_band_adjustment(10.0, 800, -6.76, 800.0, 1000.0) - (10.0 - 6.76)) < 1e-9
    assert tint_band_adjustment(10.0, 640, -6.76, 800.0, 1000.0) == 10.0
    assert tint_band_adjustment(10.0, 1000, -6.76, 800.0, 1000.0) == 10.0
    assert abs(brain.manifest["tint_peak_band_pull"] + 3.28) < 1e-12
    assert brain.manifest["tint_peak_band_low"] == 3200.0
    assert brain.manifest["tint_peak_band_high"] == 12800.0
    assert abs(tint_band_adjustment(10.0, 3200, -3.28, 3200.0, 12800.0) - (10.0 - 3.28)) < 1e-9
    assert tint_band_adjustment(10.0, 2500, -3.28, 3200.0, 12800.0) == 10.0
    assert tint_band_adjustment(10.0, 12800, -3.28, 3200.0, 12800.0) == 10.0
    assert abs(brain.manifest["tint_open_band_pull"] - 8.41) < 1e-12
    assert brain.manifest["tint_open_band_low"] == 80.0
    assert brain.manifest["tint_open_band_high"] == 100.0
    assert abs(tint_band_adjustment(10.0, 80, 8.41, 80.0, 100.0) - 18.41) < 1e-9
    assert tint_band_adjustment(10.0, 50, 8.41, 80.0, 100.0) == 10.0
    assert tint_band_adjustment(10.0, 100, 8.41, 80.0, 100.0) == 10.0
    assert abs(brain.manifest["tint_entry_band_pull"] + 0.34) < 1e-12
    assert brain.manifest["tint_entry_band_low"] == 100.0
    assert brain.manifest["tint_entry_band_high"] == 125.0
    assert abs(tint_band_adjustment(10.0, 100, -0.34, 100.0, 125.0) - (10.0 - 0.34)) < 1e-9
    assert tint_band_adjustment(10.0, 80, -0.34, 100.0, 125.0) == 10.0
    assert tint_band_adjustment(10.0, 125, -0.34, 100.0, 125.0) == 10.0
    assert abs(brain.manifest["tint_ultra_band_pull"] - 13.7) < 1e-12
    assert brain.manifest["tint_ultra_band_low"] == 12800.0
    assert brain.manifest["tint_ultra_band_high"] == 25600.0
    assert abs(tint_band_adjustment(10.0, 12800, 13.7, 12800.0, 25600.0) - 23.7) < 1e-9
    assert tint_band_adjustment(10.0, 3200, 13.7, 12800.0, 25600.0) == 10.0
    assert tint_band_adjustment(10.0, 25600, 13.7, 12800.0, 25600.0) == 10.0
    assert abs(brain.manifest["tint_base_band_pull"] - 0.42) < 1e-12
    assert brain.manifest["tint_base_band_low"] == 200.0
    assert brain.manifest["tint_base_band_high"] == 250.0
    assert abs(tint_band_adjustment(10.0, 200, 0.42, 200.0, 250.0) - 10.42) < 1e-9
    assert tint_band_adjustment(10.0, 160, 0.42, 200.0, 250.0) == 10.0
    assert tint_band_adjustment(10.0, 250, 0.42, 200.0, 250.0) == 10.0
    assert abs(brain.manifest["tint_wide_band_pull"] - 3.32) < 1e-12
    assert brain.manifest["tint_wide_band_low"] == 1000.0
    assert brain.manifest["tint_wide_band_high"] == 1250.0
    assert abs(tint_band_adjustment(10.0, 1000, 3.32, 1000.0, 1250.0) - 13.32) < 1e-9
    assert tint_band_adjustment(10.0, 800, 3.32, 1000.0, 1250.0) == 10.0
    assert tint_band_adjustment(10.0, 1250, 3.32, 1000.0, 1250.0) == 10.0
    assert abs(highlights_highkey_adjustment(10.0, 0.75, 44.0) - 1.2) < 1e-6
    assert highlights_highkey_adjustment(10.0, 0.40, 44.0) == 10.0
    assert brain.manifest["shadows_reg_lambda"] == 26.0
    assert brain.manifest["tint_reg_lambda"] == 34.0
    assert brain.manifest["tint_colsample"] == 0.35
    assert brain.manifest["tint_learning_rate"] == 0.07
    assert brain.manifest["tint_rounds"] == 240
    assert brain.manifest["tint_feature_fraction_seed"] == 42
    assert brain.manifest["whites_tint"] == "baseline"
    assert brain.tint_baseline is not None
    assert brain.tint_baseline.num_feature() == 80
    assert brain.manifest["huber_alpha"]["Blacks2012"] == 4.0
    assert brain.manifest["highlights_hold"] == "baseline"
    assert brain.manifest["shadows_baseline_temperature"] == "baseline"
    assert brain.manifest["tint_temperature"] == "baseline"
    assert brain.manifest["shadows_temperature"] == "baseline"
    assert brain.temperature_baseline is not None
    assert brain.temperature_baseline.num_feature() == 112
    assert brain.manifest["temperature_space"] == "mired"
    assert brain.manifest["temperature_tail"] == "cast_luma"
    assert brain.manifest["temperature_contrast"] == "baseline"
    assert brain.manifest["huber_alpha"]["Temperature"] == 160.0
    assert brain.manifest["whites_shadows"] == "baseline"
    assert brain.regressors["Temperature"].num_feature() == 114
    assert brain.regressors["Highlights2012"].num_feature() == 116
    assert brain.highlights_baseline is not None
    assert brain.highlights_baseline.num_feature() == 113
    assert brain.regressors["Shadows2012"].num_feature() == 118
    assert brain.regressors["Whites2012"].num_feature() == 114
    assert brain.regressors["Contrast2012"].num_feature() == 117
    assert brain.contrast_baseline is not None
    assert brain.contrast_baseline.num_feature() == 112
    assert brain.shadows_baseline is not None
    assert brain.shadows_baseline.num_feature() == 117
    assert brain.regressors["Tint"].num_feature() == 80
    assert brain.regressors["Blacks2012"].num_feature() == 111
    scores = brain.predict_sliders(
        np.zeros(16, dtype=np.float32),
        {},
        {"pixels_available": False, "mean_luma": 0.4, "iso": 200, "as_shot_temp": 5200, "as_shot_tint": 0},
    )
    assert set(scores) >= {"Exposure2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012"}
    assert brain.dir.resolve() == shipped_brain_dir().resolve()
    assert not (tmp_path / "models" / "brains" / "manifest.json").exists()
    prior = brain.manifest["exposure_prior"]
    assert prior["slope"] == -3.941358
    assert prior["global_mean"] == 0.9193
    assert "shoot_means" not in prior
    sat = brain.regressors["Saturation"]
    pred = float(sat.predict(np.zeros((1, sat.num_feature()), dtype=np.float32))[0])
    assert abs(pred - (-5.13906)) < 1e-4
    assert brain.ranker is not None


def test_temperature_mired_delta_roundtrips_near_daylight():
    from aos_engine.train import temperature_mired_absolute, temperature_mired_target

    signals = {"as_shot_temp": 5500.0}
    assert abs(temperature_mired_absolute(0.0, signals) - 5500.0) < 1e-3
    delta = temperature_mired_target(6000.0, signals)
    assert abs(temperature_mired_absolute(delta, signals) - 6000.0) < 1e-3
    # 66 mired is the local 2000 K slope at 5500 K (2000 * 1e6 / 5500^2),
    # not the finite step from 5500 K to 7500 K, which is about 48.5 mired.
    local = 2000.0 * 1.0e6 / (5500.0 ** 2)
    assert abs(local - 66.0) < 0.2
    finite = temperature_mired_target(7500.0, signals)
    assert abs(finite - (1.0e6 / 7500.0 - 1.0e6 / 5500.0)) < 1e-6
    assert abs(temperature_mired_absolute(finite, signals) - 7500.0) < 1e-3


def test_synthetic_fixture_in_the_data_dir_yields_to_the_shipped_head(tmp_path, monkeypatch):
    monkeypatch.delenv("AOS_BRAIN_DIR", raising=False)
    monkeypatch.delenv("AOS_BRAIN_SOURCE", raising=False)
    stale = tmp_path / "models" / "brains"
    stale.mkdir(parents=True)
    (stale / "manifest.json").write_text(
        json.dumps({"version": "lgbm-fixture-1.0.0", "data_source": "synthetic-fixture"}),
        encoding="utf-8",
    )
    assert resolve_brain_dir(tmp_path).resolve() == shipped_brain_dir().resolve()
    brain = Brain(tmp_path)
    assert brain.version == "lgbm-personal-catalog-1.227.0"


def test_refit_writes_the_data_dir_and_leaves_the_shipped_head(tmp_path, monkeypatch):
    monkeypatch.delenv("AOS_BRAIN_DIR", raising=False)
    monkeypatch.delenv("AOS_BRAIN_SOURCE", raising=False)
    shipped = shipped_brain_dir() / "Saturation.txt"
    before = shipped.read_bytes()
    brain = Brain(tmp_path)
    manifest = brain.refit()
    assert shipped.read_bytes() == before
    assert manifest["version"] == "lgbm-fixture-1.0.0"
    assert (tmp_path / "models" / "brains" / "manifest.json").is_file()
    assert brain.dir.resolve() == (tmp_path / "models" / "brains").resolve()


def test_slider_matrix_appends_base_stats_only_for_the_wide_head():
    packed = np.zeros(76, dtype=np.float32)
    stats = np.arange(BASE_RENDER_STATS, dtype=np.float32)
    narrow = slider_matrix(packed, {"base_stats": stats}, 76)
    assert narrow.shape == (1, 76)
    wide = slider_matrix(packed, {"base_stats": stats}, 76 + BASE_RENDER_STATS)
    assert wide.shape == (1, 110)
    assert float(wide[0, -1]) == float(stats[-1])
    missing = slider_matrix(packed, {}, 110)
    assert float(missing[0, -1]) == 0.0
    packed[6] = 0.25
    packed[8] = 1.2
    packed[11] = 0.5
    wider = slider_matrix(packed, {"base_stats": stats}, 76 + BASE_RENDER_STATS + 2)
    assert wider.shape == (1, 112)
    flat = (1.0 - 0.25) * 0.5
    assert abs(float(wider[0, 110]) - flat) < 1e-6
    assert abs(float(wider[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    packed[4] = 0.3
    exposure_clip = slider_matrix(
        packed,
        {"base_stats": stats, "mean_luma": 0.4},
        76 + BASE_RENDER_STATS + 3,
        slider="Exposure2012",
    )
    assert exposure_clip.shape == (1, 113)
    assert abs(float(exposure_clip[0, 112]) - 0.3 * 0.4) < 1e-6
    contrast = slider_matrix(packed, {"base_stats": stats}, 76 + BASE_RENDER_STATS + 2, slider="Contrast2012")
    assert abs(float(contrast[0, 110]) - flat) < 1e-6
    assert abs(float(contrast[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    tint = slider_matrix(packed, None, 78, slider="Tint")
    assert tint.shape == (1, 78)
    assert abs(float(tint[0, 76]) - flat) < 1e-6
    assert abs(float(tint[0, 77]) - (1.2 - 1.0) * flat) < 1e-6
    tint_temp = slider_matrix(packed, {"predicted_temperature": 420.0}, 79, slider="Tint")
    assert tint_temp.shape == (1, 79)
    assert abs(float(tint_temp[0, 76]) - flat) < 1e-6
    assert abs(float(tint_temp[0, 77]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(tint_temp[0, 78]) - 420.0) < 1e-6
    tint_luma = slider_matrix(
        packed,
        {"predicted_temperature": 420.0, "mean_luma": 0.4},
        80,
        slider="Tint",
    )
    assert tint_luma.shape == (1, 80)
    assert abs(float(tint_luma[0, 76]) - flat) < 1e-6
    assert abs(float(tint_luma[0, 77]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(tint_luma[0, 78]) - (1.2 - 1.0) * 0.4) < 1e-6
    assert abs(float(tint_luma[0, 79]) - 420.0) < 1e-6
    tint_held = slider_matrix(
        packed,
        {"predicted_temperature": 420.0, "predicted_temperature_baseline": 5100.0, "mean_luma": 0.4, "tint_temperature": "baseline"},
        80,
        slider="Tint",
    )
    assert abs(float(tint_held[0, 79]) - 5100.0) < 1e-6
    chained = slider_matrix(packed, {"base_stats": stats, "predicted_exposure": -0.4}, 76 + BASE_RENDER_STATS + 1)
    assert chained.shape == (1, 111)
    assert abs(float(chained[0, -1]) - (-0.4)) < 1e-6
    packed[5] = 0.3
    blacks = slider_matrix(packed, {"base_stats": stats}, 76 + BASE_RENDER_STATS + 1, slider="Blacks2012")
    assert blacks.shape == (1, 111)
    assert abs(float(blacks[0, -1]) - (1.2 - 1.0) * 0.3) < 1e-6
    blacks_exposure = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_exposure": -0.4},
        76 + BASE_RENDER_STATS + 2,
        slider="Blacks2012",
    )
    assert blacks_exposure.shape == (1, 112)
    assert abs(float(blacks_exposure[0, 110]) - (1.2 - 1.0) * 0.3) < 1e-6
    assert abs(float(blacks_exposure[0, 111]) - (-0.4)) < 1e-6
    tempered = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_contrast": 18.0},
        76 + BASE_RENDER_STATS + 1,
        slider="Temperature",
    )
    assert tempered.shape == (1, 111)
    assert abs(float(tempered[0, -1]) - 18.0) < 1e-6
    cast_luma = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_contrast": 18.0,
            "mean_luma": 0.4,
            "temperature_tail": "cast_luma",
        },
        76 + BASE_RENDER_STATS + 2,
        slider="Temperature",
    )
    assert cast_luma.shape == (1, 112)
    assert abs(float(cast_luma[0, 110]) - (1.2 - 1.0) * 0.4) < 1e-6
    assert abs(float(cast_luma[0, 111]) - 18.0) < 1e-6
    held_contrast = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_contrast": 18.0,
            "predicted_contrast_baseline": 9.0,
            "mean_luma": 0.4,
            "temperature_tail": "cast_luma",
            "temperature_contrast": "baseline",
        },
        76 + BASE_RENDER_STATS + 2,
        slider="Temperature",
    )
    assert abs(float(held_contrast[0, 111]) - 9.0) < 1e-6
    log_luma = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_contrast_baseline": 9.0,
            "mean_luma": 0.4,
            "temperature_tail": "cast_luma",
            "temperature_contrast": "baseline",
            "temperature_log_luma": True,
        },
        76 + BASE_RENDER_STATS + 3,
        slider="Temperature",
    )
    assert log_luma.shape == (1, 113)
    assert abs(float(log_luma[0, 110]) - (1.2 - 1.0) * 0.4) < 1e-6
    assert abs(float(log_luma[0, 111]) - 9.0) < 1e-6
    assert abs(float(log_luma[0, 112]) - (np.log(1.2) * 0.4)) < 1e-6
    scored_contrast = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_contrast": 21.0,
            "predicted_contrast_baseline": 9.0,
            "mean_luma": 0.4,
            "temperature_tail": "cast_luma",
            "temperature_contrast": "baseline",
            "temperature_log_luma": True,
        },
        76 + BASE_RENDER_STATS + 4,
        slider="Temperature",
    )
    assert scored_contrast.shape == (1, 114)
    assert abs(float(scored_contrast[0, 111]) - 9.0) < 1e-6
    assert abs(float(scored_contrast[0, 113]) - 21.0) < 1e-6
    tempered_tint = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_contrast_baseline": 9.0,
            "predicted_tint": 7.0,
            "mean_luma": 0.4,
            "temperature_tail": "cast_luma",
            "temperature_contrast": "baseline",
        },
        76 + BASE_RENDER_STATS + 3,
        slider="Temperature",
    )
    assert tempered_tint.shape == (1, 113)
    assert abs(float(tempered_tint[0, 110]) - (1.2 - 1.0) * 0.4) < 1e-6
    assert abs(float(tempered_tint[0, 111]) - 9.0) < 1e-6
    assert abs(float(tempered_tint[0, 112]) - 7.0) < 1e-6
    contrast_exposure = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_exposure": -0.4},
        76 + BASE_RENDER_STATS + 3,
        slider="Contrast2012",
    )
    assert contrast_exposure.shape == (1, 113)
    assert abs(float(contrast_exposure[0, 110]) - flat) < 1e-6
    assert abs(float(contrast_exposure[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(contrast_exposure[0, 112]) - (-0.4)) < 1e-6
    packed[4] = 0.25
    contrast_clip = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_exposure": -0.4, "mean_luma": 0.4},
        76 + BASE_RENDER_STATS + 4,
        slider="Contrast2012",
    )
    assert contrast_clip.shape == (1, 114)
    assert abs(float(contrast_clip[0, 110]) - flat) < 1e-6
    assert abs(float(contrast_clip[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(contrast_clip[0, 112]) - 0.25 * 0.4) < 1e-6
    assert abs(float(contrast_clip[0, 113]) - (-0.4)) < 1e-6
    contrast_log = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_exposure": -0.4, "mean_luma": 0.4},
        76 + BASE_RENDER_STATS + 5,
        slider="Contrast2012",
    )
    assert contrast_log.shape == (1, 115)
    assert abs(float(contrast_log[0, 112]) - 0.25 * 0.4) < 1e-6
    assert abs(float(contrast_log[0, 113]) - (-0.4)) < 1e-6
    assert abs(float(contrast_log[0, 114]) - (np.log(1.2) * 0.4)) < 1e-6
    tempered_shadow = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_contrast": 18.0, "predicted_shadows": 7.0},
        76 + BASE_RENDER_STATS + 2,
        slider="Temperature",
    )
    assert tempered_shadow.shape == (1, 112)
    assert abs(float(tempered_shadow[0, -2]) - 18.0) < 1e-6
    assert abs(float(tempered_shadow[0, -1]) - 7.0) < 1e-6
    followed = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_exposure": -0.4, "predicted_highlights": 12.0},
        76 + BASE_RENDER_STATS + 2,
        slider="Whites2012",
    )
    assert followed.shape == (1, 112)
    assert abs(float(followed[0, -2]) - (-0.4)) < 1e-6
    assert abs(float(followed[0, -1]) - 12.0) < 1e-6
    shadowed = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_exposure": -0.4, "predicted_highlights": 12.0},
        76 + BASE_RENDER_STATS + 2,
        slider="Shadows2012",
    )
    assert shadowed.shape == (1, 112)
    assert abs(float(shadowed[0, -2]) - (-0.4)) < 1e-6
    assert abs(float(shadowed[0, -1]) - 12.0) < 1e-6
    shadow_flat = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_exposure": -0.4, "predicted_highlights": 12.0},
        76 + BASE_RENDER_STATS + 4,
        slider="Shadows2012",
    )
    assert shadow_flat.shape == (1, 114)
    assert abs(float(shadow_flat[0, 110]) - flat) < 1e-6
    assert abs(float(shadow_flat[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(shadow_flat[0, 112]) - (-0.4)) < 1e-6
    assert abs(float(shadow_flat[0, 113]) - 12.0) < 1e-6
    shadow_contrast = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_contrast": 18.0,
        },
        76 + BASE_RENDER_STATS + 5,
        slider="Shadows2012",
    )
    assert shadow_contrast.shape == (1, 115)
    assert abs(float(shadow_contrast[0, 110]) - flat) < 1e-6
    assert abs(float(shadow_contrast[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(shadow_contrast[0, 112]) - (-0.4)) < 1e-6
    assert abs(float(shadow_contrast[0, 113]) - 12.0) < 1e-6
    assert abs(float(shadow_contrast[0, 114]) - 18.0) < 1e-6
    shadow_temp = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_contrast": 18.0,
            "predicted_temperature": 6400.0,
        },
        76 + BASE_RENDER_STATS + 6,
        slider="Shadows2012",
    )
    assert shadow_temp.shape == (1, 116)
    assert abs(float(shadow_temp[0, 110]) - flat) < 1e-6
    assert abs(float(shadow_temp[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(shadow_temp[0, 112]) - (-0.4)) < 1e-6
    assert abs(float(shadow_temp[0, 113]) - 12.0) < 1e-6
    assert abs(float(shadow_temp[0, 114]) - 18.0) < 1e-6
    assert abs(float(shadow_temp[0, 115]) - 6400.0) < 1e-6
    shadow_cast = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_contrast": 18.0,
            "predicted_temperature": 6400.0,
            "mean_luma": 0.4,
        },
        76 + BASE_RENDER_STATS + 7,
        slider="Shadows2012",
    )
    assert shadow_cast.shape == (1, 117)
    assert abs(float(shadow_cast[0, 110]) - flat) < 1e-6
    assert abs(float(shadow_cast[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(shadow_cast[0, 112]) - (1.2 - 1.0) * 0.4) < 1e-6
    assert abs(float(shadow_cast[0, 113]) - (-0.4)) < 1e-6
    assert abs(float(shadow_cast[0, 114]) - 12.0) < 1e-6
    assert abs(float(shadow_cast[0, 115]) - 18.0) < 1e-6
    assert abs(float(shadow_cast[0, 116]) - 6400.0) < 1e-6
    shadow_held = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_contrast": 18.0,
            "predicted_temperature": 6400.0,
            "predicted_temperature_baseline": 5500.0,
            "mean_luma": 0.4,
            "shadows_temperature": "baseline",
        },
        76 + BASE_RENDER_STATS + 7,
        slider="Shadows2012",
    )
    assert abs(float(shadow_held[0, 116]) - 5500.0) < 1e-6
    shadow_side = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_contrast_baseline": 14.0,
            "predicted_temperature": 6400.0,
            "predicted_temperature_baseline": 5500.0,
            "mean_luma": 0.4,
            "shadows_temperature": "baseline",
            "shadows_contrast": "baseline",
        },
        76 + BASE_RENDER_STATS + 7,
        slider="Shadows2012",
    )
    assert abs(float(shadow_side[0, 115]) - 14.0) < 1e-6
    assert abs(float(shadow_side[0, 116]) - 6400.0) < 1e-6
    shadow_side_kelvin = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_contrast_baseline": 14.0,
            "predicted_temperature": 6400.0,
            "predicted_temperature_baseline": 5500.0,
            "mean_luma": 0.4,
            "shadows_contrast": "baseline",
            "shadows_baseline_temperature": "baseline",
        },
        76 + BASE_RENDER_STATS + 7,
        slider="Shadows2012",
    )
    assert abs(float(shadow_side_kelvin[0, 116]) - 5500.0) < 1e-6
    shadow_held_highlights = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_highlights_baseline": 4.0,
            "predicted_contrast": 18.0,
            "predicted_temperature_baseline": 5500.0,
            "mean_luma": 0.4,
            "shadows_temperature": "baseline",
            "shadows_highlights": "baseline",
        },
        76 + BASE_RENDER_STATS + 7,
        slider="Shadows2012",
    )
    assert abs(float(shadow_held_highlights[0, 114]) - 4.0) < 1e-6
    shadow_contrast_held = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_contrast": 18.0,
            "predicted_contrast_held": 11.0,
            "predicted_temperature_baseline": 5500.0,
            "mean_luma": 0.4,
            "shadows_temperature": "baseline",
            "shadows_contrast_held": "held",
        },
        76 + BASE_RENDER_STATS + 7,
        slider="Shadows2012",
    )
    assert abs(float(shadow_contrast_held[0, 115]) - 11.0) < 1e-6
    assert abs(float(shadow_contrast_held[0, 116]) - 5500.0) < 1e-6
    highlights = slider_matrix(
        packed,
        {"base_stats": stats, "predicted_exposure": -0.4},
        76 + BASE_RENDER_STATS + 3,
        slider="Highlights2012",
    )
    assert highlights.shape == (1, 113)
    assert abs(float(highlights[0, 110]) - flat) < 1e-6
    assert abs(float(highlights[0, 111]) - (1.2 - 1.0) * flat) < 1e-6
    assert abs(float(highlights[0, 112]) - (-0.4)) < 1e-6
    highlights_contrast = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_contrast": 18.0,
            "mean_luma": 0.4,
        },
        76 + BASE_RENDER_STATS + 5,
        slider="Highlights2012",
    )
    assert highlights_contrast.shape == (1, 115)
    assert abs(float(highlights_contrast[0, 113]) - (-0.4)) < 1e-6
    assert abs(float(highlights_contrast[0, 114]) - 18.0) < 1e-6
    highlights_log = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "mean_luma": 0.4,
            "highlights_log_luma": True,
        },
        76 + BASE_RENDER_STATS + 5,
        slider="Highlights2012",
    )
    assert highlights_log.shape == (1, 115)
    assert abs(float(highlights_log[0, 113]) - (-0.4)) < 1e-6
    assert abs(float(highlights_log[0, 114]) - (np.log(1.2) * 0.4)) < 1e-6
    highlights_scored_exposure = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_exposure_scored": -0.25,
            "mean_luma": 0.4,
            "highlights_log_luma": True,
            "highlights_exposure": "scored",
        },
        76 + BASE_RENDER_STATS + 5,
        slider="Highlights2012",
    )
    assert abs(float(highlights_scored_exposure[0, 113]) - (-0.25)) < 1e-6
    assert abs(float(highlights_scored_exposure[0, 114]) - (np.log(1.2) * 0.4)) < 1e-6
    highlights_spread = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_exposure_scored": -0.25,
            "mean_luma": 0.4,
            "highlights_log_luma": True,
            "highlights_exposure": "scored",
            "highlights_spread": "p90_p10",
        },
        76 + BASE_RENDER_STATS + 6,
        slider="Highlights2012",
    )
    hist = np.asarray(stats[:8], dtype=np.float64).reshape(1, 8)
    from aos_engine.brains import _hist_percentile

    expected_spread = float(_hist_percentile(hist, 0.90)[0] - _hist_percentile(hist, 0.10)[0])
    assert highlights_spread.shape == (1, 116)
    assert abs(float(highlights_spread[0, 113]) - (-0.25)) < 1e-6
    assert abs(float(highlights_spread[0, 115]) - expected_spread) < 1e-6
    tone_spread = float(_hist_percentile(hist, 0.50)[0] - _hist_percentile(hist, 0.01)[0])
    contrast_spread = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.25,
            "mean_luma": 0.4,
            "tone_spread": "p50_p01",
        },
        76 + BASE_RENDER_STATS + 6,
        slider="Contrast2012",
    )
    assert contrast_spread.shape == (1, 116)
    assert abs(float(contrast_spread[0, 113]) - (-0.25)) < 1e-6
    assert abs(float(contrast_spread[0, 115]) - tone_spread) < 1e-6
    contrast_temp = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.25,
            "predicted_temperature_baseline": 6200.0,
            "mean_luma": 0.4,
            "tone_spread": "p50_p01",
        },
        76 + BASE_RENDER_STATS + 7,
        slider="Contrast2012",
    )
    assert contrast_temp.shape == (1, 117)
    assert abs(float(contrast_temp[0, 115]) - tone_spread) < 1e-6
    assert abs(float(contrast_temp[0, 116]) - 6200.0) < 1e-6
    shadows_spread = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.25,
            "predicted_highlights_baseline": 4.0,
            "predicted_contrast_held": 12.0,
            "predicted_temperature_baseline": 80.0,
            "mean_luma": 0.4,
            "shadows_highlights": "baseline",
            "shadows_contrast_held": "held",
            "shadows_temperature": "baseline",
            "tone_spread": "p50_p01",
        },
        76 + BASE_RENDER_STATS + 8,
        slider="Shadows2012",
    )
    assert shadows_spread.shape == (1, 118)
    assert abs(float(shadows_spread[0, 113]) - (-0.25)) < 1e-6
    assert abs(float(shadows_spread[0, 117]) - tone_spread) < 1e-6
    whites_shadow = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_shadows": 8.0,
        },
        76 + BASE_RENDER_STATS + 3,
        slider="Whites2012",
    )
    assert whites_shadow.shape == (1, 113)
    assert abs(float(whites_shadow[0, 110]) - (-0.4)) < 1e-6
    assert abs(float(whites_shadow[0, 111]) - 12.0) < 1e-6
    assert abs(float(whites_shadow[0, 112]) - 8.0) < 1e-6
    whites_tint = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_shadows": 8.0,
            "predicted_tint": 3.5,
        },
        76 + BASE_RENDER_STATS + 4,
        slider="Whites2012",
    )
    assert whites_tint.shape == (1, 114)
    assert abs(float(whites_tint[0, 110]) - (-0.4)) < 1e-6
    assert abs(float(whites_tint[0, 111]) - 12.0) < 1e-6
    assert abs(float(whites_tint[0, 112]) - 8.0) < 1e-6
    assert abs(float(whites_tint[0, 113]) - 3.5) < 1e-6
    whites_held = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_shadows": 8.0,
            "predicted_shadows_baseline": 4.0,
            "predicted_tint": 3.5,
            "whites_shadows": "baseline",
        },
        76 + BASE_RENDER_STATS + 4,
        slider="Whites2012",
    )
    assert abs(float(whites_held[0, 112]) - 4.0) < 1e-6
    whites_tint_held = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_shadows_baseline": 4.0,
            "predicted_tint": 3.5,
            "predicted_tint_baseline": 1.25,
            "whites_shadows": "baseline",
            "whites_tint": "baseline",
        },
        76 + BASE_RENDER_STATS + 4,
        slider="Whites2012",
    )
    assert abs(float(whites_tint_held[0, 112]) - 4.0) < 1e-6
    assert abs(float(whites_tint_held[0, 113]) - 1.25) < 1e-6
    shadow_held = slider_matrix(
        packed,
        {
            "base_stats": stats,
            "predicted_exposure": -0.4,
            "predicted_highlights": 12.0,
            "predicted_contrast": 18.0,
            "predicted_contrast_baseline": 9.0,
            "predicted_temperature": 6400.0,
            "mean_luma": 0.4,
            "shadows_contrast": "baseline",
        },
        76 + BASE_RENDER_STATS + 7,
        slider="Shadows2012",
    )
    assert abs(float(shadow_held[0, 115]) - 9.0) < 1e-6


def test_temperature_huber_can_follow_a_shoot(tmp_path, monkeypatch):
    monkeypatch.delenv("AOS_BRAIN_DIR", raising=False)
    """Alpha is in label units. 0.9 K leaves every temperature leaf on the mean."""
    from aos_engine.train import FEATURE_WIDTH, train_models

    rows = []
    for index, (shoot, temp) in enumerate((("sample_wedding", 5400.0), ("sample_portrait", 6800.0))):
        for frame in range(30):
            signals = {"pixels_available": False, "catalog": shoot, "iso": 200, "camera": "ILCE-7M3"}
            rows.append(
                {
                    "group": index,
                    "features": pack_features(np.zeros(16), [0.0] * 384, [0.0] * 512, signals),
                    "sliders": {
                        "Exposure2012": 0.4,
                        "Temperature": temp,
                        "Tint": 8,
                        "Contrast2012": 40,
                        "Highlights2012": -5,
                        "Shadows2012": 30,
                        "Whites2012": 0,
                        "Blacks2012": -8,
                        "Vibrance": 5,
                        "Saturation": -5,
                    },
                    "relevance": 2,
                    "pixels_available": False,
                }
            )
    assert rows[0]["features"].shape == (FEATURE_WIDTH,)
    manifest = train_models(tmp_path / "brain", rows, data_source="synthetic-fixture", relative_wb=False, rounds=40)
    assert manifest["huber_alpha"]["Temperature"] >= 100
    brain = Brain(tmp_path)
    # Brain.ensure trains a fresh fixture if manifest is missing under models/brains.
    # Point it at the fit we just wrote.
    brain.dir = tmp_path / "brain"
    brain.ensure()
    sample_wedding = pack_features(np.zeros(16), [0.0] * 384, [0.0] * 512, {"pixels_available": False, "catalog": "sample_wedding"})
    sample_portrait = pack_features(np.zeros(16), [0.0] * 384, [0.0] * 512, {"pixels_available": False, "catalog": "sample_portrait"})
    cool = float(brain.regressors["Temperature"].predict(sample_wedding.reshape(1, -1))[0])
    warm = float(brain.regressors["Temperature"].predict(sample_portrait.reshape(1, -1))[0])
    assert warm > cool + 400


def test_fixture_training_uses_rows_without_pixels(tmp_path, monkeypatch):
    monkeypatch.delenv("AOS_BRAIN_DIR", raising=False)
    monkeypatch.setenv("AOS_BRAIN_SOURCE", "fixture")
    rows = synthetic_rows()
    assert any(not row["pixels_available"] for row in rows)
    brain = Brain(tmp_path)
    manifest = brain.manifest
    assert manifest["pairing_gate"] is False
    assert manifest["rows_used_for_sliders"] == manifest["rows_total"]
    assert manifest["rows_without_pixels"] > 0
    assert manifest["objective_cull"] == "lambdarank"
    assert manifest["data_source"] == "synthetic-fixture"
    dark = pack_features(np.array([0.1] + [0] * 15), [0] * DINO_DIM, [0] * CLIP_DIM, {"pixels_available": True})
    bright = pack_features(np.array([0.9] + [0] * 15), [0] * DINO_DIM, [0] * CLIP_DIM, {"pixels_available": True})
    dark_exp = brain.regressors["Exposure2012"].predict(dark.reshape(1, -1))[0]
    bright_exp = brain.regressors["Exposure2012"].predict(bright.reshape(1, -1))[0]
    assert dark_exp > bright_exp

    sharp = pack_features([0.4] * 16, [0.1] * DINO_DIM, [0.1] * CLIP_DIM, {"blur": 0, "sharpness": 0.95, "duplicate": 0, "eyes_closed": 0, "pixels_available": True})
    soft = pack_features([0.4] * 16, [0.1] * DINO_DIM, [0.1] * CLIP_DIM, {"blur": 1, "sharpness": 0.05, "duplicate": 1, "eyes_closed": 0, "pixels_available": True})
    assert brain.ranker.predict(sharp.reshape(1, -1))[0] > brain.ranker.predict(soft.reshape(1, -1))[0]


def test_fixture_embeddings_when_weights_are_hidden(tmp_path, monkeypatch):
    monkeypatch.setenv("AOS_EMBEDDINGS", "fixture")
    image = tmp_path / "frame.jpg"
    Image.new("RGB", (32, 24), (20, 40, 80)).save(image)
    vector = embed_preview(str(image))
    assert vector["backend"] == "fixture"


def test_resolve_embedding_keeps_the_import_vector():
    stored = {
        "dinov2": [0.25] * DINO_DIM,
        "openclip": [0.5] * CLIP_DIM,
        "backend": "dinov2-onnx",
        "openclip_backend": "fixture",
        "pixels_available": True,
    }
    frame = {"embedding_json": json.dumps(stored), "preview_path": "/no/such/preview.jpg"}
    got = resolve_embedding(frame)
    assert got["dinov2"][0] == 0.25
    assert got["backend"] == "dinov2-onnx"
    assert got["openclip_backend"] == "fixture"


def test_embedding_contract_and_missing_pixels(tmp_path):
    image = tmp_path / "frame.jpg"
    Image.new("RGB", (32, 24), (20, 40, 80)).save(image)
    vector = embed_preview(str(image))
    assert len(vector["dinov2"]) == DINO_DIM
    assert len(vector["openclip"]) == CLIP_DIM
    assert vector["backend"] in {"fixture", "dinov2-onnx", "openclip-onnx", "onnx"}
    missing = embed_preview(None, pixels_available=False)
    assert missing["pixels_available"] is False
    assert missing["dinov2"] == [0.0] * DINO_DIM


def test_d01_is_normalized_mad_inside_a_lighting_cluster():
    frames = [
        {"id": "a", "scene_id": "S1"},
        {"id": "b", "scene_id": "S1"},
    ]
    def sliders(exposure):
        names = [
            "Exposure2012", "Temperature", "Tint", "Contrast2012", "Highlights2012",
            "Shadows2012", "Whites2012", "Blacks2012", "Vibrance", "Saturation",
        ]
        values = {"Exposure2012": exposure}
        return [{"name": name, "value": values.get(name, 0.0)} for name in names]

    # Exposure differs by 1 around median 0.5, span 10. Other sliders match.
    # MAD = 0.5, norm = 0.05, mean across 10 sliders = 0.005, score = 99.5 → 100 or 99.
    score, clusters = d01_score(frames, {"a": {"sliders": sliders(0.0)}, "b": {"sliders": sliders(1.0)}})
    assert clusters[0]["cluster"] == "S1"
    assert score is not None and score >= 99
    identical, _ = d01_score(frames, {"a": {"sliders": sliders(0.4)}, "b": {"sliders": sliders(0.4)}})
    assert identical == 100


def test_eyes_closed_is_not_a_hard_reject_and_duplicates_are(tmp_path):
    from aos_engine.faces import Face, eye_state

    closed_face = Face(
        face_idx=0,
        bbox=(0.2, 0.2, 0.4, 0.4),
        cx=0.4,
        cy=0.4,
        area_w=1,
        landmarks=__import__("numpy").zeros((4, 3)),
        yaw=0,
        pitch=0,
        roll=0,
        blink_l=0.9,
        blink_r=0.9,
        ear=0.1,
        eye_open_score=0.1,
        eye_sharpness=1,
        main=True,
    )
    assert eye_state([closed_face]) == "closed"
    closed_face.eye_open_score = 0.8
    assert eye_state([closed_face]) == "open"
    assert eye_state([]) == "no_faces"
    assert eye_state(None) == "cant_tell"
    blank = tmp_path / "blank.jpg"
    Image.new("RGB", (64, 64), (30, 30, 30)).save(blank)
    assert detect_eyes(str(blank)) in {"no_faces", "cant_tell"}

    same = tmp_path / "a.jpg"
    other = tmp_path / "b.jpg"
    Image.new("L", (16, 16), 30).save(same)
    Image.new("L", (16, 16), 30).save(other)
    frames = [
        {"id": "1", "filename": "a.jpg", "group_id": "B0001", "preview_path": str(same), "focus": 40, "rank_score": 1.0, "eyes": "closed", "blur": 0},
        {"id": "2", "filename": "b.jpg", "group_id": "B0001", "preview_path": str(other), "focus": 10, "rank_score": 0.2, "eyes": "open", "blur": 0},
    ]
    mark_duplicates(frames)
    assert frames[1]["duplicate_of"] == "a.jpg"
    pick_groups(frames, keepers_per_group=1)
    kept = next(frame for frame in frames if frame["filename"] == "a.jpg")
    rejected = next(frame for frame in frames if frame["filename"] == "b.jpg")
    assert kept["pick"] == 1
    assert any("Eyes closed" in reason for reason in kept["reasons"])
    assert rejected["pick"] == -1
    assert any(reason.startswith("Rejected: duplicate of") for reason in rejected["reasons"])


def test_heuristic_rank_prefers_sharp_open_frames():
    sharp = heuristic_rank_score({"sharpness": 0.8, "blur": 0, "eyes_closed": 0, "exposure_bad": 0, "dup_loser": 0})
    soft = heuristic_rank_score({"sharpness": 0.1, "blur": 1, "eyes_closed": 1, "exposure_bad": 1, "dup_loser": 1})
    assert sharp > 0
    assert soft < 0
    half = heuristic_rank_score({"sharpness": 0.8, "blur": 0, "eyes_closed": 0, "share_main_closed": 0.5, "exposure_bad": 0, "dup_loser": 0})
    assert abs((sharp - half) - 0.5) < 1e-6
    assert sharp > soft


def test_d15_train_status_providers_and_job_cancel(client, data_root):
    status = client.get("/status", headers={"Authorization": "Bearer test-token"})
    assert status.status_code == 200
    body = status.json()
    assert body["platform"] == "mac-apple-silicon"
    assert body["license"] == "MIT"
    assert body["pairing_gate"] is False
    assert body["core_llm"] is False
    assert body["embeddings"]["dinov2"] == 384
    assert body["embeddings"]["openclip"] == 512
    from aos_engine.embeddings import describe_backend

    assert body["embeddings"]["backend"] == describe_backend(data_root)
    assert body["model"] == "lgbm-personal-catalog-1.227.0"
    assert body["training"]["data_source"] == "personal-lightroom"
    assert body["training"]["rows_without_pixels"] == 0
    assert body["training"]["rows_used_for_sliders"] == body["training"]["rows_total"] == 4063
    assert body["export_primary"] == "xmp"

    started = client.post("/train", headers={"Authorization": "Bearer test-token"}, json={"action": "start"})
    assert started.status_code == 200
    assert started.json()["status"] == "done"
    assert started.json()["objective_cull"] == "lambdarank"
    resumed = client.post("/train", headers={"Authorization": "Bearer test-token"}, json={"action": "resume"})
    assert resumed.status_code == 200

    added = client.post(
        "/providers",
        headers={"Authorization": "Bearer test-token"},
        json={"action": "add", "id": "upscale", "kind": "byok", "label": "Upscale", "key": "super-secret-key"},
    )
    assert added.status_code == 400
    assert "super-secret" not in added.text
    added = client.post("/providers", headers={"Authorization": "Bearer test-token"},
                        json={"action": "add", "id": "upscale", "kind": "local"})
    assert added.status_code == 200
    assert not added.json()["has_key"]
    listed = client.get("/providers", headers={"Authorization": "Bearer test-token"}).json()
    assert any(item["id"] == "upscale" for item in listed["providers"])
    removed = client.post("/providers", headers={"Authorization": "Bearer test-token"}, json={"action": "remove", "id": "upscale"})
    assert removed.status_code == 200

    missing = client.post("/job/does-not-exist", headers={"Authorization": "Bearer test-token"}, json={"action": "cancel"})
    assert missing.status_code == 404


def test_focal_blend_overrides_the_camera_blend_and_leaves_a_missing_group():
    manifest = {
        "blends": {
            "Contrast2012": {
                "group": "focal",
                "alpha": 0.17,
                "means": {"35": 45.711276, "55": 50.873093, "85": 42.272095},
            }
        },
        "contrast_camera_alpha": 0.08,
        "contrast_camera_means": {"ILCE-7M3": 47.293754},
    }
    blended = _blend_camera_prediction(manifest, "Contrast2012", 40.0, {"camera": "ILCE-7M3", "focal": 35})
    assert abs(blended - ((1 - 0.17) * 40.0 + 0.17 * 45.711276)) < 1e-9
    assert _blend_camera_prediction(manifest, "Contrast2012", 40.0, {"focal": 24}) == 40.0
    assert _blend_camera_prediction(manifest, "Exposure2012", 0.4, {"camera": "ILCE-7M3"}) == 0.4
    manifest["blends"]["Tint"] = {
        "group": "camera_focal",
        "alpha": 0.17,
        "means": {"ILCE-7M3|35": 7.108710},
    }
    tint = _blend_camera_prediction(manifest, "Tint", 4.0, {"camera": "ILCE-7M3", "focal": 35})
    assert abs(tint - ((1 - 0.17) * 4.0 + 0.17 * 7.108710)) < 1e-9
    assert _blend_camera_prediction(manifest, "Tint", 4.0, {"camera": "ILCE-7M3", "focal": 85}) == 4.0
