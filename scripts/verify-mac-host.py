"""Launch a trusted Mac build twice with a disposable library and kill only its test hosts."""
import argparse
from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen

from PIL import Image

from benchmark import free_port


def listener(port):
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


def children(pid, engine):
    rows = subprocess.check_output(["ps", "-axo", "pid=,ppid=,comm="], text=True)
    return [int(p) for line in rows.splitlines() if len(parts := line.split(None, 2)) == 3
            for p, parent, name in [parts] if int(parent) == pid and Path(name) == engine]


@contextmanager
def launch(app, home, port):
    if listener(port):
        raise RuntimeError("The previous engine still owns the port")
    exe = app / "Contents/MacOS/aos-photo"
    engine = app / "Contents/Resources/engine/aos-engine"
    log = home / "host.log"
    env = dict(HOME=str(home), PATH="/usr/bin:/bin:/usr/sbin:/sbin", OMP_NUM_THREADS="1",
               AOS_DATA_DIR=str(home / "library"), AOS_ENGINE_PORT=str(port),
               AOS_FIXTURE_DIR=str(home / "samples"))
    start = time.monotonic()
    with log.open("wb") as output:
        host = subprocess.Popen([exe], cwd=home, env=env, start_new_session=True,
                                stdout=output, stderr=subprocess.STDOUT)
    owned = []
    try:
        while time.monotonic() - start < 90:
            if host.poll() is not None:
                raise RuntimeError(f"Desktop exited early with {host.returncode}")
            window = re.search(r"(?:Studio—Y Photo|AOS Photo) window (http://127\.0\.0\.1:\d+/)", log.read_text())
            if window:
                break
            time.sleep(.1)
        else:
            raise TimeoutError("Desktop did not start")
        owned = children(host.pid, engine)
        if len(owned) != 1:
            raise RuntimeError("Expected one child from the installed engine")

        def api(path, body=None, *, head=False, pixels=False):
            req = Request(window[1] + "engine/" + path, None if body is None else json.dumps(body).encode(),
                          {"Content-Type": "application/json"}, method="HEAD" if head else None)
            with urlopen(req, timeout=45) as response:
                if head:
                    return response.status
                if pixels:
                    with Image.open(io.BytesIO(response.read())) as image:
                        assert image.format == "JPEG" and max(image.size) > 1400
                        return image.size, hashlib.sha256(image.convert("RGB").tobytes()).digest()
                return json.load(response)

        assert api("health")["ok"]
        with urlopen(window[1], timeout=10) as response:
            assert b"<html" in response.read()
        print(f"Desktop UI and engine ready in {time.monotonic()-start:.2f}s", flush=True)
        yield api
    finally:
        if host.poll() is None:
            if not owned:
                owned = children(host.pid, engine)
            host.kill()
            host.wait(timeout=10)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if not listener(port) and not set(owned).intersection(children(1, engine)):
                break
            time.sleep(.1)
        else:
            # Clean up a failed build's test child only, never a reused engine.
            for pid in set(owned).intersection(children(1, engine)):
                os.kill(pid, signal.SIGTERM)
            raise RuntimeError("Engine survived forced desktop exit")
        print("Forced desktop exit released the engine and port", flush=True)


def wait(api, job):
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        report = api("jobs/" + job["job_id"])
        if report["status"] == "done":
            return report
        if report["status"] in ("error", "cancelled"):
            raise RuntimeError("Test job failed")
        time.sleep(.2)
    raise TimeoutError("Test job timed out")


def verify(app, home):
    source = home / "samples"
    shutil.copytree(app / "Contents/Resources/fixtures/sample-shoot", source)
    originals = {p: hashlib.sha256(p.read_bytes()).digest() for p in source.glob("*.ARW")}
    assert len(originals) == 3
    port = free_port()
    with launch(app, home, port) as api:
        sid = wait(api, api("shoots", {"path": str(source), "workflow": "edit"}))["shoot_id"]
        frames = f"shoots/{sid}/frames"
        ids = {r["id"] for r in api(frames)["frames"]}
        assert len(ids) == 3
        prepared = {}
        for fid in sorted(ids):
            assert api(f"frames/{fid}/detail", head=True) == 204
            result = api(f"{frames}/{fid}/prepare-detail", {})
            assert result["state"] == "built" and result["bytes"] > 0
            assert api(f"frames/{fid}/detail", head=True) == 200
            prepared[fid] = api(f"frames/{fid}/preview?tier=full", pixels=True)
        job = api(f"shoots/{sid}/export/delivery", {"preset_ids": ["web"], "template": "Proof-{seq:04d}"})
        wait(api, job)
        receipt = f'export/delivery/jobs/{job["job_id"]}/share-files'
        saved = api(receipt)
        assert len(saved) == 3
        for path in saved:
            assert Path(path).resolve().is_relative_to(home)
            with Image.open(path) as image:
                assert image.format == "JPEG"
                image.verify()
    # Only move the temporary copies. Simulate a detached drive across
    # restart, then check full decoded pixels through the desktop proxy.
    away = home / "disconnected"
    source.rename(away)
    try:
        with launch(app, home, port) as api:
            assert ids == {r["id"] for r in api(frames)["frames"]}
            assert api(receipt) == saved
            for fid in sorted(ids):
                assert api(f"frames/{fid}/detail", head=True) == 200
                assert api(f"{frames}/{fid}/prepare-detail", {})["state"] == "cached"
                assert api(f"frames/{fid}/preview?tier=full", pixels=True) == prepared[fid]
            assert not any(p.exists() for p in originals)
            print("Three offline detail previews matched the online RGB pixels after restart.", flush=True)
    finally:
        away.rename(source)
    assert all(hashlib.sha256(p.read_bytes()).digest() == digest for p, digest in originals.items())
    print("Three public RAWs and three JPEG delivery identities survived restart.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    args = parser.parse_args()
    subprocess.run(["bash", Path(__file__).with_name("verify-mac-runtime.sh"), args.app], check=True)
    with tempfile.TemporaryDirectory(prefix="aos-host-") as folder:
        verify(args.app.resolve(strict=True), Path(folder).resolve())
