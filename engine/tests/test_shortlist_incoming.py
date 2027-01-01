"""A receipt identifies additions, never the active photo or the whole shortlist."""

import json

import pytest
from test_shortlist import catalog  # noqa: F401
from test_studio_assistant import AUTH, gallery  # noqa: F401

from aos_engine import shortlist_incoming, studio_edits
from aos_engine.shortlist import undo_last
from aos_photo.studio_actions import Actions

READ = "/studio/a/shortlist-additions"
ADJUST = "/studio/a/adjust"


def store(engine, record, token="first"):
    engine.db.execute(
        "INSERT OR REPLACE INTO shortlist_history VALUES ('a',?,?)",
        (token, json.dumps(record)),
    )


def test_real_cull_return_and_undo(client, catalog):  # noqa: F811
    url = "/studio/s/shortlist-additions"
    assert client.post(url, headers=AUTH, json={}).status_code == 409
    result = catalog.select_top("s", 3, exact=True, avoid_blinks=True)
    receipt = {"token": result["undo"]}
    assert client.post(url, json=receipt).status_code in (401, 403)
    first = client.post(url, headers=AUTH, json=receipt).json()
    assert first["ids"] == ["c", "d"]
    assert receipt["token"] not in json.dumps(first)
    assert client.post(url, headers=AUTH, json={}).json() == first
    undo_last(catalog.db, "s", receipt["token"])
    assert client.post(url, headers=AUTH, json=receipt).status_code == 409


@pytest.mark.parametrize(
    "snapshot",
    [
        [["0", -1, 1], ["1", 0, 1], ["4", 1, -1]],
        {"exchange": [["1", 0, 1], ["0", -1, 1], ["4", 1, -1]]},
        {
            "pairs": [["4", "1"]],
            "additions": [["2", "0"]],
            "previous": ["older", '[["3",0,1]]'],
        },
    ],
)
def test_resolve_and_guard_changes(client, gallery, snapshot):  # noqa: F811
    store(gallery, snapshot)
    for body in ({"token": "other"}, {"token": None}, {"ids": ["2"]}):
        assert client.post(READ, headers=AUTH, json=body).status_code == 409
    original = shortlist_incoming.recent(gallery, "a", {"token": "first"})
    assert original["ids"] == ["0", "1"]
    assert (
        client.post("/studio/b/shortlist-additions", headers=AUTH, json={}).status_code
        == 409
    )
    gallery.db.execute("UPDATE frames SET pick=0 WHERE id='1'")
    assert client.post(READ, headers=AUTH, json={}).status_code == 409


def test_large_cohort_not_truncated_to_sample(client, gallery):  # noqa: F811
    ids = [str(i) for i in range(100, 823)]
    gallery.db.executemany(
        "INSERT INTO frames (id,shoot_id,filename,path,pick,sort_index) VALUES (?,'a',?,'',1,?)",
        [(i, i, int(i)) for i in ids],
    )
    store(gallery, [[i, 0, 1] for i in reversed(ids)])
    assert client.post(READ, headers=AUTH, json={}).json()["ids"] == ids
    for row in (
        [["2", 1, -1]],
        [["1", 0, 1]] * 2,
        {"unexpected": True},
        [["4", 0, 1]],
        [[str(i), 0, 1] for i in range(1001)],
    ):
        store(gallery, row)
        assert client.post(READ, headers=AUTH, json={}).status_code == 409


def receipt(engine):
    store(engine, [["0", -1, 1], ["1", -1, 1]])
    source = shortlist_incoming.recent(engine, "a", {})["sourceScope"]
    return {"scope": "group", "sourceScope": source, "group": ["0", "1"]}


@pytest.mark.parametrize("drift", ["same_ids_new_receipt", "before_write", "none"])
def test_scoped_adjustment_atomic(client, gallery, monkeypatch, drift):  # noqa: F811
    args = receipt(gallery)
    monkeypatch.setattr(gallery, "adjustment_proof", lambda *args: b"proof")

    def values():
        return [gallery.prediction(str(i))["sliders"][0]["value"] for i in range(5)]

    def post(**body):
        return client.post(ADJUST, headers=AUTH, json=body)

    before = values()
    preview = dict(**args, frame="0", action="preview", changes={"Exposure2012": 0.2})
    assert post(**{**preview, "group": ["0", "2"]}).status_code == 409
    proof = post(**preview).json()
    assert proof["frames"] == ["0", "1"]
    assert values() == before
    if drift == "same_ids_new_receipt":
        store(gallery, [["0", -1, 1], ["1", -1, 1]], token="new")
    if drift == "before_write":
        write = studio_edits.Changes._write

        def race(self, *args, **kwargs):
            gallery.db.execute("UPDATE frames SET pick=0 WHERE id='1'")
            return write(self, *args, **kwargs)

        monkeypatch.setattr(studio_edits.Changes, "_write", race)
    answer = post(action="apply", token=proof["token"], confirm=True)
    if drift == "none":
        assert answer.status_code == 200
        assert values() == [0.2, 0.3, *before[2:]]
        undo_last(gallery.db, "a", "first")
        assert (
            post(action="undo", token=proof["token"], confirm=True).status_code == 200
        )
        assert values() == before
        assert gallery.get_frame("0")["pick"] == -1
    else:
        assert answer.status_code == 409
        assert values() == before


def test_starter_rechecks_after_approval(gallery, monkeypatch):  # noqa: F811
    args = receipt(gallery)
    gallery.db.execute("DELETE FROM predictions WHERE frame_id='1'")
    tasks = []
    actions = Actions(gallery, lambda kind, sid, job: tasks.append(job))
    monkeypatch.setattr(
        gallery, "edit", lambda *a, **kw: pytest.fail("stale starter ran")
    )
    body = dict(**args, kind="starter")
    preview = actions.request("a", dict(**body, action="preview"))
    assert preview["ids"] == ["1"] and preview["edited"] == 1
    actions.request(
        "a", dict(**body, action="run", confirm=True, token=preview["token"])
    )
    gallery.db.execute("DELETE FROM shortlist_history")
    with pytest.raises(ValueError, match="flags changed"):
        tasks[0]("job")
    assert not actions.active
