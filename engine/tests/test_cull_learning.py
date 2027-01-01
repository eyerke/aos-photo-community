from test_shortlist import AUTH, catalog  # noqa: F401
from aos_engine import cull_learning
from test_studio_culling_mcp import setup  # noqa: F401


def submit(client, sid, action, **params):
    return client.post(f"/shoots/{sid}/cull-learning", headers=AUTH, json=dict(action=action, **params))


def save(client, sid, name, tags=None):
    data = submit(client, sid, "inspect").json()
    body = dict(revision=data["revision"], name=name, tags=tags or {})
    preview = submit(client, sid, "preview", **body)
    assert preview.is_success, preview.text
    saved = submit(client, sid, "save", **body, token=preview.json()["token"], confirm=True)
    assert saved.is_success, saved.text
    return saved.json()


def test_reject_auto_stale_undo_isolation_and_reset(client, catalog):
    db = catalog.db
    data = submit(client, "s", "inspect").json()
    assert data["counts"] == dict(kept=0, rejected=0, rated=0)
    assert submit(client, "s", "preview", revision=data["revision"], name="One").status_code == 409
    catalog.set_flag("a", pick=1, locked=True)
    data = submit(client, "s", "inspect").json()
    body = dict(name="One", revision=data["revision"])
    preview = submit(client, "s", "preview", **body).json()
    assert preview["decisions"] == 1 and not preview["ready"]
    assert submit(client, "s", "save", **body, token=preview["token"]).status_code == 409
    assert submit(client, "s", "save", **body, confirm=True, token="wrong").status_code == 409
    assert submit(client, "s", "preview", **body, tags={"b":"motion"}).status_code == 409
    catalog.set_flag("c", pick=-1, locked=True)
    assert submit(client, "s", "save", **body, confirm=True, token=preview["token"]).status_code == 409
    assert not db.query("SELECT * FROM cull_preferences")
    first = save(client, "s", "One")
    assert not first["ready"] and first["version"] == 1
    assert submit(client, "s", "preview", revision=first["revision"], name="One").status_code == 409
    catalog.set_flag("d", rating=4, locked=True)
    second = save(client, "s", "One")
    assert second["version"] == 2 and second["shoots"] == 1
    restored = submit(client, "s", "undo", revision=second["revision"], name="One", confirm=True).json()
    assert restored["version"] == 1
    other = save(client, "s", "Two")
    assert other["profiles"] == ["One", "Two"] and other["version"] == 1
    switched = submit(client, "s", "switch", revision=other["revision"], name="One", confirm=True).json()
    assert switched["active"] == "One"
    result = submit(client, "s", "reset", revision=switched["revision"], name="One", confirm=True).json()
    assert result["profiles"] == ["Two"] and not result["active"]
    assert cull_learning.current(catalog) is None
    assert catalog.get_frame("d")["rating"] == 4


def test_two_shoots_rank_only_within_bursts(client, catalog):
    db = catalog.db
    for day in (1, 2, 3):
        sid = f"s{day}"
        db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES (?,'','','culled','')", (sid,))
        for n in range(10):
            for j in range(2):
                fid = f"{sid}-{n}-{j}"
                db.execute("""INSERT INTO frames
                  (id,shoot_id,filename,path,captured_at,camera,orientation,focal,aperture,iso,shutter,
                   group_id,scene_id,cull_score,eyes,pick)
                  VALUES (?,?,?,'',?,'Sony',?,55,2,400,'0.001',?,'scene',?,'open',0)""",
                  (fid, sid, fid, f"2026-06-0{day}T10:{n*2:02}:00", 8 if j else 1, f"g{n}", 4-.1*j))
                if day == 1:
                    catalog.set_flag(fid, pick=1 if j else -1, locked=True)
                elif day == 2:
                    catalog.set_flag(fid, rating=5 if j else 2, locked=True)
        if day < 3:
            result = save(client, sid, "Test")
            assert result["qualified"] == day and result["ready"] == (day == 2)
    def plan(personal):
        return catalog.select_top("s3", 10, exact=True, preview=True, spread=True, personal=personal)
    base, updated = plan(False), plan(True)
    assert updated["personal"]["changed"] == 1
    assert {x[:-1] for x in base["selected_ids"]} == {x[:-1] for x in updated["selected_ids"]}
    assert base["selected_ids"] == plan(False)["selected_ids"]
    assert not db.query("SELECT id FROM frames WHERE shoot_id='s3' AND pick<>0")
    db.execute("UPDATE frames SET captured_at=replace(captured_at,'06-03','06-01') WHERE shoot_id='s3'")
    catalog.set_flag("s3-0-0", pick=1, locked=True)
    data = submit(client, "s3", "inspect").json()
    assert submit(client, "s3", "preview", name="Test", revision=data["revision"]).status_code == 409


def test_manual_exception_mcp_privacy_and_review(setup, client):
    engine, manage, call, queue, flags = setup
    engine.set_flag("a", pick=1, locked=True)
    engine.db.execute("UPDATE frames SET blur=1 WHERE id IN ('a','c')")
    before = flags()
    save(client, "s", "Private Name", tags={"a":"motion"})
    manage("connect", confirm=True, details=True)
    result = call("preview_shortlist", method="personal", count=1, eyes="include")
    assert "Private Name" not in result.text and "motion" not in result.text
    plan = result.json()
    assert not plan["personal"]["ready"] and plan["personal"]["toReview"] == 1
    rows = call("shortlist_page", review=plan["review"], selection="personal_review", offset=0, limit=5)
    assert len(rows.json()["items"]) == 1
    assert flags() == before and not queue()


def test_burst_guard_prevents_crossing_even_with_high_preference():
    from aos_engine import personal_cull
    from test_personal_cull import samples
    profile = personal_cull.train([samples(1), samples(2)])
    frames = [dict(row, group_id=row["id"], scene_id="one", cull_score=5)
              for row in samples(3)]
    initial = [r["id"] for r in frames[1::2]]
    args = (profile, frames, frames, [], initial, set(), {r["id"]:"one" for r in frames})
    assert personal_cull.refine(*args)[0] != initial
    assert personal_cull.refine(*args, same_burst=True)[0] == initial


def test_no_learning_without_signed_in_local_access(client, catalog):
    assert client.post("/shoots/s/cull-learning", json={"action":"inspect"}).status_code in (401,403)
    assert submit(client, "missing", "inspect").status_code == 409
    assert submit(client, "s", "reset", confirm=True, name="").status_code == 409
    assert not catalog.db.query("SELECT * FROM cull_preferences")
