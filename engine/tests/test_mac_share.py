from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from aos_photo.routes_export import share_files


@pytest.fixture
def delivery(tmp_path):
    alias = tmp_path.parent / (tmp_path.name + "-alias")
    alias.symlink_to(tmp_path, target_is_directory=True)
    tmp_path = alias
    folder = tmp_path / "exports" / "shoot"
    folder.mkdir(parents=True)
    files = [folder / name for name in ("A.jpg", "B.tif", "B.xmp")]
    for path in files:
        path.write_bytes(b"test")
    (folder / "unrelated.jpg").write_bytes(b"other")
    job = dict(kind="export", shoot_id="shoot", status="done",
               result=dict(files=list(map(str, files)), sizes=[4] * 3,
                           identities=[[s.st_dev, s.st_ino, s.st_mtime_ns] for s in (f.stat() for f in files)],
                           file_count=3, output_folder=str(folder)))
    return SimpleNamespace(root=tmp_path, get_job=lambda _: job), job, files


def test_share_limits_to_receipt_images(delivery):
    engine, _, files = delivery
    assert share_files(engine, "job") == list(map(str, files[:2]))


@pytest.mark.parametrize("problem", ["deleted", "truncated", "replaced", "symlink", "escape", "partial", "wrong_job", "stopped"])
def test_share_rejects_entire_changed_set(delivery, problem):
    engine, job, files = delivery
    if problem == "deleted":
        files[1].unlink()
    elif problem == "truncated":
        files[1].write_bytes(b"x")
    elif problem == "replaced":
        replacement = engine.root / "new.tif"
        replacement.write_bytes(b"same")
        replacement.replace(files[1])
    elif problem == "symlink":
        files[1].unlink()
        files[1].symlink_to(files[0])
    elif problem == "escape":
        other = engine.root / "private.jpg"
        other.write_bytes(b"test")
        job["result"]["files"][1] = str(other)
    elif problem == "partial":
        job["result"]["remaining"] = ["photo"]
    elif problem == "wrong_job":
        job["kind"] = "import"
    else:
        job["status"] = "cancelled"
    with pytest.raises(HTTPException) as exc:
        share_files(engine, "job")
    assert exc.value.status_code == 409


def test_share_requires_auth(client):
    assert client.get("/export/delivery/jobs/job_1/share-files").status_code == 401


def test_saved_preview_is_authenticated(client):
    assert client.get("/export/delivery/jobs/job_1/preview/0").status_code == 401


def test_saved_preview_uses_color_profile_and_discards_metadata(delivery):
    import io
    from PIL import Image
    from aos_engine.pipeline import srgb_icc
    from aos_photo.routes_export import _saved_preview

    engine, job, files = delivery
    exif = Image.Exif()
    exif[315] = "Private photographer"
    Image.new("RGB", (3200, 1200), (134, 61, 23)).save(files[1], icc_profile=srgb_icc(), exif=exif)
    info = files[1].stat()
    job["result"]["sizes"][1] = info.st_size
    job["result"]["identities"][1] = [info.st_dev, info.st_ino, info.st_mtime_ns]
    with Image.open(io.BytesIO(_saved_preview(engine, "job", 1))) as preview:
        assert preview.format == "PNG" and preview.size == (1600, 600)
        assert preview.getpixel((0, 0)) == (134, 61, 23)
        assert preview.info["icc_profile"] == srgb_icc()
        assert not preview.getexif()
    for index in (-1, 2, 3):
        with pytest.raises(HTTPException) as exc:
            _saved_preview(engine, "job", index)
        assert exc.value.status_code == 404
    files[1].write_bytes(b"changed")
    with pytest.raises(HTTPException) as exc:
        _saved_preview(engine, "job", 1)
    assert exc.value.status_code == 409


def test_photos_receipt_only_includes_completed_jpegs(delivery):
    engine, job, files = delivery
    info = files[0].stat()
    assert share_files(engine, "job", photos=True) == [
        dict(path=str(files[0]), size=info.st_size, identity=[info.st_dev, info.st_ino, info.st_mtime_ns])]
    files[0].unlink()
    with pytest.raises(HTTPException):
        share_files(engine, "job", photos=True)


def test_photos_receipt_requires_authorization_header(client):
    assert client.get("/export/delivery/jobs/job_1/photos-receipt").status_code == 401


def test_preview_checks_selected_file_but_handoff_still_requires_all_images(delivery):
    from PIL import Image
    from aos_engine.pipeline import srgb_icc
    from aos_photo.routes_export import _saved_preview

    engine, job, files = delivery
    Image.new("RGB", (20, 30)).save(files[0], icc_profile=srgb_icc())
    info = files[0].stat()
    job["result"]["sizes"][0] = info.st_size
    job["result"]["identities"][0] = [info.st_dev, info.st_ino, info.st_mtime_ns]
    files[1].unlink()
    assert _saved_preview(engine, "job", 0).startswith(b"\x89PNG")
    for action in [lambda: _saved_preview(engine, "job", 1),
                   lambda: share_files(engine, "job"), lambda: share_files(engine, "job", photos=True)]:
        with pytest.raises(HTTPException) as exc:
            action()
        assert exc.value.status_code == 409


@pytest.mark.parametrize("key,value", [
    ("files", [None, "x", "y"]), ("sizes", "444"), ("identities", [None] * 3),
    ("file_count", 3.0), ("output_folder", 7), ("output_folder", "\x00"),
])
def test_invalid_receipt_is_a_conflict(delivery, key, value):
    engine, job, _ = delivery
    job["result"][key] = value
    with pytest.raises(HTTPException) as exc:
        share_files(engine, "job")
    assert exc.value.status_code == 409


@pytest.mark.parametrize("action,args", [("finder", ["-R"]), ("preview", ["-a", "/System/Applications/Preview.app"])])
def test_single_image_mac_handoff(client, delivery, monkeypatch, action, args):
    from aos_photo import routes_export as routes
    engine, _, files = delivery
    calls = []
    monkeypatch.setattr(routes, "_engine", lambda request: engine)
    monkeypatch.setattr(routes, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(routes, "subprocess", SimpleNamespace(
        run=lambda command, **opts: calls.append(command), DEVNULL=-3))
    path = "/export/delivery/jobs/job/image/"
    auth = {"Authorization": "Bearer test-token"}
    assert client.post(path + "1/" + action + "?access_token=test-token").status_code == 401
    assert client.post(path + "1/other", headers=auth).status_code == 422
    for index in [-1, 2, 3]:
        assert client.post(f"{path}{index}/{action}", headers=auth).status_code == 404
    assert not calls
    files[0].unlink()
    assert client.post(path + "1/" + action, headers=auth, json={"path": "/ignore"}).json() == {"ok": True}
    assert calls == [["/usr/bin/open", *args, str(files[1])]]
    other = files[1].with_suffix(".new")
    other.write_bytes(b"same")
    other.replace(files[1])
    assert client.post(path + "1/" + action, headers=auth).status_code == 409
    assert len(calls) == 1


def test_finder_timeout_then_retry_uses_same_receipt(client, delivery, monkeypatch):
    import subprocess
    from aos_photo import routes_export as routes

    engine, _, files = delivery
    calls = []

    def reveal(command, *, timeout, check, **kwargs):
        assert command == ["/usr/bin/open", "-R", str(files[1])]
        assert check and 0 < timeout <= 8
        calls.append(command)
        if len(calls) == 1:
            raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(routes, "_engine", lambda request: engine)
    monkeypatch.setattr(routes, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(routes, "subprocess", SimpleNamespace(
        run=reveal, DEVNULL=subprocess.DEVNULL, SubprocessError=subprocess.SubprocessError))
    endpoint = "/export/delivery/jobs/job/image/1/finder"
    auth = {"Authorization": "Bearer test-token"}
    assert client.post(endpoint, headers=auth).status_code == 503
    assert len(calls) == 1
    assert client.post(endpoint, headers=auth).json() == {"ok": True}
    assert len(calls) == 2


@pytest.mark.parametrize("fields", [dict(completed=1), dict(total=1), dict(total=2, completed=1),
                                    dict(total=True, completed=1), dict(total=4, completed=4),
                                    dict(count=2), dict(count=True)])
def test_share_rejects_inconsistent_receipts(delivery, fields):
    engine, job, _ = delivery
    job["result"].update(fields)
    with pytest.raises(HTTPException) as exc:
        share_files(engine, "job")
    assert exc.value.status_code == 409


def test_two_names_for_one_image_cannot_be_delivered_twice(delivery):
    engine, job, files = delivery
    job["result"].update(total=2, completed=2, count=3)
    assert len(share_files(engine, "job")) == 2
    files[1].unlink()
    files[1].hardlink_to(files[0])
    job["result"]["identities"][1] = job["result"]["identities"][0]
    for photos in (True, False):
        with pytest.raises(HTTPException) as exc:
            share_files(engine, "job", photos=photos)
        assert exc.value.status_code == 409
