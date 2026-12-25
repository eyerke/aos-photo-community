"""Portrait Touch-Up: Soft Light identity, tapered delta islands, five tools, save-copy."""

import io
import json
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from aos_engine.lumen import (
    KEYCHAIN_SERVICE,
    caffeinate_command,
    keychain_read_command,
    retouch4me_payload,
    select_tier,
    unpack_layer_zip,
)
from aos_engine.retouch import (
    LAYER_FILES,
    TOOL_IDS,
    TOOL_LABELS,
    bake_recipe,
    build_layer_pack,
    composite_retouch_layers,
    decode_softlight_u8,
    encode_normal_island,
    enamel_mask,
    scale_softlight,
    skin_mask,
    smooth_skin_layer,
    soft_light_w3c,
)

TOKEN = {"Authorization": "Bearer test-token"}
SKIN = (200, 140, 120)


def test_soft_light_identity_is_bit_exact():
    rng = np.random.default_rng(1)
    base = rng.random(4096)
    out = soft_light_w3c(base, np.full_like(base, 0.5))
    assert np.array_equal(out, base)
    grid = np.linspace(0.0, 1.0, 256)
    assert np.array_equal(soft_light_w3c(grid, 0.5), grid)


def test_smooth_opacity_interpolates_around_neutral_gray():
    raw = np.array([0.42, 0.5, 0.66])
    for weight in (0.35, 0.70, 1.00):
        assert np.array_equal(scale_softlight(raw, weight), 0.5 + weight * (raw - 0.5))
    stored = np.array([110, 128, 150], dtype=np.uint8)
    decoded = decode_softlight_u8(stored)
    assert decoded[1] == 0.5
    scaled = scale_softlight(decoded, 0.35)
    assert scaled[1] == 0.5
    assert np.allclose(scaled, 0.5 + 0.35 * (decoded - 0.5))


def test_neutral_softlight_composite_keeps_base_bytes():
    rng = np.random.default_rng(2)
    base = rng.integers(0, 256, size=(24, 24, 3), dtype=np.uint8)
    layer = np.full((24, 24, 4), 128, dtype=np.uint8)
    layer[..., 3] = 255
    baked = composite_retouch_layers(base, [{"rgba": layer, "mode": "softLight", "opacity": 1.0}])
    assert np.array_equal(baked, base)
    baked_off = composite_retouch_layers(base, [{"rgba": layer, "mode": "softLight", "opacity": 0.35}])
    assert np.array_equal(baked_off, base)


def test_pore_grain_is_absent_from_the_softlight_map_and_non_skin_is_neutral():
    rng = np.random.default_rng(3)
    image = np.zeros((96, 96, 3), dtype=np.uint8)
    image[:] = SKIN
    noise = rng.normal(0.0, 7.0, size=(96, 96))
    high = noise - cv2.GaussianBlur(noise.astype(np.float64), (0, 0), 2.2)
    jitter = np.clip(image.astype(np.float64) + high[..., None], 0, 255).astype(np.uint8)
    assert np.any(skin_mask(jitter))
    face = {"index": 0, "bbox": (0, 0, 96, 96), "mouth": None, "eyes": None}
    layer = smooth_skin_layer(jitter, [face])
    gray = layer[..., 0].astype(np.float64)
    low = cv2.GaussianBlur(gray, (0, 0), 2.2)
    assert float(np.max(np.abs(gray[8:88, 8:88] - low[8:88, 8:88]))) <= 2.0
    blue = np.zeros_like(jitter)
    blue[:] = (20, 40, 180)
    neutral = smooth_skin_layer(blue, [face])
    assert np.all(neutral[..., :3] == 128)
    baked = composite_retouch_layers(jitter, [{"rgba": layer, "mode": "softLight", "opacity": 1.0}])
    base_hp = jitter.astype(np.float64) - cv2.GaussianBlur(jitter.astype(np.float64), (0, 0), 2.2)
    baked_hp = baked.astype(np.float64) - cv2.GaussianBlur(baked.astype(np.float64), (0, 0), 2.2)
    assert float(np.max(np.abs(base_hp[8:88, 8:88] - baked_hp[8:88, 8:88]))) <= 2.0


def test_mid_frequency_mottle_moves_the_softlight_map():
    image = np.zeros((128, 128, 3), dtype=np.uint8)
    image[:] = SKIN
    yy = np.arange(128)
    wave = (np.sin(yy / 6.0) * 14.0).astype(np.float64)
    image = np.clip(image.astype(np.float64) + wave[:, None, None], 0, 255).astype(np.uint8)
    face = {"index": 0, "bbox": (0, 0, 128, 128), "mouth": None, "eyes": None}
    layer = smooth_skin_layer(image, [face])
    assert float(np.std(layer[16:112, 16:112, 0].astype(np.float64))) > 1.0


def test_law2_outer_perimeter_converges():
    rng = np.random.default_rng(4)
    base = rng.integers(40, 180, size=(80, 80, 3), dtype=np.uint8)
    healed = np.clip(base.astype(np.int16) + 90, 0, 255).astype(np.uint8)
    mask = np.zeros((80, 80), dtype=np.uint8)
    cv2.circle(mask, (40, 40), 18, 1, -1)
    layer = encode_normal_island(base, healed, mask)
    dist = cv2.distanceTransform(mask, cv2.DIST_L2, 3)
    perimeter = (dist > 0) & (dist <= 3)
    delta = np.max(np.abs(layer[..., :3].astype(np.int16) - base.astype(np.int16)), axis=-1)
    assert float(np.max(delta[perimeter])) <= 2.0
    assert np.all(layer[..., 3][~ (dist > 0)] == 0)
    assert np.array_equal(layer[..., :3][dist == 0], base[dist == 0])
    outer = (dist > 0) & (dist <= 1)
    inner = dist >= 8
    assert float(np.mean(layer[..., 3][outer])) < float(np.mean(layer[..., 3][inner]))


def test_teeth_do_not_bleed_onto_lips_or_philtrum():
    image = np.zeros((90, 90, 3), dtype=np.uint8)
    image[:] = SKIN
    polygon = np.array([[30, 48], [60, 48], [58, 62], [32, 62]], dtype=np.int32)
    image[50:60, 34:56] = (235, 232, 220)
    image[40:47, 34:56] = (210, 120, 120)
    image[28:36, 40:52] = (245, 230, 220)
    enamel = enamel_mask(image, polygon)
    assert np.any(enamel)
    assert not np.any(enamel[40:47, 34:56])
    assert not np.any(enamel[28:36, 40:52])
    face = {"index": 0, "bbox": (10, 5, 70, 80), "mouth": polygon, "eyes": None}
    layer = build_layer_pack(image, [face])["WhiteTeeth.png"]
    lip = layer[40:47, 34:56]
    philtrum = layer[28:36, 40:52]
    assert np.all(lip[..., 3] == 0)
    assert np.all(philtrum[..., 3] == 0)
    assert np.array_equal(lip[..., :3], image[40:47, 34:56])
    assert np.array_equal(philtrum[..., :3], image[28:36, 40:52])


def test_pack_is_exactly_five_tools():
    image = np.zeros((64, 64, 3), dtype=np.uint8)
    image[:] = SKIN
    image[20:26, 18:24] = (220, 40, 40)
    image[8:40, 4:6] = (15, 15, 15)
    face = {"index": 0, "bbox": (0, 0, 64, 64), "mouth": None, "eyes": [(20, 24, 6, 3), (44, 24, 6, 3)]}
    pack = build_layer_pack(image, [face])
    assert tuple(pack) == LAYER_FILES
    assert TOOL_IDS == ("acne", "smooth", "teeth", "eyes", "flyaways")
    assert set(TOOL_LABELS) == set(TOOL_IDS)
    source = Path(__file__).resolve().parents[1].joinpath("aos_engine", "retouch.py").read_text(encoding="utf-8").lower()
    for banned in ("glasses glare", "red-eye", "face contour", "clothes wrinkle", "garment crease"):
        assert banned not in source
    baked = bake_recipe(image, pack, None)
    assert baked.shape == image.shape
    assert baked.dtype == np.uint8


def test_tier_selection_payload_and_keychain(monkeypatch):
    monkeypatch.delenv("RETOUCH4ME_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert select_tier() == "local"
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert select_tier() == "local"
    monkeypatch.setenv("RETOUCH4ME_API_TOKEN", "r4-test")
    assert select_tier() == "local"
    assert select_tier("local") == "local"
    payload = retouch4me_payload()
    assert payload["Layer"] == 1
    assert set(payload) >= {"Heal", "Dodge Burn", "Skin Tone", "White Teeth", "Eye Vessels", "Eye Brilliance", "Stray Hairs"}
    command = keychain_read_command("RETOUCH4ME_API_TOKEN")
    assert command[:3] == ["security", "find-generic-password", "-s"]
    assert KEYCHAIN_SERVICE in command
    assert caffeinate_command() is None or caffeinate_command()[0] == "caffeinate"


def test_layer_zip_unpacks_into_the_five_filenames():
    base = np.full((16, 16, 3), SKIN, dtype=np.uint8)
    heal = np.zeros((16, 16, 4), dtype=np.uint8)
    heal[..., :3] = base
    heal[4:8, 4:8, 3] = 255
    dodge = np.full((16, 16, 3), 128, dtype=np.uint8)
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w") as archive:
        _store_png(archive, "index=0&blendmode=normal&name=Heal.png", heal)
        _store_png(archive, "index=1&blendmode=softLight&name=Dodge Burn.png", dodge)
    pack = unpack_layer_zip(blob.getvalue(), base)
    assert set(pack) == set(LAYER_FILES)
    assert pack["DodgeBurn_SoftLight.png"].shape[:2] == base.shape[:2]


def _store_png(archive: zipfile.ZipFile, name: str, image: np.ndarray) -> None:
    if image.shape[-1] == 4:
        encoded = cv2.cvtColor(image, cv2.COLOR_RGBA2BGRA)
    else:
        encoded = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
    ok, buf = cv2.imencode(".png", encoded)
    assert ok
    archive.writestr(name, buf.tobytes())


def _insert_photo(engine, folder: Path) -> tuple[str, str, Path]:
    image = np.full((72, 64, 3), SKIN, dtype=np.uint8)
    image[30:38, 20:28] = (230, 30, 40)
    path = folder / "portrait.jpg"
    cv2.imwrite(str(path), cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    shoot_id = "sho_retouch"
    photo_id = "frm_retouch"
    engine.db.execute(
        "INSERT INTO shoots (id, name, path, status, frame_count, created_at) VALUES (?,?,?,?,?,?)",
        (shoot_id, "Touch-up fixture", str(folder), "ready", 1, "2026-10-24T00:00:00+00:00"),
    )
    engine.db.execute(
        """INSERT INTO frames (
            id, shoot_id, filename, path, file_size, width, height, preview_path, sort_index, pick, rating
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (photo_id, shoot_id, "portrait.jpg", str(path), path.stat().st_size, 64, 72, str(path), 0, 1, 5),
    )
    return shoot_id, photo_id, path


def test_save_retouched_copy_keeps_the_original(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AOS_RETOUCH_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("RETOUCH4ME_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    engine = client.app.state.engine
    shoot_id, photo_id, path = _insert_photo(engine, tmp_path)
    original = path.read_bytes()
    prepared = client.post(f"/photos/{photo_id}/retouch/prepare", headers=TOKEN, json={"provider": "local"})
    assert prepared.status_code == 200, prepared.text
    body = prepared.json()
    assert body["provider"] == "local"
    assert body["cost_usd"] == 0.0
    assert body["tools"] == ["Acne Removal", "Smooth Skin", "Whiten Teeth", "Eye Pop", "Hair Flyaways"]
    assert set(body["layers"]) == set(LAYER_FILES)
    info = {row["name"] for row in engine.db.query("PRAGMA table_info(photos)")}
    assert {"parent_photo_id", "is_retouched_copy", "retouch_recipe_json"} <= info
    layer = client.get(f"/photos/{photo_id}/retouch/layers/DodgeBurn_SoftLight.png", headers=TOKEN)
    assert layer.status_code == 200
    assert layer.headers["content-type"].startswith("image/png")
    missing = client.get(f"/photos/{photo_id}/retouch/layers/GlassesGlare.png", headers=TOKEN)
    assert missing.status_code == 404
    saved = client.post(
        f"/photos/{photo_id}/retouch/save-copy",
        headers=TOKEN,
        json={
            "face": "all",
            "format": "jpg",
            "recipe": {
                "acne": {"enabled": True, "amount": 80},
                "smooth": {"enabled": True, "amount": 70},
                "teeth": {"enabled": True, "amount": 60},
                "eyes": {"enabled": True, "amount": 55},
                "flyaways": {"enabled": True, "amount": 75},
            },
        },
    )
    assert saved.status_code == 200, saved.text
    payload = saved.json()
    assert payload["badge"] == "Retouched Copy"
    assert payload["original_untouched"] is True
    assert path.read_bytes() == original
    copy_path = Path(payload["path"])
    assert copy_path.name == "portrait_retouch_v1.jpg"
    assert copy_path.is_file()
    assert copy_path.resolve() != path.resolve()
    frames = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]
    copies = [frame for frame in frames if frame.get("is_retouched_copy")]
    assert len(copies) == 1
    assert copies[0]["badge"] == "Retouched Copy"
    assert copies[0]["parent_photo_id"] == photo_id
    versions = engine.db.query("SELECT * FROM photo_retouch_versions WHERE photo_id = ?", (photo_id,))
    assert len(versions) == 1
    assert json.loads(versions[0]["active_presets_json"])["acne"]["amount"] == 80
    batch = client.post(
        f"/shoots/{shoot_id}/retouch/batch",
        headers=TOKEN,
        json={"starred": True, "recipe": {"acne": {"enabled": True, "amount": 40}}},
    )
    assert batch.status_code == 200, batch.text
    assert batch.json()["count"] == 1
    assert path.read_bytes() == original
    assert len(list(path.parent.glob("portrait_retouch_v*.jpg"))) == 2
