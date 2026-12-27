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
from aos_engine.faces import assign_open_eye_alternates, link_faces


ARCHIVE = "824e94f1f94af75321103f12d0fc77eb83bde86abb2422c365c3ab0c53161a96"
LENGTH = {1: 429, 2: 3315, 3: 1000, 4: 997}


def sequence(archive, index, offset=0):
    """Use one of five disjoint sets of frame numbers at the same cadence."""
    if offset not in range(5):
        raise ValueError("Offset must be between 0 and 4")
    # Retain class 1 only, sampled at 5 fps. Use the largest 32 per frame so
    # the test represents group photos and stays practical on the older linker.
    data = defaultdict(list)
    with archive.open(f"HT21Labels/train/HT21-{index:02d}/gt/gt.txt") as stream:
        for row in csv.reader(io.TextIOWrapper(stream)):
            n = int(row[0])
            if (n-1) % 5 != offset or row[6:8] != ["1", "1"]:
                continue
            x, y, w, h = map(float, row[2:6])
            box = [x/1920, y/1080, w/1920, h/1080]
            data[n].append((box, int(row[1])))
    frames = []
    truth = []
    for n in range(1+offset, LENGTH[index]+1, 5):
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


def score_sources(frames, truth):
    """Test source assignment with real motion and simulated eyes, never infer eye accuracy."""
    counts = Counter(targets=0, possible=0, correct=0, wrong=0, expired=0, unavailable=0)
    for start in range(0, len(frames), 10):
        burst = frames[start:start+10]
        labels = truth[start:start+10]
        for pos, frame in enumerate(burst):
            frame["id"] = str(pos)
            frame["captured_at"] = f"2026-01-01T00:00:0{pos//5}.{(pos%5)*2}"
            # No ground-truth identity or annotation order feeds scoring.
            for i, face in enumerate(frame["faces"]):
                closed = (pos+i) % 4 == 0
                face.update(face_idx=i, main=True, eye_open_score=.1 if closed else .9,
                            eye_sharpness=1+(37*pos + 11*i + 17*start) % 101)
            frame["eyes"] = "closed" if any(f["eye_open_score"] < .35 for f in frame["faces"]) else "open"
        link_faces(burst)
        assign_open_eye_alternates(burst)
        opened = [{label for face, label in zip(row["faces"], ids, strict=True) if face["eye_open_score"] >= .65}
                  for row, ids in zip(burst, labels, strict=True)]
        for pos, frame in enumerate(burst):
            for blink in frame["blink_faces"]:
                counts["targets"] += 1
                target = labels[pos][blink["face_idx"]]
                # At 5 fps, seven steps is the last one within 1.5 seconds.
                if any(target in ids and abs(pos-j) <= 7 for j, ids in enumerate(opened)):
                    counts["possible"] += 1
                if not blink["donor_frame_id"]:
                    counts["unavailable"] += 1
                    continue
                j = int(blink["donor_frame_id"])
                matches = [(face, label) for face, label in zip(burst[j]["faces"], labels[j], strict=True)
                           if face["person_key"] == blink["person_key"]]
                if len(matches) != 1 or matches[0][0]["eye_open_score"] < .65 or pos == j:
                    raise RuntimeError("Ambiguous, closed or self donor")
                if abs(pos-j) > 7:
                    counts["expired"] += 1
                elif matches[0][1] == target:
                    counts["correct"] += 1
                else:
                    counts["wrong"] += 1
    if counts["correct"] > counts["possible"]:
        raise RuntimeError("Impossible source coverage")
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="HT21Labels.zip from MOTChallenge")
    parser.add_argument("--split", choices=["development", "evaluation"], required=True)
    parser.add_argument("--offset", type=int, choices=range(5), default=0,
                        help="First sample offset in the 5-frame interval. Keep results from the same clip correlated.")
    parser.add_argument("--sources", action="store_true", help="Use simulated blink targets and score suggested source tracks")
    args = parser.parse_args()
    evaluate = score_sources if args.sources else score
    with args.archive.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != ARCHIVE:
            parser.error("Unexpected version of HT21Labels.zip")
    total = Counter()
    with ZipFile(args.archive) as archive:
        for index in ([1] if args.split == "development" else [2, 3, 4]):
            counts = evaluate(*sequence(archive, index, args.offset))
            print(index, json.dumps(counts), flush=True)
            total.update(counts)
    print("Total", json.dumps(total), flush=True)


if __name__ == "__main__":
    main()
