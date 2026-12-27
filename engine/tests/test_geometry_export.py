"""Crop, heal, export names, and Lightroom sidecar round-trip."""

import json
from pathlib import Path

import numpy as np
from PIL import Image

from aos_engine.export_presets import apply_watermark, export_stem, limit_long_edge
from aos_engine.geometry import apply_geometry, crop_box, is_identity, normalize_recipe
from aos_engine.service import Engine
from aos_engine.xmp import read_lightroom_sidecar, render_xmp

SIDECAR = """<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
 xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" xmlns:xmp="http://ns.adobe.com/xap/1.0/"
 xmlns:xmpDM="http://ns.adobe.com/xmp/1.0/DynamicMedia/" xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/"
 xmlns:tiff="http://ns.adobe.com/tiff/1.0/">
 <rdf:RDF>
  <rdf:Description
   crs:Exposure2012="+0.40"
   crs:Contrast2012="+12"
   crs:Highlights2012="-20"
   crs:Shadows2012="+15"
   crs:Whites2012="+4"
   crs:Blacks2012="-6"
   crs:Temperature="5400"
   crs:Tint="+3"
   crs:Vibrance="+8"
   crs:Saturation="0"
   crs:CropAngle="+2.50"
   crs:CropLeft="0.100000"
   crs:CropTop="0.050000"
   crs:CropRight="0.900000"
   crs:CropBottom="0.950000"
   crs:HasCrop="True"
   xmp:Rating="4"
   xmp:Label="Green"
   photoshop:Urgency="1"/>
 </rdf:RDF>
</x:xmpmeta>
"""


def test_aspect_and_portrait_swap():
    wide = np.zeros((90, 160, 3), dtype=np.float32)
    square = apply_geometry(wide, {"aspect": "1:1", "user": True})
    assert square.shape[0] == square.shape[1]
    tall = apply_geometry(wide, {"aspect": "16:9", "portrait": True, "user": True})
    assert tall.shape[0] > tall.shape[1]
    box = crop_box(160, 90, {"aspect": "1:1"})
    assert box[2] - box[0] == box[3] - box[1]


def test_straighten_rotation_and_flip_change_the_frame():
    image = np.zeros((40, 80, 3), dtype=np.float32)
    image[:, :10, 0] = 1
    turned = apply_geometry(image, {"rotation": 90, "user": True})
    assert turned.shape[0] == 80 and turned.shape[1] == 40
    flipped = apply_geometry(image, {"flip_h": True, "user": True})
    assert flipped[0, -1, 0] > 0.9
    tilted = apply_geometry(image, {"angle": 10, "user": True})
    assert tilted.shape != image.shape
    assert is_identity(normalize_recipe(None))


def test_heal_lands_on_the_cropped_preview():
    image = np.full((80, 160, 3), 0.1, dtype=np.float32)
    image[:, 40:48] = 1
    healed = apply_geometry(
        image,
        {
            "aspect": "free",
            "crop": {"left": 0, "top": 0, "right": 0.5, "bottom": 1},
            "spots": [{"id": "s", "x": 0.5, "y": 0.5, "r": 0.12, "feather": 0.8, "sx": 0.1, "sy": 0.5}],
            "user": True,
        },
    )
    assert healed.shape[1] == 80
    assert float(healed[40, 40].mean()) < 0.5


def test_heal_pulls_a_clean_patch_over_a_spot():
    image = np.full((80, 80, 3), 0.2, dtype=np.float32)
    image[36:44, 36:44] = 1
    healed = apply_geometry(
        image,
        {"spots": [{"id": "s1", "x": 0.5, "y": 0.5, "r": 0.08, "feather": 0.6, "sx": 0.15, "sy": 0.15}], "user": True},
    )
    assert float(healed[40, 40].mean()) < 0.5


def test_naming_template_and_watermark():
    assert export_stem("{shoot}_{seq4}", original="IMG_0001.ARW", shoot="Afternoon", seq=3, date="20261024") == "Afternoon_0003"
    assert export_stem("{date}_{shoot}_{seq3}", original="a.ARW", shoot="Day", seq=12, date="20261024") == "20261024_Day_012"
    stamped = export_stem("{original}", original="IMG_0001.ARW", shoot="Day", seq=1, date="20261024", prefix="proof")
    assert stamped.startswith("proof_")
    image = np.zeros((64, 64, 3), dtype=np.float32)
    marked = apply_watermark(image, {"text": "Proof", "anchor": "center", "opacity": 80, "scale": 20})
    assert float(marked.mean()) > float(image.mean())
    smaller = limit_long_edge(np.zeros((100, 400, 3), dtype=np.float32), 100)
    assert max(smaller.shape[:2]) == 100


def test_sidecar_read_and_sync_round_trip(data_root, tmp_path: Path):
    raw = tmp_path / "IMG_0001.ARW"
    raw.write_bytes(b"raw")
    (tmp_path / "IMG_0001.xmp").write_text(SIDECAR, encoding="utf-8")
    parsed = read_lightroom_sidecar(tmp_path / "IMG_0001.xmp")
    assert parsed is not None
    assert parsed["sliders"]["Exposure2012"] == 0.4
    assert parsed["rating"] == 4
    assert parsed["label"] == "Green"
    assert parsed["pick"] == 1
    assert parsed["recipe"]["aspect"] == "free"
    assert abs(parsed["recipe"]["angle"] - 2.5) < 1e-6

    engine = Engine(data_root)
    engine.db.execute(
        "INSERT INTO shoots (id, name, path, status, frame_count, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("sht_x", "Day", str(tmp_path), "edited", 1, "2026-10-24T00:00:00+00:00"),
    )
    engine.db.execute(
        """INSERT INTO frames (id, shoot_id, filename, path, width, height, rating, preview_only, sort_index)
           VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0)""",
        ("frm_x", "sht_x", "IMG_0001.ARW", str(raw), 800, 600, None),
    )
    sliders = [
        {"name": "Exposure2012", "predicted": 0.1, "value": 0.1, "band_lo": -5, "band_hi": 5, "anchor": 0.1, "source": "preset", "locked": False, "clamped": False},
        {"name": "Temperature", "predicted": 5200, "value": 5200, "band_lo": 2000, "band_hi": 50000, "anchor": 5200, "source": "preset", "locked": False, "clamped": False},
    ]
    engine.db.execute(
        """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        ("frm_x", "sht_x", "prd_x", "test-brain", json.dumps(sliders), "2026-10-24T00:00:00+00:00"),
    )
    read = engine.xmp_sync("sht_x", "read")
    assert read["count"] == 1
    frame = engine.get_frame("frm_x")
    assert frame["rating"] == 4
    assert frame["label"] == "Green"
    assert frame["pick"] == 1
    pred = engine.prediction("frm_x")
    exposure = next(row for row in pred["sliders"] if row["name"] == "Exposure2012")
    assert exposure["value"] == 0.4
    assert exposure["source"] == "xmp"
    assert pred["crop"]["aspect"] == "free"

    engine.set_geometry("frm_x", {"aspect": "1:1", "angle": -3, "rotation": 90})
    saved = engine.prediction("frm_x")
    assert saved["crop"]["aspect"] == "1:1"
    assert saved["crop"]["rotation"] == 90
    written = engine.xmp_sync("sht_x", "write")
    assert written["files_updated"] == 1
    text = Path(written["files"][0]).read_text(encoding="utf-8")
    again = read_lightroom_sidecar(Path(written["files"][0]))
    assert again is not None
    assert abs(again["recipe"]["angle"] + 3) < 1e-6
    assert "xmp:Rating" in text
    assert "constrain" not in saved["crop"]  # existing imported crop
    engine.set_geometry("frm_x", {"aspect": "original", "crop": None, "angle": 2})
    assert engine.prediction("frm_x")["crop"]["constrain"]
    engine.set_geometry("frm_x", {"angle": 0})
    assert "constrain" not in engine.prediction("frm_x")["crop"]
    assert render_xmp({}, {"rating": 2, "label": "Blue", "pick": 1}, "preset", "prd").count("xmp:Rating") == 1


def test_watermark_png(tmp_path: Path):
    logo = tmp_path / "mark.png"
    Image.new("RGBA", (8, 8), (255, 0, 0, 255)).save(logo)
    image = np.zeros((40, 40, 3), dtype=np.float32)
    marked = apply_watermark(image, {"png": str(logo), "anchor": "nw", "opacity": 100, "scale": 40})
    assert float(marked[2, 2, 0]) > 0.5


def test_new_straightening_trims_fill_and_preserves_center_and_sidecar():
    from aos_engine.geometry import apply_geometry_pair, crop_fractions
    from aos_engine.auto_geometry import recipe_with_straighten

    for w, h in [(319, 201), (200, 320), (204, 204), (621, 107)]:
        image = np.full((h, w, 3), .75, dtype=np.float32)
        for angle in (-45, -7, -.05, 1.77, 7, 45):
            recipe = recipe_with_straighten(None, {"apply": True, "angle": angle})
            for rotation in (0, 90):
                recipe["rotation"] = rotation
                photo, layer = apply_geometry_pair(image, image / 2, recipe)
                assert np.allclose(photo, .75) and np.allclose(layer, .375)
                ow, oh = (h, w) if rotation else (w, h)
                ch, cw = photo.shape[:2]
                assert abs(ch / oh - cw / ow) <= 2/min(ow, oh)
                edges = crop_fractions(w, h, recipe)
                assert abs(edges["CropLeft"] + edges["CropRight"] - 1) < 1e-6
                assert abs(edges["CropTop"] + edges["CropBottom"] - 1) < 1e-6
                assert round((edges["CropRight"] - edges["CropLeft"]) * ow) == cw
                assert round((edges["CropBottom"] - edges["CropTop"]) * oh) == ch
                assert edges["CropAngle"] == angle


def test_new_auto_edits_are_constrained_without_reframing_old_work(data_root):
    from aos_engine.auto_geometry import recipe_with_straighten

    engine = Engine(data_root)
    frame = {"id": "unseen"}
    measured = {"apply": True, "angle": 1.77}
    recipe = engine._recipe_for_edit(frame, measured)
    assert recipe["constrain"] and not recipe["user"]
    assert "constrain" not in engine._recipe_for_edit(frame, {"apply": False})
    assert "constrain" not in normalize_recipe({**recipe, "angle": 0})
    old = {"angle": 1.77, "user": False}
    assert "constrain" not in normalize_recipe(old)
    for prior in ({"aspect": "free", "crop": {"left": .23}}, {"spots": [{"x": .7, "y": .2}]}):
        updated = recipe_with_straighten(prior, measured)
        assert "constrain" not in updated
        assert updated["crop"] == normalize_recipe(prior)["crop"]
        assert updated["spots"] == normalize_recipe(prior)["spots"]
