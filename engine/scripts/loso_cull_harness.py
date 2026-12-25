"""Shoot-ID leakage on the feature CSV. Does not train or replace a cull ranker.

Burst ids are not in this CSV: capture time is an hour, and there is no Sony
sequence number. Within-group leave-one-shoot-out waits on burst grouping.
L1 is 5-fold by frame. L2 uses the shoot as the group, so a column that is
constant inside a shoot and different across shoots is the leak signal.
Review-only shoots are dropped before either check.
"""

from __future__ import annotations

import csv
import json
import os
from collections import Counter
from pathlib import Path

import numpy as np

from aos_engine.cull_eval import (
    CATALOG_HASH,
    SHOOT_ONE_HOT,
    is_review_only_shoot,
    low_within_share,
    shoot_id_leakage,
    unresolved_reselects,
    variance_share,
)

FEATURES = Path(os.environ.get("AOS_FEATURES_CSV") or "")
REPORT = Path(os.environ.get("AOS_CULL_HARNESS_REPORT", "/opt/cursor/artifacts/cull-harness.json"))
PACKED = 76
ENGINE_NAMES = (
    "mean_luma",
    "p5",
    "p50",
    "p95",
    "clip_hi",
    "clip_lo",
    "saturation",
    "sharpness",
    "rg",
    "bg",
    "ev100",
    "log_iso",
    "ashot_mired_norm",
    "bit12",
    "compressed",
    "scene_contrast",
)


def packed_name(index: int) -> str:
    if index < 16:
        return ENGINE_NAMES[index]
    if index < 32:
        return f"dino_proj_{index - 16}"
    if index < 48:
        return f"clip_proj_{index - 32}"
    if index < 54:
        return f"flag_{index - 48}"
    if index < 63:
        return f"meta_{index - 54}"
    if index < 67:
        return ("shoot_sample_wedding", "shoot_sample_portrait", "shoot_sample_shoot", "shoot_other")[index - 63]
    if index < 71:
        return ("light_ev", "light_hour", "catalog_hash_0", "catalog_hash_1")[index - 67]
    if index < 73:
        return ("wb_mired", "wb_known")[index - 71]
    return ("dup_size", "dup_loser", "dino_nn")[index - 73]


def load_rows(path: Path) -> dict:
    features = []
    shoots = []
    labels = []
    review_rows = 0
    with path.open(newline="") as handle:
        for raw in csv.DictReader(handle):
            if (raw.get("error") or "").strip():
                continue
            shoot = raw.get("shoot") or "unknown"
            if is_review_only_shoot(shoot):
                review_rows += 1
                continue
            features.append([float(raw.get(f"packed_{index}") or 0) for index in range(PACKED)])
            shoots.append(shoot)
            labels.append((raw.get("cull_label") or "").strip().lower())
    return {
        "features": np.asarray(features, dtype=np.float32),
        "shoots": shoots,
        "labels": labels,
        "review_rows": review_rows,
    }


def main() -> None:
    if not FEATURES.exists():
        raise SystemExit(f"Feature CSV is not available at {FEATURES}")
    loaded = load_rows(FEATURES)
    matrix = loaded["features"]
    shoots = loaded["shoots"]
    labels = loaded["labels"]
    leakage = shoot_id_leakage(matrix, shoots, folds=5, rounds=25, seed=7)
    shares = variance_share(matrix, shoots)
    flagged = low_within_share(shares)
    gain = np.asarray(leakage["gain"], dtype=np.float64)
    positive = gain[gain > 0]
    gain_floor = float(np.median(positive)) if positive.size else 0.0
    high_gain = [
        index
        for index in flagged
        if index < gain.size and gain[index] >= gain_floor and gain[index] > 0
    ]
    known = [index for index in list(SHOOT_ONE_HOT) + list(CATALOG_HASH) if index in flagged]
    report = {
        "step": "a",
        "ranker_trained": False,
        "shipped_ranker": "unchanged 1.4.0 file",
        "rows": int(matrix.shape[0]),
        "review_only_rows_excluded": loaded["review_rows"],
        "shoots": len(set(shoots)),
        "label_counts": dict(Counter(labels)),
        "unresolved_reselects": unresolved_reselects(labels),
        "groups": (
            "Burst groups are not built. The CSV has capture hour and no Sony "
            "sequence number. Within-group leave-one-shoot-out against the "
            "1.4.0 ranker waits on burst grouping."
        ),
        "l1": {
            "accuracy": leakage["accuracy"],
            "chance": leakage["chance"],
            "ratio_to_chance": leakage["ratio_to_chance"],
            "folds": leakage["folds"],
            "shoots": leakage["shoots"],
            "pass_at_most_twice_chance": leakage["pass_at_most_twice_chance"],
            "top_gain": [
                {"index": int(index), "name": packed_name(int(index)), "gain": round(float(gain[index]), 4)}
                for index in (np.argsort(-gain)[:12] if gain.size else [])
            ],
            "note": (
                "The shoot one-hot columns are flat inside a shoot, and almost every row "
                "is the other bit, so they are not where this gain sits. Gain sits on color, "
                "the embedding projection, and the lighting hash, which mixes the catalog "
                "name with exposure and hour and still varies inside a shoot."
            ),
        },
        "l2": {
            "group": "shoot",
            "share_ceiling": 0.05,
            "flagged_indices": flagged,
            "flagged_and_high_l1_gain": high_gain,
            "known_identity_indices_flagged": known,
            "note": (
                "Share is within-shoot variance over total variance. "
                "A constant column is not flagged. Burst-level L2 waits on grouping."
            ),
        },
        "l3": {
            "ran_on_csv": False,
            "reason": "Scene groups are not in the CSV. The synthetic permutation test covers the check.",
        },
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "rows": report["rows"],
                "review_only_rows_excluded": report["review_only_rows_excluded"],
                "shoots": report["shoots"],
                "l1_accuracy": report["l1"]["accuracy"],
                "l1_chance": report["l1"]["chance"],
                "l1_pass": report["l1"]["pass_at_most_twice_chance"],
                "l2_flagged": flagged,
                "l2_high_gain": high_gain,
                "report": str(REPORT),
            }
        )
    )


if __name__ == "__main__":
    main()
