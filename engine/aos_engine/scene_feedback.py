"""Explicit, read-only Lightroom return analysis. No writes to active styles."""
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import median
from xml.etree import ElementTree as ET

from . import catalog_review, portrait_lightroom as lr, scene_studio as studio, xmp
from .catalog import CatalogError, closed_catalog_stamp
from .learning import LIMITS
from .portrait_benchmark import digest
from .portrait_desk import _file, _folder, _hash, _locked, _sheet, _sidecar
from .training_edits import from_catalog

EPSILON = {"Exposure2012": .015, "Temperature": 20}


def learn(samples):
    """One vote per lighting sequence. Reserve the last sequences for validation."""
    families = defaultdict(lambda: defaultdict(list))
    for row in samples:
        families[row['camera'], row['scene']][row['group']].append(row)
    offers = []
    for (camera, scene), sequences in sorted(families.items()):
        groups = list(sequences.values())
        if len(groups) < 7:
            continue
        cut = len(groups)-max(2, math.ceil(len(groups)*.25))
        for field in studio.BOUNDS:
            values = []
            for group in groups:
                nums = [r['values'][field] for r in group if field in r['values']]
                values.append(median(nums) if nums else None)
            train = [v for v in values[:cut] if v is not None]
            test = [v for v in values[cut:] if v is not None]
            if len(train) < 5 or len(test) < 2:
                continue
            center = median(train)
            if sum(x*center > 0 for x in train) < .75*len(train):
                continue
            limit = LIMITS[field]
            move = round(max(-limit, min(limit, center)) * len(train)/(len(train)+5),
                         2 if field == "Exposure2012" else 0)
            before = sum(map(abs, test))/len(test)
            after = sum(abs(v-move) for v in test)/len(test)
            improved = sum(abs(v-move) < abs(v)-1e-9 for v in test)
            # Never let an average hide harm to a held lighting sequence.
            if (not move or after >= before*.9 or improved <= len(test)/2
                    or any(abs(v-move) > abs(v)+1e-9 for v in test)):
                continue
            offers.append(dict(camera=camera, scene=scene, field=field, change=move,
                               trained=len(train), held=len(test), improved=improved, before=round(before, 3),
                               after=round(after, 3)))
    return offers


def _read_return(data):
    # Lightroom may preserve vendor markers, even when it changes settings.
    values = studio.settings(data)
    attrs = xmp._properties(data.decode("utf-8-sig"))
    if (str(attrs.get(('crs', 'ConvertToGrayscale'), '')).lower() in ('true', '1')
            or ('crs', 'PresetType') in attrs
            or str(attrs.get(('crs', 'HasSettings'), '')).lower() in ('false', '0')):
        return {}
    if str(attrs.get(('crs', 'WhiteBalance'), '')).lower() == "as shot":
        values.pop("Temperature", None)
        values.pop("Tint", None)
    return values


def scan(desk, key, revision, catalog=None, progress=lambda *_: None):
    folder, source = desk.folder(key), desk.source(key)
    if not source:
        raise ValueError("Reconnect the original folder.")
    with _locked(source), _locked(folder):
        manifest, current, *_ = _sheet(folder)
        rows = manifest["records"]
        log = lr._load(folder)
        if (not log or log['phase'] != 'ready' or log['source'] != str(source)
                or manifest['profile'] not in desk.profiles()[0] or current != revision
                or [x['raw'] for x in log['items']] != [r['raw'] for r in rows]):
            raise ValueError("A verified Lightroom export from this review is required.")
        pairs = lr._inventory(source, rows)
        if catalog:
            catalog_path, stamp, _, matches = catalog_review.read_masters(
                catalog, [dict(path=str(raw)) for raw, _ in pairs])
        groups = {r['raw']: i for i, group in enumerate(studio.groups(rows)) for r in group}
        samples, changes, skipped, stamps = [], [], 0, []
        for index, (row, (raw, path), item) in enumerate(zip(rows, pairs, log['items'], strict=True)):
            progress(index/len(rows), f"Checking {index+1} of {len(rows)}")
            if lr._key(item['name']) != lr._key(path.name):
                raise ValueError("Folder changed")
            if row["vote"] == "skip":
                skipped += 1
                continue
            raw_stamp = lr._stamp(raw)
            if digest(raw) != row['raw'] or lr._stamp(raw) != raw_stamp:
                raise ValueError("Original changed")
            stamps.append((raw, raw_stamp))
            baseline = studio.settings(_sidecar(folder, row).read_bytes())
            try:
                if catalog:
                    found = matches[catalog_review._path_key(raw)]
                    if len(found) != 1 or not found[0].get('settings'):
                        skipped += 1
                        continue
                    returned = from_catalog(found[0]['settings']).values
                else:
                    if not path.exists():
                        skipped += 1
                        continue
                    stamps.append((path, lr._stamp(path)))
                    data = lr._read(path)
                    checksum = _hash(data)
                    if checksum != item["after"] and checksum == item["before"]:
                        # A backup restored outside the app is not feedback.
                        skipped += 1
                        continue
                    returned = baseline if checksum == item["after"] else _read_return(data)
                if 'Exposure2012' not in returned or 'Exposure2012' not in baseline:
                    skipped += 1
                    continue
                delta = {}
                for field in baseline.keys() & returned.keys():
                    change = returned[field]-baseline[field]
                    delta[field] = round(change, 2) if abs(change) >= EPSILON.get(field, .5) else 0
            except (ValueError, ET.ParseError, TypeError, OverflowError):
                skipped += 1
                continue
            if row.get('time'):
                samples.append(dict(scene=row['scene'], camera=row['camera'],
                                    group=groups[row['raw']], values=delta))
            diff = {k: v for k, v in delta.items() if v}
            if diff:
                changes.append(dict(raw=row['raw'], values=diff))
        if catalog and closed_catalog_stamp(str(catalog_path))[1] != stamp:
            raise CatalogError("E-CAT-03", "Close Lightroom and check the catalog again.")
        if (desk.source(key) != source or lr._load(folder) != log or _sheet(folder)[1] != revision
                or any(lr._stamp(path) != before for path, before in stamps)):
            raise ValueError("Review or source changed during the scan.")
        samples.sort(key=lambda r: r['group'])
        return dict(total=len(rows), skipped=skipped, changed=changes, offers=learn(samples),
                    input="Catalog" if catalog else "XMP", receipt=log["id"])


def remember(desk, key, revision, offer, receipt):
    """Save a local trial only. It is never auto-applied."""
    folder = desk.folder(key)
    with _locked(folder):
        manifest, current, *_ = _sheet(folder)
        log = lr._load(folder)
        if revision != current or not log or log['phase'] != 'ready' or receipt != log['id']:
            raise ValueError("Export changed")
        path = _folder(desk.reviews)/'.scene-lessons'
        path.mkdir(mode=0o700, exist_ok=True)
        payload = json.dumps(dict(profile=manifest['profile'], offer=offer,
                                  source=key), sort_keys=True, allow_nan=False).encode()
        file = _folder(path)/(_hash(payload)+'.json')
        if not file.exists():
            lr._write_new(file, payload)
        if _file(file).read_bytes() != payload:
            raise ValueError("Invalid trial")
        return _hash(payload)


def lessons(desk, profile):
    path = desk.reviews/'.scene-lessons'
    result = []
    if path.exists():
        for file in _folder(path).glob('*.json'):
            data = _file(file).read_bytes()
            if _hash(data) != file.stem:
                raise ValueError("Trial changed")
            item = json.loads(data)
            if item["profile"] == profile:
                result.append(dict(id=file.stem, **item['offer']))
    return result
