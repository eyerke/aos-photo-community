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


@pytest.mark.parametrize("result,expected", [
    ({"skipped": [{"filename": "private.jpg"}]}, "incomplete"),
    ({"low_space": True}, "incomplete"),
    ({"cancelled": True}, "cancelled"),
    ({"remaining": [["private", "print", None]], "low_space": True}, "unfinished"),
    ({"files": ["private.jpg"], "skipped": [], "remaining": []}, "done"),
    ({"files": ["private.jpg"], "gallery_error": "private path"}, "incomplete"),
    ({"files": ["private.jpg"], "file_count": 2}, "unknown"),
    ({"files": ["private.jpg"], "skipped": "private"}, "unknown"),
    ({"files": ["private.jpg"], "remaining": {}}, "unknown"),
    ({"files": ["private.jpg"], "cancelled": "false"}, "unknown"),
    ({"files": ["private.jpg"], "low_space": 0}, "unknown"),
    ({"files": [None]}, "unknown"),
    ({"files": []}, "unknown"),
    ({}, "unknown"),
    (None, "unknown"),
])
def test_shortcut_export_completion(client, result, expected):
    engine = client.app.state.engine
    jid = engine.create_job("export")["id"]
    engine.finish_job(jid, result)
    assert status(engine.root)["status"] == expected
    engine.update_job(jid, result_json="invalid private data")
    assert status(engine.root)["status"] == "unknown"


@pytest.mark.parametrize("changes,expected", [
    ({}, "done"),
    ({"count": 2}, "unknown"),
    ({"completed": 1, "total": 2}, "unfinished"),
    ({"completed": 2, "total": 2}, "unknown"),
    ({"completed": 2, "total": 1}, "unknown"),
    ({"completed": True, "total": 1}, "unknown"),
    ({"completed": 1}, "unknown"),
    ({"total": 2}, "unknown"),
    ({"completed": 0, "total": 0}, "unknown"),
    ({"gallery_error": {}}, "unknown"),
    ({"completed": 1, "total": 1, "files": ["private.jpg", "private.xmp"], "file_count": 2,
      "sizes": [5, 6], "identities": [[1, 2, 3], [1, 3, 3]]}, "done"),
    ({"files": ["private.jpg", "other.jpg"], "file_count": 2,
      "sizes": [5, 5], "identities": [[1, 2, 3], [1, 2, 4]]}, "unknown"),
    ({"file_count": None}, "unknown"),
    ({"file_count": True}, "unknown"),
    ({"sizes": []}, "unknown"),
    ({"sizes": [0]}, "unknown"),
    ({"sizes": [None]}, "unknown"),
    ({"identities": None}, "unknown"),
    ({"identities": ["private"]}, "unknown"),
    ({"identities": [[1, 2]]}, "unknown"),
    ({"identities": [[1, 2, False]]}, "unknown"),
    ({"identities": [[1, 2, 3], [1, 3, 4]], "sizes": [5, 6],
      "files": ["private.jpg", "private.jpg"], "file_count": 2}, "unknown"),
])
def test_shortcut_checks_delivery_receipt_shape(client, changes, expected):
    engine = client.app.state.engine
    jid = engine.create_job("export")["id"]
    receipt = dict(files=["private.jpg"], sizes=[5], identities=[[1, 2, 1798284602000000000]], file_count=1)
    engine.finish_job(jid, {**receipt, **changes})
    assert status(engine.root)["status"] == expected


def test_shortcut_package_returns_only_helper_output(client):
    import plistlib
    import runpy

    workflow = runpy.run_path(str(SCRIPT.with_name("build-status-shortcut.py")))["workflow"]()
    encoded = plistlib.dumps(workflow, fmt=plistlib.FMT_BINARY)
    action, = plistlib.loads(encoded)["WFWorkflowActions"]
    assert action["WFWorkflowActionIdentifier"] == "is.workflow.actions.runshellscript"
    params = action["WFWorkflowActionParameters"]
    assert params == {"Shell": "/bin/sh", "Script": SCRIPT.read_text()}
    root = client.app.state.engine.root
    output = subprocess.check_output([params["Shell"], "-c", params["Script"]],
                                     env={**os.environ, "AOS_DATA_DIR": str(root)})
    assert json.loads(output) == {"status": "no_jobs"}
