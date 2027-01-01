"""Opt-in story selection over local catalog previews. Never modifies scores."""

from __future__ import annotations

import hashlib
import heapq
import json
import threading
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import studio_story
from .portrait_desk import _replace

_LOCK = threading.Lock()
_VERSION = "story-2"
_REFRESH = "Prepare Story again. The previews are missing or changed."


def localized_detail(gray):
    # A ring box, votive or sign can sit on wood. A concentrated contrast
    # peak is evidence against "only a surface", even off center.
    pixels = cv2.resize(np.asarray(gray), (384, 384), interpolation=cv2.INTER_AREA)
    edge = cv2.morphologyEx(pixels, cv2.MORPH_GRADIENT, np.ones((5, 5), np.uint8))
    tiles = edge.reshape(6, 64, 6, 64).transpose(0, 2, 1, 3).reshape(36, -1)
    peaks = np.percentile(tiles, 97, axis=1)
    return bool(peaks.max() > max(32, 2.5 * np.median(peaks)))


def describe(path):
    # Do not substitute file names, prior flags or Lightroom metadata for subjects.
    scene = studio_story.describe(path)
    if not scene.get("vision"):
        raise ValueError("Vision unavailable")
    with Image.open(path) as source:
        gray = ImageOps.exif_transpose(source).convert("L")
        if gray.height > gray.width:
            gray = gray.transpose(Image.Transpose.ROTATE_90)
        pixels = cv2.resize(np.asarray(gray), (512, 384), interpolation=cv2.INTER_AREA).astype(np.float32)
    # Measure edge definition where there is visible structure. High-frequency
    # noise on a flat surface is not evidence that a small detail is in focus.
    mean = cv2.GaussianBlur(pixels, (0, 0), 3)
    variance = cv2.GaussianBlur(pixels ** 2, (0, 0), 3) - mean ** 2
    edges = np.abs(cv2.Laplacian(pixels, cv2.CV_32F))[variance > 144]
    definition = float(np.percentile(edges, 90)) if edges.size else 0
    tags = set(scene["tags"])
    people = scene["faces"] > 0 or bool(tags & {"person", "people", "crowd", "group", "bride", "groom"})
    surface = bool(tags & {"floor", "flooring", "wood_processed", "pavement", "tile", "brick"})
    chapter = studio_story.chapter(scene)
    texture = not people and surface and tags <= {
        "floor", "flooring", "wood_processed", "pavement", "tile", "brick",
        "material", "structure", "interior_room", "wood", "pattern", "texture",
    }
    if texture and localized_detail(gray):
        texture = False
        chapter = "Details"
    return {
        "chapter": chapter,
        "texture": texture,
        "soft": definition < 14 and not people,
        "people": people,
        "faces": min(scene["faces"], 12),
        "event": bool(tags & {"wedding", "ceremony", "dance", "dancing", "party", "couple"}),
    }


def _snapshot(engine, sid, wedding=False):
    rows = engine.db.query(
        "SELECT id,preview_path,captured_at FROM frames WHERE shoot_id=? ORDER BY id", (sid,)
    )
    root = (engine.root / "previews").resolve()
    paths = {}
    digest = hashlib.sha256((_VERSION + ("-wedding-1" if wedding else "")).encode())
    for row in rows:
        if wedding:
            digest.update(json.dumps(row["captured_at"]).encode())
        p = Path(row["preview_path"]) if row["preview_path"] else None
        stamp = None
        try:
            if p and p.is_absolute() and p.is_relative_to(root) and p.resolve().is_relative_to(root) and p.is_file():
                stat = p.stat()
                stamp = [str(p), stat.st_size, stat.st_mtime_ns, stat.st_ino]
                paths[row["id"]] = p
        except (OSError, RuntimeError):
            pass
        digest.update(json.dumps([row["id"], stamp]).encode())
    return digest.hexdigest(), paths, len(rows)


def _cache(engine, sid, wedding=False):
    folder = engine.root / ("wedding-cull" if wedding else "story-cull")
    return folder / (hashlib.sha256(sid.encode()).hexdigest() + ".json")


def _load(engine, sid, stamp, wedding=False):
    try:
        data = json.loads(_cache(engine, sid, wedding).read_bytes())
        if data["stamp"] == stamp and isinstance(data["signals"], dict) and data["signals"]:
            return data["signals"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def read(engine, sid, wedding=False):
    stamp, _, total = _snapshot(engine, sid, wedding)
    signals = _load(engine, sid, stamp, wedding)
    if not signals:
        raise RuntimeError(_REFRESH)
    if wedding:
        _context(engine, sid, signals)
    return stamp, signals, total


def _context(engine, sid, signals):
    from . import wedding_moments
    clocks = {r["id"]: wedding_moments.clock(r["captured_at"]) for r in engine.db.query(
        "SELECT id,captured_at FROM frames WHERE shoot_id=?", (sid,)
    )}
    wedding_moments.contextualize(signals, clocks)


def prepare(engine, sid, allowed=lambda: True, *, wedding=False):
    """One worker per shoot. Poll this operation to reuse its snapshot."""
    with _LOCK:
        active = getattr(engine, "_story_tasks", {})
        engine._story_tasks = active
        key = sid, wedding
        if key in active:
            if active[key]["status"] == "failed":
                active.pop(key)
                raise RuntimeError("Story analysis stopped. Check local previews and retry.")
            return dict(active[key])
        if not studio_story.classifier():
            raise RuntimeError("Story requires Apple Vision on this Mac.")
        stamp, paths, total = _snapshot(engine, sid, wedding)
        if not paths:
            raise RuntimeError("No local previews available for Story.")
        cached = _load(engine, sid, stamp, wedding)
        if cached:
            result = {"status": "ready", "measured": len(cached), "total": total}
            if wedding:
                from . import wedding_moments
                _context(engine, sid, cached)
                result["coverage"] = wedding_moments.coverage(
                    {fid: s.get("moment") for fid, s in cached.items()}, total)
            return result
        if wedding:
            from . import wedding_moments
            folder = wedding_moments.model_dir(engine)
            if not all((folder / name).is_file() for name in wedding_moments.FILES):
                raise RuntimeError("Install the local wedding model first.")
        state = {"status": "running", "checked": 0, "total": total}
        active[key] = state

        def run():
            signals = {}
            completed = False
            try:
                if wedding:
                    model = wedding_moments.Model(folder)
                    scores = {}
                    clocks = {r["id"]: wedding_moments.clock(r["captured_at"]) for r in engine.db.query(
                        "SELECT id,captured_at FROM frames WHERE shoot_id=?", (sid,)
                    )}
                for i, (fid, path) in enumerate(paths.items()):
                    if not allowed():
                        return
                    try:
                        signals[fid] = describe(path)
                        if wedding:
                            scores[fid] = model.scores(path)
                    except (ValueError, RuntimeError, OSError, cv2.error):
                        pass
                    with _LOCK:
                        state["checked"] = i + 1
                if wedding:
                    if not scores:
                        return
                    wedding_moments.annotate(signals, scores, clocks)
                if allowed() and signals and stamp == _snapshot(engine, sid, wedding)[0]:
                    dest = _cache(engine, sid, wedding)
                    dest.parent.mkdir(exist_ok=True)
                    _replace(dest, json.dumps({"stamp": stamp, "signals": signals}).encode())
                    completed = True
            except (OSError, ValueError, RuntimeError):
                pass
            finally:
                with _LOCK:
                    if completed or not allowed():
                        active.pop(key, None)
                    else:
                        state["status"] = "failed"

        try:
            threading.Thread(target=run, name="Story selection", daemon=True).start()
        except RuntimeError:
            active.pop(key, None)
            raise
        return dict(state)


def risk(signal):
    return bool(signal.get("texture") or signal.get("soft"))


def choose(frames, eligible, required, count, warnings, times, signals):
    """Greedy, diminishing credit for repeated scenes and adjacent bursts.

    Preserve timeline coverage among viable candidates. A soft/texture-only
    shot can still be pinned, or used when necessary to meet the exact count.
    """
    # Anchor to Timeline wherever it has enough timing data. Broad subject
    # reranking can sacrifice real moments to a generic wedding label.
    # Only refill weak slots. Manual choices remain absolute, including risks.
    from . import shortlist_timeline

    dropped = []
    chosen = list(required)
    if len(set(times.values()) - {None}) >= 2:
        fixed = set(required)
        baseline = shortlist_timeline.choose(
            frames,
            eligible, required, count, warnings, times
        )
        by_id = {f["id"]: f for f in eligible}
        chosen.extend(fid for fid in baseline if fid not in fixed
                      and not risk(signals.get(fid, {})) and not by_id[fid].get("blur"))
        if len(chosen) == count:
            return chosen
        retained = set(chosen)
        dropped = [by_id[fid] for fid in baseline if fid not in retained]
    used = set(chosen)
    coverage = set()
    scenes, bursts, roles = Counter(), Counter(), Counter()
    order = sorted(eligible, key=lambda f: f["cull_score"])
    scores = {f["cull_score"]: i / max(1, len(order) - 1) for i, f in enumerate(order)}

    def role(f):
        return times[f["id"]], signals.get(f["id"], {}).get("chapter")

    def include(f):
        fid = f["id"]
        if fid not in used:
            used.add(fid)
            chosen.append(fid)
        coverage.add(times[fid])
        scenes[f.get("scene_id")] += 1
        bursts[f.get("group_id")] += 1
        roles[role(f)] += 1

    for f in frames:
        if f["id"] in used:
            include(f)

    def rank(f):
        fid = f["id"]
        data = signals.get(fid, {})
        value = scores[f["cull_score"]]
        # Keep gains small relative to the technical rank. A person or a
        # generic wedding label alone should never dominate whole hours.
        value += .08 * data.get("people", False) + .04 * data.get("event", False)
        value += .05 * (data.get("faces", 0) >= 2)
        value += .06 * (f.get("eyes") == "open")
        value += .08 * (data.get("chapter") in ("Ceremony", "Celebration"))
        value += .16 / (1 + roles[role(f)])
        value -= .20 * (not data)
        value -= .35 * (fid in warnings)
        # Preserve the first opportunity in each scene. Never give up
        # distinct scenes solely to collect another high-scoring portrait.
        repeat = 2 if f.get("group_id") and bursts[f["group_id"]] else (
            1 if f.get("scene_id") and scenes[f["scene_id"]] else 0
        )
        return (risk(data) or bool(f.get("blur")), repeat, -value, f["filename"], fid)

    # Only the affected priorities decrease. Lazy heap updates avoid an
    # O(target * gallery) rescore after every single inclusion.
    by_id = {f["id"]: f for f in eligible}
    buckets = {}
    for f in eligible:
        period = times[f["id"]]
        if f["id"] not in used and period and period not in coverage and not rank(f)[0]:
            buckets.setdefault(period, []).append(f)
    periods = sorted(buckets)
    slots = min(len(periods), count - len(chosen))
    for i in range(slots):
        band = periods[i * len(periods) // slots:(i + 1) * len(periods) // slots]
        include(min((f for period in band for f in buckets[period]), key=rank))
    # When the only representative of a moment was weak, try the local
    # minute before filling globally. Never use an unmeasured rescue.
    if dropped and len(chosen) < count:
        def clock(f):
            try:
                return datetime.fromisoformat(f["captured_at"]).replace(tzinfo=None)
            except (KeyError, TypeError, ValueError):
                return None

        def seconds(dt):
            return (dt - datetime.min).total_seconds()

        timed = sorted((seconds(dt), f["id"]) for f in frames if (dt := clock(f)))
        ticks = [t for t, _ in timed]
        covered = {fid for _, fid in timed if fid in used}
        for weak in dropped:
            dt = clock(weak)
            if dt is None:
                continue
            t = seconds(dt)
            segment = timed[bisect_left(ticks, t - 60):bisect_right(ticks, t + 60)]
            if any(fid in covered for _, fid in segment):
                continue
            nearby = [by_id[fid] for _, fid in segment if fid in by_id
                      and fid not in used and fid in signals and not rank(by_id[fid])[0]]
            if nearby:
                replacement = min(nearby, key=rank)
                include(replacement)
                covered.add(replacement["id"])
                if len(chosen) == count:
                    return chosen
    heap = [rank(f) for f in eligible if f["id"] not in used]
    heapq.heapify(heap)
    while len(chosen) < count:
        old = heapq.heappop(heap)
        frame = by_id[old[-1]]
        now = rank(frame)
        if now != old:
            heapq.heappush(heap, now)
        else:
            include(frame)
    return chosen


def summary(signals, total, chosen):
    rows = [signals[fid] for fid in chosen if fid in signals]
    return {"measured": len(signals), "unavailable": total - len(signals),
            "chapters": dict(Counter(s["chapter"] for s in rows)),
            "uncertain": len(chosen) - len(rows),
            "texture": sum(s["texture"] for s in rows),
            "soft": sum(s["soft"] for s in rows)}
