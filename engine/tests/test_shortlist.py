import pytest

AUTH = {"Authorization": "Bearer test-token"}
BASE = "/shoots/s"
URL = BASE + "/select-top"


@pytest.fixture
def catalog(client, monkeypatch):
    monkeypatch.setattr("aos_engine.service.resolve_embedding", lambda *args, **kwargs: {})
    engine = client.app.state.engine
    engine.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES ('s','','','culled','')")
    engine.db.executemany("""INSERT INTO frames
        (id,shoot_id,filename,path,cull_score,pick,locked_manual,eyes)
        VALUES (?,'s',?,'',?,?,?,?)""", [
        ("a","a",1,1,1,"closed"), ("b","b",10,1,0,"partial"), ("c","c",8,-1,0,"open"),
        ("d","d",6,0,0,"cant_tell"), ("e","e",11,-1,1,"open"), ("f","f",None,None,0,None)])
    return engine


@pytest.mark.parametrize("exact", [True, False])
def test_preview_eye_filter_undo_and_manual_protection(client, catalog, exact):
    from aos_engine.service import Engine
    from aos_engine.shortlist import undo_last
    def picks():
        return [f["pick"] for f in catalog.list_frames("s")]
    body = dict(n=3, exact=exact, avoid_blinks=True)
    plan = client.post(URL, headers=AUTH, json=dict(body, preview=True)).json()
    assert set(plan["selected_ids"]) == {"a", "c", "d"}
    assert plan["warning_ids"] == plan["locked_ids"] == ["a"]
    assert plan["removed_ids"] == ["b"] and plan["added_ids"] == ["c","d"]
    assert picks() == [1,1,-1,0,-1,None]
    result = client.post(URL, headers=AUTH, json=dict(body, revision=plan["revision"])).json()
    assert picks() == [1,-1,1,1,-1,None]
    assert client.get(BASE+"/frames?review=true", headers=AUTH).json()["shortlist_undo"] == result["undo"]
    catalog.set_flag("c", rating=5)
    assert undo_last(Engine(catalog.root).db, "s", result["undo"]) == {"restored":2, "skipped":1}
    assert picks() == [1,1,1,0,-1,None]
    assert catalog.get_frame("c")["rating"] == 5
    assert client.post(BASE+"/shortlist/undo", headers=AUTH, json={"token": result["undo"]}).status_code == 409


def test_stale_plan_and_late_manual_decision(catalog, monkeypatch):
    import aos_engine.shortlist as shortlist
    plan = catalog.select_top("s", 2, exact=True, preview=True)
    catalog.set_flag("c", pick=1)
    with pytest.raises(RuntimeError, match="changed"):
        catalog.select_top("s", 2, exact=True, revision=plan["revision"])
    save = shortlist.publish
    def concurrent(*args):
        catalog.set_flag("b", pick=1)
        return save(*args)
    monkeypatch.setattr(shortlist,"publish",concurrent)
    with pytest.raises(RuntimeError, match="changed"):
        catalog.select_top("s", 2, exact=True)
    assert catalog.get_frame("b")["user_pick"] == 1
    assert catalog.get_frame("d")["pick"] == 0


def test_undo_expires_on_replacement_and_reset(catalog, client):
    old = catalog.select_top("s", 1, exact=True)["undo"]
    current = catalog.select_top("s", 2, exact=True)["undo"]
    assert client.post(BASE+"/shortlist/undo", headers=AUTH, json={"token":old}).status_code == 409
    catalog.undo_to_ingest("s")
    assert client.post(BASE+"/shortlist/undo", headers=AUTH, json={"token":current}).status_code == 409
    assert catalog.get_frame("b")["pick"] is None


def test_bad_preview_cannot_write(catalog, client):
    for body in ({"preview":"true"}, {"n":1.5}, {"avoid_blinks":1}, {"revision":None}):
        assert client.post(URL, headers=AUTH, json=body).status_code == 400
    assert catalog.get_frame("d")["pick"] == 0


@pytest.mark.parametrize("exact", [True, False])
def test_one_time_overrides_count_toward_target_without_locking(client, catalog, exact):
    opts = dict(n=3, exact=exact, pinned=["b"], excluded=["c"], avoid_blinks=True)
    plan = client.post(URL, headers=AUTH, json=dict(opts,preview=True)).json()
    assert set(plan["selected_ids"]) == {"a","b","d"}
    assert set(plan["available_ids"]) == {"b","c","d"}
    assert client.post(URL, headers=AUTH, json=dict(opts, revision=plan["revision"], pinned=["c"])).status_code == 400
    result = client.post(URL, headers=AUTH, json=dict(opts,revision=plan["revision"])).json()
    assert result["undo"]
    assert catalog.get_frame("b")["locked_manual"] == 0
    assert catalog.get_frame("d")["user_pick"] is None
    assert set(catalog.select_top("s", 3, exact=exact, preview=True)["selected_ids"]) == {"a","b","c"}
    for changes in [dict(pinned=["e"]),dict(excluded=["a"]),dict(pinned=["f"]),dict(n=1),
                    dict(excluded=["other"]),dict(pinned="b"),dict(pinned=[{}])]:
        assert client.post(URL,headers=AUTH,json=dict(opts,**changes)).status_code == 400
