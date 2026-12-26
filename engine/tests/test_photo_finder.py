import json

import pytest

AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture
def library(client):
    db = client.app.state.engine.db
    db.executemany("INSERT INTO shoots(id,name,path,status,created_at) VALUES (?,?,?,'edited',?)",
                   [("a", "Summer", "/a", "2025"), ("b", "Beyoncé", "/b", "2026")])
    db.executemany("""INSERT INTO frames(id,shoot_id,filename,path,sort_index,camera,lens,keywords,
                      captured_at,pick,rating,label) VALUES (?,?,?,'private',0,'Sony','85mm',?,
                      '2025-05-01T10:00:00',?,?,?)""",
                   [(f"f{i:03}", "a" if i else "b", "DSC_100%.ARW" if i < 2 else "same.jpg",
                     json.dumps(["Fiancé"]), [None, -1, 1][i % 3], i % 6, "Blue" if i else None)
                    for i in range(100)])
    return client, db


def query(client, **filters):
    res = client.post("/library/photos", json=filters, headers=AUTH)
    assert res.status_code == 200
    return res.json()


def test_scoped_search_and_literal_terms(library):
    client, _ = library
    result = query(client, text="beyonce\u0301 85MM Sony 2025-05 FIANCÉ")
    assert [r["id"] for r in result["items"]] == ["f000"]
    assert "path" not in result["items"][0]
    assert query(client, text="_100%")["total"] == 2
    assert query(client, text="' OR 1=1 --")["total"] == 0
    assert query(client, flag="picked", stars=5, label="Blue")["total"] == 16
    assert query(client, flag="unflagged")["total"] == 34
    assert query(client, flag="rejected")["total"] == 33


def test_stable_pages_and_live_updates(library):
    client, db = library
    pages = [query(client, offset=i) for i in [0, 48, 96]]
    assert [len(p["items"]) for p in pages] == [48, 48, 4]
    assert len({r["id"] for p in pages for r in p["items"]}) == 100
    assert query(client, offset=999)["offset"] == 96
    db.execute("UPDATE frames SET rating=5,pick=1 WHERE id='f000'")
    assert query(client, stars=5, flag="picked")["items"][0]["id"] == "f000"
    db.execute("INSERT INTO jobs(id,kind,shoot_id,status) VALUES ('j','import','b','running')")
    assert query(client)["total"] == 99
    db.execute("UPDATE jobs SET status='completed' WHERE id='j'")
    assert query(client)["total"] == 100
    db.execute("DELETE FROM shoots WHERE id='b'")
    assert query(client)["total"] == 99


def test_search_validation(client):
    assert client.post("/library/photos", json={}).status_code == 401
    for bad in [{"text":"x"*161}, {"stars":6}, {"offset":-1}, {"label":"unknown"}, {"flag":"keep"}]:
        assert client.post("/library/photos", headers=AUTH, json=bad).status_code == 422
