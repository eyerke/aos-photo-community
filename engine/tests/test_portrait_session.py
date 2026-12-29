from concurrent.futures import ThreadPoolExecutor
import csv
import json
import threading

import numpy as np
import pytest

from aos_engine import portrait_feedback as fb, portrait_review as review, portrait_versions as versions
from aos_engine.db import DB
from aos_engine.portrait_benchmark import digest
from scripts.portrait_session import publish_review


def test_simultaneous_catalog_open(tmp_path):
    path = tmp_path/'catalog'
    DB(path)
    barrier = threading.Barrier(6)

    def open_again(_):
        barrier.wait(timeout=10)
        for _ in range(3):
            assert DB(path).query('SELECT * FROM photos') == []

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(open_again, range(6)))


def test_freeze_switch_and_rollback_preserve_original_and_model(tmp_path):
    root = tmp_path/'versions'
    model = tmp_path/'models/personal-style-a'
    model.mkdir(parents=True)
    (model/'manifest.json').write_text('{"version":"training-one"}')
    (model/'weights').write_bytes(b'example')
    current = model.parent/'active-profile.json'
    current.write_text('{"personal":"personal-style-a"}')
    paths = []
    for name in ['Portrait 203 Guarded', 'Portrait 204']:
        path = tmp_path/(name+'.json')
        path.write_text(json.dumps(dict(name=name, base='training-one', dials={}, calibration={'version': 2})))
        paths.append(path)
    profiles = versions.freeze(root, tmp_path, paths)
    try:
        with pytest.raises(FileExistsError):
            versions.freeze(root, tmp_path, paths)
        with pytest.raises(ValueError):
            versions.selected(root)
        with pytest.raises(ValueError):
            versions.select(root, '../elsewhere')
        versions.select(root, paths[0].stem)
        with pytest.raises(ValueError):
            versions.select(root, rollback=True)
        versions.select(root, paths[1].stem)
        versions.select(root, paths[1].stem)
        versions.select(root, rollback=True)
        assert versions.selected(root).read_bytes() == paths[0].read_bytes()
        versions.select(root, rollback=True)
        assert versions.selected(root).read_bytes() == paths[1].read_bytes()
        assert json.loads(current.read_text()) == {'personal': 'personal-style-a'}
        (model/'weights').write_bytes(b'changed live base')
        assert versions.selected(root) == profiles['Portrait 204']
        frozen = root/'Originals/models/personal-style-a/weights'
        frozen.chmod(0o600)
        frozen.write_bytes(b'wrong')
        with pytest.raises(ValueError, match="changed"):
            versions.select(root, rollback=True)
    finally:
        (root/'Originals').chmod(0o700)
        for parent in (root/'Originals').rglob('*'):
            if parent.is_dir():
                parent.chmod(0o700)


def _sample(index, after=125, **options):
    frame = dict(filename=f'{index}.ARW', camera='one', lens='35mm',
                 captured_at=f'2026-04-01T16:40:0{index}', iso=100)
    frame.update(options)
    raw = np.full((128, 160, 3), 115, np.uint8)
    return review.inspect_frame(frame, raw, np.full_like(raw, after),
                                [(.3, .2, .12, .15)], dict(Exposure2012=.5, Temperature=5400))


def test_robust_sequence_is_independent_of_iteration_order():
    samples = [_sample(i) for i in range(5)]+[_sample(5, 166)]
    saved = json.dumps(samples)
    result = review.review_gallery(samples)
    assert review.review_gallery(list(reversed(samples))) == result
    assert json.dumps(samples) == saved
    assert result[0]['name'] == '5.ARW' and 'Brightness jump in sequence' in result[0]['reasons']
    assert all(not item['reasons'] for item in result[1:])


def test_no_false_sequence_between_different_lighting_or_missing_metadata():
    other = _sample(2)
    other['flash'] = True
    samples = [_sample(0), _sample(1, camera='two'), other,
               _sample(3, captured_at=None), _sample(4, captured_at='2026-04-01T16:42:05'),
               _sample(5, lens='85mm')]
    assert all(not entry['peers'] for entry in review.review_gallery(samples))
    with pytest.raises(ValueError):
        review.review_gallery([samples[0]]*2)


def test_inverted_capture_is_flagged_without_changing_orientation():
    sample = _sample(0, orientation=3)
    row, = review.review_gallery([sample])
    assert row['priority'] == 'First'
    assert row['reasons'] == ['Check inverted camera orientation']
    assert sample['orientation'] == 3
    assert review.review_gallery([_sample(0, orientation=8)])[0]['priority'] == 'Routine'


def test_dark_room_and_backlit_warning_use_rendered_change_even_at_moderate_ev():
    raw = np.full((100, 100, 3), 55, np.uint8)
    edit = np.full_like(raw, 182)

    def inspect(iso, flash=False):
        record = review.inspect_frame(dict(filename="photo.ARW", iso=iso), raw, edit, [],
                                      dict(Exposure2012=1.1, Temperature=5000), flash)
        return review.review_gallery([record])[0]['priority']

    assert inspect(1600) == 'First'
    assert inspect(1600, True) == inspect(100) == 'Routine'
    raw[:20], edit[:20] = 240, 255
    assert inspect(100) == 'Check'


def test_mixed_color_uneven_group_and_watch_dark_room():
    rgb = np.full((100, 100, 3), 70, 'uint8')
    edit = rgb.copy()
    edit[:30, :30] = [252, 219, 145]
    edit[:30, 40:70] = [69, 84, 166]
    boxes = [(0., 0., .3, .3), (.4, 0., .3, .3), (0., .5, .3, .3)]
    f = dict(filename='dance.ARW', iso=3200)
    test = lambda flash: review.inspect_frame(f, rgb, edit, boxes, dict(
        Exposure2012=1.65, Temperature=3400), flash)
    flags = test(False)['flags']
    assert "Mixed light across faces" in flags and "Uneven light across faces" in flags
    assert "Check room brightness after strong lift" in flags
    assert "Check room brightness after strong lift" not in test(True)['flags']
    with pytest.raises(ValueError):
        review.inspect_frame(f, rgb, edit, boxes, dict(Exposure2012=np.nan, Temperature=3400))


def test_feedback_requires_agreement_and_never_crosses_versions_or_cameras():
    def vote(index, amount, model='204', body='A'):
        return dict(profile=model, raw=str(index), camera=body, scene='flash',
                    vote='adjust', delta={'Exposure2012': amount})
    rows = [vote(i, .6) for i in range(4)]
    assert not fb.learn(rows*2+[vote(5, .6, '203'), vote(6, .6, body='B')])['suggestions']
    votes = rows+[vote(4, -.8)]
    suggestion, = fb.learn(votes)['suggestions']
    assert suggestion['delta'] == .225 and suggestion['agreeing'] == 4
    votes += [vote(2, -.8)]
    assert fb.learn(votes)['suggestions'] == []


def test_sheet_rejects_tampering_and_counts_only_explicit_judgments(tmp_path):
    profile = tmp_path/'profile'
    profile.write_text('frozen')
    output = tmp_path/'XMP'
    output.mkdir()
    revised = tmp_path/'corrected'
    revised.mkdir()
    text = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
            'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
            '<rdf:Description crs:Exposure2012="+0.50"/></rdf:RDF>')
    samples = [_sample(i) for i in range(4)]
    identities = {}
    for i, sample in enumerate(samples):
        f = output/f'{i}.xmp'
        f.write_text(text)
        (revised/f.name).write_text(text.replace('0.50', '0.80'))
        identities[sample['name']] = dict(raw=f'{i:064x}', xmp=digest(f))
    publish_review(tmp_path, profile, samples, identities)
    assert fb.learn(fb.decisions(tmp_path))['untouched_fraction'] is None
    sheet = tmp_path/'Review.csv'
    with sheet.open(encoding='utf-8-sig') as stream:
        lines = list(csv.reader(stream))
    for line, vote in zip(lines[1:], ['Keep', 'Adjust', 'Skip', '']):
        line[1] = vote
    with sheet.open('w') as stream:
        csv.writer(stream).writerows(lines)
    votes = fb.decisions(tmp_path, revised)
    assert fb.learn(votes)['untouched_fraction'] == .5
    assert [v['delta'] for v in votes] == [{}, {'Exposure2012': .3}, {}]
    (output/'0.xmp').write_text('changed')
    with pytest.raises(ValueError, match='changed'):
        fb.decisions(tmp_path, revised)
