"""Small, reversible adjustments from individually corrected, delivered RAWs."""
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median
from uuid import uuid4

from .raw_decode import RAW_SUFFIXES

# Bias limits are much smaller than slider travel. Per-camera and per-profile.
LIMITS = {"Exposure2012": .45, "Temperature": 400, "Tint": 5,
          "Contrast2012": 10, "Highlights2012": 12, "Shadows2012": 12,
          "Blacks2012": 8, "Whites2012": 8, "Vibrance": 8, "Saturation": 8,
          "Texture": 8, "Clarity2012": 8}
MINIMUM = 3


def _config(conn):
    row = conn.execute("SELECT value FROM settings WHERE key='learn_on_delivery'").fetchone()
    return json.loads(row[0]) if row else {"enabled": False}


def configure(db, enabled, reset=False):
    if type(enabled) is not bool or type(reset) is not bool:
        raise ValueError("Choose whether to learn from deliveries.")
    with db.transaction() as conn:
        if reset:
            conn.execute("DELETE FROM style_corrections")
        config = {"enabled": enabled, "revision": uuid4().hex}
        conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('learn_on_delivery',?)",
                     (json.dumps(config),))


def status(db, version):
    row = db.query_one("SELECT value FROM settings WHERE key='learn_on_delivery'")
    count = db.query_one("SELECT count(*) AS n FROM style_corrections WHERE version=?", (version,))
    return {"enabled": bool(row and json.loads(row["value"])["enabled"]),
            "examples": count["n"], "minimum": MINIMUM}


def _snapshot(conn, shoot, selected):
    items = conn.execute("""SELECT p.frame_id, p.prediction_id, p.model_version, p.sliders_json,
                            f.camera, f.file_hash, f.path, c.rowid, c.deltas FROM predictions p
                            JOIN frames f ON f.id=p.frame_id AND f.shoot_id=p.shoot_id
                            LEFT JOIN style_corrections c ON c.version=p.model_version AND c.identity=f.file_hash
                            WHERE p.shoot_id=? AND p.preset LIKE 'ey@%' AND p.intensity=1
                            AND p.model_version LIKE 'personal-%' AND f.file_hash IS NOT NULL
                            AND f.camera IS NOT NULL AND f.inbound_json IS NULL
                            AND (c.origin IS NULL OR c.origin='delivery')
                            AND instr(p.sliders_json,'individual_value') > 0""", (shoot,))
    return {row[0]: tuple(row) for row in items if (selected is None or row[0] in selected)
            and Path(row[6] or "").suffix.lower() in RAW_SUFFIXES
            and row[4] != "JPEG" and row[5] and "manual-after" in row[3]}


def _revision(row):
    return hashlib.sha256(json.dumps(row, ensure_ascii=False).encode()).digest()


def capture_delivery(conn, shoot, payload):
    """Bind consent and per-frame corrections to the job creation transaction."""
    if payload.get("resume_job"):
        return None
    config = _config(conn)
    if config.get("enabled") is not True:
        return None
    ids = payload.get("frame_ids")
    rows = _snapshot(conn, shoot, set(ids) if ids is not None else None)
    # Keep only the revision while the job waits. No retained slider packets.
    return config, {fid: _revision(row) for fid, row in rows.items()}


def begin(db, shoot, payload):
    with db.transaction() as conn:
        return capture_delivery(conn, shoot, payload)


def _corrections(rows):
    deltas = {}
    for row in rows:
        name = row["name"]
        if (name not in LIMITS or row.get("locked") or row.get("source") != "manual-after"
                or row.get("override") is None or row["value"] != row["override"]
                or row.get("individual_value") != row["value"]):
            continue
        # Include the offset already used, so later corrections do not train
        # against a moving baseline or repeatedly add the same adjustment.
        delta = row["value"] - row["predicted"] + row.get("learned", 0)
        if math.isfinite(delta):
            limit = LIMITS[name]
            deltas[name] = max(-limit, min(delta, limit))
    return deltas


def complete(db, shoot, capture, result):
    if (not capture or not capture[1] or any(result.get(k) for k in
            ("remaining", "skipped", "low_space", "cancelled", "gallery_error"))
            or not isinstance(result.get("files"), list)
            or not isinstance(result.get("origins"), list)
            or len(result["files"]) != len(result["origins"])):
        return
    delivered = {fid for path, fid in zip(result["files"], result["origins"])
                 if isinstance(fid, str) and str(path).lower().endswith((".jpg", ".jpeg", ".tif", ".tiff"))}
    if not delivered:
        return
    config, before = capture
    with db.transaction() as conn:
        if _config(conn) != config:
            return
        for fid, current in _snapshot(conn, shoot, before).items():
            if fid not in delivered or _revision(current) != before[fid]:
                continue
            _, _, version, sliders, camera, identity = current[:6]
            values = _corrections(json.loads(sliders))
            if values:
                # An automatic vote must never replace an approved Lightroom
                # return or a historical correction of unknown provenance.
                conn.execute("""INSERT INTO style_corrections
                    (version,identity,camera,deltas,origin) VALUES (?,?,?,?,'delivery')
                    ON CONFLICT(version,identity) DO UPDATE SET
                    camera=excluded.camera,deltas=excluded.deltas
                    WHERE style_corrections.origin='delivery'""",
                    (version, identity, camera, json.dumps(values)))


def adjustments(db, version):
    if not version.startswith("personal-"):
        return {}
    with db.transaction() as conn:
        if not _config(conn)["enabled"]:
            return {}
        samples = conn.execute("""SELECT camera,deltas FROM style_corrections
                                  WHERE version=? ORDER BY rowid DESC LIMIT 500""", (version,)).fetchall()
    groups = defaultdict(lambda: defaultdict(list))
    for camera, entry in samples:
        for name, value in json.loads(entry).items():
            if name in LIMITS and math.isfinite(value):
                groups[camera][name].append(value)
    # Require repeat evidence for each control. Shrink small samples toward zero.
    return {camera: {k: median(v)*len(v)/(len(v)+5) for k, v in fields.items() if len(v) >= MINIMUM}
            for camera, fields in groups.items()}


def returned_xmp(db, body, *, approve=False):
    """Review a returned Studio Y sidecar, then approve its exact revision once."""
    from .raw_decode import content_hash, file_hash, file_identity
    from .training_edits import local_file, read_sidecar
    from .xmp import find_sidecar, format_crs

    ids = (body.get("frame_id"), body.get("prediction_id"))
    if not all(isinstance(value, str) and value for value in ids):
        raise ValueError("Choose a photo and its current prediction.")
    if approve and body.get("approved") is not True:
        raise ValueError("Approve the reviewed settings first.")
    sql = """SELECT p.model_version, p.sliders_json, f.camera, f.file_hash, f.path
             FROM predictions p JOIN frames f ON p.frame_id=f.id AND p.shoot_id=f.shoot_id
             WHERE f.id=? AND p.prediction_id=? AND p.preset LIKE 'ey@%' AND p.intensity=1
             AND p.model_version LIKE 'personal-%' AND f.inbound_json IS NULL"""
    with db.transaction() as conn:
        config = _config(conn)
        entry = conn.execute(sql, ids).fetchone()
        if not config["enabled"] or not entry:
            raise ValueError("Enable learning and choose a current personal RAW prediction.")
        snapshot = tuple(entry)
    version, sliders, camera, identity, path = snapshot
    raw = Path(path or "")
    if (not identity or not camera or camera == "JPEG" or raw.suffix.lower() not in RAW_SUFFIXES
            or not local_file(raw)):
        raise ValueError("Choose an available original RAW.")
    sidecar = find_sidecar(raw)
    if not sidecar:
        raise ValueError("No adjacent XMP found.")
    before = file_identity(raw), file_identity(sidecar)
    # Full hashing happens outside the database write lock.
    digest = content_hash(raw)
    if (digest if identity.startswith("sha256:") else file_hash(raw)) != identity:
        raise ValueError("Original changed since import.")
    edit, data = read_sidecar(sidecar, prediction_id=ids[1])
    corrections = {}
    for row in json.loads(sliders):
        name = row["name"]
        if name not in LIMITS or row.get("locked") or name not in edit.values:
            continue
        returned = edit.values[name]
        proposed = float(format_crs(name, row["predicted"]))
        if proposed == returned:
            continue
        delta = returned - proposed + row.get("learned", 0.)
        if math.isfinite(delta):
            corrections[name] = max(-LIMITS[name], min(delta, LIMITS[name]))
    if not corrections:
        raise ValueError("No changed, unlocked controls to learn.")
    with db.transaction() as conn:
        current = conn.execute(sql, ids).fetchone()
        if (not current or tuple(current) != snapshot or config != _config(conn)
                or before != (file_identity(raw), file_identity(sidecar))):
            raise ValueError("Photo or learning settings changed. Review it again.")
        existing = conn.execute("SELECT rowid,origin,deltas FROM style_corrections WHERE version=? AND identity=?",
                                (version, identity)).fetchone()
        state = [ids, snapshot, config, before, digest, tuple(existing) if existing else None]
        revision = hashlib.sha256(json.dumps(state).encode()+data).hexdigest()
        if approve:
            if revision != body.get("revision"):
                raise ValueError("Review the current XMP before approving it.")
            conn.execute("""INSERT OR REPLACE INTO style_corrections
                         (version,identity,camera,deltas,origin) VALUES (?,?,?,?,'lightroom')""",
                         (version, identity, camera, json.dumps(corrections)))
    return {"approved": approve, "revision": revision, "corrections": corrections,
            "profile": version, "local_adjustments_excluded": edit.local_adjustments}
