"""Opt-in camera calibration, reference metering and sunset masks."""
import json
import numpy as np
import pytest

from aos_engine import portrait_balance as balance, portrait_scene, portrait_brush


def samples(n):
    for i in range(n):
        u, v = .42*np.sin(i), .11*np.cos(i*2.1)
        yield dict(camera="A", shoot=f"session-{i % 4}",
                   levels=[2000*np.exp((u+v)/2), 1000, 1000, 1600*np.exp((v-u)/2)],
                   daylight="2000 1000 1600", target=[1.e6/(190-85*u+10*v), 8+65*v])


@pytest.mark.parametrize("n", [24, 80])
def test_camera_normalization_is_transferable_and_private(n):
    model = balance.fit(samples(n))
    assert "session" not in json.dumps(model, allow_nan=False)
    frame = dict(camera="A", wb_rggb=[2000, 1000, 1000, 1600], wb_daylight="2000 1000 1600")
    result = balance.neutral(model, frame)
    np.testing.assert_allclose(result, [1.e6/190, 8], atol=.1)
    # Another sensor calibration for the same camera model.
    matched = dict(frame, wb_rggb=[2200, 1000, 1000, 1400], wb_daylight="2200 1000 1400")
    np.testing.assert_allclose(balance.neutral(model, matched), result)
    for invalid in [dict(wb_daylight=None), dict(wb_daylight="zero zero zero"),
                    dict(camera='unknown'), dict(wb_rggb=[1, 1, 1, 99]),
                    dict(wb_rggb=[np.nan]*4), dict(wb_daylight=[2, 0, 1])]:
        assert balance.neutral(model, dict(frame, **invalid)) is None
    model['cameras']['A']['weights'][0][1] = np.inf
    with pytest.raises(ValueError):
        balance.neutral(model, frame)


def test_rejects_invalid_training_sets():
    for rows in [[], samples(11), [next(samples(1))]*20,
                 [dict(r, target=[np.nan, 0]) for r in samples(24)],
                 [dict(r, levels=[2, 1, 1, 2]) for r in samples(24)]]:
        with pytest.raises(ValueError):
            balance.fit(rows)


EDIT = dict(Temperature=4250, Tint=9, Exposure2012=.65, Contrast2012=53,
            Highlights2012=-32, Whites2012=3, Clarity2012=-10, Texture=-12)
INFO = dict(scene='interior', face=62., yellow=25., warmth=24., cast=0.,
            light=[18., 42., 85.], hot=.02, foliage=.03)
RAW = dict(face=39., hot=.01, light=[12., 26., 54.])


def test_tungsten_trust_is_conditional_and_preserves_flash():
    out, weight = balance.adjust(EDIT, INFO, RAW, (3300, -2), 4.)
    assert out == dict(EDIT, Temperature=3300, Tint=-2) and weight == 0
    for neutral in [None, (4000, -10), (5200, 18)]:
        assert balance.adjust(EDIT, INFO, RAW, neutral, 4.)[0] == EDIT
    assert balance.adjust(EDIT, dict(INFO, scene='flash'), RAW, (3300, 3), 5.) == (EDIT, 0.)
    sunlight, weight = balance.adjust(EDIT, INFO, RAW, (3300, -2), 12.)
    assert sunlight == EDIT and weight > .8


def test_reference_restrains_lift_only_on_already_bright_subjects():
    bright = dict(INFO, hot=.46, face=79.)
    result, _ = balance.adjust(EDIT, bright, dict(RAW, face=61.), (4250, 9), 10.)
    for key in ['Exposure2012', 'Highlights2012', 'Contrast2012', 'Whites2012']:
        assert result[key] < EDIT[key]
    assert result['Exposure2012'] >= EDIT['Exposure2012']-.36
    assert result['Texture'] == EDIT['Texture'] and result['Clarity2012'] == EDIT['Clarity2012']
    dark = dict(bright, face=48., scene='backlit')
    assert balance.adjust(EDIT, dark, RAW, (4250, 9), 10.)[0] == EDIT
    lowered = dict(EDIT, Exposure2012=-.2)
    assert balance.adjust(lowered, bright, dict(RAW, face=61.), (4250, 9), 10.)[0] == lowered


def test_amber_brush_leaves_people_and_white_clothing_alone():
    rgb = np.full((320, 480, 3), [228, 166, 82], np.uint8)
    rgb[:, 180:300] = [241, 240, 238]
    person = np.zeros(rgb.shape[:2], np.float32)
    person[:, 180:300] = 1
    fields = (person, np.zeros_like(person))
    info = dict(INFO, hot=.21, separation=0., face=None)
    def render(weight):
        return portrait_scene.local_edits(rgb, fields, [], [], info, dict(background=[0,0,0]),
                                          0., .55, golden=weight)
    old, new = render(0.), render(1.)
    assert any(s[0] == 'Background' and s[4] > 1 for s in new)
    assert [s for s in old if s[0]=='Clothing'] == [s for s in new if s[0]=='Clothing']
    original = rgb.astype(np.float32)/255
    a, b = [portrait_brush.apply(original, strokes) for strokes in (old, new)]
    np.testing.assert_array_equal(a[person > 0], b[person > 0])
    assert np.mean(abs(a-b)) > .0001


def test_stage_lighting_and_sunset_can_share_exposure_value():
    stage, weight = balance.adjust(EDIT, INFO, RAW, (3300, -5), 8.5)
    assert stage['Temperature'] == 3300 and weight == 0.
    outdoors = dict(INFO, scene='golden', face=70., cast=8.)
    sunset, weight = balance.adjust(EDIT, outdoors, RAW, (4100, -5), 11.)
    assert sunset['Temperature'] == EDIT['Temperature'] and weight > .75


def test_reference_meter_is_independent_of_the_proposed_tone_settings():
    raw = np.full((180, 240, 3), .13, np.float32)
    frame = dict(camera="ILCE-7M3", iso=125)
    a = balance.reference(raw, [], EDIT, frame)
    b = balance.reference(raw, [], dict(EDIT, Exposure2012=2.3), frame)
    np.testing.assert_array_equal(a['light'], b['light'])
    assert a['face'] is None
    assert np.all(raw == np.float32(.13))


def test_deep_subject_recovery_and_out_of_range_camera_defer_to_prior():
    recovered = dict(EDIT, Exposure2012=1.85)
    assert balance.adjust(recovered, INFO, dict(RAW, face=20.), (3300, -2), 7.)[0] == recovered
    bright = dict(INFO, face=83., hot=.45)
    assert balance.adjust(EDIT, bright, dict(RAW, face=60.), None, 10.) == (EDIT, 0.)


def test_burst_alignment_checks_people_even_when_background_matches():
    from aos_engine.portrait_benchmark import check_correspondence

    fixed = np.zeros((500, 2))
    people = np.full((40, 2), 550.)
    x = np.vstack([fixed, people])
    matrix = [[1., 0., 10.], [0., 1., 15.]]
    y = x+[10., 15.]
    boxes = [[.4, .4, .2, .2]]
    size = (1100, 1100)
    assert check_correspondence(x, y, matrix, boxes, size)['close'] == 40
    assert check_correspondence(x, y, matrix, [], size) is None
    y[-40:, 0] += 8.
    with pytest.raises(ValueError, match='Subject alignment'):
        check_correspondence(x, y, matrix, boxes, size)
    with pytest.raises(ValueError, match='finite'):
        check_correspondence(x, y[:-2], matrix, boxes, size)
