"""Regression tests for the optional Portrait 201 layer."""
from datetime import datetime, timedelta

import numpy as np
import pytest

from aos_engine import portrait_intent as intent

SETTINGS = dict(Exposure2012=1., Temperature=5900, Tint=9, Highlights2012=-14,
                Clarity2012=-10, Texture=-10)
MODEL = dict(version=1, weights=[-4., 4.])
WIDE = dict(scene='daylight', face=None, person=.13, backdrop=67., warmth=17.,
            hot=.05, separation=0.)
PORTRAIT = dict(WIDE, face=59., person=.61, separation=8.)
TIGHT = [[.3, .15, .37, .41]]


def edit(info, boxes, **kw):
    return intent.adjust(MODEL, info, boxes, SETTINGS, SETTINGS, **kw)


def test_portrait_framing_changes_exposure_only_with_evidence():
    assert .60 < edit(WIDE, [])['Exposure2012'] < .8
    assert edit(WIDE, [])['Temperature'] > SETTINGS['Temperature']
    for ambiguous in [dict(WIDE, person=0.), dict(WIDE, warmth=1.), dict(WIDE, backdrop=12.)]:
        assert edit(ambiguous, []) == SETTINGS
    assert edit(WIDE, [], ev=5.) == SETTINGS
    assert edit(PORTRAIT, [[.1, .1, .08, .1]]) == SETTINGS
    assert edit(PORTRAIT, TIGHT)['Exposure2012'] > 1.1
    assert edit(dict(PORTRAIT, face=84.), TIGHT) == SETTINGS
    assert edit(dict(PORTRAIT, scene='flash'), TIGHT, gallery_ev=.09) == SETTINGS
    assert edit(PORTRAIT, TIGHT)['Texture'] == -10
    assert edit(PORTRAIT, TIGHT)['Clarity2012'] == -10
    assert SETTINGS['Exposure2012'] == 1.


def test_exposure_model_selects_by_shoot_and_refuses_bad_profiles():
    rows = []
    for i in range(6):
        for _ in range(3):
            rows.append(dict(comp=WIDE, boxes=[], scene=[-5.], shoot=str(i)))
            rows.append(dict(comp=PORTRAIT, boxes=TIGHT, scene=[5.], face=[6.], shoot=str(i)))
    result = intent.fit(rows)
    assert result['count'] == 36 and result['shoots'] == 6
    assert result['weights'][0] < 0 < result['weights'][1]
    assert 'boxes' not in result
    with pytest.raises(ValueError):
        intent.fit([dict(r, shoot='one') for r in rows])
    for model in (dict(MODEL, version=3), dict(MODEL, weights=[0., np.nan]),
                  dict(MODEL, weights=[1.]), dict(MODEL, weights=[4., 100.])):
        with pytest.raises(ValueError):
            intent.adjust(model, WIDE, [], SETTINGS, SETTINGS)
    alternating = [dict(row, face=None, scene=[(-1.)**int(row['shoot'])]) for row in rows]
    assert intent.fit(alternating)['weights'] == [0., 0.]


def test_gallery_respects_exposure_compensation_and_scene_cuts():
    now = datetime(2025, 1, 1)
    a = dict(time=now, body='A', lens='50', count=1, ev=9., median=.45,
             high=.85, color=np.zeros(4), size=.09, exposure=1.)
    b = dict(a, exposure=1.3, time=now+timedelta(seconds=6))
    pair = dict(a=a, b=b)
    corrections = intent.corrections(pair)
    assert 0 < corrections['a'] < .095
    assert corrections['a'] == -corrections['b']
    assert corrections == intent.corrections(dict(reversed(pair.items())))
    for change in (dict(ev=9.3), dict(body='B'), dict(lens='85'), dict(median=.8),
                   dict(size=.4), dict(count=2), dict(color=np.ones(4)),
                   dict(time=now+timedelta(minutes=3)), dict(exposure=2.)):
        assert not any(intent.corrections(dict(a=a, b=dict(b, **change))).values())
    assert intent.corrections(dict(a=None, b=b)) == dict(a=0., b=0.)
    assert intent.signature({}, None, [], {}, {}) is None
    assert intent.signature(dict(captured_at=now.isoformat()), None, [], {}, {}, True) is None
    assert max(abs(v) for v in intent.corrections(dict(a=a, b=b, c=b)).values()) <= .095


def test_renderer_strength_bounded_and_legacy_unchanged():
    from aos_engine import portrait_scene
    m = np.zeros((36, 3))
    v = np.array([2., -2., 12.])
    assert portrait_scene.calibrate(m, v) == portrait_scene.calibrate(m, v, gain=.42)
    calibrated = np.asarray(portrait_scene.calibrate(m, v, gain=1.))
    np.testing.assert_allclose(calibrated[2], [.02, -.02, .032])
    assert not np.delete(calibrated, 2, axis=0).any()
    for invalid in (-.1, float('nan'), 1.01):
        with pytest.raises(ValueError):
            portrait_scene.calibrate(m, v, gain=invalid)
