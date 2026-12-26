"""Exercise card-free recovery using a packaged Mac engine and three disposable volumes."""
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


def detach(path):
    """Allow macOS to release a busy test image after the final read."""
    delays = (.25, .5, 1, 2, 4)
    for attempt in range(len(delays) + 1):
        result = subprocess.run(["hdiutil", "detach", path], stderr=subprocess.PIPE,
                                text=True, env={**os.environ, "LC_ALL": "C"})
        if result.returncode == 0:
            return
        print(result.stderr, file=sys.stderr, flush=True)
        if "resource busy" not in result.stderr.lower() or attempt == len(delays):
            result.check_returncode()
        time.sleep(delays[attempt])


@contextmanager
def volume(root, name, fs, mount):
    image = root / f"{name}.sparseimage"
    if not image.exists():
        subprocess.run(["hdiutil", "create", "-type", "SPARSE", "-size", "320m", "-fs", fs,
                        "-volname", name, image], check=True)
    path = root / mount
    path.mkdir()
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-mountpoint", path, image], check=True)
    try:
        if not os.path.ismount(path) or shutil.disk_usage(path).total > 350 * 1024**2:
            raise RuntimeError("Expected a disposable 320 MiB volume.")
        yield path
    finally:
        detach(path)


def finish(request, job, state="verified"):
    until = time.monotonic() + 90
    while time.monotonic() < until:
        run = request("/backups/latest")["run"]
        assert run["id"] == job["id"]
        if run["state"] != "running":
            assert run["state"] == state, run["message"]
            return run
        time.sleep(.03)
    raise TimeoutError(job)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def run(app, root):
    from benchmark import SAMPLE_SHOOT
    from mac_camera_check import engine

    card = root / "Event"
    card.mkdir()
    for raw in SAMPLE_SHOOT.glob("*.ARW"):
        shutil.copyfile(raw, card / raw.name)
    assert len(list(card.iterdir())) == 3
    sidecar = next(card.iterdir()).with_suffix(".xmp")
    sidecar.write_bytes(b"<test/>")
    expected = {p.name: digest(p) for p in card.iterdir()}
    children = []
    with engine(app, root, on_start=children.append) as request:
        with volume(root, "Primary", "APFS", "First") as primary, volume(root, "Archive", "ExFAT", "Second") as archive:
            plan = request("/backups/plan", dict(source=str(card), destinations=[str(primary), str(archive)]))
            assert not plan["same_volume"]
            initial = finish(request, request("/backups", plan))["id"]
            receipt = request(f"/backups/{initial}/receipt")
            assert receipt["total"] == 8
        card.rename(root / "Offline")
        route = f"/backups/{initial}/rebuild"
        with volume(root, "Primary", "APFS", "Survivor") as source, volume(root, "Spare", "ExFAT", "New") as dest:
            locations = dict(destinations=[str(source), str(dest)])
            target = dest / card.name
            target.mkdir()
            existing = target / sidecar.name
            existing.write_bytes(b"<bad!/>")
            plan = request(route + "/plan", locations)
            failure = finish(request, request(route, plan), "paused")
            assert "mismatch" in failure["message"] and existing.read_bytes() == b"<bad!/>"
            assert not list(target.glob("*.ARW"))
            existing.write_bytes(b"<test/>")
            stamp = existing.stat().st_mtime_ns
            plan = request(route + "/plan", locations)
            assert plan["outputs"][1]["existing"] == 1
            with tempfile.TemporaryFile(dir=dest) as filler:
                block = bytes(1024**2)
                for _ in range(min(340, shutil.disk_usage(dest).free // len(block) - 4)):
                    filler.write(block)
                filler.flush()
                os.fsync(filler.fileno())
                try:
                    request(route, plan)
                except RuntimeError as exc:
                    assert "409" in str(exc) and "Not enough free space" in str(exc), exc
                else:
                    raise AssertionError("Accepted a full volume after review.")
            print("Conflict preserved. Insufficient space blocked at confirmation.")
            interrupted = request(route, request(route + "/plan", locations))
            assert request("/backups/latest")["run"]["state"] == "running"
            children[0].kill()
            children[0].wait(timeout=10)
            with engine(app, root) as restarted:
                assert "Interrupted" in finish(restarted, interrupted, "paused")["message"]
                assert [r["id"] for r in restarted("/backups/history")["items"]] == [initial]
                rebuilt = finish(restarted, restarted(route, restarted(route + "/plan", locations)))["id"]
                assert existing.stat().st_mtime_ns == stamp
                rows = restarted(f"/backups/{rebuilt}/receipt")["items"]
                assert len(rows) == 8 and sum(r["copied"] for r in rows) == 3
                assert restarted(f"/backups/{initial}/receipt") == receipt
                print("Restart recovered. Three RAWs restored and matching XMP kept.")
    with volume(root, "Primary", "APFS", "CheckA") as a, volume(root, "Spare", "ExFAT", "CheckB") as b:
        with engine(app, root) as request:
            finish(request, request(f"/backups/{rebuilt}/audit", dict(destinations=[str(a), str(b)])))
            for path in (a, b):
                for name, sha in expected.items():
                    assert digest(path / card.name / name) == sha
            print("All eight hashes matched independently after both drives remounted.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="aos-rebuild-") as temp:
        run(Path(sys.argv[1]), Path(temp).resolve())
