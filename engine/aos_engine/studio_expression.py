"""Preview a real expression from the same person's burst before saving a copy."""

import base64
import io
import secrets
import threading
import time
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image

from . import blinkfix, faces
from .training_edits import local_file


def blend(base, donor, target, source):
    """Conservative similarity fit. Keep hair, ears and everything outside the oval."""
    import cv2

    def corners(face):
        points = np.asarray(face.landmarks, dtype=float).reshape(-1, 3)
        if len(points) < 363:
            raise ValueError("The face needs clearer eye landmarks.")
        xy = points[[33, 133, 362, 263], :2]
        if not np.isfinite(xy).all() or (xy <= 0).any():
            raise ValueError("Both eyes need to be visible.")
        return xy

    a, b = corners(target), corners(source)
    left, right = a.reshape(2, 2, 2).mean(axis=1)
    span = np.linalg.norm(right - left)
    if (
        span < 21
        or span > 1650
        or min(np.linalg.norm(a[1::2] - a[::2], axis=1)) < span * 0.24
    ):
        raise ValueError("Choose a sharper, more front-facing photo.")
    mat, _ = cv2.estimateAffinePartial2D(b, a, method=cv2.LMEDS)
    if mat is None or not np.isfinite(mat).all():
        raise ValueError("These angles don’t line up.")
    error = np.linalg.norm(b @ mat[:, :2].T + mat[:, 2] - a, axis=1)
    if (
        error.max() > max(1.6, span * 0.067)
        or abs(np.arctan2(mat[1, 0], mat[0, 0])) > 0.32
        or not 0.78 < np.linalg.norm(mat[:, 0]) < 1.28
    ):
        raise ValueError("Choose a closer head angle and distance.")
    h, w = base.shape[:2]
    center = (right + left) / 2
    x, y = np.floor(center - span * 1.7).astype(int).clip(min=0)
    x1, y1 = np.minimum([w, h], np.ceil(center + span * 2.1).astype(int))
    before = base[y:y1, x:x1]
    if not before.size:
        raise ValueError("Face outside the frame.")
    yy, xx = np.ogrid[y:y1, x:x1]
    ux, uy = (right - left) / span
    u = ((xx - center[0]) * ux + (yy - center[1]) * uy) / span
    v = ((yy - center[1]) * ux - (xx - center[0]) * uy) / span
    radius = np.hypot(u / 0.99, (v - 0.39) / 1.16)
    t = np.clip((1 - radius) / 0.29, 0, 1).astype(np.float32)
    mask = t * t * (3 - 2 * t)
    rows, cols = np.nonzero(mask)
    if (
        not len(cols)
        or cols.min() < 2
        or rows.min() < 2
        or cols.max() >= before.shape[1] - 2
        or rows.max() >= before.shape[0] - 2
    ):
        raise ValueError("The face is too near the edge.")
    local = mat.copy()
    local[:, 2] -= [x, y]
    for row, limit in zip(cv2.invertAffineTransform(local), donor.shape[1::-1]):
        coord = row[0] * cols + row[1] * rows + row[2]
        if coord.min() < 4 or coord.max() >= limit - 4:
            raise ValueError("Part of the source face is outside the photo.")
    warped = blinkfix._warp(donor, local, "affine", before.shape)
    rim = (mask > 0.04) & (mask < 0.42)
    correction = np.median(before[rim] - warped[rim], axis=0)
    if not np.isfinite(correction).all() or abs(correction).max() > 0.13:
        raise ValueError("Choose a frame with more similar lighting.")
    warped += np.clip(correction, -0.065, 0.065)
    patch = np.maximum(before + mask[..., None] * (warped - before), 0)
    gate = blinkfix.quality_gate(before, patch, mask)
    if not gate["ok"]:
        raise ValueError("The edges don’t blend cleanly. Choose another expression.")
    out = base.copy()
    out[y:y1, x:x1] = patch
    bounds = [
        (x + cols.min()) / w,
        (y + rows.min()) / h,
        (np.ptp(cols) + 1) / w,
        (np.ptp(rows) + 1) / h,
    ]
    return (
        out,
        list(map(float, bounds)),
        mat.tolist(),
        float(np.sqrt(np.mean(error**2))),
        gate,
    )


def crop(image, box):
    x, y, w, h = box
    rows, cols = image.shape[:2]
    region = image[
        max(0, int((y - 0.26 * h) * rows)) : int((y + 1.26 * h) * rows),
        max(0, int((x - 0.26 * w) * cols)) : int((x + 1.26 * w) * cols),
    ]
    pixels = np.round(np.clip(region, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    im = Image.fromarray(pixels)
    im.thumbnail((640, 640))
    out = io.BytesIO()
    im.save(out, format="JPEG", quality=94)
    return base64.b64encode(out.getvalue()).decode()


class Expressions:
    def __init__(self, engine):
        self.e = engine
        self.lock = threading.Lock()
        self.pending = None

    def request(self, sid, body):
        if not self.lock.acquire(blocking=False):
            raise ValueError("Wait for the current comparison to finish.")
        try:
            return self._run(sid, body)
        finally:
            self.lock.release()

    def _run(self, sid, body):
        from .service import _detect_for_blink, _measured_open

        e = self.e
        fid = body["frame"]
        action = body["action"]
        available = e.blink_choices(sid, fid, expression=True)
        if action == "choices":
            return {"people": available}
        if action == "preview":
            self.pending = None
            key = body["person"]
            source_id = body["source"]
        elif action == "apply" and body.get("confirm") is True:
            ticket = self.pending
            if (
                not ticket
                or ticket["token"] != body.get("token")
                or (sid, fid) != ticket["scope"]
                or time.monotonic() > ticket["expiry"]
            ):
                raise ValueError("Preview this expression again.")
            self.pending = None
            key, source_id = ticket["person"], ticket["source"]
        else:
            raise ValueError("Review the expression before saving.")
        person = next((p for p in available if p["key"] == key), None)
        if not person or source_id not in {c["id"] for c in person["choices"]}:
            raise ValueError("Choose the same person from this burst.")
        ids = sorted([fid, source_id])
        with e.db.transaction() as conn:
            revision = e._blink_revision(conn, ids)
        hero, donor = e.get_frame(fid), e.get_frame(source_id)
        source = next(faces.BlinkSources([donor], {key}).choices(hero, key), None)
        target = faces.stored_face(hero, key)
        if (
            not source
            or not target
            or hero.get("blink_patch")
            or hero["shoot_id"] != sid
            or target["bbox"] != person["box"]
        ):
            raise ValueError("This pair has changed. Check the people again.")

        def stamps():
            paths = [Path(f["path"]) for f in (hero, donor)]
            if any(f.get("preview_only") for f in (hero, donor)) or not all(
                local_file(p) for p in paths
            ):
                raise ValueError("Both originals need to be on this Mac.")
            return [
                (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
                for st in map(Path.stat, paths)
            ]

        stamp = stamps()
        if action == "apply" and (
            ticket["revision"] != revision or ticket["stamp"] != stamp
        ):
            raise ValueError("These frames changed. Preview the expression again.")
        base = e._linear_for_blink(hero)
        other = e._linear_for_blink(donor)
        box = target["bbox"]
        a = _detect_for_blink(base, box, faces.detect_faces)
        b = _detect_for_blink(other, source["box"], faces.detect_faces)
        if (
            a is None
            or a.extra.get("eyes_unmeasured")
            or _measured_open(b) < 0.65
            or abs(a.yaw - b.yaw) > 12
            or abs(a.pitch - b.pitch) > 12
        ):
            raise ValueError(
                "Choose two clear faces at a similar angle with open eyes in the source."
            )
        result, region, matrix, rms, gate = blend(base, other, a, b)
        del other

        def overlaps(face):
            if face["person_key"] == key or not face["bbox"]:
                return False
            x, y, w, h = face["bbox"]
            l, t, r, d = region
            return min(x + w, l + r) > max(x, l) and min(y + h, t + d) > max(y, t)

        if any(overlaps(face) for face in hero["faces"]):
            raise ValueError("Another face is too close to the repair.")
        score = _measured_open(_detect_for_blink(result, box, faces.detect_faces))
        if score < 0.65:
            raise ValueError("The eyes didn’t line up. Choose another frame.")
        gate.update(eye_open=score, expression=True)
        digest = sha256(memoryview(np.ascontiguousarray(result))).digest()
        if stamp != stamps():
            raise ValueError("The originals changed. Preview again.")
        if action == "preview":
            with e.db.transaction() as conn:
                if revision != e._blink_revision(conn, ids):
                    raise ValueError("This burst changed. Preview again.")
            token = secrets.token_hex(20)
            proof = {
                "before": crop(base, box),
                "after": crop(result, box),
                "token": token,
            }
            self.pending = {
                "token": token,
                "scope": (sid, fid),
                "person": key,
                "source": source_id,
                "revision": revision,
                "stamp": stamp,
                "digest": digest,
                "expiry": time.monotonic() + 600,
            }
            return proof
        if digest != ticket["digest"]:
            raise ValueError("The repair changed. Check another preview.")
        del base
        alignment = {
            "person_key": key,
            "bbox": box,
            "region": region,
            "donor_frame_id": source_id,
            "M": matrix,
            "kind": "expression",
            "rms": rms,
        }
        return e._store_repair(
            hero,
            result,
            revision,
            ids,
            [alignment],
            [source_id],
            key,
            target["face_idx"],
            {"region": region, "regions": [region], "expression": True},
            gate,
        )
