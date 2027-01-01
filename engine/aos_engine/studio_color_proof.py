"""A local, measured white-balance choice for a single Lightroom handoff."""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree as ET

import cv2
import numpy as np
from PIL import Image

from . import studio_balance as balance
from . import studio_camera_raw as adobe
from . import (
    studio_detail,
    studio_face_light,
    studio_find,
    studio_proofs,
    studio_story,
    xmp,
)
from . import studio_transfer_light as light
from .studio_edits import fingerprint
from .studio_light_review import _Reader

if TYPE_CHECKING:
    from .studio_color_match import Review


@dataclass
class _Active:
    generation: int
    sid: str
    fid: str
    share: str | None
    review: Review

    def valid(self, changes, sid, fid, version):
        return (
            self is changes.color_choice
            and self.generation == changes.balance_revision
            and (self.sid, self.fid, self.review.version) == (sid, fid, version)
            and self.review.expires > time.monotonic()
        )


KEY = "studio_camera_balance_v1"
STALE = "The photo or its Lightroom settings changed. Compare the color again."
UNAVAILABLE = "Use an edited, downloaded camera RAW without existing sidecars or protected white balance."


def _binding(fid, pred):
    # The catalog's approximate Kelvin value is a model input, not a measurement
    # of Adobe's As Shot. Never reinterpret it, or reuse a choice on a second file.
    rows = pred.get("sliders") or []
    wb = [r for r in rows if r["name"] in ("Temperature", "Tint")]
    if (
        len(wb) != 2
        or wb[0]["name"] == wb[1]["name"]
        or any(r.get("native_finish") for r in rows)
        or any(
            r.get("locked")
            or r.get("override") is not None
            or str(r.get("source", "")).startswith("manual")
            or type(r.get("value")) not in (int, float)
            or not np.isfinite(r["value"])
            for r in wb
        )
    ):
        return None
    intensity = pred.get("intensity")
    stamp = [
        fid,
        pred.get("prediction_id"),
        1.0 if intensity is None else float(intensity),
        wb,
    ]
    return hashlib.sha256(json.dumps(stamp, sort_keys=True).encode()).hexdigest()


def _valid_match(k, tint):
    return (
        type(k) is int
        and type(tint) is int
        and 2000 <= k <= 50000
        and -150 <= tint <= 150
    )


def _matched_binding(binding, k, tint):
    return hashlib.sha256(f"{binding}:2:{k}:{tint}".encode()).hexdigest()


def saved(fid, pred):
    local = pred.get("local") or {}
    if not isinstance(local, dict) or KEY not in local:
        return None
    record = local[KEY]
    if (
        isinstance(record, dict)
        and set(record) == {"v", "binding"}
        and type(record["v"]) is int
        and record["v"] == 1
        and isinstance(record["binding"], str)
        and record["binding"] == _binding(fid, pred)
    ):
        return "asShot"
    if (
        isinstance(record, dict)
        and set(record) == {"v", "binding", "temperature", "tint"}
        and type(record["v"]) is int
        and record["v"] == 2
        and _valid_match(record["temperature"], record["tint"])
    ):
        binding = _binding(fid, pred)
        if binding and record["binding"] == _matched_binding(
            binding, record["temperature"], record["tint"]
        ):
            return "matched"
    if (
        isinstance(record, dict)
        and set(record) == {"v", "binding", "transfer"}
        and type(record["v"]) is int
        and record["v"] in (3, 4)
    ):
        check = light.binding(fid, pred, record["transfer"], portrait=record["v"] == 4)
        if check and check == record["binding"]:
            return "faces" if record["v"] == 4 else "balanced"
    return "inactive"


def packet(text, match=None):
    """Keep the actual develop packet, including masks, except for WB."""
    root = ET.fromstring(text)
    desc = xmp._description(root)
    if desc.get(xmp._q("crs", "WhiteBalance")) != "Custom":
        raise ValueError("Check the current Lightroom white balance first.")
    for key in ("WhiteBalance", "Temperature", "Tint"):
        attr = xmp._q("crs", key)
        if attr not in desc.attrib or desc.find(attr) is not None:
            raise ValueError("Check the current Lightroom white balance first.")
    if match is not None:
        if not _valid_match(*match):
            raise ValueError(STALE)
        xmp._set_attr(desc, "crs", "Temperature", str(match[0]))
        xmp._set_attr(desc, "crs", "Tint", f"{match[1]:+d}")
    else:
        xmp._set_attr(desc, "crs", "WhiteBalance", "As Shot")
        for key in ("Temperature", "Tint"):
            xmp._del_attr(desc, "crs", key)
    return xmp._serialize(root)


def status(engine, fid):
    pred = engine.prediction(fid) or {}
    existing = saved(fid, pred)
    if existing:
        return existing
    if not _binding(fid, pred):
        return None
    frame = engine.get_frame(fid)
    if not frame or frame.get("inbound_json") or frame.get("blink_patch"):
        return None
    try:
        adobe.revision(Path(frame["path"]))
    except (ValueError, OSError):
        return None
    return "available"


def _lab(im):
    return cv2.cvtColor(
        np.asarray(im.convert("RGB"), np.float32) / 255, cv2.COLOR_RGB2Lab
    )


def _distance(planes, mask):
    return [
        float(np.median(np.linalg.norm((p - planes[0])[mask, 1:], axis=1)))
        for p in planes[1:]
    ]


def _common_frame(native, target, faces):
    """Only compare a small centered trim if image structure confirms it."""
    w, h = native.size
    ratio = target.width / target.height
    if abs(w / h / ratio - 1) > 0.035:
        return None
    left = max(0, round((w - h * ratio) / 2))
    top = max(0, round((h - w / ratio) / 2))
    adjusted = [] if faces is not None else None
    for area in faces or []:
        rect = {}
        for k, value in area.items():
            edge, length = (left, w) if k in ("left", "right") else (top, h)
            pos = (value * length - edge) / (length - 2 * edge)
            if not 0 <= pos <= 1:
                return None
            rect[k] = pos
        adjusted.append(rect)
    return native.crop((left, top, w - left, h - top)), adjusted


def _affine_matches(ref, image, min_score, max_shift):
    # Estimate residual movement after the centered trim. Never warp the
    # photographer's pictures or optimize the alignment for a lower color gap.
    h, w = ref.shape
    corners = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]])
    identity = np.eye(2, 3, dtype=np.float32)
    try:
        score, transform = cv2.findTransformECC(
            ref,
            image,
            identity.copy(),
            cv2.MOTION_AFFINE,
            (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 40, 0.0001),
        )
    except cv2.error:
        return False
    movement = corners @ (transform - identity).T
    return bool(score >= min_score and np.max(np.abs(movement)) <= max_shift)


def _registered(planes):
    ref, *other = [p[:, :, 0].copy() for p in planes]
    return all(_affine_matches(ref, image, 0.95, 3) for image in other)


def _rank_lightness(plane):
    # Average tied ranks. Dark and clipped areas must not acquire fake detail.
    if not np.isfinite(plane).all() or plane.min() < 0 or plane.max() > 100:
        return None
    bins = np.rint(plane * 10).astype(np.int32)
    hist = np.bincount(bins.ravel(), minlength=1001)
    midpoint = np.cumsum(hist) - hist * 0.5
    return (midpoint[bins] * (100 / plane.size)).astype(np.float32)


def _structure_matches(reference, other):
    """Supplemental evidence for reading only. Never resample the measured pixels."""
    if reference.shape != other.shape or min(reference.shape) < 64:
        return False
    a, b = map(_rank_lightness, (reference, other))
    if a is None or b is None:
        return False
    try:
        if not _affine_matches(a, b, 0.98, 1.5) or not _affine_matches(b, a, 0.98, 1.5):
            return False
        first, second = (np.rint(v * 2.55).astype(np.uint8) for v in (a, b))
        # A clipped view may have fewer features. Both choices of starting
        # view must independently cover the frame, even for read-only evidence.
        return _tracks_agree(first, second) and _tracks_agree(second, first)
    except cv2.error:
        return False


def _tracks_agree(first, second):
    try:
        points = cv2.goodFeaturesToTrack(first, 180, 0.01, 9, blockSize=7)
        if points is None or len(points) < 32:
            return False
        options = {"winSize": (21, 21), "maxLevel": 1}
        forward, seen, _ = cv2.calcOpticalFlowPyrLK(
            first, second, points, None, **options
        )
        if forward is None or seen is None:
            return False
        back, found, _ = cv2.calcOpticalFlowPyrLK(
            second, first, forward, None, **options
        )
        if back is None or found is None:
            return False
        valid = (
            (seen.ravel() > 0)
            & (found.ravel() > 0)
            & (np.linalg.norm(points - back, axis=2).ravel() < 0.5)
        )
        if valid.sum() < 32 or valid.mean() < 0.85:
            return False
        kept = points[valid, 0]
        # Reject pictures where just one subject or a small corner agrees.
        if cv2.contourArea(cv2.convexHull(kept)) < 0.5 * first.size:
            return False
        offsets = np.linalg.norm(forward[valid, 0] - kept, axis=1)
        return bool(
            np.percentile(offsets, 95) <= 1.5 and np.percentile(offsets, 99) <= 2
        )
    except cv2.error:
        return False


def registration(planes):
    """Return the weakest evidence across views, without relaxing _registered."""
    if len(planes) < 2 or min(planes[0].shape[:2]) < 32:
        return None
    mode = "direct"
    for other in planes[1:]:
        if other.shape != planes[0].shape:
            return None
        if _registered((planes[0], other)):
            continue
        if not _structure_matches(planes[0][..., 0], other[..., 0]):
            return None
        mode = "structure"
    return mode


def _direction(reference, candidate, mask):
    """A coherent relative color shift in shared midtones. Never an inferred illuminant."""
    delta = (candidate - reference)[mask, 1:]
    axis = np.median(delta, axis=0)
    length = np.linalg.norm(axis)
    if length < 8:
        return None
    # Require agreement across pixels. Opposing pools of colored light
    # should not receive a confident single-color description.
    agreement = (delta @ (axis / length)) >= np.maximum(
        4, 0.7 * np.linalg.norm(delta, axis=1)
    )
    if agreement.mean() < 0.65:
        return None
    names = (
        "magenta",
        "orange",
        "yellow",
        "yellow-green",
        "green",
        "cyan",
        "blue",
        "violet",
    )
    index = int(np.rint(np.arctan2(axis[1], axis[0]) * 4 / np.pi)) % len(names)
    return names[index]


def readings(result):
    """Allowlist for both opt-in MCP views. Never include image bytes or review keys."""
    return {
        k: result[k]
        for k in (
            "reason",
            "currentLight",
            "cameraLight",
            "currentGap",
            "cameraGap",
            "currentCast",
            "cameraCast",
            "faces",
            "coverage",
            "clipping",
            "risks",
            "trimmed",
        )
        if k in result
    }


def measure(native, pair, faces, *, verify_level=False):
    """Compare chroma, not exposure. Same spatial support across all three views."""
    if pair[0].size != pair[1].size:
        return {"reason": "framing"}
    trimmed = (
        abs(native.width / native.height / (pair[0].width / pair[0].height) - 1) > 0.015
    )
    if trimmed:
        match = _common_frame(native, pair[0], faces)
        if match is None:
            return {"reason": "framing"}
        native, faces = match
    views = [native, *pair]
    scale = 384 / max(native.size)
    size = (max(1, round(native.width * scale)), max(1, round(native.height * scale)))
    planes = [_lab(im.resize(size, Image.Resampling.BOX)) for im in views]
    gray = [
        cv2.resize(lab[:, :, 0], (48, 48), interpolation=cv2.INTER_AREA).ravel()
        for lab in planes
    ]
    if min(np.std(g) for g in gray) < 3 or any(
        np.corrcoef(gray[0], g)[0, 1] < 0.87 for g in gray[1:]
    ):
        return {"reason": "framing"}
    # Two crops can have matching proportions and different zoom. Check both
    # Adobe views against the actual leveled preview before offering a trial.
    if (trimmed or verify_level) and not _registered(planes):
        return {"reason": "framing"}
    use = np.logical_and.reduce(
        [(lab[:, :, 0] > 12) & (lab[:, :, 0] < 92) for lab in planes]
    )
    if use.mean() < 0.25:
        return {"reason": "detail"}
    old, new = _distance(planes, use)
    # A large background must not win by making other areas much worse.
    tiles = []
    for indices in np.array_split(np.arange(size[1]), 6):
        for cols in np.array_split(np.arange(size[0]), 6):
            ix = np.ix_(indices, cols)
            mask = use[ix]
            if mask.size and mask.mean() >= 0.25:
                a, b = _distance([p[ix] for p in planes], mask)
                tiles.append(b - a)
    measured = []
    for face in faces or []:
        crops = [
            studio_detail.cut(im, face).resize((48, 48), Image.Resampling.BOX)
            for im in views
        ]
        patches = [_lab(im) for im in crops]
        y, x = np.ogrid[:48, :48]
        center = ((x - 23.5) / 16) ** 2 + ((y - 25) / 16) ** 2 <= 1
        mask = center & np.logical_and.reduce(
            [(p[:, :, 0] > 8) & (p[:, :, 0] < 95) for p in patches]
        )
        if mask.sum() < center.sum() * 0.5:
            return {"reason": "detail"}
        measured.append(_distance(patches, mask))
    limits = [studio_find.limits(studio_find.meter(im)) for im in pair]
    risks = [
        {
            "channel": key,
            "end": ("shadows", "highlights")[side],
            "before": round(limits[0][key][side], 2),
            "after": round(limits[1][key][side], 2),
        }
        for key in ("RGB", "Red", "Green", "Blue")
        for side in (0, 1)
        if limits[1][key][side] - limits[0][key][side]
        >= (studio_proofs.RGB_GROWTH if key == "RGB" else studio_proofs.CHANNEL_GROWTH)
    ]
    reason = "closer"
    if faces is None:
        reason = "detector"
    elif old - new < max(2, 0.2 * old):
        reason = "similar" if new <= old + 2 else "farther"
    elif any(b > a + 1.5 for a, b in measured):
        reason = "face"
    elif len(tiles) < 9 or np.percentile(tiles, 85) > 2:
        reason = "mixed"
    elif risks:
        reason = "clipping"
    return {
        "reason": reason,
        "currentLight": light.describe(native, pair[0], faces),
        "cameraLight": light.describe(native, pair[1], faces),
        "currentGap": round(old, 1),
        "cameraGap": round(new, 1),
        "currentCast": _direction(planes[0], planes[1], use),
        "cameraCast": _direction(planes[0], planes[2], use),
        "faces": len(measured) if faces is not None else None,
        "coverage": round(float(use.mean()) * 100),
        "clipping": bool(risks),
        "risks": risks,
        "trimmed": trimmed,
    }


def prepare(changes, sid, fid):
    engine = changes.e
    state, raw, actual = balance._snapshot(changes, sid, fid)
    if status(engine, fid) != "available":
        raise ValueError(UNAVAILABLE)
    frame = engine.get_frame(fid)
    path = Path(frame["path"])
    stamp = adobe.revision(path)
    text = engine.write_xmp(sid, delivery_frame=frame).get("text")
    if not text:
        raise ValueError(UNAVAILABLE)
    return (state, raw, path, stamp, text), actual


def _inputs(changes, sid, fid, version):
    inputs, actual = prepare(changes, sid, fid)
    if actual != version:
        raise ValueError(STALE)
    return inputs


def render_checked(changes, sid, fid, inputs, version):
    _, raw, path, stamp, base = inputs
    # No image, catalog or editor lock is held across Photoshop automation.
    pair = adobe.render(path, stamp, base, packet(base))
    current = studio_detail.oriented(raw)
    regions = studio_face_light.regions(current)
    result = measure(
        current,
        pair,
        regions,
        verify_level="StudioLevelV1" in base,
    )
    result["allowLight"] = light.open_controls(
        changes.e.prediction(fid)
    ) and light.open_packet(base)
    from . import studio_transfer_faces as portraits

    result["allowFaces"] = result["allowLight"] and portraits.available(
        base, changes.e.get_frame(fid)
    )
    if result["allowFaces"] and regions and len(regions) <= portraits.MAX_FACES:
        # Bind local thumbnails to the same ordered regions used by the meter.
        # Never put the geometry or these keys in the opt-in MCP readings.
        result["_regions"] = regions
        result["faceTargets"] = [
            {
                "id": secrets.token_hex(16),
                "image": studio_face_light._crop(current, box),
            }
            for box in regions
        ]
    result.update(
        current=studio_detail.photo(pair[0], 1120),
        camera=studio_detail.photo(pair[1], 1120),
    )
    if _inputs(changes, sid, fid, version) != inputs:
        raise ValueError(STALE)
    return result


def proof(changes, sid, fid, body):
    share = body.get("review")
    if (
        set(body) - {"review"} != {"action", "frame", "version", "confirm"}
        or ("review" in body and (not isinstance(share, str) or len(share) != 20))
        or body["confirm"] is not True
    ):
        raise ValueError("Confirm the color comparison in Studio first.")
    with studio_story.LOCK:
        changes.balance_revision += 1
        generation = changes.balance_revision
        changes.balance_options.clear()
        changes.color_choice = None
    inputs = _inputs(changes, sid, fid, body["version"])
    state, _, _, stamp, base = inputs
    result = render_checked(changes, sid, fid, inputs, body["version"])
    with studio_story.LOCK:
        if (
            generation != changes.balance_revision
            or studio_proofs._state(changes, changes.e.db, sid, fid) != state
        ):
            raise ValueError(STALE)
        from . import studio_color_match as match

        review = match.Review(body["version"], stamp, base, result)
        changes.color_choice = _Active(generation, sid, fid, share, review)
        if match.eligible(result):
            result["refineKey"] = review.key
    return result


def refine(changes, sid, fid, body):
    joint = body["action"] == "refineColor" and body.get("allowCurve") is True
    shadow = joint and body.get("allowShadow") is True
    targeted = body["action"] == "matchFaces" and "targets" in body
    if (
        set(body)
        != {"action", "frame", "version", "key", "confirm"}
        | ({"allowCurve"} if joint else set())
        | ({"allowShadow"} if shadow else set())
        | ({"targets"} if targeted and body["targets"] is not None else set())
        or body["confirm"] is not True
    ):
        raise ValueError("Confirm the refinement in Studio first.")
    with studio_story.LOCK:
        active = changes.color_choice
        if not active or (
            body["action"] == "refineColor" and active.review.key != body["key"]
        ):
            raise ValueError(STALE)

    def check():
        with studio_story.LOCK:
            if not active.valid(changes, sid, fid, body["version"]):
                raise ValueError(STALE)
        return active.review.verify(changes, sid, fid)

    if body["action"] == "matchFaces":
        return active.review.match_faces(
            fid, body["key"], check, changes.e, targets=body.get("targets")
        )
    if body["action"] == "matchLight":
        return active.review.match_light(fid, body["key"], check)
    return active.review.improve(fid, check, allow_curve=joint, allow_shadow=shadow)


def shared_reading(changes, review, sid, fid, version):
    with studio_story.LOCK:
        active = changes.color_choice
        if (
            not review
            or not active
            or active.share != review
            or not active.valid(changes, sid, fid, version)
        ):
            return None
    try:
        active.review.verify(changes, sid, fid)
    except (ValueError, OSError, KeyError):
        return None
    with studio_story.LOCK:
        if not active.valid(changes, sid, fid, version):
            return None
        return {
            **active.review.reading,
            "note": "Comparison only. Median Lab a/b gap to Studio over shared midtones. Lower is closer, not a preference score. No approval or file write.",
        }


def delivery_item(engine, sid, fid, *, reset=False, match=None):
    old = engine.db.query_one(
        "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
    )
    pred = engine.prediction(fid) or {}
    local = dict(pred.get("local") or {})
    if reset:
        if KEY not in local:
            raise ValueError(STALE)
        del local[KEY]
    else:
        binding = _binding(fid, pred)
        if not binding or KEY in local:
            raise ValueError(STALE)
        if isinstance(match, dict):
            portrait = "brushes" in match
            stamp = light.binding(fid, pred, match, portrait=portrait)
            if not stamp:
                raise ValueError(STALE)
            local[KEY] = {
                "v": 4 if portrait else 3,
                "binding": stamp,
                "transfer": match,
            }
        elif match is None:
            local[KEY] = {"v": 1, "binding": binding}
        else:
            if not _valid_match(*match):
                raise ValueError(STALE)
            local[KEY] = {
                "v": 2,
                "temperature": match[0],
                "tint": match[1],
                "binding": _matched_binding(binding, *match),
            }
    encoded = json.dumps(local, allow_nan=False) if local else None
    return {
        "frame": fid,
        "local": True,
        "delivery_only": True,
        "old": old.get("local_json"),
        "new": encoded,
        "before": fingerprint(old),
        "after": fingerprint(dict(old, local_json=encoded)),
        "label": "Lightroom color · "
        + (
            "Use Studio settings"
            if reset
            else "Match faces"
            if isinstance(match, dict) and "brushes" in match
            else "Balanced light"
            if isinstance(match, dict)
            else "Refined"
            if match
            else "As Shot"
        ),
    }


def commit(changes, sid, fid, body):
    reset = body["action"] == "resetColor"
    if (
        set(body)
        != (
            {"action", "frame", "version", "confirm"} | (set() if reset else {"ticket"})
        )
        or body["confirm"] is not True
    ):
        raise ValueError("Confirm this Lightroom setting first.")
    engine = changes.e
    version = body["version"]
    setting = None
    with studio_story.LOCK:
        active = changes.color_choice
        generation = changes.balance_revision
        if not reset:
            if (
                not active
                or not active.valid(changes, sid, fid, version)
                or active.review.lock.locked()
                or not isinstance(body["ticket"], str)
                or body["ticket"] not in active.review.options
            ):
                raise ValueError(STALE)
            setting = active.review.options[body["ticket"]]
            expected = (
                "useMatchedFaces"
                if isinstance(setting, dict) and "brushes" in setting
                else "useBalancedLight"
                if isinstance(setting, dict)
                else "useRefinedColor"
                if setting
                else "useCameraColor"
            )
            if expected != body["action"]:
                raise ValueError(STALE)
        changes.color_choice = None
    if reset:
        state, _, actual = balance._snapshot(changes, sid, fid)
        if actual != version:
            raise ValueError(STALE)
    else:
        state, _, path, stamp, _ = active.review.verify(changes, sid, fid)
    item = delivery_item(engine, sid, fid, reset=reset, match=setting)

    def verify(conn):
        if (
            generation != changes.balance_revision
            or studio_proofs._state(changes, _Reader(conn), sid, fid) != state
        ):
            raise ValueError(STALE)
        if not reset and (
            active.review.expires <= time.monotonic() or adobe.revision(path) != stamp
        ):
            raise ValueError(STALE)

    token = secrets.token_hex(20)
    with engine._preview_lock, studio_story.LOCK:
        changes._write(sid, [item], token, False, False, verify=verify)
        changes.balance_revision += 1
        changes.balance_options.clear()
    return {
        "frames": [fid],
        "count": 1,
        "token": token,
        "lightroomColor": "custom"
        if reset
        else "faces"
        if isinstance(setting, dict) and "brushes" in setting
        else "balanced"
        if isinstance(setting, dict)
        else "matched"
        if setting
        else "asShot",
    }
