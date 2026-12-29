import numpy as np
import pytest

from aos_engine import calibrated_portrait as cp
from aos_engine import portrait_brush as brush
from aos_engine import portrait_fill as fill
from aos_engine import portrait_render as render
from aos_engine.xmp import read_lightroom_sidecar

MODEL = {"version": 1}
SETTINGS = dict(Temperature=5900, Tint=9, Exposure2012=.45, Contrast2012=30,
                Highlights2012=-10, Shadows2012=24, Texture=-15, Clarity2012=-9)
FRAME = dict(camera="ILCE-7M3", iso=200)
TEXT = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
        '<rdf:Description crs:Exposure2012="+0.30"/></rdf:RDF>')


def _group(count):
    image = np.full((320, 480, 3), 220, np.uint8)
    boxes = []
    for i in range(count):
        x, y = 15+35*(i % 12), 55+53*(i//12)
        image[y:y+24, x:x+20] = [134, 91, 65]
        image[y:y+24, x:x+10] = [168, 119, 80]
        boxes.append((x/480, y/320, 20/480, 24/320))
    fields = (np.zeros(image.shape[:2], 'f'),)*2
    return image, fields, boxes


def test_packed_group_rechecked_and_serialized_as_interior_points(monkeypatch):
    rgb, fields, boxes = _group(32)
    monkeypatch.setattr(fill, "_recheck", lambda _: boxes[::-1])
    result = fill.adjust(MODEL, rgb, fields, boxes, [], None, SETTINGS, 100)
    assert len(result) <= 24 and all(b[0] == "Face" and 0 < b[3] <= .22 for b in result)
    assert sum(len(b[1]) for b in result) == len(boxes)
    text = brush.write(TEXT, result, 6)
    loaded = brush.read(text, 6)
    assert sum(len(b[1]) for b in loaded) == 32
    before = rgb.astype('f')/255.
    after = brush.apply(before, loaded)
    np.testing.assert_array_equal(before[:40], after[:40])
    assert after[67, 25].mean() > before[67, 25].mean()


def test_recheck_ignores_duplicates_and_uncertain_or_unsupported_faces(monkeypatch):
    rgb, fields, boxes = _group(8)
    monkeypatch.setattr(fill, "_recheck", lambda _: boxes[:1]*8)
    assert fill.adjust(MODEL, rgb, fields, boxes, [], None, SETTINGS, 200) == []
    monkeypatch.setattr(fill, "_recheck", lambda _: boxes)
    assert fill.adjust(MODEL, rgb, fields, boxes[:3], [], None, SETTINGS, 200) == []
    assert fill.adjust(MODEL, np.full_like(rgb, 245), fields, boxes, [], None, SETTINGS, 200) == []
    assert not fill._confirmed([(0, 0, 1, 1), (.8, .9, .2, .4)], boxes, (320, 480))
    with pytest.raises(ValueError):
        fill.adjust({"version": 9}, rgb, fields, boxes, [], None, SETTINGS, 100)


def test_warm_reception_needs_dim_face_and_tungsten_without_flash():
    base = dict(SETTINGS, Temperature=3050)
    info = dict(scene="interior", face=41., light=[4, 24, 68])
    after = fill.night(base, info, 3200)
    assert after["Exposure2012"] > base["Exposure2012"]
    assert after["Highlights2012"] < base["Highlights2012"]
    assert after["Shadows2012"] > base["Shadows2012"]
    for key in ("Texture", "Clarity2012", "Temperature", "Tint"):
        assert after[key] == base[key]
    assert fill.night(SETTINGS, info, 3200) == SETTINGS
    assert fill.night(base, info, 200) == base
    for changes in [dict(face=None), dict(face=79.), dict(light=[6, 68, 97]), dict(scene="flash")]:
        assert fill.night(base, dict(info, **changes), 3200) == base


def test_existing_adjustment_is_limited_only_where_recovery_is_stacked():
    a = np.full((120, 240, 3), (192, 122, 94), np.uint8)
    fields = np.ones(a.shape[:2], 'f'), np.ones(a.shape[:2], 'f')
    old = [('Face', [(.25, .5)], .085, .35, 0., 0., 0.),
           ('Face', [(.75, .5)], .085, -.14, 0., 0., 0.),
           ('Sky', [(.4, .1)], .04, -.1)]
    after = fill.adjust(MODEL, a, fields, [], old, None, dict(SETTINGS, Exposure2012=1.6), 100)
    assert 0 <= after[0][3] < .35 and old[0][3] == .35
    assert after[1:] == old[1:]


def _pairs():
    rng = np.random.default_rng(204)
    for index in range(12):
        rgb = rng.uniform(.08, .87, (100, 3))
        yield (index//3, FRAME, SETTINGS, rgb, rgb+.025, np.arange(100)<24)


def test_native_residual_has_neutral_endpoints_and_safe_fallback(tmp_path):
    model = render.fit(_pairs())
    response = render.freeze(model, FRAME, SETTINGS)
    assert np.asarray(response).shape == (8, 3)
    assert not np.any(response[:2]) and np.any(response[2:])
    assert render.freeze(model, FRAME, SETTINGS, True) is None
    assert render.freeze(model, dict(FRAME, camera="Other"), SETTINGS) is None
    assert render.freeze(None, FRAME, SETTINGS) is None
    matrix = np.zeros((36, 3)).tolist()
    path = tmp_path/"test.xmp"
    path.write_text(cp.packet(TEXT, SETTINGS, matrix, [], 1, finish_color=response))
    loaded = read_lightroom_sidecar(path, include_detail=True)['native_finish']
    assert loaded == dict(optics=matrix, finish_color=response)
    path.write_text(path.read_text().replace('LensProfileEnable="1"', 'LensProfileEnable="0"'))
    assert "native_finish" not in read_lightroom_sidecar(path, include_detail=True)


def test_malformed_or_insufficient_render_pairs_fail_closed():
    rows = list(_pairs())
    with pytest.raises(ValueError):
        render.fit(rows[:10])
    with pytest.raises(ValueError):
        render.fit([("same", *r[1:]) for r in rows])
    rows[0][3][0, 0] = np.nan
    with pytest.raises(ValueError):
        render.fit(rows)
    with pytest.raises(ValueError):
        render.freeze(dict(cameras=[FRAME['camera']], version=1, weights=[[1]]), FRAME, SETTINGS)
    with pytest.raises(ValueError):
        cp.packet(TEXT, SETTINGS, [[0]*3]*36, [], 1, finish_color=np.full((8, 3), np.inf))
    with pytest.raises(ValueError, match="requires a relighting model"):
        cp.recipe(dict(fill=MODEL), {}, None, [], {})
