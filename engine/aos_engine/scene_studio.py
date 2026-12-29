"""Local, non-destructive scene adjustments for calibrated portrait reviews."""
import csv
from datetime import datetime
import json
import math
from pathlib import Path
import shutil
import tempfile
import uuid
from xml.etree import ElementTree as ET

from . import portrait_feedback, portrait_lightroom as lr, scene_previews, xmp
from .portrait_benchmark import digest
from .portrait_desk import _file, _folder, _hash, _locked, _render, _sheet, _sidecar
from .rename import _move

# Global Camera Raw fields only. Never transplant another frame's crop or masks.
BOUNDS = {
    "Exposure2012": (-5, 5, 2), "Temperature": (2000, 50000, 2400),
    "Tint": (-150, 150, 35), "Contrast2012": (-100, 100, 40),
    "Highlights2012": (-100, 100, 55), "Shadows2012": (-100, 100, 55),
    "Texture": (-100, 100, 35), "Clarity2012": (-100, 100, 35),
}


def _time(r):
    try:
        return datetime.fromisoformat(r.get('time') or '').timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def groups(records):
    """Limit each suggestion to a short stretch in the same camera and light."""
    result = []
    for row in sorted(records, key=lambda r: (_time(r) or 0, r['name'])):
        current = result[-1] if result else []
        first = current[0] if current else None
        t = _time(row)
        if (not first or t is None or _time(first) is None or len(current) >= 18
                or first['camera'] != row['camera'] or first['scene'] != row['scene']
                or t - _time(first) > 180 or t - _time(current[-1]) > 65
                or abs(first['temperature'] - row['temperature']) > 750
                or abs(first['exposure'] - row['exposure']) > 1.35):
            result.append([])
        result[-1].append(row)
    return result


def _region(stats):
    return stats["face"] if stats["face"] else [stats["light"], *stats["color"]]


def adapt(reference, sample, changes):
    """Return relative adjustments. Absorb only part of the measured difference."""
    a, b = _region(reference), _region(sample)
    if bool(reference["face"]) != bool(sample["face"]):
        return {}
    if abs(a[0]-b[0]) > 24 or math.dist(a[1:], b[1:]) > 24:
        return {}
    moves = changes.copy()
    for name, difference, factor in (
            ("Exposure2012", a[0]-b[0], .022),
            ("Temperature", a[2]-b[2], 22),
            ("Tint", a[1]-b[1], .55)):
        step = moves.get(name, 0)
        if not step:
            continue
        limit = abs(step)*.6
        value = step + min(limit, max(-limit, difference*factor))
        if name == "Exposure2012" and value > 0:
            # Protect brighter frames with little remaining highlight headroom.
            value *= max(.25, 1 - max(0, sample["clip"]-reference["clip"])*4)
        cap = BOUNDS[name][2]
        moves[name] = round(min(cap, max(-cap, value)), 2 if name == "Exposure2012" else 0)
    return {k: v for k, v in moves.items() if v}


def settings(packet):
    try:
        lr._xml(packet)
    except ET.ParseError as exc:
        raise ValueError("Malformed XMP") from exc
    fields = xmp._properties(packet.decode("utf-8-sig"))
    result = {}
    for k, (lo, hi, _) in BOUNDS.items():
        v = fields.get(("crs", k))
        if v is not None:
            number = float(v)
            if not math.isfinite(number) or not lo <= number <= hi:
                raise ValueError("Unsupported setting")
            result[k] = number
    return result


def adjust(packet, changes):
    """Rebind the verified native finish to the new global values only."""
    source = settings(packet)
    text = packet.decode("utf-8-sig")
    props = xmp._properties(text)
    native = xmp._native_finish(props)
    if ("aos", "RenderV1") in props and not native:
        raise ValueError("Invalid native finish")
    root, owners = lr._xml(packet)
    effective = {}
    for k, step in changes.items():
        if (k not in source or not math.isfinite(step) or abs(step) > BOUNDS[k][2]):
            raise ValueError("Invalid adjustment")
        lo, hi, _ = BOUNDS[k]
        value = round(min(hi, max(lo, source[k]+step)), 2 if k == 'Exposure2012' else 0)
        if value == source[k]:
            continue
        tag = xmp._q('crs', k)
        out = f'{value:+.2f}' if k == 'Exposure2012' else str(int(value))
        n = 0
        for owner in owners:
            if tag in owner.attrib:
                owner.set(tag, out)
                n += 1
            for node in owner.findall(tag):
                node.text = out
                n += 1
        if n != 1:
            raise ValueError("Ambiguous field")
        effective[k] = round(value-source[k], 2)
    if not effective:
        return packet, {}
    for owner in owners:
        for field in ("PredictionId", "StylePreset"):
            tag = xmp._q("aos", field)
            owner.attrib.pop(tag, None)
            for child in owner.findall(tag):
                owner.remove(child)
    result = xmp._serialize(root)
    if native:
        result = xmp.write_native_finish(result, [{"source": "xmp", "native_finish": native}], 1)
        if xmp._native_finish(xmp._properties(result)) != native:
            raise ValueError("Lost native calibration")
    return result.encode(), effective


def study(desk, key, record):
    data = scene_previews.fetch(desk, key, record)
    return scene_previews.measure(data)


def plan(desk, key, anchor, moves):
    rows = desk.open(key)['records']
    row = next((r for r in rows if r['raw'] == anchor), None)
    if row is None:
        raise ValueError("Unknown reference")
    if row["vote"] in ("keep", "skip"):
        raise ValueError("Protected decision")
    scene = next(g for g in groups(rows) if row in g)
    folder = desk.folder(key)
    _, moves = adjust(_sidecar(folder, row).read_bytes(), moves)
    if not moves:
        return {}
    if len(scene) == 1:
        return {anchor: moves}
    sample = study(desk, key, row)
    result = {anchor: moves}
    for r in scene:
        if r == row or r["vote"] in ("keep", "skip"):
            continue
        change = adapt(sample, study(desk, key, r), moves)
        if change:
            _, applied = adjust(_sidecar(folder, r).read_bytes(), change)
            if applied:
                result[r['raw']] = applied
    return result


def render(desk, key, raw, moves):
    record = next((r for r in desk.open(key)["records"] if r["raw"] == raw), None)
    if not record:
        raise ValueError("Unknown photo")
    folder = desk.folder(key)
    source = desk.source(key)
    if not source:
        raise ValueError("Disconnected")
    packet, _ = adjust(_sidecar(folder, record).read_bytes(), moves)
    # Use the same renderer and orientation rules as the saved review, with
    # just one private sidecar. No dress rehearsal writes beside an original.
    with scene_previews._RENDER, tempfile.TemporaryDirectory(dir=folder) as tmp:
        p = Path(tmp)
        (p/"XMP").mkdir()
        (p/"XMP"/Path(record["name"]).with_suffix(".xmp")).write_bytes(packet)
        return _render(source, p, dict(record, xmp=_hash(packet)))["after"]


def identities(desk, key, edits):
    source = desk.source(key)
    if not source:
        raise ValueError("Missing source")
    manifest = _sheet(desk.folder(key))[0]
    return {row["raw"]: scene_previews.cache_path(desk, source, row)
            for row in manifest["records"] if row["raw"] in edits}


def save(desk, key, revision, edits, expected=None):
    """Publish a complete new review atomically, outside the frozen batch."""
    folder = desk.folder(key)
    source = desk.source(key)
    if not source or not edits:
        raise ValueError("Missing edits or originals")
    root = _folder(desk.reviews)
    with _locked(folder), tempfile.TemporaryDirectory(dir=root) as tmp:
        review, current, *_ = _sheet(folder)
        if revision != current:
            raise ValueError("Stale review")
        stamps = identities(desk, key, edits)
        if expected is not None and stamps != expected:
            raise ValueError("Preview expired")
        profile = desk.profiles()[0][review["profile"]]
        rows = review["records"]
        if not edits.keys() <= {r["raw"] for r in rows}:
            raise ValueError("Unknown original")
        name = folder.name.split(" · Scene ")[0][:58] + " · Scene " + uuid.uuid4().hex[:6]
        dest = root/name
        new_key = _hash(str(dest).encode())[:24]
        build = Path(tmp)/"batch"
        (build/"XMP").mkdir(parents=True)
        changed = 0
        for r in rows:
            r.pop('scene_adjusted', None)
            side = _sidecar(folder, r)
            path = build/"XMP"/side.name
            if r["raw"] in edits:
                if r["vote"] in ("keep", "skip"):
                    raise ValueError("Protected decision")
                if digest(_file(source/r['name'])) != r['raw']:
                    raise ValueError("Different original")
                packet, delta = adjust(side.read_bytes(), edits[r["raw"]])
                if not delta:
                    raise ValueError("No effective change")
                path.write_bytes(packet)
                r.update(xmp=_hash(packet), exposure=round(r["exposure"]+delta.get("Exposure2012", 0), 2),
                         temperature=r['temperature']+delta.get("Temperature", 0),
                         scene_adjusted=True, priority="First", reasons=["Review the scene adjustment"], drift={}, peers=[])
                changed += 1
            else:
                shutil.copyfile(side, path)
        # Keep decisions on untouched photos. Reopen only the adjusted frames.
        votes = {r['raw']: r['vote'] for r in rows if r['raw'] not in edits and r['vote']}
        for row in rows:
            row.pop('vote')
        portrait_feedback.make_sheet(build, _file(desk.archive/"Originals"/(profile+".json")), rows)
        if votes:
            sheet = build/"Review.csv"
            with sheet.open(encoding="utf-8-sig", newline="") as stream:
                data = list(csv.reader(stream))
            for row in data[1:]:
                row[data[0].index('Decision')] = votes.get(row[data[0].index('ID')], '').title()
            with sheet.open('w', encoding="utf-8-sig", newline="") as stream:
                csv.writer(stream).writerows(data)
        (build/"Scene.json").write_text(json.dumps({"parent": key, "changed": changed}))
        _sheet(build)
        if (_sheet(folder)[1] != revision or desk.source(key) != source
                or identities(desk, key, edits) != stamps):
            raise ValueError("Review changed")
        pointer = root/("."+new_key+".source")
        lr._write_new(pointer, str(source).encode())
        try:
            _move(build, dest)
        except BaseException:
            pointer.unlink(missing_ok=True)
            raise
        return dict(key=new_key, changed=changed)
