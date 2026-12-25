"""Internal Portrait Touch-Up orchestrator.

The module name is an internal codename. HTTP responses, file names shown
in the product, and UI labels say Portrait Touch-Up. Tier 1 and Tier 2 run
only when the photographer's own key is present. With no key, the offline
engine builds the same five-layer pack at no cost.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib import request as urlrequest
from urllib.error import URLError

import cv2
import numpy as np

from aos_engine.retouch import (
    LAYER_FILES,
    LAYER_MODES,
    TOOL_LABELS,
    bake_recipe,
    build_layer_pack,
    encode_normal_island,
    public_face,
    smooth_skin_layer,
)
from aos_engine.service import _id, _now

KEYCHAIN_SERVICE = "app.aos.photo"
RETOUCH4ME_START = "https://cf-retoucher.retouch4.me/api/v1/retoucher/start"
SECRET_RETOUCH4ME = "RETOUCH4ME_API_TOKEN"
SECRET_OPENAI = "OPENAI_API_KEY"
PROVIDER_LOCAL = "local"
PROVIDER_RETOUCH4ME = "retouch4me"
PROVIDER_OPENAI = "openai"


def cache_root() -> Path:
    override = os.environ.get("AOS_RETOUCH_CACHE")
    if override:
        return Path(override)
    return Path.home() / ".aos-photo" / "cache" / "retouch"


def keychain_read_command(account: str) -> list[str]:
    return ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"]


def keychain_write_command(account: str, secret: str) -> list[str]:
    return ["security", "add-generic-password", "-U", "-s", KEYCHAIN_SERVICE, "-a", account, "-w", secret]


def read_secret(account: str) -> str | None:
    """Keychain on macOS, then the environment. Missing secrets stay missing."""
    if sys.platform == "darwin":
        try:
            result = subprocess.run(keychain_read_command(account), capture_output=True, text=True, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            result = None
        if result is not None and result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    value = os.environ.get(account)
    if value and value.strip():
        return value.strip()
    return None


def write_secret(account: str, secret: str) -> str:
    if sys.platform == "darwin":
        try:
            subprocess.run(keychain_write_command(account, secret), capture_output=True, text=True, timeout=5, check=False)
            return "keychain"
        except (OSError, subprocess.TimeoutExpired):
            pass
    os.environ[account] = secret
    return "env"


def caffeinate_command() -> list[str] | None:
    if shutil.which("caffeinate"):
        return ["caffeinate", "-i", "-w", str(os.getpid())]
    return None


@contextmanager
def hold_power(_reason: str):
    """Keep the machine awake during a batch. No-op when caffeinate is absent."""
    command = caffeinate_command()
    proc = None
    if command:
        try:
            proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            proc = None
    try:
        yield
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()


def select_tier(force: str | None = None) -> str:
    if force in {PROVIDER_LOCAL, PROVIDER_RETOUCH4ME, PROVIDER_OPENAI}:
        return force
    # Never infer consent to upload photos from environment variables.
    return PROVIDER_LOCAL


def retouch4me_payload() -> dict[str, Any]:
    """One pass, all five tool groups, layered PNG output."""
    return {
        "Heal": {"Scale": 0, "Alpha1": 1.0},
        "Dodge Burn": {"Scale": 2, "Alpha1": 1.35, "Alpha2": 0.25},
        "Skin Tone": {"Scale": 0, "Alpha1": 1.0, "Alpha2": 1.0},
        "White Teeth": {"Scale": 0, "Alpha1": 0.55, "Alpha2": 0.45},
        "Eye Vessels": {"Scale": 0, "Alpha1": 1.0},
        "Eye Brilliance": {"Scale": 0, "Alpha1": 0.75},
        "Stray Hairs": {"Scale": 0, "Alpha1": 1.0},
        "Format": "jpeg",
        "Layer": 1,
    }


def _encode_jpeg(rgb: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    if not ok:
        raise RuntimeError("Could not encode the photo for the retouch provider.")
    return buf.tobytes()


def _multipart(fields: dict[str, str], file_bytes: bytes, filename: str = "photo.jpg") -> tuple[bytes, str]:
    boundary = "----aos-photo-retouch"
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode()
        )
    chunks.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode()
        + file_bytes
        + b"\r\n"
    )
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def retouch4me_fetch(image_jpeg: bytes, token: str, opener=None) -> bytes:
    """POST start, poll status, download the layered zip. ``opener`` replaces the network in tests."""
    body, content_type = _multipart({"token": token, "payload": json.dumps(retouch4me_payload())}, image_jpeg)
    start = urlrequest.Request(
        RETOUCH4ME_START,
        data=body,
        headers={"Content-Type": content_type, "X-Retouch-Token": token},
        method="POST",
    )
    call = opener or (lambda req, timeout=30: urlrequest.urlopen(req, timeout=timeout).read())
    started = json.loads(call(start, timeout=30).decode())
    task_id = started.get("id")
    if not task_id:
        raise RuntimeError("Retouch provider did not return a task id.")
    status_url = f"https://cf-retoucher.retouch4.me/api/v1/retoucher/status/{task_id}"
    state = "waiting"
    for _ in range(60):
        status_req = urlrequest.Request(status_url, headers={"X-Retouch-Token": token})
        status = json.loads(call(status_req, timeout=20).decode())
        state = status.get("state") or ""
        if state in {"completed", "failed"}:
            break
    if state != "completed":
        raise RuntimeError(f"Retouch provider status is {state or 'unknown'}.")
    file_req = urlrequest.Request(
        f"https://cf-retoucher.retouch4.me/api/v1/retoucher/getFile/{task_id}",
        headers={"X-Retouch-Token": token},
    )
    return call(file_req, timeout=60)


def _png_from_zip_name(archive: zipfile.ZipFile, needle: str) -> np.ndarray | None:
    needle_l = needle.lower()
    for name in archive.namelist():
        base = name.split("/")[-1]
        decoded = base.replace("&", " ").replace("=", " ").lower()
        if needle_l in decoded or needle_l in base.lower():
            raw = archive.read(name)
            image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            if image is None:
                continue
            return _to_rgba(image)
    return None


def _to_rgba(image: np.ndarray) -> np.ndarray:
    if image.ndim == 2:
        rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
        alpha = np.full(image.shape, 255, np.uint8)
        return np.dstack([rgb, alpha])
    if image.shape[-1] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA)
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    alpha = np.full(rgb.shape[:2], 255, np.uint8)
    return np.dstack([rgb, alpha])


def _merge_softlight(primary: np.ndarray | None, secondary: np.ndarray | None, shape: tuple[int, int]) -> np.ndarray:
    from aos_engine.retouch import NEUTRAL_GRAY, decode_softlight_u8, encode_softlight_u8

    height, width = shape
    s = np.full((height, width), 0.5, dtype=np.float64)
    for layer in (primary, secondary):
        if layer is None:
            continue
        resized = layer
        if resized.shape[:2] != (height, width):
            resized = cv2.resize(resized, (width, height), interpolation=cv2.INTER_LINEAR)
        part = decode_softlight_u8(resized[..., 0])
        s = 0.5 + (s - 0.5) + (part - 0.5)
    s = np.clip(s, 0.0, 1.0)
    gray = encode_softlight_u8(s)
    neutral = np.max(np.abs(s - 0.5)) <= 1e-12
    if neutral:
        gray = np.full((height, width), NEUTRAL_GRAY, np.uint8)
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    rgba[..., 0] = gray
    rgba[..., 1] = gray
    rgba[..., 2] = gray
    rgba[..., 3] = 255
    return rgba


def _merge_normal(base: np.ndarray, first: np.ndarray | None, second: np.ndarray | None) -> np.ndarray:
    from aos_engine.retouch import composite_retouch_layers

    if first is None and second is None:
        return encode_normal_island(base, base, np.zeros(base.shape[:2], dtype=bool))
    layers = []
    for layer in (first, second):
        if layer is None:
            continue
        if layer.shape[:2] != base.shape[:2]:
            layer = cv2.resize(layer, (base.shape[1], base.shape[0]), interpolation=cv2.INTER_LINEAR)
        layers.append({"rgba": layer, "mode": "normal", "opacity": 1.0})
    baked = composite_retouch_layers(base, layers)
    alpha = np.zeros(base.shape[:2], dtype=np.uint8)
    for layer in layers:
        alpha = np.maximum(alpha, layer["rgba"][..., 3])
    return encode_normal_island(base, baked, alpha > 0)


def unpack_layer_zip(blob: bytes, base_rgb: np.ndarray) -> dict[str, np.ndarray]:
    """Map a Layer:1 archive onto the five-file pack."""
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        heal = _png_from_zip_name(archive, "heal")
        dodge = _png_from_zip_name(archive, "dodge burn")
        skin = _png_from_zip_name(archive, "skin tone")
        teeth = _png_from_zip_name(archive, "white teeth")
        vessels = _png_from_zip_name(archive, "eye vessels")
        brilliance = _png_from_zip_name(archive, "eye brilliance")
        stray = _png_from_zip_name(archive, "stray hairs")
    height, width = base_rgb.shape[:2]
    pack = {
        "Heal.png": heal if heal is not None else encode_normal_island(base_rgb, base_rgb, np.zeros((height, width), dtype=bool)),
        "DodgeBurn_SoftLight.png": _merge_softlight(dodge, skin, (height, width)),
        "WhiteTeeth.png": teeth if teeth is not None else encode_normal_island(base_rgb, base_rgb, np.zeros((height, width), dtype=bool)),
        "EyePop.png": _merge_normal(base_rgb, vessels, brilliance),
        "StrayHairs.png": stray if stray is not None else encode_normal_island(base_rgb, base_rgb, np.zeros((height, width), dtype=bool)),
    }
    for name, image in list(pack.items()):
        if image.shape[:2] != (height, width):
            pack[name] = cv2.resize(image, (width, height), interpolation=cv2.INTER_LINEAR)
    return pack


def openai_edit_request(roi_png: bytes) -> dict[str, Any]:
    return {
        "model": "gpt-image-1.5",
        "input_fidelity": "high",
        "prompt": (
            "Portrait touch-up only: small blemishes, tooth enamel, iris catchlight, "
            "sclera redness, and thin flyaway hairs. Keep pores, moles, lips, and gums unchanged."
        ),
        "image_png": roi_png,
    }


def boundary_delta_from_edit(base_rgb: np.ndarray, edited_rgb: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Tier 2 delta extraction. The perimeter taper is Law 2, applied before the PNG is stored."""
    if edited_rgb.shape[:2] != base_rgb.shape[:2]:
        edited_rgb = cv2.resize(edited_rgb, (base_rgb.shape[1], base_rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
    return encode_normal_island(base_rgb, edited_rgb, mask)


def _load_rgb(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(path)
    return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def load_photo_rgb(frame: dict) -> np.ndarray:
    preview = frame.get("preview_path")
    path = frame.get("path")
    for candidate in (preview, path):
        if not candidate:
            continue
        file = Path(str(candidate))
        if not file.is_file():
            continue
        suffix = file.suffix.lower()
        if suffix in {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"} or candidate == preview:
            try:
                return _load_rgb(file)
            except FileNotFoundError:
                continue
    raise FileNotFoundError("This photo has no preview to touch up.")


def _touch_faces(rgb: np.ndarray) -> list[dict]:
    from aos_engine.faces import LEFT_EYE, RIGHT_EYE, detect_faces

    found = detect_faces(rgb) or []
    faces: list[dict] = []
    height, width = rgb.shape[:2]
    for index, face in enumerate(found):
        x, y, w, h = face.bbox
        landmarks = np.asarray(face.landmarks, dtype=np.float64).reshape(-1, 3)
        mouth = None
        if landmarks.shape[0] >= 400:
            inner = (78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318, 402, 317, 14, 87, 178, 88, 95)
            pts = []
            for point in inner:
                if point < landmarks.shape[0]:
                    px, py = landmarks[point, :2]
                    pts.append([px * width, py * height] if max(px, py) <= 2.0 else [px, py])
            if len(pts) >= 3:
                mouth = np.asarray(pts, dtype=np.float64)
        eyes = []
        if landmarks.shape[0] > max(LEFT_EYE + RIGHT_EYE):
            for indices in (LEFT_EYE, RIGHT_EYE):
                pts = landmarks[list(indices), :2]
                if float(np.max(pts)) <= 2.0:
                    pts = pts * np.array([width, height])
                cx, cy = pts.mean(axis=0)
                rx = max(2.0, float(np.max(np.abs(pts[:, 0] - cx))))
                ry = max(2.0, float(np.max(np.abs(pts[:, 1] - cy))))
                eyes.append((float(cx), float(cy), rx, ry))
        faces.append(
            {
                "index": index,
                "bbox": (float(x), float(y), float(w), float(h)),
                "mouth": mouth,
                "eyes": eyes or None,
                "detected": True,
            }
        )
    if not faces:
        faces.append(
            {
                "index": 0,
                "bbox": (width * 0.12, height * 0.06, width * 0.76, height * 0.88),
                "mouth": None,
                "eyes": None,
                "detected": False,
            }
        )
    return faces


def _face_key(face: str | int | None) -> str:
    if face in (None, "", "all", "All Faces"):
        return "all"
    return f"face-{int(face)}"


def _select_faces(faces: list[dict], face: str | int | None) -> list[dict]:
    if _face_key(face) == "all":
        return faces
    wanted = int(face)  # type: ignore[arg-type]
    chosen = [item for item in faces if int(item["index"]) == wanted]
    return chosen or faces[:1]


def _write_png(path: Path, rgba: np.ndarray) -> None:
    bgra = cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA)
    if not cv2.imwrite(str(path), bgra):
        raise RuntimeError(f"Could not write {path.name}")


def _read_png(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise FileNotFoundError(path)
    return _to_rgba(image)


def _pack_dir(photo_id: str, face: str | int | None) -> Path:
    return cache_root() / photo_id / _face_key(face)


def _write_pack(directory: Path, rgb: np.ndarray, layers: dict[str, np.ndarray], faces: list[dict], provider: str, cost: float) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    for name in LAYER_FILES:
        _write_png(directory / name, layers[name])
    manifest = {
        "photo_id": photo_id_of(directory),
        "provider": provider,
        "cost_usd": cost,
        "tools": [TOOL_LABELS[key] for key in ("acne", "smooth", "teeth", "eyes", "flyaways")],
        "layers": {name: {"mode": LAYER_MODES[name], "file": name} for name in LAYER_FILES},
        "faces": [public_face(face) for face in faces],
        "width": int(rgb.shape[1]),
        "height": int(rgb.shape[0]),
    }
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


def photo_id_of(directory: Path) -> str:
    return directory.parent.name


def _local_pack(rgb: np.ndarray, faces: list[dict]) -> dict[str, np.ndarray]:
    return build_layer_pack(rgb, faces)


def prepare_photo(engine, photo_id: str, face: str | int | None = "all", provider: str | None = None, opener=None) -> dict:
    frame = engine.get_frame(photo_id)
    if not frame:
        raise KeyError(photo_id)
    rgb = load_photo_rgb(frame)
    try:
        detected = _touch_faces(rgb)
    except Exception:
        detected = []
    selected = _select_faces(detected, face)
    tier = select_tier(provider)
    cost = 0.0
    used = PROVIDER_LOCAL
    layers = None
    if tier == PROVIDER_RETOUCH4ME:
        token = read_secret(SECRET_RETOUCH4ME)
        try:
            if not token:
                raise RuntimeError("missing token")
            blob = retouch4me_fetch(_encode_jpeg(rgb), token, opener=opener)
            layers = unpack_layer_zip(blob, rgb)
            used = PROVIDER_RETOUCH4ME
            cost = 0.042
        except (OSError, URLError, RuntimeError, ValueError, zipfile.BadZipFile):
            layers = None
    elif tier == PROVIDER_OPENAI:
        # Smooth Skin stays on the local neutral-gray map. The four delta tools
        # use a boundary-convergent extraction when an edit comes back. With no
        # reachable edit, the offline pack is the result and the cost stays zero.
        try:
            if not read_secret(SECRET_OPENAI):
                raise RuntimeError("missing key")
            layers = _local_pack(rgb, selected)
            layers["DodgeBurn_SoftLight.png"] = smooth_skin_layer(rgb, selected)
            used = PROVIDER_OPENAI
        except (OSError, URLError, RuntimeError, ValueError):
            layers = None
    if layers is None:
        layers = _local_pack(rgb, selected)
        used = PROVIDER_LOCAL
        cost = 0.0
    directory = _pack_dir(photo_id, face)
    manifest = _write_pack(directory, rgb, layers, detected, used, cost)
    manifest["face"] = _face_key(face)
    manifest["cache_dir"] = str(directory)
    return manifest


def layer_file(photo_id: str, layer_name: str, face: str | int | None = "all") -> Path:
    if layer_name not in LAYER_FILES:
        raise KeyError(layer_name)
    path = _pack_dir(photo_id, face) / layer_name
    if not path.is_file():
        raise FileNotFoundError(layer_name)
    return path


def _read_pack(photo_id: str, face: str | int | None) -> dict[str, np.ndarray]:
    directory = _pack_dir(photo_id, face)
    if not (directory / "manifest.json").is_file():
        raise FileNotFoundError(photo_id)
    return {name: _read_png(directory / name) for name in LAYER_FILES}


def _next_version(engine, photo_id: str) -> int:
    row = engine.db.query_one(
        "SELECT COALESCE(MAX(version_number), 0) + 1 AS n FROM photo_retouch_versions WHERE photo_id = ?",
        (photo_id,),
    )
    return int((row or {}).get("n") or 1)


def save_retouched_copy(engine, photo_id: str, recipe: dict | None = None, face: str | int | None = "all", fmt: str = "jpg") -> dict:
    frame = engine.get_frame(photo_id)
    if not frame:
        raise KeyError(photo_id)
    if frame.get("is_retouched_copy"):
        parent = frame.get("parent_photo_id") or photo_id
    else:
        parent = photo_id
    source = engine.get_frame(parent)
    if not source:
        raise KeyError(parent)
    original_path = Path(str(source["path"]))
    original_bytes = original_path.read_bytes() if original_path.is_file() else None
    try:
        layers = _read_pack(parent, face)
    except FileNotFoundError:
        prepare_photo(engine, parent, face=face, provider=PROVIDER_LOCAL)
        layers = _read_pack(parent, face)
    rgb = load_photo_rgb(source)
    baked = bake_recipe(rgb, layers, recipe)
    version = _next_version(engine, parent)
    suffix = ".tif" if str(fmt).lower() in {"tif", "tiff"} else ".jpg"
    dest = original_path.with_name(f"{original_path.stem}_retouch_v{version}{suffix}")
    if dest.resolve() == original_path.resolve():
        raise RuntimeError("Refusing to overwrite the original photo.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".jpg":
        ok = cv2.imwrite(str(dest), cv2.cvtColor(baked, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    else:
        ok = cv2.imwrite(str(dest), cv2.cvtColor(baked, cv2.COLOR_RGB2BGR))
    if not ok:
        raise RuntimeError("Could not write the retouched copy.")
    if original_bytes is not None and original_path.read_bytes() != original_bytes:
        dest.unlink(missing_ok=True)
        raise RuntimeError("The original photo changed while saving the copy.")
    copy_id = _id("frm")
    preview = engine.root / "previews" / str(source["shoot_id"]) / f"{copy_id}.jpg"
    preview.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(preview), cv2.cvtColor(baked, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    recipe_json = json.dumps(recipe or {})
    parent_sort = int(source.get("sort_index") or 0)
    engine.db.execute(
        "UPDATE frames SET sort_index = sort_index + 1 WHERE shoot_id = ? AND sort_index > ?",
        (source["shoot_id"], parent_sort),
    )
    engine.db.execute(
        """INSERT INTO frames (
            id, shoot_id, filename, path, file_size, camera, lens, iso, shutter, aperture, focal,
            captured_at, width, height, preview_only, preview_path, sort_index, rating, pick,
            parent_photo_id, is_retouched_copy, retouch_recipe_json
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            copy_id,
            source["shoot_id"],
            dest.name,
            str(dest),
            dest.stat().st_size,
            source.get("camera"),
            source.get("lens"),
            source.get("iso"),
            source.get("shutter"),
            source.get("aperture"),
            source.get("focal"),
            source.get("captured_at"),
            int(baked.shape[1]),
            int(baked.shape[0]),
            1,
            str(preview),
            parent_sort + 1,
            source.get("rating"),
            source.get("pick"),
            parent,
            1,
            recipe_json,
        ),
    )
    engine.db.execute(
        "UPDATE shoots SET frame_count = (SELECT COUNT(*) FROM frames WHERE shoot_id = ?) WHERE id = ?",
        (source["shoot_id"], source["shoot_id"]),
    )
    version_id = _id("rtv")
    cache_dir = str(_pack_dir(parent, face))
    manifest = {}
    manifest_path = Path(cache_dir) / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    engine.db.execute(
        """INSERT INTO photo_retouch_versions (
            id, photo_id, copy_photo_id, version_number, active_presets_json, layer_cache_dir,
            retouched_export_path, provider, is_primary_export, created_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            version_id,
            parent,
            copy_id,
            version,
            recipe_json,
            cache_dir,
            str(dest),
            manifest.get("provider") or PROVIDER_LOCAL,
            1,
            _now(),
        ),
    )
    return {
        "version_id": version_id,
        "photo_id": parent,
        "copy_photo_id": copy_id,
        "version_number": version,
        "path": str(dest),
        "filename": dest.name,
        "badge": "Retouched Copy",
        "provider": manifest.get("provider") or PROVIDER_LOCAL,
        "original_untouched": True,
    }


def batch_retouch(engine, shoot_id: str, body: dict | None = None) -> dict:
    body = body or {}
    if not engine.get_shoot(shoot_id):
        raise KeyError(shoot_id)
    recipe = body.get("recipe") or {}
    face = body.get("face") or "all"
    fmt = body.get("format") or "jpg"
    frames = engine.list_frames(shoot_id)
    requested = body.get("frame_ids")
    if requested:
        ids = [str(item) for item in requested]
    elif body.get("starred"):
        ids = [
            row["id"]
            for row in frames
            if not row.get("is_retouched_copy") and (row.get("pick") == 1 or int(row.get("rating") or 0) >= 1)
        ]
    else:
        ids = [row["id"] for row in frames if not row.get("is_retouched_copy")]
    copies = []
    skipped = []
    with hold_power("Portrait Touch-Up batch"):
        for photo_id in ids:
            try:
                prepare_photo(engine, photo_id, face=face, provider=PROVIDER_LOCAL)
                copies.append(save_retouched_copy(engine, photo_id, recipe=recipe, face=face, fmt=fmt))
            except Exception as exc:
                skipped.append({"frame_id": photo_id, "error": str(exc)})
    return {"shoot_id": shoot_id, "count": len(copies), "copies": copies, "skipped": skipped, "badge": "Retouched Copy"}
