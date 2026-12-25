"""Join Mac preview-feature CSVs onto the rebuilt cull labels.

``scripts/extract_cull_features_mac.py`` writes one CSV per folder piece,
named ``feat-<shoot>-<sub>.csv``. This module matches those rows to the
rebuilt grades on shoot and stem, then fills ``dino_nn`` and ``duplicate``
from DINOv2 inside each burst. It does not read pixels and it does not
write ``cull_lambdarank.txt``.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from aos_engine.cull_labels import EXIF_FEATURE_NAMES, exif_feature_matrix, folder_role
from aos_engine.embeddings import DINO_DIM
from aos_engine.features import FEATURE_NAMES

FEATURE_FILE = re.compile(r"^feat-(?P<shoot>.+)-(?P<sub>[^-]+)\.csv$", re.IGNORECASE)

# Preview columns plus the two burst-embedding features. EXIF is appended later.
MAC_IMAGE_FEATURES = (
    "mean_luma",
    "p5",
    "p50",
    "p95",
    "clip_hi",
    "clip_lo",
    "saturation",
    "preview_sharpness",
    "rg",
    "bg",
    "scene_contrast",
    "sharpness_score",
    "blur",
    "eyes_closed",
    "duplicate",
    "dino_nn",
)


def feature_file_shoot(path: Path) -> str | None:
    """Shoot id from ``feat-<shoot>-<sub>.csv``. The sub is the last hyphen piece."""
    match = FEATURE_FILE.match(path.name)
    if match is None:
        return None
    return match.group("shoot")


def feature_file_sub(path: Path) -> str | None:
    """Folder piece from ``feat-<shoot>-<sub>.csv``."""
    match = FEATURE_FILE.match(path.name)
    if match is None:
        return None
    return match.group("sub").casefold()


def list_feature_csvs(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.glob("feat-*.csv") if feature_file_shoot(path))


def _float(value) -> float:
    if value is None or value == "":
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _stem_key(stem: str) -> str:
    return (stem or "").casefold()


def load_feature_csvs(directory: Path) -> list[dict]:
    """One dict per preview row. Shoot comes from the file name, not a column."""
    rows: list[dict] = []
    for path in list_feature_csvs(directory):
        shoot = feature_file_shoot(path) or ""
        with path.open(newline="") as handle:
            for raw in csv.DictReader(handle):
                stem = (raw.get("stem") or "").strip()
                if not stem:
                    continue
                dinov2 = [_float(raw.get(f"dino_{column}")) for column in range(DINO_DIM)]
                record = {
                    "shoot": shoot,
                    "stem": stem,
                    "sub": feature_file_sub(path) or "",
                    "path": raw.get("path") or "",
                    "role": folder_role(raw.get("path") or ""),
                    "preview_found": int(_float(raw.get("preview_found"))),
                    "eyes": (raw.get("eyes") or "cant_tell").strip().lower(),
                    "sharpness_score": _float(raw.get("sharpness_score")),
                    "blur": int(_float(raw.get("blur"))),
                    "preview_sharpness": _float(raw.get("preview_sharpness") or raw.get("sharpness")),
                    "embed_backend": raw.get("embed_backend") or "",
                    "dinov2": dinov2,
                }
                for name in FEATURE_NAMES:
                    record[name] = _float(raw.get(name))
                rows.append(record)
    return rows


def dedupe_selected(features: Sequence[dict]) -> tuple[list[dict], dict]:
    """One row per shoot and stem when a Selected path is among the copies.

    ``feat-*-rejects.csv`` can include a Selected subfolder that is also in
    ``feat-*-selected.csv``. Those rows are the same photo. The Selected path
    wins, and the dedicated selected file wins over that nested subfolder.
    A stem that is only rejects, or only raw, stays. Two non-selected paths
    of the same stem both stay: a repeated file number can be another exposure.
    The same stem in another shoot is a different photo.
    """
    groups: dict[tuple[str, str], list[dict]] = {}
    order: list[tuple[str, str]] = []
    for row in features:
        key = (str(row.get("shoot") or ""), _stem_key(str(row.get("stem") or "")))
        if key not in groups:
            order.append(key)
            groups[key] = []
        groups[key].append(row)
    kept: list[dict] = []
    dropped = 0
    selected_wins = 0
    for key in order:
        rows = groups[key]
        selected = [row for row in rows if (row.get("role") or "") == "selected"]
        if not selected:
            kept.extend(rows)
            continue
        selected.sort(
            key=lambda row: (
                0 if (row.get("sub") or "") == "selected" else 1,
                0 if "/reject" not in (row.get("path") or "").replace("\\", "/").casefold() else 1,
            )
        )
        if len(rows) > 1:
            selected_wins += 1
            dropped += len(rows) - 1
        kept.append(selected[0])
    return kept, {
        "feature_rows_in": len(features),
        "feature_rows_out": len(kept),
        "dropped_duplicate_rows": dropped,
        "stems_where_selected_won": selected_wins,
    }


def join_on_shoot_stem(labels: Sequence[dict], features: Sequence[dict]) -> tuple[list[dict], dict]:
    """Inner join on shoot and stem. Labels come from labels.csv.

    Stem alone is not unique: the same file number occurs in more than one
    shoot. The shoot id is the feature filename, matched to the labels.csv
    shoot column. A repeated stem uses the feature path's folder role to
    pick one label. A stem that still matches more than one label is left
    unmatched. Guessing would put the wrong grade on a second exposure that
    reused the file number.
    """
    buckets: dict[tuple[str, str], list[dict]] = {}
    for row in labels:
        buckets.setdefault((str(row.get("shoot") or ""), _stem_key(str(row.get("stem") or ""))), []).append(row)
    joined: list[dict] = []
    unmatched = 0
    ambiguous = 0
    for feature in features:
        options = buckets.get((feature["shoot"], _stem_key(feature["stem"])), [])
        if not options:
            unmatched += 1
            continue
        if len(options) == 1:
            chosen = options[0]
        else:
            role = feature.get("role") or "other"
            same = [row for row in options if row.get("role") == role]
            if len(same) != 1:
                ambiguous += 1
                continue
            chosen = same[0]
        merged = dict(chosen)
        merged["feature_path"] = feature.get("path") or ""
        merged["preview_found"] = int(feature.get("preview_found") or 0)
        merged["eyes"] = feature.get("eyes") or "cant_tell"
        merged["sharpness_score"] = float(feature.get("sharpness_score") or 0)
        merged["blur"] = int(feature.get("blur") or 0)
        merged["preview_sharpness"] = float(feature.get("preview_sharpness") or 0)
        merged["embed_backend"] = feature.get("embed_backend") or ""
        merged["dinov2"] = list(feature.get("dinov2") or [0.0] * DINO_DIM)
        for name in FEATURE_NAMES:
            merged[name] = float(feature.get(name) or 0)
        joined.append(merged)
    return joined, {
        "feature_rows": len(features),
        "label_rows": len(labels),
        "joined": len(joined),
        "unmatched": unmatched,
        "ambiguous_stem": ambiguous,
    }


def attach_burst_embeddings(rows: list[dict]) -> None:
    """Nearest DINOv2 neighbor and the softer near-copy, inside the burst only.

    A lookalike in another burst does not count. A one-frame burst has
    ``dino_nn`` 0 and ``duplicate`` 0.
    """
    from aos_engine.cull import assign_dino_clusters

    buckets: dict[str, list[int]] = {}
    for index, row in enumerate(rows):
        buckets.setdefault(str(row.get("group") or f"solo-{index}"), []).append(index)
    for indexes in buckets.values():
        frames = []
        vectors = []
        for index in indexes:
            row = rows[index]
            vector = row.get("dinov2") or [0.0] * DINO_DIM
            frames.append({"focus": float(row.get("sharpness_score") or 0), "signals": {}})
            vectors.append(vector)
        assign_dino_clusters(frames, vectors)
        for frame, index in zip(frames, indexes, strict=True):
            rows[index]["dino_nn"] = float(frame.get("dino_nn") or 0)
            rows[index]["duplicate"] = int(frame.get("dup_loser") or 0)
            rows[index]["dup_cluster_size"] = int(frame.get("dup_cluster_size") or 0)


def mac_feature_matrix(rows: Sequence[dict]) -> np.ndarray:
    """Preview stats, eyes, sharpness, burst embeddings, then EXIF and burst position."""
    image = np.zeros((len(rows), len(MAC_IMAGE_FEATURES)), dtype=np.float64)
    for index, row in enumerate(rows):
        eyes_closed = 1.0 if row.get("eyes") == "closed" else 0.0
        values = {
            "mean_luma": _float(row.get("mean_luma")),
            "p5": _float(row.get("p5")),
            "p50": _float(row.get("p50")),
            "p95": _float(row.get("p95")),
            "clip_hi": _float(row.get("clip_hi")),
            "clip_lo": _float(row.get("clip_lo")),
            "saturation": _float(row.get("saturation")),
            "preview_sharpness": _float(row.get("preview_sharpness")),
            "rg": _float(row.get("rg")),
            "bg": _float(row.get("bg")),
            "scene_contrast": _float(row.get("scene_contrast")),
            "sharpness_score": _float(row.get("sharpness_score")),
            "blur": _float(row.get("blur")),
            "eyes_closed": eyes_closed,
            "duplicate": _float(row.get("duplicate")),
            "dino_nn": _float(row.get("dino_nn")),
        }
        image[index] = [values[name] for name in MAC_IMAGE_FEATURES]
    exif = exif_feature_matrix(rows)
    return np.concatenate([image, exif], axis=1)


def mac_feature_names() -> tuple[str, ...]:
    return MAC_IMAGE_FEATURES + EXIF_FEATURE_NAMES


def frozen_matrix(rows: Sequence[dict]) -> np.ndarray:
    """76-wide vector the 1.4.0 ranker expects, with the preview slots filled in."""
    from aos_engine.train import pack_features

    packed = []
    for row in rows:
        moment = row.get("time")
        preview = int(row.get("preview_found") or 0) == 1 or any(row.get("dinov2") or [])
        base = [float(row.get(name) or 0) for name in FEATURE_NAMES]
        signals = {
            "pixels_available": preview,
            "iso": row.get("iso") or 0,
            "aperture": row.get("aperture") or 0,
            "shutter": row.get("shutter_s") or 0,
            "focal": row.get("focal") or 0,
            "camera": row.get("model") or "",
            "captured_at": moment.isoformat() if moment is not None and hasattr(moment, "isoformat") else "",
            "catalog": row.get("shoot") or "",
            "blur": int(row.get("blur") or 0),
            "eyes_closed": 1 if row.get("eyes") == "closed" else 0,
            "duplicate": int(row.get("duplicate") or 0),
            "sharpness": float(row.get("sharpness_score") or 0),
            "dup_cluster_size": int(row.get("dup_cluster_size") or 0),
            "dup_loser": int(row.get("duplicate") or 0),
            "dino_nn": float(row.get("dino_nn") or 0),
        }
        packed.append(pack_features(base, row.get("dinov2") or [], [], signals))
    if not packed:
        return np.zeros((0, 1), dtype=np.float32)
    return np.stack(packed).astype(np.float32)
