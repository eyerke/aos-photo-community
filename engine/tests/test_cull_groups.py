"""Burst grouping: time, Sony sequence, and DINOv2. Synthetic frames only."""

import math
from datetime import datetime, timedelta

import numpy as np

from aos_engine.cull import burst_cosine_threshold, group_frames, scene_caps, select_top_n


def _at(seconds: float, **extra) -> dict:
    stamp = (datetime(2024, 6, 1, 12, 0, 0) + timedelta(seconds=seconds)).isoformat()
    frame = {"filename": f"{seconds:08.3f}.ARW", "captured_at": stamp}
    frame.update(extra)
    return frame


def test_time_gap_splits_bursts_and_a_long_gap_splits_scenes():
    frames = [_at(0), _at(1.5), _at(4.0), _at(200)]
    ordered = group_frames(frames, sensitivity=0.5)
    assert [row["group_id"] for row in ordered] == ["B0001", "B0001", "B0002", "B0003"]
    assert [row["scene_id"] for row in ordered] == ["S0001", "S0001", "S0001", "S0002"]


def test_sony_sequence_links_a_continuous_run_across_a_long_gap():
    frames = [
        _at(0, release_mode="Continuous", sequence_number=1),
        _at(8, release_mode="Continuous", sequence_number=2),
        _at(14, release_mode="Single", sequence_number=3),
    ]
    ordered = group_frames(frames, sensitivity=0.5)
    assert [row["group_id"] for row in ordered] == ["B0001", "B0001", "B0002"]


def test_dinov2_splits_a_fast_scene_change_and_keeps_a_near_pair():
    frames = [_at(0), _at(0.4), _at(0.8)]
    same = [1.0, 0.0, 0.0]
    other = [0.0, 1.0, 0.0]
    ordered = group_frames(frames, sensitivity=0.5, vectors=[same, same, other])
    assert [row["group_id"] for row in ordered] == ["B0001", "B0001", "B0002"]


def test_the_wider_window_needs_a_higher_cosine():
    frames = [_at(0), _at(1.2)]
    close = group_frames(frames, sensitivity=0.5, vectors=[[1.0, 0.0], [0.96, 0.28]])
    far = group_frames(
        [_at(0), _at(1.2)],
        sensitivity=0.5,
        vectors=[[1.0, 0.0], [0.91, 0.415]],
    )
    assert close[0]["group_id"] == close[1]["group_id"]
    assert far[0]["group_id"] != far[1]["group_id"]


def test_missing_vector_falls_back_to_the_time_gap():
    frames = [_at(0), _at(0.4), _at(5)]
    ordered = group_frames(frames, sensitivity=0.5, vectors=[[0.0, 0.0], [0.0, 0.0], [0.0, 0.0]])
    assert [row["group_id"] for row in ordered] == ["B0001", "B0001", "B0002"]


def test_scenes_merge_nearby_similar_bursts_and_split_on_a_long_gap_or_a_different_look():
    similar = group_frames(
        [_at(0), _at(0.3), _at(10), _at(10.3)],
        vectors=[[1.0, 0.0], [1.0, 0.0], [0.99, 0.14], [0.99, 0.14]],
    )
    assert len({row["scene_id"] for row in similar}) == 1
    assert similar[0]["group_id"] != similar[2]["group_id"]
    different = group_frames(
        [_at(0), _at(0.3), _at(10), _at(10.3)],
        vectors=[[1.0, 0.0], [1.0, 0.0], [0.0, 1.0], [0.0, 1.0]],
    )
    assert different[0]["scene_id"] != different[2]["scene_id"]
    distant = group_frames(
        [_at(0), _at(0.3), _at(140), _at(140.3)],
        vectors=[[1.0, 0.0], [1.0, 0.0], [1.0, 0.0], [1.0, 0.0]],
    )
    assert distant[0]["scene_id"] != distant[2]["scene_id"]


def test_adaptive_threshold_uses_two_modes_and_a_flat_shoot_stays_at_090():
    split = burst_cosine_threshold([0.58] * 30 + [0.97] * 30)
    assert split == 0.85
    flat = burst_cosine_threshold((0.90 + np.random.default_rng(0).normal(0, 0.004, size=40)).tolist())
    assert flat == 0.90
    assert burst_cosine_threshold([0.99, 0.2]) == 0.90


def test_lower_sensitivity_keeps_a_four_second_lookalike_in_one_burst():
    pair = [[1.0, 0.0], [1.0, 0.0]]
    tight = group_frames([_at(0), _at(4.0)], sensitivity=0.5, vectors=pair)
    loose = group_frames([_at(0), _at(4.0)], sensitivity=0.0, vectors=pair)
    assert tight[0]["group_id"] != tight[1]["group_id"]
    assert loose[0]["group_id"] == loose[1]["group_id"]
    assert loose[0]["scene_id"] == loose[1]["scene_id"]


def test_lower_sensitivity_merges_scenes_a_half_step_apart():
    # Cosine 0.70 is just past the 0.35 scene gate at sensitivity 0.5, and inside it at 0.
    vectors = [[1.0, 0.0], [1.0, 0.0], [0.70, 0.714142842854285], [0.70, 0.714142842854285]]
    tight = group_frames([_at(0), _at(0.3), _at(10), _at(10.3)], sensitivity=0.5, vectors=vectors)
    loose = group_frames([_at(0), _at(0.3), _at(10), _at(10.3)], sensitivity=0.0, vectors=vectors)
    assert tight[0]["scene_id"] != tight[2]["scene_id"]
    assert loose[0]["scene_id"] == loose[2]["scene_id"]


def test_scene_cap_tracks_scene_size_and_still_allows_one():
    caps = scene_caps({"big": 8, "small": 2}, 4)
    assert caps["big"] == 3
    assert caps["small"] == 1
    assert scene_caps({"only": 1}, 100)["only"] == 1


def test_select_top_n_skips_near_duplicates_and_respects_the_scene_cap():
    frames = []
    vectors = []
    for index in range(8):
        frames.append({"id": f"a{index}", "scene_id": "S0001", "cull_score": 1.0 - index * 0.01})
        vectors.append([1.0, 0.0])
    for index in range(2):
        frames.append({"id": f"b{index}", "scene_id": "S0002", "cull_score": 0.2 - index * 0.01})
        vectors.append([0.0, 1.0])
    # Distinct looks inside the large scene, so the cap is what stops it, not MMR.
    spread = []
    varied = []
    for index in range(8):
        angle = index * math.tau / 8
        spread.append({"id": f"c{index}", "scene_id": "S0001", "cull_score": 0.9 - index * 0.01})
        varied.append([math.cos(angle), math.sin(angle)])
    for index in range(2):
        spread.append({"id": f"d{index}", "scene_id": "S0002", "cull_score": 0.2})
        varied.append([math.cos(math.pi / 4), math.sin(math.pi / 4)])
    capped = select_top_n(spread, varied, n=4)
    from_big = [item for item in capped if item.startswith("c")]
    assert len(from_big) == 3
    assert any(item.startswith("d") for item in capped)
    diverse = select_top_n(frames, vectors, n=3)
    assert diverse[0] == "a0"
    assert "b0" in diverse
    assert diverse.count("a1") == 0
    assert sum(1 for item in diverse if item.startswith("a")) <= 2


def test_sensitivity_tightens_the_gate_on_a_short_shoot():
    # Fewer than eight pairs keeps the default 0.90. Sensitivity 0 lowers the floor; 1 raises the gate.
    pair = [[1.0, 0.0], [0.90, 0.4358898943540673]]
    loose = group_frames([_at(0), _at(0.4)], sensitivity=0.0, vectors=pair)
    tight = group_frames([_at(0), _at(0.4)], sensitivity=1.0, vectors=pair)
    assert loose[0]["group_id"] == loose[1]["group_id"]
    assert tight[0]["group_id"] != tight[1]["group_id"]


def test_mixed_offsets_utc_local_and_unknown_clocks():
    from aos_engine.service import _within_seconds
    times = ["2026-06-01T12:00:00+02:00", "2026-06-01T10:00:00.4Z",
             "2026-06-01T10:00:00", None, "bad", "2026-06-01T10:00:01"]
    for vectors in (None, [[1, 0]] * len(times)):
        frames = [{"filename": str(i), "captured_at": stamp} for i, stamp in enumerate(times)]
        ordered = group_frames(frames, vectors=vectors)
        assert len(ordered) == len(frames)
        assert frames[0]["group_id"] == frames[1]["group_id"]
        assert frames[2]["group_id"] == frames[5]["group_id"]
        assert len({row["group_id"] for row in frames}) == 4
        assert frames[0]["scene_id"] != frames[2]["scene_id"]
    assert _within_seconds(times[0], times[1], .5)
    assert not _within_seconds(times[0], times[1], .3)
    assert not _within_seconds(times[1], times[2], 2)
    assert not _within_seconds(times[4], times[2], 2)


def test_unmeasured_eyes_are_not_blinks_or_a_pass(monkeypatch):
    import ctypes
    from aos_engine import faces

    def detect(_image, _width, _height, address, _cap):
        data = np.ctypeslib.as_array(ctypes.cast(address, ctypes.POINTER(ctypes.c_float)), shape=(24,))
        data[:4] = [.1, .2, .6, .6]
        return 1

    monkeypatch.setattr(faces, "_vision_bridge", lambda: detect)
    unknown = faces._vision_faces(np.zeros((100, 100, 3), dtype=np.uint8))[0]
    assert faces.eye_state([unknown]) == "cant_tell"
    from dataclasses import replace
    other = replace(unknown, extra={})
    for value, expected in ((.9, "cant_tell"), (.5, "partial"), (.2, "closed")):
        other.eye_open_score = value
        assert faces.eye_state([unknown, other]) == expected
