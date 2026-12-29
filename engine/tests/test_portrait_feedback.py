import json
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import pytest

from aos_engine import pipeline, xmp
from aos_engine.auto_geometry import structural_roll
from aos_engine.personal_develop import finished_light_bounds


@pytest.mark.parametrize("angle", [-2, 1.5, 0])
def test_separated_architecture_agrees_on_roll(angle):
    image = np.full((600, 800, 3), 180, np.uint8)
    for x in (120, 310, 550, 690):
        cv2.line(image, (x, 35), (x, 560), (50, 50, 50), 6)
    rotation = cv2.getRotationMatrix2D((400, 300), -angle, 1.)
    image = cv2.warpAffine(image, rotation, (800, 600), borderMode=cv2.BORDER_REPLICATE)
    assert structural_roll(image) == pytest.approx(angle, abs=.2)


def test_one_pole_is_not_a_level():
    image = np.full((600, 800, 3), 180, np.uint8)
    cv2.line(image, (200, 10), (222, 590), (30, 30, 30), 7)
    assert structural_roll(image) is None


def test_profile_learns_bounds_without_storing_face_regions():
    rows = [{"finished_light": [0, .2, .5, .7, .5, .6, .5, .4, .3, -.05, 0]}]*30
    assert finished_light_bounds(rows[:29]) is None
    assert finished_light_bounds(rows) == [[.5, .3, -.05]]*2


def test_feedback_separates_backlight_from_flare(monkeypatch):
    monkeypatch.setattr(pipeline, "apply_develop", lambda image, *args, **kw: image)
    base = dict(Exposure2012=.2, Highlights2012=-20, Shadows2012=30, Blacks2012=-5,
                Temperature=5500, Tint=0)
    def corrections(level, background):
        image = np.full((100, 100, 3), background, np.float32)
        image[25:75, 25:75] = np.linspace(level-.12, level+.12, 50)[:, None, None]
        return pipeline.portrait_feedback(image, base, {}, [dict(bbox=[.25,.25,.5,.5])],
                                          [[.42,-.1,-.1],[.72,.5,.1]])
    dark = corrections(.2, .95)
    assert base["Exposure2012"] < dark["Exposure2012"] <= .8
    assert dark["Highlights2012"] < -20
    assert corrections(.2, .3) == {}
    assert corrections(.6, .95) == {}
    bright = corrections(.84, .57)
    assert bright["Exposure2012"] < 0 and bright["Blacks2012"] < -5


def test_native_xmp_reopens_and_invalidates_external_changes(tmp_path):
    rows = [dict(name="Texture", value=-15, portrait_detail=True, finish_color=[[.01]*3]*8)]
    original = xmp.render_xmp(dict(Exposure2012=.35, Texture=-15, Clarity2012=-12), {}, "ey", "p")
    text = xmp.write_native_finish(original, rows, 1.)
    assert xmp.parse_xmp_sliders(original) == xmp.parse_xmp_sliders(text)
    def read(t):
        p = tmp_path / "frame.xmp"
        p.write_text(t)
        return xmp.read_lightroom_sidecar(p, include_detail=True).get("native_finish")
    native = read(text)
    assert native == dict(portrait_detail=True, finish_color=rows[0]["finish_color"])
    assert read(xmp.write_native_finish(text, [dict(source="xmp", native_finish=native)], 1.)) == native
    assert read(xmp.write_native_finish(text, [], .5)) is None
    assert read(text.replace("+0.35", "+0.60")) is None
    root = ET.fromstring(text)
    node = xmp._description(root)
    key = xmp._q("aos", "RenderV1")
    record = json.loads(node.get(key))
    for invalid in ([[99]*3]*8, [[float("nan")]*3]*8, [[1, 2]], "invalid"):
        node.set(key, json.dumps(dict(record, color=invalid)))
        assert read(ET.tostring(root, encoding="unicode")) is None


def test_native_finish_first_write_keeps_adobe_namespaces(monkeypatch):
    text = xmp.render_xmp(dict(Exposure2012=.25), {}, "ey", "p")
    monkeypatch.setattr(ET, "_namespace_map", {})
    result = xmp.write_native_finish(text, [dict(portrait_detail=True)], 1.)
    assert result.startswith('<x:xmpmeta xmlns:x="adobe:ns:meta/"')
    assert 'crs:Exposure2012="+0.25"' in result
    assert 'aos:RenderV1=' in result


def test_profile_requires_visual_confirmation():
    from aos_engine.personal_develop import confirmed_roll
    assert confirmed_roll(2, [0]*6) is None
    assert confirmed_roll(-2, [-2, .8, -2, .8, -2, .8]) is None
    assert confirmed_roll(2, [-2, .8, -2, .8, -2, .8]) == 2
    assert confirmed_roll(-1, [1.3, .7, 1.3, .7, 0, 0]) == -.85
    assert confirmed_roll(-1, [1.3, .7, 1.3, .7, -1, .6]) is None


def test_camera_transform_preserves_metered_face_light():
    from aos_engine.finish_color import chroma_only, apply
    matrix = np.array([[.03, -.04, -.06]] + [[0., 0., 0.]] * 7)
    image = np.full((15, 20, 3), .56, np.float32)
    after = apply(image, chroma_only(matrix, 5500, 5200), 1.)
    assert not np.allclose(after, image)
    assert np.allclose((after-image) @ [.2126, .7152, .0722], 0, atol=1e-6)
    mixed = apply(image, chroma_only(matrix, 3200, 6800), 1.)
    assert np.max(abs(mixed-image)) < .5*np.max(abs(after-image))


@pytest.mark.parametrize("tilt", [-2.4, 1.7])
def test_fragmented_architecture_confirms_residual_on_proxy(tilt):
    from aos_engine.auto_geometry import verified_roll
    frame = np.full((600, 840, 3), 220, np.uint8)
    for x in range(90, 780, 120):
        for y in range(80, 510, 110):
            cv2.rectangle(frame, (x, y), (x+65, y+55), (45, 45, 45), 3)
    pose = cv2.getRotationMatrix2D((420, 300), -tilt, 1.)
    moved = cv2.warpAffine(frame, pose, (840, 600), borderMode=cv2.BORDER_REFLECT)
    assert verified_roll(moved) == pytest.approx(tilt, abs=.25)
    assert verified_roll(frame) is None
    assert verified_roll(frame[:70]) is None


def test_feedback_respects_different_light_on_each_face(monkeypatch):
    monkeypatch.setattr(pipeline, "apply_develop", lambda image, *args, **kw: image)
    pixels = np.zeros((100, 200, 3), np.float32)
    pixels[:] = np.linspace(.35, .72, 100)[:, None, None]
    faces = [dict(bbox=[0., 0., .5, 1.]), dict(bbox=[.5, 0., .5, 1.])]
    def changes():
        return pipeline.portrait_feedback(pixels, dict(Temperature=4500, Tint=0), {}, faces,
                                          [[.3, .30, -.12], [.75, .60, -.02]])
    assert 4500 < changes()["Temperature"] <= 4960
    pixels[:, 100:, 0] += .13
    pixels[:, 100:, 2] -= .12
    assert "Temperature" not in changes()


def test_portable_tint_offsets_preserve_older_absolute_head():
    from aos_engine.personal_develop import portrait_offsets
    features = np.zeros((2, 70))
    features[:, 3] = 8
    features[:, -4] = [.1, -.1]
    absolute, camera, cast, blend = portrait_offsets(features, "Tint")
    assert absolute == 0 and np.all(camera == 8)
    assert cast[0] > 0 > cast[1] and blend[0] > 8 > blend[1]


@pytest.mark.parametrize("angle", [-4.2, 2.6])
def test_snow_field_with_interrupted_treeline(angle):
    from aos_engine.auto_geometry import _field_roll
    image = np.full((720, 480, 3), 224, np.uint8)
    rng = np.random.default_rng(51)
    for x in range(0, 480, 4):
        image[rng.integers(234, 294):345, x:x+4] = rng.integers(55, 103)
    image[250:530, 181:279] = (207, 25, 52)
    pose = cv2.getRotationMatrix2D((240, 360), -angle, 1.)
    tilted = cv2.warpAffine(image, pose, (480, 720), borderMode=cv2.BORDER_REFLECT)
    assert _field_roll(tilted) == pytest.approx(angle, abs=.25)
    assert _field_roll(image) is None
    tilted[:, 256:] = 220
    assert _field_roll(tilted) is None


def test_bright_field_rejects_thin_shelf_and_empty_scenes():
    from aos_engine.auto_geometry import _field_roll
    frame = np.full((480, 720, 3), 215, np.uint8)
    assert _field_roll(frame) is None
    cv2.line(frame, (0, 210), (719, 240), (55, 55, 55), 2)
    assert _field_roll(frame) is None


def test_portable_white_balance_uses_as_shot_and_bounds_outliers():
    from aos_engine.personal_develop import DevelopProfile

    class Head:
        def __init__(self, value):
            self.value = value

        def predict(self, features, **kwargs):
            assert features[0, 0] == 7  # EV, with capture date excluded
            return [self.value]

    model = object.__new__(DevelopProfile)
    model.camera = np.array([], dtype=int)
    model.x = np.empty((0, 30))
    model.portrait = {"portable/Temperature": [Head(5000)]}
    x = np.zeros(30)
    x[:3] = [10000000, 7, 200]
    lighting = [.1, .4, .52, .7, .3, .6, .5, .4, .6, 0., 0.]

    def estimate():
        sliders = {"Temperature": 5000}
        model.adjust_portrait(sliders, x, 0, lighting)
        return sliders["Temperature"]

    assert estimate() == 5000
    model.portrait["portable/MiredShift"] = [Head(10)]
    assert 4900 < estimate() < 5000
    x[2] = 165
    assert 5000 < estimate() < 5240
    model.portrait["portable/MiredShift"] = [Head(-500)]
    assert estimate() == 5238
