"""An optional, measured light and color pass on an editable Adobe packet.

Work only from actual Studio and Camera Raw previews of this frame. No
histogram transplant, global exposure shortcut, or fixed target for a face.
"""

from __future__ import annotations

import hashlib
import json
from xml.etree import ElementTree as ET

import cv2
import numpy as np
from PIL import Image

from . import studio_camera_raw as adobe
from . import studio_detail, studio_face_light, xmp

HUES = {
    "Green": (82, 160),
    "Aqua": (168, 204),
    "Blue": (210, 255),
    "Purple": (258, 278),
}
KNOTS = (0, 32, 64, 96, 128, 160, 192, 224, 255)
LIMITS = (0, 4, 10, 18, 22, 22, 17, 7, 0)
CHANNELS = ("Red", "Green", "Blue")
# Keep black and white anchored. Only the lower tones get a small lift.
SHADOW_POINTS = [
    "0, 0",
    "16, 20",
    "32, 36",
    "64, 66",
    "96, 96",
    "128, 128",
    "192, 192",
    "255, 255",
]
UNCHANGED = "The current settings already match closely, or there isn’t enough consistent light to adjust."
PROTECTED = (
    "Keep your existing tone and color settings. This comparison can’t replace them."
)
STALE = "The Lightroom preview changed. Compare this photo again."


def _hash(data):
    return hashlib.sha256(data.encode()).hexdigest()


def _manual(row):
    return (
        row.get("locked")
        or row.get("override") is not None
        or str(row.get("source", "")).startswith("manual")
    )


def open_controls(pred):
    return not any(
        _manual(row) or row.get("native_finish") for row in pred.get("sliders", [])
    )


def open_packet(text):
    desc = xmp._description(ET.fromstring(text))
    if desc.get(xmp._q("crs", "ToneCurveName2012")) not in (None, "Linear"):
        return False
    if any(xmp._q("crs", key) in desc.attrib for key in xmp.TONE_CURVES):
        return False
    return all(
        points == ["0, 0", "255, 255"]
        for points in xmp.parse_tone_curves(text, strict=True).values()
    )


def _baseline(text, wb):
    from . import studio_color_proof as color

    if wb == "current":
        return text
    return color.packet(text, None if wb == "asShot" else wb)


def valid_baseline(data):
    from . import studio_color_proof as color

    wb = data["wb"]
    return (
        wb in ("current", "asShot")
        or (isinstance(wb, list) and len(wb) == 2 and color._valid_match(*wb))
    ) and all(
        isinstance(data[k], str) and len(data[k]) == 64 for k in ("base", "source")
    )


def _valid(data):
    if not isinstance(data, dict) or set(data) - {"shadow"} != {
        "wb",
        "curve",
        "mix",
        "base",
        "source",
    }:
        return False
    curve, mix = data["curve"], data["mix"]
    if (
        not isinstance(curve, list)
        or len(curve) != len(KNOTS)
        or not all(
            type(v) is int and abs(v) <= limit for v, limit in zip(curve, LIMITS)
        )
    ):
        return False
    if min(np.diff(np.add(KNOTS, curve))) < 14:
        return False
    if "shadow" in data and (
        data["shadow"] not in CHANNELS
        or not isinstance(data["wb"], list)
        or mix is not None
        or max(map(abs, curve)) < 4
    ):
        return False
    if mix is not None and not (
        isinstance(mix, list)
        and len(mix) == 3
        and isinstance(mix[0], str)
        and mix[0] in HUES
        and type(mix[1]) is int
        and abs(mix[1]) <= 22
        and type(mix[2]) is int
        and abs(mix[2]) <= 34
    ):
        return False
    return valid_baseline(data)


def binding(fid, pred, data, *, portrait=False):
    from . import studio_transfer_faces as faces
    from .studio_color_proof import KEY

    if not open_controls(pred) or not (faces.valid(data) if portrait else _valid(data)):
        return None
    other = {k: v for k, v in (pred.get("local") or {}).items() if k != KEY}
    return _hash(
        json.dumps(
            [
                fid,
                pred.get("prediction_id"),
                pred.get("intensity") if pred.get("intensity") is not None else 1.0,
                pred["sliders"],
                pred.get("crop_json"),
                other,
                data,
            ],
            sort_keys=True,
        )
    )


def _signature(text):
    # Ignore ratings, labels and keyword changes. Include all develop settings,
    # masks, profile, orientation and geometry, independent of attribute order.
    desc = xmp._description(ET.fromstring(text))
    prefix = "{" + xmp.NAMESPACES["crs"] + "}"

    def serial(node):
        return (
            node.tag,
            sorted(node.attrib.items()),
            (node.text or "").strip(),
            [serial(n) for n in node],
        )

    attrs = sorted(
        (k, v)
        for k, v in desc.attrib.items()
        if k.startswith(prefix) or k == xmp._q("tiff", "Orientation")
    )
    return _hash(
        json.dumps([attrs, [serial(n) for n in desc if n.tag.startswith(prefix)]])
    )


MARKER = xmp._q("aos", "StudioLightMatch")


def _replace_curve(desc, key, points):
    # Preserve the order of pre-existing linear curves for the base signature.
    previous = desc.find(xmp._q("crs", key))
    index = list(desc).index(previous) if previous is not None else None
    xmp._set_curve(desc, key, points)
    if index is not None:
        new = desc[-1]
        desc.remove(new)
        desc.insert(index, new)


def refresh_draft(engine, fid, path, data, original):
    root = ET.fromstring(original)
    desc = xmp._description(root)
    if MARKER not in desc.attrib:
        return original
    if not engine.db.query_one(
        "SELECT 1 FROM staged_packets WHERE frame_id=? AND destination=? AND digest=?",
        (fid, str(path), hashlib.sha256(data).hexdigest()),
    ):
        raise ValueError("The staged light match changed.")
    # Remove only adjustments added to our own otherwise unmodified draft.
    prior = json.loads(desc.attrib.pop(MARKER))
    allowed = {
        prefix + k for k in HUES for prefix in ("HueAdjustment", "SaturationAdjustment")
    }
    for key, value in prior.items():
        if key in xmp.TONE_CURVES and type(value) is bool:
            node = desc.find(xmp._q("crs", key))
            if node is None:
                raise ValueError(PROTECTED)
            if value:
                _replace_curve(desc, key, ["0, 0", "255, 255"])
            else:
                desc.remove(node)
        elif (key in allowed and value in (None, "0", "+0")) or (
            key == "ToneCurveName2012" and value in (None, "Linear")
        ):
            if value is None:
                xmp._del_attr(desc, "crs", key)
            else:
                xmp._set_attr(desc, "crs", key, value)
        else:
            raise ValueError(PROTECTED)
    return xmp._serialize(root)


def packet(text, data):
    if not _valid(data) or data["base"] != _signature(text) or not open_packet(text):
        raise ValueError(STALE)
    root = ET.fromstring(_baseline(text, data["wb"]))
    desc = xmp._description(root)
    prior = {}
    if MARKER in desc.attrib:
        raise ValueError(STALE)
    if any(data["curve"]):
        prior["ToneCurveName2012"] = desc.get(xmp._q("crs", "ToneCurveName2012"))
        prior["ToneCurvePV2012"] = (
            desc.find(xmp._q("crs", "ToneCurvePV2012")) is not None
        )
        xmp._set_attr(desc, "crs", "ToneCurveName2012", "Custom")
        _replace_curve(
            desc,
            "ToneCurvePV2012",
            [f"{x}, {x + d}" for x, d in zip(KNOTS, data["curve"])],
        )
    if "shadow" in data:
        # Camera Raw can ignore an isolated channel. Include all three and
        # leave both unaffected channels linear. open_packet rejects edits.
        for channel in CHANNELS:
            key = "ToneCurvePV2012" + channel
            prior[key] = desc.find(xmp._q("crs", key)) is not None
            points = (
                SHADOW_POINTS if data["shadow"] == channel else ["0, 0", "255, 255"]
            )
            _replace_curve(desc, key, points)
    if data["mix"]:
        name, hue, sat = data["mix"]
        for prefix, value in (("HueAdjustment", hue), ("SaturationAdjustment", sat)):
            if not value:
                continue
            key = prefix + name
            tag = xmp._q("crs", key)
            if desc.find(tag) is not None or desc.get(tag) not in (None, "0", "+0"):
                raise ValueError(PROTECTED)
            prior[key] = desc.get(tag)
            xmp._set_attr(desc, "crs", key, f"{value:+d}")
    desc.set(MARKER, json.dumps(prior, sort_keys=True))
    return xmp._serialize(root)


def _rgb(im, size):
    return np.asarray(im.resize(size, Image.Resampling.BOX), np.float32)


def _luma(rgb):
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)


def _bands(target):
    # Freeze membership on Studio pixels. Re-binning on the candidate would
    # let a lifted shadow disappear from its own before/after comparison.
    return (
        ("shadows", target < 64),
        ("midtones", (target >= 64) & (target < 192)),
        ("highlights", target >= 192),
    )


def _range_support(target, planes):
    # Only compare pixels with detail in *every* view. Pairwise masks can
    # reward a trial for moving a difficult color out of the usable range.
    shared = np.logical_and.reduce(
        [(p[..., 0] > 12) & (p[..., 0] < 92) for p in planes]
    )
    if shared.mean() < 0.25:
        return
    for name, band in _bands(target):
        mask = shared & band
        count = int(mask.sum())
        if count >= 64 and count * 100 >= target.size:
            yield name, round(100 * count / target.size, 2), mask


def _range_chroma(target, planes):
    from . import studio_color_proof as color

    for name, percent, mask in _range_support(target, planes):
        yield name, percent, color._distance(planes, mask)


def _protect_range_color(target, planes):
    for _, _, (before, after) in _range_chroma(target, planes):
        if after > before + 1:
            raise adobe.NoMatch(
                "The brightness adjustment moved some tones further from Studio’s color."
            )


def _tone_ranges(target, delta):
    result = {}
    for name, mask in _bands(target):
        count = int(mask.sum())
        if count < 64 or count * 100 < target.size:
            continue
        values = delta[mask]
        result[name] = {
            "percent": round(100 * count / target.size, 2),
            "shift": round(float(np.median(values)), 1),
            "gap": round(float(np.median(abs(values))), 1),
        }
    return result


def describe(reference, candidate, faces, *, ranges=False):
    """Report signed changes from Studio, in 8-bit luma levels."""
    size = tuple(max(1, round(384 * d / max(reference.size))) for d in reference.size)
    target, view = [_luma(_rgb(im, size)) for im in (reference, candidate)]
    delta = view - target
    result = {
        "gap": round(float(np.median(abs(delta))), 1),
        "shift": round(float(np.median(delta)), 1),
    }
    if ranges:
        result["ranges"] = _tone_ranges(target, delta)
    if faces is not None:
        try:
            result["faces"] = [
                studio_face_light.read(candidate, area)["median"]
                - studio_face_light.read(reference, area)["median"]
                for area in faces
            ]
        except ValueError:
            pass
    return result


def possible(light, gap):
    return bool(
        light
        and "faces" in light
        and gap is not None
        and gap <= 12
        and light["gap"] >= 7
    )


def _curve(source, target, face_rows, factor):
    # Infer output displacement in seven overlapping luminance bands.
    # Taper the ends, leave unsupported bands alone and prevent reversals.
    offsets = []
    for x, limit in zip(KNOTS, LIMITS):
        mask = abs(source - x) < 19
        shift = 0.0
        if limit and mask.mean() >= 0.012:
            delta = (target - source)[mask]
            median = float(np.median(delta))
            if np.mean(delta * np.sign(median) > 2) >= 0.62:
                shift = 0.72 * median
            for before, goal in face_rows:
                if abs(x - before["median"]) <= 22:
                    needed = goal["median"] - before["median"]
                    cap = max(3, abs(needed) * 0.65)
                    shift = np.clip(shift, -cap, cap)
                    if shift * needed < 0 and abs(needed) > 4:
                        shift = 0.0
        d = round(float(np.clip(shift, -limit, limit)) * factor)
        if offsets:
            d = max(d, offsets[-1] - 17)
            d = min(d, offsets[-1] + 19)
        offsets.append(d)
    return offsets


def _mix(views, lab):
    """Restrict to one coherent cool-color discrepancy. Leave warm hues alone."""
    reference, base = [cv2.cvtColor(v / 255, cv2.COLOR_RGB2HSV) for v in views]
    selected = None
    for name, (left, right) in HUES.items():
        mask = (
            (base[:, :, 0] >= left)
            & (base[:, :, 0] < right)
            & (base[:, :, 1] > 0.22)
            & (base[:, :, 2] > 0.14)
            & (reference[:, :, 2] > 0.07)
            & (reference[:, :, 1] > 0.15)
        )
        if mask.mean() < 0.025:
            continue
        hue = (reference[mask, 0] - base[mask, 0] + 180) % 360 - 180
        sat = reference[mask, 1] - base[mask, 1]
        if (abs(hue) < 30).mean() < 0.80:
            continue
        distance = float(np.median(np.linalg.norm((lab[0] - lab[1])[mask, 1:], axis=1)))
        if distance < 8:
            continue

        def move(delta, threshold, scale, limit):
            m = float(np.median(delta))
            if (
                abs(m) < threshold
                or (delta * np.sign(m) > threshold * 0.5).mean() < 0.68
            ):
                return 0
            return round(float(np.clip(m * scale, -limit, limit)))

        h = move(hue, 5, 1.8, 22)
        s = move(sat, 0.12, 105, 34)
        weight = distance * mask.mean()
        if (h or s) and (selected is None or weight > selected[0]):
            selected = weight, [name, h, s], mask
    return selected


def _gap(a, b, mask=None):
    diff = np.linalg.norm((a - b)[:, :, 1:], axis=2)
    return round(float(np.median(diff if mask is None else diff[mask])), 1)


def _mix_choice(native, before, size):
    rgb = [_rgb(im, size) for im in (native, before)]
    labs = [cv2.cvtColor(im / 255, cv2.COLOR_RGB2Lab) for im in rgb]
    return rgb, _mix(rgb, labs)


def mix_mask(native, before, mix):
    """Reproduce the exact hue region checked by the preceding light trial."""
    if mix is None:
        return None
    size = tuple(max(1, round(384 * d / max(native.size))) for d in native.size)
    _, choice = _mix_choice(native, before, size)
    if not choice or choice[1] != mix:
        raise ValueError(STALE)
    return choice[2]


def _faces(images, areas):
    return [[studio_face_light.read(im, area) for im in images] for area in areas]


class _Limit(adobe.NoMatch):
    def __init__(self, risks):
        self.ends = {r["end"] for r in risks}
        self.shadow = (
            risks[0]["channel"]
            if len(risks) == 1
            and self.ends == {"shadows"}
            and risks[0].get("channel") in CHANNELS
            else None
        )
        regions = " and ".join(sorted(self.ends))
        super().__init__(f"The new curve could lose detail in the {regions}.")


def _protect(curve, ends):
    """Shoulder a second trial away from a measured clipping edge."""
    if "shadows" in ends:
        curve[1] = max(1, curve[1])
        curve[2] = max(0, curve[2])
    if "highlights" in ends:
        curve[-2] = min(-1, curve[-2])
        curve[-3] = min(0, curve[-3])
    return curve


def _judge(images, areas, mask, *, planned=False):
    from . import studio_color_proof as color

    native, before, after = images
    size = tuple(max(1, round(384 * d / max(native.size))) for d in native.size)
    rgb = [_rgb(im, size) for im in images]
    labs = [cv2.cvtColor(im / 255, cv2.COLOR_RGB2Lab) for im in rgb]
    ref, first, second = map(_luma, rgb)
    a, b = abs(first - ref), abs(second - ref)
    old, new = (float(np.median(p)) for p in (a, b))
    report = color.measure(native, (before, after), areas)
    if report["reason"] in ("framing", "detector", "detail"):
        raise adobe.NoMatch("There isn’t enough matching detail to check the light.")
    if report["risks"]:
        raise _Limit(report["risks"])
    if old - new < max(2, 0.16 * old) or b.mean() >= a.mean() - 0.5:
        raise adobe.NoMatch(
            "The new curve didn’t bring the light close enough to Studio."
        )
    if report["cameraGap"] > report["currentGap"] + 1:
        raise adobe.NoMatch("Improving brightness changed the color too much.")
    if planned:
        _protect_range_color(ref, labs)
    tiles = []
    for rows in np.array_split(np.arange(size[1]), 6):
        for cols in np.array_split(np.arange(size[0]), 6):
            ix = np.ix_(rows, cols)
            if b[ix].size:
                tiles.append(float(np.mean(b[ix] - a[ix])))
    if len(tiles) < 12 or max(tiles) > 10 or np.percentile(tiles, 85) > 3:
        raise adobe.NoMatch("The new curve moved some areas further from Studio.")
    for area, (goal, initial, final) in zip(areas, _faces(images, areas)):
        if any(
            abs(final[k] - goal[k]) > abs(initial[k] - goal[k]) + limit
            for k, limit in (("median", 3), ("low", 6), ("high", 6))
        ) or any(final[k] - initial[k] > 0.5 for k in ("dark", "bright", "red")):
            raise adobe.NoMatch(
                "The new curve could lose detail or change the light on a face."
            )
        crops = [
            color._lab(
                studio_detail.cut(im, area).resize((48, 48), Image.Resampling.BOX)
            )
            for im in images
        ]
        y, x = np.ogrid[:48, :48]
        center = ((x - 23.5) / 16) ** 2 + ((y - 25) / 16) ** 2 <= 1
        if _gap(crops[0], crops[2], center) > _gap(crops[0], crops[1], center) + 1.5:
            raise adobe.NoMatch(
                "The new curve moved a face further from Studio’s color."
            )
    outcome = {
        "before": describe(native, before, areas),
        "after": describe(native, after, areas),
        "colorBefore": report["currentGap"],
        "colorAfter": report["cameraGap"],
        "coverage": report["coverage"],
    }
    if mask is not None:
        previous, current = (_gap(labs[0], lab, mask) for lab in labs[1:])
        if previous - current < max(1.5, previous * 0.12):
            raise adobe.NoMatch(
                "The color adjustment didn’t bring that part of the photo closer."
            )
        outcome.update(hueBefore=previous, hueAfter=current)
    return outcome


def solve(inputs, wb, expected, check, *, original_hash, capture=None):
    from . import studio_color_match as match
    from . import studio_color_proof as color

    _, image, path, stamp, text = inputs
    if not open_packet(text):
        raise adobe.NoMatch(PROTECTED)
    base = _baseline(text, wb)
    # Reproduce the exact chosen variant. No client-supplied pixel data or settings.
    if capture and text == base:
        # The planned-XMP path has no alternate white balance. Reproduce
        # the original once here, then again beside each curve trial.
        reference = before = adobe.render_one(path, stamp, text)
    else:
        reference, before = adobe.render(path, stamp, text, base)
    if (
        _hash(studio_detail.photo(before, 1120)) != expected
        or _hash(studio_detail.photo(reference, 1120)) != original_hash
    ):
        raise ValueError(STALE)
    native = studio_detail.oriented(image)
    if capture:
        # Meter the same additional profiles that the single XMP proof shows.
        from . import studio_proof_regions

        faces = studio_proof_regions.regions(native)
    else:
        faces = studio_face_light.regions(native)
    original = color.measure(
        native, (reference, before), faces, verify_level="StudioLevelV1" in text
    )
    if (
        faces is None
        or "cameraGap" not in original
        or (wb != "current" and original["reason"] != "closer")
    ):
        raise ValueError(STALE)
    if original.get("trimmed"):
        native, faces = color._common_frame(native, before, faces)
    if not possible(describe(native, before, faces), original["cameraGap"]):
        raise adobe.NoMatch(UNCHANGED)
    size = tuple(max(1, round(384 * d / max(native.size))) for d in native.size)
    rgb, choice = _mix_choice(native, before, size)
    target, source = map(_luma, rgb)
    rows = _faces([before, native], faces)
    last = UNCHANGED
    ends = set()
    for factor, adjust in ((1.0, choice), (0.65, None)):
        curve = _protect(_curve(source, target, rows, factor), ends)
        if max(map(abs, curve)) < 4:
            break
        data = {
            "wb": wb,
            "curve": curve,
            "mix": adjust[1] if adjust else None,
            "base": _signature(text),
            "source": stamp,
        }
        try:
            updated = packet(text, data)
        except ValueError:
            last = PROTECTED
            continue
        check()
        repeat, trial = adobe.render(path, stamp, base, updated)
        if (
            _hash(studio_detail.photo(repeat, 1120)) != expected
            or trial.size != repeat.size
        ):
            raise ValueError(STALE)
        try:
            evidence = _judge(
                (native, before, trial),
                faces,
                adjust[2] if adjust else None,
                **({"planned": True} if capture else {}),
            )
            if wb != "current" or original.get("trimmed") or "StudioLevelV1" in text:
                combined = color.measure(
                    native,
                    (reference, trial),
                    faces,
                    verify_level=original.get("trimmed") or "StudioLevelV1" in text,
                )
                if combined.get("risks"):
                    raise _Limit(combined["risks"])
                if combined["reason"] in ("framing", "detail", "detector") or (
                    wb != "current" and combined["reason"] != "closer"
                ):
                    raise adobe.NoMatch(
                        "The combined change didn’t pass the original color check."
                    )
                if not match._preserves_light(
                    native, (reference, trial), faces, combined
                ):
                    raise adobe.NoMatch(
                        "The combined change could lose light or facial detail compared with the current XMP."
                    )
        except adobe.NoMatch as exc:
            if isinstance(exc, _Limit):
                ends = exc.ends
            last = str(exc)
            continue
        if capture:
            capture(trial)
        return data, {
            **evidence,
            "camera": studio_detail.photo(trial, 1120),
            "mix": data["mix"],
            "curve": curve,
        }
    raise adobe.NoMatch(last)
