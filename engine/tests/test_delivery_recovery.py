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
    assert resumed["origins"] == ["0", "1"]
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
        patch.setattr("aos_engine.adobe_proxy.converter", lambda: None)
        patch.setattr(export_presets, "export_image", stop_after_first_image)
        with pytest.raises(Interrupted):
            run_delivery(sample, "s", body, job_id=job, journal=journal)
    crash(sample.db, job)
    assert len(sample.get_job(job)["result"]["files"]) == 1
    assert sample.get_job(job)["result"]["use_adobe"] is False
    monkeypatch.setattr("aos_engine.adobe_proxy.converter", lambda: "newly available")
    monkeypatch.setattr("aos_engine.adobe_develop.print_pixels",
                        lambda *a, **kw: pytest.fail("Renderer switched after crash"))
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
    assert result["origins"] == ["1"]
    assert result["gallery_code"] == "a"*24 and result["remaining"] == [["0", "web", None]]


def studio_plan(sample):
    from aos_photo import studio_delivery

    sample.db.executemany(
        "INSERT INTO predictions(frame_id, shoot_id, sliders_json) VALUES (?, 's', '[]')",
        [("0",), ("1",)],
    )
    draft = studio_delivery.prepare(sample, "s", "shoot", None)
    return {
        "frame_ids": ["0", "1"],
        "preset_ids": ["xmp"],
        "studio_delivery": draft["review"],
    }


@pytest.mark.parametrize("change", ["sliders", "curves", "color", "rating"])
def test_studio_checks_each_frame_again_before_link(sample, monkeypatch, change):
    plan = studio_plan(sample)

    def xmp(*args, **kwargs):
        if kwargs["delivery_frame"]["id"] == "0":
            if change == "sliders":
                sample.db.execute(
                    "UPDATE predictions SET sliders_json='[1]' WHERE frame_id='0'"
                )
            elif change == "curves":
                sample.db.execute("INSERT INTO edit_curves VALUES ('0','{}')")
            elif change == "color":
                folder = sample.root / "color" / "s"
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "0.json").write_text("{}")
            else:
                sample.db.execute("UPDATE frames SET rating=2 WHERE id='0'")
        return {"text": "reviewed edits"}

    monkeypatch.setattr(sample, "write_xmp", xmp)
    result = run_delivery(sample, "s", plan)
    assert result["origins"] == ["1"]
    assert result["remaining"] == [["0", "xmp", None]]
    assert "changed during export" in result["skipped"][0]["error"]
    folder = sample.root / "exports" / "s" / plan["studio_delivery"]["folder"]
    assert [p.name for p in folder.iterdir()] == ["photo1.xmp"]


def test_stale_review_before_and_after_queue_keeps_resume_point(
    sample, client, monkeypatch
):
    from aos_photo import routes_export

    plan = studio_plan(sample)
    monkeypatch.setattr(sample, "write_xmp", lambda *args, **kwargs: {"text": "safe"})
    job = sample.create_job("export", "s")
    sample.cancel_job(job["id"])
    previous = run_delivery(sample, "s", plan, job_id=job["id"])
    assert len(previous["remaining"]) == 2
    queued = []
    monkeypatch.setattr(routes_export._POOL, "submit", queued.append)

    def resume(key):
        return client.post(
            "/shoots/s/export/delivery", headers=AUTH, json={"resume_job": key}
        )

    def unfinished():
        return client.get("/shoots/s/export/unfinished", headers=AUTH).json()

    def edit(value):
        sample.db.execute(
            "UPDATE predictions SET crop_json=? WHERE frame_id='1'", (value,)
        )

    edit("{}")
    assert resume(job["id"]).status_code == 409
    assert not queued and unfinished()["job_id"] == job["id"]
    edit(None)
    key = resume(job["id"]).json()["job_id"]
    edit("{}")
    queued.pop()()
    assert unfinished()["job_id"] == key and unfinished()["remaining"] == 2
    assert sample.get_job(key)["result"] == previous
    assert not sample.db.query("SELECT * FROM delivery_runs")
    edit(None)
    final = resume(key).json()["job_id"]
    queued.pop()()
    assert sample.get_job(final)["result"]["origins"] == ["0", "1"]
    assert unfinished() == {}


@pytest.mark.parametrize("payload", [
    {"preset_ids": []}, {"preset_ids": ["web", "deleted"]},
    {"presets": ["web"], "preset_ids": ["print"]}, {"preset": ""},
    {"preset_ids": [False]}, {"preset_ids": {"web": True}},
    {"frame_ids": None}, {"frame_ids": []}, {"frame_ids": "0"}, {"frame_ids": ["0", "unknown"]},
    {"frame_ids": ["0", "0"]}, {"frame_ids": ["0", 1]},
])
def test_invalid_delivery_cannot_displace_resumable_job(client, sample, payload):
    engine = sample
    previous = engine.create_job("export", "s")["id"]
    engine.cancel_job(previous)
    run_delivery(engine, "s", {"preset_ids": ["xmp"]}, job_id=previous)
    pending = client.get("/shoots/s/export/unfinished", headers=AUTH).json()
    assert pending["job_id"] == previous and pending["remaining"] == 2
    response = client.post("/shoots/s/export/delivery", headers=AUTH, json=payload)
    assert response.status_code == 400
    assert client.get("/shoots/s/export/unfinished", headers=AUTH).json() == pending
    with pytest.raises(ValueError):
        run_delivery(engine, "s", payload)
    assert not any(p.is_file() for p in (engine.root / "exports" / "s").rglob("*"))


def test_legacy_export_rejects_unavailable_preset(client, sample):
    # display-p3 is available only through the delivery route. The simple
    # endpoint must not substitute an sRGB JPEG for that TIFF.
    for preset in ("display-p3", "removed-preset", ""):
        response = client.post("/shoots/s/export", headers=AUTH,
                               json={"format": "tiff", "preset": preset, "frame_ids": ["0"]})
        assert response.status_code == 400
    assert not (sample.root / "exports" / "s").exists()


def test_reviewed_delivery_requires_explicit_ids(client, sample, monkeypatch):
    from aos_photo import routes_export

    queued = []
    monkeypatch.setattr(routes_export._POOL, "submit", queued.append)
    body = studio_plan(sample)
    del body["frame_ids"]
    result = client.post("/shoots/s/export/delivery", headers=AUTH, json=body)
    assert result.status_code == 400 and not queued


@pytest.mark.parametrize("change", ["new", "removed", "preset"])
def test_delivery_scope_and_preset_stay_fixed_while_queued(client, sample, monkeypatch, change):
    from aos_photo import routes_export
    from aos_photo.export_presets import PresetStore

    queued = []
    monkeypatch.setattr(routes_export._POOL, "submit", queued.append)
    monkeypatch.setattr(sample, "write_xmp", lambda *args, **kwargs: {"text": "safe"})
    store = PresetStore(sample.root)
    preset = store.upsert({"name": "Selection", "format": "xmp"})
    result = client.post("/shoots/s/export/delivery", headers=AUTH, json={"preset": preset["id"]})
    assert result.status_code == 200 and len(queued) == 1
    if change == "new":
        sample.db.execute("INSERT INTO frames(id,shoot_id,filename,path,sort_index) VALUES ('2','s','new.jpg','/',2)")
    elif change == "removed":
        sample.db.execute("DELETE FROM frames WHERE id='1'")
    else:
        store.upsert({"id": preset["id"], "name": "Selection", "format": "jpeg"})
    queued.pop()()
    job = sample.get_job(result.json()["job_id"])
    if change == "new":
        assert job["status"] == "done" and job["result"]["origins"] == ["0", "1"]
    else:
        assert job["status"] == "error"
        assert not (sample.root / "exports" / "s").exists()


@pytest.mark.parametrize("route", ["/export", "/shoots/s/export", "/shoots/s/export/delivery"])
def test_null_selection_never_means_export_everything(client, sample, route):
    result = client.post(route, headers=AUTH, json={"shoot_id": "s", "format": "jpeg", "frame_ids": None})
    assert result.status_code == 400
    assert not sample.db.query("SELECT id FROM jobs WHERE kind='export'")
