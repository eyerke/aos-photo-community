from collections import Counter
from random import Random

import pytest
from test_shortlist import AUTH, URL, catalog  # noqa: F401

from aos_engine.shortlist_timeline import choose, periods, report


def make_frame(i, stamp):
    return {
        "id": str(i),
        "filename": f"{i}.ARW",
        "group_id": str(i),
        "scene_id": str(i),
        "captured_at": stamp,
        "cull_score": 1000 - i,
    }


def test_time_gaps_and_dates():
    rows = [
        make_frame(i, t)
        for i, t in enumerate(
            [
                "2026-06-10T12:09:59+02:00",
                "2026-06-10T12:10:00+02:00",
                "2026-06-11T12:10:00+02:00",
                "2026-06-11T12:19:59+02:00",
                None,
                "bad",
                "2026-06-12",
            ]
        )
    ]
    times = periods(rows)
    assert report(times, {"0", "2", "5"}) == {
        "periods": 3,
        "slots": [True, False, True],
        "covered": 2,
        "gaps": ["1"],
        "untimed": 3,
    }
    assert choose(rows, rows, [], 3, {"2"}, times) == ["0", "1", "3"]
    with pytest.raises(RuntimeError):
        choose(rows, rows, [], 3, set(), {f["id"]: None for f in rows})


def test_fixed_flags_and_untimed_do_not_seed_phantom_periods():
    rows = [
        make_frame(i, t)
        for i, t in enumerate(
            [
                None,
                "2026-10-01T00:00",
                "2026-10-01T00:05",
                "2026-10-01T00:15",
                "2026-10-01T00:35",
            ]
        )
    ]
    assert choose(rows, rows[2:], ["0", "1"], 4, set(), periods(rows)) == [
        "0",
        "1",
        "3",
        "4",
    ]


def test_full_day_shortlists_stable_across_order_and_size():
    rows = [make_frame(i, f"2026-01-05T{(i // 10):02d}:01") for i in range(200)]
    for f in rows:
        f["cull_score"] = 1
    times = periods(rows)
    for size in [1, 5, 20, 21, 199, 200]:
        result = choose(rows, rows, [], size, set(), times)
        assert len(result) == len(set(result)) == size
        assert len(Counter(times[i] for i in result)) == min(size, 20)
        Random(42).shuffle(rows)
        assert result == choose(rows, rows, [], size, set(), times)
    assert max(times[i][3] for i in choose(rows, rows, [], 5, set(), times)) >= 16


def test_time_selection_binds_order_scope_and_current_clock(client, catalog):  # noqa: F811
    db = catalog.db
    db.executemany(
        "UPDATE frames SET captured_at=? WHERE id=?",
        [(f"2026-05-01T0{i}:17:02", fid) for i, fid in enumerate("abcdef")],
    )
    opts = {
        "n": 3,
        "spread": True,
        "exact": True,
        "avoid_blinks": True,
        "pinned": ["d"],
    }

    def preview(**kw):
        return client.post(URL, headers=AUTH, json={**opts, "preview": True, **kw})

    assert preview(spread="true").status_code == 400
    assert preview(exact=False).status_code == 400
    original = preview().json()
    assert original["frame_count"] == 6 and original["previous_ids"] == ["a", "b"]
    assert original["spread"] and set(original["selected_ids"]) == {"a", "c", "d"}
    assert original["timeline"]["covered"] == 3
    assert set(original["timeline"]["gaps"]) == {"b", "e", "f"}
    assert preview(spread=False, revision=original["revision"]).status_code == 400
    before = db.query("SELECT id,pick,rating FROM frames ORDER BY id")
    db.execute("UPDATE frames SET captured_at='2026-05-01T12:34:56' WHERE id='b'")
    assert (
        client.post(
            URL, headers=AUTH, json={**opts, "revision": original["revision"]}
        ).status_code
        == 400
    )
    assert before == db.query("SELECT id,pick,rating FROM frames ORDER BY id")
    fresh = preview().json()
    result = client.post(
        URL, headers=AUTH, json={**opts, "revision": fresh["revision"]}
    ).json()
    assert result["selected_ids"] == fresh["selected_ids"]
    assert (
        client.post(
            "/shoots/s/shortlist/undo", headers=AUTH, json={"token": result["undo"]}
        ).json()["restored"]
        == 3
    )
    assert before == db.query("SELECT id,pick,rating FROM frames ORDER BY id")


def test_equal_size_preview_agrees_with_independent_selection(catalog):  # noqa: F811
    db = catalog.db
    db.execute("UPDATE frames SET captured_at='2026-01-01T10:01:01',scene_id='one'")
    db.execute(
        "UPDATE frames SET captured_at='2026-01-01T11:15:01',scene_id='two' WHERE id='c'"
    )
    before = db.query("SELECT id,pick,rating FROM frames ORDER BY id")
    for overrides in [
        {},
        {"pinned": ["d"]},
        {"excluded": ["c"]},
        {"avoid_blinks": True},
    ]:

        def review(spread, overrides=overrides):
            return catalog.select_top(
                "s", 2, exact=True, spread=spread, preview=True, **overrides
            )

        normal, timeline = review(False), review(True)
        diff = normal["differences"]
        assert diff == timeline["differences"]
        a, b = set(normal["selected_ids"]), set(timeline["selected_ids"])
        assert set(diff["score_only"]) == a - b
        assert set(diff["timeline_only"]) == b - a
        warnings = set(normal["warning_ids"]) | set(timeline["warning_ids"])
        assert set(diff["warning_ids"]) == warnings & (a ^ b)
        assert set(diff["uncertain_ids"]) == {"d"} & (a ^ b)
        for first, other in [(normal, timeline), (timeline, normal)]:
            assert first["same_count"] == {
                "method": "timeline" if other["spread"] else "score",
                "selected": 2,
                "replaced": len(
                    set(first["selected_ids"]) - set(other["selected_ids"])
                ),
                "covered": other["timeline"]["covered"],
                "eyeWarnings": len(other["warning_ids"]),
                "eyesUncertain": int("d" in other["selected_ids"]),
                "currentEyesUncertain": int("d" in first["selected_ids"]),
                "scenes": other["scenes"],
            }
        assert normal["same_count"]["replaced"] == (
            0 if "pinned" in overrides or "avoid_blinks" in overrides else 1
        )
    assert db.query("SELECT id,pick,rating FROM frames ORDER BY id") == before
    db.execute("UPDATE frames SET captured_at=NULL")
    assert catalog.select_top("s", 2, exact=True, preview=True)["same_count"] is None
    assert catalog.select_top("s", 2, preview=True)["same_count"] is None


def test_secondary_unknown_can_coexist_with_a_warning_without_counting_no_faces():
    from aos_engine.shortlist import has_eye_warning, uncertain_eyes

    frame = {
        "eyes": "open",
        "faces": [
            {"eye_open_score": 0.2},
            {"eye_open_score": 0.5, "eyes_unmeasured": True},
        ],
    }
    assert uncertain_eyes(frame) and has_eye_warning(frame)
    assert not uncertain_eyes({"eyes": "no_faces", "faces": []})
    assert uncertain_eyes({"eyes": "cant_tell", "faces": []})
