"""Leave-one-shoot-out for a per-shoot style offset on the 1.12.0 head.

Reveals k edited frames in the held-out shoot, shifts the other frames by
the shrunk residual mean, and scores only the frames that were not revealed.
k = 0 reveals nothing and must match the published 1.12.0 errors.

    python scripts/style_offset_loso.py
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

import numpy as np

from aos_engine.style_offset import reveal_count, shrunk_residual_mean
from aos_engine.train import KEY_SLIDERS, SLIDER_SPANS
from slider_cycle import BEST_PATH, FLOORS, REPORT_DIR, SCORED, collect_predictions

KS = (0, 3, 5, 10)
# A clear win is a normalized-MAE drop on the unrevealed frames, not a
# rounding tick. 0.0005 is about two percent of the 1.12.0 score.
CLEAR_DROP = 0.0005


def _published() -> dict[str, float]:
    best = json.loads(BEST_PATH.read_text(encoding="utf-8"))
    table = best["per_slider"]
    return {name: float(table[name]["mae"] if isinstance(table[name], dict) else table[name]) for name in KEY_SLIDERS}


def score_k(rows: list[dict], k: int) -> dict:
    """MAE on frames that were not revealed. k = 0 scores every frame."""
    by_shoot: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_shoot[row["shoot"]].append(row)
    errors: dict[str, list[float]] = {name: [] for name in KEY_SLIDERS}
    plain: dict[str, list[float]] = {name: [] for name in KEY_SLIDERS}
    revealed_frames = 0
    scored_frames = 0
    for shoot, frames in by_shoot.items():
        file_ids = sorted({frame["file_id"] for frame in frames})
        keep = reveal_count(len(file_ids), k)
        revealed = set(file_ids[:keep])
        revealed_frames += len(revealed)
        scored_frames += len(file_ids) - len(revealed)
        by_slider: dict[str, list[dict]] = defaultdict(list)
        for frame in frames:
            by_slider[frame["slider"]].append(frame)
        for name, group in by_slider.items():
            shown = [frame for frame in group if frame["file_id"] in revealed]
            hidden = [frame for frame in group if frame["file_id"] not in revealed]
            offset = shrunk_residual_mean([frame["label"] - frame["predicted"] for frame in shown])
            for frame in hidden:
                errors[name].append(abs(frame["predicted"] + offset - frame["label"]))
                plain[name].append(abs(frame["predicted"] - frame["label"]))
    per = {}
    for name in KEY_SLIDERS:
        err = errors[name]
        base = plain[name]
        per[name] = {
            "mae": None if not err else round(float(np.mean(err)), 4),
            "unshifted_mae": None if not base else round(float(np.mean(base)), 4),
            "rows": len(err),
        }
    shifted = [per[name]["mae"] / SLIDER_SPANS[name] for name in SCORED if per[name]["mae"] is not None]
    unshifted = [per[name]["unshifted_mae"] / SLIDER_SPANS[name] for name in SCORED if per[name]["unshifted_mae"] is not None]
    return {
        "k": k,
        "revealed_frames_per_shoot_cap": k,
        "revealed_frame_slots": revealed_frames,
        "scored_frame_slots": scored_frames,
        "normalized_mae": None if not shifted else round(float(np.mean(shifted)), 6),
        "unshifted_normalized_mae": None if not unshifted else round(float(np.mean(unshifted)), 6),
        "per_slider": per,
    }


def matches_published(report: dict, published: dict[str, float], normalized: float) -> list[str]:
    """k = 0, rounded the same way as the shipped head."""
    mismatches = []
    if report["normalized_mae"] != round(normalized, 6):
        mismatches.append(f"normalized {report['normalized_mae']} != {round(normalized, 6)}")
    for name in KEY_SLIDERS:
        got = report["per_slider"][name]["mae"]
        expected = round(published[name], 4)
        if got != expected:
            mismatches.append(f"{name} {got} != {expected}")
    return mismatches


def main() -> None:
    published = _published()
    best = json.loads(BEST_PATH.read_text(encoding="utf-8"))
    rows = collect_predictions("sat_mean")
    reports = [score_k(rows, k) for k in KS]
    zero = reports[0]
    mismatches = matches_published(zero, published, float(best["normalized_mae"]))
    if mismatches:
        print("k=0 does not match 1.12.0: " + "; ".join(mismatches), file=sys.stderr)
        raise SystemExit(1)
    winners = []
    for report in reports:
        if report["k"] == 0:
            report["ship"] = False
            continue
        drop = float(report["unshifted_normalized_mae"]) - float(report["normalized_mae"])
        worse = []
        for name in KEY_SLIDERS:
            new = report["per_slider"][name]["mae"]
            old = report["per_slider"][name]["unshifted_mae"]
            if new is None or old is None:
                continue
            delta = new - old
            if delta > FLOORS[name] and delta / max(old, 1e-9) > 0.02:
                worse.append(f"{name} {old:.4f} -> {new:.4f}")
        report["drop"] = round(drop, 6)
        report["worse"] = worse
        report["clear"] = drop >= CLEAR_DROP and not worse
        if report["clear"]:
            winners.append(report["k"])
    out = {
        "recipe": "sat_mean",
        "kappa": 5,
        "k0_matches_1_12_0": True,
        "clear_drop": CLEAR_DROP,
        "clear_winners": winners,
        "ship": bool(winners),
        "folds": reports,
    }
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / "style-offset-loso.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "report": str(path),
                "k0_matches_1_12_0": True,
                "folds": [
                    {
                        "k": item["k"],
                        "normalized_mae": item["normalized_mae"],
                        "unshifted_normalized_mae": item["unshifted_normalized_mae"],
                        "clear": item.get("clear", False),
                    }
                    for item in reports
                ],
                "ship": bool(winners),
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
