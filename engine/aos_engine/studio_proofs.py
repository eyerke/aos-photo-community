"""Compare a proposed batch with today's catalog renders, one local frame at a time."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

from . import studio_detail, studio_find, studio_story
from .studio_edits import LIMITS, RANGES, comparison_stamp, fingerprint, slider_moves
from .studio_language import selection_changes
from .studio_light_review import _Reader
from .training_edits import local_file

CHANGED = "The photo or selection changed. Preview the set again."
EXPIRED = "This preview expired or was replaced. Preview the set again."
BUSY = "The render is busy or the original is offline. Try again."
RGB_GROWTH = 0.25
CHANNEL_GROWTH = 1.0
MARGIN = 0.05


@dataclass(frozen=True)
class _Check:
    ticket: str
    item: dict
    stamp: tuple
    edges: dict
    flagged: bool
    previews: tuple[bytes, bytes, bytes | None] | None = None
    variant: dict | None = None
    portable: tuple[str, str] | None = None


def readings(before, after, *, images=False):
    """Measure both full previews before resizing. Changes are percentage points."""
    a, b = (studio_detail.oriented(raw) for raw in (before, after))
    if a.size != b.size:
        raise ValueError("The preview sizes changed. Check this photo again.")
    old, new = [studio_find.limits(studio_find.meter(im)) for im in (a, b)]
    # Near black/white across all channels is different from losing a
    # single color channel. These are review cues, not delivery decisions.
    reasons = []
    for i, side in enumerate(("shadows", "highlights")):
        if new["RGB"][i] - old["RGB"][i] >= RGB_GROWTH:
            reasons.append(side)
        elif any(
            new[c][i] - old[c][i] >= CHANNEL_GROWTH for c in ("Red", "Green", "Blue")
        ):
            reasons.append("color" + side.title())
    result = {"before": old, "after": new, "reasons": reasons}
    if images:
        result.update(
            current=studio_detail.photo(a, 860), proposed=studio_detail.photo(b, 860)
        )
    return result


def _state(changes, db, sid, fid, *, respect_kept=False):
    from aos_photo.routes_pro import load_curves

    row = db.query_one(
        """SELECT id,shoot_id,path,file_hash,as_shot_temp,as_shot_tint,camera,raf_ev,
        pick,rating,scene_id,misfire,inbound_json,orientation,width,height FROM frames WHERE id=? AND shoot_id=?""",
        (fid, sid),
    )
    pred = db.query_one(
        "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
    )
    if (
        not row
        or not pred
        or row["pick"] == -1
        or row["misfire"]
        or row["inbound_json"]
    ):
        raise ValueError(CHANGED)
    if respect_kept and db.query_one(
        "SELECT 1 FROM studio_light_kept WHERE shoot_id=? AND frame_id=? LIMIT 1",
        (sid, fid),
    ):
        raise ValueError("You marked this light to keep. Check the set again.")
    path = Path(row["path"])
    if not local_file(path):
        raise ValueError("Reconnect the original to check this photo.")
    stat = path.stat()
    patch = db.query_one(
        "SELECT id FROM blink_patches WHERE shoot_id=? AND hero_frame_id=? AND undone_at IS NULL",
        (sid, fid),
    )
    live = SimpleNamespace(
        root=changes.e.root, db=db, get_frame=lambda key: row if key == fid else None
    )
    curves = load_curves(live, fid, local_only=True)
    grade = changes._read_grade(sid, fid)
    stamp = hashlib.sha256(
        json.dumps(
            [
                row,
                patch,
                curves,
                grade,
                stat.st_dev,
                stat.st_ino,
                stat.st_size,
                stat.st_mtime_ns,
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return fingerprint(pred), stamp, grade


def _baseline(changes, fid):
    # Use identical geometry, local corrections, source resolution and color
    # processing on both sides, even if the stored JPEG is absent or older.
    raw = changes._proof(fid, "studio_current", 0)
    if not raw:
        raise ValueError(BUSY)
    return raw


def saved_choices(options, changes, held):
    """Bind a numbered comparison to one batch. Null slots are protected versions."""
    error = "Check the saved versions and protected settings again."
    if not isinstance(options, dict) or set(options) != {"take", "takes"}:
        raise ValueError(error)
    take, takes = options["take"], options["takes"]
    if (
        not isinstance(takes, list)
        or not 2 <= len(takes) <= 8
        or type(take) is not int
        or not 1 <= take <= len(takes)
        or not changes
        or takes[take - 1] != changes
    ):
        raise ValueError(error)
    for moves in takes:
        if moves is None:
            continue
        if (
            not isinstance(moves, dict)
            or not moves
            or any(
                field not in LIMITS
                or field not in RANGES
                or field in held
                or type(value) not in (int, float)
                or not 0 < abs(value) <= LIMITS[field]
                for field, value in moves.items()
            )
        ):
            raise ValueError(error)
    return {"take": take, "takes": [dict(m) if m else None for m in takes]}


def _version(original, choices, number, held):
    if (
        not choices
        or type(number) is not int
        or not 1 <= number <= len(choices["takes"])
        or not (moves := choices["takes"][number - 1])
        or held.intersection(moves)
    ):
        raise ValueError("Choose an available version from this comparison.")
    if number == choices["take"]:
        return original
    # Always replace the batch moves. Adding a second version on top of
    # the first would double shared adjustments and leak unrelated sliders.
    rows = json.loads(original["old"])
    targets = {r["name"]: r for r in rows if r["name"] in moves}
    if targets.keys() != moves.keys() or any(
        row.get("locked")
        or row.get("override") is not None
        or str(row.get("source")).startswith("manual")
        for row in targets.values()
    ):
        raise ValueError("This version changes a protected setting on this photo.")
    slider_moves(targets, moves)
    return dict(
        original,
        new=json.dumps(rows, allow_nan=False),
        label=f"Studio adjustment · Version {number}",
    )


def _item(item, moves, *, strength=None, held=()):
    if moves is None and strength is None:
        return item
    rows = json.loads(item["new"])
    original = {r["name"]: r for r in json.loads(item["old"])}
    by_name = {r["name"]: r for r in rows}
    if strength is not None:
        moves = {
            k: (original[k]["value"] - r["value"]) * (1 - strength)
            for k, r in by_name.items()
            if r["value"] != original[k]["value"]
        }
    for field, delta in moves.items():
        prev = original.get(field)
        if (
            field in held
            or not prev
            or prev.get("locked")
            or prev.get("override") is not None
            or str(prev.get("source")).startswith("manual")
        ):
            raise ValueError("This adjustment is protected. Choose a different change.")
        r = by_name[field]
        target = round(r["value"] + delta, 2 if field == "Exposure2012" else 0)
        if (
            strength is not None
            and (target - prev["value"]) * (r["value"] - prev["value"]) < 0
        ):
            target = prev["value"]
        lo, hi = RANGES[field]
        if (
            not lo <= target <= hi
            or abs(round(target - prev["value"], 3)) > LIMITS[field]
        ):
            raise ValueError("Try a smaller change for this photo.")
        if target == prev["value"]:
            r.clear()
            r.update(prev)
        elif target == r["value"]:
            if strength is not None:
                continue
            raise ValueError("That change is too small to show.")
        else:
            r.pop("individual_value", None)
            r.update(
                value=target,
                override=target,
                source="manual-after",
                clamped=not r["band_lo"] <= target <= r["band_hi"],
            )
    return dict(
        item,
        new=json.dumps(rows, allow_nan=False),
        label="Studio adjustment · Fine-tuned",
    )


def _preview(changes, item):
    old = {r["name"]: r["value"] for r in json.loads(item["old"])}
    new = {
        r["name"]: r["value"]
        for r in json.loads(item["new"])
        if r["value"] != old[r["name"]]
    }
    if not new:
        raise ValueError(
            "That returns to the existing edit. Leave this photo out instead."
        )
    field = next(iter(new))
    extras = {"studio_color": item["mix"]["new"]} if item.get("mix") else {}
    raw = changes._proof(item["frame"], field, new[field], new, **extras)
    if not raw:
        raise ValueError(BUSY)
    return raw, {k: round(v - old[k], 3) for k, v in new.items()}


def _improved(edges, report):
    if report["reasons"]:
        return False
    # An exposure reduction can yield fewer near-white pixels while returning
    # shadows towards the catalog. This is only new pressure if it exceeds
    # both endpoints. Require a real reduction at *each* offending edge.
    measured = False
    for key in ("RGB", "Red", "Green", "Blue"):
        for i in (0, 1):
            start = report["before"][key][i]
            proposed = edges[key][i]
            candidate = report["after"][key][i]
            if candidate > max(start, proposed) + MARGIN:
                return False
            if proposed - start >= (RGB_GROWTH if key == "RGB" else CHANNEL_GROWTH):
                if proposed - candidate < MARGIN:
                    return False
                measured = True
    return measured


def _gentler(changes, original, prior, before):
    """Try the same direction at lower strength. Never optimize a person's taste."""
    for strength in (0.5, 0.25):
        item = _item(original, None, strength=strength)
        after, deltas = _preview(changes, item)
        report = readings(before, after, images=True)
        if _improved(prior.edges, report):
            report["strength"] = strength
            return item, deltas, report, after
    raise ValueError(
        "Neither gentler version cleared the light check. Try a different adjustment or leave this photo out."
    )


def _check(changes, sid, token, fid):
    e = changes.e
    if not isinstance(token, str) or not isinstance(fid, str) or not token or not fid:
        raise ValueError(CHANGED)
    with studio_story.LOCK:
        p = changes.pending.get(token)
        if (
            not p
            or not p["samples"]
            or p["sid"] != sid
            or p.get("review_until", p["expiry"]) <= time.monotonic()
        ):
            raise ValueError(EXPIRED)
        changes._check_reference(sid, p)
        studio_story.verify_group(e, sid, [fid], p["source"], p["story_version"])
        entry = next((i for i in p["plan"] if i["frame"] == fid), None)
        if not entry:
            raise ValueError(CHANGED)
        state = _state(changes, e.db, sid, fid, respect_kept=bool(p.get("tone")))
        if p.get("tone"):
            from . import studio_tone

            studio_tone.verify(p["tone"], fid, state)
        if state[0] != entry["before"] or (
            entry.get("mix") and state[2] != entry["mix"]["old"]
        ):
            raise ValueError(CHANGED)
        return p, entry, state, p.get("checked", {}).get(fid)


def _edge_map(before, after, start, end):
    """Show newly affected pixels only, using the same thresholds as the meter."""
    old, new = np.asarray(before), np.asarray(after)
    if old.shape != new.shape:
        raise ValueError(CHANGED)
    pixels = np.zeros((*old.shape[:2], 4), dtype=np.uint8)
    for i, color in enumerate(((36, 160, 255, 220), (255, 87, 54, 220))):
        a, b = (old <= 3, new <= 3) if i == 0 else (old >= 252, new >= 252)
        if end["RGB"][i] - start["RGB"][i] >= RGB_GROWTH:
            mask = b.all(axis=2) & ~a.all(axis=2)
        else:
            affected = [
                end[c][i] - start[c][i] >= CHANNEL_GROWTH
                for c in ("Red", "Green", "Blue")
            ]
            mask = (b & ~a & affected).any(axis=2)
        # A saturated pixel can cross an edge in two different channels.
        both = mask & (pixels[:, :, 3] > 0)
        pixels[mask] = color
        pixels[both] = (196, 95, 255, 225)
    stream = BytesIO()
    Image.fromarray(pixels).save(stream, "PNG")
    return base64.b64encode(stream.getvalue()).decode()


def detail(changes, sid, body):
    """Load a full-size preview pair on demand without replacing or renewing a ticket."""
    if (
        set(body) != {"action", "token", "frame", "ticket", "batch"}
        or type(body["batch"]) is not bool
    ):
        raise ValueError(CHANGED)
    token, fid = body["token"], body["frame"]
    p, original, stamp, prior = _check(changes, sid, token, fid)
    if (
        not prior
        or prior.ticket != body["ticket"]
        or prior.stamp != stamp
        or not prior.previews
    ):
        raise ValueError(CHANGED)
    first, second, batch = prior.previews
    if body["batch"] and not batch:
        raise ValueError(CHANGED)
    left = _preview(changes, original)[0] if body["batch"] else _baseline(changes, fid)
    right = _preview(changes, prior.item)[0]
    if (
        hashlib.sha256(left).digest() != (batch if body["batch"] else first)
        or hashlib.sha256(right).digest() != second
    ):
        with studio_story.LOCK:
            if p["checked"].get(fid) is prior:
                del p["checked"][fid]
        raise ValueError("These previews changed. Review this photo again.")
    overlay = None
    if prior.flagged and not body["batch"]:
        before = studio_detail.oriented(left)
        overlay = _edge_map(
            before,
            studio_detail.oriented(right),
            studio_find.limits(studio_find.meter(before)),
            prior.edges,
        )
    current, _, end, latest = _check(changes, sid, token, fid)
    if current is not p or stamp != end or latest is not prior:
        raise ValueError(CHANGED)
    return {
        "frame": fid,
        "ticket": prior.ticket,
        "batch": body["batch"],
        "overlay": overlay,
        "left": base64.b64encode(left).decode(),
        "right": base64.b64encode(right).decode(),
    }


def trial(changes, sid, body):
    if (
        set(body)
        - {"action", "token", "frame", "instruction", "gentler", "take", "saved"}
        or "saved" in body
        and (body["saved"] is not True or len(body) != 4)
        or "gentler" in body
        and ("instruction" in body or "take" in body)
        or "instruction" in body
        and not isinstance(body["instruction"], str)
    ):
        raise ValueError("Choose one photo to preview.")
    token, fid = body["token"], body["frame"]
    e = changes.e
    p, original, stamp, prior = _check(changes, sid, token, fid)
    choices = p.get("choices")
    held = set(p.get("preserve", []))
    take = choices["take"] if choices else None
    restored = None
    batch_raw = None
    variant = {}
    if body.get("saved"):
        from . import studio_drafts

        restored = p.get("draft", {}).get("marks", {}).get(fid)
        # Retry is safe even if the preceding response never reached the UI.
        # Re-render the saved inputs and invalidate the earlier ticket.
        if not restored or restored["stamp"] != studio_drafts._digest(stamp):
            raise ValueError(CHANGED)
        variant = restored["adjustment"]
    if "gentler" in body:
        if (
            not prior
            or prior.ticket != body["gentler"]
            or not prior.flagged
            or prior.stamp != stamp
            or prior.item is not original
        ):
            raise ValueError(CHANGED)
        before = _baseline(changes, fid)
        item, deltas, report, after = _gentler(changes, original, prior, before)
        variant["strength"] = report["strength"]
    else:
        item = original
        if "take" in body and (type(body["take"]) is not int or body["take"] != take):
            variant["take"] = body["take"]
        if "instruction" in body:
            variant["moves"] = selection_changes(body["instruction"])
        if "take" in variant:
            take = variant["take"]
            item = _version(original, choices, take, held)
        item = _item(
            item, variant.get("moves"), strength=variant.get("strength"), held=held
        )
        before = _baseline(changes, fid)
        after, deltas = _preview(changes, item)
        report = readings(before, after, images=True)
        if restored and variant:
            batch_raw, moves = _preview(changes, original)
            report["initial"] = {
                "proposed": studio_detail.photo(studio_detail.oriented(batch_raw), 860),
                "changes": moves,
            }
            report["adjusted"] = "moves" in variant or "strength" in variant
            if "strength" in variant:
                old = readings(before, batch_raw)
                report.update(
                    strength=variant["strength"],
                    batch={"reading": old["after"], "reasons": old["reasons"]},
                )
    # A fresh process creates the same sRGB profile with a new ICC timestamp.
    # Keep the stricter byte-for-byte checks for the in-session loupe.
    portable = (
        (comparison_stamp(before), comparison_stamp(after)) if p.get("takes") else None
    )
    if p.get("tone") and (
        not portable or portable[0] != p["tone"]["matches"][fid]["render"]
    ):
        raise ValueError(CHANGED)
    with studio_story.LOCK:
        current, _, end, latest = _check(changes, sid, token, fid)
        if current is not p or stamp != end or latest is not prior:
            raise ValueError(CHANGED)
        if item is not original:
            row = e.db.query_one(
                "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
            )
            if not row or fingerprint(row) != item["before"]:
                raise ValueError(CHANGED)
            item["after"] = fingerprint(dict(row, sliders_json=item["new"]))
        # Only the latest successful trial of each frame is eligible. A
        # background check never changes the photo under the chat histogram.
        key = secrets.token_hex(20)
        # Retain only digests for the loupe. Keeping every pair of full
        # previews alive would scale memory with the size of the gallery.
        first, second = (hashlib.sha256(raw).digest() for raw in (before, after))
        if restored and (
            item["after"] != restored["result"]
            or not portable
            or list(portable) != restored["images"]
        ):
            raise ValueError("This saved edit looks different. Start a fresh review.")
        batch = second if item is original else None
        if batch_raw:
            batch = hashlib.sha256(batch_raw).digest()
        if item is not original and prior and prior.previews:
            if prior.stamp != stamp or first != prior.previews[0]:
                raise ValueError(CHANGED)
            batch = prior.previews[2]
        p.setdefault("checked", {})[fid] = _Check(
            key,
            item,
            stamp,
            report["after"],
            bool(report["reasons"]),
            (first, second, batch),
            variant,
            portable,
        )
        # A long local scan should not use up the time for visual review.
        # Renew only on a successful render, for checked tickets only.
        # The original batch approval always keeps its ten-minute deadline.
        until = min(time.monotonic() + 600, p["expiry"] + 1200)
        p["review_until"] = until
        return dict(
            report,
            **({"take": take} if choices else {}),
            frame=fid,
            ticket=key,
            changes=deltas,
            secondsLeft=max(0, int(until - time.monotonic())),
        )


def reviewed(changes, sid, p, selected):
    if not isinstance(selected, list) or not 1 <= len(selected) <= len(p["plan"]):
        raise ValueError(CHANGED)
    chosen = {}
    for item in selected:
        if not isinstance(item, dict) or set(item) != {"frame", "ticket"}:
            raise ValueError(CHANGED)
        key = item["frame"]
        record = p.get("checked", {}).get(key)
        if not record or record.ticket != item["ticket"] or key in chosen:
            raise ValueError(CHANGED)
        chosen[key] = record

    def verify(conn):
        if p.get("draft"):
            from . import studio_drafts

            studio_drafts.consume(conn, sid, p["draft"])
        db = _Reader(conn)
        for key, record in chosen.items():
            if (
                _state(changes, db, sid, key, respect_kept=bool(p.get("tone")))
                != record.stamp
            ):
                raise ValueError(CHANGED)

    return [record.item for record in chosen.values()], verify


def audit(changes, sid, fid, recipe):
    e = changes.e
    state = _state(changes, e.db, sid, fid)
    check = changes.preview(
        sid,
        {"scope": "group", "group": [fid], "frame": fid, "changes": recipe},
        dry=True,
    )
    result = readings(_baseline(changes, fid), base64.b64decode(check["proof"]))
    if state != _state(changes, e.db, sid, fid):
        raise ValueError(CHANGED)
    return dict(result, changes=check["effective"])
