"""Wave 16 snapshots, history restore invariant, audit math, and RAW safety."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from aos_engine.service import Engine
from aos_photo.server import create_app
from aos_photo.snapshots import (
    CLOUD_EDITABLE_RATE,
    SnapshotStore,
    atomic_write_json,
    audit_from_records,
    capture_state,
    format_delta,
    format_deltas,
    report_csv,
    sharpness_bucket,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}
SLIDERS = [
    {"name": "Exposure2012", "value": 0.10, "predicted": 0.10, "override": None, "source": "preset", "locked": False, "band_lo": -1, "band_hi": 1, "clamped": False},
    {"name": "Temperature", "value": 5500, "predicted": 5500, "override": None, "source": "preset", "locked": False, "band_lo": 2000, "band_hi": 12000, "clamped": False},
    {"name": "Tint", "value": 0, "predicted": 0, "override": None, "source": "preset", "locked": False, "band_lo": -50, "band_hi": 50, "clamped": False},
    {"name": "Contrast2012", "value": 8, "predicted": 8, "override": None, "source": "preset", "locked": False, "band_lo": -50, "band_hi": 50, "clamped": False},
]


def _ready(data_root: Path, tmp_path: Path, names: list[str] | None = None) -> tuple[Engine, str, list[dict], Path]:
    folder = tmp_path / "wave16-shoot"
    folder.mkdir()
    chosen = names or ["a7iii-dsc0009.ARW", "a7iii-dsc0010.ARW"]
    copied = []
    for name in chosen:
        dest = folder / name
        shutil.copy2(FIXTURES / name, dest)
        copied.append(dest)
    engine = Engine(data_root)
    job = engine.create_job("import", None)
    imported = engine.import_folder(str(folder), "Wave16", job["id"])
    engine.finish_job(job["id"], imported)
    shoot_id = imported["shoot_id"]
    frames = engine.list_frames(shoot_id)
    for index, frame in enumerate(frames):
        engine.db.execute(
            """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                frame["id"],
                shoot_id,
                f"prd_w16_{index}",
                "test-brain",
                json.dumps(SLIDERS),
                "2026-10-24T00:00:00+00:00",
            ),
        )
        engine.db.execute(
            "UPDATE frames SET rating=?, pick=?, focus=?, blur=?, eyes=?, exposure_badge=?, group_id=?, reasons=? WHERE id=?",
            (
                3,
                0,
                24.0 if index == 0 else 6.0,
                0 if index == 0 else 1,
                "open" if index == 0 else "closed",
                "ok",
                "B0001",
                json.dumps([] if index == 0 else ["Rejected: duplicate of a7iii-dsc0009.ARW"]),
                frame["id"],
            ),
        )
    return engine, shoot_id, engine.list_frames(shoot_id), copied[0]


def test_delta_formatting_exposure_and_temperature():
    assert format_delta("Exposure2012", 0.10, 0.45) == "EV +0.35"
    assert format_delta("Temperature", 5500, 5920) == "Temp +420K"
    assert format_delta("Tint", 0, -4) == "Tint -4"
    assert format_delta("Exposure2012", 0.2, 0.2) is None
    deltas = format_deltas(
        {"slider_values": {"Exposure2012": 0.10, "Temperature": 5500}, "rating": 3, "pick": 0},
        {"slider_values": {"Exposure2012": 0.45, "Temperature": 5920}, "rating": 5, "pick": 1},
    )
    assert "EV +0.35" in deltas
    assert "Temp +420K" in deltas
    assert "Rating 5" in deltas
    assert "Pick" in deltas


def test_atomic_write_replaces_and_leaves_no_temp(tmp_path: Path):
    path = tmp_path / "snap.json"
    atomic_write_json(path, {"ok": 1})
    atomic_write_json(path, {"ok": 2, "name": "AI Baseline"})
    assert json.loads(path.read_text(encoding="utf-8"))["ok"] == 2
    leftovers = [item.name for item in tmp_path.iterdir() if item.suffix == ".tmp" or item.name.startswith(".")]
    assert leftovers == []


def test_sharpness_buckets_and_audit_math():
    frames = [
        {"id": "a", "pick": 1, "focus": 28, "blur": 0, "eyes": "open", "faces": [{"eye_open": 0.9}], "exposure_badge": "ok", "group_id": "B1", "reasons": []},
        {"id": "b", "pick": -1, "focus": 12, "blur": 0, "eyes": "closed", "faces": [{"eye_open": 0.1}], "exposure_badge": "overexposed", "group_id": "B1", "reasons": ["Rejected: duplicate of a.ARW"]},
        {"id": "c", "pick": 0, "focus": 4, "blur": 1, "eyes": "cant_tell", "exposure_badge": "underexposed", "group_id": "B2", "reasons": []},
        {"id": "d", "pick": 1, "focus": 22, "blur": 0, "eyes": "open", "exposure_badge": "ok", "group_id": "B2", "reasons": []},
    ]
    predictions = {
        "a": {"sliders": [{"name": "Exposure2012", "value": 0.2}]},
        "b": {"sliders": [{"name": "Exposure2012", "value": 0.4}]},
        "c": {"sliders": [{"name": "Exposure2012", "value": -0.1}]},
        "d": {"sliders": [{"name": "Exposure2012", "value": 0.0}]},
    }
    assert sharpness_bucket(frames[0]) == "Tack Sharp"
    assert sharpness_bucket(frames[1]) == "Acceptable"
    assert sharpness_bucket(frames[2]) == "Soft/Blur"
    report = audit_from_records(frames, predictions, shoot_id="s1", shoot_name="Wave16")
    assert report["total_frames"] == 4
    assert report["picked"] == 2
    assert report["rejected"] == 1
    assert report["unrated"] == 1
    assert report["duplicate_burst_savings"] == 1
    assert report["sharpness"]["tack_sharp"] == 2
    assert report["sharpness"]["acceptable"] == 1
    assert report["sharpness"]["soft_blur"] == 1
    assert report["eyes"]["eyes_open"] == 2
    assert report["eyes"]["blink_or_closed"] == 1
    assert report["cloud_savings"]["editable_rate_usd"] == CLOUD_EDITABLE_RATE
    assert report["cloud_savings"]["local_cost_usd"] == 0.0
    assert report["cloud_savings"]["estimated_cloud_cost_usd"] == 0.24
    assert report["cloud_savings"]["estimated_savings_usd"] == 0.24
    assert report["cloud_savings"]["estimate"] is True
    assert "not a bill" in report["cloud_savings"]["note"].casefold()
    csv_text = report_csv(report)
    assert "estimated_savings_usd,0.24" in csv_text
    assert "Tack Sharp" not in csv_text or "sharpness_tack_sharp,2" in csv_text
    payload = json.loads(json.dumps(report))
    assert payload["cloud_savings"]["note"]


def test_snapshot_crud_restore_history_and_raw_readonly(data_root, tmp_path):
    engine, shoot_id, frames, raw_path = _ready(data_root, tmp_path)
    frame_id = frames[0]["id"]
    before = raw_path.read_bytes()
    before_stat = raw_path.stat()
    store = SnapshotStore(engine)

    listed = store.list_frame(frame_id)
    assert listed["snapshots"] == []
    assert listed["history"]

    engine.db.execute(
        "UPDATE predictions SET sliders_json=? WHERE frame_id=?",
        (
            json.dumps(
                [
                    {**SLIDERS[0], "value": 0.45, "override": 0.45, "source": "manual-after"},
                    {**SLIDERS[1], "value": 5920, "override": 5920, "source": "manual-after"},
                    SLIDERS[2],
                    SLIDERS[3],
                ]
            ),
            frame_id,
        ),
    )
    engine.set_flag(frame_id, pick=1, rating=5, label="Green")

    saved = store.save_snapshot(frame_id, "Brighter Reception")
    assert saved["snapshot"]["name"] == "Brighter Reception"
    snap_id = saved["snapshot"]["id"]
    assert any(item["name"] == "Brighter Reception" for item in saved["snapshots"])

    renamed = store.rename_snapshot(frame_id, snap_id, "B&W Print")
    assert renamed["snapshot"]["name"] == "B&W Print"

    engine.db.execute(
        "UPDATE predictions SET sliders_json=? WHERE frame_id=?",
        (json.dumps(SLIDERS), frame_id),
    )
    engine.set_flag(frame_id, pick=-1, rating=2, label="")
    current = capture_state(engine, frame_id)
    assert current["slider_values"]["Exposure2012"] == 0.10

    restored = store.restore_snapshot(frame_id, snap_id)
    after = capture_state(engine, frame_id)
    assert after["slider_values"]["Exposure2012"] == 0.45
    assert after["slider_values"]["Temperature"] == 5920
    assert after["rating"] == 5
    assert after["pick"] == 1
    labels = [item["label"] for item in restored["history"]]
    assert any(label.startswith("Before restore:") for label in labels)
    assert any(label.startswith("Restored ") for label in labels)
    before_restore = next(item for item in restored["history"] if str(item["label"]).startswith("Before restore:"))
    # The pre-restore live state stays in the timeline.
    store_data = json.loads((Path(engine.root) / "snapshots" / shoot_id / f"{frame_id}.json").read_text(encoding="utf-8"))
    logged = next(item for item in store_data["history"] if item["id"] == before_restore["id"])
    assert logged["state"]["slider_values"]["Exposure2012"] == 0.10
    assert logged["state"]["pick"] == -1

    undone = store.undo(frame_id)
    assert capture_state(engine, frame_id)["slider_values"]["Exposure2012"] == 0.10
    assert undone["can_redo"] is True
    store.redo(frame_id)
    assert capture_state(engine, frame_id)["slider_values"]["Exposure2012"] == 0.45

    deleted = store.delete_snapshot(frame_id, snap_id)
    assert deleted["snapshots"] == []

    report = store.audit_shoot(shoot_id)
    assert report["total_frames"] == 2
    assert report["duplicate_burst_savings"] == 1
    assert report["cloud_savings"]["estimated_savings_usd"] == round(2 * CLOUD_EDITABLE_RATE, 2)
    csv_text = report_csv(report)
    assert "total_frames,2" in csv_text

    assert raw_path.read_bytes() == before
    assert raw_path.stat().st_mtime_ns == before_stat.st_mtime_ns
    assert os.access(raw_path, os.R_OK)
    # Snapshot JSON lives under the data root, never beside the RAW as a rewrite of it.
    snap_file = Path(engine.root) / "snapshots" / shoot_id / f"{frame_id}.json"
    assert snap_file.is_file()
    assert snap_file.resolve() != raw_path.resolve()


def test_http_snapshot_and_audit_routes(data_root, tmp_path, monkeypatch):
    monkeypatch.setenv("AOS_ENGINE_TOKEN", "test-token")
    engine, shoot_id, frames, raw_path = _ready(data_root, tmp_path)
    frame_id = frames[0]["id"]
    app = create_app(data_root)
    with TestClient(app) as client:
        denied = client.get(f"/frames/{frame_id}/snapshots")
        assert denied.status_code == 401

        listed = client.get(f"/frames/{frame_id}/snapshots", headers=TOKEN)
        assert listed.status_code == 200

        created = client.post(
            f"/frames/{frame_id}/snapshots",
            headers=TOKEN,
            json={"name": "AI Baseline"},
        )
        assert created.status_code == 200
        snap_id = created.json()["snapshot"]["id"]

        engine.override(frame_id, "Exposure2012", 0.55)
        restore = client.post(f"/frames/{frame_id}/snapshots/{snap_id}/restore", headers=TOKEN)
        assert restore.status_code == 200
        history = restore.json()["history"]
        assert any(str(item["label"]).startswith("Before restore:") for item in history)

        renamed = client.patch(
            f"/frames/{frame_id}/snapshots/{snap_id}",
            headers=TOKEN,
            json={"name": "AI Baseline v2"},
        )
        assert renamed.status_code == 200
        assert renamed.json()["snapshot"]["name"] == "AI Baseline v2"

        audit = client.get(f"/shoots/{shoot_id}/audit", headers=TOKEN)
        assert audit.status_code == 200
        body = audit.json()
        assert body["total_frames"] == 2
        assert body["cloud_savings"]["estimate"] is True

        as_json = client.get(f"/shoots/{shoot_id}/audit.json", headers=TOKEN)
        assert as_json.status_code == 200
        assert "attachment" in as_json.headers.get("content-disposition", "")
        parsed = json.loads(as_json.text)
        assert parsed["shoot_id"] == shoot_id

        as_csv = client.get(f"/shoots/{shoot_id}/audit.csv", headers=TOKEN)
        assert as_csv.status_code == 200
        assert "estimated_cloud_cost_usd" in as_csv.text

        gone = client.delete(f"/frames/{frame_id}/snapshots/{snap_id}", headers=TOKEN)
        assert gone.status_code == 200
        assert gone.json()["snapshots"] == []

    assert raw_path.is_file()


def test_transfer_atomic_restart_partial_undo_redo(data_root, tmp_path):
    engine, sid, frames, _ = _ready(data_root, tmp_path, sorted(p.name for p in FIXTURES.glob("*.ARW")))
    a, b, c = [frame["id"] for frame in frames]
    url = f"/shoots/{sid}/transfer-history"
    sync = f"/shoots/{sid}/selective-sync"
    groups = dict(exposure_tone=True, tone_curve=True, crop_straighten=True, local_masks=True, heal=True)
    from aos_photo.routes_pro import load_curves, save_curves
    from aos_photo.curves import preset_curves

    save_curves(engine, a, preset_curves("medium-contrast"))
    engine.db.execute("UPDATE predictions SET crop_json=?,local_json=? WHERE frame_id=?",
                      (json.dumps({"angle": 2}), json.dumps({"enabled": False}), a))
    def state(fid):
        pred = engine.prediction(fid)
        return pred["sliders"], pred.get("crop"), pred.get("local"), load_curves(engine, fid)

    before, source = state(b), state(a)
    with TestClient(create_app(data_root)) as client:
        assert client.get(url).status_code == 401
        assert client.post(url, json={}).status_code == 401
        request = dict(source_id=a, frame_ids=[b, "gone"], groups=groups)
        assert client.post(sync, headers=TOKEN, json=request).status_code == 409
        assert state(b) == before
        assert client.get(url, headers=TOKEN).json()["history"] is None
        request["frame_ids"] = [a, b, c, b]
        result = client.post(sync, headers=TOKEN, json=request).json()
        assert result["applied"] == [b, c] and not result["refresh_failed"]
        assert len(result["xmp_files"]) == 2
        after = state(b)
        assert after != before and after[3] == source[3]
        review = client.get(url, headers=TOKEN).json()["history"]
    with TestClient(create_app(data_root)) as client:
        def reverse(plan):
            return client.post(url, headers=TOKEN, json={"token": plan["token"], "eligible": plan["eligible"]})

        assert review == client.get(url, headers=TOKEN).json()["history"]
        engine.db.execute("UPDATE predictions SET crop_json=? WHERE frame_id=?", ('{"angle": 4}', c))
        engine.db.execute("UPDATE frames SET rating=5 WHERE id=?", (b,))
        later = state(c)
        assert reverse(review).status_code == 409
        assert state(b) == after
        plan = client.get(url, headers=TOKEN).json()["history"]
        assert plan["eligible"] == [b] and plan["skipped"] == [c]
        undone = reverse(plan).json()
        assert undone["applied"] == [b] and not undone["refresh_failed"]
        assert state(b) == before and state(c) == later and engine.get_frame(b)["rating"] == 5
        assert reverse(plan).status_code == 409
        redo = client.get(url, headers=TOKEN).json()["history"]
        assert redo["action"] == "redo" and redo["eligible"] == [b]
        assert reverse(redo).json()["applied"] == [b]
        assert state(b) == after and state(c) == later and state(a) == source


def test_offline_transfer_reports_stale_preview_and_can_reverse(data_root, tmp_path, monkeypatch):
    engine, sid, frames, _ = _ready(data_root, tmp_path)
    a, b = [frame["id"] for frame in frames]
    original = engine.prediction(b)["sliders"]
    with TestClient(create_app(data_root)) as client:
        monkeypatch.setattr(client.app.state.engine, "_linear", lambda frame: None)
        result = client.post(f"/shoots/{sid}/selective-sync", headers=TOKEN, json={
            "source_id": a, "frame_ids": [b], "groups": {"exposure_tone": True},
        }).json()
        assert result["refresh_failed"] == [b] and result["applied"] == [b]
        assert engine.prediction(b)["sliders"] != original
        undo = client.post(f"/shoots/{sid}/transfer-history", headers=TOKEN, json={
            "token": result["history"]["token"], "eligible": [b],
        }).json()
        assert undo["refresh_failed"] == [b]
        assert engine.prediction(b)["sliders"] == original


def test_transfer_legacy_curve_noop_and_all_protected(data_root, tmp_path):
    from aos_photo.routes_pro import load_curves, save_curves
    from aos_photo.curves import preset_curves

    engine, sid, frames, _ = _ready(data_root, tmp_path)
    a, b = [frame["id"] for frame in frames]
    folder = data_root / "curves"
    folder.mkdir(exist_ok=True)
    legacy = folder / f"{b}.json"
    previous = preset_curves("strong-contrast")
    legacy.write_text(json.dumps(previous))
    assert load_curves(engine, b) == previous
    url = f"/shoots/{sid}/transfer-history"
    with TestClient(create_app(data_root)) as client:
        def paste():
            return client.post(f"/shoots/{sid}/selective-sync", headers=TOKEN, json={
                "source_id": a, "frame_ids": [b], "groups": {"tone_curve": True},
            }).json()
        def restore(plan):
            return client.post(url, headers=TOKEN, json={"token": plan["token"], "eligible": plan["eligible"]})
        first = paste()
        assert first["applied"] == [b]
        assert paste()["applied"] == []
        plan = client.get(url, headers=TOKEN).json()["history"]
        assert plan["token"] == first["history"]["token"]
        assert restore(plan).status_code == 200
        assert load_curves(engine, b) == previous
        save_curves(engine, b, preset_curves("medium-contrast"))
        blocked = client.get(url, headers=TOKEN).json()["history"]
        assert blocked["eligible"] == [] and blocked["skipped"] == [b]
        assert restore(blocked).status_code == 409
        assert json.loads(legacy.read_text()) == previous
