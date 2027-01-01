"""Scoped intake, edit and Lightroom actions shared by chat and agent review."""

import hashlib
import json
import secrets
import threading
import time
from pathlib import Path

from aos_engine import studio_color_proof, studio_face_fill, studio_story

from .agent_receipts import verify_starter
from .color_grading import load_sidecar


def selection(engine, sid, scope):
    if scope not in ("shoot", "shortlist", "story", "stars") or not engine.get_shoot(
        sid
    ):
        raise ValueError("Select a shoot and a valid group.")
    rows = engine.db.query(
        """SELECT f.id,f.path,f.filename,f.file_hash,f.pick,f.rating,f.misfire,f.locked_manual,
                  f.label,f.keywords,f.inbound_json,f.orientation,f.width,f.height,p.prediction_id,p.sliders_json,p.crop_json,
                  p.intensity,p.local_json,p.preset,c.curves_json
           FROM frames f LEFT JOIN predictions p ON p.frame_id=f.id AND p.shoot_id=f.shoot_id
           LEFT JOIN edit_curves c ON f.id=c.frame_id
           WHERE f.shoot_id=? ORDER BY f.sort_index,f.filename,f.id""",
        (sid,),
    )
    chosen = (
        set(studio_story.read(engine, sid).get("selected", []))
        if scope == "story"
        else set()
    )
    return [
        r
        for r in rows
        if scope == "shoot"
        or (scope == "shortlist" and r["pick"] == 1)
        or (scope == "stars" and r["rating"] == 5)
        or (scope == "story" and r["id"] in chosen)
    ]


def readiness(engine, sid, scope, *, selection=False):
    """Read the same protected selection as Finish, without minting an approval."""
    examples = []
    counts, ids, _, _ = plan(engine, sid, "finish", scope, examples=examples)
    if selection:
        counts["selection"] = ids
    return dict(**counts, checkFirst=examples)


def plan(
    engine,
    sid,
    kind,
    scope,
    group=None,
    source=None,
    version=None,
    *,
    examples=None,
    color_review=None,
    edit_revisions=None,
):
    if kind not in ("cull", "starter", "finish") or (
        kind == "cull" and scope != "shoot"
    ):
        raise ValueError("Choose an available step.")
    if scope == "group":
        if (
            kind != "starter"
            or not isinstance(group, list)
            or not 1 <= len(group) <= 1000
            or any(not isinstance(k, str) for k in group)
            or len(set(group)) != len(group)
        ):
            raise ValueError("Choose photos for the first edit.")
        studio_story.verify_group(engine, sid, group, source, version)
        members = set(group)
        rows = [r for r in selection(engine, sid, "shoot") if r["id"] in members]
        if len(rows) != len(group):
            raise ValueError("Check the selected photos.")
    else:
        rows = selection(engine, sid, scope)
    plan_by_id = (
        {i["id"]: i for i in engine.write_plan(sid)["items"]}
        if kind == "finish"
        else {}
    )
    counts = {
        "total": len(rows),
        "eligible": 0,
        "rejected": 0,
        "protected": 0,
        "existing": 0,
        "offline": 0,
        "conflict": 0,
        "unedited": 0,
        "edited": 0,
    }
    eligible = []
    revisions = {}
    brushes = {"original": 0, "matched": 0, "disabled": 0, "invalid": 0}
    white_balance = {"asShot": 0, "inactive": 0}
    flagged = {}
    for row in rows:
        fid = row["id"]
        if kind == "cull":
            if row["locked_manual"]:
                counts["protected"] += 1
                continue
        elif row["pick"] == -1 or row["misfire"]:
            counts["rejected"] += 1
            continue
        elif kind == "starter":
            if row["sliders_json"]:
                counts["edited"] += 1
                continue
            if row["inbound_json"]:
                counts["protected"] += 1
                continue
        else:
            item = plan_by_id.get(fid)
            if not item:
                counts["unedited"] += 1
                continue
            if item["conflict"]:
                counts["conflict"] += 1
                continue
            if item["offline"] or not item["revision"]:
                counts["offline"] += 1
                continue
            if item["existing"]:
                counts["existing"] += 1
                continue
            if row["inbound_json"] or Path(row["path"]).is_symlink():
                counts["protected"] += 1
                continue
            try:
                local = json.loads(row["local_json"] or "{}")
                brush = studio_face_fill.handoff(local, readings=False)
                choice = None
                if isinstance(local, dict) and studio_color_proof.KEY in local:
                    choice = studio_color_proof.saved(
                        fid,
                        dict(row, sliders=json.loads(row["sliders_json"]), local=local),
                    )
                    if choice in ("balanced", "faces"):
                        from aos_engine import studio_transfer_faces

                        transfer = local[studio_color_proof.KEY]["transfer"]
                        if transfer["source"] != item["revision"] or (
                            choice == "faces"
                            and transfer["geometry"]
                            != studio_transfer_faces.geometry(row)
                        ):
                            counts["protected"] += 1
                            continue
            except (ValueError, TypeError):
                # A malformed local edit is unsafe to send even if it can't be classified.
                counts["protected"] += 1
                continue
            if brush:
                if brush.get("invalid"):
                    brushes["invalid"] += 1
                    counts["protected"] += 1
                    continue
                if not brush["enabled"]:
                    brushes["disabled"] += 1
                elif brush["matched"]:
                    brushes["matched"] += 1
                else:
                    brushes["original"] += 1
                    if examples is not None and len(examples) < 6:
                        examples.append(fid)
            if choice:
                white_balance[choice] = white_balance.get(choice, 0) + 1
            row["grade"] = load_sidecar(engine.root, sid, fid)
            revisions[fid] = item["revision"]
            row["edit_revision"] = item["edit_revision"]
            if edit_revisions is not None:
                edit_revisions[fid] = item["edit_revision"]
            if item.get("color_review") and not choice:
                flagged[fid] = item["color_review"]
        eligible.append(fid)
    counts["eligible"] = len(eligible)
    if kind == "finish" and any(brushes.values()):
        counts["faceBrushes"] = brushes
    if kind == "finish" and any(white_balance.values()):
        counts["lightroomColor"] = white_balance
    if flagged:
        counts["colorReview"] = len(flagged)
        if color_review is not None:
            color_review.update(flagged)
    revision = hashlib.sha256(
        json.dumps(
            [sid, kind, scope, rows, revisions, source, version, flagged],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return counts, eligible, revisions, revision


class Actions:
    """Approvals are single use and bound to exact recipes, destinations and scope."""

    def __init__(self, engine, spawn):
        self.e = engine
        self.spawn = spawn
        self.lock = threading.Lock()
        self.pending = {}
        self.active = set()

    def request(self, sid, body):
        kind, scope = body["kind"], body["scope"]
        with self.lock:
            if sid in self.active:
                raise ValueError("A Studio action is already running for this shoot.")
            self.pending = {
                k: v for k, v in self.pending.items() if v[0] > time.monotonic()
            }
            if body["action"] == "preview":
                counts, ids, _, stamp = plan(
                    self.e,
                    sid,
                    kind,
                    scope,
                    body.get("group"),
                    body.get("sourceScope"),
                    body.get("storyVersion"),
                )
                key = secrets.token_hex(20)
                if len(self.pending) >= 32:
                    self.pending.pop(next(iter(self.pending)))
                receipt = body.get("starterReceipt")
                if receipt is not None:
                    if (
                        kind != "starter"
                        or scope != "group"
                        or len(ids) != counts["total"]
                    ):
                        raise ValueError("Review the first edit selection again.")
                    verify_starter(self.e, sid, receipt, ids)
                self.pending[key] = (time.monotonic() + 600, stamp, receipt)
                return dict(**counts, token=key, ids=ids)
            if body["action"] != "run" or body.get("confirm") is not True:
                raise ValueError("Review the selection first.")
            approved = self.pending.pop(body.get("token"), None)
            if not approved:
                raise ValueError("Reopen the action to refresh your approval.")
            self.active.add(sid)

        def work(job):
            try:
                edit_revisions = {}
                counts, ids, revisions, stamp = plan(
                    self.e,
                    sid,
                    kind,
                    scope,
                    body.get("group"),
                    body.get("sourceScope"),
                    body.get("storyVersion"),
                    edit_revisions=edit_revisions,
                )
                if stamp != approved[1] or not ids or approved[0] <= time.monotonic():
                    raise ValueError(
                        "The selection, edit or destination changed. Review again."
                    )
                if self.e.is_cancelled(job):
                    return {}
                if kind == "cull":
                    return self.e.cull(sid, 0.5, 1, job)
                if kind == "starter":
                    if approved[2] is not None:
                        verify_starter(self.e, sid, approved[2], ids)
                    return self.e.edit(
                        sid,
                        "ey",
                        None,
                        job,
                        frame_ids=ids,
                        unedited_only=True,
                        starter_receipt=approved[2],
                    )
                self.e.update_job(
                    job, progress=0.1, message="Creating new Lightroom sidecars"
                )
                result = self.e.write_xmp(
                    sid, beside=True, frame_ids=set(ids), revisions=revisions, edit_revisions=edit_revisions
                )
                return {
                    "written": len(result["files"]),
                    "failed": len(result["failures"]),
                    "expected": counts["eligible"],
                }
            finally:
                with self.lock:
                    self.active.discard(sid)

        try:
            return self.spawn("studio-" + kind, sid, work)
        except Exception:
            with self.lock:
                self.active.discard(sid)
            raise
