from types import SimpleNamespace

import numpy as np
import pytest

from aos_engine import service

AUTH = {"Authorization": "Bearer test-token"}


def test_selective_cleanup(client, data_root):
    files = ["linear/frm_a-sat15360-orient-rgbcam-f32.npy", "renders/edit.jpg",
             "previews/thumb.jpg", "exports/photo.jpg", "linear/other.npy"]
    for name in files:
        (data_root / name).write_bytes(b"sample")
    usage = client.get("/settings", headers=AUTH).json()
    assert usage["linear_cache_bytes"] == 6
    assert usage["preview_cache_bytes"] == 18
    endpoint = "/cache/clear?linear_only=true"
    assert client.post(endpoint).status_code == 401
    response = client.post(endpoint, headers=AUTH)
    assert response.json() == {"removed": 1, "freed_bytes": 6}
    assert not (data_root / files[0]).exists()
    assert all((data_root / name).read_bytes() == b"sample" for name in files[1:])
    assert client.get("/settings", headers=AUTH).json()["linear_cache_bytes"] == 0


@pytest.mark.parametrize("state", ["low", "failed", "corrupt"])
def test_optional_cache_never_blocks_development(data_root, monkeypatch, state):
    engine = service.Engine(data_root)
    image = np.ones((12, 14, 3), dtype=np.float32)
    monkeypatch.setattr(service, "render_linear", lambda *args, **kwargs: image)
    monkeypatch.setattr(service.shutil, "disk_usage", lambda *args: SimpleNamespace(free=1024 if state == "low" else 2**38))
    cache = data_root / "linear/frm_a-sat15360-orient-rgbcam-f32.npy"
    if state == "corrupt":
        cache.write_bytes(b"bad")
    if state == "failed":
        def fail(path, _image):
            path.write_bytes(b"partial")
            raise OSError("No space left")
        monkeypatch.setattr(service.np, "save", fail)
    assert np.array_equal(engine._linear({"id": "frm_a", "path": "test.ARW"}), image)
    if state == "corrupt":
        assert np.array_equal(np.load(cache), image)
    else:
        assert not list(cache.parent.iterdir())


def test_jpeg_cache_roundtrip_and_budget(data_root, tmp_path):
    from PIL import Image
    from aos_engine.raw_decode import render_linear
    engine = service.Engine(data_root)
    source = tmp_path / "color.jpg"
    pixels = np.arange(256 * 80 * 3, dtype=np.uint8).reshape(80, 256, 3)
    Image.fromarray(pixels).save(source, quality=95)
    frame = dict(id="frm_color", path=str(source), filename=source.name)
    expected = render_linear(source, long_side=1400)
    engine.working_limit = pixels.nbytes + 256
    assert np.array_equal(engine._linear(frame), expected)
    used = engine.cache_bytes(("linear",))
    assert 0 < used < expected.nbytes / 3
    assert np.array_equal(engine._linear({**frame, "id":"frm_second"}), expected)
    assert engine.cache_bytes(("linear",)) == used
    source.unlink()
    assert np.array_equal(engine._linear(frame), expected)
    assert engine.clear_preview_cache(linear_only=True) == {"removed":1, "freed_bytes":used}
    assert engine.cache_bytes(("linear",)) == 0


def test_legacy_jpeg_float_cache_remains_readable_offline(data_root):
    engine = service.Engine(data_root)
    image = np.ones((10, 10, 3), dtype=np.float32)
    np.save(data_root / "linear/frm_old-sat15360-orient-rgbcam-f32.npy", image)
    engine.working_limit = 0
    assert np.array_equal(engine._linear(dict(id="frm_old", path="offline.jpg")), image)


def test_offline_sony_cache_refreshes_on_reconnect(data_root, tmp_path, monkeypatch):
    engine = service.Engine(data_root)
    path = tmp_path/"portrait.ARW"
    frame = dict(id="frm_sony", path=str(path), filename=path.name)
    prior = np.ones((8, 8, 3), np.float32)
    corrected = prior*.63
    legacy = data_root/"linear/frm_sony-sat15360-orient-rgbcam-f32.npy"
    np.save(legacy, prior)
    assert np.array_equal(engine._linear(frame), prior)
    path.touch()
    monkeypatch.setattr(service, "render_linear", lambda *_args, **_kwargs: corrected)
    assert np.array_equal(engine._linear(frame), corrected)
    path.unlink()
    assert np.array_equal(engine._linear(frame, cache_only=True), corrected)
    assert legacy.exists()
    assert engine.clear_preview_cache(linear_only=True)["removed"] == 2
