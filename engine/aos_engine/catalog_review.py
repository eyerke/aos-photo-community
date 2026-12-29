"""Compare explicit Lightroom master records to disk without opening a writable DB."""
from __future__ import annotations

from contextlib import closing
import hashlib
import math
import re
from pathlib import Path
import sqlite3
import unicodedata

from aos_engine.catalog import CatalogError, closed_catalog_stamp
from aos_engine.develop_text import parse_develop_text
from aos_engine.xmp import (COLOR_EFFECTS, CROP_EDGES, HSL_BANDS, PARAMETRIC, REVIEW_ONLY, TONE_CURVES,
                            destination_revision,
                            find_sidecar, read_lightroom_sidecar)

CONTROLS = ("Exposure2012", "Temperature", "Tint", "Contrast2012", "Highlights2012",
            "Shadows2012", "Whites2012", "Blacks2012", "Vibrance", "Saturation",
            "Texture", "Clarity2012", "Dehaze")
COLOR_LABELS = {f"{control}Adjustment{band}": f"{band} {control.lower()}"
                for band in HSL_BANDS for control in ("Hue", "Saturation", "Luminance")}
CONTROLS += tuple(COLOR_LABELS)
OPTIONAL_ZERO = frozenset((*COLOR_LABELS, "Texture", "Dehaze", "Clarity2012"))


def _path_key(path):
    return unicodedata.normalize("NFC", str(path))


def _number(value):
    # Only expose bounded, finite numbers from known fields to the UI.
    return value if type(value) in (int, float) and -1e9 < value < 1e9 else None


LOCAL_EDITS = {
    "MaskGroupBasedCorrections", "PaintBasedCorrections",
    "GradientBasedCorrections", "CircularGradientBasedCorrections", "RetouchAreas",
    "RetouchInfo", "RedEyeAreas", "CorrectionMasks", "Masks", "LocalCorrections",
}
ANGLES = ("CropAngle", "StraightenAngle")
CROP = (*CROP_EDGES, *ANGLES)
CHECK_FIELDS = frozenset((*CONTROLS, "CustomTemperature", "CustomTint", *CROP, "HasCrop", *REVIEW_ONLY))
DEFAULT_EDGES = dict(CropLeft=0, CropTop=0, CropRight=1, CropBottom=1)


def _crop(values, present):
    """Compare normalized edges and rotation before any display clamping."""
    flag = str(values.get("HasCrop", "")).lower()
    edges = set(CROP_EDGES) & present
    if flag not in ("", "true", "false", "0", "1") or (edges and len(edges) != 4):
        return None
    if any(_number(values.get(key)) is None for key in CROP if key in present):
        return None
    result = {key: values.get(key, default) for key, default in DEFAULT_EDGES.items()}
    if not (0 <= result["CropLeft"] < result["CropRight"] <= 1
            and 0 <= result["CropTop"] < result["CropBottom"] <= 1):
        return None
    angle = values.get("CropAngle", values.get("StraightenAngle", 0))
    if abs(angle) > 45 or abs(angle-values.get("StraightenAngle", angle)) > .005001:
        return None
    if flag in ("true", "1") and not edges and not angle:
        return None
    if flag in ("false", "0") and (result != DEFAULT_EDGES or angle):
        return None
    return {**result, "Angle": angle}


def _compare_geometry(values, disk, fields, details):
    disk_values = dict(disk["crop_sliders"])
    if disk["has_crop"] is not None:
        disk_values["HasCrop"] = disk["has_crop"]
    left, right = _crop(values, set(values)), _crop(disk_values, fields)
    if left is None or right is None:
        return ["Unverified crop"]
    changes = []
    for key in left:
        # The XMP writer stores edges to six decimals and angles to two.
        tolerance = .005001 if key == "Angle" else .000000501
        if abs(left[key]-right[key]) > tolerance:
            label = key.replace("Crop", "Crop ").title()
            changes.append(label)
            details[label] = [left[key], right[key]]
    return changes


def _curve_points(tokens):
    # A missing channel is linear. A present, unsupported encoding needs review.
    if tokens is None:
        return (0, 0, 255, 255)
    if not 4 <= len(tokens) <= 512 or len(tokens) % 2:
        raise ValueError("Invalid curve length")
    points = tuple(float(t) for t in tokens)
    if any(not 0 <= p <= 255 for p in points) or any(x >= y for x, y in zip(points[::2], points[2::2])):
        raise ValueError("Invalid tone curve")
    return points


def _curve_changes(values, disk):
    issues = []
    for key in TONE_CURVES:
        label = key.removeprefix("ToneCurvePV2012") or "Composite"
        try:
            catalog = values[key].strip().removesuffix(",").split(",") if key in values else None
            xmp = None
            if key in disk:
                pairs = [item.split(",") for item in disk[key]]
                if any(len(pair) != 2 for pair in pairs):
                    raise ValueError("Invalid XMP point")
                xmp = [item for pair in pairs for item in pair]
            if _curve_points(catalog) != _curve_points(xmp):
                issues.append(label + " curve")
        except ValueError:
            issues.append("Unverified " + label.lower() + " curve")
    return issues


def _integer(value, low, high):
    if isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]{1,10}(?:[.]0+)?", value):
        value = float(value)
    if type(value) in (int, float) and low <= value <= high and int(value) == value:
        return int(value)
    return None


def _parametric(values):
    result = {}
    for key, (_, neutral) in PARAMETRIC.items():
        value = _integer(values.get(key, neutral), -100, 100)
        if value is None:
            return None
        result[key] = int(value)
    if not (0 < result["ParametricShadowSplit"] < result["ParametricMidtoneSplit"]
            < result["ParametricHighlightSplit"] < 100):
        return None
    return result


def _develop_changes(values, packet, details):
    changes = []
    left, right = _parametric(values), _parametric(packet)
    if left is None or right is None:
        changes.append("Unverified parametric curve")
    else:
        for key, (label, _) in PARAMETRIC.items():
            if left[key] != right[key]:
                changes.append(label)
                details[label] = [left[key], right[key]]

    for key, (label, neutral, low, high) in COLOR_EFFECTS.items():
        if key not in values and key not in packet:
            continue
        a = _integer(values.get(key, neutral), low, high)
        b = _integer(packet.get(key, neutral), low, high)
        if a is None or b is None or a != b:
            changes.append(label)
            details[label] = [a, b]
    # Seeds determine the grain pattern only when grain is enabled. No
    # neutral seed can be inferred when only one application supplied it.
    if any(_integer(side.get("GrainAmount"), 0, 100) for side in (values, packet)):
        if "GrainSeed" in values or "GrainSeed" in packet:
            seeds = [_integer(side.get("GrainSeed"), 0, 2_147_483_647) for side in (values, packet)]
            if None in seeds or seeds[0] != seeds[1]:
                changes.append("Grain pattern needs review")

    # Never send free-form profile names, paths or digests to the browser.
    profile = values.get("CameraProfile")
    adjacent = packet.get("CameraProfile")
    if profile is not None or adjacent not in (None, "Adobe Standard"):
        if not isinstance(profile, str) or not profile.strip() or profile != adjacent:
            changes.append("Camera profile")
    key = "CameraProfileDigest"
    if key in values or key in packet:
        digests = (values.get(key), packet.get(key))
        if (not all(isinstance(d, str) and re.fullmatch(r"[a-fA-F0-9]{32}", d) for d in digests)
                or digests[0].lower() != digests[1].lower()):
            changes.append("Camera profile digest")
    return changes


def _differences(raw, record, details):
    side = find_sidecar(raw)
    if not side:
        return ["No adjacent XMP"]
    if side.is_symlink():
        return ["Linked XMP"]
    try:
        fields = set()
        disk = read_lightroom_sidecar(side, review_fields=fields)
    except (OSError, ValueError, OverflowError):
        disk = None
    if not disk:
        return ["Unreadable XMP"]
    changes = []
    for field in ("rating", "pick"):
        if (record[field] or 0) != (disk[field] or 0):
            changes.append(field.capitalize())
            details[field.capitalize()] = [_number(record[field] or 0), _number(disk[field] or 0)]
    text = record["settings"]
    values, tables = {}, set()
    if text:
        try:
            if isinstance(text, str):
                values = parse_develop_text(text, populated_tables=tables, check_fields=CHECK_FIELDS,
                                            capture_tables=frozenset((*TONE_CURVES, "Look")))
        except ValueError:
            return [*changes, "Unrecognized settings"]
        if not CHECK_FIELDS.intersection(values) and not tables.intersection(TONE_CURVES):
            changes.append("Unrecognized settings")
        for name in CONTROLS:
            key = name if name in values else "Custom" + name if name in ("Temperature", "Tint") else None
            if key not in values:
                if name not in COLOR_LABELS or name not in fields:
                    continue
                # A removed mixer adjustment can still be present on disk.
                value = 0
            else:
                value = values[key]
            actual = disk["sliders"].get(name)
            # Lightroom can omit neutral color and detail controls from XMP.
            if actual is None and name not in fields and name in OPTIONAL_ZERO and _number(value) == 0:
                continue
            if (type(value) not in (int, float) or actual is None or not -1e9 < value < 1e9
                    or not math.isclose(value, actual, rel_tol=0, abs_tol=0.00001)):
                label = COLOR_LABELS.get(name, name.removesuffix("2012"))
                changes.append(label)
                details[label] = [_number(value), _number(actual)]
    changes.extend(_develop_changes(values, disk["develop_fields"], details))
    # A named creative look can override a matching base camera profile.
    # Read its identity flags only. Nested sliders must never become global.
    if "Look" in fields or "Look" in tables:
        try:
            identity = frozenset(("Name", "UUID", "Amount", "Group", "SupportsAmount"))
            look = parse_develop_text("s = {" + values.get("Look", "") + "}", check_fields=identity)
            if "Look" in fields or identity.intersection(look):
                changes.append("Creative profile needs review")
        except ValueError:
            changes.append("Creative profile needs review")
    changes.extend(_compare_geometry(values, disk, fields, details))
    changes.extend(_curve_changes(values, disk["curves"]))
    if LOCAL_EDITS.intersection(tables | fields | {key for key, value in values.items() if value}):
        changes.append("Local edits need review")
    return changes


def read_masters(path, frames, expected=None):
    """Read only matching master records, with a stamp for a final recheck."""
    src, stamp = closed_catalog_stamp(path)
    token = hashlib.sha256(repr(stamp).encode()).hexdigest()
    if expected is not None and token != expected:
        raise CatalogError("E-CAT-03", "The catalog changed. Check it again before writing.")
    matches = {_path_key(Path(f["path"])): [] for f in frames}
    try:
        with closing(sqlite3.connect(src.as_uri()+"?mode=ro&immutable=1", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA query_only=ON")
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(Adobe_images)")}
            masters = "WHERE i.masterImage IS NULL" if "masterImage" in cols else ""
            rows = conn.execute("""
                SELECT i.id_local, i.rating, i.pick, rf.absolutePath, fo.pathFromRoot, lf.baseName, lf.extension
                FROM Adobe_images i JOIN AgLibraryFile lf ON lf.id_local=i.rootFile
                JOIN AgLibraryFolder fo ON fo.id_local=lf.folder
                JOIN AgLibraryRootFolder rf ON rf.id_local=fo.rootFolder
            """ + masters)
            for row in rows:
                folder = row["pathFromRoot"] or ""
                name = f"{row['baseName']}.{row['extension']}"
                if not row["absolutePath"] or Path(folder).is_absolute() or "/" in name:
                    continue
                key = _path_key(Path(row["absolutePath"]) / folder / name)
                if key in matches:
                    matches[key].append(dict(row))
            # Fetch only the requested masters in bounded batches.
            selected = {rows[0]["id_local"]: rows[0] for rows in matches.values() if len(rows) == 1}
            selected_ids = list(selected)
            for offset in range(0, len(selected_ids), 500):
                ids = selected_ids[offset:offset+500]
                query = "SELECT image, text FROM Adobe_imageDevelopSettings WHERE image IN (" + ",".join("?" for _ in ids) + ")"
                for row in conn.execute(query, ids):
                    record = selected[row["image"]]
                    if "settings" in record:
                        raise CatalogError("E-CAT-03", "Multiple develop records found. Check the catalog.")
                    record["settings"] = row["text"]
    except (sqlite3.Error, TypeError, ValueError) as exc:
        raise CatalogError("E-CAT-03", "Couldn’t read this Lightroom catalog. Check its format.") from exc

    return src, stamp, token, matches


def compare_catalog(path, frames, expected=None):
    """Read only selected paths' develop blobs. Never guess from a basename."""
    src, stamp, token, matches = read_masters(path, frames, expected)
    items = {}
    comparisons = {}
    for frame in frames:
        path = Path(frame["path"])
        found = matches[_path_key(path)]
        details = {}
        try:
            if not found:
                problems = ["No matching original"]
            elif len(found) != 1:
                problems = ["Multiple master records"]
            elif not frame.get("revision") or destination_revision(path) != frame["revision"]:
                problems = ["Original or XMP changed"]
            else:
                found[0].setdefault("settings", None)
                problems = _differences(path, found[0], details)
                if destination_revision(path) != frame["revision"]:
                    problems = ["Original or XMP changed"]
        except OSError:
            problems = ["Original unavailable"]
        items[frame["id"]] = problems
        if details and all(field in problems for field in details):
            comparisons[frame["id"]] = details

    def recheck():
        try:
            if closed_catalog_stamp(str(src))[1] != stamp:
                raise OSError("Catalog changed. Check the catalog again.")
        except CatalogError as exc:
            raise OSError(exc.message) from exc

    recheck()
    return {"revision": token, "issues": items, "comparisons": comparisons}, recheck
