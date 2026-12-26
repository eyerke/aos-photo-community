"""Score within-burst association against public HT21 head boxes, without loading images."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.faces import link_faces


ARCHIVE = "824e94f1f94af75321103f12d0fc77eb83bde86abb2422c365c3ab0c53161a96"
LENGTH = {1: 429, 2: 3315, 3: 1000, 4: 997}


def sequence(archive, index):
    # Retain class 1 only, sampled at 5 fps. Use the largest 32 per frame so
    # the test represents group photos and stays practical on the older linker.
    data = defaultdict(list)
    with archive.open(f"HT21Labels/train/HT21-{index:02d}/gt/gt.txt") as stream:
        for row in csv.reader(io.TextIOWrapper(stream)):
            n = int(row[0])
            if (n-1) % 5 or row[6:8] != ["1", "1"]:
                continue
            x, y, w, h = map(float, row[2:6])
            box = [x/1920, y/1080, w/1920, h/1080]
            data[n].append((box, int(row[1])))
    frames = []
    truth = []
    for n in range(1, LENGTH[index]+1, 5):
        largest = sorted(data[n], key=lambda item: -item[0][2]*item[0][3])[:32]
        # Spatial sort breaks annotation order. Never supply IDs to the linker.
        boxes = sorted(largest)
        ids = [identity for _, identity in boxes]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate track within frame")
        truth.append(ids)
        frames.append({"filename": f"{n:05d}.jpg", "group_id": "test", "width": 1920,
                       "height": 1080, "faces": [{"bbox": box} for box, _ in boxes]})
    return frames, truth


def score(frames, truth):
    previous = {}
    counts = Counter(correct=0, wrong=0, possible=0, missed=0, contaminated=0, tracks=0)
    # Evaluate short bursts of ten frames independently.
    for start in range(0, len(frames), 10):
        burst = frames[start:start+10]
        link_faces(burst)
        tracks = defaultdict(set)
        previous = {}
        for frame, labels in zip(burst, truth[start:start+10], strict=True):
            current = {f["person_key"]: label for f, label in zip(frame["faces"], labels, strict=True)}
            if len(current) != len(labels) or None in current:
                raise RuntimeError("Duplicate or missing face key")
            for key, label in current.items():
                tracks[key].add(label)
            counts["possible"] += len(set(current.values()) & set(previous.values()))
            for key in current.keys() & previous.keys():
                counts["correct" if current[key] == previous[key] else "wrong"] += 1
            previous = current
        counts["tracks"] += len(tracks)
        counts["contaminated"] += sum(len(values) > 1 for values in tracks.values())
    counts["missed"] = counts["possible"] - counts["correct"]
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="HT21Labels.zip from MOTChallenge")
    parser.add_argument("--split", choices=["development", "evaluation"], required=True)
    args = parser.parse_args()
    with args.archive.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != ARCHIVE:
            parser.error("Unexpected version of HT21Labels.zip")
    total = Counter()
    with ZipFile(args.archive) as archive:
        for index in ([1] if args.split == "development" else [2, 3, 4]):
            counts = score(*sequence(archive, index))
            print(index, json.dumps(counts), flush=True)
            total.update(counts)
    print("Total", json.dumps(total), flush=True)


if __name__ == "__main__":
    main()
