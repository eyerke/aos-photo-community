"""Style offsets shrink a shoot residual toward 0 and vanish at k=0."""

import json

from aos_engine.service import Engine
from aos_engine.style_offset import reveal_count, shrunk_residual_mean

AUTH = {"Authorization": "Bearer test-token"}


def test_no_revealed_frames_shift_nothing():
    assert shrunk_residual_mean([]) == 0.0
    assert reveal_count(400, 0) == 0


def test_residual_mean_shrinks_toward_zero():
    # Three equal residuals of +8. Weight is 3 / (3 + 5).
    assert shrunk_residual_mean([8.0, 8.0, 8.0]) == 3.0
    # Ten frames pull harder, still short of the raw mean.
    shifted = shrunk_residual_mean([8.0] * 10)
    assert shifted == 80.0 / 15.0
    assert shifted < 8.0


def test_a_shoot_keeps_one_frame_unrevealed():
    assert reveal_count(5, 10) == 4
    assert reveal_count(5, 3) == 3
    assert reveal_count(1, 10) == 0
    assert reveal_count(1061, 10) == 10


def _slider(name: str, predicted: float, value: float, source: str, override: float | None) -> dict:
    return {
        "name": name,
        "predicted": predicted,
        "anchor": predicted,
        "band_lo": -100,
        "band_hi": 100,
        "clamped": False,
        "override": override,
        "value": value,
        "source": source,
        "locked": False,
    }


def _seed(engine: Engine, shoot_id: str, frame_id: str, sliders: list[dict]) -> None:
    engine.db.execute(
        "INSERT INTO shoots (id, name, path, status, frame_count, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (shoot_id, "Style", "/tmp/style-shoot", "edited", 4, "2026-10-23T00:00:00+00:00"),
    )
    engine.db.execute(
        """INSERT INTO frames (id, shoot_id, filename, path, preview_only, sort_index)
           VALUES (?, ?, ?, ?, 1, 0)""",
        (frame_id, shoot_id, f"{frame_id}.ARW", f"/tmp/{frame_id}.ARW"),
    )
    engine.db.execute(
        """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (frame_id, shoot_id, f"prd_{frame_id}", "lgbm-personal-catalog-1.13.0", json.dumps(sliders), "2026-10-23T00:00:00+00:00"),
    )


def test_style_offset_shifts_only_the_unedited_photos(data_root):
    engine = Engine(data_root)
    shoot = "shoot_style"
    engine.db.execute(
        "INSERT INTO shoots (id, name, path, status, frame_count, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (shoot, "Style", "/tmp/style-shoot", "edited", 4, "2026-10-23T00:00:00+00:00"),
    )
    for index in range(3):
        frame_id = f"edited_{index}"
        engine.db.execute(
            """INSERT INTO frames (id, shoot_id, filename, path, preview_only, sort_index)
               VALUES (?, ?, ?, ?, 1, ?)""",
            (frame_id, shoot, f"{frame_id}.ARW", f"/tmp/{frame_id}.ARW", index),
        )
        engine.db.execute(
            """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                frame_id,
                shoot,
                f"prd_{frame_id}",
                "lgbm-personal-catalog-1.13.0",
                json.dumps([_slider("Exposure2012", 0.0, 8.0, "manual-after", 8.0)]),
                "2026-10-23T00:00:00+00:00",
            ),
        )
    engine.db.execute(
        """INSERT INTO frames (id, shoot_id, filename, path, preview_only, sort_index)
           VALUES (?, ?, ?, ?, 1, 3)""",
        ("plain", shoot, "plain.ARW", "/tmp/plain.ARW"),
    )
    engine.db.execute(
        """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            "plain",
            shoot,
            "prd_plain",
            "lgbm-personal-catalog-1.13.0",
            json.dumps([_slider("Exposure2012", 1.0, 1.0, "preset", None)]),
            "2026-10-23T00:00:00+00:00",
        ),
    )
    report = engine.apply_style_offset(shoot)
    assert report["edited_frames"] == 3
    assert report["applied_to"] == 1
    assert report["offsets"]["Exposure2012"] == 3.0
    plain = engine.prediction("plain")
    assert plain is not None
    row = plain["sliders"][0]
    assert row["value"] == 4.0
    assert row["source"] == "style-offset"
    assert row["predicted"] == 1.0
    edited = engine.prediction("edited_0")
    assert edited is not None
    assert edited["sliders"][0]["value"] == 8.0


def test_style_offset_route_needs_an_edit(client, data_root):
    engine = Engine(data_root)
    _seed(engine, "shoot_empty", "frame_empty", [_slider("Exposure2012", 0.2, 0.2, "preset", None)])
    missing = client.post("/shoots/missing/style-offset", headers=AUTH)
    assert missing.status_code == 404
    empty = client.post("/shoots/shoot_empty/style-offset", headers=AUTH)
    assert empty.status_code == 400
    assert "edited" in empty.json()["detail"]["message"]
