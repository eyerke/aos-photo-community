import numpy as np
import pytest

from aos_engine import scene_meter as meter

SLIDERS = dict(Exposure2012=0, Temperature=7200, Tint=30, Shadows2012=0, Highlights2012=0)
META = dict(as_shot_temp=4800, as_shot_tint=4, iso=800)
FACE = dict(bbox=[.25, .25, .5, .5])


def portrait(low=.18, high=.39, sky=.8):
    frame = np.full((96, 96, 3), sky, dtype=np.float32)
    frame[24:72, 24:72] = np.linspace(low, high, 48)[:, None, None]
    return frame


def test_subject_fill_is_bounded_and_preserves_highlights():
    changes, notes = meter.measure(portrait(), SLIDERS, META, [FACE])
    assert 0 < changes["Exposure2012"] <= .22
    assert 0 < changes["Shadows2012"] <= 20 and "scene-backlit" in notes
    bright, _ = meter.measure(portrait(sky=.99), SLIDERS, dict(META, iso=6400), [FACE])
    assert 0 < bright["Shadows2012"] <= 10 and "Exposure2012" not in bright
    unchanged, notes = meter.measure(portrait(.04, .18), SLIDERS, META, [FACE])
    assert not unchanged and "scene-silhouette" in notes
    hot, _ = meter.measure(portrait(.8, 1., .4), SLIDERS, META, [FACE])
    assert hot == {"Highlights2012": -12}


def test_opposing_light_does_not_neutralize_the_scene(monkeypatch):
    frame = portrait()
    frame[:, :48, 0] -= .12
    frame[:, 48:, 2] -= .12
    monkeypatch.setattr(meter, "apply_develop", lambda *a, **kw: frame)
    s, notes = meter.refine(frame, SLIDERS, META, [FACE], {"Tint": 1})
    assert "scene-mixed-light" in notes and s["Tint"] == 30 and s["Exposure2012"] == 0
    assert 4800 < s["Temperature"] < 5400
    baseline, _ = meter.measure(frame, SLIDERS, {}, [FACE])
    assert "Temperature" not in baseline and "Tint" not in baseline


def test_group_split_and_flat_frames():
    image = portrait()
    image[24:72, :48, 0] += .18
    image[24:72, 48:, 2] += .18
    changes, notes = meter.measure(image, SLIDERS, META, [
        dict(bbox=[.25, .25, .25, .5]), dict(bbox=[.5, .25, .25, .5])])
    assert "scene-split-faces" in notes and changes["Tint"] == 12
    for level in (0., .4, 1., np.nan):
        assert meter.measure(np.full_like(image, level), SLIDERS, META, [FACE]) == ({}, [])


@pytest.mark.parametrize("scale", [.85, 1.])
def test_dark_nonportrait_needs_headroom(scale):
    image = np.repeat((np.linspace(.1, .7, 96)**2)[:, None, None], 96, 1).repeat(3, 2)
    changes, _ = meter.measure(image*scale, SLIDERS, META, [])
    assert 0 < changes["Exposure2012"] <= .3
    image[-5:] = 1
    assert not meter.measure(image, SLIDERS, META, [])[0]


def test_transfer_requires_diverse_days_per_camera_and_control():
    def sample(camera, day):
        return dict(signals=dict(camera=camera, captured_at=f"2026-01-{day:02d}T12:00:00"),
                    measured=["Exposure2012", "Temperature", "Texture"] if day < 3 else ["Exposure2012","Texture"],
                    detail={"Texture": -10})
    rows = [sample("A",1)]*240+[sample("B",2)]*60
    assert meter.transfer_support(rows) == {"supported":{"A":[], "B":[]}, "softness":{"Texture":-10}}
    rows += [sample("A",2)]*30+[sample("A",3)]*30
    assert meter.transfer_support(rows)["supported"] == {"A":["Exposure2012"],"B":[]}
