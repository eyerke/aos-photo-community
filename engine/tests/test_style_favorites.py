import json

import pytest

from aos_engine.favorites import training_rows
from aos_engine.train import KEY_SLIDERS

TOKEN = {"Authorization": "Bearer test-token"}


def test_favorites_capture_independent_training_examples(client):
    engine = client.app.state.engine
    db = engine.db
    sliders = {key: 0 for key in KEY_SLIDERS}
    sliders.update(Temperature=5150, Exposure2012=0.65)
    rows = [{"name":k,"value":v} for k,v in sliders.items()]
    db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES ('shoot','sample','/sample','edited','now')")
    for i in range(9):
        db.execute("""INSERT INTO frames(id,shoot_id,filename,path,file_hash,features_json,preview_path,rating,pick)
                      VALUES (?,'shoot','image.ARW','/offline',?,?,'preview',5,-1)""",
                   (str(i), str(i % 8), json.dumps([0.5]*16)))
        db.execute("INSERT INTO predictions(frame_id,shoot_id,prediction_id,sliders_json) VALUES (?,'shoot','p',?)",
                   (str(i), json.dumps(rows)))

    def mark(i, **kwargs):
        return client.post(f"/frames/{i}/favorite", headers=TOKEN,
                           json=dict({"favorite":True,"prediction_id":"p","values":sliders}, **kwargs))

    assert mark(0, prediction_id="old").status_code == 409
    assert mark(0, values={}).status_code == 409
    for i in range(7):
        assert mark(i).json()["count"] == i+1
    with pytest.raises(RuntimeError, match="at least"):
        engine.train_personal_style("", favorites=True)
    token = mark(7).json()["token"]
    assert mark(7, favorite=False, token="old").status_code == 409
    assert mark(7, favorite=False, token=token).json()["count"] == 7
    assert mark(7).json()["count"] == 8
    assert mark(8).json()["count"] == 8
    listed = client.get("/personal-style/favorites", headers=TOKEN).json()
    assert len(listed["items"]) == 9 and not listed["more"]
    assert listed["items"][0]["id"] == "8"
    assert set(listed["items"][0]) == {"id","shoot_id","filename","shoot","token"}
    assert client.get("/personal-style/favorites?offset=9", headers=TOKEN).json()["items"] == []
    db.execute("UPDATE predictions SET sliders_json='[]'")
    assert all(r["sliders"]["Exposure2012"] == .65 for r in training_rows(db))
    assert db.query_one("SELECT rating,pick FROM frames WHERE id='7'") == {"rating":5,"pick":-1}
    trained = engine.train_personal_style("", favorites=True)
    assert trained["rows"] == 8
    assert engine.personal_style_status()["active"] == "shipped"
    assert engine._edit_brain(trained["version"]).predict_sliders([.5]*16, {})["Exposure2012"] == pytest.approx(.65, abs=.01)
    db.execute("DELETE FROM frames WHERE id='7'")
    assert engine.personal_style_status()["favorites"] == 7
