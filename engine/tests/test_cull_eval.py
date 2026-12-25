"""Synthetic checks for cull grades and the leakage tests. No feature CSV."""

import numpy as np

from aos_engine.cull_eval import (
    assign_grades,
    is_review_only_shoot,
    low_within_share,
    permutation_top1,
    shoot_id_leakage,
    summarize_shoots,
    unresolved_reselects,
    variance_share,
    within_group_metrics,
)


def test_review_only_matches_infant_and_newborn_only():
    assert is_review_only_shoot("newborn")
    assert is_review_only_shoot("Infant session")
    assert not is_review_only_shoot("sample_portrait")
    assert not is_review_only_shoot("sample maternity")
    assert not is_review_only_shoot("sample communion")
    assert not is_review_only_shoot("")


def test_grades_follow_the_group_pick_rule():
    labels = ["delivered", "undelivered", "rejected"]
    assert assign_grades(labels, ["g", "g", "g"]) == [3, 1, 0]
    assert assign_grades(["undelivered", "undelivered"], ["g", "g"]) == [None, None]
    assert assign_grades(["reselected", "undelivered"], ["g", "g"]) == [None, None]
    assert assign_grades(["kept", "undelivered"], ["g", "g"]) == [2, 1]
    assert assign_grades(["rejected", "undelivered"], ["g", "g"]) == [0, None]
    assert unresolved_reselects(["reselected", "delivered"]) == 1


def test_within_group_top1_beats_a_reversed_score_and_matches_random():
    grades = [3, 0, 0, 0, 2, 0]
    groups = ["a", "a", "a", "a", "b", "b"]
    perfect = within_group_metrics([3, 0, 0, 0, 2, 0], grades, groups)
    assert perfect["groups"] == 2
    assert perfect["top1"] == 1.0
    assert perfect["pairwise"] == 1.0
    assert perfect["ndcg"] == 1.0
    assert perfect["random_in_group"] == 0.375
    reversed_scores = within_group_metrics([-3, 0, 0, 0, -2, 0], grades, groups)
    assert reversed_scores["top1"] == 0.0
    assert reversed_scores["pairwise"] == 0.0


def test_empty_and_pickless_groups_are_left_out():
    metrics = within_group_metrics([1, 2], [None, None], ["a", "a"])
    assert metrics["groups"] == 0
    assert metrics["top1"] is None
    metrics = within_group_metrics([1, 0], [0, 1], ["a", "a"])
    assert metrics["groups"] == 0


def test_shoot_summary_interval_is_stable():
    first = summarize_shoots([0.2, 0.4, 0.6, 0.8], resamples=2000, seed=7)
    second = summarize_shoots([0.2, 0.4, 0.6, 0.8], resamples=2000, seed=7)
    assert first == second
    assert first["mean"] == 0.5
    assert first["ci_low"] <= first["mean"] <= first["ci_high"]
    assert summarize_shoots([])["mean"] is None


def test_per_shoot_rank_removes_a_location_shift_the_classifier_could_read():
    from aos_engine.cull_features import per_shoot_rank

    shoots = [f"s{index // 30}" for index in range(120)]
    shift = np.array([0.0, 5.0, 10.0, 15.0], dtype=np.float64)[[int(name[1]) for name in shoots]]
    base = np.random.default_rng(4).normal(size=(120, 3))
    raw = shoot_id_leakage(base + shift[:, None], shoots, folds=4, rounds=12, seed=7)
    ranked = shoot_id_leakage(per_shoot_rank(base + shift[:, None], shoots), shoots, folds=4, rounds=12, seed=7)
    assert raw["accuracy"] > 0.8
    assert ranked["pass_at_most_twice_chance"] is True
    assert ranked["accuracy"] < 0.5


def test_l1_reads_a_shoot_indicator_and_not_noise():
    shoots = [f"s{index // 40}" for index in range(160)]
    signal = np.zeros((160, 4), dtype=np.float32)
    for row, name in enumerate(shoots):
        signal[row, int(name[1])] = 1.0
    leaked = shoot_id_leakage(signal, shoots, folds=5, rounds=15, seed=7)
    assert leaked["accuracy"] > 0.9
    assert leaked["pass_at_most_twice_chance"] is False
    noise = np.random.default_rng(3).normal(size=(160, 6)).astype(np.float32)
    blind = shoot_id_leakage(noise, shoots, folds=5, rounds=15, seed=7)
    assert blind["chance"] == 0.25
    assert blind["accuracy"] < 0.6
    assert blind["pass_at_most_twice_chance"] is True


def test_l2_flags_shoot_constant_columns_and_not_constants():
    groups = [f"g{index // 4}" for index in range(40)]
    rng = np.random.default_rng(1)
    constant = np.ones(40)
    shoot_constant = np.repeat(np.arange(10, dtype=np.float64), 4)
    varying = rng.normal(size=40)
    shares = variance_share(np.column_stack([constant, shoot_constant, varying]), groups)
    assert np.isnan(shares[0])
    assert shares[1] < 0.05
    assert shares[2] > 0.5
    flagged = low_within_share(shares)
    assert flagged == [1]


def test_l3_shuffle_drops_a_perfect_within_group_score_to_random():
    shoots = []
    groups = []
    grades = []
    for shoot in range(4):
        for group in range(30):
            for grade in (3, 2, 1, 0):
                shoots.append(f"s{shoot}")
                groups.append(f"s{shoot}-g{group}")
                grades.append(grade)
    features = np.array(grades, dtype=np.float32).reshape(-1, 1)
    report = permutation_top1(features, grades, groups, shoots, rounds=8, seed=7)
    assert report["real_top1"] > 0.9
    assert report["shuffled_random"] == 0.5
    assert abs(report["shuffled_top1"] - report["shuffled_random"]) < 0.12
    assert report["real_top1"] - report["shuffled_top1"] > 0.35
