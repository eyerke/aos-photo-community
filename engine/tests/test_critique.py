import base64
from io import BytesIO

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from aos_engine.api import create_app
from aos_engine.service import Engine


def test_legacy_credentials_removed(tmp_path):
    engine = Engine(tmp_path)
    engine._put_setting("providers", [{"id": "previous", "key": "dummy-test-value"}])
    assert Engine(tmp_path)._setting("providers", []) == [{"id": "previous"}]


def test_consent_identity_and_redaction(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    engine = app.state.engine
    path = tmp_path / "renders" / "private-name.jpg"
    exif = Image.Exif()
    exif[315] = "private-name"
    Image.new("RGB", (1600, 800), "blue").save(path, exif=exif)
    monkeypatch.setattr(engine, "prediction", lambda _: {"after_path": str(path)})
    headers = {"Authorization": "Bearer " + app.state.token}
    endpoint = "/frames/sample/critique"
    key = "dummy-test-value"
    calls = []

    def send(self, url, *, headers, json):
        calls.append(url)
        assert url == "https://api.openai.com/v1/responses"
        assert headers["Authorization"] == "Bearer " + key
        assert json["store"] is False and "private-name" not in str(json)
        assert json["input"][0]["content"][1]["image_url"] == preview["image"]
        if len(calls) == 2:
            return httpx.Response(401, text=key)
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": "Keep the framing."}]}]})

    with TestClient(app) as client:
        original = httpx.Client.post
        monkeypatch.setattr(httpx.Client, "post", lambda self, *a, **kw:
                            original(self, *a, **kw) if self is client else send(self, *a, **kw))
        assert client.get(endpoint).status_code == 401
        preview = client.get(endpoint, headers=headers).json()
        im = Image.open(BytesIO(base64.b64decode(preview["image"].split(",")[1])))
        assert im.size == (1024, 512) and not im.getexif()
        payload = {"key": key, "digest": preview["digest"]}
        assert client.post(endpoint, headers=headers, json=payload).status_code == 400
        payload["consent"] = True
        assert client.post(endpoint, headers=headers, json=dict(payload, digest="other")).status_code == 409
        assert not calls
        assert client.post(endpoint, headers=headers, json=payload).json() == {"feedback": "Keep the framing."}
        denied = client.post(endpoint, headers=headers, json=payload)
        assert denied.status_code == 403 and key not in denied.text
        assert len(calls) == 2
        assert client.post("/photos/sample/retouch/prepare", headers=headers,
                           json={"provider": "retouch4me"}).status_code == 400
    assert not any(key.encode() in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
