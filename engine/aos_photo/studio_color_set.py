"""An explicit, contact-sheet sized Lightroom check. No unattended Adobe jobs."""

from __future__ import annotations

import json
import math
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from types import SimpleNamespace

from aos_engine import studio_camera_raw as adobe
from aos_engine import studio_color_match as match
from aos_engine import studio_color_proof as color
from aos_engine import studio_detail, studio_proofs, studio_story
from aos_engine.studio_light_review import _Reader

from . import studio_actions

STALE = "This color check changed or expired. Rebuild the sample before continuing."
INVALID = "Choose a Lightroom sample and review the photos first."


def _number(value, fallback):
    if type(value) not in (float, int) or not math.isfinite(value):
        return fallback
    return float(value)


def current_xmp_review(rows):
    """Rank only the baseline readings already shared with this session.

    No client annotations, detection keys, provisional choices or approvals.
    Keep ranks aligned with studioSample.ts via the shared review fixture.
    """
    groups = {reason: [] for reason in ("unknown", "faces", "light", "color")}
    measured = darker = brighter = faces_measured = 0
    for row in rows:
        photo = row["photo"]
        light = row.get("currentLight") or {}
        gap = _number(light.get("gap"), None)
        shift = _number(light.get("shift"), None)
        chroma = _number(row.get("currentGap"), None)
        offsets = light.get("faces")
        valid = (
            row.get("reason") != "detector"
            and isinstance(offsets, list)
            and all(_number(v, None) is not None for v in offsets)
            and (row.get("faces") is None or row["faces"] == len(offsets))
        )
        if not valid or gap is None or shift is None or chroma is None:
            groups["unknown"].append((photo, 1))
        if valid and offsets:
            faces_measured += 1
            face = max(abs(v) for v in offsets)
            if face >= 8:
                groups["faces"].append((photo, face))
        if gap is not None and shift is not None:
            measured += 1
            darker += shift <= -7
            brighter += shift >= 7
            strength = max(gap, abs(shift))
            if strength >= 7:
                groups["light"].append((photo, strength))
        if chroma is not None and chroma >= 12:
            groups["color"].append((photo, chroma))
    for group in groups.values():
        group.sort(key=lambda pair: -pair[1])
    ranked = {}
    for _ in rows:
        for reason, group in groups.items():
            for photo, _strength in group:
                if photo not in ranked:
                    ranked[photo] = reason
                    break
    return {
        "flagged": len(ranked),
        "first": [
            {"photo": photo, "reason": reason}
            for photo, reason in list(ranked.items())[:3]
        ],
        "lightMeasured": measured,
        "darker": darker,
        "brighter": brighter,
        "facePhotosMeasured": faces_measured,
        "incomplete": len(groups["unknown"]),
    }


def _feature(row):
    # Distances only choose examples. Neither Kelvin estimate nor ISO is
    # evidence of a color defect. Only measured Adobe results can offer a change.
    wb = row["wb"]
    return (
        1e6 / max(1500, _number(row["as_shot_temp"], 5500)) / 35,
        1e6 / max(1500, wb["Temperature"]) / 35,
        wb["Tint"] / 16,
        math.log2(max(1, _number(row["iso"], 100))) / 3,
    )


def _gain_order(row):
    """A sampling distinction only. Sensor gains do not diagnose a cast."""
    if row.get("camera") not in ("ILCE-7M3", "ILCE-7RM2"):
        return None
    version = row.get("model_version")
    if not isinstance(version, str) or not re.fullmatch(r"personal-[a-f0-9]{12}", version):
        return None
    try:
        gains = json.loads(row.get("wb_rggb"))
        if not isinstance(gains, list) or len(gains) != 4 or any(
            type(v) not in (int, float) or not 0 < v <= 65535 for v in gains
        ):
            return None
        red, green, green2, blue = gains
        if green == green2 and 1.4 < red / green < 2.9 and 1.25 < blue / green < 3.2:
            return blue > red
    except (TypeError, ValueError, RecursionError):
        pass
    return None


def choose(rows, size, flagged=None):
    """Reserve at most half for possible shifts. Keep the rest diverse."""
    if not rows:
        return []
    vectors = [_feature(row) for row in rows]
    center = tuple(median(col) for col in zip(*vectors))

    def distance(a, b):
        return sum(min(3, abs(x - y)) ** 2 for x, y in zip(a, b))

    remaining = set(range(len(rows)))
    chosen = []
    cameras, scenes = set(), set()

    def score(i):
        row = rows[i]
        priority = (flagged or {}).get(row["id"], {}).get("priority", 0)
        # Nearest examples matter more than the sum of distances. A burst
        # cannot dominate the sample just because it has many similar frames.
        if chosen:
            distinct = min(
                distance(vectors[i], vectors[j])
                + 0.55 * (row["lens"] != rows[j]["lens"])
                + 2 * abs(i - j) / len(rows)
                for j in chosen
            )
        else:
            distinct = distance(vectors[i], center)
        return (
            priority if len(chosen) < size // 2 else 0,
            row["camera"] not in cameras,
            not row["scene_id"] or row["scene_id"] not in scenes,
            round(distinct, 6),
            -i,
        )

    substitution = None
    while remaining and len(chosen) < size:
        i = max(remaining, key=score)
        # At each sheet boundary, avoid showing just one sensor balance
        # when another is available. Keep warnings and camera/scene/lens
        # coverage. Unknown readings do not stand in for either group.
        if substitution is None and len(chosen) in (5, 11) and rows[i]["id"] not in (flagged or {}):
            current = rows[i]
            order = _gain_order(current)
            if order is not None and all(
                rows[j].get("model_version") == current["model_version"]
                and _gain_order(rows[j]) == order for j in chosen
            ):
                lenses = {rows[j]["lens"] for j in chosen}
                options = (
                    j for j in remaining
                    if rows[j].get("model_version") == current["model_version"]
                    and _gain_order(rows[j]) == (not order)
                    and (current["camera"] in cameras or rows[j]["camera"] == current["camera"])
                    and (current["lens"] in lenses or rows[j]["lens"] == current["lens"])
                    and (current["scene_id"] in scenes or rows[j]["scene_id"] == current["scene_id"])
                )
                alternative = max(options, key=score, default=None)
                if alternative is not None:
                    substitution = (len(chosen), alternative)
        remaining.remove(i)
        chosen.append(i)
        cameras.add(rows[i]["camera"])
        scenes.add(rows[i]["scene_id"])
    # Finish the original ranking first. Rescoring after a substitution
    # can push a unique lens or scene off the second half of a longer sheet.
    if substitution is not None:
        slot, alternative = substitution
        if alternative in chosen:
            chosen[chosen.index(alternative)] = chosen[slot]
        chosen[slot] = alternative
    return [rows[i] for i in chosen]


def _candidates(engine, sid, eligible):
    eligible = set(eligible)
    rows = engine.db.query(
        """
        SELECT f.id, f.filename, f.camera, f.lens, f.iso, f.as_shot_temp, f.path, f.scene_id,
        f.wb_rggb, p.model_version, p.prediction_id, p.intensity, p.sliders_json, p.local_json
        FROM frames f JOIN predictions p ON f.id=p.frame_id AND f.shoot_id=p.shoot_id
        WHERE f.shoot_id=? AND NOT EXISTS (
            SELECT 1 FROM blink_patches b WHERE b.shoot_id=f.shoot_id AND b.hero_frame_id=f.id AND b.undone_at IS NULL)
        ORDER BY f.sort_index, f.id""",
        (sid,),
    )
    for row in rows:
        if row["id"] not in eligible:
            continue
        try:
            local = json.loads(row["local_json"] or "null") or {}
            if not isinstance(local, dict) or color.KEY in local:
                continue
            sliders = json.loads(row["sliders_json"])
            if not color._binding(row["id"], dict(row, sliders=sliders)):
                continue
            adobe.revision(Path(row["path"]))
            row["wb"] = {
                s["name"]: s["value"]
                for s in sliders
                if s["name"] in ("Temperature", "Tint")
            }
        except (ValueError, KeyError, OSError, TypeError):
            continue
        yield row


@dataclass
class _Sample:
    sid: str
    scope: str
    revision: str
    states: dict
    key: str = field(default_factory=lambda: secrets.token_hex(20))
    expires: float = field(default_factory=lambda: time.monotonic() + 900)
    proofs: dict[str, match.Review] = field(default_factory=dict)
    readings: dict = field(default_factory=dict)
    review: str | None = None
    targets: dict | None = None


def _plan(engine, sid, scope, flagged=None):
    return studio_actions.plan(engine, sid, "finish", scope, color_review=flagged)


def _check_targets(targets, flagged):
    if any(
        fid not in flagged or flagged[fid]["token"] != token
        for fid, token in targets.items()
    ):
        raise ValueError(
            "The selected edits changed. Close this check and refresh the selection."
        )


class ColorSet:
    """One live sheet. Keep hashes and numbers only. No client-defined paths or adjustments."""

    def __init__(self, changes):
        self.changes = changes
        self.sheet = None
        self.lock = threading.Lock()

    def _open(self, sid, body):
        targets = None
        if body["action"] == "review":
            targets = body.get("targets")
            if (
                set(body) != {"action", "targets"}
                or not isinstance(targets, dict)
                or not 1 <= len(targets) <= 12
                or any(
                    not isinstance(token, str) or len(token) != 64
                    for token in targets.values()
                )
            ):
                raise ValueError(INVALID)
            scope = "shoot"
        elif (
            set(body) != {"action", "scope", "size"}
            or type(body["size"]) is not int
            or body["size"] not in (6, 12)
        ):
            raise ValueError(INVALID)
        else:
            scope = body["scope"]
        engine = self.changes.e
        flagged = {}
        counts, ids, _, revision = _plan(engine, sid, scope, flagged)
        if targets:
            _check_targets(targets, flagged)
            ids = list(targets)
        rows = list(_candidates(engine, sid, ids))
        manual = False
        if targets:
            if len(rows) != len(targets):
                # Keep the exact photo list useful on Macs without Photoshop.
                # Do not offer a partial comparison or grant any proof handles.
                manual = True
                rows = [
                    r
                    for r in engine.db.query(
                        "SELECT id,filename,camera,lens,iso FROM frames WHERE shoot_id=?",
                        (sid,),
                    )
                    if r["id"] in targets
                ]
                if len(rows) != len(targets):
                    raise ValueError(STALE)
            sample = sorted(rows, key=lambda r: -flagged[r["id"]]["priority"])
        else:
            sample = choose(rows, body["size"], flagged)
        states = {
            r["id"]: studio_proofs._state(self.changes, engine.db, sid, r["id"])
            for r in sample
            if not manual
        }
        self.sheet = _Sample(sid, scope, revision, states, targets=targets)
        return {
            "key": self.sheet.key,
            "scope": scope,
            "total": len(targets) if targets else counts["total"],
            "ready": len(ids),
            "available": 0 if manual else len(rows),
            **({"manual": True} if manual else {}),
            "cameras": len({r["camera"] for r in rows if r["camera"]}),
            "items": [
                {k: r[k] for k in ("id", "filename", "camera", "lens", "iso")}
                for r in sample
            ],
        }

    def _check(self, sheet):
        flagged = {}
        if (
            time.monotonic() >= sheet.expires
            or _plan(self.changes.e, sheet.sid, sheet.scope, flagged)[3]
            != sheet.revision
        ):
            raise ValueError(STALE)
        if sheet.targets:
            _check_targets(sheet.targets, flagged)

    def _compare(self, sheet, body):
        fid = body.get("frame")
        review = body.get("review")
        if (
            set(body) - {"review"} != {"action", "key", "frame", "confirm"}
            or body["confirm"] is not True
            or not isinstance(fid, str)
            or fid not in sheet.states
            or (sheet.targets and "review" in body)
            or ("review" in body and (not isinstance(review, str) or len(review) != 20))
        ):
            raise ValueError(INVALID)
        if sheet.readings and review != sheet.review:
            raise ValueError(STALE)
        # Retry replaces the prior offer even when Photoshop is interrupted.
        sheet.proofs.pop(fid, None)
        sheet.readings.pop(fid, None)
        self._check(sheet)
        inputs, version = color.prepare(self.changes, sheet.sid, fid)
        state, raw, _, stamp, base = inputs
        if state != sheet.states[fid]:
            raise ValueError(STALE)
        result = color.render_checked(self.changes, sheet.sid, fid, inputs, version)
        photo = studio_detail.photo(studio_detail.oriented(raw), 1120)
        self._check(sheet)
        sheet.review = review
        proof = match.Review(version, stamp, base, result)
        sheet.proofs[fid] = proof
        sheet.readings[fid] = proof.reading
        return {
            **result,
            "frame": fid,
            "studio": photo,
            "canRefine": match.eligible(result),
            "lightCheck": proof.light_check(),
        }

    def _verified(self, sheet, fid, proof):
        if time.monotonic() >= proof.expires:
            raise ValueError(STALE)
        inputs = proof.verify(self.changes, sheet.sid, fid)
        if inputs[0] != sheet.states[fid]:
            raise ValueError(STALE)
        return inputs

    def _refine(self, sheet, body):
        fid = body.get("frame")
        joint = body["action"] == "refine" and body.get("allowCurve") is True
        shadow = joint and body.get("allowShadow") is True
        recommended = body["action"] == "matchLight" and body.get("recommended") is True
        targeted = body["action"] == "matchFaces" and body.get("targets") is not None
        if (
            set(body)
            != (
                {"action", "key", "frame", "confirm"}
                | ({"allowShadow"} if shadow else set())
                | ({"recommended"} if recommended else set())
                | ({"targets"} if targeted else set())
                | (
                    {"lightKey"}
                    if body["action"] == "matchLight"
                    else {"faceKey"}
                    if body["action"] == "matchFaces"
                    else {"allowCurve"}
                    if joint
                    else set()
                )
            )
            or body["confirm"] is not True
            or not isinstance(fid, str)
            or fid not in sheet.proofs
        ):
            raise ValueError(INVALID)
        proof = sheet.proofs[fid]

        def check():
            self._check(sheet)
            return self._verified(sheet, fid, proof)

        if body["action"] == "matchFaces":
            return proof.match_faces(
                fid, body["faceKey"], check, self.changes.e, targets=body.get("targets")
            )
        if body["action"] == "matchLight":
            return proof.match_light(
                fid, body["lightKey"], check, recommended=recommended
            )
        reply = proof.improve(fid, check, allow_curve=joint, allow_shadow=shadow)
        return {**reply, "lightCheck": proof.light_check()}

    def _save(self, sheet, body):
        picks = body.get("choices")
        if (
            set(body) != {"action", "key", "choices", "confirm"}
            or body["confirm"] is not True
            or not isinstance(picks, dict)
            or not picks
            or not picks.keys() <= sheet.proofs.keys()
        ):
            raise ValueError(INVALID)
        changes = self.changes
        sid = sheet.sid
        engine = changes.e
        self._check(sheet)
        plan = []
        guards = []
        for fid, ticket in picks.items():
            proof = sheet.proofs[fid]
            if not isinstance(ticket, str) or ticket not in proof.options:
                raise ValueError(STALE)
            state, _, path, stamp, _ = self._verified(sheet, fid, proof)
            guards.append((fid, state, path, stamp, proof.expires))
            plan.append(
                color.delivery_item(engine, sid, fid, match=proof.options[ticket])
            )

        def verify(conn):
            db = _Reader(conn)
            if time.monotonic() >= sheet.expires:
                raise ValueError(STALE)
            if sheet.scope == "story" and not set(picks) <= set(
                studio_story.read(SimpleNamespace(db=db, root=engine.root), sid).get(
                    "selected", []
                )
            ):
                raise ValueError(STALE)
            for fid, state, path, stamp, expiry in guards:
                if (
                    time.monotonic() >= expiry
                    or adobe.revision(path) != stamp
                    or studio_proofs._state(changes, db, sid, fid) != state
                ):
                    raise ValueError(STALE)

        token = secrets.token_hex(20)
        self._check(sheet)
        with engine._preview_lock, studio_story.LOCK:
            changes._write(sid, plan, token, False, False, verify=verify)
            changes.balance_revision += 1
            changes.balance_options.clear()
            self.sheet = None
        matched = sum(
            sheet.proofs[fid].options[ticket] is not None
            for fid, ticket in picks.items()
        )
        return {
            "frames": list(picks),
            "count": len(plan),
            "token": token,
            "matched": matched,
        }

    def request(self, sid, body):
        if not self.lock.acquire(blocking=False):
            raise ValueError(
                "A color comparison is still running. Wait for it to finish."
            )
        try:
            action = body.get("action")
            if action in ("plan", "review"):
                return self._open(sid, body)
            sheet = self.sheet
            if not sheet or sheet.sid != sid or body.get("key") != sheet.key:
                raise ValueError(STALE)
            if action == "compare":
                return self._compare(sheet, body)
            if action in ("refine", "matchLight", "matchFaces"):
                return self._refine(sheet, body)
            if action == "save":
                return self._save(sheet, body)
            if action == "close" and set(body) == {"action", "key"}:
                self.sheet = None
                return {"closed": True}
            raise ValueError(INVALID)
        finally:
            self.lock.release()

    def shared(self, sid, scope, review, handle):
        if not review or not self.lock.acquire(blocking=False):
            return None
        try:
            sheet = self.sheet
            if (
                not sheet
                or (sheet.sid, sheet.scope, sheet.review) != (sid, scope, review)
                or not sheet.readings
            ):
                return None
            try:
                self._check(sheet)
            except (ValueError, KeyError, OSError):
                return None
            rows = [
                {
                    **sheet.readings[fid],
                    "photo": handle(fid),
                    "lightCheck": sheet.proofs[fid].light_check(),
                    "canRefine": "refined" not in sheet.readings[fid]
                    and match.eligible(sheet.readings[fid])
                    and time.monotonic() < sheet.proofs[fid].expires,
                }
                for fid in sheet.states
                if fid in sheet.readings
            ]
            return {
                "remaining": len(sheet.states) - len(sheet.readings),
                "sample": len(sheet.states),
                "measured": len(sheet.readings),
                "readings": rows,
                "currentXmpReview": current_xmp_review(rows),
                "note": "Preview sample only. currentXmpReview uses the original XMPs before local decisions. Lower median Lab a/b gap means closer to Studio. Missing readings are unknown. Never infer approval, identity or results outside this sample.",
            }
        finally:
            self.lock.release()
