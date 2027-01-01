"""Hold fixed counts and audit repairs to the exact review and intent."""

# ruff: noqa: F811
import json

import pytest
from test_shortlist import AUTH, URL, catalog  # noqa: F401

from aos_engine import shortlist, studio_story

AUDIT = "/studio/s/cull-audit"


def snapshot(engine):
    return engine.db.query(
        "SELECT id, pick, rating, user_pick, user_rating, locked_manual, cull_score FROM frames ORDER BY id"
    )


@pytest.mark.parametrize("method", ["score", "timeline", "variety"])
def test_requirements_survive_methods_and_undo(client, catalog, method):
    catalog.db.execute("UPDATE frames SET rating=5 WHERE id IN ('a','d')")
    for i, fid in enumerate("abcdef"):
        catalog.db.execute(
            "UPDATE frames SET captured_at=? WHERE id=?",
            (f"2020-02-02T02:{i}0:00", fid),
        )
    before = snapshot(catalog)
    options = {"n": 2, "exact": method != "variety", "spread": method == "timeline"}

    def submit(**kwargs):
        return client.post(URL, headers=AUTH, json={**options, **kwargs})

    base = submit(preview=True).json()
    keep = {"must_keep": {"source": "stars"}}
    plan = submit(preview=True, **keep).json()
    impact = plan["must_keep"]
    assert set(plan["selected_ids"]) == {"a", "d"}
    assert impact["ids"] == ["a", "d"] and impact["warning_ids"] == ["a"]
    assert set(impact["recovered_ids"]) == {"a", "d"} - set(base["selected_ids"])
    assert set(impact["displaced_ids"]) == set(base["selected_ids"]) - {"a", "d"}
    assert not set(impact["ids"]) & set(
        (plan["differences"] or {}).get("score_only", [])
    )
    assert submit(revision=plan["revision"]).status_code == 400
    assert submit(revision=base["revision"], **keep).status_code == 400
    assert submit(n=1, preview=True, **keep).status_code == 400
    assert submit(preview=True, excluded=["d"], **keep).status_code == 400
    assert snapshot(catalog) == before
    result = submit(revision=plan["revision"], **keep).json()
    assert {f["id"] for f in snapshot(catalog) if f["pick"] == 1} == {"a", "d"}
    assert shortlist.undo_last(catalog.db, "s", result["undo"])["restored"] == 2
    assert snapshot(catalog) == before


def test_named_files_ambiguity_lock_conflict_and_stale_story(client, catalog):
    def preview(group, **params):
        return client.post(
            URL,
            headers=AUTH,
            json=dict(n=2, exact=True, must_keep=group, preview=True, **params),
        )

    catalog.db.execute("update frames set filename=id||'.ARW'")
    for wrong in [
        None,
        {},
        {"source": "stars"},
        {"source": "story"},
        {"source": "stars", "photos": []},
        {"source": "photos", "photos": ["a", "a"]},
        {"source": "files", "photos": ["a"]},
        {"source": "files", "photos": ["../a.ARW"]},
        {"source": "photos", "photos": ["e"]},
        {"source": "photos", "photos": ["f"]},
        {"source": "photos", "photos": ["not-here"]},
        {"source": "photos", "photos": [[]]},
    ]:
        assert preview(wrong).status_code == 400
    named = {"source": "files", "photos": ["D.arw"]}
    assert set(preview(named).json()["selected_ids"]) == {"a", "d"}
    catalog.db.execute("update frames set filename='D.arw' where id='b'")
    assert preview(named).status_code == 400
    catalog.db.execute("update frames set duplicate_of='c',eyes='closed' where id='d'")
    group = {"source": "story"}
    path = studio_story.storage(catalog, "s") / "story.json"
    path.write_text(json.dumps({"selected": ["d"]}))
    plan = preview(group, avoid_blinks=True).json()
    assert (
        plan["must_keep"]["exception_ids"] == plan["must_keep"]["warning_ids"] == ["d"]
    )
    assert plan["selected_ids"] == ["a", "d"]
    path.write_text(json.dumps({"selected": ["c"]}))
    prior = snapshot(catalog)
    assert (
        client.post(
            URL,
            headers=AUTH,
            json={
                "n": 2,
                "exact": True,
                "avoid_blinks": True,
                "must_keep": group,
                "revision": plan["revision"],
            },
        ).status_code
        == 400
    )
    assert snapshot(catalog) == prior


def test_cull_audit_overlap_limits_undo_and_race(client, catalog, monkeypatch):
    assert not client.get(AUDIT).is_success
    db = catalog.db
    db.execute("UPDATE frames SET group_id='other',captured_at='2026-10-01T12:10'")
    db.execute(
        "UPDATE frames SET rating=5, group_id='outside',captured_at='2026-10-01T12:23',pick=NULL WHERE id IN ('c','d')"
    )
    db.execute("UPDATE frames SET rating=5 WHERE id IN ('e','f')")
    db.execute("UPDATE frames SET user_pick=-1 WHERE id='d'")
    before = snapshot(catalog)

    def get():
        return client.get(AUDIT, headers=AUTH)

    def send(**body):
        return client.post(AUDIT, headers=AUTH, json=body)

    check = get().json()
    assert (
        check["summary"]["fiveStarOutside"] == 4
        and check["summary"]["flaggedEyeWarnings"] == 2
    )
    assert (
        check["summary"]["gapPeriods"] == 1 and check["summary"]["missingBursts"] == 1
    )
    assert check["items"] == [
        {
            "id": "c",
            "reasons": ["stars", "time", "bursts"],
            "eyeWarning": False,
            "eyesUncertain": False,
            "soft": False,
            "exposure": None,
        }
    ]
    args = {"action": "preview", "revision": check["revision"], "ids": ["c"]}
    for invalid in (
        {"action": "apply"},
        {"action": "apply", "approval": ""},
        {"revision": ""},
        {"ids": None},
        {"ids": []},
        {"ids": ["d"]},
        {"ids": ["c", "c"]},
        {"ids": ["e", "f"]},
        {"scope": "all"},
        {"ids": ["other"]},
    ):
        assert send(**{**args, **invalid}).status_code == 409
    proposal = send(**args).json()
    assert (
        proposal["before"] == 2 and proposal["after"] == 3 and proposal["undo"] is None
    )
    assert snapshot(catalog) == before
    apply = dict(args, action="apply", approval=proposal["approval"])
    original = shortlist.publish

    def race(*a, **kw):
        if kw.get("add_only") and not a[5]:
            db.execute("UPDATE frames SET rating=3 WHERE id='d'")
        return original(*a, **kw)

    monkeypatch.setattr(shortlist, "publish", race)
    assert send(**apply).status_code == 409
    assert db.query_one("select pick from frames where id='c'")["pick"] is None
    monkeypatch.setattr(shortlist, "publish", original)
    db.execute("UPDATE frames SET rating=5 WHERE id='d'")
    token = send(**apply).json()["undo"]
    assert send(**apply).status_code == 409
    after = snapshot(catalog)
    assert after == [dict(row, pick=1) if row["id"] == "c" else row for row in before]
    assert shortlist.undo_last(db, "s", token) == {"restored": 1, "skipped": 0}
    assert snapshot(catalog) == before
    job = catalog.create_job("cull", "s")
    assert get().status_code == send(**apply).status_code == 409
    catalog.cancel_job(job["id"])
    db.execute("UPDATE frames SET locked_manual=1 WHERE id='c'")
    assert not get().json()["items"] and send(**apply).status_code == 409


def test_723_required_is_counted_once(catalog):
    catalog.db.executemany(
        """INSERT INTO frames (id,shoot_id,filename,path,cull_score,pick,locked_manual,rating)
        VALUES (?,'s',?,'',?,-1,0,?)""",
        [(f"p{i}", f"p{i}.arw", i, 5 if i < 55 else 2) for i in range(1200)],
    )
    for n in (723, shortlist.percent_count(1206, 25)):
        result = catalog.select_top(
            "s",
            n,
            exact=True,
            preview=True,
            pinned=["p1"],
            must_keep={"source": "stars"},
        )
        assert len(set(result["selected_ids"])) == n
        assert all(f"p{i}" in result["selected_ids"] for i in range(55))
        assert len(result["must_keep"]["recovered_ids"]) == 54
        assert len(result["must_keep"]["displaced_ids"]) == 54
