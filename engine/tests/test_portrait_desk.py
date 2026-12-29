"""The Mac desk and the spreadsheet are two views of the same decisions."""
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import shutil
import threading

from fastapi.testclient import TestClient
import pytest

from aos_engine import portrait_feedback as feedback, portrait_versions as versions
from aos_engine.api import create_app
from aos_engine.portrait_benchmark import digest
from aos_engine.portrait_desk import PortraitDesk


@pytest.fixture
def desk(tmp_path):
    model = tmp_path/'models/personal-style-a'
    model.mkdir(parents=True)
    (model/'manifest.json').write_text('{"version":"one"}')
    (model.parent/'active-profile.json').write_text('{"personal":"personal-style-a"}')
    profiles = []
    for name in ('Portrait 204', 'Portrait 203'):
        path = tmp_path/(name+'.json')
        path.write_text(json.dumps(dict(name=name, base='one', calibration={'version': 2}, dials={})))
        profiles.append(path)
    desk = PortraitDesk(tmp_path)
    versions.freeze(desk.archive, tmp_path, profiles)
    versions.select(desk.archive, 'Portrait 204')
    source = tmp_path/'raw'
    source.mkdir()
    folder = desk.research/'Wedding'
    (folder/'XMP').mkdir(parents=True)
    rows = []
    for i in range(4):
        raw = source/f'+photo{i}.ARW'
        raw.write_text(str(i))
        side = folder/'XMP'/raw.with_suffix('.xmp').name
        side.write_text(f'original {i}')
        rows.append(dict(name=raw.name, raw=digest(raw), xmp=digest(side), reasons=[], confidence=20,
                         priority='First', peers=[], camera='A', scene='ambient', exposure=1, temperature=5200))
    feedback.make_sheet(folder, profiles[0], rows)
    return desk


def cast(desk, key, position, decision):
    sheet = desk.open(key)
    return desk.decide(key, sheet['records'][position]['raw'], decision, sheet['revision'])


def test_rate_resume_replace_undo_and_approved_collection(desk):
    key, folder = next(desk.folders())
    before = {p: digest(p) for p in (folder/'XMP').iterdir()}
    original = digest(versions.selected(desk.archive))
    assert cast(desk, key, 1, 'skip')['untouched_fraction'] is None
    assert cast(desk, key, 3, 'adjust')['untouched_fraction'] == 0
    saved = cast(desk, key, 0, 'keep')
    assert saved['untouched_fraction'] == .5 and saved['reviewed'] == 3
    desk = PortraitDesk(desk.archive.parent)
    assert desk.open(key)['revision'] == saved['revision']
    assert feedback.learn(feedback.decisions(folder))['untouched_fraction'] == .5
    out, count = desk.collect(key, saved['revision'])
    assert count == 1 and sorted(p.name for p in out.iterdir()) == ['+photo0.xmp']
    assert digest(out/'+photo0.xmp') == before[folder/'XMP/+photo0.xmp']
    (out/".DS_Store").write_bytes(b"Finder")
    assert desk.collect(key, saved['revision']) == (out, 1)
    (out/'+photo0.xmp').write_text('my correction')
    with pytest.raises(ValueError):
        desk.collect(key, saved['revision'])
    assert (out/'+photo0.xmp').read_text() == 'my correction'
    assert cast(desk, key, 3, 'keep')['untouched_fraction'] == 1
    with pytest.raises(ValueError):
        desk.collect(key, saved['revision'])
    assert cast(desk, key, 3, '')['reviewed'] == 2
    assert feedback.learn(feedback.decisions(folder))['kept'] == 1
    assert all(digest(p) == d for p, d in before.items())
    assert digest(versions.selected(desk.archive)) == original


def test_profile_rates_deduplicate_per_raw_and_isolate_versions(desk):
    key, folder = next(desk.folders())
    cast(desk, key, 2, 'keep')
    other = desk.reviews/'New'
    shutil.copytree(folder, other)
    summary = desk.summary()
    assert len(summary['batches']) == 2
    assert sum(p['kept'] for p in summary['profiles']) == 1
    versions.select(desk.archive, 'Portrait 203')
    report = json.loads((other/'Review.json').read_text())
    report['profile'] = digest(versions.selected(desk.archive))
    (other/'Review.json').write_text(json.dumps(report))
    assert [p['kept'] for p in desk.summary()['profiles']] == [1, 1]
    assert desk.open(key)['profile'] == 'Portrait 204'


def test_stale_or_corrupt_sheet_never_overwrites_decisions(desk):
    key, folder = next(desk.folders())
    sheet = desk.open(key)
    first = sheet['records'][0]['raw']
    barrier = threading.Barrier(2)

    def save(vote):
        barrier.wait(timeout=5)
        try:
            desk.decide(key, first, vote, sheet['revision'])
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(save, ['adjust', 'keep'])) == [False, True]
    assert desk.open(key)['reviewed'] == 1
    path = folder/'Review.csv'
    content = path.read_bytes()
    for invalid in (content.splitlines(keepends=True)[0], content+content.splitlines(keepends=True)[1],
                    content.replace(b'+photo0', b'other'), content.replace(b'Decision', b'ID')):
        path.write_bytes(invalid)
        with pytest.raises(ValueError):
            desk.open(key)
        assert desk.summary()['unavailable'] == [folder.name]
        assert path.read_bytes() == invalid
    path.write_bytes(content)
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.reader(stream))
    with path.open('w', encoding='utf-8-sig', newline='') as stream:
        csv.writer(stream).writerows([rows[0]] + rows[1:][::-1])
    assert cast(desk, key, 1, 'skip')['skipped'] == 1


def test_verification_before_voting_and_serving_images(desk, monkeypatch):
    key, folder = next(desk.folders())
    source = desk.archive.parent/'raw'
    sheet = desk.open(key)
    raw = sheet['records'][0]['raw']
    assert not sheet['linked']
    with pytest.raises(ValueError):
        desk.connect(key, folder)
    desk.connect(key, source)
    assert desk.open(key)['linked']
    calls = []

    def render(*args):
        calls.append(args)
        return {'after': b'edit', 'before': b'neutral', 'thumb': b'small'}

    monkeypatch.setattr('aos_engine.portrait_desk._render', render)
    with ThreadPoolExecutor(3) as pool:
        data = list(pool.map(lambda k: desk.preview(key, raw, k), ['after','thumb','before']))
    assert data == [b'edit', b'small', b'neutral'] and len(calls) == 1
    before = digest(folder/'Review.csv')
    (folder/'XMP/+photo0.xmp').write_text('changed')
    with pytest.raises(ValueError):
        desk.preview(key, raw, 'after')
    with pytest.raises(ValueError):
        desk.decide(key, raw, 'keep', sheet['revision'])
    assert digest(folder/'Review.csv') == before
    with pytest.raises(ValueError):
        desk.folder('../outside')
    (desk.reviews/'link').symlink_to(folder, target_is_directory=True)
    assert len(list(desk.folders())) == 1


def test_private_routes_and_pinned_batch(desk, monkeypatch):
    root = desk.archive.parent
    monkeypatch.setenv('AOS_DATA_DIR', str(root))
    monkeypatch.setenv('AOS_ENGINE_TOKEN', 'portrait-test')
    client = TestClient(create_app(root))
    key, folder = next(desk.folders())
    path = '/portraits/'+key
    assert client.get('/portraits').status_code == 401
    assert client.get(path+'/photo/anything/thumb').status_code == 401
    client.headers['Authorization'] = 'Bearer portrait-test'
    data = client.get(path).json()
    assert client.get('/portraits/available').json()['available']
    assert client.post('/portraits/select', json={'current': 'Portrait 204', 'name': 'Portrait 203'}).is_success
    assert client.post('/portraits/select', json={'current': 'Portrait 204', 'name': 'Portrait 204'}).status_code == 409
    assert client.get(path).json()['profile'] == 'Portrait 204'
    assert client.post('/portraits/start', json=dict(name='../raw', source=str(root/'raw'),
                                                     profile='Portrait 203')).status_code == 400
    record = data['records'][0]
    vote = dict(revision=data['revision'], raw=record['raw'], vote='keep')
    assert client.post(path+'/decision', json=vote).json()['kept'] == 1
    assert client.post(path+'/decision', json=vote).status_code == 409
    assert feedback.decisions(folder)[0]['profile'] == digest(root/'Portrait 204.json')
    assert client.post(path+'/approved', json={'revision': data['revision']}).status_code == 409


def test_portrait_detector_is_task_local_and_restores_on_failure(monkeypatch):
    import numpy as np
    from aos_engine import faces
    used = []

    def backend(name):
        def detect(image):
            used.append(name)
            return []
        return detect

    monkeypatch.setattr(faces, '_vision_faces', backend('vision'))
    monkeypatch.setattr(faces, '_yunet_faces', backend('yunet'))
    image = np.zeros((32, 32, 3), dtype=np.uint8)
    with pytest.raises(RuntimeError, match="calibrated portrait face detector"):
        with faces.calibrated_faces(), ThreadPoolExecutor(1) as pool:
            faces.detect_faces(image)
            pool.submit(faces.detect_faces, image).result()
            monkeypatch.setattr(faces, '_yunet_faces', lambda frame: None)
            faces.detect_faces(image)
    faces.detect_faces(image)
    assert used == ['yunet', 'vision', 'vision']
