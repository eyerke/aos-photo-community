"""Temporary catalogs only. No user's catalog or photos are opened."""
import sqlite3
from pathlib import Path

import pytest

from aos_engine.xmp import render_xmp

AUTH = {"Authorization": "Bearer test-token"}
BASE = "/shoots/qa/"


@pytest.fixture
def catalog(client, tmp_path, monkeypatch):
    cat = tmp_path / "Sample #1?.lrcat"
    frames = []
    with sqlite3.connect(cat) as db:
        db.executescript("""
            CREATE TABLE Adobe_images (id_local INTEGER PRIMARY KEY, captureTime TEXT, rating INT,
                pick INT, fileFormat TEXT, rootFile INT, masterImage INT);
            CREATE TABLE AgLibraryFile (id_local INT, folder INT, baseName TEXT, extension TEXT);
            CREATE TABLE AgLibraryFolder (id_local INT, rootFolder INT, pathFromRoot TEXT);
            CREATE TABLE AgLibraryRootFolder (id_local INT, absolutePath TEXT);
            CREATE TABLE AgHarvestedExifMetadata (image INT, cameraModelRef INT, lensRef INT);
            CREATE TABLE AgInternedExifCameraModel (id_local INT, value TEXT);
            CREATE TABLE AgInternedExifLens (id_local INT, value TEXT);
            CREATE TABLE Adobe_imageDevelopSettings (image INT, text TEXT, processVersion TEXT, whiteBalance TEXT);
        """)
        db.execute("INSERT INTO AgLibraryRootFolder VALUES (1,?)", (str(tmp_path),))
        for n in (1, 2, 3):
            raw = tmp_path / str(n) / "same.ARW"
            raw.parent.mkdir()
            raw.write_bytes(b"public")
            raw.with_suffix(".xmp").write_text(render_xmp({"Exposure2012": .5}, {"rating": 4}, "qa", "p"))
            frames.append(dict(id=str(n), filename=raw.name, path=str(raw)))
            if n == 3:
                continue
            db.execute("INSERT INTO AgLibraryFolder VALUES (?,1,?)", (n, str(n)+"/"))
            db.execute("INSERT INTO AgLibraryFile VALUES (?,?,'same','ARW')", (n, n))
            db.execute("INSERT INTO Adobe_images VALUES (?,NULL,?,0,'RAW',?,NULL)", (n, n+3, n))
            db.execute("INSERT INTO Adobe_imageDevelopSettings VALUES (?,?,NULL,NULL)",
                       (n, "s = { Look = { Exposure2012 = 2 }, Exposure2012 = "+str(n*.5)+" }"))
        db.execute("INSERT INTO Adobe_images VALUES (4,NULL,2,0,'RAW',1,1)")
    db.close()
    engine = client.app.state.engine
    monkeypatch.setattr(engine, "list_frames", lambda _: frames)
    monkeypatch.setattr(engine, "predictions_for", lambda _: {f["id"]:dict(prediction_id="p", sliders=[]) for f in frames})
    monkeypatch.setattr(engine, "get_shoot", lambda _: {"id":"qa"})
    monkeypatch.setattr(engine, "_advance", lambda *_: None)
    plan = client.post(BASE+"write-plan", headers=AUTH).json()
    return cat, {item["id"]:item["revision"] for item in plan["items"]}


def test_match_masters_by_path_and_revalidate_when_writing(client, catalog):
    cat, revisions = catalog
    before = cat.read_bytes()
    request = dict(path=str(cat), revisions=revisions)
    response = client.post(BASE+"check-catalog", headers=AUTH, json=request)
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["issues"] == {"1": [], "2": ["Rating", "Exposure"], "3": ["No matching original"]}
    assert report["comparisons"] == {"2": {"Rating": [5, 4], "Exposure": [1, .5]}}
    assert str(cat.parent) not in response.text
    guard = dict(path=str(cat), revision=report["revision"])

    def save(n):
        return client.post(BASE+"write-xmp", headers=AUTH, json=dict(
            beside=True, frame_ids=[n], revisions={n:revisions[n]}, catalog_check=guard))

    assert save("2").status_code == 409
    assert save("3").status_code == 409
    assert save("1").json()["files_updated"] == 1
    assert cat.read_bytes() == before and not list(cat.parent.glob("*.lrcat-*"))
    with sqlite3.connect(cat) as db:
        db.execute("UPDATE Adobe_images SET rating=4 WHERE id_local=2")
    assert "catalog changed" in save("2").text


@pytest.mark.parametrize("suffix", [".lock", "-wal", "-journal"])
def test_refuse_live_and_unsettled_catalogs(client, catalog, suffix):
    cat, revisions = catalog
    marker = Path(str(cat)+suffix)
    marker.write_bytes(b"pending")
    assert client.post(BASE+"check-catalog", headers=AUTH,
                       json=dict(path=str(cat), revisions=revisions)).status_code == 409
    assert client.post("/inventory", headers=AUTH, json=dict(catalog=str(cat))).status_code == 400
    assert marker.read_bytes() == b"pending"


def test_reopened_during_flush_preserves_adjacent_xmp(client, catalog, monkeypatch):
    import os
    cat, revisions = catalog
    side = cat.parent / "1/same.xmp"
    old = side.read_bytes()
    report = client.post(BASE+"check-catalog", headers=AUTH, json=dict(path=str(cat), revisions=revisions)).json()
    sync = os.fsync

    def reopen(fd):
        sync(fd)
        Path(str(cat)+".lock").touch()

    monkeypatch.setattr(os, "fsync", reopen)
    result = client.post(BASE+"write-xmp", headers=AUTH, json=dict(
        frame_ids=["1"], beside=True, revisions={"1":revisions["1"]},
        catalog_check=dict(path=str(cat), revision=report["revision"]))).json()
    assert result["files_updated"] == 0 and "Lightroom" in result["failures"][0]["error"]
    assert side.read_bytes() == old


def test_pairing_excludes_unedited_and_missing_photos(client, catalog):
    cat, _ = catalog
    (cat.parent / "2/same.ARW").unlink()
    report = client.post("/inventory", headers=AUTH, json=dict(catalog=str(cat))).json()
    assert report["originals"]["online"] == 2
    assert report["pairing"] == {"edits":2, "paired":1, "rate":.5}


def test_partial_inventory_copy_keeps_previous_snapshot(client, catalog, monkeypatch):
    import shutil
    cat, _ = catalog
    payload = dict(catalog=str(cat))
    first = client.post("/inventory", headers=AUTH, json=payload).json()
    snapshot = Path(first["copy_path"])
    before = snapshot.read_bytes()

    def full_disk(src, dest):
        Path(dest).write_bytes(b"partial")
        raise OSError("out of space")

    monkeypatch.setattr(shutil, "copyfile", full_disk)
    assert client.post("/inventory", headers=AUTH, json=payload).status_code == 400
    assert snapshot.read_bytes() == cat.read_bytes() == before
    assert list(snapshot.parent.iterdir()) == [snapshot]


def check_first(client, cat, settings):
    with sqlite3.connect(cat) as db:
        db.execute("UPDATE Adobe_imageDevelopSettings SET text=? WHERE image=1",
                   ("s = { Exposure2012 = .5, " + settings + " }",))
    side = cat.parent / "1/same.xmp"
    before = cat.read_bytes(), side.read_bytes()
    plan = client.post(BASE+"write-plan", headers=AUTH).json()
    revisions = {"1": next(item["revision"] for item in plan["items"] if item["id"] == "1")}
    reply = client.post(BASE+"check-catalog", headers=AUTH, json=dict(path=str(cat), revisions=revisions))
    assert reply.status_code == 200, reply.text
    assert "PRIVATE" not in reply.text
    report = reply.json()
    if report["issues"]["1"]:
        result = client.post(BASE+"write-xmp", headers=AUTH, json=dict(
            beside=True, frame_ids=["1"], revisions=revisions,
            catalog_check=dict(path=str(cat), revision=report["revision"])))
        assert result.status_code == 409
    assert before == (cat.read_bytes(), side.read_bytes())
    return report["issues"]["1"], report["comparisons"].get("1", {})


def test_crop_precision_and_aliases(client, catalog):
    cat, _ = catalog
    side = cat.parent / "1/same.xmp"
    side.write_text(render_xmp(dict(Exposure2012=.5, CropLeft=.125, CropTop=.02,
                                    CropRight=.99, CropBottom=.92, CropAngle=1.23),
                               {"rating": 4}, "qa", "p"))
    crop = "CropTop=.02, CropBottom=.92, CropLeft=.1250004, CropRight=.99, StraightenAngle=1.234"
    assert check_first(client, cat, crop) == ([], {})
    changes, details = check_first(client, cat, crop.replace(".1250004", ".25").replace("1.234", "-2"))
    assert changes == ["Crop Left", "Angle"]
    assert details == {"Crop Left": [.25, .125], "Angle": [-2, 1.23]}
    assert set(check_first(client, cat, "")[0]) == {"Crop Left","Crop Right","Crop Top","Crop Bottom","Angle"}


@pytest.mark.parametrize("settings", [
    "CropLeft=.2", "HasCrop=true", "CropAngle=1, StraightenAngle=2", "CropAngle=1e309",
    "CropTop=.5,CropBottom=.4,CropLeft=0,CropRight=1", "HasCrop=false, CropAngle=1",
])
def test_invalid_crop_requires_review(client, catalog, settings):
    assert check_first(client, catalog[0], settings) == (["Unverified crop"], {})


@pytest.mark.parametrize("key", ["MaskGroupBasedCorrections", "PaintBasedCorrections",
                                 "CircularGradientBasedCorrections", "RetouchAreas", "GradientBasedCorrections"])
def test_local_edits_never_match_by_global_sliders_alone(client, catalog, key):
    cat, _ = catalog
    assert check_first(client, cat, key+' = { { Name="PRIVATE }", Exposure2012=2 } }') == (
        ["Local edits need review"], {})
    assert check_first(client, cat, 'Look={Masks={{Name="PRIVATE"}}}, '+key+'={ }') == ([], {})


def test_xmp_mask_requires_review_but_empty_sequence_is_safe(client, catalog):
    import xml.etree.ElementTree as ET
    from aos_engine.xmp import NAMESPACES
    cat, _ = catalog
    path = cat.parent/"1/same.xmp"
    doc = ET.parse(path)
    desc = doc.find(".//rdf:Description", NAMESPACES)
    masks = ET.SubElement(desc, "{%s}MaskGroupBasedCorrections" % NAMESPACES["crs"])
    seq = ET.SubElement(masks, "{%s}Seq" % NAMESPACES["rdf"])
    doc.write(path)
    assert check_first(client, cat, "") == ([], {})
    ET.SubElement(seq, "{%s}li" % NAMESPACES["rdf"]).text = "PRIVATE"
    doc.write(path)
    assert check_first(client, cat, "") == (["Local edits need review"], {})


@pytest.mark.parametrize("settings", [
    "CropAngle=garbage", "CropAngle=2, CropAngle=0", "CropAngle=0xyz",
    "CropLeft={}", "MaskGroupBasedCorrections={{Name=\"PRIVATE\"}",
])
def test_malformed_develop_field_cannot_pass_review(client, catalog, settings):
    assert "Unrecognized settings" in check_first(client, catalog[0], settings)[0]


def test_conflicting_crop_in_sidecar_rejected(client, catalog):
    import xml.etree.ElementTree as ET
    from aos_engine.xmp import NAMESPACES
    cat, _ = catalog
    path = cat.parent/"1/same.xmp"
    doc = ET.parse(path)
    desc = doc.find(".//rdf:Description", NAMESPACES)
    desc.set("{%s}CropAngle" % NAMESPACES["crs"], "0")
    ET.SubElement(desc, "{%s}CropAngle" % NAMESPACES["crs"]).text = "5"
    doc.write(path)
    assert check_first(client, cat, "") == (["Unreadable XMP"], {})


def test_detail_and_color_mixer_are_scoped_to_catalog_comparison(client, catalog):
    from aos_engine.xmp import read_lightroom_sidecar

    cat, _ = catalog
    side = cat.parent / "1/same.xmp"
    side.write_text(render_xmp(dict(Exposure2012=.5, Texture=18, Clarity2012=-4,
                                    HueAdjustmentBlue=-12, SaturationAdjustmentOrange=5),
                               {"rating": 4}, "qa", "p"))
    assert read_lightroom_sidecar(side)["sliders"] == {"Exposure2012": .5}
    text = ("Texture=18, Clarity2012=-4, HueAdjustmentBlue=-12, SaturationAdjustmentOrange=5, "
            "Dehaze=0, LuminanceAdjustmentGreen=0")
    assert check_first(client, cat, text) == ([], {})
    changes, details = check_first(client, cat, text.replace("-12", "-15").replace("18", "7").replace("Dehaze=0", "Dehaze=8"))
    assert changes == ["Texture", "Dehaze", "Blue hue"]
    assert details == {"Texture": [7, 18], "Dehaze": [8, None], "Blue hue": [-15, -12]}


@pytest.mark.parametrize("channel", ["", "Red", "Green", "Blue"])
def test_point_curves_are_ordered_and_ignore_look_defaults(client, catalog, channel):
    cat, _ = catalog
    key = "ToneCurvePV2012" + channel
    side = cat.parent / "1/same.xmp"
    side.write_text(render_xmp({"Exposure2012": .5, key: [(0, 6), (100, 90), (255, 252)]},
                               {"rating": 4}, "qa", "p"))
    text = "Look = { "+key+"={0,0,255,255} }, "+key+" = {0, 6, 100, 90.0, 255, 252, }"
    assert check_first(client, cat, text) == ([], {})
    assert check_first(client, cat, text.replace("90.0", "94")) == ([(channel or "Composite")+" curve"], {})
    assert check_first(client, cat, "") == ([(channel or "Composite")+" curve"], {})


def test_curve_defaults_and_unsupported_encodings(client, catalog):
    cat, _ = catalog
    assert check_first(client, cat, "ToneCurvePV2012={0,0,255,255}") == ([], {})
    for points in ("0,1,2", "0,1,0,3", "0,0,255,256", "0,0,255,nan", "{0,0},{255,255}"):
        assert check_first(client, cat, "ToneCurvePV2012={"+points+"}") == (["Unverified composite curve"], {})


@pytest.mark.parametrize("key,label,neutral,adjusted", [
    ("ParametricShadows", "Curve shadows", 0, -34),
    ("ParametricDarks", "Curve darks", 0, 11),
    ("ParametricLights", "Curve lights", 0, -9),
    ("ParametricHighlights", "Curve highlights", 0, 55),
    ("ParametricShadowSplit", "Shadow split", 25, 20),
    ("ParametricMidtoneSplit", "Midtone split", 50, 57),
    ("ParametricHighlightSplit", "Highlight split", 75, 85),
])
def test_parametric_curve_guard_in_both_directions(client, catalog, key, label, neutral, adjusted):
    from aos_engine.xmp import read_lightroom_sidecar
    cat, _ = catalog
    setting = f"{key}={adjusted}"
    assert check_first(client, cat, setting) == ([label], {label: [adjusted, neutral]})
    path = cat.parent/"1/same.xmp"
    original = read_lightroom_sidecar(path)
    path.write_text(path.read_text().replace('crs:CameraProfile=', f'crs:{key}="{adjusted:+d}" crs:CameraProfile='))
    assert check_first(client, cat, setting) == ([], {})
    assert check_first(client, cat, f"Look={{ {setting} }}") == ([label], {label: [neutral, adjusted]})
    assert original == read_lightroom_sidecar(path)


@pytest.mark.parametrize("setting", ["ParametricHighlights=101", "ParametricShadows=false",
                                     "ParametricDarks=1.5", "ParametricShadowSplit=50",
                                     "ParametricMidtoneSplit=85", "ParametricHighlightSplit=100"])
def test_invalid_parametric_values_cannot_match(client, catalog, setting):
    cat, _ = catalog
    assert check_first(client, cat, setting) == (["Unverified parametric curve"], {})


def test_compare_profile_identity_without_leaking_names(client, catalog):
    cat, _ = catalog
    path = cat.parent/"1/same.xmp"
    assert check_first(client, cat, 'CameraProfile="Adobe Standard"') == ([], {})
    setting = 'CameraProfile="PRIVATE"'
    assert check_first(client, cat, setting) == (["Camera profile"], {})
    digest = 'ab' * 16
    path.write_text(path.read_text().replace('crs:CameraProfile="Adobe Standard"',
                    f'crs:CameraProfile="PRIVATE" crs:CameraProfileDigest="{digest}"'))
    both = setting + ', CameraProfileDigest="' + digest.upper() + '"'
    assert check_first(client, cat, both) == ([], {})
    assert check_first(client, cat, setting) == (["Camera profile digest"], {})
    assert check_first(client, cat, both.replace("AB", "CD")) == (["Camera profile digest"], {})
    assert check_first(client, cat, "") == (["Camera profile", "Camera profile digest"], {})


def test_expanded_parametric_value_and_conflicting_attributes(client, catalog):
    import xml.etree.ElementTree as ET
    from aos_engine.xmp import NAMESPACES
    cat, _ = catalog
    path = cat.parent/"1/same.xmp"
    doc = ET.parse(path)
    desc = doc.find(".//rdf:Description", NAMESPACES)
    key = "{%s}ParametricDarks" % NAMESPACES["crs"]
    field = ET.SubElement(desc, key)
    doc.write(path)
    assert check_first(client, cat, "") == (["Unverified parametric curve"], {})
    field.text = "+14"
    doc.write(path)
    assert check_first(client, cat, "ParametricDarks=14") == ([], {})
    desc.set(key, "-9")
    doc.write(path)
    assert check_first(client, cat, "ParametricDarks=14") == (["Unreadable XMP"], {})



def test_named_look_requires_manual_review_even_when_base_profile_matches(client, catalog):
    cat, _ = catalog
    settings = 'CameraProfile="Adobe Standard", Look={ Name="PRIVATE", Parameters={ParametricHighlights=50} }'
    assert check_first(client, cat, settings) == (["Creative profile needs review"], {})
    assert check_first(client, cat, 'Look={ UUID="PRIVATE", Amount=0 }') == (["Creative profile needs review"], {})
    assert check_first(client, cat, 'Look={}') == ([], {})


@pytest.mark.parametrize("key,label,default,edit", [
    ("SplitToningShadowHue", "Shadow hue", 0, 218),
    ("SplitToningShadowSaturation", "Shadow saturation", 0, 20),
    ("ColorGradeShadowLum", "Shadow luminance", 0, -15),
    ("ColorGradeMidtoneHue", "Midtone hue", 0, 302),
    ("ColorGradeMidtoneSat", "Midtone saturation", 0, 22),
    ("ColorGradeMidtoneLum", "Midtone luminance", 0, 16),
    ("SplitToningHighlightHue", "Highlight hue", 0, 42),
    ("SplitToningHighlightSaturation", "Highlight saturation", 0, 19),
    ("ColorGradeHighlightLum", "Highlight luminance", 0, -20),
    ("ColorGradeGlobalHue", "Global hue", 0, 144),
    ("ColorGradeGlobalSat", "Global saturation", 0, 38),
    ("ColorGradeGlobalLum", "Global luminance", 0, -28),
    ("SplitToningBalance", "Grading balance", 0, -13),
    ("ColorGradeBlending", "Grading blending", 50, 75),
    ("PostCropVignetteAmount", "Vignette amount", 0, -12),
    ("PostCropVignetteMidpoint", "Vignette midpoint", 50, 0),
    ("PostCropVignetteFeather", "Vignette feather", 50, 42),
    ("PostCropVignetteRoundness", "Vignette roundness", 0, 13),
    ("GrainAmount", "Grain amount", 0, 24),
    ("GrainSize", "Grain size", 25, 18),
    ("GrainFrequency", "Grain roughness", 50, 37),
    ("ShadowTint", "Calibration shadow tint", 0, -8),
    ("RedHue", "Red primary hue", 0, 17),
    ("GreenSaturation", "Green primary saturation", 0, -12),
    ("BlueHue", "Blue primary hue", 0, -20),
])
def test_color_and_effects_guard(client, catalog, key, label, default, edit):
    from aos_engine.xmp import read_lightroom_sidecar
    cat, _ = catalog
    setting = f"{key}={edit}"
    assert check_first(client, cat, setting) == ([label], {label: [edit, default]})
    path = cat.parent/"1/same.xmp"
    old = read_lightroom_sidecar(path)
    path.write_text(path.read_text().replace('crs:CameraProfile=', f'crs:{key}="{edit:+d}" crs:CameraProfile='))
    assert check_first(client, cat, setting) == ([], {})
    assert check_first(client, cat, "") == ([label], {label: [default, edit]})
    assert read_lightroom_sidecar(path) == old


def test_real_grade_tags_and_mixer_match_without_masking_removed_settings(client, catalog):
    from aos_photo.color_grading import settings_to_xmp_tags
    cat, _ = catalog
    tags = settings_to_xmp_tags({
        "hsl": {"Orange": {"hue": 9, "sat": -13}},
        "grading": {"shadows": {"hue": 210, "sat": 25}, "balance": -20},
        "grain": {"amount": 8, "seed": 2147483647},
        "vignette": {"amount": -16},
    })
    side = cat.parent / "1/same.xmp"
    side.write_text(render_xmp(dict(Exposure2012=.5, **tags), {"rating": 4}, "qa", "p"))
    settings = ", ".join(f"{k}={v}" for k, v in tags.items())
    assert check_first(client, cat, settings) == ([], {})
    assert check_first(client, cat, settings.replace("GrainSeed=2147483647", "GrainSeed=1")) == (
        ["Grain pattern needs review"], {})
    issues, details = check_first(client, cat, "Look={ Parameters={ SplitToningShadowHue=210 } }")
    assert "Grain pattern needs review" in issues
    assert details == {"Orange hue": [0, 9], "Orange saturation": [0, -13],
                       "Shadow hue": [0, 210], "Shadow saturation": [0, 25],
                       "Grading balance": [0, -20], "Vignette amount": [0, -16], "Grain amount": [0, 8]}


@pytest.mark.parametrize("key,bad", [
    ("ColorGradeBlending", "101"), ("GrainSize", "-1"), ("PostCropVignetteAmount", "false"),
    ("ColorGradeGlobalHue", "361"), ("SplitToningBalance", "1.1"), ("BlueSaturation", "101"),
])
def test_invalid_effect_never_matches_same_invalid_value(client, catalog, key, bad):
    from aos_engine.xmp import COLOR_EFFECTS
    cat, _ = catalog
    label = COLOR_EFFECTS[key][0]
    side = cat.parent / "1/same.xmp"
    side.write_text(side.read_text().replace('crs:CameraProfile=', f'crs:{key}="{bad}" crs:CameraProfile='))
    assert check_first(client, cat, f"{key}={bad}") == ([label], {label: [None, None]})


def test_effect_duplicate_and_table_cannot_pass_as_global(client, catalog):
    cat, _ = catalog
    assert check_first(client, cat, "GrainSeed=12") == ([], {})
    for text in ("GrainAmount=4, GrainAmount=0", "ColorGradeShadowLum={ Balance=1 }"):
        assert check_first(client, cat, text) == (["Unrecognized settings"], {})
