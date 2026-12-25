"""Color labels set and clear. A full-tier preview falls back to the screen JPEG."""

from PIL import Image

from aos_engine.service import Engine

AUTH = {"Authorization": "Bearer test-token"}


def _seed(engine: Engine, preview: str) -> None:
    engine.db.execute(
        "INSERT INTO shoots (id, name, path, status, frame_count, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("sht", "Labels", "/tmp/labels", "culled", 1, "2026-10-24T00:00:00+00:00"),
    )
    engine.db.execute(
        """INSERT INTO frames (id, shoot_id, filename, path, preview_path, preview_only, sort_index, cull_score)
           VALUES (?, ?, ?, ?, ?, 0, 0, 0.5)""",
        ("frm", "sht", "frame.ARW", "/tmp/missing-frame.ARW", preview),
    )


def test_color_label_sets_and_clears_and_full_preview_falls_back(client, data_root):
    engine = Engine(data_root)
    preview = data_root / "previews" / "sht" / "frm.jpg"
    preview.parent.mkdir(parents=True)
    Image.new("RGB", (8, 8), (18, 18, 18)).save(preview, quality=80)
    _seed(engine, str(preview))

    flagged = client.post("/frames/frm/flag", json={"label": "Blue"}, headers=AUTH)
    assert flagged.status_code == 200
    assert flagged.json()["label"] == "Blue"
    assert flagged.json()["locked_manual"] == 1

    kept = client.post("/frames/frm/flag", json={"pick": 1}, headers=AUTH)
    assert kept.status_code == 200
    assert kept.json()["pick"] == 1
    assert kept.json()["label"] == "Blue"

    cleared = client.post("/frames/frm/flag", json={"label": "  "}, headers=AUTH)
    assert cleared.status_code == 200
    assert cleared.json()["label"] is None

    screen = client.get("/frames/frm/preview", headers=AUTH)
    full = client.get("/frames/frm/preview", params={"tier": "full"}, headers=AUTH)
    assert screen.status_code == 200
    assert full.status_code == 200
    assert full.headers["content-type"].startswith("image/jpeg")
    assert full.content == screen.content
