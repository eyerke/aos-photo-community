from types import SimpleNamespace

import numpy as np

from aos_engine import personal_develop as develop
from aos_engine.pipeline import apply_guardrails
from aos_engine.xmp import (add_personal_finish, parse_tone_curves, parse_xmp_sliders,
                            personal_finish, render_xmp)


def test_local_session_and_portable_softness(tmp_path):
    samples = []
    for i in range(90):
        x = [10000+i, 2., 200., 3., 6., 4., 5., 5.] + [0.25]*49
        x[10] = float(i % 2)
        values = dict(Exposure2012=1.2, Texture=-18 if i % 2 else -8, Clarity2012=-13)
        if i < 5:
            values["Shadows2012"] = 80
        samples.append(dict(camera="camera", x=x, y=[values.get(k) for k in develop.TARGETS],
                            finish=dict(GrainSize=25, GrainAmount=i)))
    assert develop.fit(tmp_path, samples[:20]) is None
    meta = develop.fit(tmp_path, samples)
    profile = develop.DevelopProfile.load(SimpleNamespace(dir=tmp_path, manifest={"personal_develop": meta}))
    local = profile.estimate(np.array(x), 0)
    assert "Shadows2012" not in local["sliders"]
    assert local["sliders"]["Exposure2012"] == 1.2
    assert local["finish"] == {"GrainSize": 25}
    x[0] += 86400
    remote = profile.estimate(np.array(x), 0)
    assert remote["sliders"] == dict(Texture=-18, Clarity2012=-13)
    assert not remote["finish"] and remote["angle"] is None
    assert profile.predict({"camera": "unknown"}) is None


def test_finish_respects_explicit_curve_and_hsl():
    points = ["0, 0", "110, 90", "255, 255"]
    text = render_xmp({"SaturationAdjustmentGreen": 9, "ToneCurvePV2012": points}, {}, "test", "test")
    finish = {"GrainAmount": 10, "SaturationAdjustmentGreen": -5, "Rating": 5,
              "curves": {"ToneCurvePV2012": ["0, 0", "255, 255"]}}
    result = add_personal_finish(text, finish)
    values = parse_xmp_sliders(result)
    assert int(values["SaturationAdjustmentGreen"]) == 9
    assert "Rating" not in result
    assert personal_finish(result, values)["GrainAmount"] == 10
    assert parse_tone_curves(result)["ToneCurvePV2012"] == points


def test_look_does_not_transfer_unrelated_metadata():
    text = render_xmp({"ToneCurvePV2012": ["0, 0", "255, 255"]}, {}, "test", "test")
    look = ("<crs:Look><rdf:Description><crs:Name>Adobe Color</crs:Name>"
            "<crs:UUID>private-location</crs:UUID></rdf:Description></crs:Look>")
    text = text.replace("</rdf:Description>", look+"</rdf:Description>", 1)
    assert "private-location" in text
    assert "look" not in personal_finish(text, parse_xmp_sliders(text))
    safe = text.replace("private-location", "A"*32)
    finish = personal_finish(safe, parse_xmp_sliders(safe))
    assert "look" in finish
    result = add_personal_finish(render_xmp({}, {}, "test", "test"), finish)
    assert "Adobe Color" in result and "private-location" not in result


def test_margins_and_12bit_limits():
    margins = {"1": [.02, 0], "-1": [.007, .025]}
    assert develop.centered_margins(margins, -.01) == {}
    assert develop.centered_margins(margins, -2)["CropTop"] == .05
    assert develop.centered_margins(margins, 2)["CropLeft"] == .04
    for limit, expected in ((0, 20), (46, 46), (95, 65)):
        values, _ = apply_guardrails({"Shadows2012": 85}, {"personal_shadow_limit": limit, "bit_depth": 12},
                                     {"base_preset": {}})
        assert values["Shadows2012"] == expected


def test_bright_only_beyond_camera_envelope():
    data = [dict(camera="A", level=-4+i/100, y=[.15]) for i in range(100)]
    limits = develop.bright_limits(data, ["A", "B"])
    assert "B" not in limits
    result = {"sliders": {"Exposure2012": .25}}
    for level in (None, -3.5, -3.01):
        develop.protect_bright(result, level, limits["A"])
        assert result["sliders"]["Exposure2012"] == .25
    develop.protect_bright(result, -2., limits["A"])
    assert np.isclose(result["sliders"]["Exposure2012"], -.88)


def test_catalog_preview_is_already_upright(tmp_path, monkeypatch):
    from PIL import Image
    image = tmp_path / "upright.png"
    Image.new("RGB", (90, 135), "gray").save(image)
    profile = object.__new__(develop.DevelopProfile)
    profile.cameras = ["A"]
    profile.portrait = True
    profile.limits = {}
    orientations = []
    monkeypatch.setattr(develop, "portrait_light_features",
                        lambda path, orientation=1: orientations.append(orientation))
    profile.estimate = lambda x, camera, lighting: dict(sliders={}, angle=None, upright=x[8])
    assert profile.predict(dict(camera="A", preview_path=image, orientation=8, iso=100, aperture=2,
                                shutter="1/200", captured_at="2026-02-10T12:00:00",
                                as_shot_temp=5500, as_shot_tint=2))["upright"] == 1.
    assert orientations == [1]


def test_inline_look_matches_nested_look():
    text = render_xmp({"ToneCurvePV2012": ["0, 0", "255, 255"]}, {}, "test", "test")
    nested = '<crs:Look><rdf:Description><crs:Name>Adobe Color</crs:Name></rdf:Description></crs:Look>'
    inline = '<crs:Look rdf:parseType="Resource"><crs:Name>Adobe Color</crs:Name></crs:Look>'
    def finish(look):
        xml = text.replace("</rdf:Description>", look+"</rdf:Description>", 1)
        return personal_finish(xml, parse_xmp_sliders(xml))["look"]
    assert finish(inline) == finish(nested)


def test_new_dates_use_portable_controls_with_or_without_faces(tmp_path):
    samples = []
    for i in range(240):
        x = [86400*(i//80)+i, 2., 200., 3., 6., 4., 5., 5.] + [.25]*49
        y = [1. if k == "Exposure2012" else None for k in develop.TARGETS]
        samples.append(dict(camera="A", x=x, y=y, finish={"GrainSize": 25}, lighting=[.2]*11))
    meta = develop.fit(tmp_path, samples)
    assert meta["portraits"] == 240
    profile = develop.DevelopProfile.load(SimpleNamespace(dir=tmp_path, manifest={"personal_develop": meta}))
    x = np.array(x)
    x[0] += 86400
    estimate = profile.estimate(x, 0)
    assert estimate["finish"]["GrainSize"] == 25
    assert abs(estimate["sliders"]["Exposure2012"]-1.) < .001
    profile.adjust_portrait(estimate["sliders"], x, 0, [.2]*11)
    assert abs(estimate["sliders"]["Exposure2012"]-1.) < .001


def test_xmp_straightens_counterclockwise_without_fill_or_changing_legacy_angles():
    from aos_engine.geometry import apply_geometry, recipe_from_lightroom
    image = np.full((128, 96, 3), .25, np.float32)
    image[60:68, 70:80, :] = 1
    recipe = recipe_from_lightroom(dict(CropAngle=6, CropLeft=.01, CropTop=.01, CropRight=.99, CropBottom=.99))
    fixed = apply_geometry(image, recipe)
    native = apply_geometry(image, {"angle": 6, "constrain": True})
    # Check fill at the edges, away from bicubic ringing around the marker.
    assert min(fixed[[0, -1]].min(), fixed[:, [0, -1]].min()) > .2
    assert np.where(fixed[..., 0] > .8)[0].mean() < fixed.shape[0]/2
    assert np.where(native[..., 0] > .8)[0].mean() > native.shape[0]/2


def test_roll_respects_both_axes_and_ignores_weak_disagreement():
    assert develop.refine_roll(.5, [-4, .15, -4, .18, 2.2, .2]) == .5
    assert .5 < develop.refine_roll(.5, [-3, .39, -3.1, .34, -3, .4]) < 3
    assert -2 < develop.refine_roll(-.7, [2, .6, -2, .11, 2, .65]) < -.7


def test_session_color_only_matches_same_day_iso_and_camera():
    from aos_engine.finish_color import frame_calibration, session_calibrations
    pixels = np.random.default_rng(1).uniform(.1, .8, (30, 3)).astype("f")
    def row(iso, shift):
        return dict(colors=(pixels, pixels+shift), sliders={"Temperature": 5400},
                    signals=dict(camera="A", captured_at="2026-01-01T18:01:20",
                                 as_shot_temp=5400, iso=iso))
    rows = [row(100, .03) for _ in range(32)] + [row(1250, -.1) for _ in range(8)]
    manifest = {"session_finish": session_calibrations(rows)}
    assert all("colors" in row for row in rows)
    assert frame_calibration(manifest, {"captured_at": "2026-01-02"}, "A") is manifest
    assert frame_calibration(manifest, rows[0]["signals"], "B") is manifest
    standard = frame_calibration(manifest, rows[0]["signals"], "A")
    high = frame_calibration(manifest, rows[-1]["signals"], "A")
    assert standard["finish_color"]["A"]["pairs"] == 32
    assert high["finish_color"]["A"]["pairs"] == 8
    assert abs(high["finish_color"]["A"]["weights"][0][0]) < .08


def test_crop_interpolates_directional_rates_with_sparse_fallback():
    margins = {"1": [.02, 0.], "-1": [.007, .025],
               "curve1": [[.5, .019, 0.], [1.5, .017, 0.], [2.5, .016, 0.]]}
    crop = develop.centered_margins(margins, 1.)
    assert np.isclose(crop["CropLeft"], .018)
    assert crop["CropLeft"] + crop["CropRight"] == 1.
    assert develop.centered_margins(margins, -1.)["CropTop"] == .025
    assert develop.centered_margins(margins, 5) == {}


def test_softness_requires_a_consistent_camera_preference():
    profile = object.__new__(develop.DevelopProfile)
    profile.camera = np.zeros(100)
    profile.y = np.zeros((100, len(develop.TARGETS)))
    for j, key in enumerate(develop.DETAIL[:2]):
        profile.y[:, develop.TARGETS.index(key)] = -20 + np.arange(100) % 5 + j*3
    values = dict(Texture=-30, Clarity2012=-3)
    profile.balance_softness(values, 1)
    assert values == dict(Texture=-30, Clarity2012=-3)
    profile.balance_softness(values, 0)
    assert values["Clarity2012"] - values["Texture"] == 3
    assert -20 <= values["Texture"] <= -16
    positive = dict(Texture=1, Clarity2012=-12)
    profile.balance_softness(positive, 0)
    assert positive["Texture"] == 1


def test_recovery_requires_recoverable_face_light(monkeypatch):
    from aos_engine import pipeline

    frame = np.zeros((100, 100, 3), dtype=np.float32)
    frame[:, 50:] = 1.
    faces = [{"bbox": [.2, .2, .6, .6]}]
    settings = {"Exposure2012": 1.}
    def trial(region, sliders, *args):
        return region * (.7 + sliders["Exposure2012"]*.26)
    monkeypatch.setattr(pipeline, "apply_develop", trial)
    recover = pipeline.protect_face_highlights
    assert 0 < recover(frame, settings, {}, faces) <= .6
    assert recover(frame, settings, {}, []) == 0
    assert recover(frame, settings, {}, [{"bbox": [0., 0., .4, .4]}]) == 0
    monkeypatch.setattr(pipeline, "apply_develop", lambda region, *args: region)
    assert recover(frame, settings, {}, faces) == 0


def test_portrait_detail_preserves_edges_chroma_and_background():
    from aos_engine.local_masks import portrait_detail

    ramp = np.random.default_rng(1).normal(.5, .025, (160, 160, 1)).astype("f")
    rgb = ramp + np.array([.15, .01, -.06], dtype="f")
    rgb[70:75, 65:95] = .02
    faces = [{"bbox": [.2, .2, .6, .6]}]
    assert portrait_detail(rgb, [], -20, -15) is rgb
    assert portrait_detail(rgb, faces, 0, -15) is rgb
    out = portrait_detail(rgb, faces, -20, -15)
    assert np.array_equal(out[:32], rgb[:32])
    assert np.max(abs(out[72, 69:91]-rgb[72, 69:91])) < .005
    assert np.allclose(out[..., 0]-out[..., 2], rgb[..., 0]-rgb[..., 2], atol=1e-6)
    assert out[85:103, 63:95, 1].std() < rgb[85:103, 63:95, 1].std()


def test_normal_sidecar_import_retains_softness(tmp_path):
    from aos_engine.xmp import read_lightroom_sidecar
    path = tmp_path / "portrait.xmp"
    path.write_text(render_xmp({"Texture": -19, "Clarity2012": -13}, {}, "test", "test"))
    controls = read_lightroom_sidecar(path, include_detail=True)["sliders"]
    assert controls["Texture"] == -19
    assert controls["Clarity2012"] == -13
