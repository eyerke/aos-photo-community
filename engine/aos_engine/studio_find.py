"""Find visual evidence on local, rendered previews without exporting a photograph."""

import re
from bisect import bisect_left, bisect_right
from datetime import UTC, datetime

import numpy as np
from PIL import Image, ImageChops

from . import studio_story as story

VISUAL = {
    r"flowers?|bouquets?|floral": {
        "flower",
        "flower_arrangement",
        "bouquet",
        "plant_flower",
    },
    r"church|chapel|cathedral": {
        "church",
        "cathedral",
        "altar",
        "religious_building",
        "chapel",
    },
    r"ceremony|vows": {"ceremony"},
    r"cake|dessert": {"cake", "dessert", "baked_goods"},
    r"danc(?:e|ing)|party": {"dancing", "dance", "party", "celebration"},
    r"musicians?|band|music": {
        "guitar",
        "music",
        "musical_instrument",
        "musician",
        "band",
        "performance",
    },
    r"outdoors?|outside": {"outdoor", "outdoors", "sky", "landscape"},
    r"indoors?|inside": {"indoor", "interior_room", "indoors"},
    r"groups?|famil(?:y|ies)": {"together"},
    r"portraits?": {"portraits"},
    r"details?": {"details"},
    r"setting|venue|landscapes?": {"setting", "landscape", "architecture"},
    r"moments?": {"moments"},
}


def meter(image):
    """Measure the rendered pixels before any resizing can erase small highlights."""
    rgb = image.convert("RGB")
    pixels = rgb.width * rgb.height
    r, g, b = rgb.split()
    light = rgb.convert("L").histogram()
    channels = np.array(rgb.histogram()).reshape(3, 256)

    def edge(count):
        return round(100 * int(count) / pixels, 5)

    def graph(rows):
        # Square-root heights keep small peaks legible. Percentages use raw counts.
        heights = np.sqrt(np.array(rows).reshape(-1, 64, 4).sum(axis=2))
        return np.round(heights / max(1, heights.max()), 3).tolist()

    def ends(row):
        return [edge(sum(row[:4])), edge(sum(row[-4:]))]

    high = ImageChops.lighter(ImageChops.lighter(r, g), b).histogram()
    low = ImageChops.darker(ImageChops.darker(r, g), b).histogram()
    return {
        "pixels": pixels,
        "channels": graph(channels),
        "light": graph(light)[0],
        "dark": edge(sum(high[:4])),
        "bright": edge(sum(low[-4:])),
        "edges": {
            key: ends(row)
            for key, row in zip(("Red", "Green", "Blue", "Light"), [*channels, light])
        },
    }


def limits(reading):
    """The small, non-identifying subset used for comparisons and external tools."""
    return {
        "RGB": [reading["dark"], reading["bright"]],
        **reading["edges"],
    }


def inspect(engine, sid, fid, *, proposed=None, refresh=True):
    f = engine.get_frame(fid)
    if not f or f["shoot_id"] != sid:
        raise ValueError("Attach a photo from this shoot.")
    from io import BytesIO

    path = (
        story.paths(engine, f, refresh=refresh)
        if proposed is None
        else BytesIO(proposed)
    )
    with Image.open(path) as image:
        measurements = meter(image)
    values = {
        k: f.get(k)
        for k in (
            "filename",
            "camera",
            "lens",
            "iso",
            "aperture",
            "shutter",
            "focal",
            "rating",
            "captured_at",
        )
    }
    return {**values, **measurements}


def find(engine, sid, text, progress, *, grouping=False):
    if not isinstance(text, str) or len(text) > 600:
        raise ValueError("Ask for a photo subject, lens or lighting condition.")
    folder = story.storage(engine, sid)
    words = text.lower()
    reception = bool(re.search(r"\breceptions?\b", words))
    groups = [
        labels
        for pattern, labels in VISUAL.items()
        if re.search(r"\b(?:" + pattern + r")\b", words)
    ]
    focal = re.search(r"\b(\d{1,3})\s?mm\b", words)
    stars = re.search(r"\b([1-5]|five)[ -]?stars?\b", words)
    dark = re.search(r"\b(dark|darkest|shadows|low light|dim)\b", words)
    bright = re.search(r"\b(bright|brightest|clipped|overexposed)\b", words)
    mono = re.search(r"black and white|b&w|monochrome", words)
    if not (reception or groups or focal or stars or dark or bright or mono):
        raise ValueError(
            "Try a specific subject, like flowers, groups, the ceremony or musicians."
        )
    frames = engine.list_frames(sid, include_embeddings=False)
    results = []
    samples = []
    missing = 0
    for i, f in enumerate(frames):
        progress(i, len(frames))
        if f.get("pick") == -1 or f.get("misfire"):
            continue
        eligible = not (
            focal
            and int(focal[1]) != round(f.get("focal") or 0)
            and not re.search(
                r"\b" + focal[1] + r"\s?mm", f.get("lens") or "", re.IGNORECASE
            )
        ) and not (
            stars and (5 if stars[1] == "five" else int(stars[1])) != f.get("rating")
        )
        # The same event should survive an additional star, lens or light filter.
        # A frame outside those filters can establish context, never eligibility.
        if not eligible and not reception:
            continue
        try:
            data = story.cached(folder, story.paths(engine, f))
        except (ValueError, OSError):
            missing += int(eligible)
            continue
        if reception:
            samples.append(
                {"id": f["id"], "time": f.get("captured_at"), "tags": data["tags"]}
            )
            if not eligible:
                continue
        role = story.chapter(data)
        tags = set(data["tags"]) | {role.lower()}
        if any(not (group & tags) for group in groups) or mono and not data["mono"]:
            continue
        if (
            dark
            and data["light"] > 0.34
            or bright
            and data["light"] < 0.68
            and data["high"] < 0.06
        ):
            continue
        score = (
            -data["light"]
            if dark
            else data["high"] + data["light"]
            if bright
            else story.scored(f, data, i)["score"]
        )
        results.append((score, {"id": f["id"], "role": role}))
    if reception:
        scores = {r["id"]: score for score, r in results}
        results = [
            (scores[c["id"]], c)
            for c in reception_candidates(samples)
            if c["id"] in scores
        ]
    if grouping:
        items = [r for _, r in results]
        return {
            "matches": items,
            "total": len(items),
            "seen": len(frames),
            "missing": missing,
        }
    results.sort(key=lambda r: (bool(r[1].get("review")), -r[0]))
    return {
        "matches": [it for _, it in results[:100]],
        "total": len(results),
        "missing": missing,
        "seen": len(frames),
    }


_MUSIC = {
    "party",
    "band",
    "concert",
    "performance",
    "dance",
    "dancing",
    "musician",
    "music",
    "musical_instrument",
    "dj",
    "dance_floor",
    "disco",
}
_DINING = {
    "cake",
    "dessert",
    "wine",
    "cocktail",
    "drink",
    "table",
    "tableware",
    "restaurant",
    "dining",
    "food",
    "banquet",
    "toast",
}
_SACRED = {
    "church",
    "chapel",
    "altar",
    "pew",
    "aisle",
    "religious_building",
    "cathedral",
}
_OUTSIDE = {"outdoor", "outdoors", "sky", "grass", "landscape"}
_ROOM = {
    "indoor",
    "interior_room",
    "microphone",
    "formal_wear",
    "structure",
    "speakers_music",
}
_STAGE_ROOM = {
    "table",
    "restaurant",
    "dining",
    "banquet",
    "toast",
    "tableware",
    "microphone",
    "speakers_music",
}


def _clock(value):
    # Do not let the computer's DST setting or a missing timezone create
    # false proximity. Compare zoned timestamps only with zoned timestamps.
    try:
        instant = datetime.fromisoformat(value)
        aware = instant.tzinfo is not None
        if not aware:
            instant = instant.replace(tzinfo=UTC)
        return aware, instant.timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        return None, None


def reception_candidates(samples):
    """Return chronological evidence for the reviewer. Never write decisions.

    Music clusters work for a full dance floor. A wedding cake and a separate
    performance or dining cue can corroborate each other in a smaller set.
    Neighbors and uncorroborated wedding cakes need a separate opt-in.
    """
    buckets = {
        state: {k: set() for k in ("music", "cake", "room", "table")}
        for state in (True, False)
    }
    facts = []
    for sample in samples:
        tags = set(sample["tags"])
        if tags & _SACRED or {"bench", "arch"} <= tags and "wedding_cake" not in tags:
            continue
        zoned, when = _clock(sample.get("time"))
        cake = (
            "wedding_cake" in tags
            or {"wedding", "cake"} <= tags
            and bool(tags & {"food", "dessert", "baked_goods"})
        )
        music = bool(tags & _MUSIC)
        room = (
            not cake
            and not tags & _OUTSIDE
            and (
                music
                and bool(tags & _STAGE_ROOM)
                or len(tags & _DINING) >= 2
                and bool(
                    tags & {"toast", "dining", "banquet", "restaurant", "tableware"}
                )
            )
        )
        table = "table" in tags and len(tags & _DINING) >= 2
        facts.append((sample["id"], tags, zoned, when, cake, music, room, table))
        if when is not None:
            for key, has in (
                ("cake", cake),
                ("music", music),
                ("room", room),
                ("table", table),
            ):
                if has:
                    buckets[zoned][key].add(when)
    # Duplicate files or multiple photos with the same clock reading cannot
    # manufacture a music cluster. Each lookup is logarithmic.
    timeline = {
        z: {k: sorted(vals) for k, vals in bucket.items()}
        for z, bucket in buckets.items()
    }

    def count(z, when, key, span):
        if when is None:
            return 0
        a = timeline[z][key]
        return bisect_right(a, when + span) - bisect_left(a, when - span)

    rows = []
    for fid, tags, zoned, when, cake, music, room, table in facts:
        cluster = count(zoned, when, "music", 600) >= 3
        cross = (cake and count(zoned, when, "room", 1200)) or (
            room and count(zoned, when, "cake", 1200)
        )
        direct = cluster or bool(cross)
        if cake:
            key, why = "cake", "Wedding cake"
        elif direct and music:
            key, why = "music", "Music or dancing"
        elif direct and ("cake" in tags or len(tags & _DINING) > 1):
            key, why = "dining", "Cake or dining"
        # Suggestions cannot extend the window or corroborate one another.
        # Check only independent visual cues from the original timeline.
        elif table and (
            count(zoned, when, "cake", 600)
            or count(zoned, when, "table", 600) >= 2
            and count(zoned, when, "music", 1200) >= 3
        ):
            key, why, direct = "dining", "Table setting", False
        elif (
            cluster
            and not tags & _OUTSIDE
            and (
                tags & (_DINING | _ROOM)
                or "people" in tags
                and count(zoned, when, "music", 120) >= 2
            )
        ):
            key, why = "nearby", "Around the same time"
            direct = False
        else:
            continue
        rows.append({"id": fid, "role": why, "cue": key, "review": not direct})
    return rows
