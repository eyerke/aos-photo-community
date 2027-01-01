"""Local event evidence. No personal examples or camera-specific thresholds."""

import json
from types import SimpleNamespace

import pytest

from aos_engine import studio_find as scene
from aos_engine import studio_planner


def photo(key, clock, *tags):
    return {
        "id": key,
        "time": "2025-01-08T" + clock if clock else None,
        "tags": list(tags),
    }


def test_sparse_reception_combines_independent_cues_and_respects_boundaries():
    frames = [
        photo("a", "10:05:00", "wedding", "people", "celebration", "dress"),
        photo("b", "10:06:00", "people", "cake", "dessert"),
        photo("c", "11:00:00", "music", "microphone", "altar"),
        photo("d", "11:01:00", "music", "bench", "arch", "table"),
        photo("e", "11:03:00", "music", "speakers_music", "table"),
        photo("f", "11:16:00", "wedding", "food", "cake"),
        photo("g", "11:16:06", "ceremony", "wedding_cake"),
        photo("h", "12:00:00", "music", "speakers_music"),
    ]
    items = scene.reception_candidates(frames)
    assert [(x["id"], x["cue"], x["review"]) for x in items] == [
        ("e", "music", False),
        ("f", "cake", False),
        ("g", "cake", False),
    ]
    assert scene.reception_candidates(frames[:4]) == []
    # Two frames of the same cake are not independent evidence.
    assert all(x["review"] for x in scene.reception_candidates(frames[5:]))
    assert scene.reception_candidates([photo("i", None, "wedding_cake")])[0]["review"]


def test_clock_domains_repeats_and_weak_evidence():
    cake = photo("cake", "05:00:00+01:00", "wedding_cake")
    room = photo("toast", "04:20:00+00:00", "music", "speakers_music")
    assert not any(x["review"] for x in scene.reception_candidates([room, cake]))
    for when in ["04:20:01+00:00", "05:01:00", "invalid", None]:
        near = photo("toast", when, "music", "microphone")
        result = scene.reception_candidates([cake, near])
        assert len(result) == 1 and result[0]["review"]
    burst = [photo(str(i), "09:00:00", "music") for i in range(6)]
    assert not scene.reception_candidates(burst)
    block = [photo(str(i), f"20:0{i}:00", "dance") for i in range(3)]
    extras = [
        photo("guest", "20:03:00", "people", "structure"),
        photo("lawn", "20:03:00", "sky", "indoor"),
        photo("chapel", "20:02:00", "chapel", "music"),
    ]
    result = scene.reception_candidates([*block, *extras])
    assert [x["id"] for x in result] == ["0", "1", "2", "guest"]
    assert result[-1]["review"] and result[-1]["cue"] == "nearby"


def test_reception_queries_and_reviews_share_evidence_without_widening_scope(
    monkeypatch, tmp_path
):
    labels = {
        "cake": ["wedding_cake", "cake"],
        "dj": ["music", "table"],
        "am": ["wedding", "celebration"],
        "no": [],
    }
    rows = [
        {
            "id": k,
            "filename": k + ".ARW",
            "captured_at": "2025-01-08T11:00:00",
            "rating": 5 if k == "cake" else 2,
            "focal": 35 if k == "dj" else 55,
        }
        for k in labels
    ]
    rows += [{"id": "excluded", "pick": -1}, {"id": "accident", "misfire": True}]
    e = SimpleNamespace(list_frames=lambda *a, **kw: rows)

    def cached(_root, k):
        if k == "no":
            raise ValueError("not available")
        return {
            "tags": labels[k],
            "faces": 2,
            "area": 0.02,
            "light": 0.29,
            "high": 0.03,
            "mono": False,
            "pattern": "0",
            "contrast": 0.18,
        }

    monkeypatch.setattr(scene.story, "storage", lambda *a: tmp_path)
    monkeypatch.setattr(scene.story, "paths", lambda _e, f: f["id"])
    monkeypatch.setattr(scene.story, "cached", cached)

    def query(text, grouping=False):
        return scene.find(e, "x", text, lambda *a: None, grouping=grouping)

    assert (
        json.loads(
            studio_planner.plan({"prompt": "Show me the reception", "online": False})[
                "plan"
            ]
        )["intent"]
        == "find"
    )
    plain = query("Show me the reception")
    review = query("reception", True)
    assert plain["missing"] == 1
    assert (
        {x["id"] for x in plain["matches"]}
        == {x["id"] for x in review["matches"]}
        == {"dj", "cake"}
    )
    assert [
        x["id"] for x in query("find my five-star reception photos")["matches"]
    ] == ["cake"]
    assert [x["id"] for x in query("find reception photos at 35mm")["matches"]] == [
        "dj"
    ]
    assert query("reception flowers")["matches"] == []
    assert query("bright reception pictures")["matches"] == []
    rows[1]["pick"] = -1
    assert query("reception", True)["matches"][0]["review"]
    with pytest.raises(ValueError, match="Cancelled"):
        scene.find(
            e,
            "x",
            "reception",
            lambda *_: (_ for _ in ()).throw(ValueError("Cancelled")),
        )


def test_dance_neighbors_and_table_details_require_individual_review():
    rows = [
        photo("breakfast", "08:15:00", "food", "table"),
        photo("lunch", "12:00:00", "table", "tableware"),
        photo("decor", "18:00:00", "food", "table"),
        photo("dinner", "18:01:00", "tableware", "table"),
        photo("a", "18:12:00", "dance"),
        photo("b", "18:13:00", "music"),
        photo("c", "18:14:00", "party"),
        photo("guest", "18:15:00", "people"),
        photo("late", "18:15:01", "people"),
        photo("outside", "18:15:00", "outdoor", "people"),
        photo("cake", "19:00:00", "wedding_cake"),
        photo("patio", "19:08:00", "grass", "tableware", "table"),
        photo("spill", "19:15:00", "table", "food"),
    ]
    result = scene.reception_candidates(rows)
    assert [x["id"] for x in result if x["review"]] == [
        "decor",
        "dinner",
        "guest",
        "cake",
        "patio",
    ]
    assert [x["id"] for x in result if not x["review"]] == ["a", "b", "c"]
