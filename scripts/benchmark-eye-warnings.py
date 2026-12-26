"""Evaluate eye warnings on the complete BioID v1.2 set using CEW's two BioID label files."""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))

FILES = {
    "closed": "1ec69cbacec4d440ee2d725497b03db9007174707334e54ef0542c952a307ee0",
    "open": "ef2b8d6857cc6f953634cba7fab77aef580b10d3d0c06164ed3374200b3e82cd",
}
ARCHIVE = "7b31455f343092e4c7e2330742d7073b29512416ec0d74ccb0276ed653523455"


def verify(path, expected):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected fixture version for {path.name}")


def labels(folder):
    truth = {}
    for state, expected in FILES.items():
        path = folder / f"BioID_{state}Faces.txt"
        verify(path, expected)
        for line in path.read_text().splitlines():
            name = re.fullmatch(r"\d+_(BioID_\d{4})\.jpg", line).group(1) + ".pgm"
            if name in truth:
                raise ValueError("Repeated label")
            truth[name] = state
    if Counter(truth.values()) != {"closed": 66, "open": 1455}:
        raise ValueError("Incomplete ground truth")
    return truth


def jpeg_copy(photo):
    buffer = io.BytesIO()
    photo.convert("RGB").save(buffer, format="JPEG", quality=95, subsampling=0)
    return buffer.getvalue()


def evaluate(archive, folder, jpeg=False):
    from aos_engine.faces import detect_faces, eye_state

    verify(archive, ARCHIVE)
    truth = labels(folder)
    counts = {key: Counter() for key in FILES}
    engines = Counter()
    with ZipFile(archive) as images:
        if Counter(n for n in images.namelist() if n.endswith(".pgm")) != Counter(truth.keys()):
            raise ValueError("Source and label inventories differ")
        for name in sorted(truth):
            with Image.open(io.BytesIO(images.read(name))) as photo:
                if jpeg:
                    with Image.open(io.BytesIO(jpeg_copy(photo))) as staged:
                        found = detect_faces(staged.convert("RGB"))
                else:
                    found = detect_faces(photo.convert("RGB"))
            counts[truth[name]][eye_state(found)] += 1
            engines.update(face.backend for face in found or [])
    if not engines:
        raise RuntimeError("No face detector results")
    return {**score(counts), "detected_faces": engines}


def packaged(app, archive, folder):
    import secrets
    import subprocess
    import tempfile
    from benchmark import free_port, http_call, stop_engine, wait_healthy, wait_job

    verify(archive, ARCHIVE)
    truth = labels(folder)
    resources = app.resolve() / "Contents/Resources"
    port, token = free_port(), secrets.token_urlsafe(32)

    def call(route, body=None):
        status, result = http_call(port, "POST" if body else "GET", route, token, body)
        if status != 200:
            raise RuntimeError(f"Engine returned {status} for {route}")
        return result

    with tempfile.TemporaryDirectory(prefix="aos-eye-check-") as tmp:
        root = Path(tmp)
        photos = root / "photos"
        photos.mkdir()
        originals = {}
        with ZipFile(archive) as images:
            for name in truth:
                path = photos / (Path(name).stem + ".jpg")
                with Image.open(io.BytesIO(images.read(name))) as photo:
                    path.write_bytes(jpeg_copy(photo))
                originals[path] = hashlib.sha256(path.read_bytes()).hexdigest()
        env = dict(AOS_DATA_DIR=str(root / "library"), AOS_ENGINE_TOKEN=token, AOS_ENGINE_PORT=str(port),
                   HOME=tmp, OMP_NUM_THREADS="1", PATH=f"{resources}/exiftool:/usr/bin:/bin")
        with (root / "engine.log").open("w") as log:
            proc = subprocess.Popen([resources / "engine/aos-engine"], cwd=root, env=env,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            wait_healthy(port, proc, 90)
            job = call("/shoots", dict(path=str(photos), name="Eye review", workflow="cull"))
            sid = wait_job(port, token, job["job_id"], 1200)["shoot_id"]
            frames = call(f"/shoots/{sid}/frames?review=true")["frames"]
            if Counter(f["filename"] for f in frames) != Counter(p.name for p in originals):
                raise RuntimeError("Source and culled filenames differ")
            counts = {key: Counter() for key in FILES}
            for frame in frames:
                key = Path(frame["filename"]).stem + ".pgm"
                counts[truth[key]][frame["eyes"]] += 1
            if any(hashlib.sha256(p.read_bytes()).hexdigest() != h for p, h in originals.items()):
                raise RuntimeError("A staged source changed")
            return score(counts)
        finally:
            if proc.poll() is None:
                stop_engine(proc)


def score(counts):
    for label, size in (("closed", 66), ("open", 1455)):
        if sum(counts[label].values()) != size or set(counts[label]) - {
            "open", "partial", "closed", "cant_tell", "no_faces"
        }:
            raise ValueError(f"Invalid prediction inventory for {label}")
    report = {"predictions_by_label": counts}
    for key, flags in [("closed_only", ["closed"]), ("all_warnings", ["closed", "partial"])]:
        hits, false = (sum(counts[label][flag] for flag in flags) for label in ("closed", "open"))
        report[key] = dict(hits=hits, false_warnings=false, missed=66-hits,
                           precision=hits/(hits+false) if hits+false else None,
                           recall=hits/66, false_positive_rate=false/1455)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Original BioID-FaceDatabase-V1.2.zip")
    parser.add_argument("folder", type=Path, help="Extracted BioID label directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--jpeg", action="store_true", help="Measure JPEG conversion alone before import")
    mode.add_argument("--app", type=Path, help="Run the packaged cull workflow on quality-95 JPEG copies")
    args = parser.parse_args()
    result = packaged(args.app, args.archive, args.folder) if args.app else evaluate(args.archive, args.folder, args.jpeg)
    print(json.dumps(result, indent=2))
