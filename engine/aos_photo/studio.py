"""Studio assistant. Local actions and public portfolio requests have separate boundaries."""

import json
import secrets
import threading
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import Response

from aos_engine import look_library, studio_planner
from aos_engine import studio_story as story
from aos_engine.portrait_desk import _replace
from aos_engine.studio_edits import LIMITS, Changes

from . import backup, studio_actions, studio_workflow


@contextmanager
def checked():
    try:
        yield
    except (ValueError, backup.BackupError) as exc:
        raise HTTPException(409, str(exc)) from None
    except (KeyError, TypeError, AttributeError, RuntimeError, OSError, OverflowError):
        raise HTTPException(
            409, "Refresh and check the selected photos, website or folders."
        ) from None


def register_studio(app, guard, spawn):
    router = APIRouter(prefix="/studio", dependencies=[Depends(guard)])
    e = app.state.engine
    library = look_library.Looks(e.root)
    changes = Changes(e, library)
    workflow = studio_workflow.Workflows(e, app.state.backups, spawn)
    lock = threading.Lock()
    templates = e.root / "Studio workflows.json"

    from aos_engine.studio_advice import Taste, advice

    taste = Taste(e)
    from aos_engine.studio_profiles import Profiles

    profiles = Profiles(changes)
    from aos_engine.studio_expression import Expressions

    expressions = Expressions(e)

    from .studio_layout import Layouts

    layouts = Layouts(e)
    from aos_engine.studio_conversations import (
        Conversations,
        reopen_versions,
        try_assistant,
    )

    notebook = Conversations(e, library)

    @router.post("/conversations")
    def conversations(body: dict):
        with checked():
            return notebook.request(body)

    @router.get("/conversations/{owner}/example/{ident}")
    def example_image(owner: str, ident: str, shoot: str = ""):
        with checked():
            return Response(
                notebook.image(shoot, owner, ident),
                media_type="image/jpeg",
                headers={"Cache-Control": "no-store"},
            )

    @router.post("/{sid}/layout")
    def layout(sid: str, body: dict):
        with checked():
            return layouts.request(sid, body)

    @router.post("/{sid}/expression")
    def expression(sid: str, body: dict):
        with checked():
            return expressions.request(sid, body)

    @router.post("/{sid}/profiles")
    def profiles_request(sid: str, body: dict):
        with checked():
            return profiles.request(sid, body)

    @router.get("/guidance")
    def get_level():
        return {"level": e._setting("studio_guidance", "guided")}

    @router.post("/guidance")
    def set_level(body: dict):
        if body.get("level") not in ("guided", "balanced", "quiet"):
            raise HTTPException(400, "Choose an editing experience.")
        e._put_setting("studio_guidance", body["level"])
        return get_level()

    @router.post("/{sid}/taste")
    def preferences(sid: str, body: dict):
        with checked():
            return taste.request(sid, body)

    @router.get("/{sid}/next/{fid}")
    def next_step(sid: str, fid: str):
        with checked():
            return advice(e, sid, fid)

    actions = studio_actions.Actions(e, spawn)
    from .studio_color_set import ColorSet

    color_checks = ColorSet(changes)

    @router.post("/{sid}/color-check")
    def color_check(sid: str, body: dict):
        with checked():
            result = color_checks.request(sid, body)
            return Response(json.dumps(result), media_type="application/json",
                            headers={"Cache-Control": "no-store"})

    @router.post("/{sid}/action")
    def action(sid: str, body: dict):
        with checked():
            return actions.request(sid, body)

    @router.get("/{sid}/lightroom-readiness")
    def lightroom_readiness(sid: str, scope: str, selection: bool = False):
        with checked():
            result = studio_actions.readiness(e, sid, scope, selection=selection)
            return Response(json.dumps(result), media_type="application/json",
                            headers={"Cache-Control": "no-store"})

    def view(data):
        return {
            "photos": data["photos"],
            "version": data["version"],
            "canUndo": bool(data["history"]),
        }

    @router.get("/planner-mode")
    def planner_mode():
        return {"cloud": e._setting("studio_openai_text", False) is True}

    @router.post("/planner-mode")
    def save_planner_mode(body: dict):
        if type(body.get("cloud")) is not bool:
            raise HTTPException(400, "Choose a planning mode.")
        e._put_setting("studio_openai_text", body["cloud"])
        return planner_mode()

    @router.post("/director")
    def director(body: dict):
        from aos_engine import studio_director
        return studio_director.plan(body)

    @router.post("/plan")
    def plan(body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        return studio_planner.plan(body)

    @router.get("/looks")
    def looks():
        return view(library.current())

    @router.post("/discover")
    def discover(body: dict):
        if not lock.acquire(False):
            raise HTTPException(409, "Another portfolio is still loading.")
        try:
            with checked():
                return library.discover(body["url"])
        finally:
            lock.release()

    @router.get("/ref/{key}")
    def reference(key: str, ticket: str | None = None):
        with checked():
            return Response(
                library.image(key, ticket),
                media_type="image/jpeg",
                headers={"Cache-Control": "no-store"},
            )

    @router.post("/looks")
    def change(body: dict):
        with checked():
            ids = body.get("ids", [])
            if not isinstance(ids, list):
                raise TypeError("Choose photos to continue.")
            return view(
                library.change(body["version"], body["action"], ids, body.get("ticket"))
            )

    @router.post("/{sid}/reference")
    def save_reference(sid: str, body: dict):
        with checked(), e._preview_lock:
            f = e.get_frame(body["frame"])
            if (
                not f
                or f["shoot_id"] != sid
                or not (e.review_prediction(f["id"]) or {}).get("after_path")
            ):
                raise ValueError("Choose a finished edit from this shoot.")
            data, signature = look_library.preview_image(story.paths(e, f).read_bytes())
            key = sha256(data).hexdigest()
            meta = dict(id=key, page="On this Mac", source=f["id"], **signature)
            with look_library.LOCK:
                ticket = secrets.token_hex(16)
                library.pending[ticket] = (float("inf"), {key: (meta, data)})
                try:
                    return view(library.change(body["version"], "add", [key], ticket))
                finally:
                    library.pending.pop(ticket, None)

    @router.get("/{sid}/cull-audit")
    def cull_audit(sid: str):
        from aos_engine import shortlist_audit

        with checked():
            return shortlist_audit.audit(e, sid)

    @router.post("/{sid}/cull-audit")
    def add_flags(sid: str, body: dict):
        from aos_engine import shortlist_audit

        with checked():
            return shortlist_audit.request(e, sid, body)

    @router.post("/{sid}/shortlist-additions")
    def shortlist_additions(sid: str, body: dict):
        from aos_engine import shortlist_incoming

        with checked():
            return shortlist_incoming.recent(e, sid, body)

    @router.get("/{sid}/cull-status")
    def cull_status(sid: str):
        from . import cull_session

        with checked():
            if not e.get_shoot(sid):
                raise ValueError("Reopen the shoot.")
            return cull_session.status(e, sid)

    @router.get("/{sid}/summary")
    def summary(sid: str):
        with checked():
            if not e.get_shoot(sid):
                raise ValueError("Reopen the shoot.")
            frames = e.db.query(
                """SELECT f.id,filename,camera,lens,captured_at,pick,rating,scene_id,misfire,
                 EXISTS(SELECT 1 FROM predictions p WHERE p.frame_id=f.id) AS edited
                 FROM frames f WHERE f.shoot_id=? ORDER BY sort_index,filename,f.id""",
                (sid,),
            )
            combos = Counter((f["camera"], f["lens"]) for f in frames)
            return {
                "total": len(frames),
                "selected": sum(r["pick"] == 1 for r in frames),
                "rejected": sum(r["pick"] == -1 for r in frames),
                "edited": sum(r["edited"] for r in frames),
                "pairs": [
                    {"camera": a, "lens": b, "count": c}
                    for (a, b), c in combos.most_common()
                ],
                "frames": frames,
                "limits": LIMITS,
                "undo": changes.undo_info(sid),
            }

    @router.post("/{sid}/delivery")
    def delivery(sid: str, body: dict):
        from . import studio_delivery

        with checked(), e._preview_lock:
            return studio_delivery.prepare(
                e, sid, body["scope"], body.get("frame"), body.get("group")
            )

    @router.get("/{sid}/history/{fid}")
    def history(sid: str, fid: str):
        from aos_engine import studio_lineage

        with checked():
            return studio_lineage.overview(changes, sid, fid)

    @router.get("/{sid}/inspect/{fid}")
    def inspect(sid: str, fid: str, storyProof: str | None = None):
        from aos_engine import studio_detail, studio_face_fill, studio_find

        with checked():
            proof = (
                studio_detail.story_image(e, sid, fid, storyProof)
                if storyProof is not None
                else None
            )
            result = studio_find.inspect(e, sid, fid, proposed=proof)
            if storyProof is None:
                from aos_engine import studio_color_proof

                pred = e.prediction(fid) or {}
                result["lightroomColor"] = studio_color_proof.saved(fid, pred)
                result["faceBrush"] = studio_face_fill.handoff(
                    pred.get("local"), readings=True
                )
            return result

    @router.post("/{sid}/related")
    def related(sid: str, body: dict):
        from aos_engine import studio_moments

        with checked():
            return studio_moments.request(e, sid, body)

    @router.get("/{sid}/gallery/{key}")
    def resume_gallery(sid: str, key: str):
        from aos_engine import studio_gallery

        with checked():
            return studio_gallery.resume(e, sid, key)

    @router.post("/{sid}/gallery/{key}/fixes")
    def gallery_fixes(sid: str, key: str, body: dict):
        from aos_engine import studio_gallery

        with checked():
            if set(body) != {"topic", "care"}:
                raise ValueError("Choose one group from the gallery.")
            report = studio_gallery.resume(e, sid, key)
            projection = studio_gallery.corrections(e, sid, report, body["topic"], body["care"])
            return {"job": studio_gallery.open_corrections(e, sid, projection)}

    @router.get("/{sid}/gallery/{key}/{fid}")
    def gallery_photo(sid: str, key: str, fid: str):
        from aos_engine import studio_gallery

        with checked():
            return Response(
                studio_gallery.preview(e, sid, key, fid),
                media_type="image/jpeg",
                headers={"Cache-Control": "private, no-store"},
            )

    @router.post("/{sid}/tone")
    def tone(sid: str, body: dict):
        from aos_engine import studio_tone

        with checked():
            if not e.get_shoot(sid):
                raise ValueError("Open the shoot first.")
            spec = studio_tone.request(body)

            def run(job):
                def progress(i, n):
                    if e.is_cancelled(job):
                        raise ValueError("Cancelled")
                    if i <= 5 or i % 5 == 0 or i == n:
                        e.update_job(
                            job, progress=i / max(1, n),
                            message=f"Checking light · {i} of {n}",
                        )

                return studio_tone.scan(changes, sid, spec, progress)

            return spawn("studio-tone", sid, run)

    @router.post("/{sid}/tone/refine")
    def refine_tone(sid: str, body: dict):
        from aos_engine import studio_tone

        with checked():
            return studio_tone.refine(changes, sid, body)

    @router.post("/{sid}/tone/{key}")
    def tone_preview(sid: str, key: str, body: dict):
        from aos_engine import studio_tone

        with checked():
            if body:
                raise ValueError(studio_tone.STALE)
            return studio_tone.preview(changes, sid, key)

    @router.post("/{sid}/gallery")
    def gallery(sid: str, body: dict):
        from aos_engine import studio_gallery

        with checked():
            if (
                set(body) != {"scope"}
                or body["scope"] not in studio_gallery.SCOPES
                or not e.get_shoot(sid)
            ):
                raise ValueError("Choose a gallery in this shoot.")
            scope = body["scope"]

            def run(job):
                def progress(phase, i, n):
                    if e.is_cancelled(job):
                        raise ValueError("Cancelled")
                    if i % 10 == 0 or i == n:
                        label = "Checking faces" if phase == 0 else "Comparing frames"
                        e.update_job(
                            job,
                            progress=(phase + i / max(1, n)) / 2,
                            message=f"{label} · {i} of {n}",
                        )

                return studio_gallery.scan(e, sid, scope, progress=progress, refresh=True)

            return spawn("studio-gallery", sid, run)

    @router.post("/{sid}/lighting")
    def lighting(sid: str, body: dict):
        from aos_engine import studio_face_light, studio_people, studio_sequence

        with checked():
            if body["action"] in ("brushPreview", "applyBrushReview"):
                from aos_engine import studio_brush_review

                result = studio_brush_review.request(changes, sid, body)
                return Response(
                    json.dumps(result),
                    media_type="application/json",
                    headers={"Cache-Control": "no-store"},
                )
            if body["action"] != "scan":
                result = studio_sequence.inspect(changes, sid, body)
                if body["action"] == "cameraRaw":
                    return Response(json.dumps(result), media_type="application/json", headers={"Cache-Control": "no-store"})
                return result
            scope = body["scope"]
            mode = body.get("faces")
            brush = "care" in body
            if brush:
                studio_people.validate(body)
            elif "sourceScope" in body:
                raise ValueError("Choose a face brush review for this selection.")
            if "faces" in body and mode not in studio_face_light.MODES:
                raise ValueError("Choose a face lighting check.")
            frame = body.get("frame")
            if scope == "photo":
                if (
                    not mode
                    or not isinstance(frame, str)
                    or not e.db.query_one(
                        "SELECT id FROM frames WHERE id=? AND shoot_id=?", (frame, sid)
                    )
                ):
                    raise ValueError("Choose a photo from this shoot.")
            elif "frame" in body:
                raise ValueError("Choose just this photo or a group.")
            group = body.get("group")
            if scope == "group":
                if (
                    not mode
                    or not isinstance(group, list)
                    or not 1 <= len(group) <= 60
                    or not all(isinstance(fid, str) for fid in group)
                ):
                    raise ValueError("Choose a group of up to 60 edited photos.")
                studio_sequence._rows(e, sid, scope, group)
                if "sourceScope" in body:
                    studio_people.verify(e, sid, {"sourceScope": body["sourceScope"], "members": group})
            elif "group" in body:
                raise ValueError("Choose a single group for this check.")
            if scope not in (
                "group",
                "photo",
                "shoot",
                "edited",
                "story",
                "stars",
                "shortlist",
            ) or not e.get_shoot(sid):
                raise ValueError("Choose a group in this shoot.")

            def run(job):
                def progress(i, n):
                    if e.is_cancelled(job):
                        raise ValueError("Cancelled")
                    if i % (5 if mode else 25) == 0 or i == n:
                        e.update_job(
                            job, progress=i / max(1, n), message=f"Checking {i} of {n}"
                        )

                if mode:
                    report = studio_face_light.scan(
                        e,
                        sid,
                        scope,
                        mode,
                        ids=[frame] if scope == "photo" else group,
                        refresh=True,
                        progress=progress,
                        requested=scope == "photo" and brush,
                    )
                    if brush:
                        report["care"] = body["care"]
                        if "sourceScope" in body:
                            report.update(sourceScope=body["sourceScope"], members=group)
                            studio_people.verify(e, sid, report)
                    return report
                return studio_sequence.scan(e, sid, scope, progress=progress)

            return spawn("studio-lighting", sid, run)

    @router.post("/{sid}/balance")
    def balance(sid: str, body: dict):
        from aos_engine import studio_balance

        with checked():
            result = studio_balance.request(changes, sid, body)
            return Response(json.dumps(result), media_type="application/json", headers={"Cache-Control": "no-store"})

    @router.post("/{sid}/detail")
    def inspect_detail(sid: str, body: dict):
        from aos_engine import studio_detail

        with checked():
            return studio_detail.read(changes, sid, body)

    @router.post("/{sid}/find")
    def find(sid: str, body: dict):
        from aos_engine.studio_find import find as search

        with checked():
            story.storage(e, sid)

            def run(job):
                def progress(i, n):
                    if e.is_cancelled(job):
                        raise ValueError("Cancelled")
                    if i % 10 == 0:
                        e.update_job(
                            job, progress=i / max(1, n), message=f"Searching {i} of {n}"
                        )

                return search(
                    e,
                    sid,
                    body.get("text"),
                    progress,
                    grouping=body.get("grouping") is True,
                )

            return spawn("find", sid, run)

    @router.post("/{sid}/adjust")
    def adjust(sid: str, body: dict):
        with checked():
            if body["action"] == "preview":
                return changes.preview(sid, body)
            if body["action"] == "reopenVersions":
                return reopen_versions(changes, sid, body)
            if body["action"] == "tryAssistant":
                return try_assistant(changes, sid, body)
            if body["action"] == "revise":
                return changes.revise(sid, body)
            if body["action"] in ("saveReview", "resumeReview", "clearReview"):
                from aos_engine import studio_drafts

                if body["action"] == "saveReview":
                    return studio_drafts.save(changes, sid, body)
                return studio_drafts.resume(changes, sid, body)
            if body["action"] == "critique":
                from aos_engine import studio_critique

                return studio_critique.review(changes, sid, body)
            if body["action"] in ("checkProof", "proofDetail"):
                from aos_engine import studio_proofs

                if body["action"] == "proofDetail":
                    return studio_proofs.detail(changes, sid, body)
                return studio_proofs.trial(changes, sid, body)
            if body["action"] == "applyChecked":
                if (
                    set(body) != {"action", "confirm", "selected", "token"}
                    or body["confirm"] is not True
                    or not isinstance(body["selected"], list)
                    or not body["selected"]
                ):
                    raise ValueError("Review and confirm the selected photos.")
                return changes.commit(sid, body["token"], reviewed=body["selected"])
            if body["action"] == "sample":
                return changes.sample(sid, body["token"], body["frame"])
            if body["action"] == "histogram":
                return changes.histogram(sid, body["token"], body["frame"])
            if (
                set(body) != {"action", "confirm", "token"}
                or body.get("confirm") is not True
                or body["action"]
                not in (
                    "apply",
                    "undo",
                )
            ):
                raise ValueError("Review the scope before applying changes.")
            return changes.commit(sid, body["token"], undo=body["action"] == "undo")

    @router.get("/{sid}/story")
    def current(sid: str):
        with checked():
            return story.decorate(story.read(e, sid))

    @router.get("/{sid}/story/{fid}/proof/{key}")
    def proof(sid: str, fid: str, key: str):
        with checked():
            return Response(
                story.proof(e, sid, fid, key),
                media_type="image/jpeg",
                headers={"Cache-Control": "private, no-store"},
            )

    @router.post("/{sid}/story")
    def curate(sid: str, body: dict):
        with checked():
            version = body["version"]
            if body["action"] == "build":
                count = body["count"]
                story.storage(e, sid)

                def run(job):
                    def progress(i, n):
                        if e.is_cancelled(job):
                            raise ValueError("Cancelled.")
                        if i % 5 == 0:
                            e.update_job(
                                job,
                                progress=i / max(n, 1),
                                message=f"Considering {i} of {n} photos",
                            )

                    result = story.curate(e, sid, count, version, progress)
                    return {
                        "version": result["version"],
                        "count": len(result["frames"]),
                    }

                return spawn("story", sid, run)
            if body["action"] == "swap":
                return story.revise(e, sid, version, body["old"], body["new"])
            if body["action"] == "undo":
                return story.revise(e, sid, version, "undo", None)
            raise ValueError("Choose a story action.")

    @router.get("/workflows")
    def saved():
        with workflow.lock:
            return {
                "state": workflow.state(),
                "recipes": json.loads(templates.read_bytes())
                if templates.exists()
                else [],
            }

    @router.post("/workflows")
    def configure(body: dict):
        with checked():
            action = body["action"]
            if action == "poll":
                return workflow.poll()
            if action == "check":
                return studio_workflow.inspect(body)[0]
            if action in ("save", "remove"):
                with workflow.lock:
                    recipes = saved()["recipes"]
                    if action == "save":
                        name = body["name"].strip()
                        if (
                            not name
                            or len(name) > 50
                            or len(recipes) >= 30
                            or any(r["name"] == name for r in recipes)
                            or body["mode"]
                            not in ("cull", "import", "edit", "story", "edit-story")
                            or type(body["count"]) != int
                            or not 1 <= body["count"] <= 100
                        ):
                            raise ValueError(
                                "Use a unique workflow name and choose its steps."
                            )
                        recipes.append(
                            {
                                "id": secrets.token_hex(10),
                                "name": name,
                                "mode": body["mode"],
                                "count": body["count"],
                            }
                        )
                    else:
                        recipes = [r for r in recipes if r["id"] != body["id"]]
                    _replace(templates, json.dumps(recipes).encode())
                    return saved()
            return workflow.configure(body)

    from .agent_session import register_agents

    register_agents(app, guard, workflow, changes, color_checks)
    app.include_router(router)
