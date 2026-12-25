"""Engine API: auth, import, cull, edit, export, XMP, and the open decisions."""

import time
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}


def _wait(client, job_id: str, timeout: float = 180) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        if last.get("status") in {"done", "error"}:
            return last
        time.sleep(0.4)
    raise AssertionError(f"job timed out: {last}")


def test_health_open_and_other_routes_require_token(client):
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["ok"] is True
    assert body["engine"] == "1.227.0"
    assert body["app"] == "1.0.0"
    assert body["model"] == "lgbm-personal-catalog-1.227.0"
    settings = client.get("/settings", headers=TOKEN).json()
    versions = {row["id"]: row["version"] for row in settings["models"]}
    assert versions["slider-huber"] == "lgbm-personal-catalog-1.227.0"
    assert versions["cull-lambdarank"] == "1.4.0"
    version = client.get("/version", headers=TOKEN).json()
    assert version["engine"] == "1.227.0"
    assert version["app"] == "1.0.0"
    assert version["model"] == "lgbm-personal-catalog-1.227.0"
    assert settings["engine"] == "1.227.0"
    assert settings["app"] == "1.0.0"
    denied = client.get("/shoots")
    assert denied.status_code == 401
    ok = client.get("/version", headers=TOKEN)
    assert ok.status_code == 200
    assert ok.json()["pairing_target"] == 0.72


def test_retouch_is_q13_stub(client):
    off = client.post("/shoots/none/retouch", headers=TOKEN)
    assert off.status_code == 409
    assert off.json()["detail"]["code"] == "Q13"
    added = client.post("/providers", headers=TOKEN, json={"action": "add", "id": "retouch", "kind": "local", "label": "Retouch"})
    assert added.status_code == 200
    on = client.post("/shoots/none/retouch", headers=TOKEN)
    assert on.status_code == 200
    assert on.json()["stub"] is True
    assert on.json()["version"] == "v1.x"
    assert on.json()["mode"] == "local"


def test_import_cull_edit_export_and_xmp(client):
    created = client.post("/shoots", headers=TOKEN, json={"path": str(FIXTURES), "name": "Pixls sample"})
    assert created.status_code == 200
    job = _wait(client, created.json()["job_id"])
    assert job["status"] == "done", job
    shoot_id = job["result"]["shoot_id"]
    assert job["result"]["imported"] == 3

    frames = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]
    cameras = {frame["camera"] for frame in frames}
    assert cameras == {"ILCE-7M3", "ILCE-7RM2"}
    assert any(frame["bit_depth"] == 12 for frame in frames)
    assert all(frame["compressed"] == 1 for frame in frames)
    # Raws were not rewritten.
    for frame in frames:
        assert Path(frame["path"]).stat().st_size == frame["file_size"]

    data = Path(client.app.state.engine.root)
    assert (data / "features" / f"{shoot_id}.parquet").exists()

    culled = _wait(client, client.post(f"/shoots/{shoot_id}/cull", headers=TOKEN, json={"sensitivity": 0.5, "keepers_per_group": 1}).json()["job_id"])
    assert culled["status"] == "done", culled
    assert culled["result"]["frames"] == 3
    assert culled["result"]["keepers"] >= 1

    compact = client.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]
    full = client.get(f"/shoots/{shoot_id}/frames?include_embeddings=true", headers=TOKEN).json()["frames"]
    assert all("embedding_json" in row for row in full)
    assert compact == [{key: value for key, value in row.items() if key != "embedding_json"} for row in full]

    edited = _wait(client, client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset": "ey", "version": "1.0.0"}).json()["job_id"], timeout=240)
    assert edited["status"] == "done", edited
    assert edited["result"]["model"] == "lgbm-personal-catalog-1.227.0"

    consistency = client.get(f"/shoots/{shoot_id}/consistency", headers=TOKEN).json()
    assert consistency["d01"]["status"] == "defined"
    assert "MAD" in consistency["d01"]["formula"]
    assert 0 <= consistency["consistency_score"] <= 100
    assert consistency["skin_note"] == "No faces in this scene."

    frame_id = frames[0]["id"]
    over = client.post(
        f"/shoots/{shoot_id}/overrides",
        headers=TOKEN,
        json={"frame_id": frame_id, "slider": "Exposure2012", "value": 1.25},
    )
    assert over.status_code == 200
    exposure = next(row for row in over.json()["sliders"] if row["name"] == "Exposure2012")
    assert exposure["value"] == 1.25
    assert exposure["override"] == 1.25

    exported = client.post(f"/shoots/{shoot_id}/export", headers=TOKEN, json={"format": "jpeg", "frame_ids": [frame_id]})
    assert exported.status_code == 200
    assert exported.json()["count"] == 1
    assert exported.json()["skipped"] == []
    jpeg = Path(exported.json()["files"][0])
    assert jpeg.exists() and jpeg.stat().st_size > 1000
    from PIL import Image

    with Image.open(jpeg) as image:
        # Full sensor raster. Half-size A7 III is 3012 on the long side; A7R II is 3984.
        assert max(image.size) >= 6000
    tiff = client.post(f"/shoots/{shoot_id}/export", headers=TOKEN, json={"format": "tiff", "frame_ids": [frame_id]})
    assert tiff.json()["count"] == 1
    assert Path(tiff.json()["files"][0]).suffix in {".tif", ".tiff"}

    written = client.post(f"/shoots/{shoot_id}/write-xmp", headers=TOKEN, json={"beside": False})
    assert written.status_code == 200
    assert written.json()["files_updated"] == 3
    assert written.json()["failures"] == []
    assert written.json()["clamped"] == []
    sidecar = Path(written.json()["files"][0])
    text = sidecar.read_text(encoding="utf-8")
    assert "aos:StylePreset" in text
    assert "crs:Exposure2012" in text
    # Staged, not beside the fixture.
    assert sidecar.parent != FIXTURES
    assert not list(FIXTURES.glob("*.xmp"))


def test_catalog_lock_and_pairing(client, tmp_path, monkeypatch):
    import sqlite3

    catalog = tmp_path / "Studio.lrcat"
    conn = sqlite3.connect(catalog)
    conn.executescript(
        """
        CREATE TABLE Adobe_images (id_local INTEGER PRIMARY KEY, captureTime TEXT, rating INT, pick INT, fileFormat TEXT, rootFile INT);
        CREATE TABLE AgLibraryFile (id_local INT, folder INT, baseName TEXT, extension TEXT);
        CREATE TABLE AgLibraryFolder (id_local INT, rootFolder INT, pathFromRoot TEXT);
        CREATE TABLE AgLibraryRootFolder (id_local INT, absolutePath TEXT);
        CREATE TABLE AgHarvestedExifMetadata (image INT, cameraModelRef INT, lensRef INT);
        CREATE TABLE AgInternedExifCameraModel (id_local INT, value TEXT);
        CREATE TABLE AgInternedExifLens (id_local INT, value TEXT);
        CREATE TABLE Adobe_imageDevelopSettings (image INT, text TEXT, processVersion TEXT, whiteBalance TEXT);
        INSERT INTO AgLibraryRootFolder VALUES (1, '/nowhere');
        INSERT INTO AgLibraryFolder VALUES (1, 1, '2023/');
        INSERT INTO AgLibraryFile VALUES (1, 1, 'DSC', 'ARW');
        INSERT INTO Adobe_images VALUES (1, '2023-06-01T12:00:00', 1, 0, 'RAW', 1);
        INSERT INTO AgHarvestedExifMetadata VALUES (1, 1, 1);
        INSERT INTO AgInternedExifCameraModel VALUES (1, 'ILCE-7M3');
        INSERT INTO AgInternedExifLens VALUES (1, 'FE 55mm');
        INSERT INTO Adobe_imageDevelopSettings VALUES (1, 's = { Exposure2012 = 0.7 }', '15.4', 'Custom');
        """
    )
    conn.commit()
    conn.close()
    before = catalog.read_bytes()
    locked = client.post("/inventory", headers=TOKEN, json={"catalog": str(catalog)})
    # No lock yet.
    assert locked.status_code == 200, locked.text
    body = locked.json()
    assert body["rows_parsed"] == body["rows_total"] == 1
    assert body["checksums_match"] is True
    assert body["pairing"]["rate"] == 0.0
    assert body["pairing_below_target"] is True
    assert body["pairing_gate"] is False
    assert catalog.read_bytes() == before

    lock = Path(str(catalog) + ".lock")
    lock.write_text("open", encoding="utf-8")
    refused = client.post("/inventory", headers=TOKEN, json={"catalog": str(catalog)})
    assert refused.status_code == 400
    assert refused.json()["detail"]["code"] == "E-CAT-02"
    assert catalog.read_bytes() == before


def test_prepare_shoot_through_review(client):
    assert client.get("/imports").status_code == 401
    body = {"path": str(FIXTURES), "workflow": "edit", "preset": "clean-editorial"}
    assert client.post("/shoots", headers=TOKEN, json={**body, "workflow": "unknown"}).status_code == 400
    job_id = client.post("/shoots", headers=TOKEN, json=body).json()["job_id"]
    progress = []
    for _ in range(900):
        job = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        progress.append(job["progress"])
        if job["status"] != "running":
            break
        time.sleep(.2)
    assert job["status"] == "done", job
    assert progress == sorted(progress)
    assert job["result"]["preset"].startswith("clean-editorial@")
    sid = job["shoot_id"]
    frames = client.get(f"/shoots/{sid}/proof", headers=TOKEN).json()["frames"]
    assert len(frames) == 3 and all(row["rendered"] for row in frames)
    assert any(row["pick"] == 1 for row in frames)
    engine = client.app.state.engine
    first, second, third = [row["id"] for row in frames]
    keep = engine.prediction(third)
    pixels = Path(keep["after_path"]).read_bytes()
    route = f"/shoots/{sid}/edit"
    for invalid in (None, [], "all", [None]):
        assert client.post(route, headers=TOKEN, json={"frame_ids": invalid}).status_code == 400
    batch = {"frame_ids": [first, second], "preset": "crisp-monochrome"}
    job = client.post(route, headers=TOKEN, json=batch).json()
    assert _wait(client, job["job_id"])["result"]["frames"] == 2
    assert all(engine.prediction(fid)["preset"].startswith("crisp-monochrome@") for fid in (first, second))
    assert engine.prediction(third) == keep
    assert Path(keep["after_path"]).read_bytes() == pixels
    assert engine.get_shoot(sid)["preset_id"] == "clean-editorial"
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image
    changes = {"Exposure2012": .55, "Contrast2012": 24, "Saturation": 15}
    with ThreadPoolExecutor(max_workers=3) as pool:
        writes = [pool.submit(engine.override, third, name, value) for name, value in changes.items()]
        for write in writes:
            write.result(timeout=30)
    prediction = engine.prediction(third)
    values = {r["name"]: r["value"] for r in prediction["sliders"]}
    assert all(values[k] == v for k, v in changes.items())
    with Image.open(prediction["after_path"]) as preview:
        preview.verify()



def test_failed_import_can_be_acknowledged(client, tmp_path):
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "invalid.ARW").touch()
    jid = client.post("/shoots", headers=TOKEN, json={"path": str(folder), "workflow": "edit"}).json()["job_id"]
    assert _wait(client, jid)["status"] == "error"
    assert not client.get("/shoots", headers=TOKEN).json()["shoots"]
    assert client.get("/imports", headers=TOKEN).json()["items"][0]["id"] == jid
    assert client.delete(f"/imports/{jid}", headers=TOKEN).is_success
    assert not client.get("/imports", headers=TOKEN).json()["items"]
