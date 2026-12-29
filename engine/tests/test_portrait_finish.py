import json

import numpy as np
import pytest

from aos_engine import portrait_finish as pf
from aos_engine.raw_decode import _white_balance_levels
from aos_engine.xmp import parse_tone_curves, parse_xmp_sliders


def test_dng_neutral_with_maker_note_priority():
    dng = {"IFD0:DNGVersion": "1 4 0 0", "IFD0:AsShotNeutral": "0.5 1 0.4"}
    assert _white_balance_levels(dng) == [2048, 1024, 1024, 2560]
    assert _white_balance_levels(dict(dng, WB_RGGBLevels="1 2 3 4")) == [1, 2, 3, 4]
    assert not _white_balance_levels(dict(dng, CFAPlaneColor="2 1 0"))
    assert not _white_balance_levels({"AsShotNeutral": "0.5 1 0.4"})
    for v in ("1 0 1", "nan 1 1", "1 1", "1 1 1 1", "-1 1 1"):
        assert not _white_balance_levels({**dng, "IFD0:AsShotNeutral": v})


def model():
    rng = np.random.default_rng(17)
    rgb = rng.uniform(.15, .85, size=(400, 3))
    points = np.column_stack([rgb, rgb, rgb, rgb+[.05, .02, -.01], np.zeros(len(rgb))])
    vector = pf.features((rgb.reshape(20,20,3)*255).astype(np.uint8), [], np.zeros(6))
    rows = [(i % 3, vector, points) for i in range(24)]
    return pf.fit(rows), vector


def test_round_trip_preserves_geometry_and_skin_smoothing():
    fitted, vector = model()
    profile = dict(format="studio-y-finish-1", model=json.loads(json.dumps(fitted)),
                   dials=dict.fromkeys(pf.DIALS, 0), protect=True)
    patch = pf.recipe(profile, vector, {"Vibrance": 0, "Saturation": -5})
    assert patch[pf.CHANNELS[0]][3][1] > patch[pf.CHANNELS[2]][3][1]
    text = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
            'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
            '<rdf:Description crs:CropAngle="-1.22" crs:Texture="-20" '
            'crs:ToneCurveName2012="Linear"/></rdf:RDF>')
    edited = pf.patch_sidecar(text, patch)
    props = parse_xmp_sliders(edited)
    assert props["CropAngle"] == "-1.22" and props["Texture"] == "-20"
    assert props["ToneCurveName2012"] == "Custom"
    assert len(parse_tone_curves(edited, strict=True)) == 3
    with pytest.raises(ValueError):
        pf.patch_sidecar(edited, patch)


def test_dials_and_training_guards():
    fitted, vector = model()
    out = pf.predict(fitted, vector, {"Vibrance": 99, "Saturation": 99})
    assert out["Vibrance"] <= 100
    for dial in (-100, 100):
        tuned = pf.customize(out, dict.fromkeys(pf.DIALS, dial))
        for k in pf.CHANNELS:
            yy = np.asarray(tuned[k])[:,1]
            assert yy[0] == 0 and yy[-1] == 255 and np.all(np.diff(yy)>0)
    with pytest.raises(ValueError):
        pf.customize(out, dict.fromkeys(pf.DIALS, 101))
    with pytest.raises(ValueError):
        pf.fit([(0, vector, np.ones((400,13)))])
    with pytest.raises(ValueError):
        pf.fit([(0, vector, np.zeros((12,13)))])
