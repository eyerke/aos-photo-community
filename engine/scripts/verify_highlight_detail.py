"""Measure preview, full-size and optional Adobe behavior on disposable RAW copies.

Run from engine: python -m scripts.verify_highlight_detail manifest.json [--camera-raw | --compare-inset]
The input is a JSON list of {"raw":"/local/file.ARW","area":{"left":...,
"top":...,"right":...,"bottom":...}}. Output is JSON lines by ordinal.
Camera Raw requires an idle running Photoshop. Never operate on a live catalog.
"""

import argparse
import json
import math
import shutil
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops

from aos_engine import (
    portrait_brush,
    raw_decode,
    studio_camera_raw,
    studio_detail,
    studio_face_fill,
    studio_highlights,
    studio_sight,
)
from aos_engine import studio_fabric as fabric
from aos_engine.service import Engine
from aos_engine.studio_edits import Changes
from aos_engine.training_edits import local_file


def outside(pair, area):
    """Channel maxima and changed pixel count outside the exact confirmed patch."""
    a, b = pair
    diff = ImageChops.difference(a, b)
    diff.paste(
        (0, 0, 0),
        (
            math.floor(area["left"] * a.width),
            math.floor(area["top"] * a.height),
            math.ceil(area["right"] * a.width),
            math.ceil(area["bottom"] * a.height),
        ),
    )
    r, g, b = diff.split()
    counts = ImageChops.lighter(ImageChops.lighter(r, g), b).histogram()
    return {"max": max(i for i, c in enumerate(counts) if c), "over3": sum(counts[4:])}


def measure(pair, area, faces, size):
    first, second = pair
    if (
        first.size != second.size
        or abs(first.width * size[1] / (first.height * size[0]) - 1) > 0.01
    ):
        raise ValueError("Mismatched proof geometry")

    def score(a, b):
        return {
            "before": studio_highlights._reading(studio_detail.cut(a, area)),
            **fabric._assess(a, b, area, faces),
        }

    return {
        "size": first.size,
        "outside": outside(pair, area),
        "atPixels": score(first, second),
        "atPreview": score(*(im.resize(size, Image.Resampling.LANCZOS) for im in pair)),
    }


def full(e, frame, pred, pos, stops, area):
    linear = raw_decode.normalize_raf(
        raw_decode.render_full(Path(frame["path"])), frame.get("raf_ev")
    )
    crop = pred.get("crop") or {}
    current = fabric._render(e, frame, pred, linear, crop)
    trial = fabric._render(
        e, frame, pred, fabric._linear_brush(linear, pos, stops), crop
    )
    return current, fabric._confine(current, trial, area)


def inset(frame, crop, size, area):
    """Inscribe a grid of small soft dabs, mapped back to upright sensor space."""
    studio_detail.cut(Image.new("L", size), area)
    studio_face_fill._placement(frame, crop, size, area)
    width, height = frame["width"], frame["height"]
    scale = min(1, 1536 / max(width, height))
    w, h = round(width * scale), round(height * scale)
    y, x = np.ogrid[:h, :w]
    coords = np.ones((h, w, 3), np.float32)
    coords[:, :, 0] = (x + 0.5) / w
    coords[:, :, 1] = (y + 0.5) / h
    mapped = fabric.geometry.apply_geometry(coords, crop)
    mh, mw = mapped.shape[:2]
    left, top = mw * area["left"], mh * area["top"]
    right, bottom = mw * area["right"], mh * area["bottom"]
    radius = min(right - left, bottom - top) * 0.135
    margin = radius * 1.15 + 2
    if radius < 0.002 * max(w, h) or min(right - left, bottom - top) <= margin * 2:
        raise ValueError("Choose a larger bright area.")

    def axis(lo, hi):
        span = hi - lo - 2 * margin
        count = 1 + math.ceil(span / (radius * 0.65))
        return np.linspace(lo + margin, hi - margin, count).astype(int)

    xs, ys = axis(left, right), axis(top, bottom)
    if len(xs) * len(ys) > 2500:
        raise ValueError("The marked area is too narrow.")
    samples = mapped[np.ix_(ys, xs)].reshape(-1, 3)
    if not np.isfinite(samples).all() or np.any(samples[:, 2] < 0.999):
        raise ValueError("The region extends beyond the original.")
    return {
        "points": samples[:, :2].astype(float).round(8).tolist(),
        "radius": round(radius / max(w, h), 8),
    }


def adobe(raw, packet, orientation, pos, stops):
    # Only the private scratch RAW, without an adjacent XMP, reaches the bridge.
    mask = ("Clothing", pos["points"], pos["radius"], stops)
    updated = portrait_brush.write(packet, [mask], orientation)
    decoded = portrait_brush.read(updated, orientation)
    if (
        len(decoded) != 1
        or decoded[0][0] != "Clothing"
        or decoded[0][3] != stops
        or abs(decoded[0][2] - pos["radius"]) > 1e-8
        or len(decoded[0][1]) != len(pos["points"])
        or not np.allclose(decoded[0][1], pos["points"], atol=1e-8, rtol=0)
    ):
        raise ValueError("Brush round-trip failed")
    return studio_camera_raw.render(
        raw, studio_camera_raw.revision(raw), packet, updated
    )


def paired(raw, text, frame, crop, size, area, faces, pos, stops):
    """Same source, recipe and exposure, only brush coverage may differ."""
    base, original = adobe(raw, text, frame["orientation"], pos, stops)
    alternate = inset(frame, crop, size, area)
    repeat, trial = adobe(raw, text, frame["orientation"], alternate, stops)
    if base.size != repeat.size or ImageChops.difference(base, repeat).getbbox():
        raise ValueError("Camera Raw baseline changed between brush comparisons.")
    return {
        "cameraRaw1600": measure((base, original), area, faces, size),
        "inset1600": measure((repeat, trial), area, faces, size),
        "insetDabs": len(alternate["points"]),
    }


def study(e, sid, fid, area, use_adobe, compare_inset=False):
    changes = Changes(e, None)
    frame, _, _ = studio_face_fill._source(changes, sid, fid)
    pred = e.prediction(fid)
    report = fabric.compare(changes, sid, fid, area, check=lambda: None)
    if report.get("hold"):
        return {"preview": report}
    stops = report["selectedStops"]
    current = fabric._render(
        e, frame, pred, e._linear(frame, cache_only=True), pred.get("crop") or {}
    )
    pos = studio_face_fill._placement(frame, pred.get("crop") or {}, current.size, area)
    located = studio_sight.report(current)
    faces = [item["area"] for item in located["areas"] if item["kind"] == "face"]
    if "faces" in located["unavailable"] or len(faces) != report["faces"]:
        raise ValueError("Unstable face evidence")
    start = time.monotonic()

    def assess(pair):
        return measure(pair, area, faces, current.size)

    result = {"preview": report, "full": assess(full(e, frame, pred, pos, stops, area))}
    result["fullSeconds"] = round(time.monotonic() - start, 3)
    if use_adobe or compare_inset:
        start = time.monotonic()
        packet = e.write_xmp(sid, beside=False, frame_ids={fid})
        if len(packet["files"]) != 1:
            raise ValueError("Could not stage an isolated XMP")
        text = Path(packet["files"][0]).read_text()
        if compare_inset:
            result.update(
                paired(
                    Path(frame["path"]),
                    text,
                    frame,
                    pred.get("crop") or {},
                    current.size,
                    area,
                    faces,
                    pos,
                    stops,
                )
            )
        else:
            result["cameraRaw1600"] = assess(
                adobe(Path(frame["path"]), text, frame["orientation"], pos, stops)
            )
        result["adobeSeconds"] = round(time.monotonic() - start, 3)
    return result


def prepare(items, folder):
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        raise ValueError("Choose 1–20 local RAWs")
    records = {}
    for i, item in enumerate(items, 1):
        raw = Path(item["raw"])
        if (
            raw.suffix.lower() not in raw_decode.RAW_SUFFIXES - {".dng"}
            or not local_file(raw)
            or not 0 < raw.stat().st_size <= 1024**3
        ):
            raise ValueError(f"Check local RAW {i}")
        if item.get("contextOnly") is True:
            if "area" in item:
                raise ValueError("Context photos cannot have a test area.")
            area = None
        else:
            area = item["area"]
            studio_detail.cut(Image.new("L", (1024, 1024)), area)
        target = folder / f"{i:02d}{raw.suffix.upper()}"
        with raw.open("rb") as source, target.open("xb") as dest:
            shutil.copyfileobj(source, dest)
        records[target.name] = (i, area)
    if not any(area for _, area in records.values()):
        raise ValueError("Provide at least one measured photo.")
    return records


def run(items, camera_raw, compare_inset=False):
    with tempfile.TemporaryDirectory(prefix="studio-detail-") as root:
        base = Path(root)
        folder = base / "samples"
        folder.mkdir()
        records = prepare(items, folder)
        e = Engine(base / "catalog")
        j = e.create_job("import")["id"]
        result = e.import_folder(str(folder), "Check", j)
        e.finish_job(j, result)
        sid = result["shoot_id"]
        frames = e.list_frames(sid)
        if {f["filename"] for f in frames} != set(records) or len(frames) != len(
            records
        ):
            raise ValueError("Incomplete or duplicate RAWs")
        j = e.create_job("edit", sid)["id"]
        e.finish_job(j, e.edit(sid, "ey", None, j))
        for f in frames:
            ordinal, area = records[f["filename"]]
            result = (
                {"contextOnly": True}
                if area is None
                else study(e, sid, f["id"], area, camera_raw, compare_inset)
            )
            print(
                json.dumps({"sample": ordinal, **result}, allow_nan=False), flush=True
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--camera-raw", action="store_true")
    options.add_argument(
        "--compare-inset",
        action="store_true",
        help="Render two Camera Raw pairs per eligible sample and require identical baseline pixels.",
    )
    args = parser.parse_args()
    run(json.loads(args.manifest.read_text()), args.camera_raw, args.compare_inset)
