"""Build a local masked JPEG review. Keep the answer key outside the reviewer folder."""
import argparse
import json
import math
from pathlib import Path
import secrets
import shutil

from PIL import Image


def boxes(data):
    result = []
    for face in data.get("faces", []):
        if not face.get("main"):
            continue
        x, y, w, h = map(float, face["bbox"])
        if not all(map(math.isfinite, (x, y, w, h))) or min(w, h) <= 0 or max(w, h) > 1:
            raise ValueError("Face coordinates must be normalized")
        # Vision may estimate the full face of a subject cropped by the frame edge.
        right, bottom = min(1, x+w), min(1, y+h)
        left, top = max(0, x), max(0, y)
        if right > left and bottom > top:
            result.append([left, top, right-left, bottom-top])
    return result


def build(a, b, output, cohort=None, faces=None):
    # The frozen cohort keeps failed renders in the denominator even if both sides failed.
    expected = set(cohort) if cohort is not None else {p.name for p in a.glob("*.jpg")}
    if not expected or any(Path(n).name != n or not n.endswith(".jpg") for n in expected):
        raise ValueError("Supply JPEG filenames without paths")
    names, failures, targets = [], [], {}
    for name in sorted(expected):
        sizes = {}
        for label, folder in (("candidate", a), ("reference", b)):
            try:
                with Image.open(folder / name) as image:
                    if image.format != "JPEG":
                        raise ValueError("Expected JPEG")
                    image.load()
                    sizes[label] = image.size
            except (ValueError, OSError):
                pass
        if len(sizes) != 2 or len(set(sizes.values())) != 1:
            if cohort is None:
                raise ValueError(f"Missing, unreadable or mismatched JPEG for {name}")
            failures.append(dict(file=name, failed=sorted({"candidate","reference"} - sizes.keys()) or ["dimensions"]))
            continue
        names.append(name)
        targets[name] = boxes((faces or {}).get(name, {}))
    if not names:
        raise ValueError(f"No comparable pairs among {len(expected)} expected files")
    rng = secrets.SystemRandom()
    rng.shuffle(names)
    sides = ["A", "B"] * (len(names) // 2)
    if len(names) % 2:
        sides.append(rng.choice(["A", "B"]))
    rng.shuffle(sides)
    output.mkdir()
    review = output / "Review"
    review.mkdir()
    key = []
    for index, (name, side) in enumerate(zip(names, sides), start=1):
        for letter in ("A", "B"):
            shutil.copyfile((a if side == letter else b) / name, review / f"{index}-{letter}.jpg")
        key.append(dict(pair=index, file=name, candidate=side))
    code = secrets.token_hex(8)
    (output / "key.json").write_text(json.dumps(dict(session=code, pairs=key, failures=failures, expected=len(expected)), indent=2))
    template = Path(__file__).with_name("blind-review.html").read_text()
    template = template.replace("__FACES__", json.dumps([targets[n] for n in names]))
    (review / "index.html").write_text(template.replace("__COUNT__", str(len(names))).replace("__SESSION__", code))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("candidate", "reference", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--cohort", type=Path, help="Frozen JSON list of expected JPEG filenames")
    parser.add_argument("--faces", type=Path, help="Source face boxes keyed by filename")
    args = parser.parse_args()
    cohort = json.loads(args.cohort.read_text()) if args.cohort else None
    if cohort is not None and (not isinstance(cohort, list) or len(set(cohort)) != len(cohort)):
        parser.error("Expected a list of unique filenames")
    build(args.candidate, args.reference, args.output, cohort, json.loads(args.faces.read_text()) if args.faces else None)
