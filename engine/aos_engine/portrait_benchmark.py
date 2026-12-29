"""Local evaluation of frozen Studio Y predictions. Never walk a photo library.

The caller supplies SHA-256 fingerprints and *aligned* Lab samples, including
prior versions. Equal frame weighting avoids giving larger crops more votes.
"""
import hashlib
import json
from pathlib import Path
import re

import numpy as np


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_split(test, training, previous):
    test = list(test)
    excluded = set(training) | set(previous)
    if not test or any(not re.fullmatch("[0-9a-f]{64}", v) for v in test + list(excluded)):
        raise ValueError("Expected RAW content hashes")
    if len(set(test)) != len(test) or excluded.intersection(test):
        raise ValueError("Duplicate, previously evaluated or training RAW")
    return len(test)


def write_lock(destination, profile, pairs, training, previous):
    """Freeze all frame predictions before opening reference edits. Exclusive create."""
    rows = [{"raw": digest(raw), "xmp": digest(sidecar)} for raw, sidecar in pairs]
    validate_split([v["raw"] for v in rows], training, previous)
    manifest = dict(profile=digest(profile), predictions=rows)
    with Path(destination).open("x", encoding="utf8") as stream:
        json.dump(manifest, stream, sort_keys=True)
    return manifest


def compare(bench, proof, candidate="C", baseline="V"):
    """Compare two versions on the same test set, rejecting missing rows or drift."""
    by_id = {entry["raw"]: entry["xmp"] for entry in bench["predictions"]}
    if not by_id or len(by_id) != len(bench["predictions"]) or by_id.keys() != proof.keys():
        raise ValueError("Incomplete or duplicate comparison")
    scores = []
    for key, frozen in by_id.items():
        row = proof[key]
        if row["xmp"] != frozen:
            raise ValueError("Sidecar changed after prediction")
        before, after, ref = [np.asarray(row[k], dtype=float) for k in (baseline, candidate, "D")]
        if (ref.ndim != 2 or ref.shape[1] != 3 or not len(ref) or
                before.shape != ref.shape or after.shape != ref.shape or
                not all(np.isfinite(x).all() for x in (before, after, ref))):
            raise ValueError("Expected matched finite Lab samples")
        scores.append([np.linalg.norm(x-ref, axis=1).mean() for x in (before, after)])
    a, b = np.array(scores).T
    return dict(frames=len(a), improved=int((b<a).sum()), worse=int((b>a).sum()),
                baseline=float(a.mean()), candidate=float(b.mean()))


def freeze_suite(entries, held_out=()):
    """Pin the identity and group of every reference pair, excluding blind RAWs.

    A regression suite may include previously seen photographs. Keep it out of
    the fresh holdout and retain the private path index only on the local disk.
    """
    entries = list(entries)
    validate_split([r['sha'] for r in entries], [], held_out)
    pairs = {}
    for r in entries:
        if not (r['shoot'] and re.fullmatch('[a-f0-9]{64}', r['reference_sha'])):
            raise ValueError('Missing shoot or invalid reference fingerprint')
        pairs[r['sha']] = dict(shoot=r['shoot'], reference=r['reference_sha'])
    encoded = json.dumps(pairs, sort_keys=True, separators=(',', ':')).encode()
    return dict(version=1, fingerprint=hashlib.sha256(encoded).hexdigest(), pairs=pairs)


def regression(suite, results, *, tolerance=0.005):
    """Summarize paired changes. Never silently drop an unscorable file."""
    pairs = suite['pairs']
    checked = freeze_suite([dict(sha=k, shoot=v['shoot'], reference_sha=v['reference'])
                            for k, v in pairs.items()])
    if checked != suite or not np.isfinite(tolerance) or tolerance < 0:
        raise ValueError('Changed suite or invalid tolerance')
    results = list(results)
    if len(results) != len(pairs) or {r['sha'] for r in results} != pairs.keys():
        raise ValueError('Incomplete benchmark or duplicate result')
    for row in results:
        pair = pairs[row['sha']]
        if (row['shoot'] != pair['shoot'] or row['reference'] != pair['reference']
                or not row['scene'] or not 0 <= row['err'] <= 2.2
                or not np.isfinite(row['points']) or row['points'] < 10
                or not np.isfinite(row['pixels']) or row['pixels'] < 2000):
            raise ValueError('Changed reference or inadequate registration')
        for metric in ('', 'Face', 'color', 'L'):
            a, b = 'before'+metric, 'after'+metric
            if metric == 'Face' and a not in row and b not in row:
                continue
            if not all(k in row and np.isfinite(row[k]) and row[k] >= 0 for k in (a, b)):
                raise ValueError('Missing or invalid paired error')

    def summary(rows, key=''):
        rows = [r for r in rows if 'before'+key in r]
        if not rows:
            return None
        before = np.array([r['before'+key] for r in rows])
        after = np.array([r['after'+key] for r in rows])
        change = after-before
        return dict(frames=len(rows), before=float(before.mean()), after=float(after.mean()),
                    improved=int((change < -tolerance).sum()), worse=int((change > tolerance).sum()),
                    unchanged=int((abs(change) <= tolerance).sum()),
                    p90_change=float(np.percentile(change, 90)),
                    largest_regression=float(max(0., change.max())))

    def breakdown(key):
        return {name: summary([r for r in results if r[key] == name])
                for name in sorted({r[key] for r in results})}
    shoots = breakdown('shoot')
    return dict(fingerprint=suite['fingerprint'], tolerance=tolerance, overall=summary(results),
                shoots=shoots, scenes=breakdown('scene'), faces=summary(results, 'Face'),
                color=summary(results, 'color'), brightness=summary(results, 'L'),
                improved_shoots=sum(v['after'] < v['before']-tolerance for v in shoots.values()),
                regressions=[r['sha'] for r in results if r['after'] > r['before']+tolerance])


def check_correspondence(points, matched, transform, boxes, shape):
    """Check the people independently of a well-aligned fixed background.

    Supply tentative feature matches *before* filtering affine outliers. A
    burst can share a precise background while none of the faces match.
    Return None when the subject lacks sufficient evidence for this check.
    """
    p, q, m = (np.asarray(val, float) for val in (points, matched, transform))
    h, w = shape
    if (p.ndim != 2 or p.shape[1] != 2 or p.shape != q.shape or m.shape != (2, 3)
            or not all(np.isfinite(a).all() for a in (p, q, m, np.array([w, h])))
            or min(h, w) <= 0):
        raise ValueError("Expected corresponding finite points and an affine transform")
    face = np.zeros(len(p), bool)
    for x, y, width, height in boxes:
        if not np.isfinite([x, y, width, height]).all() or min(width, height) <= 0:
            raise ValueError("Invalid face bounds")
        face |= ((abs(p[:, 0]/w-x-width/2) < width*.96)
                 & (abs(p[:, 1]/h-y-height/2) < height*.95))
    if face.sum() < 12:
        return None
    residual = p[face] @ m[:, :2].T + m[:, 2] - q[face]
    error = np.linalg.norm(residual, axis=1)*1100/max(h, w)
    if np.median(error) > 1.5 or np.mean(error < 1.) < .4:
        raise ValueError("Subject alignment failed. Check for a different pose or capture")
    return dict(matches=len(error), median=float(np.median(error)), close=int((error < 1.).sum()))
