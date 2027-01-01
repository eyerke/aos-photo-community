"""XMP sidecar reader and writer. §10. Raws are never opened for write.

Default destination is the app staging folder. Writing beside the raw is
opt-in (`beside=True`) so a test run cannot drop sidecars into a fixture
folder. Production macOS builds should default beside-file once §10.6 passes.

A rewrite keeps every tag the app does not own: unknown namespaces, crop,
local masks, history, ratings, and picks. Owned Camera Raw fields are the
develop sliders, white balance, tone curve, HSL, and the crop the caller
explicitly sets. Parse-then-write of a document this module produced is
byte-identical. A foreign sidecar is semantically identical; the bytes move
because namespace declarations and whitespace are serialized in one form.
"""

from __future__ import annotations

import filecmp
import hashlib
import json
import tempfile
import uuid
import math
import os
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from aos_engine.presets import RANGES

NAMESPACES = {
    "x": "adobe:ns:meta/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "crs": "http://ns.adobe.com/camera-raw-settings/1.0/",
    "xmp": "http://ns.adobe.com/xap/1.0/",
    "xmpDM": "http://ns.adobe.com/xmp/1.0/DynamicMedia/",
    "tiff": "http://ns.adobe.com/tiff/1.0/",
    "exif": "http://ns.adobe.com/exif/1.0/",
    "aux": "http://ns.adobe.com/exif/1.0/aux/",
    "exifEX": "http://cipa.jp/exif/1.0/",
    "photoshop": "http://ns.adobe.com/photoshop/1.0/",
    "xmpMM": "http://ns.adobe.com/xap/1.0/mm/",
    "stEvt": "http://ns.adobe.com/xap/1.0/sType/ResourceEvent#",
    "dc": "http://purl.org/dc/elements/1.1/",
    "lr": "http://ns.adobe.com/lightroom/1.0/",
    "crd": "http://ns.adobe.com/camera-raw-defaults/1.0/",
    "Iptc4xmpCore": "http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/",
    "aos": "http://ns.aos.photo/1.0/",
}

SIGNED_INT = {
    "Tint",
    "Contrast2012",
    "Highlights2012",
    "Shadows2012",
    "Whites2012",
    "Blacks2012",
    "Texture",
    "Clarity2012",
    "Dehaze",
    "Vibrance",
    "Saturation",
}
CROP_EDGES = ("CropTop", "CropLeft", "CropBottom", "CropRight")
TONE_CURVES = ("ToneCurvePV2012", "ToneCurvePV2012Red", "ToneCurvePV2012Green", "ToneCurvePV2012Blue")
# Only the optional catalog guard reads these. Do not add to import or writer sliders.
PARAMETRIC = {
    "ParametricShadows": ("Curve shadows", 0),
    "ParametricDarks": ("Curve darks", 0),
    "ParametricLights": ("Curve lights", 0),
    "ParametricHighlights": ("Curve highlights", 0),
    "ParametricShadowSplit": ("Shadow split", 25),
    "ParametricMidtoneSplit": ("Midtone split", 50),
    "ParametricHighlightSplit": ("Highlight split", 75),
}
PROFILE_FIELDS = ("CameraProfile", "CameraProfileDigest")
# Display label, neutral value, minimum, maximum. Use only global fields.
COLOR_EFFECTS = {
    "SplitToningShadowHue": ("Shadow hue", 0, 0, 360),
    "SplitToningShadowSaturation": ("Shadow saturation", 0, 0, 100),
    "ColorGradeShadowLum": ("Shadow luminance", 0, -100, 100),
    "ColorGradeMidtoneHue": ("Midtone hue", 0, 0, 360),
    "ColorGradeMidtoneSat": ("Midtone saturation", 0, 0, 100),
    "ColorGradeMidtoneLum": ("Midtone luminance", 0, -100, 100),
    "SplitToningHighlightHue": ("Highlight hue", 0, 0, 360),
    "SplitToningHighlightSaturation": ("Highlight saturation", 0, 0, 100),
    "ColorGradeHighlightLum": ("Highlight luminance", 0, -100, 100),
    "ColorGradeGlobalHue": ("Global hue", 0, 0, 360),
    "ColorGradeGlobalSat": ("Global saturation", 0, 0, 100),
    "ColorGradeGlobalLum": ("Global luminance", 0, -100, 100),
    "SplitToningBalance": ("Grading balance", 0, -100, 100),
    "ColorGradeBlending": ("Grading blending", 50, 0, 100),
    "PostCropVignetteAmount": ("Vignette amount", 0, -100, 100),
    "PostCropVignetteMidpoint": ("Vignette midpoint", 50, 0, 100),
    "PostCropVignetteFeather": ("Vignette feather", 50, 0, 100),
    "PostCropVignetteRoundness": ("Vignette roundness", 0, -100, 100),
    "GrainAmount": ("Grain amount", 0, 0, 100),
    "GrainSize": ("Grain size", 25, 0, 100),
    "GrainFrequency": ("Grain roughness", 50, 0, 100),
    "ShadowTint": ("Calibration shadow tint", 0, -100, 100),
    **{primary + channel: (f"{primary} primary {channel.lower()}", 0, -100, 100)
       for primary in ("Red", "Green", "Blue") for channel in ("Hue", "Saturation")},
}
REVIEW_ONLY = frozenset((*PARAMETRIC, *PROFILE_FIELDS, *COLOR_EFFECTS, "GrainSeed"))
HSL_BANDS = ("Red", "Orange", "Yellow", "Green", "Aqua", "Blue", "Purple", "Magenta")
for _band in HSL_BANDS:
    for _kind in ("HueAdjustment", "SaturationAdjustment", "LuminanceAdjustment"):
        SIGNED_INT.add(f"{_kind}{_band}")

_XMLNS = re.compile(r'xmlns:([A-Za-z_][\w.-]*)="([^"]+)"')


def _q(prefix: str, local: str) -> str:
    return f"{{{NAMESPACES[prefix]}}}{local}"


def _register(text: str = "") -> None:
    for prefix, uri in NAMESPACES.items():
        ET.register_namespace(prefix, uri)
    for prefix, uri in _XMLNS.findall(text):
        if (prefix not in NAMESPACES and uri not in NAMESPACES.values()
                and not re.fullmatch(r"xml.*|ns[0-9]+", prefix, re.I)):
            ET.register_namespace(prefix, uri)


def _half_away(value: float) -> int:
    """Half away from zero. 0.5 -> 1, -0.5 -> -1."""
    number = float(value)
    sign = -1 if number < 0 else 1
    return int(math.floor(abs(number) + 0.5) * sign)


def _round_places(value: float, places: int) -> float:
    factor = 10 ** places
    return _half_away(float(value) * factor) / factor


def format_crs(name: str, value) -> str:
    """Lightroom's printed form for one crs field."""
    if isinstance(value, str):
        return value
    if name in {"HasSettings", "HasCrop", "AlreadyApplied"}:
        if isinstance(value, str):
            return "True" if value.lower() == "true" else "False"
        return "True" if value else "False"
    if name == "CropConstrainToWarp":
        if isinstance(value, str):
            return "1" if value.lower() in {"1", "true"} else "0"
        return "1" if value else "0"
    if name == "Temperature":
        return str(_half_away(value))
    if name == "Exposure2012":
        return f"{_round_places(value, 2):+.2f}"
    if name in SIGNED_INT or name in {"Tint", "Contrast2012"}:
        return f"{_half_away(value):+d}"
    if name in {"CropAngle", "StraightenAngle"}:
        return f"{_round_places(value, 2):+.2f}"
    if name in CROP_EDGES:
        return f"{_round_places(value, 6):.6f}"
    if name == "Orientation":
        return str(int(_half_away(value)))
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


def _fmt(name: str, value) -> str:
    return format_crs(name, value)


def validate_ranges(sliders: dict) -> list[dict]:
    rejected = []
    for name, value in sliders.items():
        if name not in RANGES or isinstance(value, str):
            continue
        lo, hi = RANGES[name]
        if float(value) < float(lo) or float(value) > float(hi):
            rejected.append({"field": name, "value": value})
    return rejected


def clamp_to_ranges(sliders: dict) -> tuple[dict, list[dict]]:
    """Pull numeric sliders into the Lightroom range. Other keys stay as they are."""
    adjusted = dict(sliders)
    clamped = []
    for name, value in sliders.items():
        if name not in RANGES or isinstance(value, str):
            continue
        lo, hi = RANGES[name]
        number = float(value)
        if number < float(lo) or number > float(hi):
            limited = min(max(number, float(lo)), float(hi))
            adjusted[name] = limited
            clamped.append({"field": name, "value": value, "clamped": limited})
    return adjusted, clamped


def _descriptions(root: ET.Element) -> list[ET.Element]:
    """Only the photograph's RDF subject. Ignore masks, history and other assets."""
    rdf = root if root.tag == _q("rdf", "RDF") else root.find(_q("rdf", "RDF"))
    found = rdf.findall(_q("rdf", "Description")) if rdf is not None else []
    if not found:
        raise ValueError("XMP has no top-level rdf:Description")
    about = _q("rdf", "about")
    subject = "" if any(not node.get(about) for node in found) else found[0].get(about)
    return [node for node in found if node.get(about, "") == subject]


def _description(root: ET.Element) -> ET.Element:
    return _descriptions(root)[0]


def _properties(text: str, *, structures: set[str] | None = None) -> dict[tuple[str, str], str]:
    """Accept compact Adobe attributes and expanded ExifTool elements by URI."""
    names = {uri: prefix for prefix, uri in NAMESPACES.items()}
    values = {}
    try:
        descriptions = _descriptions(ET.fromstring(text))
    except (ET.ParseError, ValueError):
        return values
    for node in descriptions:
        if structures is not None:
            for child in node:
                if len(child) and child.tag.startswith("{" + NAMESPACES["crs"] + "}"):
                    if child.tag.split("}", 1)[1] in REVIEW_ONLY:
                        raise ValueError("Expected a scalar develop property")
                    # Adobe frequently emits empty lists even for untouched images.
                    if not (len(child) == 1 and child[0].tag in {_q("rdf", "Seq"), _q("rdf", "Bag")}
                            and not len(child[0]) and not child[0].attrib and not (child[0].text or "").strip()):
                        structures.add(child.tag.split("}", 1)[1])
        entries = list(node.attrib.items())
        for child in node:
            if len(child):
                continue
            value = child.text
            if structures is not None and child.tag.startswith("{" + NAMESPACES["crs"] + "}"):
                if child.tag.split("}", 1)[1] in REVIEW_ONLY:
                    value = value or ""
            entries.append((child.tag, value))
        for key, value in entries:
            if not key.startswith("{") or value is None:
                continue
            uri, local = key[1:].split("}", 1)
            if uri in names:
                field = (names[uri], local)
                if (structures is not None and field in values and values[field] != value.strip()
                        and names[uri] == "crs" and (local in _DEVELOP or local in SIGNED_INT or local == "HasCrop" or local in REVIEW_ONLY)):
                    raise ValueError("Conflicting XMP adjustments")
                values.setdefault(field, value.strip())
    return values


def _serialize(root: ET.Element) -> str:
    body = ET.tostring(root, encoding="unicode")
    # macOS 15 ImageIO accepts the bare XMP document, but rejects both
    # an XML declaration and xpacket processing instructions at its start.
    # Match ImageIO's own opening tag without touching nested attributes.
    prefix = "<x:xmpmeta"
    xmlns = ' xmlns:x="adobe:ns:meta/"'
    if body.startswith(prefix + " ") and xmlns in body.partition(">")[0]:
        body = prefix + xmlns + body[len(prefix):].replace(xmlns, "", 1)
    return body + "\n"


def _blank() -> ET.Element:
    _register()
    root = ET.Element(_q("x", "xmpmeta"))
    rdf = ET.SubElement(root, _q("rdf", "RDF"))
    desc = ET.SubElement(rdf, _q("rdf", "Description"))
    desc.set(_q("rdf", "about"), "")
    return root


def _set_attr(desc: ET.Element, prefix: str, local: str, value: str) -> None:
    desc.set(_q(prefix, local), value)


def _del_attr(desc: ET.Element, prefix: str, local: str) -> None:
    key = _q(prefix, local)
    if key in desc.attrib:
        del desc.attrib[key]


def _curve_points(value) -> list[str]:
    points = []
    for item in value:
        if isinstance(item, str):
            left, right = item.split(",")
            points.append(f"{_half_away(left)}, {_half_away(right)}")
        else:
            x_value, y_value = item
            points.append(f"{_half_away(x_value)}, {_half_away(y_value)}")
    return points


def _set_curve(desc: ET.Element, name: str, points: list[str]) -> None:
    tag = _q("crs", name)
    for child in list(desc):
        if child.tag == tag:
            desc.remove(child)
    curve = ET.SubElement(desc, tag)
    seq = ET.SubElement(curve, _q("rdf", "Seq"))
    for point in points:
        item = ET.SubElement(seq, _q("rdf", "li"))
        item.text = point


def _apply_sliders(desc: ET.Element, sliders: dict, process_version: str | None) -> None:
    """Write owned develop fields. Leave every other attribute and child."""
    if "StudioLevelV1" in sliders:
        _set_attr(desc, "aos", "StudioLevelV1", sliders["StudioLevelV1"])
    white_balance = sliders.get("WhiteBalance")
    if white_balance is None and ("Temperature" in sliders or "Tint" in sliders):
        white_balance = "Custom"
    if white_balance is not None:
        _set_attr(desc, "crs", "WhiteBalance", str(white_balance))
    as_shot = str(white_balance) == "As Shot"
    if as_shot:
        _del_attr(desc, "crs", "Temperature")
        _del_attr(desc, "crs", "Tint")
    if process_version:
        _set_attr(desc, "crs", "Version", process_version)
        _set_attr(desc, "crs", "ProcessVersion", process_version)
    from aos_photo.color_grading import settings_to_xmp_tags
    owned_numeric = set(settings_to_xmp_tags(None)) | set(SIGNED_INT) | {"Temperature", "Exposure2012", "CropAngle", "StraightenAngle", *CROP_EDGES}
    for name, value in sliders.items():
        if name in TONE_CURVES:
            _set_curve(desc, name, _curve_points(value))
            continue
        if name == "WhiteBalance":
            continue
        if as_shot and name in {"Temperature", "Tint"}:
            continue
        if name == "Orientation":
            _set_attr(desc, "tiff", "Orientation", format_crs(name, value))
            continue
        if name in {"HasCrop", "HasSettings", "AlreadyApplied", "CropConstrainToWarp"}:
            _set_attr(desc, "crs", name, format_crs(name, value))
            continue
        if name in owned_numeric or name in RANGES:
            _set_attr(desc, "crs", name, format_crs(name, value))
    if any(name in sliders for name in ("Exposure2012", "Temperature", "Contrast2012", *SIGNED_INT)):
        _set_attr(desc, "crs", "HasSettings", "True")
    if any(name in sliders for name in CROP_EDGES):
        _set_attr(desc, "crs", "HasCrop", "True")
    if "CropAngle" in sliders and "StraightenAngle" not in sliders:
        _set_attr(desc, "crs", "StraightenAngle", format_crs("StraightenAngle", sliders["CropAngle"]))
    if "StraightenAngle" in sliders and "CropAngle" not in sliders:
        _set_attr(desc, "crs", "CropAngle", format_crs("CropAngle", sliders["StraightenAngle"]))


def _apply_cull(desc: ET.Element, cull: dict, preset_ref: str | None, prediction_id: str | None) -> None:
    if preset_ref:
        _set_attr(desc, "aos", "StylePreset", preset_ref)
    if prediction_id:
        _set_attr(desc, "aos", "PredictionId", prediction_id)
    if cull.get("rating") is not None:
        _set_attr(desc, "xmp", "Rating", str(int(cull["rating"])))
    if cull.get("label"):
        _set_attr(desc, "xmp", "Label", str(cull["label"]))
    if cull.get("pick") is not None:
        _set_attr(desc, "xmpDM", "pick", str(int(cull["pick"])))
    if cull.get("cull_score") is not None:
        _set_attr(desc, "aos", "CullScore", f"{float(cull['cull_score']):.2f}")
    keywords = cull.get("keywords") or []
    if not keywords:
        return
    for prefix, local in (("dc", "subject"), ("lr", "hierarchicalSubject")):
        _merge_keyword_bag(desc, prefix, local, keywords)


def _bag_words(desc: ET.Element, tag: str) -> list[str]:
    words: list[str] = []
    for child in list(desc):
        if child.tag != tag:
            continue
        for item in child.iter(_q("rdf", "li")):
            text = (item.text or "").strip()
            if text and text not in words:
                words.append(text)
    return words


def _merge_keyword_bag(desc: ET.Element, prefix: str, local: str, keywords: list) -> None:
    """Keep existing keywords and append any new AOS words. Never drop IPTC bags."""
    tag = _q(prefix, local)
    _append_keywords([desc], tag, keywords)


def _append_keywords(nodes, tag, keywords):
    """Append in place so existing qualifiers, order and hierarchy survive."""
    bags = []
    seen = set()
    for node in nodes:
        if tag in node.attrib:
            raise ValueError("Cannot safely merge nonstandard XMP keywords")
        for prop in node.findall(tag):
            if len(prop) != 1 or prop[0].tag != _q("rdf", "Bag"):
                raise ValueError("Cannot safely merge nonstandard XMP keywords")
            bags.append(prop[0])
        seen.update(_bag_words(node, tag))
    added = 0
    for word in keywords:
        word = str(word).strip()
        if not word or word in seen:
            continue
        if not bags:
            bags.append(ET.SubElement(ET.SubElement(nodes[0], tag), _q("rdf", "Bag")))
        ET.SubElement(bags[0], _q("rdf", "li")).text = word
        seen.add(word)
        added += 1
    return added


_IPTC = {
    "title": ("dc", "title", "Alt", 256),
    "caption": ("dc", "description", "Alt", 4000),
    "creator": ("dc", "creator", "Seq", 256),
    "rights": ("dc", "rights", "Alt", 512),
    "city": ("photoshop", "City", None, 128),
    "keywords": ("dc", "subject", "Bag", 2048),
}


def validate_iptc(values):
    if not isinstance(values, dict) or values.keys() - _IPTC.keys():
        raise ValueError("Unsupported IPTC fields.")
    clean = {}
    for key, value in values.items():
        if (not isinstance(value, str) or len(value) > _IPTC[key][-1]
                or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value)):
            raise ValueError(f"Check the length and characters in {key}.")
        if value.strip():
            clean[key] = value.strip()
    return clean


_TIFF_FIELDS = {"caption": "ImageDescription", "creator": "Artist", "rights": "Copyright"}


def _empty_iptc_slots(nodes, key):
    """Return replaceable blank properties, or None if any owner needs preserving."""
    prefix, local, kind, _ = _IPTC[key]
    tags = [_q(prefix, local)]
    if key in _TIFF_FIELDS:
        tags.append(_q("tiff", _TIFF_FIELDS[key]))
    slots = []
    for node in nodes:
        for tag in tags:
            if tag in node.attrib:
                if node.attrib[tag].strip():
                    return None
                slots.append((node, tag))
            for prop in node.findall(tag):
                # Adobe can wrap a TIFF alias in a second x-default Alt.
                # Never discard translated, qualified or unfamiliar structures.
                leaf = prop
                for _ in range(2):
                    if not len(leaf) or not kind:
                        break
                    if (len(leaf) != 1 or (leaf.text or "").strip() or leaf[0].tag != _q("rdf", kind)
                            or leaf[0].attrib or len(leaf[0]) != 1 or (leaf[0].text or "").strip()
                            or (leaf[0].tail or "").strip()):
                        return None
                    item = leaf[0][0]
                    expected = {"{http://www.w3.org/XML/1998/namespace}lang": "x-default"} if kind == "Alt" else {}
                    if item.tag != _q("rdf", "li") or item.attrib != expected or (item.tail or "").strip():
                        return None
                    leaf = item
                if prop.attrib or len(leaf) or (leaf.text or "").strip():
                    return None
                slots.append((node, prop))
    return slots


def fill_iptc(text: str, values: dict) -> tuple[str, int, int]:
    """Fill missing fields only. Count fields and individual keyword additions."""
    root = ET.fromstring(text)
    nodes = _descriptions(root)
    fields = words = 0
    for key, value in values.items():
        prefix, local, kind, _ = _IPTC[key]
        tag = _q(prefix, local)
        if kind == "Bag":
            words = _append_keywords(nodes, tag, value.split(","))
            continue
        slots = _empty_iptc_slots(nodes, key)
        if slots is None:
            continue
        for owner, slot in slots:
            if isinstance(slot, str):
                del owner.attrib[slot]
            else:
                owner.remove(slot)
        prop = ET.SubElement(nodes[0], tag)
        if kind:
            prop = ET.SubElement(ET.SubElement(prop, _q("rdf", kind)), _q("rdf", "li"))
            if kind == "Alt":
                prop.set("{http://www.w3.org/XML/1998/namespace}lang", "x-default")
        prop.text = value
        fields += 1
    return _serialize(root), fields, words


def publication_packet(values: dict) -> bytes:
    """Serialize approved IPTC values in a fresh XMP packet for rendered images."""
    text, _, _ = fill_iptc(_serialize(_blank()), values)
    packet = text.encode("utf-8")
    if len(packet) > 60000:
        raise ValueError("Shorten the IPTC fields to fit in the image.")
    return packet


def render_xmp(sliders: dict, cull: dict, preset_ref: str, prediction_id: str, process_version: str = "15.4") -> str:
    """A new sidecar. White balance defaults to Custom when temperature is set."""
    root = _blank()
    desc = _description(root)
    _set_attr(desc, "crs", "CameraProfile", "Adobe Standard")
    _apply_sliders(desc, sliders, process_version)
    if _q("crs", "HasSettings") not in desc.attrib:
        _set_attr(desc, "crs", "HasSettings", "True")
    _apply_cull(desc, cull or {}, preset_ref, prediction_id)
    return _serialize(root)


def rewrite_xmp(text: str) -> str:
    """Parse and serialize. Owned fields are not changed."""
    _register(text)
    root = ET.fromstring(text)
    return _serialize(root)


def apply_develop(
    text: str,
    sliders: dict,
    cull: dict | None = None,
    preset_ref: str | None = None,
    prediction_id: str | None = None,
    process_version: str | None = None,
) -> str:
    """Set owned develop fields on an existing sidecar. Everything else stays."""
    _register(text)
    root = ET.fromstring(text)
    nodes = _descriptions(root)
    # Generate only the fields being changed. Keep each existing field on its
    # owning description, even when another tool splits the packet by namespace.
    patch = ET.Element(_q("rdf", "Description"))
    _apply_sliders(patch, sliders, process_version)
    _apply_cull(patch, cull or {}, preset_ref, prediction_id)
    children = {child.tag: child for child in patch}
    tags = list(patch.attrib) + list(children)
    if ("StudioLevelV1" not in sliders
            and any(field in sliders for field in (*CROP_EDGES, "CropAngle", "StraightenAngle"))):
        tags.append(_q("aos", "StudioLevelV1"))
    if patch.get(_q("crs", "WhiteBalance")) == "As Shot":
        tags.extend([_q("crs", "Temperature"), _q("crs", "Tint")])
    for tag in tags:
        owners = [node for node in nodes if tag in node.attrib or node.find(tag) is not None]
        target = owners[0] if owners else nodes[0]
        if tag in (_q("dc", "subject"), _q("lr", "hierarchicalSubject")):
            _append_keywords(nodes, tag, _bag_words(patch, tag))
            continue
        for owner in owners:
            owner.attrib.pop(tag, None)
            for item in owner.findall(tag):
                owner.remove(item)
        if tag in patch.attrib:
            target.set(tag, patch.attrib[tag])
        elif tag in children:
            target.append(children[tag])
    return _serialize(root)


def semantic_nodes(text: str) -> list[tuple]:
    """Clark-notation tree. Attribute order and whitespace do not count."""
    _register(text)
    root = ET.fromstring(text)

    rows: list[tuple] = []

    def walk(element: ET.Element, path: str) -> None:
        attrs = tuple(sorted(element.attrib.items()))
        rows.append((path, element.tag, attrs, (element.text or "").strip()))
        counts: dict[str, int] = {}
        for child in list(element):
            counts[child.tag] = counts.get(child.tag, 0) + 1
            walk(child, f"{path}/{child.tag}[{counts[child.tag] - 1}]")

    walk(root, root.tag)
    return rows


def semantic_diff(left: str, right: str) -> list[str]:
    before = semantic_nodes(left)
    after = semantic_nodes(right)
    diffs = []
    length = max(len(before), len(after))
    for index in range(length):
        old = before[index] if index < len(before) else None
        new = after[index] if index < len(after) else None
        if old == new:
            continue
        diffs.append(f"{index}: {old} -> {new}")
        if len(diffs) >= 12:
            break
    return diffs


def parse_xmp_sliders(text: str) -> dict[str, str]:
    return {name: value for (prefix, name), value in _properties(text).items() if prefix == "crs"}


def parse_tone_curves(text: str, *, strict: bool = False) -> dict[str, list[str]]:
    if not strict:
        _register(text)
    root = ET.fromstring(text)
    found = {}
    for name in TONE_CURVES:
        nodes = [n for desc in _descriptions(root) for n in desc.findall(_q("crs", name))]
        if not nodes:
            continue
        if strict and (len(nodes) != 1 or len(nodes[0]) != 1 or nodes[0][0].tag != _q("rdf", "Seq")
                       or any(item.tag != _q("rdf", "li") or len(item) for item in nodes[0][0])):
            raise ValueError("Unsupported XMP curve")
        found[name] = [(item.text or "").strip() for item in nodes[0].iter(_q("rdf", "li"))]
    return found


def slider_mismatches(text: str, sliders: dict, names: list[str]) -> list[str]:
    parsed = parse_xmp_sliders(text)
    mismatches = []
    for name in names:
        if name not in sliders:
            continue
        expected = _fmt(name, sliders[name])
        got = parsed.get(name)
        if got != expected:
            mismatches.append(f"{name}: xmp={got} expected={expected}")
    return mismatches


_DEVELOP = (
    "Exposure2012",
    "Contrast2012",
    "Highlights2012",
    "Shadows2012",
    "Whites2012",
    "Blacks2012",
    "Temperature",
    "Tint",
    "Vibrance",
    "Saturation",
    "CropTop",
    "CropLeft",
    "CropBottom",
    "CropRight",
    "CropAngle",
    "StraightenAngle",
)


def _finish_stamp(attrs):
    # Ignore rating and keyword changes, but invalidate the extra rendering
    # step when another editor changes the underlying develop settings.
    fields = sorted((name, value) for (prefix, name), value in attrs.items() if prefix == "crs")
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def _native_finish(attrs):
    raw = attrs.get(("aos", "RenderV1"), "")
    if not raw or len(raw) > 2048:
        return None
    try:
        record = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(record, dict) or record.get("stamp") != _finish_stamp(attrs):
        return None
    result = {}
    if "optics" in record:
        from .camera_finish import valid
        if not valid(record["optics"]):
            return None
        result["optics"] = record["optics"]
        if "radial" in record:
            from .portrait_lens import valid as valid_lens
            if not valid_lens(record["radial"]):
                return None
            result["radial"] = record["radial"]
    if "linear_cast" in record:
        from .portrait_color import valid_cast
        if not valid_cast(record["linear_cast"]):
            return None
        result["linear_cast"] = record["linear_cast"]
    if "skin_response" in record:
        from .portrait_color import valid as valid_skin
        if not valid_skin(record["skin_response"]):
            return None
        result["skin_response"] = record["skin_response"]
    matrix = record.get("color")
    if matrix is not None:
        if not (isinstance(matrix, list) and len(matrix) == 8 and
                all(isinstance(row, list) and len(row) == 3 and
                    all(type(v) in (int, float) and abs(v) <= 2 for v in row) for row in matrix)):
            return None
        result["finish_color"] = matrix
    if record.get("detail") is True:
        result["portrait_detail"] = True
    return result or None


def write_native_finish(text, rows, intensity):
    """Save just the frame's frozen color transform and detail switch.

    Adobe controls stay independently usable. Never store a face box,
    thumbnail, training example or external resource reference.
    """
    first = rows[0] if rows else {}
    record = {}
    if intensity == 1 and any(r.get("source") == "xmp" for r in rows):
        native = first.get("native_finish") or {}
        if native.get("optics"):
            record["optics"] = native["optics"]
            if native.get("radial"):
                record["radial"] = native["radial"]
        if native.get("linear_cast") is not None:
            from .portrait_color import valid_cast
            if not valid_cast(native["linear_cast"]):
                raise ValueError("Invalid cast calibration")
            record["linear_cast"] = native["linear_cast"]
        if native.get("skin_response") is not None:
            from .portrait_color import valid as valid_skin
            if not valid_skin(native["skin_response"]):
                raise ValueError("Invalid skin calibration")
            record["skin_response"] = native["skin_response"]
        if native.get("finish_color"):
            record["color"] = native["finish_color"]
        if native.get("portrait_detail"):
            record["detail"] = True
    elif intensity == 1:
        if first.get("finish_color"):
            record["color"] = first["finish_color"]
        if first.get("portrait_detail") and not any(
                r.get("override") is not None and r["name"] in ("Texture", "Clarity2012") for r in rows):
            record["detail"] = True
    if not record and "RenderV1" not in text:
        return text
    # This can be the first XMP operation in a worker. Generic ns0:xmpmeta
    # prefixes make some readers classify the entire sidecar as plain text.
    _register(text)
    root = ET.fromstring(text)
    key = _q("aos", "RenderV1")
    for desc in _descriptions(root):
        desc.attrib.pop(key, None)
        for child in desc.findall(key):
            desc.remove(child)
    if record:
        record["stamp"] = _finish_stamp(_properties(text))
        _description(root).set(key, json.dumps(record, separators=(",", ":")))
    return _serialize(root)


def same_personal_crop(text, prediction_id, angle, margins):
    """Recognize the exact geometry just emitted by this prediction, never authorize a write."""
    if not prediction_id or set(margins) != set(CROP_EDGES):
        return False
    properties = _properties(text)
    return (
        properties.get(("aos", "PredictionId")) == prediction_id
        and properties.get(("crs", "HasCrop")) == "True"
        and all(properties.get(("crs", key)) == format_crs(key, value)
                for key, value in {"CropAngle": angle, **margins}.items())
    )


def level_fields(width, height, orientation, recipe, fractions):
    """Encode only new full-frame straightens. Custom and older crops keep their basis."""
    from .geometry import level_diagonal

    if (not recipe.get("constrain") or type(recipe.get("xmp_level")) is not int
            or recipe["xmp_level"] != 1 or recipe.get("aspect") != "original"
            or any(recipe.get(k) for k in ("crop", "rotation", "flip_h", "flip_v", "spots"))):
        return {}
    # Use the exact signed angle that will reach Camera Raw, including rounding.
    angle = _round_places(fractions["CropAngle"], 2)
    fields = level_diagonal(width, height, orientation, angle)
    if fields:
        fields["StudioLevelV1"] = f"{width}x{height}@{orientation}"
    return fields


def _level_recipe(attrs, sliders, source_orientation, source_size):
    """Recognize our level only while all the Adobe fields still agree."""
    from .geometry import level_diagonal, normalize_recipe

    marker = attrs.get(("aos", "StudioLevelV1"), "")
    match = re.fullmatch(r"([0-9]{2,6})x([0-9]{2,6})@([1368])", marker)
    if not match or attrs.get(("crs", "HasCrop"), "").lower() != "true":
        return None
    w, h, orientation = map(int, match.groups())
    angle = sliders.get("CropAngle")
    if (source_size is not None and source_size != (w, h)
            or source_orientation not in (None, orientation)
            or attrs.get(("tiff", "Orientation"), "1") != str(orientation)
            or angle is None or sliders.get("StraightenAngle") != angle):
        return None
    expected = level_diagonal(w, h, orientation, angle)
    if not expected or any(sliders.get(k) != _round_places(v, 6) for k, v in expected.items()):
        return None
    return normalize_recipe({
        "angle": angle, "lightroom_angle": True, "constrain": True,
        "xmp_level": 1, "user": True,
    })


def clear_staged_level(text: str) -> str:
    """Remove only an intact Studio level after reset on an owned staging copy."""
    attrs = _properties(text, structures=set())
    if ("aos", "StudioLevelV1") not in attrs:
        return text
    fields = (*CROP_EDGES, "CropAngle", "StraightenAngle")
    sliders = {k: float(attrs["crs", k]) for k in fields}
    if not _level_recipe(attrs, sliders, None, None):
        raise ValueError("The staged crop changed.")
    root = ET.fromstring(text)
    for node in _descriptions(root):
        for key in [_q("crs", k) for k in (*fields, "HasCrop")] + [_q("aos", "StudioLevelV1")]:
            node.attrib.pop(key, None)
            for child in node.findall(key):
                node.remove(child)
    return _serialize(root)


def read_lightroom_sidecar(path: Path, *, source_orientation: int | None = None,
                           source_size: tuple[int, int] | None = None,
                           review_fields: set[str] | None = None, include_detail: bool = False) -> dict | None:
    """Develop sliders, crop, rating, label, and pick from a sidecar beside a raw.

    ``photoshop:Urgency`` is used as the pick only when it is -1, 0, or 1 and
    ``xmpDM:pick`` is absent. Missing files return None.
    """
    path = Path(path)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    attrs = _properties(text, structures=review_fields)
    if review_fields is not None:
        review_fields.update(name for (prefix, name), value in attrs.items()
                             if prefix == "crs" and (value or name in _DEVELOP or name in SIGNED_INT))
    if not attrs:
        return None
    sliders: dict[str, float] = {}
    controls = _DEVELOP if review_fields is None else set(_DEVELOP) | SIGNED_INT
    # The editor supports both detail sliders. Keep the default comparison
    # contract limited to the original controls for other callers.
    if include_detail and review_fields is None:
        controls = (*_DEVELOP, "Texture", "Clarity2012")
    for name in controls:
        raw = attrs.get(("crs", name))
        if raw in (None, ""):
            continue
        try:
            value = float(raw)
            if math.isfinite(value):
                sliders[name] = value
        except ValueError:
            continue
    rating = _optional_int(attrs.get(("xmp", "Rating")))
    label = attrs.get(("xmp", "Label")) or None
    pick = _optional_int(attrs.get(("xmpDM", "pick")))
    if pick is None:
        urgency = _optional_int(attrs.get(("photoshop", "Urgency")))
        if urgency in {-1, 0, 1}:
            pick = urgency
    orientation = _optional_int(attrs.get(("tiff", "Orientation")))
    from aos_engine.geometry import recipe_from_lightroom, relative_orientation

    review = {}
    if review_fields is not None:
        review["develop_fields"] = {key: attrs["crs", key] for key in REVIEW_ONLY if ("crs", key) in attrs}
        review["has_crop"] = attrs.get(("crs", "HasCrop"))
        if any(("crs", name) in attrs for name in TONE_CURVES):
            raise ValueError("Expected point sequences for tone curves")
        review["curves"] = parse_tone_curves(text, strict=True) if review_fields.intersection(TONE_CURVES) else {}
    native = _native_finish(attrs) if include_detail else None
    if include_detail and "Studio Y · Light brush " in text:
        from .portrait_brush import read
        brushes = read(text, source_orientation or orientation or 1)
        if brushes:
            native = dict(native or {}, light_brushes=brushes)
    if include_detail and "Studio Y · Face light " in text:
        from .subject_finish import read_masks
        masks = read_masks(text, source_orientation or orientation or 1)
        if masks:
            native = dict(native or {}, face_radials=masks)
    if include_detail and "Regions" in text:
        from .region_xmp import read_regions
        regions = read_regions(text)
        if regions:
            native = dict(native or {}, regions=regions)
    return {
        **review,
        **({"native_finish": native} if native else {}),
        **({"metadata_only": True} if include_detail and NAMESPACES["crs"] not in text else {}),
        "sliders": {name: value for name, value in sliders.items() if name not in {"CropTop", "CropLeft", "CropBottom", "CropRight", "CropAngle", "StraightenAngle"}},
        "crop_sliders": {name: sliders[name] for name in ("CropTop", "CropLeft", "CropBottom", "CropRight", "CropAngle", "StraightenAngle") if name in sliders},
        "recipe": _level_recipe(attrs, sliders, source_orientation, source_size)
                  or recipe_from_lightroom(sliders, relative_orientation(source_orientation, orientation)),
        **({"orientation_basis": "display"} if source_orientation is not None else {}),
        "rating": rating,
        "label": label,
        "pick": pick,
        "orientation": orientation,
    }


def _optional_int(value: str | None) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(float(value))
    except (OverflowError, ValueError):
        return None


def find_sidecar(raw_path: Path) -> Path | None:
    raw_path = Path(raw_path)
    for name in (sidecar_name(raw_path), raw_path.stem + ".XMP"):
        candidate = raw_path.with_name(name)
        if candidate.is_file() and not candidate.name.startswith("._"):
            return candidate
    return None


def sidecar_name(raw_path: Path) -> str:
    """Extension is replaced, not appended. DSC01234.ARW -> DSC01234.xmp. §4.2."""
    return raw_path.stem + ".xmp"


def destination_revision(raw: Path, *, allow_offline: bool = False) -> str:
    """Compare the original and adjacent metadata without reading the RAW again."""
    def stamp(path):
        info = path.lstat()
        return str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    existing = find_sidecar(raw)
    try:
        source = stamp(raw)
    except FileNotFoundError:
        if not allow_offline:
            raise
        source = (str(raw), None)
    state = [source, stamp(existing) if existing else None]
    return hashlib.sha256(json.dumps(state).encode()).hexdigest()


def staging_revision(dest: Path, source: str) -> tuple[str, str]:
    """Bind approval to this staging path, its contents and adjacent merge inputs."""
    if dest.is_symlink() or (dest.exists() and not dest.is_file()):
        raise OSError("Check the staging folder. A regular XMP file is required.")
    digest = hashlib.sha256(dest.read_bytes()).hexdigest() if dest.is_file() else ""
    state = [str(dest), source, digest]
    return hashlib.sha256(json.dumps(state).encode()).hexdigest(), digest


def write_sidecar(
    raw_path: Path,
    xmp_text: str,
    *,
    beside: bool,
    staging_dir: Path,
    backup_dir: Path,
    revision: str | None = None,
    staged_digest: str | None = None,
    before_replace=None,
) -> Path:
    raw_path = Path(raw_path)
    if beside:
        if not raw_path.is_file():
            raise OSError("Reconnect the original photo before writing beside it.")
        dest = find_sidecar(raw_path) or raw_path.with_name(sidecar_name(raw_path))
    else:
        staging_dir.mkdir(parents=True, exist_ok=True)
        dest = staging_dir / sidecar_name(raw_path)
    if revision is not None and destination_revision(raw_path, allow_offline=not beside) != revision:
        raise OSError("Original or XMP changed. Refresh the write plan.")
    if dest.is_symlink() or dest.resolve() == raw_path.resolve():
        raise OSError("This sidecar path is unsafe. Check the original folder.")
    def check_staged():
        if staged_digest is not None:
            if dest.is_symlink() or (hashlib.sha256(dest.read_bytes()).hexdigest() if dest.is_file() else "") != staged_digest:
                raise OSError("Staged metadata changed. Review this photo again.")

    check_staged()
    if dest.is_file():
        backup_dir.mkdir(parents=True, exist_ok=True)
        # Never replace an earlier backup. Repeated identical writes need no copy.
        backup = backup_dir / dest.name
        if backup.exists() and not filecmp.cmp(dest, backup, shallow=False):
            backup = backup_dir / f"{dest.stem}-{uuid.uuid4().hex}.xmp"
        if not backup.exists() and dest.read_bytes() != xmp_text.encode("utf-8"):
            with backup.open("xb") as output, dest.open("rb") as source:
                shutil.copyfileobj(source, output)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=dest.parent,
                                         suffix=".tmp", delete=False) as handle:
            temp = Path(handle.name)
            handle.write(xmp_text)
            handle.flush()
            os.fsync(handle.fileno())
        if revision is not None and destination_revision(raw_path, allow_offline=not beside) != revision:
            raise OSError("Original or XMP changed while saving. Refresh the write plan.")
        check_staged()
        if before_replace is not None:
            before_replace()
        os.replace(temp, dest)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return dest


def read_back(path: Path) -> dict:
    """ExifTool JSON read-back of a sidecar. Used by the round-trip test."""
    import subprocess

    proc = subprocess.run(
        ["exiftool", "-j", "-n", "-G1", str(path)],
        capture_output=True,
        check=False,
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode()[:400])
    payload = json.loads(proc.stdout.decode())
    return payload[0] if payload else {}


def _adobe_color(element):
    """Accept only a self-contained Adobe Color recipe, never unrelated metadata."""
    if element is None or element.tag != _q("crs", "Look"):
        return None
    names = {"Look", "Amount", "Group", "x-default", "Name", "Parameters", "CameraProfile",
             "ConvertToGrayscale", "LensBlur", "LookTable", "Version", "ProcessVersion",
             "ToneCurveName2012", "SupportsAmount", "SupportsMonochrome", "SupportsOutputReferred",
             "UUID", *TONE_CURVES}
    allowed = {_q("crs", k) for k in names} | {_q("rdf", k) for k in ("Description", "Seq", "li")}
    # Lightroom also writes RDF resources inline and scalar fields as
    # attributes. Normalize both forms before validating the allowlist.
    for node in list(element.iter()):
        if node.get(_q("rdf", "parseType")) == "Resource":
            del node.attrib[_q("rdf", "parseType")]
            children = list(node)
            node[:] = []
            ET.SubElement(node, _q("rdf", "Description")).extend(children)
        if node.tag == _q("rdf", "Description"):
            for key in list(node.attrib):
                if key in allowed and key.startswith("{"+NAMESPACES["crs"]+"}"):
                    ET.SubElement(node, key).text = node.attrib.pop(key)
    if element.findtext("rdf:Description/crs:Name", namespaces=NAMESPACES) != "Adobe Color":
        return None
    for node in element.iter():
        if node.tag not in allowed or node.attrib:
            return None
        value = (node.text or "").strip()
        if value not in ("", "Adobe Standard", "Adobe Color", "Profiles", "False", "True"):
            if not re.fullmatch(r'[A-F0-9]{32}|"?\d{1,3}(?:\.\d{1,4})?"?|\d{1,3}, ?\d{1,3}', value):
                return None
        node.text = value or None
        node.tail = None
    for node in element.iter(_q("rdf", "Description")):
        node[:] = sorted(node, key=lambda child: child.tag)
    return element


def personal_finish(text, values):
    from .personal_develop import STATIC

    result = {k: float(values[k]) for k in STATIC if k in values and math.isfinite(float(values[k]))}
    desc = _description(ET.fromstring(text))
    look = _adobe_color(desc.find(_q("crs", "Look")))
    if look is not None and values.get("CameraProfile") == "Adobe Standard":
        result["look"] = ET.tostring(look, encoding="unicode")
    curves = parse_tone_curves(text, strict=True)
    if curves:
        result["curves"] = {k: _curve_points(points) for k, points in curves.items()}
    return result


def add_personal_finish(text, finish):
    """Apply frozen personal settings to a new packet. Manual controls win."""
    from .personal_develop import STATIC, DETAIL

    root = ET.fromstring(text)
    desc = _description(root)
    for name in (*STATIC, *DETAIL[2:]):
        if name in finish and _q("crs", name) not in desc.attrib:
            value = float(finish[name])
            low = -100 if name.startswith(("Parametric", "SaturationAdjustment")) else 0
            if low <= value <= (150 if name == "Sharpness" else 100):
                _set_attr(desc, "crs", name, format_crs(name, value))
    if finish.get("look") and desc.find(_q("crs", "Look")) is None:
        look = _adobe_color(ET.fromstring(finish["look"]))
        if look is not None:
            desc.append(look)
    if finish.get("curves") and not parse_tone_curves(text):
        linear = True
        for name, points in finish["curves"].items():
            if name in TONE_CURVES:
                points = _curve_points(points)
                _set_curve(desc, name, points)
                linear &= points == ["0, 0", "255, 255"]
        _set_attr(desc, "crs", "ToneCurveName2012", "Linear" if linear else "Custom")
    return _serialize(root)
