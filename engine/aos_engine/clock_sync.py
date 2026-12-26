"""Read-only camera clock proposals for explicitly separated camera bodies.

The caller supplies disjoint groups from a single shoot. Camera model names
alone cannot distinguish two identical bodies. All offsets are in seconds.
"""

from datetime import datetime, timezone
import json
from statistics import median

import numpy as np

from .embeddings import DINO_DIM


def _observations(frames):
    rows = []
    for frame in frames:
        try:
            data = frame.get("embedding_json")
            if isinstance(data, str):
                data = json.loads(data)
            if not isinstance(data, dict) or data.get("dinov2_backend") != "onnx":
                continue
            if not data.get("pixels_available") or not frame.get("id"):
                continue
            vector = np.asarray(data["dinov2"], dtype=np.float32)
            if vector.shape != (DINO_DIM,) or not np.isfinite(vector).all():
                continue
            norm = np.linalg.norm(vector)
            if not np.isfinite(norm) or norm < 1e-6:
                continue
            stamp = datetime.fromisoformat(frame["captured_at"])
            if stamp.tzinfo is not None:
                stamp = stamp.astimezone(timezone.utc)
            rows.append((frame["id"], stamp, vector / norm))
        except (ValueError, TypeError, KeyError, OverflowError):
            continue
    return rows


def _matches(left, right):
    # Only materialize a block of similarities, even for all-day weddings.
    target = np.stack([row[2] for row in right]).T
    best = {}
    for start in range(0, len(left), 64):
        scores = np.stack([row[2] for row in left[start:start + 64]]) @ target
        for i, row in enumerate(scores, start):
            winner = int(row.argmax())
            score = float(row[winner])
            row[winner] = -np.inf
            if score >= 0.85 and score - row.max() >= 0.05:
                best[i] = winner
    return best


def suggest_offset(reference, other):
    """Return an offset to ADD to other and review pairs, or abstain."""
    a, b = _observations(reference), _observations(other)
    if min(len(a), len(b)) < 3:
        return None
    ids = {row[0] for row in a + b}
    if len(ids) != len(a) + len(b) or len({row[1].tzinfo for row in a + b}) != 1:
        return None
    reverse = _matches(b, a)
    pairs = []
    for i, j in _matches(a, b).items():
        if reverse.get(j) == i:
            delta = (a[i][1] - b[j][1]).total_seconds()
            pairs.append((delta, i, j))
    if len(pairs) < 3:
        return None
    center = median(pair[0] for pair in pairs)
    aligned = [pair for pair in pairs if abs(pair[0] - center) <= 2]
    if len(aligned) < 0.75 * len(pairs) or abs(center) > 86400:
        return None
    # Several consecutive exposures of one moment count as one anchor.
    anchors = []
    for pair in sorted(aligned, key=lambda p: a[p[1]][1]):
        if not anchors or (a[pair[1]][1] - a[anchors[-1][1]][1]).total_seconds() >= 30:
            anchors.append(pair)
    if len(anchors) < 3:
        return None
    return {
        "offset_seconds": round(median(pair[0] for pair in anchors)),
        "pairs": [{"reference": a[i][0], "other": b[j][0], "seconds": d}
                  for d, i, j in anchors],
    }
