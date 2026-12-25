"""Exposure brackets stay keepers instead of being rejected as duplicates."""

from pathlib import Path

from PIL import Image

from aos_engine.cull import assign_dino_clusters, exposure_separated, mark_duplicates, pick_groups


def _preview(path: Path, value: int) -> str:
    Image.new("L", (32, 32), value).save(path)
    return str(path)


def test_a_one_stop_bracket_is_not_a_duplicate(tmp_path):
    dark = {
        "filename": "dark.jpg",
        "group_id": "B0001",
        "preview_path": _preview(tmp_path / "dark.jpg", 40),
        "focus": 20,
        "shutter": "1/60",
        "aperture": "2.8",
        "iso": 400,
        "mean_luma": 0.16,
    }
    bright = {
        "filename": "bright.jpg",
        "group_id": "B0001",
        "preview_path": _preview(tmp_path / "bright.jpg", 40),
        "focus": 18,
        "shutter": "1/30",
        "aperture": "2.8",
        "iso": 400,
        "mean_luma": 0.32,
    }
    assert exposure_separated(dark, bright)
    mark_duplicates([dark, bright])
    assert dark["duplicate_of"] is None
    assert bright["duplicate_of"] is None


def test_pick_groups_keeps_both_sides_of_a_bracket():
    frames = [
        {"filename": "dark.jpg", "group_id": "B0001", "rank_score": 1.2, "mean_luma": 0.16, "eyes": "open", "blur": 0},
        {"filename": "bright.jpg", "group_id": "B0001", "rank_score": 0.4, "mean_luma": 0.34, "eyes": "open", "blur": 0},
    ]
    pick_groups(frames, keepers_per_group=1)
    assert all(frame["pick"] == 1 for frame in frames)
    assert any("exposure bracket" in reason for frame in frames for reason in frame["reasons"])


def test_dino_cluster_does_not_mark_a_bracket_as_a_loser():
    frames = [
        {"filename": "dark.jpg", "focus": 30, "mean_luma": 0.15, "signals": {}},
        {"filename": "bright.jpg", "focus": 10, "mean_luma": 0.40, "signals": {}},
    ]
    assign_dino_clusters(frames, [[1.0, 0.0], [1.0, 0.0]])
    assert frames[0]["dup_loser"] == 0
    assert frames[1]["dup_loser"] == 0
