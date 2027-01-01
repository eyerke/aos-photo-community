"""Position and evidence checks without a dependency on a particular Vision release."""

from types import SimpleNamespace

import numpy as np
import pytest
from aos_engine import studio_sight as sight
from PIL import Image


def people(monkeypatch):
    rgb = np.full((320, 480, 3), 120, dtype=np.uint8)
    rgb[:92] = (55, 110, 227)
    rgb[95:205, 36:150] = 28
    rgb[95:205, 300:428] = 192
    rgb[205:, 24:190] = 232
    rgb[205:, 292:438] = 25
    matte = np.zeros((320, 480), np.float32)
    matte[92:, 24:190] = 1
    matte[92:, 292:438] = 1
    boxes = [
        SimpleNamespace(bbox=(0.65, 0.32, 0.21, 0.29)),
        SimpleNamespace(bbox=(0.09, 0.32, 0.19, 0.3)),
    ]
    for f in boxes:
        x, y, w, h = f.bbox
        f.landmarks = np.zeros((478, 3))
        for ix, ox in ((sight.faces.LEFT_EYE, 0.3), (sight.faces.RIGHT_EYE, 0.7)):
            f.landmarks[list(ix), :2] = [(x + ox * w) * 480, (y + 0.3 * h) * 320]
    monkeypatch.setattr(sight.faces, "detect_faces", lambda _: boxes)
    monkeypatch.setattr(sight.portrait_regions, "person_matte", lambda _: matte)
    monkeypatch.setattr(sight, "_scene", lambda _: {"sky", "wedding_dress", "suit"})
    return Image.fromarray(rgb)


def test_comparing_the_same_locations_does_not_reclassify_or_sort_people_by_brightness(
    monkeypatch,
):
    photo = people(monkeypatch)
    data = sight.report(photo, thumbnails=True)
    rows = {i["label"]: i for i in data["areas"]}
    assert rows["Face 1"]["area"]["right"] < rows["Face 2"]["area"]["left"]
    assert rows["Cheek 1"]["current"]["medianLight"] == 28
    assert rows["Cheek 2"]["current"]["medianLight"] == 192
    assert rows["Light fabric"]["current"]["medianLight"] == 232
    assert rows["Dark fabric"]["current"]["medianLight"] == 25
    assert rows["Sky"]["area"]["bottom"] < 0.35
    assert all(r["image"] and r["current"]["pixels"] > 0 for r in data["areas"])
    monkeypatch.setattr(
        sight, "locate", lambda *_: pytest.fail("Trial ran the detector again")
    )
    sight.track(data, photo, Image.new("RGB", photo.size, "black"), "trial")
    assert rows["Face 2"]["trial"]["meter"]["RGB"] == [100, 0]
    assert rows["Face 1"]["current"]["medianLight"] == 28
    with pytest.raises(ValueError):
        sight.track(data, photo, Image.new("RGB", (210, 300)), "trial")


def test_weak_evidence_does_not_turn_into_a_person_or_a_garment(monkeypatch):
    photo = people(monkeypatch)
    monkeypatch.setattr(sight, "_scene", lambda _: set())
    assert {x["kind"] for x in sight.locate(photo)["areas"]} == {
        "face",
        "cheek",
        "background",
    }
    monkeypatch.setattr(
        sight.portrait_regions, "person_matte", lambda r: np.zeros(r.shape[:2])
    )
    assert sight.locate(photo)["areas"] == []
    monkeypatch.setattr(
        sight.portrait_regions, "person_matte", lambda r: np.full(r.shape[:2], np.nan)
    )
    monkeypatch.setattr(sight.faces, "detect_faces", lambda _: None)
    data = sight.locate(photo)
    assert not data["areas"] and set(data["unavailable"]) == {
        "scene",
        "faces",
        "people",
    }


def test_fallback_and_positional_uncertainty(monkeypatch):
    photo = people(monkeypatch)

    def missing(*_):
        raise RuntimeError("No Vision")

    monkeypatch.setattr(sight.portrait_regions, "person_matte", missing)
    monkeypatch.setattr(
        sight.faces,
        "detect_faces",
        lambda _: [
            SimpleNamespace(bbox=(0.09, 0.32, 0.19, 0.30), yaw=50),
            SimpleNamespace(bbox=(0.6, 0.3, 0.001, 0.001)),
            SimpleNamespace(bbox=(np.nan, 0.3, 0.10, 0.12)),
        ],
    )
    data = sight.locate(photo)
    assert [r["kind"] for r in data["areas"]] == ["face"]
    assert set(data["unavailable"]) == {"scene", "people"}


def test_no_center_fallback_or_sky_from_a_tag_alone():
    rgb = np.full((224, 224, 3), (40, 30, 20), dtype=np.uint8)
    assert not sight._candidates(
        rgb, [], np.zeros((224, 224)), {"sky", "suit", "wedding_dress"}
    )


def test_weak_clothing_scores_need_both_scene_and_clothing_support():
    scores = {"wedding_dress": 0.31, "clothing": 0.77, "wedding": 0.64}
    assert "wedding_dress" in sight._scene_tags(scores)
    for key in scores:
        assert "wedding_dress" not in sight._scene_tags({**scores, key: 0.1})


def test_missing_eye_landmarks_keep_face_suggestions_without_guessing_skin(monkeypatch):
    photo = people(monkeypatch)
    boxes = sight.faces.detect_faces(None)
    boxes[0].extra = {"eyes_unmeasured": True}
    boxes[1].landmarks[:] = 0
    labels = [r["kind"] for r in sight.locate(photo)["areas"]]
    assert labels.count("face") == 2 and "cheek" not in labels


def test_blue_sky_beats_a_brighter_pale_wall_and_excludes_unconnected_windows():
    rgb = np.zeros((360, 440, 3), dtype=np.uint8)
    rgb[:120, :230] = 241
    rgb[:120, 260:] = (40, 100, 199)
    matte = np.zeros((360, 440))
    result = sight._candidates(rgb, [], matte, {"sky", "blue_sky"})
    assert result[0]["area"]["left"] > 0.57
    rgb[:40] = 0
    assert sight._candidates(rgb, [], matte, {"sky", "blue_sky"}) == []


def test_inverted_detection_is_not_suggested_as_a_face(monkeypatch):
    photo = people(monkeypatch)
    a, b = sight.faces.detect_faces(None)
    a.roll = 150
    b.roll = 5
    assert [
        r["label"] for r in sight.locate(photo)["areas"] if r["kind"] == "face"
    ] == ["Face"]


def test_warm_garment_needs_room_below_the_face(monkeypatch):
    image = people(monkeypatch)
    rgb = np.array(image)
    rgb[205:, 24:190] = (218, 185, 97)
    boxes = sight.faces.detect_faces(None)
    boxes[1].bbox = (0.09, 0.30, 0.19, 0.24)
    found = sight.locate(Image.fromarray(rgb))["areas"]
    assert next(item["area"]["top"] for item in found if item["kind"] == "light") > 0.68
