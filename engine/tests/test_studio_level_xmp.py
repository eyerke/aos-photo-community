"""Photo-level regression coverage for the Studio to Camera Raw crop boundary."""

import json
from pathlib import Path

import numpy as np
import pytest

from aos_engine import geometry, xmp
from aos_engine.auto_geometry import recipe_with_straighten
from aos_engine.service import Engine, sidecar_geometry


def fields(size, orientation, recipe):
    tags = sidecar_geometry(*size, recipe)
    tags.update(xmp.level_fields(*size, orientation, recipe, tags))
    if orientation != 1:
        tags["Orientation"] = orientation
    return tags


@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
@pytest.mark.parametrize("angle", [-5, -1.94, -0.35, 0.94, 2.85, 7])
def test_camera_raw_sensor_diagonal_reproduces_level_and_round_trips(
    tmp_path, orientation, angle
):
    size = (6024, 4024) if orientation < 5 else (4024, 6024)
    recipe = recipe_with_straighten(None, {"apply": True, "angle": -angle})
    tags = fields(size, orientation, recipe)
    assert tags["CropAngle"] == tags["StraightenAngle"] == angle
    side = tmp_path / "level.xmp"
    side.write_text(xmp.render_xmp(tags, {}, "style", "id"))
    # Independent decoder already tested against Lightroom Classic's crop dimensions.
    raw = {
        k: float(v)
        for k, v in xmp.parse_xmp_sliders(side.read_text()).items()
        if k.startswith("Crop") or k == "StraightenAngle"
    }
    adobe = geometry.recipe_from_lightroom(raw)
    displayed = geometry.portrait_preview_size(*size, adobe, orientation)
    assert displayed == pytest.approx(geometry._straightened_size(*size, angle), abs=2)
    restored = xmp.read_lightroom_sidecar(
        side, source_orientation=orientation, source_size=size
    )
    assert restored["crop_sliders"] == raw
    assert fields(size, orientation, restored["recipe"]) == tags
    pixels = np.random.default_rng(123).random((143, 203, 3), dtype=np.float32)
    np.testing.assert_array_equal(
        geometry.apply_geometry(pixels, restored["recipe"]),
        geometry.apply_geometry(pixels, recipe),
    )


@pytest.mark.parametrize(
    "change",
    [
        {"xmp_level": None},
        {"xmp_level": True},
        {"xmp_level": 2},
        {"constrain": False},
        {"flip_h": True},
        {"flip_v": True},
        {"rotation": 90},
        {"aspect": "4:5"},
        {"crop": {"left": 0.02}},
        {"spots": [{"x": 0.3, "y": 0.6}]},
    ],
)
def test_never_reinterpret_old_or_custom_geometry(change):
    current = recipe_with_straighten(None, {"apply": True, "angle": 1.23})
    recipe = geometry.normalize_recipe({**current, **change})
    assert fields((6000, 4000), 1, recipe) == sidecar_geometry(6000, 4000, recipe)


def test_invalid_dimensions_reflections_and_crossed_edges():
    for w, h, o, a in [
        (1, 3, 1, 1),
        (6000, 4000, 5, 1),
        (6000, 4000, 1, -45),
        (6000, 4000, 1, 0),
        (6000, 4000, 1, float("nan")),
    ]:
        assert not geometry.level_diagonal(w, h, o, a)


@pytest.mark.parametrize(
    "field, value",
    [
        ("crs:CropLeft", "0.12"),
        ("crs:CropAngle", "-2"),
        ("crs:StraightenAngle", "-2"),
        ("crs:HasCrop", "False"),
        ("aos:StudioLevelV1", "0x-1@8"),
        ("tiff:Orientation", "6"),
    ],
)
def test_external_changes_always_win(tmp_path, field, value):
    size = (5320, 7968)
    recipe = recipe_with_straighten(None, {"apply": True, "angle": 1.15})
    text = xmp.render_xmp(fields(size, 8, recipe), {}, "style", "id")
    side = tmp_path / "level.xmp"
    side.write_text(text)
    assert (
        "xmp_level"
        not in xmp.read_lightroom_sidecar(side, source_orientation=1)["recipe"]
    )
    assert (
        "xmp_level"
        not in xmp.read_lightroom_sidecar(side, source_size=size[::-1])["recipe"]
    )
    from xml.etree import ElementTree as ET

    root = ET.fromstring(text)
    xmp._description(root).set(xmp._q(*field.split(":")), value)
    side.write_text(xmp._serialize(root))
    assert "xmp_level" not in xmp.read_lightroom_sidecar(side)["recipe"]
    with pytest.raises(ValueError):
        xmp.clear_staged_level(side.read_text())


def test_camera_raw_stage_retry_reset_sync_and_conflict(tmp_path, data_root):
    raw = tmp_path / "IMG.ARW"
    raw.write_bytes(b"untouched")
    engine = Engine(data_root)
    engine.db.execute(
        "INSERT INTO shoots (id,name,path,status,frame_count,created_at) VALUES ('s','test',?,'edited',1,'2026-12-30')",
        (str(tmp_path),),
    )
    engine.db.execute(
        """INSERT INTO frames (id,shoot_id,filename,path,width,height,orientation,preview_only)
           VALUES ('f','s','IMG.ARW',?,6024,4024,1,1)""",
        (str(raw),),
    )
    recipe = engine._recipe_for_edit(
        engine.get_frame("f"), {"apply": True, "angle": -1.94, "lightroom_angle": True}
    )
    engine.db.execute(
        """INSERT INTO predictions (frame_id,shoot_id,prediction_id,model_version,sliders_json,crop_json,created_at)
           VALUES ('f','s','id','test',?,?,'2026-12-30')""",
        (json.dumps([{"name": "Exposure2012", "value": 0.5}]), json.dumps(recipe)),
    )

    def stage():
        result = engine.write_xmp("s", preserve_recipe=True)
        assert result["files_updated"] == 1, result
        return Path(result["files"][0])

    before = engine.write_xmp("s", delivery_frame=engine.get_frame("f"))["text"]
    assert "StudioLevelV1" in before
    staged = stage()
    assert stage().read_text() == before
    external = raw.with_suffix(".xmp")
    assert not external.exists()
    engine.set_geometry("f", {"angle": 0})
    cleared = stage().read_text()
    assert "StudioLevelV1" not in cleared and "crs:Crop" not in cleared
    engine.set_geometry("f", {"angle": 1.94})
    assert "StudioLevelV1" in stage().read_text()
    foreign = xmp.apply_develop(before, {"CropLeft": 0.2})
    assert "StudioLevelV1" not in foreign
    staged.write_text(foreign)
    assert engine.write_xmp("s")["failures"]
    assert staged.read_text() == foreign
    external.write_text(before)
    assert engine.xmp_sync("s", "read")["count"] == 1
    assert engine.prediction("f")["crop"]["xmp_level"] == 1
    assert engine.write_xmp("s", beside=True)["failures"]
    assert external.read_text() == before and raw.read_bytes() == b"untouched"
