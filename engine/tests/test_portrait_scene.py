from copy import deepcopy

import numpy as np
import pytest

from aos_engine import portrait_scene as scene, portrait_benchmark as bm, portrait_brush

TEXT = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
        '<rdf:Description crs:Texture="-10"/></rdf:RDF>')
SLIDERS = dict(Exposure2012=.53, Temperature=6000, Tint=8, Highlights2012=-10)


def measurements(flash=False, background=97.):
    lab = np.tile([background, 0., 0.], (200, 1))
    lab[:45] = [43, 12, 17]
    mask = np.arange(200) < 45
    return scene.describe(lab, mask, mask.astype(float), SLIDERS, 200, flash)


def test_flash_and_backlit():
    info = measurements()
    assert info['scene'] == 'backlit'
    assert measurements(True)['scene'] == 'flash'
    # A low-range gray backdrop retains both overcast and backlight cues.
    gray = measurements(background=90.)
    assert gray["scene"] == "overcast" and gray["separation"] > 40
    assert scene.adjust(SLIDERS, gray, dict(scene=[-10, 0, 0]))["Exposure2012"] >= .49
    assert info['x'].shape == (scene.FEATURES,)
    prediction = dict(scene=[-10, 5, 11])
    adjusted = scene.adjust(SLIDERS, info, prediction)
    assert adjusted['Exposure2012'] >= .49
    assert adjusted['Highlights2012'] < SLIDERS['Highlights2012']
    assert 6000 <= adjusted['Temperature'] <= 6320
    assert SLIDERS['Temperature'] == 6000


def test_group_fit_keeps_personal_and_preview_targets_separate():
    rows = [dict(shoot=i%5, x=measurements()['x'], scene=[0., 0., 0.],
                 face=[.2, .7, 2.], background=[-4., 0., 0.], preview=[1., 0., -1.])
            for i in range(30)]
    with pytest.raises(ValueError):
        scene.fit(rows[:10])
    with pytest.raises(ValueError):
        scene.fit([dict(r, shoot='same') for r in rows])
    model = scene.fit(rows)
    assert model['heads']['preview']['shoots'] == 5
    pred = scene.predict(model, measurements())
    assert pred['face'][2] > 1 and pred['background'][0] < -2
    matrix = np.zeros((36, 3))
    adjusted = np.array(scene.calibrate(matrix, pred['preview']))
    assert adjusted[2,0] > 0 and adjusted[2,2] < 0
    assert not matrix.any()
    model['heads']['scene']['weights'][0][0] = float('nan')
    with pytest.raises(ValueError):
        scene.predict(model, measurements())


def test_disjoint_brush_centers_and_guard_band():
    im = np.full((320,480,3), [96,130,69], np.uint8)
    im[:110] = [203,223,236]
    im[:,175:305] = [233,232,229]
    person = np.zeros(im.shape[:2], np.float32)
    person[:,175:305] = 1
    boxes = [[.44,.15,.12,.23]]
    f = person, np.zeros_like(person)
    info = scene.measure(im, f, boxes, SLIDERS, 125)
    result = scene.local_edits(im, f, boxes, [], info, dict(background=[-5,0,0]), 0., .65)
    assert {'Foliage','Sky','Clothing'} <= {s[0] for s in result}
    all_points = [p for s in result for p in s[1]]
    assert len(set(all_points)) == len(all_points)
    for orientation in range(1,9):
        text = portrait_brush.write(TEXT, result, orientation)
        checked = portrait_brush.read(text, orientation)
        assert len(checked) == len(result)
        for a,b in zip(checked,result):
            assert a[0]==b[0]
            np.testing.assert_allclose(a[1],b[1],atol=1e-7)
    exterior = [s for s in result if s[0] in ('Foliage', 'Sky', 'Background')]
    raw = im.astype(np.float32)/255
    edited = portrait_brush.apply(raw, exterior)
    np.testing.assert_array_equal(edited[person>0],raw[person>0])
    missing = (np.zeros_like(person),np.zeros_like(person))
    assert not scene.local_edits(im, missing, boxes, [], info, {}, 0., .7)


def test_benchmark_rejects_leaks_drift_and_unpaired_faces():
    examples = [dict(sha=str(i)*64, reference_sha='f'*64,shoot='a' if i<3 else 'b')
                for i in range(4)]
    rows = [dict(sha=e['sha'], reference=e['reference_sha'], shoot=e['shoot'],
                 scene='shade', before=6., after=4.+i, pixels=10000, points=121, err=.2,
                 beforeL=4.,afterL=3.,beforecolor=3.,aftercolor=2.) for i,e in enumerate(examples)]
    with pytest.raises(ValueError):
        bm.freeze_suite(examples,[examples[0]['sha']])
    suite = bm.freeze_suite(examples)
    assert bm.freeze_suite(reversed(examples)) == suite
    result = bm.regression(suite, rows)
    assert result['overall']['improved']==2 and result['overall']['worse']==1
    assert result['overall']['unchanged']==1 and result['improved_shoots']==1
    assert result['faces'] is None and result['regressions']==[rows[-1]['sha']]
    for patch in [dict(beforeFace=5), dict(after=-2.), dict(err=np.nan),
                  dict(beforecolor=np.inf), dict(reference='a'*64), dict(pixels=1),
                  dict(points=np.nan), dict(pixels=np.inf)]:
        with pytest.raises(ValueError):
            bm.regression(suite, [dict(rows[0], **patch), *rows[1:]])
    with pytest.raises(ValueError):
        bm.regression(suite,rows[1:])
    corrupt = deepcopy(suite)
    corrupt['pairs'][rows[0]['sha']]['shoot']='another'
    with pytest.raises(ValueError):
        bm.regression(corrupt,rows)
