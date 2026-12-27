"""Recovery boundaries before and after publication, including a second restart."""
import os

import pytest

from aos_engine.exporting import publish_unique
from aos_photo.delivery_recovery import Journal, recover_deliveries
from aos_photo.export_presets import run_delivery

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX process recovery")

AUTH = {"Authorization": "Bearer test-token"}


def begin(engine, sid):
    with engine.db.transaction() as conn:
        job = engine.create_job("export", sid, connection=conn)
        journal = Journal(engine.db, job["id"], conn)
    return job["id"], journal


def crash(db, job):
    db.execute("UPDATE delivery_runs SET owner=? WHERE job=?", (2**30, job))
    recover_deliveries(db)


@pytest.fixture
def sample(client):
    engine = client.app.state.engine
    engine.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES ('s','Test','/','edited','now')")
    for i in range(2):
        engine.db.execute("INSERT INTO frames(id,shoot_id,filename,path,sort_index) VALUES (?,'s',?,'/',?)",
                          (str(i), f"photo{i}.jpg", i))
    return engine


@pytest.mark.parametrize("after", [True, False])
def test_crash_around_publication(sample, client, monkeypatch, after):
    from aos_photo import export_presets
    job, journal = begin(sample, "s")
    folder = sample.root / "exports/s/xmp"
    folder.mkdir(parents=True)
    original = folder / "photo0.xmp"
    original.write_text("earlier")
    class AbruptStop(BaseException):
        pass

    def fake_xmp(*args, **kwargs):
        return {"text": "test"}
    monkeypatch.setattr(sample, "write_xmp", fake_xmp)
    with monkeypatch.context() as patch:
        def interrupt(temp, dest, record):
            if after:
                publish_unique(temp, dest, record)
            else:
                record(temp, dest.with_name("photo0-2.xmp"))
            raise AbruptStop()
        patch.setattr(export_presets, "publish_unique", interrupt)
        with pytest.raises(AbruptStop):
            run_delivery(sample, "s", {"preset_ids": ["xmp"]}, job_id=job, journal=journal)
    recover_deliveries(sample.db)
    assert sample.get_job(job)["status"] == "running"
    crash(sample.db, job)
    recovered = client.get("/shoots/s/export/unfinished", headers=AUTH).json()
    assert recovered["saved"] == int(after) and recovered["remaining"] == 2 - int(after)
    assert recovered["interrupted"] and original.read_text() == "earlier"
    prior = sample.get_job(job)["result"]
    with sample.db.transaction() as conn:
        retry = sample.create_job("export", "s", connection=conn)
        Journal(sample.db, retry["id"], conn, prior)
    crash(sample.db, retry["id"])
    resumed = run_delivery(sample, "s", {"resume_job": retry["id"]})
    assert len(resumed["files"]) == 2
    assert {p.name for p in folder.iterdir()} == {"photo0.xmp", "photo0-2.xmp", "photo1.xmp"}
    assert not sample.db.query("SELECT * FROM delivery_links")


def test_recover_separate_image_and_sidecar_and_reject_replacement(sample, client):
    job, journal = begin(sample, "s")
    folder = sample.root / "exports/s"
    folder.mkdir(parents=True)
    journal.start(dict(plan={}, order=["0"], settings=[dict(name="Print")], files=[], sizes=[], identities=[],
                       output_folder=str(folder), remaining=[["0", "print", None]], total=1))
    temp = folder / "work.tmp"
    temp.write_bytes(b"jpeg")
    photo = publish_unique(temp, folder / "A.jpg", journal.before_link(("0", "print"), True))
    temp.unlink()
    crash(sample.db, job)
    result = sample.get_job(job)["result"]
    assert result["remaining"] == [["0", "print", "A"]]
    assert result["files"] == [str(photo)]
    temp.write_bytes(b"edit")
    temp.replace(photo)
    response = client.post("/shoots/s/export/delivery", headers=AUTH, json={"resume_job": job})
    assert response.status_code == 409
    assert "changed" in response.json()["detail"]["message"]
    assert photo.read_bytes() == b"edit"


def test_recovery_before_start_and_after_last_link(sample):
    job, _ = begin(sample, "s")
    crash(sample.db, job)
    assert sample.get_job(job)["status"] == "error"
    job, journal = begin(sample, "s")
    journal.start(dict(plan={}, settings=[], order=["1"], total=1, files=[], identities=[], sizes=[],
                       remaining=[["1", "web", None]]))
    temp = sample.root / "a.tmp"
    temp.write_bytes(b"test")
    publish_unique(temp, sample.root / "a.jpg", journal.before_link(("1", "web")))
    crash(sample.db, job)
    assert sample.get_job(job)["status"] == "done"
    assert sample.get_job(job)["result"]["file_count"] == 1
    assert not sample.db.query("SELECT * FROM delivery_runs")


def test_recovery_preserves_sidecar_fingerprint_across_two_crashes(sample):
    job, journal = begin(sample, "s")
    folder = sample.root / "exports/s"
    folder.mkdir(parents=True)
    journal.start(dict(plan={}, order=["0"], settings=[dict(name="Print")], files=[], sizes=[], identities=[],
                       output_folder=str(folder), remaining=[["0", "print", None]], total=1))
    temp = folder / "work.tmp"
    temp.write_bytes(b"jpeg")
    photo = publish_unique(temp, folder / "A.jpg", journal.before_link(("0", "print"), True, "first-edit"))
    temp.unlink()
    crash(sample.db, job)
    result = sample.get_job(job)["result"]
    assert result["sidecar_fingerprints"] == {str(photo.with_suffix(".xmp")): "first-edit"}
    with sample.db.transaction() as conn:
        retry = sample.create_job("export", "s", connection=conn)
        journal = Journal(sample.db, retry["id"], conn, result)
    temp.write_bytes(b"xmp")
    sidecar = publish_unique(temp, folder / "A.xmp", journal.before_link(("0", "print")))
    temp.unlink()
    crash(sample.db, retry["id"])
    final = sample.get_job(retry["id"])["result"]
    assert not final["remaining"] and not final["sidecar_fingerprints"]
    assert final["files"] == [str(photo), str(sidecar)]


def test_resumed_images_keep_original_credit_and_privacy(sample, client, monkeypatch):
    import shutil

    import numpy as np
    from PIL import Image

    from aos_photo import export_presets

    if not shutil.which("exiftool"):
        pytest.skip("ExifTool required")
    body = {"preset_ids": ["print"], "iptc": {"creator": "First client"}, "include_source_metadata": False}
    job, journal = begin(sample, "s")
    monkeypatch.setattr(export_presets, "_render_developed", lambda *args: np.ones((32, 32, 3), dtype=np.float32))

    class Interrupted(BaseException):
        pass

    def stop_after_first_image(*args, **kwargs):
        result = write(*args, **kwargs)
        assert result.exists()
        raise Interrupted()

    write = export_presets.export_image
    with monkeypatch.context() as patch:
        patch.setattr(export_presets, "export_image", stop_after_first_image)
        with pytest.raises(Interrupted):
            run_delivery(sample, "s", body, job_id=job, journal=journal)
    crash(sample.db, job)
    assert len(sample.get_job(job)["result"]["files"]) == 1
    resumed = run_delivery(sample, "s", {"resume_job": job, "iptc": {"creator": "Second client"},
                                        "include_source_metadata": True})
    assert len(set(resumed["files"])) == 2
    for path in resumed["files"]:
        with Image.open(path) as image:
            assert b"First client" in image.info["xmp"]
            assert b"Second client" not in image.info["xmp"]


def test_reject_bad_credit_before_queueing(sample, client):
    response = client.post("/shoots/s/export/delivery", headers=AUTH, json={"iptc": {"rating": "5"}})
    assert response.status_code == 400
    assert not sample.db.query("SELECT id FROM jobs WHERE kind='export'")


def test_replay_keeps_filename_to_frame_mapping_after_a_crash(sample):
    job, journal = begin(sample, "s")
    folder = sample.root / "exports/s/Proofs"
    folder.mkdir(parents=True)
    journal.start(dict(plan={"gallery": True}, order=["0", "1"], settings=[dict(name="Web")], files=[],
                       gallery_code="a"*24, gallery_frames=[], sizes=[], identities=[],
                       output_folder=str(folder), remaining=[["0", "web", None], ["1", "web", None]], total=2))
    temp = folder / "work.tmp"
    temp.write_bytes(b"jpeg")
    path = publish_unique(temp, folder / "client.jpg", journal.before_link(("1", "web")))
    temp.unlink()
    crash(sample.db, job)
    result = sample.get_job(job)["result"]
    assert result["files"] == [str(path)] and result["gallery_frames"] == ["1"]
    assert result["gallery_code"] == "a"*24 and result["remaining"] == [["0", "web", None]]
