"""Auto-straighten, smart crop, intensity, Match Look, starter presets, local masks."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np
import pytest

from aos_engine.auto_geometry import detect_straighten, smart_crop
from aos_engine.geometry import crop_fractions
from aos_engine.intensity import apply_intensity_rows, parse_intensity, scale_value
from aos_engine.local_masks import apply_local_adjustments, halo_score, subject_mask
from aos_engine.match_look import match_targets, tonal_stats
from aos_engine.presets import starter_presets
from aos_engine.xmp import parse_xmp_sliders, read_lightroom_sidecar, render_xmp

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}
STARTER_NAMES = {"Clean Editorial", "Warm Film", "True-to-Life Wedding", "Crisp Monochrome"}
BANNED_NAMES = ("Eric", "Yerke", "client")


def _wait(client, job_id: str, timeout: float = 240) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        if last.get("status") in {"done", "error", "cancelled"}:
            return last
        time.sleep(0.4)
    raise AssertionError(f"job timed out: {last}")


def _horizon(tilt_deg: float, height: int = 240, width: int = 360) -> np.ndarray:
    image = np.zeros((height, width, 3), dtype=np.uint8)
    image[:] = (40, 70, 120)
    yy, xx = np.mgrid[:height, :width]
    cy = height * 0.55
    line = cy + math.tan(math.radians(tilt_deg)) * (xx - width / 2.0)
    image[yy > line] = (50, 90, 40)
    for x in range(width):
        y = int(round(cy + math.tan(math.radians(tilt_deg)) * (x - width / 2.0)))
        image[max(0, y - 1) : min(height, y + 2), x] = (230, 230, 230)
    for x in (40, 180, 320):
        if x + 2 <= width:
            image[:, x : x + 2] = (20, 20, 20)
    return image


def _face_inside(crop: dict, bbox: list[float], *, hair: float = 0.38, chin: float = 0.20) -> bool:
    x, y, w, h = bbox
    left = max(0.0, x - 0.14 * w)
    top = max(0.0, y - hair * h)
    right = min(1.0, x + w + 0.14 * w)
    bottom = min(1.0, y + h + chin * h)
    return (
        left >= crop["left"] - 1e-3
        and top >= crop["top"] - 1e-3
        and right <= crop["right"] + 1e-3
        and bottom <= crop["bottom"] + 1e-3
    )


def test_straighten_corrects_a_tilted_horizon_and_leaves_a_level_one():
    tilted = detect_straighten(_horizon(3.0))
    assert tilted["apply"] is True
    assert tilted["angle"] == pytest.approx(-3.0, abs=0.45)
    assert -7.0 <= tilted["angle"] <= 7.0
    level = detect_straighten(_horizon(0.0))
    assert level["apply"] is False
    assert level["angle"] == 0.0
    opposite = detect_straighten(_horizon(-4.0))
    assert opposite["apply"] is True
    assert opposite["angle"] == pytest.approx(4.0, abs=0.5)


def test_straighten_clamps_and_survives_tiny_nan_and_portrait_frames():
    steep = detect_straighten(_horizon(8.5))
    assert abs(steep["angle"]) <= 7.0
    tiny = detect_straighten(np.zeros((5, 7, 3), dtype=np.uint8))
    assert tiny["apply"] is False
    nan = detect_straighten(np.full((48, 64, 3), np.nan, dtype=np.float32))
    assert nan["angle"] == 0.0
    portrait = detect_straighten(_horizon(2.5, height=360, width=220))
    assert portrait["apply"] is True
    assert portrait["angle"] < 0


def test_smart_crop_keeps_heads_and_chins_for_every_preset():
    image = np.full((400, 600, 3), 90, dtype=np.uint8)
    bbox = [0.62, 0.12, 0.18, 0.24]
    faces = [{"bbox": bbox}]
    for preset in ("rule-of-thirds", "headshot", "4:5", "3:2", "1:1"):
        result = smart_crop(image, preset=preset, faces=faces)
        crop = result["crop"]
        assert crop is not None
        assert 0.0 <= crop["left"] < crop["right"] <= 1.0
        assert 0.0 <= crop["top"] < crop["bottom"] <= 1.0
        assert result["heads_kept"] is True
        assert _face_inside(crop, bbox)
        width = crop["right"] - crop["left"]
        height = crop["bottom"] - crop["top"]
        if preset == "1:1":
            assert abs((width * 600) / max(height * 400, 1e-6) - 1.0) < 0.08
        if preset == "4:5":
            ratio = (width * 600) / max(height * 400, 1e-6)
            assert abs(ratio - 0.8) < 0.12 or abs(ratio - 1.25) < 0.12


def test_smart_crop_without_faces_and_on_tiny_portrait_landscape():
    landscape = smart_crop(np.full((120, 200, 3), 40, dtype=np.uint8), preset="1:1", faces=[])
    assert landscape["faces"] == 0
    assert landscape["crop"]["right"] - landscape["crop"]["left"] < 0.99
    portrait = smart_crop(np.full((200, 120, 3), 40, dtype=np.uint8), preset="3:2", faces=[])
    box = portrait["crop"]
    assert box["bottom"] - box["top"] > 0.2
    tiny = smart_crop(np.full((8, 8, 3), 10, dtype=np.uint8), preset="headshot", faces=[])
    assert tiny["crop"]["right"] > tiny["crop"]["left"]
    edge = smart_crop(
        np.full((300, 300, 3), 70, dtype=np.uint8),
        preset="4:5",
        faces=[{"bbox": [0.02, 0.04, 0.20, 0.26]}],
    )
    assert edge["heads_kept"] is True
    assert _face_inside(edge["crop"], [0.02, 0.04, 0.20, 0.26])


def test_intensity_scales_from_neutral_and_rejects_nan():
    assert parse_intensity(None) == 1.0
    assert parse_intensity(0.5) == 0.5
    assert parse_intensity(2.0) == 1.5
    with pytest.raises(ValueError):
        parse_intensity(float("nan"))
    with pytest.raises(ValueError):
        parse_intensity(float("inf"))
    assert scale_value("Exposure2012", 1.0, 0.0) == 0.0
    assert scale_value("Exposure2012", 1.0, 0.5) == pytest.approx(0.5)
    assert scale_value("Exposure2012", 1.0, 1.25) == pytest.approx(1.25)
    assert scale_value("Exposure2012", 8.0, 1.5) == 5.0
    warm = scale_value("Temperature", 6500, 0.5, as_shot_temp=5500)
    assert 5500 < warm < 6500
    rows = [
        {"name": "Exposure2012", "predicted": 1.0, "value": 1.0, "source": "preset", "band_lo": -5, "band_hi": 5},
        {"name": "Contrast2012", "predicted": 40, "value": 22, "source": "manual-after", "override": 22, "band_lo": -100, "band_hi": 100},
    ]
    apply_intensity_rows(rows, 0.5, as_shot_temp=5500, as_shot_tint=0)
    assert rows[0]["value"] == pytest.approx(0.5)
    assert rows[1]["value"] == 22


def test_match_look_moves_a_dark_cool_frame_toward_a_warm_reference():
    reference = np.zeros((48, 48, 3), dtype=np.float32)
    reference[:] = (0.72, 0.56, 0.38)
    target = np.zeros((48, 48, 3), dtype=np.float32)
    target[:] = (0.28, 0.30, 0.36)
    stats = tonal_stats(reference)
    assert stats["mean_luma"] > tonal_stats(target)["mean_luma"]
    targets = match_targets(reference, target, {"Exposure2012": 0.0, "Temperature": 5500, "Tint": 0})
    assert targets["Exposure2012"] > 0.2
    assert targets["Temperature"] > 5500
    assert -5.0 <= targets["Exposure2012"] <= 5.0
    dirty = np.full((16, 16, 3), np.nan, dtype=np.float32)
    safe = match_targets(dirty, target, {})
    assert all(math.isfinite(value) for value in safe.values())


def test_starter_presets_are_mit_safe_and_distinct():
    presets = starter_presets()
    names = {item["display_name"] for item in presets}
    assert names == STARTER_NAMES
    ids = {item["id"] for item in presets}
    assert ids == {"clean-editorial", "warm-film", "true-to-life-wedding", "crisp-monochrome"}
    bases = [tuple(sorted((k, str(v)) for k, v in item["base_preset"].items())) for item in presets]
    assert len(set(bases)) == 4
    blob = json.dumps(presets)
    for banned in BANNED_NAMES:
        assert banned not in blob
    mono = next(item for item in presets if item["id"] == "crisp-monochrome")
    assert mono["color_mode"] == "bw"
    assert float(mono["base_preset"]["Saturation"]) == -100


def test_local_masks_are_finite_halo_light_and_safe_without_faces():
    rgb = np.full((90, 140, 3), 0.42, dtype=np.float32)
    rgb[22:58, 48:86] = (0.74, 0.56, 0.46)
    faces = [{"bbox": [0.34, 0.24, 0.28, 0.40]}]
    out = apply_local_adjustments(rgb, {"subject": 0.35, "background": 0.25, "skin": 0.3}, faces=faces)
    assert out.shape == rgb.shape
    assert np.isfinite(out).all()
    assert float(out.mean()) != float(rgb.mean())
    mask = subject_mask(rgb, faces)
    assert halo_score(rgb, out, mask) < 0.08
    blank = apply_local_adjustments(np.full((32, 32, 3), 0.5, dtype=np.float32), faces=[])
    assert np.isfinite(blank).all()
    tiny = apply_local_adjustments(np.zeros((3, 4, 3), dtype=np.float32), faces=[])
    assert tiny.shape == (3, 4, 3)
    dirty = np.full((20, 20, 3), np.inf, dtype=np.float32)
    cleaned = apply_local_adjustments(dirty, faces=[])
    assert np.isfinite(cleaned).all()


def test_skin_smoothing_bounds_work_and_preserves_edges(monkeypatch):
    import cv2

    bilateral = cv2.bilateralFilter
    calls = []

    def bounded(pixels, **options):
        # Automatic diameter used to grow into hundreds of pixels at export.
        assert 0 < options["d"] <= 15
        calls.append(pixels.shape)
        return bilateral(pixels, **options)

    monkeypatch.setattr(cv2, "bilateralFilter", bounded)
    skin_only = {"subject": 0, "background": 0, "skin": .71}
    for width in (1400, 6000):
        rgb = np.full((64, width, 3), .1, dtype=np.float32)
        mid = width // 2
        rgb[:, :mid] = (.74, .56, .46)
        rgb[:, :mid:2] += .02
        original = rgb.copy()
        faces = [{"bbox": [0, 0, .5, 1]}]
        out = apply_local_adjustments(rgb, skin_only, faces)
        np.testing.assert_array_equal(rgb, original)
        assert out[:, :mid-8, 1].std() < rgb[:, :mid-8, 1].std()
        assert out[:, mid-1, 0].min() > .73
        np.testing.assert_allclose(out[:, mid:], rgb[:, mid:], atol=.002)
    assert len(calls) == 2
    apply_local_adjustments(rgb, {**skin_only, "skin": 0, "subject": .4}, faces)
    apply_local_adjustments(np.zeros_like(rgb), skin_only, faces)
    assert len(calls) == 2


def test_xmp_round_trip_writes_straighten_and_crop_edges():
    recipe = {
        "aspect": "free",
        "angle": -2.5,
        "crop": {"left": 0.1, "top": 0.08, "right": 0.9, "bottom": 0.94},
        "user": True,
    }
    fractions = crop_fractions(600, 400, recipe)
    assert fractions["HasCrop"] is True
    assert fractions["StraightenAngle"] == -2.5
    text = render_xmp(
        {
            "Exposure2012": 0.2,
            "CropAngle": fractions["CropAngle"],
            "StraightenAngle": fractions["StraightenAngle"],
            "CropLeft": fractions["CropLeft"],
            "CropTop": fractions["CropTop"],
            "CropRight": fractions["CropRight"],
            "CropBottom": fractions["CropBottom"],
            "HasCrop": True,
        },
        {},
        "clean-editorial@1.0.0",
        "prd-geo",
    )
    parsed = parse_xmp_sliders(text)
    assert parsed["HasCrop"] == "True"
    assert parsed["CropAngle"] == "-2.50"
    assert parsed["StraightenAngle"] == "-2.50"
    assert parsed["CropLeft"] == "0.100000"
    sidecar = Path("/tmp/aos-beat-imagen-roundtrip.xmp")
    sidecar.write_text(text, encoding="utf-8")
    again = read_lightroom_sidecar(sidecar)
    assert again is not None
    assert abs(again["recipe"]["angle"] + 2.5) < 1e-6
    assert again["recipe"]["crop"]["left"] == pytest.approx(0.1, abs=1e-5)


def test_api_straighten_crop_intensity_match_presets_and_masks(client):
    listed = client.get("/presets", headers=TOKEN).json()["presets"]
    names = {item.get("display_name") or item.get("name") for item in listed}
    assert STARTER_NAMES <= names
    blob = json.dumps(listed)
    banned = " ".join(("Eric", "Yerke"))
    assert banned not in blob

    created = client.post("/shoots", headers=TOKEN, json={"path": str(FIXTURES), "name": "beat-imagen"})
    assert created.status_code == 200, created.text
    imported = _wait(client, created.json()["job_id"])
    assert imported["status"] == "done", imported
    assert imported["result"]["imported"] >= 2
    shoot_id = imported["result"]["shoot_id"]
    frames = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]
    assert len(frames) >= 2
    frame_id = frames[0]["id"]
    other_id = frames[1]["id"]

    edited = _wait(
        client,
        client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset": "clean-editorial", "intensity": 1.0}).json()["job_id"],
    )
    assert edited["status"] == "done", edited
    assert edited["result"]["intensity"] == 1.0

    before = client.get(f"/frames/{frame_id}", headers=TOKEN).json()["prediction"]
    exposure_full = next(row for row in before["sliders"] if row["name"] == "Exposure2012")
    half = client.post(f"/shoots/{shoot_id}/intensity", headers=TOKEN, json={"intensity": 0.5})
    assert half.status_code == 200, half.text
    mid = client.get(f"/frames/{frame_id}", headers=TOKEN).json()["prediction"]
    exposure_half = next(row for row in mid["sliders"] if row["name"] == "Exposure2012")
    assert exposure_half["predicted"] == exposure_full["predicted"]
    assert exposure_half["value"] == pytest.approx(0.5 * float(exposure_full["predicted"]), abs=0.03)
    pushed = client.post(f"/shoots/{shoot_id}/intensity", headers=TOKEN, json={"intensity": 1.25})
    assert pushed.status_code == 200
    high = next(
        row
        for row in client.get(f"/frames/{frame_id}", headers=TOKEN).json()["prediction"]["sliders"]
        if row["name"] == "Exposure2012"
    )
    assert abs(float(high["value"])) >= abs(float(exposure_half["value"])) - 1e-6
    bad = client.post(f"/shoots/{shoot_id}/intensity", headers=TOKEN, json={"intensity": "nan"})
    assert bad.status_code == 400

    client.post(f"/shoots/{shoot_id}/intensity", headers=TOKEN, json={"intensity": 1.0})
    straightened = client.post(f"/shoots/{shoot_id}/frames/{frame_id}/auto-straighten", headers=TOKEN)
    assert straightened.status_code == 200, straightened.text
    body = straightened.json()
    assert -7.0 <= float(body["angle"]) <= 7.0
    batch = client.post(f"/shoots/{shoot_id}/auto-straighten", headers=TOKEN, json={})
    assert batch.status_code == 200
    assert batch.json()["count"] == len(frames)

    cropped = client.post(
        f"/shoots/{shoot_id}/frames/{frame_id}/smart-crop",
        headers=TOKEN,
        json={"preset": "4:5"},
    )
    assert cropped.status_code == 200, cropped.text
    crop = cropped.json()["crop"]
    assert crop["right"] > crop["left"]
    pred = client.get(f"/frames/{frame_id}", headers=TOKEN).json()["prediction"]
    assert pred["crop"]["user"] is True
    assert pred["crop"]["crop"]["right"] == crop["right"]

    written = client.post(f"/shoots/{shoot_id}/write-xmp", headers=TOKEN, json={"beside": False})
    assert written.status_code == 200
    sidecar = Path(written.json()["files"][0])
    text = sidecar.read_text(encoding="utf-8")
    parsed = parse_xmp_sliders(text)
    assert parsed.get("HasCrop") == "True"
    assert "CropLeft" in parsed and "CropTop" in parsed
    assert "StraightenAngle" in parsed or "CropAngle" in parsed
    again = read_lightroom_sidecar(sidecar)
    assert again is not None
    assert again["recipe"]["crop"] is not None

    matched = client.post(
        f"/shoots/{shoot_id}/match-look",
        headers=TOKEN,
        json={"reference_id": frame_id, "frame_ids": [other_id]},
    )
    assert matched.status_code == 200, matched.text
    assert matched.json()["count"] == 1
    target = matched.json()["frames"][0]["sliders"]
    assert -5.0 <= target["Exposure2012"] <= 5.0
    assert 2000 <= target["Temperature"] <= 50000

    local = client.post(
        f"/shoots/{shoot_id}/frames/{frame_id}/local-adjust",
        headers=TOKEN,
        json={"subject": 0.2, "background": 0.15, "skin": 0.2},
    )
    assert local.status_code == 200, local.text
    assert local.json()["local"]["subject"] == 0.2
    stored = client.get(f"/frames/{frame_id}", headers=TOKEN).json()["prediction"]
    assert stored["local"]["background"] == 0.15

    missing = client.post(f"/shoots/{shoot_id}/match-look", headers=TOKEN, json={})
    assert missing.status_code == 400
