"""Review a named delivery from chat. Operations stay inside Studio's exporter."""

import json
import re
import secrets
from hashlib import sha256
from pathlib import Path

from aos_engine import studio_story as story
from aos_engine.studio_edits import fingerprint

SCOPES = ("group", "frame", "shortlist", "stars", "scene", "shoot", "story")


def command(text):
    if not re.search(
        r"\b(export|deliver|rename|name (?:these|the |my |this)|save (?:as |the |this |these |my )?(?:jpe?gs?|tiffs?)|make .*?\b(?:jpe?gs?|tiffs?))\b",
        text,
        re.IGNORECASE,
    ):
        return
    if re.search(
        r"\b(lightroom|xmps?|sidecars?|photoshop|psd|grid|collage|masonry|workflow|why|how|what|where|layout)\b",
        text,
        re.IGNORECASE,
    ):
        return
    if re.search(
        r"\b(except|excluding|skip|unless|not|don't|never|upload|overwrite|replace|delete|erase|originals?|raws?|publish|send|email|zip)\b|\d+\s*[×x]\s*\d+|\d+:\d+",
        text,
        re.IGNORECASE,
    ):
        return {
            "intent": "help",
            "answer": "I can prepare numbered JPEG or TIFF copies. Choose a set and review the names first. Original files stay untouched.",
        }
    # Names never become a destination or an executable template. Parse them
    # first so a client named “All Stars” cannot change the target group.
    name = ""
    match = re.search(
        r"""\b(?:named|called|with (?:the )?prefix|as|rename .*? to)\s+(?!an?\b|jpe?gs?\b|tiffs?\b|web\b|print\b)(?:"([^"]+)"|“([^”]+)”|(.+?)(?=\s+(?:starting|at \d|as |for |in |onward|at the|with |\d+\s*px)|$))""",
        text,
        re.IGNORECASE,
    )
    if match:
        name = next(v for v in match.groups() if v).strip(" .")
        # Keep the group when phrased as "rename my flagged photos to …".
        group_text = (
            match[0].split(name)[0] if match[0].lower().startswith("rename ") else ""
        )
        text = text[: match.start()] + " " + group_text + " " + text[match.end() :]
        if not re.fullmatch(r"[\w &.’'()-]{1,75}", name):
            return {
                "intent": "help",
                "answer": "Use a short export name without paths or symbols, like Ceremony-001.",
            }
    width = 3
    start = 1
    trailing = re.fullmatch(r"(.+?)([-_ ])(\d{1,9})", name)
    if trailing:
        width = len(trailing[3])
        start = int(trailing[3])
        name = trailing[1] + trailing[2]
    explicit = re.search(
        r"\bstart(?:ing)?(?: (?:at|with|from))? (\d+)\b", text, re.IGNORECASE
    )
    if explicit:
        start = int(explicit[1])
        width = min(9, max(width, len(explicit[1])))
    size = re.search(r"\b(\d+)\s*(?:px|pixels?)\b", text, re.IGNORECASE)
    if not 1 <= start <= 999999999 or (size and not 64 <= int(size[1]) <= 24000):
        return {
            "intent": "help",
            "answer": "Choose a positive start number and a long edge between 64 and 24,000 pixels.",
        }
    template = "{original}"
    if (
        name
        or explicit
        or re.search(r"\b(numbered|sequential|rename)\b", text, re.IGNORECASE)
    ):
        name = name or "{shoot}"
        template = (
            name
            + ("" if name.endswith(("-", "_", " ")) else "-")
            + "{seq:0"
            + str(width)
            + "d}"
        )
    if (
        name
        and not trailing
        and not explicit
        and re.search(r"\b(this (?:photo|one|image)|it)\b", text, re.IGNORECASE)
    ):
        template = name
    options = [
        key
        for key, terms in [
            ("shortlist", r"flagged|shortlist"),
            ("stars", r"(?:five|5)[ -]?stars?"),
            ("scene", "scene"),
            ("story", "story"),
            (
                "shoot",
                r"all(?: the| my)?(?: edited)? (?:images|photos|shots|edits)|(?:entire|whole) (?:shoot|set|gallery)|all edits",
            ),
            ("frame", r"this (?:one|photo|image|frame|edit)|it|this(?= as|$)"),
        ]
        if re.search(r"\b(?:" + terms + r")\b", text, re.IGNORECASE)
    ]
    if re.search(
        r"\b(selected|reception|ceremony|portraits?|outdoors?|favorites?|favourites?|only the|first \d+|last \d+|best \d+)\b",
        text,
        re.IGNORECASE,
    ):
        options = []
    scene = re.search(
        r"\b(reception|ceremony|dancing|cake|flowers|bouquets|musicians|vows|portraits?|groups?|church|details|black and white|monochrome)\b",
        text,
        re.IGNORECASE,
    )
    preset = (
        "archive"
        if re.search(r"\btiffs?\b", text, re.IGNORECASE)
        else "web"
        if re.search(r"\b(web|client gallery)\b", text, re.IGNORECASE)
        else "print"
    )
    return {
        "intent": "delivery",
        "scope": "group" if scene else options[0] if len(options) == 1 else "choose",
        **({"section": scene[1].lower()} if scene else {}),
        "delivery": {
            "template": template,
            "preset": preset,
            "start": start,
            "edge": int(size[1]) if size else None,
        },
    }


_INPUTS = """SELECT f.id,f.path,f.filename,f.orientation,f.scene_id,f.pick,f.rating,f.misfire,p.*,
                 (SELECT group_concat(b.id) FROM blink_patches b WHERE b.shoot_id=f.shoot_id
                   AND b.hero_frame_id=f.id AND b.undone_at IS NULL) AS repairs,
                 (SELECT curves_json FROM edit_curves WHERE frame_id=f.id) AS curves
                 FROM frames f LEFT JOIN predictions p ON p.shoot_id=f.shoot_id AND p.frame_id=f.id
                 WHERE f.shoot_id=?"""


def _signature(e, sid, row):
    path = Path(e.root) / "color" / sid / (row["id"] + ".json")
    if path.is_symlink() or path.parent.is_symlink() or path.parent.parent.is_symlink():
        raise ValueError("Check this photo’s color settings before exporting.")
    try:
        color = sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        color = None
    # Keep the existing signature for jobs predating curve checks when no curve is present.
    if row.get("curves") is None:
        row = {key: value for key, value in row.items() if key != "curves"}
    return fingerprint(row), color


def publication_check(engine, sid, expected, folder):
    """Check just this frame at publication, not a second scan of the full shoot."""
    identity = folder.stat()

    def check(fid):
        current = folder.lstat()
        if (current.st_dev, current.st_ino) != (identity.st_dev, identity.st_ino):
            raise ValueError("Delivery folder changed. Review a fresh export.")
        row = engine.db.query_one(_INPUTS + " AND f.id=?", (sid, fid))
        if not row or _signature(engine, sid, row) != expected.get(fid):
            raise ValueError("This photo changed during export. Review its edits before retrying.")

    return check


def snapshot(e, sid, scope, anchor, group=None, *, expected=None):
    if (
        scope not in SCOPES
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", sid)
        or not e.get_shoot(sid)
    ):
        raise ValueError("Choose the photos for this export.")
    rows = e.db.query(_INPUTS + " ORDER BY f.sort_index, f.filename", (sid,))
    focused = next((r for r in rows if r["id"] == anchor), None)
    if scope in ("scene", "frame") and (
        not focused or scope == "scene" and not focused["scene_id"]
    ):
        raise ValueError("Choose a photo in this shoot first.")
    chosen = set(story.read(e, sid).get("selected", [])) if scope == "story" else set()
    if scope == "group":
        if (
            not isinstance(group, list)
            or not 1 <= len(group) <= 1000
            or not all(isinstance(k, str) for k in group)
            or len(set(group)) != len(group)
            or not set(group).issubset({r["id"] for r in rows})
        ):
            raise ValueError("Check your selection in this shoot.")
        chosen = set(group)
    photos = []
    signatures = []
    skipped = 0
    for row in rows:
        key = row["id"]
        if not (
            scope == "shoot"
            or scope in ("story", "group")
            and key in chosen
            or scope == "frame"
            and key == anchor
            or scope == "stars"
            and row["rating"] == 5
            or scope == "shortlist"
            and row["pick"] == 1
            or scope == "scene"
            and row["scene_id"] == focused["scene_id"]
        ):
            continue
        if not row["frame_id"] or row["misfire"] or row["pick"] == -1:
            skipped += 1
            continue
        signature = _signature(e, sid, row)
        signatures.append(signature)
        if expected is not None:
            expected[key] = signature
        photos.append({k: row[k] for k in ("id", "filename", "rating")})
    if scope == "group" and skipped:
        raise ValueError("The chosen group changed. Review the photos again.")
    if not photos:
        raise ValueError(
            "No edited, non-rejected photos in that set. Try another group or edit a photo first."
        )
    stamp = sha256(
        json.dumps([sid, scope, anchor, signatures, skipped]).encode()
    ).hexdigest()
    return photos, stamp, skipped


def prepare(e, sid, scope, anchor, group=None):
    photos, stamp, skipped = snapshot(e, sid, scope, anchor, group)
    folder = "Studio-" + secrets.token_hex(4)
    return {
        "frames": photos,
        "skipped": skipped,
        "destination": str(Path(e.root) / "exports" / sid / folder),
        "review": {"scope": scope, "anchor": anchor, "stamp": stamp, "folder": folder},
    }


def verify(e, sid, body, previous=None, *, expected=None):
    review = body["studio_delivery"]
    if (
        not isinstance(review, dict)
        or not isinstance(review.get("folder"), str)
        or not re.fullmatch(r"Studio-[a-f0-9]{8}", review["folder"])
    ):
        raise ValueError("Review the export location again.")
    photos, stamp, _ = snapshot(
        e, sid, review.get("scope"), review.get("anchor"), body.get("frame_ids"), expected=expected
    )
    if stamp != review.get("stamp") or [p["id"] for p in photos] != body.get(
        "frame_ids"
    ):
        raise ValueError("Photos or edits changed. Review the export again.")
    target = Path(e.root) / "exports" / sid / review["folder"]
    if any(p.is_symlink() for p in (target, target.parent, target.parent.parent)) or (
        (not previous and target.exists())
        or (
            previous
            and (not target.is_dir() or Path(previous["output_folder"]) != target)
        )
    ):
        raise ValueError("The delivery folder changed. Review a fresh export.")
    return target
