"""Preview and commit local edits with separately approved, versioned preferences."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import secrets
import threading
from collections import Counter, OrderedDict
from pathlib import Path

from .brains import Brain, shipped_brain_dir
from .cull import group_frames
from .faces import load_preview_faces
from .scene_level import scene_lookup
from .training_edits import local_file
from .pipeline import encode_jpeg, save_jpeg
from .service import _now, _review_quality
from .xmp import destination_revision

STYLES = ("natural", "clean-editorial", "warm-film")
AXES = {"Contrast2012": 12, "Vibrance": 16, "Texture": 12}
REVISION = "starter-2"
STALE = "The photos, settings or preview changed. Compare again before applying."
PREF_KEY = "starter-preferences-v1"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def prefs(conn):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (PREF_KEY,)).fetchone()
    return json.loads(row[0]) if row else dict(revision=0, active=None, versions=[])


def ids(value):
    if (not isinstance(value, list) or not value or not all(isinstance(i, str) and i for i in value)
            or len(set(value)) != len(value)):
        raise ValueError("Choose a specific set of photos from this shoot.")
    return value


def scope(engine, conn, sid, requested):
    selected = set(ids(requested))
    shoot = conn.execute("SELECT name,status FROM shoots WHERE id=?", (sid,)).fetchone()
    if not shoot:
        raise ValueError("Shoot unavailable.")
    rows = conn.execute("""SELECT f.*,p.frame_id AS edited,c.frame_id AS curve,b.id AS repair
        FROM frames f LEFT JOIN predictions p ON p.frame_id=f.id
        LEFT JOIN edit_curves c ON c.frame_id=f.id
        LEFT JOIN blink_patches b ON b.hero_frame_id=f.id AND b.undone_at IS NULL
        WHERE f.shoot_id=? ORDER BY f.sort_index,f.filename,f.id""", (sid,))
    eligible, excluded, state = {}, Counter(), []
    for f in rows:
        fid = f["id"]
        if fid not in selected:
            continue
        path = Path(f["path"])
        stamp = reason = None
        if (f["edited"] or f["curve"] or f["repair"] or f["is_retouched_copy"]
                or f["inbound_json"] not in (None, "", "{}", "null")
                or f["pre_sliders_json"] not in (None, "", "{}", "null")
                or (engine.root / "color" / sid / f"{fid}.json").exists()
                or (engine.root / "curves" / f"{fid}.json").exists()):
            reason = "Existing edits"
        elif f["preview_only"] or not local_file(path):
            reason = "Original unavailable"
        elif any(p.exists() or p.is_symlink() for p in (path.with_suffix(".xmp"), path.with_suffix(".XMP"))):
            reason = "Existing sidecar"
        else:
            stamp = destination_revision(path)
        if reason:
            excluded[reason] += 1
        else:
            eligible[fid] = dict(group=f["group_id"], scene=f["scene_id"], camera=f["camera"],
                                 duplicate=f["duplicate_of"], source=f["file_hash"] or str(path),
                                 captured_at=f["captured_at"], filename=f["filename"],
                                 release_mode=f["release_mode"], sequence_number=f["sequence_number"])
        state.append((digest(tuple(f)), stamp, reason))
    if len(state) != len(selected):
        raise ValueError("Choose only photos from this shoot.")
    # Import-only shoots have not run culling. Reuse the time/sequence
    # grouping on transient metadata, never label a burst as independent votes.
    if any(not f["group"] for f in eligible.values()):
        ungrouped = [f for f in eligible.values() if not f["group"]]
        group_frames(ungrouped)
        for item in ungrouped:
            item["group"] = ("time-" + str(item["group_id"]) if item["captured_at"]
                             else item["scene"] or "unknown")
    constraints = conn.execute("SELECT locks_json FROM constraints WHERE shoot_id=?", (sid,)).fetchone()
    faces = [tuple(row) for row in conn.execute("SELECT * FROM faces WHERE shoot_id=? ORDER BY id", (sid,))
             if row["frame_id"] in eligible]
    key = digest([REVISION, sid, tuple(shoot), state, faces, constraints and constraints[0]])
    return dict(key=key, eligible=eligible, excluded=dict(excluded), status=shoot["status"])


def infer(eligible, samples, axis, votes):
    """An abstention has no direction. Bursts and duplicates cannot supply corroboration."""
    if not isinstance(votes, dict) or not set(votes).issubset(samples):
        raise ValueError("Compare only the preview photos.")
    directions, groups, sources = set(), set(), set()
    for fid, vote in votes.items():
        if type(vote) is not int or vote not in (-1, 0, 1):
            raise ValueError("Choose less, more or neither.")
        if vote:
            f = eligible[fid]
            directions.add(vote)
            if not f["duplicate"] and f["source"] not in sources:
                groups.add(f["group"] or f["scene"] or fid)
                sources.add(f["source"])
    if len(directions) > 1:
        raise ValueError("Your choices differ. Keep this control unchanged or compare again.")
    if len(groups) < 2:
        raise ValueError("Choose the same direction on two different groups, or keep the starting look.")
    # Small preference, never a model fit. It must be explicitly previewed on every new shoot.
    return {axis: directions.pop() * AXES[axis] // 2}


def jpeg(image):
    stream = io.BytesIO()
    encode_jpeg(image, stream, 88)
    return "data:image/jpeg;base64," + base64.b64encode(stream.getvalue()).decode("ascii")


class Draft:
    def __init__(self, brain, plan, folder=None):
        self.brain, self.plan, self.folder = brain, plan, folder
        self.rows, self.images, self.proofs = [], {}, {}
        self.block, self.nearby = [], None

    def includes(self, fid):
        return self.folder is not None or fid in self.plan["samples"]

    def adjust(self, rows, locks):
        for item in rows:
            name = item["name"]
            if name not in self.plan["changes"]:
                continue
            if name in locks or item["locked"]:
                raise ValueError("This control is locked. Choose a different control.")
            value = item["value"] + self.plan["changes"][name]
            if abs(value) > 100:
                raise ValueError("This control is already at its limit.")
            item.update(value=value, predicted=value, band_lo=min(value, item["band_lo"]),
                        band_hi=max(value, item["band_hi"]))

    def stage(self, frame, prediction, sliders, notes, recipe, before, after):
        fid = frame["id"]
        if fid in self.plan["samples"]:
            self.proofs[fid] = digest([sliders, recipe, hashlib.sha256(after.tobytes()).hexdigest()])
        if self.folder is None:
            self.images[fid] = dict(original=jpeg(before), result=jpeg(after))
        else:
            original = self.folder / f"{fid}-before.jpg"
            edited = self.folder / f"{fid}-after.jpg"
            save_jpeg(before, original, quality=_review_quality(frame, before))
            save_jpeg(after, edited, quality=_review_quality(frame, after))
            provenance = dict(engine=REVISION, preference=self.plan.get("version"), changes=self.plan["changes"],
                              faces=len(frame.get("faces") or []))
            sliders[0]["starter"] = provenance
            self.rows.append((fid, frame["shoot_id"], prediction, self.plan["preset"], self.brain.version,
                              json.dumps(sliders), json.dumps(notes), json.dumps(recipe), str(original),
                              str(edited), _now(), 1.0))


def edit_state(engine, conn, sid, batch):
    """Ignore regenerated cache paths, but detect any intervening creative change."""
    wanted = set(batch)
    rows = conn.execute("""SELECT p.frame_id,p.prediction_id,p.sliders_json,p.guardrails_json,p.crop_json,
        p.local_json,p.intensity,p.preset,p.model_version,c.curves_json,f.pre_sliders_json,f.inbound_json,b.id
        FROM predictions p JOIN frames f ON p.frame_id=f.id
        LEFT JOIN edit_curves c ON p.frame_id=c.frame_id
        LEFT JOIN blink_patches b ON b.hero_frame_id=f.id AND b.undone_at IS NULL
        WHERE p.shoot_id=? ORDER BY p.frame_id""", (sid,))
    def fingerprint(path):
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
    return digest([(tuple(row), fingerprint(engine.root / "color" / sid / f"{row[0]}.json"),
                    fingerprint(engine.root / "curves" / f"{row[0]}.json"))
                   for row in rows if row[0] in wanted])


def history(conn, sid):
    row = conn.execute("""SELECT snapshot FROM first_edits WHERE shoot_id=? AND undone_at IS NULL
                          ORDER BY rowid DESC LIMIT 1""", (sid,)).fetchone()
    return json.loads(row[0]) if row else None


class FirstEdit:
    def __init__(self, engine):
        self.engine = engine
        self.lock = threading.Lock()
        self.receipts = OrderedDict()
        # Receipts contain scope and hashes, never rendered images. Restart requires a new preview.
        self.brain = None

    def status(self, sid):
        with self.engine.db._connect() as conn:
            saved = history(conn, sid)
            job = conn.execute("""SELECT id,status,message FROM jobs WHERE shoot_id=? AND kind='first-edit'
                               ORDER BY rowid DESC LIMIT 1""", (sid,)).fetchone()
            return dict(preferences=prefs(conn), batch=saved, job=dict(job) if job else None)

    def _read(self, token, sid):
        if not isinstance(token, str) or token not in self.receipts or self.receipts[token]["shoot"] != sid:
            raise RuntimeError(STALE)
        return self.receipts[token]

    def _check(self, conn, plan):
        current = scope(self.engine, conn, plan["shoot"], plan["requested"])
        if current["key"] != plan["key"] or prefs(conn)["revision"] != plan["revision"]:
            raise RuntimeError(STALE)
        return current

    def _render(self, plan, folder=None, job=None):
        if self.brain is None:
            self.brain = Brain(self.engine.root, verified_dir=shipped_brain_dir())
        draft = Draft(self.brain, plan, folder)
        style, version = plan["preset"].split("@")
        wanted = set(plan["frames"])
        frames = [f for f in self.engine.list_frames(plan["shoot"]) if f["id"] in wanted]
        if len(frames) != len(wanted) or any(f["has_edit"] for f in frames):
            raise RuntimeError(STALE)
        draft.nearby = scene_lookup(frames)
        # Use identical local context on preview and publication. At most six
        # neighborhoods need decoding, even on a multi-thousand-photo shoot.
        size = 6
        try:
            for start in range(0, len(frames), size):
                if job and self.engine.is_cancelled(job):
                    break
                draft.block = frames[start:start+size]
                if not any(draft.includes(f["id"]) for f in draft.block):
                    continue
                # A direct import has no culling measurements. Meter the
                # oriented previews in memory, without assigning IDs or flags.
                for frame in draft.block:
                    if not frame.get("faces") and frame.get("cull_score") is None:
                        _, frame["faces"] = load_preview_faces(frame.get("preview_path"))
                if job:
                    self.engine._progress_ranges[job] = (start/len(frames), (start+len(draft.block))/len(frames))
                self.engine.edit(plan["shoot"], style, version, job, draft=draft)
        finally:
            if job:
                self.engine._progress_ranges.pop(job, None)
        return draft

    def preview(self, sid, body):
        with self.lock:
            return self._preview(sid, body)

    def _preview(self, sid, body):
        requested = ids(body.get("frame_ids"))
        with self.engine.db._connect() as conn:
            current = scope(self.engine, conn, sid, requested)
            saved = prefs(conn)
        eligible = current["eligible"]
        if not eligible:
            raise ValueError("No untouched originals here. Check existing edits, sidecars and connected drives.")
        if body.get("scope") is not None and body["scope"] != current["key"]:
            raise RuntimeError(STALE)
        samples = ids(body.get("samples"))
        if len(samples) > 6 or not set(samples).issubset(requested):
            raise ValueError("Choose up to six examples from the current selection.")
        # Existing sidecars and pre-edits may only be visible to the engine.
        # Replace excluded examples with different groups in the same scope.
        target = len(samples)
        samples = [i for i in samples if i in eligible]
        if len(samples) < target:
            seen = {eligible[i]["group"] for i in samples}
            for fid, candidate in eligible.items():
                if candidate["group"] in seen or candidate["duplicate"]:
                    continue
                seen.add(candidate["group"])
                samples.append(fid)
                if len(samples) == target:
                    break
        if not samples:
            samples = [next(iter(eligible))]
        style = body.get("style")
        if not isinstance(style, str) or style not in STYLES:
            raise ValueError("Choose one of the starting looks.")
        preset = self.engine.presets.get(style)
        if not preset or preset.get("id") != style:
            raise ValueError("This starting look is unavailable.")
        mode, axis = body.get("mode", "base"), body.get("axis")
        plan = dict(shoot=sid, key=current["key"], requested=requested, frames=list(eligible),
                    samples=samples, preset=style+"@"+preset["version"], mode=mode,
                    revision=saved["revision"], changes={})
        if mode == "saved":
            version = next((v for v in saved["versions"] if v["id"] == body.get("version")), None)
            if not version or version["preset"] != plan["preset"] or version["engine"] != REVISION:
                raise RuntimeError(STALE)
            plan.update(changes=version["changes"], version=version["id"])
        elif mode in ("less", "more", "proposal"):
            if not isinstance(axis, str) or axis not in AXES or body.get("consent") is not True:
                raise ValueError("Choose a control and opt in to comparing preferences.")
            plan["axis"] = axis
            if mode == "proposal":
                for direction in ("less", "more"):
                    other = self._read(body.get(direction), sid)
                    if any(other.get(k) != plan[k] for k in ("key", "samples", "axis", "preset", "revision")) or other["mode"] != direction:
                        raise RuntimeError(STALE)
                votes = body.get("votes")
                plan.update(changes=infer(eligible, samples, axis, votes), votes=votes,
                            evidence=[dict(frame=fid, camera=eligible[fid]["camera"],
                                           group=eligible[fid]["group"], vote=v) for fid, v in votes.items()])
            else:
                plan["changes"] = {axis: AXES[axis] * (-1 if mode == "less" else 1)}
        elif mode != "base":
            raise ValueError("Invalid preview mode.")
        draft = self._render(plan)
        if mode == "saved" and version["model"] != draft.brain.version:
            raise RuntimeError("This preference used a different model. Compare a new preference.")
        with self.engine.db._connect() as conn:
            self._check(conn, plan)
        token = secrets.token_urlsafe(24)
        plan.update(proofs=draft.proofs, model=draft.brain.version)
        self.receipts[token] = plan
        if len(self.receipts) > 48:
            self.receipts.popitem(last=False)
        return dict(token=token, scope=plan["key"], samples=samples, images=draft.images, frames=plan["frames"],
                    excluded=current["excluded"], model=plan["model"], changes=plan["changes"], revision=plan["revision"])

    def preferences(self, sid, body):
        with self.lock, self.engine.db.transaction() as conn:
            saved = prefs(conn)
            if body.get("approve") is not True or saved["revision"] != body.get("revision"):
                raise RuntimeError(STALE)
            action = body.get("action")
            if action == "reset":
                saved["active"] = None
            else:
                plan = self._read(body.get("token"), sid)
                self._check(conn, plan)
                if action == "save" and plan["mode"] == "proposal":
                    version = dict(id=len(saved["versions"])+1, created=_now(), engine=REVISION,
                                   parent=saved["active"], shoot=sid, model=plan["model"], preset=plan["preset"],
                                   evidence=plan["evidence"], changes=plan["changes"], scope=plan["key"])
                    saved["versions"].append(version)
                    saved["active"] = version["id"]
                elif action == "restore" and plan["mode"] == "saved":
                    saved["active"] = plan["version"]
                else:
                    raise ValueError("Preview the proposed version first.")
            saved["revision"] += 1
            conn.execute("INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)", (PREF_KEY, json.dumps(saved)))
            return saved

    def approved(self, sid, body):
        with self.lock, self.engine.db._connect() as conn:
            plan = self._read(body.get("token"), sid)
            if (plan["mode"] not in ("base", "saved", "proposal") or body.get("approve") is not True
                    or body.get("frame_ids") != plan["frames"]):
                raise ValueError("Confirm the exact photos and final look.")
            self._check(conn, plan)
            return plan

    def apply(self, plan, job):
        engine, sid = self.engine, plan["shoot"]
        folder = engine.root / "renders" / sid / job
        with self.lock:
            with engine.db._connect() as conn:
                self._check(conn, plan)
            draft = self._render(plan, folder, job)
            with engine._first_edit_lock, engine.db.transaction() as conn:
                if engine.is_cancelled(job):
                    return {"cancelled": True}
                current = self._check(conn, plan)
                if len(draft.rows) != len(plan["frames"]) or draft.proofs != plan["proofs"]:
                    raise RuntimeError(STALE)
                conn.executemany("""INSERT INTO predictions (frame_id,shoot_id,prediction_id,preset,model_version,
                    sliders_json,guardrails_json,crop_json,before_path,after_path,created_at,intensity)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", draft.rows)
                prior = current["status"]
                batch = dict(token=job, frames=plan["frames"], preset=plan["preset"], version=plan.get("version"),
                             changes=plan["changes"], previous=prior, created=_now(),
                             state=edit_state(engine, conn, sid, plan["frames"]))
                conn.execute("INSERT INTO first_edits(token,shoot_id,snapshot) VALUES (?,?,?)",
                             (job, sid, json.dumps(batch)))
                if prior in ("ingested", "culled"):
                    conn.execute("UPDATE shoots SET status='edited' WHERE id=?", (sid,))
                result = dict(shoot_id=sid, frames=len(draft.rows), batch=batch)
                if conn.execute("""UPDATE jobs SET status='done',step='done',progress=1,message='Done',
                    updated_at=?,result_json=? WHERE id=? AND shoot_id=? AND status='running' AND kind='first-edit'""",
                                (_now(), json.dumps(result), job, sid)).rowcount != 1:
                    raise RuntimeError(STALE)
            return result

    def undo(self, sid, token):
        engine = self.engine
        with engine.db.transaction() as conn:
            batch = history(conn, sid)
            if not batch or token != batch["token"]:
                raise RuntimeError(STALE)
            if batch["state"] != edit_state(engine, conn, sid, batch["frames"]):
                raise RuntimeError("Later edits are protected. Nothing was undone.")
            conn.executemany("DELETE FROM predictions WHERE frame_id=? AND shoot_id=?",
                             [(fid, sid) for fid in batch["frames"]])
            conn.execute("UPDATE first_edits SET undone_at=? WHERE token=?", (_now(), token))
            conn.execute("""UPDATE shoots SET status=? WHERE id=? AND status='edited'
                AND NOT EXISTS(SELECT 1 FROM predictions WHERE shoot_id=?)""", (batch["previous"], sid, sid))
        return dict(restored=len(batch["frames"]))
