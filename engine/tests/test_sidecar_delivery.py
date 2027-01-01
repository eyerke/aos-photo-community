"""Round-trip delivery safeguards using temporary originals only."""
from pathlib import Path

from aos_engine.xmp import write_sidecar

TOKEN = {"Authorization": "Bearer test-token"}


def test_original_backups_survive_repeated_writes(tmp_path):
    raw = tmp_path / "session.ARW"
    raw.write_bytes(b"original")
    old = tmp_path / "session.XMP"
    old.write_text("previous")
    for text in ("one", "two", "three"):
        dest = write_sidecar(raw, text, beside=True, staging_dir=tmp_path / "stage", backup_dir=tmp_path / "backup")
        assert dest.samefile(old)
    assert old.read_text() == "three"
    assert {file.read_text() for file in (tmp_path / "backup").iterdir()} == {"previous", "one", "two"}
    assert raw.read_bytes() == b"original"


def test_delivery_selection_collisions_and_retry(client, tmp_path, monkeypatch):
    engine = client.app.state.engine
    frames = []
    predictions = {}
    for key, path in [("one","a/test.ARW"), ("two","b/test.ARW"), ("three","b/last.ARW")]:
        raw = tmp_path / path
        raw.parent.mkdir(exist_ok=True)
        raw.write_bytes(b"original")
        frames.append({"id":key,"filename":raw.name,"path":str(raw)})
        predictions[key] = {"prediction_id":key,"sliders":[{"name":"Exposure2012","value":0.1}]}
    frames[0].update(width=4000, height=6000)
    monkeypatch.setattr(engine,"list_frames",lambda _:frames)
    monkeypatch.setattr(engine,"predictions_for",lambda _:predictions)
    monkeypatch.setattr(engine,"get_shoot",lambda _:{"preset_id":"ey","preset_version":"1"})
    monkeypatch.setattr(engine,"_advance",lambda *_:None)
    base = "/shoots/sample/"
    plan = client.post(base+"write-plan",headers=TOKEN).json()
    assert [(item["width"], item["height"]) for item in plan["items"]] == [(4000, 6000), (None, None), (None, None)]
    paths = [Path(item["staged"]) for item in plan["items"]]
    assert len(set(paths)) == 3

    def send(ids, beside=False):
        return client.post(base+"write-xmp", headers=TOKEN, json={"frame_ids":ids,"beside":beside})

    for bad in ([], None, "one", ["one","missing"]):
        assert send(bad).status_code in (400,409)
    assert not any(p.exists() for p in paths)
    assert send(["one","two"]).json()["files_updated"] == 2
    assert paths[0].is_file() and paths[1].is_file() and not paths[2].exists()
    corrupt = tmp_path / "b/test.xmp"
    corrupt.write_text("damaged metadata")
    first = send(["one","two"], True).json()
    assert first["files_updated"] == 1 and first["failures"][0]["frame_id"] == "two"
    assert corrupt.read_text() == "damaged metadata"
    written = tmp_path / "a/test.xmp"
    written.write_text("subsequent external edit")
    corrupt.unlink()
    assert send(["two"], True).json()["files_updated"] == 1
    assert written.read_text() == "subsequent external edit"
    frames[1]["path"] = str(tmp_path / "a/test.NEF")
    assert send(["one"], True).json()["files_updated"] == 0
    assert written.read_text() == "subsequent external edit"


def test_external_change_after_review_preserves_original_and_sidecar(client, tmp_path, monkeypatch):
    engine = client.app.state.engine
    raw = tmp_path / "one.ARW"
    raw.write_bytes(b"original")
    sidecar = raw.with_suffix(".xmp")
    sidecar.write_text("old")
    frame = {"id":"a", "filename":raw.name, "path":str(raw)}
    monkeypatch.setattr(engine, "list_frames", lambda _: [frame])
    monkeypatch.setattr(engine, "predictions_for", lambda _: {"a":{"prediction_id":"p", "sliders":[]}})
    monkeypatch.setattr(engine, "get_shoot", lambda _: {"id":"check"})
    base = "/shoots/check/"
    revision = client.post(base+"write-plan", headers=TOKEN).json()["items"][0]["revision"]
    sidecar.write_text("new")
    body = {"beside":True, "frame_ids":["a"], "revisions":{"a":revision}}
    response = client.post(base+"write-xmp", headers=TOKEN, json=body)
    assert response.json()["files_updated"] == 0
    assert "changed" in response.json()["failures"][0]["error"]
    assert sidecar.read_text() == "new" and raw.read_bytes() == b"original"


def test_change_during_xmp_flush_is_not_overwritten(monkeypatch, tmp_path):
    import os
    import pytest
    from aos_engine.xmp import destination_revision
    raw = tmp_path / "capture.ARW"
    raw.write_bytes(b"original")
    sidecar = raw.with_suffix(".xmp")
    sidecar.write_text("before")
    original = os.fsync
    def change(fd):
        original(fd)
        sidecar.write_text("external")
    monkeypatch.setattr(os, "fsync", change)
    with pytest.raises(OSError, match="changed while saving"):
        write_sidecar(raw, "ours", beside=True, staging_dir=tmp_path/"stage",
                      backup_dir=tmp_path/"backups", revision=destination_revision(raw))
    assert sidecar.read_text() == "external"
    assert not list(tmp_path.glob("*.tmp"))


def test_staged_review_detects_file_and_source_changes_and_late_writes(client, tmp_path, monkeypatch):
    from aos_engine import xmp

    engine = client.app.state.engine
    raw = tmp_path / "one.ARW"
    raw.write_bytes(b"original")
    frame = {"id": "a", "filename": raw.name, "path": str(raw)}
    monkeypatch.setattr(engine, "list_frames", lambda _: [frame])
    monkeypatch.setattr(engine, "predictions_for", lambda _: {"a": {"prediction_id": "p", "sliders": []}})
    monkeypatch.setattr(engine, "get_shoot", lambda _: {"id": "check"})
    monkeypatch.setattr(engine, "_advance", lambda *_: None)
    base = "/shoots/check/"

    def plan():
        return client.post(base+"write-plan", headers=TOKEN).json()["items"][0]

    def send(item):
        return client.post(base+"write-xmp", headers=TOKEN, json={
            "frame_ids": ["a"], "beside": False, "revisions": {"a": item["staged_revision"]},
        }).json()

    empty = plan()
    assert not empty["staged_existing"]
    assert send(empty)["files_updated"] == 1
    staged = Path(empty["staged"])
    existing = plan()
    assert existing["staged_existing"] and existing["staged_revision"] != empty["staged_revision"]
    assert "changed" in send(empty)["failures"][0]["error"]
    original = staged.read_bytes()
    staged.write_bytes(original + b" ")
    assert "changed" in send(existing)["failures"][0]["error"]
    current = plan()
    raw.with_suffix(".xmp").write_bytes(original)
    assert "changed" in send(current)["failures"][0]["error"]
    assert staged.read_bytes() == original + b" "
    fresh = plan()
    sync = xmp.os.fsync

    def edit_before_replace(fd):
        sync(fd)
        staged.write_bytes(original + b"  ")

    with monkeypatch.context() as patch:
        patch.setattr(xmp.os, "fsync", edit_before_replace)
        assert "changed" in send(fresh)["failures"][0]["error"]
    assert staged.read_bytes() == original + b"  "
    assert not list(staged.parent.glob("*.tmp"))
    assert send(plan())["files_updated"] == 1
    assert any(p.read_bytes() == original + b"  " for p in (engine.root / "backups/xmp/check").iterdir())
    assert raw.read_bytes() == b"original" and raw.with_suffix(".xmp").read_bytes() == original
    raw.unlink()
    offline = plan()
    assert offline["offline"] and offline["staged_revision"]
    assert send(offline)["files_updated"] == 1
    staged.unlink()
    staged.symlink_to(raw.with_suffix(".xmp"))
    assert plan()["staged_revision"] is None
    assert send(offline)["files_updated"] == 0


def test_export_clamp_preserves_newer_slider_edit(client, tmp_path, monkeypatch):
    import json
    from aos_engine import service

    engine = client.app.state.engine
    engine.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES('s','s',?,'edited','2026')",
                      (str(tmp_path),))
    for fid in ("stable", "changed"):
        raw = tmp_path / f"{fid}.ARW"
        raw.write_bytes(b"original")
        engine.db.execute("INSERT INTO frames(id,shoot_id,filename,path) VALUES(?,'s',?,?)",
                          (fid, raw.name, str(raw)))
        engine.db.execute("INSERT INTO predictions(frame_id,shoot_id,prediction_id,sliders_json) VALUES(?,'s',?,?)",
                          (fid, fid, json.dumps([{"name": "Temperature", "value": 1900}])))

    newer = [{"name": "Temperature", "value": 5100}, {"name": "Tint", "value": 8}]

    def interleave(raw, *args, **kwargs):
        path = write_sidecar(raw, *args, **kwargs)
        if raw.stem == "changed":
            engine.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id='changed'", (json.dumps(newer),))
        return path

    monkeypatch.setattr(service, "write_sidecar", interleave)
    result = engine.write_xmp("s", beside=False)
    assert result["files_updated"] == 2
    assert engine.prediction("stable")["sliders"][0]["value"] == 2000
    assert engine.prediction("changed")["sliders"] == newer
