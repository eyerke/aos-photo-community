"""Exercise backup, volume loss and relinking with two disposable Mac disk images."""
from contextlib import ExitStack, contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "engine"))


@contextmanager
def mounted(image, mount):
    mount.mkdir(exist_ok=True)
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-mountpoint", mount, image], check=True)
    try:
        assert os.path.ismount(mount)
        yield mount
    finally:
        subprocess.run(["hdiutil", "detach", mount], check=True)


def hashes(folder):
    result = {}
    for path in folder.glob("*.ARW"):
        if path.name.startswith("._"):
            print("AppleDouble entry", path.name, flush=True)
            continue
        with path.open("rb") as stream:
            result[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return result


def run(root):
    os.environ["AOS_DATA_DIR"] = str(root / "library")
    from aos_engine.relink import Relinker
    from aos_engine.service import Engine
    from aos_photo import backup

    engine = Engine(root / "library")
    relink = Relinker(engine)
    source = root / "Event"
    source.mkdir()
    for raw in (REPO / "tests/fixtures/raws/sample-shoot").glob("*.ARW"):
        shutil.copy2(raw, source / raw.name)
    original = hashes(source)
    assert len(original) == 3
    images = []
    for fs in ("APFS", "ExFAT"):
        image = root / f"{fs}.sparseimage"
        subprocess.run(["hdiutil", "create", "-type", "SPARSE", "-size", "320m", "-fs", fs,
                        "-volname", f"Test{fs}", image], check=True)
        images.append((image, root / fs))
    job = engine.create_job("import")["id"]
    result = engine.import_folder(str(source), "Test", job)
    engine.finish_job(job, result)
    sid = result["shoot_id"]
    ids = [f["id"] for f in engine.list_frames(sid)]
    engine.set_flag(ids[0], pick=1, rating=5)
    with ExitStack() as stack:
        primary = stack.enter_context(mounted(*images[0]))
        secondary = images[1][1]
        destinations = [str(primary), str(secondary)]

        def verify_folder():
            job_id = engine.create_job("relink", sid)["id"]
            report = relink.check(sid, str(secondary / source.name), job_id)
            assert report["matched"] == 3
            engine.finish_job(job_id, report)
            return job_id

        with mounted(*images[1]):
            args = backup.plan(str(source), destinations)
            assert not args[0]["same_volume"]
            for stop in (-1, 0, 1):
                cancel = threading.Event()

                def progress(count, name, index):
                    if index == stop:
                        cancel.set()
                try:
                    backup.execute(*args, cancel, progress)
                except backup.Paused:
                    pass
                else:
                    raise AssertionError("Interrupted backup reported success")
                for base in (primary, secondary):
                    assert not list(base.rglob("*.partial")) and not hashes(base / source.name)
            rows = backup.execute(*args, threading.Event(), lambda *_: None)
            assert len(rows) == 6 and all(row["copied"] for row in rows)
            for destination in (primary, secondary):
                actual = hashes(destination / source.name)
                assert actual == original, (destination, actual, original)
            manager = backup.BackupManager(engine)
            receipt = manager.start(backup.plan(str(source), destinations)[0])
            assert manager.lock.acquire(timeout=60)
            manager.lock.release()
            assert manager.latest()["state"] == "verified"
            stale = verify_folder()
        try:
            relink.apply(sid, stale)
        except (OSError, ValueError):
            pass
        else:
            raise AssertionError("Detached volume accepted")
        assert engine.get_shoot(sid)["path"] == str(source)
        secondary = root / "Remounted"
        destinations[1] = str(secondary)
        with mounted(images[1][0], secondary):
            rows = backup.execute(*backup.plan(str(source), destinations), threading.Event(), lambda *_: None)
            assert len(rows) == 6 and not any(row["copied"] for row in rows)
            renamed = source.rename(root / "Disconnected")
            manager.start({"destinations": destinations}, audit_of=receipt)
            assert manager.lock.acquire(timeout=60)
            manager.lock.release()
            checked = manager.latest()
            assert checked["state"] == "verified" and checked["completed"] == 6
            assert checked["summary"]["audit_of"] == receipt and not source.exists()
            print("Verified 6 receipt hashes after remount under a new path with source offline.")
            relink.apply(sid, verify_folder())
            assert [f["id"] for f in engine.list_frames(sid)] == ids
            assert engine.get_frame(ids[0])["rating"] == 5 and len(engine.list_shoots()) == 1
            assert hashes(renamed) == hashes(primary / source.name) == hashes(secondary / source.name) == original
            print("Verified 3 pauses, 6 copies, 6 reuses, offline rejection, relink and original hashes.")


if __name__ == "__main__":
    if not __debug__ or sys.platform != "darwin":
        raise SystemExit("Run on macOS with assertions enabled.")
    with tempfile.TemporaryDirectory(prefix="aos-volumes-") as temp:
        run(Path(temp).resolve())
