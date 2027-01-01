"""EXIF orientation, aspect integrity, preview/export parity, cache, and XMP."""

from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from aos_engine.export_presets import limit_long_edge, preset_by_id
from aos_engine.geometry import apply_geometry, recipe_from_lightroom, tiff_orientation
from aos_engine.pipeline import apply_develop, save_jpeg
from aos_engine.raw_decode import (
    apply_exif_orientation_array,
    decode_metadata,
    display_size,
    finalize_preview,
    load_display_image,
    orient_image,
    render_full,
    render_linear,
    resize_long_side,
)
from aos_engine.service import Engine
from aos_engine.xmp import apply_develop as apply_xmp
from aos_engine.xmp import read_lightroom_sidecar, render_xmp

ROOT = Path(__file__).resolve().parents[2]
SHOOT = ROOT / "tests" / "fixtures" / "raws" / "sample-shoot"
A7III = SHOOT / "a7iii-dsc0009.ARW"


def _marked(width: int = 40, height: int = 20) -> Image.Image:
    image = Image.new("RGB", (width, height), (12, 24, 36))
    image.putpixel((0, 0), (255, 0, 0))
    image.putpixel((width - 1, 0), (0, 255, 0))
    image.putpixel((0, height - 1), (0, 0, 255))
    return image


def _jpeg_with_orientation(path: Path, image: Image.Image, orientation: int) -> None:
    exif = image.getexif()
    exif[274] = orientation
    image.save(path, format="JPEG", quality=95, exif=exif)


@pytest.mark.parametrize("orientation", [1, 2, 3, 4, 5, 6, 7, 8])
def test_exif_orientation_keeps_aspect_and_matches_pixels(orientation, tmp_path):
    source = _marked(40, 20)
    turned = orient_image(source, orientation)
    array = apply_exif_orientation_array(np.asarray(source), orientation)
    assert turned.size == (array.shape[1], array.shape[0])
    display_w, display_h = display_size(40, 20, orientation)
    assert turned.size == (display_w, display_h)
    if orientation in {5, 6, 7, 8}:
        assert turned.size[1] > turned.size[0]
        assert abs((turned.size[0] / turned.size[1]) - (20 / 40)) < 1e-9
    else:
        assert turned.size[0] > turned.size[1]
        assert abs((turned.size[0] / turned.size[1]) - (40 / 20)) < 1e-9
    loaded = tmp_path / f"orient-{orientation}.jpg"
    _jpeg_with_orientation(loaded, source, orientation)
    display = load_display_image(loaded)
    assert display.size == turned.size


def test_preview_resize_does_not_stretch(tmp_path):
    path = tmp_path / "preview.jpg"
    _marked(1616, 1080).save(path, quality=90)
    finalize_preview(path, 8, 1024)
    with Image.open(path) as image:
        assert image.size[1] > image.size[0]
        assert abs((image.size[0] / image.size[1]) - (1080 / 1616)) < 0.01
        assert max(image.size) == 1024
        assert image.info.get("icc_profile")
        assert image.getexif().get(274) in (None, 1)


def test_landscape_preview_resize_keeps_aspect(tmp_path):
    path = tmp_path / "land.jpg"
    Image.new("RGB", (1616, 1080), (8, 8, 8)).save(path, quality=90)
    resize_long_side(path, 1024)
    with Image.open(path) as image:
        assert image.size == (1024, 684)
        assert abs((image.size[0] / image.size[1]) - (1616 / 1080)) < 0.01


def test_decode_metadata_reports_display_size_for_portrait(monkeypatch):
    import rawpy

    real = rawpy.imread

    class _Proxy:
        def __init__(self, raw):
            self._raw = raw
            self.sizes = type(
                "Sizes",
                (),
                {
                    "flip": 6,
                    "width": raw.sizes.width,
                    "height": raw.sizes.height,
                    "raw_width": raw.sizes.raw_width,
                    "raw_height": raw.sizes.raw_height,
                },
            )()

        def __getattr__(self, name):
            return getattr(self._raw, name)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self._raw.close()
            return False

    monkeypatch.setattr(rawpy, "imread", lambda name: _Proxy(real(name)))
    info = decode_metadata(A7III)
    assert info.orientation == 6
    assert info.sensor_width == 6024
    assert info.sensor_height == 4024
    assert info.width == 4024
    assert info.height == 6024
    assert info.aspect_ratio == pytest.approx(4024 / 6024)


def test_preview_and_export_share_aspect_on_the_public_arw():
    preview = render_linear(A7III, long_side=160)
    export = render_full(A7III)
    preview_aspect = preview.shape[1] / preview.shape[0]
    export_aspect = export.shape[1] / export.shape[0]
    assert abs(preview_aspect - export_aspect) / export_aspect < 0.02
    developed_preview = apply_develop(preview, {"Temperature": 5500, "Tint": 0}, 5500, 0, camera="ILCE-7M3")
    developed_export = apply_develop(export, {"Temperature": 5500, "Tint": 0}, 5500, 0, camera="ILCE-7M3")
    assert developed_preview.shape[:2] == preview.shape[:2]
    assert developed_export.shape[1] / developed_export.shape[0] == pytest.approx(export_aspect)
    # A developed preview is a picture, not the dark linear buffer.
    assert float(developed_preview.mean()) > float(preview.mean()) + 0.15


def test_portrait_render_matches_export_aspect(monkeypatch):
    import rawpy

    real = rawpy.imread

    class _Proxy:
        def __init__(self, raw):
            self._raw = raw
            self.sizes = type("Sizes", (), {"flip": 5})()

        def postprocess(self, **kwargs):
            image = self._raw.postprocess(**kwargs)
            self.sizes.flip = 0
            return image

        def __getattr__(self, name):
            return getattr(self._raw, name)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self._raw.close()
            return False

    monkeypatch.setattr(rawpy, "imread", lambda name: _Proxy(real(name)))
    preview = render_linear(A7III, long_side=80)
    export = render_full(A7III)
    assert preview.shape[0] > preview.shape[1]
    assert export.shape[0] > export.shape[1]
    assert abs((preview.shape[1] / preview.shape[0]) - (export.shape[1] / export.shape[0])) < 0.02


def test_nikon_decode_does_not_force_sony_clip(monkeypatch):
    import rawpy

    captured = {}

    class _Raw:
        def __init__(self):
            self.sizes = type("Sizes", (), {"flip": 0})()
            self.rgb_xyz_matrix = None
            self.camera_whitebalance = [1.0, 1.0, 1.0, 1.0]

        def postprocess(self, **kwargs):
            captured.update(kwargs)
            return np.zeros((2, 3, 3), dtype=np.uint16)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(rawpy, "imread", lambda path: _Raw())
    render_linear("frame.NEF", long_side=8)
    assert "user_sat" not in captured
    assert "user_black" not in captured


def test_float_long_edge_keeps_aspect_and_is_not_8bit_quantized():
    ramp = np.linspace(0, 1, 400, dtype=np.float32)
    image = np.repeat(ramp[None, :, None], 3, axis=2)
    image = np.repeat(image, 200, axis=0)
    smaller = limit_long_edge(image, 100)
    assert smaller.shape[1] == 100
    assert smaller.shape[0] == 50
    assert smaller.dtype == np.float32
    assert len(np.unique(np.round(smaller[0, :, 0], 5))) > 40


def test_instagram_preset_is_four_by_five():
    preset = preset_by_id("instagram")
    assert preset["aspect"] == "4:5"
    assert preset["long_edge"] == 1350
    wide = np.zeros((80, 160, 3), dtype=np.float32)
    cropped = apply_geometry(wide, {"aspect": "4:5", "portrait": False, "user": True})
    assert cropped.shape[0] > cropped.shape[1]
    assert abs((cropped.shape[1] / cropped.shape[0]) - 0.8) < 0.03


def test_xmp_round_trip_keeps_every_orientation_and_foreign_tags():
    original = (ROOT / "tests" / "fixtures" / "xmp" / "foreign-sidecar.xmp").read_text(encoding="utf-8")
    for orientation in range(1, 9):
        recipe = recipe_from_lightroom(
            {"CropLeft": 0.1, "CropTop": 0.05, "CropRight": 0.9, "CropBottom": 0.95, "CropAngle": 1.25},
            orientation,
        )
        written = apply_xmp(
            original,
            {
                "Exposure2012": 0.2,
                "CropLeft": 0.1,
                "CropTop": 0.05,
                "CropRight": 0.9,
                "CropBottom": 0.95,
                "CropAngle": 1.25,
                "Orientation": tiff_orientation(recipe),
            },
        )
        assert "foo:Mystery=\"keep-me\"" in written
        assert "mask-keep" in written
        parsed_recipe = recipe_from_lightroom(
            {"CropLeft": 0.1, "CropTop": 0.05, "CropRight": 0.9, "CropBottom": 0.95, "CropAngle": 1.25},
            orientation,
        )
        assert parsed_recipe["rotation"] == recipe["rotation"]
        assert parsed_recipe["flip_h"] == recipe["flip_h"]
        assert parsed_recipe["flip_v"] == recipe["flip_v"]
        assert tiff_orientation(recipe) == orientation


def test_sidecar_orientation_round_trip(tmp_path):
    text = render_xmp(
        {
            "Exposure2012": 0.1,
            "CropLeft": 0.2,
            "CropTop": 0.1,
            "CropRight": 0.8,
            "CropBottom": 0.9,
            "CropAngle": -2.5,
            "Orientation": 5,
        },
        {"rating": 3},
        "ey@1.0.0",
        "pred-orient",
    )
    path = tmp_path / "frame.xmp"
    path.write_text(text, encoding="utf-8")
    parsed = read_lightroom_sidecar(path)
    assert parsed is not None
    assert parsed["orientation"] == 5
    assert parsed["recipe"]["rotation"] == 90
    assert parsed["recipe"]["flip_v"] is True
    assert abs(parsed["recipe"]["angle"] + 2.5) < 1e-6


def _seed_engine(engine: Engine, raw: Path, preview: Path) -> str:
    engine.db.execute(
        "INSERT INTO shoots (id, name, path, status, frame_count, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("sht_r", "Render", str(raw.parent), "edited", 1, "2026-10-24T00:00:00+00:00"),
    )
    engine.db.execute(
        """INSERT INTO frames (id, shoot_id, filename, path, width, height, orientation, preview_only, preview_path,
           as_shot_temp, as_shot_tint, camera, sort_index)
           VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, 0)""",
        ("frm_r", "sht_r", raw.name, str(raw), 6024, 4024, 1, str(preview), 5500, 0, "ILCE-7M3"),
    )
    sliders = [
        {"name": "Exposure2012", "predicted": 0.0, "value": 0.0, "band_lo": -5, "band_hi": 5, "anchor": 0, "source": "preset", "locked": False, "clamped": False},
        {"name": "Temperature", "predicted": 5500, "value": 5500, "band_lo": 2000, "band_hi": 50000, "anchor": 5500, "source": "preset", "locked": False, "clamped": False},
        {"name": "Tint", "predicted": 0, "value": 0, "band_lo": -150, "band_hi": 150, "anchor": 0, "source": "preset", "locked": False, "clamped": False},
    ]
    engine.db.execute(
        """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, crop_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        ("frm_r", "sht_r", "prd_r", "test", __import__("json").dumps(sliders), "{}", "2026-10-24T00:00:00+00:00"),
    )
    return "frm_r"


def test_thumbnail_cache_invalidates_after_an_edit(data_root, tmp_path):
    preview = tmp_path / "screen.jpg"
    Image.new("RGB", (64, 40), (30, 30, 30)).save(preview, quality=85)
    engine = Engine(data_root)
    frame_id = _seed_engine(engine, A7III, preview)
    first = Path(engine.full_preview(frame_id))
    assert first.exists()
    before = first.read_bytes()
    with Image.open(first) as image:
        assert image.size[0] > image.size[1]
        developed_mean = float(np.asarray(image).mean())
    engine.override(frame_id, "Exposure2012", 1.5)
    second = Path(engine.full_preview(frame_id))
    assert second.exists()
    assert second.read_bytes() != before
    engine.set_geometry(frame_id, {"aspect": "1:1"})
    cropped = Path(engine.screen_preview(frame_id))
    with Image.open(cropped) as image:
        assert image.size[0] == image.size[1]
    # The loupe JPEG is the developed picture, not a dark linear dump.
    assert developed_mean > 40


def test_concurrent_preview_reads_never_see_a_partial_file(data_root, tmp_path):
    preview = tmp_path / "screen.jpg"
    Image.new("RGB", (64, 40), (30, 30, 30)).save(preview, quality=85)
    engine = Engine(data_root)
    frame_id = _seed_engine(engine, A7III, preview)

    def _read():
        path = engine.full_preview(frame_id)
        blob = Path(path).read_bytes()
        assert blob[:2] == b"\xff\xd8"
        Image.open(io.BytesIO(blob)).load()
        return len(blob)

    with ThreadPoolExecutor(max_workers=4) as pool:
        sizes = list(pool.map(lambda _: _read(), range(8)))
    assert min(sizes) > 1000
    assert max(sizes) == min(sizes)


def test_icc_jpeg_is_converted_to_srgb(tmp_path):
    from PIL import ImageCms

    srgb = ImageCms.createProfile("sRGB")
    # Pillow has no built-in Display P3 profile name on every build. An sRGB
    # tag still has to survive the converter and keep the pixel size.
    path = tmp_path / "tagged.jpg"
    Image.new("RGB", (16, 12), (180, 40, 40)).save(
        path,
        format="JPEG",
        quality=95,
        icc_profile=ImageCms.ImageCmsProfile(srgb).tobytes(),
    )
    display = load_display_image(path)
    assert display.size == (16, 12)
    assert display.mode == "RGB"
    pixel = display.getpixel((4, 4))
    assert pixel[0] > pixel[1] and pixel[0] > pixel[2]


def test_highlight_shoulder_rolls_off_instead_of_clipping():
    from aos_engine.pipeline import _highlight_shoulder

    hot = np.full((4, 4, 3), 1.25, dtype=np.float32)
    rolled = _highlight_shoulder(hot)
    assert float(rolled.max()) < 1.0
    assert float(rolled.min()) > 0.92
    mid = np.full((4, 4, 3), 0.4, dtype=np.float32)
    assert np.allclose(_highlight_shoulder(mid), mid)


def test_shadow_lift_does_not_flash_a_hard_edge():
    image = np.full((64, 64, 3), 0.08, dtype=np.float32)
    image[:, 32:] = 0.85
    lifted = apply_develop(image, {"Shadows2012": 60, "Temperature": 5500, "Tint": 0}, 5500, 0, camera="ILCE-7M3")
    # The dark side of the edge stays close to its neighbors, without a bright rim.
    dark = float(lifted[32, 28:32].mean())
    rim = float(lifted[32, 30:32].mean())
    assert abs(rim - dark) < 0.08


def test_save_jpeg_is_atomic_and_tagged(tmp_path):
    dest = tmp_path / "out.jpg"
    save_jpeg(np.full((12, 20, 3), 0.4, dtype=np.float32), dest, quality=90)
    leftovers = list(tmp_path.glob(".*partial*"))
    assert leftovers == []
    with Image.open(dest) as image:
        assert image.size == (20, 12)
        assert image.info.get("icc_profile")


def test_mac_display_p3_input_to_tagged_srgb_tiff(tmp_path):
    """Compare a real wide-gamut input profile with an independent matrix reference."""
    import tifffile
    from PIL import ImageCms
    from aos_engine.pipeline import save_tiff

    profile = Path("/System/Library/ColorSync/Profiles/Display P3.icc")
    if not profile.is_file():
        pytest.skip("Requires the system Display P3 profile")
    source = tmp_path / "p3.png"
    rgb = np.array([[[160, 95, 70], [80, 180, 130], [96, 96, 96], [230, 205, 190]]], dtype=np.uint8)
    Image.fromarray(rgb).save(source, icc_profile=profile.read_bytes())
    image = np.asarray(load_display_image(source), dtype=np.float64) / 255
    # Linear Display P3 to linear sRGB, both with D65 white.
    matrix = np.array([[1.22494, -.22494, 0], [-.042057, 1.042057, 0], [-.019638, -.078636, 1.098274]])
    linear = ((rgb / 255 + .055) / 1.055) ** 2.4
    srgb = np.clip(linear @ matrix.T, 0, 1)
    expected = np.where(srgb <= .0031308, srgb * 12.92, 1.055 * srgb ** (1 / 2.4) - .055)
    np.testing.assert_allclose(image, expected, atol=2 / 255)
    output = tmp_path / "print.tif"
    save_tiff(image, output)
    with tifffile.TiffFile(output) as tif:
        pixels = tif.asarray()
        embedded = tif.pages[0].tags[34675].value
        assert pixels.dtype == np.uint16
        assert "srgb" in ImageCms.getProfileName(ImageCms.ImageCmsProfile(io.BytesIO(embedded))).lower()
        np.testing.assert_allclose(pixels / 65535, expected, atol=2 / 255)


def test_grid_reuses_editor_jpeg_and_falls_back_when_missing(data_root, tmp_path, monkeypatch):
    preview = tmp_path / "screen.jpg"
    Image.new("RGB", (64, 40), "red").save(preview)
    engine = Engine(data_root)
    fid = _seed_engine(engine, A7III, preview)
    edited = tmp_path / "after.jpg"
    Image.new("RGB", (32, 32), "blue").save(edited)
    engine.db.execute("UPDATE predictions SET after_path=? WHERE frame_id=?", (str(edited), fid))
    calls = []
    def fallback(*args, **kwargs):
        calls.append(1)
        return str(preview)
    monkeypatch.setattr(engine, "_developed_preview", fallback)
    assert engine.screen_preview(fid) == str(edited) and not calls
    edited.unlink()
    assert engine.screen_preview(fid) == str(preview) and calls == [1]


def test_print_preserves_fine_color_detail_without_growing_web_previews(tmp_path):
    from PIL.JpegImagePlugin import get_sampling

    # Adjacent colors with similar JPEG luma lose their distinction in 4:2:0.
    pixels = np.empty((32, 32, 3), dtype=np.float32)
    pixels[:, ::2] = [0.98, 0.36, 0.22]
    pixels[:, 1::2] = [0.20, 0.70, 0.50]
    for quality, sampling in [(88, 2), (94, 2), (95, 0), (100, 0)]:
        path = tmp_path / f"{quality}.jpg"
        save_jpeg(pixels, path, quality=quality)
        with Image.open(path) as image:
            assert get_sampling(image) == sampling
            assert image.info["icc_profile"]
            if sampling == 0:
                assert np.abs(np.asarray(image) / 255 - pixels).mean() < 0.015


def test_prepare_detail_survives_disconnected_drive_and_rechecks_edits(client, tmp_path, monkeypatch):
    from shutil import copyfile
    from types import SimpleNamespace

    engine = client.app.state.engine
    auth = {"Authorization": "Bearer test-token"}
    raw = tmp_path / "original.ARW"
    copyfile(A7III, raw)
    screen = tmp_path / "screen.jpg"
    Image.new("RGB", (64, 40), (10, 15, 20)).save(screen)
    fid = _seed_engine(engine, raw, screen)
    hint = f"/frames/{fid}/detail"
    url = f"/shoots/sht_r/frames/{fid}/prepare-detail"
    full = f"/frames/{fid}/preview?tier=full"
    before = engine.prediction(fid)
    assert client.head(hint).status_code == client.post(url).status_code == 401
    assert client.post(url.replace("sht_r", "wrong"), headers=auth).status_code == 404
    with monkeypatch.context() as m:
        # Preview hints must not stat the RAW or its cloud sidecar.
        is_file = Path.is_file
        probed = []

        def check(path):
            if path in (raw, raw.with_suffix(".xmp")):
                probed.append(path)
            return is_file(path)
        m.setattr(Path, "is_file", check)
        assert client.head(hint, headers=auth).status_code == 204
        assert not probed
    assert not list((engine.root / "previews").rglob("*.jpg"))
    monkeypatch.setattr("aos_engine.service.shutil.disk_usage", lambda _: SimpleNamespace(free=12 * 1024**3))
    with monkeypatch.context() as m:
        m.setattr("aos_engine.service.shutil.disk_usage", lambda _: SimpleNamespace(free=8 * 1024**3))
        assert client.post(url, headers=auth).json() == {"state": "low_space"}
    result = client.post(url, headers=auth).json()
    assert result["state"] == "built"
    assert client.head(hint, headers=auth).status_code == 200
    jpeg = client.get(full, headers=auth).content
    assert len(jpeg) == result["bytes"]
    assert max(Image.open(io.BytesIO(jpeg)).size) == 2048
    assert raw.read_bytes() == A7III.read_bytes()
    raw.rename(tmp_path / "disconnected.ARW")
    assert client.post(url, headers=auth).json() == {"state": "cached", "bytes": len(jpeg)}
    assert client.get(full, headers=auth).content == jpeg
    assert engine.prediction(fid) == before
    engine.db.execute("UPDATE predictions SET crop_json=? WHERE frame_id=?", ('{"aspect":"1:1"}', fid))
    assert client.head(hint, headers=auth).status_code == 204
    assert client.post(url, headers=auth).json() == {"state": "offline"}
    assert client.get(full, headers=auth).content != jpeg


def test_detail_rejects_truncated_or_unsupported_previews(client, tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr("aos_engine.service.shutil.disk_usage", lambda _: SimpleNamespace(free=12 * 1024**3))
    engine = client.app.state.engine
    preview = tmp_path / "screen.jpg"
    Image.new("RGB", (64, 40)).save(preview)
    fid = _seed_engine(engine, A7III, preview)
    target = engine._preview_file(engine.get_frame(fid), 2048)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(preview.read_bytes()[:-2])
    assert not engine.detail_cached(fid)
    assert engine.prepare_detail("sht_r", fid)["state"] == "built"
    assert engine.detail_cached(fid)
    engine.clear_preview_cache()
    assert not engine.detail_cached(fid)
    engine.db.execute("UPDATE frames SET preview_only=1 WHERE id=?", (fid,))
    assert engine.prepare_detail("sht_r", fid)["state"] == "unsupported"


def test_interrupted_slider_uses_working_pixels_without_raw_decode_or_agent_writes(data_root, tmp_path, monkeypatch):
    from aos_photo.agent_session import catalog_preview, small_jpeg
    from aos_photo.proof import proof_sheet

    raw = tmp_path / "frame.ARW"
    raw.write_bytes(b"not a RAW")
    preview = tmp_path / "screen.jpg"
    Image.new("RGB", (80, 60), "blue").save(preview)
    engine = Engine(data_root)
    fid = _seed_engine(engine, raw, preview)
    frame = engine.get_frame(fid)
    folder = data_root / "linear"
    folder.mkdir(exist_ok=True)
    cache = folder / f"{fid}-white2-sat15360-orient-rgbcam-f32.npy"
    np.save(cache, np.full((96, 128, 3), .2, np.float32))
    monkeypatch.setattr("aos_engine.service.render_linear", lambda *a, **kw: pytest.fail("Decoded source"))
    assert engine._rerender(fid)
    stale = Path(engine.prediction(fid)["after_path"])
    old = stale.read_bytes()
    engine.override(fid, "Exposure2012", 1., individual=True, defer_preview=True, shoot_id="sht_r")
    assert engine.pending_review_bytes("other", fid) is None
    assert not engine.prediction(fid)["after_path"]
    first = catalog_preview(engine, frame, "catalog")
    assert first["_images"] != [small_jpeg(old)]
    proof = proof_sheet(engine, "sht_r")
    assert proof["frames"][0]["rendered"]
    assert stale.read_bytes() == old and not engine.prediction(fid)["after_path"]
    renders = []
    real = engine._render_review

    def publish(key):
        renders.append(key)
        return real(key)

    monkeypatch.setattr(engine, "_render_review", publish)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert set(pool.map(engine.screen_preview, [fid]*8)) == {str(stale)}
    assert renders == [fid]
    assert first["_images"] == [small_jpeg(stale.read_bytes())]
    assert proof_sheet(engine, "sht_r") == proof
    assert len(engine.db.query("SELECT * FROM overrides")) == 1
    assert not raw.with_suffix(".xmp").exists()


def test_pending_proof_refuses_missing_pixels_and_mid_render_changes(data_root, tmp_path, monkeypatch):
    from aos_photo.agent_session import catalog_preview
    from aos_photo.proof import proof_sheet

    raw = tmp_path / "offline.ARW"
    raw.write_bytes(b"placeholder")
    preview = tmp_path / "original.jpg"
    Image.new("RGB", (32, 32), "red").save(preview)
    engine = Engine(data_root)
    fid = _seed_engine(engine, raw, preview)
    frame = engine.get_frame(fid)
    monkeypatch.setattr("aos_engine.service.render_linear", lambda *a, **kw: pytest.fail("Decoded source"))
    with pytest.raises(ValueError):
        catalog_preview(engine, frame, "catalog")
    assert "No edited preview" in proof_sheet(engine, "sht_r")["frames"][0]["issues"]

    def change(key, control, amount):
        assert control == "studio_current"
        engine.override(fid, "Exposure2012", 1., individual=True, defer_preview=True, shoot_id="sht_r")
        return preview.read_bytes()

    monkeypatch.setattr(engine, "adjustment_proof", change)
    assert engine.pending_review_bytes("sht_r", fid) is None
    assert engine.prediction(fid)["after_path"] is None
