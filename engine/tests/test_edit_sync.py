"""Per-slider reset, camera-raw reset, and selection sync with staged XMP."""

import json

from aos_engine.service import Engine

AUTH = {"Authorization": "Bearer test-token"}


def _slider(name: str, predicted: float, value: float, *, locked: bool = False, lo: float = -100, hi: float = 100) -> dict:
    return {
        "name": name,
        "predicted": predicted,
        "anchor": predicted,
        "band_lo": lo,
        "band_hi": hi,
        "clamped": False,
        "override": None if value == predicted else value,
        "value": value,
        "source": "preset" if value == predicted else "manual-after",
        "locked": locked,
    }


def _pair(engine: Engine) -> str:
    shoot = "shoot_sync"
    engine.db.execute(
        "INSERT INTO shoots (id, name, path, status, frame_count, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (shoot, "Sync", "/tmp/sync-shoot", "edited", 2, "2026-10-24T00:00:00+00:00"),
    )
    rows = {
        "frm_a": [
            _slider("Exposure2012", 0.2, 0.8, lo=-5, hi=5),
            _slider("Contrast2012", 10, 18),
            _slider("Temperature", 5200, 5600, lo=2000, hi=50000),
            _slider("Tint", 4, 8, lo=-150, hi=150),
            _slider("Vibrance", 5, 12),
            _slider("Saturation", 0, 0),
            _slider("Highlights2012", -20, -20),
            _slider("Shadows2012", 15, 15),
            _slider("Whites2012", 0, 0),
            _slider("Blacks2012", -5, -5),
        ],
        "frm_b": [
            _slider("Exposure2012", 0.1, 0.1, lo=-5, hi=5),
            _slider("Contrast2012", 4, 4),
            _slider("Temperature", 5000, 5000, lo=2000, hi=50000),
            _slider("Tint", 0, 0, lo=-150, hi=150),
            _slider("Vibrance", 2, 2),
            _slider("Saturation", 1, 1),
            _slider("Highlights2012", 0, 0),
            _slider("Shadows2012", 0, 0),
            _slider("Whites2012", 0, 0),
            _slider("Blacks2012", 0, 0, locked=True),
        ],
    }
    for index, (frame_id, sliders) in enumerate(rows.items()):
        engine.db.execute(
            """INSERT INTO frames
               (id, shoot_id, filename, path, preview_only, sort_index, as_shot_temp, as_shot_tint, scene_id, group_id)
               VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)""",
            (frame_id, shoot, f"{frame_id}.ARW", f"/tmp/{frame_id}.ARW", index, 5100, 3, "scene_1", "burst_1"),
        )
        engine.db.execute(
            """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (frame_id, shoot, f"prd_{frame_id}", "lgbm-personal-catalog-1.15.0", json.dumps(sliders), "2026-10-24T00:00:00+00:00"),
        )
    return shoot


def _value(engine: Engine, frame_id: str, name: str) -> dict:
    pred = engine.prediction(frame_id)
    assert pred is not None
    return next(row for row in pred["sliders"] if row["name"] == name)


def test_reset_slider_returns_one_control_to_the_prediction(data_root):
    engine = Engine(data_root)
    _pair(engine)
    updated = engine.reset_slider("frm_a", "Exposure2012")
    exposure = next(row for row in updated["sliders"] if row["name"] == "Exposure2012")
    contrast = next(row for row in updated["sliders"] if row["name"] == "Contrast2012")
    assert exposure["value"] == 0.2
    assert exposure["source"] == "preset"
    assert contrast["value"] == 18


def test_reset_raw_uses_camera_white_balance(data_root):
    engine = Engine(data_root)
    _pair(engine)
    updated = engine.reset_raw("frm_a")
    by_name = {row["name"]: row for row in updated["sliders"]}
    assert by_name["Exposure2012"]["value"] == 0
    assert by_name["Contrast2012"]["value"] == 0
    assert by_name["Vibrance"]["value"] == 0
    assert by_name["Saturation"]["value"] == 0
    assert by_name["Temperature"]["value"] == 5100
    assert by_name["Tint"]["value"] == 3
    assert by_name["Temperature"]["source"] == "raw"
    assert by_name["Exposure2012"]["predicted"] == 0.2


def test_sync_copies_absolute_values_and_stages_xmp_without_closing_the_shoot(client, data_root):
    engine = Engine(data_root)
    shoot = _pair(engine)
    response = client.post(
        f"/shoots/{shoot}/sync-edits",
        headers=AUTH,
        json={
            "source_id": "frm_a",
            "frame_ids": ["frm_b"],
            "sliders": ["Exposure2012", "Blacks2012", "Temperature"],
            "mode": "absolute",
            "write_xmp": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["applied"] == ["frm_b"]
    assert _value(engine, "frm_b", "Exposure2012")["value"] == 0.8
    assert _value(engine, "frm_b", "Temperature")["value"] == 5600
    assert _value(engine, "frm_b", "Blacks2012")["value"] == 0
    assert _value(engine, "frm_b", "Blacks2012")["locked"] is True
    sidecar = data_root / "sidecars" / shoot / "frm_b.xmp"
    assert sidecar.exists()
    assert "Exposure2012" in sidecar.read_text(encoding="utf-8")
    assert not (data_root / "sidecars" / shoot / "frm_a.xmp").exists()
    status = engine.db.query_one("SELECT status FROM shoots WHERE id=?", (shoot,))
    assert status["status"] == "edited"


def test_sync_delta_and_pasted_values(data_root):
    engine = Engine(data_root)
    shoot = _pair(engine)
    report = engine.sync_edits(shoot, "frm_a", ["frm_b"], ["Contrast2012"], mode="delta", write_xmp=False)
    assert report["applied"] == ["frm_b"]
    assert _value(engine, "frm_b", "Contrast2012")["value"] == 12
    pasted = engine.sync_edits(
        shoot,
        "frm_a",
        ["frm_a"],
        ["Vibrance"],
        values={"Vibrance": 20},
        write_xmp=True,
    )
    assert pasted["applied"] == ["frm_a"]
    assert _value(engine, "frm_a", "Vibrance")["value"] == 20
    assert (data_root / "sidecars" / shoot / "frm_a.xmp").exists()


def test_sync_route_rejects_an_empty_choice(client, data_root):
    engine = Engine(data_root)
    shoot = _pair(engine)
    missing = client.post(
        f"/shoots/{shoot}/sync-edits",
        headers=AUTH,
        json={"source_id": "frm_a", "frame_ids": [], "sliders": ["Exposure2012"]},
    )
    assert missing.status_code == 400
    unnamed = client.post(f"/frames/frm_a/reset-slider", headers=AUTH, json={})
    assert unnamed.status_code == 400
    raw = client.post("/frames/frm_a/reset-raw", headers=AUTH)
    assert raw.status_code == 200
    assert raw.json()["sliders"][0]["source"] == "raw"
