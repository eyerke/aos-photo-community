"""HTTP routes for named snapshots, history, and the local shoot audit."""

from __future__ import annotations

import json

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, Response

from aos_photo.snapshots import SnapshotStore, report_csv

router = APIRouter(tags=["snapshots"])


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


def _store(request: Request) -> SnapshotStore:
    return SnapshotStore(_engine(request))


def _frame_or_404(request: Request, frame_id: str) -> dict:
    frame = _engine(request).get_frame(frame_id)
    if not frame:
        raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."})
    return frame


@router.get("/frames/{frame_id}/snapshots")
def list_snapshots(
    frame_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    return _store(request).list_frame(frame_id)


@router.post("/frames/{frame_id}/snapshots")
def save_snapshot(
    frame_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    try:
        return _store(request).save_snapshot(frame_id, (body or {}).get("name"))
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "E-SNP", "message": str(exc)}) from exc


@router.patch("/frames/{frame_id}/snapshots/{snapshot_id}")
def rename_snapshot(
    frame_id: str,
    snapshot_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    try:
        return _store(request).rename_snapshot(frame_id, snapshot_id, (body or {}).get("name"))
    except KeyError:
        raise HTTPException(404, detail={"code": "E-SNP", "message": "That snapshot isn't saved."}) from None
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "E-SNP", "message": str(exc)}) from exc


@router.delete("/frames/{frame_id}/snapshots/{snapshot_id}")
def delete_snapshot(
    frame_id: str,
    snapshot_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    try:
        return _store(request).delete_snapshot(frame_id, snapshot_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-SNP", "message": "That snapshot isn't saved."}) from None


@router.post("/frames/{frame_id}/snapshots/{snapshot_id}/restore")
def restore_snapshot(
    frame_id: str,
    snapshot_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    try:
        return _store(request).restore_snapshot(frame_id, snapshot_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-SNP", "message": "That snapshot isn't saved."}) from None


@router.get("/frames/{frame_id}/history")
def list_history(
    frame_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    payload = _store(request).list_frame(frame_id)
    return {
        "frame_id": payload["frame_id"],
        "history": payload["history"],
        "cursor": payload["cursor"],
        "can_undo": payload["can_undo"],
        "can_redo": payload["can_redo"],
    }


@router.post("/frames/{frame_id}/history/{entry_id}/restore")
def restore_history(
    frame_id: str,
    entry_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    try:
        return _store(request).restore_history(frame_id, entry_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-SNP", "message": "That history step isn't saved."}) from None


@router.post("/frames/{frame_id}/history/undo")
def undo_history(
    frame_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    try:
        return _store(request).undo(frame_id)
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "E-SNP", "message": str(exc)}) from exc


@router.post("/frames/{frame_id}/history/redo")
def redo_history(
    frame_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    _frame_or_404(request, frame_id)
    try:
        return _store(request).redo(frame_id)
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "E-SNP", "message": str(exc)}) from exc


@router.get("/shoots/{shoot_id}/audit")
def shoot_audit(
    shoot_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    try:
        return _store(request).audit_shoot(shoot_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."}) from None


@router.get("/shoots/{shoot_id}/audit.json")
def shoot_audit_json(
    shoot_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    try:
        report = _store(request).audit_shoot(shoot_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."}) from None
    body = json.dumps(report, indent=2)
    return Response(
        content=body,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="shoot-audit-{shoot_id}.json"'},
    )


@router.get("/shoots/{shoot_id}/audit.csv")
def shoot_audit_csv(
    shoot_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    _authorized(request, authorization, access_token)
    try:
        report = _store(request).audit_shoot(shoot_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."}) from None
    return PlainTextResponse(
        report_csv(report),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="shoot-audit-{shoot_id}.csv"'},
    )
