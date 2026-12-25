import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "raws" / "sample-shoot"


@pytest.fixture()
def data_root(tmp_path, monkeypatch):
    monkeypatch.setenv("AOS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AOS_ENGINE_TOKEN", "test-token")
    monkeypatch.setenv("AOS_FIXTURE_DIR", str(FIXTURES))
    monkeypatch.delenv("AOS_BRAIN_DIR", raising=False)
    monkeypatch.delenv("AOS_BRAIN_SOURCE", raising=False)
    return tmp_path


@pytest.fixture()
def client(data_root):
    from fastapi.testclient import TestClient

    from aos_photo.server import create_app

    app = create_app(data_root)
    with TestClient(app) as test_client:
        yield test_client


def auth():
    return {"Authorization": "Bearer test-token"}
