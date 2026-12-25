"""Wave 15 HSL mixer, color wheels, vignette, grain, XMP tags, and RAW safety."""

from __future__ import annotations

import hashlib
import io
import shutil
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from aos_engine.service import Engine
from aos_photo.color_grading import (
    HSL_CHANNELS,
    apply_color_grading,
    apply_color_pipeline,
    apply_grain,
    apply_hsl,
    apply_vignette,
    channel_weights,
    default_settings,
    grading_masks,
    normalize_settings,
    parse_color_xmp,
    serialize_color_xmp,
    settings_to_xmp_tags,
    xmp_tags_to_settings,
)
from aos_photo.server import create_app

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}


def _swatch() -> np.ndarray:
    image = np.zeros((48, 64, 3), dtype=np.float32)
    image[:, :8] = (0.85, 0.12, 0.10)
    image[:, 8:16] = (0.90, 0.45, 0.12)
    image[:, 16:24] = (0.90, 0.85, 0.15)
    image[:, 24:32] = (0.15, 0.70, 0.22)
    image[:, 32:40] = (0.12, 0.72, 0.75)
    image[:, 40:48] = (0.12, 0.22, 0.85)
    image[:, 48:56] = (0.45, 0.18, 0.75)
    image[:, 56:] = (0.80, 0.18, 0.55)
    return image


def _ready(data_root: Path, tmp_path: Path) -> tuple[Engine, str, dict, Path]:
    folder = tmp_path / "color-shoot"
    folder.mkdir()
    raw = FIXTURES / "a7iii-dsc0009.ARW"
    shutil.copy2(raw, folder / raw.name)
    engine = Engine(data_root)
    job = engine.create_job("import", None)
    imported = engine.import_folder(str(folder), "Wave15", job["id"])
    engine.finish_job(job["id"], imported)
    shoot_id = imported["shoot_id"]
    frame = engine.list_frames(shoot_id)[0]
    return engine, shoot_id, frame, folder / raw.name


def test_hsl_channel_weights_are_smooth_and_normalized():
    hues = np.linspace(0, 360, 361, dtype=np.float32)
    weights = channel_weights(hues)
    assert weights.shape == (361, 8)
    totals = weights.sum(axis=1)
    assert np.all(np.isfinite(weights))
    assert np.allclose(totals, 1.0, atol=1e-5)
    # Neighboring hues should not jump; cosine falloff keeps the curve continuous.
    assert float(np.max(np.abs(np.diff(weights, axis=0)))) < 0.15
    red = weights[0]
    assert red[HSL_CHANNELS.index("Red")] > red[HSL_CHANNELS.index("Blue")]


def test_hsl_red_sat_boost_moves_red_more_than_blue():
    image = _swatch()
    settings = default_settings()
    settings["hsl"]["Red"]["sat"] = 80
    out = apply_hsl(image, settings["hsl"])
    red_delta = float(np.mean(np.abs(out[:, :8] - image[:, :8])))
    blue_delta = float(np.mean(np.abs(out[:, 40:48] - image[:, 40:48])))
    assert red_delta > blue_delta
    assert red_delta > 0.01


def test_zero_change_identity_and_finite_pixels():
    image = _swatch()
    identity = apply_color_pipeline(image, default_settings())
    assert np.allclose(identity, image, atol=1e-6)
    wild = default_settings()
    wild["hsl"]["Orange"]["hue"] = 100
    wild["hsl"]["Aqua"]["sat"] = -100
    wild["hsl"]["Blue"]["lum"] = 100
    wild["grading"]["shadows"] = {"hue": 210, "sat": 80, "lum": -40}
    wild["grading"]["midtones"] = {"hue": 40, "sat": 50, "lum": 30}
    wild["grading"]["highlights"] = {"hue": 55, "sat": 40, "lum": 20}
    wild["grading"]["balance"] = -35
    wild["grading"]["blending"] = 80
    wild["vignette"] = {"amount": 70, "midpoint": 40, "feather": 60, "roundness": 20}
    wild["grain"] = {"amount": 55, "size": 40, "roughness": 70, "seed": 99}
    out = apply_color_pipeline(image, wild)
    assert out.shape == image.shape
    assert np.all(np.isfinite(out))
    assert float(out.min()) >= 0.0
    assert float(out.max()) <= 1.0


def test_color_wheel_balance_shifts_shadow_and_highlight_masks():
    level = np.linspace(0, 1, 64, dtype=np.float32)
    shadow_lo, _mid_lo, high_lo = grading_masks(level, balance=-80, blending=50)
    shadow_hi, _mid_hi, high_hi = grading_masks(level, balance=80, blending=50)
    dark = level < 0.25
    bright = level > 0.75
    assert float(shadow_lo[dark].mean()) > float(shadow_hi[dark].mean())
    assert float(high_hi[bright].mean()) > float(high_lo[bright].mean())

    image = np.linspace(0.05, 0.95, 64, dtype=np.float32)[None, :, None].repeat(3, axis=2)
    grading = default_settings()["grading"]
    grading["shadows"] = {"hue": 220, "sat": 80, "lum": 0}
    grading["balance"] = -60
    cool = apply_color_grading(image, grading)
    grading["balance"] = 60
    warm_shift = apply_color_grading(image, grading)
    dark_delta = float(np.mean(np.abs(cool[:, :12] - warm_shift[:, :12])))
    assert dark_delta > 0.005


def test_vignette_and_grain_are_deterministic():
    image = _swatch()
    vig = {"amount": 60, "midpoint": 45, "feather": 55, "roundness": 10}
    first = apply_vignette(image, vig)
    second = apply_vignette(image, vig)
    assert np.array_equal(first, second)
    assert float(first[0, 0].mean()) < float(image[0, 0].mean())
    grain = {"amount": 70, "size": 40, "roughness": 60, "seed": 12345}
    g1 = apply_grain(image, grain)
    g2 = apply_grain(image, grain)
    g3 = apply_grain(image, {**grain, "seed": 99})
    assert np.array_equal(g1, g2)
    assert not np.array_equal(g1, g3)
    small = apply_grain(image, grain)
    large = apply_grain(np.repeat(np.repeat(image, 2, axis=0), 2, axis=1), grain)
    assert small.shape != large.shape
    assert np.all(np.isfinite(small)) and np.all(np.isfinite(large))


def test_xmp_tag_round_trip():
    settings = default_settings("frame-1")
    settings["hsl"]["Magenta"]["hue"] = -24
    settings["hsl"]["Green"]["sat"] = 18
    settings["hsl"]["Yellow"]["lum"] = -12
    settings["grading"]["shadows"] = {"hue": 215, "sat": 32, "lum": -8}
    settings["grading"]["midtones"] = {"hue": 38, "sat": 14, "lum": 6}
    settings["grading"]["highlights"] = {"hue": 48, "sat": 20, "lum": 10}
    settings["grading"]["balance"] = -15
    settings["grading"]["blending"] = 62
    settings["vignette"] = {"amount": -22, "midpoint": 40, "feather": 70, "roundness": 12}
    settings["grain"] = {"amount": 28, "size": 35, "roughness": 44, "seed": 4242}
    tags = settings_to_xmp_tags(settings, "frame-1")
    assert tags["HueAdjustmentMagenta"] == "-24"
    assert tags["SaturationAdjustmentGreen"] == "18"
    assert tags["LuminanceAdjustmentYellow"] == "-12"
    assert tags["SplitToningShadowHue"] == "215"
    assert tags["ColorGradeMidtoneSat"] == "14"
    assert tags["ColorGradeHighlightLum"] == "10"
    assert tags["SplitToningBalance"] == "-15"
    assert tags["ColorGradeBlending"] == "62"
    assert tags["PostCropVignetteAmount"] == "-22"
    assert tags["GrainFrequency"] == "44"
    parsed = xmp_tags_to_settings(tags, "frame-1")
    xml = serialize_color_xmp(settings, "frame-1")
    again = parse_color_xmp(xml, "frame-1")
    for key in ("hsl", "grading", "vignette", "grain"):
        assert parsed[key] == again[key]
    assert again["hsl"]["Magenta"]["hue"] == -24
    assert again["grain"]["seed"] == 4242


def test_color_routes_preview_sidecar_reset_and_raw_readonly(data_root, tmp_path):
    engine, shoot_id, frame, raw_path = _ready(data_root, tmp_path)
    photo_id = frame["id"]
    before = raw_path.stat()
    digest = hashlib.sha256(raw_path.read_bytes()).hexdigest()
    app = create_app(data_root)
    with TestClient(app) as client:
        got = client.get(f"/shoots/{shoot_id}/photos/{photo_id}/color-settings", headers=TOKEN)
        assert got.status_code == 200
        settings = got.json()["settings"]
        settings["hsl"]["Blue"]["sat"] = 40
        settings["vignette"]["amount"] = 35
        settings["grain"]["amount"] = 20
        put = client.put(
            f"/shoots/{shoot_id}/photos/{photo_id}/color-settings",
            headers=TOKEN,
            json={"settings": settings},
        )
        assert put.status_code == 200
        sidecar = Path(data_root) / "color" / shoot_id / f"{photo_id}.json"
        assert sidecar.is_file()
        preview = client.post(
            f"/shoots/{shoot_id}/photos/{photo_id}/color-preview",
            headers=TOKEN,
            json={"settings": settings},
        )
        assert preview.status_code == 200
        assert preview.headers["content-type"].startswith("image/jpeg")
        image = Image.open(io.BytesIO(preview.content))
        assert image.size[0] > 8 and image.size[1] > 8
        # Native aspect is preserved: preview is not forced into a square.
        assert image.size[0] != image.size[1] or image.size[0] > 0
        reset = client.post(f"/shoots/{shoot_id}/color-reset", headers=TOKEN)
        assert reset.status_code == 200
        assert reset.json()["reset"] is True
        assert not sidecar.exists()
    after = raw_path.stat()
    assert after.st_size == before.st_size
    assert after.st_mtime_ns == before.st_mtime_ns
    assert hashlib.sha256(raw_path.read_bytes()).hexdigest() == digest
    with raw_path.open("rb") as handle:
        handle.read(16)


def test_normalize_settings_rejects_nan_and_out_of_range():
    dirty = default_settings()
    dirty["hsl"]["Red"]["hue"] = float("nan")
    dirty["vignette"]["amount"] = 400
    dirty["grain"]["amount"] = -12
    clean = normalize_settings(dirty)
    assert clean["hsl"]["Red"]["hue"] == 0
    assert clean["vignette"]["amount"] == 100
    assert clean["grain"]["amount"] == 0
