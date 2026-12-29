import json

import numpy as np
import pytest

from aos_engine import scene_color as sc
from aos_engine.portrait_finish import patch_sidecar
from aos_engine.region_xmp import read_regions, write_regions
from aos_engine.xmp import parse_tone_curves


def prior():
    return dict({k: [[int(x), int(x)] for x in sc.KNOTS] for k in sc.CHANNELS},
                Vibrance=7, Saturation=-2)


def example():
    rng = np.random.default_rng(182)
    rgb = rng.uniform(.09, .85, (72, 96, 3)).astype(np.float32)
    rgb[:, 22:44] = [.68, .18, .24]
    yy, xx = np.indices(rgb.shape[:2])
    xy = np.column_stack(((xx.ravel()+.5)/96, (yy.ravel()+.5)/72))
    source = rgb.reshape(-1, 3)
    target = np.clip(source*[1.12, 1.04, .97], 0, 1)
    masks = ((xx < 65).astype(np.float32), (xx < 16).astype(np.float32))
    return dict(img=np.rint(rgb*255).astype(np.uint8), render=source, xy=xy, target=target,
                iso=250, sliders=[0, 5200, 4, 21, 30, -35]), masks


def test_scene_retrain_and_sidecar():
    d, fields = example()
    settings = dict.fromkeys(sc.KEYS, 0)
    settings.update(subject=.2, face=-.12, temperature=2, red_sat=5)
    original = prior()
    row = sc.measurement(0, d, fields, settings, original)
    assert row[-1] is not None
    with pytest.raises(ValueError, match="four shoots"):
        sc.fit([row]*30)
    model = sc.fit([(i % 4, *row[1:]) for i in range(28)])
    model = json.loads(json.dumps(model, allow_nan=False))
    assert model["shoots"] == 4 and model["pairs"] == 28
    args = d["img"], fields, d["sliders"], d["iso"], original, settings
    patch, knobs = sc.predict(model, *args)
    assert original == prior() and settings["red_sat"] == 5
    assert patch != original and patch["Vibrance"] == 7
    assert patch[sc.CHANNELS[0]][3][1] > patch[sc.CHANNELS[2]][3][1]
    for key in ("subject", "background"):
        assert knobs[key] == settings[key]
    text = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
            'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
            '<rdf:Description crs:Exposure2012="+0.20" /></rdf:RDF>')
    packet = write_regions(patch_sidecar(text, patch), knobs)
    assert read_regions(packet) == knobs
    assert len(parse_tone_curves(packet, strict=True)[sc.CHANNELS[0]]) == 7
    assert sc.predict(dict(model, gains=[0.]*5), *args) == (original, settings)
    with pytest.raises(ValueError, match="calibration"):
        sc.predict(dict(model, gains=[0, 0, np.inf, 0, 1]), *args)
    with pytest.raises(ValueError, match="aligned"):
        sc.measurement(0, dict(d, xy=d["xy"]-2), fields, settings, original)


def test_curve_compensation_protects_previous_complexion():
    rgb = np.full((64, 48, 3), [.67, .49, .38], np.float32)
    person = np.ones(rgb.shape[:2], np.float32)
    skin = person.copy()
    skin[:, 24:] = 0.
    original = np.array([.15, .07, -.09, 2., 3., 0., 0.], np.float32)
    shift = np.broadcast_to([[13.], [7.], [4.]], (3, 5))
    adjusted = rgb + np.array([13., 7., 4.], np.float32)/255
    values = sc._protect_skin(rgb, person, skin, sc._prior(prior()), shift, original, original)
    target = sc._transform(rgb, person, skin, original)
    unprotected = sc._transform(adjusted, person, skin, original)
    protected = sc._transform(adjusted, person, skin, values)
    assert np.abs(protected-target).mean() < np.abs(unprotected-target).mean()*.75
    np.testing.assert_array_equal(protected[:, 24:], unprotected[:, 24:])


def test_warm_highlights_protect_amber_light_and_deep_shadows():
    scene = np.zeros(35)
    scene[21] = .2
    def shift():
        return sc._offset(np.zeros(15), scene, tone=1., color=1., warmth=1., contrast=1.)
    clean = shift()
    assert clean[0, -1] > clean[2, -1]
    assert np.all(clean[:, 0] < 0) and np.all(clean[:, 3] > 0)
    scene[7] = .6
    assert np.all(shift()[:, 0] > clean[:, 0])
    scene[5] = .34
    assert np.allclose(shift()[:, 0], 0)
    scene[12] = scene[15] = .39
    scene[21] = .005
    scene[27] = .13
    assert shift()[0, -1] < shift()[2, -1]


def test_no_person_no_red_override_and_curve_limits():
    d, _ = example()
    empty = np.zeros(d["img"].shape[:2], np.float32)
    def head(n, offsets):
        return dict(mean=np.zeros(n), scale=np.ones(n), offset=offsets,
                    weights=np.zeros((n, len(offsets))))
    model = dict(version=sc.VERSION, curves=head(35, [70, -75, 50, 75, -75]*3),
                 reds=head(39, [5, 15]))
    original = prior()
    for key in sc.CHANNELS:
        original[key][3][1] = 90
    neutral = dict.fromkeys(sc.KEYS, 0)
    patch, controls = sc.predict(model, d["img"], (empty, empty), d["sliders"], 125, original, neutral)
    assert controls == neutral
    for k in sc.CHANNELS:
        points = np.asarray(patch[k])
        assert np.all(np.diff(points[:, 1]) > 0)
        assert points[0, 1] == 0 and points[-1, 1] == 255
