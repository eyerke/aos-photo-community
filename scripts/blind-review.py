"""Build a local masked JPEG review. Keep the answer key outside the reviewer folder."""
import argparse
import json
from pathlib import Path
import secrets
import shutil

from PIL import Image


def build(a, b, output):
    names = sorted(path.name for path in a.glob("*.jpg"))
    if not names or not all((b / name).is_file() for name in names):
        raise ValueError("Every candidate needs a matching reference JPEG")
    for name in names:
        with Image.open(a / name) as left, Image.open(b / name) as right:
            if left.size != right.size or left.format != "JPEG" or right.format != "JPEG":
                raise ValueError(f"Format or dimensions differ for {name}")
            left.load()
            right.load()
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
    (output / "key.json").write_text(json.dumps(dict(session=code, pairs=key), indent=2))
    template = Path(__file__).with_name("blind-review.html").read_text()
    (review / "index.html").write_text(template.replace("__COUNT__", str(len(names))).replace("__SESSION__", code))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("candidate", "reference", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    build(args.candidate, args.reference, args.output)
