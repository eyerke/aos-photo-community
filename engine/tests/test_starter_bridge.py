"""Real MCP subprocess, loopback engine, app approval, restart and XMP preflight."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn

from aos_engine import studio_mcp
from aos_photo.server import create_app


@contextmanager
def serve(root, monkeypatch):
    token = secrets.token_hex(24)
    monkeypatch.setenv("AOS_ENGINE_TOKEN", token)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        monkeypatch.setenv("AOS_ENGINE_PORT", str(port))
        app = create_app(root)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline
                time.sleep(0.02)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                trust_env=False,
                headers={"Authorization": f"Bearer {token}"},
                timeout=30,
            ) as client:
                yield client, app.state.engine
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def bridge(root, name, **arguments):
    messages = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
        {"method": "notifications/initialized"},
        {
            "id": 2,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {"scope": "shoot"}},
        },
    ]
    proc = subprocess.run(
        [sys.executable, "-I", studio_mcp.__file__],
        env={"AOS_DATA_DIR": str(root)},
        text=True,
        input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages),
        timeout=40,
        capture_output=True,
        check=True,
    )
    result = json.loads(proc.stdout.splitlines()[-1])["result"]
    assert not result.get("isError"), result
    return result["structuredContent"]


@pytest.mark.parametrize("count", [None, 1, 2])
def test_local_starter_mcp_through_restart(data_root, monkeypatch, count):
    expected = count or 2
    photos = data_root / "photos"
    photos.mkdir()
    for name in ("a7iii-dsc0009.ARW", "a7rii-12bit-compressed.ARW"):
        shutil.copyfile(Path(os.environ["AOS_FIXTURE_DIR"]) / name, photos / name)
    agents = "/studio/agents"
    with serve(data_root, monkeypatch) as (client, engine):
        ingest = engine.create_job("import")["id"]
        result = engine.import_folder(str(photos), "Test", ingest)
        engine.finish_job(ingest, result)
        sid = result["shoot_id"]
        connect = {
            "action": "connect",
            "shoot": sid,
            "confirm": True,
            "details": bool(count),
        }
        client.post(agents, json=connect).raise_for_status()
        if count:
            (batch,) = bridge(data_root, "prepare_shoot")["batches"]
            ticket = batch["batch"]
            assert batch["stage"] == "first"
            assert not bridge(data_root, "propose_batch_first", batch=ticket)["applied"]
        else:
            assert not bridge(data_root, "propose_starter")["applied"]
        (pending,) = client.get(agents).json()["pending"]
        review = (
            client.post(
                agents, json={"action": "review", "shoot": sid, "id": pending["id"]}
            )
            .raise_for_status()
            .json()
        )
        assert review["intent"] == "starter" and review["scope"] == (
            "group" if count else "shoot"
        )
        action = f"/studio/{sid}/action"
        params = {"kind": review["intent"], "scope": review["scope"]}
        if count:
            assert review["starterReceipt"] == ticket
            assert (
                bridge(data_root, "batch_status", batch=ticket)["completion"]
                == "unverified"
            )
            params.update(group=review["group"][:count], starterReceipt=ticket)
        preview = (
            client.post(action, json={**params, "action": "preview"})
            .raise_for_status()
            .json()
        )
        assert preview["eligible"] == expected
        assert all(engine.prediction(i) is None for i in preview["ids"])
        job = (
            client.post(
                action,
                json={
                    **params,
                    "action": "run",
                    "token": preview["token"],
                    "confirm": True,
                },
            )
            .raise_for_status()
            .json()["job_id"]
        )
        deadline = time.monotonic() + 90
        while True:
            status = client.get(f"/jobs/{job}").raise_for_status().json()
            if status["status"] != "running":
                break
            assert time.monotonic() < deadline
            time.sleep(0.1)
        assert status["status"] == "done" and status["result"]["frames"] == expected
        if count == 1:
            other = engine.create_job("edit", sid)["id"]
            unrelated = engine.edit(
                sid,
                "ey",
                None,
                other,
                frame_ids=review["group"][1:],
                unedited_only=True,
            )
            engine.finish_job(other, unrelated)
        client.post(agents, json={"action": "disconnect"}).raise_for_status()
    with serve(data_root, monkeypatch) as (client, engine):
        assert client.get(f"/jobs/{job}").json()["status"] == "done"
        client.post(agents, json=connect).raise_for_status()
        if count:
            receipt = bridge(data_root, "batch_status", batch=ticket)
            assert receipt["completion"] == ("partial" if count == 1 else "saved")
            assert (
                receipt["saved"] == count
                and receipt["count"] == receipt["changed"] == 2
            )
            assert not any(fid in json.dumps(receipt) for fid in review["group"])
        readiness = bridge(data_root, "lightroom_readiness")
        assert readiness["eligible"] == 2, readiness
        assert not list(photos.glob("*.xmp"))
        assert len(engine.write_xmp(sid, beside=False)["files"]) == 2
        assert not list(photos.glob("*.xmp"))
