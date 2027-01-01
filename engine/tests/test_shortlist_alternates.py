import json
import sqlite3

import pytest
from test_shortlist import AUTH, BASE, catalog  # noqa: F401

URL = BASE + "/shortlist/alternatives"


@pytest.fixture
def prepared(catalog, tmp_path):  # noqa: F811
    db = catalog.db
    for i, fid in enumerate("abcdef"):
        src = tmp_path / (fid + ".jpg")
        src.write_bytes(fid.encode())
        db.execute(
            "UPDATE frames SET preview_path=?,group_id='one',rating=? WHERE id=?",
            (str(src), i, fid),
        )
    for fid, score in [("b", 0.4), ("c", 0.8)]:
        db.execute(
            "INSERT INTO faces(frame_id,shoot_id,person_key,bbox_json,eye_open,eye_sharp,main) VALUES (?,'s','linked','[0.2,0.2,0.3,0.3]',?,10,1)",
            (fid, score),
        )
    return db


def send(client, **body):
    return client.post(URL, headers=AUTH, json=body)


def decisions(db):
    return db.query(
        "SELECT id,pick,locked_manual,rating,user_pick,user_rating FROM frames ORDER BY id"
    )


def test_alternative_keeps_ratings_and_restores_prior_shortlist(client, prepared):
    db = prepared
    db.execute("INSERT INTO shortlist_history VALUES('s','previous','[]')")
    left = decisions(db)
    assert client.post(URL, json={"action": "preview"}).status_code == 401
    plan = send(client, action="preview").json()
    assert plan["flagged"] == 2 and set(plan["photos"]) == {"b", "c"}
    assert plan["pairs"][0]["options"][0]["reason"] == "eyes"
    assert len(plan["pairs"][0]["options"][0]["match"]) == 2
    assert "preview_path" not in json.dumps(plan)
    assert decisions(db) == left
    body = {"action": "apply", "revision": plan["revision"], "swaps": [["b", "c"]]}
    result = send(client, **body).json()
    assert result["flagged"] == 2 and result["swapped"] == 1
    assert decisions(db) == [
        {**row, "pick": -row["pick"]} if row["id"] in ("b", "c") else row
        for row in left
    ]
    assert send(client, **body).status_code == 409
    undo = client.post(
        BASE + "/shortlist/undo", headers=AUTH, json={"token": result["undo"]}
    )
    assert undo.json() == {"restored": 2, "skipped": 0}
    assert decisions(db) == left
    assert db.query_one("SELECT token FROM shortlist_history")["token"] == "previous"


@pytest.mark.parametrize(
    "mutation",
    [
        "UPDATE frames SET rating=1 WHERE id='c'",
        "UPDATE frames SET locked_manual=1 WHERE id='b'",
        "UPDATE frames SET group_id='two' WHERE id='b'",
        "UPDATE frames SET cull_score=NULL WHERE id='c'",
        "UPDATE frames SET user_pick=-1 WHERE id='c'",
        "UPDATE frames SET preview_path=NULL WHERE id='b'",
        "UPDATE frames SET misfire=1 WHERE id='c'",
        "UPDATE faces SET eye_open=NULL WHERE frame_id='c'",
        "UPDATE faces SET person_key='other' WHERE frame_id='c'",
    ],
)
def test_changes_invalidate_review(client, prepared, mutation):
    token = send(client, action="preview").json()["revision"]
    prepared.execute(mutation)
    before = decisions(prepared)
    result = send(client, action="apply", revision=token, swaps=[["b", "c"]])
    assert result.status_code == 409 and decisions(prepared) == before


def add_pair(db):
    db.execute("UPDATE frames SET pick=1,group_id='two',cull_score=6 WHERE id='d'")
    db.execute(
        "UPDATE frames SET pick=-1,group_id='two',locked_manual=0,cull_score=8 WHERE id='e'"
    )


def test_invalid_scope_and_swaps(client, prepared):
    add_pair(prepared)
    left = decisions(prepared)
    assert send(client, action="preview", frame="e").status_code == 409
    assert send(client, action="preview", frame="other").status_code == 409
    assert send(client, action="preview", scope="reception").status_code == 400
    plan = send(client, action="preview", frame="b").json()
    assert len(plan["pairs"]) == 1
    for changes in [
        [],
        ["b"],
        [["b", "c"], ["b", "c"]],
        [["a", "c"]],
        [["d", "e"]],
        [["b", "e"]],
        [["c", "b"]],
        [["b", "c"], ["d", "e"]],
    ]:
        assert send(
            client, action="apply", frame="b", revision=plan["revision"], swaps=changes
        ).status_code in (400, 409)
    assert (
        send(
            client, action="apply", revision=plan["revision"], swaps=[["b", "c"]]
        ).status_code
        == 409
    )
    assert decisions(prepared) == left


def test_undo_does_not_split_a_changed_pair(client, prepared):
    add_pair(prepared)
    plan = send(client, action="preview").json()
    result = send(
        client,
        action="apply",
        revision=plan["revision"],
        swaps=[["b", "c"], ["d", "e"]],
    ).json()
    prepared.execute("UPDATE frames SET locked_manual=1 WHERE id='b'")
    undo = client.post(
        BASE + "/shortlist/undo", headers=AUTH, json={"token": result["undo"]}
    )
    assert undo.json() == {"restored": 2, "skipped": 2}
    assert [r["pick"] for r in decisions(prepared)] == [1, -1, 1, 1, -1, None]


def test_interrupted_write_is_atomic(client, prepared):
    add_pair(prepared)
    original = decisions(prepared)
    plan = send(client, action="preview").json()
    prepared.execute(
        "CREATE TRIGGER fail BEFORE UPDATE OF pick ON frames WHEN new.id='e' BEGIN SELECT RAISE(ABORT,'interrupted'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        send(
            client,
            action="apply",
            revision=plan["revision"],
            swaps=[["b", "c"], ["d", "e"]],
        )
    assert decisions(prepared) == original
    assert not prepared.query_one("SELECT token FROM shortlist_history")


def several(db):
    db.execute("UPDATE frames SET pick=-1,cull_score=5 WHERE id in ('d','f')")


def apply_extras(client, **kwargs):
    token = send(client, action="preview").json()["revision"]
    return send(
        client,
        **dict(
            {
                "action": "apply",
                "revision": token,
                "swaps": [],
                "additions": [["b", "c"], ["b", "d"]],
                "flagged_after": 4,
            },
            **kwargs,
        ),
    )


def restore(client, token):
    return client.post(BASE + "/shortlist/undo", headers=AUTH, json={"token": token})


def test_can_keep_multiple_and_undo_after_reopening(client, prepared):
    from aos_engine.db import DB
    from aos_engine.shortlist import undo_last

    db = prepared
    several(db)
    db.execute("INSERT INTO shortlist_history VALUES('s','previous','[]')")
    before = decisions(db)
    result = apply_extras(client).json()
    assert result["flagged"] == 4 and result["swapped"] == 0 and result["added"] == 2
    assert decisions(db) == [
        dict(row, pick=1) if row["id"] in "cd" else row for row in before
    ]
    reopened = DB(db.path)
    assert undo_last(reopened, "s", result["undo"]) == {"restored": 2, "skipped": 0}
    assert decisions(db) == before
    assert db.query_one("SELECT token FROM shortlist_history")["token"] == "previous"
    assert restore(client, result["undo"]).status_code == 409


def test_one_swap_and_two_extras_restore_the_entire_decision(client, prepared):
    db = prepared
    several(db)
    before = decisions(db)
    result = apply_extras(client, swaps=[["b", "f"]]).json()
    assert result["flagged"] == 4 and result["swapped"] == 1 and result["added"] == 2
    assert [r["pick"] for r in decisions(db)] == [1, -1, 1, 1, -1, 1]
    assert restore(client, result["undo"]).json() == {"restored": 4, "skipped": 0}
    assert decisions(db) == before


@pytest.mark.parametrize(
    "body",
    [
        {"flagged_after": None},
        {"flagged_after": 4.0},
        {"flagged_after": True},
        {"flagged_after": 3},
        {"additions": [["b", "c"], ["b", "c"]]},
        {"swaps": [["b", "c"]]},
        {"swaps": [["b", "c"], ["b", "d"]], "additions": [], "flagged_after": 2},
        {"additions": [["a", "d"], ["b", "c"]]},
        {"additions": [["b", "e"], ["b", "c"]]},
        {"additions": [["b", "d"], ["d", "f"]]},
        {"additions": "all"},
        {"additions": [["b", ["d"]]]},
        {"additions": [["b", "b"]]},
        {"additions": [["b", "unknown"]]},
    ],
)
def test_no_implicit_expansion_or_ambiguous_target(client, prepared, body):
    db = prepared
    several(db)
    before = decisions(db)
    assert apply_extras(client, **body).status_code in (400, 409)
    assert decisions(db) == before
    assert not db.query_one("SELECT token FROM shortlist_history")


def test_additions_require_confirmed_count_and_current_revision(client, prepared):
    db = prepared
    several(db)
    token = send(client, action="preview").json()["revision"]
    body = {
        "action": "apply",
        "revision": token,
        "swaps": [],
        "additions": [["b", "c"]],
    }
    assert send(client, **body).status_code == 400
    db.execute("UPDATE frames SET locked_manual=1 WHERE id='d'")
    before = decisions(db)
    assert send(client, **body, flagged_after=3).status_code == 409
    assert decisions(db) == before


def test_single_frame_scope_cannot_reach_other_burst(client, prepared):
    db = prepared
    add_pair(db)
    token = send(client, action="preview", frame="b").json()["revision"]
    body = {
        "action": "apply",
        "revision": token,
        "frame": "b",
        "swaps": [],
        "flagged_after": 4,
    }
    assert send(client, **body, additions=[["d", "e"]]).status_code == 409
    assert send(client, **body, additions=[["b", "c"]]).status_code == 200
    assert send(client, **body, additions=[["b", "c"]]).status_code == 409


@pytest.mark.parametrize("later", ["b", "c", "f"])
def test_undo_preserves_whole_anchor_but_restores_other_anchors(
    client, prepared, later
):
    db = prepared
    several(db)
    add_pair(db)
    result = apply_extras(
        client, additions=[["b", "c"], ["b", "f"], ["d", "e"]], flagged_after=6
    ).json()
    db.execute("UPDATE frames SET user_pick=1 WHERE id=?", (later,))
    assert restore(client, result["undo"]).json() == {"restored": 1, "skipped": 2}
    assert [r["pick"] for r in decisions(db)] == [1, 1, 1, 1, -1, 1]


def test_undo_waits_for_processing_and_can_be_retried(client, prepared, catalog):  # noqa: F811
    several(prepared)
    result = apply_extras(client).json()
    before = decisions(prepared)
    job = catalog.create_job("cull", "s")
    assert restore(client, result["undo"]).status_code == 409
    assert send(client, action="preview").status_code == 409
    assert decisions(prepared) == before
    catalog.finish_job(job["id"], {})
    assert restore(client, result["undo"]).json() == {"restored": 2, "skipped": 0}


def test_interrupted_extra_rolls_back_replacement_and_undo_receipt(client, prepared):
    several(prepared)
    before = decisions(prepared)
    prepared.execute("INSERT INTO shortlist_history VALUES('s','previous','[]')")
    prepared.execute(
        "CREATE TRIGGER stop BEFORE UPDATE OF pick ON frames WHEN new.id='d' BEGIN SELECT RAISE(ABORT,'interrupted'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        apply_extras(client, swaps=[["b", "f"]])
    assert decisions(prepared) == before
    assert (
        prepared.query_one("SELECT token FROM shortlist_history")["token"] == "previous"
    )


@pytest.mark.parametrize("intent", ["both", "replace"])
def test_named_pair_resolves_the_entire_shoot_and_binds_intent(
    client, prepared, intent
):
    db = prepared
    several(db)
    db.execute("UPDATE frames SET filename='IMG_0376.ARW' WHERE id='b'")
    db.execute("UPDATE frames SET filename='IMG_0377.ARW' WHERE id='d'")
    names = ["img_0376.arw", "IMG_0377"]
    adding = intent == "both"
    named = {"intent": intent, "names": names[::-1] if adding else names}
    plan = send(client, action="preview", named=named).json()
    assert list(plan["photos"]) == ["b", "d"]
    assert [r["id"] for r in plan["pairs"][0]["options"]] == ["d"]
    assert send(client, action="preview", frame="c", named=named).status_code == 400
    body = {
        "action": "apply",
        "revision": plan["revision"],
        "named": named,
        "swaps": [] if adding else [["b", "d"]],
        "additions": [["b", "d"]] if adding else [],
        "flagged_after": 2 + adding,
    }
    before = decisions(db)
    assert (
        send(
            client,
            **{
                **body,
                "swaps": [["b", "d"]] if adding else [],
                "additions": [] if adding else [["b", "d"]],
                "flagged_after": 3 - adding,
            },
        ).status_code
        == 400
    )
    assert (
        send(
            client, **{**body, "named": {"intent": intent, "names": ["b", "c"]}}
        ).status_code
        == 400
    )
    assert (
        send(
            client,
            **{
                **body,
                "swaps": [["b", "c"]] if not adding else [],
                "additions": [["b", "c"]] if adding else [],
            },
        ).status_code
        == 409
    )
    assert decisions(db) == before
    receipt = send(client, **body).json()
    assert receipt["added"] == int(adding)
    assert receipt["swapped"] == int(not adding)
    assert restore(client, receipt["undo"]).status_code == 200
    assert decisions(db) == before


def test_named_ambiguous_missing_changed_or_locked_is_never_guessed(client, prepared):
    db = prepared
    db.execute("UPDATE frames SET filename='D01_222.JPG' WHERE id='e'")
    db.execute("UPDATE frames SET filename='d01_222.ARW' WHERE id='c'")
    names = {"intent": "both", "names": ["b", "d01_222.ARW"]}
    plan = send(client, action="preview", named=names).json()
    assert plan["pairs"][0]["id"] == "b"
    db.execute("UPDATE frames SET filename='D01_222.ARW' WHERE id='e'")
    before = decisions(db)
    assert (
        send(
            client,
            action="apply",
            revision=plan["revision"],
            named=names,
            swaps=[],
            additions=[["b", "c"]],
            flagged_after=3,
        ).status_code
        == 400
    )
    for bad in [
        None,
        {},
        {"intent": "delete", "names": ["b", "c"]},
        {**names, "scope": "all"},
    ]:
        assert send(client, action="preview", named=bad).status_code == 400
    for bad in [
        ["b", "D01_222"],
        ["b", "D01_222.ARW"],
        ["b", "b"],
        ["b", "a"],
        ["b", "x"],
        ["b", 7],
        ["b", "../raw/c"],
        ["b"],
    ]:
        assert (
            send(client, action="preview", named={**names, "names": bad}).status_code
            == 400
        )
    assert decisions(db) == before
    db.execute("UPDATE frames SET filename='other.ARW' WHERE id='e'")
    db.execute("UPDATE frames SET locked_manual=1 WHERE id='c'")
    assert send(client, action="preview", named=names).status_code == 400
    assert not db.query_one("SELECT token FROM shortlist_history")


def add_subject(
    db, frame, key="partner", eye=0.82, main=1, box="[0.61,0.23,0.21,0.35]"
):
    db.execute(
        "INSERT INTO faces(frame_id,shoot_id,person_key,bbox_json,eye_open,eye_sharp,main) VALUES (?,'s',?,?,?,10,?)",
        (frame, key, box, eye, main),
    )


def test_missing_partner_blocks_apparent_eye_upgrade(client, prepared):
    add_subject(prepared, "b")
    before = decisions(prepared)
    option = send(client, action="preview").json()["pairs"][0]["options"][0]
    assert option["reason"] == "check"
    assert option["comparison"] == {
        "status": "unmatched",
        "current": 2,
        "alternative": 1,
        "matched": 1,
    }
    assert option["tracks"][1]["boxes"] == [[0.61, 0.23, 0.21, 0.35], None]
    assert decisions(prepared) == before


@pytest.mark.parametrize(
    "eye,status",
    [(0.4, "warning"), (None, "uncertain"), (1.1, "uncertain"), (0.82, "complete")],
)
def test_group_requires_every_main_alternative_eye_and_tracks_in_source_order(
    client, prepared, eye, status
):
    add_subject(prepared, "b")
    add_subject(prepared, "c", eye=eye, box="[0.56,0.26,0.24,0.37]")
    # Detections arrive in a different order in the next frame.
    prepared.execute(
        "UPDATE faces SET id=1234 WHERE frame_id='c' AND person_key='linked'"
    )
    option = send(client, action="preview").json()["pairs"][0]["options"][0]
    assert option["comparison"] == {
        "status": status,
        "current": 2,
        "alternative": 2,
        "matched": 2,
    }
    assert option["reason"] == ("eyes" if status == "complete" else "check")
    first, second = option["tracks"]
    assert first["eyes"] == ["partial", "open"] and first["boxes"] == option["match"]
    assert second["boxes"] == [[0.61, 0.23, 0.21, 0.35], [0.56, 0.26, 0.24, 0.37]]
    assert "partner" not in json.dumps(option)


@pytest.mark.parametrize(
    "box",
    [
        "null",
        "{}",
        "[true,0,1,1]",
        "[0,0,-1,1]",
        "[0.95,0,0.25,1]",
        "[NaN,0,1,1]",
        "oops",
    ],
)
def test_invalid_box_never_links_faces(client, prepared, box):
    prepared.execute("UPDATE faces SET bbox_json=? WHERE frame_id='c'", (box,))
    plan = send(client, action="preview").json()
    option = plan["pairs"][0]["options"][0]
    assert not option["match"] and not plan["photos"]["c"]["faces"]
    assert option["reason"] == "check"
    assert option["tracks"][0]["boxes"][1] is None


@pytest.mark.parametrize("main", [0, 1])
def test_reused_track_id_not_linked_even_on_a_background_face(client, prepared, main):
    add_subject(prepared, "c", "linked", main=main)
    option = send(client, action="preview").json()["pairs"][0]["options"][0]
    assert option["reason"] == "check"
    assert option["comparison"]["matched"] == 0
    assert len(option["tracks"]) == 3
    assert all(t["boxes"].count(None) == 1 for t in option["tracks"])


def test_new_or_untracked_face_does_not_become_an_eye_recommendation(client, prepared):
    add_subject(prepared, "c", None)
    option = send(client, action="preview").json()["pairs"][0]["options"][0]
    assert option["reason"] == "check"
    assert option["tracks"][1]["boxes"][0] is None
    assert option["comparison"] == {
        "status": "unmatched",
        "current": 1,
        "alternative": 2,
        "matched": 1,
    }


@pytest.mark.parametrize(
    "source,sharp,cue",
    [(None, 10, "uncertain"), (0.8, 16, "detail"), (0.8, 15, "burst")],
)
def test_detail_or_uncertainty_cannot_override_missing_partner(
    client, prepared, source, sharp, cue
):
    prepared.execute("UPDATE faces SET eye_open=? WHERE frame_id='b'", (source,))
    prepared.execute("UPDATE faces SET eye_sharp=? WHERE frame_id='c'", (sharp,))
    assert (
        send(client, action="preview").json()["pairs"][0]["options"][0]["reason"] == cue
    )
    add_subject(prepared, "b")
    assert (
        send(client, action="preview").json()["pairs"][0]["options"][0]["reason"]
        == "check"
    )


def test_no_faces_still_allows_whole_capture_comparison(client, prepared):
    prepared.execute("DELETE FROM faces")
    option = send(client, action="preview").json()["pairs"][0]["options"][0]
    assert option["comparison"]["status"] == "none"
    assert option["reason"] == "burst" and not option["tracks"]
