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


@pytest.mark.parametrize("status", ["edited", "written", "delivered"])
def test_undo_cull_preserves_develop_and_manual_work(client, catalog, status):
    db = catalog.db
    db.execute("UPDATE shoots SET status=?, consistency_score=.91 WHERE id='s'", (status,))
    db.execute("UPDATE frames SET group_id='g',scene_id='light',open_eye_alternate_id='a',patchable=1")
    db.execute("UPDATE frames SET rating=4,label='Red' WHERE id='b'")
    catalog.set_flag("a", rating=5, label="Blue")
    db.execute("""INSERT INTO predictions(frame_id,shoot_id,sliders_json,crop_json,after_path)
                  VALUES ('b','s','{"Exposure2012":0.7}','{"left":0.1}','proof.jpg')""")
    db.execute("INSERT INTO overrides(frame_id,shoot_id,slider,value) VALUES ('b','s','Exposure2012',0.7)")
    db.execute("INSERT INTO edit_curves VALUES ('b','[0,128,255]')")
    for name in ("review_history", "shortlist_history", "burst_history"):
        db.execute(f"INSERT INTO {name} VALUES ('s','old','[]')")
    tables = ["predictions", "overrides", "edit_curves", "shoots"]
    before = [db.query(f"SELECT * FROM {table}") for table in tables]
    response = client.post(BASE+"/undo-cull", headers=AUTH)
    assert response.status_code == 200 and response.json()["status"] == status
    assert before == [db.query(f"SELECT * FROM {table}") for table in tables]
    for name in ("review_history", "shortlist_history", "burst_history"):
        assert not db.query(f"SELECT * FROM {name}")
    assert db.query_one("SELECT pick,rating,label FROM frames WHERE id='a'") == dict(pick=1,rating=5,label="Blue")
    assert db.query_one("SELECT pick,rating,label FROM frames WHERE id='b'") == dict(pick=None,rating=None,label=None)
    assert not db.query("""SELECT id FROM frames WHERE cull_score IS NOT NULL OR group_id IS NOT NULL
                           OR open_eye_alternate_id IS NOT NULL OR patchable OR scene_id!='light'""")


def test_busy_shoot_cannot_be_reset(client, catalog):
    db = catalog.db
    db.execute("INSERT INTO jobs(id,shoot_id,kind,status) VALUES ('j','s','edit','running')")
    before = db.query("SELECT * FROM frames")
    assert client.post(BASE+"/undo", headers=AUTH).status_code == 409
    assert before == db.query("SELECT * FROM frames")
    db.execute("UPDATE jobs SET status='done' WHERE id='j'")
    assert client.post(BASE+"/undo", headers=AUTH).json()["status"] == "ingested"


def test_undo_cull_is_atomic_and_scoped_to_one_shoot(catalog):
    import sqlite3

    db = catalog.db
    db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES ('other','Other','/other','culled','')")
    db.execute("""INSERT INTO frames(id,shoot_id,filename,path,cull_score,pick)
                  VALUES ('other-frame','other','a','/other/a',8,1)""")
    histories = ("review_history", "shortlist_history", "burst_history")
    for table in histories:
        db.execute(f"INSERT INTO {table} VALUES ('s','first','[]'),('other','second','[]')")

    def snapshot(shoot):
        return [db.query("SELECT * FROM shoots WHERE id=?", (shoot,))] + [
            db.query(f"SELECT * FROM {table} WHERE shoot_id=? ORDER BY rowid", (shoot,))
            for table in ("frames", *histories)
        ]

    original, other = snapshot("s"), snapshot("other")
    db.execute("""CREATE TRIGGER fail_last_write BEFORE UPDATE OF status ON shoots
                  BEGIN SELECT RAISE(ABORT,'simulated write failure'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="simulated write failure"):
        catalog.undo_to_ingest("s")
    assert snapshot("s") == original
    assert snapshot("other") == other
    db.execute("DROP TRIGGER fail_last_write")
    assert catalog.undo_to_ingest("s")["status"] == "ingested"
    assert all(rows == [] for rows in snapshot("s")[2:])
    assert snapshot("other") == other


@pytest.mark.parametrize("exact", [True, False])
@pytest.mark.parametrize("score", [.12, .54])
def test_group_eye_warnings_cover_secondary_faces_and_protect_manual_picks(client, catalog, exact, score):
    catalog.db.executemany("INSERT INTO faces(shoot_id,frame_id,face_idx,eye_open,main) VALUES ('s','c',?,?,?)",
                           [(0,.95,1), (1,score,0), (2,None,0)])
    opts = dict(n=2, exact=exact, avoid_blinks=True, preview=True)
    def preview(**overrides):
        result = client.post(URL, headers=AUTH, json={**opts, **overrides})
        assert result.status_code == 200, result.text
        return result.json()
    assert set(preview()["selected_ids"]) == {"a", "d"}
    assert preview(pinned=["c"])["warning_ids"] == ["a", "c"]
    assert preview(n=4, avoid_blinks=False)["warning_ids"] == ["a", "b", "c"]
    # A changed face invalidates a pending plan even when a pin keeps the selection identical.
    original = preview(pinned=["c"])
    catalog.db.execute("UPDATE faces SET eye_open=.55 WHERE frame_id='c' AND face_idx=1")
    stale = client.post(URL, headers=AUTH, json=dict(opts, preview=False, pinned=["c"], revision=original["revision"]))
    assert stale.status_code == 400 and "Refresh the shortlist" in stale.text
    assert catalog.get_frame("c")["pick"] == -1
    assert preview(pinned=["c"])["warning_ids"] == ["a"]
    assert set(preview()["selected_ids"]) == {"a","c"}


@pytest.mark.parametrize("exact", [False, True])
def test_shortlist_scope_and_full_restart_snapshot(catalog, client, exact):
    from aos_engine.service import Engine
    from aos_engine.shortlist import undo_last

    db = catalog.db
    db.execute("UPDATE frames SET rating=3,label='Red' WHERE id='d'")
    db.execute("""INSERT INTO predictions(frame_id,shoot_id,sliders_json,crop_json,local_json)
                 VALUES ('b','s','[{"value":2}]','{"left":0.1}','{"skin":0.2}')""")
    db.execute("INSERT INTO edit_curves VALUES ('b','[0,128,255]')")
    tables = ("frames", "predictions", "edit_curves", "overrides", "faces", "style_favorites",
              "style_corrections", "blink_patches", "shoots")
    def snapshot(store):
        return {name: store.query(f"SELECT * FROM {name} ORDER BY rowid") for name in tables}

    before = snapshot(db)
    opts = dict(n=2, exact=exact, pinned=["d"], excluded=["b"])
    assert client.post(URL, headers=AUTH, json=opts).status_code == 400
    plan = client.post(URL, headers=AUTH, json={**opts,"preview":True}).json()
    assert snapshot(db) == before
    result = client.post(URL, headers=AUTH, json={**opts,"revision":plan["revision"]}).json()
    restarted = Engine(catalog.root).db
    assert result["selected_ids"] == plan["selected_ids"]
    assert undo_last(restarted,"s",result["undo"])["skipped"] == 0
    assert snapshot(Engine(catalog.root).db) == before


def test_exact_ceiling_is_not_the_number_of_possible_manual_overrides(catalog):
    db = catalog.db
    db.execute("UPDATE frames SET duplicate_of='b' WHERE id='c'")
    db.execute("UPDATE frames SET misfire=1 WHERE id='d'")
    args = {"exact": True, "preview": True}
    preview = catalog.select_top("s", 2, **args)
    assert set(preview["available_ids"]) == {"b","c","d"}
    assert preview["capacity"] == 2   # locked a and eligible b
    assert catalog.select_top("s", 1, avoid_blinks=True, **args)["capacity"] == 1
    assert catalog.select_top("s", 2, pinned=["c"], **args)["capacity"] == 3
    assert catalog.select_top("s", 1, excluded=["b"], **args)["capacity"] == 1
    with pytest.raises(RuntimeError, match="Only 2 photos"):
        catalog.select_top("s", 3, **args)
    assert catalog.select_top("s", 2, preview=True)["capacity"] is None
