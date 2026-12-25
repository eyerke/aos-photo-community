"""Within-group cull features. This does not fit or write a ranker.

Raw shoot identity is removed before any scaling: the four shoot one-hot
columns, the two lighting-hash columns that mix in the catalog name, and any
column that is constant inside a shoot. The ranking basis then z-scores each
remaining column inside the shoot and subtracts the burst mean. A comparison
inside one burst cannot use whatever shoot identity that z-score still carries.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

# Packed layout from train.pack_features.
SHOOT_IDENTITY = (63, 64, 65, 66, 69, 70)
# Kept off the 76-wide packed vector. The shipped ranker still reads eyes_closed.
BLINK_FEATURES = ("min_eye_open_rel", "share_main_closed", "n_main_faces", "has_open_alt")


def without_shoot_identity(features: np.ndarray) -> np.ndarray:
    """Drop the raw shoot-identity columns. Other columns stay in order."""
    matrix = np.asarray(features, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError("features must be a 2-d matrix")
    drop = {index for index in SHOOT_IDENTITY if index < matrix.shape[1]}
    keep = [index for index in range(matrix.shape[1]) if index not in drop]
    return matrix[:, keep]


def within_group_delta(features: np.ndarray, groups: Sequence[str]) -> np.ndarray:
    """Subtract each group's column mean. A one-row group becomes zeros."""
    matrix = np.asarray(features, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError("features must be a 2-d matrix")
    if matrix.shape[0] != len(groups):
        raise ValueError("features and groups must have the same number of rows")
    centered = np.array(matrix, copy=True)
    _, inverse = np.unique(np.asarray(groups), return_inverse=True)
    for group_id in range(int(inverse.max()) + 1 if inverse.size else 0):
        member = inverse == group_id
        centered[member] -= centered[member].mean(axis=0)
    return centered


def burst_rank_matrix(features: np.ndarray, groups: Sequence[str]) -> np.ndarray:
    """Identity columns removed, then centered inside the burst."""
    return within_group_delta(without_shoot_identity(features), groups)


def ranking_matrix(features: np.ndarray, shoots: Sequence[str], groups: Sequence[str]) -> np.ndarray:
    """Prune shoot identity, z-score inside the shoot, then center inside the burst.

    Z-scoring the pruned catalog matrix still names the shoot at 0.3802.
    That is the accepted basis for within-group ranking, because a burst
    comparison cannot spend that leftover identity. ``train_cull_ranker`` is
    what fits on it, and only once labeled shoots are mounted.
    """
    pruned, _dropped = prune_shoot_identity(features, shoots)
    return within_group_delta(per_shoot_standardize(pruned, shoots), groups)


def per_shoot_standardize(features: np.ndarray, shoots: Sequence[str]) -> np.ndarray:
    """Subtract the shoot mean and divide by the shoot standard deviation.

    A column that does not vary inside the shoot becomes 0. This removes a
    shoot-level shift and scale. Correlation between columns is left in place.
    """
    matrix = np.asarray(features, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError("features must be a 2-d matrix")
    if matrix.shape[0] != len(shoots):
        raise ValueError("features and shoots must have the same number of rows")
    scaled = np.array(matrix, copy=True)
    names = np.asarray(shoots)
    for shoot in np.unique(names):
        member = names == shoot
        block = scaled[member]
        if block.shape[0] <= 1:
            scaled[member] = 0.0
            continue
        center = block.mean(axis=0)
        spread = block.std(axis=0)
        spread = np.where(spread < 1e-8, 1.0, spread)
        scaled[member] = (block - center) / spread
    return scaled


def per_shoot_rank(features: np.ndarray, shoots: Sequence[str]) -> np.ndarray:
    """Replace each value with its average rank inside the shoot, scaled to (0, 1).

    Ties share the average rank. A one-row shoot is 0.5. Dividing by ``n + 1``
    puts the mid rank at 0.5, so a column mean inside a shoot is 0.5. A shift
    or a scale that is constant for the whole shoot disappears. A joint pattern
    across columns can still name the shoot; the leakage check is what measures that.
    """
    matrix = np.asarray(features, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError("features must be a 2-d matrix")
    if matrix.shape[0] != len(shoots):
        raise ValueError("features and shoots must have the same number of rows")
    ranked = np.full(matrix.shape, 0.5, dtype=np.float64)
    names = np.asarray(shoots)
    for shoot in np.unique(names):
        member = np.flatnonzero(names == shoot)
        count = int(member.size)
        if count <= 1:
            continue
        block = matrix[member]
        for column in range(block.shape[1]):
            order = np.argsort(block[:, column], kind="mergesort")
            values = block[order, column]
            ranks = np.empty(count, dtype=np.float64)
            start = 0
            while start < count:
                end = start + 1
                while end < count and values[end] == values[start]:
                    end += 1
                # Ranks are 1..count. The tie takes the average of those ranks.
                average = 0.5 * ((start + 1) + end)
                ranks[order[start:end]] = average
                start = end
            ranked[member, column] = ranks / float(count + 1)
    return ranked


DINO_PROJ = slice(16, 32)


def per_shoot_constant_indices(features: np.ndarray, shoots: Sequence[str], ceiling: float = 0.05) -> list[int]:
    """Columns that do not vary inside a shoot. Globals (no total variance) are not included."""
    from aos_engine.cull_eval import low_within_share, variance_share

    return low_within_share(variance_share(features, shoots), ceiling)


def drop_columns(features: np.ndarray, indices: Sequence[int]) -> np.ndarray:
    matrix = np.asarray(features, dtype=np.float64)
    drop = {int(index) for index in indices if 0 <= int(index) < matrix.shape[1]}
    keep = [index for index in range(matrix.shape[1]) if index not in drop]
    return matrix[:, keep]


def prune_shoot_identity(features: np.ndarray, shoots: Sequence[str], ceiling: float = 0.05) -> tuple[np.ndarray, list[int]]:
    """Drop the known identity columns and every per-shoot-constant column."""
    matrix = np.asarray(features, dtype=np.float64)
    drop = set(per_shoot_constant_indices(matrix, shoots, ceiling))
    drop.update(index for index in SHOOT_IDENTITY if index < matrix.shape[1])
    ordered = sorted(drop)
    return drop_columns(matrix, ordered), ordered


def _unit_rows(vectors: np.ndarray) -> list[np.ndarray | None]:
    units: list[np.ndarray | None] = []
    for row in np.asarray(vectors, dtype=np.float64):
        array = np.asarray(row, dtype=np.float64).reshape(-1)
        norm = float(np.linalg.norm(array)) if array.size else 0.0
        units.append(None if norm < 1e-8 else array / norm)
    return units


def _leader_clusters(units: list[np.ndarray | None], threshold: float) -> list[int]:
    """Assign each vector to the nearest centroid at or above `threshold`."""
    centroids: list[np.ndarray | None] = []
    counts: list[int] = []
    labels: list[int] = []
    for vector in units:
        if vector is None or not centroids:
            labels.append(len(centroids))
            centroids.append(None if vector is None else vector.copy())
            counts.append(1)
            continue
        best = -1
        best_cos = -2.0
        for index, centroid in enumerate(centroids):
            if centroid is None:
                continue
            cosine = float(vector @ centroid)
            if cosine > best_cos:
                best_cos = cosine
                best = index
        if best >= 0 and best_cos >= threshold:
            labels.append(best)
            counts[best] += 1
            updated = (centroids[best] * (counts[best] - 1) + vector) / counts[best]
            norm = float(np.linalg.norm(updated))
            centroids[best] = updated / norm if norm >= 1e-8 else updated
        else:
            labels.append(len(centroids))
            centroids.append(vector.copy())
            counts.append(1)
    return labels


def blink_feature_vector(frame: dict) -> np.ndarray:
    """Four blink fields. This is not concatenated onto the packed slider vector."""
    from aos_engine.faces import blink_signals

    signals = blink_signals(frame)
    return np.array([float(signals[name]) for name in BLINK_FEATURES], dtype=np.float64)


def hour_dino_bursts(shoots: Sequence[str], hours: Sequence[float], vectors: np.ndarray) -> list[str]:
    """Burst ids when capture time is only an hour and no sequence number exists.

    A different hour is a time gap, so it starts a new burst. Inside one hour,
    DINOv2 projections cluster with the per-shoot cosine gate. Second-precision
    timestamps are not available here, so this is the time-gap plus DINOv2 fallback.
    """
    from aos_engine.cull import burst_cosine_threshold

    names = list(shoots)
    hour_vals = [int(float(hour)) for hour in hours]
    units = _unit_rows(vectors)
    if not (len(names) == len(hour_vals) == len(units)):
        raise ValueError("shoots, hours, and vectors must be the same length")
    by_shoot: dict[str, list[int]] = {}
    for index, name in enumerate(names):
        by_shoot.setdefault(name, []).append(index)
    labels = [""] * len(names)
    next_id = 1
    rng = np.random.default_rng(7)
    for indexes in by_shoot.values():
        by_hour: dict[int, list[int]] = {}
        for index in indexes:
            by_hour.setdefault(hour_vals[index], []).append(index)
        cosines: list[float] = []
        for members in by_hour.values():
            present = [units[index] for index in members if units[index] is not None]
            if len(present) < 2:
                continue
            matrix = np.stack(present)
            draws = min(400, len(present) * 2)
            for _ in range(draws):
                left, right = (int(value) for value in rng.integers(0, len(present), size=2))
                if left == right:
                    continue
                cosines.append(float(matrix[left] @ matrix[right]))
        threshold = burst_cosine_threshold(cosines)
        for members in by_hour.values():
            local = _leader_clusters([units[index] for index in members], threshold)
            for index, cluster in zip(members, local, strict=True):
                labels[index] = f"g{next_id + cluster:05d}"
            next_id += (max(local) + 1) if local else 0
    return labels
