"""Fit a cull ranker once the photographer's labeled shoots are mounted.

This does not read the catalog feature CSV, and it does not write
``cull_lambdarank.txt``. The live 1.4.0 file stays where it is.

Packed catalog mode: pass ``--labels PATH`` or set ``AOS_CULL_LABELED_CSV``.
That file has ``shoot``, ``cull_label``, ``capture_hour``, and ``packed_0``
through ``packed_75``. The basis is ``ranking_matrix``.

Mac preview mode: pass ``--features DIR`` of ``feat-<shoot>-<sub>.csv`` files
from ``scripts/extract_cull_features_mac.py``, plus the three metadata CSVs
that rebuild the grades. A Selected path wins when the same shoot and stem
appears twice (the rejects CSV can contain a Selected subfolder). Rows then
join to labels.csv on shoot and stem. ``dino_nn`` and ``duplicate`` are
computed inside each burst. Within-group leave-one-shoot-out is compared
with the frozen 1.4.0 file and with random-in-group. A candidate booster is
written only when pooled top-1 beats the cited 1.4.0 and random numbers and
the shoot-id leakage test passes twice chance. If the directory has no
``feat-*.csv`` yet, the script exits 2 and writes nothing.

Infant and newborn shoots are dropped in both modes.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np

from aos_engine.cull_eval import (
    assign_grades,
    is_review_only_shoot,
    loso_rank_scores,
    per_shoot_top1,
    shoot_id_leakage,
    within_group_metrics,
)
from aos_engine.cull_features import (
    DINO_PROJ,
    hour_dino_bursts,
    per_shoot_standardize,
    prune_shoot_identity,
    ranking_matrix,
    within_group_delta,
)
from aos_engine.cull_mac import (
    attach_burst_embeddings,
    dedupe_selected,
    frozen_matrix,
    join_on_shoot_stem,
    list_feature_csvs,
    load_feature_csvs,
    mac_feature_matrix,
    mac_feature_names,
)
from aos_engine.train import fit_ranker, load_booster

PACKED = 76
LIVE_RANKER_NAME = "cull_lambdarank.txt"
MISSING = (
    "the photographer's labeled shoots are not mounted yet. "
    "Pass --labels PATH or set AOS_CULL_LABELED_CSV. "
    "No ranker was written."
)
MAC_MISSING = (
    "Mac feature CSVs are not here yet. "
    "Drop feat-<shoot>-<sub>.csv from scripts/extract_cull_features_mac.py "
    "into the --features directory. No ranker was written."
)
# Blinded metadata LOSO. The ship gate is these numbers, not the unweighted mean.
CITED_FROZEN_TOP1 = 0.6872
CITED_RANDOM_TOP1 = 0.6881
# Accepted z-score basis on the catalog matrix (48 shoots). It missed twice chance.
ACCEPTED_LEAK_RATIO = 18.2474


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train a cull ranker from a labeled-shoot CSV.")
    parser.add_argument("--labels", type=Path, default=None, help="Labeled shoot CSV, or the grade table for --features.")
    parser.add_argument(
        "--features",
        type=Path,
        default=None,
        help="Directory of feat-<shoot>-<sub>.csv preview features. Absent files exit 2.",
    )
    parser.add_argument("--arw-exif", type=Path, default=None, help="ARW EXIF CSV used to rebuild grades.")
    parser.add_argument("--jpg-exif", type=Path, default=None, help="Delivered JPEG EXIF CSV used to rebuild grades.")
    parser.add_argument(
        "--ranker",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "models" / "brains" / "cull_lambdarank.txt",
        help="Frozen 1.4.0 ranker. It is scored and never overwritten.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("/opt/cursor/artifacts/cull-mac.json"),
        help="LOSO report for the Mac-feature run.",
    )
    parser.add_argument(
        "--write",
        type=Path,
        default=None,
        help="Candidate booster path. The file name cannot be cull_lambdarank.txt.",
    )
    return parser.parse_args(argv)


def labels_path(args: argparse.Namespace) -> Path | None:
    if args.labels is not None:
        return args.labels
    env = os.environ.get("AOS_CULL_LABELED_CSV", "").strip()
    return Path(env) if env else None


def features_dir(args: argparse.Namespace) -> Path | None:
    if args.features is not None:
        return args.features
    env = os.environ.get("AOS_CULL_FEATURE_DIR", "").strip()
    return Path(env) if env else None


def candidate_path(args: argparse.Namespace) -> Path:
    if args.write is not None:
        return args.write
    env = os.environ.get("AOS_CULL_CANDIDATE", "").strip()
    if env:
        return Path(env)
    return Path("/tmp/aos-cull-candidate/cull_ranker_candidate.txt")


def refuse_live_ranker(path: Path) -> None:
    """The shipped file stays the 1.4.0 booster until a candidate is reviewed."""
    if path.name == LIVE_RANKER_NAME:
        raise SystemExit(
            f"Refusing to write {path}. The live ranker stays cull_lambdarank.txt "
            "until a candidate is reviewed. Pass --write with a different file name."
        )


def load_labeled(path: Path) -> dict:
    features: list[list[float]] = []
    shoots: list[str] = []
    labels: list[str] = []
    hours: list[float] = []
    review = 0
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        required = {"shoot", "cull_label", "capture_hour", *(f"packed_{index}" for index in range(PACKED))}
        missing = sorted(required - fields)
        if missing:
            raise SystemExit(f"{path} is missing columns: {', '.join(missing[:8])}")
        for raw in reader:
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
    if matrix.size == 0:
        matrix = np.zeros((0, PACKED), dtype=np.float64)
    return {
        "features": matrix,
        "shoots": shoots,
        "labels": labels,
        "hours": hours,
        "review_rows": review,
    }


def graded_rows(loaded: dict) -> tuple[list[dict], list[str]]:
    """Ranking features and relevance grades. Review-only shoots are already gone."""
    matrix = loaded["features"]
    shoots = loaded["shoots"]
    if matrix.shape[0] == 0:
        return [], []
    groups = hour_dino_bursts(shoots, loaded["hours"], matrix[:, DINO_PROJ])
    grades = assign_grades(loaded["labels"], groups)
    ranked = ranking_matrix(matrix, shoots, groups)
    rows: list[dict] = []
    for index, grade in enumerate(grades):
        if grade is None:
            continue
        rows.append({"relevance": int(grade), "features": ranked[index], "group": groups[index]})
    return rows, groups


def _mean_top1(scores, grades, groups, shoots) -> dict:
    pooled = within_group_metrics(scores, grades, groups)
    per = [row for row in per_shoot_top1(scores, grades, groups, shoots) if row["top1"] is not None]
    mean = None if not per else round(float(np.mean([row["top1"] for row in per])), 4)
    return {
        "mean_top1": mean,
        "pooled_top1": pooled["top1"],
        "pooled_random": pooled["random_in_group"],
        "pooled_pairwise": pooled["pairwise"],
        "pooled_ndcg": pooled["ndcg"],
        "groups": pooled["groups"],
        "per_shoot": [
            {key: row[key] for key in ("shoot", "top1", "random_in_group", "groups")}
            for row in per
        ],
    }


def score_mac_rows(rows: list[dict], ranker: Path) -> dict:
    """Within-group LOSO on the joined rows. Does not write a booster."""
    kept = [row for row in rows if not is_review_only_shoot(str(row.get("shoot") or ""))]
    review = len(rows) - len(kept)
    grades = [int(row["grade"]) for row in kept]
    groups = [str(row["group"]) for row in kept]
    shoots = [str(row["shoot"]) for row in kept]
    raw = mac_feature_matrix(kept)
    centered = within_group_delta(per_shoot_standardize(raw, shoots), groups)
    candidate_scores = loso_rank_scores(
        centered,
        grades,
        groups,
        shoots,
        rounds=80,
        seed=7,
        num_leaves=15,
        min_data=20,
        learning_rate=0.05,
        threads=4,
    )
    frozen = load_booster(ranker)
    blind = frozen_matrix(kept)
    if int(frozen.num_feature()) != blind.shape[1]:
        raise SystemExit(f"{ranker} expects {frozen.num_feature()} features, packed vector is {blind.shape[1]}.")
    frozen_scores = frozen.predict(blind)
    candidate = _mean_top1(candidate_scores, grades, groups, shoots)
    baseline = _mean_top1(frozen_scores, grades, groups, shoots)
    beats_frozen = (
        candidate["pooled_top1"] is not None
        and baseline["pooled_top1"] is not None
        and candidate["pooled_top1"] > baseline["pooled_top1"]
    )
    beats_random = (
        candidate["pooled_top1"] is not None
        and candidate["pooled_random"] is not None
        and candidate["pooled_top1"] > candidate["pooled_random"]
    )
    return {
        "rows": len(kept),
        "review_only_rows_excluded": review,
        "features": list(mac_feature_names()),
        "candidate": candidate,
        "frozen_1_4_0": baseline,
        "beats_frozen": beats_frozen,
        "beats_random": beats_random,
        "ship": False,
        "centered": centered,
        "grades": grades,
        "groups": groups,
        "shoots": shoots,
    }


def measure_mac_leakage(rows: list[dict]) -> dict:
    """Shoot-id accuracy after the same z-score the ranker uses.

    Columns that are constant inside a shoot are dropped first. The pass
    line is accuracy at or under twice chance. The accepted catalog basis
    failed that line (accuracy 0.3802, chance 0.0208, ratio 18.2474). A
    lower ratio on three shoots is not the same result: chance is one over
    the number of shoots, so a model that names every shoot is only ratio 3.
    Improvement means this matrix passes the twice-chance line.
    """
    kept = [row for row in rows if not is_review_only_shoot(str(row.get("shoot") or ""))]
    shoots = [str(row.get("shoot") or "") for row in kept]
    raw = mac_feature_matrix(kept)
    pruned, dropped = prune_shoot_identity(raw, shoots)
    standardized = per_shoot_standardize(pruned, shoots)
    measured = shoot_id_leakage(standardized, shoots, folds=5, rounds=25, seed=7)
    public = {
        key: measured[key]
        for key in (
            "accuracy",
            "chance",
            "ratio_to_chance",
            "folds",
            "shoots",
            "pass_at_most_twice_chance",
        )
    }
    improved = public["pass_at_most_twice_chance"] is True
    return {
        "basis": "drop per-shoot-constant columns, then z-score inside the shoot",
        "accepted_zscore": {
            "accuracy": 0.3802,
            "chance": 0.0208,
            "ratio_to_chance": ACCEPTED_LEAK_RATIO,
            "pass_at_most_twice_chance": False,
            "shoots": 48,
        },
        "measured": public,
        "dropped_columns": dropped,
        "improved": improved,
    }


def _write_candidate(rows_for_fit: list[dict], dest: Path) -> None:
    refuse_live_ranker(dest)
    try:
        booster = fit_ranker(rows_for_fit)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
    dest.parent.mkdir(parents=True, exist_ok=True)
    booster.save_model(str(dest))


def run_mac(args: argparse.Namespace, directory: Path) -> None:
    """Join feat-*.csv onto rebuilt grades and score. Exit 2 when the CSVs are absent."""
    if not list_feature_csvs(directory):
        print(MAC_MISSING, file=sys.stderr)
        raise SystemExit(2)
    label_file = labels_path(args)
    arw = args.arw_exif or _env_path("AOS_CULL_ARW_EXIF")
    jpg = args.jpg_exif or _env_path("AOS_CULL_JPG_EXIF")
    if label_file is None or arw is None or jpg is None or not label_file.is_file() or not arw.is_file() or not jpg.is_file():
        print(
            "Rebuilt labels need --labels, --arw-exif, and --jpg-exif "
            "(or AOS_CULL_LABELED_CSV, AOS_CULL_ARW_EXIF, AOS_CULL_JPG_EXIF). No ranker was written.",
            file=sys.stderr,
        )
        raise SystemExit(2)
    if not args.ranker.is_file():
        raise SystemExit(f"Frozen ranker is not available at {args.ranker}")
    built = _rebuild_labels()(label_file, arw, jpg)
    features = load_feature_csvs(directory)
    features, dedupe_stats = dedupe_selected(features)
    joined, join_stats = join_on_shoot_stem(built["rows"], features)
    if not joined:
        print("No feature rows joined to a rebuilt label. No ranker was written.", file=sys.stderr)
        raise SystemExit(1)
    attach_burst_embeddings(joined)
    ranked = score_mac_rows(joined, args.ranker)
    if ranked["rows"] == 0:
        print("Every joined row is an infant or newborn shoot. No ranker was written.", file=sys.stderr)
        raise SystemExit(1)
    leakage = measure_mac_leakage(joined)
    top1 = ranked["candidate"]["pooled_top1"]
    beats_cited_frozen = top1 is not None and top1 > CITED_FROZEN_TOP1
    beats_cited_random = top1 is not None and top1 > CITED_RANDOM_TOP1
    ship = bool(beats_cited_frozen and beats_cited_random and leakage["improved"])
    wrote = None
    if ship:
        dest = candidate_path(args)
        fit_rows = [
            {"relevance": int(grade), "features": vector, "group": group}
            for grade, vector, group in zip(ranked["grades"], ranked["centered"], ranked["groups"], strict=True)
        ]
        _write_candidate(fit_rows, dest)
        wrote = str(dest)
    report = {
        "dedupe": dedupe_stats,
        "join": join_stats,
        "rows": ranked["rows"],
        "review_only_rows_excluded": ranked["review_only_rows_excluded"],
        "features": ranked["features"],
        "candidate": ranked["candidate"],
        "frozen_1_4_0_filled_slots": ranked["frozen_1_4_0"],
        "cited_1_4_0_pooled_top1": CITED_FROZEN_TOP1,
        "cited_random_pooled_top1": CITED_RANDOM_TOP1,
        "beats_filled_slot_frozen": ranked["beats_frozen"],
        "beats_random": ranked["beats_random"],
        "beats_cited_1_4_0": beats_cited_frozen,
        "beats_cited_random": beats_cited_random,
        "leakage": leakage,
        "ship": ship,
        "candidate_booster": wrote,
        "live_ranker_untouched": True,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "report": str(args.report),
                "joined": join_stats["joined"],
                "deduped_rows": dedupe_stats["feature_rows_out"],
                "pooled_top1": ranked["candidate"]["pooled_top1"],
                "filled_slot_frozen_top1": ranked["frozen_1_4_0"]["pooled_top1"],
                "random_top1": ranked["candidate"]["pooled_random"],
                "cited_1_4_0": CITED_FROZEN_TOP1,
                "cited_random": CITED_RANDOM_TOP1,
                "leakage_accuracy": leakage["measured"]["accuracy"],
                "leakage_chance": leakage["measured"]["chance"],
                "leakage_ratio": leakage["measured"]["ratio_to_chance"],
                "leakage_improved": leakage["improved"],
                "ship": ship,
                "candidate_booster": wrote,
                "live_ranker_untouched": True,
            }
        ),
        flush=True,
    )


def _rebuild_labels():
    """Load the grade rebuild without making scripts a package."""
    import importlib.util

    path = Path(__file__).resolve().parent / "score_labeled_cull.py"
    spec = importlib.util.spec_from_file_location("score_labeled_cull", path)
    if spec is None or spec.loader is None:
        raise SystemExit("score_labeled_cull.py is not available.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.rebuild


def _env_path(name: str) -> Path | None:
    text = os.environ.get(name, "").strip()
    return Path(text) if text else None


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    directory = features_dir(args)
    if directory is not None:
        run_mac(args, directory)
        return
    path = labels_path(args)
    if path is None or not path.is_file():
        print(MISSING, file=sys.stderr)
        raise SystemExit(2)
    dest = candidate_path(args)
    refuse_live_ranker(dest)
    loaded = load_labeled(path)
    rows, groups = graded_rows(loaded)
    _write_candidate(rows, dest)
    print(
        json.dumps(
            {
                "wrote": str(dest),
                "graded_rows": len(rows),
                "review_only_rows_excluded": loaded["review_rows"],
                "groups": len(set(groups)),
                "live_ranker_untouched": True,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
