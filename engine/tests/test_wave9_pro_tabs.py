"""Wave 9 lighting groups, custom presets, and uncropped crop preview."""

from __future__ import annotations

import socket
from pathlib import Path

from fastapi.testclient import TestClient

from aos_engine.api import create_app
from aos_engine.consistency import lighting_groups
from aos_engine.presets import BUILTIN_IDS, PresetRegistry

TOKEN = {"Authorization": "Bearer aos-dev-token"}


def test_lighting_groups_keep_scene_members_together():
    frames = [
        {"id": "a", "filename": "a.dng", "width": 800, "height": 1200, "group_id": "B1", "scene_id": "S1"},
        {"id": "b", "filename": "b.dng", "width": 1200, "height": 800, "group_id": "B1", "scene_id": "S1"},
        {"id": "c", "filename": "c.dng", "width": 900, "height": 900, "group_id": "B2", "scene_id": "S2"},
    ]
    predictions = {
        "a": {"sliders": [{"name": "Exposure2012", "value": 0.2}, {"name": "Temperature", "value": 5000}, {"name": "Tint", "value": 0}]},
        "b": {"sliders": [{"name": "Exposure2012", "value": 0.8}, {"name": "Temperature", "value": 5600}, {"name": "Tint", "value": 4}]},
        "c": {"sliders": [{"name": "Exposure2012", "value": 0.1}, {"name": "Temperature", "value": 3200}, {"name": "Tint", "value": -2}]},
    }
    groups = lighting_groups(frames, predictions)
    by_id = {group["id"]: group for group in groups}
    assert by_id["B1"]["count"] == 2
    assert by_id["B1"]["frames"][0]["width"] == 800
    assert by_id["B2"]["count"] == 1


def test_custom_preset_json_round_trip_and_builtin_delete_is_refused(tmp_path: Path):
    registry = PresetRegistry(tmp_path / "presets")
    saved = registry.save_custom("Evening porch", {"Exposure2012": 0.4, "Contrast2012": 18})
    assert saved["custom"] is True
    assert saved["id"] not in BUILTIN_IDS
    exported = registry.as_json(saved["id"])
    assert exported["base_preset"]["Exposure2012"] == 0.4
    imported = registry.import_json({"preset": {**exported, "id": "evening-porch-copy", "display_name": "Evening porch copy"}})
    assert imported["id"] == "evening-porch-copy"
    registry.delete(saved["id"])
    try:
        registry.delete("clean-editorial")
        raise AssertionError("built-in delete should fail")
    except ValueError:
        pass


def test_personal_style_status_is_honest_and_local(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AOS_ENGINE_TOKEN", "aos-dev-token")
    def unexpected_connection(*args, **kwargs):
        raise AssertionError("Personal profile status must work offline")

    monkeypatch.setattr(socket.socket, "connect", unexpected_connection)
    client = TestClient(create_app(tmp_path / "data"))
    payload = client.get("/personal-style", headers=TOKEN).json()
    assert payload["local_only"] is True
    assert payload["xmp_required"] is True
    assert payload["min_frames"] == 8
    assert "train locally" in payload["note"].lower()
    assert "Lightroom JPEGs" in payload["note"]
    assert payload["learning"] == {"enabled": False, "examples": 0, "minimum": 3}
    blocked = client.post("/personal-style/activate", headers=TOKEN, json={"source": "personal"})
    assert blocked.status_code == 400
