"""Score the photographer's labeled shoots. Does not write cull_lambdarank.txt.

Reads three metadata CSVs (labels, ARW EXIF, delivered-JPEG EXIF) and
leaves them out of git. The catalog feature CSV is not pooled in: it has
no SequenceNumber and no sub-second clock, so its bursts are not this grouping.

The ranker sees per-shoot z-scored EXIF and burst position, then the burst
mean removed. Sharpness, eyes, and DINOv2 are absent until the Mac preview
pass. The frozen 1.4.0 file is scored with those image slots at zero.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from aos_engine.cull_eval import loso_rank_scores, per_shoot_top1, within_group_metrics
from aos_engine.cull_features import per_shoot_standardize, within_group_delta
from aos_engine.cull_labels import (
    IMAGE_FEATURE_NAMES,
    burst_ids,
    burst_position,
    collapse_copies,
    exif_feature_matrix,
    file_grades,
    folder_role,
    match_delivered,
    mark_unpicked,
    parse_capture_time,
)
from aos_engine.train import load_booster, pack_features

def _shoot_id(path: str) -> str:
    text = path.replace("\\", "/").casefold()
    if "sample_labeled_a" in text:
        return "sample_labeled_a"
    if "sample_labeled_b" in text:
        return "sample_labeled_b"
    if "sample_labeled_c" in text:
        return "sample_labeled_c"
    return text.split("/", 1)[0] or "unknown"


def _load_arws(path: Path, labels: dict[str, dict]) -> list[dict]:
    rows = []
    with path.open(newline="") as handle:
        for raw in csv.DictReader(handle):
            source = raw.get("SourceFile") or ""
            if not source.lower().endswith(".arw"):
                continue
            label = labels.get(source)
            if label is None:
                continue
            moment = parse_capture_time(raw.get("SubSecDateTimeOriginal"), raw.get("DateTimeOriginal"))
            rows.append(
                {
                    "path": source,
                    "shoot": label["shoot"],
                    "stem": label["stem"],
                    "prior_grade": int(label["grade"]),
                    "role": folder_role(source),
                    "model": (raw.get("Model") or "").strip(),
                    "time": moment,
                    "time_key": moment.isoformat() if moment else "",
                    "sequence": int(float(raw.get("SequenceNumber") or 0)),
                    "release": int(float(raw.get("ReleaseMode2") or 0)),
                    "shutter": (raw.get("ShutterCount") or "").strip(),
                    "iso": float(raw.get("ISO") or 0),
                    "aperture": float(raw.get("FNumber") or 0),
                    "shutter_s": float(raw.get("ExposureTime") or 0),
                    "focal": float(raw.get("FocalLength") or 0),
                    "focus": raw.get("FocusLocation") or "",
                    "focus_mode": int(float(raw.get("FocusMode") or 0)),
                }
            )
    return rows


def _load_jpegs(path: Path) -> list[dict]:
    rows = []
    with path.open(newline="") as handle:
        for raw in csv.DictReader(handle):
            source = raw.get("SourceFile") or ""
            moment = parse_capture_time(raw.get("SubSecDateTimeOriginal"), raw.get("DateTimeOriginal"))
            rows.append(
                {
                    "path": source,
                    "shoot": _shoot_id(source),
                    "model": (raw.get("Model") or "").strip(),
                    "time": moment,
                }
            )
    return rows


def _labels(path: Path) -> dict[str, dict]:
    found = {}
    with path.open(newline="") as handle:
        for raw in csv.DictReader(handle):
            found[raw["source_file"]] = raw
    return found


def _group_stats(rows: list[dict], groups: list[str]) -> dict:
    sizes = Counter(groups)
    multi = [count for count in sizes.values() if count >= 2]
    per_shoot = {}
    for shoot in sorted({row["shoot"] for row in rows}):
        indexes = [index for index, row in enumerate(rows) if row["shoot"] == shoot]
        local = Counter(groups[index] for index in indexes)
        local_multi = [count for count in local.values() if count >= 2]
        per_shoot[shoot] = {
            "frames": len(indexes),
            "groups": len(local),
            "multi_frame_groups": len(local_multi),
            "multi_frame_mean_size": None if not local_multi else round(float(np.mean(local_multi)), 2),
            "largest": max(local.values()) if local else 0,
            "frames_in_a_multi_frame_group": sum(count for count in local_multi),
        }
    return {
        "frames": len(rows),
        "groups": len(sizes),
        "multi_frame_groups": len(multi),
        "multi_frame_mean_size": None if not multi else round(float(np.mean(multi)), 2),
        "largest": max(sizes.values()) if sizes else 0,
        "singleton_groups": sum(1 for count in sizes.values() if count == 1),
        "per_shoot": per_shoot,
    }


def _mean_top1(scores, grades, groups, shoots) -> dict:
    pooled = within_group_metrics(scores, grades, groups)
    per = [row for row in per_shoot_top1(scores, grades, groups, shoots) if row["top1"] is not None]
    mean = None if not per else round(float(np.mean([row["top1"] for row in per])), 4)
    random_mean = None if not per else round(float(np.mean([row["random_in_group"] for row in per])), 4)
    return {
        "mean_top1": mean,
        "mean_random": random_mean,
        "pooled_top1": pooled["top1"],
        "pooled_random": pooled["random_in_group"],
        "pooled_pairwise": pooled["pairwise"],
        "pooled_ndcg": pooled["ndcg"],
        "groups": pooled["groups"],
        "per_shoot": [{key: row[key] for key in ("shoot", "top1", "random_in_group", "groups")} for row in per],
    }


def _blind_matrix(rows: list[dict]) -> np.ndarray:
    packed = []
    for row in rows:
        moment = row.get("time")
        signals = {
            "pixels_available": False,
            "iso": row.get("iso") or 0,
            "aperture": row.get("aperture") or 0,
            "shutter": row.get("shutter_s") or 0,
            "focal": row.get("focal") or 0,
            "camera": row.get("model") or "",
            "captured_at": moment.isoformat() if moment else "",
            "catalog": row.get("shoot") or "",
            "blur": 0,
            "eyes_closed": 0,
            "duplicate": 0,
            "sharpness": 0,
        }
        packed.append(pack_features([], [], [], signals))
    return np.stack(packed).astype(np.float32)


def rebuild(labels_path: Path, arw_path: Path, jpg_path: Path) -> dict:
    labels = _labels(labels_path)
    arws = _load_arws(arw_path, labels)
    jpegs = _load_jpegs(jpg_path)
    prior_reject_delivered = sum(1 for row in arws if row["prior_grade"] == 3 and row["role"] == "reject")
    delivered_paths: set[str] = set()
    # Match inside a shoot so a JPEG cannot land on another shoot's ARW.
    cursor: dict[str, list[int]] = {}
    for index, row in enumerate(arws):
        cursor.setdefault(row["shoot"], []).append(index)
    recall_rows = []
    for shoot, indexes in cursor.items():
        shoot_jpegs = [jpeg for jpeg in jpegs if jpeg["shoot"] == shoot]
        local = match_delivered(shoot_jpegs, [arws[index] for index in indexes])
        for _jpeg_index, arw_index in local:
            delivered_paths.add(arws[indexes[arw_index]]["path"])
        matched = {jpeg_index for jpeg_index, _arw in local}
        usable = [index for index, jpeg in enumerate(shoot_jpegs) if jpeg["time"] is not None and jpeg["model"]]
        total = len(shoot_jpegs)
        recall_rows.append(
            {
                "shoot": shoot,
                "jpegs": total,
                "with_time_and_model": len(usable),
                "matched": len(matched),
                "recall": None if total == 0 else round(len(matched) / total, 4),
                "recall_given_exif": None if not usable else round(len(matched & set(usable)) / len(usable), 4),
            }
        )
    delivered_index = {index for index, row in enumerate(arws) if row["path"] in delivered_paths}
    grades = file_grades(arws, delivered_index)
    for row, grade in zip(arws, grades, strict=True):
        row["grade"] = grade
    collapsed = collapse_copies(arws)
    groups = burst_ids(collapsed)
    final = mark_unpicked([int(row["grade"]) for row in collapsed], groups)
    for row, grade, group in zip(collapsed, final, groups, strict=True):
        row["grade"] = grade
        row["group"] = group
    burst_position(collapsed, groups)
    return {
        "rows": collapsed,
        "groups": groups,
        "recall": {
            "jpegs": len(jpegs),
            "matched": sum(row["matched"] for row in recall_rows),
            "recall": None if not jpegs else round(sum(row["matched"] for row in recall_rows) / len(jpegs), 4),
            "per_shoot": {row["shoot"]: row for row in recall_rows},
        },
        "prior_reject_folder_grade3": prior_reject_delivered,
        "files_in": len(arws),
        "copies_removed": len(arws) - len(collapsed),
        "delivered_files": len(delivered_paths),
        "grade_counts": dict(Counter(final)),
        "grade3_by_role": dict(
            Counter(row["role"] for row in collapsed if row["grade"] == 3)
        ),
        "reject_folder_still_grade3": sum(
            1 for row in collapsed if row["role"] == "reject" and row["grade"] == 3
        ),
    }


def score(rows: list[dict], groups: list[str], ranker: Path) -> dict:
    grades = [int(row["grade"]) for row in rows]
    shoots = [str(row["shoot"]) for row in rows]
    raw = exif_feature_matrix(rows)
    scaled = per_shoot_standardize(raw, shoots)
    centered = within_group_delta(scaled, groups)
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
    blind = _blind_matrix(rows)
    if int(frozen.num_feature()) != blind.shape[1]:
        raise SystemExit(f"{ranker} expects {frozen.num_feature()} features, blinded vector is {blind.shape[1]}.")
    frozen_scores = frozen.predict(blind)
    candidate = _mean_top1(candidate_scores, grades, groups, shoots)
    baseline = _mean_top1(frozen_scores, grades, groups, shoots)
    # The ship gate is pooled within-group top-1: every graded burst counts once.
    # An unweighted mean of the three shoots can hide a loss on the largest shoot.
    beats_frozen = _above(candidate["pooled_top1"], baseline["pooled_top1"])
    beats_random = _above(candidate["pooled_top1"], candidate["pooled_random"])
    return {
        "candidate": candidate,
        "frozen_1_4_0_without_image_features": baseline,
        "beats_frozen": beats_frozen,
        "beats_random": beats_random,
        "ship": False,
        "ship_reason": _ship_reason(candidate, baseline, beats_frozen, beats_random),
        "image_features_missing": list(IMAGE_FEATURE_NAMES),
        "catalog_feature_csv": "not pooled; it has no SequenceNumber and no sub-second clock",
        "frozen_note": (
            "1.4.0 is scored with sharpness, eyes, DINOv2, and the other image slots at zero. "
            "A flat score inside a burst lands on the random-in-group rate."
        ),
    }


def _above(left: float | None, right: float | None) -> bool:
    return left is not None and right is not None and left > right


def _ship_reason(candidate: dict, baseline: dict, beats_frozen: bool, beats_random: bool) -> str:
    if beats_frozen and beats_random:
        return (
            "Pooled within-group top-1 beats the blinded 1.4.0 file and random-in-group. "
            "It is not shipped: sharpness, eyes, and DINOv2 are still missing, and the "
            "live ranker expects the 76-wide vector. cull_lambdarank.txt stays the 1.4.0 file."
        )
    missing = []
    if not beats_frozen:
        missing.append("the blinded 1.4.0 file")
    if not beats_random:
        missing.append("random-in-group")
    return (
        "Not shipped. Pooled within-group top-1 does not beat "
        + " and ".join(missing)
        + f" ({candidate['pooled_top1']} against {baseline['pooled_top1']} and {candidate['pooled_random']}). "
        + "cull_lambdarank.txt stays the 1.4.0 file."
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Rebuild labeled-shoot grades and score within-burst ranking.")
    parser.add_argument("--labels", type=Path, required=True)
    parser.add_argument("--arw-exif", type=Path, required=True)
    parser.add_argument("--jpg-exif", type=Path, required=True)
    parser.add_argument("--ranker", type=Path, default=Path(__file__).resolve().parents[1] / "models" / "brains" / "cull_lambdarank.txt")
    parser.add_argument("--report", type=Path, default=Path("/opt/cursor/artifacts/cull-labeled.json"))
    args = parser.parse_args(argv)
    if not args.ranker.is_file():
        raise SystemExit(f"Frozen ranker is not available at {args.ranker}")
    built = rebuild(args.labels, args.arw_exif, args.jpg_exif)
    ranked = score(built["rows"], built["groups"], args.ranker)
    report = {
        "files_in": built["files_in"],
        "copies_removed": built["copies_removed"],
        "frames": len(built["rows"]),
        "recall": built["recall"],
        "prior_reject_folder_grade3": built["prior_reject_folder_grade3"],
        "reject_folder_still_grade3": built["reject_folder_still_grade3"],
        "delivered_files_matched": built["delivered_files"],
        "grade3_by_role": built["grade3_by_role"],
        "grade_counts": {str(key): value for key, value in sorted(built["grade_counts"].items())},
        "groups": _group_stats(built["rows"], built["groups"]),
        "rank": ranked,
        "live_ranker_untouched": True,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "report": str(args.report),
                "recall": report["recall"]["recall"],
                "ship": False,
                "pooled_top1": ranked["candidate"]["pooled_top1"],
                "frozen_pooled_top1": ranked["frozen_1_4_0_without_image_features"]["pooled_top1"],
                "random_pooled_top1": ranked["candidate"]["pooled_random"],
                "mean_top1": ranked["candidate"]["mean_top1"],
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
