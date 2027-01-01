"""HTTP routes for the Wave 14 delivery engine.

Auth matches the rest of the local engine: bearer token or access_token query.
"""

from __future__ import annotations

import subprocess
import threading
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from fastapi import Response, APIRouter, Header, HTTPException, Query, Request

from aos_engine import learning
from aos_engine.exporting import delivery_metadata
from aos_photo.gallery import match_favorites
from aos_photo.delivery_recovery import Journal, validate_saved
from aos_photo.export_presets import PresetStore, clear_progress, delivery_storage, get_progress, preflight_delivery, preview_name, run_delivery, set_progress

router = APIRouter(tags=["export-delivery"])
_POOL = ThreadPoolExecutor(max_workers=2)


def _authorized(request: Request, authorization: str | None, access_token: str | None) -> None:
    token = request.app.state.token
    bearer = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization.split(" ", 1)[1].strip()
    if bearer == token or access_token == token:
        return
    raise HTTPException(status_code=401, detail={"code": "E-AUTH", "message": "Engine token missing or wrong."})


def _engine(request: Request):
    return request.app.state.engine


def _store(request: Request) -> PresetStore:
    return PresetStore(_engine(request).root)


@router.get("/export/delivery/presets")
def list_presets(
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    return {**_store(request).list_all(), "storage": delivery_storage(_engine(request).root)}


@router.post("/export/delivery/presets")
def save_preset(
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    try:
        return _store(request).upsert(body or {})
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "E-EXP", "message": str(exc)}) from exc


@router.delete("/export/delivery/presets/{preset_id}")
def delete_preset(
    preset_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    try:
        return _store(request).delete(preset_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-EXP", "message": "That export preset isn't saved."}) from None
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "E-EXP", "message": str(exc)}) from exc


@router.post("/export/delivery/preview-name")
def name_preview(
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    body = body or {}
    suffix = str(body.get("suffix") or ".jpg")
    try:
        name = preview_name(
            str(body.get("template") or "{original}"),
            original=str(body.get("original") or "IMG_0001.ARW"),
            shoot=str(body.get("shoot") or "Shoot"),
            seq=int(body.get("seq") or 1),
            date=str(body.get("date") or "20261024"),
            rating=body.get("rating") if body.get("rating") is not None else 0,
            preset=str(body.get("preset") or "print"),
            suffix=suffix,
        )
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(400, detail={"code": "E-EXP", "message": "Use a valid sequence number with up to 12 digits."}) from exc
    return {"filename": name, "template": body.get("template") or "{original}"}


@router.post("/shoots/{shoot_id}/export/favorites")
def preview_favorites(
    shoot_id: str,
    request: Request,
    body: dict,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    """Read a local receipt. Never open a path supplied by a client."""
    _authorized(request, authorization, access_token)
    try:
        return match_favorites(_engine(request).db, shoot_id, body.get("text"))
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "E-EXP", "message": str(exc)}) from exc


@router.get("/shoots/{shoot_id}/export/unfinished")
def unfinished_delivery(
    shoot_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    last = engine.db.query_one(
        "SELECT id FROM jobs WHERE shoot_id=? AND kind='export' ORDER BY rowid DESC LIMIT 1",
        (shoot_id,),
    )
    job = engine.get_job(last["id"]) if last else None
    result = (job or {}).get("result") or {}
    if not job or job["status"] not in {"done", "cancelled"} or not result.get("remaining"):
        return {}
    return {"job_id": job["id"], "frame_ids": result["order"], "remaining": len(result["remaining"]),
            "interrupted": bool(result.get("interrupted")), "saved": result.get("file_count", 0),
            "output_folder": result.get("output_folder", ""),
            "presets": [preset["name"] for preset in result.get("settings", [])]}


@router.post("/shoots/{shoot_id}/export/delivery")
def start_delivery(
    shoot_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    if not engine.get_shoot(shoot_id):
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
    payload = body or {}
    resume = payload.get("resume_job")
    queued_settings = None
    if not resume:
        try:
            delivery_metadata(payload)
            if "studio_delivery" in payload:
                from .studio_delivery import verify
                verify(engine, shoot_id, payload)
            payload, queued_settings = preflight_delivery(engine, shoot_id, payload)
        except ValueError as exc:
            raise HTTPException(400, detail={"code": "E-EXP", "message": str(exc)}) from exc
    if resume:
        last = engine.get_job(str(resume)) or {}
        result = last.get("result") or {}
        if (last.get("shoot_id") != shoot_id or last.get("kind") != "export"
                or last.get("status") not in {"cancelled", "done"} or not result.get("remaining")):
            raise HTTPException(409, detail={"code": "E-EXP", "message": "This export cannot be resumed."})
        try:
            validate_saved(result)
            # Reject stale reviews before a new job can obscure the resumable one.
            # The worker checks again after queueing in case a photo changed.
            plan = result.get("plan") or {}
            if "studio_delivery" in plan:
                from .studio_delivery import verify

                verify(engine, shoot_id, plan, result)
        except OSError as exc:
            raise HTTPException(409, detail={"code": "E-EXP", "message":
                "Cannot check this export. Reconnect the drive and try again."}) from exc
        except ValueError as exc:
            raise HTTPException(409, detail={"code": "E-EXP", "message": str(exc)}) from exc
    with engine.db.transaction() as conn:
        if resume:
            scope = set(result.get("order") or [])
            repairs = {row["hero_frame_id"]: row["id"] for row in conn.execute(
                "SELECT hero_frame_id, id FROM blink_patches WHERE shoot_id=? AND undone_at IS NULL", (shoot_id,))
                if row["hero_frame_id"] in scope}
            if repairs != result.get("repairs", {}):
                raise HTTPException(409, detail={"code": "E-EXP", "message":
                    "Eye repairs changed. Start a new export to keep the set consistent."})
            latest = conn.execute("SELECT id FROM jobs WHERE kind='export' AND shoot_id=? ORDER BY rowid DESC LIMIT 1",
                                  (shoot_id,)).fetchone()
            if not latest or latest["id"] != resume:
                raise HTTPException(409, detail={"code": "E-EXP", "message": "A newer export exists. Check its status."})
        try:
            capture = learning.capture_delivery(conn, shoot_id, payload)
        except Exception:
            engine.log("Style learning unavailable for this export.")
            capture = None
        job = engine.create_job("export", shoot_id, connection=conn)
        journal = Journal(engine.db, job["id"], conn, result if resume else None)

    engine.automation.publish(force=True)
    set_progress(job["id"], status="running")

    def work():
        try:
            result = run_delivery(
                engine, shoot_id, payload, job_id=job["id"], journal=journal,
                queued_settings=queued_settings,
            )
            if result.get("cancelled") or engine.is_cancelled(job["id"]):
                return
            engine.finish_job(job["id"], result)
            if capture:
                try:
                    learning.complete(engine.db, shoot_id, capture, result)
                except Exception:
                    engine.log("Delivered photos. Could not save style corrections.")
        except Exception as exc:
            if journal.restore_queued_retry():
                return
            if engine.is_cancelled(job["id"]):
                set_progress(job["id"], status="cancelled")
                return
            engine.fail_job(job["id"], f"{type(exc).__name__}: {exc}")

        finally:
            clear_progress(job["id"])
            journal.close()

    _POOL.submit(work)
    return {"job_id": job["id"]}


@router.get("/export/delivery/jobs/{job_id}")
def delivery_job(
    job_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    live = get_progress(job_id) or {}
    row = engine.get_job(job_id)
    if not row:
        raise HTTPException(404, detail={"code": "E-JOB", "message": "That job doesn't exist."})
    result = row.get("result") if isinstance(row.get("result"), dict) else live.get("result")
    return {
        "job_id": job_id,
        "finder": sys.platform == "darwin",
        # cancel_job marks the row immediately. Wait for the current file to
        # finish before offering resume so it is never written twice.
        "status": "stopping" if row.get("status") == "cancelled" and not result and live.get("status") == "running" else row.get("status"),
        "progress": row.get("progress") or 0,
        "step": row.get("step"),
        "message": row.get("error") or live.get("message") or row.get("message"),
        "error": row.get("error"),
        "completed": live.get("completed", (result or {}).get("completed", 0)),
        "total": live.get("total", (result or {}).get("total", 0)),
        "current_filename": live.get("current_filename") or "",
        "preset_name": live.get("preset_name") or "",
        "output_folder": (result or {}).get("output_folder") or live.get("output_folder") or "",
        "file_count": (result or {}).get("file_count") or live.get("file_count") or 0,
        "result": result,
    }


@router.post("/export/delivery/jobs/{job_id}/cancel")
def cancel_delivery(
    job_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    try:
        row = engine.cancel_job(job_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-JOB", "message": "That job doesn't exist."}) from None
    live = get_progress(job_id) or {}
    return {
        "job_id": job_id,
        "status": row.get("status"),
        "cancelled": True,
        "completed": live.get("completed", 0),
        "total": live.get("total", 0),
        "output_folder": live.get("output_folder") or "",
        "file_count": live.get("file_count") or 0,
    }


def _checked_images(engine, job_id, index=None):
    """One receipt snapshot. Only handoff requires every image on disk."""
    job = engine.get_job(job_id) or {}
    result = job.get("result")
    if not isinstance(result, dict):
        raise HTTPException(409, "Complete this export first.")
    files, sizes, identities = (result.get(k) for k in ("files", "sizes", "identities"))
    if (job.get("kind") != "export" or job.get("status") != "done"
            or not isinstance(job.get("shoot_id"), str) or not job["shoot_id"]
            or not all(isinstance(v, list) for v in (files, sizes, identities))
            or not files or len(files) != len(identities) or len(files) != len(sizes)
            or type(result.get("file_count")) is not int or len(files) != result["file_count"]
            or not isinstance(result.get("output_folder"), str)
            or any(result.get(k) for k in ("cancelled", "skipped", "remaining", "low_space"))):
        raise HTTPException(409, "Complete this export first.")
    # Older receipts have neither work counter. A partial modern pair cannot
    # establish completion, even if the job itself reached the done state.
    if "completed" in result or "total" in result:
        total, completed = result.get("total"), result.get("completed")
        if (type(total) is not int or type(completed) is not int
                or completed != total or not 0 < total <= len(files)):
            raise HTTPException(409, "Complete this export first.")
    if "count" in result and (type(result["count"]) is not int or result["count"] != len(files)):
        raise HTTPException(409, "Invalid export receipt.")
    if index is not None and not 0 <= index < len(files):
        raise HTTPException(404, "Choose a saved JPEG or TIFF.")
    base = Path(engine.root).absolute()
    root = base / "exports" / job["shoot_id"]
    folder = Path(result["output_folder"])
    selected = []
    seen = set()
    seen_files = set()
    try:
        resolved = folder.resolve()
        if (root.parent != base / "exports" or root.name != job["shoot_id"] or ".." in root.parts
                or not folder.is_relative_to(root) or ".." in folder.parts
                or resolved != base.resolve() / folder.relative_to(base)):
            raise HTTPException(409, "Export location changed.")
        for i in range(len(files)) if index is None else (index,):
            if not isinstance(files[i], str):
                raise HTTPException(409, "Invalid export receipt.")
            path, size, identity = Path(files[i]), sizes[i], identities[i]
            if path.suffix.lower() == ".xmp":
                if index is not None:
                    raise HTTPException(404, "Choose a saved JPEG or TIFF.")
                continue
            if (path in seen or path.suffix.lower() not in {".jpg", ".jpeg", ".tif", ".tiff"}
                    or not path.is_relative_to(folder) or ".." in path.parts
                    or path.resolve() != resolved / path.relative_to(folder)):
                raise HTTPException(409, "Export location changed.")
            stat = path.stat()
            if (not isinstance(identity, list) or not all(type(n) is int for n in identity)
                    or [stat.st_dev, stat.st_ino, stat.st_mtime_ns] != identity
                    or not path.is_file() or type(size) is not int or size <= 0 or stat.st_size != size):
                raise HTTPException(409, "Export files changed. Export again before sharing.")
            file_id = (stat.st_dev, stat.st_ino)
            if file_id in seen_files:
                raise HTTPException(409, "Duplicate image in export receipt.")
            seen_files.add(file_id)
            seen.add(path)
            selected.append(dict(path=str(path), size=size, identity=identity))
    except (OSError, RuntimeError, ValueError):
        raise HTTPException(409, "Export unavailable.") from None
    if not selected:
        raise HTTPException(409, "No unique images available.")
    return selected


def share_files(engine, job_id, *, photos=False):
    """Check the entire saved image set before exposing any files."""
    rows = _checked_images(engine, job_id)
    if photos:
        return [row for row in rows if Path(row["path"]).suffix.lower() in (".jpeg", ".jpg")]
    return [row["path"] for row in rows]


@router.get("/export/delivery/jobs/{job_id}/photos-receipt")
def photos_receipt(job_id: str, request: Request, authorization: str | None = Header(default=None)):
    _authorized(request, authorization, None)
    return share_files(_engine(request), job_id, photos=True)


# One full-resolution TIFF decode at a time, including concurrent windows.
_PREVIEW_SLOT = threading.Lock()


def _saved_preview(engine, job_id: str, index: int) -> bytes:
    import io
    import os
    from PIL import Image

    row, = _checked_images(engine, job_id, index)
    path = Path(row["path"])
    expected = row["identity"]

    def check(handle):
        info = os.fstat(handle.fileno())
        if ([info.st_dev, info.st_ino, info.st_mtime_ns] != expected
                or info.st_size != row["size"] or not os.path.samestat(info, path.lstat())):
            raise HTTPException(409, "Export changed. Check the saved file.")

    with _PREVIEW_SLOT:
        try:
            with path.open("rb") as handle:
                check(handle)
                with Image.open(handle, formats=("JPEG", "TIFF")) as original:
                    profile = original.info.get("icc_profile")
                    if not profile:
                        raise HTTPException(409, "The saved file has no color profile.")
                    original.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                    preview = original.convert("RGB")
                    preview.info.clear()
                    buffer = io.BytesIO()
                    preview.save(buffer, "PNG", icc_profile=profile, compress_level=1)
                check(handle)
                return buffer.getvalue()
        except (OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(409, "Could not preview the saved image.") from None


@router.get("/export/delivery/jobs/{job_id}/preview/{index}")
def preview_delivery(job_id: str, index: int, request: Request,
                     authorization: str | None = Header(default=None),
                     access_token: str | None = Query(default=None)):
    _authorized(request, authorization, access_token)
    return Response(content=_saved_preview(_engine(request), job_id, index),
                    media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/export/delivery/jobs/{job_id}/share-files")
def share_delivery(job_id: str, request: Request, authorization: str | None = Header(default=None)):
    _authorized(request, authorization, None)
    return share_files(_engine(request), job_id)


@router.post("/export/delivery/jobs/{job_id}/image/{index}/{action}")
def open_saved_image(job_id: str, index: int, action: Literal["finder", "preview"], request: Request,
                     authorization: str | None = Header(default=None)):
    """Open exactly the saved image selected in the receipt, never a client-supplied path."""
    _authorized(request, authorization, None)
    if sys.platform != "darwin":
        raise HTTPException(400, "Available on macOS only.")
    image, = _checked_images(_engine(request), job_id, index)
    args = ["-R"] if action == "finder" else ["-a", "/System/Applications/Preview.app"]
    try:
        subprocess.run(["/usr/bin/open", *args, image["path"]], check=True, timeout=8,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(503, "macOS couldn’t open this image. Check the saved file and try again.") from None
    return {"ok": True}


@router.post("/export/delivery/jobs/{job_id}/reveal")
def reveal_delivery(
    job_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    """Only reveal this job's own completed export directory in Finder."""
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    job = engine.get_job(job_id) or {}
    result = job.get("result") or {}
    if job.get("kind") != "export" or not result.get("file_count") or not job.get("shoot_id"):
        raise HTTPException(404, "No delivery available.")
    root = (Path(engine.root) / "exports").resolve()
    folder = (root / job["shoot_id"]).resolve()
    saved = result.get("output_folder")
    if folder.parent != root or folder.name != job["shoot_id"]:
        raise HTTPException(404, "Export folder unavailable.")
    if result.get("gallery_folder"):
        child = folder / result["gallery_folder"]
        if child.parent != folder or child.is_symlink() or child.resolve().parent != folder:
            raise HTTPException(404, "Export folder unavailable.")
        folder = child
    if not saved or not folder.is_dir() or Path(saved).resolve() != folder:
        raise HTTPException(404, "Export folder unavailable.")
    if sys.platform != "darwin":
        raise HTTPException(400, "Finder requires macOS.")
    try:
        subprocess.run(["/usr/bin/open", str(folder)], check=True, timeout=8)
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(500, "Could not open Finder.") from None
    return {"opened": True}


@router.get("/frames/{frame_id}/social-preview")
def social_preview(
    frame_id: str,
    request: Request,
    mode: str = "smart",
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    """Preview the framing on a finished edit without decoding the original."""
    import base64
    import io
    import numpy as np
    from PIL import Image
    from aos_engine.framing import social_frame

    _authorized(request, authorization, access_token)
    if mode not in ("smart", "center", "fit"):
        raise HTTPException(400, "Unknown framing option.")
    engine = _engine(request)
    pred = engine.review_prediction(frame_id) or {}
    frame = engine.get_frame(frame_id)
    if not frame or not pred.get("after_path"):
        raise HTTPException(404, "Edit this photo to preview its framing.")
    try:
        with Image.open(pred["after_path"]) as source:
            pixels = np.asarray(source.convert("RGB"))
    except OSError:
        raise HTTPException(404, "Edited preview unavailable.") from None
    framed, reason = social_frame(pixels, frame, pred.get("crop"), mode)
    thumb = Image.fromarray(framed)
    thumb.thumbnail((480, 600))
    data = io.BytesIO()
    thumb.save(data, "JPEG", quality=90)
    return {"filename": frame["filename"], "reason": reason,
            "jpeg": base64.b64encode(data.getvalue()).decode("ascii")}
