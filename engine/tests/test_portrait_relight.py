import numpy as np
import pytest

from aos_engine import calibrated_portrait, portrait_brush, portrait_relight as relight

EDIT = dict(Exposure2012=.5, Temperature=5200, Texture=-18, Clarity2012=-14)


def model(face=0., backdrop=0.):
    def terms(ev):
        return [ev]+[0.]*(relight.FEATURES-1)
    return dict(version=1, face=terms(face), background=terms(backdrop))


def group():
    preview = np.full((180, 320, 3), 182, np.uint8)
    preview[:, 60:132] = (109, 75, 56)
    preview[:, 190:260] = (255, 219, 208)
    person = np.zeros((180, 320), np.float32)
    person[:, 60:132] = person[:, 190:260] = 1
    brushes = [('Face', [(.30, .5)], .072, .06, 1., 0., -3.),
               ('Face', [(.70, .5)], .072, 0., 0., 0., -2.),
               ('Background', [(.5, .5)], .045, -.08, 0., 1., 0.),
               ('Sky', [(.5, .15)], .038, -.03),
               ('Clothing', [(.3, .8)], .035, -.06)]
    return preview, (person, np.zeros_like(person)), brushes


def test_relight_shaded_person_without_lifting_sunlit_neighbor_or_background():
    rgb, fields, strokes = group()
    after = relight.adjust(model(.39), rgb, fields, strokes, None, EDIT)
    assert after[0][3] == .32 and strokes[0][3] == .06
    assert after[0][4:] == strokes[0][4:] and after[1:] == strokes[1:]
    a, b = (portrait_brush.apply(rgb.astype(np.float32)/255, s) for s in [strokes, after])
    assert np.mean(b[90, 96]-a[90, 96]) > .01
    np.testing.assert_array_equal(a[:, 132:], b[:, 132:])
    np.testing.assert_array_equal(a[fields[0] < .1], b[fields[0] < .1])


def test_background_only_may_move_in_opposite_direction():
    rgb, fields, strokes = group()
    corrected = relight.adjust(model(.22, -.24), rgb, fields, strokes, None, EDIT)
    assert [s[3] for s in corrected] == [.28, 0., -.23, -.03, -.06]
    assert corrected[2][4:] == strokes[2][4:]
    assert corrected[3:] == strokes[3:]
    fields[1][:] = 1
    assert relight.adjust(model(0., -.1), rgb, fields, strokes, None, EDIT) == strokes


def test_no_portrait_or_no_reliable_segmentation_preserves_brushes():
    rgb, fields, strokes = group()
    assert relight.adjust(model(.1, -.1), rgb, fields, strokes[2:], None, EDIT) == strokes[2:]
    fields[0][:] = 0.
    assert relight.adjust(model(.1, -.1), rgb, fields, strokes, None, EDIT) == strokes


def test_sample_ignores_invalid_or_clipped_areas():
    native = np.full(25, 45.)
    target = (native+16)*2**(.25/3)-16
    valid = np.ones(25, bool)
    target[:6] = 100
    assert relight.sample(native, target, valid, valid) == pytest.approx(.25)
    valid[6:19] = False
    assert relight.sample(native, target, valid, valid) is None
    with pytest.raises(ValueError):
        relight.sample(native, target[1:], valid, valid)


def test_fit_does_not_count_faces_as_independent_shoots_or_infer_missing_background():
    rows = [dict(shoot=g, frame=i, kind='face', room=1., ev=.13, current=0.,
                 x=[1.]+[0.]*(relight.FEATURES-1)) for g in range(6) for i in range(10)]
    fit, scores = relight.fit(rows)
    assert fit['face'][0] == pytest.approx(.13, abs=.01) and not any(fit['background'])
    assert scores['face']['after'] < scores['face']['before']
    assert relight.fit([dict(r, shoot=0) for r in rows])[0] == model()
    duplicate = rows + [rows[1]]*60
    assert relight.fit(duplicate)[0] == fit


def test_relight_requires_balance_and_finite_weights():
    rgb, fields, strokes = group()
    with pytest.raises(ValueError, match='requires portrait balance'):
        calibrated_portrait.recipe(dict(relight=model()), {}, None, [], {})
    for broken in [model(np.nan), dict(model(), version=2), dict(model(), face=[.2])]:
        with pytest.raises(ValueError):
            relight.adjust(broken, rgb, fields, strokes, None, EDIT)


def test_training_validates_the_same_caps_as_the_saved_sidecar():
    saturated = [dict(shoot=g, frame=i, kind='face', room=1., ev=.26, current=.46,
                      x=[1.]+[0.]*(relight.FEATURES-1)) for g in range(6) for i in range(10)]
    assert relight.fit(saturated)[0] == model()
    saturated[0]['ev'] = float('inf')
    with pytest.raises(ValueError):
        relight.fit(saturated)
    samples = np.ones(12, bool)
    assert relight.sample(np.full(12, 25, 'f'), np.full(12, 75, 'f'), samples, samples) == .55


@pytest.mark.parametrize('orientation', [1, 6, 8])
def test_separate_exposures_survive_rotated_xmp_round_trip(orientation):
    text = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
            'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
            '<rdf:Description crs:Texture="-18"/></rdf:RDF>')
    rgb, fields, strokes = group()
    after = relight.adjust(model(.22, -.14), rgb, fields, strokes, None, EDIT)
    loaded = portrait_brush.read(portrait_brush.write(text, after, orientation), orientation)
    assert len(loaded) == len(strokes)
    for a, b in zip(loaded, after):
        assert a[0] == b[0]
        np.testing.assert_allclose(a[1], b[1], atol=1.e-7)
        np.testing.assert_allclose(a[2:], b[2:], atol=1.e-6)


def test_guarded_pass_reduces_only_additional_light_in_haze():
    rgb, fields, strokes = group()
    recipe = dict(model(.2, -.10), protect_fill=True)
    after = relight.adjust(recipe, rgb, fields, strokes, None, EDIT)
    # A uniform patch gives no shadow evidence. Preserve both existing face settings.
    assert after[:2] == strokes[:2]
    assert after[2][3] == -.18
    assert relight.adjust(model(.20), rgb, fields, strokes, None, EDIT)[0][3] == .26


def test_guarded_pass_respects_fill_budget_and_keeps_backlit_detail():
    # Metered face below the highlight shoulder with visible midtone structure.
    features = np.array([1., -.3, 1.1, .4, .7, .15, 0., 0., -.4, -.5, 0., .5, 0.])
    assert relight._guard(features, "face") == 1.
    features[8] = 1.2
    assert relight._guard(features, "face") == 0.
    assert relight._guard(features, "background") == 1.
    features[8] = 0.
    features[9] = 1.1
    assert relight._guard(features, "face") == relight._guard(features, "background") == 0.
