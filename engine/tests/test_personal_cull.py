import json
import pytest

from aos_engine import personal_cull as pc
from aos_engine.wedding_moments import coverage, CATEGORIES, PROMPTS


def samples(day, invert=False):
    return [dict(id=f"{day}-{i}-{j}", captured_at=f"2026-01-{day:02}T11:{i*2:02}:00",
                 camera="A", aperture=2, iso=200, focal=50, shutter=.001,
                 orientation=1 if j else 8, keep=(j == int(invert)))
            for i in range(10) for j in range(2)]


def test_consensus_and_no_order_leak():
    a, b = samples(1), samples(2, True)
    assert pc.train([a, b])["weights"] == [0] * len(pc.FEATURES)
    assert pc.train([a, samples(2)])["weights"][3] > 0
    with pytest.raises(ValueError, match="Overlapping"):
        pc.train([a, a])
    with pytest.raises(ValueError, match="explicit"):
        pc.train([a, [dict(row, keep=1) for row in b]])
    with pytest.raises(ValueError, match="metadata"):
        pc.train([a, [dict(row, shutter=None) for row in b]])


def test_integrity(tmp_path):
    p = pc.train([samples(1), samples(2)])
    path = tmp_path / "personal-cull" / "candidate.json"
    path.parent.mkdir()
    path.write_text(json.dumps(p))
    assert pc.load(tmp_path) == p
    p["weights"][1] += 1
    path.write_text(json.dumps(p))
    with pytest.raises(RuntimeError):
        pc.load(tmp_path)


def test_local_replacements():
    p = pc.train([samples(1), samples(2)])
    frames = [dict(r, scene_id="s", group_id=i//2, cull_score=1, eyes="open")
              for i, r in enumerate(samples(3))]
    initial = [r["id"] for r in frames[1::2]]
    times = {r["id"]: "period" for r in frames}
    times[frames[4]["id"]] = "other"
    frames[6]["faces"] = []
    frames[7]["faces"] = [1]
    frames[8]["cull_score"] = 0
    frames[10]["eyes"] = "cant_tell"
    frames[12]["blur"] = True
    frames[14]["scene_id"] = "other"
    frames[16]["shutter"] = None
    selected, status = pc.refine(p, frames, frames, initial[:1], initial, {frames[2]["id"]}, times)
    assert selected == initial[:-1] + [frames[18]["id"]]
    assert status["changed"] == 1 and status["measured"] == 19


def test_unique_categories():
    names = [n for values in CATEGORIES.values() for n in values]
    assert len(set(names)) == len(names) and set(names) == set(PROMPTS) - {"Other"}
    report = coverage({"a":"Group", "b":"Other", "c":"Toast"}, 4, ["a", "d"])
    assert report["Unclear"] == dict(shoot=2, shortlist=1)
    assert report["Group portraits"] == dict(shoot=1, shortlist=1)
    assert sum(x["shoot"] for x in report.values()) == 4
    assert sum(x["shortlist"] for x in report.values()) == 2
