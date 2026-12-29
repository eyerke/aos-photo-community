"""Face and eye state for culling.

Backend order: macOS Vision when the framework imports, then MediaPipe
FaceLandmarker when ``models/face_landmarker.task`` is present (Apache-2.0,
478 landmarks plus eyeBlink blendshapes), then OpenCV YuNet
(``face_detection_yunet_2023mar.onnx``, MIT), then an OpenCV frontal cascade.
The cascade path fills the same eye landmarks from the box so a missing
``.task`` file still returns a deterministic score. No backend at all
returns ``None`` and the frame stays ``cant_tell``.
"""

from __future__ import annotations

import math

import ctypes
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

# MediaPipe face-mesh indices. Left then right: outer, inner, upper, lower.
LEFT_EYE = (33, 133, 159, 145)
RIGHT_EYE = (362, 263, 386, 374)
# Rigid skull points for burst alignment. Eyelids, brows, lips, and jaw stay out.
RIGID_LANDMARKS = (6, 197, 195, 133, 362, 33, 263, 54, 284, 50, 280, 4)
# Brow line and the lower orbital rim. The blink mask is their convex hull.
MASK_LANDMARKS = (70, 63, 105, 66, 107, 336, 296, 334, 293, 300, 145, 153, 154, 155, 374, 380, 381, 382)

MODEL_NAME = "face_landmarker.task"


@dataclass
class Face:
    face_idx: int
    bbox: tuple[float, float, float, float]
    cx: float
    cy: float
    area_w: float
    landmarks: np.ndarray
    yaw: float
    pitch: float
    roll: float
    blink_l: float
    blink_r: float
    ear: float
    eye_open_score: float
    eye_sharpness: float
    main: bool
    backend: str = ""
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "face_idx": self.face_idx,
            "backend": self.backend,
            "bbox": [round(float(v), 5) for v in self.bbox],
            "cx": round(float(self.cx), 5),
            "cy": round(float(self.cy), 5),
            "area_w": round(float(self.area_w), 5),
            "yaw": round(float(self.yaw), 3),
            "pitch": round(float(self.pitch), 3),
            "roll": round(float(self.roll), 3),
            "blink_l": round(float(self.blink_l), 4),
            "blink_r": round(float(self.blink_r), 4),
            "ear": round(float(self.ear), 4),
            "eye_open_score": round(float(self.eye_open_score), 4),
            "eyes_unmeasured": bool(self.extra.get("eyes_unmeasured")),
            "eye_sharpness": round(float(self.eye_sharpness), 4),
            "main": bool(self.main),
            "person_key": self.extra.get("person_key"),
            "landmarks": np.asarray(self.landmarks, dtype=np.float32).reshape(-1, 3).tolist(),
        }


def model_path() -> Path:
    return Path(__file__).resolve().parents[1] / "models" / MODEL_NAME


def eye_aspect_ratio(landmarks: np.ndarray) -> float:
    """Mean of the two eyes. Vertical opening over the canthus width."""
    points = np.asarray(landmarks, dtype=np.float64).reshape(-1, 3)
    ratios = []
    for outer, inner, upper, lower in (LEFT_EYE, RIGHT_EYE):
        if max(outer, inner, upper, lower) >= points.shape[0]:
            continue
        width = float(np.linalg.norm(points[outer, :2] - points[inner, :2]))
        height = float(np.linalg.norm(points[upper, :2] - points[lower, :2]))
        if width > 1e-6:
            ratios.append(height / width)
    if not ratios:
        return 0.0
    return float(np.mean(ratios))


def ear_open_score(ear: float) -> float:
    """Vision and the cascade have no blendshape. Map EAR into 0..1."""
    return float(np.clip((float(ear) - 0.12) / 0.18, 0.0, 1.0))


def eye_warning(score, unmeasured=False) -> str:
    """Single source of truth for stored and live eye measurements."""
    if unmeasured or score is None:
        return "unknown"
    try:
        value = float(score)
    except (TypeError, ValueError, OverflowError):
        return "unknown"
    if not 0 <= value <= 1:
        return "unknown"
    return "open" if value >= .55 else "partial" if value >= .35 else "closed"


def face_eye_warning(face: Face) -> str:
    return eye_warning(face.eye_open_score, getattr(face, "extra", {}).get("eyes_unmeasured"))


def eye_state(faces: list[Face] | None) -> str:
    """State over main faces. An unmeasured eye is neither open nor a blink."""
    if faces is None:
        return "cant_tell"
    states = {face_eye_warning(face) for face in faces if face.main}
    for warning in ("closed", "partial"):
        if warning in states:
            return warning
    if "unknown" in states:
        return "cant_tell"
    return "open" if states else "no_faces"


_calibrated_faces = ContextVar("calibrated_portrait_faces", default=False)


@contextmanager
def calibrated_faces():
    """Frozen Sony profiles were fitted with YuNet even on Macs with Vision.

    Scope this to one review task. Concurrent culling keeps its normal backend.
    """
    token = _calibrated_faces.set(True)
    try:
        yield
    finally:
        _calibrated_faces.reset(token)


def detect_faces(image_rgb_u8) -> list[Face] | None:
    """Detect faces. ``None`` only when every backend is missing."""
    image = np.asarray(image_rgb_u8)
    if image.ndim == 2:
        image = np.stack([image, image, image], axis=-1)
    if image.shape[-1] == 4:
        image = image[..., :3]
    image = np.ascontiguousarray(image.astype(np.uint8))
    if _calibrated_faces.get():
        found = _yunet_faces(image)
        if found is None:
            raise RuntimeError("The calibrated portrait face detector is unavailable")
        return _finalize(found)
    for backend in (_vision_faces, _mediapipe_faces, _yunet_faces, _cascade_faces):
        found = backend(image)
        if found is None:
            continue
        return _finalize(found)
    return None


def _finalize(faces: list[Face]) -> list[Face]:
    if not faces:
        return []
    largest = max(float(face.bbox[2]) * float(face.bbox[3]) for face in faces) or 1.0
    for face in faces:
        area = float(face.bbox[2]) * float(face.bbox[3])
        face.area_w = area / largest
        face.main = face.area_w >= 0.35
    return faces


@lru_cache(maxsize=1)
def _vision_bridge():
    if sys.platform != "darwin":
        return None
    folder = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2] /
                          "src-tauri/resources/engine/_internal"))
    try:
        fn = ctypes.CDLL(str(folder / "libAOSFaces.dylib")).aos_faces
        fn.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
        fn.restype = ctypes.c_int
        return fn
    except (OSError, AttributeError):
        return None


def _vision_faces(image: np.ndarray) -> list[Face] | None:
    bridge = _vision_bridge()
    if bridge is None or image.ndim != 3 or image.shape[2] != 3:
        return None
    rgb = np.ascontiguousarray(image, dtype=np.uint8)
    rows = np.zeros((128, 24), dtype=np.float32)
    count = bridge(rgb.ctypes.data, rgb.shape[1], rgb.shape[0], rows.ctypes.data, len(rows))
    if count <= 0:
        return None  # Give YuNet a chance on small or oblique faces.
    faces = []
    for index, row in enumerate(rows[:count]):
        points = _empty_landmarks()
        bbox = tuple(float(v) for v in row[:4])
        yaw, pitch, roll = np.degrees(row[4:7])
        measured = bool(row[7]) and bbox[2] * rgb.shape[1] >= 40 and abs(yaw) < 45
        if row[7] and bbox[2] * rgb.shape[1] >= 40:
            eyes = row[8:].reshape(2, 4, 2)
            eyes = eyes[np.argsort(eyes[:, :, 0].mean(axis=1))]
            points[list(LEFT_EYE + RIGHT_EYE), :2] = eyes.reshape(8, 2)
            ear = eye_aspect_ratio(points)
            # Contour height from Vision is smaller than the mesh EAR. A
            # narrow smile or a profile alone must not count as a blink.
            score = float(np.clip((ear - 0.045) / 0.15, 0, 1)) if abs(yaw) < 45 else 0.5
        else:
            # Missing landmarks are inconclusive, never evidence of a blink.
            ear, score = 0.0, 0.5
        faces.append(_make_face(index, bbox, points, yaw, pitch, roll, 1-score, 1-score,
                                ear, score, _eye_sharpness(rgb, points, bbox), "vision"))
        if not measured:
            faces[-1].extra["eyes_unmeasured"] = True
    return faces


def _mediapipe_faces(image: np.ndarray) -> list[Face] | None:
    path = model_path()
    if not path.is_file():
        return None
    try:
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode
        import mediapipe as mp
    except Exception:
        return None
    try:
        options = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(path)),
            running_mode=RunningMode.IMAGE,
            num_faces=20,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
        landmarker = FaceLandmarker.create_from_options(options)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=image)
        result = landmarker.detect(mp_image)
        landmarker.close()
    except Exception:
        return None
    height, width = image.shape[:2]
    faces: list[Face] = []
    landmarks = result.face_landmarks or []
    blends = result.face_blendshapes or []
    matrices = result.facial_transformation_matrixes or []
    for index, mesh in enumerate(landmarks):
        points = _empty_landmarks()
        xs, ys = [], []
        for slot, point in enumerate(mesh[:478]):
            points[slot, 0] = float(point.x) * width
            points[slot, 1] = float(point.y) * height
            points[slot, 2] = float(getattr(point, "z", 0.0))
            xs.append(points[slot, 0] / width)
            ys.append(points[slot, 1] / height)
        if not xs:
            continue
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        blink_l, blink_r = _blend_blinks(blends[index] if index < len(blends) else None)
        ear = eye_aspect_ratio(points)
        if blink_l is None or blink_r is None:
            score = ear_open_score(ear)
            blink_l = blink_r = 1.0 - score
        else:
            score = float(np.clip(1.0 - max(blink_l, blink_r), 0.0, 1.0))
        yaw, pitch, roll = _pose_from_matrix(matrices[index] if index < len(matrices) else None)
        faces.append(
            _make_face(
                index,
                (x0, y0, max(x1 - x0, 1e-4), max(y1 - y0, 1e-4)),
                points,
                yaw,
                pitch,
                roll,
                blink_l,
                blink_r,
                ear,
                score,
                _eye_sharpness(image, points, (x0, y0, x1 - x0, y1 - y0)),
                "mediapipe",
            )
        )
    return faces


def _blend_blinks(categories) -> tuple[float | None, float | None]:
    if not categories:
        return None, None
    found = {}
    for item in categories:
        found[getattr(item, "category_name", "")] = float(getattr(item, "score", 0.0))
    if "eyeBlinkLeft" not in found or "eyeBlinkRight" not in found:
        return None, None
    return found["eyeBlinkLeft"], found["eyeBlinkRight"]


def _pose_from_matrix(matrix) -> tuple[float, float, float]:
    if matrix is None:
        return 0.0, 0.0, 0.0
    mat = np.asarray(matrix, dtype=np.float64).reshape(-1)
    if mat.size < 11:
        return 0.0, 0.0, 0.0
    # Column-major 4x4. Yaw/pitch/roll in degrees from the rotation block.
    rotation = np.array(mat, dtype=np.float64).reshape(4, 4)[:3, :3]
    sy = float(np.sqrt(rotation[0, 0] ** 2 + rotation[1, 0] ** 2))
    if sy > 1e-6:
        pitch = np.degrees(np.arctan2(rotation[2, 1], rotation[2, 2]))
        yaw = np.degrees(np.arctan2(-rotation[2, 0], sy))
        roll = np.degrees(np.arctan2(rotation[1, 0], rotation[0, 0]))
    else:
        pitch = np.degrees(np.arctan2(-rotation[1, 2], rotation[1, 1]))
        yaw = np.degrees(np.arctan2(-rotation[2, 0], sy))
        roll = 0.0
    return float(yaw), float(pitch), float(roll)


_YUNET_LOCK = threading.RLock()
_YUNET: dict = {"path": None, "detector": None}


def yunet_path() -> Path:
    name = "face_detection_yunet_2023mar.onnx"
    try:
        from aos_engine.embeddings import backbone_dirs

        for folder in backbone_dirs():
            candidate = folder / name
            if candidate.is_file():
                return candidate
    except Exception:
        pass
    return Path(__file__).resolve().parents[1] / "models" / "backbones" / name


def _yunet_detector(path: Path, width: int, height: int):
    import cv2

    with _YUNET_LOCK:
        detector = _YUNET["detector"]
        if detector is None or _YUNET["path"] != str(path):
            detector = cv2.FaceDetectorYN.create(str(path), "", (width, height), 0.7, 0.3, 5000)
            _YUNET["path"] = str(path)
            _YUNET["detector"] = detector
        detector.setInputSize((width, height))
        return detector


def _yunet_faces(image: np.ndarray) -> list[Face] | None:
    """OpenCV YuNet. MIT weights from OpenCV Model Zoo. Missing file yields None."""
    path = yunet_path()
    if not path.is_file():
        return None
    try:
        import cv2
    except Exception:
        return None
    if not hasattr(cv2, "FaceDetectorYN"):
        return None
    height, width = image.shape[:2]
    try:
        detector = _yunet_detector(path, width, height)
        with _YUNET_LOCK:
            detector.setInputSize((width, height))
            _ok, found = detector.detect(cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    except Exception:
        return None
    if found is None:
        return []
    boxes = []
    eyes = []
    for row in found:
        x, y, w, h = (int(round(float(row[i]))) for i in range(4))
        if w <= 1 or h <= 1:
            continue
        boxes.append((x, y, w, h))
        if len(row) >= 8:
            eyes.append(((float(row[4]), float(row[5])), (float(row[6]), float(row[7]))))
        else:
            eyes.append(None)
    faces = faces_from_boxes(image, boxes, eyes=eyes)
    for face in faces:
        face.backend = "yunet"
        # Box-only pupil contrast is unreliable on distant ceremony guests.
        if face.bbox[2] * width < 40:
            face.eye_open_score = 0.5
            face.extra["eyes_unmeasured"] = True
    return faces


def _cascade_faces(image: np.ndarray) -> list[Face] | None:
    try:
        import cv2
    except Exception:
        return None
    classifier = getattr(cv2, "CascadeClassifier", None)
    if classifier is None or not hasattr(cv2, "data"):
        return None
    cascade_file = str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml")
    try:
        cascade = classifier(cascade_file)
    except Exception:
        return None
    if cascade.empty():
        return None
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    boxes = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(24, 24))
    return faces_from_boxes(image, [(int(x), int(y), int(w), int(h)) for x, y, w, h in boxes])


def faces_from_boxes(
    image: np.ndarray,
    boxes: list[tuple[int, int, int, int]],
    eyes: list | None = None,
) -> list[Face]:
    """Build faces from pixel boxes. Tests call this with known boxes."""
    image = np.asarray(image)
    if image.ndim == 2:
        image = np.stack([image, image, image], axis=-1)
    height, width = image.shape[:2]
    gray = image.mean(axis=2).astype(np.float32)
    faces = []
    for index, (x, y, w, h) in enumerate(boxes):
        x = int(np.clip(x, 0, width - 1))
        y = int(np.clip(y, 0, height - 1))
        w = int(np.clip(w, 1, width - x))
        h = int(np.clip(h, 1, height - y))
        pair = eyes[index] if eyes is not None and index < len(eyes) else None
        if pair:
            points = _landmarks_from_eyes(x, y, w, h, pair)
            openness = _pupil_open_score_at(gray, pair, w)
        else:
            points = _landmarks_in_box(x, y, w, h)
            # Dark pupils on a lighter face raise the score. A flat box stays closed.
            openness = _pupil_open_score(gray, x, y, w, h)
        ear = eye_aspect_ratio(points)
        score = float(np.clip(0.5 * ear_open_score(ear) + 0.5 * openness, 0.0, 1.0))
        faces.append(
            _make_face(
                index,
                (x / width, y / height, w / width, h / height),
                points,
                0.0,
                0.0,
                _roll_from_eyes(points),
                1.0 - score,
                1.0 - score,
                ear,
                score,
                _eye_sharpness(image, points, (x / width, y / height, w / width, h / height)),
                "opencv",
            )
        )
    return _finalize(faces)


def _landmarks_from_eyes(x: int, y: int, w: int, h: int, pair) -> np.ndarray:
    """Place the mesh eyes on YuNet's two eye points. Left is the smaller x."""
    points = _landmarks_in_box(x, y, w, h)
    ordered = sorted(((float(px), float(py)) for px, py in pair), key=lambda item: item[0])
    eye_w = max(4.0, 0.22 * w)
    for indices, (cx, cy) in zip((LEFT_EYE, RIGHT_EYE), ordered):
        outer, inner, upper, lower = indices
        points[outer, :2] = (cx - eye_w / 2, cy)
        points[inner, :2] = (cx + eye_w / 2, cy)
        points[upper, :2] = (cx, cy - eye_w * 0.14)
        points[lower, :2] = (cx, cy + eye_w * 0.14)
    return points


def _landmarks_in_box(x: int, y: int, w: int, h: int) -> np.ndarray:
    points = _empty_landmarks()
    # Geometry that yields EAR about 0.28 when the lid is at 18% of the eye width.
    def place(indices, cx, cy, eye_w):
        outer, inner, upper, lower = indices
        points[outer, :2] = (cx - eye_w / 2, cy)
        points[inner, :2] = (cx + eye_w / 2, cy)
        points[upper, :2] = (cx, cy - eye_w * 0.14)
        points[lower, :2] = (cx, cy + eye_w * 0.14)

    place(LEFT_EYE, x + 0.32 * w, y + 0.40 * h, 0.22 * w)
    place(RIGHT_EYE, x + 0.68 * w, y + 0.40 * h, 0.22 * w)
    # A few rigid points so alignment tests have somewhere to sit.
    points[6, :2] = (x + 0.50 * w, y + 0.48 * h)
    points[197, :2] = (x + 0.50 * w, y + 0.55 * h)
    points[195, :2] = (x + 0.50 * w, y + 0.62 * h)
    points[4, :2] = (x + 0.50 * w, y + 0.70 * h)
    points[54, :2] = (x + 0.12 * w, y + 0.42 * h)
    points[284, :2] = (x + 0.88 * w, y + 0.42 * h)
    points[50, :2] = (x + 0.28 * w, y + 0.62 * h)
    points[280, :2] = (x + 0.72 * w, y + 0.62 * h)
    for index in MASK_LANDMARKS:
        if points[index, 0] == 0 and points[index, 1] == 0:
            points[index, :2] = (x + 0.5 * w, y + 0.36 * h)
    points[70, :2] = (x + 0.22 * w, y + 0.30 * h)
    points[105, :2] = (x + 0.38 * w, y + 0.28 * h)
    points[336, :2] = (x + 0.62 * w, y + 0.28 * h)
    points[300, :2] = (x + 0.78 * w, y + 0.30 * h)
    points[145, :2] = (x + 0.32 * w, y + 0.48 * h)
    points[374, :2] = (x + 0.68 * w, y + 0.48 * h)
    return points


def _pupil_open_score_at(gray: np.ndarray, pair, face_w: int) -> float:
    height, width = gray.shape[:2]
    samples = []
    half = max(1, int(0.06 * max(face_w, 1)))
    for cx, cy in pair:
        x = int(round(float(cx)))
        y = int(round(float(cy)))
        patch = gray[max(0, y - half) : min(height, y + half), max(0, x - half) : min(width, x + half)]
        if patch.size:
            samples.append(float(patch.mean()))
    if not samples:
        return 0.0
    eye = min(samples)
    face_mean = float(gray.mean()) if gray.size else 0.0
    if face_mean < 1:
        return 0.0
    darkness = (face_mean - eye) / face_mean
    return float(np.clip(darkness / 0.28, 0.0, 1.0))


def _pupil_open_score(gray: np.ndarray, x: int, y: int, w: int, h: int) -> float:
    face = gray[y : y + h, x : x + w]
    if face.size == 0:
        return 0.0
    face_mean = float(face.mean())

    def window(cx_frac: float) -> float:
        cx = int(x + cx_frac * w)
        cy = int(y + 0.40 * h)
        half = max(1, int(0.06 * w))
        patch = gray[max(0, cy - half) : cy + half, max(0, cx - half) : cx + half]
        if patch.size == 0:
            return face_mean
        return float(patch.mean())

    eye = min(window(0.32), window(0.68))
    if face_mean < 1:
        return 0.0
    darkness = (face_mean - eye) / face_mean
    return float(np.clip(darkness / 0.28, 0.0, 1.0))


def _roll_from_eyes(points: np.ndarray) -> float:
    left = points[LEFT_EYE[0], :2]
    right = points[RIGHT_EYE[0], :2]
    return float(np.degrees(np.arctan2(right[1] - left[1], right[0] - left[0])))


def _empty_landmarks() -> np.ndarray:
    return np.zeros((478, 3), dtype=np.float32)


def _make_face(index, bbox, points, yaw, pitch, roll, blink_l, blink_r, ear, score, sharp, backend) -> Face:
    x, y, w, h = bbox
    return Face(
        face_idx=index,
        bbox=(float(x), float(y), float(w), float(h)),
        cx=float(x + w / 2),
        cy=float(y + h / 2),
        area_w=1.0,
        landmarks=points,
        yaw=float(yaw),
        pitch=float(pitch),
        roll=float(roll),
        blink_l=float(blink_l),
        blink_r=float(blink_r),
        ear=float(ear),
        eye_open_score=float(score),
        eye_sharpness=float(sharp),
        main=True,
        backend=backend,
    )


def _eye_sharpness(image: np.ndarray, points: np.ndarray, bbox: tuple[float, float, float, float]) -> float:
    height, width = image.shape[:2]
    xs, ys = [], []
    for index in (*LEFT_EYE, *RIGHT_EYE):
        if index < points.shape[0] and float(points[index, 0]) > 0:
            xs.append(float(points[index, 0]))
            ys.append(float(points[index, 1]))
    if not xs:
        x, y, w, h = bbox
        xs = [(x + 0.2 * w) * width, (x + 0.8 * w) * width]
        ys = [(y + 0.3 * h) * height, (y + 0.5 * h) * height]
    pad_x = 0.25 * (max(xs) - min(xs) + 1)
    pad_y = 0.25 * (max(ys) - min(ys) + 1)
    x0 = int(np.clip(min(xs) - pad_x, 0, width - 1))
    x1 = int(np.clip(max(xs) + pad_x, x0 + 1, width))
    y0 = int(np.clip(min(ys) - pad_y, 0, height - 1))
    y1 = int(np.clip(max(ys) + pad_y, y0 + 1, height))
    gray = image[y0:y1, x0:x1].mean(axis=2).astype(np.float32)
    if gray.size < 4:
        return 0.0
    return float(_laplacian_variance(gray))


def _laplacian_variance(gray: np.ndarray) -> float:
    padded = np.pad(gray, 1, mode="edge")
    lap = (
        padded[:-2, 1:-1]
        + padded[2:, 1:-1]
        + padded[1:-1, :-2]
        + padded[1:-1, 2:]
        - 4 * padded[1:-1, 1:-1]
    )
    return float(lap.var())


def load_preview_faces(path: str | None) -> tuple[str, list[dict]]:
    """Read a preview and return ``(eye state, face dicts)``."""
    if not path:
        return "cant_tell", []
    try:
        from PIL import Image

        image = np.asarray(Image.open(path).convert("RGB"))
    except OSError:
        return "cant_tell", []
    faces = detect_faces(image)
    return eye_state(faces), [] if not faces else [face.as_dict() for face in faces]


def link_faces(group: list[dict]) -> list[dict]:
    """Follow unambiguous motion inside a single burst, without identifying people."""
    ordered = sorted(group, key=lambda row: ((row.get("captured_at") or ""), row.get("filename") or "", row.get("id") or ""))
    if not ordered:
        return ordered
    groups = [frame.get("group_id") or "B0001" for frame in ordered]
    boxes = []
    for frame in ordered:
        frame["faces"] = list(frame.get("faces") or [])
        boxes.append([_track_box(face, frame) for face in frame["faces"]])

    # Keep only plausible neighbors. All three passes use the same size and
    # displacement gates, including when frames are visited in reverse.
    edges = [_track_candidates(boxes[t], boxes[t+1]) if groups[t] == groups[t+1] else []
             for t in range(len(ordered)-1)]

    # Walk backwards once. At a proposed transition t → t+1 the evidence
    # from t+2 onward is independent of the forward track and its mistakes.
    future = [{} for _ in ordered]
    for t in range(len(ordered)-2, 0, -1):
        if edges[t]:
            matches = _track_pairs(boxes[t], boxes[t+1], edges[t], None, future[t+1])
            future[t] = {i: boxes[t+1][j] for j, i in matches.items()}

    next_id = 1
    history = {}
    for t, frame in enumerate(ordered):
        inherited = {}
        if t and edges[t-1]:
            left, right = boxes[t-1], boxes[t]
            forward = _track_pairs(left, right, edges[t-1], history, None)
            if history or future[t]:
                inherited = _track_pairs(left, right, edges[t-1], history, future[t])
            else:
                inherited = forward
            # Never feed a future-assisted choice back into either prediction.
            history = {j: left[i] for j, i in forward.items()}
        else:
            history = {}
        for j, face in enumerate(frame["faces"]):
            if j in inherited:
                face["person_key"] = ordered[t-1]["faces"][inherited[j]]["person_key"]
            else:
                face["person_key"] = f"{groups[t]}:p{next_id}"
                next_id += 1
    return ordered


def _track_box(face, frame):
    """Return normalized center and size. Invalid boxes cannot supply a donor."""
    try:
        raw = face["bbox"]
        if not isinstance(raw, (list, tuple, np.ndarray)) or len(raw) != 4:
            return None
        x, y, w, h = map(float, raw)
        if max(x, y, w, h) > 1.5:
            width, height = float(frame["width"]), float(frame.get("height") or frame["width"])
            if width <= 0 or height <= 0:
                return None
            x, y, w, h = x/width, y/height, w/width, h/height
    except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError):
        return None
    if not (0 <= x < x+w <= 1.00002 and 0 <= y < y+h <= 1.00002):
        return None
    return x+w/2, y+h/2, w, h


def _track_candidates(left, right):
    candidates = []
    for i, box in enumerate(left):
        if not box:
            continue
        x, y, w, h = box
        for j, new in enumerate(right):
            if not new or abs(x-new[0]) >= .12 or abs(y-new[1]) >= .12:
                continue
            u, v, a, b = new
            if math.hypot(x-u, y-v) >= .12 or not (.6 <= a/w <= 1/.6 and .6 <= b/h <= 1/.6):
                continue
            size = .5*(abs(math.log(a/w)) + abs(math.log(b/h)))
            candidates.append((i, j, size))
    return candidates


def _track_pairs(left, right, candidates, history, future):
    """None disables a direction during seeding. Both directions vote in final matching."""
    choices = [[] for _ in left]
    reverse = [[] for _ in right]
    final = history is not None and future is not None
    for i, j, size in candidates:
        x, y, w, h = left[i]
        u, v, a, b = right[j]
        sx, sy = (a+w)/2, (b+h)/2
        prior = history.get(i) if history else None
        following = future.get(j) if future else None
        if prior:
            distance = math.hypot((u-x-.9*(x-prior[0]))/sx, (v-y-.9*(y-prior[1]))/sy)
        else:
            distance = math.hypot((u-x)/sx, (v-y)/sy)
        if following:
            backward = math.hypot((u-x-.9*(following[0]-u))/sx, (v-y-.9*(following[1]-v))/sy)
            # A crossing can spoil one trajectory. Prefer the better fit,
            # but charge one quarter of the disagreement to that match.
            distance = (min(distance, backward) + .25*abs(distance-backward)
                        if prior else backward)
        # Seed passes and pairs without velocity need room for movement.
        # Once motion is predicted, reject large unexplained jumps.
        radius = .8 if final and (prior or following) else 1.5
        if distance <= radius:
            choices[i].append((distance+size, j))
            reverse[j].append((distance+size, i))

    def clear(options):
        if not options:
            return None
        options.sort()
        cost, index = options[0]
        if len(options) > 1 and options[1][0] - cost < .025:
            return None
        return index

    matches = {}
    for i, options in enumerate(choices):
        j = clear(options)
        if j is not None and clear(reverse[j]) == i:
            matches[j] = i
    return matches


def hungarian(cost: np.ndarray) -> list[tuple[int, int]]:
    """Minimum-cost assignment. Rows may be fewer or more than columns."""
    matrix = np.asarray(cost, dtype=np.float64)
    if matrix.size == 0:
        return []
    transposed = matrix.shape[0] > matrix.shape[1]
    if transposed:
        matrix = matrix.T
    n_rows, n_cols = matrix.shape
    u = np.zeros(n_rows + 1)
    v = np.zeros(n_cols + 1)
    pair = np.zeros(n_cols + 1, dtype=int)
    way = np.zeros(n_cols + 1, dtype=int)
    for row in range(1, n_rows + 1):
        pair[0] = row
        col0 = 0
        minv = np.full(n_cols + 1, np.inf)
        used = np.zeros(n_cols + 1, dtype=bool)
        while True:
            used[col0] = True
            row0 = pair[col0]
            delta = np.inf
            col1 = 0
            for col in range(1, n_cols + 1):
                if used[col]:
                    continue
                cur = matrix[row0 - 1, col - 1] - u[row0] - v[col]
                if cur < minv[col]:
                    minv[col] = cur
                    way[col] = col0
                if minv[col] < delta:
                    delta = minv[col]
                    col1 = col
            for col in range(n_cols + 1):
                if used[col]:
                    u[pair[col]] += delta
                    v[col] -= delta
                else:
                    minv[col] -= delta
            col0 = col1
            if pair[col0] == 0:
                break
        while True:
            col1 = way[col0]
            pair[col0] = pair[col1]
            col0 = col1
            if col0 == 0:
                break
    assigned = []
    for col in range(1, n_cols + 1):
        row = int(pair[col])
        if row == 0:
            continue
        left, right = (col - 1, row - 1) if transposed else (row - 1, col - 1)
        assigned.append((left, right))
    return assigned


def assign_open_eye_alternates(group: list[dict]) -> None:
    """Fill blink donors, the open-eye alternate, and ``patchable``."""
    ranked = sorted(group, key=lambda row: float(row.get("rank_score") or 0), reverse=True)
    keys = {face.get("person_key") for frame in group for face in frame.get("faces") or []
            if face.get("main") and _stored_warning(face) == "closed"}
    donors = BlinkSources(group, keys) if keys else None
    for frame in group:
        blinks = []
        for face in frame.get("faces") or []:
            if not face.get("main"):
                continue
            if _stored_warning(face) != "closed":
                continue
            key = face.get("person_key")
            donor = next(donors.choices(frame, key), None) if donors and key else None
            blinks.append(
                {
                    "face_idx": face.get("face_idx"),
                    "person_key": face.get("person_key"),
                    "bbox": face.get("bbox"),
                    "eye_open_score": face.get("eye_open_score"),
                    "donor_frame_id": donor["id"] if donor else None,
                }
            )
        frame["blink_faces"] = blinks
        alternate, all_open = _best_alternate(frame, ranked)
        frame["open_eye_alternate_id"] = alternate
        frame["patchable"] = bool(
            frame.get("eyes") == "closed" and not all_open and blinks and all(item.get("donor_frame_id") for item in blinks)
        )
    _annotate_features(group)
    _mark_all_blink(group)


def _stored_warning(face: dict) -> str:
    return eye_warning(face.get("eye_open_score"), face.get("eyes_unmeasured"))


def _unique_subject(frame: dict, key: str) -> bool:
    return sum(f.get("person_key") == key for f in frame.get("faces") or []) == 1


def within_seconds(left: str | None, right: str | None, limit: float) -> bool:
    from aos_engine.cull import _parse_time, capture_delta

    return abs(capture_delta(_parse_time(left), _parse_time(right))) <= limit


def stored_face(frame: dict, person_key: str | None) -> dict | None:
    faces = frame.get("faces") or []
    if person_key:
        matches = [face for face in faces if face.get("person_key") == person_key]
        return matches[0] if len(matches) == 1 else None
    mains = [face for face in faces if face.get("main")]
    return mains[0] if mains else (faces[0] if faces else None)


def pose_close(hero: dict, donor: dict, person_key: str | None) -> bool:
    left = stored_face(hero, person_key)
    right = stored_face(donor, person_key)
    if not left or not right:
        return False
    try:
        return all(abs(float(left.get(axis) or 0) - float(right.get(axis) or 0)) < 12
                   for axis in ("yaw", "pitch"))
    except (ValueError, TypeError, OverflowError):
        return False


class BlinkSources:
    """Index a burst once. The best usable donor depends on the target photo."""

    def __init__(self, frames, keys):
        self.pool = {}
        for frame in frames:
            if not frame.get("id") or frame.get("misfire") or frame.get("blur") or frame.get("duplicate_of"):
                continue
            if frame.get("locked_manual") and frame.get("pick") != 1:
                continue
            for face in frame.get("faces") or []:
                key = face.get("person_key")
                if not key or key not in keys or _stored_warning(face) != "open":
                    continue
                if float(face["eye_open_score"]) < .65 or not _unique_subject(frame, key):
                    continue
                if _track_box(face, frame) is None:
                    continue
                self.pool.setdefault(key, []).append((frame, face))
        for candidates in self.pool.values():
            candidates.sort(key=lambda pair: (-float(pair[1].get("eye_sharpness") or 0),
                                              pair[0].get("filename") or "", pair[0]["id"]))

    def choices(self, hero, key):
        target = stored_face(hero, key)
        if not key or not target or _track_box(target, hero) is None:
            return
        for frame, face in self.pool.get(key, ()):
            if frame["id"] == hero.get("id") or frame.get("group_id") != hero.get("group_id"):
                continue
            if frame.get("shoot_id") != hero.get("shoot_id"):
                continue
            if not within_seconds(hero.get("captured_at"), frame.get("captured_at"), 1.5):
                continue
            if pose_close(hero, frame, key):
                yield dict(id=frame["id"], filename=frame.get("filename"),
                           box=face["bbox"], sharp=face.get("eye_sharpness") or 0)


def _best_alternate(frame: dict, ranked: list[dict]) -> tuple[str | None, bool]:
    # A partial measurement warrants comparison, never automatic repair.
    partial = frame.get("eyes") == "partial"
    if not frame.get("blink_faces") and not partial:
        return None, False
    mains = [f for f in frame.get("faces") or [] if f.get("main")]
    if partial and not any(_stored_warning(face) == "partial" for face in mains):
        return None, False
    # An all-open frame with a missing partner must never replace a couple.
    required = {f.get("person_key") for f in mains}
    if not all(required) or len(required) != len(mains) or not all(_unique_subject(frame, k) for k in required):
        return None, False
    for other in ranked:
        if not other.get("id") or other.get("id") == frame.get("id"):
            continue
        if other.get("group_id") != frame.get("group_id") or other.get("shoot_id") != frame.get("shoot_id"):
            continue
        if other.get("eyes") not in (None, "open"):
            continue
        if other.get("misfire") or other.get("blur") or other.get("duplicate_of"):
            continue
        if other.get("locked_manual") and other.get("pick") != 1:
            continue
        present = {f.get("person_key") for f in other.get("faces") or [] if f.get("main")}
        if not required.issubset(present) or not all(_unique_subject(other, k) for k in required):
            continue
        # A partial match can donate individual eyes, but swapping the entire
        # frame would trade one person's blink for someone else's.
        if not _all_main_open(other):
            continue
        if partial:
            if not within_seconds(frame.get("captured_at"), other.get("captured_at"), 1.5):
                continue
            if any(float(f["eye_open_score"]) < .65 for f in other["faces"] if f.get("main")):
                continue
        return str(other["id"]), True
    return None, False


def _all_main_open(frame: dict) -> bool:
    mains = [face for face in frame.get("faces") or [] if face.get("main")]
    return bool(mains) and all(_stored_warning(face) == "open" for face in mains)


def _annotate_features(group: list[dict]) -> None:
    minima = []
    for frame in group:
        mains = [face for face in frame.get("faces") or [] if face.get("main")]
        scores = [float(f["eye_open_score"]) for f in mains if _stored_warning(f) != "unknown"]
        frame["n_main_faces"] = len(mains)
        closed = sum(score < .35 for score in scores)
        frame["share_main_closed"] = (closed / len(mains)) if mains else 0.0
        frame["has_open_alt"] = 1 if frame.get("open_eye_alternate_id") else 0
        minima.append(min(scores, default=None))
    measured = [score for score in minima if score is not None]
    median = float(np.median(measured)) if measured else 0.0
    for frame, score in zip(group, minima):
        frame["min_eye_open_rel"] = score / median if score is not None and median > 1e-8 else 0.0


def prime_eye_features(group: list[dict]) -> None:
    """Share of closed main faces, before the open-eye alternate is chosen."""
    _annotate_features(group)


def _mark_all_blink(group: list[dict]) -> None:
    all_closed = (sum(not f.get("duplicate_of") for f in group) > 1
                  and all(frame.get("eyes") == "closed" for frame in group))
    for frame in group:
        frame["all_blink"] = all_closed


def blink_signals(frame: dict) -> dict:
    """Fields the keeper score and the training signal dict both read."""
    share = frame.get("share_main_closed")
    if share is None:
        share = 1.0 if frame.get("eyes") == "closed" else 0.0
    return {
        "eyes_closed": 1 if frame.get("eyes") == "closed" else 0,
        "min_eye_open_rel": float(frame.get("min_eye_open_rel") or 0),
        "share_main_closed": float(share or 0),
        "n_main_faces": int(frame.get("n_main_faces") or 0),
        "has_open_alt": 1 if frame.get("has_open_alt") or frame.get("open_eye_alternate_id") else 0,
    }
