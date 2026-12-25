"""Within-group features drop shoot identity and center inside the burst."""

import numpy as np

from aos_engine.cull_features import (
    SHOOT_IDENTITY,
    burst_rank_matrix,
    hour_dino_bursts,
    per_shoot_constant_indices,
    per_shoot_rank,
    per_shoot_standardize,
    prune_shoot_identity,
    ranking_matrix,
    without_shoot_identity,
)


def test_shoot_identity_columns_are_removed_and_order_is_kept():
    matrix = np.arange(2 * 76, dtype=np.float64).reshape(2, 76)
    kept = without_shoot_identity(matrix)
    assert kept.shape == (2, 76 - len(SHOOT_IDENTITY))
    assert kept[0, 0] == matrix[0, 0]
    assert kept[0, 62] == matrix[0, 62]
    # packed 67 is the lighting EV dim, the first column after the one-hot block.
    assert kept[0, 63] == matrix[0, 67]
    assert kept[0, -1] == matrix[0, 75]


def test_centering_is_inside_the_group_only():
    features = np.array(
        [
            [0.0, 10.0],
            [2.0, 30.0],
            [9.0, 0.0],
            [11.0, 0.0],
        ]
    )
    centered = burst_rank_matrix(features, ["a", "a", "b", "b"])
    assert centered.shape == features.shape
    assert np.allclose(centered[:2].mean(axis=0), 0)
    assert np.allclose(centered[2:].mean(axis=0), 0)
    assert np.allclose(centered[0], [-1.0, -10.0])
    assert np.allclose(centered[2], [-1.0, 0.0])


def test_a_76_wide_row_loses_the_identity_columns_before_centering():
    matrix = np.zeros((4, 76), dtype=np.float64)
    matrix[:, 63] = [1, 1, 0, 0]
    matrix[:, 69] = [0.2, 0.2, -0.4, -0.4]
    matrix[:, 8] = [0.0, 4.0, 1.0, 3.0]
    ranked = burst_rank_matrix(matrix, ["g", "g", "g", "g"])
    assert ranked.shape == (4, 70)
    # red/green was packed 8, still index 8 after the identity block is removed.
    assert np.allclose(ranked[:, 8], [-2.0, 2.0, -1.0, 1.0])
    assert not np.any(np.all(ranked == 1.0, axis=0))


def test_per_shoot_constants_and_the_catalog_hash_are_both_dropped():
    matrix = np.zeros((6, 76), dtype=np.float64)
    shoots = ["a", "a", "a", "b", "b", "b"]
    matrix[:, 0] = [1, 2, 3, 4, 5, 6]
    matrix[:, 4] = [8, 8, 8, 3, 3, 3]
    matrix[:, 69] = np.linspace(-1, 1, 6)
    _kept, dropped = prune_shoot_identity(matrix, shoots)
    assert 4 in dropped
    assert 69 in dropped
    assert 0 not in dropped
    assert set(SHOOT_IDENTITY).issubset(dropped)
    flagged = per_shoot_constant_indices(matrix, shoots)
    assert flagged == [4]


def test_per_shoot_standardize_removes_shift_and_scale():
    shoots = ["a", "a", "a", "b", "b", "b"]
    raw = np.array([[0.0], [1.0], [2.0], [10.0], [12.0], [14.0]])
    scaled = per_shoot_standardize(raw, shoots)
    assert np.allclose(scaled[:3], scaled[3:])
    assert np.allclose(scaled.mean(axis=0), 0.0)
    tied = np.array([[5.0], [5.0], [5.0], [9.0], [9.0], [9.0]])
    assert np.allclose(per_shoot_standardize(tied, shoots), 0.0)


def test_ranking_matrix_zscores_inside_the_shoot_then_centers_the_burst():
    shoots = ["a", "a", "a", "a", "b", "b", "b", "b"]
    groups = ["g1", "g1", "g2", "g2", "g1", "g1", "g2", "g2"]
    raw = np.zeros((8, 4), dtype=np.float64)
    raw[:4, 0] = [0, 1, 2, 3]
    raw[4:, 0] = [10, 12, 14, 16]
    raw[:, 1] = [4, 4, 4, 4, 9, 9, 9, 9]
    ranked = ranking_matrix(raw, shoots, groups)
    assert ranked.shape == (8, 3)
    assert np.allclose(ranked[0:2].mean(axis=0), 0)
    assert np.allclose(ranked[2:4].mean(axis=0), 0)
    assert np.allclose(ranked[0:2, 0], ranked[4:6, 0])
    assert np.allclose(ranked[2:4, 0], ranked[6:8, 0])
    # A column that is constant inside each shoot is dropped. A global zero stays zero.
    assert np.allclose(ranked[:, 1:], 0)


def test_per_shoot_rank_removes_a_level_shift_and_ties_sit_at_one_half():
    shifted = np.array([[10.0], [11.0], [12.0], [100.0], [101.0], [102.0]])
    shoots = ["a", "a", "a", "b", "b", "b"]
    ranked = per_shoot_rank(shifted, shoots)
    assert np.allclose(ranked[:3], ranked[3:])
    assert np.allclose(ranked.mean(axis=0), 0.5)
    tied = np.array([[5.0], [5.0], [5.0], [9.0], [9.0], [9.0]])
    assert np.allclose(per_shoot_rank(tied, shoots), 0.5)
    single = per_shoot_rank(np.array([[4.0], [8.0]]), ["only", "other"])
    assert np.allclose(single, 0.5)


def test_hour_gap_splits_bursts_and_dinov2_splits_a_different_look():
    shoots = ["s", "s", "s", "s"]
    same = [1.0, 0.0]
    other = [0.0, 1.0]
    vectors = np.array([same, same, same, other], dtype=np.float64)
    labels = hour_dino_bursts(shoots, [10, 10, 11, 10], vectors)
    assert labels[0] == labels[1]
    assert labels[0] != labels[2]
    assert labels[0] != labels[3]
