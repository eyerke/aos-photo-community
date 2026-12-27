"""Wedding and portrait regression cases. No external photos required."""
import shutil
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from aos_engine.cull import link_exact_jpegs, mark_duplicates, pick_groups
from aos_engine.faces import assign_open_eye_alternates, pose_close
from aos_engine.pipeline import apply_develop
from aos_engine.raw_decode import decode_metadata, render_full
from aos_engine.service import Engine, _detect_for_blink


def person(key, score):
    return {"main": True, "person_key": key, "eye_open_score": score, "eye_sharpness": 50}


def test_alternate_keeps_both_members_of_couple():
    hero = dict(id="hero", eyes="closed", faces=[person("a", .1), person("b", .9)])
    missing = dict(id="missing", rank_score=9, faces=[person("a", .95)])
    right = dict(id="right", rank_score=1, faces=[person("a", .9), person("b", .9)])
    rejected = dict(right, id="skip", locked_manual=True, pick=-1, rank_score=12)
    assign_open_eye_alternates([hero, missing, rejected, right])
    assert hero["open_eye_alternate_id"] == "right"
    assert right["open_eye_alternate_id"] is None
    assert not pose_close(hero, missing, "b")


def test_alternating_blinks_are_not_duplicates(tmp_path):
    path = tmp_path / "couple.jpg"
    Image.new("RGB", (80, 60), "gray").save(path)
    frames = [dict(id=str(i), filename=str(i), eyes="closed", preview_path=str(path),
                   faces=[person("a", a), person("b", b)]) for i, (a, b) in enumerate([(.1,.9),(.9,.1)])]
    mark_duplicates(frames)
    assert not any(f["duplicate_of"] for f in frames)


def test_blink_recheck_is_spatial_not_highest_score():
    left = SimpleNamespace(bbox=(.1,.1,.2,.3), eye_open_score=.8)
    right = SimpleNamespace(bbox=(.6,.1,.2,.3), eye_open_score=.99)
    image = np.zeros((100, 100, 3), dtype=np.float32)
    assert _detect_for_blink(image, left.bbox, lambda _: [right,left]) is left
    assert _detect_for_blink(image, left.bbox, lambda _: [right]) is None
    assert _detect_for_blink(image, left.bbox, lambda _: [left,left]) is None


@pytest.mark.parametrize("eyes", ["closed","partial"])
def test_unique_vows_remain_available_for_review(eyes):
    frame = {"filename": "vows.jpg", "eyes": eyes, "faces": [person("a", .1)]}
    assign_open_eye_alternates([frame])
    pick_groups([frame], 1)
    assert frame["pick"] == 1 and frame["rating"] < 5
    assert frame["label"] == "Yellow" and "AllBlink" not in frame["reasons"]


def test_rendered_portrait_round_trip_and_raw_pairing(tmp_path):
    folder = tmp_path / "samples"
    folder.mkdir()
    image = Image.new("RGB", (80, 50), (142, 99, 87))
    exif = Image.Exif()
    exif[274] = 6
    photo = folder / "wedding.jpeg"
    image.save(photo, exif=exif)
    before = photo.read_bytes()
    info = decode_metadata(photo)
    assert (info.width,info.height,info.bit_depth) == (50,80,8)
    result = apply_develop(render_full(photo), {}, camera="JPEG")
    assert result.shape == (80,50,3)
    np.testing.assert_allclose(result[0,0] * 255, np.asarray(Image.open(photo))[0,0], atol=.01)
    engine = Engine(tmp_path / "data")
    assert engine._frame_files(folder) == [photo]
    raw = folder / "wedding.ARW"
    raw.touch()
    assert engine._frame_files(folder) == [photo]
    assert engine.inspect_folder(str(folder))["unavailable"] == 1
    raw.unlink()
    sample = Path(__file__).resolve().parents[2] / "tests/fixtures/raws/sample-shoot/a7iii-dsc0009.ARW"
    shutil.copyfile(sample, raw)
    assert engine._frame_files(folder) == [raw]
    assert engine.inspect_folder(str(folder))["excluded_jpegs"] == 1
    assert photo.read_bytes() == before


def test_no_metadata_only_identical_files_link(tmp_path):
    rows = []
    for i, payload in enumerate((b"1234",b"5678",b"1234")):
        path = tmp_path / f"{i}.jpg"
        path.write_bytes(payload)
        rows.append(dict(path=str(path), file_size=4, group_id=str(i), scene_id=str(i)))
    link_exact_jpegs(rows)
    assert [row["group_id"] for row in rows] == ["0","1","0"]


def test_fill_respects_partner_and_preserves_endpoints():
    from aos_engine.pipeline import portrait_light
    image = np.full((100, 200, 3), .04, dtype=np.float32)
    image[:, 100:] = .85
    left = dict(main=True, bbox=[0, 0, .5, 1])
    right = dict(main=True, bbox=[.5, 0, .5, 1])
    original = {"Exposure2012": 0}
    fill = portrait_light(image, [left], original)
    assert 0 < fill["Exposure2012"] <= 1.26
    assert fill["Highlights2012"] < 0 < fill["Shadows2012"]
    assert portrait_light(image, [left, right], original) == original
    assert portrait_light(image, [dict(left, main=False)], original) == original
    image[:, :100] = .003
    fill = portrait_light(image, [left, right], original)
    assert 0 < fill["Blacks2012"] <= 28
    image[:, :10] = 0
    result = apply_develop(image, fill, camera="JPEG")
    assert result[:, :10].max() == 0
    assert result[:, 20:80].mean() > apply_develop(image, {}, camera="JPEG")[:, 20:80].mean()


def test_backlit_subject_lifts_clothing_without_flattening_silhouettes():
    from aos_engine.pipeline import portrait_light
    image = np.full((100, 200, 3), .10, dtype=np.float32)
    image[:, :65] = .009
    image[:, 110:] = .32
    face = dict(main=True, bbox=[.6, 0, .4, 1])
    fill = portrait_light(image, [face], {})
    assert fill["Shadows2012"] > 30 and fill["Highlights2012"] < 0
    assert "Exposure2012" not in fill
    image[:, :110] = .001
    assert "Shadows2012" not in portrait_light(image, [face], {})


def test_preset_preview_respects_jpeg_tone_curve(tmp_path, monkeypatch):
    from io import BytesIO
    from fastapi.testclient import TestClient
    from aos_engine.api import create_app
    from aos_engine.pipeline import srgb_to_linear

    app = create_app(tmp_path)
    engine = app.state.engine
    monkeypatch.setattr(engine, "get_frame", lambda _: {"path": "dress.jpg", "camera": "ILCE-7M3"})
    monkeypatch.setattr(engine, "_linear", lambda _: srgb_to_linear(np.full((80, 100, 3), .72, np.float32)))
    preset = {"base_preset": {"Exposure2012": 0}}
    monkeypatch.setattr(engine.presets, "get", lambda _: preset)
    with TestClient(app) as client:
        response = client.get("/frames/demo/looks/natural", headers={"Authorization": f"Bearer {app.state.token}"})
    assert response.status_code == 200
    assert abs(np.asarray(Image.open(BytesIO(response.content))).mean() - .72 * 255) < 2
    assert preset["base_preset"] == {"Exposure2012": 0}


@pytest.mark.parametrize("camera", ["ILCE-7M3", None])
def test_delivery_matches_develop_for_camera_jpegs(tmp_path, camera):
    from aos_photo.export_presets import _render_developed
    source = tmp_path / "portrait.JPEG"
    pixels = np.linspace(0, 255, 256, dtype=np.uint8)
    Image.fromarray(np.tile(pixels, (80, 1))).convert("RGB").save(source, quality=98)
    settings = {"Exposure2012": .18, "Highlights2012": -24, "Shadows2012": 21,
                "Whites2012": -8, "Contrast2012": 12}
    frame = dict(id="one", shoot_id="test", path=str(source), camera=camera)
    engine = Engine(tmp_path / "data")
    engine.prediction = lambda _: {"sliders": [{"name": k, "value": v} for k, v in settings.items()]}
    expected = apply_develop(render_full(source), settings, camera="JPEG")
    np.testing.assert_allclose(_render_developed(engine, frame), expected, atol=1e-5)


def test_metadata_copy_requires_equal_full_size_pixels(tmp_path):
    original = Image.new("RGB", (320, 240), "gray")
    preview = tmp_path / "same-preview.jpg"
    original.save(preview)
    frames = []
    for index in range(3):
        path = tmp_path / f"image-{index}.jpg"
        exif = Image.Exif()
        exif[315] = "Artist" * (index + 1)
        image = original.copy()
        if index == 2:
            image.putpixel((90, 120), (255, 0, 0))
        image.save(path, exif=exif, quality=98)
        frames.append(dict(path=str(path), file_size=path.stat().st_size, preview_path=str(preview),
                           group_id=str(index), scene_id=str(index)))
    assert frames[0]["file_size"] != frames[1]["file_size"]
    link_exact_jpegs(frames)
    assert [f["group_id"] for f in frames] == ["0", "0", "2"]


def test_smile_change_is_an_alternate_not_a_duplicate(tmp_path):
    frames = []
    for i in range(3):
        image = np.full((500, 500), 122, dtype=np.uint8)
        if i == 1:
            image[267:275, 230:270] = 220
        path = tmp_path / f"{i}.png"
        Image.fromarray(image).save(path)
        face = dict(person("bride", .82), bbox=(.42, .4, .16, .2))
        frames.append(dict(filename=path.name, preview_path=str(path), eyes="open", faces=[face]))
    mark_duplicates(frames)
    assert [f["duplicate_of"] for f in frames] == [None, None, "0.png"]


def test_backlit_portrait_fill_balances_highlights():
    from aos_engine.pipeline import portrait_light
    img = np.full((200, 200, 3), .08, dtype=np.float32)
    face = dict(main=True, bbox=(.2, .2, .4, .6))
    even = portrait_light(img, [face], {})
    img[:, 145:] = .80
    backlit = portrait_light(img, [face], {})
    assert even["Exposure2012"] < backlit["Exposure2012"] <= 1.26
    assert backlit["Highlights2012"] < even["Highlights2012"]
    assert portrait_light(img, [], {}) == {}


@pytest.mark.parametrize("sharp_faces", [[person(None, .9)], [person(None, .9), person(None, .1)]])
def test_preserve_open_group_when_sharp_frame_loses_a_partner(sharp_faces):
    sharp = dict(id="a", filename="a.jpg", group_id="G", eyes="open", faces=sharp_faces)
    soft = dict(id="b", filename="b.jpg", group_id="G", blur=True, eyes="open",
                faces=[person(None, .9), person(None, .9)])
    pick_groups([sharp, soft], 2)
    assert soft["pick"] == 1 and soft["label"] == "Yellow"


def test_manual_reject_is_never_described_as_a_keeper():
    frame = dict(id="a", filename="a.jpg", locked_manual=True, pick=-1)
    pick_groups([frame])
    assert frame["pick"] == -1 and "rejection" in frame["reasons"][0]


@pytest.mark.parametrize("score,unknown", [(None, False), (-1, False), ("bad", False),
                                          (float("nan"), False), (0, True), (.95, True)])
def test_missing_measurement_never_creates_a_blink_or_donor(score, unknown):
    uncertain = dict(id="uncertain", eyes="cant_tell", rank_score=8,
                     faces=[dict(person("a", score), eyes_unmeasured=unknown)])
    hero = dict(id="hero", eyes="closed", faces=[person("a", .1)])
    donor = dict(id="safe", eyes="open", faces=[person("a", .8)])
    for row in [uncertain, hero, donor]:
        row["captured_at"] = "2026-01-01T12:00:00"
        row["faces"][0]["bbox"] = [.2,.2,.2,.2]
    assign_open_eye_alternates([uncertain, hero, donor])
    assert uncertain["share_main_closed"] == 0
    assert not uncertain["blink_faces"] and not uncertain["open_eye_alternate_id"]
    assert hero["open_eye_alternate_id"] == hero["blink_faces"][0]["donor_frame_id"] == "safe"


def test_repeated_person_link_cannot_replace_a_group_portrait():
    heroes = [dict(id=str(i), eyes="closed", faces=[person("a", 0)]) for i in range(2)]
    ambiguous = dict(id="ambiguous", rank_score=10, faces=[person("a", .95), person("a", .9)])
    good = dict(id="good", faces=[person("a", .8)])
    for row in [*heroes, ambiguous, good]:
        row["captured_at"] = "2026-01-01T12:00:00"
        for face in row["faces"]:
            face["bbox"] = [.2,.2,.2,.2]
    assign_open_eye_alternates([*heroes, ambiguous, good])
    for hero in heroes:
        assert hero["open_eye_alternate_id"] == hero["blink_faces"][0]["donor_frame_id"] == "good"
