"""Load the photographer's Lightroom catalogs and XMP sidecars and fit the real brains.

Catalogs still store external-drive paths. A filename match
against the staged ARWs is the remap. Pairing is not a gate: every edit
row trains the slider regressors, whether or not the raw is staged.

XMP sidecars in this drop carry ratings, not Camera Raw slider values.
Slider targets come from Adobe_imageDevelopSettings. Ratings in an XMP
are used when the catalog has none for that filename.

The staged tree is read-only. Catalogs are copied to a temp file before
SQLite opens them. Nothing here is written back to the photo store, and
nothing from that store belongs in git.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path

import numpy as np

from aos_engine.cull import assign_dino_clusters, detect_eyes
from aos_engine.develop_text import parse_develop_text, slider_values
from aos_engine.embeddings import describe_backend, embed_preview
from aos_engine.features import as_shot_temp_tint, catalog_exposure_to_physical, ev100, features_from_preview, sharpness_score
from aos_engine.raw_decode import _numbers, _pick, extract_preview, read_exif
from aos_engine.train import KEY_SLIDERS, HUBER_ALPHA, REAL_BRAIN_VERSION, _signal_for_target, fit_ranker, pack_features, signal_source, slider_absolute, train_models

DEFAULT_ROOT = Path(os.environ.get("AOS_TESTDATA_DIR") or "/nonexistent/aos-testdata")
BRAIN_DIR = Path(os.environ.get("AOS_PERSONAL_BRAIN", "/tmp/aos-personal-brain"))
REPORT_PATH = Path(os.environ.get("AOS_GT_REPORT", "/opt/cursor/artifacts/ground-truth-report.json"))

CATALOGS = (
    ("sample_wedding", "sample_wedding/LR/LR.lrcat"),
    ("sample_portrait", "sample_portrait/LR/LR.lrcat"),
    ("sample_shoot", "sample_shoot/lr/lr.lrcat"),
)

INVENTORY_SQL = """
SELECT i.id_local, i.captureTime, i.rating, i.pick, i.colorLabels,
       rf.absolutePath, fo.pathFromRoot, lf.baseName, lf.extension,
       cm.value AS camera,
       e.aperture, e.focalLength, e.isoSpeedRating, e.shutterSpeed, e.flashFired,
       ds.text AS develop_text
FROM Adobe_images i
JOIN AgLibraryFile lf ON lf.id_local = i.rootFile
JOIN AgLibraryFolder fo ON fo.id_local = lf.folder
JOIN AgLibraryRootFolder rf ON rf.id_local = fo.rootFolder
LEFT JOIN AgHarvestedExifMetadata e ON e.image = i.id_local
LEFT JOIN AgInternedExifCameraModel cm ON cm.id_local = e.cameraModelRef
LEFT JOIN Adobe_imageDevelopSettings ds ON ds.image = i.id_local
"""

_RATING_ATTR = re.compile(r'(?:xmp|xap):Rating="(-?\d+)"')
_RATING_ELEM = re.compile(r"<(?:xmp|xap):Rating>(-?\d+)</(?:xmp|xap):Rating>")


def testdata_root() -> Path:
    return DEFAULT_ROOT


def available() -> bool:
    root = testdata_root()
    return root.exists() and any(root.rglob("*.ARW"))


def verify_checksums(root: Path | None = None) -> dict:
    root = root or testdata_root()
    listing = root / "SHA256SUMS_source.txt"
    if not listing.exists():
        return {"ok": False, "error": "SHA256SUMS_source.txt missing"}
    checked = failed = 0
    failures = []
    for line in listing.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, _, rel = line.partition(" ")
        rel = rel.strip()
        path = root / rel
        checked += 1
        if not path.exists():
            failed += 1
            failures.append(rel)
            continue
        if _sha256(path) != digest:
            failed += 1
            failures.append(rel)
    return {"ok": failed == 0, "checked": checked, "failed": failed, "failures": failures[:8]}


def load_edit_rows(root: Path | None = None, *, with_pixels: bool = True) -> dict:
    root = root or testdata_root()
    if not root.exists():
        raise FileNotFoundError(f"Testdata is not mounted at {root}")
    staged = _staged_index(root)
    xmp_index = _xmp_index(root)
    catalog_rows: list[dict] = []
    catalogs = []
    seen_names: dict[str, set[str]] = {}
    for name, rel in CATALOGS:
        path = root / rel
        if not path.exists():
            catalogs.append({"name": name, "missing": True, "path": str(path)})
            continue
        copied = _copy_catalog(path)
        rows, summary = _read_catalog(copied, name, staged, xmp_index)
        catalogs.append(summary)
        catalog_rows.extend(rows)
        seen_names[name] = {row["filename"].lower() for row in rows}
    xmp_only = _xmp_only_rows(xmp_index, seen_names, staged)
    rows = catalog_rows + xmp_only
    if with_pixels:
        _attach_pixels(rows)
    for row in rows:
        row["features"] = pack_features(
            row["engine_features"],
            row["dinov2"],
            row["openclip"],
            row["signals"],
        )
        row["holdout"] = _holdout(row["split_key"])
    return {
        "rows": rows,
        "catalogs": catalogs,
        "staged_arw": sum(len(paths) for paths in staged.values()),
        "xmp_files": sum(len(items) for items in xmp_index.values()),
        "xmp_with_sliders": 0,
        "xmp_note": "Sidecars in this drop store ratings and camera metadata. Camera Raw slider values are in the catalogs, not the XMP.",
    }


def evaluate_and_fit(root: Path | None = None, dest: Path | None = None) -> dict:
    """Hold out frames, score MAE against a mean baseline, then refit on every row."""
    root = root or testdata_root()
    dest = dest or BRAIN_DIR
    print("loading catalogs, xmp ratings, and staged previews", flush=True)
    loaded = load_edit_rows(root)
    rows = loaded["rows"]
    print(f"loaded {len(rows)} rows", flush=True)
    slider_rows = [row for row in rows if row.get("sliders")]
    train = [row for row in rows if not row["holdout"]]
    hold = [row for row in slider_rows if row["holdout"]]
    if len([row for row in train if row.get("sliders")]) < 20 or len(hold) < 5:
        raise RuntimeError(f"Split too small: train {len(train)} hold {len(hold)}")
    hold_dir = Path(tempfile.mkdtemp(prefix="aos-gt-hold-"))
    print(f"training holdout model on {len(train)} rows", flush=True)
    train_models(
        hold_dir,
        train,
        version=REAL_BRAIN_VERSION,
        data_source="personal-lightroom-holdout",
        note="Holdout fit. Not the runtime brain.",
        rounds=80,
    )
    print("scoring holdout", flush=True)
    hold_regs, hold_ranker = _load_fitted(hold_dir)
    hold_manifest = json.loads((hold_dir / "manifest.json").read_text(encoding="utf-8"))
    train_sliders = [row for row in train if row.get("sliders")]
    metrics = _slider_metrics(
        hold_regs,
        train_sliders,
        hold,
        relative=True,
        exposure_prior=hold_manifest.get("exposure_prior"),
    )
    metrics["exposure_prior"] = hold_manifest.get("exposure_prior")
    metrics["absolute_target_ablation"] = _absolute_ablation(train_sliders, hold)
    metrics["relative_wb"] = (
        "The scored model predicts Temperature and Tint as deltas from as-shot, then adds as-shot back before MAE. "
        "absolute_target_ablation is the same features with absolute labels. "
        "Vibrance and Saturation do not vary in this catalog, so MAE 0 against the mean is not a learned adjustment."
    )
    cull_hold = _cull_metrics(hold_ranker, [row for row in rows if row.get("holdout")])
    print("refitting on every edit row", flush=True)
    manifest = train_models(
        dest,
        rows,
        version=REAL_BRAIN_VERSION,
        data_source="personal-lightroom",
        note=(
            "Fit on every edit row parsed from the staged Lightroom catalogs. "
            "Temperature and Tint are deltas from as-shot (5500 K and tint 0 when as-shot was not measured). "
            "Exposure is a residual from a brightness prior (preview luma when the raw is staged, otherwise the shoot mean). "
            "The renderer applies the per-camera fitted base curve once (baseline EV, then the LUT) and Exposure2012 once on top of it. "
            "The baseline is not subtracted from the slider, so XMP still carries the photographer's Lightroom Exposure2012. "
            "PROFILE_BASELINE_EV stays 0 and is not a second lift. "
            "Catalog aperture and shutter are APEX Av and Tv and are converted to f-number and seconds before the features are built, matching raw EXIF. "
            "Exposure and Contrast upweight rows that have a preview. "
            "Features are per-shoot, a lighting cluster, image statistics, sharpness, eyes, DINOv2 duplicate clusters, and the embedding projection. "
            f"Embedding backend at fit time: {describe_backend()}. "
            "Rows without a staged raw still train the sliders. Pairing was not a gate. "
            "XMP sidecars in this drop did not contain Camera Raw slider values."
        ),
        rounds=80,
    )
    print("refit on every row", flush=True)
    _, full_ranker = _load_fitted(dest)
    cull_refit = _cull_metrics(full_ranker, rows)
    strat_train, strat_hold = _stratified_cull_split(rows)
    print(
        f"cull stratified holdout heroes {sum(1 for row in strat_hold if int(row.get('relevance') or 0) >= 4)} of {len(strat_hold)}",
        flush=True,
    )
    cull_stratified = _score_cull_split(strat_train, strat_hold)
    cull_loso = _leave_one_shoot_out(rows)
    separates = bool(
        cull_stratified
        and cull_stratified.get("auc") is not None
        and cull_stratified["auc"] >= 0.6
        and (cull_stratified.get("heroes") or 0) >= 3
    )
    cull = {
        "label_definition": (
            "Grade 4: rating >= 5 or pick > 0. Grade 3: a color label or rating 2–4. "
            "Grade 2: a manual develop step and an export history step. Grade 1: edited or exported, not both. "
            "Grade 0: untouched, or a negative pick. Hero AUC uses grade 4. "
            "auc_grade_at_least_3 treats grade 3 and 4 as the positive class. "
            "NDCG uses the grade. Groups whose grades do not vary are left out of NDCG. "
            "hash_holdout is sha256 % 5 and usually keeps a single hero, so its AUC is not a usable test. "
            "hero_stratified holds out every third hero (sorted by split key) plus the non-hero hash holdout. "
            "leave_one_shoot_out trains on the other catalogs. Pixel features exist only for staged raws."
        ),
        "heroes_total": sum(1 for row in rows if (row.get("rating") or 0) >= 5 or (row.get("pick") or 0) > 0),
        "edited": sum(1 for row in rows if row.get("edited")),
        "exported": sum(1 for row in rows if row.get("exported")),
        "untouched": sum(1 for row in rows if row.get("untouched")),
        "color_label_rows": sum(1 for row in rows if row.get("label")),
        "rows_with_a_relevance_label": sum(1 for row in rows if "relevance" in row),
        "hash_holdout": cull_hold,
        "holdout": cull_stratified,
        "hero_stratified": cull_stratified,
        "leave_one_shoot_out": cull_loso,
        "all_rows_refit": cull_refit,
        "separates_frames": separates,
        "pixel_features_note": (
            "Staged raws on disk: the filename index used at fit time. "
            "Catalog previews were not available (no JPEG tiles in the lrcat-data files, no loose JPEGs). "
            "Sharpness, eyes, and DINOv2 are filled only for rows whose raw was staged."
        ),
        "note": _cull_note(cull_stratified, separates),
    }
    report = {
        "data_source": "personal-lightroom",
        "version": manifest["version"],
        "brain_dir": str(dest),
        "pairing_gate": False,
        "checksums": verify_checksums(root),
        "staged_arw": loaded["staged_arw"],
        "xmp_files": loaded["xmp_files"],
        "xmp_note": loaded["xmp_note"],
        "catalogs": loaded["catalogs"],
        "rows_total": len(rows),
        "rows_with_sliders": len(slider_rows),
        "rows_without_pixels": sum(1 for row in slider_rows if not row["pixels_available"]),
        "rows_with_pixels": sum(1 for row in slider_rows if row["pixels_available"]),
        "rows_xmp_only": sum(1 for row in rows if row.get("origin") == "xmp"),
        "holdout_rows": len(hold),
        "train_rows": len(train),
        "holdout_fraction": round(len(hold) / max(1, len(slider_rows)), 4),
        "sliders": metrics,
        "cull": cull,
        "embeddings_backend": describe_backend(),
        "manifest": {
            key: manifest[key]
            for key in (
                "version",
                "data_source",
                "rows_used_for_sliders",
                "rows_without_pixels",
                "pairing_gate",
                "feature_width",
                "relative_wb",
            )
            if key in manifest
        },
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def shoot_dirs(root: Path | None = None) -> list[tuple[str, Path]]:
    root = root or testdata_root()
    labeled = []
    for folder_name, path in (
        ("sample_wedding", root / "sample_wedding/Raw"),
        ("sample_portrait", root / "sample_portrait/raw"),
        ("sample_shoot", root / "sample_shoot/raw"),
        ("sample_family", root / "sample_family/Selected"),
    ):
        if path.exists():
            labeled.append((folder_name, path))
    return labeled


def _staged_index(root: Path) -> dict[str, list[Path]]:
    index: dict[str, list[Path]] = {}
    for path in root.rglob("*.ARW"):
        if path.name.startswith("._"):
            continue
        index.setdefault(path.name.lower(), []).append(path)
    for path in root.rglob("*.arw"):
        if path.name.startswith("._"):
            continue
        index.setdefault(path.name.lower(), []).append(path)
    return index


def _xmp_index(root: Path) -> dict[str, list[dict]]:
    index: dict[str, list[dict]] = {}
    for path in root.rglob("*.xmp"):
        if path.name.startswith("._"):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rating = None
        match = _RATING_ATTR.search(text) or _RATING_ELEM.search(text)
        if match:
            rating = int(match.group(1))
        index.setdefault(path.stem.lower(), []).append({"path": str(path), "rating": rating, "shoot": path.parts[-3] if len(path.parts) >= 3 else ""})
    return index


def _copy_catalog(src: Path) -> Path:
    dest = Path(tempfile.mkdtemp(prefix="aos-lrcat-")) / src.name
    shutil.copy2(src, dest)
    return dest


def _read_catalog(path: Path, name: str, staged: dict[str, list[Path]], xmp_index: dict[str, list[dict]]) -> tuple[list[dict], dict]:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        raw_rows = [dict(row) for row in conn.execute(INVENTORY_SQL)]
        history_rows = conn.execute("SELECT image, name FROM Adobe_libraryImageDevelopHistoryStep").fetchall()
    finally:
        conn.close()
    history: dict[int, list[str]] = {}
    for image_id, step_name in history_rows:
        history.setdefault(int(image_id), []).append(str(step_name or ""))
    roots: dict[str, int] = {}
    remapped = 0
    with_sliders = 0
    heroes = picks = 0
    edited_n = exported_n = untouched_n = color_n = 0
    rating_hist: dict[str, int] = {}
    rows = []
    for raw in raw_rows:
        filename = f"{raw.get('baseName')}.{raw.get('extension')}"
        root_path = raw.get("absolutePath") or ""
        roots[root_path] = roots.get(root_path, 0) + 1
        staged_path = _match_staged(filename, raw.get("pathFromRoot") or "", staged)
        if staged_path is not None:
            remapped += 1
        parsed = parse_develop_text(raw.get("develop_text"))
        sliders = slider_values(parsed)
        if sliders:
            with_sliders += 1
            sliders = {key: value for key, value in sliders.items() if key != "_filled"}
        rating = raw.get("rating")
        xmp_hit = xmp_index.get(filename.lower()) or xmp_index.get(Path(filename).stem.lower()) or []
        if rating is None and xmp_hit and xmp_hit[0].get("rating") is not None:
            rating = xmp_hit[0]["rating"]
        pick = raw.get("pick")
        label = (raw.get("colorLabels") or "").strip()
        steps = history.get(int(raw["id_local"]), [])
        edited = any(not step.startswith("Import") and not step.startswith("Export") for step in steps)
        exported = any(step.startswith("Export") for step in steps)
        relevance = grade_relevance(rating, pick, label, edited, exported)
        if rating is not None and int(rating) >= 5:
            heroes += 1
        if pick is not None and float(pick) > 0:
            picks += 1
        if edited:
            edited_n += 1
        else:
            untouched_n += 1
        if exported:
            exported_n += 1
        if label:
            color_n += 1
        rating_hist[str(rating)] = rating_hist.get(str(rating), 0) + 1
        iso = raw.get("isoSpeedRating")
        aperture, shutter = catalog_exposure_to_physical(raw.get("aperture"), raw.get("shutterSpeed"))
        focal = raw.get("focalLength")
        camera = raw.get("camera") or ""
        captured = raw.get("captureTime") or ""
        signals = {
            "blur": 0,
            "eyes_closed": 0,
            "duplicate": 0,
            "sharpness": 0,
            "exposure_bad": 0,
            "pixels_available": staged_path is not None,
            "iso": iso or 0,
            "aperture": aperture or 0,
            "shutter": shutter if shutter is not None else "",
            "focal": focal or 0,
            "camera": camera,
            "captured_at": captured,
            "catalog": name,
            "as_shot_temp": 5500.0,
            "as_shot_tint": 0.0,
            "as_shot_known": 0,
        }
        rows.append(
            {
                "origin": "catalog",
                "catalog": name,
                "as_shot_temp": 5500.0,
                "as_shot_tint": 0.0,
                "as_shot_known": 0,
                "filename": filename,
                "catalog_root": root_path,
                "catalog_folder": raw.get("pathFromRoot") or "",
                "staged_path": str(staged_path) if staged_path else None,
                "group": f"{name}:{raw.get('pathFromRoot') or ''}",
                "split_key": f"{name}:{filename.lower()}",
                "sliders": sliders,
                "relevance": relevance,
                "rating": None if rating is None else int(float(rating)),
                "pick": None if pick is None else int(float(pick)),
                "label": label,
                "edited": edited,
                "exported": exported,
                "untouched": not edited,
                "pixels_available": staged_path is not None,
                "engine_features": _exif_features(iso, aperture, shutter),
                "dinov2": [0.0] * 384,
                "openclip": [0.0] * 512,
                "signals": signals,
                "camera": camera,
                "iso": iso,
                "aperture": aperture,
                "shutter": shutter,
                "focal": focal,
                "captured_at": captured,
            }
        )
    summary = {
        "name": name,
        "rows": len(raw_rows),
        "rows_with_sliders": with_sliders,
        "remapped_to_staged_raw": remapped,
        "heroes_rating_5": heroes,
        "picks": picks,
        "edited": edited_n,
        "exported": exported_n,
        "untouched": untouched_n,
        "color_label_rows": color_n,
        "rating_hist": rating_hist,
        "roots": [{"path": path, "count": count} for path, count in sorted(roots.items(), key=lambda item: -item[1])],
        "color_labels": "none" if all(not (row.get("label") or "") for row in rows) else "present",
    }
    return rows, summary


def _xmp_only_rows(xmp_index: dict[str, list[dict]], seen: dict[str, set[str]], staged: dict[str, list[Path]]) -> list[dict]:
    """Ratings whose filename is not already a catalog row. No invented sliders."""
    known = set()
    for names in seen.values():
        known |= {Path(name).stem.lower() for name in names}
        known |= names
    rows = []
    for stem, items in xmp_index.items():
        if stem in known or f"{stem}.arw" in known:
            continue
        item = items[0]
        if item.get("rating") is None:
            continue
        filename = f"{stem}.ARW"
        staged_path = _match_staged(filename, "", staged)
        signals = {
            "blur": 0,
            "eyes_closed": 0,
            "duplicate": 0,
            "sharpness": 0,
            "exposure_bad": 0,
            "pixels_available": staged_path is not None,
            "iso": 0,
            "aperture": 0,
            "shutter": "",
            "focal": 0,
            "camera": "",
            "captured_at": "",
            "catalog": "",
            "as_shot_temp": 5500.0,
            "as_shot_tint": 0.0,
            "as_shot_known": 0,
        }
        rows.append(
            {
                "origin": "xmp",
                "catalog": "",
                "filename": filename,
                "staged_path": str(staged_path) if staged_path else None,
                "group": f"xmp:{item.get('shoot') or 'unknown'}",
                "split_key": f"xmp:{stem}",
                "sliders": None,
                "relevance": grade_relevance(item["rating"], None, "", False, False),
                "rating": item["rating"],
                "pick": None,
                "label": "",
                "edited": False,
                "exported": False,
                "untouched": True,
                "pixels_available": staged_path is not None,
                "engine_features": np.zeros(16, dtype=np.float32),
                "dinov2": [0.0] * 384,
                "openclip": [0.0] * 512,
                "signals": signals,
            }
        )
    return rows


def _attach_pixels(rows: list[dict]) -> None:
    cache = Path("/tmp/aos-gt-previews")
    cache.mkdir(parents=True, exist_ok=True)
    for row in rows:
        path = row.get("staged_path")
        if not path:
            continue
        src = Path(path)
        dest = cache / f"{src.stem}.jpg"
        if not dest.exists() or dest.stat().st_size < 800:
            if not extract_preview(src, dest):
                row["pixels_available"] = False
                row["signals"]["pixels_available"] = False
                continue
        measured = _measure_as_shot(src)
        if measured:
            temp, tint = measured
            row["as_shot_temp"] = temp
            row["as_shot_tint"] = tint
            row["as_shot_known"] = 1
            row["signals"]["as_shot_temp"] = temp
            row["signals"]["as_shot_tint"] = tint
            row["signals"]["as_shot_known"] = 1
        meta = {
            "aperture": row.get("aperture"),
            "shutter": None if row.get("shutter") is None else str(row.get("shutter")),
            "iso": row.get("iso"),
            "as_shot_temp": row.get("as_shot_temp") or 5500,
            "bit_depth": 14,
            "compressed": True,
        }
        try:
            row["engine_features"] = features_from_preview(str(dest), meta)
            embedding = embed_preview(str(dest))
            row["dinov2"] = embedding["dinov2"]
            row["openclip"] = embedding["openclip"]
            row["embedding_backend"] = embedding.get("backend")
            row["signals"]["pixels_available"] = True
            row["pixels_available"] = True
            sharp = sharpness_score(str(dest))
            row["focus"] = sharp
            row["signals"]["sharpness"] = min(1.0, sharp / 80.0)
            row["signals"]["blur"] = 1 if sharp < 8 else 0
            eyes = detect_eyes(str(dest))
            row["eyes"] = eyes
            row["signals"]["eyes_closed"] = 1 if eyes == "closed" else 0
            if row["engine_features"] is not None:
                row["signals"]["mean_luma"] = float(np.asarray(row["engine_features"]).reshape(-1)[0])
        except Exception:
            row["pixels_available"] = False
            row["signals"]["pixels_available"] = False
    assign_dino_clusters(rows, [row.get("dinov2") or [] for row in rows])


def _exif_features(iso, aperture, shutter) -> np.ndarray:
    vec = np.zeros(16, dtype=np.float32)
    shutter_text = None if shutter is None else str(shutter)
    ev = ev100(aperture, shutter_text, int(iso) if iso else None)
    vec[10] = np.float32(ev / 15.0)
    if iso:
        import math

        vec[11] = np.float32(math.log2(float(iso)) / 12.0)
    return vec


def _match_staged(filename: str, folder: str, staged: dict[str, list[Path]]) -> Path | None:
    hits = staged.get(filename.lower()) or []
    if not hits:
        return None
    if len(hits) == 1:
        return hits[0]
    folder_l = folder.lower()
    for hit in hits:
        if folder_l and folder_l.strip("/").split("/")[-1] in str(hit).lower():
            return hit
    return hits[0]


def grade_relevance(rating, pick, label, edited: bool, exported: bool) -> int:
    """Graded cull label from the catalog, 0–4.

    4 is a hero (rating 5 or a pick). 3 is a color label or rating 2–4.
    2 was edited and exported. 1 was edited or exported, not both.
    0 was left untouched, or rejected with a negative pick.
    These catalogs have no color labels; the grade still reads the column.
    """
    if pick is not None and float(pick) < 0:
        return 0
    if (rating is not None and int(float(rating)) >= 5) or (pick is not None and float(pick) > 0):
        return 4
    if label:
        return 3
    if rating is not None and int(float(rating)) >= 2:
        return 3
    if edited and exported:
        return 2
    if edited or exported:
        return 1
    return 0


def _relevance(rating, pick) -> int:
    return grade_relevance(rating, pick, "", False, False)


def _holdout(key: str) -> bool:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return int(digest[:8], 16) % 5 == 0


def _load_fitted(path: Path):
    from aos_engine.train import load_booster

    regressors = {name: load_booster(path / f"{name}.txt") for name in KEY_SLIDERS}
    ranker = load_booster(path / "cull_lambdarank.txt")
    return regressors, ranker


def _measure_as_shot(src: Path) -> tuple[float, float] | None:
    try:
        tags = read_exif(src)
        wb = _numbers(_pick(tags, "WB_RGGBLevels"))
    except Exception:
        return None
    if len(wb) < 4:
        return None
    return as_shot_temp_tint(wb[:4])


def _predict_absolute(regressors, rows: list[dict], *, relative: bool, exposure_prior: dict | None = None) -> dict[str, np.ndarray]:
    predicted = {name: [] for name in KEY_SLIDERS}
    for row in rows:
        matrix = np.asarray(row["features"], dtype=np.float32).reshape(1, -1)
        signals = _signal_for_target(row)
        for name in KEY_SLIDERS:
            raw = float(regressors[name].predict(matrix)[0])
            predicted[name].append(
                slider_absolute(raw, name, signals, relative, exposure_prior if name == "Exposure2012" else None)
            )
    return {name: np.asarray(values, dtype=np.float64) for name, values in predicted.items()}


def _shoot_means(train: list[dict]) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[float]]] = {}
    for row in train:
        catalog = row.get("catalog") or ""
        if not catalog:
            continue
        bucket = grouped.setdefault(catalog, {name: [] for name in KEY_SLIDERS})
        for name in KEY_SLIDERS:
            bucket[name].append(float(row["sliders"][name]))
    return {
        catalog: {name: float(np.mean(values)) for name, values in names.items() if values}
        for catalog, names in grouped.items()
    }


def _score_subset(subset: list[dict], predicted: dict[str, np.ndarray], means: dict[str, float], shoot_means: dict) -> dict:
    per = {}
    for name in KEY_SLIDERS:
        truth = np.array([float(row["sliders"][name]) for row in subset], dtype=np.float64)
        pred_a = predicted[name]
        base = np.full_like(truth, means[name])
        shoot_base = np.array(
            [
                shoot_means.get(row.get("catalog") or "", {}).get(name, means[name])
                for row in subset
            ],
            dtype=np.float64,
        )
        per[name] = {
            "mae": round(float(np.mean(np.abs(pred_a - truth))), 4),
            "baseline_mae": round(float(np.mean(np.abs(base - truth))), 4),
            "per_shoot_baseline_mae": round(float(np.mean(np.abs(shoot_base - truth))), 4),
            "prediction_std": round(float(np.std(pred_a)), 4),
            "label_std": round(float(np.std(truth)), 4),
            "prediction_mean": round(float(np.mean(pred_a)), 4),
            "label_mean": round(float(np.mean(truth)), 4),
            "mean_error": round(float(np.mean(pred_a - truth)), 4),
        }
        per[name]["beats_baseline"] = per[name]["mae"] < per[name]["baseline_mae"] - 1e-6
        per[name]["beats_per_shoot_baseline"] = per[name]["mae"] < per[name]["per_shoot_baseline_mae"] - 1e-6
    return per


def _slider_metrics(regressors, train: list[dict], hold: list[dict], *, relative: bool, exposure_prior: dict | None = None) -> dict:
    means = {name: float(np.mean([row["sliders"][name] for row in train])) for name in KEY_SLIDERS}
    shoot_means = _shoot_means(train)
    report = {}
    subsets = {
        "all": hold,
        "with_pixels": [row for row in hold if row.get("pixels_available")],
        "without_pixels": [row for row in hold if not row.get("pixels_available")],
    }
    for label, subset in subsets.items():
        if not subset:
            report[label] = {"rows": 0}
            continue
        predicted = _predict_absolute(regressors, subset, relative=relative, exposure_prior=exposure_prior)
        report[label] = {"rows": len(subset), "per_slider": _score_subset(subset, predicted, means, shoot_means)}
    by_catalog = {}
    catalogs = sorted({row.get("catalog") for row in hold if row.get("catalog")})
    for catalog in catalogs:
        subset = [row for row in hold if row.get("catalog") == catalog]
        if not subset:
            continue
        predicted = _predict_absolute(regressors, subset, relative=relative, exposure_prior=exposure_prior)
        by_catalog[catalog] = {"rows": len(subset), "per_slider": _score_subset(subset, predicted, means, shoot_means)}
    report["by_catalog"] = by_catalog
    return report


def _absolute_ablation(train: list[dict], hold: list[dict]) -> dict:
    """Same features, absolute Temperature and Tint labels. For the honesty check."""
    import lightgbm as lgb

    if not train or not hold:
        return {"rows": 0}
    matrix = np.stack([np.asarray(row["features"], dtype=np.float32) for row in train])
    hold_matrix = np.stack([np.asarray(row["features"], dtype=np.float32) for row in hold])
    per = {}
    for name in ("Temperature", "Tint"):
        labels = np.array([float(row["sliders"][name]) for row in train], dtype=np.float32)
        booster = lgb.train(
            {
                "objective": "huber",
                "alpha": HUBER_ALPHA[name],
                "learning_rate": 0.08,
                "num_leaves": 15,
                "min_data_in_leaf": 4,
                "verbosity": -1,
            },
            lgb.Dataset(matrix, label=labels),
            num_boost_round=80,
        )
        pred = np.asarray(booster.predict(hold_matrix), dtype=np.float64)
        truth = np.array([float(row["sliders"][name]) for row in hold], dtype=np.float64)
        baseline = float(np.mean(labels))
        mae = float(np.mean(np.abs(pred - truth)))
        base_mae = float(np.mean(np.abs(truth - baseline)))
        per[name] = {
            "mae": round(mae, 4),
            "baseline_mae": round(base_mae, 4),
            "beats_baseline": mae < base_mae - 1e-6,
            "prediction_std": round(float(np.std(pred)), 4),
            "label_std": round(float(np.std(truth)), 4),
        }
    return {
        "rows": len(hold),
        "note": "Absolute Kelvin and tint labels, same features and the same holdout as the relative-target model.",
        "per_slider": per,
    }


def _cull_metrics(ranker, rows: list[dict]) -> dict | None:
    usable = [row for row in rows if "relevance" in row and row.get("features") is not None]
    if not usable:
        return None
    matrix = np.stack([np.asarray(row["features"], dtype=np.float32) for row in usable])
    scores = np.asarray(ranker.predict(matrix), dtype=np.float64)
    grades = np.array([int(row.get("relevance") or 0) for row in usable], dtype=np.int32)
    heroes = np.array([1 if grade >= 4 else 0 for grade in grades], dtype=np.int32)
    grade3 = np.array([1 if grade >= 3 else 0 for grade in grades], dtype=np.int32)
    hero_scores = scores[heroes == 1]
    rest_scores = scores[heroes == 0]
    ndcg, varied, constant = _grouped_ndcg(usable, scores, grades)
    grade_hist: dict[str, int] = {}
    for grade in grades.tolist():
        grade_hist[str(grade)] = grade_hist.get(str(grade), 0) + 1
    return {
        "rows": len(usable),
        "heroes": int(heroes.sum()),
        "grade_at_least_3": int(grade3.sum()),
        "auc_grade_at_least_3": _roc_auc(grade3, scores),
        "edited": sum(1 for row in usable if row.get("edited")),
        "exported": sum(1 for row in usable if row.get("exported")),
        "untouched": sum(1 for row in usable if row.get("untouched")),
        "color_label_rows": sum(1 for row in usable if row.get("label")),
        "grade_hist": grade_hist,
        "auc": _roc_auc(heroes, scores),
        "ndcg": ndcg,
        "ndcg_groups": varied,
        "ndcg_groups_constant": constant,
        "mean_score_heroes": None if hero_scores.size == 0 else round(float(hero_scores.mean()), 4),
        "mean_score_rest": None if rest_scores.size == 0 else round(float(rest_scores.mean()), 4),
        "score_gap": None if hero_scores.size == 0 or rest_scores.size == 0 else round(float(hero_scores.mean() - rest_scores.mean()), 4),
    }


def _grouped_ndcg(rows: list[dict], scores: np.ndarray, grades: np.ndarray) -> tuple[float | None, int, int]:
    """Mean NDCG over groups whose grades actually vary. Constant groups are counted and skipped."""
    buckets: dict[str, list[int]] = {}
    for index, row in enumerate(rows):
        buckets.setdefault(str(row.get("group") or ""), []).append(index)
    values: list[float] = []
    constant = 0
    for indexes in buckets.values():
        if len(indexes) < 2:
            constant += 1
            continue
        group_grades = grades[indexes]
        if int(group_grades.min()) == int(group_grades.max()):
            constant += 1
            continue
        group_scores = scores[indexes]
        values.append(_ndcg_at(group_grades, group_scores))
    if not values:
        return None, 0, constant
    return round(float(np.mean(values)), 4), len(values), constant


def _ndcg_at(grades: np.ndarray, scores: np.ndarray) -> float:
    order = np.argsort(-scores, kind="mergesort")
    ranked = grades[order]
    ideal = np.sort(grades)[::-1]
    dcg = _dcg(ranked)
    idcg = _dcg(ideal)
    if idcg <= 0:
        return 0.0
    return float(dcg / idcg)


def _dcg(grades: np.ndarray) -> float:
    total = 0.0
    for index, grade in enumerate(grades.tolist()):
        gain = (2.0 ** float(grade)) - 1.0
        total += gain / math.log2(index + 2.0)
    return total


def _cull_note(stats, separates: bool) -> str:
    if not stats or stats.get("heroes", 0) == 0:
        return (
            "No held-out hero frames. "
            f"NDCG is {stats.get('ndcg') if stats else None} on {stats.get('ndcg_groups') if stats else 0} groups with varying grades. "
            f"{stats.get('ndcg_groups_constant') if stats else 0} groups were constant and were not scored."
        )
    auc = stats.get("auc")
    chance = ""
    if auc is not None and auc < 0.5:
        chance = " That is worse than chance on heroes."
    elif separates:
        chance = " Held-out hero scores sit above the rest."
    else:
        chance = " It does not separate hero frames from the rest."
    return (
        f"Holdout hero AUC is {auc}.{chance} "
        f"NDCG is {stats.get('ndcg')} across {stats.get('ndcg_groups')} groups whose grades vary. "
        f"{stats.get('ndcg_groups_constant')} groups had one grade and were left out, so a high NDCG on the rest is not proof the ranker sorts a flat shoot. "
        f"Color-label rows in this split: {stats.get('color_label_rows')}. "
        f"Edited {stats.get('edited')}, exported {stats.get('exported')}, untouched {stats.get('untouched')}."
    )


def _stratified_cull_split(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Hold out every third hero, plus the usual 20% of non-heroes.

    The hash split keeps about one of the 17 heroes. Six held-out heroes is
    enough to read an AUC. Heroes that are not every third stay in training.
    """
    heroes = sorted(
        [row for row in rows if int(row.get("relevance") or 0) >= 4],
        key=lambda row: str(row.get("split_key") or row.get("filename") or ""),
    )
    held_heroes = {row["split_key"] for index, row in enumerate(heroes) if index % 3 == 0}
    train: list[dict] = []
    hold: list[dict] = []
    for row in rows:
        if "relevance" not in row or row.get("features") is None:
            continue
        key = row.get("split_key")
        if key in held_heroes or (int(row.get("relevance") or 0) < 4 and _holdout(str(key or ""))):
            hold.append(row)
        else:
            train.append(row)
    return train, hold


def _score_cull_split(train: list[dict], hold: list[dict], rounds: int = 80) -> dict | None:
    if len(train) < 8 or not hold:
        return None
    ranker = fit_ranker(train, rounds=rounds)
    stats = _cull_metrics(ranker, hold)
    if stats is None:
        return None
    stats["train_rows"] = len(train)
    stats["train_heroes"] = sum(1 for row in train if int(row.get("relevance") or 0) >= 4)
    return stats


def _leave_one_shoot_out(rows: list[dict]) -> list[dict]:
    """Train on the other catalogs and score one shoot. sample_portrait and sample_shoot have no heroes."""
    catalogs = sorted({row.get("catalog") for row in rows if row.get("catalog")})
    reports = []
    for catalog in catalogs:
        train = [row for row in rows if row.get("catalog") != catalog and "relevance" in row and row.get("features") is not None]
        hold = [row for row in rows if row.get("catalog") == catalog and "relevance" in row and row.get("features") is not None]
        stats = _score_cull_split(train, hold)
        if stats is None:
            reports.append({"catalog": catalog, "rows": len(hold), "note": "Split could not be scored."})
            continue
        stats["catalog"] = catalog
        if stats.get("heroes", 0) < 3:
            stats["note"] = (
                f"{catalog} has {stats.get('heroes', 0)} grade-4 frames in this split. "
                "AUC with fewer than 3 positives is not a usable hero test."
            )
        reports.append(stats)
    return reports


def _roc_auc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    if labels.size == 0 or int(labels.min()) == int(labels.max()):
        return None
    order = np.argsort(scores, kind="mergesort")
    sorted_scores = scores[order]
    ranks = np.empty(labels.size, dtype=np.float64)
    i = 0
    while i < labels.size:
        j = i
        while j + 1 < labels.size and sorted_scores[j + 1] == sorted_scores[i]:
            j += 1
        average = (i + j) / 2.0 + 1.0
        ranks[order[i : j + 1]] = average
        i = j + 1
    n_pos = float(labels.sum())
    n_neg = float(labels.size - n_pos)
    if n_pos == 0 or n_neg == 0:
        return None
    sum_pos = float(ranks[labels == 1].sum())
    auc = (sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return round(float(auc), 4)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    report = evaluate_and_fit()
    sliders = report["sliders"]["all"]["per_slider"]
    print(json.dumps({
        "rows_with_sliders": report["rows_with_sliders"],
        "rows_with_pixels": report["rows_with_pixels"],
        "holdout": report["holdout_rows"],
        "cull_separates": report["cull"]["separates_frames"],
        "cull_auc": (report["cull"]["holdout"] or {}).get("auc"),
        "exposure_mae": sliders["Exposure2012"]["mae"],
        "exposure_baseline": sliders["Exposure2012"]["baseline_mae"],
        "report": str(REPORT_PATH),
    }, indent=2))


if __name__ == "__main__":
    main()
