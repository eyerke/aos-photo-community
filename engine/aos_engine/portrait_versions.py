"""Frozen personal portrait versions. Selecting one affects only future Studio batches."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from .portrait_benchmark import digest
from .profile_store import read


def _files(root):
    for path in sorted(root.rglob('*')):
        if path.is_symlink():
            raise ValueError("Profile archives cannot contain links")
        if path.is_file():
            yield path


def _manifest(root):
    return ''.join(f"{digest(p)}  {p.relative_to(root)}\n"
                   for p in _files(root) if p != root/'SHA256SUMS')


def _profiles(root):
    state = read(root)
    model = root/'models'/state['personal']
    base = json.loads((model/'manifest.json').read_text())['version']
    profiles = {}
    for path in sorted(root.glob('Portrait *.json')):
        value = json.loads(path.read_text())
        if (value.get('name') != path.stem or value.get('base') != base
                or not value.get('calibration') or any(value['dials'].values())):
            raise ValueError("Expected calibrated versions of the same personal model")
        profiles[path.stem] = path
    if not profiles:
        raise ValueError("No frozen portraits")
    return profiles


def verify(folder):
    root = Path(folder)/'Originals'
    if (root.is_symlink() or (root/'SHA256SUMS').is_symlink()
            or _manifest(root) != (root/'SHA256SUMS').read_text()):
        raise ValueError("Frozen profile files changed")
    return _profiles(root)


@contextmanager
def _exclusive(folder):
    with (folder/'.selection.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def freeze(folder, library, paths):
    """One new archive per base. Preserve profile bytes and the precise model files."""
    folder, library = Path(folder), Path(library)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _exclusive(folder), tempfile.TemporaryDirectory(dir=folder) as temp:
        dst = folder/'Originals'
        if dst.exists() or dst.is_symlink():
            raise FileExistsError(dst)
        root = Path(temp)/'Originals'
        root.mkdir(mode=0o700)
        personal = read(library)['personal']
        model = library/'models'/personal
        if model.is_symlink() or not model.is_dir():
            raise ValueError("Expected a personal model")
        for source in _files(model):
            target = root/'models'/personal/source.relative_to(model)
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        (root/'models/active-profile.json').write_text(json.dumps(
            dict(source='personal', personal=personal, previous=None)))
        for path in paths:
            content = Path(path).read_bytes()
            name = json.loads(content)['name']
            if not re.fullmatch(r'Portrait [a-zA-Z0-9 _-]{1,60}', name):
                raise ValueError("Invalid portrait name")
            with (root/(name+'.json')).open('xb') as stream:
                stream.write(content)
        _profiles(root)
        (root/'SHA256SUMS').write_text(_manifest(root))
        root.rename(dst)
        for p in dst.rglob('*'):
            p.chmod(0o500 if p.is_dir() else 0o400)
        dst.chmod(0o500)
    return verify(folder)


def _state(folder, profiles):
    path = folder/'selection.json'
    if not path.exists():
        return dict(current=None, previous=None)
    state = json.loads(path.read_text())
    if (state.get('archive') != digest(folder/'Originals/SHA256SUMS')
            or state['current'] not in profiles
            or (state['previous'] is not None and state['previous'] not in profiles)):
        raise ValueError("Selection no longer matches this archive")
    return state


def select(folder, name=None, *, rollback=False):
    folder = Path(folder)
    with _exclusive(folder):
        profiles = verify(folder)
        state = _state(folder, profiles)
        if rollback:
            if name is not None or not state['previous']:
                raise ValueError("No previous selection")
            name = state['previous']
        if name is None:
            return state
        if name not in profiles:
            raise ValueError("Choose a verified portrait")
        if name == state['current']:
            return state
        updated = dict(current=name, previous=state['current'],
                       archive=digest(folder/'Originals/SHA256SUMS'))
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(json.dumps(updated).encode())
                stream.flush()
                os.fsync(stream.fileno())
                temp.replace(folder/'selection.json')
            finally:
                temp.unlink(missing_ok=True)
        return updated


def selected(folder):
    current = select(folder)['current']
    if not current:
        raise ValueError("Select a frozen portrait first")
    return verify(folder)[current]
