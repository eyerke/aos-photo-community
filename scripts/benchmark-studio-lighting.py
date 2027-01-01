"""Test synthetic lighting shifts or measure region coverage on intact local story proofs."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine import studio_detail, studio_sequence, studio_sight


def proofs(folder):
    manifest = folder / "story.json"
    if not manifest.is_file() or manifest.is_symlink():
        raise ValueError("Choose a saved story with an intact manifest.")
    data = json.loads(manifest.read_bytes())
    keys = {r["id"]: r.get("proof") for r in data["candidates"]}
    if not data["selected"] or len(set(data["selected"])) != len(data["selected"]):
        raise ValueError("The saved story needs distinct selected photos.")
    for fid in data["selected"]:
        key = keys.get(fid)
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
            raise ValueError("A selected preview has no proof.")
        path = folder / ("proof-" + key + ".jpg")
        if not path.is_file() or path.is_symlink():
            raise ValueError("A selected proof is missing.")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != key:
            raise ValueError("A selected proof has changed.")
        yield studio_detail.oriented(raw)


def signature(rgb):
    # The input changes are in RGB. Never feed known Lab offsets into the detector.
    with BytesIO() as out:
        Image.fromarray(np.clip(rgb, 0, 255).astype("uint8")).save(
            out, format="JPEG", quality=91
        )
        return studio_sequence.describe(out.getvalue())


def regions(images):
    """Aggregate observations only. No filenames, coordinates, thumbnails or guesses about misses."""
    counts, covered, missing = Counter(), Counter(), Counter()
    elapsed = []
    empty = 0
    for image in images:
        start = time.perf_counter()
        report = studio_sight.locate(image)
        elapsed.append(1000 * (time.perf_counter() - start))
        rows = report["areas"]
        empty += not rows
        missing.update(report["unavailable"])
        kinds = [r["kind"] for r in rows]
        counts.update(kinds)
        covered.update(sorted(set(kinds)))
        parents = {r["label"]: r["area"] for r in rows if r["kind"] == "face"}
        for row in rows:
            box = row["area"]
            studio_detail.cut(image, box)
            if row["kind"] == "cheek":
                parent = parents.get(row["label"].replace("Cheek", "Face"))
                if not parent or any(
                    box[lo] < parent[lo] or box[hi] > parent[hi]
                    for lo, hi in (("left", "right"), ("top", "bottom"))
                ):
                    raise ValueError("A cheek fell outside its matching face.")
    if not elapsed:
        raise ValueError("No story photos.")
    return {
        "photos": len(elapsed),
        "photosWithRegion": dict(covered),
        "regions": dict(counts),
        "wholeImageOnly": empty,
        "unavailable": dict(missing),
        "medianMs": round(float(np.median(elapsed)), 1),
        "p95Ms": round(float(np.percentile(elapsed, 95)), 1),
        "note": "Coverage of estimates on saved proofs. Accuracy requires independent visual labels.",
    }


def run(images):
    tests = {
        "motion_only": (None, 0, 1, (0, 0, 0)),
        "light_up": ("light", 1, 1.28, (0, 0, 0)),
        "light_down": ("light", -1, 0.72, (0, 0, 0)),
        "warm": ("warmth", 1, 1, (16, 0, -16)),
        "cool": ("warmth", -1, 1, (-16, 0, 16)),
        "magenta": ("tint", 1, 1, (10, -10, 10)),
        "green": ("tint", -1, 1, (-10, 10, -10)),
    }
    result = {k: Counter() for k in tests}
    count = 0
    for count, im in enumerate(images, 1):
        im.thumbnail((768, 768))
        rgb = np.asarray(im, dtype=np.float32)
        # Two overlapping crops separated by roughly 3% of the source width.
        shift = max(1, round(im.width * 0.03))
        before = signature(rgb[:, :-shift])
        for name, (axis, sign, gain, offset) in tests.items():
            sample = signature(rgb[:, shift:] * gain + np.array(offset, np.float32))
            pair = studio_sequence.difference(sample, before)
            cue = (
                studio_sequence._issue("subject", [("reference", *pair)])
                if pair
                else None
            )
            if not pair:
                outcome = "unaligned"
            elif not cue:
                outcome = "no_warning"
            elif not axis:
                outcome = "false_alarm"
            elif cue["axis"] != axis:
                outcome = "wrong_axis"
            elif np.sign(cue["difference"]) != sign:
                outcome = "wrong_direction"
            else:
                outcome = "correct"
            result[name][outcome] += 1
    return {
        "photos": count,
        "trials": count * len(tests),
        "synthetic": True,
        "results": result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "story",
        type=Path,
        help="Folder containing story.json and the corresponding local proofs",
    )
    parser.add_argument(
        "--regions",
        action="store_true",
        help="Check review rectangles on the selected proofs and report aggregate coverage and times",
    )
    args = parser.parse_args()
    try:
        measure = regions if args.regions else run
        print(json.dumps(measure(proofs(args.story)), indent=2))
    except (KeyError, TypeError, ValueError, OSError):
        parser.error(
            "Choose a readable story with intact local proofs. No files were written."
        )
