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

    # Simulate a disconnected client that never sends its last slider key.
    engine = client.app.state.engine
    old = Path(engine.prediction(frame_id)["after_path"]).read_bytes()
    queued = client.post(
        f"/shoots/{shoot_id}/overrides", headers=TOKEN,
        json={"frame_id": frame_id, "slider": "Exposure2012", "value": .23,
              "individual": True, "defer_preview": True},
    )
    assert queued.status_code == 200 and queued.json()["after_path"] is None
    assert engine.prediction(frame_id)["after_path"] is None
    display = client.get(f"/frames/{frame_id}/render?which=after", headers=TOKEN)
    assert display.status_code == 200
    recovered = engine.prediction(frame_id)
    assert Path(recovered["after_path"]).read_bytes() != old
    assert next(s["value"] for s in recovered["sliders"] if s["name"] == "Exposure2012") == .23


def test_slider_scope_is_exact_and_atomic(client, monkeypatch):
    import json
    import sqlite3
    import pytest
    from types import SimpleNamespace

    e = client.app.state.engine
    rendered = []
    scheduled = []
    def saved(sid, fid):
        # The worker should see committed data on its own connection before
        # the slower native derivative starts.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as pool:
            pred = pool.submit(e.prediction, fid).result(timeout=3)
        scheduled.append((sid, fid, pred["sliders"][0]["value"], list(rendered)))
    monkeypatch.setattr(e, "review_ahead", SimpleNamespace(saved=saved), raising=False)
    monkeypatch.setattr(e, "_rerender", rendered.append)
    for sid in ("first", "second"):
        e.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES (?,?, '/','edited','now')", (sid,sid))
    for fid, sid in (("a","first"), ("b","first"), ("c","second")):
        e.db.execute("INSERT INTO frames(id,shoot_id,path,filename) VALUES (?,?, '/',?)", (fid,sid,fid))
        row = dict(name="Exposure2012", value=0, predicted=0, band_lo=-1, band_hi=1)
        e.db.execute("INSERT INTO predictions(frame_id,shoot_id,sliders_json,after_path) VALUES (?,?,?,'old')",
                     (fid, sid, json.dumps([row])))

    def request(**kwargs):
        body = dict(frame_id="a", slider="Exposure2012", value=.2, individual=True)
        return client.post("/shoots/first/overrides", headers=TOKEN, json={**body, **kwargs})

    initial = e.db.query("SELECT * FROM predictions ORDER BY frame_id")
    for body in (
        {"frame_id":"c"}, {"frame_id":"c", "phase":"before"},
        {"scope":"scene"}, {"scope":"selection", "frame_ids":["a","c"]},
        {"scope":"selection", "frame_ids":["a","missing"]},
        {"scope":"selection", "frame_ids":["a","a"]},
        {"scope":"selection", "frame_ids":["b"]}, {"scope":"selection", "frame_ids":[]},
        {"scope":"selection", "frame_ids":"ab"}, {"scope":"unknown"}, {"phase":"unknown"},
        {"scope":"frame", "frame_ids":["b"]}, {"phase":"before", "scope":"scene"},
    ):
        assert request(**body).status_code in (400,404), body
    assert not rendered and not e.db.query("SELECT * FROM overrides")
    assert e.db.query("SELECT * FROM predictions ORDER BY frame_id") == initial
    assert not e.get_frame("c").get("pre_sliders_json")

    e.db.execute("""CREATE TRIGGER abort_update BEFORE INSERT ON overrides WHEN NEW.frame_id='b'
                    BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        e.override("a","Exposure2012",.25,scope="selection",frame_ids=["a","b"])
    assert not rendered and not e.db.query("SELECT * FROM overrides")
    assert e.db.query("SELECT * FROM predictions ORDER BY frame_id") == initial
    e.db.execute("DROP TRIGGER abort_update")
    assert request(scope="selection",frame_ids=["a","b"],defer_preview=True).status_code == 200
    assert rendered == ["a","b"]
    for fid in rendered:
        p = e.prediction(fid)
        assert p["after_path"] is None
        assert "individual_value" not in p["sliders"][0]
    assert request(value=.4).json()["sliders"][0]["individual_value"] == .4
    assert scheduled == [("first", "a", .4, ["a", "b"])]
    assert "individual_value" not in request(value=.6,individual=False).json()["sliders"][0]
    e.db.execute("UPDATE frames SET scene_id='shared'")
    rendered.clear()
    assert request(scope="scene",value=.45,defer_preview=True).status_code == 200
    assert set(rendered)=={"a","b"} and e.prediction("c")["sliders"][0]["value"]==0

    def unavailable(fid):
        if fid == "a":
            raise OSError("preview storage interrupted")
        rendered.append(fid)
    monkeypatch.setattr(e, "_rerender", unavailable)
    rendered.clear()
    assert request(scope="selection",frame_ids=["a","b"],value=.6).status_code == 200
    assert rendered == ["b"]
    for fid in ("a","b"):
        assert e.prediction(fid)["sliders"][0]["value"] == .6
        assert e.prediction(fid)["after_path"] is None
    assert request(phase="before").status_code == 200
    assert e.get_frame("a")["pre_sliders_json"] == {"Exposure2012":.2}
    with pytest.raises(KeyError):
        e.set_pre_slider("c", "Exposure2012", 1., shoot_id="first")
    assert not e.get_frame("c").get("pre_sliders_json")
    assert len(scheduled) == 1

    def closed(*args):
        raise RuntimeError("worker stopped")
    monkeypatch.setattr(e.review_ahead, "saved", closed)
    assert request(value=.7).json()["sliders"][0]["value"] == .7
