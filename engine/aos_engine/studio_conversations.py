"""Local Studio chats. Store transcripts and reusable direction, never actions or approval handles."""

from __future__ import annotations

import base64
import json
import math
import re
import secrets
import time
from io import BytesIO

from PIL import Image, ImageOps

from . import studio_profiles
from . import studio_story as story
from .studio_edits import LIMITS, fingerprint

CONFLICT = (
    "This conversation changed in another window. Reopen it or save a separate copy."
)
MISSING = "This item is no longer available in this workspace."
ID = re.compile(r"[a-f0-9]{32}")
SECRET = re.compile(
    r"(?i)(?:\b(?:sk-(?:proj-|svcacct-)?|gh[pousr]_|github_pat_|xox[baprs]-)[\w.-]{10,}|\b(?:bearer|api[ _-]?key|access[ _-]?token|password)\s*[:= ]\s*\S+|data:image/\S+|[a-f0-9]{40,})"
)
TYPES = ("chat", "project", "agent")
DEFAULT = {
    "instructions": "",
    "level": "",
    "profile": "",
    "project": "",
    "agent": "",
    "examples": [],
}


def clean(value, size):
    if not isinstance(value, str) or len(value) > size or "\x00" in value:
        raise ValueError("Check the length of your message.")
    return SECRET.sub("[private]", value).strip()


def _key(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(MISSING)
    return value


def _same(db, sid):
    if (
        not isinstance(sid, str)
        or sid
        and not db.execute("SELECT 1 FROM shoots WHERE id=?", (sid,)).fetchone()
    ):
        raise ValueError("Open this shoot again.")


def _read(db, sid, key):
    row = db.execute(
        "SELECT * FROM studio_threads WHERE id=? AND (shoot=? OR kind='agent')",
        (_key(key), sid),
    ).fetchone()
    if row is None:
        raise ValueError(MISSING)
    return row


def _view(row, *, open_chat=False):
    out = {
        k: row[k]
        for k in (
            "id",
            "kind",
            "title",
            "updated",
            "version",
            "archived",
            "pinned",
            "summary",
            "count",
            "frame",
        )
    }
    out["setup"] = json.loads(row["setup"])
    if open_chat:
        out["events"] = json.loads(row["events"])
    return out


def _upload(encoded):
    if not isinstance(encoded, str) or len(encoded) > 2_800_000:
        raise ValueError("Use a smaller reference photo.")
    try:
        with Image.open(BytesIO(base64.b64decode(encoded, validate=True))) as im:
            if (
                im.format not in ("JPEG", "PNG", "WEBP")
                or max(im.size) > 2048
                or getattr(im, "is_animated", False)
            ):
                raise ValueError
            img = ImageOps.exif_transpose(im).convert("RGB")
            img.thumbnail((1280, 1280))
            img.info.clear()
            out = BytesIO()
            img.save(out, "JPEG", quality=91)
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("Choose a JPEG, PNG or WebP example photo.") from exc


def _moves(value):
    if (
        not isinstance(value, dict)
        or not value
        or any(
            key not in LIMITS
            or type(n) not in (float, int)
            or not math.isfinite(n)
            or not 0 < abs(n) <= LIMITS[key]
            for key, n in value.items()
        )
    ):
        raise ValueError("Check the saved adjustments.")
    return dict(value)


def _seed(value):
    """An assistant may carry small relative moves, never a photo or a write ticket."""
    if (
        not isinstance(value, dict)
        or set(value) != {"v", "origin", "changes", "held"}
        or type(value["v"]) is not int
        or value["v"] != 1
        or value["origin"] not in ("preview", "applied")
    ):
        raise ValueError("Choose a supported version of the assistant settings.")
    moves = _moves(value["changes"])
    held = value["held"]
    if (
        not isinstance(held, list)
        or len(held) > len(LIMITS)
        or any(not isinstance(k, str) or k not in LIMITS or k in moves for k in held)
        or len(set(held)) != len(held)
    ):
        raise ValueError("Review the settings to keep before saving this assistant.")
    return {"v": 1, "origin": value["origin"], "changes": moves, "held": list(held)}


def try_assistant(changes, sid, body):
    """Render the actual recipe on one eligible photo, leaving Apply and Undo alone."""
    if (
        set(body) != {"action", "frame", "seed"}
        or not isinstance(body["frame"], str)
        or not body["frame"]
    ):
        raise ValueError("Choose a single edited photo to test your assistant.")
    recipe = _seed(body["seed"])
    fid = body["frame"]

    def snapshot():
        pred = changes.e.db.query_one(
            """SELECT p.* FROM predictions p JOIN frames f ON p.frame_id=f.id
               WHERE p.shoot_id=? AND f.shoot_id=? AND f.id=?
               AND COALESCE(f.pick,0)!=-1 AND COALESCE(f.misfire,0)=0
               AND COALESCE(f.inbound_json,'')=''""",
            (sid, sid, fid),
        )
        if pred is None:
            raise ValueError("Choose another edited photo without imported edits.")
        return fingerprint(pred)

    before = snapshot()
    sample = changes.preview(
        sid,
        {
            "frame": fid,
            "scope": "frame",
            "changes": recipe["changes"],
            "preserve": recipe["held"],
        },
        dry=True,
    )
    if snapshot() != before:
        raise ValueError("This photo changed. Try it again.")
    return {"frame": fid, "proof": sample["proof"], "effective": sample["effective"]}


def _holds(held):
    if (
        not isinstance(held, list)
        or len(held) > len(LIMITS)
        or any(not isinstance(k, str) or k not in LIMITS for k in held)
        or len(set(held)) != len(held)
    ):
        raise ValueError("Check the protected settings.")
    return list(held)


def _versions(record):
    issue = "Choose a saved comparison of two to eight versions."
    if not isinstance(record, dict) or set(record) - {"against"} != {
        "takes",
        "take",
        "base",
        "prints",
        "held",
    }:
        raise ValueError(issue)
    takes, take, prints = record["takes"], record["take"], record["prints"]
    if (
        not isinstance(takes, list)
        or not 2 <= len(takes) <= 8
        or type(take) is not int
        or not 1 <= take <= len(takes)
        or not isinstance(prints, list)
        or len(prints) != len(takes)
        or any(
            not isinstance(d, str) or not re.fullmatch("[0-9a-f]{64}", d)
            for d in [record["base"], *prints]
        )
    ):
        raise ValueError(issue)
    against = record.get("against")
    if "against" in record and (
        type(against) is not int or not 1 <= against <= len(takes) or against == take
    ):
        raise ValueError(issue)
    held = _holds(record["held"])
    moves = [_moves(recipe) for recipe in takes]
    if any(set(held).intersection(m) or m in moves[:i] for i, m in enumerate(moves)):
        raise ValueError(issue)
    return {
        "takes": moves,
        "take": take,
        **({"against": against} if against else {}),
        "prints": prints,
        "base": record["base"],
        "held": held,
    }


def reopen_versions(changes, sid, body):
    """Rebuild one stored comparison. Publish a single fresh approval only after all proofs agree."""
    if (
        set(body) != {"action", "id", "version", "through", "frame", "take", "preserve"}
        or any(type(body[k]) is not int for k in ("version", "through", "take"))
        or not isinstance(body["frame"], str)
    ):
        raise ValueError("Choose a saved comparison on one photo.")
    key = _key(body["id"])
    fid, through, index = body["frame"], body["through"], body["take"]
    with changes.e.db.transaction() as db:
        row = _read(db, sid, key)
        if (
            row["kind"] != "chat"
            or row["archived"]
            or row["version"] != body["version"]
            or not 1 <= through <= row["count"]
        ):
            raise ValueError(CONFLICT)
        turn = json.loads(row["events"])[through - 1]
        if turn.get("frame") != fid or turn.get("role") != "studio":
            raise ValueError("Return to the photo used for this comparison.")
        saved = _versions(turn.get("versions"))
    if not 1 <= index <= len(saved["takes"]):
        raise ValueError("Choose one of the saved versions.")
    held = sorted(set(_holds(body["preserve"])).union(saved["held"]))
    if any(set(held).intersection(m) for m in saved["takes"]):
        raise ValueError(
            "Your current instructions protect a setting in this comparison. Check the chat settings first."
        )

    with story.LOCK:
        pending = changes.pending
        prior = tuple(pending)

    def verify(plan=None):
        if pending is not changes.pending or prior != tuple(changes.pending):
            raise ValueError("Another preview changed. Reopen the comparison.")
        if not changes.e.db.query_one(
            "SELECT 1 FROM studio_threads WHERE id=? AND shoot=? AND version=? AND archived=0",
            (key, sid, body["version"]),
        ):
            raise ValueError(CONFLICT)
        pred = changes.e.db.query_one(
            """SELECT p.* FROM predictions p JOIN frames f ON p.frame_id=f.id
               WHERE p.shoot_id=? AND f.shoot_id=? AND f.id=? AND COALESCE(f.pick,0)!=-1
               AND COALESCE(f.misfire,0)=0 AND COALESCE(f.inbound_json,'')=''""",
            (sid, sid, fid),
        )
        if (
            not pred
            or fingerprint(pred) != saved["base"]
            or plan is not None
            and (
                len(plan) != 1
                or plan[0]["before"] != saved["base"]
                or plan[0]["frame"] != fid
            )
        ):
            raise ValueError(
                "This photo changed since the comparison. Start a new preview from the current edit."
            )

    # Never hold the catalog transaction or the pending lock during a render.
    # Non-selected versions are read-only and never replace another pending edit.
    images = {}
    request = {"frame": fid, "scope": "frame", "preserve": held}
    order = [i for i in range(len(saved["takes"])) if i != index - 1]
    for i in [*order, index - 1]:
        with story.LOCK:
            verify()
        selected = i == index - 1
        result = changes.preview(
            sid,
            dict(request, changes=saved["takes"][i]),
            dry=not selected,
            expected=saved["prints"][i],
            reopening=(saved, verify),
        )
        if not selected:
            images[str(i + 1)] = result["proof"]
    return dict(result, comparisons=images)


def _selection(record):
    """A local bookmark is a list of photos with restrictions, never a recipe."""
    message = "Save only a list of photos and the settings to protect."
    if not isinstance(record, dict) or set(record) != {"ids", "count", "part", "held"}:
        raise ValueError(message)
    ids, count, held = record["ids"], record["count"], record["held"]
    if (
        type(count) is not int
        or not 1 <= count <= 1000
        or not isinstance(ids, list)
        or len(ids) > count
        or any(not isinstance(i, str) or not 1 <= len(i) <= 128 for i in ids)
        or len(set(ids)) != len(ids)
        or record["part"] not in ("all", "color", "light")
        or not isinstance(held, list)
        or len(held) > len(LIMITS)
        or any(not isinstance(k, str) or k not in LIMITS for k in held)
        or len(set(held)) != len(held)
    ):
        raise ValueError(message)
    return dict(record)


def _events(db, sid, events):
    if not isinstance(events, list) or len(events) > 5000:
        raise ValueError("Start another chat to continue.")
    result = []
    frames = set()
    for event in events:
        if (
            not isinstance(event, dict)
            or set(event)
            - {"role", "text", "frame", "changes", "selection", "versions"}
            or event.get("role") not in ("user", "studio")
        ):
            raise ValueError("Save only the conversation text and preview settings.")
        item = {"role": event["role"], "text": clean(event["text"], 5000)}
        if event.get("frame"):
            key = clean(event["frame"], 128)
            frames.add(key)
            item["frame"] = key
        if "selection" in event:
            if not sid or item["role"] != "studio" or "changes" in event:
                raise ValueError("Choose a saved photo selection from this shoot.")
            item["selection"] = _selection(event["selection"])
            frames.update(item["selection"]["ids"])
        if "changes" in event:
            if item["role"] != "studio" or "frame" not in item:
                raise ValueError("Check the saved adjustments.")
            item["changes"] = _moves(event["changes"])
        if "versions" in event:
            if not sid or "changes" not in item:
                raise ValueError("Choose adjustments from this photo.")
            saved = _versions(event["versions"])
            if saved["takes"][saved["take"] - 1] != item["changes"]:
                raise ValueError("Check which version was selected.")
            item["versions"] = saved
        result.append(item)
    if frames:
        # Never attach a historical instruction to a substituted or missing frame.
        ids = {
            r[0] for r in db.execute("SELECT id FROM frames WHERE shoot_id=?", (sid,))
        }
        for item in result:
            if "selection" in item:
                # Keep the original count even when a photo disappears. Reusing
                # a filename or moving to another shoot cannot replace its id.
                saved = item["selection"]
                saved["ids"] = [k for k in saved["ids"] if k in ids]
            if item.get("frame") not in ids:
                item.pop("frame", None)
                item.pop("changes", None)
                item.pop("versions", None)
    return result


class Conversations:
    def __init__(self, e, looks):
        self.e = e
        self.looks = looks
        with e.db.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS studio_threads(
                id TEXT PRIMARY KEY, shoot TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
                version INTEGER NOT NULL, updated INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0,
                pinned INTEGER NOT NULL DEFAULT 0, setup TEXT NOT NULL, events TEXT NOT NULL,
                summary TEXT NOT NULL, count INTEGER NOT NULL, frame TEXT)""")
            db.execute(
                "CREATE INDEX IF NOT EXISTS studio_threads_order ON studio_threads(shoot,updated DESC)"
            )
            db.execute("""CREATE TABLE IF NOT EXISTS studio_thread_images(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, bytes BLOB NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS studio_review_drafts(
                owner TEXT PRIMARY KEY, shoot TEXT NOT NULL, revision TEXT NOT NULL,
                summary TEXT NOT NULL, inputs TEXT NOT NULL)""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS studio_remove_review AFTER DELETE ON studio_threads
                           BEGIN DELETE FROM studio_review_drafts WHERE owner=OLD.id; END""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS studio_remove_thread_images AFTER DELETE ON studio_threads
                           BEGIN DELETE FROM studio_thread_images WHERE owner=OLD.id; END""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS studio_remove_threads AFTER DELETE ON shoots
                           BEGIN DELETE FROM studio_threads WHERE shoot=OLD.id AND kind!='agent'; END""")

    def image(self, sid, owner, ident):
        with self.e.db.transaction() as db:
            _same(db, sid)
            item = _read(db, sid, owner)
            row = db.execute(
                "SELECT bytes FROM studio_thread_images WHERE owner=? AND id=?",
                (item["id"], _key(ident)),
            ).fetchone()
            if row is None:
                raise ValueError(MISSING)
            return row[0]

    def _setup(self, db, sid, owner, kind, setup, previous, uploads, looks):
        if not isinstance(setup, dict) or set(setup) - {"seed"} != set(DEFAULT):
            raise ValueError("Review the chat settings.")
        cfg = dict(setup)
        if "seed" in cfg:
            if kind != "agent":
                raise ValueError("Save these adjustments in a reusable assistant.")
            if cfg["seed"] is None and previous.get("seed"):
                del cfg["seed"]
            else:
                cfg["seed"] = _seed(cfg["seed"])
        elif previous.get("seed"):
            # An older settings editor cannot accidentally erase the saved recipe.
            cfg["seed"] = previous["seed"]
        cfg["instructions"] = clean(cfg["instructions"], 1600)
        if cfg["level"] not in ("", "guided", "balanced", "quiet"):
            raise ValueError("Choose a guidance level.")
        for field in ("project", "agent", "profile"):
            if not isinstance(cfg[field], str):
                raise TypeError(MISSING)
        if (kind != "chat" and cfg["project"]) or (kind == "agent" and cfg["agent"]):
            raise ValueError(
                "Use a project for chats and a custom assistant for a project."
            )
        for field in ("project", "agent"):
            if cfg[field] and cfg[field] != previous.get(field):
                linked = _read(db, sid, cfg[field])
                if linked["kind"] != field or linked["archived"]:
                    raise ValueError(MISSING)
        if cfg["profile"] and cfg["profile"] != previous.get("profile"):
            studio_profiles.lookup(self.e.root, cfg["profile"])
        examples = cfg["examples"]
        if not isinstance(examples, list) or len(examples) > 6:
            raise ValueError("Use up to six example photos.")
        safe = []
        for i, photo in enumerate(examples):
            if i in uploads:
                ident = secrets.token_hex(16)
                db.execute(
                    "INSERT INTO studio_thread_images VALUES(?,?,?)",
                    (ident, owner, uploads[i]),
                )
                safe.append({"kind": "image", "id": ident})
                continue
            if (
                not isinstance(photo, dict)
                or set(photo) != {"kind", "id"}
                or not isinstance(photo["id"], str)
            ):
                raise ValueError("Check the reference photos.")
            source, key = photo["kind"], photo["id"]
            if photo in safe:
                raise ValueError("Choose each example only once.")
            if source == "frame" and kind != "agent":
                if not db.execute(
                    "SELECT 1 FROM frames f JOIN predictions p ON p.frame_id=f.id WHERE f.shoot_id=? AND p.shoot_id=? AND f.id=? AND COALESCE(f.pick,0)!=-1 AND COALESCE(f.misfire,0)=0",
                    (sid, sid, key),
                ).fetchone():
                    raise ValueError("Choose an edited photo from this shoot.")
            elif source == "image":
                if not db.execute(
                    "SELECT 1 FROM studio_thread_images WHERE id=? AND owner=?",
                    (_key(key), owner),
                ).fetchone():
                    raise ValueError(MISSING)
            elif source == "look":
                if key not in looks:
                    raise ValueError("Choose a current Look Library reference.")
            else:
                raise ValueError(
                    "Reusable assistants use reference copies, never another shoot’s photos."
                )
            safe.append(photo)
        kept = {i["id"] for i in safe if i["kind"] == "image"}
        for row in db.execute(
            "SELECT id FROM studio_thread_images WHERE owner=?", (owner,)
        ).fetchall():
            if row[0] not in kept:
                db.execute(
                    "DELETE FROM studio_thread_images WHERE owner=? AND id=?",
                    (owner, row[0]),
                )
        cfg["examples"] = safe
        return cfg

    def request(self, body):
        sid, action = body.get("shoot"), body.get("action")
        if not isinstance(action, str):
            raise TypeError("Choose a conversation action.")
        fields = {"action", "shoot"}
        actions = {
            "list": set(),
            "search": {"query"},
            "open": {"id"},
            "branch": {"id", "version", "through"},
            "save": {"id", "kind", "version", "events", "setup", "title"},
            "record": {"id", "version", "events"},
            "archive": {"id", "version", "value"},
            "pin": {"id", "version", "value"},
            "delete": {"id", "version", "confirm"},
        }
        if action not in actions or set(body) != fields | actions[action]:
            raise ValueError("Choose a conversation action.")
        uploads = {}
        if action == "save" and isinstance(body["setup"], dict):
            photos = body["setup"].get("examples")
            if isinstance(photos, list) and len(photos) <= 6:
                for i, photo in enumerate(photos):
                    if isinstance(photo, dict) and set(photo) == {"upload"}:
                        uploads[i] = _upload(photo["upload"])
        # Never take the look library lock while holding a catalog write transaction.
        looks = set()
        if (
            action == "save"
            and isinstance(body["setup"], dict)
            and isinstance(body["setup"].get("examples"), list)
            and any(
                isinstance(i, dict) and i.get("kind") == "look"
                for i in body["setup"]["examples"]
            )
        ):
            looks = {r["id"] for r in self.looks.current()["photos"]}
        profiles = []
        unavailable = False
        if action == "list":
            # A damaged optional profile library must not lock the user out of
            # conversations. The selector only needs immutable public labels.
            try:
                profiles = [
                    {field: row[field] for field in ("id", "name", "version")}
                    for row in studio_profiles.catalog(self.e.root)
                ]
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                unavailable = True
        with self.e.db.transaction() as db:
            _same(db, sid)
            if action == "search":
                query = clean(body["query"], 96).casefold()
                if not query:
                    return {"ids": []}
                rows = db.execute(
                    "SELECT id,events FROM studio_threads WHERE shoot=? AND kind='chat'",
                    (sid,),
                )
                return {
                    "ids": [
                        row["id"]
                        for row in rows
                        if any(
                            query in turn["text"].casefold()
                            for turn in json.loads(row["events"])
                        )
                    ]
                }
            if action == "list":
                drafts = {
                    r["owner"]: json.loads(r["summary"])
                    for r in db.execute(
                        "SELECT owner,summary FROM studio_review_drafts WHERE shoot=?",
                        (sid,),
                    )
                }
                rows = db.execute(
                    """SELECT id,kind,title,version,updated,archived,pinned,setup,summary,count,frame
                    FROM studio_threads WHERE shoot=? OR kind='agent' ORDER BY pinned DESC,updated DESC,rowid DESC""",
                    (sid,),
                )
                return {
                    "items": [
                        dict(
                            _view(row),
                            **(
                                {"draft": drafts[row["id"]]}
                                if row["id"] in drafts
                                else {}
                            ),
                        )
                        for row in rows
                    ],
                    "profiles": profiles,
                    "profilesUnavailable": unavailable,
                }
            key = _key(body["id"])
            if action == "open":
                opened = _view(_read(db, sid, key), open_chat=True)
                if any(
                    "selection" in event or "versions" in event
                    for event in opened["events"]
                ):
                    opened["events"] = _events(db, sid, opened["events"])
                return opened
            version = body["version"]
            if type(version) is not int or version < 0:
                raise ValueError(CONFLICT)
            existing = db.execute(
                "SELECT version FROM studio_threads WHERE id=?", (key,)
            ).fetchone()
            if (existing and existing[0] != version) or (
                not existing and (version or action != "save")
            ):
                raise ValueError(CONFLICT)
            row = _read(db, sid, key) if existing else None
            if action == "branch":
                # Read the prefix from the saved revision. Never accept a replay
                # payload, inherited tool permission or an arbitrary parent ID.
                end = body["through"]
                if (
                    row["kind"] != "chat"
                    or row["archived"]
                    or type(end) is not int
                    or not 1 <= end <= row["count"]
                ):
                    raise ValueError("Choose a saved reply to start a new chat.")
                events = _events(db, sid, json.loads(row["events"])[:end])
                if events[-1]["role"] != "studio":
                    raise ValueError("Choose a Studio reply.")
                dest = secrets.token_hex(16)
                cfg = json.loads(row["setup"])
                for photo in cfg["examples"]:
                    if photo["kind"] == "image":
                        new_id = secrets.token_hex(16)
                        if (
                            db.execute(
                                "INSERT INTO studio_thread_images SELECT ?,?,bytes FROM studio_thread_images WHERE owner=? AND id=?",
                                (new_id, dest, key, photo["id"]),
                            ).rowcount
                            != 1
                        ):
                            raise ValueError(MISSING)
                        photo["id"] = new_id
                frame = next(
                    (x["frame"] for x in reversed(events) if x.get("frame")), None
                )
                db.execute(
                    """INSERT INTO studio_threads(id,shoot,kind,title,version,updated,setup,events,summary,count,frame)
                     VALUES (?,?,'chat',?,1,?,?,?,?,?,?)""",
                    (
                        dest,
                        sid,
                        "Branch · " + row["title"][:85],
                        time.time_ns() // 1_000_000,
                        json.dumps(cfg),
                        json.dumps(events, allow_nan=False),
                        events[-1]["text"][:180],
                        end,
                        frame,
                    ),
                )
                return _view(_read(db, sid, dest), open_chat=True)
            if action == "delete":
                if (
                    body["confirm"] is not True
                    or not row["archived"]
                    or row["kind"] != "chat"
                ):
                    raise ValueError("Archive the conversation first.")
                db.execute("DELETE FROM studio_threads WHERE id=?", (key,))
                return {"deleted": True}
            if action in ("archive", "pin"):
                if type(body["value"]) is not bool:
                    raise ValueError("Check the conversation selection.")
                column = "archived" if action == "archive" else "pinned"
                db.execute(
                    f"UPDATE studio_threads SET {column}=?,version=version+1 WHERE id=?",
                    (int(body["value"]), key),
                )
            else:
                if row and row["archived"]:
                    raise ValueError("Restore this conversation first.")
                if action == "record":
                    kind = row["kind"]
                    if kind != "chat":
                        raise ValueError(CONFLICT)
                    title, setup = row["title"], row["setup"]
                else:
                    kind = body["kind"]
                    if kind not in TYPES or row and row["kind"] != kind:
                        raise ValueError(CONFLICT)
                    title = clean(body["title"], 96)
                    if not title:
                        raise ValueError("Give this item a name.")
                    cfg = self._setup(
                        db,
                        sid,
                        key,
                        kind,
                        body["setup"],
                        json.loads(row["setup"]) if row else {},
                        uploads,
                        looks,
                    )
                    setup = json.dumps(cfg, allow_nan=False)
                if action == "save" and row:
                    # Editing settings never replaces or truncates the chat.
                    if body["events"] != []:
                        raise ValueError("Update the conversation separately.")
                    db.execute(
                        "UPDATE studio_threads SET title=?,setup=?,version=version+1 WHERE id=?",
                        (title, setup, key),
                    )
                else:
                    events = _events(db, sid, body["events"])
                    if kind != "chat" and events:
                        raise ValueError("Choose a conversation.")
                    if row and len(events) < row["count"]:
                        raise ValueError(CONFLICT)
                    summary = next(
                        (x["text"][:180] for x in reversed(events) if x["text"]), ""
                    )
                    frame = next(
                        (x["frame"] for x in reversed(events) if x.get("frame")), None
                    )
                    db.execute(
                        """INSERT INTO studio_threads(id,shoot,kind,title,version,updated,setup,events,summary,count,frame)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET version=excluded.version,
                         updated=excluded.updated,events=excluded.events,summary=excluded.summary,count=excluded.count,frame=excluded.frame""",
                        (
                            key,
                            "" if kind == "agent" else sid,
                            kind,
                            title,
                            version + 1,
                            time.time_ns() // 1_000_000,
                            setup,
                            json.dumps(events, allow_nan=False),
                            summary,
                            len(events),
                            frame,
                        ),
                    )
            return _view(_read(db, sid, key))
