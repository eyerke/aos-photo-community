"""HTTP routes for Wave 15 color grading.

Auth matches the rest of the local engine: bearer token or access_token query.
Sidecars live in the shoot workspace. RAW files are never opened for write.
"""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import Response

from aos_photo.color_grading import (
    load_sidecar,
    render_color_preview,
    reset_shoot_sidecars,
    save_sidecar,
    source_preview_path,
)

router = APIRouter(tags=["color-grading"])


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


def _frame_in_shoot(engine, shoot_id: str, photo_id: str) -> dict:
    if not engine.get_shoot(shoot_id):
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
    frame = engine.get_frame(photo_id)
    if not frame or str(frame.get("shoot_id") or "") != str(shoot_id):
        raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."})
    return frame


@router.get("/shoots/{shoot_id}/photos/{photo_id}/color-settings")
def get_color_settings(
    shoot_id: str,
    photo_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    _frame_in_shoot(engine, shoot_id, photo_id)
    settings = load_sidecar(engine.root, shoot_id, photo_id)
    return {"shoot_id": shoot_id, "photo_id": photo_id, "settings": settings}


@router.put("/shoots/{shoot_id}/photos/{photo_id}/color-settings")
def put_color_settings(
    shoot_id: str,
    photo_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    _frame_in_shoot(engine, shoot_id, photo_id)
    payload = body or {}
    settings = payload.get("settings") if isinstance(payload.get("settings"), dict) else payload
    with engine._preview_lock:
        saved = save_sidecar(engine.root, shoot_id, photo_id, settings)
        engine._rerender(photo_id)
    return {"shoot_id": shoot_id, "photo_id": photo_id, "settings": saved}


@router.post("/shoots/{shoot_id}/photos/{photo_id}/color-preview")
def post_color_preview(
    shoot_id: str,
    photo_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    _frame_in_shoot(engine, shoot_id, photo_id)
    payload = body or {}
    if isinstance(payload.get("settings"), dict):
        settings = payload["settings"]
    elif payload:
        settings = payload
    else:
        settings = load_sidecar(engine.root, shoot_id, photo_id)
    if source_preview_path(engine, photo_id) is None:
        raise HTTPException(404, detail={"code": "T-THM-01", "message": "Preview isn't available."})
    try:
        jpeg = render_color_preview(engine, photo_id, settings)
    except FileNotFoundError:
        raise HTTPException(404, detail={"code": "T-THM-01", "message": "Preview isn't available."}) from None
    return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


@router.post("/shoots/{shoot_id}/color-reset")
def post_color_reset(
    shoot_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    engine = _engine(request)
    if not engine.get_shoot(shoot_id):
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
    changed = [p.stem for p in (engine.root / "color" / shoot_id).glob("*.json")]
    count = reset_shoot_sidecars(engine.root, shoot_id)
    for photo_id in changed:
        engine._rerender(photo_id)
    return {"shoot_id": shoot_id, "reset": True, "count": count}
