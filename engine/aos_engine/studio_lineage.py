"""Frame-scoped Studio recipe history. Record only approved catalog writes."""

import json
import zlib
from hashlib import sha256
from pathlib import Path

FIELDS = ("sliders_json", "local_json", "crop_json")
LIMIT = 32
NAMES = {
    "Exposure2012": "Brightness",
    "Temperature": "Warmth",
    "Tint": "Tint",
    "Contrast2012": "Contrast",
    "Highlights2012": "Highlights",
    "Shadows2012": "Shadows",
    "Vibrance": "Vibrance",
    "Texture": "Texture",
    "Clarity2012": "Clarity",
    "Saturation": "Saturation",
}


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS studio_lineage(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, shoot TEXT NOT NULL, frame TEXT NOT NULL,
        stamp TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        summary TEXT NOT NULL, prior TEXT NOT NULL, resulting TEXT NOT NULL, recipe BLOB NOT NULL)""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS lineage_photo ON studio_lineage(shoot,frame,seq)"
    )
    db.execute("""CREATE TRIGGER IF NOT EXISTS forget_studio_photo AFTER DELETE ON frames
                BEGIN DELETE FROM studio_lineage WHERE frame=OLD.id AND shoot=OLD.shoot_id; END""")


def digest(db, sid, fid, prediction, grade):
    # Fold in expression repair and source identity. A cache re-render alone is harmless.
    row = db.execute(
        "SELECT path,orientation FROM frames WHERE id=? AND shoot_id=?", (fid, sid)
    ).fetchone()
    patches = [
        r[0]
        for r in db.execute(
            "SELECT id FROM blink_patches WHERE hero_frame_id=? AND shoot_id=? AND undone_at IS NULL ORDER BY id",
            (fid, sid),
        )
    ]
    return sha256(
        json.dumps([prediction, grade, list(row), patches], sort_keys=True).encode()
    ).hexdigest()


def take(raw, color):
    return {**{k: raw.get(k) for k in FIELDS}, "color": color}


def describe(old, new):
    before = {r["name"]: r["value"] for r in json.loads(old["sliders_json"])}
    lines = []
    for row in json.loads(new["sliders_json"]):
        name = row["name"]
        if name in NAMES and name in before and row["value"] != before[name]:
            lines.append(
                f"{NAMES[name]} {row['value'] - before[name]:+.2f}".rstrip("0").rstrip(
                    "."
                )
            )
    for field, label in [
        ("local_json", "Selective adjustments"),
        ("crop_json", "Framing and angle"),
        ("color", "Color and finish"),
    ]:
        if old[field] != new[field]:
            if field == "local_json":
                from .studio_color_proof import KEY

                a, b = [json.loads(row[field] or "{}") or {} for row in (old, new)]
                if (
                    isinstance(a, dict)
                    and isinstance(b, dict)
                    and a.pop(KEY, None) != b.pop(KEY, None)
                ):
                    lines.append("Lightroom white balance")
                    if a == b:
                        continue
            lines.append(label)
    return lines


def record(db, sid, item, raw, color, undo, count):
    fid = item["frame"]
    old = take(raw, color)
    new = old.copy()
    dest = "old" if undo else "new"
    if item.get("restore"):
        new.update(item[dest])
    elif not item.get("grade"):
        key = (
            "crop_json"
            if item.get("geometry")
            else "local_json"
            if item.get("local")
            else "sliders_json"
        )
        new[key] = item[dest]
    if item.get("grade") or item.get("mix"):
        new["color"] = item.get("mix", item)[dest]
    prior = digest(db, sid, fid, item["after" if undo else "before"], color)
    resulting = digest(db, sid, fid, item["before" if undo else "after"], new["color"])
    if item.get("restore") and prior != item["end" if undo else "start"]:
        raise ValueError("Photo or finish changed. Reopen its history.")
    label = item.get("label", "Studio edit")
    summary = {
        "label": ("Undo · " if undo else "") + label,
        "changes": describe(old, new),
        "count": count,
        "undo": undo,
        "restore": bool(item.get("restore")),
    }
    db.execute(
        "INSERT INTO studio_lineage(shoot,frame,summary,prior,resulting,recipe) VALUES(?,?,?,?,?,?)",
        (
            sid,
            fid,
            json.dumps(summary),
            prior,
            resulting,
            zlib.compress(json.dumps(old).encode(), 1),
        ),
    )
    db.execute(
        """DELETE FROM studio_lineage WHERE shoot=? AND frame=? AND seq<=(
        SELECT seq FROM studio_lineage WHERE shoot=? AND frame=? ORDER BY seq DESC LIMIT 1 OFFSET ?)""",
        (sid, fid, sid, fid, LIMIT),
    )


def receipts(e, sid, fid):
    # Never guess an association from file order, a basename or a partial job.
    # The existing receipt endpoint checks the exact file identity on preview.
    rows = e.db.query(
        """
        SELECT r.id, r.updated_at, orig.key AS position,
            json_extract(r.result_json, '$.files['||orig.key||']') AS filename
        FROM (SELECT id, updated_at, result_json FROM jobs WHERE kind='export'
            AND status='done' AND shoot_id=? AND json_valid(result_json)
            ORDER BY rowid DESC LIMIT 32) AS r
        JOIN json_each(r.result_json,'$.origins') AS orig
        WHERE orig.value=? AND orig.type='text' AND typeof(orig.key)='integer'
            AND coalesce(json_array_length(r.result_json,'$.remaining'),0)=0
            AND coalesce(json_array_length(r.result_json,'$.skipped'),0)=0
            AND NOT coalesce(json_extract(r.result_json,'$.cancelled'),0)
            AND NOT coalesce(json_extract(r.result_json,'$.low_space'),0)
        ORDER BY r.updated_at DESC, orig.key LIMIT 12""",
        (sid, fid),
    )
    return [
        {
            "job": r["id"],
            "index": r["position"],
            "at": r["updated_at"],
            "name": Path(r["filename"]).name,
        }
        for r in rows
        if isinstance(r["filename"], str)
    ]


def overview(changes, sid, fid, *, external=False, revision=None):
    from .studio_edits import fingerprint

    e = changes.e
    with e._preview_lock:
        owner = e.db.query_one(
            "SELECT pick,misfire,inbound_json FROM frames WHERE id=? AND shoot_id=?",
            (fid, sid),
        )
        if not owner:
            raise ValueError("Choose a photo from this shoot.")
        raw = e.db.query_one(
            "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
        )
        allowed = bool(
            raw
            and not owner["inbound_json"]
            and not owner["misfire"]
            and owner["pick"] != -1
        )
        color = changes._read_grade(sid, fid)
        with e.db.transaction() as db:
            current = digest(db, sid, fid, fingerprint(raw), color) if raw else None
            pointer = current
            rows = db.execute(
                "SELECT seq,stamp,summary,prior,resulting FROM studio_lineage WHERE shoot=? AND frame=? ORDER BY seq DESC LIMIT ?",
                (sid, fid, LIMIT),
            ).fetchall()
            events = []
            for seq, stamp, summary, prior, result in rows:
                allowed = allowed and pointer == result
                pointer = prior
                event = json.loads(summary)
                if external:
                    events.append(
                        {k: event[k] for k in ("changes", "count", "undo", "restore")}
                    )
                    continue
                can_restore = allowed and prior != current
                events.append(
                    dict(
                        event,
                        id=seq,
                        at=stamp,
                        available=can_restore,
                        identical=current == prior,
                    )
                )
                if seq == revision and can_restore:
                    saved = db.execute(
                        "SELECT recipe FROM studio_lineage WHERE shoot=? AND frame=? AND seq=?",
                        (sid, fid, seq),
                    ).fetchone()
                    target = json.loads(zlib.decompress(saved[0]))
                    if (
                        digest(
                            db,
                            sid,
                            fid,
                            fingerprint({**raw, **{k: target[k] for k in FIELDS}}),
                            target["color"],
                        )
                        != prior
                    ):
                        raise ValueError("This version cannot be verified.")
                    return raw, color, current, prior, target
        if revision is not None:
            raise ValueError(
                "This version is unavailable or the photo changed. Check history again."
            )
        if external:
            return events
        pred = raw or {}
        return {
            "model": pred.get("model_version"),
            "preset": pred.get("preset"),
            "imported": bool(owner["inbound_json"]),
            "events": events,
            "exports": receipts(e, sid, fid),
            "outside": bool(rows and current != rows[0]["resulting"]),
            "edited": bool(raw),
        }


def preview(changes, sid, body):
    from .studio_edits import fingerprint

    fid = body["frame"]
    revision = body.get("revision")
    if type(revision) != int or body["scope"] != "frame":
        raise ValueError("Review one earlier version on this photo.")
    raw, color, current, prior, target = overview(changes, sid, fid, revision=revision)
    old = {k: raw[k] for k in FIELDS}
    new = {k: target[k] for k in FIELDS}
    proof = changes._proof(fid, "studio_restore", 0, new, studio_color=target["color"])
    if not proof:
        raise ValueError("Preview busy. Reopen the photo to try again.")
    item = {
        "frame": fid,
        "restore": True,
        "label": "Restored an earlier edit",
        "old": old,
        "new": new,
        "before": fingerprint(raw),
        "after": fingerprint(dict(raw, **new)),
        "start": current,
        "end": prior,
    }
    if color != target["color"]:
        item["mix"] = {"old": color, "new": target["color"]}
    return changes._save(
        sid,
        [fid],
        "frame",
        [item],
        None,
        "history",
        proof,
        {
            "before": 0,
            "after": 0,
            "effect": True,
            "restored": describe(take(raw, color), target),
        },
    )
