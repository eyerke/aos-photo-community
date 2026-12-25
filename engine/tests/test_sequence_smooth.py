"""Frames in one lighting group stay close in exposure and white balance."""

from aos_engine.pipeline import sequence_smooth


def _row(exposure: float, temperature: float, tint: float) -> dict:
    return {"anchored": {"Exposure2012": exposure, "Temperature": temperature, "Tint": tint, "Contrast2012": 20}}


def test_burst_exposure_and_temperature_move_toward_the_group_median():
    frames = [
        {"scene_id": "S0001", "group_id": "B0001"},
        {"scene_id": "S0001", "group_id": "B0001"},
        {"scene_id": "S0001", "group_id": "B0001"},
        {"scene_id": "S0002", "group_id": "B0002"},
    ]
    adjusted = [
        _row(0.2, 4800, -4),
        _row(1.4, 7200, 8),
        _row(0.8, 5600, 1),
        _row(0.1, 3200, -10),
    ]
    smoothed = sequence_smooth(frames, adjusted, blend=0.55)
    exposures = [row["anchored"]["Exposure2012"] for row in smoothed[:3]]
    temps = [row["anchored"]["Temperature"] for row in smoothed[:3]]
    assert max(exposures) - min(exposures) < 1.4 - 0.2
    assert max(temps) - min(temps) < 7200 - 4800
    # A different scene is not pulled toward the first burst.
    assert smoothed[3]["anchored"]["Temperature"] == 3200
    # Contrast is not a sequence-smoothed slider.
    assert smoothed[0]["anchored"]["Contrast2012"] == 20


def test_a_single_frame_scene_is_unchanged():
    frames = [{"scene_id": "S0009"}]
    adjusted = [_row(0.4, 5500, 0)]
    smoothed = sequence_smooth(frames, adjusted)
    assert smoothed[0]["anchored"]["Exposure2012"] == 0.4
    assert smoothed[0]["anchored"]["Temperature"] == 5500
