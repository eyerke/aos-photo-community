import pytest
from aos_engine import rename
from aos_engine.raw_decode import file_hash
from aos_engine.service import Engine


def test_rename_undo_recovery(tmp_path, monkeypatch):
    e = Engine(tmp_path/"data")
    e.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES('s','Test',?,'edited','now')",(str(tmp_path),))
    for stem in ("A","B"):
        raw = tmp_path/(stem+".ARW")
        raw.write_bytes(stem.encode())
        raw.with_suffix(".xmp").write_text("original")
        e.db.execute("INSERT INTO frames(id,shoot_id,filename,path,file_hash) VALUES(?,'s',?,?,?)",
                     (stem,raw.name,str(raw),file_hash(raw)))
    def call(action,**args):
        return rename.rename_batch(e,"s",dict(action=action,prefix="Job",start=5,ids=["A","B"],**args))
    plan = call("preview")
    assert plan["sidecars"] == 2
    confirmed = dict(confirm=True,token=plan["token"])
    conflict = tmp_path/"Job-0005.XMP"
    conflict.write_text("keep")
    with pytest.raises(ValueError):
        call("apply",**confirmed)
    assert conflict.read_text()=="keep"
    conflict.unlink()
    move = rename._move
    def fail(src,dst):
        if dst.name=="Job-0006.ARW":
            raise OSError("volume unavailable")
        move(src,dst)
    monkeypatch.setattr(rename,"_move",fail)
    with pytest.raises(OSError):
        call("apply",**confirmed)
    assert (tmp_path/"A.ARW").read_bytes()==b"A"
    def crash(src,dst):
        move(src,dst)
        raise KeyboardInterrupt
    monkeypatch.setattr(rename,"_move",crash)
    with pytest.raises(KeyboardInterrupt):
        call("apply",**confirmed)
    monkeypatch.setattr(rename,"_move",move)
    assert call("status")["state"]=="pending"
    call("recover",**confirmed)
    assert (tmp_path/"A.ARW").exists()
    call("apply",**confirmed)
    assert (tmp_path/"Job-0005.xmp").read_text()=="original"
    assert e.get_frame("A")["filename"]=="Job-0005.ARW"
    call("undo",**confirmed)
    assert e.get_frame("A")["filename"]=="A.ARW"
    assert (tmp_path/"B.xmp").read_text()=="original"
