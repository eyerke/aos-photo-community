"""Compare explicit Lightroom master records to disk without opening a writable DB."""
from __future__ import annotations

from contextlib import closing
import hashlib
import math
from pathlib import Path
import sqlite3
import unicodedata

from aos_engine.catalog import CatalogError, closed_catalog_stamp
from aos_engine.develop_text import parse_develop_text
from aos_engine.xmp import destination_revision, find_sidecar, read_lightroom_sidecar

CONTROLS = ("Exposure2012", "Temperature", "Tint", "Contrast2012", "Highlights2012",
            "Shadows2012", "Whites2012", "Blacks2012", "Vibrance", "Saturation")


def _path_key(path):
    return unicodedata.normalize("NFC", str(path))


def _number(value):
    # Only expose bounded, finite numbers from known fields to the UI.
    return value if type(value) in (int, float) and -1e9 < value < 1e9 else None


def _differences(raw, record, details):
    side = find_sidecar(raw)
    if not side:
        return ["No adjacent XMP"]
    if side.is_symlink():
        return ["Linked XMP"]
    try:
        disk = read_lightroom_sidecar(side)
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
    if text:
        values = parse_develop_text(text) if isinstance(text, str) else {}
        if not any(name in values for name in (*CONTROLS, "CustomTemperature", "CustomTint")):
            changes.append("Unrecognized settings")
        for name in CONTROLS:
            key = name if name in values else "Custom" + name if name in ("Temperature", "Tint") else None
            if key not in values:
                continue
            value = values[key]
            actual = disk["sliders"].get(name)
            if (type(value) not in (int, float) or actual is None or not -1e9 < value < 1e9
                    or not math.isclose(value, actual, rel_tol=0, abs_tol=0.00001)):
                label = name.removesuffix("2012")
                changes.append(label)
                details[label] = [_number(value), _number(actual)]
    return changes


def compare_catalog(path, frames, expected=None):
    """Read only selected paths' develop blobs. Never guess from a basename."""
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
