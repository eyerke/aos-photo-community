"""Offline regression diagnostic for uncropped, full-size JPEG deliveries."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.raw_decode import jpeg_display_pixels


def region(shape, bbox):
    h, w = shape[:2]
    x, y, bw, bh = bbox
    if not np.isfinite(bbox).all() or min(bw, bh) <= 0:
        raise ValueError("Invalid face box")
    left, right = max(0, int(w*x)), min(w, int(w*(x+bw)))
    top, bottom = max(0, int(h*y)), min(h, int(h*(y+bh)))
    if x >= 1 or y >= 1 or x + bw <= 0 or y + bh <= 0:
        raise ValueError("Face outside source")
    yy, xx = np.ogrid[top:bottom, left:right]
    dx = (abs(((xx+.5)/w-x)/bw-.5)-.195)/.105
    dy = (((yy+.5)/h-y)/bh-.615)/.087
    return np.s_[top:bottom, left:right], dx**2 + dy**2 < 1


def check(frames, source, delivery):
    seen, rows, small = set(), [], 0
    for frame in frames:
        name = frame["filename"]
        if Path(name).name != name or Path(name).suffix.lower() not in (".jpg", ".jpeg"):
            raise ValueError("Expected a JPEG basename")
        target = Path(name).with_suffix(".jpg").name
        if target.casefold() in seen:
            raise ValueError("Duplicate delivery name")
        seen.add(target.casefold())
        original, output = source/name, delivery/target
        if "sha256:" + hashlib.sha256(original.read_bytes()).hexdigest() != frame["file_hash"]:
            raise ValueError(f"Source changed at frame {len(seen)}")
        a, b = jpeg_display_pixels(original), jpeg_display_pixels(output)
        if a.shape != b.shape:
            raise ValueError(f"Geometry changed at frame {len(seen)}")
        for i, face in enumerate(frame["faces"], 1):
            if not face["main"]:
                continue
            bounds, mask = region(a.shape, face["bbox"])
            count = int(mask.sum())
            if count < 10:
                small += 1
                continue
            before, after = (float(np.mean(image[bounds][mask].max(axis=1) >= 254)*100)
                             for image in (a, b))
            rows.append(dict(frame=len(seen), face=i, pixels=count, source=before, output=after))
    if not rows:
        raise ValueError("No measurable main faces")
    return dict(photos=len(seen), faces=len(rows), small_skipped=small,
                source_mean_pct=float(np.mean([r["source"] for r in rows])),
                output_mean_pct=float(np.mean([r["output"] for r in rows])),
                flags=[r for r in rows if r["output"] - r["source"] > 2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("frames", "source", "delivery"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    data = json.loads(args.frames.read_text())
    print(json.dumps(check(data["frames"] if isinstance(data, dict) else data,
                           args.source, args.delivery), indent=2))
