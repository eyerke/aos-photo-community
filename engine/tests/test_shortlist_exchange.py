"""Hold delivery count without touching unrelated decisions."""

# ruff: noqa: F811
import json

import pytest
from test_shortlist import AUTH, catalog  # noqa: F401
from test_shortlist_protection import AUDIT, snapshot

from aos_engine import shortlist, studio_story
from aos_engine.service import Engine


@pytest.fixture
def exchange(client, catalog):
    db = catalog.db
    db.execute(
        "UPDATE frames SET group_id='x', scene_id='one',captured_at='2026-01-01T01:05:00'"
    )
    db.execute("UPDATE frames SET eyes='open' WHERE id='a'")
    db.execute(
        "UPDATE frames SET rating=5, pick=NULL,group_id='y',captured_at='2026-01-01T01:14:00' WHERE id='c'"
    )

    def send(**overrides):
        audit = client.get(AUDIT, headers=AUTH)
        body = {
            "revision": audit.json().get("revision"),
            "action": "previewExchange",
            "ids": ["c"],
        }
        return client.post(AUDIT, headers=AUTH, json={**body, **overrides})

    return catalog, send


def test_minimal_exchange_and_exact_restart_undo(exchange):
    engine, send = exchange
    before = snapshot(engine)
    plan = send().json()
    assert plan["before"] == plan["after"] == 2
    assert (
        plan["ids"] == ["c"] and plan["leaving"] == ["b"] and plan["retained"] == ["a"]
    )
    assert not plan["undo"] and before == snapshot(engine)
    for wrong in [
        {"action": "apply"},
        {"action": "applyExchange", "leaving": ["a"]},
        {"action": "applyExchange"},
        {"action": "applyExchange", "leaving": []},
    ]:
        assert send(**wrong, approval=plan["approval"]).status_code == 409
    assert (
        send(
            action="applyExchange",
            leaving=["b"],
            approval=send(action="preview").json()["approval"],
        ).status_code
        == 409
    )
    assert send(ids=["c", "c"]).status_code == send(ids=["a"]).status_code == 409
    assert snapshot(engine) == before
    apply = {"action": "applyExchange", "approval": plan["approval"], "leaving": ["b"]}
    token = send(**apply).json()["undo"]
    assert send(**apply).status_code == 409
    assert snapshot(engine) == [
        dict(f, pick={"b": -1, "c": 1}.get(f["id"], f["pick"])) for f in before
    ]
    restarted = Engine(engine.root)
    assert shortlist.undo_last(restarted.db, "s", token) == {
        "restored": 2,
        "skipped": 0,
    }
    assert snapshot(restarted) == before


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE frames SET scene_id='two' WHERE id='a'",
        "UPDATE frames SET group_id=NULL WHERE id='b'",
        "UPDATE frames SET captured_at=NULL WHERE id='a'",
        "UPDATE frames SET captured_at='2026-01-01T01:10' WHERE id='a'",
        "UPDATE frames SET blur=1 WHERE id='a'",
        "UPDATE frames SET is_retouched_copy=1 WHERE id='b'",
        "UPDATE frames SET eyes='partial' WHERE id='a'",
        "UPDATE frames SET exposure_badge='underexposed' WHERE id='a'",
        "UPDATE frames SET cull_score=NULL WHERE id='b'",
        "UPDATE frames SET rating=5 WHERE id='b'",
        "UPDATE frames SET user_rating=2 WHERE id='b'",
        "UPDATE frames SET user_pick=1 WHERE id='b'",
        "UPDATE frames SET locked_manual=1 WHERE id='b'",
        "INSERT INTO overrides (shoot_id,frame_id) VALUES ('s','b')",
        "INSERT INTO shoot_covers VALUES ('s','b')",
        "INSERT INTO studio_light_kept(shoot_id,frame_id,stamp,receipt) VALUES ('s','b','t','r')",
        "story",
    ],
)
def test_insufficient_room_refuses_growth_or_rebuild(exchange, change):
    engine, send = exchange
    plan = send().json()
    if change == "story":
        (studio_story.storage(engine, "s") / "story.json").write_text(
            json.dumps({"selected": ["b"]})
        )
    else:
        engine.db.execute(change)
    before = snapshot(engine)
    assert send().status_code == 409
    assert (
        send(
            action="applyExchange", approval=plan["approval"], leaving=["b"]
        ).status_code
        == 409
    )
    assert snapshot(engine) == before and not engine.db.query(
        "SELECT * FROM shortlist_history"
    )


def test_no_partial_batch_or_half_undo(exchange, client):
    engine, send = exchange
    db = engine.db
    db.execute("UPDATE frames SET rating=5 WHERE id='d'")
    assert send(ids=["d", "c"]).status_code == 409
    db.execute("UPDATE frames SET locked_manual=0,pick=1 WHERE id='e'")
    args = {"ids": ["d", "c"]}
    plan = send(**args).json()
    assert plan["leaving"] == ["b", "e"] and plan["retained"] == ["a", "a"]
    apply = dict(
        **args,
        action="applyExchange",
        approval=plan["approval"],
        leaving=plan["leaving"],
    )
    assert send(**{**apply, "ids": ["c", "d"]}).status_code == 409
    job = engine.create_job("cull", "s")
    assert send(**apply).status_code == 409
    engine.cancel_job(job["id"])
    token = send(**apply).json()["undo"]

    def undo():
        return client.post(
            "/shoots/s/shortlist/undo", headers=AUTH, json={"token": token}
        )

    job = engine.create_job("cull", "s")
    assert undo().status_code == 409
    engine.cancel_job(job["id"])
    engine.set_flag("c", rating=4)
    before = snapshot(engine)
    assert undo().status_code == 409 and snapshot(engine) == before


def test_rollback_sql_failure_between_changes(exchange):
    import sqlite3

    engine, send = exchange
    plan = send().json()
    before = snapshot(engine)
    engine.db.execute(
        "CREATE TRIGGER fail BEFORE UPDATE OF pick ON frames WHEN new.id='b' BEGIN SELECT RAISE(ABORT, 'stop'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        send(action="applyExchange", approval=plan["approval"], leaving=plan["leaving"])
    assert snapshot(engine) == before and not engine.db.query(
        "SELECT * FROM shortlist_history"
    )


def test_veto_replaces_only_that_row_and_is_part_of_approval(exchange):
    engine, send = exchange
    db = engine.db
    db.execute("UPDATE frames SET rating=5 WHERE id='d'")
    db.execute("UPDATE frames SET locked_manual=0,pick=1 WHERE id='e'")
    db.execute("UPDATE frames SET cull_score=9,pick=1 WHERE id='f'")
    before = snapshot(engine)
    ids = ["d", "c"]
    first = send(ids=ids).json()
    assert first["leaving"] == ["b", "f"]
    for bad in (None, ["a"], ["e"], ["b", "b"], [None], "b", ["b", "e"]):
        assert send(ids=ids, preserve=bad).status_code == 409
    plan = send(ids=ids, preserve=["b"]).json()
    assert plan["leaving"] == ["e", "f"] and plan["preserve"] == ["b"]
    args = {
        "action": "applyExchange",
        "ids": ids,
        "leaving": ["e", "f"],
        "approval": plan["approval"],
    }
    assert send(**args).status_code == 409
    assert (
        send(**{**args, "approval": first["approval"]}, preserve=["b"]).status_code
        == 409
    )
    assert snapshot(engine) == before
    receipt = send(**args, preserve=["b"]).json()
    assert engine.get_frame("b")["pick"] == 1
    assert shortlist.undo_last(db, "s", receipt["undo"]) == {
        "restored": 4,
        "skipped": 0,
    }
    assert snapshot(engine) == before
