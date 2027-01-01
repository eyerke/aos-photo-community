"""Review is scoped to both the XMP destination and the Studio recipe."""
import json
from pathlib import Path

import pytest

TOKEN = {"Authorization": "Bearer test-token"}


@pytest.fixture
def shoot(client, tmp_path):
    engine = client.app.state.engine
    engine.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES('s','s',?,'edited','2026')",
                      (str(tmp_path),))
    for fid in "ab":
        raw = tmp_path / (fid + ".ARW")
        raw.write_bytes(b"raw")
        engine.db.execute("INSERT INTO frames(id,shoot_id,filename,path) VALUES(?,'s',?,?)",
                          (fid, raw.name, str(raw)))
        engine.db.execute("INSERT INTO predictions(frame_id,shoot_id,prediction_id,sliders_json) VALUES(?,'s',?,?)",
                          (fid, fid, json.dumps([dict(name="Exposure2012", value=.1)])))
    return engine


def request(client, beside=True, ids="ab"):
    rows = client.post("/shoots/s/write-plan", headers=TOKEN).json()["items"]
    key = "revision" if beside else "staged_revision"
    return dict(frame_ids=list(ids), beside=beside,
                revisions={i["id"]: i[key] for i in rows if i["id"] in ids},
                edit_revisions={i["id"]: i["edit_revision"] for i in rows if i["id"] in ids})


@pytest.mark.parametrize("beside", [True, False])
def test_stale_recipe_blocks_only_changed_photo(client, shoot, tmp_path, beside):
    body = request(client, beside)
    shoot.db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id='a'",
                     (json.dumps([dict(name="Exposure2012", value=.9)]),))
    shoot.db.execute("UPDATE predictions SET after_path='new-preview' WHERE frame_id='b'")
    fresh = request(client, beside, "a")
    assert body["revisions"]["a"] == fresh["revisions"]["a"]
    result = client.post("/shoots/s/write-xmp", headers=TOKEN, json=body).json()
    assert [i["frame_id"] for i in result["failures"]] == ["a"]
    path, = map(Path, result["files"])
    assert path.stem == "b" and not path.with_name("a.xmp").exists()
    assert (path.parent == tmp_path) == beside
    retry = client.post("/shoots/s/write-xmp", headers=TOKEN, json=fresh).json()
    assert retry["files_updated"] == 1
    assert 'Exposure2012="+0.90"' in Path(retry["files"][0]).read_text()
    assert (tmp_path / "a.ARW").read_bytes() == b"raw"


@pytest.mark.parametrize("change", [
    "UPDATE frames SET rating=4 WHERE id='a'",
    "UPDATE predictions SET crop_json='{}' WHERE frame_id='a'",
    "UPDATE predictions SET local_json='{}' WHERE frame_id='a'",
    "INSERT INTO edit_curves VALUES('a','{}')",
])
def test_catalog_guard_and_last_moment_edit_check(client, shoot, tmp_path, change):
    old = tmp_path / "a.xmp"
    body = request(client, ids="a")
    body["frame_ids"] = {"a"}
    result = shoot.write_xmp("s", **body, catalog_guard=lambda: shoot.db.execute(change))
    assert result["files_updated"] == 0
    assert "Studio edits changed" in result["failures"][0]["error"]
    assert not old.exists() and not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("bad", [{}, {"b": "extra"}, {"a": ""}, ["a"]])
def test_invalid_scope_cannot_write(client, shoot, tmp_path, bad):
    body = request(client, ids="a")
    body["edit_revisions"] = bad
    assert client.post("/shoots/s/write-xmp", headers=TOKEN, json=body).status_code == 400
    assert not list(tmp_path.glob("*.xmp"))


def test_inaccessible_curves_disable_only_affected_target(client, shoot):
    (shoot.root / "curves" / "a.json").mkdir(parents=True)
    rows = client.post("/shoots/s/write-plan", headers=TOKEN).json()["items"]
    assert [row["id"] for row in rows if row["edit_revision"] and row["staged_revision"]] == ["b"]


def test_assistant_finish_rechecks_after_approval(client, shoot, tmp_path, monkeypatch):
    from aos_photo.studio_actions import Actions

    actions = Actions(shoot, lambda kind, sid, work: work("test-job"))
    args = dict(kind="finish", scope="shoot")
    approval = actions.request("s", dict(args, action="preview"))
    assert approval["eligible"] == 2

    def later_edit(*args, **kwargs):
        shoot.db.execute("UPDATE frames SET rating=5 WHERE id='b'")

    monkeypatch.setattr(shoot, "update_job", later_edit)
    result = actions.request("s", dict(args, action="run", confirm=True, token=approval["token"]))
    assert result == {"written": 1, "failed": 1, "expected": 2}
    assert (tmp_path / "a.xmp").exists() and not (tmp_path / "b.xmp").exists()
