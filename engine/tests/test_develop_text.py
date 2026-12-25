"""Develop-text parser and feature width. No private photos."""

import numpy as np

from aos_engine.develop_text import parse_develop_text, slider_values
from aos_engine.train import FEATURE_WIDTH, pack_features, slider_absolute


SAMPLE = """
s = {
Exposure2012 = 0.7,
Temperature = 6150,
CustomTemperature = 4800,
Tint = 8,
Contrast2012 = 43,
Highlights2012 = -5,
Shadows2012 = 29,
Whites2012 = 0,
Blacks2012 = -8,
Vibrance = 10,
Saturation = -5,
Look = { Parameters = { Exposure2012 = 99, Temperature = 2000 } },
}
"""


def test_top_level_sliders_ignore_nested_look_and_prefer_temperature():
    parsed = parse_develop_text(SAMPLE)
    assert parsed["Exposure2012"] == 0.7
    assert parsed["Temperature"] == 6150
    assert parsed["CustomTemperature"] == 4800
    values = slider_values(parsed)
    assert values["Exposure2012"] == 0.7
    assert values["Temperature"] == 6150
    assert values["Saturation"] == -5
    assert values["Highlights2012"] == -5


def test_custom_temperature_is_the_fallback():
    parsed = parse_develop_text("s = { CustomTemperature = 5100, CustomTint = 3, Exposure2012 = 0 }")
    values = slider_values(parsed)
    assert values["Temperature"] == 5100
    assert values["Tint"] == 3


def test_pack_features_includes_capture_metadata():
    row = pack_features(
        np.zeros(16),
        [0.0] * 384,
        [0.0] * 512,
        {"pixels_available": False, "iso": 800, "aperture": 2.0, "shutter": "1/200", "focal": 35, "camera": "ILCE-7M3", "captured_at": "2023-06-10T11:03:31"},
    )
    assert row.shape == (FEATURE_WIDTH,)
    assert row.shape[0] == 76
    # log iso is past 16 stats + 16 dino + 16 clip + 6 flags.
    assert row[54] > 0
    # Unknown shoot lands on the last one-hot slot.
    assert row[66] == 1.0


def test_embedding_projection_is_not_a_chunk_mean():
    rising = np.linspace(-1, 1, 384).tolist()
    falling = np.linspace(1, -1, 384).tolist()
    signals = {"pixels_available": True, "catalog": "sample_wedding"}
    first = pack_features(np.zeros(16), rising, [0.0] * 512, signals)
    second = pack_features(np.zeros(16), falling, [0.0] * 512, signals)
    assert np.linalg.norm(first[16:32] - second[16:32]) > 0.05
    assert first[63] == 1.0


def test_catalog_apex_becomes_f_number_and_seconds():
    from aos_engine.features import catalog_exposure_to_physical, ev100

    # kd0019: Av of f/2.2 is 2.275, Tv of 1/160s is log2(160).
    f_number, seconds = catalog_exposure_to_physical(2.275007, 7.321928)
    assert f_number is not None and abs(f_number - 2.2) < 0.02
    assert seconds is not None and abs(seconds - 0.00625) < 1e-4
    ev = ev100(f_number, str(seconds), 100)
    assert 8.0 < ev < 12.0


def test_exposure_prior_lowers_a_bright_frame():
    from aos_engine.train import exposure_prior_value, slider_absolute

    prior = {
        "enabled": True,
        "slope": -1.85,
        "intercept": 1.66,
        "shoot_means": {"sample_wedding": 0.99},
        "global_mean": 1.05,
    }
    bright = slider_absolute(0.0, "Exposure2012", {"pixels_available": True, "mean_luma": 0.60, "catalog": "sample_wedding"}, False, prior)
    dark = slider_absolute(0.0, "Exposure2012", {"pixels_available": True, "mean_luma": 0.25, "catalog": "sample_wedding"}, False, prior)
    missing = slider_absolute(0.0, "Exposure2012", {"pixels_available": False, "mean_luma": 0.0, "catalog": "sample_wedding"}, False, prior)
    assert bright < dark
    assert bright < 0.7
    assert missing == exposure_prior_value({"pixels_available": False, "catalog": "sample_wedding"}, prior)


def test_cull_grade_uses_edit_and_export_history():
    from aos_engine.ground_truth import grade_relevance, _ndcg_at
    import numpy as np

    assert grade_relevance(5, 0, "", True, True) == 4
    assert grade_relevance(1, 0, "", True, True) == 2
    assert grade_relevance(1, 0, "", True, False) == 1
    assert grade_relevance(1, 0, "", False, False) == 0
    assert grade_relevance(1, 0, "Red", False, False) == 3
    perfect = _ndcg_at(np.array([2, 0, 4]), np.array([0.2, -1.0, 3.0]))
    assert perfect > 0.99
    backwards = _ndcg_at(np.array([4, 0]), np.array([0.0, 5.0]))
    assert backwards < perfect


def test_relative_temperature_decodes_back_to_kelvin():
    assert slider_absolute(250.0, "Temperature", {"as_shot_temp": 5100}, True) == 5350.0
    assert slider_absolute(43.0, "Contrast2012", {"as_shot_temp": 5100}, True) == 43.0
    assert slider_absolute(6200.0, "Temperature", {"as_shot_temp": 5100}, False) == 6200.0
