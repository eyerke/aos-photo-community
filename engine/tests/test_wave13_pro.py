"""Wave 13: eye-zoom, burst survey, tone curves, XMP round-trip, selective sync."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from aos_engine.pipeline import apply_develop
from aos_engine.xmp import parse_tone_curves, render_xmp
from aos_photo.curves import apply_tone_curves, identity_curves, is_identity, preset_curves, spline_lut
from aos_photo.xmp import attach_curves, curves_equal, read_curves

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}


def _wait(client, job_id: str, timeout: float = 180) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        if last.get("status") in {"done", "error"}:
            return last
        time.sleep(0.4)
    raise AssertionError(f"job timed out: {last}")


def _import_sample(client) -> tuple[str, list[dict]]:
    created = client.post("/shoots", headers=TOKEN, json={"path": str(FIXTURES), "name": "Wave 13 sample"})
    assert created.status_code == 200
    job = _wait(client, created.json()["job_id"])
    assert job["status"] == "done", job
    shoot_id = job["result"]["shoot_id"]
    frames = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]
    return shoot_id, frames


def test_linear_curve_is_identity():
    lut = spline_lut([(0, 0), (255, 255)])
    assert lut.shape == (256,)
    assert abs(float(lut[0]) - 0.0) < 1e-5
    assert abs(float(lut[255]) - 1.0) < 1e-5
    assert abs(float(lut[128]) - 128 / 255) < 0.01
    image = np.linspace(0, 1, 12, dtype=np.float32).reshape(2, 2, 3)
    out = apply_tone_curves(image, identity_curves())
    assert np.allclose(out, image, atol=1e-5)
    assert is_identity(identity_curves())


def test_medium_contrast_curve_moves_midtones():
    image = np.full((8, 8, 3), 0.25, dtype=np.float32)
    curved = apply_tone_curves(image, preset_curves("medium-contrast"))
    assert float(curved.mean()) < float(image.mean())
    developed = apply_develop(
        np.full((8, 8, 3), 0.18, dtype=np.float32),
        {"Exposure2012": 0, "Temperature": 5500, "Tint": 0, **preset_curves("strong-contrast")},
        5500,
        0,
    )
    plain = apply_develop(np.full((8, 8, 3), 0.18, dtype=np.float32), {"Exposure2012": 0, "Temperature": 5500, "Tint": 0}, 5500, 0)
    assert not np.allclose(developed, plain, atol=1e-4)


def test_xmp_curve_round_trip(tmp_path):
    curves = preset_curves("matte-film")
    sliders = attach_curves({"Exposure2012": 0.15, "Contrast2012": 8}, curves)
    text = render_xmp(sliders, {"rating": 3}, "ey@1", "prd_test")
    parsed = parse_tone_curves(text)
    assert parsed["ToneCurvePV2012"][0].startswith("0,")
    path = tmp_path / "round.xmp"
    path.write_text(text, encoding="utf-8")
    assert curves_equal(read_curves(path), curves)
    raw = tmp_path / "frame.ARW"
    raw.write_bytes(b"raw-bytes")
    before = raw.read_bytes()
    path.write_text(text, encoding="utf-8")
    assert raw.read_bytes() == before


def test_pro_routes_require_token(client):
    denied = client.get("/frames/missing/eye-zoom")
    assert denied.status_code == 401


def test_eye_zoom_burst_curves_and_sync(client):
    shoot_id, frames = _import_sample(client)
    culled = _wait(client, client.post(f"/shoots/{shoot_id}/cull", headers=TOKEN, json={"sensitivity": 0.5, "keepers_per_group": 1}).json()["job_id"])
    assert culled["status"] == "done", culled
    edited = _wait(client, client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset": "ey"}).json()["job_id"])
    assert edited["status"] == "done", edited

    frame_id = frames[0]["id"]
    zoom = client.get(f"/frames/{frame_id}/eye-zoom", headers=TOKEN)
    assert zoom.status_code == 200, zoom.text
    payload = zoom.json()
    assert payload["frame_id"] == frame_id
    assert "crops" in payload
    if payload["detected"]:
        crop = payload["crops"][0]
        assert "sharpness" in crop
        assert "eyes_open" in crop
        assert "expression" in crop
        face = client.get(crop["face_url"], headers=TOKEN)
        eye = client.get(crop["eye_url"], headers=TOKEN)
        assert face.status_code == 200
        assert eye.status_code == 200
        assert face.headers["content-type"].startswith("image/")
    else:
        assert payload["message"] == "No faces detected"

    survey = client.get(f"/shoots/{shoot_id}/burst-survey", headers=TOKEN, params={"frame_id": frame_id})
    assert survey.status_code == 200, survey.text
    body = survey.json()
    assert body["count"] >= 2
    assert body["frames"][0]["sharpness"] is not None
    picked = client.post(
        f"/shoots/{shoot_id}/burst-survey/pick-best",
        headers=TOKEN,
        json={"frame_id": frame_id, "frame_ids": [row["id"] for row in body["frames"][:2]]},
    )
    assert picked.status_code == 200, picked.text
    best = picked.json()["best_id"]
    after = {row["id"]: row for row in client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]}
    assert after[best]["pick"] == 1
    undone = client.post(f"/shoots/{shoot_id}/burst-survey/undo", headers=TOKEN)
    assert undone.status_code == 200, undone.text

    proposal = f"/frames/{frame_id}/camera-tone"
    assert client.post(proposal).status_code == 401
    review = client.post(proposal, headers=TOKEN)
    assert review.status_code == 200
    assert review.json()["curves"] == identity_curves()
    assert client.get(f"/frames/{frame_id}/tone-curve", headers=TOKEN).json()["identity"]
    curve = client.put(
        f"/frames/{frame_id}/tone-curve",
        headers=TOKEN,
        json={"preset": "medium-contrast", "channel": "luma"},
    )
    assert curve.status_code == 200, curve.text
    assert curve.json()["identity"] is False
    for check in ({"revision": review.json()["revision"]}, {"expected": review.json()["curves"]}):
        conflict = client.put(f"/frames/{frame_id}/tone-curve", headers=TOKEN, json={**check, "reset": True})
        assert conflict.status_code == 409
        assert client.get(f"/frames/{frame_id}/tone-curve", headers=TOKEN).json()["curves"] == curve.json()["curves"]
    written = client.post("/write_xmp", headers=TOKEN, json={"shoot_id": shoot_id, "beside": False})
    assert written.status_code == 200, written.text
    files = written.json().get("files") or []
    assert files
    sidecar = Path(files[0])
    text = sidecar.read_text(encoding="utf-8")
    assert "ToneCurvePV2012" in text
    raw_path = Path(frames[0]["path"])
    assert raw_path.is_file()
    assert raw_path.stat().st_size == frames[0]["file_size"]

    other = frames[1]["id"]
    for ids, status in [([other, "deleted"], 409), ([frame_id], 400), (other, 400)]:
        failed = client.post(f"/shoots/{shoot_id}/selective-sync", headers=TOKEN, json={
            "source_id": frame_id, "frame_ids": ids, "groups": {"tone_curve": True},
        })
        assert failed.status_code == status
        assert client.get(f"/frames/{other}/tone-curve", headers=TOKEN).json()["identity"]
    synced = client.post(
        f"/shoots/{shoot_id}/selective-sync",
        headers=TOKEN,
        json={
            "source_id": frame_id,
            "frame_ids": [other],
            "groups": {
                "exposure_tone": True,
                "white_balance": False,
                "presence": False,
                "tone_curve": True,
                "hsl": False,
                "crop_straighten": False,
                "local_masks": False,
                "heal": False,
            },
        },
    )
    assert synced.status_code == 200, synced.text
    assert other in synced.json()["applied"]
    copied = client.get(f"/frames/{other}/tone-curve", headers=TOKEN).json()
    assert copied["identity"] is False

    spot = {"id": "s", "x": 0.5, "y": 0.5, "r": 0.08, "feather": 0.6, "sx": 0.15, "sy": 0.15}
    source = client.post(f"/frames/{frame_id}/geometry", headers=TOKEN, json={"angle": 2, "spots": [spot]}).json()["crop"]
    assert len(source["spots"]) == 1
    for group, expected_angle, expected_spots in [
        ({"crop_straighten": True}, 2, []),
        ({"heal": True}, -1, source["spots"]),
        ({"crop_straighten": True, "heal": True}, 2, source["spots"]),
    ]:
        reset = client.post(f"/frames/{other}/geometry", headers=TOKEN, json={"angle": -1, "spots": []})
        assert reset.status_code == 200
        result = client.post(f"/shoots/{shoot_id}/selective-sync", headers=TOKEN, json={
            "source_id": frame_id, "frame_ids": [other], "groups": group,
        })
        assert result.json()["applied"] == [other]
        recipe = client.get(f"/frames/{other}", headers=TOKEN).json()["prediction"]["crop"]
        assert recipe["angle"] == expected_angle
        assert recipe["spots"] == expected_spots


def test_eye_zoom_keeps_normalized_boxes_and_pixel_landmarks(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import numpy as np
    from PIL import Image
    from aos_photo import routes_pro

    rgb = np.zeros((200, 400, 3), dtype=np.uint8)
    rgb[50:150, 240:320] = [180, 120, 90]
    points = np.zeros((468, 3), dtype=np.float32)
    points[33, :2], points[263, :2] = [260, 85], [300, 85]
    face = SimpleNamespace(bbox=(.6, .25, .2, .5), landmarks=points,
                           face_idx=0, main=True, eye_open_score=.95)
    monkeypatch.setattr(routes_pro, "detect_faces", lambda image: [face])
    engine = SimpleNamespace(root=tmp_path, get_frame=lambda _: {"id": "sample"},
                             _frame_display=lambda frame, edited: rgb)
    data = routes_pro.build_eye_zoom(engine, "sample")
    assert data["crops"][0]["bbox"] == list(face.bbox)
    assert data["crops"][0]["face_window"] == [218/400, 38/200, 124/400, 124/200]
    assert data["crops"][0]["eye_window"] == [251/400, 56/200, 58/400, 58/200]
    for kind in ("face", "eye"):
        with Image.open(tmp_path / "eye-zoom" / "sample" / f"{kind}-0.jpg") as crop:
            assert crop.getpixel((128, 128))[0] > 170


def test_survey_only_touches_displayed_photos_and_undo_is_atomic(client):
    sid, frames = _import_sample(client)
    a,b,c = (frame["id"] for frame in frames)
    url = f"/shoots/{sid}/burst-survey"
    survey = client.get(url, params={"frame_ids":[c,a]}, headers=TOKEN).json()
    assert [row["id"] for row in survey["frames"]] == [c,a]
    assert survey["best_id"] in {a,c}

    def decisions():
        return client.app.state.engine.db.query(
            "SELECT id,pick,user_pick,rating,user_rating,locked_manual FROM frames WHERE shoot_id=? ORDER BY id", (sid,))

    before = decisions()
    for ids, best in (([a,b],c), ([a,a],a), ([a,"missing"],a), ([],a), (None,b)):
        result = client.post(url+"/pick-best", headers=TOKEN, json={"frame_ids":ids,"best_id":best})
        assert result.status_code in (400,409)
        assert decisions() == before
    def choose():
        return client.post(url+"/pick-best",headers=TOKEN,json={"frame_ids":[a,b],"best_id":b}).json()
    first = choose()
    assert first["rejected"] == [a]
    assert [f["pick"] for f in first["frames"]] == [-1,1]
    assert client.post(url+"/undo",headers=TOKEN,json={"token":first["undo_token"]}).status_code == 200
    assert decisions() == before
    second = choose()
    assert client.post(url+"/undo",headers=TOKEN,json={"token":first["undo_token"]}).status_code == 409
    client.app.state.engine.set_flag(b,rating=2)
    newer = decisions()
    assert client.post(url+"/undo",headers=TOKEN,json={"token":second["undo_token"]}).status_code == 409
    assert decisions() == newer


def test_grid_undo_restores_manual_state_and_protects_new_decisions(client):
    sid, frames = _import_sample(client)
    url = f"/shoots/{sid}/review-decision"
    a, b = frames[:2]

    def save(frame, **change):
        return client.post(url, headers=TOKEN, json={"frame_id": frame["id"], **change})

    assert save(a, rating=6).status_code == 400
    assert save({"id": "missing"}, pick=-1).status_code == 409
    for change in ({"pick": -1}, {"rating": 4}, {"label": "Yellow"}):
        result = save(a, **change).json()
        assert result["frame"]["locked_manual"]
        assert save(b, undo=result["token"]).status_code == 409
        restored = save(a, undo=result["token"]).json()["frame"]
        for key in ("pick", "rating", "label", "locked_manual", "user_pick", "user_rating"):
            assert restored.get(key) == a.get(key)
        assert save(a, undo=result["token"]).status_code == 409
    first = save(a, pick=1, review_session="grid").json()
    second = save(b, rating=3, review_session="grid").json()
    third = save(a, label="Blue", review_session="grid").json()
    undo = save(a, undo=third["token"], review_session="grid").json()
    assert undo["next_undo"]["id"] == b["id"]
    assert save(b, undo=second["token"]).status_code == 409
    undo = save(b, undo=undo["next_undo"]["token"], review_session="grid").json()
    assert undo["next_undo"]["id"] == a["id"]
    assert save(a, undo=first["token"]).status_code == 409
    undo = save(a, undo=undo["next_undo"]["token"], review_session="grid").json()
    assert undo["next_undo"] is None
    assert undo["frame"]["pick"] == a["pick"]
    old = save(a, pick=1).json()
    new = save(b, pick=-1).json()
    assert save(a, undo=old["token"]).status_code == 409
    client.app.state.engine.set_flag(b["id"], rating=2)
    assert save(b, undo=new["token"]).status_code == 409
    assert client.app.state.engine.get_frame(b["id"])["rating"] == 2


def test_eye_zoom_distinguishes_unmeasured_partial_and_closed(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from aos_photo import routes_pro
    from aos_engine.cull import _review_eye_state

    rgb = np.zeros((100, 200, 3), dtype=np.uint8)
    engine = SimpleNamespace(root=tmp_path, get_frame=lambda _: {"id": "group"},
                             _frame_display=lambda frame, edited: rgb)
    def face(i, score, unknown=False, main=True):
        return SimpleNamespace(bbox=(i * .2, .25, .18, .4), landmarks=[], face_idx=i, main=main,
                               eye_open_score=score, extra={"eyes_unmeasured": unknown})
    members = [face(0, .55), face(1, .5, True), face(2, .1, main=False)]
    monkeypatch.setattr(routes_pro, "detect_faces", lambda image: members)
    for score, missing, state in [(.5, True, "unknown"), (.5, False, "partial"), (.35, False, "partial"),
                                  (.349, False, "closed"), (.55, False, "open"), (float("nan"), False, "unknown")]:
        members[1] = face(1, score, missing)
        result = routes_pro.build_eye_zoom(engine, "group")
        crops = {c["face_idx"]: c for c in result["crops"]}
        crop = crops[1]
        assert _review_eye_state(dict(eye_open_score=score, eyes_unmeasured=missing)) == crop["eyes"] == state
        assert result["eyes"] == ("cant_tell" if state == "unknown" else state)
        assert result["eyes_open"] is crop["eyes_open"] is (None if state == "unknown" else state == "open")
        assert result["blink"] is crop["blink"] is (state == "closed")
        assert crops[2]["blink"] is True
        if state == "unknown":
            assert crop["eye_open_score"] is crop["expression"] is None
    monkeypatch.setattr(routes_pro, "detect_faces", lambda image: None)
    assert routes_pro.build_eye_zoom(engine, "group")["message"] == "Face detection unavailable"


def test_eye_zoom_tracks_boxes_when_detector_order_changes():
    from types import SimpleNamespace
    from aos_photo.routes_pro import _indexed_faces
    left = SimpleNamespace(bbox=[.05, .4, .2, .25])
    right = SimpleNamespace(bbox=[.55, .4, .2, .25])
    frame = {"faces": [{"face_idx": 0, "bbox": right.bbox}, {"face_idx": 1, "bbox": left.bbox}]}
    for order in ([right, left], [left, right]):
        assert list(_indexed_faces(frame, order)) == [(1, left), (0, right)]
        assert list(_indexed_faces({}, order)) == [(0, left), (1, right)]


def test_camera_tone_rejects_flat_mismatched_and_already_matched_previews():
    from aos_photo.camera_tone import fit_curve

    base = np.broadcast_to(np.linspace(.05, .95, 128, dtype=np.float32)[None, :, None], (88, 128, 3))
    curves = identity_curves()
    for target in (base, np.zeros_like(base), base[:, ::-1]):
        assert fit_curve(base, target, curves) is None
    curves["ToneCurvePV2012Blue"] = [[0, 0], [128, 134], [255, 255]]
    points, original, proposed = fit_curve(base, base ** 1.5, curves)
    assert points[0] == [0, 0] and points[-1] == [255, 255]
    assert all(0 < b[0]-a[0] and b[1] > a[1] for a, b in zip(points, points[1:]))
    assert max(abs(x-y) for x, y in points) <= 44
    np.testing.assert_array_equal(original, apply_tone_curves(base, curves))
    np.testing.assert_array_equal(proposed, apply_tone_curves(base, {**curves, "ToneCurvePV2012": points}))
    assert curves == {**identity_curves(), "ToneCurvePV2012Blue": [[0, 0], [128, 134], [255, 255]]}

def test_proof_projection_keeps_padded_face_center():
    from aos_photo.routes_pro import _square_crop

    rgb = np.zeros((300, 200, 3), dtype=np.uint8)
    rgb[0:20, 0:15] = 255
    crop, bounds = _square_crop(rgb, 5, 10, 20)
    assert crop.shape == (256, 256, 3)
    assert bounds == [-15/200, -10/300, 40/200, 40/300]
    assert crop[0, 0, 0] == 255
