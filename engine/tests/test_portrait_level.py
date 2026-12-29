import cv2
import numpy as np
import pytest

from aos_engine.auto_geometry import detect_straighten, horizon_evidence, recipe_with_straighten
from aos_engine.geometry import apply_geometry, recipe_from_lightroom
from aos_engine.personal_develop import protect_bright
from aos_engine.service import sidecar_geometry


def beach(angle, height=540, width=360):
    y, x = np.indices((height, width))
    horizon = .3*height + np.tan(np.radians(angle))*(x-width/2)
    sky = np.array([241, 236, 226])
    sea = np.array([195, 208, 211])
    image = np.where((y > horizon)[..., None], sea, sky)
    image[y > horizon+20] += (np.sin((y+x*.18)/2)[y > horizon+20]*18).astype(int)[:, None]
    image[height//5:, width*2//5:width*3//5] = 50
    return cv2.GaussianBlur(image.astype(np.uint8), (7, 7), 1.5)


@pytest.mark.parametrize("angle", [-4., -.7, .9, 3.5])
@pytest.mark.parametrize("size", [(540, 360), (360, 540)])
def test_auto_level_preserves_correct_direction_through_xmp(angle, size):
    image = beach(angle, *size)
    measured = detect_straighten(image)
    assert measured["apply"] and measured["horizon"]
    assert measured["tilt"] == pytest.approx(angle, abs=.15)
    for prior in (None, {"angle": -1, "lightroom_angle": True}):
        recipe = recipe_with_straighten(prior, measured)
        tags = sidecar_geometry(size[1], size[0], recipe)
        assert tags["CropAngle"] == tags["StraightenAngle"]
        assert tags["CropAngle"] == pytest.approx(angle, abs=.15)
        for geometry in (recipe, recipe_from_lightroom(tags)):
            upright = apply_geometry(image.astype("f")/255, geometry)
            level = horizon_evidence(np.rint(upright*255).astype(np.uint8))
            assert level and abs(level[0]) < .2


def test_no_leveling_from_a_fragment_or_already_level_water():
    assert not detect_straighten(beach(0))["apply"]
    image = beach(-3)
    image[:, image.shape[1]//3:] = 90
    assert horizon_evidence(image) is None
    assert horizon_evidence(np.zeros_like(image)) is None


def test_bright_sensor_guard_distinguishes_backlit_and_sunlit_faces():
    def estimate(high):
        result = {"sliders": {"Exposure2012": .1}}
        protect_bright(result, -1.5, [-2.1, -2.6], [.02, .23, .36, high], .91)
        return result["sliders"]["Exposure2012"]
    assert estimate(.52) == pytest.approx(.1)
    assert estimate(.8) < -.9


def test_matching_burst_respects_changes_in_face_light():
    from aos_engine.personal_develop import DevelopProfile, TARGETS

    model = object.__new__(DevelopProfile)
    model.camera = np.zeros(6)
    model.x = np.zeros((6, 57))
    model.x[:, 0] = np.arange(6)*15
    model.lighting = np.full((6, 11), .35)
    model.y = np.zeros((6, len(TARGETS)))
    model.y[:, 0] = -.6
    model.y[:, TARGETS.index("Texture")] = -20
    x = model.x[0].copy()
    x[0] += 2
    def run(light):
        pred = dict(angle=.8, sliders={"Exposure2012": .1, "Texture": -10})
        model.session_finish(pred, x, 0, [light]*11)
        return pred
    assert run(.35)["sliders"]["Exposure2012"] < 0
    assert run(.35)["sliders"]["Texture"] < -18
    assert run(.6)["sliders"]["Exposure2012"] == .1
    assert run(.35)["angle"] == 0
    x[47] = .9
    assert run(.35)["angle"] == .8


def test_renamed_finals_skip_grayscale_copies_and_ambiguous_edits(tmp_path, monkeypatch):
    from PIL import Image
    from aos_engine import finished_edits, personal_style, finish_color
    from aos_engine.train import KEY_SLIDERS

    folder = tmp_path / "shoot"
    folder.mkdir()
    (folder / "source.ARW").write_bytes(b"fixture")
    tags = Image.Exif()
    tags[272] = "A"
    tags[34665] = {36867: "2026:01:15 11:00:00"}
    fields = dict.fromkeys(KEY_SLIDERS, 0)
    fields.update(Temperature=5400, RawFileName="source.ARW", Texture=-14)
    attrs = " ".join(f'crs:{k}="{v}"' for k, v in fields.items())
    text = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" '
            + attrs + '/></rdf:RDF>')
    def photo(name, color):
        Image.new("RGB", (80, 80), color).save(folder/name, exif=tags, xmp=text.encode())
    photo("client-1.jpg", "orange")
    photo("client-2.jpg", "gray")
    signals = dict(camera="A", captured_at="2026-01-15T11:00:00")
    monkeypatch.setattr(personal_style, "_features", lambda *args: ([.3], signals, None, None, True))
    monkeypatch.setattr(personal_style, "_develop_sample", lambda packet, *args: "Texture" in packet)
    monkeypatch.setattr(finish_color, "sample", lambda *args: None)
    monkeypatch.setattr(finished_edits, "pack_features", lambda *args: [])
    rows, skipped = finished_edits.build(folder, tmp_path/"previews")
    assert skipped == 0 and len(rows) == 1 and rows[0]["develop"]
    photo("client-3.jpg", "blue")
    assert finished_edits.build(folder, tmp_path/"previews") == ([], 1)


def test_rating_only_sidecar_does_not_block_leveling_or_personal_style(tmp_path):
    from aos_engine.service import has_inbound_develop
    from aos_engine.xmp import read_lightroom_sidecar

    path = tmp_path / "portrait.xmp"
    path.write_text('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                    '<rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="5"/>'
                    '</rdf:RDF>')
    parsed = read_lightroom_sidecar(path, include_detail=True)
    assert parsed["rating"] == 5
    assert not has_inbound_develop({"inbound_json": parsed})
    assert has_inbound_develop({"inbound_json": {**parsed, "recipe": {"user": True}}})
    assert has_inbound_develop({"inbound_json": {"sliders": {"Texture": -12}}})
