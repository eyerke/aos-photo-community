"""DINOv2 and OpenCLIP embeddings. No core LLM.

The contract is DINOv2 ViT-S/14 (384-d) and OpenCLIP ViT-B/32 (512-d).
A backbone runs only when its ONNX file is on disk. The other one stays a
deterministic fixture, and the backend string says which is which.
Missing pixels yield zeros and `pixels_available: false`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from PIL import Image

DINO_DIM = 384
CLIP_DIM = 512
_RNG = np.random.default_rng(17)
_DINO_PROJ = _RNG.normal(0, 1, size=(259, DINO_DIM)).astype(np.float32)
_CLIP_PROJ = _RNG.normal(0, 1, size=(259, CLIP_DIM)).astype(np.float32)
_SESSIONS: dict[str, object] = {}
_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def _packaged_backbone_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "models" / "backbones"


def backbone_dirs(root: Path | None = None) -> list[Path]:
    if os.environ.get("AOS_EMBEDDINGS") == "fixture":
        return []
    found: list[Path] = []
    env = os.environ.get("AOS_BACKBONE_DIR")
    if env:
        found.append(Path(env))
    if root is not None:
        found.append(Path(root) / "models" / "backbones")
    found.append(_packaged_backbone_dir())
    return found


def backbone_paths(root: Path) -> dict[str, Path | None]:
    return {
        "dinov2": find_backbone("dinov2", root),
        "openclip": find_backbone("openclip", root),
    }


def find_backbone(name: str, root: Path | None = None) -> Path | None:
    filename = {"dinov2": "dinov2_vits14.onnx", "openclip": "openclip_vitb32.onnx"}[name]
    for folder in backbone_dirs(root):
        path = folder / filename
        if path.is_file():
            return path
    return None


def describe_backend(root: Path | None = None) -> str:
    dino = find_backbone("dinov2", root) is not None
    clip = find_backbone("openclip", root) is not None
    if dino and clip:
        return "onnx"
    if dino:
        return "dinov2-onnx"
    if clip:
        return "openclip-onnx"
    return "fixture"


def resolve_embedding(frame: dict, *, root: Path | None = None) -> dict:
    """Prefer the embedding stored at import.

    Training embeds the camera JPEG before any display rotation. Import does
    the same, then orients and shrinks the file the grid shows. Re-embedding
    that oriented preview changes DINOv2 on rotated frames and moves
    Exposure and Contrast away from the catalog fit.
    """
    stored = frame.get("embedding_json")
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except json.JSONDecodeError:
            stored = None
    if isinstance(stored, dict) and stored.get("dinov2"):
        out = dict(stored)
        out.setdefault("openclip", [0.0] * CLIP_DIM)
        out.setdefault("pixels_available", True)
        return out
    return embed_preview(
        frame.get("preview_path"),
        root=root,
        pixels_available=bool(frame.get("preview_path")),
    )


def embed_preview(path: str | None, *, root: Path | None = None, pixels_available: bool = True) -> dict:
    if not pixels_available or not path or not Path(path).exists():
        return _zeros(backend="missing-pixels", pixels_available=False)
    loaded = _try_onnx(Path(path), root)
    if loaded is not None:
        return loaded
    return _fixture(Path(path))


def _zeros(*, backend: str, pixels_available: bool) -> dict:
    return {
        "dinov2": [0.0] * DINO_DIM,
        "openclip": [0.0] * CLIP_DIM,
        "backend": backend,
        "pixels_available": pixels_available,
    }


def _fixture(path: Path) -> dict:
    image = Image.open(path).convert("RGB").resize((16, 16))
    pixels = np.asarray(image, dtype=np.float32) / 255.0
    gray = pixels.mean(axis=2).reshape(-1)
    color = pixels.mean(axis=(0, 1))
    signal = np.concatenate([gray, color]).astype(np.float32)
    dinov2 = _unit(signal @ _DINO_PROJ)
    openclip = _unit(signal @ _CLIP_PROJ)
    return {
        "dinov2": dinov2.tolist(),
        "openclip": openclip.tolist(),
        "backend": "fixture",
        "pixels_available": True,
    }


def _unit(vector: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vector))
    if norm < 1e-8:
        return vector
    return (vector / norm).astype(np.float32)


def _try_onnx(path: Path, root: Path | None) -> dict | None:
    dino_path = find_backbone("dinov2", root)
    clip_path = find_backbone("openclip", root)
    if dino_path is None and clip_path is None:
        return None
    try:
        import onnxruntime as ort
    except ImportError:
        return None
    image = Image.open(path).convert("RGB")
    fixture = _fixture(path)
    dinov2 = _run_onnx(ort, dino_path, image, DINO_DIM) if dino_path else None
    openclip = _run_onnx(ort, clip_path, image, CLIP_DIM) if clip_path else None
    if dinov2 is None and openclip is None:
        return None
    if dinov2 is not None and openclip is not None:
        backend = "onnx"
    elif dinov2 is not None:
        backend = "dinov2-onnx"
    else:
        backend = "openclip-onnx"
    return {
        "dinov2": dinov2 if dinov2 is not None else fixture["dinov2"],
        "openclip": openclip if openclip is not None else fixture["openclip"],
        "backend": backend,
        "dinov2_backend": "onnx" if dinov2 is not None else "fixture",
        "openclip_backend": "onnx" if openclip is not None else "fixture",
        "pixels_available": True,
    }


def _prepare(image: Image.Image, height: int, width: int) -> np.ndarray:
    array = np.asarray(image.resize((width, height), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
    array = (array - _IMAGENET_MEAN) / _IMAGENET_STD
    return np.transpose(array, (2, 0, 1))[None, ...].astype(np.float32)


def _run_onnx(ort, model_path: Path | None, image: Image.Image, width: int) -> list[float] | None:
    if model_path is None:
        return None
    try:
        session = _SESSIONS.get(str(model_path))
        if session is None:
            session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
            _SESSIONS[str(model_path)] = session
        spec = session.get_inputs()[0]
        shape = spec.shape
        height = int(shape[-2]) if len(shape) >= 4 and isinstance(shape[-2], int) and shape[-2] > 0 else 224
        width_px = int(shape[-1]) if len(shape) >= 4 and isinstance(shape[-1], int) and shape[-1] > 0 else 224
        array = _prepare(image, height, width_px)
        value = session.run(None, {spec.name: array})[0]
        vector = np.asarray(value, dtype=np.float32)
        if vector.ndim == 3:
            vector = vector[0, 0]
        else:
            vector = vector.reshape(-1)
    except Exception:
        return None
    if vector.size < width:
        return None
    return _unit(vector[:width]).tolist()
