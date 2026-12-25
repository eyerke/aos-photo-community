"""Cull metrics and the shoot-ID leakage checks. No shipped ranker is trained here.

Grades follow the agreed build. Delivered is 3, kept is 2, rejected is 0.
An unpicked frame is 1 only inside a group that already has a delivered or
kept frame. Reselect is a pairwise constraint, and this table does not record
which frame won, so the word "reselected" is not a grade and not a pair.

Infant and newborn shoots are review-only. They are dropped before any
measurement. Burst ids are not invented: within-group numbers are only
meaningful once a caller supplies groups.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

# Packed layout from train.pack_features. These slices are the raw
# shoot-identity columns the leakage test is expected to notice.
SHOOT_ONE_HOT = (63, 64, 65, 66)
CATALOG_HASH = (69, 70)

GRADE_GAINS = (0.0, 1.0, 3.0, 7.0)
REVIEW_ONLY_TOKENS = ("newborn", "infant")
PICK_LABELS = frozenset({"delivered", "kept"})


def is_review_only_shoot(name: str | None) -> bool:
    """True for infant and newborn work."""
    text = (name or "").casefold()
    return any(token in text for token in REVIEW_ONLY_TOKENS)


def grade_label(label: str | None) -> int | None:
    """Map one cull word to a grade, before the group rule for unpicked frames.

    ``undelivered`` and ``reselected`` stay unset. ``assign_grades`` is what
    turns an unpicked frame into 1.
    """
    text = (label or "").strip().casefold()
    if text == "delivered":
        return 3
    if text == "kept":
        return 2
    if text == "rejected":
        return 0
    return None


def assign_grades(labels: Sequence[str | None], groups: Sequence[str]) -> list[int | None]:
    """Apply the group rule: unpicked is 1 only where the group has a pick.

    A pick is a delivered or kept frame. Rejected, reselected, and unknown
    do not unlock that 1. A group of only unpicked frames stays unset, and
    those rows are left out of the ranker.
    """
    if len(labels) != len(groups):
        raise ValueError("labels and groups must be the same length")
    picked: set[str] = set()
    for label, group in zip(labels, groups, strict=True):
        if (label or "").strip().casefold() in PICK_LABELS:
            picked.add(str(group))
    grades: list[int | None] = []
    for label, group in zip(labels, groups, strict=True):
        text = (label or "").strip().casefold()
        if text == "undelivered" and str(group) in picked:
            grades.append(1)
            continue
        grades.append(grade_label(label))
    return grades


def unresolved_reselects(labels: Sequence[str | None]) -> int:
    """How many rows say reselected. Direction is unknown, so no pairs are built."""
    return sum(1 for label in labels if (label or "").strip().casefold() == "reselected")


def _graded_mask(grades: Sequence[int | None]) -> np.ndarray:
    return np.array([grade is not None for grade in grades], dtype=bool)


def variance_share(features: np.ndarray, groups: Sequence[str]) -> np.ndarray:
    """Within-group variance divided by total variance, one value per column.

    A column with no total variance (a constant) is NaN and is not a leak
    flag. A column that changes across groups and is flat inside each group
    has share 0.
    """
    matrix = np.asarray(features, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError("features must be a 2-d matrix")
    if matrix.shape[0] != len(groups):
        raise ValueError("features and groups must have the same number of rows")
    _, inverse = np.unique(np.asarray(groups), return_inverse=True)
    shares = np.full(matrix.shape[1], np.nan, dtype=np.float64)
    count = matrix.shape[0]
    if count == 0:
        return shares
    for column in range(matrix.shape[1]):
        values = matrix[:, column]
        total = float(values.var())
        if total < 1e-12:
            continue
        within = 0.0
        for group_id in range(int(inverse.max()) + 1):
            member = values[inverse == group_id]
            within += member.size * float(member.var())
        shares[column] = (within / count) / total
    return shares


def low_within_share(shares: np.ndarray, ceiling: float = 0.05) -> list[int]:
    """Column indexes whose within-group share is under the ceiling."""
    values = np.asarray(shares, dtype=np.float64)
    return [int(index) for index, share in enumerate(values) if np.isfinite(share) and share < ceiling]


def _folds(count: int, folds: int, seed: int) -> list[np.ndarray]:
    order = np.random.default_rng(seed).permutation(count)
    return [fold for fold in np.array_split(order, folds) if fold.size]


def shoot_id_leakage(
    features: np.ndarray,
    shoots: Sequence[str],
    *,
    folds: int = 5,
    rounds: int = 30,
    seed: int = 7,
) -> dict:
    """L1. Predict shoot id from features, 5-fold by frame, not by shoot.

    Chance is 1 over the number of shoots. The pass line, after the identity
    columns are removed, is accuracy at or under twice chance. This function
    only measures. It does not drop columns and it does not write a ranker.
    """
    import lightgbm as lgb

    matrix = np.asarray(features, dtype=np.float32)
    names = np.asarray(shoots)
    if matrix.shape[0] != names.shape[0]:
        raise ValueError("features and shoots must have the same number of rows")
    classes, coded = np.unique(names, return_inverse=True)
    chance = 1.0 / float(classes.size) if classes.size else None
    if classes.size < 2 or matrix.shape[0] < folds * 2:
        return {
            "accuracy": None,
            "chance": chance,
            "ratio_to_chance": None,
            "folds": 0,
            "shoots": int(classes.size),
            "gain": [],
            "pass_at_most_twice_chance": None,
        }
    correct = 0
    seen = 0
    gain = np.zeros(matrix.shape[1], dtype=np.float64)
    used_folds = 0
    for fold, held in enumerate(_folds(matrix.shape[0], folds, seed)):
        test = np.zeros(matrix.shape[0], dtype=bool)
        test[held] = True
        train = ~test
        if np.unique(coded[train]).size < 2:
            continue
        booster = lgb.train(
            {
                "objective": "multiclass",
                "num_class": int(classes.size),
                "learning_rate": 0.1,
                "num_leaves": 15,
                "min_data_in_leaf": 5,
                "verbosity": -1,
                "seed": seed + fold,
                "deterministic": True,
                "force_col_wise": True,
                "num_threads": 4,
                "metric": "multi_error",
            },
            lgb.Dataset(matrix[train], label=coded[train]),
            num_boost_round=rounds,
        )
        predicted = np.argmax(booster.predict(matrix[test]), axis=1)
        correct += int(np.sum(predicted == coded[test]))
        seen += int(test.sum())
        gain += booster.feature_importance(importance_type="gain")
        used_folds += 1
    accuracy = (correct / seen) if seen else None
    ratio = (accuracy / chance) if accuracy is not None and chance else None
    return {
        "accuracy": None if accuracy is None else round(float(accuracy), 4),
        "chance": None if chance is None else round(float(chance), 4),
        "ratio_to_chance": None if ratio is None else round(float(ratio), 4),
        "folds": used_folds,
        "shoots": int(classes.size),
        "gain": [round(float(value), 4) for value in gain],
        "pass_at_most_twice_chance": None if ratio is None else bool(ratio <= 2.0),
    }


def _group_codes(groups: Sequence[str]) -> tuple[np.ndarray, np.ndarray]:
    codes, inverse = np.unique(np.asarray(groups), return_inverse=True)
    return codes, inverse


def within_group_metrics(
    scores: Sequence[float],
    grades: Sequence[int | None],
    groups: Sequence[str],
    *,
    min_graded: int = 1,
) -> dict:
    """Top-1, pairwise order, and NDCG inside each group.

    A group counts when it has at least one delivered or kept frame. Top-1
    is the share of pick frames among those tied for the best score. A flat
    score therefore lands on the random-in-group rate instead of counting as
    a hit. That baseline is the mean of (picks / group size). Pairwise
    accuracy counts a tied score as half. NDCG uses gains 0, 1, 3, 7.
    """
    if not (len(scores) == len(grades) == len(groups)):
        raise ValueError("scores, grades, and groups must be the same length")
    _, inverse = _group_codes(groups)
    grade_arr = np.array([(-1 if grade is None else int(grade)) for grade in grades], dtype=np.int32)
    score_arr = np.asarray(scores, dtype=np.float64)
    score_arr[~np.isfinite(score_arr)] = -np.inf
    top_hits = []
    random_rates = []
    pair_hits = []
    pair_weight = []
    ndcgs = []
    for group_id in range(int(inverse.max()) + 1 if inverse.size else 0):
        member = np.flatnonzero(inverse == group_id)
        usable = member[grade_arr[member] >= 0]
        if usable.size < min_graded:
            continue
        picked = usable[grade_arr[usable] >= 2]
        if picked.size == 0:
            continue
        group_scores = score_arr[usable]
        best = float(np.max(group_scores))
        if not np.isfinite(best):
            continue
        winners = usable[group_scores == best]
        top_hits.append(float(np.mean(grade_arr[winners] >= 2)))
        random_rates.append(float(picked.size) / float(usable.size))
        order = usable[np.argsort(-group_scores, kind="mergesort")]
        gains = np.array([GRADE_GAINS[int(grade_arr[index])] for index in order], dtype=np.float64)
        discounts = 1.0 / np.log2(np.arange(2, order.size + 2))
        ideal = np.array(sorted(gains, reverse=True), dtype=np.float64)
        ideal_dcg = float(np.dot(ideal, discounts))
        ndcgs.append(1.0 if ideal_dcg <= 0 else float(np.dot(gains, discounts) / ideal_dcg))
        for left in range(usable.size):
            for right in range(left + 1, usable.size):
                left_i = int(usable[left])
                right_i = int(usable[right])
                if grade_arr[left_i] == grade_arr[right_i]:
                    continue
                better, worse = (left_i, right_i) if grade_arr[left_i] > grade_arr[right_i] else (right_i, left_i)
                if score_arr[better] > score_arr[worse]:
                    pair_hits.append(1.0)
                elif score_arr[better] == score_arr[worse]:
                    pair_hits.append(0.5)
                else:
                    pair_hits.append(0.0)
                pair_weight.append(1.0)
    def _mean(values: list[float]) -> float | None:
        if not values:
            return None
        return round(float(np.mean(values)), 4)

    return {
        "groups": len(top_hits),
        "top1": _mean(top_hits),
        "random_in_group": _mean(random_rates),
        "pairwise": _mean(pair_hits),
        "ndcg": _mean(ndcgs),
    }


def summarize_shoots(values: Sequence[float], *, resamples: int = 2000, seed: int = 7) -> dict:
    """Mean, sample standard deviation, and a bootstrap 95% interval over shoots."""
    sample = np.asarray(list(values), dtype=np.float64)
    sample = sample[np.isfinite(sample)]
    if sample.size == 0:
        return {"shoots": 0, "mean": None, "std": None, "ci_low": None, "ci_high": None}
    mean = float(sample.mean())
    std = float(sample.std(ddof=1)) if sample.size > 1 else 0.0
    rng = np.random.default_rng(seed)
    draws = rng.choice(sample, size=(resamples, sample.size), replace=True)
    boots = draws.mean(axis=1)
    low, high = np.quantile(boots, [0.025, 0.975])
    return {
        "shoots": int(sample.size),
        "mean": round(mean, 4),
        "std": round(std, 4),
        "ci_low": round(float(low), 4),
        "ci_high": round(float(high), 4),
    }


def per_shoot_top1(
    scores: Sequence[float],
    grades: Sequence[int | None],
    groups: Sequence[str],
    shoots: Sequence[str],
    *,
    min_graded: int = 1,
) -> list[dict]:
    """Within-group top-1 for each shoot. The caller supplies the scores."""
    if not (len(scores) == len(grades) == len(groups) == len(shoots)):
        raise ValueError("scores, grades, groups, and shoots must be the same length")
    names = np.asarray(shoots)
    reports = []
    for name in np.unique(names):
        index = np.flatnonzero(names == name)
        metrics = within_group_metrics(
            [scores[int(i)] for i in index],
            [grades[int(i)] for i in index],
            [groups[int(i)] for i in index],
            min_graded=min_graded,
        )
        metrics["shoot"] = str(name)
        reports.append(metrics)
    return reports


def _contiguous_groups(groups: np.ndarray) -> list[int]:
    sizes: list[int] = []
    if groups.size == 0:
        return sizes
    current = groups[0]
    count = 0
    for group in groups:
        if group != current:
            sizes.append(count)
            current = group
            count = 0
        count += 1
    sizes.append(count)
    return sizes


def _rank_predict(
    train_x: np.ndarray,
    train_y: np.ndarray,
    train_groups: np.ndarray,
    test_x: np.ndarray,
    *,
    rounds: int,
    seed: int,
    num_leaves: int = 7,
    min_data: int = 1,
    learning_rate: float = 0.1,
    threads: int = 1,
) -> np.ndarray:
    """Throwaway LambdaRank used by the permutation check. Not a shipped model."""
    import lightgbm as lgb

    order = np.argsort(train_groups, kind="mergesort")
    grouped = train_groups[order]
    booster = lgb.train(
        {
            "objective": "lambdarank",
            "metric": "ndcg",
            "label_gain": ",".join(str(int(gain)) for gain in GRADE_GAINS),
            "learning_rate": learning_rate,
            "num_leaves": num_leaves,
            "min_data_in_leaf": min_data,
            "verbosity": -1,
            "seed": seed,
            "deterministic": True,
            "force_col_wise": True,
            "num_threads": threads,
        },
        lgb.Dataset(train_x[order], label=train_y[order], group=_contiguous_groups(grouped)),
        num_boost_round=rounds,
    )
    return booster.predict(test_x)


def loso_rank_scores(
    features: np.ndarray,
    grades: Sequence[int | None],
    groups: Sequence[str],
    shoots: Sequence[str],
    *,
    rounds: int = 20,
    seed: int = 7,
    num_leaves: int = 7,
    min_data: int = 1,
    learning_rate: float = 0.1,
    threads: int = 1,
) -> np.ndarray:
    """Score every row with a ranker trained on the other shoots.

    This is the eval loop for a later candidate. Calling it does not write
    ``cull_lambdarank.txt``.
    """
    matrix = np.asarray(features, dtype=np.float32)
    grade_arr = np.array([(-1 if grade is None else int(grade)) for grade in grades], dtype=np.int32)
    group_arr = np.asarray(groups)
    shoot_arr = np.asarray(shoots)
    scores = np.full(matrix.shape[0], np.nan, dtype=np.float64)
    for fold, name in enumerate(np.unique(shoot_arr)):
        test = shoot_arr == name
        train = (~test) & (grade_arr >= 0)
        if int(train.sum()) < 8 or not np.any(test):
            continue
        scores[test] = _rank_predict(
            matrix[train],
            grade_arr[train],
            group_arr[train],
            matrix[test],
            rounds=rounds,
            seed=seed + fold,
            num_leaves=num_leaves,
            min_data=min_data,
            learning_rate=learning_rate,
            threads=threads,
        )
    return scores


def shuffle_grades_within_groups(
    grades: Sequence[int | None],
    groups: Sequence[str],
    *,
    seed: int = 7,
) -> list[int | None]:
    """Permute grades inside each group. Unset grades stay put and are not swapped in."""
    output: list[int | None] = list(grades)
    _, inverse = _group_codes(groups)
    rng = np.random.default_rng(seed)
    grade_arr = np.array([(-1 if grade is None else int(grade)) for grade in grades], dtype=np.int32)
    for group_id in range(int(inverse.max()) + 1 if inverse.size else 0):
        member = np.flatnonzero(inverse == group_id)
        usable = member[grade_arr[member] >= 0]
        if usable.size < 2:
            continue
        shuffled = rng.permutation(grade_arr[usable])
        for index, grade in zip(usable, shuffled, strict=True):
            output[int(index)] = int(grade)
    return output


def permutation_top1(
    features: np.ndarray,
    grades: Sequence[int | None],
    groups: Sequence[str],
    shoots: Sequence[str],
    *,
    rounds: int = 20,
    seed: int = 7,
) -> dict:
    """L3. Within-group label shuffle, then the same leave-one-shoot-out ranker.

    The shuffled run is scored against the shuffled grades. A model that was
    only reading the label-aligned feature falls to the random-in-group rate.
    """
    real_scores = loso_rank_scores(features, grades, groups, shoots, rounds=rounds, seed=seed)
    real = within_group_metrics(real_scores, grades, groups)
    shuffled = shuffle_grades_within_groups(grades, groups, seed=seed + 1)
    shuffled_scores = loso_rank_scores(features, shuffled, groups, shoots, rounds=rounds, seed=seed + 17)
    mixed = within_group_metrics(shuffled_scores, shuffled, groups)
    return {
        "real_top1": real["top1"],
        "real_random": real["random_in_group"],
        "shuffled_top1": mixed["top1"],
        "shuffled_random": mixed["random_in_group"],
        "groups": real["groups"],
    }
