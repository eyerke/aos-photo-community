"""Private Mac review workspace. Originals, measurements and versions are read-only."""
from collections import OrderedDict
from contextlib import contextmanager
import csv
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading

from . import portrait_feedback as feedback, portrait_versions as versions
from .faces import calibrated_faces
from .portrait_benchmark import digest, validate_split


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _replace(path, data, expected=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            if expected is not None and path.read_bytes() != expected:
                raise ValueError("Review changed")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def _folder(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Expected a local folder")
    return path


def _file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular file")
    return path


def _sidecar(folder, record):
    side = _folder(folder/'XMP') / Path(record['name']).with_suffix('.xmp')
    if digest(_file(side)) != record['xmp']:
        raise ValueError("Prediction changed")
    return side


def _sheet(folder):
    report = _file(folder/'Review.json').read_bytes()
    review = json.loads(report)
    records = review['records']
    if review['version'] != 1 or len({r['name'].casefold() for r in records}) != len(records):
        raise ValueError("Invalid manifest")
    validate_split([r['raw'] for r in records], [], [])
    validate_split([review['profile']], [], [])
    index = {r['raw']: r for r in records}
    csv_bytes = _file(folder/'Review.csv').read_bytes()
    reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8-sig"), newline=""), strict=True)
    fields = reader.fieldnames or []
    if len(set(fields)) != len(fields) or not {'Decision', 'Photo', 'ID'}.issubset(fields):
        raise ValueError("Invalid review columns")
    rows = {}
    for row in reader:
        key = row['ID']
        if key not in index or key in rows or None in row or None in row.values():
            raise ValueError("Unknown, incomplete or repeated review row")
        record = index[key]
        name = record['name']
        vote = row['Decision'].strip().lower()
        if (Path(name).name != name or Path(name).suffix.lower() != '.arw'
                or row['Photo'] != feedback._cell(name) or vote not in ('', 'keep', 'adjust', 'skip')):
            raise ValueError("Invalid review decision")
        record['vote'] = vote
        rows[key] = row
    if rows.keys() != index.keys():
        raise ValueError("Incomplete sheet")
    revision = _hash(report + csv_bytes)
    return review, revision, rows, fields, csv_bytes


def _stats(profile, records):
    votes = [dict(profile=profile, raw=r['raw'], vote=r['vote'], camera=r['camera'],
                  scene=r['scene'], delta={}) for r in records if r['vote']]
    return feedback.learn(votes)


@contextmanager
def _locked(folder):
    lock = os.open(_folder(folder), os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock)


def _review_orientation(raw, prediction):
    """Only inherit the display orientation that Finish in Lightroom preserves."""
    from . import xmp
    previous = xmp.find_sidecar(raw)
    if previous is None:
        return None
    for path in (prediction, previous):
        try:
            if _file(path).stat().st_size > 64 * 1024 * 1024:
                return None
            text = path.read_text(encoding='utf-8-sig')
            if '<!DOCTYPE' in text or '<!ENTITY' in text:
                return None
            value = xmp._properties(text).get(('tiff', 'Orientation'))
            if value is not None:
                # A rotation in the saved prediction is already applied by the importer.
                return int(value) if path == previous and value in tuple('12345678') else None
        except (OSError, ValueError):
            return None
    return None


@calibrated_faces()
def _render(source, folder, record):
    # Use exactly the same isolated XMP re-import and renderer as the batch audit.
    from scripts.portrait_session import measure, reopen
    from .service import Engine
    from .geometry import apply_geometry, apply_portrait_preview, recipe_from_lightroom, relative_orientation
    from PIL import Image
    import numpy as np

    with tempfile.TemporaryDirectory() as work:
        engine = Engine(Path(work)/'review')
        pairs = Path(work)/'pairs'
        pairs.mkdir()
        raw = pairs/record['name']
        side = raw.with_suffix('.xmp')
        shutil.copyfile(_file(source/raw.name), raw)
        shutil.copyfile(_sidecar(folder, record), side)
        if digest(raw) != record['raw'] or digest(side) != record['xmp']:
            raise ValueError("This RAW does not match the review")
        frame, = reopen(engine, [raw], pairs)
        _, before, after = measure(engine, frame, side, False)
        crop = engine.prediction(frame['id']).get('crop')
        orientation = frame.get("orientation") or 1
        shown = apply_portrait_preview(after, crop, orientation)
        delta = relative_orientation(orientation, _review_orientation(source/raw.name, side))
        if delta != 1:
            orient = recipe_from_lightroom({}, delta)
            shown = apply_geometry(shown, orient)
            before = np.rint(apply_geometry(before, orient)*255).astype(np.uint8)
        pixels = np.rint(np.clip(shown, 0, 1)*255).astype(np.uint8)
        images = {}
        for kind, image in [('after', pixels), ('before', before), ('thumb', pixels)]:
            preview = Image.fromarray(image)
            if kind == 'thumb':
                preview.thumbnail((224, 224))
            data = io.BytesIO()
            preview.save(data, format='WEBP', quality=94, method=2)
            images[kind] = data.getvalue()
        return images


class PortraitDesk:
    def __init__(self, root):
        self.archive = root/'Portrait Versions'
        self.extension = root/'Portrait 205'
        self.reviews = root/'Portrait Reviews'
        self.research = root/'Research'
        self.cache = OrderedDict()
        self.ready = threading.Condition()
        self.rendering = set()
        self.waiting = 0

    def folders(self):
        for base in (self.reviews, self.research):
            if not base.exists() or base.is_symlink():
                continue
            for folder in sorted(base.iterdir(), reverse=True):
                if (not folder.name.startswith('.') and not folder.is_symlink()
                        and folder.is_dir() and (folder/'Review.json').is_file()):
                    yield _hash(str(folder).encode())[:24], folder

    def folder(self, key):
        for identifier, folder in self.folders():
            if key == identifier:
                return folder
        raise ValueError("Unknown review")

    def profiles(self):
        if not self.archive.exists():
            return {}, dict(current=None, previous=None)
        profiles = versions.verify(_folder(self.archive))
        known = {digest(p): k for k, p in profiles.items()}
        if self.extension.exists() and 'Portrait 204' in profiles:
            try:
                child = versions.verify(_folder(self.extension))['Portrait 205']
                parent = json.loads(child.read_bytes())['coverage']['sha256']
                if known.get(parent) == 'Portrait 204':
                    known[digest(child)] = 'Portrait 205'
            except (KeyError, ValueError, TypeError, OSError):
                pass  # An unavailable extension must never disable the original archive.
        return known, versions.select(self.archive)

    def summary(self):
        known, state = self.profiles()
        batches, invalid = [], []
        totals = {key: [] for key in known}
        for key, folder in self.folders():
            try:
                review, *_ = _sheet(folder)
                profile, records = review['profile'], review['records']
                name = known[profile]
                for record in records:
                    if record['vote']:
                        _sidecar(folder, record)
                stats = _stats(profile, records)
                hero = next((r for r in sorted(records, key=lambda r: r['name'])
                             if r.get('count') == 2 and r['scene'] == 'ambient'
                             and r['priority'] == 'Routine'), records[len(records)//2])
                cover = hero['raw'] if self.source(key) else None
                batches.append(dict(id=key, name=folder.name, profile=name, total=len(records), cover=cover,
                                    modified=(folder/'Review.csv').stat().st_mtime, **stats))
                if not (folder/'Scene.json').exists():
                    totals[profile].append((batches[-1]['modified'], records))
            except (ValueError, TypeError, AttributeError, KeyError, OSError, csv.Error):
                invalid.append(folder.name)
        profiles = []
        for key, name in reversed(known.items()):
            groups = sorted(totals[key], key=lambda entry: entry[0])
            profiles.append(dict(name=name, **_stats(key, [r for _, group in groups for r in group])))
        return dict(profiles=profiles, current=state['current'], previous=state['previous'],
                    batches=sorted(batches, key=lambda b: -b['modified']), unavailable=invalid)

    def open(self, key):
        folder = self.folder(key)
        review, revision, *_ = _sheet(folder)
        known, _ = self.profiles()
        for row in review['records']:
            if row['vote']:
                _sidecar(folder, row)
        branch = {}
        if (folder/'Scene.json').exists():
            info = json.loads(_file(folder/'Scene.json').read_bytes())
            if info["parent"] in dict(self.folders()):
                branch = dict(parent=info["parent"], changed=info["changed"])
        return dict(revision=revision, name=folder.name, profile=known[review['profile']], **branch,
                    records=review['records'], linked=self.source(key) is not None,
                    **_stats(review['profile'], review['records']))

    def decide(self, key, raw, vote, revision):
        folder = self.folder(key)
        if vote not in ('keep', 'adjust', 'skip', ''):
            raise ValueError("Unknown vote")
        with _locked(folder):
            review, current, rows, fields, old = _sheet(folder)
            if revision != current or raw not in rows:
                raise ValueError("Stale review")
            known, _ = self.profiles()
            if review['profile'] not in known:
                raise ValueError("Unknown profile")
            records = review['records']
            record = next(r for r in records if r['raw'] == raw)
            for row in records:
                if row['vote'] or row['raw'] == raw:
                    _sidecar(folder, row)
            rows[raw]['Decision'] = vote.title()
            record['vote'] = vote
            out = io.StringIO(newline='')
            writer = csv.DictWriter(out, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows.values())
            data = out.getvalue().encode('utf-8-sig')
            report = _file(folder/'Review.json').read_bytes()
            if _hash(report + old) != current:
                raise ValueError("Review changed")
            stats = _stats(review['profile'], records)
            _replace(_file(folder/'Review.csv'), data, old)
            return dict(revision=_hash(report + data), **stats)

    def collect(self, key, revision):
        """Publish a verified copy of the approved sidecars, never beside the RAWs."""
        folder = self.folder(key)
        with _locked(folder):
            review, current, *_ = _sheet(folder)
            known, _ = self.profiles()
            if revision != current or review['profile'] not in known:
                raise ValueError("Stale review")
            approved = [r for r in review['records'] if r['vote'] == 'keep']
            if not approved:
                raise ValueError("No approvals")
            # Reuse a previous collection only if it still contains exactly those bytes.
            names = {Path(r['name']).with_suffix('.xmp').name: r['xmp'] for r in approved}
            fingerprint = _hash(json.dumps(names, sort_keys=True).encode())
            out = folder/f"Approved {len(names)} - {fingerprint[:12]}"
            if out.exists() or out.is_symlink():
                existing = {p.name: digest(_file(p)) for p in _folder(out).iterdir() if p.name != '.DS_Store'}
                if existing != names:
                    raise ValueError("Collection changed")
                for record in approved:
                    _sidecar(folder, record)
            else:
                with tempfile.TemporaryDirectory(dir=folder) as temp:
                    stage = Path(temp)/"Approved"
                    stage.mkdir(mode=0o700)
                    for record in approved:
                        side = _sidecar(folder, record)
                        copy = stage/side.name
                        shutil.copyfile(side, copy)
                        if digest(copy) != record['xmp']:
                            raise ValueError("Copy failed verification")
                    if _sheet(folder)[1] != current or out.exists() or out.is_symlink():
                        raise ValueError("Review changed")
                    stage.rename(out)
            return out, len(names)

    def source(self, key):
        link = self.reviews/('.'+key+'.source')
        if link.exists():
            _folder(self.reviews)
            source = Path(_file(link).read_text())
            if source.is_absolute() and source.is_dir():
                return source
        return None

    def connect(self, key, source):
        folder = self.folder(key)
        _folder(source)
        if not source.is_absolute():
            raise ValueError("Choose a folder")
        review, *_ = _sheet(folder)
        row = review['records'][0]
        if digest(_file(source/row['name'])) != row['raw']:
            raise ValueError("Different source")
        self.reviews.mkdir(mode=0o700, exist_ok=True)
        _replace(_folder(self.reviews)/('.'+key+'.source'), str(source).encode())

    def preview(self, key, raw, kind):
        folder = self.folder(key)
        review, *_ = _sheet(folder)
        record = next((r for r in review['records'] if r['raw'] == raw), None)
        if not record or kind not in ('before', 'after', 'thumb'):
            raise ValueError("Unknown preview")
        _sidecar(folder, record)
        from . import xmp
        source = self.source(key)
        if not source:
            raise ValueError("Locate the RAW folder")
        previous = xmp.find_sidecar(source/record['name'])
        stamp = previous.lstat() if previous else None
        original = _file(source/record['name']).stat()
        identity = (raw, record['xmp'], source, previous,
                    (original.st_dev, original.st_ino, original.st_size, original.st_mtime_ns, original.st_ctime_ns),
                    (stamp.st_ino, stamp.st_size, stamp.st_mtime_ns, stamp.st_ctime_ns) if stamp else None)
        # A cached edit must never queue behind a strip of cold RAWs. Coalesce
        # identical requests and give the current photo the next available slot.
        priority = kind != 'thumb'
        with self.ready:
            self.waiting += int(priority)
            try:
                while True:
                    if identity in self.cache:
                        self.cache.move_to_end(identity)
                        return self.cache[identity][kind]
                    if (identity not in self.rendering and len(self.rendering) < 2
                            and (priority or not self.waiting)):
                        self.rendering.add(identity)
                        break
                    self.ready.wait()
            finally:
                self.waiting -= int(priority)
                self.ready.notify_all()
        try:
            images = _render(source, folder, record)
            with self.ready:
                self.cache[identity] = images
                if len(self.cache) > 60:
                    self.cache.popitem(last=False)
            return images[kind]
        finally:
            with self.ready:
                self.rendering.remove(identity)
                self.ready.notify_all()
