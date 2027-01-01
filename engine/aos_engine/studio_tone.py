"""Brightness-filtered proposals. The condition, edit and scope are independent."""

from __future__ import annotations

import re
import time
from copy import deepcopy

from . import look_library, studio_detail, studio_proofs, studio_sequence, studio_story
from .studio_drafts import _digest
from .studio_edits import LIMITS, comparison_stamp

HELP = "Which photos and what change? Try “Brighten the dark photos in my shortlist” or “Lift shadows on the five darkest photos.”"
STALE = "These photos changed. Ask Studio to check the light again."
_LIGHT = r"dark(?:er|est)?|dim(?:mer|mest)?|under[ -]?exposed|bright(?:er|est)?|lightest|over[ -]?exposed"
_NOUN = r"photos|pictures|shots|frames|images|ones"
_NUMBER = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_COUNT = r"\d{1,4}|" + "|".join(_NUMBER)
_SCOPES = {
    "shortlist": r"shortlist",
    "story": r"(?:saved )?story",
    "stars": r"(?:five|5)[ -]star(?: (?:photos|shots|pictures|images))?",
    "group": r"(?:current )?(?:selection|selected photos|group|set|results)",
    "shoot": r"(?:(?:entire|whole) )?(?:shoot|gallery)",
}
_ACTIONS = {
    "Exposure2012": {
        1: r"brighten(?: up)?|lighten(?: up)?|(?:raise|increase|lift|boost) (?:the )?(?:exposure|brightness) (?:of|for|on|in)",
        -1: r"darken|dim|tone down|(?:lower|reduce|decrease|bring down) (?:the )?(?:exposure|brightness) (?:of|for|on|in)",
        0: r"fix(?: (?:the )?exposure (?:on|in|for))?|correct(?: (?:the )?exposure (?:on|in|for))?",
    },
    "Shadows2012": {
        12: r"(?:lift|open up|raise|brighten) (?:the )?shadows (?:in|on|for)"
    },
    "Highlights2012": {
        -12: r"(?:lower|reduce|pull back|recover|tone down) (?:the )?highlights (?:in|on|for)"
    },
    "Temperature": {180: r"warm(?: up)?", -180: r"cool(?: down)?"},
}
_FINAL = {
    "brighter": "brighten",
    "lighter": "brighten",
    "darker": "darken",
    "warmer": "warm",
    "cooler": "cool",
}


def command(text):
    q = " ".join(text.casefold().rstrip(" .?!").split())
    # "Make all photos brighter" is an ordinary adjustment. A comparative
    # qualifies a set only when it modifies the photos, e.g. "darker ones".
    if re.search(r"\b(?:brighter|darker|dimmer)\b", q) and not re.search(
        rf"\b(?:brighter|darker|dimmer) (?:{_NOUN})\b|\b(?:dark|dim|bright|darkest|brightest|lightest|dimmest|(?:over|under)[ -]?exposed)\b",
        q,
    ):
        return None
    if not (
        re.search(rf"\b(?:{_LIGHT})\b", q)
        and (
            re.search(rf"\b(?:{_NOUN})\b", q)
            or re.search(
                r"\b(?:darkest|brightest|dimmest|lightest)\b",
                q,
            )
        )
        and re.search(
            r"\b(?:brighten|lighten|darken|dim|tone down|make|fix|correct|warm|cool|lift|open up|raise|increase|decrease|boost|lower|reduce|pull back|bring down|recover|adjust|edit|apply|add|change|give|exposure)\b",
            q,
        )
    ):
        return None
    # An unsupported restriction must never fall through to the ordinary
    # one-photo or whole-group planner, even with a cloud provider enabled.
    fail = {"intent": "help", "answer": HELP}
    q = re.sub(
        r"^(?:(?:hey studio,? |please |(?:can|could|would) you |just |only ))+", "", q
    )
    q = re.sub(
        r"(?:,? (?:and )?(?:leave|keep) (?:the )?(?:others|rest|everything else)(?: of (?:them|the photos))? (?:alone|unchanged|untouched|as is)|,? please)$",
        "",
        q,
    )
    scope = None
    for key, pat in _SCOPES.items():
        found = re.search(
            rf" (?:in|from|of|on|across) (?:(?:my|the|this|our) )?{pat}(?= by |$)", q
        )
        if found:
            scope = key
            q = q[: found.start()] + q[found.end() :]
            break
    ev = re.search(r" by ([+-]?)((?:0?\.)\d{1,2}|[01])(?: ?(?:ev|stops?))?$", q)
    if ev:
        q = q[: ev.start()]
    if q.startswith("make ") and q.split()[-1] in _FINAL:
        q = _FINAL[q.split()[-1]] + " " + q[5:].rsplit(" ", 1)[0]
    for control, options in _ACTIONS.items():
        for move, pat in options.items():
            prefix = re.match(rf"(?:{pat}) ", q)
            if prefix:
                break
        if prefix:
            break
    if not prefix:
        return fail
    obj = q[prefix.end() :]
    obj = re.sub(r"^(?:(?:just|only|all|of|the|my) )+", "", obj)
    for key, pat in (
        ("shortlist", "shortlisted"),
        ("stars", "(?:five|5)[ -]star"),
        ("group", "(?:these|those|selected)"),
    ):
        m = re.match(pat + " ", obj)
        if m:
            if scope and scope != key:
                return fail
            obj = obj[m.end() :]
            scope = key
            break
    obj = re.sub(
        r"^(darkest|brightest|dimmest|lightest) (?:photo|shot|picture|image|frame|one)$",
        r"1 \1 photos",
        obj,
    )
    m = re.fullmatch(
        rf"(?:(?:{_NOUN}) (?:that (?:are|look)|which are|looking) )?(?:too |very )?(?:({_COUNT}) )?({_LIGHT})(?: ({_COUNT}))?(?: (?:{_NOUN}))?",
        obj,
    )
    if not m or (m[1] and m[3]):
        return fail
    count = m[1] or m[3]
    if count:
        count = int(count) if count.isdigit() else _NUMBER[count]
        if not m[2].endswith("est") or not 1 <= count <= 1000:
            return fail
    side = "bright" if m[2].startswith(("bright", "light", "over")) else "dark"
    if not move:
        move = 1 if side == "dark" else -1
    if ev:
        if (
            control != "Exposure2012"
            or not 0 < float(ev[2]) <= LIMITS[control]
            or ev[1]
            and (ev[1] == "-") != (move < 0)
        ):
            return fail
        move *= float(ev[2])
    return {
        "intent": "tone",
        "scope": scope or "context",
        "side": side,
        "limit": count,
        "control": control,
        "move": move,
    }


def request(body):
    if (
        set(body) - {"prompt", "group", "sourceScope", "storyVersion", "preserve"}
        or not isinstance(body.get("prompt"), str)
        or len(body["prompt"]) > 600
    ):
        raise ValueError(HELP)
    spec = command(body["prompt"])
    if not spec or spec["intent"] != "tone":
        raise ValueError(HELP)
    holds = body.get("preserve", [])
    if (
        not isinstance(holds, list)
        or any(not isinstance(k, str) or k not in LIMITS for k in holds)
        or len(set(holds)) != len(holds)
        or spec["control"] in holds
    ):
        raise ValueError("This change conflicts with the settings you asked to keep.")
    group = body.get("group")
    if spec["scope"] == "context":
        spec["scope"] = "group" if "group" in body else "shoot"
    scope = spec["scope"]
    if scope == "group":
        if (
            not isinstance(group, list)
            or not 1 <= len(group) <= 1000
            or any(not isinstance(k, str) or not k for k in group)
            or len(set(group)) != len(group)
        ):
            raise ValueError("Choose photos for this selection first.")
    elif set(body) - {"prompt", "preserve"}:
        raise ValueError("Choose one selection for this check.")
    return {
        **spec,
        "group": group,
        "source": body.get("sourceScope"),
        "storyVersion": body.get("storyVersion"),
        "preserve": holds,
    }


def _rows(e, sid, spec):
    scope = spec["scope"]
    if scope == "group":
        studio_story.verify_group(
            e, sid, spec["group"], spec["source"], spec["storyVersion"]
        )
    rows = studio_sequence._rows(
        e, sid, "shoot" if scope == "group" else scope, spec["group"]
    )

    # A saved lighting decision is version-specific in the face inspector.
    # Whole-photo metering has no matching face region, so conservatively
    # leave that frame alone until it is reviewed directly.
    kept = {
        r["frame_id"]
        for r in e.db.query(
            "SELECT frame_id FROM studio_light_kept WHERE shoot_id=?", (sid,)
        )
    }
    for row in rows:
        row["kept"] = row["id"] in kept
    return rows


def _scope(rows):
    return _digest(
        [
            [
                r[k]
                for k in (
                    "id",
                    "pick",
                    "rating",
                    "misfire",
                    "protected",
                    "edited",
                    "kept",
                )
            ]
            for r in rows
        ]
    )


def scan(changes, sid, spec, progress):
    e = changes.e
    scope = spec["scope"]
    if scope in ("story", "shortlist", "stars"):
        spec = dict(
            spec,
            source=scope,
            storyVersion=studio_story.read(e, sid)["version"]
            if scope == "story"
            else None,
        )
    rows = _rows(e, sid, spec)
    total = len(rows)
    control = spec["control"]
    bright = spec["side"] == "bright"
    skipped = {
        "kept": 0,
        "rejected": 0,
        "unedited": 0,
        "protected": 0,
        "offline": 0,
        "outside": 0,
    }
    distribution = [0] * 25
    matches = []
    progress(0, total)
    for i, r in enumerate(rows, 1):
        key = r["id"]
        if r["pick"] == -1 or r["misfire"]:
            skipped["rejected"] += 1
        elif not r["edited"]:
            skipped["unedited"] += 1
        elif r["kept"]:
            skipped["kept"] += 1
        elif r["protected"]:
            skipped["protected"] += 1
        else:
            try:
                stamp = studio_proofs._state(changes, e.db, sid, key)
                raw = studio_proofs._baseline(changes, key)
                level = look_library.features(studio_detail.oriented(raw))["light"]
            except (ValueError, OSError):
                skipped["offline"] += 1
            else:
                if stamp != studio_proofs._state(changes, e.db, sid, key):
                    raise ValueError(STALE)
                distribution[min(24, int(level * 25))] += 1
                distance = level - 0.68 if bright else 0.34 - level
                if distance < 0 and not spec["limit"]:
                    skipped["outside"] += 1
                else:
                    delta = spec["move"]
                    if control == "Exposure2012" and abs(delta) == 1:
                        delta *= round(min(0.45, 0.12 + max(0, distance) * 1.6), 2)
                    matches.append(
                        (
                            key,
                            level,
                            {
                                "stamp": _digest(stamp),
                                "render": comparison_stamp(raw),
                                "level": round(level * 100, 1),
                                "delta": delta,
                            },
                        )
                    )
        progress(i, total)
    matches.sort(key=lambda m: -m[1] if bright else m[1])
    if spec["limit"]:
        skipped["outside"] += max(0, len(matches) - spec["limit"])
        matches = matches[: spec["limit"]]
    if len(matches) > 1000:
        raise ValueError(
            "More than 1,000 matches. Ask for a smaller set or use your shortlist."
        )
    if _scope(rows) != _scope(_rows(e, sid, spec)):
        raise ValueError(STALE)
    return {
        "spec": spec,
        "snapshot": _scope(rows),
        "distribution": distribution,
        "total": total,
        "skipped": skipped,
        "matches": {k: item for k, _, item in matches},
    }


def summary(report):
    spec = report["spec"]
    return {
        **{k: spec[k] for k in ("scope", "side", "limit", "control")},
        "total": report["total"],
        "skipped": report["skipped"],
        "sourceScope": spec["source"],
        "storyVersion": spec["storyVersion"],
        "distribution": report["distribution"],
        "levels": {k: item["level"] for k, item in report["matches"].items()},
    }


def preview(changes, sid, key):
    job = changes.e.get_job(key)
    if (
        not job
        or job["shoot_id"] != sid
        or job["kind"] != "studio-tone"
        or job["status"] != "done"
    ):
        raise ValueError(STALE)
    return _propose(changes, sid, job["result"])


def refine(changes, sid, body):
    """Reuse the last measurement, never its approvals or earlier corrections."""
    if (
        set(body) != {"token", "prompt"}
        or not all(isinstance(v, str) for v in body.values())
        or len(body["prompt"]) > 600
    ):
        raise ValueError(STALE)
    q = " ".join(body["prompt"].lower().strip(" .?!").split())
    with studio_story.LOCK:
        p = changes.pending.get(body["token"])
        if (
            not p
            or p["sid"] != sid
            or p.get("draft")
            or not p.get("tone")
            or p["expiry"] <= time.monotonic()
        ):
            raise ValueError(STALE)
        report = deepcopy(p["tone"])
    spec = report["spec"]
    smaller = re.fullmatch(
        r"(?:please )?(?:try |make (?:it|that) |use )?(?:half as much|half strength|half the (?:strength|amount)|50% strength)",
        q,
    )
    subset = re.fullmatch(
        rf"(?:please )?(?:just|only) (?:the )?(?:({_COUNT}) )?(darkest|brightest)(?: ({_COUNT}))?(?: (?:{_NOUN}))?",
        q,
    )
    if smaller:
        for item in report["matches"].values():
            item["delta"] = round(
                item["delta"] / 2, 2 if spec["control"] == "Exposure2012" else 0
            )
            if not item["delta"]:
                raise ValueError("This change is already at the smallest step.")
    elif (
        subset
        and bool(subset[1]) != bool(subset[3])
        and subset[2] == spec["side"] + "est"
    ):
        size = subset[1] or subset[3]
        count = int(size) if size.isdigit() else _NUMBER[size]
        if not 0 < count <= len(report["matches"]):
            raise ValueError("Choose a number within this set of matches.")
        spec["limit"] = count
        report["skipped"]["outside"] += len(report["matches"]) - count
        report["matches"] = dict(list(report["matches"].items())[:count])
    else:
        raise ValueError("Try “Half as much” or narrow the current set by brightness.")
    return _propose(changes, sid, report, previous=p)


def _propose(changes, sid, report, previous=None):
    spec = report["spec"]
    if _scope(_rows(changes.e, sid, spec)) != report["snapshot"]:
        raise ValueError(STALE)
    matches = report["matches"]
    if not matches:
        return {"count": 0, "tone": summary(report)}
    first = next(iter(matches))
    return changes.preview(
        sid,
        {
            "scope": "group",
            "frame": first,
            "group": list(matches),
            "sourceScope": spec["source"],
            "storyVersion": spec["storyVersion"],
            "preserve": spec["preserve"],
            "changes": {spec["control"]: matches[first]["delta"]},
        },
        tone=report,
        prior_tone=previous,
    )


def verify(report, key, state):
    if report["matches"][key]["stamp"] != _digest(state):
        raise ValueError(STALE)
