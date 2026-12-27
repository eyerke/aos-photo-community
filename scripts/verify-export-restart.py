"""Kill only disposable child engines mid-export and verify recovered RAW deliveries."""
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from argparse import ArgumentParser

from PIL import Image

from benchmark import free_port, http_call, stop_engine, wait_healthy, wait_job, working_set


def stamp(path):
    info = path.stat()
    return info.st_ino, info.st_mtime_ns, hashlib.sha256(path.read_bytes()).digest()


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("resources", type=Path, help="Mac app Contents/Resources folder")
    parser.add_argument("--photos-simulator", action="store_true",
                        help="Verify two recovered print JPEGs in a disposable PhotoKit simulator")
    args = parser.parse_args()
    resources = args.resources.resolve()
    token = secrets.token_urlsafe(32)
    port = free_port()

    def request(route, body=None, expected=200):
        status, result = http_call(port, "GET" if body is None else "POST", route, token, body)
        if status != expected:
            raise RuntimeError(f"{route} returned {status}, expected {expected}: {result}")
        return result

    with tempfile.TemporaryDirectory(prefix="aos-restart-") as tmp:
        root = Path(tmp)
        library = root / "library"
        samples = root / "photos"
        originals = {p: stamp(p) for p in working_set(3, samples)}
        env = dict(AOS_DATA_DIR=str(library), AOS_ENGINE_PORT=str(port), AOS_ENGINE_TOKEN=token,
                   HOME=tmp, OMP_NUM_THREADS="1", PATH=f"{resources}/exiftool:/opt/homebrew/bin:/usr/bin:/bin")

        def shortcut(expected):
            helper = Path(__file__).with_name("photo-status.py")
            result = json.loads(subprocess.check_output([sys.executable, helper], timeout=6,
                                                        env={"AOS_DATA_DIR": str(library)}))
            if (set(result) != {"task", "status", "percent", "age_seconds"}
                    or result["task"] != "export" or result["status"] != expected):
                raise RuntimeError(f"Shortcuts helper did not report {expected} with only the four public fields")
            native = json.loads((library / "Automation/Status.json").read_text())
            if (set(native) != {"task","status","percent","updated_at"}
                    or any(native[k] != result[k] for k in ("task", "status", "percent"))
                    or abs(time.time() - native["updated_at"] - result["age_seconds"]) > 2):
                raise RuntimeError("Native status file disagrees with the export receipt")
            print(f"Shortcuts helper and native status file verified {expected}", flush=True)

        saved = {}
        for attempt in range(3):
            with (root / "log").open("a") as log:
                proc = subprocess.Popen([resources / "engine/aos-engine"], cwd=root, env=env,
                                        stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                wait_healthy(port, proc, 90)
                if not attempt:
                    job = request("/shoots", {"path": str(samples), "workflow": "edit"})
                    sid = wait_job(port, token, job["job_id"], 600)["shoot_id"]
                    prefix = f"/shoots/{sid}/export"
                    plan = {"preset_ids": ["web", "print"], "template": "Proof-{seq:04d}",
                            "include_source_metadata": False,
                            "iptc": {"creator": "Original credit", "caption": "Café & garden"}}
                else:
                    state = request(prefix + "/unfinished")
                    if not state.get("interrupted") or state["saved"] != len(saved) or state["remaining"] != 6-len(saved):
                        raise RuntimeError(f"Invalid restart state: {state}")
                    shortcut("interrupted")
                    # A stale request must not apply new client settings to the rest of a job.
                    plan = {"resume_job": state["job_id"], "include_source_metadata": True,
                            "iptc": {"creator": "Other client"}}
                job_id = request(prefix + "/delivery", plan)["job_id"]
                if attempt:
                    request(prefix + "/delivery", plan, expected=409)
                deadline = time.monotonic() + 180
                folder = library / "exports" / sid
                route = "/export/delivery/jobs/" + job_id
                while time.monotonic() < deadline:
                    if attempt < 2 and len(list(folder.rglob("Proof-*.jpg"))) > len(saved):
                        proc.kill()
                        proc.wait(timeout=10)
                        break
                    if attempt == 2:
                        job = request(route)
                        if job["status"] == "done":
                            break
                        if job["status"] != "running":
                            raise RuntimeError(job["message"])
                    time.sleep(.025 if attempt < 2 else .2)
                else:
                    raise RuntimeError("No export progress")
                if any(stamp(p) != value for p, value in saved.items()):
                    raise RuntimeError("A completed output changed")
                saved = {p: stamp(p) for p in folder.rglob("*.jpg") if not p.name.startswith(".")}
                print(f"Pass {attempt+1}: {len(saved)} JPEGs", flush=True)
                if attempt == 2:
                    shortcut("done")
                    shared = request(route + "/share-files")
                    expected = {folder / preset / f"Proof-{i:04d}.jpg"
                                for preset in ("web", "print") for i in range(1, 4)}
                    if set(saved) != expected or set(map(Path, shared)) != expected or job["file_count"] != 6:
                        raise RuntimeError(f"Output mismatch: {list(saved)}")
                    receipt = request(route + "/photos-receipt")
                    if len(receipt) != 6 or {Path(row["path"]) for row in receipt} != expected:
                        raise RuntimeError("Wrong Photos selection after recovery")
                    for row in receipt:
                        info = Path(row["path"]).stat()
                        if (row["identity"] != [info.st_dev, info.st_ino, info.st_mtime_ns]
                                or row["size"] != info.st_size):
                            raise RuntimeError("Photos receipt identity mismatch")
                    print("Verified six exact JPEG identities for Photos without importing.")
                    for photo in saved:
                        with Image.open(photo) as image:
                            image.load()
                    fields = json.loads(subprocess.check_output([
                        "exiftool", "-j", "-Creator", "-Description", "-Make", "-Model", "-Artist",
                        "-Copyright", "-DateTimeOriginal", "-GPS:all", "-ImageDescription",
                        "-Rating", "-Label", "-Subject", *saved,
                    ], env=env))
                    if len(fields) != 6 or any({k: v for k, v in row.items() if k != "SourceFile"} !=
                            {"Creator": "Original credit", "Description": "Café & garden"} for row in fields):
                        raise RuntimeError("Credit or source metadata changed across restart")
                    print("Verified consistent credit, caption and omitted source details on six recovered JPEGs.")
                    if any(stamp(p) != value for p, value in originals.items()):
                        raise RuntimeError("An original changed")
                    print("Verified two forced stops, duplicate rejection, exact share list and unchanged originals.")

                    if args.photos_simulator:
                        probe = Path(__file__).with_name("verify-photos-simulator.py")
                        subprocess.run([sys.executable, probe, folder / "print/Proof-0001.jpg",
                                        folder / "print/Proof-0002.jpg"], check=True)

                    # Use an existing JPEG in this disposable delivery. Even identical
                    # bytes and mtime must not let another inode inherit the receipt.
                    changed = Path(shared[0])
                    old = changed.stat()
                    replacement = changed.with_suffix(".replacement")
                    replacement.write_bytes(changed.read_bytes())
                    os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
                    replacement.replace(changed)
                    new = changed.stat()
                    if (new.st_ino == old.st_ino or new.st_mtime_ns != old.st_mtime_ns
                            or new.st_size != old.st_size):
                        raise RuntimeError("Could not stage an equivalent replacement")
                    for suffix in ("/preview/0", "/share-files", "/photos-receipt"):
                        request(route + suffix, expected=409)
                    for action in ("finder", "preview"):
                        request(route + "/image/0/" + action, {}, expected=409)
                    request(route + "/preview/1")
                    shortcut("done")  # Only reads the recorded result, never the files.
                    print("Replacement blocked for saved preview, Finder, Apple Preview, Share and Photos. Intact preview available.")
            finally:
                if proc.poll() is None:
                    stop_engine(proc)


if __name__ == "__main__":
    main()
