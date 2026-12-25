"""Import resilience, missing-model fallback, style-offset NaNs, and health."""

import json
from pathlib import Path

from aos_engine.brains import Brain
from aos_engine.pipeline import apply_develop
from aos_engine.style_offset import shrunk_residual_mean

import numpy as np

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}


def test_health_stays_open(client):
    body = client.get("/health").json()
    assert body["ok"] is True
    assert body["model"]


def test_style_offset_ignores_non_finite_residuals():
    assert shrunk_residual_mean([8.0, float("nan"), 8.0, float("inf")]) == shrunk_residual_mean([8.0, 8.0])


def test_nan_develop_sliders_stay_finite():
    linear = np.full((6, 8, 3), 0.2, dtype=np.float32)
    out = apply_develop(linear, {"Exposure2012": float("nan"), "Temperature": float("inf")}, 5500, 0, camera="ILCE-7M3")
    assert np.isfinite(out).all()


def test_missing_brain_falls_back_to_a_starter(tmp_path, monkeypatch):
    empty = tmp_path / "missing-brain"
    empty.mkdir()
    monkeypatch.setenv("AOS_BRAIN_DIR", str(empty))
    brain = Brain(tmp_path / "data")
    assert brain.version
    assert "Exposure2012" in brain.regressors
    predicted = brain.predict_sliders([0.4] + [0.0] * 15, {"dinov2": [0.0] * 384, "openclip": [0.0] * 512, "pixels_available": False})
    assert all(value == value for value in predicted.values())


def test_import_skips_a_corrupt_raw_and_keeps_the_rest(client, tmp_path):
    shoot = tmp_path / "Shoot With Spaces"
    nested = shoot / "day 1"
    nested.mkdir(parents=True)
    source = FIXTURES / "a7iii-dsc0009.ARW"
    (nested / "good frame.ARW").write_bytes(source.read_bytes())
    (nested / "broken.ARW").write_bytes(b"not a raw")
    created = client.post("/shoots", headers=TOKEN, json={"path": str(shoot), "name": "spaces"})
    assert created.status_code == 200
    import time

    job_id = created.json()["job_id"]
    last = {}
    deadline = time.time() + 180
    while time.time() < deadline:
        last = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        if last.get("status") in {"done", "error"}:
            break
        time.sleep(0.4)
    assert last.get("status") == "done", last
    assert last["result"]["imported"] == 1
    assert any("broken.ARW" in name for name in last["result"]["skipped"])
    shoot_id = last["result"]["shoot_id"]
    frames = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]
    assert len(frames) == 1
    assert frames[0]["filename"] == "good frame.ARW"
