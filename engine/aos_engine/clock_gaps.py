"""Read-only review of repeated time jumps between similar, consecutive captures."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .clock_sync import _key, _observations

_NUMBER = re.compile(r"^(.*?)([0-9]{3,12})$")


def _candidate_runs(rows):
    series = defaultdict(dict)
    for row in rows:
        if not row["camera"] or not row["captured_at"] or not row["filename"]:
            continue
        name = Path(row["filename"])
        match = _NUMBER.fullmatch(name.stem)
        if not match:
            continue
        key = (_key(row), match[1].casefold(), len(match[2]), name.suffix.casefold())
        numbers = series[key]
        n = int(match[2])
        # Duplicate basenames from separate cards or folders are ambiguous.
        numbers[n] = row if n not in numbers else None

    for numbers in series.values():
        possible = []
        for n in sorted(numbers):
            first, second = numbers[n], numbers.get(n + 1)
            if not first or not second:
                continue
            try:
                a, b = (
                    datetime.fromisoformat(item["captured_at"])
                    for item in (first, second)
                )
                seconds = round((b - a).total_seconds())
            except (ValueError, TypeError, OverflowError):
                continue
            if 30 <= abs(seconds) <= 86400:
                possible.append((first, second, seconds))
        if len(possible) >= 6 and sum(seconds < 0 for _, _, seconds in possible) >= 3:
            yield possible


def _confirmed(rows, vectors):
    # Demand repeated jumps in both directions, never one pause in shooting.
    # Integer buckets avoid quadratic comparisons for long numbered archives.
    bins = defaultdict(list)
    for a, b, seconds in rows:
        if a["id"] not in vectors or b["id"] not in vectors:
            continue
        if float(vectors[a["id"]] @ vectors[b["id"]]) < 0.90:
            continue
        for center in range(abs(seconds) - 2, abs(seconds) + 3):
            bins[center].append((a, b, seconds))

    # A long series of ordinary pauses (e.g. time-lapse exposures) must
    # not hide a shorter, genuinely bidirectional pattern in the same series.
    def supported(pairs):
        return (
            sum(t < 0 for _, _, t in pairs) >= 3
            and sum(t > 0 for _, _, t in pairs) >= 3
            and len({a["captured_at"][:16] for a, _, _ in pairs}) >= 3
        )

    center = max(
        (n for n, pairs in bins.items() if supported(pairs)),
        key=lambda x: (len(bins[x]), -sum(abs(abs(t) - x) for _, _, t in bins[x]), -x),
        default=None,
    )
    if center is None:
        return
    pairs = bins[center]
    camera = pairs[0][0]
    return {
        "camera": camera["camera"],
        "identified": bool(camera["body_key"]),
        "seconds": center,
        "pairs": [
            {"a": a["id"], "b": b["id"], "delta": seconds} for a, b, seconds in pairs
        ],
    }


def inspect_series(conn, sid, only=None):
    rows = conn.execute(
        """SELECT id,camera,body_key,filename,captured_at FROM frames
                        WHERE shoot_id=? AND COALESCE(is_retouched_copy,0)=0 ORDER BY filename,id""",
        (sid,),
    )
    candidates = _candidate_runs(r for r in rows if not only or _key(r) in only)
    findings = []
    for pairs in candidates:
        needed = sorted({row["id"] for a, b, _ in pairs for row in (a, b)})
        vectors = {}
        for i in range(0, len(needed), 350):
            page = needed[i : i + 350]
            marks = ",".join("?" for _ in page)
            raw = conn.execute(
                f"""SELECT id,captured_at,embedding_json FROM frames
                                 WHERE shoot_id=? AND id IN ({marks})""",
                (sid, *page),
            )
            vectors.update(
                {fid: v for fid, _, v in _observations(dict(r) for r in raw)}
            )
        issue = _confirmed(pairs, vectors)
        if issue:
            findings.append(issue)
    return sorted(findings, key=lambda issue: -len(issue["pairs"]))


def report(db, sid):
    with db.transaction() as conn:
        issues = inspect_series(conn, sid)
        photos = {}
        if issues:
            ids = {
                item[k]
                for issue in issues
                for item in issue["pairs"]
                for k in ("a", "b")
            }
            for row in conn.execute(
                "SELECT id,filename,captured_at FROM frames WHERE shoot_id=?", (sid,)
            ):
                if row["id"] in ids:
                    photos[row["id"]] = dict(row)
        return {"issues": issues, "photos": photos}
