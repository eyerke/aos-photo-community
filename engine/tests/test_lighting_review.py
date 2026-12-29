"""A single exception should never apply a recipe to the whole burst."""
import json

import pytest
from fastapi.testclient import TestClient

from aos_engine.service import Engine
from aos_photo.server import create_app


@pytest.fixture
def review(data_root, monkeypatch):
    monkeypatch.setenv("AOS_ENGINE_TOKEN", "review-test")
    engine = Engine(data_root)
    engine.db.execute("INSERT INTO shoots (id,name,path,status,created_at) VALUES('s','s','/s','edited','2026')")
    for idx, fid in enumerate("abcd"):
        engine.db.execute("INSERT INTO frames(id,shoot_id,filename,path,group_id) VALUES(?,'s',?,?,?)",
                          (fid, fid, fid, "g" if fid != "d" else "other"))
        sliders = [
            dict(name=k, value=v, band_lo=-100, band_hi=7000, source="auto")
            for k, v in zip(["Exposure2012", "Temperature", "Tint", "Texture"], [idx, 4600+idx, 8+idx, -idx])
        ]
        engine.db.execute("INSERT INTO predictions(frame_id,shoot_id,sliders_json) VALUES(?,'s',?)",
                          (fid, json.dumps(sliders)))
    return engine


def test_match_is_scoped_and_exactly_reversible(review, monkeypatch):
    engine = review
    rendered = []
    monkeypatch.setattr(engine, "_rerender", lambda fid: rendered.append(fid) or True)
    original = {fid: engine.prediction(fid)["sliders"] for fid in "abcd"}
    report = engine.consistency("s")
    assert report["groups"][0]["frames"][1]["temperature"] == 4601
    result = engine.match_lighting_group("s", "g", "a", "b")
    assert result["applied"] == ["b"]
    assert rendered == ["b"]
    rows = engine.prediction("b")["sliders"]
    assert [r["value"] for r in rows] == [0, 4600, 8, -1]
    for fid in "acd":
        assert engine.prediction(fid)["sliders"] == original[fid]
    rows[3]["value"] = -18
    engine.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id='b'", (json.dumps(rows),))
    assert engine.undo_lighting_group("s")["restored"] == 1
    assert engine.prediction("b")["sliders"] == original["b"][:3] + [rows[3]]
    assert not engine.undo_lighting_group("s")["restored"]


def test_bad_target_cannot_fall_back_to_group(review, data_root, monkeypatch):
    client = TestClient(create_app(data_root))
    for reference, target in [("d", "a"), ("a", "a"), ("a", "d"), ("a", None), ("", "b"), (None, "b")]:
        response = client.post("/shoots/s/lighting-groups/g/match", headers={"Authorization": "Bearer review-test"},
                               json={"reference_id": reference, "target_id": target})
        assert response.status_code in (400, 404)
    monkeypatch.setattr(review, "_rerender", lambda _: False)
    before = review.prediction("b")
    with pytest.raises(RuntimeError, match="Reconnect"):
        review.match_lighting_group("s", "g", "a", "b")
    assert review.prediction("b") == before
    assert not review.undo_lighting_group("s")["restored"]


def test_newer_corrections_and_locks_survive(review, monkeypatch):
    monkeypatch.setattr(review, "_rerender", lambda _: True)
    review.match_lighting_group("s", "g", "a", "b")
    rows = review.prediction("b")["sliders"]
    rows[1]["locked"] = True
    review.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id='b'", (json.dumps(rows),))
    with pytest.raises(RuntimeError, match="newer"):
        review.undo_lighting_group("s")
    with pytest.raises(RuntimeError, match="Unlock"):
        review.match_lighting_group("s", "g", "a", "b")
    assert review.prediction("b")["sliders"] == rows
