from datetime import datetime, timedelta
import json

import pytest

from aos_engine.clock_sync import suggest_offset
from aos_engine.embeddings import DINO_DIM


def group(body, offsets, spacing=60, backend="onnx"):
    for i, offset in enumerate(offsets):
        vector = [0.0] * DINO_DIM
        vector[i] = 1.0
        stamp = datetime(2026, 1, 1) + timedelta(seconds=i * spacing + offset)
        yield {"id": body + str(i), "captured_at": stamp.isoformat(),
               "embedding_json": json.dumps({"dinov2": vector, "dinov2_backend": backend,
                                              "pixels_available": True})}


def test_clock_proposal_ignores_outlier_and_handles_midnight():
    a = list(group("A", [0]*4))
    b = list(group("B", [-91, -90, -89, 400]))
    result = suggest_offset(a, reversed(b))
    assert result["offset_seconds"] == 90
    assert [p["other"] for p in result["pairs"]] == ["B0", "B1", "B2"]
    assert suggest_offset(b, a)["offset_seconds"] == -90


@pytest.mark.parametrize("issue", ["fixture", "burst", "drift", "mixed", "repeat", "overlap", "missing"])
def test_uncertain_clocks_abstain(issue):
    spacing = 1 if issue == "burst" else 60
    a = list(group("A", [0]*3, spacing))
    b = list(group("B", [1, 10, 20] if issue == "drift" else [15]*3, spacing,
                   "fixture" if issue == "fixture" else "onnx"))
    if issue == "mixed":
        b[0]["captured_at"] += "+00:00"
    if issue == "repeat":
        b[1]["embedding_json"] = b[0]["embedding_json"]
    if issue == "overlap":
        b[1]["id"] = a[1]["id"]
    if issue == "missing":
        b[1]["embedding_json"] = None
    assert suggest_offset(a, b) is None


def test_camera_sync_catalog_roundtrip(tmp_path):
    from aos_engine.db import DB
    from aos_engine.clock_sync import inspect_clocks, change_clock
    db = DB(tmp_path / "test.db")
    db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES('s','Test','/tmp','edited','now')")
    for body, drift in [('A', 0), ('B', 73)]:
        for i, frame in enumerate(group(body, [drift]*3)):
            db.execute("INSERT INTO frames(id,shoot_id,filename,path,camera,body_key,captured_at,sort_index,embedding_json) "
                       "VALUES(?,'s',?,'/tmp','Same model',?,?,?,?)",
                       (frame['id'], frame['id'], body, frame['captured_at'], i+10, frame['embedding_json']))
    report = inspect_clocks(db, "s")
    assert report["proposal"] == -73
    assert len(report["cameras"]) == 2
    action = dict(report, seconds=report["proposal"])
    change_clock(db, "s", action)
    with pytest.raises(ValueError, match="timeline changed"):
        change_clock(db, "s", action)
    assert [r['id'] for r in db.query("SELECT id FROM frames ORDER BY sort_index")] == ["A0","B0","A1","B1","A2","B2"]
    again = inspect_clocks(db, "s")
    assert again["proposal"] == 0 and again["undo"]
    change_clock(db, "s", dict(again, undo=True))
    assert inspect_clocks(db, "s") == report
    with pytest.raises(ValueError):
        change_clock(db, "s", dict(action, seconds=86401))


def test_eight_hour_drift_applies_to_whole_timeline_and_undo(tmp_path):
    from aos_engine.db import DB
    from aos_engine.clock_sync import inspect_clocks, change_clock
    db = DB(tmp_path / "long.db")
    db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES('s','Test','/tmp','edited','now')")
    for body, offsets in [('A',[0]*25),('B',[30+i/3 for i in range(25)])]:
        for i, frame in enumerate(group(body, offsets, spacing=1200)):
            db.execute("INSERT INTO frames(id,shoot_id,filename,path,camera,captured_at,sort_index,embedding_json) "
                       "VALUES(?,'s',?,'/tmp',?,?,?,?)",
                       (frame['id'], frame['id'], body, frame['captured_at'], i, frame['embedding_json']))
    report=inspect_clocks(db,"s")
    assert report["proposal"]==-30 and report["end"]==-38 and report["matches"]==25
    assert report["pairs"][-1]["other"]=="B24"
    change_clock(db,"s",dict(report,seconds=-30))
    stamps={r["id"]:r["captured_at"] for r in db.query("SELECT * FROM frames")}
    for i in range(25):
        assert stamps["A"+str(i)]==stamps["B"+str(i)]
    change_clock(db,"s",dict(inspect_clocks(db,"s"),undo=True))
    assert inspect_clocks(db,"s")==report
    assert suggest_offset(group("A",[0]*25,1200), group("B",[30]*12+[50]*13,1200)) is None


def test_review_keeps_identical_camera_models_separate_without_serials(tmp_path):
    from aos_engine.service import Engine
    engine = Engine(tmp_path)
    engine.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES('s','Review','/tmp','edited','now')")
    for i, body in enumerate(["a", "b", "a", None]):
        engine.db.execute("INSERT INTO frames(id,shoot_id,filename,path,camera,body_key,sort_index) "
                          "VALUES(?,'s',?,'/tmp','Same model',?,?)", (str(i), str(i), body, i))
    rows = engine.review_frames("s")
    assert [r["camera_group"] for r in rows] == [0, 1, 0, 2]
    assert all("body_key" not in r for r in rows)
