"""Measure just burst alternate assignment on repeatable four-person groups."""
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.faces import assign_open_eye_alternates


def make_group(size):
    return [
        dict(id=str(i), captured_at="2026-01-01T12:00:00", rank_score=(i * 37) % 103, eyes="closed" if i % 8 == 0 else "open",
             faces=[dict(main=True, person_key=str(j), bbox=[j/4, .2, .2, .25], eye_open_score=.1 if j == 0 and i % 8 == 0 else .9)
                    for j in range(4)])
        for i in range(size)
    ]


def measure(size, assign=assign_open_eye_alternates):
    group = make_group(size)
    expected = max((row for row in group if row["eyes"] == "open"), key=lambda row: row["rank_score"])
    timings = []
    for _ in range(11):
        start = perf_counter()
        assign(group)
        timings.append((perf_counter() - start) * 1000)
        for row in group:
            assert row["open_eye_alternate_id"] == (expected["id"] if row["eyes"] == "closed" else None)
            assert [f["donor_frame_id"] for f in row["blink_faces"]] == (["1"] if row["eyes"] == "closed" else [])
    return median(timings)


if __name__ == "__main__":
    for size in (12, 120, 500):
        print(f"{size} frames, median {measure(size):.3f} ms")
