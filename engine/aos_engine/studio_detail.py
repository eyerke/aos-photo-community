"""Read a chosen rectangle on an upright preview. Suggestions never become edit masks."""

import base64
import json
import math
from hashlib import sha256
from io import BytesIO

from PIL import Image, ImageChops, ImageOps

from . import studio_find, studio_story
from .studio_edits import fingerprint

TRIALS = {
    "high": ("Highlights2012", (-15, -30)),
    "low": ("Shadows2012", (15, 30)),
}


def oriented(raw):
    with Image.open(BytesIO(raw)) as image:
        return ImageOps.exif_transpose(image).convert("RGB")


def cut(image, area):
    """The client measures from the oriented top left, before any display scaling."""
    if (
        not isinstance(area, dict)
        or set(area) != {"left", "top", "right", "bottom"}
        or any(type(x) not in (int, float) or not 0 <= x <= 1 for x in area.values())
    ):
        raise ValueError("Select a rectangle inside the photo.")
    w, h = image.size
    box = (
        math.floor(w * area["left"]),
        math.floor(h * area["top"]),
        math.ceil(w * area["right"]),
        math.ceil(h * area["bottom"]),
    )
    if box[2] - box[0] < 8 or box[3] - box[1] < 8:
        raise ValueError("Select a slightly larger area to measure.")
    return image.crop(box)


def photo(image, edge):
    small = image.copy()
    small.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    small.info.clear()
    out = BytesIO()
    small.save(out, "JPEG", quality=92)
    return base64.b64encode(out.getvalue()).decode()


def display(sample):
    """Paint exactly the pixels counted in RGB low and high. Do not threshold a thumbnail."""
    red, green, blue = sample.split()
    above = ImageChops.darker(red, ImageChops.darker(green, blue))
    below = ImageChops.lighter(red, ImageChops.lighter(green, blue))

    def mask(values, high):
        alpha = values.point(
            [192 if (n >= 252 if high else n <= 3) else 0 for n in range(256)]
        )
        alpha.thumbnail((480, 480), Image.Resampling.BOX)
        stream = BytesIO()
        overlay = Image.new(
            "RGBA", alpha.size, (255, 87, 54) if high else (36, 160, 255)
        )
        overlay.putalpha(alpha)
        overlay.save(stream, "PNG")
        return base64.b64encode(stream.getvalue()).decode()

    reading = measure(sample)
    low, high = reading["meter"]["RGB"]
    return dict(
        reading,
        image=photo(sample, 480),
        high=mask(above, True) if high else None,
        low=mask(below, False) if low else None,
    )


def measure(image):
    data = studio_find.meter(image)
    return {"pixels": data["pixels"], "meter": studio_find.limits(data)}


def story_image(engine, sid, fid, key=None):
    """Never substitute a camera or catalog preview for a saved story edition."""
    state = studio_story.read(engine, sid)
    if fid not in state.get("selected", []):
        raise ValueError("Choose a photo in the current story.")
    saved = next((r.get("proof") for r in state["candidates"] if r["id"] == fid), None)
    if not saved or (key is not None and key != saved):
        raise ValueError("Reopen this photo in the current story.")
    return studio_story.proof(engine, sid, fid, saved)


def aligned(original, candidate):
    # Allow one pixel of rounding from separately sized previews.
    w, h = original.size
    a, b = candidate.size
    if abs(w * b - h * a) > max(w, h, a, b) * 2:
        raise ValueError("These previews have different framing. Reopen the photo.")


def pixel_change(before, after):
    """Measure rendered differences without resampling or claiming perceptual quality."""
    if before.size != after.size:
        return None
    diff = ImageChops.difference(before, after)
    r, g, b = diff.split()
    peak = ImageChops.lighter(ImageChops.lighter(r, g), b)
    pixels = diff.width * diff.height
    total = sum((i % 256) * n for i, n in enumerate(diff.histogram()))
    return {
        "meanAbsoluteRGB": round(total / (3 * pixels), 4),
        "percentChangedBy4": round(100 * sum(peak.histogram()[4:]) / pixels, 5),
    }


def versions(changes, sid, fid, recipes, base):
    """Each variant starts from the same recipe. A dry run does not issue an approval."""
    out = {"current": base}
    effective = {}
    for key, recipe in recipes.items():
        result = changes.preview(
            sid, {"frame": fid, "scope": "frame", "changes": recipe}, dry=True
        )
        out[key] = base64.b64decode(result["proof"])
        effective[key] = result["effective"]
    return out, effective


def read(changes, sid, body):
    from . import studio_sight

    e = changes.e
    fid = body["frame"]
    action = body["action"]
    token = body.get("token")
    story = body.get("storyProof")
    if action not in (
        "open",
        "locate",
        "measure",
        "compare",
        "recover",
        "review",
    ) or not isinstance(fid, str):
        raise ValueError("Reopen the photo.")
    if token is not None and (not isinstance(token, str) or not token):
        raise ValueError("Reopen the proposed edit.")
    if story is not None and (not isinstance(story, str) or token is not None):
        raise ValueError("Choose one preview to check.")
    if not e._preview_lock.acquire(blocking=False):
        raise ValueError("Preview busy. Try again in a moment.")
    try:
        frame = e.get_frame(fid)
        if not frame or frame["shoot_id"] != sid:
            raise ValueError("Choose a photo from this shoot.")
        if "lighting" in body:
            from . import studio_face_light, studio_light_review, studio_sequence

            report, item = studio_sequence.completed(e, sid, body["lighting"])
            if (
                not report.get("mode")
                or item["id"] != fid
                or story is not None
                or token is not None
            ):
                raise ValueError("Choose a face from this lighting check.")
            if "stamp" in item and studio_light_review.receipt(e, sid, item):
                raise ValueError("Return this photo to lighting review first.")
            raw = studio_face_light.snapshot(e, sid, report, item)
            if item["source"] == "story":
                story = sha256(raw).hexdigest()
            source = "Saved story proof" if story else "Current edit"
        elif story is not None:
            raw = story_image(e, sid, fid, story)
            source = "Saved story proof"
        elif token is not None:
            raw = changes.displayed(sid, token, fid)
            source = "Proposed edit"
        else:
            raw = studio_story.paths(e, frame, refresh=action == "open").read_bytes()
            source = "Current edit"
        prediction = e.db.query_one(
            "SELECT * FROM predictions WHERE frame_id=? AND shoot_id=?", (fid, sid)
        )
        if not prediction and story is None:
            source = "Camera preview"
        can_try = bool(
            prediction
            and token is None
            and story is None
            and not frame.get("inbound_json")
            and frame["pick"] != -1
            and not frame.get("misfire")
        )
        identity = [
            sid,
            fid,
            token,
            story,
            fingerprint(prediction) if prediction else None,
            changes._read_grade(sid, fid) if can_try else None,
        ]
        version = sha256(
            json.dumps(identity, sort_keys=True).encode() + raw
        ).hexdigest()
        if action != "open" and version != body.get("version"):
            raise ValueError("The photo changed. Reopen it before comparing.")
        image = oriented(raw)
        if action == "locate":
            return studio_sight.report(image, thumbnails=True)
        if action == "open":
            return {
                "filename": frame["filename"],
                "source": source,
                "version": version,
                "editable": can_try,
                "width": image.width,
                "height": image.height,
                "image": photo(image, 1600),
                **measure(image),
            }
        area = body["area"]
        crop = cut(image, area)
        if action == "measure":
            return display(crop)
        if not can_try:
            raise ValueError("Compare on one editable catalog photo first.")
        if action == "recover":
            from . import studio_highlights

            if body.get("end") != "high":
                raise ValueError("Choose a bright area first.")
            return studio_highlights.compare(changes, sid, fid, area, images=True)
        field, amounts = TRIALS[body["end"]]
        if body.get("control") == "Exposure2012":
            field = "Exposure2012"
            amounts = (-0.1, -0.33) if body["end"] == "high" else (0.1, 0.33)
        elif body.get("control") == "Contrast2012" and body["end"] == "high" and action == "review":
            field, amounts = "Contrast2012", (-10, -20)
        elif body.get("control", field) != field:
            raise ValueError("Choose a supported comparison.")
        if action == "review":
            delta = body["delta"]
            if (
                type(delta) not in (int, float)
                or delta not in amounts
                or not isinstance(body.get("render"), str)
            ):
                raise ValueError("Choose a rendered comparison.")
            return changes.preview(
                sid,
                {"frame": fid, "scope": "frame", "control": field, "delta": delta},
                expected=body["render"],
            )
        data, effective = versions(
            changes, sid, fid, {amount: {field: amount} for amount in amounts}, raw
        )
        options = []
        details = studio_sight.report(image)
        for delta in amounts:
            if any(
                option["effective"] == effective[delta][field] for option in options
            ):
                continue
            variant = oriented(data[delta])
            aligned(image, variant)
            sample = cut(variant, area)
            studio_sight.track(details, image, variant, "trial")
            options.append(
                {
                    "delta": delta,
                    "effective": effective[delta][field],
                    "render": sha256(data[delta]).hexdigest(),
                    "frame": photo(variant, 1600),
                    "whole": measure(variant),
                    "change": pixel_change(crop, sample),
                    "details": [dict(row) for row in details["areas"]],
                    **display(sample),
                }
            )
        return {"control": field, "options": options}
    finally:
        e._preview_lock.release()
