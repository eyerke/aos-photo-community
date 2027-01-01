"""Local, explicitly saved review inputs. A draft never grants permission to edit."""

from __future__ import annotations

import hashlib
import json
import secrets
import time

from . import studio_proofs as proofs
from . import studio_story as story
from .studio_conversations import _read
from .studio_light_review import _Reader

STALE = "This saved review changed. Reopen the chat to check its latest version."
MOVED = "The photos or settings changed. Start a new preview. Your saved review is still here."
BRIEF = "The chat, instructions or source look changed. Start a new preview."
CHOICES = "Check your choices again before saving."


def _digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def _plan(items):
    return _digest([(i["frame"], i["before"], i["after"]) for i in items])


def _context(db, sid, chat, sources):
    """Allow ordinary conversation turns. Pin instructions, parents and borrowed versions."""
    row = _read(db, sid, chat)
    if not sid or row["kind"] != "chat" or row["archived"]:
        raise ValueError(BRIEF)
    if not isinstance(sources, list) or len(sources) > 3:
        raise ValueError(BRIEF)
    for layer in sources:
        if (
            not isinstance(layer, dict)
            or set(layer) != {"id", "version"}
            or type(layer["version"]) is not int
        ):
            raise ValueError(BRIEF)
        src = _read(db, sid, layer["id"])
        if src["archived"] or src["version"] != layer["version"]:
            raise ValueError(BRIEF)
    parents = {}
    pending = [row]
    while pending:
        setup = json.loads(pending.pop()["setup"])
        for kind in ("project", "agent"):
            key = setup.get(kind)
            if key and key not in parents:
                parent = _read(db, sid, key)
                if parent["archived"] or parent["kind"] != kind:
                    raise ValueError(BRIEF)
                parents[key] = parent["version"]
                pending.append(parent)
    return _digest([row["setup"], parents, sources])


def _load(db, sid, chat, rev, *, discard=False):
    row = db.execute(
        "SELECT revision,inputs FROM studio_review_drafts WHERE owner=? AND shoot=?",
        (chat, sid),
    ).fetchone()
    if not row or row["revision"] != rev:
        raise ValueError(STALE)
    if discard:
        return
    draft = json.loads(row["inputs"])
    if draft["schema"] != 1 or draft["brief"] != _context(
        db, sid, chat, draft["sources"]
    ):
        raise ValueError(BRIEF)
    return draft


def _current(db, sid, draft):
    saved = _load(db, sid, draft["chat"], draft["rev"])
    if saved != draft:
        raise ValueError(STALE)


def _remove(db, sid, chat, rev):
    db.execute(
        "DELETE FROM studio_review_drafts WHERE owner=? AND shoot=? AND revision=?",
        (chat, sid, rev),
    )


def consume(db, sid, draft):
    # In the same transaction as applyChecked, including rollback on a failed write.
    _current(db, sid, draft)
    _remove(db, sid, draft["chat"], draft["rev"])


def _marks(changes, db, sid, p, marks):
    allowed = {i["frame"] for i in p["plan"]}
    if not isinstance(marks, list) or not 1 <= len(marks) <= len(allowed):
        raise ValueError(CHOICES)
    out = {}
    for mark in marks:
        if not isinstance(mark, dict) or set(mark) != {"frame", "kind", "ticket"}:
            raise ValueError(CHOICES)
        fid, kind = mark["frame"], mark["kind"]
        if (
            fid not in allowed
            or fid in out
            or kind not in ("chosen", "skipped", "aside")
        ):
            raise ValueError(CHOICES)
        item = p.get("checked", {}).get(fid)
        if not item:
            # A page not revisited yet can only keep the exact prior decision.
            old = p.get("draft", {}).get("marks", {}).get(fid)
            if not old or mark["ticket"] is not None or old["kind"] != kind:
                raise ValueError(CHOICES)
            out[fid] = old
            continue
        if (
            item.ticket != mark["ticket"]
            or not item.portable
            or item.stamp != proofs._state(changes, _Reader(db), sid, fid)
        ):
            raise ValueError(CHOICES)
        out[fid] = {
            "kind": kind,
            "adjustment": item.variant,
            "stamp": _digest(item.stamp),
            "result": item.item["after"],
            "images": list(item.portable),
        }
    return out


def save(changes, sid, body):
    if set(body) != {
        "action",
        "token",
        "chat",
        "version",
        "sources",
        "position",
        "marks",
    }:
        raise ValueError(CHOICES)
    chat, token = body["chat"], body["token"]
    with story.LOCK:
        p = changes.pending.get(token)
        if (
            not p
            or p["sid"] != sid
            or not p.get("takes")
            or not p["samples"]
            or p.get("review_until", p["expiry"]) <= time.monotonic()
        ):
            raise ValueError(proofs.EXPIRED)
        prior = p.get("draft")
        if prior and prior["chat"] != chat:
            raise ValueError(STALE)
        if body["position"] not in {i["frame"] for i in p["plan"]}:
            raise ValueError(CHOICES)
        story.verify_group(
            changes.e, sid, p["targets"], p["source"], p["story_version"]
        )
        with changes.e.db.transaction() as db:
            sources = body["sources"]
            if prior:
                _current(db, sid, prior)
                sources = prior["sources"]
            elif db.execute(
                "SELECT 1 FROM studio_review_drafts WHERE owner=?", (chat,)
            ).fetchone():
                raise ValueError(
                    "This chat already has a saved review. Resume it or clear it first."
                )
            brief = _context(db, sid, chat, sources)
            if (
                type(body["version"]) is not int
                or body["version"] != _read(db, sid, chat)["version"]
            ):
                raise ValueError(STALE)
            marks = _marks(changes, db, sid, p, body["marks"])
            rev = secrets.token_hex(16)
            inputs = {
                "schema": 1,
                "chat": chat,
                "rev": rev,
                "brief": brief,
                "sources": sources,
                "position": body["position"],
                "marks": marks,
                "targets": p["targets"],
                "scope": p["scope"],
                "plan": _plan(p["plan"]),
                "source": p["source"],
                "story_version": p["story_version"],
                "moves": p["takes"][p["take"] - 1],
                "preserve": p.get("preserve", []),
                "choices": p.get("choices"),
                "tone": p.get("tone"),
            }
            summary = {
                "rev": rev,
                "count": len(p["plan"]),
                "chosen": sum(m["kind"] == "chosen" for m in marks.values()),
                "skipped": sum(m["kind"] == "skipped" for m in marks.values()),
                "adjusted": sum(bool(m["adjustment"]) for m in marks.values()),
            }
            db.execute(
                "INSERT OR REPLACE INTO studio_review_drafts(owner,shoot,revision,summary,inputs) VALUES(?,?,?,?,?)",
                (
                    chat,
                    sid,
                    rev,
                    json.dumps(summary),
                    json.dumps(inputs, allow_nan=False),
                ),
            )
        # Only retire the pending proposal after the draft is durably saved.
        changes.pending.pop(token)
        return summary


def resume(changes, sid, body):
    if set(body) != {"action", "chat", "rev"}:
        raise ValueError(STALE)
    chat, rev = body["chat"], body["rev"]
    with story.LOCK, changes.e.db.transaction() as db:
        if body["action"] == "clearReview":
            _load(db, sid, chat, rev, discard=True)
            _remove(db, sid, chat, rev)
            return {"cleared": True}
        draft = _load(db, sid, chat, rev)
        pending = changes.pending
    targets = draft["targets"]
    args = {
        "frame": targets[0],
        "scope": draft["scope"],
        "group": targets,
        "changes": draft["moves"],
        "preserve": draft["preserve"],
        "sourceScope": draft["source"],
        "storyVersion": draft["story_version"],
    }
    if draft["choices"]:
        args["proofVersions"] = draft["choices"]

    def verify(ids, plan):
        # Called under the proposal lock, after rendering and before publishing any token.
        if (
            pending is not changes.pending
            or ids != targets
            or _plan(plan) != draft["plan"]
        ):
            raise ValueError(MOVED)
        with changes.e.db.transaction() as db:
            _current(db, sid, draft)

    preview = changes.preview(
        sid, args, resuming=(draft, verify), tone=draft.get("tone")
    )
    preview["resume"] = {
        "position": draft["position"],
        "marks": {
            fid: {"kind": m["kind"], "custom": bool(m["adjustment"])}
            for fid, m in draft["marks"].items()
        },
    }
    return preview
