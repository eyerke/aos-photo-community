import json

import numpy as np
import pytest

from aos_engine import region_profile as rp
from aos_engine import region_xmp as rx
from aos_engine.portrait_regions import regions
from aos_engine.xmp import parse_xmp_sliders, read_lightroom_sidecar

TEXT = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
        '<rdf:Description crs:Exposure2012="+0.30" crs:Texture="-20"/></rdf:RDF>')


def controls(**kwargs):
    return dict(dict.fromkeys(rp.KEYS, 0), **kwargs)


def test_independent_regions():
    image = np.full((520, 60, 3), .45, dtype=np.float32)
    person = np.zeros(image.shape[:2], np.float32)
    person[:, :30] = 1.
    skin = person.copy()
    skin[:, 15:] = 0.
    for key, columns in [("face", [True, False, False]), ("subject", [True, True, False]),
                         ("background", [False, False, True]), ("temperature", [True, False, False]),
                         ("tint", [True, False, False])]:
        settings = controls(**{key: 8 if key in ("temperature", "tint") else .25})
        edited = rp.apply(image, (person, skin), settings)
        assert [bool(np.any(image[:, c] != edited[:, c])) for c in (7, 23, 43)] == columns
        assert np.max(np.ptp(edited, axis=0)) == 0
    assert rp.apply(image, (person, skin), controls()) is image
    with pytest.raises(ValueError):
        rp.apply(image, (person, skin), controls(face=np.nan))


def test_suit_does_not_lift_well_lit_skin(monkeypatch):
    img = np.full((100, 150, 3), 125, np.uint8)
    img[:, :80] = 38
    img[:, :21] = 183
    person = np.zeros(img.shape[:2], np.float32)
    person[:, :80] = 1
    skin = np.zeros_like(person)
    skin[:, :21] = 1
    heads = dict(subject=[.5], background=[.3], face=[9., 1., -2.])
    monkeypatch.setattr(rp, "_infer", lambda estimate, _: estimate)
    def predict(version):
        return rp.predict(dict(version=version, heads=heads), img, (person, skin),
                          [0, 5000, 4, 0, 12, -25], 400)
    current = predict(2)
    assert current["background"] > 0
    assert current["subject"] + current["face"] == 0
    assert predict(1)["subject"] > current["subject"]
    with pytest.raises(ValueError, match="Unsupported"):
        predict(42)


def test_training_prioritizes_midtones_over_near_black_clothing():
    dark = np.full(60, .10)
    mid = np.full(40, .48)
    assert rp._exposure_label(np.r_[dark, mid], np.r_[dark*2, mid]) == 0


def test_independent_calibration_tapers_reds(monkeypatch):
    person = np.zeros((90, 120), np.float32)
    person[:, :60] = 1
    skin = np.zeros_like(person)
    heads = dict(subject=[.25], background=[0.], reds=[0., 0.])
    current = dict(version=2, heads=heads, pairs=140, shoots=12)
    first = dict(version=1, heads=dict(heads, subject=[-.2], background=[.12]), pairs=90, shoots=10)
    combined = rp.combine(current, first, red_boost=7)
    assert current["heads"] == heads
    assert combined["heads"]["subject"] == current["heads"]["subject"]
    assert combined["heads"]["background"] == first["heads"]["background"]
    monkeypatch.setattr(rp, "_infer", lambda estimate, _: estimate)
    def predict(color):
        img = np.full((*person.shape, 3), color, np.uint8)
        return rp.predict(combined, img, (person, skin), [0, 5000, 4, 0, 12, -25], 400)
    assert predict([162, 86, 84])["red_sat"] == 7
    assert predict([250, 8, 13])["red_sat"] == 0
    assert predict([121, 120, 118])["red_sat"] == 0
    with pytest.raises(ValueError, match="Invalid red"):
        rp.combine(current, first, red_boost=np.nan)


def test_red_mixer_leaves_orange_and_neutrals():
    rgb = np.array([[[.85,.12,.10],[.8,.65,.13],[.42,.42,.42],[.25,.29,.8]]], np.float32)
    blank = np.zeros((1, 4), np.float32)
    edited = rp.apply(rgb, (blank, blank), controls(red_sat=17, red_hue=5))
    assert not np.array_equal(edited[:, 0], rgb[:, 0])
    np.testing.assert_array_equal(edited[:, 1:], rgb[:, 1:])


def test_xmp_round_trip_and_conflicts(tmp_path):
    knobs = controls(subject=.18, background=-.13, face=-.11, temperature=7, tint=-3, red_sat=9)
    text = rx.write_regions(TEXT, knobs)
    assert text.count('What="Mask/Image"') == 3
    assert 'MaskSubCategoryID="2"' in text and 'MaskInverted="true"' in text
    assert rx.read_regions(text) == knobs
    assert parse_xmp_sliders(text)["Texture"] == "-20"
    path = tmp_path/"sample.xmp"
    path.write_text(text)
    assert read_lightroom_sidecar(path, include_detail=True)["native_finish"]["regions"] == knobs
    assert "native_finish" not in read_lightroom_sidecar(path)
    disabled = text.replace('CorrectionActive="true"', 'CorrectionActive="false"')
    assert rx.read_regions(disabled) == controls(red_sat=9)
    assert rx.read_regions(text.replace('MaskSubCategoryID="2"', 'MaskSubCategoryID="5"')) is None
    assert rx.read_regions(text.replace('MaskValue="1"', 'MaskValue="nan"')) is None
    assert rx.read_regions(TEXT) is None
    assert rx.write_regions(TEXT, controls()) == TEXT
    for existing in (text, TEXT.replace('crs:Texture', 'crs:HueAdjustmentRed')):
        with pytest.raises(ValueError, match="preserved"):
            rx.write_regions(existing, knobs)


def test_skin_does_not_leak_outside_person():
    image = np.full((100, 100, 3), [190,125,99], dtype=np.uint8)
    person = np.zeros((100, 100), np.float32)
    person[:, :50] = 1.
    _, skin = regions(image, [[.25,.25,.5,.5]], person)
    assert skin[49, 42] > .5 and not np.any(skin[:, 50:])
    assert not np.any(regions(image, [], person)[1])


def test_regional_learning_has_no_image_data_and_abstains_without_person():
    rng = np.random.default_rng(3)
    img = np.full((96,96,3), [180, 80, 74], np.uint8)
    person = np.zeros(img.shape[:2], np.float32)
    person[:, :48] = 1
    skin = person.copy()
    skin[:, 24:] = 0.
    xy = rng.uniform(size=(1600, 2))
    rgb = img[(xy[:,1]*96).astype(int), (xy[:,0]*96).astype(int)]/np.float32(255)
    sample = dict(render=rgb, target=rgb+.035, xy=xy, img=img, sliders=[0,5200,2,0,13,-20], iso=400)
    rows = [rp.measurements(g, sample, (person, skin)) for g in range(4)]
    with pytest.raises(ValueError, match="four shoots"):
        rp.fit(rows[:2]*12)
    model = json.loads(json.dumps(rp.fit(rows*6), allow_nan=False))
    assert model["shoots"] == 4
    assert all("img" not in h and "xy" not in h for h in model["heads"].values())
    result = rp.predict(model, img, (person, skin), sample["sliders"], 400)
    assert result["subject"] > 0 and result["background"] > 0
    blank = np.zeros_like(person)
    assert rp.predict(model, img, (blank, blank), sample["sliders"], 400) == controls()
    assert rp.predict(model, img, (person, blank), sample["sliders"], 400)["temperature"] == 0
    with pytest.raises(ValueError):
        rp.measurements(0, dict(sample, xy=xy+1.), (person, skin))
