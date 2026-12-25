"""Leave-one-shoot-out on the External Drive feature extraction.

Reads the feature CSV from AOS_FEATURES_CSV and the catalog label CSV from
AOS_CATALOG_LABELS. Does not write those files into the repo and does not
replace the shipped brain. The 1.4.0 column is that recipe retrained on each
fold (76 packed features, Huber, relative Temperature and Tint, exposure
prior). The shipped column is the frozen lgbm-personal-catalog-1.4.0 weights.
The mean baseline is the mean of the other shoots' labels.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np

from aos_engine.ground_truth import _roc_auc, grade_relevance
from aos_engine.train import (
    HUBER_ALPHA,
    KEY_SLIDERS,
    REAL_BRAIN_VERSION,
    SLIDER_SPANS,
    fit_exposure_prior,
    fit_ranker,
    load_booster,
    slider_absolute,
    slider_target,
)

FEATURES = Path(os.environ.get("AOS_FEATURES_CSV") or "")
LABELS = Path(os.environ.get("AOS_CATALOG_LABELS") or "")
BRAIN = Path(os.environ.get("AOS_BRAIN_COMPARE", "/tmp/aos-personal-brain"))
REPORT_DIR = Path("/opt/cursor/artifacts")
SCORED = [name for name in KEY_SLIDERS if name not in {"Vibrance", "Saturation"}]
XMP = {
    "Exposure2012": "xmp_Exposure2012",
    "Temperature": "xmp_Temperature",
    "Tint": "xmp_Tint",
    "Contrast2012": "xmp_Contrast2012",
    "Highlights2012": "xmp_Highlights2012",
    "Shadows2012": "xmp_Shadows2012",
    "Whites2012": "xmp_Whites2012",
    "Blacks2012": "xmp_Blacks2012",
    "Vibrance": "xmp_Vibrance",
    "Saturation": "xmp_Saturation",
}
POSITIVE = {"kept", "reselected", "delivered"}
CULL_GRADE = {"rejected": 0, "undelivered": 1, "kept": 3, "reselected": 3, "delivered": 4}
LGB = {
    "objective": "huber",
    "learning_rate": 0.08,
    "num_leaves": 15,
    "min_data_in_leaf": 4,
    "verbosity": -1,
    "seed": 7,
    "deterministic": True,
    "force_col_wise": True,
    "num_threads": 4,
}


def _num(text: str | None) -> float | None:
    if text is None or text == "":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _load() -> list[dict]:
    import csv

    catalog = {}
    if LABELS.exists():
        with LABELS.open(newline="") as handle:
            for row in csv.DictReader(handle):
                catalog[row["file_id"]] = row
    rows = []
    with FEATURES.open(newline="") as handle:
        for raw in csv.DictReader(handle):
            if (raw.get("error") or "").strip():
                continue
            features = np.array([float(raw[f"packed_{i}"] or 0) for i in range(76)], dtype=np.float32)
            base = np.array([float(raw[f"base_{i}"] or 0) for i in range(34)], dtype=np.float32)
            sliders = {}
            for name, column in XMP.items():
                value = _num(raw.get(column))
                if value is not None:
                    sliders[name] = value
            temp = _num(raw.get("as_shot_temp"))
            tint = _num(raw.get("as_shot_tint"))
            luma = _num(raw.get("ef_mean_luma")) or 0.0
            label = catalog.get(raw["file_id"]) or {}
            rating = _num(raw.get("xmp_rating"))
            if rating is None:
                rating = _num(label.get("rating"))
            pick = _num(label.get("pick"))
            exported_flag = _num(label.get("exported_flag"))
            edited = raw.get("xmp_has_develop") == "1"
            exported = exported_flag is not None and exported_flag > 0
            cull = (raw.get("cull_label") or "").strip() or "unknown"
            rows.append(
                {
                    "file_id": raw["file_id"],
                    "shoot": raw.get("shoot") or "unknown",
                    "features": features,
                    "base": base,
                    "sliders": sliders,
                    "develop": edited and "Exposure2012" in sliders,
                    "pixels_available": True,
                    "engine_features": np.array([luma], dtype=np.float32),
                    "catalog": raw.get("shoot") or "unknown",
                    "as_shot_temp": 5500.0 if temp is None or temp <= 0 else temp,
                    "as_shot_tint": 0.0 if tint is None else tint,
                    "as_shot_known": 0 if temp is None or temp <= 0 else 1,
                    "cull": cull,
                    "positive": 1 if cull in POSITIVE else 0,
                    "cull_known": cull in CULL_GRADE,
                    "relevance_cull": CULL_GRADE.get(cull, 0),
                    "relevance_grade": grade_relevance(rating, pick, "", edited, exported),
                    "group": raw.get("shoot") or "unknown",
                }
            )
    return rows


def _matrix(rows: list[dict], kind: str) -> np.ndarray:
    base = np.stack([row["features"] for row in rows])
    if kind == "v14":
        return base
    extra = np.stack([row["base"] for row in rows])
    return np.concatenate([base, extra], axis=1)


def _signals(row: dict) -> dict:
    return {
        "as_shot_temp": row["as_shot_temp"],
        "as_shot_tint": row["as_shot_tint"],
        "as_shot_known": row["as_shot_known"],
        "pixels_available": True,
        "mean_luma": float(row["engine_features"][0]),
        "catalog": row["catalog"],
    }


def _fit_predict(train: list[dict], test: list[dict], kind: str) -> dict[str, np.ndarray]:
    prior = fit_exposure_prior(train)
    x_train = _matrix(train, kind)
    x_test = _matrix(test, kind)
    predicted = {}
    for name in KEY_SLIDERS:
        index = [i for i, row in enumerate(train) if name in row["sliders"]]
        if len(index) < 12:
            predicted[name] = np.full(len(test), np.nan)
            continue
        usable = [train[i] for i in index]
        labels = np.array(
            [
                slider_target(float(row["sliders"][name]), name, _signals(row), True, prior if name == "Exposure2012" else None)
                for row in usable
            ],
            dtype=np.float32,
        )
        weight = None
        if prior and name in {"Exposure2012", "Contrast2012"}:
            weight = np.ones(len(usable), dtype=np.float32)
        dataset = lgb.Dataset(x_train[index], label=labels, weight=weight)
        booster = lgb.train({**LGB, "alpha": HUBER_ALPHA[name]}, dataset, num_boost_round=80)
        raw = booster.predict(x_test)
        predicted[name] = np.array(
            [
                slider_absolute(float(value), name, _signals(row), True, prior if name == "Exposure2012" else None)
                for row, value in zip(test, raw)
            ],
            dtype=np.float64,
        )
    return predicted


def _predict_shipped(test: list[dict], boosters: dict, prior: dict | None) -> dict[str, np.ndarray]:
    matrix = _matrix(test, "v14")
    predicted = {}
    for name in KEY_SLIDERS:
        raw = boosters[name].predict(matrix)
        predicted[name] = np.array(
            [
                slider_absolute(float(value), name, _signals(row), True, prior if name == "Exposure2012" else None)
                for row, value in zip(test, raw)
            ],
            dtype=np.float64,
        )
    return predicted


def _pool(parts: list[tuple[list[dict], dict[str, np.ndarray], list[dict]]]) -> dict:
    per = {}
    rows = 0
    for name in KEY_SLIDERS:
        err = []
        base = []
        signed = []
        for test, pred, train in parts:
            labeled = [row for row in train if name in row["sliders"]]
            if not labeled:
                continue
            mean = float(np.mean([row["sliders"][name] for row in labeled]))
            for index, row in enumerate(test):
                if name not in row["sliders"] or not np.isfinite(pred[name][index]):
                    continue
                truth = float(row["sliders"][name])
                err.append(abs(float(pred[name][index]) - truth))
                base.append(abs(mean - truth))
                signed.append(float(pred[name][index]) - truth)
        count = len(err)
        if name == "Exposure2012":
            rows = count
        per[name] = {
            "mae": None if not count else round(float(np.mean(err)), 4),
            "mean_baseline_mae": None if not count else round(float(np.mean(base)), 4),
            "mean_error": None if not count else round(float(np.mean(signed)), 4),
            "rows": count,
            "beats_mean_baseline": bool(count and float(np.mean(err)) < float(np.mean(base)) - 1e-6),
        }
    return {"rows": rows, "per_slider": per}


def _normalized(block: dict) -> float | None:
    per = block["per_slider"]
    values = [per[name]["mae"] / SLIDER_SPANS[name] for name in SCORED if per[name]["mae"] is not None]
    if not values:
        return None
    return float(np.mean(values))


def _slider_report(rows: list[dict]) -> dict:
    develop = [row for row in rows if row["develop"]]
    shoots = sorted({row["shoot"] for row in develop})
    boosters = {name: load_booster(BRAIN / f"{name}.txt") for name in KEY_SLIDERS}
    manifest = json.loads((BRAIN / "manifest.json").read_text(encoding="utf-8"))
    prior = manifest.get("exposure_prior")
    folded = {"v14": [], "base": [], "shipped_1_4_0": []}
    by_shoot = {name: {} for name in folded}
    for held in shoots:
        train = [row for row in develop if row["shoot"] != held]
        test = [row for row in develop if row["shoot"] == held]
        print(f"sliders hold out {held}: train {len(train)} test {len(test)}", flush=True)
        for kind in ("v14", "base"):
            pred = _fit_predict(train, test, kind)
            folded[kind].append((test, pred, train))
            by_shoot[kind][held] = _pool([(test, pred, train)])["per_slider"]["Exposure2012"]["mae"]
            print(f"  {kind} exposure {by_shoot[kind][held]}", flush=True)
        shipped = _predict_shipped(test, boosters, prior)
        folded["shipped_1_4_0"].append((test, shipped, train))
        by_shoot["shipped_1_4_0"][held] = _pool([(test, shipped, train)])["per_slider"]["Exposure2012"]["mae"]
        print(f"  shipped exposure {by_shoot['shipped_1_4_0'][held]}", flush=True)
    summary = {}
    for name, parts in folded.items():
        pooled = _pool(parts)
        summary[name] = {
            "rows": pooled["rows"],
            "normalized_mae": None if _normalized(pooled) is None else round(_normalized(pooled), 6),
            "per_slider": pooled["per_slider"],
            "exposure_by_shoot": by_shoot[name],
        }
    v14 = summary["v14"]
    base = summary["base"]
    shipped = summary["shipped_1_4_0"]
    mean_exposure = v14["per_slider"]["Exposure2012"]["mean_baseline_mae"]
    mean_norm = float(
        np.mean(
            [
                v14["per_slider"][name]["mean_baseline_mae"] / SLIDER_SPANS[name]
                for name in SCORED
                if v14["per_slider"][name]["mean_baseline_mae"] is not None
            ]
        )
    )

    def wins(block: dict) -> bool:
        exposure = block["per_slider"]["Exposure2012"]["mae"]
        norm = block["normalized_mae"]
        if exposure is None or norm is None:
            return False
        return (
            exposure < shipped["per_slider"]["Exposure2012"]["mae"]
            and norm < shipped["normalized_mae"]
            and exposure < mean_exposure
            and norm < mean_norm
        )

    # A wider feature vector only ships when it also beats the 1.4.0 recipe on this same split.
    base_beats_recipe = (
        base["per_slider"]["Exposure2012"]["mae"] < v14["per_slider"]["Exposure2012"]["mae"]
        and base["normalized_mae"] < v14["normalized_mae"]
    )
    if wins(base) and base_beats_recipe:
        choice = "base"
    elif wins(v14):
        choice = "v14"
    else:
        choice = None
    return {
        "split": "leave-one-shoot-out on shoots that have Lightroom develop sliders. The test shoot's label mean is not a feature and not the baseline.",
        "rows_develop": len(develop),
        "shoots": len(shoots),
        "normalized_excludes": SCORED,
        "mean_baseline_normalized_mae": round(mean_norm, 6),
        "recipes": summary,
        "base_beats_v14_recipe": base_beats_recipe,
        "ship_recipe": choice,
        "ship": choice is not None,
    }


def _auc_pool(scored: list[tuple[np.ndarray, np.ndarray]]) -> dict:
    if not scored:
        return {"rows": 0, "positives": 0, "auc": None, "folds": 0}
    labels = np.concatenate([item[0] for item in scored])
    scores = np.concatenate([item[1] for item in scored])
    return {
        "rows": int(labels.size),
        "positives": int(labels.sum()),
        "auc": _roc_auc(labels, scores),
        "folds": len(scored),
    }


def _cull_report(rows: list[dict]) -> dict:
    known = [row for row in rows if row["cull_known"]]
    shoots = sorted({row["shoot"] for row in known})
    shipped = load_booster(BRAIN / "cull_lambdarank.txt")
    pooled = {"cull_labels": [], "grade_1_4_0": [], "shipped_1_4_0": []}
    folds = []
    for held in shoots:
        test = [row for row in known if row["shoot"] == held]
        labels = np.array([row["positive"] for row in test], dtype=np.int32)
        if int(labels.min()) == int(labels.max()):
            folds.append({"held_out": held, "rows": len(test), "positives": int(labels.sum()), "auc": None, "note": "One class, AUC undefined."})
            continue
        train = [row for row in known if row["shoot"] != held]
        print(f"cull hold out {held}: train {len(train)} test {len(test)} positives {int(labels.sum())}", flush=True)
        recipes = {}
        for name, key in (("cull_labels", "relevance_cull"), ("grade_1_4_0", "relevance_grade")):
            packed = [{**row, "relevance": int(row[key])} for row in train]
            if len({row["relevance"] for row in packed}) < 2:
                recipes[name] = None
                continue
            ranker = fit_ranker(packed, rounds=80)
            scores = np.asarray(ranker.predict(np.stack([row["features"] for row in test])), dtype=np.float64)
            recipes[name] = scores
            pooled[name].append((labels, scores))
        shipped_scores = np.asarray(shipped.predict(np.stack([row["features"] for row in test])), dtype=np.float64)
        recipes["shipped_1_4_0"] = shipped_scores
        pooled["shipped_1_4_0"].append((labels, shipped_scores))
        folds.append(
            {
                "held_out": held,
                "rows": len(test),
                "positives": int(labels.sum()),
                "auc": {name: None if scores is None else _roc_auc(labels, scores) for name, scores in recipes.items()},
            }
        )
    summary = {name: _auc_pool(parts) for name, parts in pooled.items()}
    new = summary["cull_labels"]["auc"]
    grade = summary["grade_1_4_0"]["auc"]
    frozen = summary["shipped_1_4_0"]["auc"]
    beats = (
        new is not None
        and grade is not None
        and frozen is not None
        and new > grade
        and new > frozen
        and new > 0.5
    )
    return {
        "label": "Positive is kept, reselected, or delivered. Rejected is 0 and undelivered is 1 in the new grade. Unknown rows are left out. AUC is pooled across shoots that contain both classes.",
        "chance": 0.5,
        "summary": summary,
        "folds_defined": sum(1 for fold in folds if fold.get("auc")),
        "folds": folds,
        "ship": beats,
    }


def write_brain(rows: list[dict], dest: Path) -> None:
    """Full refit of the base-stat slider head. The 1.4.0 ranker file is copied, not refit."""
    import shutil

    develop = [row for row in rows if row["develop"]]
    dest.mkdir(parents=True, exist_ok=True)
    prior = fit_exposure_prior(develop)
    matrix = _matrix(develop, "base")
    saved = {}
    for name in KEY_SLIDERS:
        index = [i for i, row in enumerate(develop) if name in row["sliders"]]
        usable = [develop[i] for i in index]
        labels = np.array(
            [
                slider_target(
                    float(row["sliders"][name]),
                    name,
                    _signals(row),
                    True,
                    prior if name == "Exposure2012" else None,
                )
                for row in usable
            ],
            dtype=np.float32,
        )
        booster = lgb.train({**LGB, "alpha": HUBER_ALPHA[name]}, lgb.Dataset(matrix[index], label=labels), num_boost_round=80)
        booster.save_model(str(dest / f"{name}.txt"))
        saved[name] = f"{name}.txt"
    shutil.copyfile(BRAIN / "cull_lambdarank.txt", dest / "cull_lambdarank.txt")
    manifest = {
        "version": "lgbm-personal-catalog-1.5.0",
        "data_source": "personal-lightroom",
        "note": (
            "Slider heads are a full refit on the External Drive extraction: packed features plus 34 neutral "
            "base-render stats. Temperature and Tint stay deltas from as-shot. Exposure stays a residual "
            "from the brightness prior fit on these rows. Leave-one-shoot-out, not this full refit, is the "
            "number compared with 1.4.0. The cull ranker file is the 1.4.0 LambdaRank model, copied unchanged, "
            "because the new cull labels did not beat that ranker."
        ),
        "relative_wb": True,
        "relative_wb_sliders": ["Temperature", "Tint"],
        "exposure_prior": prior,
        "rows_total": len(rows),
        "rows_used_for_sliders": len(develop),
        "rows_used_for_cull": "unchanged-1.4.0",
        "rows_without_pixels": 0,
        "pairing_gate": False,
        "feature_width": 110,
        "packed_width": 76,
        "base_render_stats": 34,
        "rounds": 80,
        "sliders": saved,
        "cull": "cull_lambdarank.txt",
        "cull_refit": False,
        "objective_sliders": "huber",
        "huber_alpha": HUBER_ALPHA,
        "objective_cull": "lambdarank",
        "embeddings": {"dinov2": 384, "openclip": 512},
        "core_llm": False,
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"wrote {dest} sliders {len(develop)} prior {prior}", flush=True)


def main() -> None:
    if not FEATURES.exists():
        raise SystemExit(f"Feature CSV is not at {FEATURES}")
    if "--refit" in sys.argv:
        rows = _load()
        write_brain(rows, Path(os.environ.get("AOS_REFIT_DIR", "/tmp/aos-personal-brain-1.5.0")))
        return
    print(f"loading {FEATURES}", flush=True)
    rows = _load()
    print(f"rows {len(rows)} develop {sum(1 for row in rows if row['develop'])}", flush=True)
    sliders = _slider_report(rows)
    cull = _cull_report(rows)
    report = {
        "source_rows": len(rows),
        "feature_csv_in_git": False,
        "brain_version_compared": REAL_BRAIN_VERSION,
        "sliders": sliders,
        "cull": cull,
        "ship_sliders": sliders["ship"],
        "ship_cull": cull["ship"],
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / "loso-sample_drive.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"ship_sliders": sliders["ship"], "ship_recipe": sliders["ship_recipe"], "ship_cull": cull["ship"], "report": str(path)}, indent=2), flush=True)


if __name__ == "__main__":
    main()
