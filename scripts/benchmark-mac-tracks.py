"""Run the packaged Mac cull on verified public HT21 clips. Report counts only."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
from zipfile import ZipFile

from benchmark import free_port, http_call, stop_engine, wait_healthy, wait_job


LABELS = "824e94f1f94af75321103f12d0fc77eb83bde86abb2422c365c3ab0c53161a96"
VIDEOS = {
    "55ee46d11a1423a68a96a7ae5f7dd145b438997744046043b53e6a629498bce4": (1, 86),
    "52656f0310db9bddb67b9c9cd1936bdc2ae72eb871af1634e5a6355e8c2e3083": (2, 663),
    "3b81ccc3cfbe5d327e4eeb3bf73be1c20cf5f22772f0e98e776115bfb291bf96": (3, 200),
    "0f395edf968048307e810ca3fd7b20a34e9c873d01d9c226e88de1f86eaabfaa": (4, 200),
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def measure(labels, index, frames):
    """A proxy only. A face must fall in exactly one head and be its sole match."""
    heads = defaultdict(list)
    with ZipFile(labels) as archive, archive.open(f"HT21Labels/train/HT21-{index:02d}/gt/gt.txt") as stream:
        for row in csv.reader(io.TextIOWrapper(stream)):
            if row[6:8] == ["1", "1"] and (int(row[0])-1) % 5 == 0:
                heads[int(row[0])].append((int(row[1]), *map(float, row[2:6])))
    result = Counter(correct=0, wrong=0, unscored=0, detected=0, matched=0, possible=0)
    previous = {}
    for i, frame in enumerate(sorted(frames, key=lambda f: f["filename"])):
        boxes = heads[5*i+1]
        current = {}
        for face in frame["faces"]:
            x, y, w, h = face["bbox"]
            x, y = (x+w/2)*1920, (y+h/2)*1080
            candidates = [k for k, u, v, a, b in boxes if u <= x <= u+a and v <= y <= v+b]
            key = face["person_key"]
            if not key or key in current:
                raise RuntimeError("Missing or repeated track")
            current[key] = candidates[0] if len(candidates) == 1 else None
        repeats = Counter(current.values())
        current = {k: value if repeats[value] == 1 else None for k, value in current.items()}
        result["detected"] += len(current)
        result["matched"] += sum(value is not None for value in current.values())
        result["possible"] += len((set(current.values()) & set(previous.values())) - {None})
        for k in previous.keys() & current.keys():
            if None in (previous[k], current[k]):
                result["unscored"] += 1
            else:
                result["correct" if previous[k] == current[k] else "wrong"] += 1
        previous = current
    result["missed"] = result["possible"] - result["correct"]
    if not result["possible"]:
        raise RuntimeError("No scoreable adjacent observations")
    return result


def verify(app, labels, video, root):
    if digest(labels) != LABELS or digest(video) not in VIDEOS:
        raise ValueError("Expected original HT21Labels.zip and a supported HT21 raw sequence video")
    index, count = VIDEOS[digest(video)]
    photos = root / "photos"
    photos.mkdir()
    resources = app.resolve() / "Contents/Resources"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", video, "-vf", r"select=not(mod(n\,5))",
                    "-fps_mode", "vfr", "-q:v", "2", photos/"%04d.jpg"], check=True)
    # Retain 5 Hz timing with a synthetic base date. No original files are modified.
    stamps = root/"timestamps"
    with stamps.open("w") as output:
        for i, path in enumerate(sorted(photos.glob("*.jpg"))):
            print("-overwrite_original", f"-DateTimeOriginal=2026:01:01 12:{i//300:02d}:{i//5%60:02d}",
                  f"-SubSecTimeOriginal={i%5*2}00", path, "-execute", sep="\n", file=output)
    subprocess.run([resources/"exiftool/exiftool", "-@", stamps], stdout=subprocess.DEVNULL, check=True)
    originals = {p.name: digest(p) for p in photos.glob("*.jpg")}
    if len(originals) != count:
        raise RuntimeError("Unexpected number of sampled frames")
    port, token = free_port(), secrets.token_urlsafe(32)
    env = dict(AOS_DATA_DIR=str(root/"library"), AOS_ENGINE_TOKEN=token, AOS_ENGINE_PORT=str(port),
               HOME=str(root), OMP_NUM_THREADS="1", PATH=f"{resources}/exiftool:/usr/bin:/bin")
    with (root/"engine.log").open("w") as log:
        proc = subprocess.Popen([resources/"engine/aos-engine"], cwd=root, env=env,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        wait_healthy(port, proc, 90)
        status, job = http_call(port, "POST", "/shoots", token, {"path": str(photos), "workflow": "cull"})
        if status != 200:
            raise RuntimeError("Could not start culling")
        sid = wait_job(port, token, job["job_id"], 1200)["shoot_id"]
        status, result = http_call(port, "GET", f"/shoots/{sid}/frames?review=true", token)
        if status != 200 or Counter(f["filename"] for f in result["frames"]) != Counter(originals.keys()):
            raise RuntimeError("Review inventory mismatch")
        if {p.name: digest(p) for p in photos.glob("*.jpg")} != originals:
            raise RuntimeError("Staged JPEGs changed")
        return {"sequence": index, "photos": count, **measure(labels, index, result["frames"])}
    finally:
        stop_engine(proc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("app", "labels", "video"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aos-motion-") as tmp:
        print(json.dumps(verify(args.app, args.labels, args.video, Path(tmp))))
