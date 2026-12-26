"""The installed workflow and the local fallback have separate outcomes."""
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest


@pytest.fixture
def tool():
    path = Path(__file__).resolve().parents[2] / "scripts" / "photo-status.py"
    spec = importlib.util.spec_from_file_location("status_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ARGS = ["--check-installed", "2edbd560-a4dc-4a9a-b8f0-7ad708b4a442"]
ROW = dict(status="done", task="export", percent=100, age_seconds=20)


@pytest.mark.parametrize("result,code", [
    (dict(task="export", status="done", percent=100, updated_at=980), 0),
    (dict(task="export", status="done", percent=100, updated_at=10), 2),
    (dict(task="export", status="done", percent=100, updated_at=1001), 2),
    (dict(task="export", status="done", percent=100, updated_at=True), 2),
    (ROW, 0), ({**ROW, "age_seconds": 19}, 0), ({**ROW, "age_seconds": 900}, 2),
    ({**ROW, "status": "interrupted"}, 2), ({**ROW, "percent": 99}, 2),
    ({**ROW, "task": "import"}, 2), ({**ROW, "path": "private"}, 2),
    ({**ROW, "age_seconds": True}, 2), ({"status": "private"}, 2),
    (None, 2), ("private" * 200, 2),
])
def test_installed_check(tool, monkeypatch, capsys, result, code):
    monkeypatch.setattr(tool, "read_status", lambda: ROW)
    monkeypatch.setattr(tool.time, "time", lambda: 1000)
    paths = []

    def installed(command, **options):
        assert command[:2] == ["/usr/bin/shortcuts", "run"]
        assert options["timeout"] == 5 and options["stdin"] == subprocess.DEVNULL
        path = command[-1]
        assert not path.exists()
        paths.append(path)
        path.write_text(json.dumps(result))

    monkeypatch.setattr(subprocess, "run", installed)
    assert tool.main(ARGS) == code
    out = capsys.readouterr()
    assert json.loads(out.out) == ROW
    assert "private" not in out.err
    assert bool(out.err) == bool(code)
    assert not paths[0].exists()


def test_native_timeout_returns_fresh_local_result_once(tool, monkeypatch, capsys):
    events = []

    def stalled(identifier, timeout):
        events.append(timeout)
        raise subprocess.TimeoutExpired("private", timeout)

    def local():
        events.append("local")
        return {**ROW, "status": "interrupted"}

    monkeypatch.setattr(tool, "installed", stalled)
    monkeypatch.setattr(tool, "read_status", local)
    assert tool.main(ARGS + ["--timeout", "2"]) == 2
    out = capsys.readouterr()
    assert json.loads(out.out)["status"] == "interrupted"
    assert "private" not in out.err and "timed out" in out.err
    assert events == [2, "local"]


def test_local_failure_never_reports_native_success(tool, monkeypatch, capsys):
    monkeypatch.setattr(tool, "installed", lambda *_: ROW)

    def stalled(command, **options):
        assert options["timeout"] == 3
        raise subprocess.TimeoutExpired(command, 3)

    monkeypatch.setattr(subprocess, "check_output", stalled)
    assert tool.main(ARGS) == 1
    assert json.loads(capsys.readouterr().out) == {"status": "unavailable"}


def test_default_does_not_launch_shortcuts(tool, monkeypatch):
    monkeypatch.setattr(tool, "installed", lambda *_: pytest.fail("Unexpected Shortcut"))
    monkeypatch.setattr(tool, "read_status", lambda: ROW)
    assert tool.main([]) == 0
