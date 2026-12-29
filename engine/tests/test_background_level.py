"""No test requires a private photo, network service or macOS Vision."""
import cv2
import numpy as np
import pytest

from aos_engine import auto_geometry, portrait_level, scene_level


def wall(tilt, missing=False):
    y, x = np.indices((600, 400))
    offset = y - 418 - np.tan(np.radians(tilt)) * (x - 200)
    gray = 202 - 9 * np.exp(-.5 * (offset / 1.8) ** 2)
    gray[:, 145:400 if missing else 256] = 88
    return np.repeat(gray.astype('uint8')[:, :, None], 3, axis=2)


@pytest.mark.parametrize("angle", [-2., -1.5, 0, 1.5, 2.])
def test_low_contrast_interrupted_backdrop(monkeypatch, angle):
    monkeypatch.setattr(portrait_level, "_vision_angle", lambda _: None)
    tilt, source = portrait_level.portrait_roll(wall(angle))
    assert source == "backdrop"
    assert tilt == pytest.approx(.5 * angle, abs=.11)
    assert portrait_level.portrait_roll(wall(angle, missing=True)) is None


def test_probe_recovers_imposed_turns_and_rejects_a_fixed_bias(monkeypatch):
    rgb = wall(0)
    turns = [-5., 5., -3.2, 3.2, -1.6, 1.6, 0.]
    for angle in (1.7, -1.7):
        values = iter([angle - t for t in turns])
        monkeypatch.setattr(portrait_level, "_vision_angle", lambda _: next(values))
        result = portrait_level._probe_tilt(rgb)
        assert result[1] == 7 and result[0] == pytest.approx(angle)
    for v in (None, 1.5, float('nan')):
        monkeypatch.setattr(portrait_level, "_vision_angle", lambda _: v)
        assert portrait_level._probe_tilt(rgb) is None


@pytest.mark.parametrize("sample", [(.8, 7), (2., 2), (2.9, 3), (5., 7), None])
def test_probe_abstains_on_weak_or_extreme_angles(monkeypatch, sample):
    monkeypatch.setattr(portrait_level.sys, "platform", "darwin")
    monkeypatch.setattr(portrait_level, "_probe_tilt", lambda _: sample)
    assert portrait_level.portrait_roll(wall(1, missing=True)) is None


def test_measured_zero_and_camera_level_take_precedence(monkeypatch):
    def unexpected(_):
        pytest.fail("unnecessary background estimation")
    monkeypatch.setattr(portrait_level, "portrait_roll", unexpected)
    blank = np.zeros((320, 480, 3), dtype='uint8')
    assert auto_geometry.level_evidence(blank, 0.)[0] == 0
    assert auto_geometry.level_evidence(blank, check_background=False) is None
    monkeypatch.setattr(auto_geometry, 'structural_roll', lambda _: 0.)
    assert auto_geometry.level_evidence(blank)[0] == 0


def texture(seed):
    rng = np.random.default_rng(seed)
    gray = rng.integers(0, 255, (480, 720), dtype='uint8')
    return cv2.cvtColor(cv2.GaussianBlur(gray, (5, 5), 1), cv2.COLOR_GRAY2RGB)


def turn(image, angle):
    transform = cv2.getRotationMatrix2D((360, 240), -angle, 1.03)
    return cv2.warpAffine(image, transform, (720, 480))


@pytest.mark.parametrize("tilt", [-2.1, 1.3, 0])
def test_relative_turn_ignores_moving_foreground(tilt):
    ref = texture(1)
    dst = turn(ref, tilt)
    dst[60:430, 230:490] = 120
    match = scene_level._relative_turn(scene_level._features(dst), scene_level._features(ref))
    assert match == pytest.approx(tilt, abs=.08)


def test_different_backgrounds_and_dutch_angles_do_not_match():
    ref = texture(2)
    for source in (texture(3), turn(ref, 12.), ref[:, ::-1], np.full_like(ref, 128)):
        assert scene_level._relative_turn(scene_level._features(ref), scene_level._features(source)) is None


def test_a_central_subject_alone_cannot_transfer_roll():
    src = texture(7)
    src[:, :240] = src[:, 480:] = src[:120] = src[360:] = 128
    assert scene_level._relative_turn(scene_level._features(src), scene_level._features(turn(src, 1))) is None


def test_lookup_isolated_by_shoot_camera_time_and_edit_status(tmp_path):
    image = texture(42)
    path = tmp_path / 'preview.png'
    cv2.imwrite(str(path), image)
    anchor = dict(id='a', preview_path=str(path), captured_at='2025-04-01T12:20:00', camera='a',
                  body_key='1', orientation=8, shoot_id='one', inbound_json={'crop_sliders': {'CropAngle': 1.}})
    target = dict(anchor, id='b', preview_path='target', inbound_json=None)
    lookup = scene_level.scene_lookup([anchor, target])
    display = turn(image, .5)
    assert lookup(target, display) == pytest.approx(1.05, abs=.05)
    for change in (dict(shoot_id='two'), dict(orientation=6), dict(body_key='2'), dict(camera='b'),
                   dict(captured_at='2025-04-01T12:21:31'), dict(captured_at=None),
                   dict(id='a'), dict(preview_path=str(path)), dict(inbound_json={'sliders': {'Texture': 0}})):
        assert lookup({**target, **change}, display) is None
    other = dict(anchor, id='c', inbound_json={'crop_sliders': {'CropAngle': -2.}})
    assert scene_level.scene_lookup([anchor, other])(target, display) is None
    path.unlink()
    assert scene_level.scene_lookup([anchor])(target, display) is None


@pytest.mark.parametrize("crop", [None, {}, {'CropAngle': 0}, {'CropAngle': True},
                                  {'CropAngle': 15}, {'CropAngle': float('nan')}])
def test_skip_missing_or_unsafe_edits(crop):
    assert scene_level._source_angle({'inbound_json': {'crop_sliders': crop}}) is None
    assert scene_level._source_angle({'inbound_json': {'crop_sliders': {'CropAngle': 1},
                                                       'recipe': {'rotation': 90}}}) is None
