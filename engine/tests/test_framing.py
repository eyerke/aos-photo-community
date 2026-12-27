import base64
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from aos_engine.framing import social_frame
from aos_engine.geometry import apply_geometry
from aos_photo.export_presets import run_delivery


def face(x, y):
    return {"main": True, "bbox": [x, y, .08, .10]}


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("flip_h,flip_v", [(False, False), (True, False), (False, True)])
@pytest.mark.parametrize("angle,constrain", [(0, False), (4, False), (-7, False), (4, True), (-7, True)])
def test_frontal_face_survives_transforms(rotation, flip_h, flip_v, angle, constrain):
    frame = {"width": 600, "height": 300, "faces": [face(.82, .3)]}
    image = np.zeros((300, 600, 3), dtype=np.float32)
    image[90:120, 492:540, 0] = 1
    recipe = dict(rotation=rotation, flip_h=flip_h, flip_v=flip_v, angle=angle, constrain=constrain)
    developed = apply_geometry(image, recipe)
    framed, reason = social_frame(developed, frame, recipe)
    assert reason.startswith("Framed")
    assert framed.shape[1] / framed.shape[0] == pytest.approx(.8, abs=.003)
    assert (framed[:, :, 0] > .5).sum() == (developed[:, :, 0] > .5).sum()


def test_protect_groups_manual_crops_and_mixed_presets():
    photo = np.zeros((100, 300, 3), dtype=np.uint8)
    photo[:, :30] = 100
    photo[:, -30:] = 150
    untouched = photo.copy()
    frame = {"faces": [face(.01, .4), face(.9, .4)]}
    group, reason = social_frame(photo, frame, {})
    assert "white" in reason and group.shape == (300, 240, 3)
    assert group[0].min() == 255
    assert group[150, 0, 0] == 100 and group[150, -1, 0] == 150
    centered, _ = social_frame(photo, frame, {}, "center")
    assert centered.shape == (100, 80, 3) and centered.max() == 0
    manual, _ = social_frame(photo, {}, {"aspect": "free", "crop": {"left": .12}})
    np.testing.assert_array_equal(manual, group)
    np.testing.assert_array_equal(photo, untouched)


def test_preview_matches_framed_gallery_and_keeps_print(client, data_root, tmp_path):
    engine = client.app.state.engine
    folder = tmp_path / "sample"
    folder.mkdir()
    Image.new("RGB", (480, 240), (74, 90, 117)).save(folder / "person.jpg")
    job = engine.create_job("import")
    report = engine.prepare_shoot(str(folder), "Test", job["id"], "ey", "edit")
    engine.finish_job(job["id"], report)
    sid = report["shoot_id"]
    fid = engine.list_frames(sid)[0]["id"]
    path = f"/frames/{fid}/social-preview"
    headers = {"Authorization": "Bearer test-token"}
    assert client.get(path).status_code == 401
    assert client.get(path + "?mode=unknown", headers=headers).status_code == 400
    preview = client.get(path + "?mode=fit", headers=headers).json()
    expected = np.asarray(Image.open(BytesIO(base64.b64decode(preview["jpeg"]))), dtype=float)
    result = run_delivery(engine, sid, {"preset_ids": ["social", "print"], "framing_overrides": {fid: "fit"}})
    social, full = map(Image.open, result["files"])
    assert full.size == (480, 240)
    assert social.size == (384, 480)
    assert np.abs(expected - np.asarray(social)).mean() < 3
    assert np.asarray(social)[0].min() > 245
    assert engine.prediction(fid)["crop"]["aspect"] == "original"


def test_wedding_portrait_leaves_room_for_partly_hidden_partner():
    image = np.zeros((900, 600, 3), dtype=np.uint8)
    image[30:60, 320:430] = 255
    frame = {"faces": [{"main": True, "bbox": [.48, .15, .17, .115]}]}
    output, reason = social_frame(image, frame, {})
    assert reason.startswith("Framed")
    assert output.shape == (750, 600, 3)
    assert output.sum() == image.sum()
