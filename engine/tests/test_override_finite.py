"""Manual slider writes reject NaN and clamp to the Lightroom range."""

from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}


def _wait(client, job_id: str) -> dict:
    import time

    deadline = time.time() + 180
    last = {}
    while time.time() < deadline:
        last = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        if last.get("status") in {"done", "error", "cancelled"}:
            return last
        time.sleep(0.4)
    raise AssertionError(last)


def test_override_rejects_nan_and_clamps_exposure(client):
    created = client.post("/shoots", headers=TOKEN, json={"path": str(FIXTURES), "name": "finite"})
    assert created.status_code == 200
    imported = _wait(client, created.json()["job_id"])
    assert imported["status"] == "done"
    shoot_id = imported["result"]["shoot_id"]
    edited = client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset": "ey"})
    done = _wait(client, edited.json()["job_id"])
    assert done["status"] == "done"
    frames = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]
    frame_id = frames[0]["id"]
    bad = client.post(
        f"/shoots/{shoot_id}/overrides",
        headers=TOKEN,
        json={"frame_id": frame_id, "slider": "Exposure2012", "value": "nan"},
    )
    assert bad.status_code == 400
    clamped = client.post(
        f"/shoots/{shoot_id}/overrides",
        headers=TOKEN,
        json={"frame_id": frame_id, "slider": "Exposure2012", "value": 99},
    )
    assert clamped.status_code == 200, clamped.text
    row = next(item for item in clamped.json()["sliders"] if item["name"] == "Exposure2012")
    assert row["value"] == 5
