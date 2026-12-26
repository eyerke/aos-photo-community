"""Explicit local training examples, independent of client picks and ratings."""
import json
import math
from uuid import uuid4

from .train import KEY_SLIDERS, pack_features, signals_from_frame


def save(db, frame_id, body):
    with db.transaction() as conn:
        current = conn.execute("SELECT token FROM style_favorites WHERE frame_id=?", (frame_id,)).fetchone()
        if (current[0] if current else None) != body.get("token"):
            raise ValueError("This favorite changed. Reopen the photo to refresh it.")
        if body.get("favorite") is False:
            conn.execute("DELETE FROM style_favorites WHERE frame_id=?", (frame_id,))
            return None
        if body.get("favorite") is not True:
            raise ValueError("Choose whether to save this edit.")
        row = conn.execute("""SELECT f.*, p.prediction_id, p.sliders_json FROM frames f
                              JOIN predictions p ON p.frame_id=f.id WHERE f.id=?""", (frame_id,)).fetchone()
        if not row or not row["prediction_id"] or row["prediction_id"] != body.get("prediction_id"):
            raise ValueError("Wait for this photo to finish editing and try again.")
        frame = dict(row)
        values = {s["name"]: s["value"] for s in json.loads(row["sliders_json"]) if s["name"] in KEY_SLIDERS}
        if len(values) != len(KEY_SLIDERS) or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values.values()):
            raise ValueError("This edit is missing training values.")
        shown = body.get("values")
        if not isinstance(shown, dict) or any(shown.get(k) != v for k,v in values.items()):
            raise ValueError("The sliders changed. Refresh this photo before saving it.")
        features = json.loads(frame["features_json"] or "[]")
        if not features or not frame.get("file_hash") or not frame.get("preview_path"):
            raise ValueError("This photo needs an imported preview to train your style.")
        frame["mean_luma"] = features[0]
        signals = signals_from_frame(frame, catalog="personal")
        embedding = json.loads(frame.get("embedding_json") or "{}") or {}
        snapshot = dict(sliders=values, signals=signals, engine_features=features,
                        dinov2=embedding.get("dinov2") or [], openclip=embedding.get("openclip") or [])
        token = uuid4().hex
        conn.execute("INSERT OR REPLACE INTO style_favorites(frame_id,token,identity,snapshot) VALUES (?,?,?,?)",
                     (frame_id, token, frame["file_hash"], json.dumps(snapshot, allow_nan=False)))
        return token


def count(db):
    return db.query_one("SELECT COUNT(DISTINCT identity) AS n FROM style_favorites")["n"]


def training_rows(db):
    # A reimport with the same ingest fingerprint contributes only its newest vote.
    snapshots = db.query("""SELECT snapshot FROM style_favorites WHERE rowid IN
                            (SELECT MAX(rowid) FROM style_favorites GROUP BY identity) ORDER BY rowid""")
    rows = []
    for item in snapshots:
        data = json.loads(item["snapshot"])
        features = pack_features(data["engine_features"], data.pop("dinov2"), data.pop("openclip"), data["signals"])
        rows.append(dict(data, features=features, group="favorites", relevance=1,
                         pixels_available=True, catalog="personal"))
    return rows
