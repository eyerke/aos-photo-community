"""XMP orientation describes the original raster. Edits are display relative."""
import json

import numpy as np
from aos_engine.db import DB
from aos_engine.geometry import (apply_geometry, compose_orientation, recipe_from_lightroom,
                                 relative_orientation, tiff_orientation)
from aos_engine.raw_decode import apply_exif_orientation_array
from aos_engine.xmp import read_lightroom_sidecar


def test_absolute_xmp_against_all_eight_camera_orientations():
    original = np.arange(18, dtype=np.float32).reshape(2, 3, 3) / 18
    for camera in range(1, 9):
        display = apply_exif_orientation_array(original, camera)
        for sidecar in range(1, 9):
            delta = relative_orientation(camera, sidecar)
            recipe = recipe_from_lightroom({}, delta)
            np.testing.assert_equal(apply_geometry(display, recipe),
                                    apply_exif_orientation_array(original, sidecar))
            assert compose_orientation(camera, tiff_orientation(recipe)) == sidecar
        assert relative_orientation(camera, None) == 1


def test_matching_sidecar_and_legacy_recipe_repair(tmp_path):
    xmp = tmp_path / "exposure.xmp"
    xmp.write_text('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
                   'xmlns:tiff="http://ns.adobe.com/tiff/1.0/" '
                   'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
                   '<rdf:Description tiff:Orientation="8" crs:Exposure2012="+0.30"/></rdf:RDF>')
    legacy = read_lightroom_sidecar(xmp)
    current = read_lightroom_sidecar(xmp, source_orientation=8)
    assert legacy["recipe"]["rotation"] == 90
    assert current["recipe"]["rotation"] == 0
    assert current["sliders"] == legacy["sliders"]
    db = DB(tmp_path / "app.db")
    db.execute("INSERT INTO shoots (id,name,path,status,created_at) VALUES ('s','test','.','edited','now')")
    for fid, packet, crop in [
        ("legacy", legacy, legacy["recipe"]),
        ("manual", legacy, {**legacy["recipe"], "rotation": 180}),
        ("current", current, current["recipe"]),
    ]:
        db.execute("""INSERT INTO frames (id,shoot_id,filename,path,orientation,inbound_json)
                      VALUES (?,'s',?,'photo.arw',8,?)""", (fid, fid, json.dumps(packet)))
        db.execute("""INSERT INTO predictions (frame_id,shoot_id,prediction_id,model_version,sliders_json,
                      created_at,crop_json,after_path) VALUES (?,'s',?,'test','[]','now',?,'derived.jpg')""",
                   (fid, fid, json.dumps(crop)))
    for _ in range(2):
        db = DB(tmp_path / "app.db")
        for row in db.query("SELECT * FROM predictions"):
            expected = 180 if row["frame_id"] == "manual" else 0
            assert json.loads(row["crop_json"])["rotation"] == expected
            assert (row["after_path"] is None) == (row["frame_id"] == "legacy")
        for row in db.query("SELECT inbound_json FROM frames"):
            assert json.loads(row["inbound_json"])["recipe"]["rotation"] == 0
