"""SQLite (WAL) storage for shoots, frames, predictions, and jobs. §3.4."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS cull_preferences (
  id INTEGER PRIMARY KEY CHECK(id=1),
  data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shoots (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  path TEXT NOT NULL,
  status TEXT NOT NULL,
  preset_id TEXT,
  preset_version TEXT,
  frame_count INTEGER NOT NULL DEFAULT 0,
  consistency_score REAL,
  last_ingest_at TEXT,
  shot_at TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shoot_workflows (
  shoot_id TEXT PRIMARY KEY REFERENCES shoots(id) ON DELETE CASCADE,
  workflow TEXT,
  finished INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS shoot_covers (
  shoot_id TEXT PRIMARY KEY REFERENCES shoots(id) ON DELETE CASCADE,
  frame_id TEXT NOT NULL REFERENCES frames(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS burst_history (
  shoot_id TEXT PRIMARY KEY REFERENCES shoots(id) ON DELETE CASCADE,
  token TEXT NOT NULL,
  snapshot TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS staged_packets (
  frame_id TEXT PRIMARY KEY REFERENCES frames(id) ON DELETE CASCADE,
  destination TEXT NOT NULL,
  digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS first_edits (
  token TEXT PRIMARY KEY,
  shoot_id TEXT NOT NULL REFERENCES shoots(id) ON DELETE CASCADE,
  snapshot TEXT NOT NULL,
  undone_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_first_shoot ON first_edits(shoot_id, undone_at);
CREATE TABLE IF NOT EXISTS shortlist_history (
  shoot_id TEXT PRIMARY KEY REFERENCES shoots(id) ON DELETE CASCADE,
  token TEXT NOT NULL,
  snapshot TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_history (
  shoot_id TEXT PRIMARY KEY REFERENCES shoots(id) ON DELETE CASCADE,
  token TEXT NOT NULL,
  snapshot TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS frames (
  id TEXT PRIMARY KEY,
  shoot_id TEXT NOT NULL,
  filename TEXT NOT NULL,
  path TEXT NOT NULL,
  file_hash TEXT,
  file_size INTEGER,
  camera TEXT,
  lens TEXT,
  iso INTEGER,
  shutter TEXT,
  aperture REAL,
  focal REAL,
  captured_at TEXT,
  width INTEGER,
  height INTEGER,
  orientation INTEGER,
  camera_level REAL,
  bit_depth INTEGER,
  compressed INTEGER,
  white_level INTEGER,
  black_level INTEGER,
  wb_rggb TEXT,
  as_shot_temp REAL,
  as_shot_tint REAL,
  preview_only INTEGER DEFAULT 0,
  preview_path TEXT,
  focus_location TEXT,
  release_mode TEXT,
  sequence_number INTEGER,
  group_id TEXT,
  scene_id TEXT,
  eyes TEXT,
  focus REAL,
  blur INTEGER,
  exposure_badge TEXT,
  misfire INTEGER,
  cull_score REAL,
  rating INTEGER,
  pick INTEGER,
  label TEXT,
  reasons TEXT,
  keywords TEXT,
  locked_manual INTEGER DEFAULT 0,
  user_rating INTEGER,
  user_pick INTEGER,
  features_json TEXT,
  sort_index INTEGER,
  edge_risk REAL,
  clip_hi REAL,
  clip_lo REAL,
  open_eye_alternate_id TEXT,
  blink_faces_json TEXT,
  patchable INTEGER DEFAULT 0,
  parent_photo_id TEXT,
  is_retouched_copy INTEGER DEFAULT 0,
  retouch_recipe_json TEXT,
  raf_ev INTEGER NOT NULL DEFAULT 0
);

-- Local review annotations. Never used as approval, training data or a recipe.
CREATE TABLE IF NOT EXISTS studio_light_kept (
  shoot_id TEXT NOT NULL,
  frame_id TEXT NOT NULL,
  stamp TEXT NOT NULL,
  receipt TEXT NOT NULL,
  kept_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (shoot_id, frame_id, stamp)
);
CREATE TRIGGER IF NOT EXISTS forget_studio_light AFTER DELETE ON frames
BEGIN
  DELETE FROM studio_light_kept WHERE frame_id=OLD.id AND shoot_id=OLD.shoot_id;
END;

CREATE TABLE IF NOT EXISTS faces (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  frame_id TEXT NOT NULL,
  shoot_id TEXT NOT NULL,
  face_idx INTEGER,
  person_key TEXT,
  bbox_json TEXT,
  yaw REAL,
  pitch REAL,
  roll REAL,
  eye_open REAL,
  eye_sharp REAL,
  main INTEGER,
  backend TEXT
);

CREATE TABLE IF NOT EXISTS blink_patches (
  id TEXT PRIMARY KEY,
  shoot_id TEXT,
  hero_frame_id TEXT,
  donor_frame_id TEXT,
  person_key TEXT,
  face_idx INTEGER,
  M_json TEXT,
  mask_params_json TEXT,
  gate_json TEXT,
  out_path TEXT,
  proof_path TEXT,
  created_at TEXT,
  undone_at TEXT
);

CREATE TABLE IF NOT EXISTS studio_batch_receipts (
  shoot TEXT NOT NULL,
  batch TEXT NOT NULL,
  operation TEXT NOT NULL,
  state TEXT NOT NULL,
  stamps TEXT NOT NULL,
  sample TEXT,
  saved_count INTEGER,
  PRIMARY KEY(shoot,batch)
);
CREATE TRIGGER IF NOT EXISTS forget_studio_batches AFTER DELETE ON shoots
BEGIN
  DELETE FROM studio_batch_receipts WHERE shoot=OLD.id;
END;

CREATE TABLE IF NOT EXISTS edit_curves (
  frame_id TEXT PRIMARY KEY,
  curves_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transfer_history (
  shoot_id TEXT PRIMARY KEY,
  token TEXT NOT NULL,
  source TEXT NOT NULL,
  action TEXT NOT NULL,
  changes_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS style_corrections (
  version TEXT NOT NULL,
  identity TEXT NOT NULL,
  camera TEXT NOT NULL,
  deltas TEXT NOT NULL,
  origin TEXT NOT NULL DEFAULT 'legacy',
  PRIMARY KEY(version, identity)
);

CREATE TABLE IF NOT EXISTS style_favorites (
  frame_id TEXT PRIMARY KEY,
  token TEXT NOT NULL,
  identity TEXT NOT NULL,
  snapshot TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS style_identity ON style_favorites(identity);
CREATE TRIGGER IF NOT EXISTS remove_style_example AFTER DELETE ON frames
BEGIN
  DELETE FROM style_favorites WHERE frame_id=OLD.id;
END;

CREATE TABLE IF NOT EXISTS predictions (
  frame_id TEXT PRIMARY KEY,
  shoot_id TEXT,
  prediction_id TEXT,
  preset TEXT,
  model_version TEXT,
  sliders_json TEXT,
  guardrails_json TEXT,
  crop_json TEXT,
  before_path TEXT,
  after_path TEXT,
  created_at TEXT
);

CREATE TABLE IF NOT EXISTS overrides (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  frame_id TEXT,
  shoot_id TEXT,
  slider TEXT,
  value REAL,
  previous REAL,
  scope TEXT,
  created_at TEXT
);

CREATE TABLE IF NOT EXISTS pending_starter_batches (
  token TEXT PRIMARY KEY,
  shoot_id TEXT NOT NULL,
  job_id TEXT,
  device INTEGER NOT NULL,
  inode INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  kind TEXT,
  shoot_id TEXT,
  status TEXT,
  progress REAL,
  step TEXT,
  message TEXT,
  error TEXT,
  result_json TEXT,
  created_at TEXT,
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS constraints (
  shoot_id TEXT PRIMARY KEY,
  base_json TEXT,
  locks_json TEXT,
  seed_ids TEXT
);

CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT,
  action TEXT,
  detail TEXT
);

CREATE TABLE IF NOT EXISTS clock_edits (
  id INTEGER PRIMARY KEY, shoot_id TEXT NOT NULL REFERENCES shoots(id) ON DELETE CASCADE,
  revision TEXT NOT NULL, prior TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS photo_retouch_versions (
  id TEXT PRIMARY KEY,
  photo_id TEXT NOT NULL,
  copy_photo_id TEXT,
  version_number INTEGER NOT NULL,
  active_presets_json TEXT NOT NULL,
  layer_cache_dir TEXT,
  retouched_export_path TEXT NOT NULL,
  provider TEXT NOT NULL,
  is_primary_export INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_faces_by_frame ON faces(shoot_id, frame_id);
CREATE INDEX IF NOT EXISTS idx_patches_by_hero ON blink_patches(shoot_id, hero_frame_id, undone_at);
CREATE INDEX IF NOT EXISTS idx_prediction_shoot ON predictions(shoot_id);
CREATE INDEX IF NOT EXISTS idx_picked_shoot ON frames(shoot_id) WHERE pick=1;
CREATE INDEX IF NOT EXISTS idx_frames_shoot ON frames(shoot_id, sort_index);
CREATE INDEX IF NOT EXISTS idx_library_preview ON frames(shoot_id, pick DESC, rating DESC, captured_at, id)
  WHERE preview_path IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_frames_group ON frames(shoot_id, group_id);
CREATE INDEX IF NOT EXISTS idx_retouch_photo ON photo_retouch_versions(photo_id, version_number);
"""


class DB:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.executescript(SCHEMA)
            # Multiple engines can open the same catalog during a batch. Keep
            # schema inspection, migrations and view replacement atomic.
            conn.execute("BEGIN IMMEDIATE")
            if "origin" not in {r[1] for r in conn.execute("PRAGMA table_info(style_corrections)")}:
                conn.execute("ALTER TABLE style_corrections ADD COLUMN origin TEXT NOT NULL DEFAULT 'legacy'")
            if "saved_count" not in {r[1] for r in conn.execute("PRAGMA table_info(studio_batch_receipts)")}:
                conn.execute("ALTER TABLE studio_batch_receipts ADD COLUMN saved_count INTEGER")
            columns = {row[1] for row in conn.execute("PRAGMA table_info(frames)")}
            if "body_key" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN body_key TEXT")
            if "duplicate_of" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN duplicate_of TEXT")
                # Older catalogs recorded the winning filename only in reasons.
                for fid, reasons in conn.execute("SELECT id,reasons FROM frames WHERE reasons LIKE '%Rejected: duplicate of %'").fetchall():
                    try:
                        entries = json.loads(reasons)
                    except ValueError:
                        continue
                    if isinstance(entries, list):
                        for entry in entries:
                            if isinstance(entry, str) and entry.startswith("Rejected: duplicate of "):
                                conn.execute("UPDATE frames SET duplicate_of=? WHERE id=?", (entry.removeprefix("Rejected: duplicate of "), fid))
                                break
            if "pre_sliders_json" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN pre_sliders_json TEXT")
            if "embedding_json" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN embedding_json TEXT")
            if "inbound_json" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN inbound_json TEXT")
            if "open_eye_alternate_id" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN open_eye_alternate_id TEXT")
            if "blink_faces_json" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN blink_faces_json TEXT")
            if "patchable" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN patchable INTEGER DEFAULT 0")
            if "parent_photo_id" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN parent_photo_id TEXT")
            if "is_retouched_copy" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN is_retouched_copy INTEGER DEFAULT 0")
            if "retouch_recipe_json" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN retouch_recipe_json TEXT")
            if "camera_level" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN camera_level REAL")
            if "raf_ev" not in columns:
                conn.execute("ALTER TABLE frames ADD COLUMN raf_ev INTEGER NOT NULL DEFAULT 0")
            pred_columns = {row[1] for row in conn.execute("PRAGMA table_info(predictions)")}
            if "local_json" not in pred_columns:
                conn.execute("ALTER TABLE predictions ADD COLUMN local_json TEXT")
            if "intensity" not in pred_columns:
                conn.execute("ALTER TABLE predictions ADD COLUMN intensity REAL DEFAULT 1.0")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS photo_retouch_versions (
                  id TEXT PRIMARY KEY,
                  photo_id TEXT NOT NULL,
                  copy_photo_id TEXT,
                  version_number INTEGER NOT NULL,
                  active_presets_json TEXT NOT NULL,
                  layer_cache_dir TEXT,
                  retouched_export_path TEXT NOT NULL,
                  provider TEXT NOT NULL,
                  is_primary_export INTEGER NOT NULL DEFAULT 1,
                  created_at TEXT NOT NULL
                )"""
            )
            conn.execute("DROP VIEW IF EXISTS photos")
            conn.execute("CREATE VIEW photos AS SELECT * FROM frames")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS faces (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  frame_id TEXT NOT NULL,
                  shoot_id TEXT NOT NULL,
                  face_idx INTEGER,
                  person_key TEXT,
                  bbox_json TEXT,
                  yaw REAL,
                  pitch REAL,
                  roll REAL,
                  eye_open REAL,
                  eye_sharp REAL,
                  main INTEGER,
                  backend TEXT
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS blink_patches (
                  id TEXT PRIMARY KEY,
                  shoot_id TEXT,
                  hero_frame_id TEXT,
                  donor_frame_id TEXT,
                  person_key TEXT,
                  face_idx INTEGER,
                  M_json TEXT,
                  mask_params_json TEXT,
                  gate_json TEXT,
                  out_path TEXT,
                  proof_path TEXT,
                  created_at TEXT,
                  undone_at TEXT
                )"""
            )

            self._repair_sidecar_orientation(conn)

    @staticmethod
    def _repair_sidecar_orientation(conn: sqlite3.Connection) -> None:
        """Upgrade only recipes demonstrably imported in sensor coordinates."""
        from .geometry import recipe_from_lightroom, relative_orientation

        for fid, source, packet, crop in conn.execute(
            """SELECT f.id, f.orientation, f.inbound_json, p.crop_json
               FROM frames f LEFT JOIN predictions p ON p.frame_id=f.id
               WHERE f.orientation BETWEEN 2 AND 8 AND f.inbound_json IS NOT NULL
               AND instr(f.inbound_json, '"orientation_basis"')=0"""
        ).fetchall():
            try:
                inbound = json.loads(packet)
                if not isinstance(inbound, dict) or inbound.get("orientation") not in range(1, 9):
                    continue
                absolute = inbound["orientation"]
                sliders = inbound.get("crop_sliders") or {}
                old = recipe_from_lightroom(sliders, absolute)
                if old != inbound.get("recipe"):
                    continue
                new = recipe_from_lightroom(sliders, relative_orientation(source, absolute))
                current = json.loads(crop) if crop else None
            except (ValueError, TypeError, OverflowError, AttributeError):
                continue
            inbound.update(recipe=new, orientation_basis="display")
            conn.execute("UPDATE frames SET inbound_json=? WHERE id=?", (json.dumps(inbound), fid))
            # Keep deliberate crop/rotation/heal changes. Only invalidate the
            # derived review JPEG. The before image and original are untouched.
            if current == old and old["user"]:
                conn.execute("UPDATE predictions SET crop_json=?, after_path=NULL WHERE frame_id=?",
                             (json.dumps(new), fid))

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    @contextmanager
    def transaction(self):
        """Keep a dependent read and its updates under one SQLite write lock."""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            yield conn

    def library_rows(self) -> list[dict]:
        """Fetch only the header and a bounded set of cover candidates per shoot."""
        with self._lock, self._connect() as conn:
            rows = [dict(r) for r in conn.execute(
                """SELECT s.*, f.id AS chosen_cover, w.workflow, COALESCE(w.finished,0) AS finished,
                   (SELECT COUNT(*) FROM frames WHERE shoot_id=s.id AND pick=1) AS pick_count,
                   (SELECT COUNT(*) FROM predictions WHERE shoot_id=s.id) AS edited_count
                   FROM shoots s
                   LEFT JOIN shoot_workflows w ON w.shoot_id=s.id
                   LEFT JOIN shoot_covers c ON c.shoot_id=s.id
                   LEFT JOIN frames f ON f.id=c.frame_id AND f.shoot_id=s.id AND f.preview_path IS NOT NULL
                   ORDER BY s.created_at DESC""")]
            for row in rows:
                # The index stops a large wedding from materializing every frame.
                # Always include the chosen photograph, even if it ranks below the shortlist.
                candidates = conn.execute(
                    """SELECT id,group_id,file_hash,duplicate_of,pick,blur,misfire,eyes,scene_id
                       FROM frames WHERE shoot_id=? AND preview_path IS NOT NULL
                       ORDER BY pick DESC, rating DESC, captured_at, id LIMIT 48""", (row["id"],)).fetchall()
                if row["chosen_cover"]:
                    lead = conn.execute(
                        """SELECT id,group_id,file_hash,duplicate_of,pick,blur,misfire,eyes,scene_id
                           FROM frames WHERE id=? AND shoot_id=?""", (row["chosen_cover"], row["id"])).fetchone()
                    if lead:
                        candidates.insert(0, lead)
                covers = _library_covers(candidates, row["chosen_cover"])
                row.update(covers=covers, cover_id=covers[0] if covers else None)
        return rows

    def execute(self, sql: str, args: tuple = ()) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(sql, args)

    def executemany(self, sql: str, rows: list[tuple]) -> None:
        with self._lock, self._connect() as conn:
            conn.executemany(sql, rows)

    def query(self, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            return [dict(row) for row in conn.execute(sql, args)]

    def query_one(self, sql: str, args: tuple = ()) -> dict[str, Any] | None:
        rows = self.query(sql, args)
        return rows[0] if rows else None

def _library_covers(candidates: list[sqlite3.Row], chosen: str | None) -> list[str]:
    """Prefer distinct scenes, then different bursts. Leave space rather than repeat a moment."""
    if not candidates:
        return []
    clean = [r for r in candidates if (r["pick"] or 0) >= 0 and not (
        r["duplicate_of"] or r["blur"] or r["misfire"] or r["eyes"] == "closed")]
    lead = candidates[0] if chosen or not clean else clean[0]
    selected = [lead]
    for distinct_scene in (True, False):
        for row in clean:
            if any(row["id"] == other["id"] or row["id"] == other["duplicate_of"] or
                   any(row[k] and row[k] == other[k] for k in ("file_hash", "group_id")) or
                   (distinct_scene and row["scene_id"] == other["scene_id"]) for other in selected):
                continue
            selected.append(row)
            if len(selected) == 3:
                break
        if len(selected) == 3:
            break
    return [r["id"] for r in selected]
