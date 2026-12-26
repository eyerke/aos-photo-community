import json
import os



def test_file_receipt_lifecycle(client, monkeypatch):
    engine = client.app.state.engine
    target = engine.root / "Automation" / "Status.json"
    def read():
        return json.loads(target.read_text())
    assert read() == {"status": "no_jobs"}
    jid = engine.create_job("export")["id"]
    assert read()["status"] == "running"
    engine.finish_job(jid, {"files": ["private.jpg"], "completed": 1, "total": 2})
    assert read()["status"] == "unfinished"
    engine.finish_job(jid, {"files": ["private.jpg"], "completed": 1, "total": 1})
    row = read()
    assert row == dict(task="export", status="done", percent=100, updated_at=row["updated_at"])
    assert type(row["updated_at"]) is int
    assert target.stat().st_mode & 0o077 == 0
    engine.finish_job(jid, {"files": ["private.jpg", "private.jpg"]})
    assert read()["status"] == "unknown"
    engine.update_job(jid, status="cancelled", step="recovered", message="private")
    assert read()["status"] == "interrupted"
    prior = read()
    def full(*args):
        raise OSError("disk full")
    monkeypatch.setattr(os,"replace",full)
    engine.fail_job(jid, "private")
    assert engine.get_job(jid)["status"] == "error"
    assert read() == prior
    assert list(target.parent.iterdir()) == [target]


def test_automation_does_not_follow_folder_link(client, tmp_path):
    engine = client.app.state.engine
    external = tmp_path / "unrelated"
    external.mkdir()
    folder = engine.root / "Automation"
    (folder / "Status.json").unlink()
    folder.rmdir()
    folder.symlink_to(external, target_is_directory=True)
    engine.create_job("cull")
    assert not list(external.iterdir())
