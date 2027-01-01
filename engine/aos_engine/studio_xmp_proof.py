"""One human-requested look at the actual planned handoff. No saved choices."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from . import adobe_develop
from . import studio_balance as balance
from . import studio_camera_raw as adobe
from . import studio_color_proof as color
from . import studio_detail, studio_face_light, studio_proof_regions, studio_story
from . import studio_transfer_light as light

STALE = "The photo or planned XMP changed. Open a new comparison."
LIMIT = 12


@dataclass(frozen=True)
class Reading:
    review: str
    sid: str
    fid: str
    version: str
    plan: str
    expires: float
    values: dict


def _plan(changes, sid, fid):
    engine = changes.e
    frame = engine.get_frame(fid)
    if not frame or frame["shoot_id"] != sid or frame.get("inbound_json"):
        raise ValueError(STALE)
    if frame.get("blink_patch"):
        raise ValueError("Choose a photo without a face swap for an XMP comparison.")
    path = Path(frame["path"])
    stamp = adobe.revision(path)
    # The delivery_frame branch returns the same serialized packet used for
    # handoff, including approved transfers. It never stages or commits it.
    packet = engine.write_xmp(sid, delivery_frame=frame).get("text")
    if not packet:
        raise ValueError(
            "The XMP isn’t ready. Review this photo in Finish in Lightroom."
        )
    key = hashlib.sha256((str(stamp) + "\0" + packet).encode()).hexdigest()
    return path, stamp, packet, key


def _report(current, rendered):
    result = {"adobe": studio_detail.photo(rendered, 1400), "areas": []}
    # Always check framing. Even equal aspect ratios can hide a different crop.
    # Use the same trim rule as the transfer solver. Sub-pixel differences
    # could otherwise produce two different readings for the same face.
    aligned, regions = current, studio_proof_regions.regions(current)
    if (
        abs(current.width / current.height / (rendered.width / rendered.height) - 1)
        > 0.015
    ):
        match = color._common_frame(current, rendered, regions)
        if not match:
            return result
        aligned, regions = match
    size = tuple(max(1, round(384 * d / max(aligned.size))) for d in aligned.size)
    planes = [
        color._lab(im.resize(size, Image.Resampling.BOX)) for im in (aligned, rendered)
    ]
    registration = color.registration(planes)
    if registration is None:
        return result
    shared = np.logical_and.reduce(
        [(p[:, :, 0] > 12) & (p[:, :, 0] < 92) for p in planes]
    )
    if shared.mean() >= 0.25:
        result["_colorGap"] = round(color._distance(planes, shared)[0], 1)
    metrics = light.describe(aligned, rendered, None, ranges=True)
    target = light._luma(light._rgb(aligned, size))
    for name, percent, mask in light._range_support(target, planes):
        distance = color._distance(planes, mask)[0]
        cast = color._direction(*planes, mask)
        if cast:
            metrics["ranges"][name]["relativeCast"] = cast
        metrics["ranges"][name].update(
            colorPercent=percent, colorGap=round(distance, 1)
        )
    if registration == "structure":
        metrics["measurementOnly"] = True
    metrics["trimmed"] = aligned.size != current.size
    metrics["detected"] = len(regions) if regions is not None else None
    metrics["faces"] = []
    for region in (regions or [])[:LIMIT]:
        try:
            before, after = (
                studio_face_light.read(view, region)["median"]
                for view in (aligned, rendered)
            )
        except ValueError:
            continue
        metrics["faces"].append(after - before)
        result["areas"].append(
            {
                "studio": studio_face_light._crop(aligned, region),
                "adobe": studio_face_light._crop(rendered, region),
                "before": before,
                "after": after,
            }
        )
    # Keep ordered regions inside this local review. A second detection
    # with the same count could still point at different people.
    result["_regions"] = regions
    result["light"] = metrics
    return result


def _offer(engine, fid, version, stamp, packet, rendered, result):
    from .studio_color_match import Review

    regions = result.pop("_regions", None)
    reading = result.get("light")
    gap = result.pop("_colorGap", None)
    if (
        not light.possible(reading, gap)
        or reading.get("measurementOnly")
        or reading["detected"] != len(reading["faces"])
        or color.status(engine, fid) != "available"
        or not light.open_controls(engine.prediction(fid))
        or not light.open_packet(packet)
    ):
        return None
    # Retain just the digest of the original Camera Raw render. The solver
    # must reproduce it from the planned packet before attempting a change.
    source = {
        "reason": "planned",
        "_regions": regions,
        "currentLight": reading,
        "currentGap": gap,
        "current": studio_detail.photo(rendered, 1120),
        "allowLight": True,
    }
    candidate = Review(version, stamp, packet, source)
    candidate._light_option(source, "current", "current")
    result["lightKey"] = source["currentLightKey"]
    return candidate


def _match(changes, sid, fid, body):
    if (
        set(body) != {"action", "frame", "version", "key", "confirm"}
        or body["confirm"] is not True
    ):
        raise ValueError("Confirm the brightness comparison in Studio first.")
    with studio_story.LOCK:
        offer = changes.xmp_offer
    version = body["version"]

    def check():
        with studio_story.LOCK:
            if (
                not offer
                or changes.xmp_offer is not offer
                or (offer.sid, offer.fid, offer.review.version) != (sid, fid, version)
                or offer.generation != changes.balance_revision
                or changes.color_choice is offer
            ):
                raise ValueError(STALE)
        return offer.review.verify(changes, sid, fid)

    check()
    captured = []
    trial = offer.review.match_light(fid, body["key"], check, capture=captured.append)
    if trial.get("unavailable"):
        return trial
    _, raw, _, _, _ = check()
    preview = _report(studio_detail.oriented(raw), captured[0])
    preview.pop("_colorGap", None)
    regions = preview.pop("_regions", None)
    old = offer.review.reading["currentLight"]
    new = preview.get("light")
    # A closer overall match must not mask a worse face. Refuse missing
    # areas, changed registration and any increase in a face's median gap.
    if (
        not new
        or new.get("measurementOnly")
        or regions != offer.review.regions
        or new["detected"] != old["detected"]
        or new["trimmed"] != old["trimmed"]
        or new["gap"] >= old["gap"]
        # Keep the same Studio samples. A lower overall median can hide a
        # damaged dress or suit. Allow one code level for quantization.
        or new.get("ranges", {}).keys() != old["ranges"].keys()
        or any(
            new["ranges"][key]["percent"] != prior["percent"]
            or new["ranges"][key]["gap"] > prior["gap"] + 1
            for key, prior in old["ranges"].items()
        )
        or len(new["faces"]) != len(old["faces"])
        or any(abs(b) > abs(a) for a, b in zip(old["faces"], new["faces"]))
    ):
        return {
            "frame": fid,
            "unavailable": "The new curve didn’t preserve the match across this photo. Your XMP is unchanged.",
        }
    check()
    with studio_story.LOCK:
        if (
            offer is not changes.xmp_offer
            or offer.generation != changes.balance_revision
        ):
            raise ValueError(STALE)
        changes.color_choice = offer
    return {
        **preview,
        "frame": fid,
        **{
            k: trial[k] for k in ("ticket", "mix", "curve", "colorBefore", "colorAfter")
        },
    }


def request(changes, sid, body):
    fid = body["frame"]
    if body["action"] == "matchXmpLight":
        return _match(changes, sid, fid, body)
    if body["action"] == "openXmp" and set(body) == {"action", "frame"}:
        source = balance.source(changes, sid, fid, 1400)
        plan = _plan(changes, sid, fid)[3]
        display = adobe_develop.preview(changes.e, fid)
        if display:
            data = Path(display).read_bytes()
            source["image"] = studio_detail.photo(studio_detail.oriented(data), 1400)
            plan = hashlib.sha256(plan.encode() + data).hexdigest()
        return {**source, "plan": plan}

    review = body.get("review")
    if (
        body["action"] != "compareXmp"
        or set(body) - {"review"} != {"action", "frame", "version", "plan", "confirm"}
        or body["confirm"] is not True
        or ("review" in body and (not isinstance(review, str) or len(review) != 20))
    ):
        raise ValueError("Confirm the XMP comparison in Studio first.")
    with studio_story.LOCK:
        changes.xmp_generation += 1
        generation = changes.xmp_generation
        changes.xmp_comparison = None
        if changes.color_choice is changes.xmp_offer:
            changes.color_choice = None
        changes.xmp_offer = None
        revision = changes.balance_revision
    snapshot = balance._snapshot(changes, sid, fid)
    _, raw, version = snapshot
    if version != body["version"]:
        raise ValueError(STALE)
    path, stamp, packet, plan = _plan(changes, sid, fid)
    display = adobe_develop.preview(changes.e, fid, cached_only=True)
    if plan != body["plan"] and display:
        raw = Path(display).read_bytes()
        if hashlib.sha256(plan.encode() + raw).hexdigest() != body["plan"]:
            raise ValueError(STALE)
    elif plan != body["plan"]:
        raise ValueError(STALE)
    rendered = adobe.render_one(path, stamp, packet)
    result = _report(studio_detail.oriented(raw), rendered)
    candidate = _offer(changes.e, fid, version, stamp, packet, rendered, result)
    if (
        balance._snapshot(changes, sid, fid) != snapshot
        or _plan(changes, sid, fid)[3] != plan
    ):
        raise ValueError(STALE)
    with studio_story.LOCK:
        if generation != changes.xmp_generation:
            raise ValueError(STALE)
        if candidate and revision == changes.balance_revision:
            changes.xmp_offer = color._Active(revision, sid, fid, None, candidate)
        else:
            result.pop("lightKey", None)
        if review:
            changes.xmp_comparison = Reading(
                review,
                sid,
                fid,
                version,
                plan,
                time.monotonic() + 600,
                result.get("light", {}),
            )
    return result


def shared_reading(changes, review, sid, fid, version):
    with studio_story.LOCK:
        item = changes.xmp_comparison
        if not item or (item.review, item.sid, item.fid, item.version) != (
            review,
            sid,
            fid,
            version,
        ):
            return None
    try:
        if _plan(changes, sid, fid)[3] != item.plan:
            return None
    except (KeyError, OSError, ValueError):
        return None
    with studio_story.LOCK:
        if item is not changes.xmp_comparison or time.monotonic() >= item.expires:
            return None
        return {
            "aligned": bool(item.values),
            **item.values,
            "note": "Planned XMP in Camera Raw minus Studio, 0–255. Positive is brighter. "
            "Ranges use Studio luma below 64, 64 to below 192, and 192 or above. "
            "Percent is frame coverage. Shift is median signed change, gap is median "
            "absolute change. colorGap is median Lab a/b distance on common detail "
            "(colorPercent of the frame), independent of the luma score. "
            "relativeCast names a consistent shift of Adobe relative to Studio in "
            "that range. Missing direction is inconclusive. "
            "When measurementOnly is true, structure agreed but direct alignment "
            "failed. Inspect visually before judging. No brightness match is available. "
            "Sparse ranges omitted. These are preview measurements, "
            "not exposure stops or evidence of a cause. "
            "Face areas may include false detections. No approval or handoff.",
        }
