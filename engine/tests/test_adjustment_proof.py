"""A paused edit should match the saved preview without touching the library."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from aos_engine.pipeline import SLIDER_ORDER
from aos_engine.studio_proofs import _baseline
from aos_photo.color_grading import default_settings, save_sidecar
from aos_photo.curves import preset_curves
from aos_photo.routes_pro import save_curves

SAMPLES = Path(__file__).resolve().parents[2] / "tests/fixtures/raws/sample-shoot"
AUTH = {"Authorization": "Bearer test-token"}


def test_adjustment_proof(client, data_root, monkeypatch):
    engine = client.app.state.engine
    job = client.post("/shoots", headers=AUTH, json={
        "name": "Hold preview", "path": str(SAMPLES), "workflow": "edit",
    }).json()
    for _ in range(600):
        info = client.get("/jobs/" + job["job_id"], headers=AUTH).json()
        if info["status"] in {"done", "error", "cancelled"}:
            break
        time.sleep(.1)
    assert info["status"] == "done"
    sid = info["result"]["shoot_id"]
    fid = engine.list_frames(sid)[0]["id"]
    url = f"/frames/{fid}/adjustment-proof"
    assert client.get(url+"?control=Tint&value=11").status_code == 401

    def proof(name, value):
        return client.get(url, headers=AUTH, params={"control": name, "value": value})

    def files():
        return {p.relative_to(data_root): (p.stat().st_size, p.stat().st_mtime_ns)
                for folder in ("linear", "previews", "renders", "curves", "color")
                for p in (data_root / folder).rglob("*") if p.is_file()}

    assert proof("Tint", "nan").status_code == 400
    assert proof("unknown", 1).status_code == 400
    with engine._proof_lock:
        assert proof("Tint", 5).status_code == 204
    with engine._preview_lock:
        assert proof("Tint", 5).status_code == 204
    # An explicit follow-up can outlast a concurrent meter reading. Live
    # slider proofs made during either operation continue to drop immediately.
    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine._preview_lock:
            future = pool.submit(engine.adjustment_proof, fid, "studio_current", 0, studio_sample=True)
            for _ in range(50):
                if engine._proof_lock.locked():
                    break
                time.sleep(.005)
            assert engine._proof_lock.locked()
            assert engine.adjustment_proof(fid, "Tint", 5) is None
            assert not future.done()
        assert future.result(timeout=10) == Path(engine.prediction(fid)["after_path"]).read_bytes()
    # A neutral grade can force a different JPEG sampling mode, creating a
    # spurious color warning. Compare the actual sheet baseline to the catalog.
    sheet = SimpleNamespace(_proof=engine.adjustment_proof)
    before = files()
    assert _baseline(sheet, fid) == Path(engine.prediction(fid)["after_path"]).read_bytes()
    assert files() == before
    edits = {"Exposure2012": .73, "Contrast2012": 16, "Highlights2012": -65,
             "Shadows2012": 38, "Blacks2012": -20, "Whites2012": 17, "Temperature": 5500,
             "Tint": 13, "Saturation": -23, "Vibrance": 25, "Texture": -36, "Clarity2012": 22}
    assert set(edits) == set(SLIDER_ORDER) - {"CropAngle"}
    for control, value in [("intensity", .52), *edits.items(), ("face_light", .6),
                           ("subject", .32), ("background", .7), ("skin", .52)]:
        pred = engine.prediction(fid)
        before = files()
        response = proof(control, value)
        assert response.status_code == 200, (control, response.status_code)
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["content-type"] == "image/jpeg"
        assert engine.prediction(fid) == pred
        assert files() == before
        if control == "intensity":
            engine.set_intensity(sid, value, [fid])
        elif control in edits:
            engine.override(fid, control, value)
        else:
            engine.set_local_adjust(sid, fid, {**(pred.get("local") or {}), control: value})
        assert Path(engine.prediction(fid)["after_path"]).read_bytes() == response.content, control

    # Grade once over the developed, transformed pixels. In particular the
    # temporary exposure must never replace the editor's ungraded source.
    grade = default_settings(fid)
    grade["vignette"]["amount"] = -65
    grade["hsl"]["Green"]["hue"] = 40
    save_sidecar(data_root, sid, fid, grade)
    save_curves(engine, fid, preset_curves("medium-contrast"))
    current = engine.set_geometry(fid, {"angle": 2, "flip_h": True})
    after = Path(current["after_path"])
    clean = after.with_name(f"{fid}-ungraded.jpg")
    assert clean.is_file() and clean.read_bytes() != after.read_bytes()
    before = files()
    assert _baseline(sheet, fid) == after.read_bytes()
    response = proof("Exposure2012", -.35)
    assert response.status_code == 200
    assert files() == before
    assert response.content != after.read_bytes()
    engine.override(fid, "Exposure2012", -.35)
    assert response.content == after.read_bytes()

    # A displaced proof cannot publish over a newer manual decision.
    started, release = threading.Event(), threading.Event()
    develop = engine._develop_review

    def hold(*args):
        started.set()
        assert release.wait(10)
        return develop(*args)

    with ThreadPoolExecutor(max_workers=1) as executor:
        monkeypatch.setattr(engine, "_develop_review", hold)
        pending = executor.submit(engine.adjustment_proof, fid, "Tint", -91)
        try:
            assert started.wait(5)
            assert engine.adjustment_proof(fid, "Tint", 88) is None
            monkeypatch.setattr(engine, "_develop_review", develop)
            engine.override(fid, "Tint", 42)
            committed = engine.prediction(fid)
            saved = Path(committed["after_path"]).read_bytes()
        finally:
            release.set()
        assert pending.result(timeout=10) != saved
    assert engine.prediction(fid) == committed
    assert Path(committed["after_path"]).read_bytes() == saved
    # A missing cache must not trigger an original read or create a new cache.
    for item in (data_root / "linear").glob(fid+"*.npy"):
        item.unlink()
    before = files()
    monkeypatch.setattr("aos_engine.service.render_linear", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    assert proof("Tint", 6).status_code == 204
    assert files() == before
