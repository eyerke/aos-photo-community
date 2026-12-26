import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Mac Shortcuts helper")
SCRIPT = Path(__file__).resolve().parents[2] / "scripts/shortcut-status.sh"


def status(folder):
    output = subprocess.check_output(["/bin/sh", SCRIPT], env={**os.environ, "AOS_DATA_DIR":str(folder)})
    assert b"private" not in output
    return json.loads(output)


def test_shortcut_never_creates_a_library(tmp_path):
    assert status(tmp_path) == {"status":"no_library"}
    assert not list(tmp_path.iterdir())


def test_shortcut_keeps_filenames_private_and_reports_incomplete_work(client):
    engine = client.app.state.engine
    assert status(engine.root) == {"status":"no_jobs"}
    jid = engine.create_job("export")["id"]
    engine.update_job(jid, progress=.524, message="private.jpg")
    result = status(engine.root)
    assert result["task"] == "export" and result["percent"] == 52 and result["status"] == "running"
    engine.finish_job(jid, {"remaining":[["private", "print", None]]})
    assert status(engine.root)["status"] == "unfinished"
    engine.update_job(jid, step="recovered", status="cancelled")
    assert status(engine.root)["status"] == "interrupted"
    assert engine.get_job(jid)["status"] == "cancelled"
    engine.create_job("private")
    assert status(engine.root)["status"] == "interrupted"
