import ctypes
import json
import subprocess

from PIL import Image
from aos_photo import apple

AUTH = {"Authorization": "Bearer test-token"}


def test_native_features_are_optional_and_authenticated(client, monkeypatch):
    monkeypatch.setattr(apple, "_bridge", lambda: None)
    monkeypatch.setattr(apple, "_finder", lambda: False)
    assert client.get("/native/features").status_code == 401
    assert client.get("/native/features", headers=AUTH).json() == {"vision": False, "finder": False}
    for action in ["apple-vision", "reveal"]:
        url = "/frames/f/" + action
        assert client.post(url).status_code == 401
        assert client.post(url, headers=AUTH).status_code == 503


def test_vision_bounded_preview_clean_results_and_no_writes(client, tmp_path, monkeypatch):
    image = tmp_path / "test.jpg"
    Image.new("RGB", (4096, 2048)).save(image)
    engine = client.app.state.engine
    monkeypatch.setattr(engine, "full_preview", lambda fid: image if fid == "f" else None)

    def detect(rgb, width, height, output, capacity):
        assert (width, height) == (2048, 1024)
        assert len(rgb) == width * height * 3
        data = json.dumps({"labels":["water_body","water body","adult"],"text":[
            " Alex  & Jamie ", "ALEX & JAMIE", "a"*81, "St., Garden", "###", "0123"]}).encode()
        ctypes.memmove(output, data, len(data))
        return len(data)
    monkeypatch.setattr(apple, "_bridge", lambda: detect)
    url = "/frames/f/apple-vision"
    assert client.post(url, headers=AUTH).json() == {
        "labels":["water body"], "text":["Alex & Jamie","St.","Garden","0123"]}
    assert client.post("/frames/missing/apple-vision", headers=AUTH).status_code == 404
    assert not engine.db.query("SELECT * FROM catalog_keywords")
    with apple._scan:
        assert client.post(url, headers=AUTH).status_code == 409
    monkeypatch.setattr(apple, "_bridge", lambda: lambda *_: -1)
    assert client.post(url, headers=AUTH).status_code == 422


def test_reveal_resolves_only_known_photos(client, tmp_path, monkeypatch):
    monkeypatch.setattr(apple, "_finder", lambda: True)
    path = tmp_path / "Example & test.jpg"
    path.write_bytes(b"sample")
    db = client.app.state.engine.db
    db.execute("INSERT INTO frames(id,shoot_id,filename,path) VALUES ('f','s','sample',?)", (str(path),))
    calls = []
    monkeypatch.setattr(apple.subprocess, "run", lambda args, **kwargs: calls.append(args))
    url = "/frames/f/reveal"
    assert client.post(url, headers=AUTH, json={"path":"/wrong"}).json()["revealed"]
    assert calls == [["/usr/bin/open", "-R", str(path)]]
    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired("open", 8)
    monkeypatch.setattr(apple.subprocess, "run", fail)
    assert client.post(url, headers=AUTH).status_code == 502
    path.unlink()
    assert client.post(url, headers=AUTH).status_code == 404
    assert client.post("/frames/missing/reveal", headers=AUTH).status_code == 404


def test_activity_overlap_cancellation_and_unavailable_bridge(monkeypatch):
    from aos_engine import activity
    import pytest

    ended = []
    monkeypatch.setattr(activity, "_native", lambda: (lambda name: name, ended.append))
    with activity.activity("outer"):
        with pytest.raises(RuntimeError), activity.activity("inner"):
            raise RuntimeError("cancelled")
        assert ended == [b"inner"]
    assert ended == [b"inner", b"outer"]
    monkeypatch.setattr(activity, "_native", lambda: None)
    with activity.activity("unsupported"):
        pass
    monkeypatch.setattr(activity, "_native", lambda: (lambda _: None, ended.append))
    with activity.activity("no token"):
        pass
    assert ended == [b"inner", b"outer"]
