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
