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
        if prefix != "xml":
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


def _description(root: ET.Element) -> ET.Element:
    found = list(root.iter(_q("rdf", "Description")))
    if not found:
        raise ValueError("XMP has no rdf:Description")
    return found[0]


def _serialize(root: ET.Element) -> str:
    body = ET.tostring(root, encoding="unicode")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n"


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
    merged = _bag_words(desc, tag)
    for word in keywords:
        text = str(word)
        if text and text not in merged:
            merged.append(text)
    for child in list(desc):
        if child.tag == tag:
            desc.remove(child)
    bag = ET.SubElement(desc, tag)
    container = ET.SubElement(bag, _q("rdf", "Bag"))
    for word in merged:
        item = ET.SubElement(container, _q("rdf", "li"))
        item.text = word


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
    desc = _description(root)
    _apply_sliders(desc, sliders, process_version)
    if cull or preset_ref or prediction_id:
        _apply_cull(desc, cull or {}, preset_ref, prediction_id)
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
    """Read crs: attributes back out of a sidecar we wrote."""
    return dict(re.findall(r'\bcrs:([A-Za-z0-9]+)="([^"]*)"', text))


def parse_tone_curves(text: str) -> dict[str, list[str]]:
    _register(text)
    root = ET.fromstring(text)
    found = {}
    for name in TONE_CURVES:
        nodes = list(root.iter(_q("crs", name)))
        if not nodes:
            continue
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


_ATTR = re.compile(r'\b([A-Za-z][\w.-]*):([A-Za-z][\w.-]*)="([^"]*)"')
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


def read_lightroom_sidecar(path: Path) -> dict | None:
    """Develop sliders, crop, rating, label, and pick from a sidecar beside a raw.

    ``photoshop:Urgency`` is used as the pick only when it is -1, 0, or 1 and
    ``xmpDM:pick`` is absent. Missing files return None.
    """
    path = Path(path)
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    attrs: dict[tuple[str, str], str] = {}
    for prefix, local, value in _ATTR.findall(text):
        attrs[(prefix, local)] = value
    sliders: dict[str, float] = {}
    for name in _DEVELOP:
        raw = attrs.get(("crs", name))
        if raw in (None, ""):
            continue
        try:
            sliders[name] = float(raw)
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
    from aos_engine.geometry import recipe_from_lightroom

    return {
        "sliders": {name: value for name, value in sliders.items() if name not in {"CropTop", "CropLeft", "CropBottom", "CropRight", "CropAngle", "StraightenAngle"}},
        "crop_sliders": {name: sliders[name] for name in ("CropTop", "CropLeft", "CropBottom", "CropRight", "CropAngle", "StraightenAngle") if name in sliders},
        "recipe": recipe_from_lightroom(sliders, orientation),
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
    except ValueError:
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


def destination_revision(raw: Path) -> str:
    """Compare the original and adjacent metadata without reading the RAW again."""
    def stamp(path):
        info = path.lstat()
        return str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    existing = find_sidecar(raw)
    state = [stamp(raw), stamp(existing) if existing else None]
    return hashlib.sha256(json.dumps(state).encode()).hexdigest()


def write_sidecar(
    raw_path: Path,
    xmp_text: str,
    *,
    beside: bool,
    staging_dir: Path,
    backup_dir: Path,
    revision: str | None = None,
) -> Path:
    raw_path = Path(raw_path)
    if beside:
        if not raw_path.is_file():
            raise OSError("Reconnect the original photo before writing beside it.")
        dest = find_sidecar(raw_path) or raw_path.with_name(sidecar_name(raw_path))
    else:
        staging_dir.mkdir(parents=True, exist_ok=True)
        dest = staging_dir / sidecar_name(raw_path)
    if revision is not None and destination_revision(raw_path) != revision:
        raise OSError("Original or XMP changed. Refresh the write plan.")
    if dest.is_symlink() or dest.resolve() == raw_path.resolve():
        raise OSError("This sidecar path is unsafe. Check the original folder.")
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
        if revision is not None and destination_revision(raw_path) != revision:
            raise OSError("Original or XMP changed while saving. Refresh the write plan.")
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
