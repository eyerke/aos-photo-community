"""Raw decode of the CC0 Sony fixtures from raw.pixls.us."""

from pathlib import Path

from aos_engine.raw_decode import decode_metadata, extract_preview

ROOT = Path(__file__).resolve().parents[2]
SHOOT = ROOT / "tests" / "fixtures" / "raws" / "sample-shoot"
A7III = SHOOT / "a7iii-dsc0009.ARW"
A7RII = SHOOT / "a7rii-12bit-compressed.ARW"


def test_a7iii_compressed_metadata_and_preview(tmp_path):
    info = decode_metadata(A7III)
    assert info.camera == "ILCE-7M3"
    assert info.compressed is True
    assert info.compression == 32767
    assert info.white_level == 15360
    assert info.black_level == 512
    assert info.clip_point == 15296
    assert info.width == 6024
    assert info.height == 4024
    assert info.sensor_width == 6024
    assert info.sensor_height == 4024
    assert info.orientation == 1
    assert info.aspect_ratio == 6024 / 4024
    assert info.raw_shape == [4024, 6048]
    assert info.bit_depth in (12, 14)
    assert len(info.wb_rggb) == 4
    assert info.preview_only is False
    assert info.decode_error is None
    dest = tmp_path / "preview.jpg"
    assert extract_preview(A7III, dest)
    assert dest.stat().st_size > 10_000
    assert dest.read_bytes()[:2] == b"\xff\xd8"
    # The raw bytes are left alone.
    assert A7III.stat().st_size == 25_639_680


def test_a7rii_12bit_lossy_compressed(tmp_path):
    info = decode_metadata(A7RII)
    assert info.camera == "ILCE-7RM2"
    assert info.compressed is True
    assert info.sony_raw_file_type == 2
    assert info.white_level == 15360
    assert info.black_level == 512
    # Spec §4.1: 12-bit when two LSBs are clear on ≥97% of non-black samples.
    assert info.bit_depth == 12
    assert info.wb_rggb[:4] == [2640, 1024, 1024, 1484]
    assert info.width == 7968
    assert info.height == 5320
    assert info.aspect_ratio == 7968 / 5320
    assert info.raw_shape == [5320, 8000]
    dest = tmp_path / "preview.jpg"
    assert extract_preview(A7RII, dest)
    assert dest.read_bytes()[:2] == b"\xff\xd8"


def test_align_reference_rotates_portrait_exif_before_resize():
    """Orientation 8 is 90° CCW, the same mapping the raw render uses.

    A landscape camera JPEG stretched onto a portrait render was the round-4
    comparison. After the rotation the aspects match, so nothing is cropped.
    """
    from PIL import Image

    from aos_engine.raw_decode import orient_image
    from aos_engine.render_check import align_reference

    image = Image.new("RGB", (40, 20), (10, 20, 30))
    turned = orient_image(image, 8)
    assert turned.size == (20, 40)
    array, info = align_reference(image, 8, (10, 20))
    assert array.shape == (20, 10, 3)
    assert info["orientation"] == 8
    assert info["aspect_cropped"] is False
    assert info["reference_size_before_align"] == [20, 40]
    landscape, landscape_info = align_reference(image, 1, (20, 10))
    assert landscape.shape == (10, 20, 3)
    assert landscape_info["aspect_cropped"] is False
    assert landscape_info["reference_size_before_align"] == [40, 20]
