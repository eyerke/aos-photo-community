"""Library covers are choices, never changes to the underlying cull."""
from fastapi.testclient import TestClient

from aos_engine.service import Engine
from aos_photo.server import create_app


def test_automatic_covers_and_manual_override(data_root, monkeypatch):
    monkeypatch.setenv("AOS_ENGINE_TOKEN", "cover-test")
    engine = Engine(data_root)
    engine.db.executemany("INSERT INTO shoots (id,name,path,status,created_at) VALUES(?,?,?,'edited','2026')",
                          [(s, s, "/"+s) for s in ("one", "two", "empty")])
    def add(fid, group, scene, stars=5, pick=1, shoot="one", digest=None):
        engine.db.execute("""INSERT INTO frames(id,shoot_id,filename,path,group_id,scene_id,pick,rating,preview_path,file_hash)
            VALUES(?,?,?,?,?,?,?,?,?,?)""", (fid,shoot,fid,fid,group,scene,pick,stars,"preview",digest))
    add("a","ceremony-1","church",digest="lead")
    add("b","ceremony-1","church")
    add("c","ceremony-2","church")
    add("d","arrival","park",digest="lead")
    add("e","cake","reception",4)
    add("f","portrait","park",3)
    add("g","toast","hotel",5,-1)
    add("other",None,None,shoot="two")
    for i in range(80):
        add(f"same{i}","ceremony-1","church",1)
    add("zz","last","goodbye",0,0)
    client=TestClient(create_app(data_root))
    headers={"Authorization":"Bearer cover-test"}
    def library():
        return {r["id"]:r for r in client.get("/shoots",headers=headers).json()["shoots"]}
    rows=library()
    assert rows["one"]["covers"] == ["a","e","f"]
    assert rows["two"]["covers"] == ["other"]
    assert rows["empty"]["cover_id"] is None
    url="/shoots/one/cover"
    def choose(fid):
        return client.post(url,json={"frame_id":fid},headers=headers)
    assert client.post(url,json={"frame_id":"zz"}).status_code in (401,403)
    assert choose("zz").status_code==200
    assert choose("other").status_code==404
    assert client.post(url,json={},headers=headers).status_code==400
    assert library()["one"]["covers"]==["zz","a","e"]
    assert choose("b").status_code==200
    assert library()["one"]["covers"]==["b","d","e"]
    assert choose(None).status_code==200
    assert library()["one"]["cover_id"]=="a"
    assert engine.db.query_one("SELECT pick,rating FROM frames WHERE id='zz'")=={"pick":0,"rating":0}
