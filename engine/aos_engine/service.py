"""Shoot lifecycle: import, cull, edit, override, export, write. Called by the API."""

from __future__ import annotations

from collections import Counter
from contextlib import nullcontext
import io
import json
import unicodedata
import shutil
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from aos_engine import adobe_proxy, sony_white
from aos_engine.activity import activity
from aos_engine.brains import Brain
from aos_engine.config import MODEL_VERSION, PROCESS_VERSION, data_dir
from aos_engine.consistency import measure
from aos_engine.cull import assign_dino_clusters, group_frames, link_exact_jpegs, link_static_repeats, mark_duplicates, pick_groups, score_frame, select_top_n
from aos_engine.faces import BlinkSources, assign_open_eye_alternates, link_faces, prime_eye_features, stored_face
from aos_engine.embeddings import describe_backend, embed_preview, resolve_embedding
from aos_engine.db import DB
from aos_engine.exporting import export_image
from aos_engine.export_presets import BUILTIN, TEMPLATES, apply_watermark, export_stem, limit_long_edge, preset_by_id, selected_frames, sharpen_screen
from aos_engine.auto_geometry import detect_straighten, level_evidence, STRAIGHTEN_DEADZONE, recipe_with_crop, recipe_with_straighten, smart_crop
from aos_engine.geometry import apply_geometry, compose_orientation, constrain_level, crop_fractions, empty_recipe, is_identity, normalize_recipe, tiff_orientation
from aos_engine.import_scan import inspect_folder, inventory, scan_folder
from aos_engine.intensity import apply_intensity_rows, parse_intensity
from aos_engine.face_light import balance_faces
from aos_engine.local_masks import apply_local_adjustments, normalize_local
from aos_engine.match_look import MATCH_SLIDERS, match_targets, stats_payload, tonal_stats
from aos_engine.basecurve import apply_base_render
from aos_engine.features import FEATURE_NAMES, as_shot_temp_tint, base_render_stats, features_from_preview
from aos_engine.pipeline import (
    apply_develop,
    apply_guardrails,
    apply_look_intensity,
    scene_consistency,
    portrait_light,
    protect_highlights,
    protect_face_highlights,
    estimate_straighten,
    linear_to_uint8,
    save_jpeg,
    encode_jpeg,
    SLIDER_ORDER,
    sequence_smooth,
    slider_rows,
)
from aos_engine.presets import PresetRegistry
from aos_engine.raw_decode import (
    aspect_ratio,
    batch_exif,
    file_identity,
    decode_metadata,
    extract_preview,
    finalize_preview,
    JPEG_SUFFIXES,
    RAW_SUFFIXES,
    jpeg_display_pixels,
    jpeg_linear,
    normalize_raf,
    render_camera as _render_camera,
    load_display_image,
    render_full,
    render_linear,
)
from aos_engine.presets import RANGES
from aos_engine.style_offset import KAPPA, shrunk_residual_mean
from aos_engine.train import signals_from_frame
from aos_engine.xmp import (
    destination_revision,
    staging_revision,
    fill_iptc,
    apply_develop as apply_xmp_develop,
    clamp_to_ranges,
    find_sidecar,
    read_lightroom_sidecar,
    render_xmp,
    sidecar_name,
    validate_ranges,
    write_sidecar,
)

STATUSES = ["ingested", "culled", "edited", "written", "delivered", "learned"]


def _review_quality(frame: dict, image: np.ndarray, default: int = 90) -> int:
    """Avoid chroma subsampling when a main face spans five JPEG blocks or less."""
    height, width = image.shape[:2]
    for face in frame.get("faces") or ():
        box = face.get("bbox")
        if not face.get("main") or not isinstance(box, (list, tuple)) or len(box) != 4:
            continue
        try:
            w, h = float(box[2]), float(box[3])
        except (TypeError, ValueError):
            continue
        if 0 < w <= 1 and 0 < h <= 1 and min(width * w, height * h) <= 40:
            return max(default, 95)
    return default


def _edit_catalog_signal(brain, title: str) -> str:
    """Keep display titles out of the bundled editor's learned lighting inputs.

    The legacy feature vector mixes a catalog string into two EV/time columns
    and recognizes sample shoot names. Use its existing missing-name encoding.
    Preserve the feature contract of separately trained and archived profiles,
    including any fallback sliders they request. Culling has its own path.
    """
    from .brains import shipped_brain_dir

    if (
        getattr(brain, "version", None) == "lgbm-personal-catalog-1.227.0"
        and getattr(brain, "dir", None) == shipped_brain_dir()
    ):
        return ""
    return title


def has_inbound_develop(frame):
    """A rating-only sidecar does not mean the photographer already edited the RAW."""
    inbound = frame.get("inbound_json")
    if not isinstance(inbound, dict):
        return bool(inbound)
    return bool(inbound and (not inbound.get("metadata_only") or inbound.get("sliders")
                             or (inbound.get("recipe") or {}).get("user")))


def sidecar_geometry(width, height, recipe):
    """Convert clockwise native rotations to the counterclockwise XMP convention."""
    fractions = crop_fractions(width, height, recipe)
    if not recipe.get("lightroom_angle") and fractions["CropAngle"]:
        fractions["CropAngle"] *= -1
        fractions["StraightenAngle"] *= -1
    return fractions


def _linear_to_u8(image: np.ndarray) -> np.ndarray:
    linear = np.clip(np.asarray(image, dtype=np.float32), 0.0, 1.0)
    return np.round(np.clip(linear ** (1.0 / 2.2), 0.0, 1.0) * 255.0).astype(np.uint8)


def _detect_for_blink(image: np.ndarray, bbox, detect_faces):
    """Only use a face that unambiguously overlaps the tracked subject."""
    if not bbox or len(bbox) != 4:
        return None
    x, y, w, h = map(float, bbox)
    if w <= 0 or h <= 0:
        return None
    if max(x, y, w, h) > 1.5:
        height, width = image.shape[:2]
        x, y, w, h = x / width, y / height, w / width, h / height
    candidates = []
    for face in detect_faces(_linear_to_u8(image)) or []:
        a, b, c, d = face.bbox
        area = max(0., min(x+w, a+c) - max(x, a)) * max(0., min(y+h, b+d) - max(y, b))
        union = w*h + c*d - area
        if union > 0 and area / union >= .45:
            candidates.append(face)
    return candidates[0] if len(candidates) == 1 else None


def _measured_open(face) -> float:
    if face is None or face.extra.get("eyes_unmeasured"):
        return 0.0
    score = float(face.eye_open_score)
    return score if 0 <= score <= 1 else 0.0


def _recheck_open(detect_faces, image: np.ndarray, bbox) -> float:
    face = _detect_for_blink(image, bbox, detect_faces)
    return _measured_open(face)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _public_provider(item: dict) -> dict:
    key = str(item.get("key") or "")
    return {
        "id": item.get("id"),
        "kind": item.get("kind"),
        "label": item.get("label") or item.get("id"),
        "has_key": bool(key),
        "key_hint": key[-4:] if key else "",
    }


class Engine:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else data_dir()
        self.root.mkdir(parents=True, exist_ok=True)
        for child in ("previews", "renders", "features", "presets", "backups/xmp", "datasets", "logs", "sidecars", "exports", "linear"):
            (self.root / child).mkdir(parents=True, exist_ok=True)
        self.db = DB(self.root / "app.db")
        from .automation import StatusFile
        self.automation = StatusFile(self.db)
        # Older builds stored provider credentials as plaintext. Never reuse them.
        legacy = self._setting("providers", [])
        if any("key" in row for row in legacy):
            self._put_setting("providers", [{k: v for k, v in row.items() if k != "key"} for row in legacy])
        self.presets = PresetRegistry(self.root / "presets")
        self.model = None
        self._training_lock = threading.Lock()
        self._first_edit_lock = threading.RLock()
        self._profile_lock = threading.RLock()
        self._brain: Brain | None = None
        self._cancelled: set[str] = set()
        self._progress_ranges: dict[str, tuple[float, float]] = {}
        self._preview_lock = threading.RLock()
        self._proof_lock = threading.Lock()
        self._repair_cache = None
        self._working_bytes = None
        self._sidecar_lock = threading.RLock()
        self._lighting_undo: dict[str, list[dict]] = {}
        self.log_path = self.root / "logs" / "engine.log"
        from .untouched import recover_pending
        recover_pending(self)

    def log(self, message: str) -> None:
        line = f"{_now()} {message}\n"
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(line)

    def brain(self) -> Brain:
        with self._profile_lock:
            if self._brain is None:
                self._brain = Brain(self.root)
            return self._brain

    def is_cancelled(self, job_id: str) -> bool:
        return job_id in self._cancelled

    def cancel_job(self, job_id: str) -> dict:
        with self._first_edit_lock:
            return self._cancel_job(job_id)

    def _cancel_job(self, job_id: str) -> dict:
        row = self.get_job(job_id)
        if not row:
            raise KeyError(job_id)
        if row["status"] in {"done", "error", "cancelled"}:
            return row
        self._cancelled.add(job_id)
        self.update_job(job_id, status="cancelled", step="cancelled", message="Cancelled")
        return self.get_job(job_id) or row

    def set_pre_slider(self, frame_id: str, slider: str, value: float, *, shoot_id=None) -> dict:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Slider value must be a finite number.") from exc
        if number != number or number in {float("inf"), float("-inf")}:
            raise ValueError("Slider value must be a finite number.")
        if slider in RANGES:
            lo, hi = RANGES[slider]
            number = min(max(number, float(lo)), float(hi))
        with self.db.transaction() as conn:
            row = conn.execute("SELECT shoot_id,pre_sliders_json FROM frames WHERE id=?", (frame_id,)).fetchone()
            if not row or (shoot_id is not None and row[0] != shoot_id):
                raise KeyError(frame_id)
            current = json.loads(row[1] or "{}")
            if not isinstance(current, dict):
                raise ValueError("The original adjustment could not be read.")
            current[slider] = number
            conn.execute("UPDATE frames SET pre_sliders_json=? WHERE id=?", (json.dumps(current), frame_id))
        return {"frame_id": frame_id, "phase": "before", "source": "manual-before", "sliders": current}

    def _setting(self, key: str, default):
        row = self.db.query_one("SELECT value FROM settings WHERE key=?", (key,))
        if not row or not row.get("value"):
            return default
        return json.loads(row["value"])

    def _put_setting(self, key: str, value) -> None:
        self.db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value)),
        )

    def list_providers(self) -> list[dict]:
        return [_public_provider(item) for item in self._setting("providers", [])]

    def add_provider(self, body: dict) -> dict:
        provider_id = (body.get("id") or "").strip()
        if not provider_id:
            raise ValueError("Provider id is required.")
        if body.get("key"):
            raise ValueError("Provider keys cannot be saved. Use a session key in Settings.")
        kind = body.get("kind") or "byok"
        if kind not in {"local", "byok"}:
            raise ValueError("Provider kind is local or byok.")
        items = [item for item in self._setting("providers", []) if item.get("id") != provider_id]
        items.append(
            {
                "id": provider_id,
                "kind": kind,
                "label": body.get("label") or provider_id,

            }
        )
        self._put_setting("providers", items)
        return _public_provider(items[-1])

    def remove_provider(self, provider_id: str) -> dict:
        items = [item for item in self._setting("providers", []) if item.get("id") != provider_id]
        self._put_setting("providers", items)
        return {"removed": provider_id, "providers": [_public_provider(item) for item in items]}

    def retouch_mode(self) -> str:
        for item in self._setting("providers", []):
            if item.get("id") == "retouch":
                return "byok" if item.get("kind") == "byok" else "local"
        return "off"

    def train_action(self, action: str) -> dict:
        if action == "discard":
            result = self.brain().discard()
            self._brain = None
            return {"action": action, "status": "done", **result}
        if action == "start":
            manifest = self.brain().refit()
            return {"action": action, "status": "done", **manifest}
        if action == "resume":
            manifest = self.brain().ensure()
            return {"action": action, "status": "done", **manifest}
        raise ValueError("Train action must be start, resume, or discard.")

    def engine_status(self) -> dict:
        import sys

        from aos_engine.config import pairing_target
        from aos_engine.embeddings import CLIP_DIM, DINO_DIM

        manifest = self.brain().manifest
        backend = describe_backend(self.root)
        return {
            "ok": True,
            "platform": "mac-apple-silicon",
            "license": "MIT",
            "harness": sys.platform != "darwin",
            "external_ai": "byok",
            "core_llm": False,
            "pairing_gate": False,
            "pairing_target": pairing_target(),
            "model": self.brain().version,
            "training": {
                "data_source": manifest.get("data_source"),
                "rows_total": manifest.get("rows_total"),
                "rows_without_pixels": manifest.get("rows_without_pixels"),
                "rows_used_for_sliders": manifest.get("rows_used_for_sliders"),
                "note": manifest.get("note"),
            },
            "embeddings": {"dinov2": DINO_DIM, "openclip": CLIP_DIM, "backend": backend},
            "retouch_mode": self.retouch_mode(),
            "retouch": "v1.x-stub",
            "export_primary": "xmp",
        }

    # ----- jobs -----
    def create_job(self, kind: str, shoot_id: str | None = None, *, connection=None) -> dict:
        job = {
            "id": _id("job"),
            "kind": kind,
            "shoot_id": shoot_id,
            "status": "running",
            "progress": 0,
            "step": "starting",
            "message": "",
            "error": None,
            "result_json": None,
            "created_at": _now(),
            "updated_at": _now(),
        }
        (connection if connection is not None else self.db).execute(
            """INSERT INTO jobs (id, kind, shoot_id, status, progress, step, message, error, result_json, created_at, updated_at)
               VALUES (:id, :kind, :shoot_id, :status, :progress, :step, :message, :error, :result_json, :created_at, :updated_at)""",
            job,
        )
        if connection is None:
            self.automation.publish(force=True)
        return job

    def update_job(self, job_id: str, **fields) -> None:
        if "progress" in fields and job_id in self._progress_ranges and "status" not in fields:
            start, end = self._progress_ranges[job_id]
            fields["progress"] = start + (end - start) * fields["progress"]
        fields["updated_at"] = _now()
        sets = ", ".join(f"{key} = :{key}" for key in fields)
        fields["id"] = job_id
        self.db.execute(f"UPDATE jobs SET {sets} WHERE id = :id", fields)
        self.automation.publish(force="status" in fields)

    def finish_job(self, job_id: str, result: dict) -> None:
        if job_id in self._cancelled:
            return
        self.update_job(job_id, status="done", progress=1, step="done", message="Done", result_json=json.dumps(result))

    def fail_job(self, job_id: str, message: str) -> None:
        self.update_job(job_id, status="error", step="error", error=message, message=message)

    def get_job(self, job_id: str) -> dict | None:
        row = self.db.query_one("SELECT * FROM jobs WHERE id = ?", (job_id,))
        if row and row.get("result_json"):
            row["result"] = json.loads(row["result_json"])
        return row

    # ----- shoots -----
    def list_shoots(self) -> list[dict]:
        rows = self.db.library_rows()
        notice = None
        ey = self.presets.get("ey")
        if ey and ey.get("update_notice"):
            notice = ey["update_notice"]
        for row in rows:
            row["update_notice"] = notice if row.get("preset_id") == "ey" else None
        return rows

    def choose_cover(self, shoot_id: str, frame_id: str | None) -> bool:
        with self.db.transaction() as conn:
            if frame_id is None:
                if not conn.execute("SELECT 1 FROM shoots WHERE id=?", (shoot_id,)).fetchone():
                    return False
                conn.execute("DELETE FROM shoot_covers WHERE shoot_id=?", (shoot_id,))
            else:
                exists = conn.execute(
                    "SELECT 1 FROM frames WHERE shoot_id=? AND id=? AND preview_path IS NOT NULL",
                    (shoot_id, frame_id)).fetchone()
                if not exists:
                    return False
                conn.execute("INSERT OR REPLACE INTO shoot_covers(shoot_id,frame_id) VALUES(?,?)",
                             (shoot_id, frame_id))
        return True

    def get_shoot(self, shoot_id: str) -> dict | None:
        row = self.db.query_one("SELECT * FROM shoots WHERE id = ?", (shoot_id,))
        if not row:
            return None
        closed = self.db.query_one("SELECT COUNT(*) AS n FROM frames WHERE shoot_id=? AND eyes='closed'", (shoot_id,))
        patchable = self.db.query_one("SELECT COUNT(*) AS n FROM frames WHERE shoot_id=? AND patchable=1", (shoot_id,))
        row["counts"] = {
            "closed": int((closed or {}).get("n") or 0),
            "patchable": int((patchable or {}).get("n") or 0),
        }
        return row

    def review_frames(self, shoot_id: str) -> list[dict]:
        """Project only the fields consumed by the shared Cull and Develop Frame type."""
        rows = self.db.query(
            """SELECT id, shoot_id, filename, path, camera, lens, iso, shutter, aperture,
                      focal, captured_at, body_key, width, height, bit_depth, compressed, preview_only,
                      group_id, scene_id, eyes, open_eye_alternate_id, blink_faces_json,
                      patchable, focus, blur, exposure_badge, misfire, duplicate_of, cull_score, rating,
                      pick, label, reasons, locked_manual, user_pick, user_rating, as_shot_temp,
                      parent_photo_id, is_retouched_copy, retouch_recipe_json,
                      EXISTS(SELECT 1 FROM predictions p WHERE p.frame_id=frames.id) AS has_edit
               FROM frames WHERE shoot_id = ? ORDER BY sort_index, filename""", (shoot_id,),
        )
        # Group equal camera bodies within this shoot without exposing serial hashes.
        cameras = {}
        for row in rows:
            body = row.pop("body_key")
            camera = (row["camera"], body)
            row["camera_group"] = cameras.setdefault(camera, len(cameras))
            self._decode_frame(row)
            row.pop("blink_faces_json")
        self._attach_faces(rows)
        self._attach_blink_patches(rows)
        return rows

    def list_frames(self, shoot_id: str, *, include_embeddings: bool = True) -> list[dict]:
        # Keep model vectors out of the interactive list, including SQLite
        # materialization and JSON decoding. Internal model callers keep them.
        columns = "*"
        if not include_embeddings:
            schema = self.db.query("PRAGMA table_info(frames)")
            columns = ", ".join('"' + col["name"].replace('"', '""') + '"' for col in schema if col["name"] != "embedding_json")
        columns += ", EXISTS(SELECT 1 FROM predictions p WHERE p.frame_id=frames.id) AS has_edit"
        rows = self.db.query(f"SELECT {columns} FROM frames WHERE shoot_id = ? ORDER BY sort_index, filename, id", (shoot_id,))
        for row in rows:
            self._decode_frame(row)
        self._attach_faces(rows)
        self._attach_blink_patches(rows)
        return rows

    def get_frame(self, frame_id: str) -> dict | None:
        row = self.db.query_one("SELECT * FROM frames WHERE id = ?", (frame_id,))
        if not row:
            return None
        self._decode_frame(row)
        self._attach_faces([row])
        self._attach_blink_patches([row])
        return row

    def _decode_frame(self, row: dict) -> dict:
        for key in ("reasons", "keywords", "wb_rggb", "features_json", "pre_sliders_json", "embedding_json", "inbound_json", "blink_faces_json", "retouch_recipe_json"):
            if row.get(key) and isinstance(row[key], str):
                try:
                    row[key] = json.loads(row[key])
                except json.JSONDecodeError:
                    pass
        blinks = row.get("blink_faces_json")
        row["blink_faces"] = blinks if isinstance(blinks, list) else []
        row["patchable"] = bool(row.get("patchable"))
        row["is_retouched_copy"] = bool(row.get("is_retouched_copy"))
        row["badge"] = "Retouched Copy" if row["is_retouched_copy"] else None
        row["aspect_ratio"] = aspect_ratio(row.get("width"), row.get("height"))
        return row

    def _attach_faces(self, rows: list[dict], *, burst: str | None = None) -> None:
        if not rows:
            return
        shoot_id = rows[0].get("shoot_id")
        if burst is not None:
            stored = self.db.query("""SELECT f.* FROM faces f JOIN frames p ON f.frame_id=p.id
                WHERE f.shoot_id=? AND p.shoot_id=? AND p.group_id=? ORDER BY f.id""",
                (shoot_id, shoot_id, burst))
        elif len(rows) == 1 and shoot_id:
            stored = self.db.query("SELECT * FROM faces WHERE shoot_id=? AND frame_id=? ORDER BY id",
                                   (shoot_id, rows[0]["id"]))
        else:
            stored = self.db.query("SELECT * FROM faces WHERE shoot_id=? ORDER BY id", (shoot_id,)) if shoot_id else []
        grouped: dict[str, list] = {}
        for face in stored:
            bbox = face.get("bbox_json")
            if isinstance(bbox, str):
                try:
                    bbox = json.loads(bbox)
                except json.JSONDecodeError:
                    bbox = None
            grouped.setdefault(face["frame_id"], []).append(
                {
                    "face_idx": face.get("face_idx"),
                    "person_key": face.get("person_key"),
                    "bbox": bbox,
                    "yaw": face.get("yaw"),
                    "pitch": face.get("pitch"),
                    "roll": face.get("roll"),
                    "eye_open_score": face["eye_open"] if face.get("eye_open") is not None else 0.5,
                    "eyes_unmeasured": face.get("eye_open") is None,
                    "eye_sharpness": face.get("eye_sharp"),
                    "main": bool(face.get("main")),
                    "backend": face.get("backend"),
                }
            )
        for row in rows:
            row["faces"] = grouped.get(row["id"], [])

    def _attach_blink_patches(self, rows: list[dict]) -> None:
        if not rows:
            return
        shoot_id = rows[0].get("shoot_id")
        query = "SELECT * FROM blink_patches WHERE shoot_id=? AND undone_at IS NULL"
        args = (shoot_id,)
        if len(rows) == 1:
            query += " AND hero_frame_id=?"
            args += (rows[0]["id"],)
        patches = self.db.query(query + " ORDER BY created_at, id", args) if shoot_id else []
        by_hero: dict[str, dict] = {}
        for patch in patches:
            params = patch.get("mask_params_json")
            if isinstance(params, str):
                try:
                    params = json.loads(params)
                except json.JSONDecodeError:
                    params = {}
            # Keep the exact position recorded at repair time. Re-running a
            # cull can change track IDs or the order of faces in the frame.
            try:
                aligned = json.loads(patch.get("M_json") or "[]")
            except (TypeError, json.JSONDecodeError):
                aligned = []
            sources = [{"bbox": item["bbox"], "donor_frame_id": item["donor_frame_id"]}
                       for item in aligned if isinstance(item, dict)
                       and isinstance(item.get("bbox"), list) and len(item["bbox"]) == 4
                       and item.get("donor_frame_id")] if isinstance(aligned, list) else []
            by_hero[patch["hero_frame_id"]] = {
                "sources": sources,
                "id": patch["id"],
                "donor_frame_id": patch["donor_frame_id"],
                "person_key": patch.get("person_key"),
                "regions": params.get("regions") if isinstance(params, dict) else None,
                "region": (params or {}).get("region") if isinstance(params, dict) else None,
                "proof": f"/blink-patches/{patch['id']}/proof",
            }
        for row in rows:
            row["blink_patch"] = by_hero.get(row["id"])

    def _frame_files(self, root: Path) -> list[Path]:
        return scan_folder(root)[0]

    def inspect_folder(self, folder: str, previews: bool = False, *, large_previews: bool = False) -> dict:
        return inspect_folder(Path(folder).expanduser(), previews, large_previews=large_previews)

    @activity("Studio—Y Photo - Importing photos")
    def prepare_shoot(self, folder, name, job_id, preset_id, workflow, include_pairs=False):
        """Keep all stages on one job so navigation cannot interrupt processing."""
        develop = workflow in ("edit", "edit_only")
        ingest_end = 0.35 if develop else 0.65
        try:
            self._progress_ranges[job_id] = (0, ingest_end if workflow != "import" else 1)
            self.update_job(job_id, step="scan", message="Checking folder")
            result = self.import_folder(folder, name, job_id, preset_id, include_pairs=include_pairs)
            sid = result["shoot_id"]
            if self.is_cancelled(job_id):
                return result
            if not result["imported"]:
                # An unreadable folder should leave a notice, not an empty shoot.
                self.db.execute("DELETE FROM shoots WHERE id=? AND NOT EXISTS (SELECT 1 FROM frames WHERE shoot_id=?)", (sid, sid))
                self.update_job(job_id, shoot_id=None)
                raise ValueError("No photos could be imported. Check the folder and file formats.")
            self.db.execute("INSERT INTO shoot_workflows(shoot_id,workflow) VALUES(?,?)", (sid, workflow))
            if workflow in ("cull", "edit"):
                self._progress_ranges[job_id] = (ingest_end, 0.5 if develop else 1)
                self.cull(sid, 0.25, 1, job_id)
            if develop and not self.is_cancelled(job_id):
                self._progress_ranges[job_id] = (ingest_end if workflow == "edit_only" else 0.5, 1)
                self.update_job(job_id, progress=0, step="edit", message="Preparing AI edits")
                preset, version = result["preset"].rsplit("@", 1)
                self.edit(sid, preset, version, job_id)
            return result
        finally:
            self._progress_ranges.pop(job_id, None)

    def import_folder(self, folder: str, name: str | None, job_id: str, preset_id: str | None = None, *, include_pairs: bool = False) -> dict:
        root = Path(folder).expanduser()
        if not root.is_dir():
            raise FileNotFoundError(folder)
        report = inventory(root, include_pairs)
        files = report.files
        reasons = report.reasons
        skipped = sorted(reasons)
        paired = set(report.companions)
        shoot_id = _id("sht")
        shoot_name = name or root.name
        chosen = self.presets.get(preset_id or "ey") or self.presets.get("ey")
        preset_key = (chosen or {}).get("id") or "ey"
        preset_version = (chosen or {}).get("version") or "1.0.0"
        self.db.execute(
            """INSERT INTO shoots (id, name, path, status, preset_id, preset_version, frame_count, consistency_score, last_ingest_at, created_at)
               VALUES (?, ?, ?, 'ingested', ?, ?, 0, NULL, ?, ?)""",
            (shoot_id, shoot_name, str(root), preset_key, preset_version, _now(), _now()),
        )
        self.update_job(job_id, shoot_id=shoot_id)
        feature_rows = []
        imported = 0
        preview_only = 0
        exif_batch = {}
        proxies = adobe_proxy.ImportPreviews(self.root, lambda: self.is_cancelled(job_id))
        for index, path in enumerate(files):
            if self.is_cancelled(job_id):
                break
            self.update_job(job_id, progress=(index / max(1, len(files))), step="import", message=f"Importing… {index} of {len(files)} files")
            if index % adobe_proxy.BATCH == 0:
                proxies.prepare(files[index:index + adobe_proxy.BATCH])
                if self.is_cancelled(job_id):
                    break
            relative = str(path.relative_to(root))
            frame_id = None
            try:
                if path.stat().st_size <= 0:
                    reasons[relative] = "Empty file"
                    skipped.append(relative)
                    continue
                if index % 24 == 0:
                    exif_batch = batch_exif(files[index:index + 24])
                before = file_identity(path)
                identity, tags = exif_batch.get(str(path.absolute()), (None, None))
                info = decode_metadata(path, tags=tags if identity == before else None)
                if file_identity(path) != before or before[2] != info.file_size:
                    reasons[relative] = "Changed during import"
                    skipped.append(relative)
                    continue
                if info.decode_error and info.decode_error != "preview-only format":
                    self.log(f"import skipped {path.name}: {info.decode_error}")
                    reasons[relative] = "Unsupported or damaged"
                    skipped.append(relative)
                    continue
                frame_id = _id("frm")
                preview = self.root / "previews" / shoot_id / f"{frame_id}.jpg"
                jpeg = path.suffix.lower() in JPEG_SUFFIXES
                if jpeg:
                    preview.parent.mkdir(parents=True, exist_ok=True)
                    image = load_display_image(path)
                    image.thumbnail((1600, 1600))
                    image.save(preview, quality=95)
                    got_preview = True
                else:
                    got_preview = extract_preview(path, preview)
                embedded = got_preview and not jpeg
                if not got_preview and not info.preview_only:
                    got_preview = self._render_import_preview(path, preview, info.camera, info.raf_ev)
                temp, tint = (5500., 0.) if jpeg else as_shot_temp_tint(info.wb_rggb)
                meta = {
                    "aperture": info.aperture,
                    "shutter": info.shutter,
                    "iso": info.iso,
                    "as_shot_temp": temp,
                    "clip_hi": info.clip_hi,
                    "clip_lo": info.clip_lo,
                    "bit_depth": info.bit_depth,
                    "compressed": info.compressed,
                }
                # Training reads the embedded JPEG before the display resize.
                # Compute the same stats here, then orient and shrink the preview
                # the grid actually shows.
                features = None
                focus = None
                blur = 0
                eyes = "cant_tell"
                embedding = None
                if got_preview:
                    features = features_from_preview(str(preview), meta)
                    # Embed before orient. The display preview is rotated after this.
                    embedding = embed_preview(str(preview), root=self.root)
                    measured = {"preview_path": str(preview), "clip_hi": info.clip_hi, "clip_lo": info.clip_lo}
                    score_frame(measured)
                    focus = measured.get("focus")
                    blur = int(measured.get("blur") or 0)
                    eyes = measured.get("eyes") or "cant_tell"
                    finalize_preview(preview, info.orientation if embedded else 1, 1024)
                self.db.execute(
                    """INSERT INTO frames (
                        id, shoot_id, filename, path, file_hash, file_size, camera, lens, iso, shutter, aperture, focal,
                        captured_at, width, height, orientation, bit_depth, compressed, white_level, black_level, wb_rggb,
                        as_shot_temp, as_shot_tint, preview_only, preview_path, focus_location, release_mode, sequence_number,
                        eyes, sort_index, edge_risk, clip_hi, clip_lo, features_json
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        frame_id, shoot_id, info.filename, info.path, info.file_hash, info.file_size, info.camera, info.lens,
                        info.iso, info.shutter, info.aperture, info.focal, info.captured_at, info.width, info.height,
                        info.orientation, info.bit_depth, 1 if info.compressed else 0, info.white_level, info.black_level,
                        json.dumps(info.wb_rggb), temp, tint, 1 if info.preview_only else 0,
                        str(preview) if got_preview else None, info.focus_location, info.release_mode, info.sequence_number,
                        eyes, index, info.edge_risk, info.clip_hi, info.clip_lo,
                        json.dumps(features.tolist()) if features is not None else None,
                    ),
                )
                updates: list[str] = []
                update_args: list = []
                if getattr(info, "body_key", None):
                    updates.append("body_key=?")
                    update_args.append(info.body_key)
                if getattr(info, "camera_level", None) is not None:
                    updates.append("camera_level=?")
                    update_args.append(info.camera_level)
                if info.raf_ev:
                    updates.append("raf_ev=?")
                    update_args.append(info.raf_ev)
                if focus is not None:
                    updates += ["focus=?", "blur=?"]
                    update_args += [focus, blur]
                if embedding is not None:
                    updates.append("embedding_json=?")
                    update_args.append(json.dumps(embedding))
                if updates:
                    update_args.append(frame_id)
                    self.db.execute(f"UPDATE frames SET {', '.join(updates)} WHERE id=?", tuple(update_args))
                # A paired XMP belongs to the RAW. Never apply its recipe to a JPEG too.
                sidecar = None if relative in paired else find_sidecar(path)
                if sidecar is not None:
                    parsed = read_lightroom_sidecar(sidecar, include_detail=True,
                                                   source_orientation=info.orientation or 1,
                                                   source_size=(info.width, info.height))
                    if parsed:
                        try:
                            from aos_photo.xmp import read_curves

                            parsed["curves"] = read_curves(sidecar)
                        except Exception:
                            pass
                        self._store_inbound(frame_id, parsed)
                        # Inventory lists XMPs separately. A successfully consumed
                        # companion is not a skipped file or a partial import.
                        for suffix in (sidecar.suffix, ".XMP"):
                            key = str(sidecar.with_suffix(suffix).relative_to(root))
                            if reasons.get(key) == "Sidecar":
                                reasons.pop(key)
                                break
                if features is not None:
                    feature_rows.append({"frame_id": frame_id, "shoot_id": shoot_id, **{FEATURE_NAMES[i]: float(features[i]) for i in range(len(FEATURE_NAMES))}})
                # Preserve the camera preview for feature extraction and frozen profiles.
                if got_preview and not info.preview_only:
                    proxies.publish(path, before, preview, info.orientation or 1)
                preview_only += int(bool(info.preview_only))
                imported += 1
            except Exception as exc:
                if frame_id is not None:
                    self.db.execute("DELETE FROM frames WHERE id=? AND shoot_id=?", (frame_id, shoot_id))
                    preview.unlink(missing_ok=True)
                self.log(f"import skipped {path.name}: {exc}")
                reasons[relative] = "Could not read photo"
                skipped.append(relative)
                continue
        skipped = [name for name in skipped if name in reasons]
        if feature_rows:
            table = pa.Table.from_pylist(feature_rows)
            pq.write_table(table, self.root / "features" / f"{shoot_id}.parquet")
        self.db.execute(
            """UPDATE shoots SET frame_count = ?, last_ingest_at = ?,
               shot_at = (SELECT MIN(captured_at) FROM frames WHERE shoot_id = ?)
               WHERE id = ?""",
            (imported, _now(), shoot_id, shoot_id),
        )
        self.db.execute(
            "INSERT INTO audit (at, action, detail) VALUES (?, 'import', ?)",
            (_now(), json.dumps({"shoot_id": shoot_id, "imported": imported, "skipped": skipped})),
        )
        preset_ref = f"{preset_key}@{preset_version}"
        result = {
            "shoot_id": shoot_id,
            "imported": imported,
            "skipped": skipped,
            "skip_reasons": reasons,
            "preview_only": preview_only,
            "adobe_previews": proxies.count,
            "adobe_status": proxies.status,
            "preset": preset_ref,
            "error": "E-ING-02" if skipped else None,
            "sidecars": self._inbound_count(shoot_id),
        }
        if self.is_cancelled(job_id):
            result["cancelled"] = True
        self.log(f"imported {imported} into {shoot_id} from {root}")
        return result

    def undo_to_ingest(self, shoot_id: str) -> dict:
        """Clear automated cull output without touching Develop or manual decisions."""
        with self.db.transaction() as conn:
            shoot = conn.execute("SELECT status FROM shoots WHERE id=?", (shoot_id,)).fetchone()
            if not shoot:
                raise KeyError(shoot_id)
            if conn.execute("SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('running','queued') LIMIT 1",
                            (shoot_id,)).fetchone():
                raise RuntimeError("Wait for the current shoot task to finish before undoing the cull.")
            for table in ("shortlist_history", "review_history", "burst_history"):
                conn.execute(f"DELETE FROM {table} WHERE shoot_id=?", (shoot_id,))
            conn.execute(
                """UPDATE frames SET group_id=NULL, focus=NULL, blur=NULL, exposure_badge=NULL,
                   misfire=NULL, duplicate_of=NULL, cull_score=NULL, reasons=NULL, keywords=NULL,
                   open_eye_alternate_id=NULL, blink_faces_json=NULL, patchable=0,
                   rating=CASE WHEN locked_manual THEN rating ELSE user_rating END,
                   pick=CASE WHEN locked_manual THEN pick ELSE user_pick END,
                   label=CASE WHEN locked_manual THEN label ELSE NULL END
                   WHERE shoot_id=?""", (shoot_id,),
            )
            # Later stages retain their status, recipes, scene groups and consistency checks.
            status = "ingested" if shoot["status"] == "culled" else shoot["status"]
            conn.execute("UPDATE shoots SET status=? WHERE id=?", (status, shoot_id))
        return {"shoot_id": shoot_id, "status": status}

    @activity("Studio—Y Photo - Culling photos")
    def cull(self, shoot_id: str, sensitivity: float, keepers_per_group: int, job_id: str) -> dict:
        frames = self.list_frames(shoot_id)
        if not frames:
            raise RuntimeError("This shoot has no frames.")
        self.update_job(job_id, progress=0.15, step="signals", message="Reading sharpness, blur, and exposure")
        for frame in frames:
            if self.is_cancelled(job_id):
                return {"cancelled": True}
            if not frame.get("locked_manual"):
                frame.pop("faces", None)
                score_frame(frame)
        self.update_job(job_id, progress=0.4, step="grouping", message="Grouping bursts with DINOv2")
        brain = self.brain()
        catalog = (self.get_shoot(shoot_id) or {}).get("name") or ""
        embeddings = []
        vectors = []
        for frame in frames:
            if self.is_cancelled(job_id):
                return {"cancelled": True}
            embedding = resolve_embedding(frame, root=self.root)
            embeddings.append(embedding)
            vectors.append(embedding.get("dinov2") or [])
            features = frame.get("features_json") or []
            if features:
                frame["mean_luma"] = float(features[0])
        ordered = group_frames(frames, sensitivity=sensitivity, vectors=vectors)
        link_static_repeats(ordered, sensitivity)
        link_exact_jpegs(ordered)
        grouped: dict[str, list] = {}
        for frame in frames:
            grouped.setdefault(frame.get("group_id") or "B0001", []).append(frame)
        for members in grouped.values():
            link_faces(members)
            prime_eye_features(members)
        mark_duplicates(frames)
        self.update_job(job_id, progress=0.65, step="rank", message="Ranking with LambdaRank")
        assign_dino_clusters(frames, vectors)
        for start in range(0, len(frames), 256):
            if self.is_cancelled(job_id):
                return {"cancelled": True}
            batch = frames[start:start + 256]
            inputs = [(f.get("features_json") or [], e, signals_from_frame(f, e, catalog=catalog))
                      for f, e in zip(batch, embeddings[start:start + 256])]
            for frame, score, (_, embedding, _) in zip(batch, brain.rank_scores(inputs), inputs):
                frame["rank_score"] = score
                frame["embedding_backend"] = embedding.get("backend")
        for members in grouped.values():
            assign_open_eye_alternates(members)
        self.update_job(job_id, progress=0.85, step="pick", message="Deciding keep or reject")
        pick_groups(frames, keepers_per_group=keepers_per_group)
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM shortlist_history WHERE shoot_id=?", (shoot_id,))
            conn.execute("DELETE FROM faces WHERE shoot_id=?", (shoot_id,))
            face_rows = []
            for frame in frames:
                for face in frame.get("faces") or []:
                    face_rows.append(
                        (
                            frame["id"],
                            shoot_id,
                            face.get("face_idx"),
                            face.get("person_key"),
                            json.dumps(face.get("bbox")),
                            face.get("yaw"),
                            face.get("pitch"),
                            face.get("roll"),
                            None if face.get("eyes_unmeasured") else face.get("eye_open_score"),
                            face.get("eye_sharpness"),
                            1 if face.get("main") else 0,
                            face.get("backend"),
                        )
                    )
            if face_rows:
                conn.executemany(
                    """INSERT INTO faces (frame_id, shoot_id, face_idx, person_key, bbox_json, yaw, pitch, roll, eye_open, eye_sharp, main, backend)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    face_rows,
                )
            conn.executemany(
                """UPDATE frames SET group_id=?, scene_id=?, eyes=?, focus=?, blur=?, exposure_badge=?, misfire=?,
                   cull_score=?, rating=?, pick=?, label=?, reasons=?, keywords=?,
                   open_eye_alternate_id=?, blink_faces_json=?, patchable=?, duplicate_of=? WHERE id=?
                   AND COALESCE(locked_manual,0)=?""",
                [(
                        frame.get("group_id"), frame.get("scene_id"), frame.get("eyes"), frame.get("focus"),
                        frame.get("blur"), frame.get("exposure_badge"), frame.get("misfire"), frame.get("cull_score"),
                        frame.get("rating"), frame.get("pick"), frame.get("label"),
                        json.dumps(frame.get("reasons") or []), json.dumps(frame.get("keywords") or []),
                        frame.get("open_eye_alternate_id"), json.dumps(frame.get("blink_faces") or []),
                        1 if frame.get("patchable") else 0, frame.get("duplicate_of"), frame["id"],
                        int(bool(frame.get("locked_manual"))),
                ) for frame in frames],
            )
        self._advance(shoot_id, "culled")
        keepers = sum(1 for frame in frames if frame.get("pick") == 1)
        rejects = sum(1 for frame in frames if frame.get("pick") == -1)
        review = sum(1 for frame in frames if frame.get("label") == "Yellow")
        groups = len({frame.get("group_id") for frame in frames if frame.get("group_id")})
        scenes = len({frame.get("scene_id") for frame in frames if frame.get("scene_id")})
        return {
            "shoot_id": shoot_id,
            "frames": len(frames),
            "keepers": keepers,
            "rejects": rejects,
            "review": review,
            "groups": groups,
            "scenes": scenes,
            "culling_model": {
                "ranker": "LightGBM LambdaRank" if getattr(brain, "ranker", None) is not None else "unavailable",
                "dinov2_onnx": sum(e.get("dinov2_backend") == "onnx" and bool(e.get("pixels_available")) for e in embeddings),
            },
        }

    def select_top(self, shoot_id: str, n: int = 100, *, exact: bool = False, preview: bool = False,
                   spread: bool = False, story: bool = False, wedding: bool = False, personal: bool = False,
                   avoid_blinks: bool = False, revision: str | None = None,
                   pinned: list[str] | None = None, excluded: list[str] | None = None,
                   must_keep: dict | None = None, from_revision: str | None = None) -> dict:
        """Flag a diverse delivery set. Locked picks stay and count toward ``n``."""
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        from aos_engine import shortlist_timeline
        from aos_engine.shortlist import has_eye_warning, publish
        if wedding and not story:
            raise RuntimeError("Wedding moments require Story.")
        if story and (spread or not exact):
            raise RuntimeError("Choose Story with an exact count.")
        if story:
            from aos_engine import story_cull
            stamp, signals, total = story_cull.read(self, shoot_id, wedding)
        if spread and not exact:
            raise RuntimeError("Timeline needs an exact photo count.")
        frames = self.list_frames(shoot_id, include_embeddings=not exact)
        if not frames:
            raise RuntimeError("This shoot has no frames.")
        if not any(frame.get("cull_score") is not None for frame in frames):
            raise RuntimeError("Run cull first. Select top N uses those scores.")
        if n < 1:
            raise RuntimeError("Select at least one photo.")
        times = shortlist_timeline.periods(frames)
        warnings = {f["id"] for f in frames if has_eye_warning(f)}
        # Neither mode should recruit an unscored import or discard its existing flag.
        fixed = [f for f in frames if f["locked_manual"] or f["cull_score"] is None]
        locked = [f["id"] for f in fixed if f["pick"] == 1]
        pinned_ids, excluded_ids = set(pinned or []), set(excluded or [])
        available = {f["id"] for f in frames if not f["locked_manual"] and f["cull_score"] is not None}
        if pinned_ids & excluded_ids or not (pinned_ids | excluded_ids) <= available:
            raise RuntimeError("A photo is unavailable or locked. Clear your shortlist changes and try again.")
        from aos_engine import shortlist_keep

        blocked = excluded_ids | (warnings if avoid_blinks else set())
        wanted = (shortlist_keep.resolve(self, shoot_id, frames, must_keep, excluded_ids)
                  if must_keep is not None else set())
        pins = pinned_ids | (wanted & available)
        minimum = len(locked) + len(pins)
        if n < minimum:
            raise RuntimeError(f"Choose at least {minimum} photos to include all locked and pinned photos.")
        vectors = None if exact else [
            (resolve_embedding(f, root=self.root) or {}).get("dinov2") or [] for f in frames
        ]

        moment_plan = {}
        from . import cull_learning
        learned = cull_learning.current(self) if spread and (personal or preview) else None
        personal_plan = {}
        review_ids = []
        if personal:
            from . import personal_cull
            if not spread or story or not exact:
                raise RuntimeError("Use personal preferences with Timeline.")
            if not preview and not revision:
                raise RuntimeError("Preview the personal shortlist before applying it.")
            profile = learned or personal_cull.load(self.root)

        def choose(included):
            required = locked + sorted(included)
            if exact:
                eligible = [f for f in frames if f["id"] in available and f["id"] not in included
                            and f["id"] not in blocked and not (f["duplicate_of"] or f["misfire"])]
                if n > len(required) + len(eligible):
                    return None, eligible
                if story:
                    initial = story_cull.choose(frames, eligible, required, n, warnings, times, signals)
                    if wedding:
                        from . import wedding_moments
                        initial, plan = wedding_moments.select(frames, eligible, required, initial, warnings, times, signals)
                        if included == pins:
                            moment_plan.update(plan)
                    return initial, eligible
                if spread:
                    initial = shortlist_timeline.choose(frames, eligible, required, n, warnings, times)
                    if personal:
                        initial, plan = personal_cull.refine(
                            profile, frames, eligible, required, initial, warnings, times,
                            same_burst=bool(learned))
                        if learned and included == pins:
                            plan["ready"] = learned["ready"]
                            review_ids.extend(cull_learning.review_ids(learned, frames, initial, warnings))
                            plan["toReview"] = len(review_ids)
                        if included == pins:
                            personal_plan.update(plan)
                    return initial, eligible
                return shortlist_timeline.by_score(eligible, required, n), eligible
            # Keep scene sizes for quotas. Virtual locks apply to this proposal only.
            pool = []
            for f in frames:
                if f["id"] not in available:
                    pool.append(dict(f, locked_manual=1))
                elif f["id"] in included or f["id"] in blocked:
                    pool.append(dict(f, locked_manual=1, pick=1 if f["id"] in included else -1))
                else:
                    pool.append(f)
            return select_top_n(pool, vectors, n=n), []

        chosen, eligible = choose(pins)
        if chosen is None:
            raise RuntimeError(f"Only {minimum + len(eligible)} photos are eligible. Lower the target.")
        chosen_ids = set(chosen)
        required = locked + sorted(pins)
        if not chosen_ids.issuperset(required) or chosen_ids & excluded_ids:
            raise RuntimeError("Check the required photos before applying this shortlist.")
        same_count = differences = None
        if exact and preview and not story and not personal:
            same_count, differences = shortlist_timeline.compare_exact(
                frames, eligible, required, n, warnings, times, chosen_ids, spread
            )
        previous = {f["id"] for f in frames if f.get("pick") == 1}
        options = (n, exact, avoid_blinks, sorted(pinned_ids), sorted(excluded_ids), spread)
        if story:
            options += ("story", stamp)
        if personal:
            options += ("personal", profile["revision"])
        impact = None
        guard = nullcontext()
        if wanted:
            if preview:
                # Compare on this exact snapshot. Do not compare against old saved flags.
                base = chosen if pins == pinned_ids else choose(pinned_ids)[0]
                if from_revision is not None:
                    if base is None:
                        raise RuntimeError("Refresh the original shortlist.")
                    publish(self.db, shoot_id, frames, set(base), options, True, from_revision)
                original = set(base or ())
                impact = {
                    "ids": sorted(wanted),
                    "recovered_ids": sorted(wanted - original) if base is not None else None,
                    "displaced_ids": sorted(original - chosen_ids) if base is not None else None,
                    "extra_ids": sorted(chosen_ids - original - wanted) if base is not None else None,
                    "warning_ids": sorted(wanted & warnings),
                    "exception_ids": sorted(f["id"] for f in frames if f["id"] in wanted
                                            and (f["duplicate_of"] or f["misfire"])),
                }
            options += (must_keep["source"], sorted(wanted))
            if not preview and must_keep["source"] == "story":
                from aos_engine import studio_story
                guard = studio_story.LOCK
        with guard:
            if not preview and wanted and must_keep["source"] == "story":
                if wanted != shortlist_keep.resolve(self, shoot_id, frames, must_keep, excluded_ids):
                    raise RuntimeError("The story changed. Refresh the shortlist.")
            signature, undo = publish(self.db, shoot_id, frames, chosen_ids, options, preview, revision)
        per_scene: dict[str, int] = {}
        for frame in frames:
            if frame["id"] not in chosen_ids:
                continue
            scene = str(frame.get("scene_id") or "S0001")
            per_scene[scene] = per_scene.get(scene, 0) + 1
        return {
            "shoot_id": shoot_id,
            "n": int(n),
            "selected": len(chosen),
            "timeline": shortlist_timeline.report(times, chosen_ids),
            "spread": spread,
            **({"personal_available": bool(learned) or (self.root / "personal-cull" / "candidate.json").is_file()}
               if spread and preview else {}),
            **({"personal_name": learned["name"]} if learned and preview else {}),
            **({"personal": personal_plan, "personal_review": review_ids,
                "personal_warnings": sorted(set(review_ids) & warnings)} if personal else {}),
            **({"wedding": moment_plan} if wedding else {}),
            **({"story": story_cull.summary(signals, total, chosen_ids)} if story else {}),
            "previous_ids": sorted(previous),
            "frame_count": len(frames),
            "missing_scenes": len({str(f["scene_id"] or "S0001") for f in frames} - set(per_scene)),
            # Available IDs include photos a reviewer can pin by hand, even
            # when the automatic exact method must skip them.
            "capacity": len(required) + len(eligible) if exact else None,
            "must_keep": impact,
            "five_star_ids": sorted(f["id"] for f in frames if f["rating"] == 5),
            "same_count": same_count,
            "differences": differences,
            "available_ids": sorted(available),
            "selected_ids": chosen,
            "removed_ids": sorted(previous - chosen_ids),
            "added_ids": sorted(chosen_ids - previous),
            "locked_ids": locked,
            "warning_ids": sorted(chosen_ids & warnings),
            "revision": signature,
            "undo": undo,
            "locked": len(locked),
            "added": len(chosen_ids - previous),
            "removed": len(previous - chosen_ids),
            "preview": preview,
            "scenes": len(per_scene),
            "per_scene": per_scene,
        }

    def set_flag(
        self,
        frame_id: str,
        *,
        pick: int | None = None,
        rating: int | None = None,
        label: str | None = None,
        locked: bool = True,
    ) -> dict:
        frame = self.get_frame(frame_id)
        if not frame:
            raise KeyError(frame_id)
        fields = []
        args: list = []
        if pick is not None:
            fields += ["pick=?", "user_pick=?"]
            args += [pick, pick]
        if rating is not None:
            fields += ["rating=?", "user_rating=?"]
            args += [rating, rating]
        if label is not None:
            # Empty string clears the color. A missing label leaves the stored one alone.
            fields.append("label=?")
            args.append(label or None)
        if locked and fields:
            fields.append("locked_manual=1")
        if not fields:
            return frame
        args.append(frame_id)
        self.db.execute(f"UPDATE frames SET {', '.join(fields)} WHERE id=?", tuple(args))
        return self.get_frame(frame_id)

    def swap_alternate(self, shoot_id: str, frame_id: str, expected: dict | None = None) -> dict:
        """Commit both picks, both ratings and the audit trail together."""
        now = _now()
        with self.db.transaction() as conn:
            def read(fid):
                row = conn.execute(
                    """SELECT id, group_id, eyes, open_eye_alternate_id, pick, rating,
                              locked_manual, blur, misfire, duplicate_of
                         FROM frames WHERE shoot_id=? AND id=?""", (shoot_id, fid),
                ).fetchone()
                if row is None:
                    raise KeyError(fid)
                return row

            hero = read(frame_id)
            alt_id = hero["open_eye_alternate_id"]
            if not alt_id or alt_id == frame_id:
                raise RuntimeError("This frame has no open-eye alternate.")
            alt = read(alt_id)
            if (not hero["group_id"] or hero["group_id"] != alt["group_id"]
                    or alt["eyes"] != "open" or alt["blur"] or alt["misfire"] or alt["duplicate_of"]):
                raise RuntimeError("This alternate no longer qualifies. Review the burst again.")
            snapshot = {row["id"]: [row["pick"], row["rating"], row["locked_manual"]] for row in (hero, alt)}
            if expected is not None and expected != snapshot:
                raise RuntimeError("A decision changed. Reload the burst before swapping.")
            if alt["locked_manual"] and alt["pick"] != 1:
                raise RuntimeError("This alternate was set aside manually. Review it before swapping.")
            for target, source in ((hero, alt), (alt, hero)):
                conn.execute(
                    "UPDATE frames SET pick=?, user_pick=?, rating=?, user_rating=?, locked_manual=1 WHERE id=?",
                    (source["pick"], source["pick"], source["rating"], source["rating"], target["id"]),
                )
                for field in ("pick", "rating"):
                    conn.execute(
                        "INSERT INTO overrides (frame_id, shoot_id, slider, value, previous, scope, created_at) VALUES (?,?,?,?,?,?,?)",
                        (target["id"], shoot_id, field, source[field], target[field], "swap-alternate", now),
                    )
            conn.execute(
                "INSERT INTO audit (at, action, detail) VALUES (?, 'swap-alternate', ?)",
                (now, json.dumps({"shoot_id": shoot_id, "frame_id": frame_id, "alternate_id": alt_id})),
            )
        return {"frame": self.get_frame(frame_id), "alternate": self.get_frame(alt_id)}

    def blinkfix_enabled(self) -> bool:
        return bool(self._setting("blinkfix_enabled", False))

    def set_blinkfix_enabled(self, enabled: bool) -> bool:
        self._put_setting("blinkfix_enabled", bool(enabled))
        return bool(enabled)

    @staticmethod
    def _blink_revision(conn, ids):
        # Snapshot only inputs to this repair, never hold the lock while rendering.
        marks = ",".join("?" for _ in ids)
        frames = conn.execute(f"""SELECT id, shoot_id, group_id, path, preview_path, captured_at,
                                 eyes, patchable, blink_faces_json, blur, misfire, duplicate_of,
                                 locked_manual, pick FROM frames WHERE id IN ({marks}) ORDER BY id""", ids)
        faces = conn.execute(f"SELECT * FROM faces WHERE frame_id IN ({marks}) ORDER BY id", ids)
        return list(frames), list(faces)

    def blink_choices(self, shoot_id: str, frame_id: str, *, expression=False) -> list[dict]:
        """Return only compatible, unambiguous tracks from this burst."""
        from aos_engine.faces import eye_warning

        hero = self.get_frame(frame_id)
        if (not hero or hero["shoot_id"] != shoot_id or not hero.get("group_id")
                or hero.get("blink_patch") or (not expression and hero.get("eyes") not in ("closed","partial"))):
            return []
        people = {}
        for target in hero["faces"]:
            if expression:
                if target["eyes_unmeasured"] or not target["person_key"] or not target["bbox"]:
                    continue
            elif not target["main"] or eye_warning(target["eye_open_score"], target["eyes_unmeasured"]) != hero["eyes"]:
                continue
            key = target["person_key"]
            if not key or not stored_face(hero, key) or not target["bbox"]:
                return []
            people[key] = dict(key=key, box=target["bbox"], choices=[])
        if not people:
            return []
        # Read the burst in two queries. Loading each frame separately also
        # decoded every embedding and fetched patch history for each candidate.
        rows = self.db.query("""SELECT id, filename, shoot_id, group_id, captured_at, width, height,
            blur, misfire, duplicate_of, locked_manual, pick FROM frames
            WHERE shoot_id=? AND group_id=? AND id!=?""", (shoot_id, hero["group_id"], frame_id))
        self._attach_faces(rows, burst=hero["group_id"])
        sources = BlinkSources(rows, people)
        for key, person in people.items():
            person["choices"] = list(sources.choices(hero, key))
        return sorted((p for p in people.values() if not expression or p["choices"]), key=lambda p: p["box"][0])

    def blinkfix(self, shoot_id: str, frame_id: str, choices: dict | None = None) -> dict:
        """Graft open eyes from the burst donor. A failed gate keeps the original."""
        from aos_engine.blinkfix import ABORT, fix_blink_arrays
        from aos_engine.faces import detect_faces

        if not self.blinkfix_enabled():
            raise PermissionError("Fix Blink is turned off.")
        hero = self.get_frame(frame_id)
        if not hero or hero.get("shoot_id") != shoot_id:
            raise KeyError(frame_id)
        blinks = hero.get("blink_faces") or []
        if choices is not None:
            people = self.blink_choices(shoot_id, frame_id)
            if (not people or set(choices) != {p["key"] for p in people}
                    or any(choices[p["key"]] not in {c["id"] for c in p["choices"]} for p in people)):
                return {"ok": False, "message": "The group changed. Review the source photos again.", "frame_id": frame_id}
            blinks = [dict(f, donor_frame_id=choices[f["person_key"]]) for f in hero["faces"]
                      if f["person_key"] in choices]
        if ((choices is None and (hero.get("eyes") != "closed" or not hero.get("patchable"))) or hero.get("blink_patch")
                or not blinks or not all(b.get("donor_frame_id") and b.get("person_key") for b in blinks)
                or len({b["person_key"] for b in blinks}) != len(blinks)):
            return {"ok": False, "message": ABORT, "frame_id": frame_id}
        ids = sorted({frame_id, *(b["donor_frame_id"] for b in blinks)})
        with self.db.transaction() as conn:
            revision = self._blink_revision(conn, ids)
        if self.get_frame(frame_id) != hero:
            return {"ok": False, "message": ABORT, "frame_id": frame_id}
        image = None
        alignments = []
        donor_ids = []
        gate = None
        params = None
        person = blinks[0].get("person_key")
        face_idx = blinks[0].get("face_idx")
        for blink in blinks:
            donor = self.get_frame(str(blink["donor_frame_id"]))
            if donor is None or donor.get("shoot_id") != shoot_id or donor.get("group_id") != hero.get("group_id"):
                return {"ok": False, "message": ABORT, "frame_id": frame_id}
            key = blink["person_key"]
            source = next(BlinkSources([donor], {key}).choices(hero, key), None)
            if source is None:
                return {"ok": False, "message": ABORT, "frame_id": frame_id}
            hero_linear = image if image is not None else self._linear_for_blink(hero)
            donor_linear = self._linear_for_blink(donor)
            hero_face = _detect_for_blink(hero_linear, blink.get("bbox"), detect_faces)
            donor_face = _detect_for_blink(donor_linear, source["box"], detect_faces)
            if (hero_face is None or _measured_open(donor_face) < .65
                    or (choices is not None and (hero_face.extra.get("eyes_unmeasured")
                        or hero_face.eye_open_score >= .55))):
                return {"ok": False, "message": ABORT, "frame_id": frame_id}
            result = fix_blink_arrays(
                hero_linear,
                donor_linear,
                hero_face.landmarks,
                donor_face.landmarks,
                bbox=blink.get("bbox") or hero_face.bbox,
                recheck=lambda patched, box=blink.get("bbox"): _recheck_open(detect_faces, patched, box),
            )
            if not result.get("ok") or result.get("image") is None:
                return {"ok": False, "message": ABORT, "frame_id": frame_id, "gate": result.get("gate")}
            image = result["image"]
            del hero_linear, donor_linear
            alignments.append({"person_key": blink["person_key"], "bbox": blink.get("bbox") or hero_face.bbox, "region": result["mask_params"]["region"], "donor_frame_id": donor["id"], "M": result.get("M"), "kind": result.get("kind"), "rms": result.get("rms")})
            donor_ids.append(donor["id"])
            gate = result.get("gate")
            params = result.get("mask_params")
        if len(blinks) > 1 and any(_recheck_open(detect_faces, image, b["bbox"]) < .65 for b in blinks):
            return {"ok": False, "message": ABORT, "frame_id": frame_id}
        params["regions"] = [a["region"] for a in alignments]
        return self._store_repair(hero, image, revision, ids, alignments, donor_ids, person, face_idx, params, gate)

    def _store_repair(self, hero, image, revision, ids, alignments, donor_ids, person, face_idx, params, gate):
        """One immutable derivative, shared audit, stale-burst check and undo."""
        from aos_engine.blinkfix import save_patch

        shoot_id, frame_id = hero["shoot_id"], hero["id"]
        stem = Path(hero.get("filename") or hero["id"]).stem
        patch_id = _id("blk")
        dest_dir = self.root / "blinkfix" / shoot_id / patch_id
        tif_path = dest_dir / f"{stem}_blinkfix.tif"
        jpg_path = dest_dir / f"{stem}_blinkfix.jpg"
        dest_dir.mkdir(parents=True, exist_ok=False)
        committed = False
        try:
            save_patch(image, tif_path, jpg_path)
            del image
            now = _now()
            with self._preview_lock, self.db.transaction() as conn:
                active = conn.execute("SELECT 1 FROM blink_patches WHERE hero_frame_id=? AND undone_at IS NULL",
                                      (frame_id,)).fetchone()
                if active or self._blink_revision(conn, ids) != revision:
                    return {"ok": False, "message": "The burst changed. Review it again.", "frame_id": frame_id}
                conn.execute(
                    """INSERT INTO blink_patches (
                        id, shoot_id, hero_frame_id, donor_frame_id, person_key, face_idx, M_json, mask_params_json, gate_json, out_path, proof_path, created_at, undone_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                    (
                        patch_id,
                        shoot_id,
                        frame_id,
                        donor_ids[0],
                        person,
                        face_idx,
                        json.dumps(alignments),
                        json.dumps(params),
                        json.dumps(gate),
                        str(tif_path),
                        str(jpg_path),
                        now,
                    ),
                )
                conn.execute("UPDATE predictions SET after_path=NULL WHERE frame_id=?", (frame_id,))
                conn.execute(
                    "INSERT INTO audit (at, action, detail) VALUES (?, 'blinkfix', ?)",
                    (now, json.dumps({"patch_id": patch_id, "shoot_id": shoot_id, "frame_id": frame_id, "donor_frame_id": donor_ids[0]})),
                )
            committed = True
        finally:
            if not committed:
                shutil.rmtree(dest_dir, ignore_errors=True)
        self._refresh_repair(frame_id)
        try:
            from aos_engine.receipts import record_blink_patch

            record_blink_patch(
                {
                    "patch_id": patch_id,
                    "shoot_id": shoot_id,
                    "hero_frame_id": frame_id,
                    "donor_frame_id": donor_ids[0],
                    "person_key": person,
                    "created_at": now,
                }
            )
        except OSError:
            self.log("Optional blink receipt unavailable. The repair is saved in the catalog.")
        return {
            "ok": True,
            "message": "",
            "patch_id": patch_id,
            "frame_id": frame_id,
            "donor_frame_id": donor_ids[0],
            "proof": f"/blink-patches/{patch_id}/proof",
        }

    def undo_blink_patch(self, patch_id: str) -> dict:
        row = self.db.query_one("SELECT * FROM blink_patches WHERE id=?", (patch_id,))
        if not row:
            raise KeyError(patch_id)
        now = _now()
        if row.get("undone_at"):
            return row
        fid = row["hero_frame_id"]
        with self._preview_lock, self.db.transaction() as conn:
            if not conn.execute("UPDATE blink_patches SET undone_at=? WHERE id=? AND undone_at IS NULL",
                                (now, patch_id)).rowcount:
                return dict(conn.execute("SELECT * FROM blink_patches WHERE id=?", (patch_id,)).fetchone())
            conn.execute("UPDATE predictions SET after_path=NULL WHERE frame_id=?", (fid,))
            conn.execute(
                "INSERT INTO audit (at, action, detail) VALUES (?, 'undo-blinkfix', ?)",
                (now, json.dumps({"patch_id": patch_id, "hero_frame_id": fid})),
            )
        self._refresh_repair(fid)
        row["undone_at"] = now
        return row

    def blink_patch(self, patch_id: str) -> dict | None:
        return self.db.query_one("SELECT * FROM blink_patches WHERE id=?", (patch_id,))

    def _refresh_repair(self, frame_id: str) -> None:
        # The TIFF and decision have committed. A failed derived JPEG must
        # not roll them back or leave an earlier edit masquerading as current.
        try:
            with self._preview_lock:
                self._repair_cache = None
                self._rerender(frame_id)
        except Exception as exc:
            self.log(f"Repair preview needs a retry for {frame_id}: {exc}")

    def _repair_linear(self, frame: dict, long_side: int = 1400, *, cache_only: bool = False):
        """One bounded, display-sized buffer. Never replace the original linear cache."""
        from aos_engine.blinkfix import read_linear_tiff
        from aos_engine.raw_decode import _resize_linear

        patch_id = frame["blink_patch"]["id"]
        with self._preview_lock:
            row = self.blink_patch(patch_id)
            if not row or row["undone_at"] or row["hero_frame_id"] != frame["id"]:
                raise OSError("Repair changed. Reopen this photo.")
            path = Path(row.get("out_path") or "")
            stat = path.stat()
            key = (patch_id, stat.st_ino, stat.st_mtime_ns, stat.st_size, long_side)
            if self._repair_cache is None or self._repair_cache[0] != key:
                if cache_only:
                    return None
                pixels = _resize_linear(read_linear_tiff(path), long_side)
                self._repair_cache = (key, pixels)
            return self._repair_cache[1]

    def edit_linear(self, frame: dict):
        return self._repair_linear(frame) if frame.get("blink_patch") else self._linear(frame)

    def _review_path(self, frame):
        patch = frame.get("blink_patch")
        token = "-" + patch["id"] if patch else ""
        return self.root / "renders" / frame["shoot_id"] / f"{frame['id']}{token}-after.jpg"

    def pending_review_bytes(self, shoot_id: str, frame_id: str) -> bytes | None:
        """Read an interrupted edit from cached working pixels without publishing files."""
        from aos_photo.color_grading import load_sidecar
        from .training_edits import local_file

        def state():
            frame = self.get_frame(frame_id)
            if not frame or frame["shoot_id"] != shoot_id or frame.get("blink_patch"):
                return None
            pred = self.prediction(frame_id)
            if not pred or pred["shoot_id"] != shoot_id or pred.get("after_path"):
                return None
            # The normal review pipeline may inherit adjacent curves. Do not
            # hydrate a cloud placeholder or silently drop those corrections.
            sidecar = Path(frame["path"]).with_suffix(".xmp")
            if sidecar.is_symlink() or (sidecar.exists() and not local_file(sidecar)):
                return None
            return frame, pred, self._curve_token(frame_id), load_sidecar(self.root, shoot_id, frame_id)

        try:
            initial = state()
            if initial is not None:
                data = self.adjustment_proof(frame_id, "studio_current", 0)
                if data and state() == initial:
                    return data
        except (KeyError, OSError, RuntimeError, ValueError):
            pass
        return None

    def review_prediction(self, frame_id: str):
        """Refresh older catalog renders and interrupted repair/undo publications on demand."""
        pred = self.prediction(frame_id)
        if not pred:
            return None
        row = self.db.query_one(
            "SELECT id, out_path FROM blink_patches WHERE shoot_id=? AND hero_frame_id=? AND undone_at IS NULL",
            (pred.get("shoot_id"), frame_id))
        path = Path(pred.get("after_path") or "")
        stale = not path.is_file()
        if row:
            source = Path(row.get("out_path") or "")
            try:
                if not source.is_file():
                    return {**pred, "after_path": None}
                stale = stale or path.name != f"{frame_id}-{row['id']}-after.jpg" or (
                    source.stat().st_mtime_ns > path.stat().st_mtime_ns)
            except OSError:
                return {**pred, "after_path": None}
        if stale:
            try:
                if self._rerender(frame_id):
                    return self.prediction(frame_id)
            except (ValueError, OSError, RuntimeError) as exc:
                self.log(f"Review preview unavailable for {frame_id}: {exc}")
            return {**pred, "after_path": None}
        return pred

    def _linear_for_blink(self, frame: dict):
        """Never substitute a small cached preview for a missing full-resolution original."""
        from PIL import Image

        path = Path(frame.get("path") or "")
        if path.is_file() and not frame.get("preview_only"):
            try:
                return normalize_raf(render_full(path), frame.get("raf_ev"))
            except Exception as exc:
                self.log(f"blinkfix decode failed {frame.get('filename')}: {exc}")
        if not frame.get("preview_only"):
            raise RuntimeError("Reconnect the originals before repairing eyes.")
        preview = frame.get("preview_path")
        if preview and Path(preview).is_file():
            from aos_engine.raw_decode import load_display_image

            image = np.asarray(load_display_image(Path(preview)), dtype=np.float32) / 255.0
            return np.clip(image ** 2.2, 0.0, 1.0)
        raise RuntimeError("Blink fix needs a preview or a RAW that decodes.")

    def _preview_token(self, frame_id: str, *, local_only: bool = False) -> str:
        pred = self.prediction(frame_id)
        patch = self.db.query_one(
            "SELECT id FROM blink_patches WHERE shoot_id=(SELECT shoot_id FROM frames WHERE id=?) "
            "AND hero_frame_id=? AND undone_at IS NULL", (frame_id, frame_id))
        if not pred:
            return patch["id"] if patch else "base"
        local = pred.get("local") if isinstance(pred.get("local"), dict) else pred.get("local_json")
        if isinstance(local, dict) and "studio_camera_balance_v1" in local:
            local = {k: v for k, v in local.items() if k != "studio_camera_balance_v1"} or None
        payload = {
            "sliders": [(row.get("name"), row.get("value")) for row in pred.get("sliders") or []],
            "crop": pred.get("crop") if isinstance(pred.get("crop"), dict) else pred.get("crop_json"),
            "local": local,
            "intensity": pred.get("intensity", 1.0),
            "curves": self._curve_token(frame_id, local_only=local_only),
        }
        if patch:
            payload["repair"] = patch["id"]
        return uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(payload, sort_keys=True, default=str)).hex[:12]

    def _grade(self, frame, image, *, review=False):
        from aos_photo.color_grading import apply_color_pipeline, load_sidecar, settings_are_identity
        settings = load_sidecar(self.root, frame["shoot_id"], frame["id"])
        if review:
            # Keep a clean input for interactive grading so an existing grade is never stacked.
            base = self.root / "renders" / frame["shoot_id"] / f"{frame['id']}-ungraded.jpg"
            if not settings_are_identity(settings):
                save_jpeg(image, base)
            else:
                base.unlink(missing_ok=True)
        if settings_are_identity(settings):
            return image
        return apply_color_pipeline(image, settings, frame["id"])

    def _curve_token(self, frame_id: str, *, local_only: bool = False):
        try:
            from aos_photo.routes_pro import load_curves

            return load_curves(self, frame_id, local_only=local_only)
        except Exception:
            return None

    def _develop_values(self, frame_id: str, pred: dict | None) -> dict:
        values = {row["name"]: row["value"] for row in (pred or {}).get("sliders") or []}
        try:
            from aos_photo.routes_pro import load_curves

            values.update(load_curves(self, frame_id))
        except Exception:
            pass
        return values

    def _invalidate_preview_cache(self, frame_id: str, shoot_id: str | None) -> None:
        folder = self.root / "previews" / (shoot_id or "loose")
        if not folder.exists():
            return
        for path in folder.glob(f"{frame_id}-*"):
            if path.is_file():
                path.unlink()

    def screen_preview(self, frame_id: str) -> str | None:
        """Grid thumbnail. After an edit this is the developed, cropped frame."""
        # An unedited grid tile needs only its existing JPEG. Avoid loading the
        # entire shoot or scheduling RAW decodes while scrolling a contact sheet.
        tile = self.db.query_one(
            """SELECT f.preview_path, f.preview_only, p.frame_id AS edited, p.after_path, b.id AS repair, b.proof_path
               FROM frames f LEFT JOIN predictions p ON f.id = p.frame_id
               LEFT JOIN blink_patches b ON b.shoot_id=f.shoot_id AND b.hero_frame_id=f.id AND b.undone_at IS NULL
               WHERE f.id=?""", (frame_id,),
        )
        if not tile:
            return None
        if tile["repair"]:
            if not tile["edited"]:
                return tile["proof_path"]
            return (self.review_prediction(frame_id) or {}).get("after_path")
        if tile["edited"] and not tile["after_path"] and not tile["preview_only"]:
            # A deferred edit or interrupted write invalidates the old JPEG.
            # Recheck under the same lock as saving so simultaneous grid
            # requests don't all rebuild it or fall through to the original.
            with self._preview_lock:
                return (self.review_prediction(frame_id) or {}).get("after_path")
        screen = tile["preview_path"]
        # The editor already publishes a cropped, color-managed JPEG atomically.
        # A contact sheet should not run the full development pipeline again.
        if tile["after_path"]:
            edited = Path(tile["after_path"])
            try:
                if edited.is_file() and edited.stat().st_size > 32:
                    return str(edited)
            except OSError:
                pass  # A concurrent cache clear can remove the render.
        if not tile["edited"] and screen and Path(screen).is_file():
            return adobe_proxy.working_preview(screen)
        frame = self.get_frame(frame_id)
        if not frame:
            return None
        if tile["edited"]:
            edited = self._developed_preview(frame, long_side=1024, quality=88)
            if edited:
                return edited
        return screen if screen and Path(screen).is_file() else self._ensure_screen_preview(frame)

    def _render_import_preview(self, raw: Path, dest: Path, camera: str | None, raf_ev: int | None = None) -> bool:
        """Build a grid JPEG when the raw has no embedded preview. The raw is never written."""
        try:
            linear = normalize_raf(render_linear(raw, long_side=1024), raf_ev)
            encoded = apply_base_render(linear, camera)
            dest.parent.mkdir(parents=True, exist_ok=True)
            save_jpeg(encoded, dest, quality=88)
            return dest.is_file() and dest.stat().st_size > 32
        except Exception as exc:
            self.log(f"import preview failed {raw.name}: {exc}")
            return False

    def _ensure_screen_preview(self, frame: dict) -> str | None:
        """Rebuild a missing thumbnail from the raw. Used when import had no embedded JPEG."""
        raw = Path(frame.get("path") or "")
        if not raw.is_file() or frame.get("preview_only"):
            return None
        dest = self.root / "previews" / (frame.get("shoot_id") or "loose") / f"{frame['id']}.jpg"
        if dest.is_file() and dest.stat().st_size > 32:
            return str(dest)
        if self._render_import_preview(raw, dest, _render_camera(frame), frame.get("raf_ev")):
            self.db.execute("UPDATE frames SET preview_path=? WHERE id=?", (str(dest), frame["id"]))
            return str(dest)
        return None

    def original_preview(self, frame_id: str) -> str | None:
        """Show the unpatched capture in Loupe, regardless of the edited thumbnail."""
        frame = self.get_frame(frame_id)
        if not frame:
            return None
        preview = frame.get("preview_path")
        if preview and Path(preview).is_file():
            return adobe_proxy.working_preview(preview)
        return self._ensure_screen_preview(frame)

    def _preview_file(self, frame: dict, long_side: int, *, local_only: bool = False) -> Path:
        token = self._preview_token(frame["id"], local_only=local_only)
        folder = self.root / "previews" / (frame.get("shoot_id") or "loose")
        return folder / f"{frame['id']}-{long_side}-{token}.jpg"

    @staticmethod
    def _preview_size(path: Path) -> int:
        # Check the JPEG boundaries without decoding it. A partial or evicted
        # cache entry must not prevent a new render or count as offline-ready.
        try:
            with path.open("rb") as stream:
                if stream.read(2) != b"\xff\xd8":
                    return 0
                size = stream.seek(-2, 2) + 2
                return size if size > 32 and stream.read(2) == b"\xff\xd9" else 0
        except OSError:
            return 0

    def detail_cached(self, frame_id: str) -> bool:
        """A scheduling hint only. Never hydrate the source or its adjacent XMP."""
        frame = self.db.query_one("SELECT id, shoot_id, preview_only FROM frames WHERE id=?", (frame_id,))
        if not frame or frame["preview_only"]:
            return False
        return bool(self._preview_size(self._preview_file(frame, 2048, local_only=True)))

    def prepare_detail(self, shoot_id: str, frame_id: str) -> dict:
        """Prepare one review JPEG. The caller queues only confirmed photos."""
        with self._preview_lock:
            frame = self._frame_in_shoot(shoot_id, frame_id)
            if frame.get("blink_patch") or frame.get("preview_only"):
                return {"state": "unsupported"}
            target = self._preview_file(frame, 2048)
            size = self._preview_size(target)
            if size:
                return {"state": "cached", "bytes": size}
            if shutil.disk_usage(self.root).free < 8 * 1024**3 + 32 * 1024**2:
                return {"state": "low_space"}
            if not Path(frame.get("path") or "").is_file():
                return {"state": "offline"}
            result = self._developed_preview(frame, long_side=2048, quality=90)
            if result and Path(result) == self._preview_file(frame, 2048):
                size = self._preview_size(Path(result))
                if size:
                    return {"state": "built", "bytes": size}
            return {"state": "failed"}

    def full_preview(self, frame_id: str) -> str | None:
        """2048px developed JPEG. Falls back to the screen preview."""
        frame = self.get_frame(frame_id)
        if not frame:
            return None
        if frame.get("blink_patch"):
            current = self.review_prediction(frame_id)
            if not current:
                return self.screen_preview(frame_id)
            if not current.get("after_path"):
                return None
            return self._developed_preview(frame, long_side=2048, quality=90)
        if not frame.get("preview_only"):
            # Check the current edit's local JPEG before touching a disconnected RAW.
            rendered = self._developed_preview(frame, long_side=2048, quality=90)
            if rendered:
                return rendered
        screen = self.screen_preview(frame_id)
        if screen:
            return screen
        fallback = frame.get("preview_path")
        return fallback if fallback and Path(fallback).exists() else None

    def _developed_preview(self, frame: dict, *, long_side: int, quality: int) -> str | None:
        cache = self._preview_file(frame, long_side)
        if self._preview_size(cache):
            return str(cache)
        raw = Path(frame.get("path") or "")
        self._preview_lock.acquire()
        try:
            # Another request or edit may have finished while we waited.
            cache = self._preview_file(frame, long_side)
            if self._preview_size(cache):
                return str(cache)
            if long_side == 2048 and not frame.get("blink_patch") and not raw.is_file():
                return None
            pred = self.prediction(frame["id"])
            cache.parent.mkdir(parents=True, exist_ok=True)
            if frame.get("blink_patch"):
                linear = self._repair_linear(frame, long_side)
            elif raw.is_file() and not frame.get("preview_only"):
                if long_side <= 1400:
                    cached = self._linear(frame)
                    linear = cached if cached is not None else normalize_raf(render_linear(raw, long_side=long_side), frame.get("raf_ev"))
                    if linear is not None and max(linear.shape[:2]) > long_side:
                        from aos_engine.raw_decode import _resize_linear

                        linear = _resize_linear(linear, long_side)
                else:
                    linear = normalize_raf(render_linear(raw, long_side=long_side), frame.get("raf_ev"))
            else:
                preview = frame.get("preview_path")
                if not preview or not Path(preview).is_file():
                    return None
                from aos_engine.raw_decode import load_display_image

                encoded = np.asarray(load_display_image(Path(preview)), dtype=np.float32) / 255.0
                linear = np.clip(encoded ** 2.2, 0.0, 1.0)
            if pred:
                developed = self._develop_review(frame, pred, linear)
                developed = apply_geometry(developed, pred.get("crop") if isinstance(pred.get("crop"), dict) else None)
                developed = self._grade(frame, developed)
            else:
                developed = apply_develop(
                    linear,
                    {
                        "Exposure2012": 0,
                        "Temperature": frame.get("as_shot_temp") or 5500,
                        "Tint": frame.get("as_shot_tint") or 0,
                    },
                    frame.get("as_shot_temp") or 5500,
                    frame.get("as_shot_tint") or 0,
                    camera=_render_camera(frame),
                )
            save_jpeg(developed, cache, quality=_review_quality(frame, developed, quality))
            return str(cache)
        except Exception as exc:
            self.log(f"preview failed {frame.get('filename')}: {exc}")
            return None
        finally:
            self._preview_lock.release()

    @activity("Studio—Y Photo - Developing photos")
    def _edit_brain(self, profile_version: str | None) -> Brain:
        if profile_version is None:
            return self.brain()
        from aos_engine import profile_store
        from aos_engine.brains import _manifest_of, shipped_brain_dir

        # Resolve once for the entire batch, even if the default changes during editing.
        with self._profile_lock:
            state = profile_store.read(self.root)
            choices = [shipped_brain_dir()]
            for key in ("personal", "previous"):
                if state[key]:
                    choices.append(self.root / "models" / state[key])
            for folder in choices:
                if profile_version and (_manifest_of(folder) or {}).get("version") == profile_version:
                    try:
                        return Brain(self.root, verified_dir=folder)
                    except Exception as exc:
                        raise RuntimeError("Could not open this editing profile. Choose another profile.") from exc
        raise RuntimeError("This profile changed. Reload to choose an available profile.")

    def edit(self, shoot_id: str, preset_id: str, version: str | None, job_id: str, intensity: float = 1.0, *, frame_ids: list[str] | None = None, profile_version: str | None = None, unedited_only: bool = False, draft=None, starter_receipt=None) -> dict:
        from .untouched import UntouchedBatch
        batch = UntouchedBatch(starter_receipt) if unedited_only and draft is None else None
        try:
            return self._run_edit(shoot_id, preset_id, version, job_id, intensity,
                                  frame_ids, profile_version, unedited_only, draft, batch)
        finally:
            if batch is not None:
                batch.close(self)

    def _run_edit(self, shoot_id, preset_id, version, job_id, intensity, frame_ids,
                  profile_version, unedited_only, draft, batch):
        from .untouched import INSERT

        preset = self.presets.get(preset_id, version)
        if preset is None:
            raise KeyError(preset_id)
        if draft is not None:
            # The old shared targets impose a personal contrast floor of 27
            # and EV floor of -0.05. Retain relative scene bands only.
            for target in preset["targets"]["sliders"].values():
                target.pop("shoot_anchor_band", None)
        frames = draft.block if draft is not None else self.list_frames(shoot_id)
        if not frames:
            raise RuntimeError("This shoot has no frames.")
        from .scene_level import scene_lookup
        nearby_roll = draft.nearby if draft is not None else scene_lookup(frames)
        partial = frame_ids is not None
        if partial:
            requested = set(frame_ids)
            if not requested or not requested.issubset({f["id"] for f in frames}):
                raise ValueError("Choose photos from this shoot.")
            frames = [f for f in frames if f["id"] in requested]
        if unedited_only:
            done = {r["frame_id"] for r in self.db.query("SELECT frame_id FROM predictions WHERE shoot_id=?", (shoot_id,))}
            if any(frame["id"] in done for frame in frames):
                raise RuntimeError("A photo has been edited since this list opened. Reload before retrying.")
        if batch is not None:
            batch.begin(self, shoot_id, job_id)
        brain = draft.brain if draft is not None else self._edit_brain(profile_version)
        calibrate_white = draft is None and sony_white.supported(brain, preset["id"])
        from .personal_develop import DevelopProfile
        develop = DevelopProfile.load(brain) if preset["id"] == "ey" else None
        from .portrait_roll_model import PortraitRoll
        portrait_roll = PortraitRoll.load(brain) if preset["id"] == "ey" else None
        from .learning import adjustments
        learned = adjustments(self.db, brain.version) if preset["id"] == "ey" else {}
        from .scene_meter import SCENE_CONTROLS, refine
        coverage = (getattr(brain, "manifest", None) or {}).get("coverage", {})
        fallback = None
        locks = self._locks(shoot_id)
        look = parse_intensity(intensity)
        catalog = _edit_catalog_signal(brain, (self.get_shoot(shoot_id) or {}).get("name") or "")
        embeddings = []
        vectors = []
        for frame in frames:
            features = frame.get("features_json") or []
            if features:
                frame["mean_luma"] = float(features[0])
            embedding = resolve_embedding(frame, root=self.root)
            embeddings.append(embedding)
            vectors.append(embedding.get("dinov2") or [])
        assign_dino_clusters(frames, vectors)
        if not any(frame.get("scene_id") or frame.get("group_id") for frame in frames):
            group_frames(frames, vectors=vectors)
        prepared = []
        metas = []
        for index, (frame, embedding) in enumerate(zip(frames, embeddings)):
            if self.is_cancelled(job_id):
                return {"cancelled": True}
            if job_id:
                self.update_job(job_id, progress=0.05 + 0.35 * index / len(frames), step="predict", message=f"Predicting sliders {index + 1} of {len(frames)}")
            features = frame.get("features_json") or []
            meta = {
                "camera": _render_camera(frame),
                "as_shot_temp": frame.get("as_shot_temp"),
                "as_shot_tint": frame.get("as_shot_tint"),
                "bit_depth": frame.get("bit_depth"),
                "compressed": bool(frame.get("compressed")),
                "iso": frame.get("iso") or 0,
                "edge_risk": frame.get("edge_risk") or 0,
            }
            signals = signals_from_frame(frame, embedding, catalog=catalog)
            missing = set()
            if "supported" in coverage and meta["camera"] != "JPEG" and not has_inbound_develop(frame):
                missing = SCENE_CONTROLS.difference(coverage["supported"].get(meta["camera"], ()))
                if missing and fallback is None:
                    from .brains import shipped_brain_dir
                    fallback = Brain(self.root, verified_dir=shipped_brain_dir())
            if brain.uses_base_stats() or (missing and fallback.uses_base_stats()):
                linear = self._linear(frame)
                signals["base_stats"] = base_render_stats(None if linear is None else apply_base_render(linear, _render_camera(frame)))
            raw = {
                "Exposure2012": float(preset["base_preset"].get("Exposure2012") or 0),
                "Contrast2012": float(preset["base_preset"].get("Contrast2012") or 0),
                "Highlights2012": float(preset["base_preset"].get("Highlights2012") or 0),
                "Shadows2012": float(preset["base_preset"].get("Shadows2012") or 0),
                "Whites2012": float(preset["base_preset"].get("Whites2012") or 0),
                "Blacks2012": float(preset["base_preset"].get("Blacks2012") or 0),
                "Texture": float(preset["base_preset"].get("Texture") or 0),
                "Clarity2012": float(preset["base_preset"].get("Clarity2012") or 0),
                "Vibrance": float(preset["base_preset"].get("Vibrance") or 0),
                "Saturation": float(preset["base_preset"].get("Saturation") or 0),
                "Temperature": float(frame.get("as_shot_temp") or 5500),
                "Tint": float(frame.get("as_shot_tint") or 0),
            }
            predicted = brain.predict_sliders(features, embedding, signals)
            predicted = {k: v for k, v in predicted.items() if coverage.get("measured", {}).get(k, 1)}
            if missing:
                baseline = fallback.predict_sliders(features, embedding, signals)
                predicted.update({k: v for k, v in baseline.items() if k in missing})
                meta["fallback"] = missing
            if preset["id"] == "ey" and meta["camera"] != "JPEG" and not has_inbound_develop(frame):
                predicted.update(coverage.get("softness", {}))
            raw.update(predicted)
            # The trained head predicts the personal look. Other looks own their
            # creative settings while retaining scene-dependent exposure and WB.
            if preset.get("starter") or preset.get("custom") or preset["id"] == "natural":
                base = preset["base_preset"]
                for name in raw:
                    if name in {"Exposure2012", "Temperature", "Tint"}:
                        continue
                    if isinstance(base.get(name), (float, int)):
                        raw[name] = float(base[name])
                        if draft is not None and preset_id == "clean-editorial" and name in predicted:
                            # Keep the editorial palette. Borrow part of the
                            # measured tonal response without forcing a personal curve.
                            if name in ("Contrast2012", "Shadows2012", "Highlights2012", "Whites2012", "Blacks2012"):
                                raw[name] += round(float(np.clip((predicted[name]-raw[name])*.5, -20, 20)))
                if "Exposure2012" in predicted:
                    raw["Exposure2012"] += float(base.get("Exposure2012") or 0) - 0.4
                for name in ("Temperature", "Tint"):
                    if draft is not None:
                        # A fixed film white point can erase the scene's light.
                        # Retain adaptive WB and add a small relative warmth instead.
                        if preset_id == "warm-film":
                            raw[name] += min(300, .045 * raw[name]) if name == "Temperature" else 2
                    elif isinstance(base.get(name), (float, int)):
                        raw[name] = float(base[name])
            if meta["camera"] == "JPEG":
                # These inputs have already been developed. Keep a light touch
                # and use the measured midtones to limit the RAW model's lift.
                middle = float(features[2]) if len(features) > 2 else 0.5
                correction = float(np.clip((0.47 - middle) * 0.8, -0.2, 0.25))
                raw["Exposure2012"] = float(np.clip(0.20 * raw["Exposure2012"] + correction, -0.35, 0.40))
                raw["Temperature"] = 5500 + float(np.clip((raw["Temperature"] - 5500) * .12, -180, 180))
                raw["Tint"] = float(np.clip(raw["Tint"] * .15, -3, 3))
                for name in ("Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012"):
                    raw[name] *= .3
            prepared.append({"raw": raw, "residuals": {}, "embedding_backend": embedding.get("backend")})
            metas.append(meta)
        adjusted = scene_consistency(frames, prepared, preset)
        for frame, row in zip(frames, adjusted):
            if _render_camera(frame) == "JPEG":
                # RAW shoot bands can otherwise force a second contrast curve
                # on top of the one already applied by the camera.
                for name in ("Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012"):
                    row["anchored"][name] = row["anchor_values"][name] = row["raw"][name]
                    row["band_clamped"][name] = False
        written = 0
        snapshot = {} if draft is not None or batch is not None else {
            frame["id"]: {"prediction": self.prediction(frame["id"])} for frame in frames
        }
        for index, (frame, row, meta) in enumerate(zip(frames, adjusted, metas)):
            if self.is_cancelled(job_id):
                if draft is None and batch is None:
                    self._restore_predictions(snapshot)
                return {"cancelled": True, "shoot_id": shoot_id}
            if draft is not None and not draft.includes(frame["id"]):
                continue
            if job_id:
                self.update_job(job_id, progress=0.45 + 0.5 * index / len(frames), step="render", message=f"Rendering {index + 1} of {len(frames)}")
            anchored = row["anchored"]
            personal = None
            inbound_develop = has_inbound_develop(frame)
            if develop and meta["camera"] != "JPEG" and not inbound_develop:
                personal = develop.predict(frame)
            if personal:
                for k, value in personal["sliders"].items():
                    if k not in locks:
                        anchored[k] = row["anchor_values"][k] = value
                        row["band_clamped"][k] = False
                if "Shadows2012" in personal["sliders"] and "Shadows2012" not in locks:
                    meta["personal_shadow_limit"] = personal["shadow_limit"]
            shifts = learned.get(meta["camera"], {}) if not inbound_develop else {}
            if shifts:
                anchored = {k: v + (0 if k in locks else shifts.get(k, 0)) for k, v in anchored.items()}
            linear = self._linear(frame)
            if batch is not None and linear is None:
                raise RuntimeError("A photo could not be decoded. No edits were applied.")
            scene_notes = []
            if (not inbound_develop and meta["camera"] != "JPEG" and
                    (draft is not None or preset["id"] == "natural" or
                     (preset["id"] == "ey" and (meta.get("fallback") or not brain.version.startswith("personal-"))))):
                preserve = set(locks)
                if meta.get("fallback"):
                    preserve.update(SCENE_CONTROLS - meta["fallback"])
                    if personal:
                        preserve.update(personal["sliders"])
                anchored, scene_notes = refine(linear, anchored, meta, frame.get("faces"), preserve)
            guarded, notes = apply_guardrails(anchored, meta, preset)
            notes.extend(scene_notes)
            straighten = {"angle": 0.0, "confidence": 0.0, "apply": False}
            if linear is not None:
                if meta["camera"] == "JPEG":
                    fill = portrait_light(linear, frame.get("faces") or [], guarded)
                    for name, value in fill.items():
                        if name not in locks and value != guarded[name]:
                            guarded[name] = value
                            notes.append("portrait-fill-" + name)
                face_recovery = 0.
                if "Exposure2012" not in locks:
                    recovery = protect_highlights(linear, guarded, meta)
                    if personal and "Exposure2012" in personal["sliders"]:
                        face_recovery = protect_face_highlights(linear, guarded, meta, frame.get("faces"))
                    if recovery or face_recovery:
                        # Adobe-trained EV already includes highlight recovery.
                        # Avoid subtracting the native renderer's entire correction twice.
                        if personal and "Exposure2012" in personal["sliders"]:
                            recovery = min(recovery, .10)
                        if face_recovery > recovery:
                            recovery = face_recovery
                            notes.append("face-highlight-recovery")
                        guarded["Exposure2012"] -= recovery
                        notes.append("highlight-protection-Exposure2012")
                if personal and personal.get("finished_light") and not inbound_develop:
                    from .pipeline import portrait_feedback
                    changes = portrait_feedback(linear, guarded, meta, frame.get("faces"),
                                                personal["finished_light"])
                    for name, value in changes.items():
                        if name not in locks and not (name == "Exposure2012" and
                                                      value > guarded[name] and face_recovery):
                            guarded[name] = value
                            notes.append("portrait-meter-" + name)
                if "CropAngle" not in locks and not inbound_develop:
                    # A style model can learn typical edits, but cannot infer
                    # the direction of gravity from neighboring frames.
                    if not personal:
                        straighten = estimate_straighten(linear)
                    # Camera level and verified scene geometry take precedence
                    # over the profile. A credible level frame also vetoes tilt.
                    display = self._frame_display(frame) if (frame.get("preview_path")
                              and Path(frame["preview_path"]).is_file()) else None
                    camera_level = frame.get("camera_level")
                    evidence = (level_evidence(display, check_background=camera_level is None)
                                if display is not None else None)
                    if camera_level is not None and abs(camera_level) <= 5:
                        from .level import auto_camera_angle
                        evidence = (auto_camera_angle(camera_level, evidence), .8, "camera-level")
                    elif evidence is None and display is not None:
                        nearby = nearby_roll(frame, display)
                        if nearby is not None:
                            evidence = (nearby, .65, "matched-background")
                        elif (portrait_roll is not None and not straighten["apply"]
                              and not (personal and personal.get("confirmed_roll"))):
                            turn = portrait_roll.suggest(display, frame.get("focal"))
                            if turn is not None:
                                evidence = (turn, .6, "portrait-roll")
                    if evidence:
                        tilt, confidence, source = evidence
                        threshold = .1 if source == "measured-horizon" else STRAIGHTEN_DEADZONE
                        straighten = dict(angle=round(tilt, 2), apply=abs(tilt) >= threshold,
                                          confidence=confidence, lightroom_angle=True)
                        notes.append(source)
                    elif personal and personal.get("confirmed_roll"):
                        straighten = dict(angle=personal["confirmed_roll"], apply=True, lightroom_angle=True)
                        notes.append("confirmed-roll")
                if straighten["apply"]:
                    guarded["CropAngle"] = straighten["angle"]
                    notes.append("straighten")
            rows = slider_rows(guarded, row["anchor_values"], preset, row["band_clamped"], notes, locks)
            if shifts:
                for item in rows:
                    name = item["name"]
                    if name in shifts and name not in locks:
                        item["learned"] = round(shifts[name], 4)
            # Freeze the camera calibration with the frame. Re-rendering an old
            # edit must not depend on whichever profile is currently active.
            if preset["id"] == "ey" and rows and not inbound_develop:
                from .finish_color import freeze, frame_calibration
                manifest = getattr(brain, "manifest", {}) or {}
                calibration = frame_calibration(manifest, frame, meta["camera"])
                color = freeze(calibration, meta["camera"], guarded["Temperature"], meta["as_shot_temp"] or 5500)
                if color:
                    if personal and personal.get("finished_light") and frame.get("faces"):
                        from .finish_color import chroma_only
                        color = chroma_only(color, guarded["Temperature"], meta["as_shot_temp"] or 5500)
                    rows[0]["finish_color"] = color
            if rows and personal and look == 1.:
                rows[0]["personal_finish"] = personal["finish"]
                if frame.get("faces") and all(k not in locks and personal["sliders"].get(k, 0) < 0
                                              for k in ("Texture", "Clarity2012")):
                    rows[0]["portrait_detail"] = True
            self._keep_manual_sliders(frame["id"], rows)
            pre = frame.get("pre_sliders_json") or {}
            if isinstance(pre, str):
                pre = json.loads(pre)
            for name, value in pre.items():
                for item in rows:
                    if item["name"] == name:
                        item["value"] = float(value)
                        item["override"] = float(value)
                        item["source"] = "manual-before"
            self._overlay_inbound(frame, rows)
            apply_look_intensity(
                rows,
                look,
                as_shot_temp=float(frame.get("as_shot_temp") or 5500),
                as_shot_tint=float(frame.get("as_shot_tint") or 0),
            )
            if draft is not None:
                draft.adjust(rows, locks)
            if row.get("embedding_backend"):
                notes.append(f"embedding:{row['embedding_backend']}")
            prediction_id = _id("prd")
            recipe = self._recipe_for_edit(frame, straighten)
            before_path = after_path = None
            previous_local = None
            existing_pred = snapshot.get(frame["id"], {}).get("prediction")
            if existing_pred:
                previous_local = existing_pred.get("local") if isinstance(existing_pred.get("local"), dict) else existing_pred.get("local_json")
            if isinstance(previous_local, dict) and previous_local.get("auto_face"):
                previous_local = None
            if previous_local is None and preset["id"] in {"ey", "true-to-life-wedding"} and (
                _render_camera(frame) == "JPEG" and any(f.get("main") for f in frame.get("faces") or [])
            ):
                previous_local = dict(subject=0., background=0., skin=0., face_light=.78, auto_face=True, face_version=2)
            if linear is not None:
                as_shot = frame.get("as_shot_temp") or 5500
                as_tint = frame.get("as_shot_tint") or 0
                camera = _render_camera(frame)
                if calibrate_white and not inbound_develop and not personal:
                    previous_rows = (existing_pred or {}).get("sliders") or []
                    if not existing_pred or (previous_rows and sony_white.KEY in previous_rows[0]):
                        sony_white.freeze(frame, rows)
                before = apply_develop(linear, {"Exposure2012": 0, "Contrast2012": 0, "Temperature": as_shot, "Tint": as_tint}, as_shot, as_tint, camera=camera)
                if frame.get("blink_patch"):
                    linear = self._repair_linear(frame)
                from .portrait_color import linear_cast
                values = sony_white.render_values(frame["id"], rows)
                values.update(self._curve_token(frame["id"]) or {})
                after = apply_develop(linear_cast(linear, rows), values, as_shot, as_tint, camera=camera)
                after = self._apply_local(after, {"local": previous_local, "intensity": look, "sliders": rows}, frame)
                if draft is not None:
                    draft.stage(frame, prediction_id, rows, notes, recipe, before, apply_geometry(after, recipe))
                    continue
                before_path = self.root / "renders" / shoot_id / f"{frame['id']}-before.jpg"
                after_path = self._review_path(frame)
                if batch is not None:
                    before_path = batch.folder / before_path.name
                    after_path = batch.folder / after_path.name
                if frame.get("blink_patch"):
                    save_jpeg(after, after_path.with_name(after_path.stem + "-plain.jpg"))
                save_jpeg(before, before_path, quality=_review_quality(frame, before))
                self._save_review(frame, apply_geometry(after, recipe), after_path)
            if draft is not None:
                raise RuntimeError("A photo could not be decoded. No edits were applied.")
            values = (
                frame["id"], shoot_id, prediction_id, f"{preset['id']}@{preset['version']}", brain.version,
                json.dumps(rows), json.dumps(notes), json.dumps(recipe),
                str(before_path) if before_path else None, str(after_path) if after_path else None, _now(),
                json.dumps(previous_local) if isinstance(previous_local, dict) else previous_local,
                look,
            )
            if batch is not None:
                batch.rows.append(values)
            else:
                self.db.execute(INSERT + """
                   ON CONFLICT(frame_id) DO UPDATE SET
                     prediction_id=excluded.prediction_id, preset=excluded.preset, model_version=excluded.model_version,
                     sliders_json=excluded.sliders_json, guardrails_json=excluded.guardrails_json, crop_json=excluded.crop_json,
                     before_path=excluded.before_path, after_path=excluded.after_path, created_at=excluded.created_at,
                     local_json=excluded.local_json, intensity=excluded.intensity""", values)
                self._invalidate_preview_cache(frame["id"], shoot_id)
            written += 1
        if draft is not None:
            return {"frames": len(draft.rows)}
        if batch is not None:
            result = {"shoot_id": shoot_id, "frames": written, "preset": f"{preset['id']}@{preset['version']}",
                      "model": brain.version, "intensity": look}
            if not batch.publish(self, shoot_id, job_id, frames, result, None if partial else preset):
                return {"cancelled": True, "shoot_id": shoot_id}
            # These derived caches and statistics are not part of publication.
            # An unavailable cache must not turn a durable edit into a failed job.
            try:
                for frame in frames:
                    self._invalidate_preview_cache(frame["id"], shoot_id)
                self._stamp_preset_use(preset, shoot_id)
                score = self.consistency(shoot_id)["consistency_score"]
                self.db.execute("UPDATE shoots SET consistency_score=? WHERE id=?", (score, shoot_id))
                result["consistency_score"] = score
            except (OSError, sqlite3.Error) as exc:
                result["maintenance_pending"] = True
                try:
                    self.log(f"Edits saved. Preview or consistency refresh failed: {exc}")
                except OSError:
                    pass
            return result
        if partial:
            self._advance(shoot_id, "edited")
        else:
            self.db.execute(
                "UPDATE shoots SET preset_id=?, preset_version=?, status=? WHERE id=?",
                (preset["id"], preset["version"], self._next_status(shoot_id, "edited"), shoot_id),
            )
        self._stamp_preset_use(preset, shoot_id)
        score = self.consistency(shoot_id)["consistency_score"]
        self.db.execute("UPDATE shoots SET consistency_score=? WHERE id=?", (score, shoot_id))
        return {"shoot_id": shoot_id, "frames": written, "preset": f"{preset['id']}@{preset['version']}", "model": brain.version, "consistency_score": score, "intensity": look}

    # Limit new working files without evicting existing offline edits.
    working_limit = 2 * 1024**3

    def _linear(self, frame: dict, *, cache_only: bool = False):
        folder = self.root / "linear"
        raw = folder / f"{frame['id']}-sat15360-orient-rgbcam-f32.npy"
        source = Path(frame["path"])
        jpeg = source.suffix.lower() in JPEG_SUFFIXES
        if source.suffix.lower() in (".arw", ".sr2"):
            # Rebuild old Sony color data when the original is available.
            # Preserve the previous cache for disconnected drives.
            corrected = folder / f"{frame['id']}-white2-sat15360-orient-rgbcam-f32.npy"
            if corrected.is_file() or (not cache_only and not frame.get("preview_only")
                                       and source.is_file()):
                raw = corrected
        cache = folder / f"{frame['id']}-srgb-u8.npy" if jpeg else raw
        with self._preview_lock:
            # Older versions stored expanded float arrays even for JPEGs.
            for path in ((cache, raw) if jpeg else (raw,)):
                if not path.is_file():
                    continue
                try:
                    image = np.load(path, allow_pickle=False)
                    if image.ndim == 3 and image.shape[2] == 3:
                        if path == raw and image.dtype == np.float32:
                            return image
                        if path != raw and image.dtype == np.uint8:
                            return jpeg_linear(image)
                except (ValueError, EOFError, OSError):
                    pass
            if cache_only or frame.get("preview_only"):
                return None
            try:
                if jpeg:
                    pixels = jpeg_display_pixels(Path(frame["path"]), long_side=1400)
                    linear = jpeg_linear(pixels)
                else:
                    linear = normalize_raf(render_linear(frame["path"], long_side=1400), frame.get("raf_ev"))
                    pixels = linear.astype(np.float32, copy=False)
            except Exception as exc:
                self.log(f"render failed {frame['filename']}: {exc}")
                return None
            tmp = cache.with_name(f".{cache.name}.{uuid.uuid4().hex}.partial.npy")
            try:
                if self._working_bytes is None:
                    self._working_bytes = self.cache_bytes(("linear",))
                if (self._working_bytes + pixels.nbytes + 256 > self.working_limit
                        or shutil.disk_usage(self.root).free < 8 * 1024**3 + pixels.nbytes):
                    return linear
                folder.mkdir(parents=True, exist_ok=True)
                np.save(tmp, pixels)
                size = tmp.stat().st_size
                tmp.replace(cache)
                self._working_bytes += size
            except OSError:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            return linear

    def _locks(self, shoot_id: str) -> dict:
        row = self.db.query_one("SELECT locks_json FROM constraints WHERE shoot_id=?", (shoot_id,))
        if not row or not row.get("locks_json"):
            return {}
        return json.loads(row["locks_json"])

    def _stamp_preset_use(self, preset: dict, shoot_id: str) -> None:
        used = list(preset.get("used_on_shoots") or [])
        if shoot_id not in used:
            used.append(shoot_id)
            preset["used_on_shoots"] = used
            self.presets.save(preset)

    def _advance(self, shoot_id: str, status: str) -> None:
        self.db.execute("UPDATE shoots SET status=? WHERE id=?", (self._next_status(shoot_id, status), shoot_id))

    def _next_status(self, shoot_id: str, desired: str) -> str:
        current = (self.get_shoot(shoot_id) or {}).get("status") or "ingested"
        if STATUSES.index(desired) >= STATUSES.index(current):
            return desired
        return current

    def prediction(self, frame_id: str) -> dict | None:
        row = self.db.query_one("SELECT * FROM predictions WHERE frame_id=?", (frame_id,))
        if not row:
            return None
        for key in ("sliders_json", "guardrails_json", "crop_json", "local_json"):
            if row.get(key):
                try:
                    row[key.replace("_json", "")] = json.loads(row[key]) if isinstance(row[key], str) else row[key]
                except json.JSONDecodeError:
                    row[key.replace("_json", "")] = None
        row["sliders"] = row.get("sliders") or []
        if row.get("intensity") is None:
            row["intensity"] = 1.0
        return row

    def _keep_manual_sliders(self, frame_id: str, rows: list[dict]) -> None:
        """A re-run refreshes the AI prediction and keeps the photographer's values."""
        existing = self.prediction(frame_id)
        if not existing:
            return
        previous = {item["name"]: item for item in existing.get("sliders") or []}
        for row in rows:
            old = previous.get(row["name"])
            if not old or row.get("locked"):
                continue
            source = str(old.get("source") or "")
            if source not in _KEEP_SOURCES and not source.startswith("manual"):
                continue
            row["value"] = old.get("value", row["value"])
            row["override"] = old.get("override")
            row["source"] = source
            row["clamped"] = bool(old.get("clamped"))

    def _restore_predictions(self, snapshot: dict) -> None:
        for frame_id, saved in snapshot.items():
            pred = saved.get("prediction")
            if not pred:
                self.db.execute("DELETE FROM predictions WHERE frame_id=?", (frame_id,))
                continue
            self.db.execute(
                """UPDATE predictions SET prediction_id=?, preset=?, model_version=?, sliders_json=?, guardrails_json=?, crop_json=?, before_path=?, after_path=?
                   WHERE frame_id=?""",
                (
                    pred.get("prediction_id"),
                    pred.get("preset"),
                    pred.get("model_version"),
                    json.dumps(pred.get("sliders") or []),
                    json.dumps(pred.get("guardrails") or []),
                    json.dumps(pred.get("crop") or {}),
                    pred.get("before_path"),
                    pred.get("after_path"),
                    frame_id,
                ),
            )

    def predictions_for(self, shoot_id: str) -> dict[str, dict]:
        rows = self.db.query("SELECT * FROM predictions WHERE shoot_id=?", (shoot_id,))
        out = {}
        for row in rows:
            row["sliders"] = json.loads(row["sliders_json"]) if row.get("sliders_json") else []
            row["guardrails"] = json.loads(row["guardrails_json"]) if row.get("guardrails_json") else []
            if row.get("crop_json"):
                try:
                    row["crop"] = json.loads(row["crop_json"]) if isinstance(row["crop_json"], str) else row["crop_json"]
                except json.JSONDecodeError:
                    row["crop"] = None
            if row.get("local_json"):
                try:
                    row["local"] = json.loads(row["local_json"]) if isinstance(row["local_json"], str) else row["local_json"]
                except json.JSONDecodeError:
                    row["local"] = None
            out[row["frame_id"]] = row
        return out

    def consistency(self, shoot_id: str) -> dict:
        shoot = self.get_shoot(shoot_id)
        if not shoot:
            raise KeyError(shoot_id)
        preset = self.presets.get(shoot.get("preset_id") or "ey", shoot.get("preset_version"))
        report = measure(self.list_frames(shoot_id, include_embeddings=False), self.predictions_for(shoot_id), preset or {})
        report["can_undo"] = bool(self._lighting_undo.get(shoot_id))
        return report

    def _lighting_members(self, shoot_id: str, group_id: str) -> list[dict]:
        frames = self.list_frames(shoot_id)
        members = [
            frame
            for frame in frames
            if str(frame.get("group_id") or frame.get("scene_id") or "ungrouped") == str(group_id)
        ]
        if not members:
            raise KeyError(group_id)
        return members

    def _snapshot_lighting(self, shoot_id: str, frame_ids: list[str]) -> None:
        snap = []
        for frame_id in frame_ids:
            pred = self.prediction(frame_id)
            if not pred:
                continue
            values = {row["name"]: row["value"] for row in pred.get("sliders") or []}
            snap.append({"frame_id": frame_id, "values": values})
        stack = self._lighting_undo.setdefault(shoot_id, [])
        stack.append(snap)
        if len(stack) > 12:
            del stack[0]

    def _save_lighting_rows(self, frame_id: str, rows: list[dict], old_rows: list[dict]) -> None:
        # One preview for all three controls. Never leave a changed recipe behind
        # if the source went offline between the comparison and the match.
        sql = "UPDATE predictions SET sliders_json=? WHERE frame_id=?"
        self.db.execute(sql, (json.dumps(rows), frame_id))
        try:
            if not self._rerender(frame_id):
                raise RuntimeError("Reconnect the source to update this photo.")
        except Exception:
            self.db.execute(sql, (json.dumps(old_rows), frame_id))
            raise

    def _match_one(self, shoot_id: str, target_id: str, source_id: str) -> None:
        with self._preview_lock:
            source, target = self.prediction(source_id), self.prediction(target_id)
            if not source or not target:
                raise RuntimeError("Edit both photos before matching.")
            names = {"Exposure2012", "Temperature", "Tint"}
            values = {r["name"]: r["value"] for r in source["sliders"] if r["name"] in names}
            previous = {r["name"]: r for r in target["sliders"] if r["name"] in names}
            if values.keys() != names or previous.keys() != names:
                raise RuntimeError("Both photos need exposure and white balance settings.")
            if any(row.get("locked") for row in previous.values()):
                raise RuntimeError("Unlock exposure and white balance on the comparison photo first.")
            rows = [dict(row) for row in target["sliders"]]
            for row in rows:
                if row["name"] in names:
                    value = values[row["name"]]
                    row.update(value=value, override=value, source="sync",
                               clamped=not row["band_lo"] <= value <= row["band_hi"])
            self._save_lighting_rows(target_id, rows, target["sliders"])
            stack = self._lighting_undo.setdefault(shoot_id, [])
            stack.append([{"frame_id": target_id, "previous": previous,
                           "matched": {r["name"]: r for r in rows if r["name"] in names}}])
            del stack[:-12]

    def match_lighting_group(self, shoot_id: str, group_id: str, reference_id: str | None = None,
                             target_id: str | None = None) -> dict:
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        members = self._lighting_members(shoot_id, group_id)
        ids = [frame["id"] for frame in members]
        if reference_id is not None and reference_id not in ids:
            raise KeyError(reference_id)
        if target_id is not None:
            if target_id not in ids or not reference_id or target_id == reference_id:
                raise RuntimeError("Choose two different photos in this group.")
            self._match_one(shoot_id, target_id, reference_id)
            return {"shoot_id": shoot_id, "group_id": group_id, "reference_id": reference_id,
                    "applied": [target_id], "count": 1}
        source_id = reference_id or ids[0]
        source = self.prediction(source_id)
        if not source:
            raise RuntimeError("Run edit first. Matching reads that group's sliders.")
        names = ["Exposure2012", "Temperature", "Tint"]
        values = {row["name"]: row["value"] for row in source["sliders"] if row["name"] in names}
        targets = [frame["id"] for frame in members if frame["id"] != source_id]
        self._snapshot_lighting(shoot_id, [frame["id"] for frame in members])
        applied = []
        for frame_id in targets:
            pred = self.prediction(frame_id)
            if not pred:
                continue
            for name, value in values.items():
                try:
                    self.override(frame_id, name, float(value), scope="frame")
                except (ValueError, RuntimeError, KeyError):
                    continue
            applied.append(frame_id)
        return {"shoot_id": shoot_id, "group_id": group_id, "reference_id": source_id, "applied": applied, "count": len(applied)}

    def smooth_lighting_group(self, shoot_id: str, group_id: str, exposure: float = 0.55, white_balance: float = 0.55) -> dict:
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        members = self._lighting_members(shoot_id, group_id)
        if len(members) < 2:
            return {"shoot_id": shoot_id, "group_id": group_id, "applied": [], "count": 0}
        frames = []
        adjusted = []
        for frame in members:
            pred = self.prediction(frame["id"])
            if not pred:
                continue
            frames.append(frame)
            anchored = {row["name"]: row["value"] for row in pred["sliders"]}
            adjusted.append({"anchored": dict(anchored)})
        # Each slider has its own strength below. Avoid blending twice.
        sequence_smooth(frames, adjusted, blend=1.0)
        self._snapshot_lighting(shoot_id, [frame["id"] for frame in frames])
        applied = []
        exp_w = min(1.0, max(0.0, float(exposure)))
        wb_w = min(1.0, max(0.0, float(white_balance)))
        for frame, row in zip(frames, adjusted):
            pred = self.prediction(frame["id"])
            if not pred:
                continue
            current = {item["name"]: item["value"] for item in pred["sliders"]}
            target = row.get("anchored") or {}
            if exp_w and "Exposure2012" in target and "Exposure2012" in current:
                nxt = (1.0 - exp_w) * float(current["Exposure2012"]) + exp_w * float(target["Exposure2012"])
                try:
                    self.override(frame["id"], "Exposure2012", nxt, scope="frame")
                except (ValueError, RuntimeError, KeyError):
                    pass
            for name in ("Temperature", "Tint"):
                if wb_w and name in target and name in current:
                    nxt = (1.0 - wb_w) * float(current[name]) + wb_w * float(target[name])
                    try:
                        self.override(frame["id"], name, nxt, scope="frame")
                    except (ValueError, RuntimeError, KeyError):
                        pass
            applied.append(frame["id"])
        return {"shoot_id": shoot_id, "group_id": group_id, "applied": applied, "count": len(applied)}

    def undo_lighting_group(self, shoot_id: str) -> dict:
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        stack = self._lighting_undo.get(shoot_id) or []
        if not stack:
            return {"shoot_id": shoot_id, "restored": 0}
        with self._preview_lock:
            if not stack:
                return {"shoot_id": shoot_id, "restored": 0}
            if stack[-1] and "matched" in stack[-1][0]:
                item = stack[-1][0]
                frame_id = item["frame_id"]
                pred = self.prediction(frame_id) or {}
                rows = pred.get("sliders") or []
                if {r["name"]: r for r in rows if r["name"] in item["matched"]} != item["matched"]:
                    raise RuntimeError("Lighting has changed since matching. Your newer settings are safe.")
                original = [item["previous"].get(r["name"], r) for r in rows]
                self._save_lighting_rows(frame_id, original, rows)
                stack.pop()
                return {"shoot_id": shoot_id, "restored": 1, "can_undo": bool(stack)}
            snap = stack.pop()
        restored = 0
        for item in snap:
            frame_id = item["frame_id"]
            for name, value in (item.get("values") or {}).items():
                if name not in {"Exposure2012", "Temperature", "Tint"}:
                    continue
                try:
                    self.override(frame_id, name, float(value), scope="frame")
                    restored += 1
                except (ValueError, RuntimeError, KeyError):
                    continue
        return {"shoot_id": shoot_id, "restored": restored, "can_undo": bool(stack)}

    def personal_style_status(self) -> dict:
        from aos_engine import profile_store
        from aos_engine.brains import _manifest_of, shipped_brain_dir
        from aos_engine.personal_style import MIN_FRAMES
        from aos_engine.favorites import count
        from .learning import status as learning_status

        with self._profile_lock:
            state = profile_store.read(self.root)
            def details(key):
                slot = state[key]
                return (_manifest_of(self.root / "models" / slot) or {}) if slot else {}
            latest = details("personal")
            previous = details("previous")
            source = state["source"]
            active = source if source in ("personal", "previous") and details(source) else "shipped"
        return {
            "active": active,
            "shipped_version": (_manifest_of(shipped_brain_dir()) or {}).get("version"),
            "personal_ready": bool(latest),
            "personal_version": latest.get("version"),
            "previous": {"rows": previous.get("rows_used_for_sliders"),
                         "validation": previous.get("validation"),
                         "version": previous.get("version")} if previous else None,
            "min_frames": MIN_FRAMES,
            "favorites": count(self.db),
            "learning": learning_status(self.db, (previous if active == "previous" else latest).get("version")),
            "xmp_required": True,  # folder training
            "catalog_training": True,
            "validation": latest.get("validation"),
            "finished_pairs": sum(m["pairs"] for m in latest.get("finish_color", {}).values()),
            "training_source": latest.get("data_source"),
            "skipped": latest.get("skipped", 0),
            "trained_rows": latest.get("rows_used_for_sliders"),
            "local_only": True,
            "note": "Train locally from a closed Lightroom catalog, favorite edits, or RAWs with matching XMP files or Lightroom JPEGs.",
        }

    def train_personal_style(self, folder: str, job_id: str | None = None, *, revision=None, holdout=None, favorites=False, finished=False) -> dict:
        from aos_engine.personal_style import train_personal

        path = Path(folder or "")
        if not favorites and not revision and not path.is_dir():
            raise RuntimeError("Choose a folder of raw files with Lightroom .xmp sidecars.")
        def progress(value, message):
            if job_id:
                if self.is_cancelled(job_id):
                    raise RuntimeError("Training cancelled.")
                self.update_job(job_id, progress=value, step="train", message=message)
        progress(.05, "Reading favorite edits" if favorites else "Checking catalog edits" if revision else "Checking final edits" if finished else "Checking RAW and XMP pairs")
        if not self._training_lock.acquire(blocking=False):
            raise RuntimeError("Profile training is already in progress.")
        try:
            from aos_engine import profile_store
            from uuid import uuid4

            state = profile_store.read(self.root)
            slot = next(s for s in profile_store.SLOTS if s not in (state["personal"], state["previous"]))
            target = self.root / "models" / slot
            from aos_engine.favorites import training_rows
            manifest = train_personal(path, target, finished=finished, favorite_rows=training_rows(self.db) if favorites else None, revision=revision, holdout=holdout,
                                      progress=progress, version="personal-" + uuid4().hex[:12])
            Brain(self.root, verified_dir=target)
            progress(.95, "Saving verified profile")
            with self._profile_lock:
                pinned = state["source"] == "previous"
                keep = state["previous"] if pinned else state["personal"]
                if not keep or not (target.parent / keep / "manifest.json").is_file():
                    keep = None
                source = "previous" if keep and state["source"] in ("personal", "previous") else state["source"]
                profile_store.save(self.root, {"source": source, "personal": slot, "previous": keep})
        finally:
            self._training_lock.release()
        return {"status": "trained", "rows": manifest.get("rows_used_for_sliders"), "version": manifest.get("version"), "local_only": True}

    def activate_personal_style(self, source: str) -> dict:
        from aos_engine import profile_store

        if source not in ("personal", "previous", "shipped"):
            raise RuntimeError("Choose a saved profile.")
        if not self._training_lock.acquire(blocking=False):
            raise RuntimeError("Wait for profile training to finish.")
        try:
            with self._profile_lock:
                state = profile_store.read(self.root)
                candidate = None
                if source != "shipped":
                    if not state[source]:
                        raise RuntimeError("Train a personal profile before switching to it.")
                    try:
                        candidate = Brain(self.root, verified_dir=self.root / "models" / state[source])
                    except Exception as exc:
                        raise RuntimeError("Could not load this profile. Your current profile is unchanged.") from exc
                profile_store.save(self.root, {**state, "source": source})
                self._brain = candidate
                return self.personal_style_status()
        finally:
            self._training_lock.release()

    def override(self, frame_id: str, slider: str, value: float, scope: str = "frame",
                 phase: str = "after", frame_ids: list[str] | None = None, *,
                 individual=False, shoot_id: str | None = None, defer_preview=False) -> dict:
        with self._preview_lock:
            return self._override_locked(frame_id, slider, value, scope, phase, frame_ids, individual, shoot_id, defer_preview)

    def _override_locked(self, frame_id, slider, value, scope, phase, frame_ids, individual, shoot_id, defer_preview) -> dict:
        if not isinstance(frame_id, str) or not isinstance(slider, str):
            raise ValueError("Choose a photo and a slider.")
        if scope not in ("frame", "scene", "selection") or phase not in ("before", "after"):
            raise ValueError("Unknown adjustment scope.")
        if scope == "selection":
            if (not isinstance(frame_ids, list) or frame_id not in frame_ids
                    or not all(isinstance(fid, str) and fid for fid in frame_ids)
                    or len(set(frame_ids)) != len(frame_ids)):
                raise ValueError("Review the selected photos before applying this adjustment.")
        elif frame_ids is not None:
            raise ValueError("Choose a selection or a single adjustment scope.")
        frame = self.get_frame(frame_id)
        if not frame or (shoot_id is not None and frame["shoot_id"] != shoot_id):
            raise KeyError(frame_id)
        sid = frame["shoot_id"]
        try:
            value = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError("Slider value must be a finite number.") from exc
        if value != value or value in {float("inf"), float("-inf")}:
            raise ValueError("Slider value must be a finite number.")
        if slider in RANGES:
            lo, hi = RANGES[slider]
            value = min(max(value, float(lo)), float(hi))
        if phase == "before":
            if scope != "frame":
                raise ValueError("Adjust one photo before editing.")
            return self.set_pre_slider(frame_id, slider, value, shoot_id=sid)

        # Validate membership and publish every slider and its history together.
        # Keep RAW decoding and file I/O outside the database transaction.
        changed = []
        with self.db.transaction() as conn:
            anchor = conn.execute("SELECT scene_id FROM frames WHERE id=? AND shoot_id=?",
                                  (frame_id, sid)).fetchone()
            if not anchor:
                raise KeyError(frame_id)
            if scope == "scene":
                if not anchor[0] or anchor[0] != frame.get("scene_id"):
                    raise ValueError("Choose a photo in a current scene.")
                targets = [r[0] for r in conn.execute(
                    "SELECT id FROM frames WHERE shoot_id=? AND scene_id=? ORDER BY sort_index,filename,id",
                    (sid, anchor[0]))]
            else:
                targets = frame_ids if scope == "selection" else [frame_id]
            for target in targets:
                record = conn.execute(
                    """SELECT p.sliders_json FROM frames f JOIN predictions p
                       ON f.id=p.frame_id AND f.shoot_id=p.shoot_id WHERE f.id=? AND f.shoot_id=?""",
                    (target, sid)).fetchone()
                if not record:
                    if scope == "scene" and target != frame_id:
                        continue
                    raise ValueError("A selected photo is unavailable or has no edit.")
                rows = json.loads(record[0])
                row = next((r for r in rows if r["name"] == slider), None)
                if not row or row.get("locked"):
                    continue
                previous = row["value"]
                row.update(override=value, value=value,
                           source="manual-after" if scope == "frame" else "manual-after-scene",
                           clamped=not row["band_lo"] <= value <= row["band_hi"])
                row.pop("individual_value", None)
                if individual and scope == "frame":
                    row["individual_value"] = value
                conn.execute("UPDATE predictions SET sliders_json=?,after_path=NULL WHERE frame_id=? AND shoot_id=?",
                             (json.dumps(rows), target, sid))
                conn.execute(
                    "INSERT INTO overrides (frame_id, shoot_id, slider, value, previous, scope, created_at) VALUES (?,?,?,?,?,?,?)",
                    (target, sid, slider, value, previous, scope, _now()))
                changed.append(target)
            if not changed:
                raise ValueError("That slider is locked on this photo.")
        # Defer only replaceable pixels. If the next key fails or Studio quits,
        # NULL after_path forces review_prediction to rebuild from this commit.
        if defer_preview and individual and scope == "frame" and shoot_id is not None:
            return self.prediction(frame_id)
        # Desktop slider writes only. Start after commit so the worker reads
        # the saved packet, and never wait for Adobe under the preview lock.
        ahead = getattr(self, "review_ahead", None)
        if ahead is not None and individual and scope == "frame" and shoot_id is not None:
            try:
                ahead.saved(sid, frame_id)
            except RuntimeError as exc:
                self.log(f"Saved proof deferred: {type(exc).__name__}")
        for target in changed:
            try:
                self._rerender(target)
            except (OSError, ValueError, RuntimeError) as exc:
                # A saved edit with no derivative is refreshed by review_prediction.
                self.log(f"Slider preview deferred: {type(exc).__name__}")
        return self.prediction(frame_id)

    def _store_inbound(self, frame_id: str, parsed: dict) -> None:
        if parsed.get("curves"):
            try:
                from aos_photo.routes_pro import save_curves

                save_curves(self, frame_id, parsed["curves"])
            except Exception:
                pass
        fields = ["inbound_json=?"]
        args: list = [json.dumps(parsed)]
        if parsed.get("rating") is not None:
            fields.append("rating=?")
            args.append(int(parsed["rating"]))
        if parsed.get("label"):
            fields.append("label=?")
            args.append(str(parsed["label"]))
        if parsed.get("pick") is not None:
            fields.append("pick=?")
            args.append(int(parsed["pick"]))
        args.append(frame_id)
        self.db.execute(f"UPDATE frames SET {', '.join(fields)} WHERE id=?", tuple(args))

    def _inbound_count(self, shoot_id: str) -> int:
        row = self.db.query_one("SELECT COUNT(*) AS n FROM frames WHERE shoot_id=? AND inbound_json IS NOT NULL", (shoot_id,))
        return int((row or {}).get("n") or 0)

    def _overlay_inbound(self, frame: dict, rows: list[dict]) -> None:
        inbound = frame.get("inbound_json") or {}
        if isinstance(inbound, str):
            try:
                inbound = json.loads(inbound)
            except json.JSONDecodeError:
                return
        sliders = (inbound or {}).get("sliders") or {}
        if rows:
            rows[0].pop("native_finish", None)
            if (inbound or {}).get("native_finish") and not any(item.get("locked") for item in rows):
                rows[0]["native_finish"] = inbound["native_finish"]
        for item in rows:
            if item["name"] not in sliders or item.get("locked"):
                continue
            value = float(sliders[item["name"]])
            if item["name"] == "Exposure2012":
                value = round(value, 2)
            elif item["name"] != "Temperature":
                value = round(value)
            item["value"] = value
            item["override"] = value
            item["source"] = "xmp"

    def _recipe_for_edit(self, frame: dict, straighten: dict) -> dict:
        existing = self.prediction(frame["id"])
        if existing and isinstance(existing.get("crop"), dict) and existing["crop"].get("user"):
            return normalize_recipe(existing["crop"])
        inbound = frame.get("inbound_json") or {}
        if isinstance(inbound, str):
            try:
                inbound = json.loads(inbound)
            except json.JSONDecodeError:
                inbound = {}
        recipe = normalize_recipe((inbound or {}).get("recipe"))
        if recipe.get("user"):
            return recipe
        if straighten.get("apply"):
            recipe["angle"] = float(straighten.get("angle") or 0)
            recipe["lightroom_angle"] = bool(straighten.get("lightroom_angle"))
            constrain_level(recipe)
        return normalize_recipe(recipe)

    def set_geometry(self, frame_id: str, body: dict) -> dict:
        """Replace crop, straighten, flips, and heal spots. The raw is not touched."""
        frame = self.get_frame(frame_id)
        pred = self.prediction(frame_id)
        if not frame or not pred:
            raise KeyError(frame_id)
        current = normalize_recipe(pred.get("crop") if isinstance(pred.get("crop"), dict) else None)
        previous_angle = current["angle"]
        for key in ("aspect", "portrait", "angle", "rotation", "flip_h", "flip_v", "crop", "spots"):
            if key in body:
                current[key] = body[key]
        current["user"] = True
        if current["angle"] != previous_angle and not current["crop"] and not current["spots"]:
            constrain_level(current)
        recipe = normalize_recipe(current)
        self.db.execute("UPDATE predictions SET crop_json=? WHERE frame_id=?", (json.dumps(recipe), frame_id))
        self._rerender(frame_id)
        updated = self.prediction(frame_id) or {}
        updated["crop"] = recipe
        return updated

    def _save_review(self, frame, image, path):
        # Active color grades produce a separate array. Match print sampling
        # for those proofs while keeping ordinary review caches compact.
        graded = self._grade(frame, image, review=True)
        save_jpeg(graded, path, quality=_review_quality(frame, graded) if graded is image else 95)

    def _apply_local(self, image, pred: dict | None, frame=None):
        rows = (pred or {}).get("sliders")
        if rows and rows[0].get("native_finish") and any(r.get("source") == "xmp" for r in rows):
            native = rows[0]["native_finish"]
            if native.get("optics"):
                from .camera_finish import apply as apply_optics
                image = apply_optics(image, native["optics"])
            if native.get("light_brushes"):
                from .portrait_brush import apply as apply_brushes
                image = apply_brushes(image, native["light_brushes"], native.get("skin_response"))
            if native.get("finish_color"):
                from .finish_color import apply
                image = apply(image, native["finish_color"], 1.)
            if frame and native.get("portrait_detail"):
                from .local_masks import portrait_detail
                values = {r["name"]: r["value"] for r in rows if r.get("source") == "xmp"}
                image = portrait_detail(image, frame.get("faces"), values.get("Texture", 0),
                                        values.get("Clarity2012", 0))
            if native.get("face_radials"):
                from .subject_finish import apply_masks
                image = apply_masks(image, native["face_radials"])
            if native.get("regions"):
                from .region_profile import apply as apply_regions
                from .portrait_regions import preview_regions
                boxes = [f["bbox"] for f in (frame or {}).get("faces") or [] if f.get("bbox")]
                if not boxes and (frame or {}).get("preview_path"):
                    from .faces import load_preview_faces
                    boxes = [f["bbox"] for f in load_preview_faces(frame["preview_path"])[1]]
                _, fields = preview_regions(image, boxes)
                image = apply_regions(image, fields, native["regions"])
            if native.get("radial"):
                from .portrait_lens import apply as apply_lens
                image = apply_lens(image, native["radial"])
        if (rows and rows[0].get("finish_color") and rows[0].get("source") != "raw"
                and not any(row.get("source") == "xmp" for row in rows)):
            from .finish_color import apply
            image = apply(image, rows[0]["finish_color"], parse_intensity(pred.get("intensity", 1.)))
        if (rows and frame and rows[0].get("portrait_detail")
                and not any(row.get("source") in ("raw", "xmp") for row in rows)):
            from .local_masks import portrait_detail
            values = {row["name"]: row["value"] for row in rows
                      if row.get("override") is None and row["name"] in ("Texture", "Clarity2012")}
            image = portrait_detail(image, frame.get("faces"), values.get("Texture", 0),
                                    values.get("Clarity2012", 0))
        local = None
        if isinstance(pred, dict):
            local = pred.get("local") if isinstance(pred.get("local"), dict) else None
            if local is None and pred.get("local_json"):
                try:
                    local = json.loads(pred["local_json"]) if isinstance(pred["local_json"], str) else pred["local_json"]
                except (TypeError, json.JSONDecodeError):
                    local = None
        if not local or not isinstance(local, dict) or not local.get("enabled", True):
            return image
        # An XMP-only decision must never opt the picture into default masks.
        if local.keys() == {"studio_camera_balance_v1"}:
            return image
        settings = normalize_local(local)
        strength = settings["face_light"]
        if local.get("auto_face"):
            strength *= parse_intensity(pred.get("intensity", 1.))
        if strength and frame:
            image = balance_faces(image, frame.get("faces") or [], strength, version=local.get("face_version", 1))
        if any(settings[k] for k in ("subject", "background", "skin")):
            image = apply_local_adjustments(image, settings)
        if "studio_face_fill_v1" in local:
            from .studio_face_fill import render
            image = render(image, local)
        return image

    def _frame_display(self, frame: dict, *, edited: bool = False) -> np.ndarray:
        """Display-referred RGB for straighten, crop, match, and masks."""
        if edited:
            pred = self.review_prediction(frame["id"])
            path = (pred or {}).get("after_path")
            if path and Path(path).is_file():
                from aos_engine.raw_decode import load_display_image

                return np.asarray(load_display_image(Path(path)).convert("RGB"))
        preview = frame.get("preview_path")
        if preview and Path(preview).is_file():
            from aos_engine.raw_decode import load_display_image

            return np.asarray(load_display_image(Path(preview)).convert("RGB"))
        linear = self._linear(frame)
        if linear is None:
            raise RuntimeError("That frame has no preview to measure.")
        developed = apply_develop(
            linear,
            {
                "Exposure2012": 0,
                "Temperature": frame.get("as_shot_temp") or 5500,
                "Tint": frame.get("as_shot_tint") or 0,
            },
            frame.get("as_shot_temp") or 5500,
            frame.get("as_shot_tint") or 0,
            camera=_render_camera(frame),
        )
        return linear_to_uint8(developed)

    def _ensure_prediction(self, frame: dict) -> dict:
        pred = self.prediction(frame["id"])
        if pred:
            return pred
        recipe = empty_recipe()
        self.db.execute(
            """INSERT INTO predictions (frame_id, shoot_id, prediction_id, preset, model_version, sliders_json, guardrails_json, crop_json, created_at, intensity)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (frame["id"], frame["shoot_id"], _id("prd"), "geometry", "local", "[]", "[]", json.dumps(recipe), _now(), 1.0),
        )
        return self.prediction(frame["id"]) or {"sliders": [], "crop": recipe}

    def _frame_in_shoot(self, shoot_id: str, frame_id: str) -> dict:
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        frame = self.get_frame(frame_id)
        if not frame or frame.get("shoot_id") != shoot_id:
            raise KeyError(frame_id)
        return frame

    def auto_straighten(self, shoot_id: str, frame_id: str) -> dict:
        frame = self._frame_in_shoot(shoot_id, frame_id)
        measured = detect_straighten(self._frame_display(frame), camera_level=frame.get("camera_level"))
        pred = self._ensure_prediction(frame)
        recipe = recipe_with_straighten(pred.get("crop") if isinstance(pred.get("crop"), dict) else None, measured)
        if measured.get("apply"):
            self.db.execute("UPDATE predictions SET crop_json=? WHERE frame_id=?", (json.dumps(recipe), frame_id))
            self._rerender(frame_id)
        saved = self.prediction(frame_id) or {}
        return {
            "frame_id": frame_id,
            "shoot_id": shoot_id,
            "angle": measured["angle"],
            "confidence": measured["confidence"],
            "apply": measured["apply"],
            "tilt": measured.get("tilt"),
            "crop": saved.get("crop") or recipe,
        }

    def auto_straighten_shoot(self, shoot_id: str, frame_ids: list[str] | None = None) -> dict:
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        wanted = set(frame_ids) if frame_ids else None
        results = []
        for frame in self.list_frames(shoot_id):
            if wanted is not None and frame["id"] not in wanted:
                continue
            results.append(self.auto_straighten(shoot_id, frame["id"]))
        return {"shoot_id": shoot_id, "frames": results, "count": len(results)}

    def smart_crop_frame(self, shoot_id: str, frame_id: str, preset: str = "rule-of-thirds") -> dict:
        frame = self._frame_in_shoot(shoot_id, frame_id)
        image = self._frame_display(frame)
        cropped = smart_crop(image, preset=preset)
        pred = self._ensure_prediction(frame)
        recipe = recipe_with_crop(pred.get("crop") if isinstance(pred.get("crop"), dict) else None, cropped)
        self.db.execute("UPDATE predictions SET crop_json=? WHERE frame_id=?", (json.dumps(recipe), frame_id))
        self._rerender(frame_id)
        return {
            "frame_id": frame_id,
            "shoot_id": shoot_id,
            "preset": cropped["preset"],
            "crop": recipe.get("crop"),
            "faces": cropped["faces"],
            "heads_kept": cropped["heads_kept"],
            "recipe": recipe,
        }

    def smart_crop_shoot(self, shoot_id: str, preset: str = "rule-of-thirds", frame_ids: list[str] | None = None) -> dict:
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        wanted = set(frame_ids) if frame_ids else None
        results = []
        for frame in self.list_frames(shoot_id):
            if wanted is not None and frame["id"] not in wanted:
                continue
            results.append(self.smart_crop_frame(shoot_id, frame["id"], preset=preset))
        return {"shoot_id": shoot_id, "preset": preset, "frames": results, "count": len(results)}

    def set_intensity(self, shoot_id: str, intensity: float, frame_ids: list[str] | None = None) -> dict:
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        look = parse_intensity(intensity)
        wanted = set(frame_ids) if frame_ids else None
        updated = []
        for frame in self.list_frames(shoot_id):
            if wanted is not None and frame["id"] not in wanted:
                continue
            pred = self.prediction(frame["id"])
            if not pred:
                continue
            apply_intensity_rows(
                pred["sliders"],
                look,
                as_shot_temp=float(frame.get("as_shot_temp") or 5500),
                as_shot_tint=float(frame.get("as_shot_tint") or 0),
            )
            self.db.execute(
                "UPDATE predictions SET sliders_json=?, intensity=? WHERE frame_id=?",
                (json.dumps(pred["sliders"]), look, frame["id"]),
            )
            self._rerender(frame["id"])
            updated.append(frame["id"])
        return {"shoot_id": shoot_id, "intensity": look, "frames": updated, "count": len(updated)}

    def match_look(
        self,
        shoot_id: str,
        reference_id: str,
        frame_ids: list[str] | None = None,
        *,
        use_edited: bool = True,
    ) -> dict:
        reference = self._frame_in_shoot(shoot_id, reference_id)
        ref_image = self._frame_display(reference, edited=use_edited)
        ref_stats = tonal_stats(ref_image)
        wanted = [item for item in (frame_ids or [frame["id"] for frame in self.list_frames(shoot_id)]) if item != reference_id]
        applied = []
        for frame_id in wanted:
            frame = self._frame_in_shoot(shoot_id, frame_id)
            pred = self._ensure_prediction(frame)
            current = {row["name"]: row["value"] for row in pred.get("sliders") or []}
            target_image = self._frame_display(frame, edited=bool(pred.get("after_path")))
            targets = match_targets(
                ref_image,
                target_image,
                current,
                as_shot_temp=float(frame.get("as_shot_temp") or 5500),
                as_shot_tint=float(frame.get("as_shot_tint") or 0),
            )
            rows = list(pred.get("sliders") or [])
            by_name = {row["name"]: row for row in rows}
            for name in MATCH_SLIDERS:
                value = targets[name]
                if name in by_name:
                    row = by_name[name]
                    if row.get("locked"):
                        continue
                    row["value"] = value
                    row["override"] = value
                    row["source"] = "match-look"
                else:
                    rows.append(
                        {
                            "name": name,
                            "predicted": value,
                            "value": value,
                            "override": value,
                            "anchor": value,
                            "band_lo": value,
                            "band_hi": value,
                            "clamped": False,
                            "source": "match-look",
                            "locked": False,
                        }
                    )
            self.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(rows), frame_id))
            self._rerender(frame_id)
            applied.append({"frame_id": frame_id, "sliders": targets})
        return {
            "shoot_id": shoot_id,
            "reference_id": reference_id,
            "reference": stats_payload(ref_stats),
            "frames": applied,
            "count": len(applied),
        }

    def set_local_adjust(self, shoot_id: str, frame_id: str, body: dict | None = None) -> dict:
        frame = self._frame_in_shoot(shoot_id, frame_id)
        self._ensure_prediction(frame)
        recipe = self._local_recipe(self.prediction(frame_id) or {}, body or {})
        self.db.execute("UPDATE predictions SET local_json=? WHERE frame_id=?", (json.dumps(recipe), frame_id))
        self._rerender(frame_id)
        pred = self.prediction(frame_id) or {}
        return {"frame_id": frame_id, "shoot_id": shoot_id, "local": recipe, "after_path": pred.get("after_path")}

    @staticmethod
    def _local_recipe(pred, body):
        recipe = normalize_local(body)
        # Only the reviewed Studio proposal can supply brush coordinates.
        # Editing ordinary local sliders must preserve the frame's own stroke.
        current = pred.get("local") or {}
        if "studio_face_fill_v1" in current:
            recipe["studio_face_fill_v1"] = current["studio_face_fill_v1"]
        if "studio_camera_balance_v1" in current:
            recipe["studio_camera_balance_v1"] = current["studio_camera_balance_v1"]
        # A manual move keeps the saved rendering version and leaves auto mode.
        if (pred.get("local") or {}).get("face_version") == 2:
            recipe["face_version"] = 2
        return recipe

    def adjustment_proof(self, frame_id: str, control: str, value: float, additional: dict | None = None, *, studio_sample=False, studio_color=None) -> bytes | None:
        """Render one tentative change. Live slider previews never wait."""
        if not np.isfinite(value):
            raise ValueError("A finite adjustment is required.")
        if not self._proof_lock.acquire(blocking=False):
            return None
        try:
            # An explicit Studio fallback can briefly yield to spot metering.
            # The first attempt and every interactive slider remain immediate.
            if not self._preview_lock.acquire(timeout=0.65 if studio_sample else 0):
                return None
            try:
                frame = self.get_frame(frame_id)
                pred = self.prediction(frame_id)
                if not frame or not pred:
                    raise KeyError(frame_id)
                # Only mutate this freshly decoded, private prediction. A preview
                # must not enter edit history, training examples or export state.
                if control == "studio_restore" and studio_color is not None and additional:
                    for key in ("sliders", "crop", "local"):
                        saved = additional[key + "_json"]
                        pred[key] = json.loads(saved) if saved else None
                elif control == "intensity":
                    pred["intensity"] = parse_intensity(value)
                    apply_intensity_rows(pred["sliders"], pred["intensity"],
                                         as_shot_temp=float(frame.get("as_shot_temp") or 5500),
                                         as_shot_tint=float(frame.get("as_shot_tint") or 0))
                elif control == "studio_current" and additional is None and studio_color is None:
                    # Keep both the saved recipe and its normal review encoding.
                    # Forcing a neutral grade would change JPEG chroma sampling.
                    pass
                elif control == "studio_grade" and additional:
                    pass  # Color effects run after geometry.
                elif control == "studio_geometry" and additional:
                    pred["crop"] = additional
                elif control == "studio_local" and additional:
                    # A proposed mask must render exactly the local recipe that
                    # would be saved, including zeroes for unrelated controls.
                    pred["local"] = additional
                elif control in {"face_light", "subject", "background", "skin"}:
                    pred["local"] = self._local_recipe(pred, {**(pred.get("local") or {}), control: value})
                elif control in SLIDER_ORDER and control != "CropAngle":
                    for name, amount in {**(additional or {}), control: value}.items():
                        row = next((s for s in pred["sliders"] if s["name"] == name), None)
                        if (name not in SLIDER_ORDER or name == "CropAngle" or not np.isfinite(amount)
                                or not row or row.get("locked")):
                            raise ValueError("This slider is unavailable.")
                        lo, hi = RANGES[name]
                        row["value"] = min(hi, max(lo, amount))
                        row["source"] = "manual-after"
                else:
                    raise ValueError("Unknown adjustment.")
                # Do not fetch a cloud original, build new disk caches or decode
                # a full-resolution repair in response to a pointer movement.
                if frame.get("blink_patch"):
                    if not self._repair_cache or self._repair_cache[0][0] != frame["blink_patch"]["id"]:
                        return None
                    linear = self._repair_linear(frame, cache_only=True)
                else:
                    linear = self._linear(frame, cache_only=True)
            finally:
                self._preview_lock.release()
            if linear is None and studio_sample and not frame.get("preview_only") and not frame.get("blink_patch"):
                # A deliberate Studio request can preview one local sample even
                # when the working cache is full. Never fetch an online-only RAW.
                from .training_edits import local_file
                path = Path(frame["path"])
                if local_file(path):
                    if path.suffix.lower() in JPEG_SUFFIXES:
                        linear = jpeg_linear(jpeg_display_pixels(path, long_side=1400))
                    else:
                        linear = normalize_raf(render_linear(path, long_side=1400), frame.get("raf_ev"))
            if linear is None:
                return None
            # Rendering runs outside the write lock so a save can take priority.
            developed = self._develop_review(frame, pred, linear)
            pixels = apply_geometry(developed, pred.get("crop") if isinstance(pred.get("crop"), dict) else None)
            if studio_color is not None or (control=="studio_grade" and additional):
                from aos_photo.color_grading import apply_color_pipeline
                graded=apply_color_pipeline(pixels, studio_color if studio_color is not None else additional, frame_id)
            else:
                graded = self._grade(frame, pixels)
            quality = _review_quality(frame, graded) if graded is pixels else 95
            with io.BytesIO() as out:
                encode_jpeg(graded, out, quality)
                return out.getvalue()
        finally:
            self._proof_lock.release()

    def _rerender(self, frame_id: str) -> bool:
        with self._preview_lock:
            return self._render_review(frame_id)

    def _render_review(self, frame_id: str) -> bool:
        frame = self.get_frame(frame_id)
        pred = self.prediction(frame_id)
        if not frame or not pred:
            return False
        linear = self.edit_linear(frame)
        if linear is None:
            return False
        after = self._develop_review(frame, pred, linear)
        after_path = self._review_path(frame)
        plain_path = after_path.with_name(after_path.stem + "-plain.jpg")
        save_jpeg(after, plain_path)
        after = apply_geometry(after, pred.get("crop") if isinstance(pred.get("crop"), dict) else None)
        self._save_review(frame, after, after_path)
        self.db.execute("UPDATE predictions SET after_path=? WHERE frame_id=?", (str(after_path), frame_id))
        self._invalidate_preview_cache(frame_id, frame.get("shoot_id"))
        return True

    def _develop_review(self, frame, pred, linear):
        values = self._develop_values(frame["id"], pred)
        from .portrait_color import linear_cast
        rows = (pred or {}).get("sliders")
        after = apply_develop(
            linear_cast(linear, rows),
            sony_white.render_values(frame["id"], rows, values),
            frame.get("as_shot_temp") or 5500,
            frame.get("as_shot_tint") or 0,
            camera=_render_camera(frame),
        )
        return self._apply_local(after, pred, frame)

    def reset_overrides(self, frame_id: str) -> dict:
        pred = self.prediction(frame_id)
        if not pred:
            raise KeyError(frame_id)
        for row in pred["sliders"]:
            row["override"] = None
            row["value"] = row["predicted"]
            row["source"] = "preset"
        frame = self.get_frame(frame_id) or {}
        apply_intensity_rows(
            pred["sliders"],
            pred.get("intensity") or 1.0,
            as_shot_temp=float(frame.get("as_shot_temp") or 5500),
            as_shot_tint=float(frame.get("as_shot_tint") or 0),
        )
        self.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(pred["sliders"]), frame_id))
        if (pred.get("local") or {}).get("auto_face"):
            local = {**pred["local"], "face_light": .78}
            self.db.execute("UPDATE predictions SET local_json=? WHERE frame_id=?", (json.dumps(local), frame_id))
        self._rerender(frame_id)
        return self.prediction(frame_id)

    def reset_slider(self, frame_id: str, name: str) -> dict:
        """Put one slider back on the AI prediction."""
        pred = self.prediction(frame_id)
        if not pred:
            raise KeyError(frame_id)
        found = False
        for row in pred["sliders"]:
            if row["name"] != name or row.get("locked"):
                continue
            found = True
            row["override"] = None
            row["value"] = row["predicted"]
            row["source"] = "preset"
            row["clamped"] = row["predicted"] < row["band_lo"] or row["predicted"] > row["band_hi"]
        if not found:
            raise KeyError(name)
        self.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(pred["sliders"]), frame_id))
        self._rerender(frame_id)
        return self.prediction(frame_id)

    def reset_raw(self, frame_id: str) -> dict:
        """Neutral develop: tone and presence at 0, white balance at the camera as-shot."""
        frame = self.get_frame(frame_id)
        pred = self.prediction(frame_id)
        if not frame or not pred:
            raise KeyError(frame_id)
        neutral = {
            "Exposure2012": 0.0,
            "Contrast2012": 0.0,
            "Highlights2012": 0.0,
            "Shadows2012": 0.0,
            "Whites2012": 0.0,
            "Blacks2012": 0.0,
            "Vibrance": 0.0,
            "Saturation": 0.0,
            "Temperature": float(frame.get("as_shot_temp") or 5500),
            "Tint": float(frame.get("as_shot_tint") or 0),
        }
        for row in pred["sliders"]:
            if row["name"] not in neutral or row.get("locked"):
                continue
            value = neutral[row["name"]]
            row["override"] = value
            row["value"] = value
            row["source"] = "raw"
            row["clamped"] = value < row["band_lo"] or value > row["band_hi"]
        self.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(pred["sliders"]), frame_id))
        if (pred.get("local") or {}).get("face_light"):
            local = {**pred["local"], "face_light": 0.}
            self.db.execute("UPDATE predictions SET local_json=? WHERE frame_id=?", (json.dumps(local), frame_id))
        self._rerender(frame_id)
        return self.prediction(frame_id)

    def sync_edits(
        self,
        shoot_id: str,
        source_id: str,
        frame_ids: list[str],
        sliders: list[str],
        mode: str = "absolute",
        values: dict | None = None,
        write_xmp: bool = True,
    ) -> dict:
        """Copy slider values from the primary frame onto the other frames, then stage XMP."""
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        source = self.prediction(source_id)
        if not source:
            raise RuntimeError("Run edit first. Sync reads that frame's sliders.")
        source_rows = {row["name"]: row for row in source["sliders"]}
        names = [name for name in sliders if name in source_rows or (values and name in values)]
        if not names:
            raise RuntimeError("Choose at least one slider to sync.")
        applied: list[str] = []
        for frame_id in frame_ids:
            if frame_id == source_id and not values:
                continue
            pred = self.prediction(frame_id)
            if not pred:
                continue
            changed = False
            for name in names:
                src = source_rows.get(name)
                for row in pred["sliders"]:
                    if row["name"] != name or row.get("locked"):
                        continue
                    if values and name in values:
                        raw = float(values[name])
                    elif mode == "delta" and src is not None:
                        raw = float(row["value"]) + (float(src["value"]) - float(src["predicted"]))
                    elif src is None:
                        continue
                    else:
                        raw = float(src["value"])
                    value = round(raw, 2) if name == "Exposure2012" else round(raw)
                    row["override"] = value
                    row["value"] = value
                    row["source"] = "sync"
                    row["clamped"] = value < row["band_lo"] or value > row["band_hi"]
                    changed = True
            if not changed:
                continue
            self.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(pred["sliders"]), frame_id))
            self._rerender(frame_id)
            applied.append(frame_id)
        xmp = None
        if write_xmp and applied:
            xmp = self.write_xmp(shoot_id, beside=False, frame_ids=set(applied))
        return {
            "shoot_id": shoot_id,
            "source_id": source_id,
            "applied": applied,
            "sliders": names,
            "mode": mode,
            "xmp_files": (xmp or {}).get("files") or [],
        }

    def export_presets(self) -> dict:
        custom = self._setting("export_presets", [])
        if not isinstance(custom, list):
            custom = []
        return {"builtin": BUILTIN, "custom": custom, "templates": TEMPLATES}

    def save_export_preset(self, body: dict) -> dict:
        name = str(body.get("name") or "").strip()
        if not name:
            raise ValueError("A preset needs a name.")
        preset_id = str(body.get("id") or "").strip() or "custom-" + _id("exp").split("_", 1)[1]
        fmt = str(body.get("format") or "jpeg").lower()
        if fmt not in {"jpeg", "jpg", "tiff", "tif"}:
            raise ValueError("Export format is jpeg or tiff.")
        item = {
            "id": preset_id,
            "name": name,
            "format": "tiff" if fmt in {"tiff", "tif"} else "jpeg",
            "quality": int(body.get("quality") or 90),
            "long_edge": int(body["long_edge"]) if body.get("long_edge") else None,
            "sharpen": float(body.get("sharpen") or 0),
            "xmp": bool(body.get("xmp")),
            "aspect": str(body["aspect"]) if body.get("aspect") else None,
        }
        custom = [row for row in self._setting("export_presets", []) if row.get("id") != preset_id]
        custom.append(item)
        self._put_setting("export_presets", custom)
        return item

    @activity("Studio—Y Photo - Exporting photos")
    def export_frames(
        self,
        shoot_id: str,
        frame_ids: list[str] | None,
        fmt: str,
        *,
        preset_id: str | None = None,
        template: str = "{original}",
        prefix: str = "",
        watermark: dict | None = None,
        job_id: str | None = None,
    ) -> dict:
        frames = selected_frames(self.list_frames(shoot_id), frame_ids)
        custom = self._setting("export_presets", [])
        preset = preset_by_id(preset_id, custom if isinstance(custom, list) else []) if preset_id is not None else None
        if preset is None:
            preset = preset_by_id("archive" if fmt in {"tiff", "tif"} else "print")
            preset["format"] = "tiff" if fmt in {"tiff", "tif"} else "jpeg"
        shoot = self.get_shoot(shoot_id) or {}
        date = str(shoot.get("shot_at") or "")[:10].replace("-", "")
        written = []
        skipped = []
        xmp_files = []
        export_dir = self.root / "exports" / shoot_id
        for index, frame in enumerate(frames, start=1):
            if job_id and self.is_cancelled(job_id):

                return {
                    "cancelled": True,
                    "files": written,
                    "count": len(written),
                    "skipped": skipped,
                    "preset": preset.get("id"),
                    "xmp_files": xmp_files,
                }
            pred = self.prediction(frame["id"])
            if not pred:
                skipped.append({"frame_id": frame["id"], "error": "not edited"})
                continue
            patch = self.db.query_one(
                "SELECT out_path FROM blink_patches WHERE hero_frame_id=? AND undone_at IS NULL ORDER BY created_at DESC LIMIT 1",
                (frame["id"],),
            )
            linear = None
            if patch and patch.get("out_path") and Path(patch["out_path"]).is_file():
                try:
                    from aos_engine.blinkfix import read_linear_tiff

                    linear = read_linear_tiff(patch["out_path"])
                except OSError as exc:
                    self.log(f"blinkfix tiff unreadable {frame['filename']}: {exc}")
            if patch and linear is None:
                skipped.append({"frame_id": frame["id"], "error": "Repair unavailable. Restore or undo it in Cull."})
                continue
            if linear is None and frame.get("preview_only"):
                skipped.append({"frame_id": frame["id"], "error": "preview only"})
                continue
            rendered = None
            if linear is None and preset.get("format") == "jpeg" and not preset.get("aspect"):
                from .adobe_develop import print_pixels
                try:
                    rendered = print_pixels(self, frame)
                except Exception as exc:
                    self.log(f"Adobe export failed {frame['filename']}: {exc}")
                    skipped.append({"frame_id": frame["id"], "error": "Adobe render failed verification. Retry export."})
                    continue
            if linear is None and rendered is None:
                try:
                    linear = normalize_raf(render_full(Path(frame["path"])), frame.get("raf_ev"))
                except Exception as exc:
                    self.log(f"export decode failed {frame['filename']}: {exc}")
                    skipped.append({"frame_id": frame["id"], "error": "could not decode"})
                    continue
            recipe = pred.get("crop") if isinstance(pred.get("crop"), dict) else None
            preset_aspect = preset.get("aspect")
            current = normalize_recipe(recipe)
            if preset_aspect and preset_aspect != "4:5" and (is_identity(current) or (current.get("aspect") in {"original", "free"} and not current.get("crop"))):
                recipe = {**current, "aspect": preset_aspect, "portrait": False, "user": True}
            if rendered is None:
                rendered = self._develop_review(frame, pred, linear)
                rendered = self._grade(frame, apply_geometry(rendered, recipe))
            if preset_aspect == "4:5":
                from aos_engine.framing import social_frame
                rendered, _ = social_frame(rendered, frame, recipe)
            rendered = limit_long_edge(rendered, preset.get("long_edge"))
            rendered = sharpen_screen(rendered, float(preset.get("sharpen") or 0))
            rendered = apply_watermark(rendered, watermark)
            stem = export_stem(
                template or "{original}",
                original=frame.get("filename") or frame["id"],
                shoot=str(shoot.get("name") or "shoot"),
                seq=index,
                date=date or "undated",
                prefix=prefix or "",
            )
            ext = "tif" if preset.get("format") == "tiff" else "jpg"
            dest = export_dir / f"{stem}.{ext}"
            quality = int(preset.get("quality") or 95)
            try:
                path = export_image(rendered, Path(frame["path"]), dest, preset.get("format") or "jpeg", quality=quality, preserve_existing=True)
            except Exception as exc:
                self.log(f"export write failed {frame['filename']}: {exc}")
                skipped.append({"frame_id": frame["id"], "error": "could not write"})

                continue
            written.append(str(path))
            if preset.get("xmp"):
                staged = self.write_xmp(shoot_id, beside=False, frame_ids={frame["id"]})
                xmp_files.extend(staged.get("files") or [])
            del linear, rendered

        return {
            "files": written,
            "count": len(written),
            "skipped": skipped,
            "preset": preset.get("id"),
            "xmp_files": xmp_files,
        }

    def xmp_sync(self, shoot_id: str, action: str, beside: bool = False) -> dict:
        """Read sidecars onto the frames, or write the current recipe out."""
        if action == "write":
            result = self.write_xmp(shoot_id, beside=beside)
            result["action"] = "write"
            return result
        if action != "read":
            raise ValueError("XMP sync action is read or write.")
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        read = []
        for frame in self.list_frames(shoot_id):
            sidecar = find_sidecar(Path(frame["path"]))
            parsed = read_lightroom_sidecar(sidecar, include_detail=True,
                                           source_orientation=frame.get("orientation") or 1,
                                           source_size=(frame.get("width"), frame.get("height"))) if sidecar else None
            if not parsed:
                continue
            try:
                from aos_photo.routes_pro import save_curves
                from aos_photo.xmp import read_curves

                parsed["curves"] = read_curves(sidecar)
                save_curves(self, frame["id"], parsed["curves"])
            except Exception:
                pass
            self._store_inbound(frame["id"], parsed)
            pred = self.prediction(frame["id"])
            if pred:
                self._overlay_inbound({**frame, "inbound_json": parsed}, pred["sliders"])
                recipe = normalize_recipe(parsed.get("recipe"))
                if recipe.get("user") or (parsed.get("orientation") in range(1, 9) and
                                          pred.get("crop") == (frame.get("inbound_json") or {}).get("recipe")):
                    self.db.execute("UPDATE predictions SET crop_json=? WHERE frame_id=?", (json.dumps(recipe), frame["id"]))
                self.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(pred["sliders"]), frame["id"]))
                self._rerender(frame["id"])
            read.append(str(sidecar))
        return {"action": "read", "files": read, "count": len(read)}

    @staticmethod
    def _sidecar_paths(frames: list[dict], staging: Path) -> dict:
        # Resolve names against the entire shoot, including unedited frames.
        # A subset or a retry must always resolve to the same destination.
        keys = {}
        for frame in frames:
            raw = Path(frame["path"])
            name = unicodedata.normalize("NFC", sidecar_name(raw)).casefold()
            keys[frame["id"]] = (str(raw.parent.resolve()), name)
        names = Counter(name for _, name in keys.values())
        adjacent = Counter(keys.values())
        return {fid: (staging / fid if names[key[1]] > 1 else staging, adjacent[key] > 1)
                for fid, key in keys.items()}

    def _handoff_curves(self, shoot_id):
        return {row["frame_id"]: row["curves_json"] for row in self.db.query(
            "SELECT c.* FROM edit_curves c JOIN frames f ON f.id=c.frame_id WHERE f.shoot_id=?", (shoot_id,)
        )}

    def _handoff_revision(self, shoot_id, frame, pred, preset, curves):
        """Bind the reviewed Studio inputs separately from the destination and catalog checks."""
        import hashlib

        fid = frame["id"]
        payload = [
            shoot_id, fid, preset,
            [frame.get(k) for k in ("path", "orientation", "width", "height", "rating", "pick",
                                    "label", "cull_score", "keywords", "inbound_json")],
            [pred.get(k) for k in ("prediction_id", "preset", "sliders_json", "intensity", "crop_json", "local_json")],
            curves,
        ]
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode())
        paths = [self.root / "color" / shoot_id / f"{fid}.json"]
        if curves is None:
            paths.append(self.root / "curves" / f"{fid}.json")
        for path in paths:
            try:
                digest.update(hashlib.sha256(path.read_bytes()).digest())
            except FileNotFoundError:
                digest.update(b"-")
        return digest.hexdigest()

    def _check_handoff(self, shoot_id, fid, expected):
        # Recheck after the temporary file has flushed. Avoid loading the gallery or face data per file.
        row = self.db.query_one(
            """SELECT f.id, f.path, f.orientation, f.width, f.height, f.rating, f.pick, f.label,
                      f.cull_score, f.keywords, f.inbound_json, p.prediction_id, p.preset, p.sliders_json,
                      p.intensity, p.crop_json, p.local_json, c.curves_json, s.preset_id, s.preset_version
               FROM frames f JOIN predictions p ON p.frame_id=f.id AND p.shoot_id=f.shoot_id
               JOIN shoots s ON s.id=f.shoot_id LEFT JOIN edit_curves c ON c.frame_id=f.id
               WHERE f.id=? AND f.shoot_id=?""", (fid, shoot_id))
        if row:
            self._decode_frame(row)
            preset = f"{row['preset_id']}@{row['preset_version']}"
            if self._handoff_revision(shoot_id, row, row, preset, row["curves_json"]) == expected:
                return
        raise OSError("Studio edits changed. Review this photo again.")

    def write_plan(self, shoot_id: str) -> dict:
        from . import white_balance_review

        frames = self.list_frames(shoot_id)
        preds = self.predictions_for(shoot_id)
        staging = self.root / "sidecars" / shoot_id
        paths = self._sidecar_paths(frames, staging)
        shoot = self.get_shoot(shoot_id) or {}
        preset = f"{shoot.get('preset_id')}@{shoot.get('preset_version')}"
        curves = self._handoff_curves(shoot_id)
        items = []
        skipped_user = 0
        skipped_jpeg = 0
        to_write = 0
        rejected = []
        for frame in frames:
            pred = preds.get(frame["id"])
            if not pred:
                continue
            raw = Path(frame["path"])
            jpeg = raw.with_suffix(".JPG")
            if raw.suffix.lower() not in (".jpg", ".jpeg") and jpeg.exists():
                skipped_jpeg += 1
            folder, shared = paths[frame["id"]]
            existing = find_sidecar(raw)
            adjacent = existing or raw.with_suffix(".xmp")
            staged = folder / sidecar_name(raw)
            revision = stage_token = edit_revision = None
            digest = ""
            try:
                edit_revision = self._handoff_revision(shoot_id, frame, pred, preset, curves.get(frame["id"]))
                source = destination_revision(raw, allow_offline=True)
                if raw.is_file():
                    revision = source
                stage_token, digest = staging_revision(staged, source)
            except OSError:
                pass  # Unavailable targets are disabled individually in the plan.
            items.append({"id": frame["id"], "filename": raw.name,
                          "edit_revision": edit_revision,
                          "width": frame.get("width"), "height": frame.get("height"),
                          "staged": str(staged), "beside": str(adjacent),
                          "staged_revision": stage_token, "staged_existing": bool(digest),
                          "revision": revision, "existing": bool(existing), "conflict": shared, "offline": revision is None})
            if revision and not (existing or shared):
                review = white_balance_review.hint(frame, pred, revision)
                if review and not raw.is_symlink():
                    items[-1]["color_review"] = review
            sliders = {row["name"]: row["value"] for row in pred["sliders"]}
            bad = validate_ranges(sliders)
            if bad:
                rejected.extend({"frame_id": frame["id"], **item} for item in bad)
            to_write += 1
        return {
            "shoot_id": shoot_id,
            "preset": preset,
            "items": items,
            "staging_location": str(staging),
            "skipped_unedited": len(frames) - to_write,
            "to_write": to_write,
            "skipped_user_edited": skipped_user,
            "skipped_raw_jpeg": skipped_jpeg,
            "dng_embedded": 0,
            "catalog_newer_warning": False,
            "pv_warnings": 0,
            "out_of_range_rejected": [],
            "out_of_range_clamped": rejected,
            "backup_location": str(self.root / "backups" / "xmp" / shoot_id),
            "process_version": PROCESS_VERSION,
        }

    def write_xmp(self, shoot_id: str, beside: bool = False, frame_ids: set[str] | None = None,
                  *, delivery_frame: dict | None = None, preserve_recipe: bool = False, revisions=None, edit_revisions=None, metadata=None, catalog_guard=None) -> dict:
        with self._sidecar_lock:
            return self._write_xmp(shoot_id, beside, frame_ids, delivery_frame=delivery_frame, preserve_recipe=preserve_recipe, revisions=revisions, edit_revisions=edit_revisions, metadata=metadata, catalog_guard=catalog_guard)

    def _write_xmp(self, shoot_id: str, beside: bool, frame_ids: set[str] | None,
                   *, delivery_frame: dict | None, preserve_recipe: bool = False, revisions=None, edit_revisions=None, metadata=None, catalog_guard=None,
                   draft_prediction=None) -> dict:
        if draft_prediction is not None and (delivery_frame is None or beside or
                draft_prediction.get("frame_id") != delivery_frame["id"]):
            raise ValueError("An adjustment preview needs one matching frame.")
        fields_added = keywords_added = 0
        if delivery_frame is not None:
            if delivery_frame.get("shoot_id") != shoot_id:
                raise ValueError("That photo does not belong to this shoot.")
            plan_frames = [delivery_frame]
            preds = {delivery_frame["id"]: draft_prediction or self.prediction(delivery_frame["id"])}
        else:
            plan_frames = self.list_frames(shoot_id)
            preds = self.predictions_for(shoot_id)
        shoot = self.get_shoot(shoot_id)
        if not shoot:
            return {
                "files_updated": 0,
                "files": [],
                "failures": [{"frame_id": "", "error": "unknown shoot"}],
                "beside": beside,
                "clamped": [],
                "skipped_unedited": 0,
            }
        preset_ref = f"{shoot.get('preset_id')}@{shoot.get('preset_version')}"
        curves = self._handoff_curves(shoot_id) if edit_revisions is not None else {}
        updated = []
        failures = []
        clamped = []
        unedited = 0
        staging = self.root / "sidecars" / shoot_id
        backup = self.root / "backups" / "xmp" / shoot_id
        paths = self._sidecar_paths(plan_frames, staging)
        for frame in plan_frames:
            if frame_ids is not None and frame["id"] not in frame_ids:
                continue
            pred = preds.get(frame["id"])
            if not pred:
                unedited += 1
                continue
            raw = Path(frame["path"])
            sliders = {row["name"]: row["value"] for row in pred["sliders"]}
            try:
                from aos_photo.routes_pro import sidecar_sliders_with_curves

                sliders = sidecar_sliders_with_curves(self, frame["id"], sliders)
            except Exception:
                pass
            from aos_photo.color_grading import load_sidecar, settings_are_identity, settings_to_xmp_tags
            grade = load_sidecar(self.root, shoot_id, frame["id"])
            if not settings_are_identity(grade):
                sliders.update(settings_to_xmp_tags(grade, frame["id"]))
            recipe = None
            if pred.get("crop_json"):
                try:
                    recipe = json.loads(pred["crop_json"]) if isinstance(pred["crop_json"], str) else pred["crop_json"]
                except json.JSONDecodeError:
                    recipe = None
            if recipe is not None:
                # A manual reset supersedes the original predicted angle.
                sliders.pop("CropAngle", None)
                sliders.pop("StraightenAngle", None)
            personal_crop = None
            if recipe and not is_identity(recipe):
                width = int(frame.get("width") or 3)
                height = int(frame.get("height") or 2)
                fractions = sidecar_geometry(width, height, recipe)
                finish = pred["sliders"][0].get("personal_finish", {}) if pred["sliders"] else {}
                if (not recipe.get("user") and finish.get("margins") and not recipe.get("crop")
                        and float(pred.get("intensity", 1)) == 1. and not frame.get("inbound_json")):
                    from .personal_develop import centered_margins
                    personal_crop = centered_margins(finish["margins"], fractions["CropAngle"])
                    if not find_sidecar(raw):
                        fractions.update(personal_crop)
                elif not finish and raw.suffix.lower() in RAW_SUFFIXES:
                    from .xmp import level_fields
                    fractions.update(level_fields(width, height, frame.get("orientation"), recipe, fractions))
                sliders.update(fractions)
            source_orientation = frame.get("orientation") or 1
            orient = compose_orientation(source_orientation, tiff_orientation(recipe or {}))
            if orient != 1 or source_orientation != 1:
                sliders["Orientation"] = orient
            sliders, hits = clamp_to_ranges(sliders)
            cull = {
                "rating": frame.get("rating"),
                "label": frame.get("label"),
                "pick": frame.get("pick"),
                "cull_score": frame.get("cull_score"),
                "keywords": frame.get("keywords") or [],
            }
            folder, shared = paths[frame["id"]]
            try:
                guard = catalog_guard
                if edit_revisions is not None:
                    fid = frame["id"]
                    expected = edit_revisions.get(fid)
                    if expected != self._handoff_revision(shoot_id, frame, pred, preset_ref, curves.get(fid)):
                        raise OSError("Studio edits changed. Review this photo again.")

                    def guard(fid=fid, expected=expected):
                        if catalog_guard is not None:
                            catalog_guard()
                        self._check_handoff(shoot_id, fid, expected)

                if beside and shared:
                    raise OSError("Multiple originals share this sidecar. Use the staging folder.")
                revision = token = digest = None
                if delivery_frame is None:
                    revision = token = destination_revision(raw, allow_offline=not beside)
                    if not beside:
                        token, digest = staging_revision(folder / sidecar_name(raw), revision)
                if revisions is not None and revisions.get(frame["id"]) != token:
                    raise OSError("Original or XMP changed. Refresh the write plan.")
                if delivery_frame is None and revisions is None:
                    existing = find_sidecar(raw) if beside else folder / sidecar_name(raw)
                    if existing and existing.exists():
                        # Allow internal sync/undo to refresh only our own exact
                        # staged bytes. Adjacent files always need fresh approval.
                        owned = not beside and digest and self.db.query_one(
                            "SELECT 1 FROM staged_packets WHERE frame_id=? AND destination=? AND digest=?",
                            (frame["id"], str(existing), digest))
                        if not owned:
                            raise OSError("Review existing sidecars in Finish in Lightroom before replacing them.")
                starter = pred["sliders"] and pred["sliders"][0].get("starter")
                source_preset = pred["preset"] if starter else preset_ref
                text = self._sidecar_text(raw, sliders, cull, source_preset, pred["prediction_id"], folder, frame["id"],
                                          personal_crop=personal_crop)
                finish = pred["sliders"][0].get("personal_finish") if pred["sliders"] else None
                if (finish and float(pred.get("intensity", 1)) == 1. and not find_sidecar(raw)
                        and not (folder / sidecar_name(raw)).exists()):
                    from .xmp import add_personal_finish
                    text = add_personal_finish(text, finish)
                from .xmp import write_native_finish
                text = write_native_finish(text, pred["sliders"], float(pred.get("intensity", 1)))
                local = pred.get("local") or {}
                if "studio_face_fill_v1" in local and local.get("enabled", True):
                    from .studio_face_fill import sidecar
                    text = sidecar(text, local, source_orientation)
                if "studio_camera_balance_v1" in local:
                    from . import studio_color_proof
                    choice = studio_color_proof.saved(frame["id"], pred)
                    if choice in ("balanced", "faces"):
                        from . import studio_transfer_faces, studio_transfer_light
                        if find_sidecar(raw):
                            raise OSError("Check the existing XMP before applying a light match.")
                        transfer = local[studio_color_proof.KEY]["transfer"]
                        if transfer["source"] != (revision or destination_revision(raw)):
                            raise OSError("The original changed. Check the light match again before writing.")
                        try:
                            if choice == "faces":
                                if studio_transfer_faces.geometry(frame) != transfer["geometry"] or frame.get("blink_patch"):
                                    raise ValueError("Photo framing changed.")
                                text = studio_transfer_faces.packet(text, transfer)
                            else:
                                text = studio_transfer_light.packet(text, transfer)
                        except ValueError as exc:
                            raise OSError("The Lightroom settings changed. Reset the light match before writing.") from exc
                    elif choice in ("asShot", "matched"):
                        record = local[studio_color_proof.KEY]
                        match = (record["temperature"], record["tint"]) if choice == "matched" else None
                        try:
                            text = studio_color_proof.packet(text, match)
                        except ValueError as exc:
                            raise OSError("Check the Lightroom color choice before writing.") from exc
                if delivery_frame is not None:
                    return {"text": text}
                if metadata:
                    try:
                        text, fields, words = fill_iptc(text, metadata)
                    except ValueError as exc:
                        raise OSError(str(exc)) from exc
                path = write_sidecar(raw, text, beside=beside, staging_dir=folder, backup_dir=backup, revision=revision,
                                     staged_digest=digest, before_replace=guard)
                if not beside:
                    import hashlib
                    self.db.execute("INSERT OR REPLACE INTO staged_packets VALUES (?,?,?)",
                                    (frame["id"], str(path), hashlib.sha256(text.encode("utf-8")).hexdigest()))
                if metadata:
                    fields_added += fields
                    keywords_added += words
                if hits and not preserve_recipe:
                    limited = {item["field"]: item["clamped"] for item in hits}
                    for row in pred["sliders"]:
                        if row["name"] in limited:
                            row["value"] = limited[row["name"]]
                            row["clamped"] = True
                    # A desktop or MCP edit can land while the sidecar is being written.
                    # Normalize only the exact slider snapshot that produced this packet.
                    self.db.execute(
                        "UPDATE predictions SET sliders_json=? WHERE frame_id=? AND shoot_id=? "
                        "AND prediction_id IS ? AND sliders_json=?",
                        (json.dumps(pred["sliders"]), frame["id"], shoot_id,
                         pred["prediction_id"], pred.get("sliders_json")),
                    )
                    clamped.append({"frame_id": frame["id"], "fields": hits})
                updated.append(str(path))
            except OSError as exc:
                failures.append({"frame_id": frame["id"], "error": str(exc), "code": "E-ENG"})
        if updated and not failures and (frame_ids is None or frame_ids == set(preds)):
            self._advance(shoot_id, "written")
        result = {
            "fields_added": fields_added,
            "keywords_added": keywords_added,
            "files_updated": len(updated),
            "files": updated,
            "failures": failures,
            "beside": beside,
            "clamped": clamped,
            "skipped_unedited": unedited,
        }
        if failures and not updated:
            result["code"] = "E-ENG"
            result["message"] = "XMP write failed. RAW files were not changed."
        return result

    def _sidecar_text(
        self,
        raw: Path,
        sliders: dict,
        cull: dict,
        preset_ref: str,
        prediction_id: str,
        staging: Path,
        frame_id: str,
        *, personal_crop=None,
    ) -> str:
        """Merge onto an existing sidecar when one is present. Otherwise write a new one."""
        candidates = [find_sidecar(raw), staging / sidecar_name(raw)]
        for candidate in candidates:
            if candidate is not None and Path(candidate).is_symlink():
                raise OSError("Linked XMP file. Check the sidecar location.")
            if candidate is None or not Path(candidate).is_file():
                continue
            try:
                data = Path(candidate).read_bytes()
                original = data.decode("utf-8")
                if "StudioFaceFill" in original and Path(candidate) == staging / sidecar_name(raw):
                    from .studio_face_fill import refresh_draft
                    original = refresh_draft(self, frame_id, candidate, data)
                if "StudioFaceMatch" in original and Path(candidate) == staging / sidecar_name(raw):
                    from .studio_transfer_faces import refresh_draft as refresh_faces
                    original = refresh_faces(self, frame_id, candidate, data, original)
                if "StudioLightMatch" in original and Path(candidate) == staging / sidecar_name(raw):
                    from .studio_transfer_light import refresh_draft as refresh_light
                    original = refresh_light(self, frame_id, candidate, data, original)
                if ("StudioLevelV1" in original and "CropAngle" not in sliders
                        and Path(candidate) == staging / sidecar_name(raw)):
                    import hashlib

                    from .xmp import clear_staged_level
                    if not self.db.query_one(
                        "SELECT 1 FROM staged_packets WHERE frame_id=? AND destination=? AND digest=?",
                        (frame_id, str(candidate), hashlib.sha256(data).hexdigest()),
                    ):
                        raise ValueError("The staged crop changed.")
                    original = clear_staged_level(original)
                if personal_crop:
                    from .xmp import same_personal_crop
                    if same_personal_crop(original, prediction_id, sliders["CropAngle"], personal_crop):
                        sliders = {**sliders, **personal_crop}
                return apply_xmp_develop(
                    original,
                    sliders,
                    cull,
                    preset_ref,
                    prediction_id,
                    PROCESS_VERSION,
                )
            except Exception as exc:
                raise OSError("Existing XMP could not be read. It was left unchanged.") from exc
        return render_xmp(sliders, cull, preset_ref, prediction_id, PROCESS_VERSION)

    def set_constraints(self, shoot_id: str, locks: dict, base: dict | None, seed_ids: list[str]) -> dict:
        self.db.execute(
            """INSERT INTO constraints (shoot_id, base_json, locks_json, seed_ids) VALUES (?, ?, ?, ?)
               ON CONFLICT(shoot_id) DO UPDATE SET base_json=excluded.base_json, locks_json=excluded.locks_json, seed_ids=excluded.seed_ids""",
            (shoot_id, json.dumps(base or {}), json.dumps(locks), json.dumps(seed_ids)),
        )
        return self.get_constraints(shoot_id)

    def get_constraints(self, shoot_id: str) -> dict:
        row = self.db.query_one("SELECT * FROM constraints WHERE shoot_id=?", (shoot_id,))
        if not row:
            return {"shoot_id": shoot_id, "base": {}, "locks": {}, "seed_ids": []}
        return {
            "shoot_id": shoot_id,
            "base": json.loads(row["base_json"] or "{}"),
            "locks": json.loads(row["locks_json"] or "{}"),
            "seed_ids": json.loads(row["seed_ids"] or "[]"),
        }

    def kickstart(self, shoot_id: str) -> dict:
        """k-center-ish selection on [luma, ev, as-shot mired]. §5.4 / §8.7.

        Fewer than 20 frames selects all of them (D-06).
        """
        frames = self.list_frames(shoot_id)
        if not frames:
            return {"frames": [], "note": "EM-KS-01" if False else None, "count": 0}
        vectors = []
        for frame in frames:
            features = frame.get("features_json") or [0] * 16
            vectors.append(np.array([features[0], features[10], features[12]], dtype=np.float32))
        chosen = _k_center(vectors, k=min(20, len(frames)))
        selected = []
        for index in chosen:
            frame = frames[index]
            pred = self.prediction(frame["id"])
            if pred and any(_manual_slider(row) for row in pred.get("sliders") or []):
                status = "edited"
            else:
                status = "not_started"
            selected.append({"frame_id": frame["id"], "filename": frame["filename"], "status": status, "selected": True})
        note = "EM-KS-01" if len(frames) < 20 else None
        return {"frames": selected, "count": len(selected), "note": note, "edited": sum(1 for item in selected if item["status"] == "edited")}

    def apply_style_offset(self, shoot_id: str) -> dict:
        """Shift unedited photos by the shrunk residual of photos already edited.

        The slider head itself is unchanged. A shoot with no manual edit
        shifts nothing. Each slider uses its own edited-frame count.
        """
        if not self.get_shoot(shoot_id):
            raise KeyError(shoot_id)
        edited_ids: list[str] = []
        predictions: dict[str, dict] = {}
        for frame in self.list_frames(shoot_id):
            pred = self.prediction(frame["id"])
            if not pred:
                continue
            predictions[frame["id"]] = pred
            if any(_manual_slider(row) for row in pred["sliders"]):
                edited_ids.append(frame["id"])
        if not edited_ids:
            raise RuntimeError("Style offset needs at least one photo you have edited.")
        residuals: dict[str, list[float]] = {}
        for frame_id in edited_ids:
            for row in predictions[frame_id]["sliders"]:
                if not _manual_slider(row):
                    continue
                chosen = row["override"] if row.get("override") is not None else row["value"]
                try:
                    residual = float(chosen) - float(row["predicted"])
                except (TypeError, ValueError):
                    continue
                if residual != residual or residual in {float("inf"), float("-inf")}:
                    continue
                residuals.setdefault(row["name"], []).append(residual)
        offsets = {name: shrunk_residual_mean(values) for name, values in residuals.items()}
        touched = 0
        edited = set(edited_ids)
        for frame_id, pred in predictions.items():
            if frame_id in edited:
                continue
            changed = False
            for row in pred["sliders"]:
                if row["name"] not in offsets or row.get("locked") or _manual_slider(row):
                    continue
                try:
                    predicted = float(row["predicted"])
                except (TypeError, ValueError):
                    continue
                if predicted != predicted:
                    continue
                value = round(predicted + offsets[row["name"]], 4)
                if row["name"] in RANGES:
                    lo_r, hi_r = RANGES[row["name"]]
                    value = min(max(value, float(lo_r)), float(hi_r))
                row["value"] = value
                row["source"] = "style-offset"
                row["override"] = None
                lo = float(row.get("band_lo") or value)
                hi = float(row.get("band_hi") or value)
                row["clamped"] = value < lo or value > hi
                changed = True
            if not changed:
                continue
            self.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(pred["sliders"]), frame_id))
            self._rerender(frame_id)
            touched += 1
        return {
            "edited_frames": len(edited_ids),
            "applied_to": touched,
            "kappa": KAPPA,
            "offsets": {name: round(value, 4) for name, value in offsets.items()},
        }

    def apply_kickstart(self, shoot_id: str) -> dict:
        """Add the shrunk mean residual of edited seed frames to the others. §8.7."""
        report = self.kickstart(shoot_id)
        if report["edited"] < 1:
            raise RuntimeError("Apply to shoot needs at least one edited frame.")
        edited_ids = {item["frame_id"] for item in report["frames"] if item["status"] == "edited"}
        deltas: dict[str, list[float]] = {}
        for frame_id in edited_ids:
            pred = self.prediction(frame_id)
            if not pred:
                continue
            for row in pred["sliders"]:
                if not _manual_slider(row):
                    continue
                try:
                    residual = float(row["value"]) - float(row["predicted"])
                except (TypeError, ValueError):
                    continue
                if residual != residual:
                    continue
                deltas.setdefault(row["name"], []).append(residual)
        n = max(1, report["edited"])
        shrink = n / (n + KAPPA)
        mean = {name: (sum(values) / len(values)) * shrink for name, values in deltas.items()}
        touched = 0
        for frame in self.list_frames(shoot_id):
            if frame["id"] in edited_ids:
                continue
            pred = self.prediction(frame["id"])
            if not pred:
                continue
            for row in pred["sliders"]:
                if row["name"] in mean and not row.get("locked"):
                    value = float(row["predicted"]) + mean[row["name"]]
                    if row["name"] in RANGES:
                        lo_r, hi_r = RANGES[row["name"]]
                        value = min(max(value, float(lo_r)), float(hi_r))
                    row["value"] = value
                    row["source"] = "adapter"
                    row["clamped"] = value < float(row.get("band_lo") or value) or value > float(row.get("band_hi") or value)
            self.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(pred["sliders"]), frame["id"]))
            self._rerender(frame["id"])
            touched += 1
        return {"applied_to": touched, "shrink": shrink, "mean_residual": mean}

    def _cache_files(self, folder: str):
        root = self.root / folder
        if root.is_symlink():
            return
        for path in root.rglob("*"):
            if path.is_symlink() or not path.is_file():
                continue
            if folder == "linear" and not path.name.endswith(("-sat15360-orient-rgbcam-f32.npy", "-srgb-u8.npy")):
                continue
            yield path

    def clear_preview_cache(self, *, linear_only: bool = False) -> dict:
        removed = freed = 0
        with self._preview_lock:
            self._working_bytes = None
            self._repair_cache = None
            for folder in (("linear",) if linear_only else ("previews", "renders", "linear")):
                for path in self._cache_files(folder):
                    try:
                        size = path.stat().st_size
                        path.unlink()
                    except FileNotFoundError:
                        continue
                    removed += 1
                    freed += size
        return {"removed": removed, "freed_bytes": freed}

    def cache_bytes(self, folders=("previews", "renders", "linear")) -> int:
        total = 0
        for folder in folders:
            for path in self._cache_files(folder):
                try:
                    total += path.stat().st_size
                except FileNotFoundError:
                    continue
        return total

    def tail_logs(self, limit: int = 200) -> str:
        if not self.log_path.exists():
            return ""
        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        return "\n".join(lines[-limit:])


_KEEP_SOURCES = {"sync", "xmp", "style-offset", "raw", "adapter", "manual-before", "manual-after", "manual-after-scene", "match-look"}


def _manual_slider(row: dict) -> bool:
    source = str(row.get("source") or "")
    if source.startswith("manual") or source in {"xmp", "raw"}:
        return True
    if source == "sync":
        try:
            return abs(float(row.get("value")) - float(row.get("predicted"))) > 1e-6
        except (TypeError, ValueError):
            return False
    return False


def _k_center(vectors: list[np.ndarray], k: int) -> list[int]:
    if not vectors:
        return []
    # Seed with the medoid (closest to the mean).
    stack = np.stack(vectors)
    medoid = int(np.argmin(np.linalg.norm(stack - stack.mean(axis=0), axis=1)))
    chosen = [medoid]
    while len(chosen) < k:
        dists = []
        for index, vector in enumerate(vectors):
            dist = min(float(np.linalg.norm(vector - vectors[pick])) for pick in chosen)
            dists.append(dist)
        nxt = int(np.argmax(dists))
        if nxt in chosen:
            break
        chosen.append(nxt)
    return chosen
