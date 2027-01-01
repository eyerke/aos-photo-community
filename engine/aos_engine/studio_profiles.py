"""Local, immutable Studio looks. Never alter a trained portrait model or preset."""

import fcntl
import json
import re
import secrets
import time
import unicodedata
from statistics import median

from aos_photo import color_grading as color
from PIL import Image

from . import studio_match
from . import studio_story as story
from .portrait_desk import _replace


def command(text):
    text = text.strip().rstrip(".!?")
    start = r"(?:(?:please|now|can you|could you)\s+)*"
    if re.fullmatch(
        start
        + r"(?:(?:show|list|browse|open)(?: me)? )?(?:my |saved |studio )*profiles",
        text,
        re.IGNORECASE,
    ):
        return {"intent": "profiles", "mode": "list"}
    create = re.fullmatch(
        start
        + r"(?:create|make|build|save|turn)(?: (?:me|this|that|it|this edit|this look|this photo|this style|as|into|a|an|new|editing|studio|my))* profile(?: (?:from (?:this|that)(?: (?:photo|edit|image|look))?))?(?: (?:called |named |as )?(.+))?",
        text,
        re.IGNORECASE,
    )
    if create:
        name = (create[1] or "").strip(' “”."')
        if re.match(r"portrait\s*20\d", name, re.IGNORECASE):
            return {"intent": "profile"}
        return {"intent": "profiles", "mode": "create", "name": name}

    use = re.fullmatch(
        start + r"(?:use|apply|try|preview)(?: my| the)? (.+)", text, re.IGNORECASE
    )
    if not use or re.search(r"\b(?:export|deliver)\b", text, re.IGNORECASE):
        return
    body = use[1].strip()
    explicit = bool(re.search(r"\bprofile\b", body, re.IGNORECASE))
    # Without “profile”, only recognize a named look on a specific set. Leave
    # conversational adjustments and references to the existing planner.
    if not explicit and (
        not re.match(r"(?i)^try ", text)
        or not re.search(r"\bon (?:my |the |this )?story\b", body, re.IGNORECASE)
        or re.search(
            r"\b(?:same|look|style|this|that|it|edit|again|less|more|another|lighter|brighter|warmer|adjustments?)\b",
            body,
            re.IGNORECASE,
        )
    ):
        return
    help_one = {
        "intent": "help",
        "answer": "Choose one set and a strength from 1% to 100%. Try “Use my Pearl Light profile on the story at 50%”. You can leave photos out before applying.",
    }
    strength = 100
    amount = re.search(
        r"\s+at\s+(?:(\d{1,3})\s*%|half strength|full strength)(?=\s|$)",
        body,
        re.IGNORECASE,
    )
    if amount:
        strength = (
            int(amount[1]) if amount[1] else 50 if "half" in amount[0].lower() else 100
        )
        body = (body[: amount.start()] + body[amount.end() :]).strip()
    if (
        not 1 <= strength <= 100
        or "%" in body
        or re.search(
            r"\b(?:except|excluding|without|skip|unless|only|not|then|never|don't)\b",
            body,
            re.IGNORECASE,
        )
    ):
        return help_one
    parts = re.split(r"\s+(?:to|across|on)\s+", body, maxsplit=1, flags=re.IGNORECASE)
    name = re.sub(
        r"^profile(?:\s+|$)|\s+profile$", "", parts[0], flags=re.IGNORECASE
    ).strip(' “”."')
    if explicit and name == parts[0].strip(' “”."'):
        return help_one
    if not name:
        return help_one
    if re.match(r"portrait[ \-]*\d", name, re.IGNORECASE):
        return {"intent": "profile"}
    plan = {
        "intent": "profiles",
        "mode": "use",
        "name": name,
        "strength": strength,
        "scope": "frame",
    }
    if len(parts) == 1:
        return plan
    subject = re.sub(
        r"^(?:all (?:of )?)?(?:the |this |my )?", "", parts[1].lower().strip()
    )
    subject = re.sub(r"\s+(?:photos?|images?|frames?|pictures?)$", "", subject)
    if subject in ("photo", "image", "frame", "picture", "one"):
        if not re.fullmatch(
            r"this (?:photo|image|frame|picture|one)", parts[1], re.IGNORECASE
        ):
            return help_one
        return plan
    if subject in ("story", "wedding story", "album"):
        plan["scope"] = "story"
    elif subject in ("flagged", "shortlist"):
        plan["scope"] = "shortlist"
    elif re.fullmatch(r"(?:5|five)[ -]stars?", subject):
        plan["scope"] = "stars"
    elif subject in (
        "shoot",
        "whole shoot",
        "entire shoot",
        "photos",
        "images",
        "frames",
        "pictures",
    ):
        if subject.endswith("s") and not parts[1].lower().startswith("all "):
            return help_one
        plan["scope"] = "shoot"
    elif re.fullmatch(
        r"reception|ceremony|dancing|portraits?|details?|flowers?|groups?|cake|outdoors?|indoors?",
        subject,
    ):
        plan.update(scope="group", section=subject)
    else:
        return help_one
    return plan


def title(value):
    if not isinstance(value, str) or any(
        unicodedata.category(c).startswith("C") for c in value
    ):
        raise ValueError("Use a short profile name.")
    name = " ".join(unicodedata.normalize("NFKC", value).split())
    if (
        not 1 <= len(name) <= 48
        or re.match(r"portrait[ \-]*\d", name, re.IGNORECASE)
        or "sk-" in name.lower()
    ):
        raise ValueError(
            "Choose a name up to 48 characters, separate from Portrait versions."
        )
    return name


def grade_for(settings, fid):
    # Never copy one photo's noise seed to another.
    return color.normalize_settings(
        dict(
            settings, grain={k: v for k, v in settings["grain"].items() if k != "seed"}
        ),
        fid,
    )


def validate(recipe):
    from .studio_edits import LIMITS

    changes = recipe.get("changes")
    signature = recipe.get("signature")
    if (
        set(recipe) == {"signature"}
        and isinstance(signature, dict)
        and set(signature)
        == {
            "mid",
            "lo",
            "hi",
            "chroma",
            "warm",
            "tint",
            "mono",
            "neutral",
        }
        and all(
            type(v) is bool
            if k in ("mono", "neutral")
            else type(v) in (int, float) and abs(v) <= 1
            for k, v in signature.items()
        )
    ):
        return recipe
    if (
        set(recipe) in ({"changes"}, {"changes", "grade"})
        and isinstance(changes, dict)
        and changes
        and all(
            k in LIMITS and type(v) in (float, int) and 0 < abs(v) <= LIMITS[k]
            for k, v in changes.items()
        )
        and (
            "grade" not in recipe or grade_for(recipe["grade"], None) == recipe["grade"]
        )
    ):
        return recipe
    raise ValueError(
        "This look needs supported, nonzero adjustments within Studio limits."
    )


def from_pairs(pairs):
    """Offline fitting from reviewed sidecar pairs, without paths in the profile."""
    from .studio_edits import LIMITS
    from .xmp import read_lightroom_sidecar

    rows = []
    grade = None
    for before, after in pairs:
        if before.stem != after.stem or before.resolve() == after.resolve():
            raise ValueError("Match each example to its starting sidecar.")
        a, b = [
            read_lightroom_sidecar(path, include_detail=True)
            for path in (before, after)
        ]
        if (
            not a
            or not b
            or a.get("crop") != b.get("crop")
            or a.get("native_finish") != b.get("native_finish")
        ):
            raise ValueError(
                "Use matched edits with unchanged geometry and calibration."
            )
        candidate = grade_for(color.parse_color_xmp(after.read_text()), None)
        if grade is not None and grade != candidate:
            raise ValueError("Choose examples with one shared color mix.")
        grade = candidate
        rows.append({k: b["sliders"][k] - a["sliders"][k] for k in LIMITS})
    if not rows:
        raise ValueError("Choose at least one pair.")
    moves = {
        k: round(median(r[k] for r in rows), 2 if k == "Exposure2012" else 0)
        for k in LIMITS
    }
    recipe = {"changes": {k: v for k, v in moves.items() if v}}
    if not color.settings_are_identity(grade):
        recipe["grade"] = grade
    return validate(recipe)


def catalog(root):
    path = root / "Studio profiles.json"
    if path.is_symlink():
        raise ValueError("Check the local profile library.")
    if not path.exists():
        return []
    data = json.loads(path.read_bytes())
    if data.get("format") != 1 or not isinstance(data.get("items"), list):
        raise ValueError("Check the local profile library.")
    return data["items"]


def lookup(root, ident):
    for item in catalog(root):
        if item["id"] == ident:
            return validate(item["recipe"])
    raise ValueError("Choose a saved Studio profile.")


def save(root, name, version, recipe, source):
    name = title(name)
    path = root / "Studio profiles.json"
    with story.LOCK, (root / ".studio-profiles.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        items = catalog(root)
        current = max(
            (p["version"] for p in items if p["name"].casefold() == name.casefold()),
            default=0,
        )
        if type(version) is not int or version != current:
            raise ValueError("A version already exists. Reopen profiles before saving.")
        item = {
            "id": secrets.token_hex(16),
            "name": name,
            "version": version + 1,
            "source": source,
            "created": int(time.time()),
            "recipe": validate(recipe),
        }
        _replace(
            path,
            json.dumps(
                {"format": 1, "items": [item, *items]},
                allow_nan=False,
                ensure_ascii=False,
            ).encode(),
        )
    return item


class Profiles:
    def __init__(self, changes):
        self.changes = changes
        self.e = changes.e
        self.drafts = {}

    def source(self, sid, body):
        kind = body["source"]
        if kind == "reference":
            sig, _ = studio_match.read(body, self.changes.library)
            return {"signature": sig}, "Reference photo"
        fid = body["frame"]
        frame = self.e.get_frame(fid)
        if (
            not frame
            or frame["shoot_id"] != sid
            or frame["pick"] == -1
            or frame.get("misfire")
            or not self.e.prediction(fid)
        ):
            raise ValueError("Choose an edited photo in this shoot.")
        if kind == "photo":
            with Image.open(story.paths(self.e, frame)) as im:
                return {"signature": studio_match.signature(im)}, "Edited photo"
        if kind == "change":
            token = body["proof"]
            pending = self.changes.pending.get(token)
            if (
                pending
                and pending["sid"] == sid
                and pending["expiry"] > time.monotonic()
            ):
                plan = pending["plan"]
            else:
                row = self.e.db.query_one(
                    "SELECT plan FROM studio_changes WHERE shoot=? AND token=?",
                    (sid, token),
                )
                plan = json.loads(row["plan"]) if row else []
            item = next((p for p in plan if p["frame"] == fid), None)
            if not item or any(
                item.get(k) for k in ("local", "grade", "geometry", "restore")
            ):
                raise ValueError("Preview the adjustment again first.")
            before = {r["name"]: r["value"] for r in json.loads(item["old"])}
            moves = {
                r["name"]: round(r["value"] - before[r["name"]], 2)
                for r in json.loads(item["new"])
                if r["value"] != before[r["name"]]
            }
            recipe = {"changes": {k: v for k, v in moves.items() if v}}
            if "mix" in item:
                recipe["grade"] = grade_for(item["mix"]["new"], None)
            return validate(recipe), "Studio adjustment"
        raise ValueError("Choose a profile source.")

    def request(self, sid, body):
        action = body["action"]
        if not self.e.db.query_one("SELECT id FROM shoots WHERE id=?", (sid,)):
            raise ValueError("Open a shoot first.")
        with self.e._preview_lock, story.LOCK:
            if action == "list":
                return {
                    "items": [
                        {k: v for k, v in p.items() if k != "recipe"}
                        for p in catalog(self.e.root)
                    ]
                }
            if action == "draft":
                recipe, source = self.source(sid, body)
                key = secrets.token_hex(20)
                now = time.monotonic()
                self.drafts = {
                    k: v for k, v in list(self.drafts.items())[-15:] if v[1] > now
                }
                self.drafts[key] = (sid, now + 600, recipe, source)
                return {
                    "token": key,
                    "source": source,
                    "changes": recipe.get("changes"),
                    "color": "grade" in recipe,
                }
            if action == "save" and body.get("confirm") is True:
                token = body["token"]
                draft = self.drafts.get(token)
                if not draft or draft[0] != sid or draft[1] < time.monotonic():
                    raise ValueError("This draft expired. Create it again.")
                record = save(
                    self.e.root, body["name"], body["version"], draft[2], draft[3]
                )
                del self.drafts[token]
                return {k: v for k, v in record.items() if k != "recipe"}
        raise ValueError("Review your profile before saving.")


def at_strength(recipe, percent):
    if type(percent) is not int or not 1 <= percent <= 100:
        raise ValueError("Choose profile strength from 1 to 100.")
    amount = percent / 100
    if "signature" in recipe:
        return dict(recipe, strength=0.75 * amount)
    scaled = {
        k: round(amount * v, 2 if k == "Exposure2012" else 0)
        for k, v in recipe["changes"].items()
    }
    applied = {"changes": {k: v for k, v in scaled.items() if v}}
    if not applied["changes"]:
        raise ValueError("This adjustment rounds to zero. Try more strength.")
    if "grade" in recipe:
        g = grade_for(recipe["grade"], None)
        for row in g["hsl"].values():
            for key in row:
                row[key] = round(amount * row[key])
        for zone in color.WHEEL_ZONES:
            for key in ("sat", "lum"):
                g["grading"][zone][key] = round(amount * g["grading"][zone][key])
        for section in ("grain", "vignette"):
            g[section]["amount"] = round(g[section]["amount"] * amount)
        applied["grade"] = g
    return applied
