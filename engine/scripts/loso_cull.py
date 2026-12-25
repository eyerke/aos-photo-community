"""Leave-one-shoot-out cull ranker on the photographer's picks and stars.

The shipped grade treats an edited-and-exported frame as relevance 2. This
script trains without that history and scores the real flag: pick > 0 or
rating >= 5. It does not write a brain and does not render client photos.
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np

from aos_engine.ground_truth import _roc_auc
from aos_engine.train import fit_ranker

CACHE = Path("/tmp/aos-loso-rows.pkl")
REPORT = Path("/opt/cursor/artifacts/loso-cull.json")
SHOOTS = ("sample_wedding", "sample_portrait", "sample_shoot")


def real_pick(row: dict) -> int:
    """1 when the photographer flagged the frame or gave it five stars. Rejects stay 0."""
    pick = row.get("pick")
    rating = row.get("rating")
    if pick is not None and float(pick) > 0:
        return 1
    if rating is not None and int(float(rating)) >= 5:
        return 1
    return 0


def star_relevance(row: dict) -> int:
    """Stars and the pick flag only. Edit and export history are not a grade."""
    pick = row.get("pick")
    if pick is not None and float(pick) < 0:
        return 0
    if real_pick(row):
        return 4
    rating = row.get("rating")
    if rating is None:
        return 0
    rating = int(float(rating))
    if rating >= 4:
        return 3
    if rating >= 3:
        return 2
    if rating >= 2:
        return 1
    return 0


def _rows() -> list[dict]:
    with CACHE.open("rb") as handle:
        rows = pickle.load(handle)
    usable = [row for row in rows if row.get("catalog") in SHOOTS and row.get("features") is not None and row.get("group")]
    for row in usable:
        row["real_pick"] = real_pick(row)
    return usable


def _fit(train: list[dict], label_key: str):
    packed = []
    for row in train:
        packed.append({**row, "relevance": int(row[label_key] if label_key != "relevance" else row["relevance"])})
    if len(packed) < 8:
        return None
    if len({int(row["relevance"]) for row in packed}) < 2:
        return None
    return fit_ranker(packed, rounds=80)


def _score(ranker, rows: list[dict]) -> dict:
    labels = np.array([int(row["real_pick"]) for row in rows], dtype=np.int32)
    if ranker is None:
        scores = np.zeros(len(rows), dtype=np.float64)
        note = "Training labels did not vary, so the score is 0."
    else:
        matrix = np.stack([np.asarray(row["features"], dtype=np.float32) for row in rows])
        scores = np.asarray(ranker.predict(matrix), dtype=np.float64)
        note = ""
    positives = scores[labels == 1]
    rest = scores[labels == 0]
    return {
        "rows": len(rows),
        "picks": int(labels.sum()),
        "auc": _roc_auc(labels, scores),
        "mean_score_picks": None if positives.size == 0 else round(float(positives.mean()), 4),
        "mean_score_rest": None if rest.size == 0 else round(float(rest.mean()), 4),
        "score_gap": None
        if positives.size == 0 or rest.size == 0
        else round(float(positives.mean() - rest.mean()), 4),
        "note": note,
    }


def _fold(rows: list[dict], held: str) -> dict:
    train = [row for row in rows if row.get("catalog") != held]
    test = [row for row in rows if row.get("catalog") == held]
    recipes = {
        "grade_1_4_0": _fit(train, "relevance"),
        "stars_and_picks": _fit([{**row, "relevance": star_relevance(row)} for row in train], "relevance"),
        "binary_picks": _fit([{**row, "relevance": row["real_pick"]} for row in train], "relevance"),
    }
    return {
        "held_out": held,
        "train_rows": len(train),
        "train_picks": sum(row["real_pick"] for row in train),
        "test_rows": len(test),
        "test_picks": sum(row["real_pick"] for row in test),
        "recipes": {name: _score(ranker, test) for name, ranker in recipes.items()},
    }


def _within_sample_wedding(rows: list[dict]) -> dict:
    """Same-shoot check. Not the ship gate. Heroes are sorted by filename."""
    shoot = [row for row in rows if row.get("catalog") == "sample_wedding"]
    heroes = sorted((row for row in shoot if row["real_pick"]), key=lambda row: str(row.get("filename") or ""))
    held = {row["filename"] for index, row in enumerate(heroes) if index % 3 == 0}
    test = [row for row in shoot if row.get("filename") in held or (not row["real_pick"] and _bucket(row))]
    train = [row for row in shoot if row not in test]
    recipes = {
        "grade_1_4_0": _fit(train, "relevance"),
        "stars_and_picks": _fit([{**row, "relevance": star_relevance(row)} for row in train], "relevance"),
        "binary_picks": _fit([{**row, "relevance": row["real_pick"]} for row in train], "relevance"),
    }
    return {
        "split": "within sample_wedding, every third pick by filename, plus a hash slice of the other frames",
        "train_rows": len(train),
        "train_picks": sum(row["real_pick"] for row in train),
        "test_rows": len(test),
        "test_picks": sum(row["real_pick"] for row in test),
        "recipes": {name: _score(ranker, test) for name, ranker in recipes.items()},
    }


def _bucket(row: dict) -> bool:
    import hashlib

    digest = hashlib.sha256(str(row.get("split_key") or row.get("filename") or "").encode()).hexdigest()
    return int(digest[:8], 16) % 5 == 0


def main() -> None:
    rows = _rows()
    folds = [_fold(rows, held) for held in SHOOTS]
    defined = [fold for fold in folds if fold["test_picks"] >= 3 and fold["recipes"]["grade_1_4_0"]["auc"] is not None]
    within = _within_sample_wedding(rows)
    report = {
        "label": "A real pick is pick > 0 or rating >= 5. Edit history and export history are not the label.",
        "split": "Leave one shoot out. The test shoot's picks are not in training.",
        "counts": {
            shoot: {
                "rows": sum(1 for row in rows if row.get("catalog") == shoot),
                "picks": sum(row["real_pick"] for row in rows if row.get("catalog") == shoot),
            }
            for shoot in SHOOTS
        },
        "folds": folds,
        "within_sample_wedding_not_the_ship_gate": within,
        "ship": {
            "beats_1_4_0": False,
            "reason": (
                "The only shoot with real picks is sample_wedding. Holding it out leaves the trainer with no positive picks, "
                "so a new-shoot ranker cannot beat the 1.4.0 recipe on this split."
            ),
        },
    }
    if defined:
        grade = defined[0]["recipes"]["grade_1_4_0"]["auc"]
        best_name = max(defined[0]["recipes"], key=lambda name: defined[0]["recipes"][name]["auc"] or -1)
        best = defined[0]["recipes"][best_name]["auc"]
        beats = (
            best_name != "grade_1_4_0"
            and best is not None
            and grade is not None
            and best > grade
            and best > 0.5
            and defined[0]["train_picks"] > 0
        )
        report["ship"] = {
            "beats_1_4_0": beats,
            "compared_fold": defined[0]["held_out"],
            "grade_auc": grade,
            "best_recipe": best_name,
            "best_auc": best,
            "reason": (
                "Holding out sample_wedding leaves no positive picks to train on. "
                "A constant score lands at 0.5, which does not beat chance, so the brain stays on the 1.4.0 grade recipe."
                if not beats
                else "The pick label beat the 1.4.0 grade recipe and chance on the leave-one-shoot-out."
            ),
        }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"ship": report["ship"], "report": str(REPORT)}, indent=2), flush=True)
    for fold in folds:
        print(
            fold["held_out"],
            {name: block["auc"] for name, block in fold["recipes"].items()},
            "train_picks",
            fold["train_picks"],
            "test_picks",
            fold["test_picks"],
            flush=True,
        )
    print("within", {name: block["auc"] for name, block in within["recipes"].items()}, flush=True)


if __name__ == "__main__":
    main()
