"""Opt-in capture preference layer. Never changes the technical or editing model."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

VERSION = "capture-preference-1"
FEATURES = ("gap_before", "gap_after", "nearby", "portrait", "focal", "aperture", "iso", "shutter")


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def evidence(rows):
    # Tied clocks receive identical timing features. File order is never a proxy
    # for the direction of a burst or the photographer's decision.
    groups = defaultdict(list)
    result = {}
    for r in rows:
        try:
            dt = datetime.fromisoformat(r["captured_at"]).replace(tzinfo=None)
            t = (dt - datetime.min).total_seconds()
            f, a, iso, s = (float(r[k]) for k in ("focal", "aperture", "iso", "shutter"))
            if not all(math.isfinite(x) and x > 0 for x in (f, a, iso, s)):
                continue
            if not r.get("camera") or r.get("orientation") not in range(1, 9):
                continue
        except (ValueError, TypeError, KeyError):
            continue
        groups[r["camera"]].append((t, r["id"]))
        result[r["id"]] = [t, 0., 0., 0., float(r["orientation"] >= 5),
                           math.log2(f/50), math.log2(a/2.8), math.log2(iso/400)/3, math.log2(s*250)/3]
    for group in groups.values():
        group.sort(key=lambda pair: pair[0])
        clocks = np.asarray([t for t, _ in group])
        left = np.searchsorted(clocks, clocks-4)
        right = np.searchsorted(clocks, clocks+4, side="right")
        for j, (t, fid) in enumerate(group):
            before = t-clocks[j-1] if j else 30
            after = clocks[j+1]-t if j+1<len(group) else 30
            if before == 0 or after == 0:
                before = after = 0
            result[fid][1:4] = [math.log1p(min(x,30))/3 for x in (before, after)] + [min(right[j]-left[j]-1,10)/5]
    return {k:(v[0], np.clip(v[1:], -2, 2)) for k,v in result.items()}


def training_pairs(rows):
    vec = evidence(rows)
    if len(vec) < .9 * len(rows):
        raise ValueError("Insufficient capture metadata")
    samples = defaultdict(list)
    for r in rows:
        if r["id"] in vec:
            t, x = vec[r["id"]]
            samples[int(t//90)].append((r["keep"], x))
    pairs = []
    for block in samples.values():
        pos = [x for keep,x in block if keep]
        neg = [x for keep,x in block if not keep]
        if pos and neg:
            # Equal weight per local contrast, so a long burst cannot dominate.
            pairs.append(np.mean(pos,axis=0) - np.mean(neg,axis=0))
    if len(pairs) < 10:
        raise ValueError("Need more mixed capture windows")
    return np.array(pairs)


def fit(pairs):
    # L2-regularized pairwise logistic regression on local contrasts.
    weights = np.zeros(len(FEATURES))
    penalty = .08 * np.eye(len(weights))
    for _ in range(12):
        p = 1 / (1 + np.exp(pairs @ weights))
        hessian = (pairs.T * (p * (1-p))) @ pairs / len(pairs) + penalty
        weights += np.linalg.solve(hessian, pairs.T @ p / len(pairs) - penalty @ weights)
    return weights


def train(shoots):
    if len(shoots) < 2:
        raise ValueError("Provide independent shoots")
    sources, models, contrasts, days, ids = [], [], [], set(), set()
    for rows in shoots:
        if not rows or any(type(r.get("keep")) is not bool for r in rows):
            raise ValueError("Require explicit decisions for each row")
        dates = {r["captured_at"][:10] for r in rows}
        keys = {r["id"] for r in rows}
        if days & dates or keys & ids or len(keys) != len(rows):
            raise ValueError("Overlapping training data")
        days.update(dates)
        ids.update(keys)
        pairs = training_pairs(rows)
        contrasts.append(pairs)
        models.append(fit(pairs))
        sources.append(dict(manifest=digest(rows), rows=len(rows), kept=sum(r["keep"] for r in rows),
                            windows=len(pairs), days=sorted(dates)))
    def consensus(models):
        m = np.asarray(models)
        return np.where(abs(np.sign(m).mean(axis=0)) >= .75, np.median(m,axis=0), 0)
    for i, pairs in enumerate(contrasts):
        margin = pairs @ consensus(models[:i]+models[i+1:])
        sources[i]["heldOutWindows"] = dict(positive=int(sum(margin>0)), tied=int(sum(margin==0)))
    profile = dict(version=VERSION, sources=sources, weights=consensus(models).tolist(),
                   features=list(FEATURES))
    return dict(profile, revision=digest(profile))


def load(root):
    try:
        p = json.loads((Path(root)/"personal-cull"/"candidate.json").read_bytes())
        stamp = p.pop("revision")
        if (stamp != digest(p) or p["version"] != VERSION or p["features"] != list(FEATURES)
                or len(p["weights"]) != len(FEATURES) or len(p["sources"]) < 2
                or not all(isinstance(x,(float,int)) and abs(x) < 20 for x in p["weights"])):
            raise ValueError
        return dict(p, revision=stamp)
    except (OSError, KeyError, AttributeError, TypeError, ValueError) as exc:
        raise RuntimeError("Prepare a local personal culling profile first.") from exc


def refine(profile, frames, eligible, required, initial, warnings, times, *, same_burst=False):
    # Local alternatives only. Keep target, scene, time window and protection.
    data = evidence(frames)
    weights = np.asarray(profile["weights"])
    score = {k:float(v @ weights) for k,(_,v) in data.items()}
    by_id = {f["id"]:f for f in frames}
    protected, used = set(required), set(initial)
    pool = defaultdict(list)
    for f in eligible:
        k = f["id"]
        if k in data and k not in warnings and not f.get("blur") and f.get("scene_id") and times[k]:
            pool[f["scene_id"], times[k]].append(k)
    proposals = []
    groups = Counter(by_id[k].get("group_id") for k in initial)
    for k in initial:
        if k in protected or k not in score:
            continue
        f = by_id[k]
        for j in pool[f.get("scene_id"), times[k]]:
            g = by_id[j]
            if j in used or abs(data[j][0]-data[k][0]) > 8:
                continue
            if same_burst and (not f.get("group_id") or g.get("group_id") != f["group_id"]):
                continue
            if g.get("group_id") != f.get("group_id") and groups[g.get("group_id")]:
                continue
            if f.get("eyes") == "open" and g.get("eyes") != "open":
                continue
            if len(g.get("faces") or []) < len(f.get("faces") or []):
                continue
            gain = score[j] - score[k]
            if gain > .05 and g["cull_score"] >= f["cull_score"]-.5:
                proposals.append((-gain, -g["cull_score"], k, j))
    changes, reserved = {}, set()
    for _, _, old, new in sorted(proposals):
        if len(changes) >= len(initial)//10:
            break
        group = by_id[new].get("group_id") or new
        if new not in used and old not in changes and group not in reserved:
            changes[old] = new
            used.add(new)
            reserved.add(group)
    return [changes.get(i,i) for i in initial], dict(
        version=profile["revision"][:12], shoots=len(profile["sources"]),
        measured=len(data), changed=len(changes))
