"""Delivered JPEGs match one ARW, and bursts follow the Sony sequence."""

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from aos_engine.cull_labels import (
    IMAGE_FEATURE_NAMES,
    burst_ids,
    collapse_copies,
    file_grades,
    focus_xy,
    match_delivered,
    mark_unpicked,
)

TZ = timezone(timedelta(hours=-5))


def _at(second: int) -> datetime:
    return datetime(2026, 8, 23, 17, 4, 57, tzinfo=TZ) + timedelta(seconds=second)


def test_nearest_frame_wins_and_an_equal_time_prefers_selected():
    jpegs = [{"time": _at(0), "model": "ILCE-7M3"}]
    arws = [
        {"time": _at(0), "model": "ILCE-7M3", "role": "reject"},
        {"time": _at(0), "model": "ILCE-7M3", "role": "selected"},
        {"time": _at(5), "model": "ILCE-7M3", "role": "selected"},
    ]
    assert match_delivered(jpegs, arws) == [(0, 1)]


def test_a_closer_reject_beats_a_selected_frame_a_second_away():
    jpegs = [{"time": _at(0), "model": "ILCE-7M3"}]
    arws = [
        {"time": _at(0), "model": "ILCE-7M3", "role": "reject"},
        {"time": _at(1), "model": "ILCE-7M3", "role": "selected"},
    ]
    assert match_delivered(jpegs, arws) == [(0, 0)]


def test_two_jpegs_in_one_second_take_two_arws():
    jpegs = [
        {"time": _at(0), "model": "ILCE-7M3"},
        {"time": _at(0), "model": "ILCE-7M3"},
    ]
    arws = [
        {"time": _at(0), "model": "ILCE-7M3", "role": "selected"},
        {"time": _at(0), "model": "ILCE-7M3", "role": "reject"},
    ]
    pairs = match_delivered(jpegs, arws)
    assert len(pairs) == 2
    assert {col for _row, col in pairs} == {0, 1}


def test_model_must_match_and_the_window_is_one_second():
    jpegs = [
        {"time": _at(0), "model": "ILCE-7RM2"},
        {"time": _at(0), "model": ""},
        {"time": _at(0), "model": "ILCE-7M3"},
    ]
    arws = [
        {"time": _at(0), "model": "ILCE-7M3", "role": "reject"},
        {"time": _at(2), "model": "ILCE-7M3", "role": "selected"},
    ]
    pairs = match_delivered(jpegs, arws)
    assert pairs == [(2, 0)]


def test_one_second_is_inside_the_window():
    jpegs = [{"time": _at(0), "model": "ILCE-7M3"}]
    arws = [{"time": _at(1), "model": "ILCE-7M3", "role": "selected"}]
    assert match_delivered(jpegs, arws) == [(0, 0)]


def test_sequence_step_joins_a_gap_a_bare_clock_would_split():
    rows = [
        {"shoot": "s", "model": "ILCE-7M3", "time": _at(0), "sequence": 1, "release": 1, "path": "a"},
        {"shoot": "s", "model": "ILCE-7M3", "time": _at(0) + timedelta(seconds=1.5), "sequence": 2, "release": 1, "path": "b"},
        {"shoot": "s", "model": "ILCE-7M3", "time": _at(10), "sequence": 0, "release": 0, "path": "c"},
        {"shoot": "s", "model": "ILCE-7M3", "time": _at(12), "sequence": 0, "release": 0, "path": "d"},
    ]
    groups = burst_ids(rows)
    assert groups[0] == groups[1]
    assert groups[2] != groups[0]
    assert groups[3] != groups[2]


def test_unpicked_is_one_only_in_a_burst_that_has_a_pick():
    assert mark_unpicked([3, 0, 0, 0], ["a", "a", "b", "b"]) == [3, 1, 0, 0]


def test_raw_folder_is_delivered_and_copies_keep_the_higher_grade():
    arws = [
        {"role": "raw", "path": "raw/A.ARW"},
        {"role": "selected", "path": "rejects/Selected/A.ARW"},
        {"role": "reject", "path": "rejects/B.ARW"},
    ]
    grades = file_grades(arws, set())
    assert grades == [3, 2, 0]
    rows = [
        {"shoot": "s", "model": "M", "stem": "A", "time_key": "t", "shutter": "1", "grade": 2},
        {"shoot": "s", "model": "M", "stem": "A", "time_key": "t", "shutter": "1", "grade": 3},
        {"shoot": "s", "model": "M", "stem": "A", "time_key": "other", "shutter": "1", "grade": 0},
    ]
    kept = collapse_copies(rows)
    assert len(kept) == 2
    assert kept[0]["grade"] == 3


def test_focus_location_is_width_height_x_y():
    x, y, center = focus_xy("6000 4000 3000 2000")
    assert (x, y) == (0.5, 0.5)
    assert center == 0.0
    assert focus_xy("") == (0.5, 0.5, 0.0)


def test_mac_extractor_will_not_write_into_the_source_folder(tmp_path: Path):
    script = Path(__file__).resolve().parents[2] / "scripts" / "extract_cull_features_mac.py"
    spec = importlib.util.spec_from_file_location("extract_cull_features_mac", script)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    source = tmp_path / "raws"
    source.mkdir()
    with pytest.raises(SystemExit):
        module.refuse_output_inside_source(source, source / "features.csv")
    module.refuse_output_inside_source(source, tmp_path / "features.csv")


def test_image_features_are_the_ones_the_exif_table_does_not_have():
    assert "sharpness_score" in IMAGE_FEATURE_NAMES
    assert "eyes_closed" in IMAGE_FEATURE_NAMES
    assert "dinov2" in IMAGE_FEATURE_NAMES
    assert "log_iso" not in IMAGE_FEATURE_NAMES
