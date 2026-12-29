import json

import numpy as np
import pytest

from aos_engine import backlight as bl
from aos_engine import portrait_finish as pf


def prior():
    return {**{k: [[int(x), int(x)] for x in pf.KNOTS] for k in pf.CHANNELS},
            "Vibrance": 3, "Saturation": -1}


def frame(background=245, face=(99, 72, 54)):
    img = np.full((120, 180, 3), background, np.uint8)
    img[40:108, 60:120] = face
    return img, [[.36, .35, .28, .43]], [0, 5200, 2, 10, 30, -20], 200


def training():
    img, boxes, sliders, iso = frame()
    rgb = np.random.default_rng(77).uniform(.1, .85, size=(610, 3))
    for n in range(24):
        yield n%4, dict(img=img, boxes=boxes, sliders=sliders, iso=iso,
                        render=rgb, target=rgb+[.04, .02, .01], skin=rgb[:, 0] > .7)


def test_backlight_requires_broad_sourcelight_and_shaded_subject():
    score = lambda args: bl.features(*args)[-1]
    assert score(frame()) > .9
    assert score(frame(60)) == 0.
    assert score(frame(face=(240, 216, 192))) == 0.
    img, boxes, sliders, iso = frame()
    assert score((img, [], sliders, iso)) <= .42
    img, boxes, sliders, iso = frame(68)
    img[0:5, 0:5] = 255
    assert score((img, boxes, sliders, iso)) == 0.


def test_group_fit_and_portable_curves():
    model = json.loads(json.dumps(bl.fit(training()), allow_nan=False))
    assert model["head"]["count"] == 24 and model["shoots"] == 4
    base = prior()
    recovered = bl.recover(model, *frame(), base)
    assert base == prior()
    assert recovered == pf.customize(recovered, dict.fromkeys(pf.DIALS, 0))
    for k in pf.CHANNELS:
        y = np.array(recovered[k])[:, 1]
        assert np.all(np.diff(y) >= 12)
        assert y[0] == 0 and y[-1] == 255
        assert y[1] > 60 and y[2] > 110 and y[5] <= 225
    bright = bl.recover(model, *frame(face=(220, 192, 158)), base)
    assert bright[pf.CHANNELS[0]][2][1] < recovered[pf.CHANNELS[0]][2][1]
    assert set(recovered) == set(base)


def test_saturated_red_and_neutral_white_have_different_headroom():
    model = bl.fit(training())
    image, boxes, sliders, iso = frame()
    neutral = bl.recover(model, image, boxes, sliders, iso, prior())
    image[:40] = [255, 32, 20]
    red = bl.recover(model, image, boxes, sliders, iso, prior())
    assert neutral["Saturation"] > red["Saturation"] == prior()["Saturation"]
    assert red["Vibrance"] == prior()["Vibrance"]
    full = bl.recover(model, *frame(), dict(prior(), Vibrance=99, Saturation=100))
    assert full["Saturation"] == full["Vibrance"] == 100


def test_guard_training_and_recovery():
    with pytest.raises(ValueError, match="four shoots"):
        bl.fit([(0, d) for _, d in training()])
    with pytest.raises(ValueError, match="Invalid aligned"):
        bl.fit([(g, dict(d, target=np.full((610, 3), np.nan))) for g, d in training()])
    with pytest.raises(ValueError, match="RGB"):
        bl.features(np.array([1]), [], [], 10)
    with pytest.raises(ValueError, match="Unsupported"):
        bl.recover({"version": -1}, *frame(), prior())
    with pytest.raises(ValueError, match="seven"):
        bl.recover(bl.fit(training()), *frame(), dict(prior(), ToneCurvePV2012Red=[]))


def test_keep_existing_edit_for_flash_missing_or_mixed_faces():
    model = bl.fit(training())
    img, boxes, sliders, iso = frame()
    assert bl.recover(model, img, [], sliders, iso, prior()) == prior()
    assert bl.recover(model, *frame(70), prior()) == prior()
    # Two people with different facial lightness in the same bright scene.
    group = np.repeat(img, 2, axis=1)
    group[:, :180] = img
    group[:, 180:] = frame(face=(187, 156, 125))[0]
    pair = [[.18, .35, .14, .43], [.68, .35, .14, .43]]
    assert bl.recover(model, group, pair, sliders, iso, prior()) == prior()


def test_evenly_exposed_against_white_stays_at_previous_edit():
    model = bl.fit(training())
    base = prior()
    subject = frame(background=250, face=(171, 126, 106))
    assert bl.features(*subject)[-1] >= .12
    assert bl.recover(model, *subject, base) == base
