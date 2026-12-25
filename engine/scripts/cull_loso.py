"""Leakage prune, hour-plus-DINOv2 bursts, and shoot-identity measurement.

Does not write cull_lambdarank.txt. The feature CSV has capture hour and a
`seconds` column that is not a clock time, and it has no Sony sequence number.
Bursts are a change of hour plus a per-shoot DINOv2 projection cluster.
Review-only shoots are dropped.

The default run only measures shoot-identity leakage, including a per-shoot
rank normalization and a per-shoot z-score. It does not fit a cull ranker.
``--fit-ranker`` is refused: that path trained the older burst-centered matrix.
Labeled shoots go through ``engine/scripts/train_cull_ranker.py``.
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import numpy as np

from aos_engine.cull_eval import is_review_only_shoot, shoot_id_leakage
from aos_engine.cull_features import (
    DINO_PROJ,
    hour_dino_bursts,
    per_shoot_rank,
    per_shoot_standardize,
    prune_shoot_identity,
    within_group_delta,
)

FEATURES = Path(os.environ.get("AOS_FEATURES_CSV") or "")
REPORT = Path(os.environ.get("AOS_CULL_LOSO_REPORT", "/opt/cursor/artifacts/cull-loso.json"))
PACKED = 76


def _load() -> dict:
    features = []
    shoots = []
    labels = []
    hours = []
    review = 0
    with FEATURES.open(newline="") as handle:
        for raw in csv.DictReader(handle):
            if (raw.get("error") or "").strip():
                continue
            shoot = raw.get("shoot") or "unknown"
            if is_review_only_shoot(shoot):
                review += 1
                continue
            features.append([float(raw.get(f"packed_{index}") or 0) for index in range(PACKED)])
            shoots.append(shoot)
            labels.append((raw.get("cull_label") or "").strip().lower())
            hours.append(float(raw.get("capture_hour") or 0))
    matrix = np.asarray(features, dtype=np.float64)
    return {
        "features": matrix,
        "shoots": shoots,
        "labels": labels,
        "hours": hours,
        "review_rows": review,
        "dino": matrix[:, DINO_PROJ],
    }


def _leak_record(result: dict) -> dict:
    return {
        "accuracy": result["accuracy"],
        "chance": result["chance"],
        "ratio_to_chance": result["ratio_to_chance"],
        "pass_at_most_twice_chance": result["pass_at_most_twice_chance"],
    }


def measure_leakage() -> dict:
    """Prune, center, rank-normalize, and score shoot identity. No ranker is fit."""
    if not FEATURES.exists():
        raise SystemExit(f"Feature CSV is not available at {FEATURES}")
    loaded = _load()
    matrix = loaded["features"]
    shoots = loaded["shoots"]
    groups = hour_dino_bursts(shoots, loaded["hours"], loaded["dino"])
    pruned, dropped = prune_shoot_identity(matrix, shoots)
    centered = within_group_delta(pruned, groups)
    ranked_centered = per_shoot_rank(centered, shoots)
    ranked_pruned = per_shoot_rank(pruned, shoots)
    standardized = per_shoot_standardize(pruned, shoots)
    print("leakage pruned and centered", flush=True)
    centered_leak = shoot_id_leakage(centered, shoots, folds=5, rounds=25, seed=7)
    print("leakage after per-shoot rank of the centered matrix", flush=True)
    ranked_leak = shoot_id_leakage(ranked_centered, shoots, folds=5, rounds=25, seed=7)
    print("leakage after per-shoot rank of the pruned matrix", flush=True)
    pruned_rank_leak = shoot_id_leakage(ranked_pruned, shoots, folds=5, rounds=25, seed=7)
    print("leakage after per-shoot standardize of the pruned matrix", flush=True)
    standardized_leak = shoot_id_leakage(standardized, shoots, folds=5, rounds=25, seed=7)
    report = {
        "ranker_trained": False,
        "rows": int(matrix.shape[0]),
        "review_only_rows_excluded": loaded["review_rows"],
        "shoots": len(set(shoots)),
        "dropped_columns": dropped,
        "feature_width": int(centered.shape[1]),
        "leakage_after_prune_and_center": _leak_record(centered_leak),
        "leakage_after_per_shoot_rank_of_centered": {
            **_leak_record(ranked_leak),
            "note": (
                "Same prune and burst-mean centering as the 0.7654 measurement, "
                "then each column is replaced by its average rank inside the shoot."
            ),
        },
        "leakage_after_per_shoot_rank_of_pruned": {
            **_leak_record(pruned_rank_leak),
            "note": "Identity columns dropped, then per-shoot rank, with no centering step.",
        },
        "leakage_after_per_shoot_standardize": {
            **_leak_record(standardized_leak),
            "note": "Identity columns dropped, then each column is z-scored inside the shoot.",
        },
    }
    dest = REPORT.with_name("cull-leak-rank.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(dest), **{key: report[key] for key in report if key.startswith("leakage")}}), flush=True)
    return report


def main() -> None:
    import sys

    if "--fit-ranker" in sys.argv:
        raise SystemExit(
            "Not training. cull_loso.py --fit-ranker uses the older burst-centered "
            "matrix. Once the photographer's labeled shoots are mounted, run "
            "engine/scripts/train_cull_ranker.py --labels PATH. "
            "That script will not overwrite cull_lambdarank.txt."
        )
    measure_leakage()


if __name__ == "__main__":
    main()
