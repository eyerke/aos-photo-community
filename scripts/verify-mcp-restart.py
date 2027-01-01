"""Interrupt a disposable engine after a proposal or slider write and reconnect via stdio."""

import argparse
import hashlib
import json
import secrets
import select
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from xml.etree import ElementTree

from benchmark import (
    free_port,
    http_call,
    sample_raws,
    start_engine,
    stop_engine,
    wait_healthy,
    wait_job,
    working_set,
)


def start_packaged(resources, data, photos, port, token):
    """Exercise the actual frozen sidecar without inheriting a developer Python or user catalog."""
    exif = resources / "exiftool"
    if not (exif / "exiftool").is_file():
        raise FileNotFoundError("Expected the bundled ExifTool alongside the engine")
    env = dict(
        HOME=str(data.parent), PATH=f"{exif}:/usr/bin:/bin:/usr/sbin:/sbin",
        PERL5LIB=str(exif / "lib"), OMP_NUM_THREADS="1",
        AOS_FIXTURE_DIR=str(photos), AOS_DATA_DIR=str(data),
        AOS_ENGINE_PORT=str(port), AOS_ENGINE_TOKEN=token,
    )
    with (data / "sidecar.log").open("ab") as log:
        return subprocess.Popen(
            [str(resources / "engine/aos-engine")], env=env, cwd=data,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )


def check(w: Path, slider=False, resources=None):
    photos = w / "photos"
    data = w / "catalog"
    data.mkdir()
    working_set(len(sample_raws()), photos)

    def hashes():
        result = {}
        for p in photos.iterdir():
            with p.open("rb") as f:
                result[p.name] = hashlib.file_digest(f, "sha256").hexdigest()
        return result

    before = hashes()

    def call(path, body):
        status, result = http_call(port, "POST", path, token, body)
        assert status == 200, (status, str(result)[:140])
        return result

    def tool(name, args, error=False, *, image=False):
        packets = [
            {
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            },
            {"method": "notifications/initialized"},
            {
                "id": 2,
                "method": "tools/call",
                "params": {"name": name, "arguments": args},
            },
        ]
        raw = subprocess.check_output(
            [cfg["command"], *cfg["args"]],
            input="".join(json.dumps(dict(jsonrpc="2.0", **p)) + "\n" for p in packets),
            text=True,
            env={**cfg["env"], "HOME": str(w)},
            timeout=15,
        )
        result = json.loads(raw.splitlines()[-1])["result"]
        assert bool(result.get("isError")) == error, str(result)[:160]
        if image:
            jpeg, = [item["data"] for item in result["content"] if item["type"] == "image"]
            assert jpeg
            return jpeg
        return result.get("structuredContent")

    def get(path):
        status, result = http_call(port, "GET", path, token)
        assert status == 200, (path, status)
        return result

    def handoff_item():
        plan = call(f"/shoots/{sid}/write-plan", {})
        return next(item for item in plan["items"] if item["id"] == fid)

    def check_handoff():
        item = handoff_item()
        target = Path(item["staged"]).resolve()
        assert target.is_relative_to(data.resolve())
        assert item["edit_revision"] != prior_edit
        previous_bytes = target.read_bytes() if target.exists() else None

        def stage(edit):
            return call(f"/shoots/{sid}/write-xmp", {
                "beside": False, "frame_ids": [fid],
                "revisions": {fid: item["staged_revision"]}, "edit_revisions": {fid: edit},
            })

        stale = stage(prior_edit)
        assert not stale["files"] and [f["frame_id"] for f in stale["failures"]] == [fid]
        assert (target.read_bytes() if target.exists() else None) == previous_bytes
        current = stage(item["edit_revision"])
        assert not current["failures"] and current["files"] == [str(target)]
        key = "{http://ns.adobe.com/camera-raw-settings/1.0/}Exposure2012"
        assert [float(e.attrib[key]) for e in ElementTree.parse(target).iter() if key in e.attrib] == [.61]
        print("Stale review refused. Recovered +0.61 EV verified in one staged XMP.", flush=True)

    def recover_slider():
        from PIL import Image

        def web_pixels(label):
            job = call(f"/shoots/{sid}/export/delivery", {
                "frame_ids": [fid], "preset_ids": ["web"], "template": "{original}_" + label,
            })
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                report = get("/export/delivery/jobs/" + job["job_id"])
                if report["status"] in ("done", "error", "cancelled"):
                    break
                time.sleep(.2)
            assert report["status"] == "done", report["status"]
            output, = report["result"]["files"]
            assert Path(output).resolve().is_relative_to(data.resolve())
            with Image.open(output) as image:
                return image.size, hashlib.sha256(image.convert("RGB").tobytes()).digest()

        def saved():
            with sqlite3.connect(data / "app.db") as db:
                return db.execute(
                    "SELECT after_path,sliders_json FROM predictions WHERE frame_id=?", (fid,)
                ).fetchone()

        def grid():
            url = f"http://127.0.0.1:{port}/frames/{fid}/preview"
            req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
            with urllib.request.urlopen(req, timeout=30) as response:
                return response.read()

        path, recipe = saved()
        assert path is None
        assert next(s["value"] for s in json.loads(recipe) if s["name"] == "Exposure2012") == .61
        listing = tool("list_photos", {"selection": "shoot", "offset": 0, "limit": 1})
        args = {"photo": listing["photos"][0]["photo"], "view": "catalog"}
        preview = tool("photo_preview", args, image=True)
        proof = get(f"/shoots/{sid}/proof")["frames"][0]
        assert proof["id"] == fid and proof["rendered"]
        assert saved() == (None, recipe), "Read-only proofs published a derivative"
        delivered = web_pixels("interrupted")
        first = grid()
        path, current = saved()
        assert recipe == current and path and Path(path).read_bytes() == first
        assert first != previous and first == grid()
        assert preview == tool("photo_preview", args, image=True)
        assert proof == get(f"/shoots/{sid}/proof")["frames"][0]
        assert delivered == web_pixels("recovered")
        print("Recovered committed exposure. MCP, proof, grid and web export stable.",
              delivered[0], "decoded RGB SHA256", delivered[1].hex(), flush=True)

    def compare_clients():
        # Exercise one real long-lived bridge. A fresh process per tool would
        # miss an outdated client following a changed desktop connection.
        client = subprocess.Popen(
            [cfg["command"], *cfg["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, env={**cfg["env"], "HOME": str(w)},
        )

        def rpc(method, params, request_id=None):
            message = {"jsonrpc": "2.0", "method": method, "params": params}
            if request_id is not None:
                message["id"] = request_id
            client.stdin.write(json.dumps(message) + "\n")
            client.stdin.flush()
            if request_id is not None:
                if not select.select([client.stdout], [], [], 15)[0]:
                    raise TimeoutError("No response from the local bridge.")
                reply = json.loads(client.stdout.readline())
                assert reply["id"] == request_id
                return reply["result"]

        try:
            status, desktop = http_call(port, "GET", "/studio/desktop-tools", token)
            assert status == 200 and desktop["active"]
            rpc("initialize", {"protocolVersion": "2025-11-25"}, 1)
            rpc("notifications/initialized", {})
            for i, (name, args) in enumerate([
                ("shoot_summary", {}),
                ("list_photos", {"selection": "shoot", "offset": 0, "limit": 10}),
                ("lightroom_readiness", {"scope": "shoot"}),
            ], 2):
                params = {"name": name, "arguments": args}
                request = dict(desktop, **params, confirm=True)
                local = call("/studio/desktop-tools", request)
                external = rpc("tools/call", params, i)
                assert external["structuredContent"] == local, name
                print("desktop and MCP agree", name, local.get("total"), flush=True)
            call("/studio/agents", {"action": "disconnect"})
            assert rpc("tools/call", params, 5)["isError"]
            call("/studio/agents", {"action": "connect", "confirm": True, "shoot": sid, "details": True})
            assert http_call(port, "POST", "/studio/desktop-tools", token, request)[0] == 409
            assert rpc("tools/call", params, 6).get("isError"), "Old MCP client followed a new session"
            assert rpc("tools/call", {"name": "session_status", "arguments": {}}, 7).get("isError")
            assert tool("session_status", {})["remaining"] == 299
            print("revoked both old clients, fresh client connected", flush=True)
        finally:
            client.stdin.close()
            try:
                client.wait(timeout=5)
            except subprocess.TimeoutExpired:
                client.kill()
                client.wait()
            client.stdout.close()

    for stage in range(2):
        port = free_port()
        token = secrets.token_urlsafe(32)
        proc = (start_packaged(resources, data, photos, port, token) if resources
                else start_engine(Path(sys.executable), data, port, token))
        try:
            wait_healthy(port, proc, 80)
            if not stage:
                job = call(
                    "/shoots", {"path": str(photos), "name": "Isolated restart test",
                                **({"workflow": "edit"} if slider else {})}
                )
                imported = wait_job(port, token, job["job_id"], 100)["result"]
                sid = imported["shoot_id"]
                print("import", imported["imported"], "Adobe previews", imported.get("adobe_previews"),
                      "status", imported.get("adobe_status"), flush=True)
                if slider:
                    fid = get(f"/shoots/{sid}/frames")["frames"][0]["id"]
                    for amount, defer in ((-.5, False), (.61, True)):
                        result = call(f"/shoots/{sid}/overrides", {
                            "frame_id": fid, "slider": "Exposure2012", "value": amount,
                            "individual": True, "defer_preview": defer,
                        })
                        if not defer:
                            previous = Path(result["after_path"]).read_bytes()
                            prior_edit = handoff_item()["edit_revision"]
                        else:
                            assert result["after_path"] is None
                    proc.kill()
                    proc.wait(timeout=8)
                    continue
            config = call(
                "/studio/agents",
                {"action": "connect", "confirm": True, "shoot": sid, "details": True, "previews": slider},
            )
            cfg = config["config"]["mcpServers"]["studio-y-photo"]
            assert cfg["env"] == {"AOS_DATA_DIR": str(data.resolve())}
            if resources:
                assert Path(cfg["command"]).samefile(resources / "engine/aos-engine")
                assert cfg["args"] == ["--mcp"]
            assert not config["pending"]
            if slider:
                recover_slider()
                check_handoff()
                continue
            if not stage:
                compare_clients()
                plan = tool("prepare_shoot", {"scope": "shoot"})
                print(plan["counts"], flush=True)
                ticket = {"batch": plan["batches"][0]["batch"]}
                tool("propose_batch_first", ticket)
                assert tool("batch_status", ticket)["state"] == "waiting"
                proc.kill()
                proc.wait(timeout=8)
            else:
                receipt = tool("batch_status", ticket)
                print(receipt, flush=True)
                assert (
                    receipt["state"] == "interrupted"
                    and receipt["count"] == len(before)
                    and receipt["changed"] == receipt["missing"] == 0
                )
                tool("propose_batch_first", ticket, True)
                fresh = tool("prepare_shoot", {"scope": "shoot"})["batches"][0]["batch"]
                assert fresh != ticket["batch"]
                assert tool("propose_batch_first", {"batch": fresh})["queued"]
                assert tool("batch_status", {"batch": fresh})["state"] == "waiting"
                assert tool("batch_status", ticket)["state"] == "interrupted"
                with sqlite3.connect(data / "app.db") as db:
                    assert (
                        db.execute(
                            "select count(*) from predictions where shoot_id=?", (sid,)
                        ).fetchone()[0]
                        == 0
                    )
        finally:
            if proc.poll() is None:
                stop_engine(proc)
    assert before == hashes()
    print(len(before), "intact RAWs, no writes to shoot" + ("" if slider else ", replay refused"))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so the checks execute.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slider", action="store_true", help="Kill after a deferred slider commit instead")
    parser.add_argument("--resources", type=Path, help="Trusted Mac Contents/Resources with engine and exiftool")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="studio-restart-") as tmp:
        check(Path(tmp).resolve(), slider=args.slider,
              resources=args.resources.resolve(strict=True) if args.resources else None)
