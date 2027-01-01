"""Read an offline JSON array of matched starting, edited and finished views.

Use absolute paths under keys start, edit and finish. Add favorite (boolean)
for the separate subset. Redirect stdout only if the aggregate is wanted.
For a paired trial supply an alternative path and a pre-recorded flagged
boolean on every row. Use finish=null and favorite=null for unmatched
photos so the denominators include all attempted photos. Flagged results
describe a review cue, never a training label. Positive light, tint and
warmth are brighter, more magenta and more yellow than the reference.
This compares appearance including style, not renderer parity or preference.
"""
import argparse
import io
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.studio_color_proof import _common_frame, _lab, registration

VIEWS = ("finish", "start", "edit")


def read(path):
    with Image.open(path) as src:
        src.draft("RGB", (400, 400))
        im = ImageOps.exif_transpose(src)
        if im.mode != "RGB" or min(im.size) < 64:
            raise ValueError("Unsupported image")
        im.thumbnail((512, 512), Image.Resampling.LANCZOS)
        icc = src.info.get("icc_profile")
        if icc:
            im = ImageCms.profileToProfile(
                im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB")
            )
        return im, not icc


def compare(row):
    if row.get("finish") is None:
        return {"status": "unmatched"}
    keys = VIEWS + (("alternative",) if "alternative" in row else ())
    try:
        views = [read(row[k]) for k in keys]
    except (OSError, ValueError, ImageCms.PyCMSError, Image.DecompressionBombError):
        return {"status": "unreadable"}
    ref = views[0][0]
    ref.thumbnail((240, 240), Image.Resampling.LANCZOS)
    planes = [_lab(ref)]
    for image, _ in views[1:]:
        match = _common_frame(image, ref, None)
        if not match:
            return {"status": "aspect"}
        planes.append(_lab(match[0].resize(ref.size, Image.Resampling.LANCZOS)))
    mode = registration(planes)
    if not mode:
        return {"status": "unaligned"}
    result = {"status": mode, "assumed_srgb": any(flag for _, flag in views)}
    for key, plane in zip(keys[1:], planes[1:]):
        diff = plane - planes[0]
        result[key] = float(np.median(np.linalg.norm(diff, axis=2)))
        for i, axis in enumerate(("light", "tint", "warmth")):
            result[key + "_" + axis] = float(np.median(diff[..., i]))
    return result


def summarize(rows, baseline="start", candidate="edit"):
    scored = [r for r in rows if "edit" in r]
    result = dict(
        total=len(rows), measured=len(scored),
        status=dict(Counter(r["status"] for r in rows)),
    )
    if scored:
        result["assumed_srgb"] = sum(r["assumed_srgb"] for r in scored)
        delta = np.array([r[candidate] - r[baseline] for r in scored])
        result["closer"] = int((delta < 0).sum())
        result["farther"] = int((delta > 0).sum())
        result["tied"] = int((delta == 0).sum())
        for key in (view + suffix for view in (baseline, candidate)
                    for suffix in ("", "_light", "_tint", "_warmth")):
            values = [r[key] for r in scored]
            percentiles = np.percentile(values, [10, 50, 90]).round(3).tolist()
            result[key] = dict(zip(("p10", "median", "p90"), percentiles))
    return result


def benchmark(rows, *, crop=False):
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty list")
    if not all(isinstance(row, dict) for row in rows):
        raise ValueError("Expected photo records")
    trial = any("alternative" in r or "flagged" in r for r in rows)
    if crop and not trial:
        raise ValueError("Crop analysis requires four views")
    seen = set()
    for row in rows:
        if trial and type(row.get("flagged")) is not bool:
            raise ValueError("Record the review decision before comparing")
        missing = trial and "finish" in row and row["finish"] is None
        if missing and ("favorite" not in row or row["favorite"] is not None):
            raise ValueError("Unknown favorite status for unmatched photo")
        if not missing and type(row.get("favorite")) is not bool:
            raise ValueError("Missing favorite flag")
        for key in VIEWS + (("alternative",) if trial else ()):
            if missing and key == "finish":
                continue
            value = row.get(key)
            if not isinstance(value, str) or not Path(value).is_absolute():
                raise ValueError("Expected absolute paths")
            path = Path(value).resolve()
            if path in seen:
                raise ValueError("Repeated input path")
            seen.add(path)
    measure = crop_trial if crop else compare
    results = [measure(row) for row in rows]
    favorites = [r for r, row in zip(results, rows) if row["favorite"]]
    report = {"all": summarize(results), "favorites": summarize(favorites)}
    if crop:
        report["method"] = "secondary crop analysis"
    if trial:
        # Require the same registration for all four views. A failed alternative
        # must not silently leave a more favorable set for the candidate.
        groups = {"all": results, "favorites": favorites}
        for flag, label in ((True, "flagged"), (False, "unflagged")):
            groups[label] = [r for r, row in zip(results, rows) if row["flagged"] is flag]
        report["trial"] = {
            key: summarize(items, "edit", "alternative") for key, items in groups.items()
        }
    return report


def detail_proposals(starts, finishes):
    """Return candidate index pairs from upright previews. No output images.

    Use only imports and finished references for retrieval. Geometric
    verification is separate and mandatory even after a clear vote.
    """
    from aos_engine.scene_level import _features

    def descriptors(image):
        item = _features(np.asarray(image.convert("RGB")))
        return None if item is None else item[1][:320]

    training = [descriptors(image) for image in starts]
    ids = [i for i, desc in enumerate(training) if desc is not None]
    if len(ids) < 2:
        return []
    matcher = cv2.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=64))
    matcher.add([training[i] for i in ids])
    matcher.train()
    votes = []
    for image in finishes:
        query = descriptors(image)
        counts = np.zeros(len(starts), dtype=np.int32)
        if query is not None:
            for best, runner in matcher.knnMatch(query, k=2):
                if best.distance < .72 * runner.distance:
                    counts[ids[best.imgIdx]] += 1
        votes.append(counts)
    return detail_matches(np.asarray(votes).T)


def detail_matches(votes):
    """Keep only unambiguous, mutual feature-vote winners. Never use edit colors."""
    if votes.ndim != 2 or min(votes.shape) < 2:
        return []
    pairs = []
    for i, scores in enumerate(votes):
        j = int(scores.argmax())
        runner = max(np.partition(scores, -2)[-2], np.partition(votes[:, j], -2)[-2])
        if scores[j] >= 20 and scores[j] >= 2 * runner and votes[:, j].argmax() == i:
            pairs.append((i, j))
    return pairs


def crop_transform(source, target):
    """Independently verify a modest crop or roll on distributed, mutual landmarks."""
    if source is None or target is None:
        return None
    src, a, shape = source
    dst, b, dims = target
    matcher = cv2.BFMatcher()

    def distinct(x, y):
        return {m.queryIdx: m.trainIdx for m, n in matcher.knnMatch(x, y, k=2)
                if m.distance < .72 * n.distance}

    first, back = distinct(a, b), distinct(b, a)
    pairs = [(i, j) for i, j in first.items() if back.get(j) == i]
    if len(pairs) < 20:
        return None
    left, right = np.array(pairs).T
    src, dst = src[left], dst[right]
    fit, mask = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=2.5)
    if fit is None or mask.sum() < max(20, len(src) * .7):
        return None
    scale = np.linalg.norm(fit[:, 0])
    if not .7 <= scale <= 1.6 or abs(np.degrees(np.arctan2(fit[1, 0], fit[0, 0]))) > 6:
        return None
    keep = mask.ravel().astype(bool)
    for points, bounds in ((src[keep], shape), (dst[keep], dims)):
        hull = cv2.convexHull(np.float32(points / bounds))
        if cv2.contourArea(hull) < .15:
            return None
    return fit


def crop_trial(row):
    """Secondary analysis only. Hold one geometry fixed for both white balances."""
    from aos_engine.scene_level import _features

    if row.get("finish") is None:
        return {"status": "unmatched"}
    try:
        views = [read(row[k]) for k in (*VIEWS, "alternative")]
    except (OSError, ValueError, ImageCms.PyCMSError, Image.DecompressionBombError):
        return {"status": "unreadable"}
    reference, start, saved, other = [np.asarray(view) for view, _ in views]
    if saved.shape != other.shape:
        return {"status": "inconsistent"}
    features = _features(reference)
    if features is None:
        return {"status": "featureless"}
    dims = features[2]
    target = tuple(map(int, np.rint(dims / 3)))
    planes = [_lab(Image.fromarray(cv2.resize(reference, target, interpolation=cv2.INTER_AREA)))]
    valid = np.ones(planes[0].shape[:2], dtype=bool)
    for image in (start, saved):
        inputs = _features(image)
        transform = crop_transform(inputs, features)
        if transform is None:
            return {"status": "geometry"}
        source = tuple(map(int, inputs[2]))
        # Resample onto a common grid without optimizing any color measurement.
        def project(pixels):
            aligned = cv2.warpAffine(pixels, transform, tuple(map(int, dims)))
            return cv2.resize(aligned, target, interpolation=cv2.INTER_AREA)

        support = project(np.ones(source[::-1], np.float32))
        valid &= cv2.erode(support, np.ones((5, 5), np.uint8)) >= .999
        for data in ((image, other) if image is saved else (image,)):
            mapped = project(cv2.resize(data, source))
            planes.append(_lab(Image.fromarray(mapped)))
    if valid.mean() < .85:
        return {"status": "coverage"}
    # Occluded or differently posed subjects can share a background.
    ref = planes[0][..., 0][valid]
    for plane in planes[1:]:
        grey = plane[..., 0][valid]
        if min(grey.std(), ref.std()) < 5 or not np.corrcoef(grey, ref)[0, 1] >= .95:
            return {"status": "structure_failed"}
    # A stationary background can hide a different moment in a short burst.
    # Compare only well-supported, textured regions. Never adjust the fit.
    height, width = valid.shape
    ys = np.linspace(0, height, 9, dtype=int)
    xs = np.linspace(0, width, 9, dtype=int)
    for top, bottom in zip(ys, ys[1:]):
        for left, right in zip(xs, xs[1:]):
            tile = np.s_[top:bottom, left:right]
            support = valid[tile]
            if support.size < 64 or support.mean() < .9:
                continue
            patch = planes[0][tile][..., 0][support]
            if patch.std() < 10:
                continue
            for plane in planes[1:]:
                local = plane[tile][..., 0][support]
                if local.std() >= 10 and not np.corrcoef(local, patch)[0, 1] >= .5:
                    return {"status": "local_mismatch"}
    result = {"status": "crop", "assumed_srgb": any(flag for _, flag in views)}
    for key, plane in zip(("start", "edit", "alternative"), planes[1:]):
        delta = (plane - planes[0])[valid]
        result[key] = float(np.median(np.linalg.norm(delta, axis=1)))
        for i, axis in enumerate(("light", "tint", "warmth")):
            result[key + "_" + axis] = float(np.median(delta[:, i]))
    return result


def reciprocal_matches(starts, finishes, minimum=0.90, margin=0.03):
    """Propose pairs from content, never file numbering. Reject close runners-up on either side.

    Inputs are independently ordered sequences of upright PIL thumbnails. Keep
    results separate from training. Registration is still required for scoring.
    """
    if len(starts) < 2 or len(finishes) < 2:
        return []

    def fingerprints(images):
        vectors = []
        for image in images:
            gray = image.convert("L").resize((48, 48), Image.Resampling.LANCZOS)
            v = np.array(gray, dtype=np.float32).ravel()
            v -= v.mean()
            vectors.append(v / max(np.linalg.norm(v), 1.0))
        return np.stack(vectors)

    scores = fingerprints(starts) @ fingerprints(finishes).T
    pairs = []
    for i, row in enumerate(scores):
        j = int(row.argmax())
        if row[j] < minimum or scores[:, j].argmax() != i:
            continue
        runner = max(np.partition(row, -2)[-2], np.partition(scores[:, j], -2)[-2])
        if row[j] - runner >= margin:
            pairs.append((i, j, float(row[j]), float(row[j] - runner)))
    return pairs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--crop", action="store_true",
                        help="Separate four-view analysis of independently matched cropped photos")
    args = parser.parse_args()
    print(json.dumps(benchmark(json.loads(args.manifest.read_text()), crop=args.crop), indent=2))
