"""Spread an exact shortlist through captured time. No model or recipe changes."""

from datetime import datetime


def _period(value):
    if not isinstance(value, str) or len(value) < 16:
        return None
    try:
        # Keep the shoot's displayed capture clock. Never reinterpret missing EXIF
        # offsets as UTC or use the current Mac time zone.
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt.year, dt.month, dt.day, dt.hour, dt.minute // 10


def periods(frames):
    return {f["id"]: _period(f.get("captured_at")) for f in frames}


def report(times, selected):
    known = set(times.values()) - {None}
    covered = {times[fid] for fid in selected} - {None}
    return {
        "periods": len(known),
        "slots": [t in covered for t in sorted(known)],
        "covered": len(covered),
        "untimed": sum(t is None for t in times.values()),
        "gaps": [fid for fid, t in times.items() if t is not None and t not in covered],
    }


def choose(frames, eligible, required, count, warnings, times):
    """Reserve one ranked photo per unrepresented interval when possible.

    For a smaller target split the remaining occupied intervals into ordered
    bands. Use the best representative per band. Locked flags and pins consume
    slots first. Fill remaining places from distinct scenes and bursts.
    """
    if len(set(times.values()) - {None}) < 2:
        raise RuntimeError(
            "Too few capture times to spread this set. Choose Exact count or Variety."
        )
    fixed = set(required)
    seen = {times[key] for key in required}
    chosen = list(required)
    groups = {f["group_id"] for f in frames if f["id"] in fixed and f["group_id"]}
    scenes = {f["scene_id"] for f in frames if f["id"] in fixed and f["scene_id"]}

    def rank(f):
        return (
            f["id"] in warnings or bool(f.get("blur")),
            -f["cull_score"],
            f["filename"],
            f["id"],
        )

    def include(f):
        chosen.append(f["id"])
        fixed.add(f["id"])
        if f["scene_id"]:
            scenes.add(f["scene_id"])
        if f["group_id"]:
            groups.add(f["group_id"])

    best = {}
    ordered = sorted(eligible, key=rank)
    for f in ordered:
        t = times[f["id"]]
        if t is not None and t not in seen:
            best.setdefault(t, f)
    periods_left = sorted(best)
    total = len(periods_left)
    slots = min(count - len(chosen), total)
    for i in range(slots):
        band = periods_left[i * total // slots : (i + 1) * total // slots]
        include(min((best[t] for t in band), key=rank))
    # Never repeatedly rescore all pairs. Preserve the rank order within each tier.
    for risky in (False, True):
        for tier in range(3):
            for f in ordered:
                if len(chosen) == count:
                    return chosen
                if f["id"] in fixed or rank(f)[0] != risky:
                    continue
                if tier < 2 and f["group_id"] in groups:
                    continue
                if tier == 0 and f["scene_id"] in scenes:
                    continue
                include(f)
    return chosen


def by_score(eligible, required, count):
    ranked = sorted(eligible, key=lambda f: f["cull_score"], reverse=True)
    return required + [f["id"] for f in ranked[: count - len(required)]]


def compare_exact(frames, eligible, required, count, warnings, times, chosen, spread):
    """Describe the other exact method on this snapshot. Never expose a second write token."""
    if len(set(times.values()) - {None}) < 2:
        return None, None
    if spread:
        other = set(by_score(eligible, required, count))
    else:
        other = set(choose(frames, eligible, required, count, warnings, times))
    if len(other) != count:
        return None, None
    # Always use the same names and capture order, whichever method is active.
    from .shortlist import uncertain_eyes

    score, timeline = (other, chosen) if spread else (chosen, other)
    union = score | timeline
    uncertain = {f["id"] for f in frames if f["id"] in union and uncertain_eyes(f)}

    differences = {
        "score_only": [],
        "timeline_only": [],
        "warning_ids": [],
        "uncertain_ids": [],
    }
    for frame in frames:
        fid = frame["id"]
        if (fid in score) != (fid in timeline):
            differences["score_only" if fid in score else "timeline_only"].append(fid)
            if fid in uncertain:
                differences["uncertain_ids"].append(fid)
            if fid in warnings:
                differences["warning_ids"].append(fid)
    return {
        "method": "score" if spread else "timeline",
        "selected": count,
        "replaced": len(chosen - other),
        "eyeWarnings": len(other & warnings),
        "eyesUncertain": len(other & uncertain),
        "currentEyesUncertain": len(chosen & uncertain),
        "scenes": len(
            {str(f["scene_id"] or "S0001") for f in frames if f["id"] in other}
        ),
        "covered": len({times[fid] for fid in other} - {None}),
    }, differences
