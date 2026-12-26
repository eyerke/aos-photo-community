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


def review(client, ids):
    res = client.post("/shoots/a/keywords/review", headers=AUTH, json={"frame_ids": ids})
    assert res.status_code == 200, res.text
    return res.json()


def edit(client, ids, **changes):
    payload = {"frame_ids": ids, "revision": review(client, ids)["revision"], **changes}
    res = client.post("/shoots/a/keywords", headers=AUTH, json=payload)
    assert res.status_code == 200, res.text
    return res.json()


def test_personal_keywords_survive_recull_and_never_replace_machine_keywords(library):
    client, db = library
    ids = ["f001", "f002"]
    applied = edit(client, ids, add=["Family  formals", "O’Neil", "family formals"])
    assert applied["changed"] == 2 and applied["action"] == "Undo"
    assert query(client, text="O’Neil sony FIANCÉ")["total"] == 2
    db.execute("UPDATE frames SET keywords=NULL, rating=0")
    result = query(client, text="family FORMALS")
    assert result["total"] == 2
    assert result["items"][0]["personal_keywords"] == ["Family formals", "O’Neil"]
    assert "Family formals" in review(client, ["f003"])["suggestions"]
    assert db.query_one("SELECT keywords FROM frames WHERE id='f001'")["keywords"] is None
    db.execute("DELETE FROM frames WHERE id='f001'")
    assert not db.query("SELECT * FROM catalog_keywords WHERE frame_id='f001'")


def test_mixed_tags_restore_individual_values_and_stale_revisions_fail(library):
    client, _ = library
    ids = ["f001", "f002"]
    edit(client, [ids[0]], add=["Café", "bride"])
    edit(client, [ids[1]], add=["groom"])
    before = review(client, ids)
    assert all(k["count"] == 1 for k in before["keywords"])
    edit(client, ids, add=["CAFE\u0301"], remove=["BRIDE"])
    assert query(client, text="café")["total"] == 2
    assert query(client, text="groom")["total"] == 1
    assert not review(client, ["f001"])["action"]
    stale = client.post("/shoots/a/keywords", headers=AUTH, json={
        "frame_ids":ids, "revision":before["revision"], "remove":["groom"]})
    assert stale.status_code == 409
    assert edit(client, ids[::-1], reverse=True)["action"] == "Redo"
    assert review(client, ids)["keywords"] == before["keywords"]
    assert edit(client, ids, reverse=True)["action"] == "Undo"
    assert query(client, text="bride")["total"] == 0


def test_keywords_reject_foreign_or_duplicate_targets_and_invalid_words(library):
    client, db = library
    for path in ["/shoots/a/keywords", "/shoots/a/keywords/review"]:
        assert client.post(path, json={}).status_code == 401
    for ids in [["f001","f000"], ["f001","f001"], ["f001","missing"], []]:
        assert client.post("/shoots/a/keywords/review", headers=AUTH, json={"frame_ids":ids}).status_code in (409,422)
    ids = ["f001"]
    payload = {"frame_ids":ids, "revision":review(client, ids)["revision"]}
    for invalid in [{"add":["word"],"remove":["WORD"]}, {"add":["x"*81]}, {"add":[" "]}, {"add":["a,b"]}]:
        assert client.post("/shoots/a/keywords", headers=AUTH,json={**payload,**invalid}).status_code == 422
    assert not db.query("SELECT * FROM catalog_keywords")


def test_keyword_pages_keep_shoot_order_and_recompute_after_changes(library):
    client, db = library
    ids = [f"f{i:03}" for i in range(1, 100)]
    edit(client, ids, add=['First look', 'Bride "A"'])
    first = query(client, text='first look "A"')
    pages = [query(client, text="first look", offset=i) for i in (0,48,96)]
    assert first["total"] == 99 and first["items"] == pages[0]["items"]
    assert [r["id"] for page in pages for r in page["items"]] == ids
    edit(client, ids[:60], remove=["first look"])
    clipped = query(client, text="first look", offset=96)
    assert clipped["offset"] == 0 and clipped["total"] == 39
    assert [r["id"] for r in clipped["items"]] == ids[60:]
    assert not db.query("SELECT name FROM sqlite_master WHERE name='matches'")


def test_digit_prefilter_includes_all_fields_and_escaped_keywords(library):
    client, db = library
    db.execute("UPDATE shoots SET name='Event 7351' WHERE id='b'")
    for i, column in enumerate(("filename", "camera", "lens", "captured_at", "keywords"), 1):
        value = '["\\u0037351"]' if column == "keywords" else "7351"
        db.execute(f"UPDATE frames SET {column}=? WHERE id=?", (value, f"f{i:03}"))
    db.execute("INSERT INTO catalog_keywords(frame_id,words) VALUES (?,?)", ("f006", '["\\u0037351"]'))
    assert query(client, text="7351")["total"] == 7
    assert query(client, text="7351 85mm")["total"] == 6
    assert query(client, text="7351 00000")["total"] == 0
