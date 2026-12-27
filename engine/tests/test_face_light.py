import numpy as np
import pytest

from aos_engine.face_light import balance_faces
from aos_engine.local_masks import normalize_local
from aos_engine.service import Engine


LEFT = dict(main=True, bbox=[.1, .2, .3, .6])
RIGHT = dict(main=True, bbox=[.6, .2, .3, .6])


def test_balance_protects_bright_partner_and_does_not_stack():
    image = np.empty((160, 320, 3), np.float32)
    image[:, :160] = [.49, .32, .26]
    image[:, 160:] = [.98, .89, .86]
    original = image.copy()
    result = balance_faces(image, [LEFT, RIGHT], .78)
    assert result[80, 80].mean() > image[80, 80].mean() + .035
    np.testing.assert_array_equal(result[:, 160:], image[:, 160:])
    np.testing.assert_array_equal(result, balance_faces(image, [LEFT, LEFT], .78))
    np.testing.assert_array_equal(image, original)


@pytest.mark.parametrize("rgb", [[.31, .18, .12], [.58, .4, .38], [.81, .61, .48], [.47]*3])
def test_fill_preserves_texture_hue_and_neutrals(rgb):
    image = np.empty((160, 320, 3), np.float32)
    image[:] = rgb
    image[80, 80] += .025
    result = balance_faces(image, [LEFT], 1.)
    assert (result[80, 80] - result[80, 79]).mean() > .018
    before = np.diff(image[80, 80])
    after = np.diff(result[80, 80])
    assert before[0]*after[1] == pytest.approx(before[1]*after[0], abs=1e-6)
    if len(set(rgb)) == 1:
        assert np.ptp(result[80, 80]) == 0
    assert 0 <= result.min() <= result.max() <= 1


def test_missing_faces_intensity_and_local_off():
    image = np.full((160, 320, 3), .32, np.float32)
    engine = object.__new__(Engine)
    frame = {"faces": [LEFT]}
    settings = dict(face_light=.78, auto_face=True, subject=0, background=0, skin=0)
    assert engine._apply_local(image, dict(local=settings, intensity=0), frame) is image
    assert engine._apply_local(image, dict(local=dict(settings, enabled=False)), frame) is image
    assert engine._apply_local(image, dict(local=settings), {}) is image
    assert balance_faces(image, [dict(LEFT, main=False)], 1) is image
    assert balance_faces(image, [dict(LEFT, bbox=[-.9, -.9, .1, .1])], 1) is image
    assert normalize_local({"face_light": float("nan")})["face_light"] == 0
    assert normalize_local({"face_light": 3})["face_light"] == 1


def test_face_light_survives_render_and_resets(client, tmp_path, monkeypatch):
    from PIL import Image
    from aos_photo.export_presets import run_delivery

    engine = client.app.state.engine
    folder = tmp_path / "frames"
    folder.mkdir()
    Image.new("RGB", (320, 160), (113, 74, 55)).save(folder / "person.jpg")
    job = engine.create_job("import")
    result = engine.prepare_shoot(str(folder), "Portrait", job["id"], "ey", "edit")
    engine.finish_job(job["id"], result)
    sid = result["shoot_id"]
    fid = engine.list_frames(sid)[0]["id"]

    def attach(frames):
        for f in frames:
            f["faces"] = [LEFT]

    monkeypatch.setattr(engine, "_attach_faces", attach)
    job = engine.create_job("edit", sid)
    engine.edit(sid, "ey", None, job["id"])
    pred = engine.prediction(fid)
    assert pred["local"]["auto_face"]
    assert pred["local"]["face_version"] == 2
    preview = np.asarray(Image.open(pred["after_path"]), dtype=float)
    export = run_delivery(engine, sid, {"preset_ids": ["print"]})
    jpeg = np.asarray(Image.open(export["files"][0]), dtype=float)
    assert np.abs(preview-jpeg).mean() < 3
    assert jpeg[80, 80].mean() > jpeg[80, 245].mean()+3
    assert engine.reset_raw(fid)["local"]["face_light"] == 0
    assert engine.reset_overrides(fid)["local"]["face_light"] == .78
    manual = dict(subject=0., skin=0., background=0., face_light=.26)
    engine.set_local_adjust(sid, fid, manual)
    engine.edit(sid, "ey", None, job["id"])
    assert engine.prediction(fid)["local"]["face_light"] == .26
    assert engine.prediction(fid)["local"]["face_version"] == 2
    # Old edits have no version field. Moving a mask must not upgrade them.
    engine.db.execute("UPDATE predictions SET local_json=? WHERE frame_id=?",
                      ('{"face_light":0.26}', fid))
    engine.set_local_adjust(sid, fid, dict(manual, face_version=2, enabled=False))
    assert "face_version" not in engine.prediction(fid)["local"]


def test_bright_face_recovers_without_dimming_white_background():
    image = np.ones((300, 600, 3), dtype=np.float32)
    image[70:230, 70:230] = [.95, .79, .68]
    result = balance_faces(image, [LEFT], .78)
    assert .70 < result[150, 150, 1] < .79
    np.testing.assert_array_equal(result[image[..., 0] == 1], 1.)


def test_group_cast_detail_is_bounded_and_order_independent():
    image = np.zeros((480, 960, 3), dtype=np.float32)
    image[:, :480] = [.82, .49, .26]
    image[:, 480:] = [.77, .52, .52]
    image[::4] *= .83
    result = balance_faces(image, [LEFT, RIGHT], .78)
    np.testing.assert_allclose(result, balance_faces(image, [RIGHT, LEFT], .78))
    assert result[241, 240, 2] > image[241, 240, 2]
    assert np.all(np.isfinite(result)) and 0 <= result.min() <= result.max() <= 1
    for row in (128, 256, 384):
        np.testing.assert_allclose(result[row, 240], result[row+4, 240], atol=.004)


def test_invalid_or_tiny_detections_do_not_change_single_portrait_color():
    image = np.full((160, 320, 3), [.87, .58, .37], dtype=np.float32)
    noisy = [LEFT] + [dict(main=True, bbox=box) for box in (
        [.1, .2, .02, .02], [1.3, .4, .2, .3], [None]*4, [0, 1, 2], [np.nan]*4)]
    np.testing.assert_array_equal(balance_faces(image, noisy, 1), balance_faces(image, [LEFT], 1))


def test_mixed_group_shade_lift_protects_catchlights_and_black_detail():
    image = np.zeros((400, 800, 3), dtype=np.float32)
    image[:, :400] = [.36, .23, .17]
    image[:, 400:] = [.88, .73, .65]
    image[160:165] = 1
    image[180:185] = 0
    result = balance_faces(image, [LEFT, RIGHT], .78)
    assert result[220, 200, 1] > image[220, 200, 1] + .02
    assert abs(result[220, 600, 1] - image[220, 600, 1]) < .05
    np.testing.assert_array_equal(result[160:165], 1)
    np.testing.assert_array_equal(result[180:185], 0)
    np.testing.assert_array_equal(result, balance_faces(image, [RIGHT, LEFT], .78))


def test_new_portrait_finish_preserves_saved_rendering_and_hue():
    image = np.full((160, 320, 3), [.96, .77, .63], dtype=np.float32)
    engine = object.__new__(Engine)
    settings = dict(face_light=.78, auto_face=True, subject=0, skin=0, background=0)
    frame = {"faces": [LEFT]}
    prior = engine._apply_local(image, {"local": settings}, frame)
    np.testing.assert_array_equal(prior, balance_faces(image, [LEFT], .78, version=1))
    current = engine._apply_local(image, {"local": dict(settings, face_version=2)}, frame)
    a, b = prior[80, 80], current[80, 80]
    # Diffuse highlights roll off without rotating hue or clipping channels.
    luma = [.2126, .7152, .0722]
    assert 0 < (a-b) @ luma < .035
    assert np.ptp(a) < np.ptp(b) < 1.25*np.ptp(a)
    np.testing.assert_allclose(np.diff(a)/np.ptp(a), np.diff(b)/np.ptp(b), atol=1e-6)
    assert current.dtype == image.dtype
    np.testing.assert_array_equal(current[:, 200:], image[:, 200:])


def test_portrait_finish_protects_neutral_fabric_casts_and_extremes():
    image = np.empty((400, 800, 3), dtype=np.float32)
    image[:, :400] = [.95, .77, .66]
    image[:, 400:] = [.45, .32, .26]
    for row, color in enumerate(([1]*3, [0]*3, [.8]*3, [.09, .04, .03],
                                 [.88, .31, .16], [.54, .29, .73], [.44, .75, .94])):
        image[170+row*7:177+row*7] = color
    old = balance_faces(image, [LEFT, RIGHT], .78)
    new = balance_faces(image, [LEFT, RIGHT], .78, version=2)
    np.testing.assert_array_equal(new[170:219], old[170:219])
    assert np.isfinite(new).all() and 0 <= new.min() <= new.max() <= 1
    np.testing.assert_array_equal(new, balance_faces(image, [RIGHT, LEFT, LEFT], .78, version=2))


def test_small_face_review_keeps_print_sampling_only_when_needed(tmp_path):
    from PIL import Image, JpegImagePlugin
    from aos_engine.pipeline import save_jpeg
    from aos_engine.service import _review_quality

    engine = Engine(tmp_path)
    image = np.random.default_rng(22).random((200, 400, 3), dtype=np.float32)
    frame = dict(id="review", shoot_id="small", faces=[LEFT])
    review, delivery = tmp_path / "proof.jpg", tmp_path / "print.jpg"
    for face in (dict(main=False, bbox=[0, 0, .05, .1]), dict(main=True, bbox=None),
                 dict(main=True, bbox=[0, 0, "bad", .1]), dict(main=True, bbox=[0, 0, 0, 0])):
        frame["faces"].append(face)
    assert _review_quality(frame, image, 88) == 88
    engine._save_review(frame, image, review)
    with Image.open(review) as compact:
        assert JpegImagePlugin.get_sampling(compact) == 2
    frame["faces"].append(dict(main=True, bbox=[.6, .2, .1, .25]))
    assert _review_quality(frame, image, 98) == 98
    assert _review_quality(frame, image, 88) == 95
    assert _review_quality(frame, np.repeat(image, 2, axis=1)) == 90
    engine._save_review(frame, image, review)
    save_jpeg(image, delivery, quality=95)
    with Image.open(review) as proof, Image.open(delivery) as expected:
        assert JpegImagePlugin.get_sampling(proof) == 0
        assert proof.tobytes() == expected.tobytes()
