import numpy as np
import pytest

from aos_engine import calibrated_portrait as cp
from aos_engine import camera_finish as cf
from aos_engine import portrait_lens as lens
from aos_engine import portrait_light as light
from aos_engine import response
from aos_engine.xmp import read_lightroom_sidecar

TEXT = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
        '<rdf:Description crs:Exposure2012="+0.30"/></rdf:RDF>')


def test_direct_light_preserves_highlights_and_recovers_shade():
    model = light.fit([dict(ev=15, dE=-.21, dT=-270, face=.4, white=.45),
                       dict(ev=11, dE=.10, dT=-35, face=.4, white=.12)]*14)
    settings = dict(Exposure2012=1.30, Temperature=5900)
    m = dict(ev=15., subject=.14, face=.42, hot=.54, sky=.72, white=.42,
             hi=.76, warmth=.30, bg=.85, key=5500)
    sun = light.balance(settings, m, model)
    shade = light.balance(settings, dict(m, ev=12., white=.07, sky=.1, subject=.32), model)
    assert sun['Exposure2012'] < settings['Exposure2012'] < shade['Exposure2012']
    assert sun['Temperature'] < settings['Temperature']
    assert light.balance(settings, dict(m, subject=0, face=0), model) == settings
    assert light.balance(settings, dict(m, ev=5), model) == settings
    assert light.balance(settings, dict(m, ev=10, hot=.91, white=.08), model) == settings
    assert light.fit([])['shade'] == [0., 0.]


def test_measure_handles_scene_without_subject():
    rgb = np.full((60, 40, 3), .45, np.float32)
    v = light.meter(rgb, [], np.zeros((60, 40)), {})
    assert v['face'] == 0 and np.isfinite(list(v.values())).all()
    with pytest.raises(ValueError):
        light.meter(rgb, [], np.zeros((40, 60)), {})
    with pytest.raises(ValueError):
        light.meter(rgb, [], np.full((60, 40), np.nan), {})


def test_lens_fit_and_rotation():
    r = np.linspace(.05, .9, 51)
    obs = [(r, -.015*r+.002)]*8
    assert lens.fit(obs[:5]) is None
    curve = lens.fit(obs)
    np.testing.assert_allclose(np.polynomial.polynomial.polyval(r, curve), obs[0][1], atol=1.e-5)
    image = np.random.default_rng(185).uniform(.2, .8, (135, 188, 3)).astype('f')
    mapped = lens.apply(image, curve)
    assert not np.array_equal(image, mapped)
    np.testing.assert_allclose(lens.apply(np.rot90(image), curve),
                               np.rot90(mapped), atol=.0002)
    for bad in [[.2, .2, .2], [True, 0, 0], [np.nan, 0, 0]]:
        assert lens.apply(image, bad) is image


def test_scene_color_fit_and_roundtrip(tmp_path):
    rng = np.random.default_rng(185)
    f = dict(camera='c', lens='l', as_shot_temp=5000)
    v = dict(Temperature=5500, Tint=3, Contrast2012=30, Exposure2012=1)
    pairs = []
    for _ in range(16):
        im = rng.uniform(.1, .8, (250, 3))
        r, lightness = rng.uniform(0., 1., (2, 250))
        pairs.append((f, v, im, r, im+.08*r[:, None], lightness))
    with pytest.raises(ValueError):
        response.fit(pairs[:2])
    model = response.fit(pairs)
    assert response.freeze(model, dict(f, lens='unknown'), v) is None
    matrix = response.freeze(model, f, v)
    assert cf.valid(matrix)
    curve = [-.005, .01, -.006]
    text = cp.packet(TEXT, v, matrix, [], 1, radial=curve)
    p = tmp_path/'response.xmp'
    p.write_text(text)
    state = read_lightroom_sidecar(p, include_detail=True)['native_finish']
    assert state == dict(optics=matrix, radial=curve)
    p.write_text(text.replace('LensProfileEnable="1"', 'LensProfileEnable="0"'))
    assert 'native_finish' not in read_lightroom_sidecar(p, include_detail=True)
    image = np.full((247, 410, 3), .4, np.float32)
    y = cf.apply(image, matrix)
    assert y[0, 0, 0] > .46
    assert y.shape == image.shape
    np.testing.assert_allclose(cf.apply(np.rot90(image), matrix), np.rot90(y), atol=1.e-5)
    np.testing.assert_allclose(y[:, 205, 0], .4+.08*cf.radius2(*y.shape[:2])[:, 205], atol=.012)


def test_extremes_require_dark_subject_and_headroom():
    m = dict(ev=15, subject=.2, face=.33, hot=.4, mid=.1, hi=.21, sky=.3, white=.1,
             bg=.65, warmth=.17, key=5500, cast=.02)
    v = dict(Exposure2012=3.9, Temperature=5400, Highlights2012=-90, Shadows2012=89)
    fit = dict(sun=[0, 0], shade=[0, 0], protect_extremes=True)
    result = light.balance(v, m, fit)
    assert result['Exposure2012'] == 5 and result['Highlights2012'] == -100
    assert result['Shadows2012'] == 100
    for skip in [dict(face=0), dict(hi=.75), dict(subject=0), dict(bg=.17)]:
        scene = dict(m, **skip)
        before = light.balance(v, scene, dict(fit, protect_extremes=False))
        assert light.balance(v, scene, fit) == before
    indoor = dict(m, ev=4, warmth=.48, hi=.91)
    amber = light.balance(dict(v, Temperature=3400), indoor, fit)
    assert amber['Exposure2012'] < 3.9 and amber['Temperature'] == 3400
    assert light.balance(v, indoor, fit) == v
    cool = light.balance(v, dict(m, ev=10, cast=-.1, sky=.72, hi=.63), fit)
    assert cool['Temperature'] > v['Temperature']
