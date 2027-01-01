"""Pending variations must preserve the same photograph, baseline and confirmation boundary."""

import json
import time

import pytest
from test_studio_assistant import AUTH, gallery  # noqa: F401

from aos_engine import look_library
from aos_engine.studio_edits import Changes


@pytest.fixture
def variations(gallery, monkeypatch):  # noqa: F811
    e = gallery
    for row in e.db.query("select * from predictions"):
        sliders = json.loads(row["sliders_json"])
        sliders.append(
            {"name": "Temperature", "value": 5000, "band_lo": 2500, "band_hi": 10000}
        )
        e.db.execute(
            "update predictions set sliders_json=? where frame_id=?",
            (json.dumps(sliders), row["frame_id"]),
        )
    monkeypatch.setattr(
        e, "adjustment_proof", lambda *args, **kw: json.dumps(args).encode()
    )
    return Changes(e, look_library.Looks(e.root))


WARM = {"Exposure2012": 0.32, "Temperature": 400}
SOFT = {**WARM, "Temperature": 200}


def test_take_boundaries_and_exact_undo(client, variations):
    def ask(action, ok=True, **kwargs):
        r = client.post(
            "/studio/a/adjust", headers=AUTH, json={"action": action, **kwargs}
        )
        assert r.status_code == (200 if ok else 409), r.text
        return r.json()

    def current():
        return variations.e.db.query(
            "select frame_id,sliders_json from predictions order by frame_id"
        )

    saved = current()
    a = ask("preview", scope="frame", frame="0", changes=WARM)
    assert a["takes"] == [WARM]
    for extra in (
        {"take": True},
        {"take": 9},
        {"take": 1, "changes": SOFT},
        {"scope": "shoot", "changes": SOFT},
        {"changes": {"Temperature": 99999}},
        {"take": 1, "confirm": True},
        {"changes": {}},
    ):
        ask("revise", False, token=a["token"], frame="0", **extra)
    ask("revise", False, token=a["token"], frame="2", changes=SOFT)
    b = ask("revise", token=a["token"], frame="0", changes=SOFT)
    assert b["takes"] == [WARM, SOFT] and b["take"] == 2 and b["proof"] != a["proof"]
    assert b["proposed"] == {"Exposure2012": 0.32, "Temperature": 5200}
    ask("apply", False, token=a["token"], confirm=True)
    c = ask("revise", token=b["token"], frame="0", take=1)
    assert c["proof"] == a["proof"] and c["take"] == 1 and c["token"] != a["token"]
    assert current() == saved
    ask("apply", False, token=c["token"])
    assert ask("apply", token=c["token"], confirm=True)["frames"] == ["0"]
    assert current() != saved
    ask("revise", False, token=c["token"], frame="0", take=2)
    ask("undo", token=c["token"], confirm=True)
    assert current() == saved


def test_sample_scope_protection_and_no_subset_carryover(variations):
    s = variations
    a = s.preview(
        "a",
        {
            "scope": "group",
            "sourceScope": "shortlist",
            "frame": "0",
            "group": ["0", "1", "2", "3"],
            "changes": WARM,
        },
    )
    assert a["count"] == 3 and a["total"] == 4
    pending = s.pending[a["token"]]
    pending["review_until"] = time.monotonic() + 999
    s.sample("a", a["token"], "2")

    def revise(frame, changes):
        return s.revise(
            "a",
            {
                "action": "revise",
                "frame": frame,
                "token": a["token"],
                "changes": changes,
            },
        )

    with pytest.raises(ValueError):
        revise("0", SOFT)
    with pytest.raises(
        ValueError
    ):  # Previously excluded exposure lock would be swept in
        revise("2", {"Temperature": 50})
    b = revise("2", SOFT)
    assert (
        b["sample"] == "2"
        and b["frames"] == a["frames"]
        and b["previous"]["Exposure2012"] == 0.2
    )
    new = s.pending[b["token"]]
    assert new["expiry"] == pending["expiry"] and "review_until" not in new
    s.e.db.execute("update frames set pick=0 where id='1'")
    with pytest.raises(ValueError):
        s.revise(
            "a", {"action": "revise", "frame": "2", "token": b["token"], "take": 1}
        )


@pytest.mark.parametrize(
    "race", ["photo", "expiry", "replaced", "selection", "busy", "sample"]
)
def test_changes_during_render_never_publish_stale_takes(variations, monkeypatch, race):
    s = variations
    first = s.preview("a", {"scope": "shortlist", "frame": "0", "changes": WARM})
    token = first["token"]
    old = s.pending[token]

    def interrupt(*args, **kw):
        if race == "photo":
            s.e.db.execute(
                "update predictions set sliders_json='[]' where frame_id='2'"
            )
        if race == "expiry":
            old["expiry"] = time.monotonic() - 1
        if race == "replaced":
            s.pending = {"new": {}}
        if race == "selection":
            s.e.db.execute("update frames set pick=0 where id='3'")
        if race == "sample":
            old["shown"] = ("2", b"proof")
        return None if race == "busy" else b"revision"

    monkeypatch.setattr(s.e, "adjustment_proof", interrupt)
    with pytest.raises(ValueError):
        s.revise(
            "a", {"action": "revise", "frame": "0", "token": token, "changes": SOFT}
        )
    assert list(s.pending) == (["new"] if race == "replaced" else [token])
    assert s.e.db.query("select * from studio_changes") == []


def test_takes_bounded_and_unsupported_sources_refused(variations):
    s = variations
    a = s.preview("a", {"scope": "frame", "frame": "0", "changes": WARM})
    for i in range(1, 8):
        a = s.revise(
            "a",
            {
                "action": "revise",
                "frame": "0",
                "token": a["token"],
                "changes": {"Temperature": i * 25},
            },
        )
    with pytest.raises(ValueError, match="eight"):
        s.revise(
            "a",
            {"action": "revise", "frame": "0", "token": a["token"], "changes": SOFT},
        )
    b = s.revise(
        "a", {"action": "revise", "frame": "0", "token": a["token"], "take": 1}
    )
    assert b["take"] == 1 and len(b["takes"]) == 8
    for sid in ("other", "a"):
        if sid == "a":
            s.pending[b["token"]].pop("takes")
        with pytest.raises(ValueError):
            s.revise(
                sid, {"action": "revise", "frame": "0", "token": b["token"], "take": 2}
            )


def test_five_hundred_frame_revision_and_restart_undo(variations):
    """Exercise multiple validation chunks. The gallery renderer is a stub."""
    changes = variations
    e = changes.e
    ids = [f"group-{n:03}" for n in range(500)]
    protected = set(ids[::10])
    original = {}
    with e.db.transaction() as db:
        for n, key in enumerate(ids):
            db.execute(
                """INSERT INTO frames(id,shoot_id,filename,path,pick,sort_index)
                   VALUES (?,'a',?,?,1,?)""",
                (key, key + ".arw", key, n + 10),
            )
            original[key] = json.dumps(
                [
                    {
                        "name": "Exposure2012",
                        "value": (n % 8) / 10,
                        "band_lo": -1,
                        "band_hi": 2,
                        "locked": key in protected,
                    },
                    {
                        "name": "Temperature",
                        "value": 5000 + n,
                        "band_lo": 3000,
                        "band_hi": 8500,
                    },
                ]
            )
            db.execute(
                "INSERT INTO predictions(frame_id,shoot_id,sliders_json) VALUES (?,'a',?)",
                (key, original[key]),
            )

    def recipes():
        return {
            r["frame_id"]: r["sliders_json"]
            for r in e.db.query(
                "SELECT frame_id, sliders_json FROM predictions WHERE frame_id LIKE 'group-%'"
            )
        }

    start = time.perf_counter()
    a = changes.preview(
        "a",
        {
            "frame": ids[0],
            "scope": "group",
            "group": ids,
            "sourceScope": "shortlist",
            "changes": WARM,
        },
    )
    assert (
        a["count"] == 450 and a["sample"] == ids[1] and a["skipped"]["protected"] == 50
    )
    anchor = ids[-1]
    changes.sample("a", a["token"], anchor)
    times = []
    for temperature in [300, 220, 200, 180, 100]:
        tick = time.perf_counter()
        a = changes.revise(
            "a",
            {
                "action": "revise",
                "token": a["token"],
                "frame": anchor,
                "changes": {**SOFT, "Temperature": temperature},
            },
        )
        times.append(round(1000 * (time.perf_counter() - tick)))
        assert a["sample"] == anchor and set(a["frames"]) == set(ids) - protected
    assert recipes() == original
    written = changes.commit("a", a["token"])
    assert set(written["frames"]) == set(ids) - protected
    current = recipes()
    assert {k for k, v in current.items() if v != original[k]} == set(ids) - protected
    first, last = json.loads(current[anchor])
    assert last["value"] == 5599 and first["value"] == 0.62
    reopened = Changes(e, look_library.Looks(e.root))
    assert not reopened.pending
    assert reopened.commit("a", a["token"], undo=True)["count"] == 450
    assert recipes() == original
    print(
        "Synthetic 500-frame revision ms",
        times,
        "total ms",
        round(1000 * (time.perf_counter() - start)),
    )
