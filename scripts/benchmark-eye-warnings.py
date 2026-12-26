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


def evaluate(archive, folder):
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
                found = detect_faces(photo.convert("RGB"))
            counts[truth[name]][eye_state(found)] += 1
            engines.update(face.backend for face in found or [])
    if not engines:
        raise RuntimeError("No face detector results")
    report = {"predictions_by_label": counts, "detected_faces": engines}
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
    args = parser.parse_args()
    print(json.dumps(evaluate(args.archive, args.folder), indent=2))
