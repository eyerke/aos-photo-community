"""Research-only color comparison on an isolated, edited Sony ISO 80 fixture.

Pass an isolated Engine and frame id to compare(). Requires idle Photoshop.
No changes to the catalog recipe, the planned Adobe packet or default renderer.
"""

from copy import deepcopy
from io import BytesIO
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
import rawpy
from PIL import Image

from aos_engine import raw_decode, sony_white, studio_detail
from aos_engine import studio_camera_raw as adobe
from aos_engine import studio_color_proof as color
from aos_engine.geometry import apply_geometry
from aos_engine.service import _review_quality, encode_jpeg
from scripts import sony_iso_proof

VIEWS = ("adobe", "current", "exposure", "sensor", "blend")


def sensor_matrix(tags, matrix, recorded, temp, tint):
    """Interpolate the camera's own gain table without extrapolating it."""
    if not (3200 <= temp <= 8500 and -100 <= tint <= 100):
        raise ValueError("White balance outside the reference table")
    stops = (3200, 4500, 6000, 8500)
    lo, hi = next((a, b) for a, b in pairwise(stops) if a <= temp <= b)
    a, b = (sony_white._neutral(tags, k) for k in (lo, hi))
    if not (a[0] < b[0] and a[2] > b[2]):
        raise ValueError("Unexpected camera references")
    fraction = (1 / lo - 1 / temp) / (1 / lo - 1 / hi)
    target = a * (b / a) ** fraction
    target[[0, 2]] *= np.exp(0.004 * tint)
    if (
        matrix is None
        or not np.isfinite(matrix).all()
        or not np.all(np.asarray(recorded) > 0)
    ):
        raise ValueError("Missing camera metadata")
    ratio = target / recorded
    if not np.all((ratio >= 0.55) & (ratio <= 1.95)):
        raise ValueError("Unverified gain ratio")
    return (matrix @ np.diag(ratio) @ np.linalg.inv(matrix)).astype(np.float32)


def mix(reference, sensor):
    """Halfway chroma at fixed display luma, limited before gamut clipping."""
    if reference.size != sensor.size or reference.mode != "RGB" or sensor.mode != "RGB":
        raise ValueError("Expected corresponding RGB previews")
    x, y = [np.asarray(im, dtype=np.float32) for im in (reference, sensor)]
    delta = y - x
    delta -= (delta @ np.array([0.299, 0.587, 0.114], np.float32))[:, :, None]
    limit = np.divide(
        np.where(delta > 0, 255 - x, x), np.maximum(abs(delta), 1e-5)
    ).min(axis=2)
    result = x + delta * np.minimum(limit, 0.5)[:, :, None]
    return Image.fromarray(np.rint(result).clip(0, 255).astype(np.uint8))


def scores(views):
    """One common support for all four distances. Do not drop a difficult view."""
    reference = views[0]
    ratio = reference.width / reference.height
    size = tuple(round(384 * d / max(reference.size)) for d in reference.size)
    if (
        len(views) != len(VIEWS)
        or min(size) < 32
        or any(abs(im.width / im.height / ratio - 1) > 0.015 for im in views)
    ):
        return {"aligned": False}
    planes = [color._lab(im.resize(size, Image.Resampling.BOX)) for im in views]
    if not (method := color.registration(planes)):
        return {"aligned": False}
    mask = np.logical_and.reduce([(p[..., 0] > 12) & (p[..., 0] < 92) for p in planes])
    result = {
        "aligned": True,
        "registration": method,
        "percent": round(100 * float(mask.mean()), 2),
    }
    if mask.mean() >= 0.25:
        result["ab"] = {
            name: round(value, 2)
            for name, value in zip(VIEWS[1:], color._distance(planes, mask))
        }
    return result


def compare(engine, fid, *, inspect=None):
    frame = engine.get_frame(fid)
    pred = deepcopy(engine.prediction(fid))
    path = Path(frame["path"])
    if (
        path.suffix.lower() != ".arw"
        or frame["iso"] != 80
        or frame.get("inbound_json")
        or frame.get("blink_patch")
        or frame.get("preview_only")
        or not pred
        or pred["model_version"] != "lgbm-personal-catalog-1.227.0"
        or pred["preset"] != "ey@1.0.0"
        or pred["sliders"][0].get(sony_white.KEY)
    ):
        raise ValueError("Expected an isolated unstamped ISO 80 starter edit")
    stamp = adobe.revision(path)
    tags = raw_decode.read_exif(path)
    camera, iso, _, _ = sony_iso_proof.settings(tags)
    if camera != frame["camera"] or iso != 80:
        raise ValueError("Inconsistent metadata")
    rows = {r["name"]: r for r in pred["sliders"]}
    with rawpy.RawPy() as raw:
        raw.open_file(str(path))
        matrix = raw_decode.camera_to_srgb_matrix(raw.rgb_xyz_matrix)
        measured = raw_decode._as_shot_wb_gains(raw.camera_whitebalance)
    transform = sensor_matrix(
        tags, matrix, measured, rows["Temperature"]["value"], rows["Tint"]["value"]
    )

    def plan():
        return engine.write_xmp(
            frame["shoot_id"], delivery_frame=engine.get_frame(fid)
        )["text"]

    packet = plan()
    # Mutate only a fresh prediction returned by Engine, never persist it.
    ev = rows["Exposure2012"]["value"]
    if not -4 <= ev <= 5:
        raise ValueError("Exposure trial would clamp")
    current, exposure = [
        studio_detail.oriented(
            engine.adjustment_proof(fid, "Exposure2012", ev - n, studio_sample=True)
        )
        for n in (0, 1)
    ]
    rows["Exposure2012"]["value"] = ev - 1
    rows["Temperature"]["value"] = frame["as_shot_temp"]
    rows["Tint"]["value"] = frame["as_shot_tint"]
    linear = cv2.transform(engine.edit_linear(frame), transform)
    image = apply_geometry(engine._develop_review(frame, pred, linear), pred["crop"])
    graded = engine._grade(frame, image)
    with BytesIO() as out:
        encode_jpeg(
            graded,
            out,
            quality=_review_quality(frame, graded) if graded is image else 95,
        )
        sensor = studio_detail.oriented(out.getvalue())
    blend = mix(exposure, sensor)
    reference = adobe.render_one(path, stamp, packet)
    views = (reference, current, exposure, sensor, blend)
    result = scores(views)
    if adobe.revision(path) != stamp or plan() != packet:
        raise ValueError("Source or edit changed")
    if inspect:
        inspect(dict(zip(VIEWS, views)))
    return result
