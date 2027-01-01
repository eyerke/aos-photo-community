"""Private, consented Timeline feedback. No ingestion of automatic flags."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone

import numpy as np

from . import personal_cull as pc

VERSION = "reviewed-bursts-1"
REASONS = ("motion", "moment", "expression", "ignore")


def _state(conn):
    row = conn.execute("SELECT data FROM cull_preferences WHERE id=1").fetchone()
    return json.loads(row[0]) if row else {"active": "", "profiles": {}, "generation": 0}


def _profile(name, lessons):
    trained = [s for s in lessons.values() if s["weights"] is not None]
    weights = np.zeros(len(pc.FEATURES))
    if len(trained) >= 2:
        m = np.array([s["weights"] for s in trained])
        weights = np.where(abs(np.sign(m).mean(axis=0)) >= .75, np.median(m, axis=0), 0)
    tags = Counter(t for lesson in lessons.values() for t in lesson["tags"].values())
    return dict(version=VERSION, revision=pc.digest([VERSION, name, lessons]), sources=list(lessons),
                weights=weights.tolist(), ready=bool(weights.any()), qualified=len(trained),
                tags=dict(tags))


def current(engine):
    row = engine.db.query_one("SELECT data FROM cull_preferences WHERE id=1")
    if not row:
        return None
    state = json.loads(row["data"])
    name = state["active"]
    if not name:
        return None
    return dict(_profile(name, state["profiles"][name]["lessons"]), name=name)


def _questions(rows):
    # Only ask about explicit keeps, prioritizing exceptions. One per group.
    kept = [r for r in rows if r["user_pick"] == 1 and r["preview_path"]]
    examples, seen = [], set()
    for r in sorted(kept, key=lambda x: (
        not x["blur"], not x["duplicate_of"], x["eyes"] not in ("partial", "closed"),
        x["cull_score"] if x["cull_score"] is not None else 100, x["id"]
    )):
        group = r["group_id"] or r["id"]
        if group in seen:
            continue
        seen.add(group)
        examples.append(dict(id=r["id"], filename=r["filename"]))
        if len(examples) == 3:
            break
    return examples


def _lesson(rows, tags):
    vectors = pc.evidence(rows)
    groups = defaultdict(list)
    for r in rows:
        if r["group_id"] and r["id"] in vectors and r["id"] not in tags:
            groups[r["group_id"]].append(r)
    pairs = []
    for group in groups.values():
        pos = [r for r in group if r["user_pick"] == 1]
        neg = [r for r in group if r["user_pick"] == -1]
        if not (pos and neg):
            rated = [r for r in group if r["user_rating"] and r["user_pick"] != -1]
            stars = {r["user_rating"] for r in rated}
            if len(stars) < 2:
                continue
            pos = [r for r in rated if r["user_rating"] == max(stars)]
            neg = [r for r in rated if r["user_rating"] == min(stars)]
        def center(items):
            return np.mean([vectors[r["id"]][1] for r in items], axis=0)
        gap = center(pos) - center(neg)
        if np.any(gap):
            pairs.append(gap)
    return dict(days=sorted({r["captured_at"][:10] for r in rows if r.get("captured_at")}),
                decisions=sum(bool(r["user_pick"] or r["user_rating"]) for r in rows),
                pairs=len(pairs), tags=tags,
                weights=pc.fit(np.array(pairs)).tolist() if len(pairs) >= 10 else None)


def _summary(state, sid, rows):
    name = state["active"]
    profiles = state["profiles"]
    entry = profiles.get(name, {})
    lessons = entry.get("lessons", {})
    model = _profile(name, lessons)
    return dict(active=name, profiles=sorted(profiles), saved=sid in lessons,
                version=entry.get("version", 0), undo=bool(entry.get("previous")),
                shoots=len(lessons), qualified=model["qualified"], ready=model["ready"],
                counts=dict(kept=sum(r["user_pick"] == 1 for r in rows),
                            rejected=sum(r["user_pick"] == -1 for r in rows),
                            rated=sum(bool(r["user_rating"]) for r in rows)),
                examples=_questions(rows), tags=lessons.get(sid, {}).get("tags", {}),
                revision=pc.digest([sid, state["generation"], rows]))


def handle(engine, sid, body):
    action = body.get("action")
    if action not in ("inspect", "preview", "save", "switch", "undo", "reset"):
        raise ValueError("Choose a learning action.")
    with engine.db.transaction() as conn:
        if not conn.execute("SELECT 1 FROM shoots WHERE id=?", (sid,)).fetchone():
            raise ValueError("Open a shoot first.")
        if conn.execute("SELECT 1 FROM jobs WHERE shoot_id=? AND status IN ('queued','running')", (sid,)).fetchone():
            raise ValueError("Wait for processing to finish.")
        rows = [dict(r) for r in conn.execute(
            """SELECT id,filename,preview_path,captured_at,group_id,blur,eyes,duplicate_of,cull_score,
                      camera,orientation,focal,aperture,iso,shutter,user_pick,user_rating,locked_manual
               FROM frames WHERE shoot_id=? ORDER BY id""", (sid,))]
        for r in rows:
            if not r["locked_manual"]:
                r["user_pick"] = r["user_rating"] = None
        state = _state(conn)
        result = _summary(state, sid, rows)
        if action == "inspect":
            return result
        if result["revision"] != body.get("revision"):
            raise ValueError("Decisions or profiles changed. Reopen learning to review them.")
        profiles = state["profiles"]
        name = body.get("name")
        if not isinstance(name, str) or name != name.strip() or len(name) > 48 or not name.isprintable():
            raise ValueError("Check the photographer name.")
        if action != "preview" and body.get("confirm") is not True:
            raise ValueError("Confirm this change first.")
        if action == "switch":
            if name and name not in profiles:
                raise ValueError("Unknown profile.")
            state["active"] = name
        elif action in ("reset", "undo"):
            if not name or name != state["active"]:
                raise ValueError("Select the current profile.")
            if action == "reset":
                del profiles[name]
                state["active"] = ""
            else:
                entry = profiles[name]
                if not entry.get("previous"):
                    raise ValueError("No earlier version.")
                profiles[name] = entry["previous"]
        else:
            if not name or (name in profiles and name != state["active"]):
                raise ValueError("Select the photographer or enter a new name.")
            if name not in profiles and any(n.casefold() == name.casefold() for n in profiles):
                raise ValueError("That photographer already has a profile. Select it from the list.")
            tags = body.get("tags", {})
            allowed = {r["id"] for r in result["examples"]}
            if not isinstance(tags, dict) or any(i not in allowed or t not in REASONS for i,t in tags.items()):
                raise ValueError("Check the examples you reviewed.")
            lesson = _lesson(rows, tags)
            if not lesson["decisions"]:
                raise ValueError("Flag, reject or rate a photo first.")
            prior = profiles.get(name, {})
            lessons = prior.get("lessons", {}).copy()
            if any(set(v["days"]) & set(lesson["days"]) for k,v in lessons.items() if k != sid):
                raise ValueError("This profile already includes a shoot from that day.")
            lesson["source"] = pc.digest(rows)
            previous = lessons.get(sid, {})
            if previous.get("source") == lesson["source"] and previous.get("tags") == tags:
                raise ValueError("This review is already saved.")
            lessons[sid] = lesson
            model = _profile(name, lessons)
            token = pc.digest([result["revision"], model["revision"]])
            if action == "preview":
                return dict(token=token, shoots=len(lessons), pairs=lesson["pairs"],
                            qualified=model["qualified"], ready=model["ready"],
                            replaces=bool(previous), decisions=lesson["decisions"])
            if body.get("token") != token:
                raise ValueError("Preview this version first.")
            lesson["saved"] = datetime.now(timezone.utc).isoformat()
            profiles[name] = dict(version=prior.get("version", 0)+1, lessons=lessons,
                                  previous={k:v for k,v in prior.items() if k != "previous"})
            state["active"] = name
        state["generation"] += 1
        conn.execute("INSERT OR REPLACE INTO cull_preferences VALUES (1,?)", (json.dumps(state, allow_nan=False),))
        return _summary(state, sid, rows)


def review_ids(profile, frames, selected, warnings):
    """Surface exceptions for human review without changing flags or quotas."""
    selected = set(selected)
    tags = profile["tags"]
    groups = {f["group_id"] for f in frames if f["id"] in selected}
    def relevant(f):
        return ((tags.get("motion") and f["blur"]) or
                (tags.get("expression") and f["id"] in warnings) or
                (tags.get("moment") and f["group_id"] and f["group_id"] not in groups))
    candidates = [f for f in frames if f["id"] not in selected and not f["locked_manual"]
                  and f["cull_score"] is not None and relevant(f)]
    return [f["id"] for f in sorted(candidates, key=lambda f: (-f["cull_score"], f["id"]))[:24]]
