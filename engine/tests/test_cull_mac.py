"""Mac preview CSVs join to rebuilt grades, and burst embeddings stay inside the burst."""

import csv
from pathlib import Path

import numpy as np

from aos_engine.cull_mac import (
    attach_burst_embeddings,
    dedupe_selected,
    feature_file_shoot,
    frozen_matrix,
    join_on_shoot_stem,
    list_feature_csvs,
    load_feature_csvs,
    mac_feature_matrix,
)
from aos_engine.embeddings import DINO_DIM
from aos_engine.train import load_booster

RANKER = Path(__file__).resolve().parents[1] / "models" / "brains" / "cull_lambdarank.txt"


def _feature_row(shoot: str, stem: str, path: str, dino: list[float], sharpness: float) -> dict:
    return {
        "shoot": shoot,
        "stem": stem,
        "path": path,
        "role": "selected" if "/selected/" in path.casefold() else "reject",
        "preview_found": 1,
        "eyes": "open",
        "sharpness_score": sharpness,
        "blur": 0,
        "preview_sharpness": sharpness,
        "embed_backend": "dinov2-onnx",
        "dinov2": dino,
        "mean_luma": 0.4,
        "p5": 0.1,
        "p50": 0.4,
        "p95": 0.8,
        "clip_hi": 0.0,
        "clip_lo": 0.0,
        "saturation": 0.2,
        "rg": 1.0,
        "bg": 1.0,
        "scene_contrast": 0.3,
        "sharpness": sharpness,
    }


def test_feature_file_name_uses_the_last_hyphen_as_the_piece():
    assert feature_file_shoot(Path("feat-sample_labeled_a-raw.csv")) == "sample_labeled_a"
    assert feature_file_shoot(Path("feat-sample_labeled_b-01.csv")) == "sample_labeled_b"
    assert feature_file_shoot(Path("cull-features.csv")) is None


def test_join_prefers_the_folder_role_when_a_stem_repeats():
    labels = [
        {"shoot": "sample_labeled_b", "stem": "DSC00002", "role": "reject", "grade": 0, "group": "b1"},
        {"shoot": "sample_labeled_b", "stem": "DSC00002", "role": "selected", "grade": 2, "group": "b2"},
        {"shoot": "sample_labeled_b", "stem": "DSC00009", "role": "reject", "grade": 0, "group": "b3"},
    ]
    vector = [0.0] * DINO_DIM
    features = [
        _feature_row("sample_labeled_b", "dsc00002", "/shoot/Selected/DSC00002.ARW", vector, 10),
        _feature_row("sample_labeled_b", "DSC00009", "/shoot/rejects/DSC00009.ARW", vector, 4),
        _feature_row("sample_labeled_c", "DSC00009", "/other/DSC00009.ARW", vector, 4),
    ]
    joined, stats = join_on_shoot_stem(labels, features)
    assert stats["joined"] == 2
    assert stats["unmatched"] == 1
    assert stats["ambiguous_stem"] == 0
    by_stem = {row["stem"]: row for row in joined}
    assert by_stem["DSC00002"]["grade"] == 2
    assert by_stem["DSC00009"]["grade"] == 0


def test_selected_path_wins_over_the_same_stem_in_rejects():
    vector = [0.0] * DINO_DIM
    reject = _feature_row("sample_labeled_a", "DSC1", "/shoot/rejects/DSC1.ARW", vector, 1)
    nested = _feature_row("sample_labeled_a", "DSC1", "/shoot/rejects/Selected/DSC1.ARW", vector, 9)
    chosen = _feature_row("sample_labeled_a", "DSC1", "/shoot/Selected/DSC1.ARW", vector, 8)
    reject["sub"] = "rejects"
    nested["sub"] = "rejects"
    chosen["sub"] = "selected"
    other = _feature_row("sample_labeled_b", "DSC1", "/shoot/rejects/DSC1.ARW", vector, 2)
    other["sub"] = "rejects"
    kept, stats = dedupe_selected([reject, nested, chosen, other])
    assert stats["dropped_duplicate_rows"] == 2
    assert stats["stems_where_selected_won"] == 1
    assert stats["feature_rows_out"] == 2
    by_shoot = {row["shoot"]: row for row in kept}
    assert by_shoot["sample_labeled_a"]["sub"] == "selected"
    assert by_shoot["sample_labeled_a"]["sharpness_score"] == 8
    assert by_shoot["sample_labeled_b"]["sharpness_score"] == 2


def test_two_reject_paths_of_one_stem_both_stay():
    vector = [0.0] * DINO_DIM
    first = _feature_row("sample_labeled_c", "DSC9", "/shoot/rejects/a/DSC9.ARW", vector, 1)
    second = _feature_row("sample_labeled_c", "DSC9", "/shoot/rejects/b/DSC9.ARW", vector, 2)
    kept, stats = dedupe_selected([first, second])
    assert len(kept) == 2
    assert stats["dropped_duplicate_rows"] == 0


def test_an_unresolved_stem_is_not_guessed():
    labels = [
        {"shoot": "sample_labeled_b", "stem": "A", "role": "reject", "grade": 0, "group": "b1"},
        {"shoot": "sample_labeled_b", "stem": "A", "role": "selected", "grade": 3, "group": "b1"},
    ]
    vector = [1.0] + [0.0] * (DINO_DIM - 1)
    feature = _feature_row("sample_labeled_b", "A", "/shoot/somewhere/A.ARW", vector, 3)
    feature["role"] = "other"
    joined, stats = join_on_shoot_stem(labels, [feature])
    assert joined == []
    assert stats["ambiguous_stem"] == 1


def test_dino_neighbor_stays_inside_the_burst():
    same = [1.0] + [0.0] * (DINO_DIM - 1)
    other = [0.0, 1.0] + [0.0] * (DINO_DIM - 2)
    rows = [
        {"group": "burst", "stem": "a", "sharpness_score": 30, "dinov2": same, "shoot": "sample_labeled_b"},
        {"group": "burst", "stem": "b", "sharpness_score": 5, "dinov2": same, "shoot": "sample_labeled_b"},
        {"group": "other", "stem": "c", "sharpness_score": 1, "dinov2": same, "shoot": "sample_labeled_b"},
        {"group": "other", "stem": "d", "sharpness_score": 9, "dinov2": other, "shoot": "sample_labeled_b"},
    ]
    attach_burst_embeddings(rows)
    by_stem = {row["stem"]: row for row in rows}
    assert by_stem["a"]["dino_nn"] == 1.0
    assert by_stem["b"]["dino_nn"] == 1.0
    assert by_stem["b"]["duplicate"] == 1
    assert by_stem["a"]["duplicate"] == 0
    assert by_stem["c"]["dino_nn"] == 0.0
    assert by_stem["c"]["duplicate"] == 0


def test_feature_matrix_marks_closed_eyes(tmp_path: Path):
    header = ["path", "stem", "preview_found", "eyes", "sharpness_score", "blur", "preview_sharpness", "mean_luma"]
    header += [f"dino_{column}" for column in range(DINO_DIM)]
    path = tmp_path / "feat-sample_labeled_b-01.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        row = {name: "0" for name in header}
        row["path"] = "/shoot/rejects/A.ARW"
        row["stem"] = "A"
        row["preview_found"] = "1"
        row["eyes"] = "closed"
        row["sharpness_score"] = "12"
        row["mean_luma"] = "0.42"
        row["dino_0"] = "1"
        writer.writerow(row)
    loaded = load_feature_csvs(tmp_path)
    assert list_feature_csvs(tmp_path) == [path]
    assert loaded[0]["shoot"] == "sample_labeled_b"
    labels = [{"shoot": "sample_labeled_b", "stem": "A", "role": "reject", "grade": 1, "group": "b1", "iso": 200}]
    joined, _stats = join_on_shoot_stem(labels, loaded)
    attach_burst_embeddings(joined)
    matrix = mac_feature_matrix(joined)
    names = (
        "mean_luma",
        "p5",
        "p50",
        "p95",
        "clip_hi",
        "clip_lo",
        "saturation",
        "preview_sharpness",
        "rg",
        "bg",
        "scene_contrast",
        "sharpness_score",
        "blur",
        "eyes_closed",
        "duplicate",
        "dino_nn",
    )
    assert matrix.shape[1] == len(names) + 19
    assert matrix[0, names.index("eyes_closed")] == 1.0
    assert matrix[0, names.index("mean_luma")] == np.float64(0.42)
    assert matrix[0, names.index("dino_nn")] == 0.0


def test_frozen_vector_is_the_live_ranker_width():
    vector = [1.0] + [0.0] * (DINO_DIM - 1)
    row = {
        "shoot": "sample_labeled_b",
        "stem": "A",
        "group": "b00001",
        "grade": 3,
        "preview_found": 1,
        "eyes": "closed",
        "sharpness_score": 12.0,
        "blur": 0,
        "dinov2": vector,
        "iso": 400,
        "aperture": 2.8,
        "shutter_s": 0.005,
        "focal": 85,
        "model": "ILCE-7M3",
        "mean_luma": 0.4,
    }
    attach_burst_embeddings([row])
    packed = frozen_matrix([row])
    booster = load_booster(RANKER)
    assert packed.shape == (1, booster.num_feature())
    assert booster.num_feature() == 76
    assert packed[0].shape == (76,)
    scores = booster.predict(packed)
    assert scores.shape == (1,)
    assert row["dino_nn"] == 0.0
    assert row["duplicate"] == 0
