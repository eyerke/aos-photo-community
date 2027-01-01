"""Local HTTP API. Token auth on every route except /health.

D-15: the spec lists eight routes (§12.3) and leaves the rest open. This module
is the proposal. Semantics of cull, edit, consistency, and XMP follow the spec;
the extra routes cover the screens the spec's route list doesn't name.
See docs/API.md.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, FileResponse, JSONResponse, PlainTextResponse, StreamingResponse

from aos_engine import __version__
from aos_engine.catalog import CatalogError, inventory
from aos_engine.config import APP_VERSION, ENGINE_VERSION, engine_token, fixture_shoot_dir, pairing_target
from aos_engine.relink import Relinker
from aos_engine.service import Engine, _render_camera

_POOL = ThreadPoolExecutor(max_workers=4)


def _cull_version(engine) -> str:
    """The cull file shipped beside the slider head. It is not the slider version."""
    named = engine.brain().manifest.get("cull_ranker")
    if isinstance(named, str) and named.strip():
        return named.strip()
    return engine.brain().version


def create_app(root: Path | None = None) -> FastAPI:
    engine = Engine(root)
    relinker = Relinker(engine)
    token = engine_token()
    app = FastAPI(title="Studio—Y Photo Engine", version=ENGINE_VERSION)
    app.state.engine = engine
    # One RAW pipeline at a time keeps memory bounded while browsing another shoot.
    imports = ThreadPoolExecutor(max_workers=1, thread_name_prefix="photo-import")
    active_imports: dict[str, str] = {}
    app.state.token = token
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception):
        return JSONResponse(
            status_code=500,
            content={"detail": {"code": "E-ENG", "message": "The engine hit an unexpected error. No changes were saved."}},
        )

    def authorized(authorization: str | None, access_token: str | None) -> None:
        bearer = None
        if authorization and authorization.lower().startswith("bearer "):
            bearer = authorization.split(" ", 1)[1].strip()
        if bearer == token or access_token == token:
            return
        raise HTTPException(status_code=401, detail={"code": "E-AUTH", "message": "Engine token missing or wrong."})

    def guard(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)) -> Engine:
        authorized(authorization, access_token)
        return engine

    from aos_photo.backup import register_backups
    register_backups(app, guard)
    from aos_photo.finder import register_finder
    from aos_photo.catalog_keywords import register_keywords
    register_keywords(app, guard)
    from aos_photo.apple import register_apple
    register_apple(app, guard)
    from aos_photo.finish import register_finish
    register_finish(app, guard)
    register_finder(app, guard)

    @app.get("/shoots/{shoot_id}/proof")
    def proof(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        if not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail="Shoot not found")
        from aos_photo.proof import proof_sheet
        report = proof_sheet(engine, shoot_id)
        settings = engine.db.query_one("SELECT workflow FROM shoot_workflows WHERE shoot_id=?", (shoot_id,))
        report["preselected"] = bool(settings and settings["workflow"] == "edit_only")
        return report

    @app.get("/health")
    def health():
        model = "unavailable"
        try:
            if engine._brain is not None:
                model = engine._brain.version
            else:
                from aos_engine.brains import resolve_brain_dir, _manifest_of

                manifest = _manifest_of(resolve_brain_dir(engine.root)) or {}
                model = manifest.get("version") or model
        except Exception:
            model = "unavailable"
        return {"ok": True, "engine": ENGINE_VERSION, "app": APP_VERSION, "model": model, "platform": "mac-apple-silicon"}

    def _xmp_request(shoot_id, body):
        # The older export and sync URLs must not widen an explicit subset.
        if "frame_ids" in body and body["frame_ids"] is None:
            raise HTTPException(400, detail="Missing photo selection.")
        if type(body.get("beside", False)) is not bool:
            raise HTTPException(400, detail="Choose a sidecar destination.")
        return _xmp_write(shoot_id, beside=body.get("beside") is True,
                          frame_ids=body.get("frame_ids"), revisions=body.get("revisions"),
                          metadata=body.get("metadata"), catalog_check=body.get("catalog_check"),
                          edit_revisions=body.get("edit_revisions"))

    def _xmp_write(shoot_id: str, beside: bool, frame_ids=None, revisions=None, metadata=None, catalog_check=None, edit_revisions=None) -> dict:
        selected = None
        if frame_ids is not None:
            if not isinstance(frame_ids, list) or not frame_ids or not all(isinstance(fid, str) and fid for fid in frame_ids):
                raise HTTPException(400, detail="Select at least one edited photo.")
            selected = set(frame_ids)
            if not selected.issubset(engine.predictions_for(shoot_id)):
                raise HTTPException(409, detail="The selection changed. Reload the write plan.")
        try:
            if revisions is not None:
                if (not isinstance(revisions, dict) or set(revisions) != selected
                        or not all(isinstance(value, str) and value for value in revisions.values())):
                    raise HTTPException(400, detail="Refresh the write plan and check the selected originals.")
            if edit_revisions is not None and (
                revisions is None or not isinstance(edit_revisions, dict) or set(edit_revisions) != selected
                or not all(isinstance(v, str) and v for v in edit_revisions.values())
            ):
                raise HTTPException(400, detail="Refresh the handoff and check the selected edits.")
            from aos_engine.xmp import validate_iptc

            try:
                template = validate_iptc({} if metadata is None else metadata)
            except ValueError as exc:
                raise HTTPException(400, detail=str(exc)) from exc
            if template and selected is None:
                raise HTTPException(400, detail="Select photos for IPTC metadata.")
            catalog_guard = None
            if catalog_check is not None:
                if (not beside or not selected or not revisions or not isinstance(catalog_check, dict)
                        or not isinstance(catalog_check.get("revision"), str)):
                    raise HTTPException(400, detail="Check the catalog and selection again.")
                from aos_engine.catalog_review import compare_catalog
                rows = [dict(id=row["id"], path=row["path"], revision=revisions[row["id"]])
                        for row in engine.list_frames(shoot_id) if row["id"] in selected]
                report, catalog_guard = compare_catalog(catalog_check.get("path"), rows, catalog_check["revision"])
                if set(report["issues"]) != selected or any(report["issues"].values()):
                    raise HTTPException(409, detail="The catalog or XMP differs. Review the selection again.")
            result = engine.write_xmp(shoot_id, beside=beside, frame_ids=selected, revisions=revisions,
                                      metadata=template, catalog_guard=catalog_guard, edit_revisions=edit_revisions)
        except CatalogError as exc:
            raise HTTPException(409, detail=exc.message) from exc
        except OSError as exc:
            raise HTTPException(
                status_code=500,
                detail={"code": "E-ENG", "message": "XMP write failed. RAW files were not changed."},
            ) from exc
        if selected is None and result.get("code") == "E-ENG" and not result.get("files_updated"):
            raise HTTPException(
                status_code=500,
                detail={"code": "E-ENG", "message": result.get("message") or "XMP write failed. RAW files were not changed."},
            )
        return result

    def _spawn(kind: str, shoot_id: str | None, work) -> dict:
        job = engine.create_job(kind, shoot_id)

        def run():
            try:
                result = work(job["id"])
                engine.finish_job(job["id"], result if isinstance(result, dict) else {"ok": True})
            except Exception as exc:
                if engine.is_cancelled(job["id"]):
                    return
                engine.fail_job(job["id"], f"{type(exc).__name__}: {exc}")

        _POOL.submit(run)
        return {"job_id": job["id"]}

    from aos_photo.portrait_routes import register_portraits
    register_portraits(app, guard, _spawn)
    from aos_photo.studio import register_studio
    register_studio(app, guard, _spawn)

    from .first_edit import FirstEdit
    starters = FirstEdit(engine)
    # Freeze the choice at startup. An old bookmark or local request cannot
    # opt a library into the comparison experiment.
    experimental_first_edit = os.environ.get("AOS_EXPERIMENTAL_FIRST_EDIT") == "1"
    engine.db.execute("""UPDATE jobs SET status='error',step='interrupted',
        message='Interrupted before saving. Compare again to retry.',
        error='Interrupted before saving. Compare again to retry.'
        WHERE kind='first-edit' AND status='running'""")

    @app.get("/shoots/{shoot_id}/first-edit")
    def first_status(shoot_id: str, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        return starters.status(shoot_id)

    @app.post("/shoots/{shoot_id}/first-edit/{action}")
    def first_action(shoot_id: str, action: str, body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        if not experimental_first_edit and not (
                action == "undo" or (action == "preferences" and body.get("action") == "reset")):
            raise HTTPException(409, detail="Experimental edits are off. Use AI edit for this shoot.")
        try:
            if action == "preview":
                return starters.preview(shoot_id, body)
            if action == "preferences":
                return starters.preferences(shoot_id, body)
            if action == "apply":
                plan = starters.approved(shoot_id, body)
                return _spawn("first-edit", shoot_id, lambda job: starters.apply(plan, job))
            if action == "undo":
                return starters.undo(shoot_id, body.get("token"))
            raise ValueError("Choose a supported editing action.")
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(409 if isinstance(exc, RuntimeError) else 400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(409, detail="Check the drive and available space. Compare again.") from exc

    @app.post("/train")
    def train(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        action = (body or {}).get("action") or "start"
        try:
            return engine.train_action(action)
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-TRN", "message": str(exc)}) from exc

    @app.get("/status")
    def status(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return engine.engine_status()

    @app.post("/predict_cull")
    def predict_cull(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        shoot_id = body.get("shoot_id")
        if not shoot_id or not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        sensitivity = float(body.get("sensitivity", 0.5))
        keepers = int(body.get("keepers_per_group", 1))
        return _spawn("cull", shoot_id, lambda job_id: engine.cull(shoot_id, sensitivity, keepers, job_id))

    @app.post("/predict_sliders")
    def predict_sliders(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        shoot_id = body.get("shoot_id")
        if not shoot_id or not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        preset_id = body.get("preset") or "ey"
        version = body.get("version")
        try:
            from aos_engine.intensity import parse_intensity

            intensity = parse_intensity(body.get("intensity", 1.0))
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": str(exc)}) from exc
        return _spawn("edit", shoot_id, lambda job_id: engine.edit(shoot_id, preset_id, version, job_id, intensity=intensity))

    @app.post("/write_xmp")
    def write_xmp_root(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        shoot_id = body.get("shoot_id")
        if not shoot_id:
            raise HTTPException(400, detail={"code": "E-XMP", "message": "shoot_id is required."})
        return _xmp_request(shoot_id, body)

    @app.post("/export")
    def export_root(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        shoot_id = body.get("shoot_id")
        if not shoot_id:
            raise HTTPException(400, detail={"code": "E-EXP", "message": "shoot_id is required."})
        if "frame_ids" in body and body["frame_ids"] is None:
            raise HTTPException(400, detail="Missing photo selection.")
        fmt = (body.get("format") or "xmp").lower()
        if fmt == "xmp":
            return _xmp_request(shoot_id, body)
        if fmt not in {"jpeg", "jpg", "tiff", "tif"}:
            raise HTTPException(400, detail={"code": "E-EXP", "message": "Export is xmp, jpeg, or tiff. xmp is the Lightroom round-trip."})
        try:
            if any(k in body for k in ("preset", "preset_ids", "presets")):
                raise ValueError("Use the delivery endpoint for presets.")
            return engine.export_frames(shoot_id, body.get("frame_ids"), "jpeg" if fmt in {"jpeg", "jpg"} else "tiff")
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-EXP", "message": str(exc)}) from exc

    @app.get("/frames/{frame_id}/critique")
    def critique_preview(frame_id: str, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        from aos_engine.critique import preview
        return JSONResponse(preview(engine, frame_id), headers={"Cache-Control": "no-store"})

    @app.post("/frames/{frame_id}/critique")
    def request_critique(frame_id: str, body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        from aos_engine.critique import critique
        return JSONResponse(critique(engine, frame_id, body), headers={"Cache-Control": "no-store"})

    @app.post("/providers/openai/check")
    def check_openai(body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        from aos_engine.critique import check_access
        return JSONResponse(check_access(body), headers={"Cache-Control": "no-store"})

    @app.get("/providers")
    def providers_list(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return {"providers": engine.list_providers(), "retouch_mode": engine.retouch_mode()}

    @app.post("/providers")
    def providers_change(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        action = body.get("action") or "add"
        try:
            if action == "add":
                return engine.add_provider(body)
            if action == "remove":
                return engine.remove_provider(body.get("id") or "")
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-PRV", "message": str(exc)}) from exc
        raise HTTPException(400, detail={"code": "E-PRV", "message": "Provider action is add or remove."})

    @app.get("/job/{job_id}")
    def job_status(job_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        row = engine.get_job(job_id)
        if not row:
            raise HTTPException(404, detail={"code": "E-JOB", "message": "That job doesn't exist."})
        return row

    @app.post("/job/{job_id}")
    def job_action(job_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        action = (body or {}).get("action") or "status"
        if action == "status":
            row = engine.get_job(job_id)
            if not row:
                raise HTTPException(404, detail={"code": "E-JOB", "message": "That job doesn't exist."})
            return row
        if action == "cancel":
            try:
                return engine.cancel_job(job_id)
            except KeyError:
                raise HTTPException(404, detail={"code": "E-JOB", "message": "That job doesn't exist."}) from None
        raise HTTPException(400, detail={"code": "E-JOB", "message": "Job action is status or cancel."})

    @app.get("/version")
    def version(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return {
            "app": APP_VERSION,
            "engine": __version__,
            "model": engine.brain().version,
            "pairing_target": pairing_target(),
            "pairing_gate": False,
            "license": "MIT",
            "platform": "mac-apple-silicon",
            "providers": ["CPUExecutionProvider"],
            "platform_note": "The product is a Mac app on Apple Silicon. This process is the local engine. The browser UI is a test harness when it is not running inside the Mac app.",
        }

    @app.get("/fixtures/sample-shoot")
    def sample_shoot(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        path = fixture_shoot_dir()
        return {"path": str(path), "exists": path.is_dir(), "name": path.name}

    @app.post("/import/choose-folder")
    def choose_folder(authorization: str | None = Header(default=None)):
        guard(authorization, None)
        import subprocess
        import sys
        if sys.platform != "darwin":
            raise HTTPException(400, detail={"message": "Paste the folder path on this computer."})
        try:
            chosen = subprocess.run(
                ["/usr/bin/osascript", "-e", 'POSIX path of (choose folder with prompt "Choose a photo folder")'],
                capture_output=True, text=True, timeout=180, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise HTTPException(503, detail={"message": "Folder picker unavailable. Paste a path instead."}) from None
        if chosen.returncode and "-128" not in chosen.stderr:
            raise HTTPException(503, detail={"message": "Folder picker unavailable. Paste a path instead."})
        return {"path": chosen.stdout.rstrip("\n") if not chosen.returncode else None}

    @app.get("/frames/{frame_id}/looks/{preset_id}")
    def look_preview(frame_id: str, preset_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.pipeline import apply_develop
        from aos_engine.raw_decode import _resize_linear
        from aos_photo.color_grading import rgb_to_jpeg_bytes
        from fastapi.responses import Response

        frame = engine.get_frame(frame_id)
        preset = engine.presets.get(preset_id)
        if not frame or not preset:
            raise HTTPException(404, detail="Photo or preset unavailable")
        try:
            linear = engine.edit_linear(frame)
        except OSError:
            raise HTTPException(409, "Repair unavailable. Restore or undo it in Cull.") from None
        if linear is None:
            raise HTTPException(422, detail="No photo preview available")
        camera = _render_camera(frame)
        values = preset["base_preset"]
        if camera == "JPEG":
            # As in the editor, allow for the camera's existing JPEG tone curve.
            values = dict(values)
            values["Exposure2012"] = .2 * float(values.get("Exposure2012") or 0)
            for key in ("Contrast2012", "Highlights2012", "Shadows2012", "Whites2012", "Blacks2012"):
                values[key] = .3 * float(values.get(key) or 0)
        image = apply_develop(_resize_linear(linear, 520), values,
                              frame.get("as_shot_temp") or 5500, frame.get("as_shot_tint") or 0,
                              camera=camera)
        return Response(rgb_to_jpeg_bytes(image), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=120"})

    @app.get("/import/inspect")
    def import_inspect(
        path: str, previews: bool = False, large_previews: bool = False,
        authorization: str | None = Header(default=None), access_token: str | None = Query(default=None),
    ):
        guard(authorization, access_token)
        try:
            return engine.inspect_folder(path, previews, large_previews=large_previews)
        except OSError as exc:
            raise HTTPException(400, detail={"code": "E-ING-01", "message": "Import didn't complete. Files already imported are kept."}) from exc

    @app.get("/welcome")
    def welcome(authorization: str | None = Header(default=None)):
        guard(authorization, None)
        preference = engine._setting("welcome_v1", None)
        if preference is not None:
            return {"show": False, "genre": preference.get("genre")}
        # An existing library or a trained style takes precedence on upgrade.
        existing = engine.db.query_one("SELECT id FROM shoots LIMIT 1")
        if existing or engine.personal_style_status().get("personal_ready"):
            engine._put_setting("welcome_v1", {})
            return {"show": False, "genre": None}
        return {"show": True, "genre": None}

    @app.put("/welcome")
    def finish_welcome(body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        if set(body) - {"genre"} or body.get("genre") not in (None, "weddings", "portraits", "commercial", "personal"):
            raise HTTPException(400, "Choose a photography workflow.")
        previous = engine._setting("welcome_v1", {})
        engine._put_setting("welcome_v1", {"genre": body.get("genre", previous.get("genre"))})
        return {"ok": True}

    @app.get("/settings")
    def get_settings(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        linear = engine.cache_bytes(("linear",))
        return {
            "data_location": str(engine.root),
            "free_bytes": shutil.disk_usage(engine.root).free,
            "linear_cache_bytes": linear,
            "working_limit_bytes": engine.working_limit,
            "preview_cache_bytes": linear + engine.cache_bytes(("renders", "previews")),
            "pairing_target": pairing_target(),
            "app": APP_VERSION,
            "engine": ENGINE_VERSION,
            "models": [
                {"id": "cull-lambdarank", "version": _cull_version(engine), "provider": "lightgbm"},
                {"id": "slider-huber", "version": engine.brain().version, "provider": "lightgbm"},
            ],
            "license": "MIT",
            "platform": "mac-apple-silicon",
            "retouch_mode": engine.retouch_mode(),
            "fast_mode": False,
            "blinkfix_enabled": engine.blinkfix_enabled(),
        }

    @app.put("/settings")
    def put_settings(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        if "blinkfix_enabled" in body:
            engine.set_blinkfix_enabled(bool(body.get("blinkfix_enabled")))
        return {
            "blinkfix_enabled": engine.blinkfix_enabled(),
            "data_location": str(engine.root),
        }

    @app.post("/cache/clear")
    def clear_cache(linear_only: bool = Query(default=False), authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        running = engine.db.query("SELECT id FROM jobs WHERE status='running' LIMIT 1")
        if running:
            raise HTTPException(409, detail={"code": "E-JOB", "message": "Clear preview cache is disabled while a job is running."})
        return engine.clear_preview_cache(linear_only=linear_only)

    @app.get("/logs")
    def logs(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return PlainTextResponse(engine.tail_logs() or "(no log lines yet)")

    @app.get("/presets")
    def list_presets(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return {"presets": engine.presets.list(), "experimental_first_edit": experimental_first_edit}

    @app.post("/presets/custom")
    def save_custom_preset(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        try:
            return engine.presets.save_custom(str(body.get("name") or "Custom look"), body.get("sliders") or {}, body.get("source_id"))
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-PRS-01", "message": str(exc)}) from exc

    @app.post("/presets/import-json")
    def import_preset_json(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.presets.import_json(body or {})
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-PRS-01", "message": str(exc)}) from exc

    @app.get("/personal-style")
    def personal_style(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return engine.personal_style_status()

    @app.post("/personal-style/catalog")
    def training_candidates(body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        from .catalog_style import scan
        import sqlite3
        try:
            return scan(body.get("path", ""))[0]
        except CatalogError as exc:
            raise HTTPException(400, detail=exc.message) from None
        except (ValueError, OSError, sqlite3.Error):
            raise HTTPException(400, detail="Check this catalog and the availability of its RAW originals.") from None

    @app.get("/personal-style/favorites")
    def favorite_list(offset: int = Query(default=0, ge=0), authorization: str | None = Header(default=None),
                      access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        rows = engine.db.query("""SELECT f.id, f.shoot_id, f.filename, s.name AS shoot, e.token
                                  FROM style_favorites e JOIN frames f ON f.id=e.frame_id
                                  JOIN shoots s ON s.id=f.shoot_id
                                  ORDER BY e.rowid DESC LIMIT 25 OFFSET ?""", (offset,))
        return {"items": rows[:24], "more": len(rows)>24}

    @app.post("/frames/{frame_id}/favorite")
    def favorite(frame_id: str, body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.favorites import count, save
        try:
            token = save(engine.db, frame_id, body)
        except ValueError as exc:
            raise HTTPException(409, detail={"code":"E-FAV", "message":str(exc)}) from exc
        return {"token": token, "count": count(engine.db)}

    @app.post("/personal-style/train")
    def personal_style_train(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        if body.get("source") == "favorites":
            return _spawn("personal-style", None, lambda job_id: engine.train_personal_style("", job_id, favorites=True))
        folder = str(body.get("path") or "")
        if not folder:
            raise HTTPException(400, detail={"code": "E-TRN-01", "message": "Choose a folder of raw files with Lightroom .xmp sidecars."})
        if body.get("source") == "finished":
            return _spawn("personal-style", None, lambda job_id: engine.train_personal_style(folder, job_id, finished=True))
        return _spawn("personal-style", None, lambda job_id: engine.train_personal_style(folder, job_id, revision=body.get("revision"), holdout=body.get("holdout")))

    @app.post("/personal-style/learning")
    def learning_settings(body: dict, authorization: str | None = Header(default=None),
                          access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from .learning import configure
        try:
            configure(engine.db, body.get("enabled"), body.get("reset", False))
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-TRN-01", "message": str(exc)}) from exc
        return engine.personal_style_status()

    def returned_settings(body, approve):
        from .learning import returned_xmp
        try:
            return returned_xmp(engine.db, body, approve=approve)
        except (ValueError, OSError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Check the local RAW and XMP."
            raise HTTPException(409, detail={"code": "E-TRN-02", "message": message}) from exc

    @app.post("/personal-style/review-xmp")
    def review_xmp(body: dict, authorization: str | None = Header(default=None),
                   access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return returned_settings(body, False)

    @app.post("/personal-style/approve-xmp")
    def approve_xmp(body: dict, authorization: str | None = Header(default=None),
                    access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return returned_settings(body, True)

    @app.post("/personal-style/activate")
    def personal_style_activate(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.activate_personal_style(str((body or {}).get("source") or "shipped"))
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-TRN-01", "message": str(exc)}) from exc

    @app.get("/presets/{preset_id}")
    def get_preset(preset_id: str, version: str | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        preset = engine.presets.get(preset_id, version)
        if not preset:
            raise HTTPException(404, detail={"code": "E-PRS-01", "message": "This style file is damaged or wasn't signed."})
        return preset

    @app.get("/presets/{preset_id}/versions")
    def preset_versions(preset_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return {"versions": engine.presets.versions(preset_id)}

    @app.post("/presets/{preset_id}/duplicate")
    def duplicate(preset_id: str, body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.presets.duplicate(preset_id, body.get("id") or f"{preset_id}-copy", body.get("name") or "Copy")
        except KeyError:
            raise HTTPException(404, detail={"code": "E-PRS-01", "message": "This style file is damaged or wasn't signed."})

    @app.post("/presets/{preset_id}/rollback")
    def rollback(preset_id: str, body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        version = body.get("version")
        versions = engine.presets.versions(preset_id)
        if not any(item["version"] == version for item in versions):
            raise HTTPException(404, detail={"code": "E-PRS-01", "message": "That version isn't in the history."})
        for item in versions:
            item["status"] = "active" if item["version"] == version else "retained"
            engine.presets.save(item)
        return engine.presets.get(preset_id, version)

    @app.post("/presets/train")
    def train(body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        """Grade a catalog and register a preset shell. Does not fit new heads.

        Real head training needs the photographer's catalogs and is not claimed
        here. The active EY version is left unchanged (E-TRN-01 contract).
        """
        guard(authorization, access_token)
        catalog = body.get("catalog")
        if not catalog:
            raise HTTPException(400, detail={"code": "EM-CAT-01", "message": "Choose one or more Lightroom catalogs (.lrcat) to learn from."})
        try:
            report = inventory(catalog, engine.root / "datasets")
        except CatalogError as exc:
            raise HTTPException(400, detail={"code": exc.code, "message": exc.message})
        hand = report["edit_types"]["hand"]
        if hand >= 6000:
            grade = "Master"
        elif hand >= 2000:
            grade = "Standard"
        elif hand >= 500:
            grade = "Starter"
        elif hand >= 20:
            grade = "Kickstart"
        else:
            grade = None
        if grade is None:
            raise HTTPException(400, detail={"code": "EM-STY-01", "message": "No hand-edited photos found. Start from a built-in style and edit 20 photos to teach it."})
        return {
            "status": "graded",
            "grade": grade,
            "active_version_unchanged": True,
            "inventory": report,
            "note": "Heads were not retrained. EY 1.0.0 stays the active preset.",
        }

    @app.post("/presets/{preset_id}/export")
    def export_preset(preset_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            folder = engine.presets.export_dir(preset_id, engine.root / "exports" / "presets")
        except KeyError:
            raise HTTPException(404, detail={"code": "E-PRS-01", "message": "This style file is damaged or wasn't signed."})
        return {"path": str(folder)}

    @app.post("/presets/import")
    def import_preset(body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        path = Path(body.get("path") or "")
        manifest = path / "manifest.json"
        if not manifest.exists():
            raise HTTPException(400, detail={"code": "E-PRS-01", "message": "This style file is damaged or wasn't signed."})
        preset = json.loads(manifest.read_text(encoding="utf-8"))
        for name in ("base_preset", "targets", "habits"):
            file = path / f"{name}.json"
            if file.exists():
                preset[name] = json.loads(file.read_text(encoding="utf-8"))
        if not preset.get("base_preset") or not preset.get("targets"):
            raise HTTPException(400, detail={"code": "E-PRS-01", "message": "This style file is damaged or wasn't signed."})
        preset["signed"] = False
        preset["status"] = "active"
        return engine.presets.save(preset)

    @app.get("/presets/{preset_id}/json")
    def export_preset_json(preset_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.presets.as_json(preset_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-PRS-01", "message": "This style file is damaged or wasn't signed."})

    @app.delete("/presets/{preset_id}")
    def delete_preset(preset_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.presets.delete(preset_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-PRS-01", "message": "This style file is damaged or wasn't signed."})
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-PRS-01", "message": str(exc)}) from exc

    @app.post("/inventory")
    def inventory_route(body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return inventory(body.get("catalog") or "", engine.root / "datasets")
        except CatalogError as exc:
            raise HTTPException(400, detail={"code": exc.code, "message": exc.message})

    @app.post("/shoots")
    def create_shoot(body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        folder = body.get("path")
        if not isinstance(folder, str) or not folder.strip() or not Path(folder).expanduser().is_dir():
            raise HTTPException(400, detail={"code": "E-ING-01", "message": "Import didn't complete. Files already imported are kept."})
        if body.get("name") is not None and not isinstance(body["name"], str):
            raise HTTPException(400, detail="Enter a shoot name.")
        include_pairs = body.get("include_pairs", False)
        if not isinstance(include_pairs, bool):
            raise HTTPException(400, detail="Choose whether to include paired JPEGs.")
        workflow = body.get("workflow", "import")
        if workflow not in ("import", "cull", "edit", "edit_only"):
            raise HTTPException(400, detail="Unknown import workflow")
        preset = body.get("preset") or "ey"
        if not isinstance(preset, str) or engine.presets.get(preset) is None:
            raise HTTPException(400, detail="Choose an available profile.")
        job_id = engine.create_job("import")["id"]
        active_imports[job_id] = body.get("name") or Path(folder).name

        def run():
            try:
                if engine.is_cancelled(job_id):
                    return
                result = engine.prepare_shoot(folder, body.get("name"), job_id, preset, workflow, include_pairs=include_pairs)
                engine.finish_job(job_id, result)
                if not result.get("skipped"):
                    active_imports.pop(job_id, None)
            except Exception as exc:
                if not engine.is_cancelled(job_id):
                    engine.fail_job(job_id, str(exc))
            finally:
                if engine.is_cancelled(job_id):
                    active_imports.pop(job_id, None)

        imports.submit(run)
        return {"job_id": job_id}

    @app.get("/imports")
    def import_activity(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        items = []
        for job_id, name in active_imports.copy().items():
            row = engine.get_job(job_id)
            if row and row["status"] != "cancelled":
                items.append({**{k: row[k] for k in ("id", "shoot_id", "status", "step", "progress", "message")},
                              "name": name, "skipped": len(row.get("result", {}).get("skipped", []))})
        return {"items": items}

    @app.delete("/imports/{job_id}")
    def dismiss_import(job_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        row = engine.get_job(job_id)
        if row and row["status"] == "running":
            raise HTTPException(409, detail="Import still running.")
        active_imports.pop(job_id, None)
        return {"ok": True}

    @app.get("/shoots")
    def shoots(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return {"shoots": engine.list_shoots()}

    @app.get("/shoots/{shoot_id}")
    def shoot(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        row = engine.get_shoot(shoot_id)
        if not row:
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        return row

    @app.get("/shoots/{shoot_id}/workflow")
    def shoot_workflow(shoot_id: str, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        from aos_engine.workflow import workflow_detail
        result = workflow_detail(engine, shoot_id)
        if result is None:
            raise HTTPException(404, detail="Shoot not found")
        return result

    @app.post("/shoots/{shoot_id}/workflow")
    def set_finished(shoot_id: str, body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        finished = body.get("finished")
        if not isinstance(finished, bool):
            raise HTTPException(400, detail="Choose Finished or In progress.")
        with engine.db.transaction() as conn:
            if not conn.execute("SELECT 1 FROM shoots WHERE id=?", (shoot_id,)).fetchone():
                raise HTTPException(404, detail="Shoot not found")
            conn.execute("""INSERT INTO shoot_workflows(shoot_id,finished) VALUES(?,?)
                         ON CONFLICT(shoot_id) DO UPDATE SET finished=excluded.finished""",
                         (shoot_id, int(finished)))
        return {"finished": finished}

    @app.post("/shoots/{shoot_id}/cover")
    def set_cover(shoot_id: str, body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        frame_id = body.get("frame_id")
        if "frame_id" not in body or (frame_id is not None and (not isinstance(frame_id, str) or not frame_id)):
            raise HTTPException(400, detail="Choose a photo or reset the cover.")
        if not engine.choose_cover(shoot_id, frame_id):
            raise HTTPException(404, detail="That preview is no longer in this shoot.")
        return {"chosen_cover": frame_id}

    @app.post("/shoots/{shoot_id}/relink/check")
    def check_folder(shoot_id: str, body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        folder = body.get("path")
        if not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail="Shoot unavailable.")
        if not isinstance(folder, str) or not folder.strip():
            raise HTTPException(400, detail="Choose a folder.")
        return _spawn("relink", shoot_id, lambda job: relinker.check(shoot_id, folder, job))

    @app.post("/shoots/{shoot_id}/relink/apply")
    def reconnect_folder(shoot_id: str, body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        try:
            return relinker.apply(shoot_id, str(body.get("job_id", "")))
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(409, detail=str(exc) if isinstance(exc, ValueError)
                                else "Folder unavailable. Check the originals again.") from None

    @app.post("/shoots/{shoot_id}/rename")
    def rename(shoot_id: str, body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        from .rename import rename_batch
        try:
            return rename_batch(engine, shoot_id, body)
        except (ValueError, OSError, TypeError) as exc:
            raise HTTPException(409, detail=str(exc)) from None

    @app.post("/shoots/{shoot_id}/clocks")
    def clocks(shoot_id: str, body: dict, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        from .clock_sync import inspect_clocks, change_clock
        try:
            if body.get("action") == "check-series":
                if body.keys() != {"action"}:
                    raise ValueError("Check capture times for one whole shoot.")
                if not engine.get_shoot(shoot_id):
                    raise HTTPException(404, detail="Open an available shoot.")
                from .clock_gaps import report
                return report(engine.db, shoot_id)
            if body.get("action") == "apply":
                return change_clock(engine.db, shoot_id, body)
            return inspect_clocks(engine.db, shoot_id, body.get("reference"), body.get("other"))
        except (ValueError, OverflowError, TypeError) as exc:
            raise HTTPException(409, detail=str(exc)) from None

    @app.get("/shoots/{shoot_id}/frames")
    def frames(shoot_id: str, review: bool = False, include_embeddings: bool = False, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        if review and not include_embeddings:
            history = engine.db.query_one("SELECT token FROM shortlist_history WHERE shoot_id=?", (shoot_id,))
            from .shortlist import target_guide
            photos = engine.review_frames(shoot_id)
            return JSONResponse({"frames": photos, "shortlist_target": target_guide(photos),
                                 "shortlist_undo": history["token"] if history else None})
        return {"frames": engine.list_frames(shoot_id, include_embeddings=include_embeddings)}

    @app.post("/shoots/{shoot_id}/frames/{frame_id}/swap-alternate")
    def swap_alternate(shoot_id: str, frame_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.swap_alternate(shoot_id, frame_id, body)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."})
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-BLK", "message": str(exc)})

    @app.get("/shoots/{shoot_id}/frames/{frame_id}/blinkfix")
    def blink_choices(shoot_id: str, frame_id: str, authorization: str | None = Header(default=None),
                      access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return {"people": engine.blink_choices(shoot_id, frame_id)}

    @app.post("/shoots/{shoot_id}/frames/{frame_id}/blinkfix")
    def blinkfix(shoot_id: str, frame_id: str, choices: dict[str, str] | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        if not engine.blinkfix_enabled():
            raise HTTPException(409, detail={"code": "E-BLK", "message": "Fix Blink is turned off. Enable it in Settings."})
        if not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        job = engine.create_job("blinkfix", shoot_id)

        def run():
            try:
                engine.update_job(job["id"], progress=0.2, step="blinkfix", message="Checking the burst donor")
                if engine.is_cancelled(job["id"]):
                    return
                result = engine.blinkfix(shoot_id, frame_id, choices)
                engine.finish_job(job["id"], result)
            except Exception as exc:
                if engine.is_cancelled(job["id"]):
                    return
                engine.fail_job(job["id"], str(exc))

        _POOL.submit(run)
        return {"job_id": job["id"]}

    @app.delete("/blink-patches/{patch_id}")
    def undo_blink_patch(patch_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.undo_blink_patch(patch_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-BLK", "message": "That blink fix isn't in the library."})

    @app.get("/blink-patches/{patch_id}/proof")
    def blink_proof(patch_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        row = engine.blink_patch(patch_id)
        path = row.get("proof_path") if row else None
        if not path or not Path(path).is_file() or row.get("undone_at"):
            raise HTTPException(404, detail={"code": "E-BLK", "message": "That blink fix isn't in the library."})
        return FileResponse(path, media_type="image/jpeg")

    @app.post("/shoots/{shoot_id}/cull")
    def cull(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        if not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        job = engine.create_job("cull", shoot_id)

        def run():
            try:
                result = engine.cull(shoot_id, float(body.get("sensitivity", 0.5)), int(body.get("keepers_per_group", 1)), job["id"])
                engine.finish_job(job["id"], result)
            except Exception as exc:
                engine.fail_job(job["id"], str(exc))

        _POOL.submit(run)
        return {"job_id": job["id"]}

    @app.post("/shoots/{shoot_id}/story-cull")
    def prepare_story_cull(shoot_id: str, wedding: bool = False, authorization: str | None = Header(default=None)):
        guard(authorization, None)
        from aos_engine import story_cull

        if not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail="Shoot unavailable.")
        try:
            return story_cull.prepare(engine, shoot_id, wedding=wedding)
        except (RuntimeError, OSError) as exc:
            raise HTTPException(409, detail="Check the local wedding model and previews." if wedding else "Check local previews and Apple Vision availability.") from exc

    @app.post("/shoots/{shoot_id}/cull-learning")
    def cull_learning(shoot_id: str, body: dict, authorization: str | None = Header(default=None),
                      access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from . import cull_learning as learning
        try:
            return learning.handle(engine, shoot_id, body)
        except ValueError as exc:
            raise HTTPException(409, detail=str(exc)) from exc

    @app.post("/shoots/{shoot_id}/select-top")
    def select_top(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        if not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        try:
            if any(k in body and type(body[k]) is not bool for k in ("exact", "preview", "avoid_blinks", "spread", "story", "wedding", "personal")):
                raise ValueError
            if "n" in body and type(body["n"]) is not int:
                raise ValueError
            if "revision" in body and not isinstance(body["revision"], str):
                raise ValueError
            if "must_keep" in body and not isinstance(body["must_keep"], dict):
                raise HTTPException(400, detail="Invalid required photos.")
            for key in ("pinned", "excluded"):
                ids = body.get(key, [])
                if not isinstance(ids, list) or not all(isinstance(i, str) and i for i in ids):
                    raise HTTPException(400, detail="Invalid shortlist overrides.")
            n = body.get("n", 100)
        except (TypeError, ValueError):
            raise HTTPException(400, detail={"code": "E-CUL-01", "message": "Select top N needs a number of photos."})
        if body.get("preview") is not True and not body.get("revision"):
            raise HTTPException(400, detail="Preview this shortlist before changing flags.")
        if n < 1:
            raise HTTPException(400, detail={"code": "E-CUL-01", "message": "Select top N needs at least one photo."})
        try:
            return engine.select_top(shoot_id, n, exact=body.get("exact") is True, story=body.get("story") is True, wedding=body.get("wedding") is True, personal=body.get("personal") is True,
                                     preview=body.get("preview") is True, spread=body.get("spread") is True,
                                     avoid_blinks=body.get("avoid_blinks") is True, revision=body.get("revision"),
                                     pinned=body.get("pinned"), excluded=body.get("excluded"),
                                     must_keep=body.get("must_keep"))
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-CUL-01", "message": str(exc)})

    @app.post("/shoots/{shoot_id}/shortlist/alternatives")
    def shortlist_alternatives(shoot_id: str, body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        if not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail="Open an available shoot.")
        from .shortlist_alternates import review
        try:
            return review(engine.db, shoot_id, body)
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(400 if isinstance(exc, ValueError) else 409, detail=str(exc)) from None

    @app.post("/shoots/{shoot_id}/shortlist/undo")
    def undo_shortlist(shoot_id: str, body: dict, authorization: str | None = Header(default=None),
                       access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.shortlist import undo_last
        try:
            return undo_last(engine.db, shoot_id, body.get("token"))
        except RuntimeError as exc:
            raise HTTPException(409, detail=str(exc))

    @app.post("/shoots/{shoot_id}/edit")
    def edit(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        if not engine.get_shoot(shoot_id):
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        ids = body.get("frame_ids")
        if "frame_ids" in body and (not isinstance(ids, list) or not ids or
                                    not all(isinstance(fid, str) and fid for fid in ids)):
            raise HTTPException(400, detail="Select at least one photo.")
        preset_id = body.get("preset") or body.get("preset_id") or "ey"
        version = body.get("version")
        try:
            from aos_engine.intensity import parse_intensity

            intensity = parse_intensity(body.get("intensity", 1.0))
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": str(exc)}) from exc

        job = engine.create_job("edit", shoot_id)

        def run():
            try:
                result = engine.edit(shoot_id, preset_id, version, job["id"], intensity=intensity, frame_ids=ids, profile_version=body.get("profile_version"),
                                     unedited_only=body.get("unedited_only") is True)
                engine.finish_job(job["id"], result)
            except Exception as exc:
                engine.fail_job(job["id"], f"{type(exc).__name__}: {exc}")

        _POOL.submit(run)
        return {"job_id": job["id"]}

    @app.post("/shoots/{shoot_id}/undo")
    @app.post("/shoots/{shoot_id}/undo-cull")
    def undo(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.undo_to_ingest(shoot_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        except RuntimeError as exc:
            raise HTTPException(409, detail={"code": "E-CUL-BUSY", "message": str(exc)}) from exc

    @app.get("/shoots/{shoot_id}/consistency")
    def consistency(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            report = engine.consistency(shoot_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-CON-01", "message": "Consistency couldn't be calculated."})
        if not engine.predictions_for(shoot_id):
            report["empty"] = "EM-CON-01"
        return report

    @app.post("/shoots/{shoot_id}/lighting-groups/{group_id}/match")
    def match_lighting(shoot_id: str, group_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            params = body or {}
            if "target_id" in params and not params["target_id"]:
                raise RuntimeError("Choose a photo to match.")
            return engine.match_lighting_group(shoot_id, group_id, params.get("reference_id"), params.get("target_id"))
        except KeyError:
            raise HTTPException(404, detail={"code": "E-CON-01", "message": "That lighting group isn't in this shoot."})
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-CON-01", "message": str(exc)}) from exc

    @app.post("/shoots/{shoot_id}/lighting-groups/{group_id}/smooth")
    def smooth_lighting(shoot_id: str, group_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        try:
            return engine.smooth_lighting_group(
                shoot_id,
                group_id,
                exposure=float(body.get("exposure", 0.55)),
                white_balance=float(body.get("white_balance", 0.55)),
            )
        except KeyError:
            raise HTTPException(404, detail={"code": "E-CON-01", "message": "That lighting group isn't in this shoot."})

    @app.post("/shoots/{shoot_id}/lighting-groups/undo")
    def undo_lighting(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.undo_lighting_group(shoot_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-CON-01", "message": "Consistency couldn't be calculated."})

    @app.get("/shoots/{shoot_id}/kickstart")
    def kickstart(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return engine.kickstart(shoot_id)

    @app.post("/shoots/{shoot_id}/style-offset")
    def style_offset(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.apply_style_offset(shoot_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-STY-01", "message": str(exc)})

    @app.post("/shoots/{shoot_id}/kickstart/apply")
    def kickstart_apply(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.apply_kickstart(shoot_id)
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-KS-01", "message": str(exc)})

    @app.get("/shoots/{shoot_id}/constraints")
    def get_constraints(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return engine.get_constraints(shoot_id)

    @app.put("/shoots/{shoot_id}/constraints")
    def put_constraints(shoot_id: str, body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return engine.set_constraints(shoot_id, body.get("locks") or {}, body.get("base") or {}, body.get("seed_ids") or [])

    @app.post("/shoots/{shoot_id}/overrides")
    def overrides(shoot_id: str, body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            value = float(body["value"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": "Slider value must be a finite number."})
        if value != value or value in {float("inf"), float("-inf")}:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": "Slider value must be a finite number."})
        try:
            return engine.override(
                body["frame_id"],
                body["slider"],
                value,
                body.get("scope") or "frame",
                body.get("phase") or "after",
                body.get("frame_ids"),
                individual=body.get("individual") is True, shoot_id=shoot_id,
                defer_preview=body.get("defer_preview") is True,
            )
        except KeyError:
            raise HTTPException(404, detail={"code": "E-EDT-01", "message": "Editing didn't complete. No changes were saved."})
        except RuntimeError:
            raise HTTPException(400, detail={"code": "EM-EDT-01", "message": "This shoot hasn't been edited yet."})
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": str(exc)}) from exc

    @app.post("/frames/{frame_id}/reset")
    def reset(frame_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.reset_overrides(frame_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-EDT-01", "message": "Editing didn't complete. No changes were saved."})

    @app.post("/frames/{frame_id}/reset-slider")
    def reset_slider(frame_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        name = str(body.get("slider") or "")
        if not name:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": "Name the slider to reset."})
        try:
            return engine.reset_slider(frame_id, name)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-EDT-01", "message": "Editing didn't complete. No changes were saved."})

    @app.post("/frames/{frame_id}/geometry")
    def geometry(frame_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.set_geometry(frame_id, body or {})
        except KeyError as exc:
            raise HTTPException(404, detail={"code": "E-GEO", "message": "That frame has no edit to crop."}) from exc

    @app.post("/shoots/{shoot_id}/frames/{frame_id}/auto-straighten")
    def auto_straighten_frame(shoot_id: str, frame_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.auto_straighten(shoot_id, frame_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."}) from None
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-GEO", "message": str(exc)}) from exc

    @app.post("/shoots/{shoot_id}/auto-straighten")
    def auto_straighten_shoot(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        frame_ids = body.get("frame_ids")
        try:
            return engine.auto_straighten_shoot(shoot_id, [str(item) for item in frame_ids] if isinstance(frame_ids, list) else None)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."}) from None

    @app.post("/shoots/{shoot_id}/frames/{frame_id}/smart-crop")
    def smart_crop_frame(shoot_id: str, frame_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        try:
            return engine.smart_crop_frame(shoot_id, frame_id, preset=str(body.get("preset") or "rule-of-thirds"))
        except KeyError:
            raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."}) from None
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-GEO", "message": str(exc)}) from exc

    @app.post("/shoots/{shoot_id}/smart-crop")
    def smart_crop_shoot(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        frame_ids = body.get("frame_ids")
        try:
            return engine.smart_crop_shoot(
                shoot_id,
                preset=str(body.get("preset") or "rule-of-thirds"),
                frame_ids=[str(item) for item in frame_ids] if isinstance(frame_ids, list) else None,
            )
        except KeyError:
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."}) from None

    @app.post("/shoots/{shoot_id}/intensity")
    def set_intensity(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        try:
            from aos_engine.intensity import parse_intensity

            intensity = parse_intensity(body.get("intensity", 1.0))
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": str(exc)}) from exc
        frame_ids = body.get("frame_ids")
        try:
            return engine.set_intensity(shoot_id, intensity, [str(item) for item in frame_ids] if isinstance(frame_ids, list) else None)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."}) from None

    @app.post("/shoots/{shoot_id}/match-look")
    def match_look(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        reference_id = str(body.get("reference_id") or body.get("reference") or "")
        if not reference_id:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": "Match Look needs a reference frame."})
        frame_ids = body.get("frame_ids")
        try:
            return engine.match_look(
                shoot_id,
                reference_id,
                [str(item) for item in frame_ids] if isinstance(frame_ids, list) else None,
                use_edited=bool(body.get("use_edited", True)),
            )
        except KeyError:
            raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."}) from None
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": str(exc)}) from exc

    @app.post("/shoots/{shoot_id}/frames/{frame_id}/local-adjust")
    def local_adjust(shoot_id: str, frame_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.set_local_adjust(shoot_id, frame_id, body or {})
        except KeyError:
            raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."}) from None
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": str(exc)}) from exc

    @app.post("/frames/{frame_id}/reset-raw")
    def reset_raw(frame_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.reset_raw(frame_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-EDT-01", "message": "Editing didn't complete. No changes were saved."})

    @app.post("/shoots/{shoot_id}/sync-edits")
    def sync_edits(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        source = str(body.get("source_id") or "")
        frame_ids = body.get("frame_ids") or []
        sliders = body.get("sliders") or []
        if not source or not isinstance(frame_ids, list) or not frame_ids or not isinstance(sliders, list) or not sliders:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": "Sync needs a source frame, the other frames, and the sliders."})
        try:
            return engine.sync_edits(
                shoot_id,
                source,
                [str(item) for item in frame_ids],
                [str(item) for item in sliders],
                mode=str(body.get("mode") or "absolute"),
                values=body.get("values") if isinstance(body.get("values"), dict) else None,
                write_xmp=bool(body.get("write_xmp", True)),
            )
        except KeyError:
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
        except RuntimeError as exc:
            raise HTTPException(400, detail={"code": "E-EDT-01", "message": str(exc)})

    @app.post("/frames/{frame_id}/flag")
    def flag(frame_id: str, body: dict, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        label = body.get("label") if "label" in body else None
        if label is not None:
            label = str(label).strip()
        try:
            return engine.set_flag(
                frame_id,
                pick=body.get("pick"),
                rating=body.get("rating"),
                label=label,
                locked=True,
            )
        except KeyError:
            raise HTTPException(404, detail={"code": "E-CUL-01", "message": "Culling didn't complete. Your flags are unchanged."})

    @app.get("/frames/{frame_id}")
    def frame(frame_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        row = engine.get_frame(frame_id)
        if not row:
            raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."})
        pred = engine.prediction(frame_id)
        row["prediction"] = pred
        ahead = getattr(engine, "review_ahead", None)
        if pred and ahead is not None:
            ahead.focus(row)
        favorite = engine.db.query_one("SELECT token FROM style_favorites WHERE frame_id=?", (frame_id,))
        row["favorite_token"] = favorite["token"] if favorite else None
        return row

    @app.head("/frames/{frame_id}/detail")
    def detail_ready(frame_id: str, authorization: str | None = Header(default=None)):
        guard(authorization)
        return Response(status_code=200 if engine.detail_cached(frame_id) else 204,
                        headers={"Cache-Control": "no-store"})

    @app.post("/shoots/{shoot_id}/frames/{frame_id}/prepare-detail")
    def prepare_detail(shoot_id: str, frame_id: str, authorization: str | None = Header(default=None)):
        guard(authorization)
        try:
            return engine.prepare_detail(shoot_id, frame_id)
        except KeyError:
            raise HTTPException(404, detail="Photo not found in this shoot.")

    @app.get("/frames/{frame_id}/preview")
    def preview(
        frame_id: str,
        tier: str = "screen",
        authorization: str | None = Header(default=None),
        access_token: str | None = Query(default=None),
    ):
        guard(authorization, access_token)
        if tier == "original":
            path = engine.original_preview(frame_id)
        else:
            from .adobe_develop import preview as adobe_preview
            path = adobe_preview(engine, frame_id, cached_only=tier != "full")
            if not path:
                path = engine.full_preview(frame_id) if tier == "full" else engine.screen_preview(frame_id)
        if not path or not Path(path).exists():
            raise HTTPException(404, detail={"code": "T-THM-01", "message": "Preview isn't available."})
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.get("/frames/{frame_id}/adjustment-proof")
    def adjustment_proof(frame_id: str, control: str, value: float, display: str = "native",
                         authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        headers = {"Cache-Control": "no-store"}
        try:
            import math
            from . import adobe_develop
            if not math.isfinite(value):
                raise ValueError("A finite adjustment is required.")
            proof = None
            if display == "editor":
                try:
                    proof = adobe_develop.slider(engine, frame_id, control, value)
                except (OSError, RuntimeError, ValueError):
                    # Never replace an accurate display estimate with a stale render.
                    return Response(status_code=204, headers=headers)
            if proof is None:
                proof = engine.adjustment_proof(frame_id, control, value)
        except KeyError:
            raise HTTPException(404, detail="No saved edit for this photo.")
        except ValueError as exc:
            raise HTTPException(400, detail=str(exc))
        except OSError:
            proof = None
        if proof is None:
            return Response(status_code=204, headers=headers)
        return Response(content=proof, media_type="image/jpeg", headers=headers)

    @app.get("/frames/{frame_id}/render")
    def render(
        frame_id: str,
        which: str = "after",
        geometry: str = "1",
        authorization: str | None = Header(default=None),
        access_token: str | None = Query(default=None),
    ):
        guard(authorization, access_token)
        pred = engine.prediction(frame_id) if which == "before" else engine.review_prediction(frame_id)
        if not pred:
            raise HTTPException(404, detail={"code": "EM-EDT-01", "message": "This shoot hasn't been edited yet."})
        path = pred.get("before_path") if which == "before" else pred.get("after_path")
        if which == "after" and str(geometry) not in {"0", "false", "plain"}:
            from .adobe_develop import preview as adobe_preview
            path = adobe_preview(engine, frame_id) or path
        if path and which != "before" and str(geometry) in {"0", "false", "plain"}:
            plain = Path(path).with_name(Path(path).stem + "-plain.jpg")
            if plain.is_file():
                path = str(plain)
        if not path or not Path(path).exists():
            raise HTTPException(404, detail={"code": "E-EDT-01", "message": "Editing didn't complete. No changes were saved."})
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})

    @app.post("/shoots/{shoot_id}/write-plan")
    def write_plan(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return engine.write_plan(shoot_id)

    @app.post("/shoots/{shoot_id}/check-catalog")
    def check_catalog(shoot_id: str, body: dict, authorization: str | None = Header(default=None),
                      access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.catalog_review import compare_catalog
        revisions = body.get("revisions")
        if not isinstance(revisions, dict) or not revisions or not all(isinstance(v, str) and v for v in revisions.values()):
            raise HTTPException(400, detail="Select available photos from the write plan.")
        rows = [dict(id=row["id"], path=row["path"], revision=revisions[row["id"]])
                for row in engine.list_frames(shoot_id) if row["id"] in revisions]
        if len(rows) != len(revisions):
            raise HTTPException(409, detail="Refresh the write plan and check the selection.")
        try:
            return compare_catalog(body.get("path"), rows)[0]
        except (CatalogError, OSError) as exc:
            raise HTTPException(409, detail=str(exc)) from exc

    @app.post("/shoots/{shoot_id}/write-iptc")
    def write_iptc(shoot_id: str, body: dict, authorization: str | None = Header(default=None),
                   access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.iptc import process
        try:
            with engine._sidecar_lock:
                return process(engine, shoot_id, body)
        except ValueError as exc:
            raise HTTPException(400, detail=str(exc)) from exc

    @app.post("/shoots/{shoot_id}/write-xmp")
    def write_xmp(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        return _xmp_request(shoot_id, body)

    @app.post("/shoots/{shoot_id}/export")
    def export_route(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        if "frame_ids" in body and body["frame_ids"] is None:
            raise HTTPException(400, detail="Missing photo selection.")
        fmt = (body.get("format") or "xmp").lower()
        if fmt == "xmp":
            return _xmp_request(shoot_id, body)
        if fmt not in {"jpeg", "jpg", "tiff", "tif"}:
            raise HTTPException(400, detail={"code": "E-EXP", "message": "Export is xmp, jpeg, or tiff."})
        try:
            if "preset_ids" in body or "presets" in body:
                raise ValueError("Use the delivery endpoint for multiple presets.")
            return engine.export_frames(
                shoot_id,
                body.get("frame_ids"),
                "jpeg" if fmt in {"jpeg", "jpg"} else "tiff",
                preset_id=body.get("preset"),
                template=body.get("template") or "{original}",
                prefix=body.get("prefix") or "",
                watermark=body.get("watermark"),
            )
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-EXP", "message": str(exc)}) from exc

    @app.get("/export-presets")
    def export_presets(authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        return engine.export_presets()

    @app.post("/export-presets")
    def save_export_preset(body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        try:
            return engine.save_export_preset(body or {})
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-EXP", "message": str(exc)}) from exc

    @app.post("/shoots/{shoot_id}/xmp/sync")
    def xmp_sync(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        body = body or {}
        try:
            action = str(body.get("action") or "read")
            if action == "write":
                result = _xmp_request(shoot_id, body)
                result["action"] = "write"
                return result
            return engine.xmp_sync(shoot_id, action, beside=bool(body.get("beside", False)))
        except KeyError as exc:
            raise HTTPException(404, detail={"code": "E-XMP", "message": "That shoot isn't in the library."}) from exc
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-XMP", "message": str(exc)}) from exc

    @app.post("/photos/{photo_id}/retouch/prepare")
    def retouch_prepare(photo_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.lumen import prepare_photo

        body = body or {}
        if body.get("provider") not in (None, "local"):
            raise HTTPException(400, "Portrait touch-up is local only.")
        try:
            return prepare_photo(engine, photo_id, face=body.get("face", "all"), provider="local")
        except KeyError:
            raise HTTPException(404, detail={"code": "E-RET", "message": "That photo isn't in the library."}) from None
        except FileNotFoundError as exc:
            raise HTTPException(404, detail={"code": "E-RET", "message": str(exc)}) from exc
        except Exception as exc:
            raise HTTPException(400, detail={"code": "E-RET", "message": str(exc) or "Portrait Touch-Up could not prepare this photo."}) from exc

    @app.get("/photos/{photo_id}/retouch/layers/{layer_name}")
    def retouch_layer(photo_id: str, layer_name: str, face: str | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.lumen import layer_file

        try:
            path = layer_file(photo_id, layer_name, face or "all")
        except KeyError:
            raise HTTPException(404, detail={"code": "E-RET", "message": "That touch-up layer is not one of the five tools."}) from None
        except FileNotFoundError:
            raise HTTPException(404, detail={"code": "E-RET", "message": "Prepare Portrait Touch-Up before reading layers."}) from None
        return FileResponse(path, media_type="image/png")

    @app.post("/photos/{photo_id}/retouch/save-copy")
    def retouch_save_copy(photo_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.lumen import save_retouched_copy

        body = body or {}
        try:
            return save_retouched_copy(
                engine,
                photo_id,
                recipe=body.get("recipe") or body,
                face=body.get("face", "all"),
                fmt=body.get("format") or "jpg",
            )
        except KeyError:
            raise HTTPException(404, detail={"code": "E-RET", "message": "That photo isn't in the library."}) from None
        except (FileNotFoundError, RuntimeError) as exc:
            raise HTTPException(400, detail={"code": "E-RET", "message": str(exc)}) from exc

    @app.post("/shoots/{shoot_id}/retouch/batch")
    def retouch_batch(shoot_id: str, body: dict | None = None, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        from aos_engine.lumen import batch_retouch

        try:
            return batch_retouch(engine, shoot_id, body or {})
        except KeyError:
            raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."}) from None
        except (FileNotFoundError, RuntimeError) as exc:
            raise HTTPException(400, detail={"code": "E-RET", "message": str(exc)}) from exc

    @app.post("/shoots/{shoot_id}/retouch")
    def retouch(shoot_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        """Q13 is a v1.x stub. It never blocks import, cull, sliders, or XMP."""
        guard(authorization, access_token)
        mode = engine.retouch_mode()
        if mode == "off":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "Q13",
                    "message": "Retouch is a v1.x stub and the local-or-BYOK toggle is off. The core flow does not use it.",
                    "shoot_id": shoot_id,
                    "mode": mode,
                },
            )
        return {
            "stub": True,
            "version": "v1.x",
            "mode": mode,
            "shoot_id": shoot_id,
            "message": "Retouch is stubbed. No pixels were read, sent, or written.",
        }

    @app.get("/jobs/{job_id}")
    def job(job_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)
        row = engine.get_job(job_id)
        if not row:
            raise HTTPException(404, detail={"code": "E-JOB", "message": "That job doesn't exist."})
        return row

    @app.get("/jobs/{job_id}/events")
    def job_events(job_id: str, authorization: str | None = Header(default=None), access_token: str | None = Query(default=None)):
        guard(authorization, access_token)

        def stream():
            last = None
            for _ in range(600):
                row = engine.get_job(job_id)
                if row is None:
                    yield "event: error\ndata: missing\n\n"
                    return
                payload = json.dumps({"status": row["status"], "progress": row["progress"], "step": row["step"], "message": row["message"], "error": row["error"]})
                if payload != last:
                    yield f"data: {payload}\n\n"
                    last = payload
                if row["status"] in {"done", "error", "cancelled"}:
                    return
                time.sleep(0.3)

        return StreamingResponse(stream(), media_type="text/event-stream")

    return app
