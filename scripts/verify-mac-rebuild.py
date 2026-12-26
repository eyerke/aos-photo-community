"""Exercise card-free recovery using a packaged Mac engine and three disposable volumes."""
from contextlib import contextmanager
import errno
import hashlib
import os
from pathlib import Path
import plistlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time


def attached_device(image):
    """Find only the backing disk for this test's exact sparse image."""
    info = plistlib.loads(subprocess.check_output(["hdiutil", "info", "-plist"], timeout=15))
    matches = [entry for entry in info["images"]
               if entry.get("image-path") and Path(entry["image-path"]).resolve() == image.resolve()]
    if not matches:
        return None
    entry, = matches
    for entity in entry["system-entities"]:
        device = entity.get("dev-entry", "")
        if re.fullmatch(r"/dev/disk[0-9]+", device):
            return device
    raise RuntimeError("Cannot identify the backing disk for the test image")


def detach(path, image=None):
    """Allow macOS to release a busy test image after the final read."""
    delays = (.25, .5, 1, 2, 4)
    for attempt in range(len(delays) + 1):
        # APFS can lose the mount point before its backing disk is ejected.
        # Resolve by image on each retry, never reuse an old disk number.
        target = attached_device(image) if attempt and image else path
        if target is None and not os.path.ismount(path):
            return
        result = subprocess.run(["hdiutil", "detach", target or path], stderr=subprocess.PIPE,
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
        if os.path.ismount(path):
            detach(path, image)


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


def fill_during_write(request, child, plan, card, primary, archive):
    """Exhaust only the small disposable archive after a RAW write begins."""
    assert os.path.ismount(archive) and shutil.disk_usage(archive).total <= 350 * 1024**2
    first = min(card.iterdir())
    target = archive / card.name
    job = request("/backups", plan)
    until = time.monotonic() + 5
    with tempfile.TemporaryFile(dir=archive, buffering=0) as filler:
        try:
            while time.monotonic() < until:
                partial = next(target.glob(".aos-copy-*.partial"), None)
                if partial and partial.stat().st_size:
                    child.send_signal(signal.SIGSTOP)
                    break
                time.sleep(.001)
            else:
                raise TimeoutError("No active archive write observed")
            written = partial.stat().st_size
            assert 0 < written < first.stat().st_size, written
            block = bytes(1024**2)
            try:
                for _ in range(351):
                    filler.write(block)
                raise AssertionError("Archive did not fill")
            except OSError as exc:
                if exc.errno != errno.ENOSPC:
                    raise
        finally:
            child.send_signal(signal.SIGCONT)
        failure = finish(request, job, "paused")
        assert "No space" in failure["message"] or "Errno 28" in failure["message"], failure
        assert not request("/backups/history")["items"]
        for folder in (primary / card.name, target):
            assert not list(folder.iterdir())
        print(f"Archive filled during RAW write after {written} bytes. No published files or partials.")


def disconnect_during_audit(request, child, receipt, a, b):
    """Stop only this test engine while macOS removes our idle second image."""
    history = request("/backups/history")
    job = request(f"/backups/{receipt}/audit", dict(destinations=[str(a), str(b)]))
    until = time.monotonic() + 5
    while time.monotonic() < until:
        status = request("/backups/latest")["run"]
        assert status["id"] == job["id"] and status["state"] == "running", status
        if (status["message"] or "").startswith("Checking primary"):
            break
    else:
        raise TimeoutError("No primary read observed")
    try:
        child.send_signal(signal.SIGSTOP)
        detach(b, b.parent / "Spare.sparseimage")
        assert not os.path.ismount(b)
    finally:
        child.send_signal(signal.SIGCONT)
    failed = finish(request, job, "paused")
    assert "Reconnect" in failed["message"] or "Destination changed" in failed["message"], failed
    assert request("/backups/history") == history
    try:
        request(f"/backups/{job['id']}/receipt")
    except RuntimeError as exc:
        assert "404" in str(exc)
    else:
        raise AssertionError("Interrupted verification produced a receipt.")
    print("ExFAT detached during a running audit. The worker paused and retained verified history.")


def run(app, root, *, disconnect=False):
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
            if disconnect:
                fill_during_write(request, children[0], plan, card, primary, archive)
                plan = request("/backups/plan", dict(source=str(card), destinations=[str(primary), str(archive)]))
            initial = finish(request, request("/backups", plan))["id"]
            assert request(f"/backups/{initial}/primary", {})["path"] == str(primary / card.name)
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
                assert restarted(f"/backups/{rebuilt}/primary", {})["path"] == str(source / card.name)
                assert existing.stat().st_mtime_ns == stamp
                rows = restarted(f"/backups/{rebuilt}/receipt")["items"]
                assert len(rows) == 8 and sum(r["copied"] for r in rows) == 3
                assert restarted(f"/backups/{initial}/receipt") == receipt
                print("Restart recovered. Three RAWs restored and matching XMP kept.")
    with volume(root, "Primary", "APFS", "CheckA") as a, volume(root, "Spare", "ExFAT", "CheckB") as b:
        with engine(app, root, on_start=children.append) as request:
            if disconnect:
                disconnect_during_audit(request, children[-1], rebuilt, a, b)
                with volume(root, "Spare", "ExFAT", "Reconnected") as returned:
                    check_restored(request, rebuilt, a, returned, card, expected)
            else:
                check_restored(request, rebuilt, a, b, card, expected)


def check_restored(request, rebuilt, a, b, card, expected):
    job = request(f"/backups/{rebuilt}/audit", dict(destinations=[str(a), str(b)]))
    checked = finish(request, job)["id"]
    assert request(f"/backups/{checked}/primary", {})["path"] == str(a / card.name)
    for path in (a, b):
        for name, sha in expected.items():
            assert digest(path / card.name / name) == sha
    print("All eight hashes matched independently after both drives remounted.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="aos-rebuild-") as temp:
        run(Path(sys.argv[1]), Path(temp).resolve(), disconnect="--disconnect" in sys.argv[2:])
