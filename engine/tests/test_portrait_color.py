import numpy as np
import pytest

from aos_engine import calibrated_portrait, portrait_brush as brush, portrait_color as color
from aos_engine.xmp import read_lightroom_sidecar

TEXT = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
        '<rdf:Description crs:Texture="-20"/></rdf:RDF>')


@pytest.mark.parametrize("orientation", range(1, 9))
def test_local_color_xmp_round_trip(orientation, tmp_path):
    taps = [('Face', [(.17, .6)], .075, .12, 14., -5., -8.)]
    matrix = np.full((4, 3), .01).tolist()
    xml = calibrated_portrait.packet(TEXT, {'Exposure2012': .6}, None, taps, orientation,
                                     skin_response=matrix)
    assert 'LocalTemperature="+0.140000"' in xml
    assert 'LocalTint="-0.050000"' in xml and 'LocalSaturation="-0.080000"' in xml
    p = tmp_path/'proof.xmp'
    p.write_text(xml)
    native = read_lightroom_sidecar(p, source_orientation=orientation, include_detail=True)['native_finish']
    np.testing.assert_allclose(native['light_brushes'][0][1], taps[0][1])
    np.testing.assert_allclose(native['light_brushes'][0][2:], taps[0][2:])
    assert native['skin_response'] == matrix
    p.write_text(xml.replace('Texture="-20"', 'Texture="-10"'))
    assert 'skin_response' not in read_lightroom_sidecar(p, include_detail=True)['native_finish']
    scaled = brush.read(xml.replace('CorrectionAmount="1"', 'CorrectionAmount="0.5"'), orientation)
    np.testing.assert_allclose(scaled[0][3:], np.array(taps[0][3:])/2)


@pytest.mark.parametrize('bad', [float('nan'), float('inf'), -26., 25.1])
def test_invalid_controls(bad):
    with pytest.raises(ValueError):
        brush.write(TEXT, [('Face', [(.1,.2)], .05, .1, bad, 0., 0.)], 1)
    valid = brush.write(TEXT, [('Face', [(.1,.2)], .05, .1, 1., 0., 0.)], 1)
    assert not brush.read(valid.replace('+0.010000', str(bad/100)), 1)
    with pytest.raises(ValueError):
        calibrated_portrait.packet(TEXT, {}, None, [], 1, skin_response=[[0.,0.,bad]]*4)


def test_calibration_and_clipping():
    s = dict(Temperature=5800, Tint=10)
    a = np.full((55, 3), [.66, .48, .42])
    with pytest.raises(ValueError):
        color.fit([(a, a, s)])
    model = color.fit([(a, a+[.023, -.012, 0.], s)]*8)
    matrix = color.freeze(model, s)
    raw = np.full((255, 230, 3), [.66, .48, .42], dtype=np.float32)
    raw[100:105] = 1.
    adj = brush.apply(raw, [('Face',[(.5,.5)],.19,0.,0.,0.,0.)], matrix)
    assert adj[128,115,0] > raw[128,115,0] and adj[128,115,1] < raw[128,115,1]
    np.testing.assert_array_equal(adj[100:105], raw[100:105])
    np.testing.assert_array_equal(adj[0], raw[0])
    model['weights'][1][0][2] = np.nan
    with pytest.raises(ValueError):
        color.freeze(model, s)


def test_background_protection_and_cast_separation():
    frame = np.full((350,480,3), [130,160,94], dtype=np.uint8)
    person = np.zeros((350,480), np.float32)
    person[70:310,100:380] = 1
    frame[70:310,100:240] = [148,124,146]  # violet shade
    frame[70:310,240:380] = [180,115,47]   # warm light
    boxes = [[.25,.3,.19,.24], [.55,.3,.19,.24]]
    empty = np.zeros_like(person)
    assert not color.strokes(frame, (empty, empty), boxes, .1)
    strokes = color.strokes(frame, (person, empty), boxes+boxes, 0)
    faces = [v for v in strokes if v[0]=='Face']
    assert len(faces)==2 and faces[0][4]>12 and faces[1][4]<0
    bg = [v for v in strokes if v[0]=='Background']
    rgb = frame.astype(np.float32)/255
    out = brush.apply(rgb, bg)
    np.testing.assert_array_equal(out[person>0], rgb[person>0])
    assert out[35,35,1] < rgb[35,35,1]
    cast = brush.apply(rgb, faces)
    assert cast[150,166,2] < rgb[150,166,2] and cast[150,166,0] > rgb[150,166,0]
    assert not np.shares_memory(cast, rgb)
    assert 0 <= cast.min() <= cast.max() <= 1


def test_backlight_lift_requires_context_and_no_highlight_risk():
    frame = np.full((320,480,3), [80,56,45], dtype=np.uint8)
    person = np.zeros((320,480), np.float32)
    person[:,100:380] = 1
    def exposure():
        strokes = color.strokes(frame, (person, person), [[.4,.32,.2,.27]], 0)
        return next(v[3] for v in strokes if v[0]=='Face')
    assert exposure() == 0
    frame[person==0] = 242
    assert 0 < exposure() <= .24
    frame[::3] = 246
    assert exposure() == 0


def test_cast_correction_is_camera_and_intent_specific(tmp_path):
    frame = dict(camera='ILCE-7M3', wb_rggb=[3., 1., 1., 1.51])
    sensor = np.array([[1.6,-.4,-.2], [-.1,1.5,-.4], [0.,-.4,1.4]])
    s = dict(Tint=1)
    matrix = color.cast_matrix(frame, s, sensor)
    assert color.valid_cast(matrix)
    assert color.cast_matrix(frame, dict(Tint=30), sensor) is None
    assert color.cast_matrix(dict(frame, camera='Other'), s, sensor) is None
    assert color.cast_matrix(dict(frame, wb_rggb=[2.5,1,1,1.45]), s, sensor) is None
    assert color.cast_matrix(dict(frame, wb_rggb=[3,0,1,1.5]), s, sensor) is None
    xml = calibrated_portrait.packet(TEXT, s, None, [], 1, linear_cast=matrix)
    p = tmp_path/'cast.xmp'
    p.write_text(xml)
    native = read_lightroom_sidecar(p, include_detail=True)['native_finish']
    assert native['linear_cast'] == matrix
    rgb = np.full((90, 120, 3), .5, np.float32)
    rows = [dict(source='xmp', native_finish=native)]
    assert color.linear_cast(rgb, rows)[0,0,0] < .47
    rows[0]['source'] = 'raw'
    assert color.linear_cast(rgb, rows) is rgb
    with pytest.raises(ValueError):
        calibrated_portrait.packet(TEXT, s, None, [], 1, linear_cast=[[2., 0., 0.]]*3)


def test_high_key_protection_and_dark_recovery():
    settings = dict(Exposure2012=2.85, Contrast2012=65, Shadows2012=89, Highlights2012=-14)
    dark = dict(mid=.29, white=.01, subject=.5)
    adjusted = color.recover(settings, dark)
    assert adjusted['Exposure2012'] > settings['Exposure2012']
    assert adjusted['Shadows2012'] == 100
    assert adjusted['Contrast2012'] < settings['Contrast2012']
    for k,v in [('subject',.03), ('white',.38), ('mid',.76)]:
        assert color.recover(settings, dict(dark, **{k:v})) == settings
    person = np.zeros((320,480), np.float32)
    person[:,100:380] = 1
    rgb = np.full((320,480,3), 230, dtype=np.uint8)
    assert not color.strokes(rgb, (person, person), [], 0, recovery=.1)
    rgb[:] = [85, 121, 90]
    assert not color.strokes(rgb, (person, person), [], .12, recovery=1.6)
    strokes = color.strokes(rgb, (person, person), [], 0, recovery=.5)
    assert len(strokes)==1 and strokes[0][3] < -.1


def test_background_response_keeps_legacy_strokes_and_endpoints():
    legacy = ('Background', [(.5,.5)], .2, -.2)
    new = (*legacy, 0., 0., 0.)
    frame = np.full((160,240,3), .45, np.float32)
    original = brush.apply(frame, [legacy])
    selective = brush.apply(frame, [new])
    assert selective[80,120,0] < original[80,120,0] < .45
    assert .39 < selective[80,120,1] < .42
    np.testing.assert_array_equal(selective[0], frame[0])
    for v in (0., 1.):
        neutral = np.full_like(frame, v)
        np.testing.assert_array_equal(brush.apply(neutral,[legacy]), brush.apply(neutral,[new]))
