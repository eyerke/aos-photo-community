import json

import numpy as np
import pytest

from aos_engine import portrait_finish as pf, subject_finish as sf
from aos_engine.xmp import read_lightroom_sidecar

TEXT = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
        '<rdf:Description crs:Exposure2012="+0.30" crs:Texture="-20"/></rdf:RDF>')


@pytest.mark.parametrize("orientation", range(1, 9))
def test_sidecar_reopens_upright(tmp_path, orientation):
    masks = [(.3, .7, .12, .18, -.22), (.95, .3, .05, .08, .13)]
    packet = sf.write_masks(TEXT, masks, orientation)
    path = tmp_path/"check.xmp"
    path.write_text(packet)
    info = read_lightroom_sidecar(path, source_orientation=orientation, include_detail=True)
    np.testing.assert_allclose(info["native_finish"]["face_radials"], masks)
    assert "native_finish" not in read_lightroom_sidecar(path)
    if orientation == 6:
        assert 'Left="0.52000000"' in packet and 'Top="0.58000000"' in packet
    with pytest.raises(ValueError, match="preserved"):
        sf.write_masks(packet, masks, orientation)
    assert not sf.read_masks(packet.replace("Studio Y ·", "Other"), orientation)
    assert not sf.read_masks(packet.replace('Flipped="true"', 'Flipped="false"'), orientation)
    assert not sf.read_masks(packet.replace('Angle="0"', 'Angle="25"'), orientation)


def test_limit_and_overlap():
    image = np.full((101, 101, 3), .6, dtype=np.float32)
    m = (.5, .5, .2, .3, .4)
    assert sf.apply_masks(image, []) is image
    edited = sf.apply_masks(image, [m, m])
    assert np.allclose(edited[50, 50], .6*2**(.4/2.2))
    assert np.all(edited[:15] == image[:15])
    assert edited[50, 50, 0] > edited[50, 64, 0] > .6
    for bad in [.51, -.51, np.nan]:
        with pytest.raises(ValueError):
            sf.write_masks(TEXT, [(*m[:-1], bad)], 1)


def test_neutral_dials_preserve_subject_curve():
    patch = {k: [[int(x), int(y)] for x, y in zip(pf.KNOTS, [0, 20, 67, 145, 204, 220, 255])]
             for k in pf.CHANNELS}
    assert pf.customize(patch, dict.fromkeys(pf.DIALS, 0)) == patch
    for v in (-100, 100):
        result = pf.customize(patch, dict.fromkeys(pf.DIALS, v))
        for k in pf.CHANNELS:
            assert np.all(np.diff(np.array(result[k])[:, 1]) > 0)


def test_lighting_protection():
    scene = np.zeros(27)
    scene[2] = .72
    shade = np.array([.31, .42, .58, .1, .01, -3])
    assert 0 < sf._protect_face(-.3, shade, scene, 0) <= .15
    flash = np.array([.60, .76, .93, .1, .25, -3])
    assert sf._protect_face(.3, flash, scene, 0) == 0
    assert sf._protect_face(-.3, flash, scene, 0) < 0


def test_fit_grouped_and_missing_faces():
    rng = np.random.default_rng(23)
    img = np.full((96, 96, 3), [162, 125, 113], np.uint8)
    boxes = [(.2, .2, .6, .6)]
    points = rng.uniform(.35, .65, (640, 3))
    knobs = [0, 5000, 1, 8, 10, -30]
    pair = dict(img=img, boxes=boxes, sliders=knobs, iso=200, pre=points,
                render=points, target=points+.02, skin=np.ones(640, bool),
                xy=rng.uniform(.43, .57, (640, 2)))
    with pytest.raises(ValueError, match="four shoots"):
        sf.fit([(0, pair)]*24)
    with pytest.raises(ValueError, match="four shoots"):
        sf.fit([(i%4, dict(pair, boxes=[])) for i in range(24)])
    trained = sf.fit([(i%4, pair) for i in range(24)])
    model = json.loads(json.dumps(trained, allow_nan=False))
    assert model["face"]["count"] == 24
    prior = {k: [[int(x), int(x)] for x in pf.KNOTS] for k in pf.CHANNELS}
    for empty in [[], [(0, 0, .01, .01)], [(np.nan, .1, .2, .4)]]:
        patch, masks = sf.predict(model, img, empty, knobs, 100, prior)
        assert masks == []
        for k in pf.CHANNELS:
            yy = np.array(patch[k])[:, 1]
            assert yy[0] == 0 and yy[-1] == 255 and np.all(np.diff(yy) > 0)
