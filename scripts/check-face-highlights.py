"""Offline regression diagnostic for uncropped, full-size JPEG deliveries."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import cv2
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


def lab_mean(samples):
    rgb = samples.reshape(-1, 1, 3).astype(np.float32) / 255
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2Lab).mean(axis=(0, 1), dtype=np.float64)


def tone_regions(original, baseline, candidate):
    # Bound work on high-resolution files. The same grid and masks apply to both edits.
    step = max(1, (max(original.shape[:2]) + 1023) // 1024)
    rgb = original[::step, ::step]
    def luma(image):
        return image.astype(np.float32) @ np.array([.2126, .7152, .0722], dtype=np.float32)
    y = luma(rgb)
    masks = {
        "bright_neutral": (y >= 180) & (y < 250) & (np.ptp(rgb, axis=2) <= 24),
        "shadow": (y >= 8) & (y < 55),
    }
    for key, mask in masks.items():
        if mask.sum() < 100:
            continue
        def pct(image):
            values = luma(image[::step, ::step][mask])
            return float(100 * np.mean(values <= 3 if key == "shadow" else values >= 253))
        yield key, pct(baseline), pct(candidate)


def summarize(rows, threshold):
    values = [r["change"] for r in rows]
    return dict(count=len(rows), mean=float(np.mean(values)) if values else None,
                p95=float(np.percentile(values, 95)) if values else None,
                maximum=max(values, default=None),
                review=[r for r in rows if r["change"] > threshold])


def distance_trend(distances):
    """Give each photograph one vote, even when several faces are marked."""
    by_frame = {}
    for row in distances:
        by_frame.setdefault(row["frame"], []).append([row["baseline"], row["candidate"]])
    old, new = np.array([np.mean(values, axis=0) for values in by_frame.values()]).T
    change = new - old
    return dict(photos=len(old), faces=len(distances), baseline=float(old.mean()),
                candidate=float(new.mean()), closer=int((change < -0.1).sum()),
                similar=int((np.abs(change) <= 0.1).sum()), farther=int((change > 0.1).sum()),
                review=[row for row in distances if row["candidate"] - row["baseline"] > 2])


def group_reference_trend(residuals):
    """Compare within-photo lightness relationships, independent of a global exposure offset."""
    groups = []
    for frame, faces in residuals.items():
        if len(faces) < 2:
            continue
        baseline, candidate = np.ptp(np.asarray(faces), axis=0)
        groups.append(dict(frame=frame, faces=len(faces), baseline=float(baseline),
                           candidate=float(candidate), change=float(candidate-baseline)))
    return dict(groups=len(groups), faces=sum(g["faces"] for g in groups),
                baseline=float(np.mean([g["baseline"] for g in groups])) if groups else None,
                candidate=float(np.mean([g["candidate"] for g in groups])) if groups else None,
                review=[g for g in groups if g["candidate"] > 5 or g["change"] > 2])


def check(frames, source, delivery, baseline=None, reference=None, previews=None):
    if reference is not None and baseline is None:
        raise ValueError("A reference requires a baseline")
    cohorts, residuals = {}, {}
    distances = {key: [] for key in ("lightness", "chroma_plane", "delta_e76")}
    comparisons = {key: [] for key in ("bright_neutral", "shadow", "face_peak", "lightness",
                                        "chroma_plane", "group_lightness_spread")}
    seen, rows, small = set(), [], 0
    proof_gaps = []
    proof_skipped = 0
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
        if previews is not None:
            proof = jpeg_display_pixels(previews/target)
            # Match normalized locations. A thumbnail may round its short side
            # by one pixel. Reject mismatched aspect ratios. Inputs must be uncropped.
            ph, pw = proof.shape[:2]
            h, w = b.shape[:2]
            if abs(ph*w - pw*h) > max(w, h):
                raise ValueError(f"Preview geometry changed at frame {len(seen)}")
        group = []
        if baseline is not None:
            ref = jpeg_display_pixels(baseline/target)
            if ref.shape != a.shape:
                raise ValueError(f"Baseline geometry changed at frame {len(seen)}")
            for key, old, new in tone_regions(a, ref, b):
                comparisons[key].append(dict(frame=len(seen), baseline=old, candidate=new, change=new-old))
        if reference is not None:
            benchmark = jpeg_display_pixels(reference/target)
            if benchmark.shape != a.shape:
                raise ValueError(f"Reference geometry changed at frame {len(seen)}")
        for i, face in enumerate(frame["faces"], 1):
            if not face["main"]:
                continue
            bounds, mask = region(a.shape, face["bbox"])
            count = int(mask.sum())
            if count < 10:
                small += 1
                continue
            if previews is not None:
                pbox, pmask = region(proof.shape, face["bbox"])
                if pmask.sum() < 10:
                    proof_skipped += 1
                else:
                    error = lab_mean(proof[pbox][pmask]) - lab_mean(b[bounds][mask])
                    proof_gaps.append(dict(frame=len(seen), face=i,
                                           lightness=float(abs(error[0])),
                                           delta_e76=float(np.linalg.norm(error))))
            before, after = (float(np.mean(image[bounds][mask].max(axis=1) >= 254)*100)
                             for image in (a, b))
            if baseline is not None:
                saved = ref[bounds][mask]
                old = float(np.mean(saved.max(axis=1) >= 254)*100)
                current, prior = lab_mean(b[bounds][mask]), lab_mean(saved)
                delta = current - prior
                if reference is not None:
                    anchor = lab_mean(benchmark[bounds][mask])
                    source_lab = lab_mean(a[bounds][mask])
                    # A darker partner and a lighter partner can have the same
                    # absolute error but differ by twice that in relative light.
                    residuals.setdefault(len(seen), []).append(
                        (prior[0]-anchor[0], current[0]-anchor[0]))
                    buckets = ["bright" if source_lab[0] >= 70 else "dark" if source_lab[0] < 40 else "mid"]
                    if np.linalg.norm(source_lab[1:]) > 35:
                        buckets.append("strong_color")
                    if sum(bool(person["main"]) for person in frame["faces"]) > 1:
                        buckets.append("group")
                    for key, channels in (("lightness", slice(0, 1)), ("chroma_plane", slice(1, 3)),
                                          ("delta_e76", slice(None))):
                        old_gap, new_gap = (float(np.linalg.norm((sample - anchor)[channels]))
                                            for sample in (prior, current))
                        distances[key].append(dict(frame=len(seen), face=i,
                                                   baseline=old_gap, candidate=new_gap))
                        for bucket in buckets:
                            cohorts.setdefault(bucket, {}).setdefault(key, []).append((old_gap, new_gap))
                group.append(float(delta[0]))
                for key, change in (("face_peak", after-old), ("lightness", abs(delta[0])),
                                    ("chroma_plane", np.linalg.norm(delta[1:]))):
                    comparisons[key].append(dict(frame=len(seen), face=i, change=float(change)))
            rows.append(dict(frame=len(seen), face=i, pixels=count, source=before, output=after))
        if len(group) >= 2:
            comparisons["group_lightness_spread"].append(
                dict(frame=len(seen), faces=len(group), change=max(group)-min(group)))
    if not rows:
        raise ValueError("No measurable main faces")
    report = dict(photos=len(seen), faces=len(rows), small_skipped=small,
                source_mean_pct=float(np.mean([r["source"] for r in rows])),
                output_mean_pct=float(np.mean([r["output"] for r in rows])),
                flags=[r for r in rows if r["output"] - r["source"] > 2])
    if previews is not None:
        report["preview"] = dict(
            photos=len({r["frame"] for r in proof_gaps}), faces=len(proof_gaps),
            small_skipped=proof_skipped,
            **{key: summarize([dict(row, change=row[key]) for row in proof_gaps], 2)
               for key in ("lightness", "delta_e76")})
    if baseline is not None:
        report["comparison"] = {
            key: summarize(values, 2 if key in ("bright_neutral", "shadow", "face_peak") else 5)
            for key, values in comparisons.items()
        }
    if reference is not None:
        # These overlapping diagnostics describe individual samples, not complexion labels.
        report["reference_by_face"] = {
            bucket: {key: dict(faces=len(pairs), baseline=float(np.mean(pairs, axis=0)[0]),
                               candidate=float(np.mean(pairs, axis=0)[1]))
                     for key, pairs in measures.items()}
            for bucket, measures in cohorts.items()
        }
        report["group_reference"] = group_reference_trend(residuals)
        report["reference_trend"] = {key: distance_trend(values) for key, values in distances.items()}
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("frames", "source", "delivery"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--baseline", type=Path, help="Matched full-size JPEGs from an earlier delivery")
    parser.add_argument("--previews", type=Path, help="Matched uncropped Edit previews with the same stems")
    parser.add_argument("--reference", type=Path, help="Fixed external renders for measuring both deliveries")
    args = parser.parse_args()
    data = json.loads(args.frames.read_text())
    print(json.dumps(check(data["frames"] if isinstance(data, dict) else data,
                           args.source, args.delivery, args.baseline, args.reference, args.previews), indent=2))
