import os
import shutil
import time

import pytest
from PIL import Image

from aos_engine.raw_decode import file_hash

AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture
def shoot(client, tmp_path):
    engine = client.app.state.engine
    old, new = tmp_path / "card", tmp_path / "copy"
    for name in ("A", "B"):
        (old / name).mkdir(parents=True)
        Image.new("RGB", (64, 48), "red" if name == "A" else "blue").save(old / name / "same.jpg")
    job = engine.create_job("import")["id"]
    result = engine.import_folder(str(old), "Event", job)
    engine.finish_job(job, result)
    sid = result["shoot_id"]
    ids = [f["id"] for f in engine.list_frames(sid)]
    assert len(ids) == 2
    engine.set_flag(ids[0], pick=1, rating=5)
    shutil.copytree(old, new)
    return engine, sid, old, new, ids


def check(client, sid, folder):
    response = client.post(f"/shoots/{sid}/relink/check", headers=AUTH, json={"path": str(folder)})
    jid = response.json()["job_id"]
    for _ in range(200):
        job = client.get(f"/job/{jid}", headers=AUTH).json()
        if job["status"] != "running":
            assert job["status"] == "done", job
            return jid, job["result"]
        time.sleep(.01)
    pytest.fail("Check never completed")


def apply(client, sid, jid):
    return client.post(f"/shoots/{sid}/relink/apply", headers=AUTH, json={"job_id": jid})


def test_offline_move_preserves_decisions_and_sidecars(client, shoot):
    engine, sid, old, new, ids = shoot
    old.rename(old.with_name("gone"))
    sidecar = new / "A/same.xmp"
    sidecar.write_text("external edit")
    jid, result = check(client, sid, new)
    assert result["matched"] == 2 and result["sidecars"] == 1
    assert engine.get_shoot(sid)["path"] == str(old)
    assert apply(client, "other", jid).status_code == 409
    assert apply(client, sid, jid).json()["count"] == 2
    assert apply(client, sid, jid).status_code == 409
    assert engine.get_shoot(sid)["path"] == str(new)
    assert [f["id"] for f in engine.list_frames(sid)] == ids
    assert engine.get_frame(ids[0])["rating"] == 5 and engine.get_frame(ids[0])["pick"] == 1
    assert {f["path"] for f in engine.list_frames(sid)} == {str(p) for p in new.rglob("*.jpg")}
    assert len(engine.list_shoots()) == 1 and sidecar.read_text() == "external edit"


@pytest.mark.parametrize("failure", ["missing", "wrong", "symlink", "late", "sidecar", "busy"])
def test_refuse_partial_or_stale_move(client, shoot, failure):
    engine, sid, old, new, ids = shoot
    target = new / "B/same.jpg"
    if failure == "missing":
        target.unlink()
    elif failure == "wrong":
        stat = target.stat()
        data = target.read_bytes()
        target.write_bytes(data[:-1] + b"x")
        os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    elif failure == "symlink":
        target.unlink()
        target.symlink_to(old / "B/same.jpg")
    jid, result = check(client, sid, new)
    if failure == "late":
        target.write_bytes(b"changed")
    elif failure == "sidecar":
        target.with_suffix(".xmp").write_text("new")
    elif failure == "busy":
        engine.create_job("export", sid)
    else:
        assert result["matched"] == 1 and result["issues"]
    assert apply(client, sid, jid).status_code == 409
    assert engine.get_shoot(sid)["path"] == str(old)
    assert all(engine.get_frame(fid)["path"].startswith(str(old)) for fid in ids)


def test_legacy_requires_connected_source_then_can_move_offline(client, shoot):
    engine, sid, old, new, ids = shoot
    engine.db.execute("UPDATE frames SET file_hash=? WHERE path=?", (file_hash(old / "A/same.jpg"), str(old / "A/same.jpg")))
    gone = old.rename(old.with_name("gone"))
    jid, result = check(client, sid, new)
    assert "older import" in result["issues"][0]
    gone.rename(old)
    jid, result = check(client, sid, old)
    assert result["same"] and apply(client, sid, jid).status_code == 200
    old.rename(gone)
    jid, result = check(client, sid, new)
    assert result["matched"] == 2 and apply(client, sid, jid).status_code == 200
