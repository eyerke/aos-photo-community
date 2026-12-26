"""Re-running AI edit keeps manual sliders, and a locked slider is refused."""

from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}


def _wait(client, job_id: str) -> dict:
    import time

    deadline = time.time() + 240
    last = {}
    while time.time() < deadline:
        last = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        if last.get("status") in {"done", "error", "cancelled"}:
            return last
        time.sleep(0.4)
    raise AssertionError(last)


def test_rerun_keeps_a_manual_exposure(client):
    created = client.post("/shoots", headers=TOKEN, json={"path": str(FIXTURES), "name": "keep"})
    imported = _wait(client, created.json()["job_id"])
    shoot_id = imported["result"]["shoot_id"]
    assert _wait(client, client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset": "ey"}).json()["job_id"])["status"] == "done"
    frame_id = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"][0]["id"]
    moved = client.post(
        f"/shoots/{shoot_id}/overrides",
        headers=TOKEN,
        json={"frame_id": frame_id, "slider": "Exposure2012", "value": 1.25},
    )
    assert moved.status_code == 200, moved.text
    review = client.get(f"/shoots/{shoot_id}/frames?review=true", headers=TOKEN).json()["frames"]
    assert all(f["has_edit"] for f in review)
    blocked = client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN,
                          json={"frame_ids": [frame_id], "unedited_only": True})
    assert _wait(client, blocked.json()["job_id"])["status"] == "error"
    again = _wait(client, client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset": "ey"}).json()["job_id"])
    assert again["status"] == "done", again
    pred = client.get(f"/frames/{frame_id}", headers=TOKEN).json()["prediction"]
    row = next(item for item in pred["sliders"] if item["name"] == "Exposure2012")
    assert row["value"] == 1.25
    assert str(row["source"]).startswith("manual")


def test_locked_slider_override_is_refused(client):
    created = client.post("/shoots", headers=TOKEN, json={"path": str(FIXTURES), "name": "lock"})
    imported = _wait(client, created.json()["job_id"])
    shoot_id = imported["result"]["shoot_id"]
    assert _wait(client, client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset": "ey"}).json()["job_id"])["status"] == "done"
    frame_id = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"][0]["id"]
    engine = client.app.state.engine
    pred = engine.prediction(frame_id)
    for row in pred["sliders"]:
        if row["name"] == "Exposure2012":
            row["locked"] = True
    engine.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id=?", (__import__("json").dumps(pred["sliders"]), frame_id))
    refused = client.post(
        f"/shoots/{shoot_id}/overrides",
        headers=TOKEN,
        json={"frame_id": frame_id, "slider": "Exposure2012", "value": 0.1},
    )
    assert refused.status_code == 400
    assert "locked" in refused.json()["detail"]["message"].lower()
