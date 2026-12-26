"""Compare two packaged engines on public RAFs and check a disposable library upgrade."""
import argparse
from contextlib import contextmanager
import hashlib
import io
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

import cv2
import numpy as np
from PIL import Image
import rawpy

from benchmark import free_port, http_call, stop_engine, wait_healthy, wait_job

SAMPLES = {
    "865.RAF": ("f756ad5be551a8b3e1b503a8a6f7e8e637fba519c0b0f8c79dd58e94b0287602", 1),
    "3069.RAF": ("929d4ab996145d06787a684154585d00b01c68240e3aead0a3193232259c1849", -1),
    "2783.RAF": ("95b33021160b239ceb1a09d46a1b29cb60cb7dd47581feb126b337c219091754", 0),
}


@contextmanager
def engine(app, root):
    resources = app.resolve() / "Contents/Resources"
    port, token = free_port(), secrets.token_urlsafe(32)
    env = dict(AOS_DATA_DIR=str(root / "library"), AOS_ENGINE_TOKEN=token, AOS_ENGINE_PORT=str(port),
               HOME=str(root), OMP_NUM_THREADS="1", PATH=f"{resources}/exiftool:/usr/bin:/bin")

    def request(route, body=None):
        status, result = http_call(port, "GET" if body is None else "POST", route, token, body)
        if status != 200 or not isinstance(result, dict):
            raise RuntimeError(f"{route} returned {status}")
        if "job_id" in result:
            return wait_job(port, token, result["job_id"], 600)
        return result

    with (root / "engine.log").open("a") as log:
        proc = subprocess.Popen([resources / "engine/aos-engine"], cwd=root, env=env,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        wait_healthy(port, proc, 90)
        yield request
    finally:
        stop_engine(proc)


def lab(image):
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
    return cv2.cvtColor(cv2.resize(rgb, (64, 44), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2LAB)


def inspect(request, root, sid, references, state):
    frames = request(f"/shoots/{sid}/proof")["frames"]
    if len(frames) != len(SAMPLES):
        raise RuntimeError("Incomplete proof")
    errors = {}
    for frame in frames:
        fid = frame["id"]
        row = request(f"/frames/{fid}")
        name = row["filename"]
        offset = None if state == "before" else SAMPLES[name][1] if state == "fresh" else 0
        if row.get("raf_ev") != offset:
            raise RuntimeError(f"Unexpected {state} normalization for {name}")
        with Image.open(root / "library" / "renders" / sid / f"{fid}-before.jpg") as image:
            errors[name] = float(np.median(np.linalg.norm(lab(image) - references[name], axis=2)))
    if set(errors) != set(SAMPLES):
        raise RuntimeError("Sample mismatch")
    print(state, "median tile dE76", {k: round(v, 3) for k, v in errors.items()}, flush=True)
    delivery = request("/export", {"shoot_id": sid, "format": "jpeg", "frame_ids": [f["id"] for f in frames]})
    files = delivery["files"]
    if delivery["skipped"] or len(files) != len(SAMPLES):
        raise RuntimeError("Incomplete JPEG delivery")
    digests = {}
    for path in files:
        with Image.open(path) as image:
            digests[Path(path).stem.removesuffix("-2")] = hashlib.sha256(image.convert("RGB").tobytes()).hexdigest()
    if set(digests) != {Path(name).stem for name in SAMPLES}:
        raise RuntimeError("Export names do not match fixtures")
    return errors, digests


def verify(args, tmp):
    source = tmp / "samples"
    source.mkdir()
    references = {}
    for name, (digest, _) in SAMPLES.items():
        path = source / name
        shutil.copyfile(args.samples / name, path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected fixture {name}")
        with rawpy.imread(str(path)) as raw:
            with Image.open(io.BytesIO(raw.extract_thumb().data)) as image:
                references[name] = lab(image)
    body = {"path": str(source), "workflow": "edit"}
    legacy, fresh = tmp / "legacy", tmp / "fresh"
    legacy.mkdir()
    fresh.mkdir()
    with engine(args.previous, legacy) as request:
        sid = request("/shoots", body)["shoot_id"]
        before, old = inspect(request, legacy, sid, references, "before")
    with engine(args.current, legacy) as request:
        _, restored = inspect(request, legacy, sid, references, "upgraded")
        if old != restored:
            raise RuntimeError("Upgraded edits changed")
    with engine(args.current, fresh) as request:
        new_sid = request("/shoots", body)["shoot_id"]
        after, new = inspect(request, fresh, new_sid, references, "fresh")
    for name, (digest, ev) in SAMPLES.items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError("Source changed")
        if (ev and after[name] >= before[name]) or (not ev and after[name] != before[name]):
            raise RuntimeError(f"Unexpected preview change for {name}")
        stem = Path(name).stem
        if (new[stem] != old[stem]) != bool(ev):
            raise RuntimeError(f"Unexpected delivery change for {name}")
    print("Verified legacy exports and fresh import", sorted(new))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("previous", "current", "samples"):
        parser.add_argument(key, type=Path)
    with tempfile.TemporaryDirectory(prefix="aos-raf-") as tmp:
        verify(parser.parse_args(), Path(tmp))
