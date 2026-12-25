"""Pro cull and develop routes: eye-zoom, burst survey, curves, selective sync.

RAW files are opened read-only. Crops and curve sidecars land in the app data
directory.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import numpy as np
from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from PIL import Image

from aos_engine.faces import detect_faces
from aos_engine.pipeline import save_jpeg
from aos_photo.curves import (
    CURVE_NAMES,
    PRESETS,
    apply_tone_curves,
    identity_curves,
    is_identity,
    normalize_curves,
    preset_curves,
)
from aos_photo.xmp import attach_curves, read_curves

router = APIRouter()

TONE_SLIDERS = [
    "Exposure2012",
    "Contrast2012",
    "Highlights2012",
    "Shadows2012",
    "Whites2012",
    "Blacks2012",
]
WB_SLIDERS = ["Temperature", "Tint"]
PRESENCE_SLIDERS = ["Texture", "Clarity2012", "Dehaze", "Vibrance", "Saturation"]
HSL_SLIDERS = [
    f"{kind}{band}"
    for band in ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")
    for kind in ("HueAdjustment", "SaturationAdjustment", "LuminanceAdjustment")
]

SYNC_GROUPS = {
    "exposure_tone": TONE_SLIDERS,
    "white_balance": WB_SLIDERS,
    "presence": PRESENCE_SLIDERS,
    "hsl": HSL_SLIDERS,
}


def _engine(request: Request):
    return request.app.state.engine


def _guard(request: Request, authorization: str | None, access_token: str | None):
    token = request.app.state.token
    bearer = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization.split(" ", 1)[1].strip()
    if bearer == token or access_token == token:
        return _engine(request)
    raise HTTPException(status_code=401, detail={"code": "E-AUTH", "message": "Engine token missing or wrong."})


def _curves_path(engine, frame_id: str) -> Path:
    folder = Path(engine.root) / "curves"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{frame_id}.json"


def load_curves(engine, frame_id: str) -> dict:
    path = _curves_path(engine, frame_id)
    if path.is_file():
        try:
            return normalize_curves(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return identity_curves()
    frame = engine.get_frame(frame_id)
    if frame:
        inbound = frame.get("inbound_json") or {}
        if isinstance(inbound, str):
            try:
                inbound = json.loads(inbound)
            except json.JSONDecodeError:
                inbound = {}
        if isinstance(inbound, dict) and inbound.get("curves"):
            return normalize_curves(inbound.get("curves"))
        raw = Path(frame.get("path") or "")
        sidecar = raw.with_suffix(".xmp")
        if sidecar.is_file():
            return read_curves(sidecar)
    return identity_curves()


def save_curves(engine, frame_id: str, curves: dict) -> dict:
    normalized = normalize_curves(curves)
    path = _curves_path(engine, frame_id)
    path.write_text(json.dumps(normalized), encoding="utf-8")
    pred = engine.prediction(frame_id)
    if pred:
        engine._rerender(frame_id)
        engine._invalidate_preview_cache(frame_id, (engine.get_frame(frame_id) or {}).get("shoot_id"))
    return normalized


def apply_frame_curves(engine, frame_id: str, encoded: np.ndarray) -> np.ndarray:
    return apply_tone_curves(encoded, load_curves(engine, frame_id))


def _sharpness(gray: np.ndarray) -> float:
    if gray.size < 16:
        return 0.0
    gy, gx = np.gradient(gray.astype(np.float32))
    return float(np.mean(gx * gx + gy * gy))


def _square_crop(image: np.ndarray, cx: float, cy: float, half: float) -> np.ndarray:
    height, width = image.shape[:2]
    half = max(8.0, float(half))
    x0 = int(np.floor(cx - half))
    y0 = int(np.floor(cy - half))
    x1 = int(np.ceil(cx + half))
    y1 = int(np.ceil(cy + half))
    pad_l = max(0, -x0)
    pad_t = max(0, -y0)
    pad_r = max(0, x1 - width)
    pad_b = max(0, y1 - height)
    x0c, y0c = max(0, x0), max(0, y0)
    x1c, y1c = min(width, x1), min(height, y1)
    crop = image[y0c:y1c, x0c:x1c]
    if crop.size == 0:
        crop = image
    if pad_l or pad_t or pad_r or pad_b:
        crop = np.pad(crop, ((pad_t, pad_b), (pad_l, pad_r), (0, 0)), mode="edge")
    side = max(crop.shape[0], crop.shape[1], 1)
    canvas = np.zeros((side, side, 3), dtype=np.uint8)
    oy = (side - crop.shape[0]) // 2
    ox = (side - crop.shape[1]) // 2
    canvas[oy : oy + crop.shape[0], ox : ox + crop.shape[1]] = crop[..., :3]
    return canvas


def _resize_square(crop: np.ndarray, side: int = 256) -> np.ndarray:
    image = Image.fromarray(crop, mode="RGB")
    image = image.resize((side, side), Image.Resampling.LANCZOS)
    return np.asarray(image, dtype=np.uint8)


def _expression_score(face, face_width: float) -> float:
    points = np.asarray(face.landmarks, dtype=np.float32).reshape(-1, 3)
    # Mouth corners 61/291 and lips 13/14 on the MediaPipe mesh YuNet fills.
    if points.shape[0] > 291:
        left = points[61, :2]
        right = points[291, :2]
        upper = points[13, :2]
        lower = points[14, :2]
        width = float(np.linalg.norm(right - left))
        height = float(np.linalg.norm(lower - upper))
        if width > 1e-3:
            smile = float(np.clip((width / max(face_width, 1.0) - 0.28) / 0.22, 0.0, 1.0))
            open_mouth = float(np.clip(height / max(width, 1.0), 0.0, 1.0))
            return float(np.clip(0.65 * smile + 0.35 * (1.0 - abs(open_mouth - 0.18)), 0.0, 1.0))
    return float(np.clip(0.45 + 0.4 * float(face.eye_open_score), 0.0, 1.0))


def _eye_zoom_dir(engine, frame_id: str) -> Path:
    folder = Path(engine.root) / "eye-zoom" / frame_id
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def build_eye_zoom(engine, frame_id: str) -> dict:
    frame = engine.get_frame(frame_id)
    if not frame:
        raise KeyError(frame_id)
    image = engine._frame_display(frame, edited=False)
    if image is None:
        raise RuntimeError("Preview isn't available.")
    rgb = np.asarray(image, dtype=np.uint8)
    if rgb.ndim == 2:
        rgb = np.stack([rgb, rgb, rgb], axis=-1)
    faces = detect_faces(rgb) or []
    folder = _eye_zoom_dir(engine, frame_id)
    crops = []
    height, width = rgb.shape[:2]
    for face in faces:
        # Detector boxes are normalized, but landmarks and crops use pixels.
        x, y, w, h = (float(v) * size for v, size in zip(face.bbox, (width, height, width, height)))
        face_half = 0.62 * max(w, h)
        face_crop = _resize_square(_square_crop(rgb, x + w / 2.0, y + h / 2.0, face_half))
        points = np.asarray(face.landmarks, dtype=np.float32).reshape(-1, 3)
        if points.shape[0] > 386:
            eye_cx = float((points[33, 0] + points[263, 0]) / 2.0)
            eye_cy = float((points[33, 1] + points[263, 1]) / 2.0)
            eye_span = float(np.linalg.norm(points[263, :2] - points[33, :2]))
        if points.shape[0] <= 386 or not (0 < eye_span <= w and x <= eye_cx <= x+w and y <= eye_cy <= y+h):
            eye_cx, eye_cy, eye_span = x + w / 2.0, y + 0.38 * h, 0.55 * w
        eye_crop = _resize_square(_square_crop(rgb, eye_cx, eye_cy, max(18.0, 0.72 * eye_span)))
        face_path = folder / f"face-{face.face_idx}.jpg"
        eye_path = folder / f"eye-{face.face_idx}.jpg"
        save_jpeg(face_crop.astype(np.float32) / 255.0, face_path, quality=92)
        save_jpeg(eye_crop.astype(np.float32) / 255.0, eye_path, quality=92)
        sharp = _sharpness(eye_crop.mean(axis=2))
        eyes_open = float(face.eye_open_score) >= 0.45
        crops.append(
            {
                "face_idx": int(face.face_idx),
                "bbox": [round(x / max(width, 1), 5), round(y / max(height, 1), 5), round(w / max(width, 1), 5), round(h / max(height, 1), 5)],
                "sharpness": round(sharp, 3),
                "sharp": bool(sharp >= 18.0 and not frame.get("blur")),
                "eyes_open": eyes_open,
                "blink": not eyes_open,
                "eye_open_score": round(float(face.eye_open_score), 4),
                "expression": round(_expression_score(face, w), 4),
                "face_url": f"/frames/{frame_id}/eye-zoom/face/{face.face_idx}.jpg",
                "eye_url": f"/frames/{frame_id}/eye-zoom/eye/{face.face_idx}.jpg",
                "main": bool(face.main),
            }
        )
    sharpness = max((item["sharpness"] for item in crops), default=_sharpness(rgb.mean(axis=2)))
    eyes_open = all(item["eyes_open"] for item in crops) if crops else None
    return {
        "frame_id": frame_id,
        "faces": len(crops),
        "detected": bool(crops),
        "message": None if crops else "No faces detected",
        "sharpness": round(float(sharpness), 3),
        "sharp": bool(
            crops
            and all(item["sharp"] for item in ( [item for item in crops if item["main"]] or crops ))
        ),
        "eyes_open": eyes_open,
        "blink": (eyes_open is False),
        "expression": round(float(np.mean([item["expression"] for item in crops])), 4) if crops else None,
        "crops": crops,
    }


def _burst_frames(engine, shoot_id: str, frame_id: str | None, frame_ids: list[str] | None) -> list[dict]:
    if frame_ids is not None:
        if (not isinstance(frame_ids, list) or not 1 <= len(frame_ids) <= 4
                or not all(isinstance(fid, str) and fid for fid in frame_ids)
                or len(set(frame_ids)) != len(frame_ids)):
            raise HTTPException(400, detail="Choose up to four distinct photos.")
        chosen = [engine.get_frame(fid) for fid in frame_ids]
        if any(not f or f["shoot_id"] != shoot_id for f in chosen):
            raise HTTPException(409, detail="This selection has changed. Reopen survey.")
        return chosen
    frames = engine.list_frames(shoot_id)
    if not frames:
        return []
    by_id = {frame["id"]: frame for frame in frames}
    if frame_id and frame_id not in by_id:
        raise HTTPException(409, detail="This photo is no longer in the shoot.")
    hero = by_id.get(frame_id or "") or frames[0]
    group = hero.get("group_id")
    if group:
        mates = [frame for frame in frames if frame.get("group_id") == group]
        if len(mates) >= 2:
            return mates
    index = next((i for i, frame in enumerate(frames) if frame["id"] == hero["id"]), 0)
    start = max(0, index - 1)
    window = frames[start : start + 4]
    if len(window) < 2:
        window = frames[: min(4, len(frames))]
    return window


def _survey_row(engine, frame: dict) -> dict:
    zoom = None
    try:
        zoom = build_eye_zoom(engine, frame["id"])
    except Exception:
        zoom = None
    sharpness = float((zoom or {}).get("sharpness") or frame.get("focus") or 0.0)
    eyes = frame.get("eyes")
    blink = eyes == "closed" or bool((zoom or {}).get("blink"))
    score = sharpness + (12.0 if not blink else 0.0) + (4.0 if (frame.get("pick") or 0) > 0 else 0.0)
    return {
        "id": frame["id"],
        "filename": frame.get("filename"),
        "width": frame.get("width"),
        "height": frame.get("height"),
        "pick": frame.get("pick"),
        "rating": frame.get("rating"),
        "label": frame.get("label"),
        "eyes": eyes,
        "blink": blink,
        "sharpness": round(sharpness, 3),
        "sharp": bool((zoom or {}).get("sharp")) if zoom else not bool(frame.get("blur")),
        "expression": (zoom or {}).get("expression"),
        "score": round(score, 3),
        "group_id": frame.get("group_id"),
    }


_DECISION = "pick, user_pick, rating, user_rating, locked_manual"


def _decision(conn, shoot_id, frame_id):
    row = conn.execute(f"SELECT {_DECISION} FROM frames WHERE id=? AND shoot_id=?", (frame_id, shoot_id)).fetchone()
    if not row:
        raise HTTPException(409, detail="This photo is no longer in the shoot.")
    return list(row)


def _review_values(conn, shoot_id, frame_id):
    row = conn.execute(f"SELECT {_DECISION}, label FROM frames WHERE id=? AND shoot_id=?", (frame_id, shoot_id)).fetchone()
    if not row:
        raise HTTPException(409, detail="This photo is no longer in the shoot.")
    return list(row)


@router.post("/shoots/{shoot_id}/review-decision")
def review_decision(
    shoot_id: str, request: Request, body: dict,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    fid = body.get("frame_id")
    if not isinstance(fid, str):
        raise HTTPException(400, detail="Choose a photo.")
    token = None
    with engine.db.transaction() as conn:
        before = _review_values(conn, shoot_id, fid)
        if "undo" in body:
            row = conn.execute("SELECT token, snapshot FROM review_history WHERE shoot_id=?", (shoot_id,)).fetchone()
            if not row or row[0] != body["undo"]:
                raise HTTPException(409, detail="There is a newer decision in this shoot.")
            saved = json.loads(row[1])
            if saved["id"] != fid or saved["after"] != before:
                raise HTTPException(409, detail="This photo has changed. Its newer settings were kept.")
            after = saved["before"]
            conn.execute("DELETE FROM review_history WHERE shoot_id=?", (shoot_id,))
        else:
            after = before.copy()
            pick, rating, label = body.get("pick"), body.get("rating"), body.get("label")
            if type(pick) is int and pick in (-1, 0, 1):
                after[0:2] = [pick, pick]
            elif type(rating) is int and 0 <= rating <= 5:
                after[2:4] = [rating, rating]
            elif label in ("", "Red", "Blue", "Purple", "Green", "Yellow"):
                after[5] = label or None
            else:
                raise HTTPException(400, detail="Choose a flag, rating or color.")
            after[4] = 1
            token = uuid.uuid4().hex
            snapshot = json.dumps({"id": fid, "before": before, "after": after})
            conn.execute("INSERT OR REPLACE INTO review_history VALUES (?, ?, ?)", (shoot_id, token, snapshot))
        conn.execute("UPDATE frames SET pick=?, user_pick=?, rating=?, user_rating=?, locked_manual=?, label=? WHERE id=?",
                     (*after, fid))
    return {"frame": engine.get_frame(fid), "token": token}


@router.get("/frames/{frame_id}/eye-zoom")
def eye_zoom(
    frame_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    try:
        return build_eye_zoom(engine, frame_id)
    except KeyError:
        raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."})
    except RuntimeError as exc:
        raise HTTPException(404, detail={"code": "T-THM-01", "message": str(exc)})


@router.get("/frames/{frame_id}/eye-zoom/{kind}/{face_idx}.jpg")
def eye_zoom_crop(
    frame_id: str,
    kind: str,
    face_idx: int,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    if kind not in {"face", "eye"}:
        raise HTTPException(404, detail={"code": "E-FRM", "message": "Unknown crop."})
    folder = _eye_zoom_dir(engine, frame_id)
    path = folder / f"{kind}-{face_idx}.jpg"
    if not path.is_file():
        try:
            build_eye_zoom(engine, frame_id)
        except KeyError:
            raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."})
    if not path.is_file():
        raise HTTPException(404, detail={"code": "T-THM-01", "message": "No faces detected"})
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


@router.get("/shoots/{shoot_id}/burst-survey")
def burst_survey(
    shoot_id: str,
    request: Request,
    frame_id: str | None = None,
    frame_ids: list[str] | None = Query(default=None),
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    if not engine.get_shoot(shoot_id):
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
    frames = _burst_frames(engine, shoot_id, frame_id, frame_ids)
    rows = [_survey_row(engine, frame) for frame in frames]
    best = max(rows, key=lambda row: row["score"])["id"] if rows else None
    undo = engine.db.query_one("SELECT token FROM burst_history WHERE shoot_id=?", (shoot_id,))
    return {
        "shoot_id": shoot_id,
        "frame_id": frame_id,
        "count": len(rows),
        "best_id": best,
        "frames": rows,
        "can_undo": bool(undo),
        "undo_token": undo["token"] if undo else None,
    }


@router.post("/shoots/{shoot_id}/burst-survey/pick-best")
def pick_best(
    shoot_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    if not engine.get_shoot(shoot_id):
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
    body = body or {}
    if "frame_ids" in body and body["frame_ids"] is None:
        raise HTTPException(400, detail="Select the photos to review.")
    frames = _burst_frames(engine, shoot_id, body.get("frame_id"), body.get("frame_ids"))
    ids = [frame["id"] for frame in frames]
    if not 2 <= len(ids) <= 4:
        raise HTTPException(400, detail="Review two to four photos at a time.")
    best_id = body.get("best_id")
    if best_id is None:
        best_id = max((_survey_row(engine, frame) for frame in frames), key=lambda row: row["score"])["id"]
    if best_id not in ids:
        raise HTTPException(409, detail="The chosen photo is outside the visible selection.")
    token = uuid.uuid4().hex
    snapshot = []
    with engine.db.transaction() as conn:
        for fid in ids:
            before = _decision(conn, shoot_id, fid)
            if fid == best_id:
                stars = max(4, before[2] or 0)
                after = [1, 1, stars, stars, 1]
            else:
                after = [-1, -1, before[2], before[3], 1]
            snapshot.append({"id": fid, "before": before, "after": after})
            conn.execute("UPDATE frames SET pick=?,user_pick=?,rating=?,user_rating=?,locked_manual=? WHERE id=?",
                         (*after, fid))
        conn.execute("INSERT OR REPLACE INTO burst_history VALUES (?, ?, ?)", (shoot_id, token, json.dumps(snapshot)))
    return {"shoot_id": shoot_id, "best_id": best_id, "rejected": [fid for fid in ids if fid != best_id],
            "frames": [engine.get_frame(fid) for fid in ids], "can_undo": True, "undo_token": token}


@router.post("/shoots/{shoot_id}/burst-survey/undo")
def undo_pick_best(
    shoot_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    with engine.db.transaction() as conn:
        row = conn.execute("SELECT token,snapshot FROM burst_history WHERE shoot_id=?", (shoot_id,)).fetchone()
        if not row:
            raise HTTPException(400, detail="Nothing to undo.")
        if body and body.get("token") != row["token"]:
            raise HTTPException(409, detail="A newer survey decision exists. Reopen survey.")
        snapshot = json.loads(row["snapshot"])
        for item in snapshot:
            if _decision(conn, shoot_id, item["id"]) != item["after"]:
                raise HTTPException(409, detail="Flags or ratings changed since this pick. Your newer edits were preserved.")
            conn.execute("UPDATE frames SET pick=?,user_pick=?,rating=?,user_rating=?,locked_manual=? WHERE id=?",
                         (*item["before"], item["id"]))
        conn.execute("DELETE FROM burst_history WHERE shoot_id=?", (shoot_id,))
    return {"shoot_id": shoot_id, "frames": [engine.get_frame(item["id"]) for item in snapshot], "can_undo": False}


@router.get("/frames/{frame_id}/tone-curve")
def get_tone_curve(
    frame_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    if not engine.get_frame(frame_id):
        raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."})
    curves = load_curves(engine, frame_id)
    return {"frame_id": frame_id, "curves": curves, "identity": is_identity(curves), "presets": sorted(PRESETS), "channels": list(CURVE_NAMES)}


@router.put("/frames/{frame_id}/tone-curve")
def put_tone_curve(
    frame_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    if not engine.get_frame(frame_id):
        raise HTTPException(404, detail={"code": "E-FRM", "message": "That frame isn't in the library."})
    body = body or {}
    current = load_curves(engine, frame_id)
    if body.get("reset"):
        current = identity_curves()
    elif body.get("preset"):
        preset = preset_curves(str(body.get("preset")), str(body.get("channel") or "luma"))
        channel = str(body.get("channel") or "luma")
        name = {
            "luma": "ToneCurvePV2012",
            "rgb": "ToneCurvePV2012",
            "red": "ToneCurvePV2012Red",
            "green": "ToneCurvePV2012Green",
            "blue": "ToneCurvePV2012Blue",
        }.get(channel, "ToneCurvePV2012")
        current[name] = preset[name]
    elif isinstance(body.get("curves"), dict):
        incoming = body["curves"]
        for key, value in incoming.items():
            current[key] = value
        current = normalize_curves(current)
    saved = save_curves(engine, frame_id, current)
    return {"frame_id": frame_id, "curves": saved, "identity": is_identity(saved)}


@router.post("/shoots/{shoot_id}/selective-sync")
def selective_sync(
    shoot_id: str,
    request: Request,
    body: dict | None = None,
    authorization: str | None = Header(default=None),
    access_token: str | None = Query(default=None),
):
    engine = _guard(request, authorization, access_token)
    if not engine.get_shoot(shoot_id):
        raise HTTPException(404, detail={"code": "E-SHT", "message": "That shoot isn't in the library."})
    body = body or {}
    source_id = str(body.get("source_id") or "")
    targets = body.get("frame_ids")
    groups = body.get("groups")
    allowed = set(SYNC_GROUPS) | {"tone_curve", "crop_straighten", "local_masks", "heal"}
    if not isinstance(groups, dict) or not any(groups.values()) or any(
        key not in allowed or not isinstance(value, bool) for key, value in groups.items()
    ):
        raise HTTPException(400, detail="Choose the settings to sync.")
    if not isinstance(targets, list) or not all(isinstance(fid, str) for fid in targets):
        raise HTTPException(400, detail="Choose destination photos.")
    frame_ids = list(dict.fromkeys(fid for fid in targets if fid != source_id))
    if not source_id or not frame_ids:
        raise HTTPException(400, detail="Choose a source and at least one other photo.")
    for fid in [source_id, *frame_ids]:
        frame = engine.get_frame(fid)
        if not frame or frame["shoot_id"] != shoot_id:
            raise HTTPException(409, detail="Selection changed. Choose photos from this shoot.")
        if not engine.prediction(fid):
            raise HTTPException(409, detail="Run AI edit on all selected photos before syncing.")
    source_pred = engine.prediction(source_id)
    if not source_pred:
        raise HTTPException(400, detail={"code": "E-EDT-01", "message": "Run edit first. Sync reads that frame's sliders."})
    slider_names: list[str] = []
    for key, names in SYNC_GROUPS.items():
        if groups.get(key):
            slider_names.extend(names)
    applied = []
    if slider_names:
        try:
            result = engine.sync_edits(shoot_id, source_id, frame_ids, slider_names, write_xmp=False)
            applied = list(result.get("applied") or [])
        except RuntimeError as exc:
            raise HTTPException(409, detail=str(exc)) from exc
    source_frame = engine.get_frame(source_id) or {}
    source_curves = load_curves(engine, source_id)
    source_recipe = source_pred.get("crop") if isinstance(source_pred.get("crop"), dict) else None
    source_local = source_pred.get("local") if isinstance(source_pred.get("local"), dict) else None
    for frame_id in frame_ids:
        changed = frame_id in applied
        if groups.get("tone_curve"):
            save_curves(engine, frame_id, source_curves)
            changed = True
        pred = engine.prediction(frame_id)
        if pred and source_recipe is not None and (groups.get("crop_straighten") or groups.get("heal")):
            current = pred.get("crop") if isinstance(pred.get("crop"), dict) else {}
            recipe = dict(source_recipe if groups.get("crop_straighten") else current)
            spots = source_recipe if groups.get("heal") else current
            recipe["spots"] = list(spots.get("spots") or [])
            engine.db.execute("UPDATE predictions SET crop_json=? WHERE frame_id=?", (json.dumps(recipe), frame_id))
            changed = True
        if pred and groups.get("local_masks") and source_local is not None:
            engine.db.execute("UPDATE predictions SET local_json=? WHERE frame_id=?", (json.dumps(source_local), frame_id))
            changed = True
        if changed:
            engine._rerender(frame_id)
            if frame_id not in applied:
                applied.append(frame_id)
    xmp = engine.write_xmp(shoot_id, beside=False, frame_ids=set(applied)) if applied else None
    return {
        "shoot_id": shoot_id,
        "source_id": source_id,
        "applied": applied,
        "groups": {key: bool(groups.get(key)) for key in ("exposure_tone", "white_balance", "presence", "tone_curve", "hsl", "crop_straighten", "local_masks", "heal")},
        "xmp_files": (xmp or {}).get("files") or [],
        "source_filename": source_frame.get("filename"),
    }


def sidecar_sliders_with_curves(engine, frame_id: str, sliders: dict) -> dict:
    return attach_curves(sliders, load_curves(engine, frame_id))
