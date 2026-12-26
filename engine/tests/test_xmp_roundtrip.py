"""XMP parse-then-write, and the crs fields an edit has to land in."""

from pathlib import Path

from aos_engine.presets import legal_band
from aos_engine.xmp import (
    apply_develop,
    clamp_to_ranges,
    format_crs,
    parse_tone_curves,
    parse_xmp_sliders,
    read_back,
    render_xmp,
    rewrite_xmp,
    semantic_diff,
    validate_ranges,
)

FIXTURE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "xmp" / "foreign-sidecar.xmp"

FULL = {
    "WhiteBalance": "Custom",
    "Temperature": 6100.5,
    "Tint": 7.5,
    "Exposure2012": 0.125,
    "Contrast2012": 12.4,
    "Highlights2012": -20.5,
    "Shadows2012": 15,
    "Whites2012": 4,
    "Blacks2012": -6,
    "Texture": 3,
    "Clarity2012": 8,
    "Dehaze": -2.5,
    "Vibrance": 5,
    "Saturation": -5,
    "SaturationAdjustmentOrange": 11,
    "HueAdjustmentRed": -4,
    "LuminanceAdjustmentBlue": 6,
    "CropTop": 0.1,
    "CropLeft": 0.02,
    "CropBottom": 0.9,
    "CropRight": 0.98,
    "CropAngle": 1.504,
    "CropConstrainToWarp": 0,
    "Orientation": 8,
    "ToneCurvePV2012": [(0, 0), (64.4, 48.5), (255, 255)],
    "ToneCurvePV2012Red": ["0, 0", "255, 255"],
}


def test_foreign_sidecar_rewrite_is_semantically_identical_and_then_byte_stable():
    original = FIXTURE.read_text(encoding="utf-8")
    rewritten = rewrite_xmp(original)
    assert semantic_diff(original, rewritten) == []
    assert rewritten != original
    assert rewrite_xmp(rewritten) == rewritten


def test_app_sidecar_parse_then_write_is_byte_stable():
    text = render_xmp(
        FULL,
        {"rating": 5, "label": "Blue", "pick": 1, "keywords": ["hero"]},
        "ey@1.0.0",
        "pred-1",
    )
    assert rewrite_xmp(text) == text
    parsed = parse_xmp_sliders(text)
    assert parsed["WhiteBalance"] == "Custom"
    assert parsed["Temperature"] == "6101"
    assert parsed["Tint"] == "+8"
    assert parsed["Exposure2012"] == "+0.13"
    assert parsed["Highlights2012"] == "-21"
    assert parsed["Dehaze"] == "-3"
    assert parsed["SaturationAdjustmentOrange"] == "+11"
    assert parsed["CropTop"] == "0.100000"
    assert parsed["CropAngle"] == "+1.50"
    assert parsed["ProcessVersion"] == "15.4"
    assert parsed["Version"] == "15.4"
    assert parsed["HasCrop"] == "True"
    assert 'tiff:Orientation="8"' in text
    assert 'xmp:Rating="5"' in text
    assert 'xmpDM:pick="1"' in text
    assert 'xmp:Label="Blue"' in text
    curves = parse_tone_curves(text)
    assert curves["ToneCurvePV2012"] == ["0, 0", "64, 49", "255, 255"]
    assert curves["ToneCurvePV2012Red"] == ["0, 0", "255, 255"]


def test_as_shot_omits_temperature_and_tint():
    text = render_xmp(
        {"WhiteBalance": "As Shot", "Exposure2012": 0, "Temperature": 5500, "Tint": 4},
        {},
        "ey@1.0.0",
        "pred-2",
    )
    parsed = parse_xmp_sliders(text)
    assert parsed["WhiteBalance"] == "As Shot"
    assert "Temperature" not in parsed
    assert "Tint" not in parsed
    assert parsed["Exposure2012"] == "+0.00"


def test_apply_develop_keeps_masks_history_rating_and_unknown_tags():
    original = FIXTURE.read_text(encoding="utf-8")
    edited = apply_develop(
        original,
        {"Exposure2012": -0.5, "WhiteBalance": "As Shot", "Temperature": 7000, "Tint": 3},
        preset_ref="ey@1.0.0",
        prediction_id="pred-3",
        process_version="15.4",
    )
    parsed = parse_xmp_sliders(edited)
    assert parsed["Exposure2012"] == "-0.50"
    assert parsed["WhiteBalance"] == "As Shot"
    assert "Temperature" not in parsed
    assert "Tint" not in parsed
    assert parsed["Contrast2012"] == "+12"
    assert parsed["CropTop"] == "0.100000"
    assert "foo:Mystery=\"keep-me\"" in edited
    assert "mask-keep" in edited
    assert "xmp.iid:fixture-history" in edited
    assert 'xmp:Rating="4"' in edited
    assert 'xmpDM:pick="1"' in edited
    assert "Fixture Rights Holder" in edited
    assert 'xml:lang="x-default"' in edited
    assert 'aos:PredictionId="pred-3"' in edited
    assert parse_tone_curves(edited)["ToneCurvePV2012"] == ["0, 0", "64, 48", "255, 255"]


def test_a_second_description_survives_an_edit():
    text = """<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/">
 <rdf:RDF>
  <rdf:Description rdf:about="" crs:Contrast2012="+4"/>
  <rdf:Description rdf:about="" photoshop:DateCreated="2023-06-08T19:29:26-06:00">
   <photoshop:SidecarForExtension>ARW</photoshop:SidecarForExtension>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""
    edited = apply_develop(text, {"Exposure2012": 0.2})
    assert 'crs:Exposure2012="+0.20"' in edited
    assert 'crs:Contrast2012="+4"' in edited
    assert "2023-06-08T19:29:26-06:00" in edited
    assert "SidecarForExtension" in edited


def test_ranges_and_rounding():
    assert format_crs("Exposure2012", 0.125) == "+0.13"
    assert format_crs("Exposure2012", -0.125) == "-0.13"
    assert format_crs("Tint", -0.5) == "-1"
    assert format_crs("Temperature", 1999.5) == "2000"
    assert format_crs("Contrast2012", 0) == "+0"
    rejected = {item["field"] for item in validate_ranges({
        "Exposure2012": 5.01,
        "Temperature": 1999,
        "SaturationAdjustmentOrange": 101,
        "CropTop": 1.01,
        "Orientation": 9,
        "WhiteBalance": "Custom",
    })}
    assert rejected == {
        "Exposure2012",
        "Temperature",
        "SaturationAdjustmentOrange",
        "CropTop",
        "Orientation",
    }
    adjusted, hits = clamp_to_ranges({"Temperature": 1923, "Tint": 3, "Exposure2012": 0.2})
    assert adjusted["Temperature"] == 2000
    assert adjusted["Tint"] == 3
    assert adjusted["Exposure2012"] == 0.2
    assert [item["field"] for item in hits] == ["Temperature"]
    lo, hi = legal_band("Temperature", 1923, 2083)
    assert (lo, hi) == (2000, 2083)


def test_slider_band_includes_a_guarded_value():
    from aos_engine.pipeline import slider_rows

    preset = {"targets": {"sliders": {"Shadows2012": {"frame_band_from_anchor": 15}}, "white_balance": {}}}
    rows = slider_rows(
        {"Shadows2012": 25, "Temperature": 5000, "Tint": 0},
        {"Shadows2012": 41},
        preset,
        {},
        ["arw2-edge-shadows"],
    )
    row = next(item for item in rows if item["name"] == "Shadows2012")
    assert row["value"] == 25
    assert row["band_lo"] <= row["value"] <= row["band_hi"]
    assert row["clamped"] is True


def test_exiftool_reads_the_written_crs_fields(tmp_path):
    text = render_xmp(
        {"WhiteBalance": "Custom", "Temperature": 6200, "Tint": -3, "Exposure2012": 0.4, "Dehaze": 0},
        {"rating": 2, "pick": -1},
        "ey@1.0.0",
        "pred-4",
    )
    path = tmp_path / "frame.xmp"
    path.write_text(text, encoding="utf-8")
    tags = read_back(path)
    # ExifTool prints crs:Temperature as ColorTemperature. The file attribute is crs:Temperature.
    assert float(str(tags["XMP-crs:Exposure2012"]).lstrip("+")) == 0.4
    assert tags["XMP-crs:ColorTemperature"] == 6200
    assert tags["XMP-crs:Tint"] == -3
    assert tags["XMP-crs:WhiteBalance"] == "Custom"
    assert float(tags["XMP-crs:ProcessVersion"]) == 15.4
    assert tags["XMP-xmp:Rating"] == 2
    assert tags["XMP-xmpDM:Pick"] == -1


def test_bare_xmp_for_apple_readers_and_legacy_wrapped_inputs():
    data = render_xmp({"Exposure2012": 0.25}, {"rating": 5}, "public", "test")
    assert data.startswith('<x:xmpmeta xmlns:x="adobe:ns:meta/"')
    assert data.endswith("</x:xmpmeta>\n")
    assert rewrite_xmp(data) == data
    for previous in ('<?xml version="1.0"?>' + data,
                     '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>' + data + '<?xpacket end="w"?>'):
        assert rewrite_xmp(previous) == data
        changed = apply_develop(previous, {"Exposure2012": 0.4})
        assert changed.startswith("<x:xmpmeta ") and "<?xpacket" not in changed
        assert parse_xmp_sliders(changed)["Exposure2012"] == "+0.40"
