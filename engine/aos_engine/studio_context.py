"""Review similar scenes without assuming pixel correspondence or subject identity."""

import json
from collections import deque

import numpy as np


class Context:
    def __init__(self, engine):
        self.engine = engine
        self.recent = deque(maxlen=128)
        self.matches = {}
        self.stats = {}

    def observe(self, row, sample):
        if (row["source"] != "edit" or row["time"] is None or not row["camera"]
                or not row["lens"] or sample["mono"]):
            return
        fid = row["id"]
        data = self.engine.db.query_one(
            "SELECT embedding_json FROM frames WHERE id=? AND shoot_id=?",
            (fid, row["shoot_id"]),
        )
        try:
            embedding = json.loads(data["embedding_json"])
            if embedding["dinov2_backend"] != "onnx" or not embedding["pixels_available"]:
                return
            vector = np.asarray(embedding["dinov2"], dtype=float)
        except (KeyError, TypeError, ValueError, OverflowError):
            return
        if vector.shape != (384,) or not np.isfinite(vector).all():
            return
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or norm < 1e-6:
            return
        vector /= norm
        self.stats[fid] = np.percentile(sample["lab"], [25, 50, 75], axis=(0, 1))
        self.matches[fid] = {}
        for other, v in self.recent:
            if (row["camera"] != other["camera"] or row["lens"] != other["lens"]
                    or abs(row["time"] - other["time"]) > 90):
                continue
            similarity = float(v @ vector)
            if similarity >= .70:
                self.matches[fid][other["id"]] = similarity
                self.matches[other["id"]][fid] = similarity
        self.recent.append((row, vector))

    def report(self):
        checks = []
        compared = 0
        steps = np.array([18, 6, 7])
        for fid, links in self.matches.items():
            refs = sorted((k for k in links if links[k] >= .75), key=links.get, reverse=True)[:4]
            if len(refs) < 2 or refs[1] not in self.matches[refs[0]]:
                continue
            compared += 1
            baseline = np.stack([self.stats[r] for r in refs])
            delta = (self.stats[fid] - baseline) / steps
            center = np.median(delta, axis=(0, 1))
            k = int(np.argmax(abs(center)))
            # All three quartiles must move together and references must agree.
            if (abs(center[k]) < 1 or (np.sign(center[k]) * delta[:, :, k] < .55).any()
                    or np.ptp(baseline[:, :, k], axis=0).max() > steps[k] * .8):
                continue
            checks.append({
                "frames": [fid, *refs[:2]],
                "axis": ("light", "tint", "warmth")[k],
                "difference": round(float(center[k] * steps[k]) / (2.55 if k == 0 else 1), 1),
                "support": len(refs),
            })
        return {"compared": compared, "checks": checks}


def reference_sets(context, aligned, excluded=()):
    """Disjoint local lighting references, without chaining across scene changes.

    Each member must resemble every other member. Require at least three
    mutually consistent previews before recommending one to inspect. A
    reference is representative of this set, not a correct exposure target.
    """
    excluded = set(excluded)
    links = context.matches
    stats = context.stats
    steps = np.array([18., 6., 7.])
    available = set(links) - excluded
    candidates = {}
    for fid in links:
        if fid not in available:
            continue
        peers = [ref for ref, sim in links[fid].items() if sim >= .75 and ref in available]
        if len(peers) >= 2:
            candidates[fid] = sorted(peers, key=lambda r: -links[fid][r])

    sets = []
    for seed in sorted(candidates, key=lambda f: -len(candidates[f])):
        if seed not in available:
            continue
        group = [seed]
        for other in candidates[seed]:
            if other in available and all(links[k].get(other, 0) >= .75 for k in group):
                group.append(other)
                if len(group) == 16:
                    break
        if len(group) < 3:
            continue
        measurements = np.stack([stats[k] for k in group])
        if not np.isfinite(measurements).all():
            continue
        med = np.median(measurements, axis=0)
        distance = np.max(np.abs(measurements - med) / steps, axis=(1, 2))
        stable = np.flatnonzero(distance <= .4)
        if len(stable) < 3 or len(stable) * 2 <= len(group):
            continue
        anchor = group[min(stable, key=lambda i: distance[i])]
        center = np.median(measurements[stable], axis=0)
        checks = []
        stable_ids = {group[i] for i in stable}
        held = 0
        for fid, values in zip(group, measurements):
            delta = (values - center) / steps
            axis = int(np.argmax(np.abs(np.median(delta, axis=0))))
            change = np.median(delta[:, axis])
            if abs(change) >= 1 and np.min(np.sign(change) * delta[:, axis]) >= .55:
                # A wall or sky filling more of the frame can move every
                # quartile. Require support on corresponding pixels too.
                votes = [np.sign(change) * offset[axis] / steps[axis]
                         for ref, offset, corr in aligned.get(fid, ())
                         if ref in stable_ids and corr >= .90]
                if len(votes) < 2 or not all(v >= .55 for v in votes):
                    held += 1
                    continue
                checks.append(dict(id=fid, axis=("light", "tint", "warmth")[axis],
                                   difference=round(float(change * steps[axis]) / (2.55 if not axis else 1), 1)))
        sets.append(dict(anchor=anchor, members=group, stable=len(stable), held=held, checks=checks))
        available.difference_update(group)
    return sets
