from PIL import Image

AUTH = {"Authorization": "Bearer test-token"}


def test_preselected_folder_edits_every_photo_without_culling(client, tmp_path, monkeypatch):
    engine = client.app.state.engine
    folder = tmp_path / "preselected"
    folder.mkdir()
    for index in (1, 2):
        Image.new("RGB", (360, 240), (index * 50, 90, 117)).save(folder / f"{index}.jpg")
    originals = {f: f.read_bytes() for f in folder.iterdir()}
    monkeypatch.setattr(engine, "cull", lambda *args: (_ for _ in ()).throw(AssertionError("culled")))
    job = engine.create_job("import")
    result = engine.prepare_shoot(str(folder), "Preselected", job["id"], "ey", "edit_only")
    engine.finish_job(job["id"], result)
    sid = result["shoot_id"]
    path = f"/shoots/{sid}/workflow"
    assert client.get(path).status_code == 401
    assert client.post(path, json={"finished": True}).status_code == 401
    assert client.post(path, json={"finished": "false"}, headers=AUTH).status_code == 400
    assert client.get("/shoots/missing/workflow", headers=AUTH).status_code == 404
    assert client.post("/shoots/missing/workflow", json={"finished": True}, headers=AUTH).status_code == 404
    def summary():
        return next(s for s in engine.list_shoots() if s["id"] == sid)
    def details():
        return client.get(path, headers=AUTH).json()
    assert summary()["workflow"] == "edit_only"
    assert summary()["status"] == "edited"
    assert summary()["edited_count"] == 2
    assert summary()["pick_count"] == 0
    info = details()
    assert info["profile"]
    first, second = info["frames"]
    assert "path" not in first
    assert first["exposure"] is not None
    engine.db.execute("UPDATE frames SET eyes='closed',pick=1 WHERE id=?", (first["id"],))
    engine.db.execute("UPDATE frames SET pick=-1 WHERE id=?", (second["id"],))
    engine.db.execute("UPDATE predictions SET local_json=? WHERE frame_id=?", ('{"subject":0.2}',first["id"]))
    changed, = details()["frames"]
    assert changed["picked"] and summary()["pick_count"] == 1
    assert changed["key"] != first["key"] and "blink" in changed["reasons"][0]
    for finished in (True, False):
        assert client.post(path, headers=AUTH, json={"finished": finished}).json() == {"finished": finished}
        assert summary()["finished"] == finished and summary()["workflow"] == "edit_only"
        assert details()["frames"] == [changed]
    assert originals == {f: f.read_bytes() for f in folder.iterdir()}


def test_large_offline_shoot_keeps_counts_and_checks_inside_its_catalog(client, tmp_path):
    db = client.app.state.engine.db
    offline = str(tmp_path / "disconnected")
    with db.transaction() as conn:
        conn.executemany(
            """INSERT INTO shoots(id,name,path,status,frame_count,created_at)
               VALUES(?,?,?,'edited',?,datetime('now'))""",
            [("a", "Wedding", offline, 10000), ("b", "Portrait", offline, 1)],
        )
        conn.executemany(
            """INSERT INTO frames(id,shoot_id,filename,path,group_id,pick,sort_index)
               VALUES(?,?,?,?,?,?,?)""",
            ((str(i), "a" if i < 10000 else "b", f"{i}.ARW", f"{offline}/{i}.ARW",
              str(i // 5), int(i % 5 == 0), i) for i in range(10001)),
        )
        conn.execute("""INSERT INTO predictions(frame_id,shoot_id,sliders_json)
                        SELECT id,shoot_id,'[{"name":"Exposure2012","value":0.5}]' FROM frames""")
    summaries = {s["id"]: s for s in db.library_rows()}
    assert summaries["a"]["edited_count"] == 10000
    assert summaries["a"]["pick_count"] == 2000
    assert summaries["b"]["pick_count"] == 1
    assert "frames" not in summaries["a"]
    frames = client.get("/shoots/a/workflow", headers=AUTH).json()["frames"]
    assert len(frames) == 10000 and sum(f["picked"] for f in frames) == 2000
    assert frames[-1]["filename"] == "9999.ARW" and frames[-1]["exposure"] == 0.5
    assert not (tmp_path / "disconnected").exists()
