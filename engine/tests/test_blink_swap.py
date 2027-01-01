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
    hero["captured_at"] = "2026-01-01T00:00:00"
    donor["captured_at"] = "2026-01-01T00:00:01"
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
    hero["captured_at"] = "2026-01-01T00:00:00"
    donor["captured_at"] = "2026-01-01T00:00:01"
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
    detail = engine.get_frame("hero")["blink_patch"]
    assert len(detail["regions"]) == 2
    assert detail["sources"] == [{"bbox": left, "donor_frame_id": "donor"},
                                 {"bbox": right, "donor_frame_id": "other"}]
    assert engine.review_frames("sht")[0]["blink_patch"] == detail
    # Older repairs stored transforms without a face box. No guessed matches.
    legacy = json.loads(patch["M_json"])
    for entry in legacy:
        del entry["bbox"]
    engine.db.execute("UPDATE blink_patches SET M_json=?", (json.dumps(legacy),))
    assert engine.get_frame("hero")["blink_patch"]["sources"] == []
    engine.undo_blink_patch(patch["id"])
    assert engine.get_frame("hero")["blink_patch"] is None


def test_donor_must_fit_this_moment_and_person_even_when_another_is_sharper():
    def photo(name, time, score, sharp=1, yaw=0, pitch=0, **flags):
        first = _face(0, (.15, .3, .2, .3), score, "couple:p1", sharp=sharp)
        first.update(yaw=yaw, pitch=pitch)
        other = _face(1, (.60, .3, .2, .3), .1 if score > .65 else .9, "couple:p2")
        return dict(id=name, filename=f"{name}.jpg", captured_at=time, group_id="couple",
                    eyes="closed", faces=[first, other], **flags)

    t = "2026-01-01T12:00:"
    early = photo("early", t+"00Z", .1)
    late = photo("late", t+"04Z", .1)
    near = photo("near", "2026-01-01T13:00:01.500+01:00", .9, 4)
    far = photo("far", t+"05Z", .9, 8)
    unsafe = [photo("turned", t+"01Z", .95, 90, yaw=12),
              photo("tilted", t+"01Z", .9, 95, pitch=-17),
              photo("mixed-clock", t+"01", .9, 50),
              photo("outside", t+"01.501Z", .9, 60),
              photo("no-clock", None, .95, 100),
              photo("rejected", t+"01Z", .95, 120, locked_manual=True, pick=-1)]
    group = [early, late, near, far, *unsafe]
    assign_open_eye_alternates(group)
    assert [f["blink_faces"][0]["donor_frame_id"] for f in [early, late]] == ["near", "far"]
    assert early["patchable"] and late["patchable"] and early["all_blink"]
    assign_open_eye_alternates([early, far, *unsafe])
    assert not early["patchable"] and early["blink_faces"][0]["donor_frame_id"] is None
    assign_open_eye_alternates([early])
    assert not early["all_blink"]


def test_picker_reads_only_one_burst_in_constant_queries(data_root, monkeypatch):
    engine = Engine(data_root)
    _seed_pair(engine, data_root)
    with engine.db.transaction() as conn:
        for i in range(90):
            fid = f"burst-{i:03}"
            conn.execute("""INSERT INTO frames
                (id, shoot_id, filename, path, sort_index, group_id, captured_at, width, height)
                SELECT ?, shoot_id, ?, ?, ?, ?, captured_at, width, height FROM frames WHERE id='donor'""",
                (fid, fid+".jpg", "/tmp/"+fid, i+2, "B0007" if i < 89 else "other"))
            conn.execute("""INSERT INTO faces
                (frame_id, shoot_id, face_idx, person_key, bbox_json, yaw, pitch, roll, eye_open, eye_sharp, main, backend)
                SELECT ?, shoot_id, face_idx, person_key, bbox_json, ?, pitch, roll, eye_open, ?, main, backend
                FROM faces WHERE frame_id='donor'""", (fid, 15 if i == 88 else 0, 10+i))
    calls = []
    read = engine.db.query

    def query(sql, args=()):
        calls.append(sql)
        return read(sql, args)

    monkeypatch.setattr(engine.db, "query", query)
    options = engine.blink_choices("sht", "hero")[0]["choices"]
    assert len(options) == 89 and options[0]["id"] == "burst-087"
    assert len(calls) <= 5


def test_partial_comparison_requires_a_nearby_complete_open_group_and_keeps_the_pick():
    def shot(name, score, partner=.9, seconds=0, **extra):
        faces = [_face(0, (.1, .2, .2, .3), score, "a")]
        if partner is not None:
            faces.append(_face(1, (.5, .2, .2, .3), partner, "b"))
        return dict(id=name, filename=name, eyes="open", group_id="pair", faces=faces,
                    captured_at=f"2026-02-01T00:00:0{seconds}Z", rank_score=10, **extra)

    base = dict(shot("base", .46), eyes="partial", locked_manual=True, pick=1, rating=5)
    good = dict(shot("all", .9, seconds=1), rank_score=.3)
    other = [shot("late", .9, seconds=2), shot("missing", .9, None), shot("partial", .95, .46),
             shot("soft", .9, blur=True), shot("barely", .6), shot("rejected", .9, locked_manual=True, pick=-1)]
    assign_open_eye_alternates([base, *other])
    assert not base["open_eye_alternate_id"]
    assign_open_eye_alternates([base, *other, good])
    assert base["open_eye_alternate_id"] == "all"
    assert not base["patchable"] and not base["blink_faces"] and base["share_main_closed"] == 0
    pick_groups([base, good], 1)
    assert base["pick"] == 1 and base["rating"] == 5
    base["faces"][0]["eyes_unmeasured"] = True
    assign_open_eye_alternates([base, good])
    assert not base["open_eye_alternate_id"]


def test_repair_follows_develop_and_preserves_culling_source(client, data_root, monkeypatch):
    """Exercise an upgraded catalog with a previously cached, unpatched render."""
    from io import BytesIO
    from aos_engine import blinkfix
    from aos_photo.proof import proof_sheet
    from aos_photo.export_presets import run_delivery
    from aos_photo.color_grading import source_preview_path

    engine = Engine(data_root)
    _seed_pair(engine, data_root)
    original = data_root / "hero.jpg"
    Image.new("RGB", (160, 160), (120, 110, 110)).save(original)
    engine.db.execute("UPDATE frames SET preview_only=0,path=?,filename='hero.jpg',camera='JPEG' WHERE id='hero'",
                      (str(original),))
    engine.db.execute("""INSERT INTO predictions
        (frame_id,shoot_id,prediction_id,model_version,sliders_json,created_at,before_path)
        VALUES ('hero','sht','prd','test',?,'today',?)""",
        (json.dumps([{"name": "Exposure2012", "value": 0., "predicted": 0., "band_lo": -3., "band_hi": 3.}]), str(original)))
    assert engine._rerender("hero")
    initial = engine.prediction("hero")
    token = engine._preview_token("hero")
    old = Path(initial["after_path"]).read_bytes()
    def get(route):
        response = client.get("/frames/hero/"+route, headers=AUTH)
        assert response.status_code == 200, route
        return response.content
    def red(content):
        with Image.open(BytesIO(content)) as image:
            return image.getpixel((80, 80))[0]
    full = get("preview?tier=full")
    before = get("render?which=before")
    original_preview = get("preview?tier=original")
    tif = data_root / "fixed.tif"
    pixels = engine._linear(engine.get_frame("hero")).copy()
    pixels[60:100, 60:100] = [.80,.4,.3]
    blinkfix.save_patch(pixels, tif, data_root / "proof.jpg")
    engine.db.execute("""INSERT INTO blink_patches
        (id,hero_frame_id,shoot_id,out_path,proof_path) VALUES ('blk_A','hero','sht',?,?)""",
        (str(tif), str(data_root / "proof.jpg")))
    assert token != engine._preview_token("hero")
    patched = get("render?which=after")
    assert red(patched) > red(old)+30
    assert get("preview") == patched
    assert red(get("render?which=after&geometry=0")) > red(old)+30
    assert red(get("preview?tier=full")) > red(full)+30
    assert get("render?which=before") == before
    assert get("preview?tier=original") == original_preview
    assert source_preview_path(engine,"hero").read_bytes() == patched
    assert "Review eye repair" in proof_sheet(engine,"sht")["frames"][0]["issues"]

    def deliver():
        return run_delivery(engine, "sht", {"frame_ids":["hero"],"preset_ids":["print"]})
    delivered = deliver()
    assert not delivered["skipped"]
    assert abs(red(Path(delivered["files"][0]).read_bytes())-red(patched)) <= 2
    # Repeated adjustments reuse one downsampled TIFF, never the original cache.
    count = 0
    read = blinkfix.read_linear_tiff
    def observed(path):
        nonlocal count
        count += 1
        return read(path)
    monkeypatch.setattr(blinkfix, "read_linear_tiff", observed)
    engine.override("hero", "Exposure2012", -.25)
    proof = engine.adjustment_proof("hero", "Exposure2012", -.5)
    engine.override("hero", "Exposure2012", -.5)
    assert count == 1
    darker = get("render?which=after")
    assert proof == darker
    assert red(old) < red(darker) < red(patched)
    assert get("render?which=before") == before
    engine.clear_preview_cache(linear_only=True)
    assert engine._rerender("hero") and count == 2
    assert red(get("preview?tier=full")) > red(old)
    tif.rename(data_root / "holding.tif")
    assert client.get("/frames/hero/preview?tier=full", headers=AUTH).status_code == 404
    assert client.get("/frames/hero/render?which=after", headers=AUTH).status_code == 404
    assert client.get("/frames/hero/preview", headers=AUTH).status_code == 404
    assert proof_sheet(engine, "sht")["frames"][0]["blocked"] == "Repair unavailable"
    assert not deliver()["files"]
    engine.undo_blink_patch("blk_A")
    assert engine.prediction("hero")["sliders"][0]["value"] == -.5
    assert red(get("render?which=after")) < red(old)
    assert get("render?which=before") == before
    assert engine.get_frame("hero")["eyes"] == "closed"


def test_first_blink_tracks_across_an_immediate_crossing():
    # The two people pass each other before there is any history to predict from.
    # The closest face in frame 1 is the wrong source even though both eyes are open.
    from aos_engine.faces import BlinkSources
    burst = []
    for t, xs in enumerate(((.2, .3), (.23, .27), (.16, .34), (.09, .41))):
        burst.append(dict(id=str(t), filename=f"{t}.jpg", group_id="pair",
                          captured_at=f"2026-01-01T00:00:00.{t*2}",
                          eyes="open" if t else "closed",
                          faces=[_face(i, [x, .25, .1, .15], .1 if i+t == 0 else .9, sharp=10-t)
                                 for i, x in enumerate(xs)]))
    ordered = link_faces(list(reversed(burst)))
    assign_open_eye_alternates(ordered)
    hero = ordered[0]
    key = hero["blink_faces"][0]["person_key"]
    choices = BlinkSources(ordered, {key}).choices(hero, key)
    assert hero["blink_faces"][0]["donor_frame_id"] == "1"
    assert [entry["box"][0] for entry in choices] == [.27, .34, .41]
    for t, row in enumerate(ordered):
        assert len({face["person_key"] for face in row["faces"]}) == 2
        row["filename"] = str(3-t)
        row.pop("captured_at")
        row["faces"].reverse()
    link_faces(burst)
    reverse_key = burst[0]["faces"][1]["person_key"]
    assert [face["bbox"][0] for row in burst for face in row["faces"]
            if face["person_key"] == reverse_key] == [.2, .27, .34, .41]


def test_unexplained_jump_cannot_transfer_an_eye_repair():
    group = [dict(id=str(t), filename=str(t), eyes="closed" if t<2 else "open",
                  captured_at=f"2026-01-01T00:00:00.{t*2}",
                  faces=[_face(0, [x, .25, .1, .13], .1 if t<2 else .9)])
             for t, x in enumerate([.23, .25, .36, .35])]
    link_faces(group)
    assign_open_eye_alternates(group)
    assert group[1]["faces"][0]["person_key"] != group[2]["faces"][0]["person_key"]
    assert all(not row["blink_faces"][0]["donor_frame_id"] for row in group[:2])


def test_motion_evidence_does_not_cross_bursts_or_empty_frames():
    def make(t, gid, xs):
        return dict(filename=str(t), group_id=gid, faces=[_face(i, [x,.2,.1,.1], .9) for i,x in enumerate(xs)])

    for tail in ([make(2, "b", [.16, .34])], [make(2, "a", []), make(3, "a", [.16, .34])]):
        group = [make(0, "a", [.2, .3]), make(1, "a", [.23, .27]), *tail]
        link_faces(group)
        keys = [[f["person_key"] for f in row["faces"]] for row in group]
        assert keys[0] == keys[1]
        assert not set(keys[0]) & set(keys[-1])


def test_expression_preview_same_track_review_and_undo(client, data_root, monkeypatch):
    from aos_engine import faces
    from aos_engine.studio_expression import blend
    e=client.app.state.engine
    _seed_pair(e,data_root)
    e.db.execute("UPDATE frames SET eyes='open',preview_only=0,path=preview_path")
    e.db.execute("UPDATE faces SET eye_open=.95")
    def api(action,**kw):
        return client.post("/studio/sht/expression",headers=AUTH,json=dict(action=action,frame="hero",**kw))
    people=api('choices').json()["people"]
    assert len(people)==1 and people[0]["choices"][0]["id"]=="donor"
    assert not e.blink_choices("sht","hero")
    assert api('preview',person="B0007:p1",source="unknown").status_code==409
    base=np.full((320,320,3),.31,dtype=np.float32)
    other=base.copy()
    other[184:190,143:177]=.09
    face=faces_from_boxes(np.zeros_like(base,dtype=np.uint8),[(80,64,160,192)])[0]
    face.extra["eyes_unmeasured"]=False
    face.eye_open_score=.97
    changed=blend(base,other,face,face)[0]
    np.testing.assert_array_equal(changed[:50],base[:50])
    assert changed[187,160,0]<.2
    monkeypatch.setattr(faces,"detect_faces",lambda x:[face])
    monkeypatch.setattr(e,"_linear_for_blink",lambda f:base if f["id"]=="hero" else other)
    original=Path(e.get_frame("hero")["path"]).read_bytes()
    def preview():
        answer=api("preview",person="B0007:p1",source="donor")
        assert answer.is_success,answer.text
        data=answer.json()
        assert data["before"]!=data["after"]
        assert not e.db.query("SELECT * FROM blink_patches")
        return data["token"]
    token=preview()
    assert api("apply",token=token).status_code==409
    e.db.execute("UPDATE faces SET roll=1 WHERE frame_id='hero'")
    assert api("apply",token=token,confirm=True).status_code==409
    token=preview()
    result=api("apply",token=token,confirm=True).json()
    assert result["ok"] and e.get_frame("hero")["blink_patch"]
    assert api("apply",token=token,confirm=True).status_code==409
    assert client.delete("/blink-patches/"+result["patch_id"],headers=AUTH).is_success
    assert not e.get_frame("hero").get("blink_patch")
    assert Path(e.get_frame("hero")["path"]).read_bytes()==original
