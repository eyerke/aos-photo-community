"""Leave-one-shoot-out slider MAE on the catalog rows.

Compares the 1.4.0 recipe with base-render stats and a per-shoot residual.
Does not write a brain and does not render client photos into the repo.
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import lightgbm as lgb
import numpy as np

from aos_engine.features import BASE_RENDER_STATS, base_render_stats
from aos_engine.ground_truth import load_edit_rows
from aos_engine.train import (
    HUBER_ALPHA,
    KEY_SLIDERS,
    RELATIVE_SLIDERS,
    SLIDER_SPANS,
    fit_exposure_prior,
    slider_absolute,
    slider_target,
    _signal_for_target,
)

CACHE = Path("/tmp/aos-loso-rows.pkl")
STATS = Path("/tmp/aos-base-stats")
REPORT = Path("/opt/cursor/artifacts/loso-sliders.json")
SHOOTS = ("sample_wedding", "sample_portrait", "sample_shoot")
SCORED = [name for name in KEY_SLIDERS if name not in {"Vibrance", "Saturation"}]
LGB = {
    "objective": "huber",
    "learning_rate": 0.08,
    "num_leaves": 15,
    "min_data_in_leaf": 4,
    "verbosity": -1,
    "seed": 7,
    "deterministic": True,
    "force_col_wise": True,
}


def _neutral_base_stats(path: Path, camera: str) -> np.ndarray:
    STATS.mkdir(parents=True, exist_ok=True)
    dest = STATS / f"{path.stem}.npy"
    if dest.exists():
        return np.load(dest)
    from aos_engine.basecurve import apply_base_render
    from aos_engine.raw_decode import render_linear

    try:
        linear = render_linear(path, long_side=480)
        encoded = apply_base_render(linear, camera or None)
        stats = base_render_stats(encoded)
    except Exception as exc:
        print(f"base render failed {path.name}: {exc}", flush=True)
        stats = base_render_stats(None)
    np.save(dest, stats)
    return stats


def _rows() -> list[dict]:
    if CACHE.exists():
        print(f"loading cached rows {CACHE}", flush=True)
        with CACHE.open("rb") as handle:
            return pickle.load(handle)
    print("loading catalogs", flush=True)
    loaded = load_edit_rows()
    rows = [row for row in loaded["rows"] if row.get("sliders")]
    print(f"loaded {len(rows)} slider rows", flush=True)
    with CACHE.open("wb") as handle:
        pickle.dump(rows, handle, protocol=pickle.HIGHEST_PROTOCOL)
    return rows


def _attach_base(rows: list[dict]) -> None:
    staged = [row for row in rows if row.get("staged_path")]
    print(f"base-render stats for {len(staged)} staged rows", flush=True)
    for index, row in enumerate(staged, start=1):
        stats = _neutral_base_stats(Path(row["staged_path"]), str(row.get("camera") or ""))
        row["base_stats"] = stats
        if index % 10 == 0 or index == len(staged):
            print(f"  rendered {index} of {len(staged)}", flush=True)
    for row in rows:
        if "base_stats" not in row:
            row["base_stats"] = base_render_stats(None)


def _matrix(rows: list[dict], kind: str) -> np.ndarray:
    base = np.stack([np.asarray(row["features"], dtype=np.float32) for row in rows])
    if kind == "v14":
        return base
    if kind == "v14_noshot":
        out = base.copy()
        # Shoot one-hot is 4 dims after metadata. Layout: 16+16+16+6+9 = 63, then 4.
        out[:, 63:67] = 0
        return out
    extra = np.stack([np.asarray(row["base_stats"], dtype=np.float32) for row in rows])
    if extra.shape[1] != BASE_RENDER_STATS:
        raise RuntimeError("base stats width changed")
    if kind == "base":
        return np.concatenate([base, extra], axis=1)
    if kind == "base_noshot":
        out = base.copy()
        out[:, 63:67] = 0
        return np.concatenate([out, extra], axis=1)
    raise KeyError(kind)


def _fit_predict(train: list[dict], test: list[dict], kind: str, *, demean: bool, prior: bool) -> dict[str, np.ndarray]:
    exposure_prior = fit_exposure_prior(train) if prior else None
    means = {name: float(np.mean([row["sliders"][name] for row in train])) for name in KEY_SLIDERS}
    by_shoot: dict[str, dict[str, float]] = {}
    if demean:
        grouped: dict[str, dict[str, list[float]]] = {}
        for row in train:
            bucket = grouped.setdefault(row.get("catalog") or "", {name: [] for name in KEY_SLIDERS})
            for name in KEY_SLIDERS:
                bucket[name].append(float(row["sliders"][name]))
        by_shoot = {
            catalog: {name: float(np.mean(values)) for name, values in names.items() if values}
            for catalog, names in grouped.items()
        }
    x_train = _matrix(train, kind)
    x_test = _matrix(test, kind)
    predicted = {}
    for name in KEY_SLIDERS:
        labels = []
        for row in train:
            absolute = float(row["sliders"][name])
            if demean:
                anchor = by_shoot.get(row.get("catalog") or "", {}).get(name, means[name])
                labels.append(absolute - anchor)
            else:
                labels.append(
                    slider_target(
                        absolute,
                        name,
                        _signal_for_target(row),
                        True,
                        exposure_prior if name == "Exposure2012" else None,
                    )
                )
        weight = None
        if exposure_prior and name in {"Exposure2012", "Contrast2012"}:
            weight = np.array([4.0 if row.get("pixels_available") else 1.0 for row in train], dtype=np.float32)
        dataset = lgb.Dataset(x_train, label=np.asarray(labels, dtype=np.float32), weight=weight)
        booster = lgb.train({**LGB, "alpha": HUBER_ALPHA[name]}, dataset, num_boost_round=80)
        raw = booster.predict(x_test)
        values = []
        for row, value in zip(test, raw):
            if demean:
                catalog = row.get("catalog") or ""
                anchor = by_shoot.get(catalog, {}).get(name, means[name])
                if name in RELATIVE_SLIDERS:
                    # Demean was on the absolute label. Do not add as-shot again.
                    values.append(float(value) + anchor)
                else:
                    values.append(float(value) + anchor)
            else:
                values.append(
                    slider_absolute(
                        float(value),
                        name,
                        _signal_for_target(row),
                        True,
                        exposure_prior if name == "Exposure2012" else None,
                    )
                )
        predicted[name] = np.asarray(values, dtype=np.float64)
    return predicted


def _pixel_ridge(train: list[dict], test: list[dict], fallback: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Pixel rows use a ridge on the base-render stats. Other rows keep the fallback."""
    train_pix = [row for row in train if float(row["base_stats"][-1]) > 0]
    predicted = {name: fallback[name].copy() for name in KEY_SLIDERS}
    if len(train_pix) < 12:
        return predicted
    x_train = np.stack([row["base_stats"] for row in train_pix]).astype(np.float64)
    x_train = np.c_[x_train, np.ones(len(train_pix))]
    lam = 3.0
    eye = np.eye(x_train.shape[1])
    eye[-1, -1] = 0.0
    gram = x_train.T @ x_train + lam * eye
    for name in SCORED:
        y = np.array([float(row["sliders"][name]) for row in train_pix], dtype=np.float64)
        if name in RELATIVE_SLIDERS:
            y = y - np.array([float(row.get("as_shot_temp") or 5500) if name == "Temperature" else float(row.get("as_shot_tint") or 0) for row in train_pix])
        weight = np.linalg.solve(gram, x_train.T @ y)
        for index, row in enumerate(test):
            if float(row["base_stats"][-1]) <= 0:
                continue
            x = np.append(np.asarray(row["base_stats"], dtype=np.float64), 1.0)
            value = float(x @ weight)
            if name == "Temperature":
                value += float(row.get("as_shot_temp") or 5500)
            elif name == "Tint":
                value += float(row.get("as_shot_tint") or 0)
            predicted[name][index] = value
    return predicted


def _mae(rows: list[dict], predicted: dict[str, np.ndarray], train: list[dict]) -> dict:
    means = {name: float(np.mean([row["sliders"][name] for row in train])) for name in KEY_SLIDERS}
    per = {}
    for name in KEY_SLIDERS:
        truth = np.array([float(row["sliders"][name]) for row in rows], dtype=np.float64)
        pred = predicted[name]
        base = np.full_like(truth, means[name])
        per[name] = {
            "mae": round(float(np.mean(np.abs(pred - truth))), 4),
            "mean_baseline_mae": round(float(np.mean(np.abs(base - truth))), 4),
            "mean_error": round(float(np.mean(pred - truth)), 4),
            "rows": len(rows),
        }
    return per


def _micro(parts: list[tuple[list[dict], dict[str, np.ndarray], list[dict]]], *, pixels_only: bool = False) -> dict:
    """Mean absolute error with each fold's own training-set mean as the baseline."""
    abs_err = {name: [] for name in KEY_SLIDERS}
    base_err = {name: [] for name in KEY_SLIDERS}
    signed = {name: [] for name in KEY_SLIDERS}
    rows = 0
    for test, pred, train in parts:
        means = {name: float(np.mean([row["sliders"][name] for row in train])) for name in KEY_SLIDERS}
        for index, row in enumerate(test):
            if pixels_only and float(row["base_stats"][-1]) <= 0:
                continue
            rows += 1
            for name in KEY_SLIDERS:
                truth = float(row["sliders"][name])
                value = float(pred[name][index])
                abs_err[name].append(abs(value - truth))
                base_err[name].append(abs(means[name] - truth))
                signed[name].append(value - truth)
    per = {}
    for name in KEY_SLIDERS:
        per[name] = {
            "mae": round(float(np.mean(abs_err[name])), 4) if rows else None,
            "mean_baseline_mae": round(float(np.mean(base_err[name])), 4) if rows else None,
            "mean_error": round(float(np.mean(signed[name])), 4) if rows else None,
            "rows": rows,
            "beats_mean_baseline": bool(rows and float(np.mean(abs_err[name])) < float(np.mean(base_err[name])) - 1e-6),
        }
    return {"rows": rows, "per_slider": per}


def _normalized(block: dict) -> float:
    per = block["per_slider"]
    return float(np.mean([per[name]["mae"] / SLIDER_SPANS[name] for name in SCORED]))


def main() -> None:
    rows = _rows()
    _attach_base(rows)
    slider_rows = [row for row in rows if row.get("catalog") in SHOOTS]
    recipes = [
        ("v14", "v14", False, True),
        ("v14_noshot", "v14_noshot", False, True),
        ("base", "base", False, True),
        ("base_noshot", "base_noshot", False, True),
        ("base_demean", "base", True, False),
        ("base_demean_prior", "base", True, True),
    ]
    folded: dict[str, list] = {name: [] for name, *_rest in recipes}
    folded["pixel_ridge"] = []
    by_shoot = {name: {} for name in folded}
    for held in SHOOTS:
        train = [row for row in slider_rows if row.get("catalog") != held]
        test = [row for row in slider_rows if row.get("catalog") == held]
        print(f"hold out {held}: train {len(train)} test {len(test)}", flush=True)
        v14_pred = None
        for name, kind, demean, prior in recipes:
            pred = _fit_predict(train, test, kind, demean=demean, prior=prior)
            folded[name].append((test, pred, train))
            by_shoot[name][held] = _mae(test, pred, train)
            if name == "v14":
                v14_pred = pred
            print(f"  {name} exposure {by_shoot[name][held]['Exposure2012']['mae']}", flush=True)
        ridge = _pixel_ridge(train, test, v14_pred)
        folded["pixel_ridge"].append((test, ridge, train))
        by_shoot["pixel_ridge"][held] = _mae(test, ridge, train)
        print(f"  pixel_ridge exposure {by_shoot['pixel_ridge'][held]['Exposure2012']['mae']}", flush=True)

    summary = {}
    v14_norm = None
    for name, parts in folded.items():
        pooled = _micro(parts)
        pixels = _micro(parts, pixels_only=True)
        norm = _normalized(pooled)
        if name == "v14":
            v14_norm = norm
        summary[name] = {
            "rows": pooled["rows"],
            "normalized_mae": round(norm, 6),
            "per_slider": pooled["per_slider"],
            "with_base_render": pixels,
            "by_shoot": by_shoot[name],
        }
        print(f"{name} normalized {norm:.6f}", flush=True)
    best = min(summary, key=lambda name: summary[name]["normalized_mae"])
    report = {
        "split": "leave-one-shoot-out on sample_wedding, sample_portrait, sample_shoot. The test shoot's label mean is not a feature and not the baseline.",
        "mean_baseline": "Mean of the other shoots' labels, scored per fold and pooled.",
        "constant_sliders": "Vibrance and Saturation are constant in this drop and are left out of the normalized mean.",
        "v14_normalized_mae": None if v14_norm is None else round(v14_norm, 6),
        "best": best,
        # Normalized score only. A lower number is not a version bump when Exposure gets worse.
        "beats_v14": best != "v14" and summary[best]["normalized_mae"] < (v14_norm or 0),
        "recipes": summary,
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"best": best, "beats_v14": report["beats_v14"], "report": str(REPORT)}, indent=2), flush=True)


if __name__ == "__main__":
    main()
