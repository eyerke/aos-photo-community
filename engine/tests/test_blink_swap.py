"""Blink swap linking, the open-eye alternate, and the linear blink-fix gate."""

import json
from pathlib import Path

import numpy as np
from PIL import Image

from aos_engine.blinkfix import ABORT, estimate_alignment, fix_blink_arrays, quality_gate
from aos_engine.cull import pick_groups
from aos_engine.cull_features import BLINK_FEATURES, blink_feature_vector
from aos_engine.faces import Face, assign_open_eye_alternates, detect_faces, eye_state, faces_from_boxes, link_faces
from aos_engine.service import Engine

AUTH = {"Authorization": "Bearer test-token"}


def _face(idx: int, box, score: float, key: str | None = None, sharp: float = 1.0) -> dict:
    return {
        "face_idx": idx,
        "bbox": list(box),
        "eye_open_score": score,
        "eye_sharpness": sharp,
        "main": True,
        "person_key": key,
        "yaw": 0.0,
        "pitch": 0.0,
        "roll": 0.0,
        "landmarks": np.zeros((4, 3)).tolist(),
    }


def test_detect_faces_blank_and_known_box():
    blank = np.zeros((96, 96, 3), dtype=np.uint8)
    found = detect_faces(blank)
    assert found is not None
    assert found == []
    assert eye_state(found) == "no_faces"
    assert eye_state(None) == "cant_tell"

    canvas = np.full((120, 120, 3), 210, dtype=np.uint8)
    canvas[46:58, 36:48] = 15
    canvas[46:58, 72:84] = 15
    faces = faces_from_boxes(canvas, [(20, 16, 80, 90)])
    assert len(faces) == 1
    assert isinstance(faces[0], Face)
    assert faces[0].main is True
    assert faces[0].eye_open_score >= 0.55
    assert faces[0].eye_sharpness >= 0
    assert eye_state(faces) == "open"


def test_link_faces_keeps_a_person_and_drops_a_far_one():
    near = _face(0, (0.40, 0.30, 0.20, 0.30), 0.2)
    same = _face(0, (0.42, 0.31, 0.20, 0.30), 0.9)
    far = _face(1, (0.05, 0.05, 0.10, 0.10), 0.9)
    group = [
        {"id": "a", "filename": "a.jpg", "group_id": "B0007", "width": 1000, "captured_at": "2026-01-01T00:00:00", "faces": [near]},
        {"id": "b", "filename": "b.jpg", "group_id": "B0007", "width": 1000, "captured_at": "2026-01-01T00:00:01", "faces": [same, far]},
    ]
    link_faces(group)
    assert group[0]["faces"][0]["person_key"] == "B0007:p1"
    assert group[1]["faces"][0]["person_key"] == "B0007:p1"
    assert group[1]["faces"][1]["person_key"] == "B0007:p2"


def test_open_eye_alternate_and_all_blink_reason():
    hero = {
        "id": "hero",
        "filename": "h.jpg",
        "group_id": "B0007",
        "eyes": "closed",
        "rank_score": 0.2,
        "faces": [_face(0, (0.4, 0.3, 0.2, 0.3), 0.1, "B0007:p1", sharp=1)],
    }
    donor = {
        "id": "donor",
        "filename": "d.jpg",
        "group_id": "B0007",
        "eyes": "open",
        "rank_score": 0.9,
        "faces": [_face(0, (0.4, 0.3, 0.2, 0.3), 0.8, "B0007:p1", sharp=4)],
    }
    assign_open_eye_alternates([hero, donor])
    assert hero["open_eye_alternate_id"] == "donor"
    assert hero["blink_faces"][0]["donor_frame_id"] == "donor"
    assert hero["patchable"] is False
    assert hero["has_open_alt"] == 1
    vector = blink_feature_vector(hero)
    assert vector.shape == (len(BLINK_FEATURES),)
    assert vector[BLINK_FEATURES.index("share_main_closed")] == 1

    both = [
        {"id": "1", "filename": "1.jpg", "group_id": "B0001", "eyes": "closed", "rank_score": 1, "blur": 0, "all_blink": True},
        {"id": "2", "filename": "2.jpg", "group_id": "B0001", "eyes": "closed", "rank_score": 0.2, "blur": 0, "all_blink": True},
    ]
    pick_groups(both, keepers_per_group=1)
    assert any(reason == "AllBlink" for reason in both[0]["reasons"])
    assert both[0]["pick"] == 1


def test_patchable_when_no_frame_is_fully_open():
    hero = {
        "id": "hero",
        "eyes": "closed",
        "rank_score": 0.4,
        "faces": [
            _face(0, (0.2, 0.2, 0.2, 0.3), 0.1, "B0001:p1"),
            _face(1, (0.6, 0.2, 0.2, 0.3), 0.9, "B0001:p2"),
        ],
    }
    donor = {
        "id": "donor",
        "eyes": "closed",
        "rank_score": 0.8,
        "faces": [
            _face(0, (0.2, 0.2, 0.2, 0.3), 0.9, "B0001:p1", sharp=3),
            _face(1, (0.6, 0.2, 0.2, 0.3), 0.1, "B0001:p2"),
        ],
    }
    assign_open_eye_alternates([hero, donor])
    assert hero["open_eye_alternate_id"] is None
    assert hero["blink_faces"][0]["donor_frame_id"] == "donor"
    assert hero["patchable"] is True


def _seed_pair(engine: Engine, root: Path) -> None:
    preview = root / "previews" / "sht" / "hero.jpg"
    preview.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (160, 160), (140, 130, 120)).save(preview, quality=90)
    donor_preview = root / "previews" / "sht" / "donor.jpg"
    Image.new("RGB", (160, 160), (140, 130, 120)).save(donor_preview, quality=90)
    engine.db.execute(
        "INSERT INTO shoots (id, name, path, status, frame_count, created_at) VALUES (?,?,?,?,?,?)",
        ("sht", "Blink", "/tmp/blink", "culled", 2, "2026-10-24T00:00:00+00:00"),
    )
    engine.db.execute(
        """INSERT INTO frames (
            id, shoot_id, filename, path, preview_path, preview_only, sort_index, group_id, eyes, pick, rating,
            open_eye_alternate_id, blink_faces_json, patchable, captured_at, width, height
        ) VALUES (?,?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            "hero",
            "sht",
            "hero.ARW",
            "/tmp/missing-hero.ARW",
            str(preview),
            0,
            "B0007",
            "closed",
            1,
            5,
            "donor",
            json.dumps([{"face_idx": 0, "person_key": "B0007:p1", "bbox": [0.25, 0.2, 0.5, 0.6], "eye_open_score": 0.1, "donor_frame_id": "donor"}]),
            1,
            "2026-10-24T00:00:00+00:00",
            160,
            160,
        ),
    )
    engine.db.execute(
        """INSERT INTO frames (
            id, shoot_id, filename, path, preview_path, preview_only, sort_index, group_id, eyes, pick, rating, captured_at, width, height
        ) VALUES (?,?,?,?,?,1,?,?,?,?,?,?,?,?)""",
        (
            "donor",
            "sht",
            "donor.ARW",
            "/tmp/missing-donor.ARW",
            str(donor_preview),
            1,
            "B0007",
            "open",
            -1,
            2,
            "2026-10-24T00:00:01+00:00",
            160,
            160,
        ),
    )
    for frame_id, score in (("hero", 0.1), ("donor", 0.9)):
        engine.db.execute(
            """INSERT INTO faces (frame_id, shoot_id, face_idx, person_key, bbox_json, yaw, pitch, roll, eye_open, eye_sharp, main, backend)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (frame_id, "sht", 0, "B0007:p1", json.dumps([0.25, 0.2, 0.5, 0.6]), 0, 0, 0, score, 2, 1, "test"),
        )


def test_swap_alternate_records_override_and_audit(client, data_root):
    engine = Engine(data_root)
    _seed_pair(engine, data_root)
    response = client.post("/shoots/sht/frames/hero/swap-alternate", headers=AUTH)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["frame"]["pick"] == -1
    assert body["frame"]["rating"] == 2
    assert body["alternate"]["pick"] == 1
    assert body["alternate"]["rating"] == 5
    listed = client.get("/shoots/sht/frames", headers=AUTH).json()["frames"]
    hero = next(row for row in listed if row["id"] == "hero")
    assert hero["blink_faces"][0]["donor_frame_id"] == "donor"
    assert hero["open_eye_alternate_id"] == "donor"
    assert hero["patchable"] is True
    shoot = client.get("/shoots/sht", headers=AUTH).json()
    assert shoot["counts"]["closed"] == 1
    assert shoot["counts"]["patchable"] == 1
    overrides = engine.db.query("SELECT slider, scope FROM overrides WHERE shoot_id=?", ("sht",))
    assert {row["slider"] for row in overrides} == {"pick", "rating"}
    assert overrides[0]["scope"] == "swap-alternate"
    audit = engine.db.query("SELECT action FROM audit WHERE action='swap-alternate'")
    assert audit


def _landmarks(width: int, height: int, shift=(0.0, 0.0)) -> np.ndarray:
    box = (int(0.25 * width + shift[0]), int(0.2 * height + shift[1]), int(0.5 * width), int(0.6 * height))
    image = np.zeros((height, width, 3), dtype=np.uint8)
    return faces_from_boxes(image, [box])[0].landmarks


def test_alignment_and_quality_gate():
    hero_pts = _landmarks(160, 160)
    donor_pts = _landmarks(160, 160, shift=(8, 4))
    aligned = estimate_alignment(donor_pts[np.array([6, 197, 4, 54, 284]), :2], hero_pts[np.array([6, 197, 4, 54, 284]), :2])
    assert aligned["ok"] is True
    assert aligned["rms"] <= 1.5

    image = np.full((160, 160, 3), 0.45, dtype=np.float32)
    passed = fix_blink_arrays(image, image, hero_pts, hero_pts, recheck=lambda _image: 0.9, bbox=(0.25, 0.2, 0.5, 0.6))
    assert passed["ok"] is True
    assert passed["image"] is not None
    assert passed["gate"]["eyes_ok"] is True
    assert passed["gate"]["delta_e"] < 3

    failed = fix_blink_arrays(image, image, hero_pts, hero_pts, recheck=lambda _image: 0.2, bbox=(0.25, 0.2, 0.5, 0.6))
    assert failed["ok"] is False
    assert failed["message"] == ABORT
    assert failed["image"] is None

    hero = np.full((80, 80, 3), 0.4, dtype=np.float32)
    bad = hero.copy()
    bad[30:50, 30:50] = 0.0
    mask = np.zeros((80, 80), dtype=np.float32)
    mask[28:52, 28:52] = 1
    gate = quality_gate(hero, bad, mask, recheck=lambda _image: 0.9)
    assert gate["ok"] is False


def test_blinkfix_job_and_undo(client, data_root, monkeypatch):
    engine = Engine(data_root)
    _seed_pair(engine, data_root)
    off = client.post("/shoots/sht/frames/hero/blinkfix", headers=AUTH)
    assert off.status_code == 409

    turned = client.put("/settings", headers=AUTH, json={"blinkfix_enabled": True})
    assert turned.status_code == 200
    assert turned.json()["blinkfix_enabled"] is True

    def fake_detect(image):
        height, width = image.shape[:2]
        faces = faces_from_boxes(image, [(int(width * 0.25), int(height * 0.2), int(width * 0.5), int(height * 0.6))])
        for face in faces:
            face.eye_open_score = 0.9
        return faces

    monkeypatch.setattr("aos_engine.faces.detect_faces", fake_detect)
    started = client.post("/shoots/sht/frames/hero/blinkfix", headers=AUTH)
    assert started.status_code == 200, started.text
    job_id = started.json()["job_id"]
    last = {}
    for _ in range(50):
        last = client.get(f"/jobs/{job_id}", headers=AUTH).json()
        if last["status"] in {"done", "error"}:
            break
    assert last["status"] == "done", last
    assert last["result"]["ok"] is True
    patch_id = last["result"]["patch_id"]
    proof = client.get(f"/blink-patches/{patch_id}/proof", headers=AUTH)
    assert proof.status_code == 200
    assert proof.headers["content-type"].startswith("image/jpeg")
    tif = Path(engine.blink_patch(patch_id)["out_path"])
    assert tif.name.endswith("_blinkfix.tif")
    assert tif.is_file()
    saved = tif.read_bytes()
    assert not engine.blinkfix("sht", "hero")["ok"]

    undone = client.delete(f"/blink-patches/{patch_id}", headers=AUTH)
    assert undone.status_code == 200
    assert undone.json()["undone_at"]
    assert client.get(f"/blink-patches/{patch_id}/proof", headers=AUTH).status_code == 404
    assert tif.is_file()
    listed = client.get("/shoots/sht/frames", headers=AUTH).json()["frames"]
    hero = next(row for row in listed if row["id"] == "hero")
    assert hero["blink_patch"] is None
    again = engine.blinkfix("sht","hero")
    assert again["ok"]
    assert Path(engine.blink_patch(again["patch_id"])["out_path"]) != tif
    assert tif.read_bytes() == saved


def test_swap_failure_rolls_back_both_decisions_and_history(client, data_root):
    import sqlite3
    import pytest
    engine = client.app.state.engine
    _seed_pair(engine, data_root)
    sql = "SELECT id,pick,rating,locked_manual,user_pick,user_rating FROM frames ORDER BY id"
    original = engine.db.query(sql)
    engine.db.execute("""CREATE TRIGGER fail_second BEFORE UPDATE ON frames WHEN OLD.id='donor'
                         BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        engine.swap_alternate("sht", "hero")
    assert engine.db.query(sql) == original
    assert not engine.db.query("SELECT * FROM overrides WHERE scope='swap-alternate'")
    assert not engine.db.query("SELECT * FROM audit WHERE action='swap-alternate'")


def test_swap_ignores_stale_group_and_decisions(client, data_root):
    engine = client.app.state.engine
    _seed_pair(engine, data_root)
    url = "/shoots/sht/frames/hero/swap-alternate"
    expected = {"hero": [1, 5, 0], "donor": [-1, 2, 0]}
    for field, value, prior in [("eyes", "closed", "open"), ("eyes", "cant_tell", "open"),
                                 ("group_id", "different", "B0007"), ("locked_manual", 1, 0),
                                 ("rating", 3, 2)]:
        engine.db.execute(f"UPDATE frames SET {field}=? WHERE id='donor'", (value,))
        assert client.post(url, headers=AUTH, json=expected).status_code == 400
        engine.db.execute(f"UPDATE frames SET {field}=? WHERE id='donor'", (prior,))
    assert not engine.db.query("SELECT * FROM overrides WHERE scope='swap-alternate'")
    assert client.post(url, headers=AUTH, json=expected).status_code == 200
    assert client.post(url, headers=AUTH, json=expected).status_code == 400
    assert engine.get_frame("donor")["pick"] == 1
    assert len(engine.db.query("SELECT * FROM overrides WHERE scope='swap-alternate'")) == 4


def test_motion_tracks_survive_crossing_and_detector_reordering():
    def subject(x):
        return _face(0, (x, .25, .1, .15), .9)
    group = [{"filename": str(i), "faces": [subject(x) for x in xs]} for i, xs in enumerate(
        [(.2, .56), (.46, .3), (.36, .4), (.5, .26)])]
    link_faces(group)
    assert [[f["person_key"] for f in row["faces"]] for row in group] == [
        ["B0001:p1", "B0001:p2"], ["B0001:p2", "B0001:p1"],
        ["B0001:p2", "B0001:p1"], ["B0001:p1", "B0001:p2"]]


def test_ambiguous_or_missing_face_cannot_supply_a_donor():
    for boxes in ([ [.3, .4, .1, .1], [.4, .4, .1, .1] ], [], [[.25, .3, .3, .3]],
                  [[.35, .4, 0, .1]], [[float("nan"), .4, .1, .1]]):
        hero = {"id": "a", "eyes": "closed", "faces": [_face(0, [.35,.4,.1,.1], .12)]}
        other = {"id": "b", "eyes": "open", "faces": [_face(i,b,.95) for i,b in enumerate(boxes)]}
        group = [hero, other]
        link_faces(group)
        assign_open_eye_alternates(group)
        assert not hero["patchable"] and hero["open_eye_alternate_id"] is None
        assert hero["blink_faces"][0]["donor_frame_id"] is None


def test_patch_publication_handles_failed_write_and_stale_donor(data_root, monkeypatch):
    import cv2
    import pytest
    from aos_engine import blinkfix
    engine = Engine(data_root)
    _seed_pair(engine, data_root)
    engine.set_blinkfix_enabled(True)
    monkeypatch.setattr("aos_engine.faces.detect_faces", lambda img: faces_from_boxes(img, [(40,32,80,96)]))
    monkeypatch.setattr("aos_engine.service._measured_open", lambda face: .9)
    real_write = cv2.imwrite
    with monkeypatch.context() as patch:
        patch.setattr(cv2, "imwrite", lambda path, *args: False if path.endswith(".jpg") else real_write(path,*args))
        with pytest.raises(OSError, match="preview"):
            engine.blinkfix("sht","hero")
    original = blinkfix.save_patch

    def reject_while_writing(*args):
        original(*args)
        engine.db.execute("UPDATE frames SET locked_manual=1, pick=-1 WHERE id='donor'")

    monkeypatch.setattr(blinkfix,"save_patch",reject_while_writing)
    assert not engine.blinkfix("sht","hero")["ok"]
    assert not list((data_root/"blinkfix").rglob("*.*"))
    assert not engine.db.query("SELECT * FROM blink_patches")
    assert not engine.db.query("SELECT * FROM audit WHERE action='blinkfix'")


def test_repair_requires_all_donors_and_unique_tracks(data_root, monkeypatch):
    engine = Engine(data_root)
    _seed_pair(engine, data_root)
    engine.set_blinkfix_enabled(True)
    def unexpected(*args):
        raise AssertionError("An incomplete repair should stop before decoding")
    monkeypatch.setattr(engine, "_linear_for_blink", unexpected)
    blinks = engine.get_frame("hero")["blink_faces"]
    engine.db.execute("UPDATE frames SET blink_faces_json=? WHERE id='hero'",
                      (json.dumps(blinks + [{"person_key":"B0007:p2"}]),))
    assert not engine.blinkfix("sht","hero")["ok"]
    engine.db.execute("UPDATE frames SET blink_faces_json=? WHERE id='hero'", (json.dumps(blinks),))
    engine.db.execute("INSERT INTO faces (frame_id,shoot_id,person_key) VALUES ('donor','sht','B0007:p1')")
    assert not engine.blinkfix("sht","hero")["ok"]


def test_vision_eye_contours_repair_is_local_and_rechecked():
    from aos_engine.faces import LEFT_EYE, RIGHT_EYE

    pts = _landmarks(320, 320)
    sparse = np.zeros_like(pts)
    indices = list(LEFT_EYE + RIGHT_EYE)
    sparse[indices] = pts[indices]
    base = np.full((320, 320, 3), .42, dtype=np.float32)
    donor = base.copy()
    for eye in (LEFT_EYE, RIGHT_EYE):
        x, y = sparse[list(eye[:2]), :2].mean(axis=0).astype(int)
        donor[y-2:y+2, x-6:x+6] = .12
    result = fix_blink_arrays(base, donor, sparse, sparse, recheck=lambda img: .9)
    assert result["ok"], result["gate"]
    assert result["image"][y,x,0] < .18
    np.testing.assert_array_equal(result["image"][:80], base[:80])
    np.testing.assert_array_equal(result["image"][:, 158:162], base[:, 158:162])
    assert not fix_blink_arrays(base, donor, sparse, sparse, recheck=lambda img: .3)["ok"]
    shifted = sparse.copy()
    shifted[list(RIGHT_EYE), 1] += 55
    assert not fix_blink_arrays(base, donor, shifted, sparse)["ok"]


def test_group_choices_can_keep_base_when_whole_alternate_exists(client, data_root):
    engine = Engine(data_root)
    _seed_pair(engine, data_root)
    engine.set_blinkfix_enabled(True)
    engine.db.execute("UPDATE frames SET patchable=0 WHERE id='hero'")
    url = "/shoots/sht/frames/hero/blinkfix"
    choices = client.get(url, headers=AUTH).json()["people"]
    assert [option["id"] for option in choices[0]["choices"]] == ["donor"]
    assert not engine.blinkfix("sht", "hero", {"B0007:p1":"hero"})["ok"]
    assert not engine.blinkfix("sht", "hero", {})["ok"]
    engine.db.execute("UPDATE frames SET eyes='partial',blink_faces_json=NULL WHERE id='hero'")
    engine.db.execute("UPDATE faces SET eye_open=.4 WHERE frame_id='hero'")
    assert engine.blink_choices("sht","hero") == choices
    engine.db.execute("UPDATE frames SET locked_manual=1,pick=-1 WHERE id='donor'")
    assert not engine.blink_choices("sht","hero")[0]["choices"]
    assert not engine.blinkfix("sht","hero",{"B0007:p1":"donor"})["ok"]
    engine.db.execute("UPDATE frames SET locked_manual=0,captured_at=NULL WHERE id='donor'")
    assert not engine.blink_choices("sht","hero")[0]["choices"]
    assert not engine.db.query("SELECT * FROM blink_patches")


def test_two_blinks_use_separate_sources_and_one_undo(data_root, monkeypatch):
    engine = Engine(data_root)
    _seed_pair(engine, data_root)
    engine.set_blinkfix_enabled(True)
    engine.db.execute("""INSERT INTO frames
        (id, shoot_id, filename, path, preview_path, preview_only, sort_index, group_id, eyes, captured_at, width, height)
        SELECT 'other', shoot_id, 'other.ARW', '/tmp/other.ARW', preview_path, 1, 2, group_id, 'partial',
               captured_at, width, height FROM frames WHERE id='donor'""")
    left, right = [.05,.2,.4,.6], [.55,.2,.4,.6]
    engine.db.execute("UPDATE faces SET bbox_json=?", (json.dumps(left),))
    for fid, score in (("hero", .15), ("other", .9)):
        engine.db.execute("""INSERT INTO faces
            (frame_id, shoot_id, face_idx, person_key, bbox_json, yaw, pitch, roll, eye_open, eye_sharp, main, backend)
            VALUES (?, 'sht', 1, 'B0007:p2', ?, 0, 0, 0, ?, 1, 1, 'test')""", (fid, json.dumps(right), score))
    plan = {"B0007:p1":"donor", "B0007:p2":"other"}
    people = engine.blink_choices("sht", "hero")
    assert {p["key"]:p["choices"][0]["id"] for p in people} == plan
    assert not engine.blinkfix("sht","hero",dict.fromkeys(plan,"donor"))["ok"]
    # Synthetic detector states for this transaction test. The packaged
    # fixture exercises Vision independently on photographed faces.
    calls = iter([(.1,.1),(.9,.1),(.9,.1),(.9,.1),(.1,.9),(.9,.9),(.9,.9),(.9,.9)])
    def detect(img):
        faces = faces_from_boxes(img, [(8,32,64,96),(88,32,64,96)])
        for face, score in zip(faces,next(calls)):
            face.eye_open_score = score
        return faces
    monkeypatch.setattr("aos_engine.faces.detect_faces", detect)
    result = engine.blinkfix("sht","hero",plan)
    assert result["ok"], result
    patch = engine.blink_patch(result["patch_id"])
    assert {a["person_key"]:a["donor_frame_id"] for a in json.loads(patch["M_json"])} == plan
    assert len(engine.get_frame("hero")["blink_patch"]["regions"]) == 2
    engine.undo_blink_patch(patch["id"])
    assert engine.get_frame("hero")["blink_patch"] is None
