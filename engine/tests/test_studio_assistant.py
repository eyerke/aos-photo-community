"""Offline checks for the review-only assistant, MCP, workflows and the Look Library."""

import json
import socket
import time
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from aos_engine import look_library as looks
from aos_engine import studio_mcp
from aos_engine import studio_planner as planner
from aos_engine import studio_story as story
from aos_photo import backup
from aos_photo import studio_workflow as flow

AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture
def gallery(client, data_root):
    e = client.app.state.engine
    e.db.execute(
        "INSERT INTO shoots(id,name,path,status,created_at) VALUES('a','Private','/private','ready','now')"
    )
    for i in range(5):
        file = data_root / f"{i}.jpg"
        Image.new("RGB", (420, 330), (i * 42, 100, 70)).save(file)
        e.db.execute(
            """INSERT INTO frames(id,shoot_id,filename,path,preview_path,captured_at,pick,scene_id,sort_index)
                     VALUES (?,'a',?,?,?, ?,?,'s',?)""",
            (str(i), file.name, str(file), str(file), str(i), -1 if i == 4 else 1, i),
        )
        sliders = [
            {
                "name": "Exposure2012",
                "value": i / 10,
                "band_lo": -1,
                "band_hi": 1,
                "locked": i == 3,
            }
        ]
        e.db.execute(
            "INSERT INTO predictions(frame_id,shoot_id,sliders_json,after_path) VALUES (?,?,?,?)",
            (str(i), "a", json.dumps(sliders), str(file)),
        )
    return e


def test_story_proofs_are_scoped_to_the_saved_edition(client, gallery, data_root):
    e = gallery
    story.curate(e, "a", 2, 0)
    paths = {str(i): data_root / f"{i}.jpg" for i in range(4)}
    with pytest.raises(ValueError):
        story.bind_proofs(e, "a", 1, "Proof", {"0": paths["0"]})
    story.bind_proofs(e, "a", 1, "Proof", paths)
    state = client.get("/studio/a/story", headers=AUTH).json()
    assert state["edition"] == "Proof" and state["version"] == 2
    first, other = state["frames"]
    key = first["proof"]
    url = f"/studio/a/story/{first['id']}/proof/{key}"

    def detail(**fields):
        body = {"action": "open", "frame": first["id"], "storyProof": key}
        return client.post("/studio/a/detail", headers=AUTH, json={**body, **fields})

    saved = detail().json()
    assert saved["source"] == "Saved story proof" and not saved["editable"]
    assert detail(token="x").status_code == 409
    assert detail(storyProof=other["proof"]).status_code == 409
    assert (
        detail(
            frame=first["alternates"][0]["id"],
            storyProof=first["alternates"][0]["proof"],
        ).status_code
        == 409
    )
    area = {"left": 0, "top": 0, "right": 1, "bottom": 1}
    measured = detail(action="measure", area=area, version=saved["version"]).json()
    assert measured["meter"] == saved["meter"]
    assert (
        detail(
            action="compare", version=saved["version"], area=area, end="high"
        ).status_code
        == 409
    )
    hist = "/studio/a/inspect/" + first["id"] + "?storyProof="
    assert (
        client.get(hist + key, headers=AUTH).json()["bright"]
        == saved["meter"]["RGB"][1]
    )
    assert client.get(hist + other["proof"], headers=AUTH).status_code == 409
    assert client.get(url).status_code == 401
    assert client.get(url, headers=AUTH).content == paths[first["id"]].read_bytes()
    for invalid in (url.replace("/a/", "/b/"), url.replace(key, other["proof"])):
        assert client.get(invalid, headers=AUTH).status_code == 409
    with pytest.raises(ValueError):
        story.bind_proofs(e, "a", 1, "Stale", paths)
    (story.storage(e, "a") / f"proof-{key}.jpg").write_bytes(b"tampered")
    assert client.get(url, headers=AUTH).status_code == 409
    assert detail().status_code == 409


def test_story_needs_independent_context_for_ceremony():
    frame = {
        "tags": [
            "outdoor",
            "grass",
            "people",
            "celebration",
            "ceremony",
            "wedding",
            "bride",
        ],
        "faces": 2,
        "area": 0.004,
    }
    assert story.chapter(frame) == "Moments"
    assert story.chapter(frame, diversity=True) == "Wedding"
    assert story.chapter(dict(frame, tags=["bride", "wedding", "altar"])) == "Ceremony"


def test_story_reversible_and_interrupted(client, gallery):
    e = gallery
    assert client.get("/studio/a/story").status_code == 401
    before = e.list_frames("a")

    def cancel(i, n):
        if i == n:
            raise ValueError("cancelled")

    with pytest.raises(ValueError, match="cancelled"):
        story.curate(e, "a", 2, 0, cancel)
    assert story.read(e, "a")["version"] == 0
    result = story.curate(e, "a", 2, 0)
    assert result["seen"] == 5 and result["eligible"] == 4
    first, second = result["frames"]
    assert not first["swapped"] and not second["swapped"]
    assert first["time"] < second["time"] and "4" not in [first["id"], second["id"]]
    with pytest.raises(ValueError):
        story.revise(e, "a", 0, first["id"], "outside")
    with pytest.raises(ValueError):
        story.revise(e, "a", 1, first["id"], second["id"])
    swapped = story.revise(e, "a", 1, first["id"], first["alternates"][0]["id"])
    assert swapped["feedback"] == 1
    assert [f["id"] for f in swapped["frames"] if f["swapped"]] == [
        first["alternates"][0]["id"]
    ]
    assert story.revise(e, "a", 2, "undo", None)["frames"] == result["frames"]
    assert e.list_frames("a") == before


def test_scoped_delta_is_atomic_and_undo_survives(client, gallery, monkeypatch):
    e = gallery
    monkeypatch.setattr(e, "adjustment_proof", lambda *a: b"proof")

    def post(**payload):
        return client.post("/studio/a/adjust", headers=AUTH, json=payload)

    def preview():
        return post(
            action="preview",
            frame="0",
            control="Exposure2012",
            scope="scene",
            delta=0.2,
        ).json()

    def values():
        return [e.prediction(str(i))["sliders"][0]["value"] for i in range(5)]

    original = values()
    first = preview()
    assert (
        values() == original
        and first["count"] == 3
        and first["skipped"]["protected"] == 1
    )
    assert post(action="apply", token=first["token"]).status_code == 409
    e.db.execute("UPDATE predictions SET prediction_id='other' WHERE frame_id='2'")
    assert post(action="apply", token=first["token"], confirm=True).status_code == 409
    assert values() == original
    second = preview()
    e.db.execute("UPDATE frames SET pick=-1 WHERE id='2'")
    assert post(action="apply", token=second["token"], confirm=True).status_code == 409
    last = preview()
    assert post(action="apply", token=last["token"], confirm=True).status_code == 200
    assert values() == [0.2, 0.3, 0.2, 0.3, 0.4]
    assert post(action="apply", token=last["token"], confirm=True).status_code == 409
    from aos_engine.studio_edits import Changes

    reopened = Changes(e, looks.Looks(e.root))
    assert reopened.undo_info("a")["count"] == 2
    assert (
        reopened.commit("a", last["token"], True)["count"] == 2 and values() == original
    )
    assert e.db.query("SELECT * FROM overrides") == []
    assert not list(e.root.rglob("*.xmp"))


@pytest.mark.parametrize(
    "address",
    [
        "http://example.org",
        "file:///tmp/abc",
        "https://localhost",
        "https://127.0.0.1",
        "https://[::1]",
        "https://[::ffff:127.0.0.1]",
        "https://10.0.0.1",
        "https://example.org:8080",
        "https://username@website.org",
        "https://169.254.169.254",
    ],
)
def test_portfolio_is_public_only(address):
    with pytest.raises((ValueError, OSError)):
        looks.public_endpoint(address)


def test_portfolio_mixed_dns(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *a, **kw: [(0, 0, 0, 0, (ip, 443)) for ip in ["8.8.8.8", "192.168.3.1"]],
    )
    with pytest.raises(ValueError):
        looks.public_endpoint("https://portfolio.example/")


def test_reference_approval_and_expiry(data_root, monkeypatch):
    lib = looks.Looks(data_root)
    buf = BytesIO()
    im = Image.new("RGB", (400, 500), (160, 100, 70))
    exif = Image.Exif()
    exif[270] = "do not retain"
    im.save(buf, format="JPEG", exif=exif)
    html = b'<img src="logo.png"><img src="/a.jpg?v=1"><img src="b.jpg"><img src="/a.jpg?v=1">'
    monkeypatch.setattr(
        looks, "fetch", lambda url, page=False: (url, html if page else buf.getvalue())
    )
    res = lib.discover("test.example")
    assert len(res["photos"]) == 1 and not lib.index.exists()
    item = res["photos"][0]
    assert "?" not in item["source"]
    assert b"do not retain" not in lib.image(item["id"], res["ticket"])
    with pytest.raises(ValueError):
        lib.image(item["id"])
    new = lib.change(0, "add", [item["id"]], res["ticket"])
    assert new["version"] == 1
    assert looks.recommendation(im, new["photos"])["weak"]
    with pytest.raises(ValueError):
        lib.change(0, "reset", [])
    assert not lib.change(1, "remove", [item["id"]])["photos"]
    assert lib.change(2, "undo", [])["photos"] == new["photos"]
    res = lib.discover("test.example")
    monkeypatch.setattr(looks.time, "monotonic", lambda: float("inf"))
    with pytest.raises(ValueError):
        lib.change(3, "add", [item["id"]], res["ticket"])


def test_mcp_requires_revocable_session(client, gallery, data_root):
    route = "/studio/agents"

    def manage(**body):
        return client.post(route, headers=AUTH, json=body).json()

    def tool(headers=None, name="shoot_summary", **arguments):
        return client.post(
            "/studio-agent",
            headers=headers,
            json={"name": name, "arguments": arguments},
        )

    assert tool().status_code == 403
    assert client.post(route, json={"action": "connect"}).status_code == 401
    session = manage(action="connect", shoot="a", confirm=True)
    assert session["active"]
    bridge = session["config"]["mcpServers"]["studio-y-photo"]
    assert bridge["env"] == {"AOS_DATA_DIR": str(data_root.resolve())}
    file = data_root / "Studio session.json"
    assert not file.stat().st_mode & 0o077
    secret = {"X-Studio-Session": json.loads(file.read_text())["ticket"]}
    assert (
        tool(secret).json()["total"] == 5 and "private" not in tool(secret).text.lower()
    )
    assert (
        tool(
            secret, "propose_edit", control="Tint", delta=2, scope="shoot", path="bad"
        ).status_code
        == 400
    )
    assert (
        tool(
            secret, "propose_edit", control="Tint", delta=500, scope="shoot"
        ).status_code
        == 409
    )
    assert not tool(secret, "propose_story", count=3).json()["applied"]
    assert story.read(gallery, "a")["version"] == 0
    assert len(client.get(route, headers=AUTH).json()["pending"]) == 1
    manage(action="disconnect")
    assert tool(secret).status_code == 403 and not file.exists()
    assert not studio_mcp.valid("propose_story", {"count": True})


def test_planning_no_network_by_default(monkeypatch):
    def fail(*a, **kw):
        pytest.fail("No remote request expected")

    monkeypatch.setattr(planner.httpx, "Client", fail)
    route = lambda prompt: json.loads(planner.plan({"prompt": prompt})["plan"])
    assert route("Warm up this scene")["scope"] == "scene"
    assert route("Brighten the entire shoot by 0.15 EV")["delta"] == 0.15
    assert route("Lower texture by 8")["delta"] == -8
    assert route("Make a 35 photo story")["count"] == 35
    assert route("Erase all edits")["intent"] == "help"
    assert route("Finish in Lightroom")["intent"] == "finish"
    assert route("How many photos are unfinished?")["intent"] == "coverage"
    assert route("An unfinished thought")["intent"] != "finish"
    assert route("What’s important?")["intent"] != "import"
    assert route("Import a folder")["intent"] == "import"
    assert route("Export")["intent"] == "delivery"
    assert route("Which photos still need edits?")["scope"] == "shoot"
    assert route("Find unedited photos in my shortlist")["scope"] == "shortlist"
    assert route("How many of my five-star photos are unfinished in this story?")[
        "intersect"
    ] == ["story"]
    assert not route("Find unedited photos from the reception").get("remaining")
    assert (
        route("Back up the card, cull, edit and build a 40-photo story")["mode"]
        == "edit-story"
    )


def test_workflow_rejects_same_volume(client, tmp_path):
    paths = [tmp_path / name for name in ["Source", "Primary", "Secondary"]]
    for path in paths:
        path.mkdir()
    (paths[0] / "a.ARW").write_bytes(b"raw")
    result = client.post(
        "/studio/workflows",
        headers=AUTH,
        json={
            "source": str(paths[0]),
            "action": "check",
            "destinations": list(map(str, paths[1:])),
            "mode": "import",
            "count": 40,
        },
    )
    assert result.status_code == 409


def test_card_eject_once_and_interruption(client, gallery, monkeypatch, tmp_path):
    calls = []

    def spawn(kind, sid, job):
        calls.append(kind)
        return {"job_id": "work"}

    card = tmp_path / "Card"
    card.mkdir()
    rule = {
        "stamp": "verified",
        "card": True,
        "source": str(card / "DCIM"),
        "mode": "story",
        "count": 40,
    }
    flows = flow.Workflows(gallery, client.app.state.backups, spawn)
    monkeypatch.setattr(flow, "inspect", lambda body: (rule, {}))
    flows.configure(dict(rule, action="arm", confirm=True, revision=0))
    assert flows.poll()["status"] == "waiting"
    card.rmdir()
    assert flows.poll()["status"] == "armed"
    card.mkdir()
    assert flows.poll()["status"] == "running"
    flows.poll()
    assert calls == ["workflow"]
    restarted = flow.Workflows(gallery, client.app.state.backups, spawn)
    assert restarted.poll()["status"] == "paused" and len(calls) == 1


def test_card_uses_real_verified_copy_and_stops_on_conflict(
    client, gallery, tmp_path, monkeypatch
):
    source, a, b = [tmp_path / name for name in ["Card", "Primary", "Backup"]]
    for path in (source, a, b):
        path.mkdir()
    (source / "one.jpg").write_bytes((tmp_path / "0.jpg").read_bytes())
    body = {
        "action": "check",
        "source": str(source),
        "destinations": [str(a), str(b)],
        "mode": "import",
        "count": 40,
    }
    original = backup.plan

    def drives(*args):
        summary, files, identities = original(*args)
        summary.update(
            same_volume=False, drive_check={"copies": "separate", "source_shares": []}
        )
        return summary, files, identities

    monkeypatch.setattr(backup, "plan", drives)
    route = "/studio/workflows"

    def send(**payload):
        return client.post(route, headers=AUTH, json={**body, **payload})

    rule = send().json()
    assert "stamp" in rule
    (source / "one.jpg").touch()
    assert (
        send(action="run", revision=0, stamp=rule["stamp"], confirm=True).status_code
        == 409
    )
    send(action="run", revision=0, stamp=send().json()["stamp"], confirm=True).json()
    for _ in range(200):
        state = client.get(route, headers=AUTH).json()["state"]
        if state["status"] != "running":
            break
        time.sleep(0.05)
    assert state["status"] == "complete", state
    assert Path(gallery.get_shoot(state["shoot"])["path"]) == a / "Card"
    assert (
        (a / "Card/one.jpg").read_bytes()
        == (b / "Card/one.jpg").read_bytes()
        == (source / "one.jpg").read_bytes()
    )


def test_inspection_and_search_limit_scope(client, gallery):
    from aos_engine.studio_find import find

    e = gallery
    e.db.execute("UPDATE frames SET lens='FE 85mm F1.8', rating=5")
    e.db.execute("UPDATE frames SET rating=3 WHERE id='1'")

    def search(query):
        return find(e, "a", query, lambda i, n: None)

    result = search("Find all five star photos taken on 85mm")
    assert result["total"] == 3
    assert {r["id"] for r in result["matches"]} == {"0", "2", "3"}
    assert not search("Find five star photos taken on 55mm")["total"]
    with pytest.raises(ValueError):
        search("no filter here")
    image = client.get("/studio/a/inspect/1", headers=AUTH).json()
    assert len(image["channels"]) == 3 and len(image["channels"][0]) == 64
    assert "path" not in image and "filename" in image
    assert client.get("/studio/b/inspect/1", headers=AUTH).status_code == 409
    assert client.get("/studio/a/inspect/1").status_code == 401


def test_meter_measures_rendered_pixels_without_downsampling():
    from aos_engine.studio_find import meter

    # A single saturated red pixel would vanish in a thumbnail. It is not white.
    image = Image.new("RGB", (2000, 100), (50, 125, 150))
    image.putpixel((1, 1), (255, 20, 20))
    image.putpixel((4, 1), (3, 3, 3))
    image.putpixel((5, 1), (252, 252, 252))
    data = meter(image)
    assert data["pixels"] == 200000
    assert data["edges"]["Red"] == [0.0005, 0.001]
    assert data["dark"] == data["bright"] == 0.0005
    assert data["edges"]["Green"] == data["edges"]["Light"] == [0.0005, 0.0005]
    assert len(data["light"]) == 64 and max(data["light"]) == 1
    assert meter(Image.new("L", (7, 3), 0))["dark"] == 100


@pytest.mark.parametrize(
    "query,expected",
    [
        ("Show my look library", "looks"),
        ("How many photos are in this shoot?", "coverage"),
        ("Inspect this photo", "inspect"),
        ("Find all five star portraits taken on 85mm", "find"),
        ("Show me bright outdoor photos", "find"),
        ("Show camera coverage", "coverage"),
        ("Check my histogram", "inspect"),
        ("Are my highlights blown out?", "inspect"),
        ("Am I losing detail in the shadows?", "inspect"),
        ("Connect an external agent", "agents"),
        ("Show my story", "story"),
        ("Show my 40-photo wedding story", "story"),
        ("Show the details in my story", "story"),
        ("When I mount a card, back up and make a story", "workflow"),
    ],
)
def test_intents(query, expected):
    assert json.loads(planner.plan({"prompt": query})["plan"])["intent"] == expected


def test_story_length_is_not_backup_count():
    request = {"prompt": "Make 2 backups and build a 36-photo story"}
    plan = json.loads(planner.plan(request)["plan"])
    assert (plan["intent"], plan["mode"], plan["count"]) == ("workflow", "story", 36)


def test_mcp_stdio_smoke(tmp_path):
    import subprocess
    import sys

    hello = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-11-25"},
    }
    notices = [hello, {"jsonrpc": "2.0", "method": "notifications/initialized"}]
    for name in ["tools/list", "tools/call"]:
        notices.append(
            {
                "jsonrpc": "2.0",
                "id": len(notices),
                "method": name,
                "params": {"name": "shoot_summary"},
            }
        )
    proc = subprocess.run(
        [sys.executable, "-I", studio_mcp.__file__],
        capture_output=True,
        check=True,
        env={"AOS_DATA_DIR": str(tmp_path)},
        text=True,
        input="".join(json.dumps(row) + "\n" for row in notices),
        timeout=10,
    )
    replies = [json.loads(line) for line in proc.stdout.splitlines()]
    assert len(replies) == 3
    tools = {item["name"]: item for item in replies[1]["result"]["tools"]}
    assert len(tools) == len(studio_mcp.TOOLS) == 93
    assert replies[0]["result"]["serverInfo"]["version"] == "1.39.1"
    assert not tools["prepare_story_cull"]["annotations"]["readOnlyHint"]
    assert not tools["prepare_shoot"]["annotations"]["readOnlyHint"]
    assert tools["pending_edits"]["annotations"]["readOnlyHint"]
    assert not tools["revise_pending_edit"]["annotations"]["readOnlyHint"]
    assert set(tools["revise_pending_edit"]["inputSchema"]["required"]) == {"revision", "changes"}
    assert tools["measure_group_face"]["annotations"]["readOnlyHint"]
    assert set(tools["measure_group_face"]["inputSchema"]["required"]) == {
        "region",
        "photo",
        "topic",
        "review",
    }
    assert "cameraRaw" not in tools
    assert replies[-1]["result"]["isError"]
    assert not list(tmp_path.iterdir())


def test_remote_contract_has_no_gallery_context_and_no_write_action(monkeypatch):
    import httpx
    from fastapi import HTTPException

    response = {
        "intent": "adjust",
        "count": 40,
        "control": "Temperature",
        "scope": "scene",
        "delta": 200,
        "mode": "import",
        "answer": "",
    }

    class Stub:
        def __init__(self, **kw):
            assert not kw["trust_env"] and not kw["follow_redirects"]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, endpoint, headers, json):
            assert endpoint == "https://api.openai.com/v1/responses"
            assert "image" not in json["input"] and json["input"] == "Warm this scene"
            assert "tools" not in json and not json["store"]
            assert json["text"]["format"]["strict"]
            from json import dumps

            return httpx.Response(
                200,
                request=httpx.Request("POST", endpoint),
                json={
                    "output": [
                        {"content": [{"type": "output_text", "text": dumps(response)}]}
                    ]
                },
            )

    monkeypatch.setattr(planner.httpx, "Client", Stub)
    payload = {
        "prompt": "Warm this scene",
        "key": "dummy-test-value",
        "consent": True,
        "private": "never send this",
    }
    assert json.loads(planner.plan(payload)["plan"]) == response
    response["intent"] = "commit"
    with pytest.raises(HTTPException):
        planner.plan(payload)


@pytest.mark.parametrize(
    "request_text,action,control",
    [
        ("Make it pop", "adjust", "Contrast2012"),
        ("The photo looks too yellow", "adjust", "Temperature"),
        ("Bring out the reds", "adjust", "colorRed"),
        ("Make the greens softer", "adjust", "colorGreen"),
        ("Their faces are too dark", "adjust", "subject"),
        ("Brighten the people without changing the sky", "adjust", "subject"),
        ("Make the couple stand out", "adjust", "portrait"),
        ("Soften her skin", "adjust", "skin"),
        ("Tone down the background", "adjust", "background"),
        ("Mask the background", "mask", None),
        ("Make the dress brighter without touching skin", "help", None),
        ("Give it a little film grain", "adjust", "grain"),
        ("Darken the edges", "adjust", "vignette"),
        ("Crop this", "adjust", "crop"),
        ("Straighten this", "adjust", "straighten"),
        ("This one looks crooked", "adjust", "straighten"),
        ("Erase this", "point", "erase"),
        ("Swap this face", "point", "expression"),
        ("Noise reduction", "point", "denoise"),
        ("Dust removal", "point", "dust"),
        ("Skin touch ups", "point", "soften"),
        ("Try a matte film filter", "point", "filter"),
        ("Remove this blemish", "point", "blemish"),
        ("Save a layered PSD", "point", "psd"),
        ("Face swap", "point", "expression"),
        ("Use her smile from the next photo", "point", "expression"),
        ("She blinked", "point", "blink"),
        ("Remove the background", "point", "cutout"),
        ("Crop the whole shoot", "help", None),
        ("Don't brighten anything", "help", None),
        ("Erase all my files", "help", None),
        ("What should I consider next?", "advice", None),
        ("Remember this change", "taste", None),
        ("Cull this shoot", "cull", None),
        ("Edit my flagged photos", "starter", None),
        ("Send the story to Lightroom", "finish", None),
    ],
)
def test_plain_language(request_text, action, control):
    result = json.loads(planner.plan({"prompt": request_text})["plan"])
    assert result["intent"] == action
    if control:
        assert result["control"] == control


def test_guidance_is_local_and_explicit(client):
    path = "/studio/guidance"
    assert client.get(path, headers=AUTH).json() == {"level": "guided"}
    assert client.post(path, json={"level": "quiet"}).status_code == 401
    assert client.post(path, json={"level": "auto"}, headers=AUTH).status_code == 400
    for k in ["quiet", "balanced", "guided"]:
        assert client.post(path, headers=AUTH, json={"level": k}).json() == {"level": k}
        assert client.get(path, headers=AUTH).json()["level"] == k


def test_followups_provenance_history_and_stale_edits(client, gallery, monkeypatch):
    e = gallery
    monkeypatch.setattr(e, "adjustment_proof", lambda *a: b"preview")

    def adjust(action, **kw):
        return client.post(
            "/studio/a/adjust", headers=AUTH, json=dict(action=action, **kw)
        )

    def taste(action="read", **kw):
        return client.post(
            "/studio/a/taste", headers=AUTH, json=dict(action=action, **kw)
        )

    def new():
        return adjust(
            "preview", frame="0", scope="frame", changes={"Exposure2012": 0.21}
        ).json()["token"]

    assert taste().json()["items"] == {}
    one = new()
    assert adjust("apply", token=one, confirm=True).is_success
    assert taste().json()["items"] == {}
    event = {"version": 0, "frame": "0", "control": "Exposure2012", "token": one}
    assert taste("remember", **event, delta=0.21).status_code == 409
    assert taste("remember", **event, confirm=True, delta=0.34).status_code == 409
    saved = taste("remember", **event, confirm=True, delta=0.21).json()
    assert saved["items"]["Exposure2012"]["frame"] == "0"
    assert taste("reset", version=0, confirm=True).status_code == 409
    assert not taste("reset", version=1, confirm=True).json()["items"]
    assert taste("rollback", version=2, confirm=True).json()["items"] == saved["items"]
    two = new()
    assert adjust("apply", token=two, confirm=True).is_success
    assert e.prediction("0")["sliders"][0]["value"] == 0.42
    assert adjust("undo", token=one, confirm=True).status_code == 409
    assert adjust("undo", token=two, confirm=True).json()["undo"]["token"] == one
    assert e.prediction("0")["sliders"][0]["value"] == 0.21
    assert (
        adjust(
            "preview", frame="0", scope="shoot", changes={"Exposure2012": 0.2}
        ).status_code
        == 409
    )
    assert adjust("undo", token=one, confirm=True).is_success
    assert (
        taste(
            "remember",
            token=one,
            version=3,
            frame="0",
            control="Exposure2012",
            delta=0.21,
            confirm=True,
        ).status_code
        == 409
    )
    assert not e.db.query("select * from overrides")
    assert e.prediction("0")["sliders"][0]["value"] == 0


def test_reference_and_multicontrol_preview(client, gallery, monkeypatch):
    import base64

    import numpy as np

    from aos_engine.studio_edits import LIMITS

    e = gallery
    rows = [
        {
            "name": k,
            "value": 5000 if k == "Temperature" else 0,
            "band_lo": -100,
            "band_hi": 100,
        }
        for k in LIMITS
    ]
    e.db.execute(
        "UPDATE predictions SET sliders_json=? WHERE frame_id='0'", (json.dumps(rows),)
    )
    grad = np.repeat(
        np.linspace(32, 190, 420, dtype=np.uint8)[None, :, None], 330, axis=0
    )
    rgb = np.repeat(grad, 3, axis=2)
    rgb[:, :, 0] += 12
    Image.fromarray(rgb).save(e.root / "0.jpg")
    buf = BytesIO()
    Image.fromarray(rgb + np.array([32, 25, 22], dtype=np.uint8)).save(
        buf, format="JPEG"
    )
    image = base64.b64encode(buf.getvalue()).decode()
    calls = []

    def proof(*args):
        calls.append(args)
        return b"proof"

    monkeypatch.setattr(e, "adjustment_proof", proof)

    def test(**params):
        return client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json=dict(action="preview", scope="frame", frame="0", **params),
        )

    assert test(control="reference", image="invalid-").status_code == 409
    assert test(control="reference", image=image, strength=101).status_code == 409
    assert (
        test(control="reference", image=image, extras={"Texture": 100}).status_code
        == 409
    )
    assert test(changes={"Exposure2012": 0.22, "nonsense": 1}).status_code == 409
    simple = json.loads(
        planner.plan({"prompt": "Make it a little brighter and warmer"})["plan"]
    )
    assert set(simple["changes"]) == {"Exposure2012", "Temperature"}
    assert test(changes=simple["changes"]).is_success
    result = test(
        control="reference", strength=70, image=image, extras={"Clarity2012": -5}
    ).json()
    assert (
        result["proposed"] == calls[-1][3] and result["proposed"]["Clarity2012"] == -5
    )
    assert result["proposed"]["Exposure2012"] > 0
    assert e.prediction("0")["sliders"][0]["value"] == 0
    (e.root / "1.jpg").write_bytes(buf.getvalue())
    from aos_engine.studio_edits import Changes

    svc = Changes(e, looks.Looks(e.root))
    source = {
        "frame": "0",
        "scope": "group",
        "group": ["0"],
        "control": "reference",
        "referenceFrame": "1",
        "strength": 70,
    }
    start = e.db.query_one("select sliders_json from predictions where frame_id='0'")
    p = svc.preview("a", dict(source, sourceScope="shortlist"))
    assert svc.commit("a", p["token"])["frames"] == ["0"]
    svc.commit("a", p["token"], True)
    assert (
        e.db.query_one("select sliders_json from predictions where frame_id='0'")
        == start
    )
    e.db.execute(
        "update predictions set after_path=? where frame_id='0'",
        (str(e.root / "0.jpg"),),
    )
    for object_type in ["pixels", "recipe", "color"]:
        proof = svc.preview("a", source)
        if object_type == "pixels":
            (e.root / "1.jpg").write_bytes(buf.getvalue() + b"x")
        elif object_type == "recipe":
            e.db.execute("UPDATE predictions SET sliders_json='[]' where frame_id='1'")
        else:
            from aos_photo import color_grading

            color_grading.save_sidecar(e.root, "a", "1", {"grain": {"amount": 9}})
        with pytest.raises(ValueError, match="reference edit changed"):
            svc.commit("a", proof["token"])
    assert not e.db.query("SELECT * FROM studio_changes")
    assert not list((e.root / "Look Library").glob("*.jpg"))


def test_grain_preview_undo_manual_conflicts(client, gallery, monkeypatch):
    from aos_engine.studio_edits import Changes
    from aos_photo import color_grading as color

    e = gallery
    monkeypatch.setattr(e, "adjustment_proof", lambda *a: b"proof")
    svc = Changes(e, looks.Looks(e.root))
    body = {"frame": "0", "scope": "frame", "control": "grain", "delta": 22}
    p = svc.preview("a", body)
    assert p["effect"]
    assert color.load_sidecar(e.root, "a", "0")["grain"]["amount"] == 0
    svc.preview("a", body, dry=True)
    svc.commit("a", p["token"])
    assert color.load_sidecar(e.root, "a", "0")["grain"]["amount"] == 22
    svc.commit("a", p["token"], True)
    assert color.load_sidecar(e.root, "a", "0")["grain"]["amount"] == 0
    p = svc.preview("a", body)
    color.save_sidecar(e.root, "a", "0", {"grain": {"amount": 9}})
    with pytest.raises(ValueError):
        svc.commit("a", p["token"])
    with pytest.raises(ValueError):
        svc.preview("a", body)
    assert color.load_sidecar(e.root, "a", "0")["grain"]["amount"] == 9


def test_straighten_uncertain_and_valid_reversible(client, gallery, monkeypatch):
    from aos_engine import auto_geometry as geom
    from aos_engine.studio_edits import Changes

    e = gallery
    monkeypatch.setattr(e, "adjustment_proof", lambda *a: b"proof")
    monkeypatch.setattr(e, "_frame_display", lambda *a: None)
    svc = Changes(e, looks.Looks(e.root))
    body = {"frame": "0", "scope": "frame", "control": "straighten"}
    monkeypatch.setattr(geom, "detect_straighten", lambda *a, **kw: {"apply": False})
    with pytest.raises(ValueError):
        svc.preview("a", body)
    monkeypatch.setattr(
        geom, "detect_straighten", lambda *a, **kw: {"apply": True, "angle": 1.7}
    )
    p = svc.preview("a", body)
    svc.commit("a", p["token"])
    assert e.prediction("0")["crop"]["angle"] == 1.7
    with pytest.raises(ValueError):
        svc.preview("a", body)
    svc.commit("a", p["token"], True)
    assert not e.prediction("0").get("crop")


def test_next_step_reads_the_photo_and_protects_other_shoots(client, gallery):
    Image.new("RGB", (400, 320), (246, 255, 255)).save(gallery.root / "0.jpg")
    assert client.get("/studio/b/next/0", headers=AUTH).status_code == 409
    assert client.get("/studio/a/next/0", headers=AUTH).json().get("control") is None
    Image.new("RGB", (400, 320), (52, 56, 52)).save(gallery.root / "0.jpg")
    assert (
        client.get("/studio/a/next/0", headers=AUTH).json()["control"] == "Exposure2012"
    )
    assert not gallery.db.query("select * from studio_changes")


def test_batch_action_stale_and_single_use(gallery, monkeypatch):
    from aos_photo.studio_actions import Actions

    jobs = []
    svc = Actions(gallery, lambda kind, sid, work: jobs.append(work))
    body = {"scope": "shoot", "kind": "cull"}
    approved = svc.request("a", dict(body, action="preview"))
    assert approved["eligible"] == 5
    cmd = dict(body, action="run", token=approved["token"])
    with pytest.raises(ValueError):
        svc.request("a", cmd)
    svc.request("a", dict(cmd, confirm=True))
    gallery.db.execute("UPDATE frames SET locked_manual=1 WHERE id='0'")
    with pytest.raises(ValueError):
        jobs[-1]("job")
    with pytest.raises(ValueError):
        svc.request("a", dict(cmd, confirm=True))
    assert svc.request("a", dict(body, action="preview"))["eligible"] == 4


def test_color_interruption_preserves_later_edits(gallery):
    from aos_engine.studio_edits import Changes
    from aos_photo import color_grading as color

    e = gallery
    old = color.default_settings("0")
    new = color.normalize_settings({"grain": {"amount": 14}}, "0")
    for subsequent in [14, 21]:
        e.db.execute(
            "INSERT INTO studio_color_recovery VALUES(?,?,?,?)",
            ("a", "0", json.dumps(old), json.dumps(new)),
        )
        color.save_sidecar(e.root, "a", "0", {"grain": {"amount": subsequent}})
        Changes(e, looks.Looks(e.root))
        assert color.load_sidecar(e.root, "a", "0")["grain"]["amount"] == (
            0 if subsequent == 14 else 21
        )
        assert not e.db.query("SELECT * FROM studio_color_recovery")


def test_reviewed_event_requires_timing_and_visual_evidence():
    from aos_engine.studio_find import reception_candidates

    def item(i, minute, *tags):
        return {"id": str(i), "tags": tags, "time": "2025-05-10T" + minute + ":00"}

    samples = [
        item(0, "09:05", "celebration", "ceremony", "people"),
        item(1, "10:00", "music"),
        item(2, "17:50", "music"),
        item(3, "17:51", "dance"),
        item(4, "17:52", "musical_instrument"),
        item(5, "17:53", "structure", "people"),
        item(6, "17:54", "chapel", "music"),
        item(7, "17:55", "grass", "outdoor", "structure"),
        item(8, "19:55", "structure"),
    ]
    assert [i["id"] for i in reception_candidates(samples)] == ["2", "3", "4", "5"]
    assert not reception_candidates(samples[:2])
    for q in [
        "Hey edit alll reception photos like this image",
        "Edit the reception like this",
        "Apply this style to my reception photos",
    ]:
        result = json.loads(planner.plan({"prompt": q})["plan"])
        assert result == {"intent": "group", "scope": "group", "section": "reception"}
    assert (
        planner.everyday("match this look to reception and ceremony")["intent"]
        == "help"
    )
    assert planner.everyday("background removal")["control"] == "cutout"


def test_reviewed_group_never_widens(client, gallery, monkeypatch):
    from aos_engine.studio_edits import Changes
    from aos_photo.studio_actions import plan

    e = gallery
    monkeypatch.setattr(e, "adjustment_proof", lambda *a: b"proof")
    svc = Changes(e, looks.Looks(e.root))
    params = {"frame": "1", "scope": "group", "changes": {"Exposure2012": 0.1}}
    for invalid in [
        None,
        [],
        ["1", "1"],
        ["1", "foreign"],
        ["0"],
        ["1", "4"],
        ["1", False],
    ]:
        with pytest.raises(ValueError):
            svc.preview("a", dict(params, group=invalid))
    fallback = svc.preview("a", dict(params, frame="3", group=["3", "1"]))
    assert fallback["sample"] == "1"
    assert fallback["frames"] == ["1"]
    assert fallback["skipped"]["protected"] == 1
    ids = ["2", "1"]
    review = svc.preview("a", dict(params, group=ids))
    assert set(review["frames"]) == set(ids)
    e.db.execute("update frames set misfire=1 where id='2'")
    with pytest.raises(ValueError):
        svc.commit("a", review["token"])
    e.db.execute("update frames set misfire=0 where id='2'")
    next_review = svc.preview("a", dict(params, group=ids))
    svc.commit("a", next_review["token"])
    assert [e.prediction(str(i))["sliders"][0]["value"] for i in range(4)] == [
        0,
        0.2,
        0.3,
        0.3,
    ]
    assert not plan(e, "a", "starter", "group", ids)[1]
    with pytest.raises(ValueError):
        plan(e, "a", "finish", "group", ids)
    with pytest.raises(ValueError):
        plan(e, "a", "starter", "group", ["1", "another-shoot"])
    e.db.execute("DELETE FROM predictions WHERE frame_id in ('0','2')")
    assert plan(e, "a", "starter", "group", ids)[1] == ["2"]


def test_extended_agent_queue_dry_preview_and_revoke(
    client, gallery, monkeypatch, data_root
):
    import base64

    monkeypatch.setattr(
        gallery,
        "adjustment_proof",
        lambda *a, **kw: (gallery.root / "1.jpg").read_bytes(),
    )

    def manage(action, **params):
        return client.post(
            "/studio/agents",
            headers=AUTH,
            json=dict(action=action, shoot="a", **params),
        )

    def enable(**kw):
        assert manage("connect", confirm=True, **kw).is_success
        return {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

    def agent(name, **kwargs):
        return client.post(
            "/studio-agent", headers=auth, json={"name": name, "arguments": kwargs}
        )

    auth = enable(details=True)

    def handles():
        return agent("list_photos", selection="shoot", limit=3, offset=0).json()[
            "photos"
        ]

    photo = handles()[0]["photo"]
    assert (
        agent("audit_recipe", photos=[photo], changes={"Exposure2012": 0.2}).status_code
        == 403
    )
    assert agent("audit_tones", photos=[photo, photo]).status_code == 400
    audit = agent("audit_tones", photos=[photo]).json()
    assert audit["total"] == 1 and not audit["unavailable"]
    assert audit["photos"][0]["photo"] == photo
    assert set(audit["photos"][0]["meter"]) == {"RGB", "Red", "Green", "Blue", "Light"}
    gallery.db.execute("UPDATE predictions SET after_path=NULL WHERE frame_id='1'")
    missing = handles()[1]["photo"]
    with monkeypatch.context() as patch:
        patch.setattr(
            gallery,
            "review_prediction",
            lambda _: pytest.fail("Audit triggered a render"),
        )
        partial = agent("audit_tones", photos=[missing, photo]).json()
    assert partial["photos"] == audit["photos"] and partial["unavailable"] == [missing]
    gallery.db.execute(
        "UPDATE predictions SET after_path=? WHERE frame_id='1'",
        (str(data_root / "1.jpg"),),
    )
    assert not any(
        term in json.dumps(audit) for term in ("filename", "path", "_images")
    )
    variants = {"a": {"Exposure2012": 0.1}, "b": {"Exposure2012": 0.25}}
    area = {"left": 0, "top": 0, "right": 0.3, "bottom": 0.5}
    assert (
        agent("audit_lighting", photos=[photo, missing], view="catalog").status_code
        == 403
    )
    assert agent("locate_details", photos=[photo], view="catalog").status_code == 403
    assert (
        agent("preview_lighting", photos=[photo, missing], axis="light").status_code
        == 403
    )
    assert agent("compare_details", photo=photo, **variants).status_code == 403
    assert agent("compare_area", photo=photo, area=area, **variants).status_code == 403
    assert (
        agent("inspect_area", photo=photo, view="catalog", area=area).status_code == 403
    )
    assert agent("compare_recipes", photo=photo, **variants).status_code == 403
    assert agent("compare_photos", photos=[photo]).status_code == 403
    assert (
        agent("preview_recipe", photo=photo, changes={"Exposure2012": 0.25}).status_code
        == 403
    )
    assert (
        agent("preview_request", photo=photo, request="Make this brighter").status_code
        == 403
    )
    auth = enable(details=True, previews=True)
    assert agent("inspect_photo", photo=photo).status_code == 403
    assert agent("audit_tones", photos=[photo]).status_code == 403
    assert (
        agent("inspect_area", photo=photo, view="catalog", area=area).status_code == 403
    )
    assert (
        agent("audit_lighting", photos=[photo, missing], view="catalog").status_code
        == 403
    )
    assert agent("locate_details", photos=[photo], view="catalog").status_code == 403
    assert (
        agent("preview_lighting", photos=[photo, missing], axis="light").status_code
        == 403
    )
    assert agent("compare_details", photo=photo, **variants).status_code == 403
    assert agent("compare_area", photo=photo, area=area, **variants).status_code == 403
    listed = handles()
    photo = listed[0]["photo"]
    cohort = [entry["photo"] for entry in listed]
    assert agent("audit_lighting", photos=[photo], view="catalog").status_code == 400
    assert (
        agent("audit_lighting", photos=[photo, photo], view="catalog").status_code
        == 400
    )
    assert agent("audit_lighting", photos=cohort, view="story").status_code == 409
    sample = agent("audit_lighting", photos=cohort, view="catalog").json()
    assert sample["read"] == 3 and not sample["applied"]
    assert sample["checks"] == [] and "_images" not in sample
    assert agent("preview_lighting", photos=cohort, axis="light").status_code == 409
    assert agent("preview_lighting", photos=[photo], axis="light").status_code == 400
    result = agent("compare_recipes", photo=photo, **variants).json()
    assert result["order"] == ["current", "a", "b"] and not result["applied"]
    assert (
        agent("locate_details", photos=[photo, photo], view="story").status_code == 400
    )
    assert agent("locate_details", photos=[photo], view="unknown").status_code == 400
    assert agent("locate_details", photos=[photo], view="story").json()[
        "unavailable"
    ] == [photo]
    assert (
        agent(
            "compare_details", photo=photo, a=variants["a"], b=variants["a"]
        ).status_code
        == 409
    )
    from aos_engine import studio_sight

    def fake_region(_):
        return {
            "areas": [{"label": "Face", "kind": "face", "area": area}],
            "unavailable": [],
        }

    with monkeypatch.context() as patch:
        patch.setattr(studio_sight, "locate", fake_region)
        measurements = agent("locate_details", photos=[photo], view="catalog").json()
        assert not measurements["applied"] and not measurements["unavailable"]
        original = measurements["photos"][0]["areas"][0]
        assert not any(
            t in json.dumps(measurements)
            for t in ("filename", "path", "image/jpeg", "_images", "person_key")
        )
        comparison = agent("compare_details", photo=photo, **variants).json()
        tracked = comparison["details"]["areas"][0]
        assert tracked["current"] == original["current"]
        assert (
            tracked["a"] == tracked["b"]
            and tracked["a"]["medianLight"] != tracked["current"]["medianLight"]
        )
        assert comparison["singleVariable"] and not comparison["applied"]
        assert len(comparison["_images"]) == 3
    limited = agent("inspect_area", photo=photo, view="catalog", area=area).json()
    assert limited["region"]["current"]["pixels"] == 126 * 165
    assert len(limited["_images"]) == 1
    assert limited["view"] == "catalog"
    assert (
        agent("inspect_area", photo=photo, area=area, view="story").status_code == 409
    )
    assert (
        agent("inspect_area", photo=photo, area=area, view="original").status_code
        == 400
    )
    assert (
        agent(
            "compare_area", photo=photo, area=area, view="story", **variants
        ).status_code
        == 400
    )
    story.curate(gallery, "a", 4, 0)
    white = data_root / "white.jpg"
    Image.new("RGB", (220, 180), "white").save(white)
    story.bind_proofs(gallery, "a", 1, "Saved", {str(i): white for i in range(4)})
    saved = agent("inspect_area", photo=photo, view="story", area=area).json()
    found = agent("locate_details", photos=[photo], view="story").json()
    assert found["photos"][0]["whole"]["meter"]["RGB"] == [0, 100]
    assert saved["view"] == "saved proof"
    assert saved["region"]["current"]["meter"]["RGB"] == [0, 100]
    assert limited["region"]["current"]["meter"]["RGB"] != [0, 100]
    experiment = agent("compare_area", photo=photo, area=area, **variants).json()
    assert experiment["area"] == area and experiment["order"] == ["current", "a", "b"]
    assert experiment["region"]["current"] == limited["region"]["current"]
    assert experiment["areaChange"]["a"] == experiment["areaChange"]["b"]
    assert experiment["areaChange"]["a"]["percentChangedBy4"] == 100
    assert experiment["meter"] == result["meter"] and not experiment["applied"]
    for im in experiment["_images"]:
        with Image.open(BytesIO(base64.b64decode(im))) as img:
            assert img.size == (126, 165) and not img.getexif()
    for bad in (
        {},
        dict(area, left=True),
        dict(area, top=0.5),
        dict(area, right=1.01),
        dict(area, path="x"),
    ):
        assert (
            agent("inspect_area", photo=photo, view="catalog", area=bad).status_code
            == 400
        )
    assert result["singleVariable"] and result["changedControls"] == ["Exposure2012"]
    assert set(result["meter"]) == set(result["order"]) and len(result["_images"]) == 3
    assert (
        agent(
            "compare_recipes", photo=photo, a=variants["a"], b=variants["a"]
        ).status_code
        == 409
    )
    assert (
        agent(
            "compare_recipes", photo=photo, a=variants["a"], b={"Exposure2012": 2}
        ).status_code
        == 400
    )
    assert not client.get("/studio/agents", headers=AUTH).json()["pending"]
    assert not any("filename" in row or "path" in row for row in listed)
    assert (
        agent("propose_request", photo=photo, request="Erase all edits").status_code
        == 409
    )
    assert (
        agent(
            "propose_request", photo=photo, request="Brighten the whole shoot"
        ).status_code
        == 409
    )
    assert (
        agent(
            "propose_request", photo=photo, request="Erase this", confirm=True
        ).status_code
        == 400
    )
    for method in ("preview_request", "propose_request"):
        assert agent(
            method, photo=photo, request="Brighten the dark photos in my shortlist"
        ).status_code == 409
    assert not client.get("/studio/agents", headers=AUTH).json()["pending"]
    sample = agent("preview_request", photo=photo, request="It looks too dark")
    assert sample.is_success
    for data in sample.json()["_images"]:
        with Image.open(BytesIO(base64.b64decode(data))) as img:
            assert max(img.size) <= 768 and not img.getexif()
    assert not gallery.db.query("select * from studio_changes")
    assert agent(
        "propose_group_match", reference=photo, section="reception", strength=65
    ).json() == {"queued": True, "applied": False}
    pending = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    proposal = manage("review", id=pending["id"]).json()
    assert proposal["referenceFrame"] == "0" and proposal["section"] == "reception"
    assert manage("review", id=pending["id"]).status_code == 409
    req = "Make this a profile called Silver"
    assert agent("preview_request", photo=photo, request=req).status_code == 409
    assert agent("propose_request", photo=photo, request=req).json() == {
        "queued": True,
        "applied": False,
    }
    item = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    assert (
        item["intent"] == "profiles"
        and item["mode"] == "create"
        and item["target"] == "0"
    )
    assert manage("review", id=item["id"]).json()["name"] == "Silver"
    assert not (gallery.root / "Studio profiles.json").exists()
    pair = [listed[1]["photo"], photo]
    args = {"photos": pair, "profile": "Summer", "strength": 55}
    for bad in [
        {"photos": [photo, photo]},
        {"photos": ["f" * 24]},
        {"strength": 0},
        {"profile": "Portrait 204"},
        {"profile": "../private"},
    ]:
        assert not agent("propose_profile_set", **{**args, **bad}).is_success
    assert agent("propose_profile_set", **args).json() == {
        "queued": True,
        "applied": False,
    }
    item = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    reviewed = manage("review", id=item["id"]).json()
    assert (
        reviewed["group"] == ["1", "0"]
        and reviewed["name"] == "Summer"
        and reviewed["strength"] == 55
    )
    assert not (gallery.root / "Studio profiles.json").exists()
    batch = {
        "photos": [r["photo"] for r in listed],
        "format": "jpeg",
        "start": 1,
        "prefix": "Gallery",
        "long_edge": 1600,
    }
    for wrong in [
        {"photos": [photo, photo]},
        {"photos": []},
        {"photos": [{}]},
        {"photos": ["f" * 24]},
        {"prefix": "../wrong"},
        {"path": "/tmp"},
        {"confirm": True},
        {"long_edge": 1},
        {"start": True},
    ]:
        assert agent("propose_delivery", **{**batch, **wrong}).status_code in (
            400,
            403,
            409,
        )
    assert agent("propose_delivery", **batch).json() == {
        "queued": True,
        "applied": False,
    }
    item = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    proposal = manage("review", id=item["id"]).json()
    assert proposal["delivery"]["template"] == "Gallery-{seq:03d}" and proposal[
        "group"
    ] == ["0", "1", "2"]
    assert not gallery.db.query("SELECT * FROM jobs WHERE kind='export'")
    measured = agent(
        "audit_recipe", photos=batch["photos"], changes={"Exposure2012": 0.2}
    ).json()
    assert (
        len(measured["photos"]) == 3
        and not measured["applied"]
        and not measured["unavailable"]
    )
    assert set(measured["photos"][0]) == {
        "photo",
        "before",
        "after",
        "changes",
        "reasons",
    }
    assert (
        agent(
            "audit_recipe",
            photos=batch["photos"],
            changes={"Exposure2012": 0.2},
            confirm=True,
        ).status_code
        == 400
    )
    assert agent("audit_selection", photos=batch["photos"]).json()["edited"] == 3
    assert len(agent("compare_photos", photos=batch["photos"]).json()["_images"]) == 3
    for invalid in (
        {},
        {"Exposure2012": 2},
        {"path": "x"},
        {"Texture": True},
        {"Temperature": 0},
    ):
        assert not studio_mcp.valid(
            "preview_recipe", {"photo": photo, "changes": invalid}
        )
    assert agent(
        "preview_recipe", photo=photo, changes={"Exposure2012": 0.25}
    ).is_success
    for invalid in (
        "warmer and export",
        "warmer except the ceremony",
        "adjust all photos",
        "exposure +0.2 on the whole shoot",
    ):
        assert (
            agent(
                "propose_selection_edit", photos=batch["photos"], request=invalid
            ).status_code
            == 409
        )
    assert agent(
        "propose_selection_edit", photos=batch["photos"], request="warmer and softer"
    ).json() == {"queued": True, "applied": False}
    item = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    proposal = manage("review", id=item["id"]).json()
    assert proposal["reviewSet"] and proposal["group"] == ["0", "1", "2"]
    assert (
        proposal["changes"] == {"Temperature": 220, "Clarity2012": -8}
        and "request" not in proposal
    )
    assert agent("propose_first_edits", photos=[photo]).status_code == 409
    assert (
        agent(
            "propose_set_match", reference=photo, photos=[photo], strength=40
        ).status_code
        == 409
    )
    assert not gallery.db.query("SELECT * FROM studio_changes")
    for name, data in [
        (
            "propose_recipe",
            {
                "photos": batch["photos"],
                "changes": {"Contrast2012": 5, "Exposure2012": 0.1},
            },
        ),
        (
            "propose_set_match",
            {"photos": batch["photos"][1:], "reference": photo, "strength": 60},
        ),
        ("propose_history", {"photo": photo}),
        ("propose_profile", {"photo": photo, "profile": "Dawn"}),
        (
            "propose_finish_copy",
            {
                "photo": photo,
                "noise": 40,
                "skin": 25,
                "amount": 60,
                "filter": "matte",
                "format": "psd",
            },
        ),
        (
            "propose_layout",
            {
                "photos": batch["photos"],
                "width": 1200,
                "height": 1400,
                "columns": 2,
                "gap": 12,
                "border": 24,
                "style": "masonry",
                "paper": "white",
                "fit": "fit",
                "format": "psd",
            },
        ),
    ]:
        if name == "propose_layout":
            for invalid in (
                {"width": 12000, "height": 12000},
                {"border": 650},
                {"width": 64, "border": 22, "gap": 10},
                {"height": 64, "border": 22, "gap": 10},
            ):
                assert agent(name, **{**data, **invalid}).status_code == 409
        assert agent(name, **data).json() == {"queued": True, "applied": False}
    assert not gallery.db.query("SELECT * FROM studio_changes")
    assert not gallery.db.query("SELECT * FROM jobs WHERE kind='export'")
    assert manage("disconnect").is_success
    assert agent("session_status").status_code == 403


def test_studio_profile_command_and_versioning(client, gallery, monkeypatch):
    from aos_engine import studio_profiles as store

    def post(path="profiles", **body):
        return client.post("/studio/a/" + path, headers=AUTH, json=body)

    def ask(text):
        return json.loads(planner.plan({"prompt": text})["plan"])

    assert ask("Now make this a profile")["mode"] == "create"
    assert ask("Save this as a profile called Window Light")["name"] == "Window Light"
    assert ask("Try my Window Light profile")["name"] == "Window Light"
    assert ask("My profiles")["mode"] == "list"
    assert ask("Preview Portrait 204 profile")["intent"] == "profile"
    assert ask("Delete my profile")["intent"] != "profiles"
    e = gallery
    monkeypatch.setattr(e, "adjustment_proof", lambda *a, **kw: b"proof")
    original = e.prediction("1")
    test = post(
        "adjust",
        action="preview",
        frame="0",
        control="Exposure2012",
        scope="frame",
        delta=0.28,
    ).json()
    assert (
        post(
            action="draft", source="change", frame="1", proof=test["token"]
        ).status_code
        == 409
    )
    data = post(action="draft", source="change", frame="0", proof=test["token"]).json()
    assert data["changes"] == {"Exposure2012": 0.28}
    assert not store.catalog(e.root)
    payload = {
        "action": "save",
        "name": "Window Light",
        "version": 0,
        "token": data["token"],
    }
    assert post(**payload).status_code == 409
    assert post(**dict(payload, name="Portrait 204"), confirm=True).status_code == 409
    resp = post(**payload, confirm=True).json()
    assert resp["version"] == 1 and "recipe" not in resp
    assert post(**payload, confirm=True).status_code == 409
    assert post(action="draft", source="photo", frame="4").status_code == 409
    new = post(action="draft", source="photo", frame="1").json()
    payload.update(name="window   light", token=new["token"], confirm=True)
    assert post(**payload).status_code == 409
    payload["version"] = 1
    assert post(**payload).json()["version"] == 2
    assert [item["version"] for item in post(action="list").json()["items"]] == [2, 1]
    assert e.prediction("1") == original
    assert "signature" in store.catalog(e.root)[0]["recipe"]
    assert not any(
        s in (e.root / "Studio profiles.json").read_text()
        for s in ("jpg", "/private", "frame_id", test["token"])
    )
    proposal = post(
        "adjust",
        action="preview",
        frame="1",
        scope="frame",
        control="profile",
        profileId=resp["id"],
        strength=50,
    ).json()
    assert proposal["after"] == 0.24 and e.prediction("1") == original
    assert post(
        "adjust", action="apply", token=proposal["token"], confirm=True
    ).is_success
    assert post(
        "adjust", action="undo", token=proposal["token"], confirm=True
    ).is_success
    assert original["sliders"] == e.prediction("1")["sliders"]


def test_profile_color_scope_interruption_and_conflicts(gallery, monkeypatch):
    from aos_engine import studio_profiles as store
    from aos_engine.studio_edits import Changes
    from aos_photo import color_grading as color

    e = gallery
    mix = color.default_settings()
    mix["hsl"]["Green"]["sat"] = -36
    mix["grain"]["amount"] = 6
    ident = store.save(
        e.root,
        "Green",
        0,
        {"changes": {"Exposure2012": 0.22}, "grade": mix},
        "Sample edits",
    )["id"]
    svc = Changes(e, looks.Looks(e.root))

    def render(*a, **kw):
        assert kw["studio_color"]["hsl"]["Green"]["sat"] == -18
        return b"proof"

    monkeypatch.setattr(e, "adjustment_proof", render)

    def preview():
        return svc.preview(
            "a",
            {
                "frame": "0",
                "scope": "shoot",
                "control": "profile",
                "profileId": ident,
                "strength": 50,
            },
        )

    def values():
        return [
            (
                e.prediction(str(i))["sliders"][0]["value"],
                color.load_sidecar(e.root, "a", str(i))["grain"]["amount"],
            )
            for i in range(5)
        ]

    original = values()
    p = preview()
    assert p["count"] == 3 and p["skipped"]["protected"] == 1
    color.save_sidecar(e.root, "a", "1", {"grain": {"amount": 11}})
    with pytest.raises(ValueError):
        svc.commit("a", p["token"])
    assert values()[1] == (0.1, 11)
    assert preview()["frames"] == ["0", "2"]
    color.save_sidecar(e.root, "a", "1", color.default_settings("1"))
    save = color.save_sidecar

    def interrupt(root, sid, fid, data):
        if fid == "1" and data["grain"]["amount"] == 3:
            raise KeyboardInterrupt
        return save(root, sid, fid, data)

    monkeypatch.setattr(color, "save_sidecar", interrupt)
    with pytest.raises(KeyboardInterrupt):
        svc.commit("a", preview()["token"])
    assert values()[0] == (0, 3)
    monkeypatch.setattr(color, "save_sidecar", save)
    svc = Changes(e, looks.Looks(e.root))
    assert values() == original and not svc.undo_info("a")
    token = preview()["token"]
    svc.commit("a", token)
    assert values() == [(0.11, 3), (0.21, 3), (0.31, 3), (0.3, 0), (0.4, 0)]
    svc.commit("a", token, True)
    assert values() == original
    assert not e.db.query("SELECT * FROM studio_color_recovery")


@pytest.mark.parametrize("style", ["grid", "masonry"])
@pytest.mark.parametrize("fmt", ["psd", "png", "jpg"])
def test_canvas_stays_in_scope_preserves_pixels_and_refuses_stale(
    client, gallery, monkeypatch, style, fmt
):
    import numpy as np
    from psd_tools import PSDImage

    from aos_photo import studio_layout as layout

    e = gallery

    def render(engine, frame):
        return np.full((118, 170, 3), 0.1 + 0.15 * int(frame["id"]), dtype=np.float32)

    monkeypatch.setattr(layout, "_render_developed", render)

    def post(**body):
        return client.post("/studio/a/layout", headers=AUTH, json=body)

    spec = {
        "photos": ["3", "2", "0", "1"],
        "width": 451,
        "height": 617,
        "columns": 2,
        "gap": 9,
        "border": 11,
        "background": "#102030",
        "style": style,
        "fit": "fill",
        "format": fmt,
    }
    for bad in (
        {"photos": ["2", "2"]},
        {"photos": ["unknown"]},
        {"border": 310},
        {"width": 11000, "height": 11000},
        {"gap": 1000},
    ):
        assert post(action="preview", layout={**spec, **bad}).status_code == 409

    def preview():
        data = post(action="preview", layout=spec)
        assert data.is_success, data.text
        return data.json()["token"]

    token = preview()
    assert post(action="save", token=token).status_code == 409
    e.db.execute("UPDATE predictions SET prediction_id='updated' WHERE frame_id='2'")
    assert post(action="save", token=token, confirm=True).status_code == 409
    token = preview()
    response = post(action="save", token=token, confirm=True)
    assert response.is_success, response.text
    path = Path(response.json()["folder"]) / response.json()["filename"]
    assert post(action="save", token=token, confirm=True).status_code == 409
    assert path.suffix == "." + fmt
    if fmt == "psd":
        doc = PSDImage.open(path)
        assert len(doc) == 5
        im = doc.topil(apply_icc=False)
    else:
        im = Image.open(path)
    assert im.size == (451, 617)
    if fmt != "jpg":
        assert im.getpixel((10, 10)) == (16, 32, 48) and im.getpixel((12, 12)) != (
            16,
            32,
            48,
        )
    assert not e.db.query("select * from studio_changes")


def test_masonry_validates_last_tile_before_rendering(monkeypatch):
    from aos_photo import studio_layout as layout

    spec = layout.Layout(
        photos=["a", "b", "c", "d"],
        width=160,
        height=64,
        columns=2,
        border=12,
        gap=12,
        background="#ffffff",
        style="masonry",
        fit="fit",
        format="jpg",
    )

    def unexpected(*args):
        pytest.fail("Invalid geometry should be refused before rendering")

    monkeypatch.setattr(layout.Image, "new", unexpected)
    # One tall frame leaves three frames sharing the other column.
    with pytest.raises(ValueError, match="space"):
        layout.compose(spec, [(1, 3), (2, 1), (2, 1), (2, 1)], unexpected)


def test_layout_geometry_and_prompts():
    from aos_photo.studio_layout import Layout, positions

    p = Layout(
        photos=["1", "2", "3"],
        width=900,
        height=1280,
        columns=2,
        border=42,
        gap=12,
        background="#ffffff",
        style="masonry",
        fit="fit",
        format="jpg",
    )
    masonry = list(positions(p, [(400, 600), (600, 400), (500, 400)]))
    assert sorted(b[0] for b in masonry) == [0, 1, 2]
    assert max(x + w for _, x, y, w, h in masonry) == 858
    assert max(y + h for _, x, y, w, h in masonry) == 1238
    assert [b[4] for b in masonry].count(1196) == 1
    for text in (
        "Create a masonry layout",
        "Create a 4:5 photo grid",
        "Resize this to 1080 x 1350",
        "Add white borders",
    ):
        assert planner.everyday(text)["intent"] == "layout"


def test_lineage_survives_undo_mixed_look_and_stale_proof(client, gallery, monkeypatch):
    from aos_engine import studio_lineage, studio_profiles
    from aos_engine.studio_edits import Changes
    from aos_photo import color_grading as color

    e = gallery
    svc = Changes(e, looks.Looks(e.root))
    mix = color.default_settings()
    mix["grain"]["amount"] = 6
    profile = studio_profiles.save(
        e.root,
        "Private style",
        0,
        {"changes": {"Exposure2012": 0.2}, "grade": mix},
        "Sample",
    )["id"]
    monkeypatch.setattr(e, "adjustment_proof", lambda *a, **kw: b"sample")

    def history():
        return client.get("/studio/a/history/0", headers=AUTH).json()

    def restore(seq):
        return svc.preview(
            "a", {"frame": "0", "scope": "frame", "control": "history", "revision": seq}
        )

    assert client.get("/studio/b/history/0", headers=AUTH).status_code == 409
    assert client.get("/studio/a/history/0").status_code == 401
    assert planner.everyday("What did you change in this photo?") == {
        "intent": "history"
    }
    assert planner.everyday("crop this to 4:5")["control"] == "crop"
    proof = svc.preview(
        "a",
        {
            "frame": "0",
            "scope": "group",
            "group": ["0", "1"],
            "control": "profile",
            "profileId": profile,
        },
    )
    assert not history()["events"]
    svc.commit("a", proof["token"])
    before = history()["events"][0]
    assert before["label"] == "Private style · v1 · 100%" and before["count"] == 2
    assert before["changes"] == ["Brightness +0.2", "Color and finish"]
    assert "Private" not in str(studio_lineage.overview(svc, "a", "0", external=True))
    assert "Private" not in str(studio_lineage.overview(svc, "a", "2"))
    svc = Changes(e, looks.Looks(e.root))
    another = svc.preview(
        "a", {"frame": "0", "scope": "frame", "changes": {"Exposure2012": 0.1}}
    )
    svc.commit("a", another["token"])
    other = e.prediction("1")["sliders"]
    token = restore(before["id"])["token"]
    assert e.prediction("0")["sliders"][0]["value"] == 0.3
    svc.commit("a", token)
    assert e.prediction("0")["sliders"][0]["value"] == 0
    assert color.load_sidecar(e.root, "a", "0")["grain"]["amount"] == 0
    assert e.prediction("1")["sliders"] == other
    assert history()["events"][0]["restore"]
    svc.commit("a", token, True)
    assert color.load_sidecar(e.root, "a", "0")["grain"]["amount"] == 6
    assert e.prediction("0")["sliders"][0]["value"] == 0.3
    assert history()["events"][0]["undo"]
    with pytest.raises(ValueError):
        svc.preview(
            "a",
            {
                "frame": "1",
                "scope": "frame",
                "control": "history",
                "revision": before["id"],
            },
        )
    with pytest.raises(ValueError):
        svc.preview(
            "a",
            {
                "frame": "0",
                "scope": "shoot",
                "control": "history",
                "revision": before["id"],
            },
        )
    token = restore(before["id"])["token"]
    e.db.execute("UPDATE predictions SET intensity=.5 WHERE frame_id='0'")
    with pytest.raises(ValueError):
        svc.commit("a", token)
    assert color.load_sidecar(e.root, "a", "0")["grain"]["amount"] == 6
    assert history()["outside"] and not any(v["available"] for v in history()["events"])
    assert len(history()["events"]) == 4


def test_history_only_retains_32_per_frame(client, gallery, monkeypatch):
    from aos_engine.studio_edits import Changes

    e = gallery
    svc = Changes(e, looks.Looks(e.root))
    monkeypatch.setattr(e, "adjustment_proof", lambda *a, **kw: b"sample")
    for _ in range(17):
        t = svc.preview(
            "a", {"frame": "0", "scope": "frame", "changes": {"Exposure2012": 0.1}}
        )["token"]
        svc.commit("a", t)
        svc.commit("a", t, True)
    assert len(client.get("/studio/a/history/0", headers=AUTH).json()["events"]) == 32
    e.db.execute("DELETE FROM frames WHERE id='0'")
    assert not e.db.query("SELECT frame FROM studio_lineage")


def test_delivery_intents_and_binding(client, gallery):
    from aos_photo import studio_delivery as delivery
    from aos_photo.export_presets import run_delivery

    e = gallery
    p = planner.everyday("Export the flagged photos as JPEGs named Ceremony-001 onward")
    assert p["scope"] == "shortlist"
    assert p["delivery"] == {
        "template": "Ceremony-{seq:03d}",
        "preset": "print",
        "edge": None,
        "start": 1,
    }
    assert (
        planner.everyday("Export this photo as a TIFF named 'Reception'")["delivery"][
            "preset"
        ]
        == "archive"
    )
    assert (
        planner.everyday("export reception photos as JPEGs")["section"] == "reception"
    )
    assert planner.everyday("export the selected images")["scope"] == "choose"
    assert planner.everyday("export all photos except rejects")["intent"] == "help"
    assert planner.everyday("rename the originals")["intent"] == "help"
    assert planner.everyday("export five-star photos named ../out")["intent"] == "help"
    assert delivery.command("Export XMPs for Lightroom") is None
    assert (
        delivery.command(
            "Export all photos as JPEGs named Summer starting at 34 at 1600px"
        )["delivery"]["start"]
        == 34
    )
    draft = client.post(
        "/studio/a/delivery", headers=AUTH, json={"scope": "group", "group": ["1", "0"]}
    ).json()
    assert [r["id"] for r in draft["frames"]] == ["0", "1"]
    folder = Path(draft["destination"])
    assert not folder.exists()
    for group in (["4"], ["0", "0"], ["0", "other"]):
        with pytest.raises(ValueError):
            delivery.prepare(e, "a", "group", None, group)
    body = {
        "studio_delivery": draft["review"],
        "preset_ids": ["xmp"],
        "frame_ids": ["0", "1"],
        "template": p["delivery"]["template"],
    }
    for invalid in (
        dict(body, frame_ids=["0"]),
        dict(body, studio_delivery=dict(draft["review"], folder="../other")),
    ):
        with pytest.raises(ValueError):
            delivery.verify(e, "a", invalid)
    result = run_delivery(e, "a", body)
    assert sorted(r.name for r in folder.iterdir()) == [
        "Ceremony-001.xmp",
        "Ceremony-002.xmp",
    ], result
    with pytest.raises(ValueError):
        run_delivery(e, "a", body)
    draft = delivery.prepare(e, "a", "shortlist", None)
    body.update(
        studio_delivery=draft["review"], frame_ids=[r["id"] for r in draft["frames"]]
    )
    e.db.execute("UPDATE frames SET pick=0 WHERE id='1'")
    denied = client.post("/shoots/a/export/delivery", headers=AUTH, json=body)
    assert denied.status_code == 400
    assert not Path(draft["destination"]).exists()


def test_delivery_chain_never_expands():
    flow = planner.everyday("Make this warmer then export as a JPEG named Ceremony-001")
    assert (
        flow["intent"] == "adjust"
        and flow["afterExport"]["template"] == "Ceremony-{seq:03d}"
    )
    for query in (
        "Make this warmer then export all the photos",
        "Make this warmer then export flagged photos",
        "Make this brighter then export reception photos",
        "Make this brighter and export except the first ones",
    ):
        assert planner.everyday(query)["intent"] == "help"


def test_export_receipts_require_frame_provenance(client, gallery):
    e = gallery
    assert planner.everyday("What did I export?") == {
        "intent": "history",
        "mode": "exports",
    }
    assert (
        planner.everyday("Rename my flagged photos to Morning-001")["scope"]
        == "shortlist"
    )
    for fields in (
        {},
        {"origins": ["1", "0"]},
        {"origins": ["0", "0"], "remaining": [["1", "web", None]]},
    ):
        job = e.create_job("export", "a")
        e.finish_job(
            job["id"],
            {"files": ["/private/names/A.jpg", "/private/names/B.jpg"], **fields},
        )
    receipts = client.get("/studio/a/history/0", headers=AUTH).json()["exports"]
    assert (
        len(receipts) == 1
        and receipts[0]["name"] == "B.jpg"
        and receipts[0]["index"] == 1
    )
    assert "private" not in str(receipts)
    assert not client.get("/studio/a/history/2", headers=AUTH).json()["exports"]


@pytest.mark.parametrize(
    "prompt,scope,section,strength",
    [
        ("Try my Pearl Light profile on the story at 50%", "story", None, 50),
        ("Apply the Pearl Light profile to my story", "story", None, 100),
        (
            "Use my Pearl Light profile on the reception photos",
            "group",
            "reception",
            100,
        ),
        ("Try profile Pearl Light on flagged photos", "shortlist", None, 100),
        (
            "Use Pearl Light profile at half strength on my five-star photos",
            "stars",
            None,
            50,
        ),
        ("Try Pearl Light on my story", "story", None, 100),
        ("Preview Pearl Light profile on this photo at 65%", "frame", None, 65),
    ],
)
def test_named_profile_keeps_scope_and_export(prompt, scope, section, strength):
    for with_export in (False, True):
        suffix = (
            " then export them as JPEGs named Wedding-007 at 1600px"
            if with_export
            else ""
        )
        result = json.loads(planner.plan({"prompt": prompt + suffix})["plan"])
        assert result["intent"] == "profiles" and result["mode"] == "use"
        assert result["scope"] == scope and result.get("section") == section
        assert result["strength"] == strength and result["name"] == "Pearl Light"
        if with_export:
            assert result["afterExport"] == {
                "template": "Wedding-{seq:03d}",
                "preset": "print",
                "start": 7,
                "edge": 1600,
            }
        else:
            assert "afterExport" not in result


@pytest.mark.parametrize(
    "request_text",
    [
        "Apply Pearl Light profile to all photos except the ceremony",
        "Apply Pearl Light profile to the reception and ceremony",
        "Apply Pearl Light profile on the story at 200%",
        "Try profile Pearl Light on flagged photos then export the entire shoot",
        "Try my Pearl Light profile on the story then export all photos",
        "Apply Pearl Light profile to my last 10 photos",
    ],
)
def test_profile_rejects_ambiguous_scope(request_text):
    result = json.loads(planner.plan({"prompt": request_text})["plan"])
    assert result["intent"] == "help" and "afterExport" not in result


def test_proposal_examples_are_scoped_live_and_do_not_consume_approval(
    client, gallery, monkeypatch
):
    e = gallery

    def render(frame_id, control, value, *args, **kwargs):
        buf = BytesIO()
        Image.new(
            "RGB", (60, 60), (255, 255, 255) if frame_id == "2" else (20, 50, 20)
        ).save(buf, "JPEG")
        return buf.getvalue()

    monkeypatch.setattr(e, "adjustment_proof", render)

    def adjust(action, **body):
        return client.post(
            "/studio/a/adjust", headers=AUTH, json={"action": action, **body}
        )

    body = {
        "frame": "0",
        "scope": "group",
        "group": ["0", "2", "3"],
        "changes": {"Exposure2012": 0.12},
        "sourceScope": "shortlist",
    }
    preview = adjust("preview", **body).json()
    assert preview["samples"] == ["0", "2"] and preview["skipped"]["protected"] == 1
    token = preview["token"]
    for bad in ["3", "1", "other"]:
        assert adjust("sample", token=token, frame=bad).status_code == 409
    assert adjust("histogram", token=token, frame="2").status_code == 409
    proof = adjust("sample", token=token, frame="2").json()
    assert proof["sample"] == "2" and proof["proposed"] == {"Exposure2012": 0.32}
    measured = adjust("histogram", token=token, frame="2").json()
    assert measured["bright"] == 100 and measured["baseline"]["RGB"] == [0, 0]
    assert adjust("histogram", token=token, frame="0").status_code == 409
    assert not e.db.query("SELECT * FROM studio_changes")
    e.db.execute("UPDATE frames SET pick=0 WHERE id='2'")
    assert adjust("apply", token=token, confirm=True).status_code == 409
    assert not e.db.query("SELECT * FROM studio_changes")
    assert adjust("preview", **body).status_code == 409
    e.db.execute("UPDATE frames SET pick=1 WHERE id='2'")
    token = adjust("preview", **body).json()["token"]
    assert adjust("sample", token=token, frame="2").is_success
    assert adjust("apply", token=token, confirm=True).is_success
    assert adjust("sample", token=token, frame="2").status_code == 409
    assert adjust("histogram", token=token, frame="2").status_code == 409
    assert e.prediction("1")["sliders"][0]["value"] == 0.1
    assert e.prediction("2")["sliders"][0]["value"] == 0.32
    assert adjust("undo", token=token, confirm=True).is_success
    assert e.prediction("2")["sliders"][0]["value"] == 0.2


def test_story_version_guards_start_and_commit(client, gallery, monkeypatch):
    from aos_engine.studio_edits import Changes
    from aos_photo.studio_actions import plan

    e = gallery
    monkeypatch.setattr(e, "adjustment_proof", lambda *a, **kw: b"photo")
    changes = Changes(e, looks.Looks(e.root))
    story.curate(e, "a", 4, 0)
    subset = ["0", "1"]
    request = {
        "scope": "group",
        "group": subset,
        "frame": "0",
        "changes": {"Exposure2012": 0.1},
        "sourceScope": "story",
        "storyVersion": 1,
    }
    token = changes.preview("a", request)["token"]
    plan(e, "a", "starter", "group", subset, "story", 1)
    story.curate(e, "a", 4, 1)
    with pytest.raises(ValueError, match="story changed"):
        changes.sample("a", token, "1")
    with pytest.raises(ValueError, match="story changed"):
        changes.commit("a", token)
    with pytest.raises(ValueError, match="story changed"):
        plan(e, "a", "starter", "group", subset, "story", 1)
    assert not e.db.query("SELECT * FROM studio_changes")


@pytest.mark.parametrize(
    "words, expected",
    [
        ("Push it a third of a stop", {"Exposure2012": 0.33}),
        ("Open up half a stop", {"Exposure2012": 0.5}),
        ("Pull it ⅔ stop", {"Exposure2012": -0.67}),
        ("-1/3 EV", {"Exposure2012": -0.33}),
        ("cool it by 400K", {"Temperature": -400}),
        (
            "Lift the shadows and pull the highlights",
            {"Shadows2012": 16, "Highlights2012": -18},
        ),
        (
            "Exp +⅓ EV, highlights −25, shadows +15, temp +250K, tint -3",
            {
                "Exposure2012": 0.33,
                "Highlights2012": -25,
                "Shadows2012": 15,
                "Temperature": 250,
                "Tint": -3,
            },
        ),
        (
            "Lower texture by 8 and reduce clarity by 5",
            {"Texture": -8, "Clarity2012": -5},
        ),
        ("+1/3EV, shadows +14", {"Exposure2012": 0.33, "Shadows2012": 14}),
        ("Push it 1/3 stop on just this one", {"Exposure2012": 0.33}),
    ],
)
def test_photographic_terms(words, expected):
    plan = json.loads(planner.plan({"prompt": words})["plan"])
    assert plan["intent"] == "adjust" and plan["scope"] == "frame"
    assert (plan.get("changes") or {plan["control"]: plan["delta"]}) == expected


@pytest.mark.parametrize(
    "words",
    [
        "exp +1/3 EV, tint +8, highlights -40",
        "exp +1/3 EV, dehaze +5",
        "WB 5100K",
        "exp +1/0 EV",
        "shadows +8, shadows -5",
        "push 2 stops",
        "just the dress is too bright",
        "exposure -15 K",
        "push it -0.2 EV",
        "exposure +0.35, sky only",
    ],
)
def test_incomplete_unsupported_or_ambiguous_requests_do_not_partially_edit(words):
    assert json.loads(planner.plan({"prompt": words})["plan"])["intent"] == "help"


def test_one_frame_refinement_preserves_other_treatments_and_undo(gallery, monkeypatch):
    from aos_engine import studio_profiles as store
    from aos_engine.studio_edits import Changes

    e = gallery
    c = Changes(e, looks.Looks(e.root))
    monkeypatch.setattr(e, "adjustment_proof", lambda *a, **kw: b"proof")
    look = store.save(
        e.root, "Open shade", 0, {"changes": {"Exposure2012": 0.2}}, "Test"
    )
    body = {
        "frame": "1",
        "scope": "group",
        "group": ["0", "1", "2"],
        "control": "profile",
        "profileId": look["id"],
        "strength": 50,
    }
    with pytest.raises(ValueError, match="exceed"):
        c.preview("a", dict(body, extras={"Exposure2012": 0.7}))
    for tweak in (
        {"4": {"Exposure2012": 0.1}},
        {"0": {"Temperature": 10}},
        {"0": {"Exposure2012": True}},
        {"1": {"Exposure2012": 0.75}},
        {"0": {"Exposure2012": -0.1}},
    ):
        with pytest.raises(ValueError):
            c.preview("a", dict(body, perPhoto=tweak))
    record = c.preview("a", dict(body, perPhoto={"1": {"Exposure2012": 0.33}}))
    assert record["after"] == 0.53
    assert c.sample("a", record["token"], "2")["after"] == 0.3

    def snapshot():
        return [e.prediction(str(n))["sliders"][0]["value"] for n in range(4)]

    original = snapshot()
    c.commit("a", record["token"])
    assert snapshot() == [0.1, 0.53, 0.3, 0.3]
    c.commit("a", record["token"], undo=True)
    assert snapshot() == original
    assert store.lookup(e.root, look["id"]) == {"changes": {"Exposure2012": 0.2}}


def test_detail_rendered_change_is_independent_of_tone_counts():
    from aos_engine.studio_detail import measure, pixel_change

    a = Image.new("RGB", (10, 10), (20, 100, 100))
    b = a.copy()
    b.putpixel((0, 0), (23, 100, 100))
    b.putpixel((0, 1), (20, 100, 109))
    assert measure(a) == measure(b)
    assert pixel_change(a, b) == {"meanAbsoluteRGB": 0.04, "percentChangedBy4": 1}
    assert pixel_change(a, a) == {"meanAbsoluteRGB": 0, "percentChangedBy4": 0}
    assert pixel_change(a, b.resize((9, 9))) is None


def test_detail_proofs_bind_the_displayed_region_and_never_approve(
    client, gallery, monkeypatch
):
    import base64

    from aos_engine.studio_detail import cut, oriented

    raw = Image.new("RGB", (120, 80), (28, 60, 69))
    raw.paste((255, 255, 255), (0, 0, 30, 40))
    exif = raw.getexif()
    exif[274] = 6
    exif[271] = "Test Maker"
    raw.save(gallery.root / "0.jpg", quality=100, exif=exif)
    area = {"left": 0.5, "top": 0, "right": 1, "bottom": 0.25}

    def read(action, **fields):
        return client.post(
            "/studio/a/detail",
            headers=AUTH,
            json={"action": action, "frame": "0", **fields},
        )

    def proof(_, control, value, **kw):
        assert control in ("Highlights2012", "Shadows2012", "Exposure2012")
        out = BytesIO()
        im = Image.new("RGB", (80, 120), (30, 60, 90))
        im.paste((255 + min(0, int(value)),) * 3, (40, 0, 80, 30))
        im.save(out, format="PNG")
        return out.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", proof)
    values = json.dumps(
        [
            {"name": k, "value": 0, "locked": False, "band_lo": -40, "band_hi": 40}
            for k in ("Highlights2012", "Shadows2012", "Exposure2012")
        ]
    )
    gallery.db.execute(
        "UPDATE predictions SET sliders_json=? WHERE frame_id='0'", (values,)
    )
    assert (
        client.post(
            "/studio/a/detail", json={"action": "open", "frame": "0"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/studio/b/detail", headers=AUTH, json={"action": "open", "frame": "0"}
        ).status_code
        == 409
    )
    original = read("open").json()
    assert original["width"] == 80 and original["height"] == 120
    assert 11 < original["meter"]["RGB"][1] < 14
    preview = base64.b64decode(original["image"])
    assert not Image.open(BytesIO(preview)).getexif()
    assert cut(oriented(preview), area).size == (40, 30)
    req = {"version": original["version"], "area": area, "end": "high"}
    for invalid in (
        None,
        {},
        dict(area, left=0.99),
        dict(area, right=2),
        dict(area, top=False),
        dict(area, bottom=0),
    ):
        assert read("measure", **{**req, "area": invalid}).status_code == 409
    assert read("locate", version="expired").status_code == 409
    assert read("locate", version=original["version"]).status_code == 200
    measured = read("measure", **req).json()
    assert measured["pixels"] == 1200 and measured["meter"]["RGB"][1] > 90
    assert measured["high"] and not measured["low"]
    assert Image.open(BytesIO(base64.b64decode(measured["high"]))).size == (40, 30)
    check = read("compare", **req).json()
    assert "control" in check, check
    assert check["control"] == "Highlights2012" and [
        r["delta"] for r in check["options"]
    ] == [-15, -30]
    assert not any(r["high"] for r in check["options"])
    assert check["options"][0]["change"]["percentChangedBy4"] > 95
    assert all(r["whole"]["pixels"] == original["pixels"] for r in check["options"])
    for end, direction in (("high", -1), ("low", 1)):
        trial = read("compare", **dict(req, end=end, control="Exposure2012")).json()
        assert trial["control"] == "Exposure2012"
        assert [r["delta"] for r in trial["options"]] == [
            direction * 0.1,
            direction * 0.33,
        ]
    assert read("compare", **req, control="Shadows2012").status_code == 409
    assert (
        read(
            "review",
            **req,
            control="Exposure2012",
            delta=-0.1,
            render=check["options"][0]["render"],
        ).status_code
        == 409
    )
    a = check["options"][0]
    assert read("review", **req, delta=-30, render=a["render"]).status_code == 409
    assert read("review", **req, delta=-15, render="bad").status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_changes")
    staged = read("review", **req, delta=-15, render=a["render"]).json()
    assert staged["frames"] == ["0"]
    token = staged["token"]
    proposed = read("open", token=token).json()
    assert not proposed["editable"] and proposed["source"] == "Proposed edit"
    selected = {**req, "token": token, "version": proposed["version"]}
    assert read("measure", **selected).json()["meter"]["RGB"][1] == 0
    assert read("locate", **selected).status_code == 200
    assert read("compare", **selected).status_code == 409
    assert read("review", **selected, delta=-15, render=a["render"]).status_code == 409
    assert read("open", token=token, frame="1").status_code == 409
    assert gallery.prediction("0")["sliders"][0]["value"] == 0

    def commit(action):
        return client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": action, "token": token, "confirm": True},
        )

    assert (
        commit("apply").is_success
        and gallery.prediction("0")["sliders"][0]["value"] == -15
    )
    assert read("open", token=token).status_code == 409
    assert read("measure", **req).status_code == 409
    assert (
        commit("undo").is_success
        and gallery.prediction("0")["sliders"][0]["value"] == 0
    )


def test_detail_rejects_stale_render_and_unedited_trials(client, gallery):
    def read(action, **data):
        return client.post(
            "/studio/a/detail",
            headers=AUTH,
            json={"frame": "0", "action": action, **data},
        )

    gallery.db.execute("delete from predictions where frame_id='0'")
    first = read("open").json()
    assert first["source"] == "Camera preview" and not first["editable"]
    req = {
        "area": {"left": 0, "top": 0, "right": 1, "bottom": 1},
        "version": first["version"],
        "end": "low",
    }
    assert read("measure", **req).is_success
    assert read("compare", **req).status_code == 409
    Image.new("RGB", (420, 330), "black").save(gallery.root / "0.jpg")
    assert read("measure", **req).status_code == 409
    assert not gallery.db.query("select * from studio_changes")


def lighting_fixture(gallery):
    # Stable, textured scene. The first frame is brighter and the last is rejected.
    import numpy as np

    def scene(value):
        x, y = np.meshgrid(np.arange(288), np.arange(216))
        light = 98 + value + np.sin(x / 26) * 38 + np.cos(y / 24) * 22
        return Image.fromarray(
            np.stack([light + 3, light, light - 18], -1).astype("uint8")
        )

    for i in range(5):
        scene(28 if not i else 0).save(gallery.root / f"{i}.jpg", quality=96)
    return scene


def test_lighting_comparison_preview_is_bound_to_all_sources_and_undoable(
    client, gallery, monkeypatch
):
    scene = lighting_fixture(gallery)
    before = gallery.db.query(
        "SELECT frame_id,sliders_json FROM predictions ORDER BY frame_id"
    )

    def render(_, control, value, **kw):
        assert control == "Exposure2012" and value in (-0.2, -0.35, -0.5)
        out = BytesIO()
        scene({-0.2: 16, -0.35: 6, -0.5: -18}[value]).save(out, format="JPEG")
        return out.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", render)
    url = "/studio/a/lighting"
    assert (
        client.post(url, json={"action": "scan", "scope": "shoot"}).status_code == 401
    )

    def ask(action, **kw):
        return client.post(url, headers=AUTH, json=dict(action=action, **kw))

    assert ask("scan", scope="everything").status_code == 409
    key = ask("scan", scope="shoot").json()["job_id"]
    for _ in range(100):
        job = gallery.get_job(key)
        if job["status"] != "running":
            break
        time.sleep(0.01)
    assert job["status"] == "done", job
    result = job["result"]
    assert result["total"] == 5 and result["compared"] == 4 and result["skipped"] == 1
    assert len(result["checks"]) == 1 and result["checks"][0]["support"] == 3
    args = {"job": key, "index": 0}
    assert ask("open", job=key, index=-1).status_code == 409
    assert ask("open", swap=True, **args).status_code == 409
    assert (
        client.post(
            "/studio/other/lighting", headers=AUTH, json=dict(action="open", **args)
        ).status_code
        == 409
    )
    current = ask("open", **args).json()
    assert current["delta"] == -0.2 and current["frames"][0]["id"] == "0"
    trial = ask("try", **args).json()
    assert 0 < trial["after"] < trial["before"]
    assert trial["tested"] == 3 and trial["delta"] == -0.35 and trial["preferred"]
    assert ask("review", render=trial["render"], slot=0, **args).status_code == 409
    args["slot"] = trial["slot"]
    assert ask("review", render="old", **args).status_code == 409
    proof = ask("review", render=trial["render"], **args).json()
    assert proof["frames"] == ["0"]
    assert (
        gallery.db.query(
            "SELECT frame_id,sliders_json FROM predictions ORDER BY frame_id"
        )
        == before
    )

    def change(action):
        return client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": action, "token": proof["token"], "confirm": True},
        )

    assert change("apply").is_success
    assert ask("try", **args).status_code == 409
    assert change("undo").is_success
    assert (
        gallery.db.query(
            "SELECT frame_id,sliders_json FROM predictions ORDER BY frame_id"
        )
        == before
    )
    fid = current["frames"][1]["id"]
    scene(15).save(gallery.root / f"{fid}.jpg")
    assert ask("open", **args).status_code == 409


def test_lighting_source_separation_and_cancellation(gallery):
    from aos_engine import studio_sequence as seq

    lighting_fixture(gallery)

    def run(**kw):
        return seq.scan(gallery, "a", "shoot", **kw)

    def stop(i, n):
        if i == 2:
            raise ValueError("Cancelled")

    with pytest.raises(ValueError, match="Cancelled"):
        run(progress=stop)
    with pytest.raises(ValueError):
        run(ids=["0", "0"])
    with pytest.raises(ValueError):
        run(ids=["0", "out_of_scope"])
    assert run(ids=["0", "1"])["checks"][0]["pair"]
    gallery.db.execute("UPDATE frames SET camera='B' WHERE id='0'")
    assert not run()["checks"]
    gallery.db.execute("UPDATE frames SET camera=NULL WHERE id='0'")
    gallery.db.execute("UPDATE predictions SET after_path=NULL WHERE frame_id='0'")
    result = run()
    assert not result["checks"] and result["missing"] == 1
    gallery.db.execute("DELETE FROM predictions WHERE frame_id='0'")
    result = run()
    assert result["camera"] == 1 and result["edited"] == 3 and not result["checks"]
    assert seq.scan(gallery, "a", "stars")["total"] == 0


def test_lighting_matches_real_spatial_structure_and_separates_color(gallery):
    import numpy as np

    from aos_engine import studio_sequence as seq

    scene = lighting_fixture(gallery)
    r = np.array(scene(0))
    for color, axis in [([18, 0, -18], "warmth"), ([12, -9, 9], "tint")]:
        Image.fromarray((r + color).astype("uint8")).save(
            gallery.root / "0.jpg", quality=96
        )
        issue = seq.scan(gallery, "a", "shoot")["checks"][0]
        assert issue["axis"] == axis and issue["difference"] > 0
    scene(25).transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(gallery.root / "0.jpg")
    assert not seq.scan(gallery, "a", "shoot")["checks"]
    scene(26).convert("L").save(gallery.root / "0.jpg")
    assert not seq.scan(gallery, "a", "shoot")["checks"]


def test_sequence_small_pan_reciprocal_trial_and_stale_reference(client, gallery):
    import numpy as np

    from aos_engine import studio_sequence as seq

    scene = lighting_fixture(gallery)
    a = gallery.root / "0.jpg"
    b = gallery.root / "1.jpg"
    # A few percent horizontal motion, plus a genuine color difference.
    pan = np.roll(np.array(scene(0)), 8, axis=1)
    Image.fromarray((pan + [17, 0, -19]).astype("uint8")).save(a, quality=98)
    color = seq.describe(a.read_bytes())
    neutral = seq.describe(b.read_bytes())
    for first, second, sign in ((color, neutral, 1), (neutral, color, -1)):
        diff = seq.difference(first, second)
        assert diff is not None and diff[0][2] * sign > 7
    scope = seq.scan(gallery, "a", "shoot", ids=["0", "1"])
    assert len(scope["checks"]) == 1 and scope["checks"][0]["pair"]
    j = gallery.create_job("studio-lighting", "a")["id"]
    gallery.finish_job(j, scope)

    def get(swap):
        return client.post(
            "/studio/a/lighting",
            headers=AUTH,
            json={"action": "open", "index": 0, "job": j, "swap": swap},
        )

    left, right = get(False).json(), get(True).json()
    assert left["control"] == right["control"] == "Temperature"
    assert (
        left["delta"] == -right["delta"]
        and left["frames"][0]["id"] == right["frames"][1]["id"]
    )
    scene(20).save(b)
    assert get(False).status_code == get(True).status_code == 409


def test_lighting_agent_returns_only_authorized_previews_and_no_proposal(
    client, gallery, monkeypatch
):
    import base64

    scene = lighting_fixture(gallery)

    def renderer(fid, control, value, **_):
        assert control == "Exposure2012"
        buf = BytesIO()
        im = scene(6 if value < 0 else 20)
        exif = im.getexif()
        exif[271] = "Private make"
        im.save(buf, format="JPEG", exif=exif)
        return buf.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", renderer)
    before = gallery.db.query(
        "select frame_id,sliders_json from predictions order by frame_id"
    )
    link = client.post(
        "/studio/agents",
        headers=AUTH,
        json={
            "action": "connect",
            "shoot": "a",
            "details": True,
            "previews": True,
            "confirm": True,
        },
    )
    assert link.is_success
    ticket = json.loads((gallery.root / "Studio session.json").read_text())["ticket"]

    def agent(name, **args):
        return client.post(
            "/studio-agent",
            headers={"X-Studio-Session": ticket},
            json={"name": name, "arguments": args},
        )

    ids = [
        r["photo"]
        for r in agent("list_photos", selection="shoot", offset=0, limit=5).json()[
            "photos"
        ]
    ]
    result = agent("audit_lighting", photos=ids, view="catalog").json()
    assert result["read"] == 4 and result["skipped"] == 1
    group = [r["photo"] for r in result["checks"][0]["frames"]]
    assert group[0] == ids[0] and len(group) == 3
    assert agent("preview_lighting", photos=group, axis="warmth").status_code == 409
    assert (
        agent("preview_lighting", photos=group[::-1], axis="light").status_code == 409
    )
    assert (
        agent("preview_lighting", photos=group + [ids[4]], axis="light").status_code
        == 400
    )
    proof = agent("preview_lighting", photos=group, axis="light").json()
    assert not proof["applied"] and proof["tested"] == 3 and proof["preferred"]
    assert proof["order"] == ["current", "trial", *group[1:]]
    assert proof["photo"] == group[0]
    assert len(proof["_images"]) == 4
    for encoded in proof.pop("_images"):
        with Image.open(BytesIO(base64.b64decode(encoded))) as im:
            assert not im.getexif() and max(im.size) <= 576
    assert not any(
        k in json.dumps(proof)
        for k in (
            "filename",
            "prediction_id",
            "_originals",
            "token",
            "/private",
            "0.jpg",
        )
    )
    assert not client.get("/studio/agents", headers=AUTH).json()["pending"]
    assert before == gallery.db.query(
        "select frame_id,sliders_json from predictions order by frame_id"
    )
    assert client.post(
        "/studio/agents", headers=AUTH, json={"action": "disconnect"}
    ).is_success
    assert agent("preview_lighting", photos=group, axis="light").status_code == 403


@pytest.fixture
def face_light(gallery, monkeypatch):
    from aos_engine import local_masks
    from aos_engine import studio_face_light as light

    box = {"left": 0.25, "top": 0.25, "right": 0.75, "bottom": 0.75}
    monkeypatch.setattr(light, "regions", lambda im: [box])
    monkeypatch.setattr(
        local_masks, "detect_mask_faces", lambda pixels: [(100, 80, 210, 165)]
    )

    def photo(value=40, background=205):
        im = Image.new("RGB", (420, 330), (background,) * 3)
        im.paste((value,) * 3, (100, 76, 320, 254))
        return im

    for i, v in enumerate([40, 249, 125, 125, 4]):
        photo(v).save(gallery.root / f"{i}.jpg", quality=97)

    def render(fid, control, value, *args, **kwargs):
        buf = BytesIO()
        result = (
            photo(48 if value < 0.7 else 53)
            if control == "studio_local"
            else photo(238)
        )
        result.save(buf, format="JPEG", quality=97)
        return buf.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", render)
    return light


def test_face_light_same_photo_no_skin_target_or_assumed_background(face_light):
    empty = Image.new("RGB", (220, 200), (44, 38, 27))
    assert face_light.inspect_image(empty, "all")[-1] is None
    assert (
        face_light.surround(empty, [{"top": 0, "left": 0, "bottom": 1, "right": 1}])
        is None
    )
    # The dark subject is well separated from a bright environment.
    empty.paste((208,) * 3, (0, 0, 220, 46))
    assert face_light.inspect_image(empty, "all")[-1][-1] == "backlight"
    assert face_light.inspect_image(empty, "bright")[-1] is None
    # A bright edge outside the inner ellipse does not count as a clipped face.
    empty = Image.new("RGB", (200, 200), "white")
    empty.paste((133,) * 3, (59, 59, 141, 141))
    assert face_light.inspect_image(empty, "all")[-1] is None
    red = Image.new("RGB", (200, 200), (255, 224, 210))
    assert face_light.inspect_image(red, "all")[-1][-1] == "red"


def test_face_light_requires_support_for_fallback_and_ignores_edge_boxes(monkeypatch):
    from types import SimpleNamespace

    from aos_engine import studio_face_light as light

    def detection(x):
        return SimpleNamespace(
            backend="yunet", bbox=(x, 0.2, 0.24, 0.35), roll=0, yaw=0
        )

    base = Image.new("RGB", (200, 200))
    found = iter(
        [
            [detection(0.13)],
            [detection(0.13)],
            [detection(0.13)],
            [detection(0.63)],
            [detection(0)],
            [detection(0.76)],
            None,
        ]
    )
    monkeypatch.setattr(light.studio_sight.faces, "detect_faces", lambda _: next(found))
    assert light.regions(base) == []
    assert len(light.regions(base)) == 1
    assert light.regions(base) == []
    assert light.regions(base) is None


def test_face_light_scopes_unavailable_and_separate_sources(
    gallery, face_light, monkeypatch
):
    def check(scope="shoot", kind="all", **kw):
        return face_light.scan(gallery, "a", scope, kind, **kw)

    report = check()
    assert report["measured"] == 4 and report["skipped"] == 1
    assert {s["id"] for s in report["checks"]} == {"0", "1"}
    assert check("stars")["read"] == 0
    assert check("edited", "bright")["checks"][0]["reason"] == "white"
    assert check("shortlist", "shade")["checks"][0]["reason"] == "backlight"
    with pytest.raises(ValueError):
        check(ids=["0", "0"])
    with pytest.raises(ValueError):
        check(kind="everything")
    with pytest.raises(ValueError):
        check("story", ids=["0"])
    gallery.db.execute("DELETE FROM predictions WHERE frame_id='0'")
    gallery.db.execute("UPDATE predictions SET after_path=NULL WHERE frame_id='1'")
    assert check()["missing"] == 1 and check()["checks"][0]["source"] == "camera"
    assert not check()["checks"][0]["editable"]
    assert not check("edited")["checks"]

    def stop(i, n):
        if i == 2:
            raise ValueError("Cancelled")

    with pytest.raises(ValueError, match="Cancelled"):
        check(progress=stop)
    monkeypatch.setattr(face_light, "regions", lambda im: None)
    assert check()["unavailable"] == 3 and check()["measured"] == 0
    assert not gallery.db.query("select * from studio_changes")


def test_face_light_tradeoffs_guard_group_and_highlights(face_light):
    base = {"median": 32, "bright": 0, "dark": 0, "red": 0}
    other = {**base, "median": 160}
    trial = {**base, "median": 40}
    m = {k: [0, 0] for k in ("Red", "Green", "Blue", "RGB")}

    def test(after, changed=m):
        return face_light._grade(
            "backlight", 0, [base, other], [trial, after], m, changed
        )[1]

    assert test(other)["preferred"]
    assert test({**other, "median": 174})["caution"] == "faces"
    assert test({**other, "bright": 2})["caution"] == "faces"
    assert test(other, {**m, "Red": [0, 1.2]})["caution"] == "highlights"
    assert test(other, {**m, "RGB": [0, 0.32]})["caution"] == "highlights"


def test_face_light_approval_is_bound_to_job_scope_original_and_proof(
    client, gallery, face_light
):
    url = "/studio/a/lighting"

    def call(action, **args):
        return client.post(url, headers=AUTH, json=dict(action=action, **args))

    assert call("scan", scope="shoot", faces="any").status_code == 409
    job = call("scan", scope="shortlist", faces="shade").json()["job_id"]
    for _ in range(200):
        info = gallery.get_job(job)
        if info["status"] != "running":
            break
        time.sleep(0.01)
    assert info["status"] == "done" and len(info["result"]["checks"]) == 1
    args = {"index": 0, "job": job}
    assert call("open", swap=True, **args).status_code == 409
    opened = call("open", **args).json()
    assert opened["id"] == "0" and opened["crop"]

    def redirect(fid, **extra):
        return client.post(
            "/studio/a/detail",
            headers=AUTH,
            json={"action": "open", "frame": fid, "lighting": args, **extra},
        )

    assert redirect("0").json()["editable"]
    assert redirect("1").status_code == 409
    assert redirect("0", token="other").status_code == 409
    assert redirect("0", storyProof="other").status_code == 409
    trial = call("try", **args).json()
    assert trial["preferred"] and trial["control"] == "subject" and trial["tested"] == 2
    guard = {k: trial[k] for k in ("control", "delta", "render")}
    for key, value in (("delta", 0.45), ("control", "background"), ("render", "old")):
        assert call("review", **args, **{**guard, key: value}).status_code == 409
    assert not gallery.db.query("select * from studio_changes")
    proof = call("review", **args, **guard).json()
    assert proof["local"] and proof["frames"] == ["0"]

    def change(action):
        return client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": action, "confirm": True, "token": proof["token"]},
        )

    assert change("apply").is_success
    assert (
        len(gallery.db.query("select * from predictions where local_json is not null"))
        == 1
    )
    assert call("open", **args).status_code == 409
    assert change("undo").is_success
    assert not gallery.db.query(
        "select * from predictions where local_json is not null"
    )
    gallery.db.execute("update frames set pick=0 where id='0'")
    assert call("try", **args).status_code == 409
    assert redirect("0").status_code == 409


def test_face_light_agent_limits_and_read_only(client, gallery, face_light, request):
    def connect(previews):
        client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "shoot": "a",
                "details": True,
                "previews": previews,
                "confirm": True,
            },
        ).raise_for_status()
        ticket = json.loads((gallery.root / "Studio session.json").read_text())[
            "ticket"
        ]

        def run(name, **args):
            return client.post(
                "/studio-agent",
                headers={"X-Studio-Session": ticket},
                json={"name": name, "arguments": args},
            )

        ids = [
            f["photo"]
            for f in run("list_photos", selection="shoot", offset=0, limit=5).json()[
                "photos"
            ]
        ]
        return run, ids

    agent, ids = connect(False)
    assert (
        agent("propose_face_light_set", mode="shade", photos=ids[:2]).status_code == 403
    )
    assert (
        agent("audit_face_light", view="catalog", mode="all", photos=ids).status_code
        == 403
    )
    assert (
        agent(
            "preview_face_light", method="auto", mode="shade", photos=ids[:1]
        ).status_code
        == 403
    )
    agent, ids = connect(True)
    assert (
        agent("audit_face_light", view="story", mode="shade", photos=ids).status_code
        == 409
    )
    report = agent(
        "audit_face_light",
        view="catalog",
        mode="shade",
        photos=[ids[0], ids[2], ids[4]],
    ).json()
    assert report["read"] == 2 and report["skipped"] == 1
    assert [r["photo"] for r in report["checks"]] == [ids[0]]
    assert not any(
        k in json.dumps(report)
        for k in ("version", "rank", "_images", "filename", "0.jpg")
    )
    assert (
        agent(
            "preview_face_light", method="auto", mode="shade", photos=ids[:2]
        ).status_code
        == 400
    )
    assert (
        agent(
            "preview_face_light", method="auto", mode="shade", photos=ids[2:3]
        ).status_code
        == 409
    )
    result = agent(
        "preview_face_light", method="auto", mode="shade", photos=ids[:1]
    ).json()
    assert (
        agent(
            "preview_face_light", method="sliders", mode="shade", photos=ids[:1]
        ).status_code
        == 409
    )
    assert result["localOnly"] and not result["applied"] and len(result["_images"]) == 2
    assert not any(
        k in result
        for k in ("id", "render", "rank", "frame", "token", "version", "path")
    )
    assert client.get("/studio/agents", headers=AUTH).json()["pending"] == []
    assert not gallery.db.query("select * from studio_changes")
    call, _ = request.getfixturevalue("lit_run")()
    audit = lambda group: agent(
        "audit_face_light", view="catalog", mode="shade", photos=group
    ).json()
    assert audit(ids[:2])["checks"][0]["similar"] == ids[1:2]
    for invalid in [[], ids * 15, ids[:1] * 2, ids, ["unknown"]]:
        assert (
            agent("propose_face_light_set", mode="all", photos=invalid).status_code
            >= 400
        )
    assert (
        agent(
            "propose_face_light_set", mode="shade", photos=ids[:2], confirm=True
        ).status_code
        >= 400
    )
    assert agent("propose_face_light_set", mode="shade", photos=ids[:2]).json() == {
        "queued": True,
        "applied": False,
    }
    queued = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    reviewed = client.post(
        "/studio/agents",
        headers=AUTH,
        json={"action": "review", "shoot": "a", "id": queued["id"]},
    ).json()
    assert (
        reviewed["group"] == ["0", "1"]
        and reviewed["intent"] == "faceSet"
        and reviewed["mode"] == "shade"
    )
    assert "care" not in reviewed
    assert agent("propose_face_light_set", mode="faceBrush", photos=ids[:2]).json() == {
        "queued": True,
        "applied": False,
    }
    brush = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    assert brush["care"] == "face"
    reviewed = client.post(
        "/studio/agents",
        headers=AUTH,
        json={"action": "review", "shoot": "a", "id": brush["id"]},
    ).json()
    assert reviewed["group"] == ["0", "1"] and reviewed["intent"] == "faceSet"
    assert reviewed["mode"] == "shade" and reviewed["care"] == "face"
    assert agent("propose_face_light_set", mode="faceDim", photos=ids[:2]).json() == {
        "queued": True, "applied": False,
    }
    brush = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    assert brush["care"] == "faceDim"
    request = {"action": "review", "shoot": "a", "id": brush["id"]}
    dim = client.post("/studio/agents", headers=AUTH, json=request).json()
    assert dim["mode"] == "bright" and dim["care"] == "faceDim" and dim["group"] == ["0","1"]
    assert not gallery.db.query("select * from studio_changes")
    assert not audit(ids[:1])["checks"][0]["similar"]
    token = call("keep", indices=[0], confirm=True).json()["receipt"]
    updated = audit(ids)
    assert updated["kept"] == ids[:1]
    assert ids[0] not in json.dumps(updated["checks"])
    assert not any(
        name in json.dumps(updated)
        for name in ("stamp", "receipt", token, "version", "filename")
    )
    assert (
        agent(
            "preview_face_light", method="auto", mode="shade", photos=ids[:1]
        ).status_code
        == 409
    )
    assert client.get("/studio/agents", headers=AUTH).json()["pending"] == []
    client.post(
        "/studio/agents", headers=AUTH, json={"action": "disconnect"}
    ).raise_for_status()
    assert (
        agent(
            "preview_face_light", method="auto", mode="shade", photos=ids[:1]
        ).status_code
        == 403
    )


def test_face_light_alternatives_and_local_proof_guard(
    gallery, face_light, monkeypatch
):
    from aos_engine import studio_edits

    sliders = json.loads(
        gallery.db.query_one(
            "select sliders_json as s from predictions where frame_id='0'"
        )["s"]
    )
    sliders.append(dict(sliders[0], name="Shadows2012", band_lo=-100, band_hi=100))
    gallery.db.execute(
        "update predictions set sliders_json=? where frame_id='0'",
        (json.dumps(sliders),),
    )
    changes = studio_edits.Changes(gallery, looks.Looks(gallery.root))

    def render(fid, control, value, *args, **kwargs):
        image = Image.new("RGB", (420, 330), (205,) * 3)
        brightness = 48 if control == "studio_local" else 50
        image.paste((brightness,) * 3, (100, 76, 320, 254))
        stream = BytesIO()
        image.save(stream, format="JPEG", quality=97)
        return stream.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", render)
    report = face_light.scan(gallery, "a", "edited", "shade")
    item = report["checks"][0]
    result = face_light.resolve(changes, "a", report, item, {"action": "try"})
    assert result["tested"] == 4
    choices = {v["control"]: v for v in (result, result["alternative"])}
    assert set(choices) == {"subject", "Shadows2012"}
    assert not changes.pending
    for key, v in choices.items():
        guard = {
            "action": "review",
            "render": v["render"],
            "control": key,
            "delta": v["delta"],
        }
        proof = face_light.resolve(changes, "a", report, item, guard)
        assert proof["frames"] == ["0"]
        assert bool(proof.get("local")) == (key == "subject")
    with pytest.raises(ValueError, match="rendered edit changed"):
        changes.preview(
            "a",
            {"frame": "0", "scope": "frame", "control": "subject", "delta": 0.45},
            expected="other",
        )
    assert not gallery.db.query("select * from studio_changes")


def test_face_light_proof_stays_separate_when_checking_another_area(
    gallery, client, face_light
):
    story.curate(gallery, "a", 4, 0)
    paths = {str(i): gallery.root / f"{i}.jpg" for i in range(4)}
    story.bind_proofs(gallery, "a", 1, "Proof", paths)
    report = face_light.scan(gallery, "a", "story", "shade")
    assert len(report["checks"]) == 1
    assert not report["checks"][0]["editable"]
    job = gallery.create_job("studio-lighting", "a")["id"]
    gallery.finish_job(job, report)
    body = {"action": "open", "frame": "0", "lighting": {"job": job, "index": 0}}
    Image.new("RGB", (420, 330), "white").save(paths["0"])
    opened = client.post("/studio/a/detail", headers=AUTH, json=body).json()
    assert not opened["editable"] and opened["source"] == "Saved story proof"
    assert opened["meter"]["RGB"][1] < 5
    assert (
        client.post(
            "/studio/a/lighting",
            headers=AUTH,
            json={"action": "try", "job": job, "index": 0},
        ).status_code
        == 409
    )


@pytest.fixture
def lit_run(client, gallery, face_light):
    gallery.db.execute(
        "update frames set camera='Body A',lens='Prime',captured_at='2025-08-20T17:00:00'"
    )
    for i in [1, 2, 3]:
        (gallery.root / f"{i}.jpg").write_bytes((gallery.root / "0.jpg").read_bytes())
    gallery.db.execute("update frames set camera='Body B' where id='2'")
    gallery.db.execute(
        "update frames set captured_at='2025-08-20T17:02:01' where id='3'"
    )

    def scan(scope="shortlist"):
        report = face_light.scan(gallery, "a", scope, "shade")
        job = gallery.create_job("studio-lighting", "a")["id"]
        gallery.finish_job(job, report)

        def call(action, index=0, **kwargs):
            return client.post(
                "/studio/a/lighting",
                headers=AUTH,
                json=dict(action=action, job=job, index=index, **kwargs),
            )

        return call, report

    return scan


def test_light_keep_group_reversible_local_and_scoped(gallery, lit_run):
    call, report = lit_run()
    assert len(report["checks"]) == 4
    assert [item["similar"] for item in report["checks"]] == [[1], [0], [], []]
    assert [i["index"] for i in call("similar").json()["photos"]] == [0, 1]
    original = gallery.db.query("SELECT * FROM predictions")
    frames = gallery.db.query("SELECT * FROM frames")
    for indices in (
        [],
        [True],
        [1, 0],
        [0, 0],
        [0, 2],
        [0, 3],
        [0, -1],
        [0, "1"],
        [0, 5],
        None,
    ):
        assert call("keep", confirm=True, indices=indices).status_code == 409
    assert call("keep", confirm=1, indices=[0]).status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_light_kept")
    args = {"confirm": True, "indices": [0, 1]}
    receipt = call("keep", **args).json()["receipt"]
    other, saved = lit_run("edited")
    assert [c["kept"] for c in saved["checks"]] == [receipt, receipt, None, None]
    assert other("open").json()["kept"] == receipt
    assert call("try").status_code == 409 and other("similar").status_code == 409
    assert call("keep", **args).status_code == 409
    assert call("restore", receipt="stale", **args).status_code == 409
    assert other(
        "restore", index=1, indices=[1], confirm=True, receipt=receipt
    ).is_success
    assert call("restore", receipt=receipt, **args).status_code == 409
    assert call("open").json()["kept"] == receipt
    assert call("restore", indices=[0], confirm=True, receipt=receipt).is_success
    next_receipt = call("keep", **args).json()["receipt"]
    assert receipt != next_receipt
    assert call("restore", receipt=receipt, **args).status_code == 409
    assert call("restore", receipt=next_receipt, **args).is_success
    assert not gallery.db.query("SELECT * FROM studio_light_kept")
    assert call("try").json()["preferred"]
    assert gallery.db.query("SELECT * FROM predictions") == original
    assert gallery.db.query("SELECT * FROM frames") == frames
    assert not gallery.db.query("SELECT * FROM studio_changes")


def test_light_keep_invalidates_changed_pixels_recipe_and_scope(gallery, lit_run):
    call, _ = lit_run()
    args = {"confirm": True, "indices": [0, 1]}
    gallery.db.execute("update frames set pick=0 where id='1'")
    assert call("keep", **args).status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_light_kept")
    gallery.db.execute("update frames set pick=1 where id='1'")
    token = call("keep", **args).json()["receipt"]
    gallery.db.execute("update frames set rating=5 where id='0'")
    assert lit_run("stars")[1]["checks"][0]["kept"] == token
    gallery.db.execute("update predictions set intensity=.8 where frame_id='0'")
    file = gallery.root / "1.jpg"
    with Image.open(file) as im:
        im = im.copy()
    im.paste((100, 80, 70), (0, 0, 20, 20))
    im.save(file)
    _, changed = lit_run()
    assert len(changed["checks"]) == 4
    assert not any(r["kept"] for r in changed["checks"])
    assert call("restore", receipt=token, **args).status_code == 409
    gallery.db.execute("delete from frames where id='0'")
    assert [
        r["frame_id"] for r in gallery.db.query("select * from studio_light_kept")
    ] == ["1"]


def test_light_keep_respects_saved_proof_and_catalog_separately(gallery, lit_run):
    paths = {str(i): gallery.root / f"{i}.jpg" for i in range(4)}
    story.curate(gallery, "a", 2, 0)
    story.bind_proofs(gallery, "a", 1, "Proof", paths)
    call, _ = lit_run("story")
    token = call("keep", indices=[0], confirm=True).json()["receipt"]
    assert lit_run("story")[1]["checks"][0]["kept"] == token
    assert all(not r["kept"] for r in lit_run("edited")[1]["checks"])
    assert call("restore", indices=[0], confirm=True, receipt=token).is_success


def test_lighting_detector_change_refuses_the_old_group(
    lit_run, monkeypatch, face_light, gallery
):
    call, _ = lit_run()
    # Position, number of faces and all display readings can stay identical when
    # a detector moves a fraction of a pixel. The marked region still changed.
    monkeypatch.setattr(
        face_light,
        "regions",
        lambda image: [{"left": 0.250001, "top": 0.25, "right": 0.75, "bottom": 0.75}],
    )
    assert call("open").status_code == 409
    assert call("keep", indices=[0, 1], confirm=True).status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_light_kept")


def test_lighting_groups_are_direct_bounded_and_have_no_skin_signal():
    import numpy as np

    from aos_engine import studio_light_review as light

    checks = []
    scenes = {}
    for i in range(15):
        checks.append({"id": i, "reason": "black" if i == 11 else "backlight"})
        scenes[i] = (
            {
                "source": "story" if i == 12 else "edit",
                "camera": "A",
                "lens": "L",
                "time": None if i == 13 else i,
            },
            np.full(11, 100.0 if i < 10 else 152.0),
        )
    scenes[14][0]["camera"] = None
    light.relate(checks, scenes)
    assert checks[0]["similar"] == [1, 2, 3, 4, 5]
    assert all(len(c["similar"]) <= 5 for c in checks)
    assert all(not c["similar"] for c in checks[10:])
    box = {"left": 0.25, "top": 0.25, "right": 0.75, "bottom": 0.75}
    a = Image.new("L", (256, 256), 120)
    b = a.copy()
    b.paste(0, (64, 64, 192, 192))
    assert np.array_equal(light.context(a, [box]), light.context(b, [box]))


def test_lighting_review_does_not_link_equal_luma_opposite_casts():
    from aos_engine import studio_light_review as light

    info = {"time": 10, "camera": "A", "lens": "L", "source": "edit"}
    images = [
        Image.new("RGB", (120, 120), tone)
        for tone in ((160, 135, 92), (99, 150, 174), (159, 135, 97), (251, 251, 251))
    ]
    contexts = [light.context(im, []) for im in images]
    assert abs(contexts[0][2] - contexts[1][2]) <= 3
    assert contexts[3] is None
    cues = [{"id": i, "reason": "backlight"} for i in range(4)]
    light.relate(cues, {i: (info, c) for i, c in enumerate(contexts)})
    assert [x["similar"] for x in cues] == [[2], [], [0], []]


def test_intentional_lighting_requires_the_specific_attached_photo(
    client, gallery, lit_run
):
    path = "/studio/a/lighting"

    def start(**params):
        return client.post(path, headers=AUTH, json={"action": "scan", **params})

    for invalid in [
        {"scope": "photo"},
        {"scope": "photo", "faces": "shade"},
        {"scope": "photo", "faces": "all", "frame": "unknown"},
        {"scope": "photo", "frame": "0"},
        {"scope": "photo", "frame": ["0", "1"], "faces": "all"},
        {"scope": "shoot", "frame": "0", "faces": "all"},
    ]:
        assert start(**invalid).status_code == 409

    def photo(fid):
        job = start(scope="photo", frame=fid, faces="shade").json()["job_id"]
        for _ in range(200):
            info = gallery.get_job(job)
            if info["status"] != "running":
                break
            time.sleep(0.01)
        assert info["status"] == "done"
        return job, info["result"]

    job, report = photo("1")
    assert report["total"] == 1 and report["scope"] == "photo"
    assert report["checks"][0]["id"] == "1" and not report["checks"][0]["similar"]
    assert not gallery.db.query("select * from studio_light_kept")
    reject = photo("4")[1]
    assert reject["skipped"] == 1 and not reject["checks"]
    body = {"action": "keep", "job": job, "index": 0, "confirm": True}
    assert (
        client.post(path, headers=AUTH, json={**body, "indices": [0, 1]}).status_code
        == 409
    )
    token = client.post(path, headers=AUTH, json={**body, "indices": [0]}).json()[
        "receipt"
    ]
    assert photo("1")[1]["checks"][0]["kept"] == token
    assert [item["kept"] for item in lit_run()[1]["checks"]] == [
        None,
        token,
        None,
        None,
    ]
    assert not gallery.db.query("select * from studio_changes")


@pytest.fixture
def light_cards(lit_run, gallery, monkeypatch):
    def proof(fid, control, value, *args, **kwargs):
        light = 40 if fid == "2" else 49
        photo = Image.new("RGB", (420, 330), (205,) * 3)
        photo.paste((light,) * 3, (100, 76, 320, 254))
        buf = BytesIO()
        photo.save(buf, format="JPEG", quality=97)
        return buf.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", proof)
    call, report = lit_run()
    cards = [call("lightOption", index=i).json() for i in range(4)]
    assert [card.get("id") for card in cards] == [x["id"] for x in report["checks"]], (
        str(cards[0])[:200]
    )
    assert [bool(c.get("ticket")) for c in cards] == [True, True, False, False]
    assert cards[2]["trial"]["caution"] and cards[3]["unavailable"]
    return call, [{"index": c["index"], "ticket": c["ticket"]} for c in cards[:2]]


def test_light_set_apply_selected_and_undo_once(light_cards, gallery, client):
    call, choices = light_cards

    def sliders():
        return [
            row["sliders_json"]
            for row in gallery.db.query(
                "SELECT sliders_json FROM predictions ORDER BY frame_id"
            )
        ]

    before = sliders()

    def apply(options, confirm=True):
        return call("applyLights", selected=options, confirm=confirm)

    for options in [
        [],
        choices * 2,
        [dict(choices[0], index=1)],
        [dict(choices[1], delta=1)],
        [choices[0], dict(choices[1], ticket="bad")],
    ]:
        assert apply(options).status_code == 409
    assert apply(choices, False).status_code == 409
    assert sliders() == before
    result = apply(choices)
    assert result.is_success, result.text[:200]
    receipt = result.json()
    assert receipt["count"] == 2 and receipt["frames"] == ["0", "1"]
    assert [i for i, v in enumerate(sliders()) if v != before[i]] == [0, 1]
    assert apply(choices).status_code == 409
    assert len(gallery.db.query("SELECT * FROM studio_changes")) == 1

    def undo():
        return client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": "undo", "token": receipt["token"], "confirm": True},
        )

    assert undo().json()["count"] == 2
    assert sliders() == before and undo().status_code == 409
    assert not list(gallery.root.rglob("*.xmp"))


@pytest.mark.parametrize(
    "conflict", ["selection", "pixels", "decision", "expired", "render", "race"]
)
def test_light_set_rechecks_every_proof_or_writes_nothing(
    light_cards, gallery, monkeypatch, conflict
):
    from aos_engine import studio_edits, studio_light_set

    call, choices = light_cards
    if conflict == "decision":
        call("keep", index=1, indices=[1], confirm=True).raise_for_status()
    if conflict == "pixels":
        (gallery.root / "1.jpg").write_bytes((gallery.root / "4.jpg").read_bytes())
    if conflict == "selection":
        gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='1'")
    if conflict == "expired":
        from types import SimpleNamespace

        monkeypatch.setattr(
            studio_light_set,
            "time",
            SimpleNamespace(monotonic=lambda: time.monotonic() + 1201),
        )
    if conflict == "render":
        original = gallery.adjustment_proof
        monkeypatch.setattr(
            gallery,
            "adjustment_proof",
            lambda f, *a, **k: original(f, *a, **k) + (b"x" if f == "1" else b""),
        )
    if conflict == "race":
        write = studio_edits.Changes._write

        def race(self, *a, **kw):
            gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='1'")
            return write(self, *a, **kw)

        monkeypatch.setattr(studio_edits.Changes, "_write", race)
    before = gallery.db.query("select * from predictions")
    assert call("applyLights", selected=choices, confirm=True).status_code == 409
    assert gallery.db.query("select * from predictions") == before
    assert not gallery.db.query("select * from studio_changes")


def test_light_set_exact_group(client, lit_run):
    def check(**kw):
        return client.post(
            "/studio/a/lighting", headers=AUTH, json=dict(action="scan", **kw)
        )

    for ids in [[], None, ["1", "1"], ["1", "4"], ["unknown"], [{}], ["0"] * 61]:
        assert check(scope="group", faces="shade", group=ids).status_code == 409
    assert check(scope="shoot", faces="all", group=["1"]).status_code == 409
    assert check(scope="group", group=["1"]).status_code == 409
    assert check(scope="group", faces="shade", group=["1"]).is_success


def test_light_set_subject_change_withdraws_approval(
    light_cards, gallery, lit_run, face_light, monkeypatch
):
    dark = {"left": 0.25, "top": 0.25, "right": 0.75, "bottom": 0.75}
    bright = {"left": 0.02, "top": 0.02, "right": 0.18, "bottom": 0.18}
    monkeypatch.setattr(face_light, "regions", lambda im: [dark, bright])
    call, report = lit_run()
    assert report["checks"][0]["otherAreas"][0]["concern"] is None
    first = call("lightOption", 0).json()
    a, b = [area["key"] for area in first["areas"]]
    assert a == first["face"] and a != b
    subject, companion = first["areas"]
    assert all(area["preview"] and area["crop"] for area in first["areas"])
    assert subject["before"] == first["reading"]["median"] < subject["after"]
    assert abs(companion["after"] - companion["before"]) == first["trial"]["otherShift"]

    def apply(ticket, **kw):
        return call(
            "applyLights", confirm=True, selected=[dict(index=0, ticket=ticket, **kw)]
        )

    token = first["ticket"]
    assert apply(token).status_code == 409
    assert apply(token, face=b).status_code == 409
    assert call("lightOption", 0, face="unmeasured").status_code == 409
    other = call("lightOption", 0, face=b).json()
    assert other["face"] == b and "ticket" not in other and other["reason"] is None
    assert all("preview" not in area for area in other["areas"])
    assert apply(token, face=a).status_code == 409
    latest = call("lightOption", 0, face=a).json()
    assert latest["ticket"] != token
    assert apply(latest["ticket"], face=a).json()["frames"] == ["0"]


def test_light_set_refresh_only_for_local_sources(
    lit_run, gallery, monkeypatch, face_light
):
    from aos_engine import training_edits

    gallery.db.execute("UPDATE predictions SET after_path=NULL where frame_id='0'")
    monkeypatch.setattr(training_edits, "local_file", lambda path: False)
    calls = []

    def refresh(fid):
        calls.append(fid)
        return {"after_path": str(gallery.root / "0.jpg")}

    monkeypatch.setattr(gallery, "review_prediction", refresh)

    def scan(refresh):
        return face_light.scan(
            gallery, "a", "edited", "shade", ids=["0"], refresh=refresh
        )

    assert scan(True)["missing"] == 1 and not calls
    monkeypatch.setattr(training_edits, "local_file", lambda path: True)
    assert scan(False)["missing"] == 1 and not calls
    assert scan(True)["measured"] == 1 and calls == ["0"]


@pytest.fixture
def moments(client, gallery):
    import math

    # The strongest visual match is hours away. 1 and 3 share a background
    # with the reference. 2 shows that scene from another angle.
    for i, (seconds, sim, sign, camera) in enumerate(
        [
            (0, 1, 0, "A"),
            (5, 0.82, 1, "A"),
            (80, 0.76, -1, "B"),
            (7200, 0.96, 1, "B"),
            (8, 1, 0, "A"),
        ]
    ):
        from datetime import datetime, timedelta

        vector = [sim, sign * math.sqrt(1 - sim * sim)] + [0] * 382
        payload = {"dinov2_backend": "onnx", "dinov2": vector, "pixels_available": True}
        gallery.db.execute(
            "update frames set camera=?,captured_at=?,embedding_json=?,rating=? where id=?",
            (
                camera,
                (datetime(2026, 5, 3, 15) + timedelta(seconds=seconds)).isoformat(),
                json.dumps(payload),
                5 if i == 2 else 0,
                str(i),
            ),
        )

    def call(**kwargs):
        body = {
            "action": "search",
            "frame": "0",
            "mode": "similar",
            "scope": "shoot",
            **kwargs,
        }
        return client.post("/studio/a/related", headers=AUTH, json=body)

    return call


def test_moments_time_camera_and_examples(gallery, moments):
    def ids(**kw):
        response = moments(**kw)
        assert response.is_success, response.text[:140]
        return [i["id"] for i in response.json()["items"]]

    assert ids() == ["3", "1", "2"]
    assert ids(mode="moment") == ["1", "2"]
    assert ids(mode="moment", other=True) == ["2"]
    assert ids(other=True) == ["3", "2"]
    assert ids(scope="stars") == ["2"]
    assert ids(scope="group", group=["2", "1"]) == ["1", "2"]
    assert ids(like=["2"])[0] == "2"
    assert "1" not in ids(avoid=["1"])
    assert ids() == ["3", "1", "2"]
    assert not gallery.db.query("select * from studio_changes")
    assert moments().json()["excluded"] == 1
    gallery.db.execute("update frames set captured_at=null where id='1'")
    assert moments(mode="moment").json()["untimed"] == 1
    assert ids(mode="moment") == ["2"]
    assert ids() == ["3", "1", "2"]
    gallery.db.execute(
        "update frames set captured_at='2026-05-03T15:00:04+01:00' where id='2'"
    )
    assert ids(mode="moment") == []
    gallery.db.execute("update frames set captured_at=null where id='0'")
    assert moments(mode="moment").status_code == 409
    gallery.db.execute("update frames set camera='A',body_key=NULL")
    assert not ids(other=True)
    gallery.db.execute(
        "update frames set body_key=case when id='2' then 'two' else 'one' end"
    )
    assert ids(other=True) == ["2"]


@pytest.mark.parametrize(
    "bad",
    [
        {"frame": "4"},
        {"frame": "no"},
        {"scope": "group"},
        {"group": ["1"]},
        {"other": 1},
        {"mode": "face"},
        {"scope": "group", "group": ["1", "1"]},
        {"scope": "group", "group": ["a"]},
        {"scope": "stars", "like": ["3"]},
        {"scope": "group", "group": ["1"], "avoid": ["2"]},
        {"like": ["0"]},
        {"like": ["1"], "avoid": ["1"]},
        {"like": ["1", "1"]},
        {"like": [{}]},
        {"action": "apply"},
        {"confirm": True},
        {"mode": "moment", "like": ["3"]},
    ],
)
def test_moments_invalid_scope(moments, bad):
    assert moments(**bad).status_code == 409


def test_moments_missing_features_and_no_fixture_substitution(moments, gallery):
    for bad in [
        None,
        "{}",
        '{"dinov2_backend":"fixture"}',
        "invalid",
        json.dumps(
            {"dinov2_backend": "onnx", "pixels_available": True, "dinov2": [0] * 384}
        ),
    ]:
        gallery.db.execute("update frames set embedding_json=? where id='1'", (bad,))
        assert moments().json()["unavailable"] == 1
        assert moments(frame="1").status_code == 409
    (gallery.root / "2.jpg").unlink()
    assert moments().json()["unavailable"] == 2


def test_moments_recheck_subsets_and_originals(moments, gallery):
    data = moments().json()

    def check(selected, **kwargs):
        return moments(
            action="check", selected=selected, revision=data["revision"], **kwargs
        )

    assert check(["2", "1"]).json() == {"group": ["1", "2"], "first": 0}
    for ids in [[], ["0"], ["1", "1"], ["4"], ["1", "foreign"]]:
        assert check(ids).status_code == 409
    assert check(["1"], mode="moment").status_code == 409
    assert check(["1"], like=["2"]).status_code == 409
    gallery.db.execute("update frames set pick=-1 where id='2'")
    assert check(["1", "2"]).status_code == 409
    gallery.db.execute("update frames set inbound_json='{}' where id='1'")
    data = moments().json()
    assert check(["1"]).status_code == 409
    assert not gallery.db.query("select * from studio_changes")


def test_moments_mcp_private_exact_permissions(client, gallery, moments):
    def agent(previews):
        client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "shoot": "a",
                "details": True,
                "previews": previews,
                "confirm": True,
            },
        ).raise_for_status()
        session = json.loads((gallery.root / "Studio session.json").read_text())

        def tool(name, **args):
            return client.post(
                "/studio-agent",
                headers={"X-Studio-Session": session["ticket"]},
                json={"name": name, "arguments": args},
            )

        photos = [
            r["photo"]
            for r in tool("list_photos", selection="shoot", limit=5, offset=0).json()[
                "photos"
            ]
        ]

        # Exercise the same two candidates and the rejected frame in grid order.
        def run(name="find_related_photos", **params):
            return tool(
                name,
                **{
                    "photo": photos[0],
                    "photos": [photos[1], photos[4], photos[2]],
                    "mode": "similar",
                    "camera": "any",
                    "like": [],
                    "avoid": [],
                    **params,
                },
            )

        return run, photos

    run, ids = agent(False)
    assert run().status_code == 403
    assert run("propose_related_review").status_code == 403
    run, handles = agent(True)
    result = run().json()
    assert result["items"][0]["photo"] == handles[1] and result["excluded"] == 1
    for key in (
        "name",
        "id",
        "revision",
        "embedding",
        "path",
        "ticket",
        "preview",
        "filename",
        "camera",
        "body_key",
    ):
        assert '"' + key + '"' not in json.dumps(result)
    assert run(photos=ids).status_code == 403
    assert run(avoid=handles[:1]).status_code == 409
    assert run(confirm=True).status_code == 400
    assert run(photos=handles[:1] * 2).status_code == 400
    assert (
        run(mode="moment", camera="different").json()["items"][0][
            "photo"
        ]
        == handles[2]
    )
    assert run("propose_related_review", mode="moment").json() == {
        "queued": True,
        "applied": False,
    }
    item = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    assert (
        item["intent"] == "related"
        and item["target"] == "0"
        and item["group"] == ["1", "4", "2"]
    )
    client.post(
        "/studio/agents", headers=AUTH, json={"action": "disconnect"}
    ).raise_for_status()
    assert run().status_code == 403
    assert not gallery.db.query("select * from studio_changes")


def test_selection_language_covers_the_entire_request(moments, gallery):
    from aos_engine.studio_language import selection_changes

    assert selection_changes("Please make them a little brighter and warmer.") == {
        "Exposure2012": 0.11,
        "Temperature": 220,
    }
    assert selection_changes("Exposure +⅓ EV, highlights −15, temp +200 K") == {
        "Exposure2012": 0.33,
        "Highlights2012": -15,
        "Temperature": 200,
    }
    assert selection_changes(
        "Brighten these by a third of a stop and lift shadows"
    ) == {"Exposure2012": 0.33, "Shadows2012": 16}
    assert selection_changes("Make these punchier and a touch softer") == {
        "Contrast2012": 9,
        "Clarity2012": -4,
    }
    for text in (
        "brighter and cooler except the bride",
        "too bright",
        "warm the background",
        "warmer, export",
        "crop this",
        "lift the couple",
        "raise exposure on just this photo",
        "highlights -20 on the entire shoot",
        "exposure +4",
        "warmer and cooler",
        "warmer and warmer",
        "warmer but keep skin",
        "brighter or darker",
        "don't make them warmer",
        "how much brighter",
        "",
        None,
        True,
        "a" * 241,
    ):
        with pytest.raises(ValueError):
            selection_changes(text)
    gallery.db.execute("delete from predictions where frame_id in ('0','1')")
    data = moments().json()
    params = {"action": "check", "revision": data["revision"], "selected": ["1", "2"]}
    assert moments(**params).status_code == 409
    assert moments(**params, instruction="warmer except the bride").status_code == 409
    assert moments(**params, instruction="a little warmer and contrast +5").json() == {
        "group": ["1", "2"],
        "first": 1,
        "changes": {"Temperature": 110, "Contrast2012": 5},
    }
    assert moments(instruction="warmer").status_code == 409
    assert not gallery.db.query("select * from studio_changes")


@pytest.fixture
def sheet(client, gallery, monkeypatch):
    def render(fid, key, value, *args, **kwargs):
        level = (
            90
            if key == "studio_current"
            else 255
            if fid == "1" and value >= 0.3
            else 145
        )
        im = Image.new("RGB", (120, 110), (level,) * 3)
        data = BytesIO()
        im.save(data, "JPEG")
        return data.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", render)

    def request(action, **kwargs):
        return client.post(
            "/studio/a/adjust", headers=AUTH, json={"action": action, **kwargs}
        )

    def start():
        return request(
            "preview",
            scope="group",
            group=["0", "1", "2", "3"],
            frame="0",
            control="Exposure2012",
            delta=0.2,
        ).json()

    return request, start


def test_checked_sheet_render_refine_exact_undo(gallery, sheet):
    request, start = sheet
    plan = start()
    assert plan["frames"] == ["0", "1", "2"]
    token = plan["token"]

    def read(key, **data):
        response = request("checkProof", token=token, frame=key, **data)
        response.raise_for_status()
        return response.json()

    a, b = read("0"), read("1")
    assert not a["reasons"] and b["reasons"] == ["highlights"]
    assert b["before"]["RGB"] == [0, 0] and b["after"]["RGB"] == [0, 100]
    assert (
        request(
            "checkProof", token=token, frame="1", instruction="darker and export"
        ).status_code
        == 409
    )
    fixed = read("1", instruction="Exposure -0.1")
    assert fixed["changes"] == {"Exposure2012": 0.1} and not fixed["reasons"]
    assert request("histogram", token=token, frame="0").is_success
    assert request("histogram", token=token, frame="1").status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_changes")
    selected = [{k: r[k] for k in ("frame", "ticket")} for r in (fixed, a)]

    def recipes():
        return [
            p["sliders_json"]
            for p in gallery.db.query(
                "select sliders_json from predictions order by frame_id"
            )
        ]

    old = recipes()
    params = {"token": token, "selected": selected, "confirm": True}
    assert request("apply", **params).status_code == 409
    result = request("applyChecked", **params).json()
    assert result["frames"] == ["1", "0"]
    assert [json.loads(s)[0]["value"] for s in recipes()] == [0.2, 0.2, 0.2, 0.3, 0.4]
    assert request("applyChecked", **params).status_code == 409
    assert request("undo", token=token, confirm=True).json()["count"] == 2
    assert recipes() == old


@pytest.mark.parametrize(
    "bad",
    [
        "stale",
        "replaced",
        "protected",
        "duplicate",
        "ticket",
        "scope",
        "grade",
        "expiry",
        "mismatch",
        "missing",
        "foreign",
        "race",
    ],
)
def test_checked_sheet_conflicts_fail_closed(gallery, sheet, monkeypatch, bad):
    from aos_engine.studio_edits import Changes
    from aos_photo import color_grading

    request, start = sheet
    token = start()["token"]
    assert request("checkProof", token=token, frame="3").status_code == 409
    chosen = []
    for fid in ["0", "1"]:
        x = request("checkProof", token=token, frame=fid).json()
        chosen.append({"frame": fid, "ticket": x["ticket"]})
    params = {"token": token, "selected": chosen, "confirm": True}
    if bad == "stale":
        gallery.db.execute("UPDATE predictions SET intensity=.7 WHERE frame_id='1'")
    if bad == "replaced":
        start()
    if bad == "protected":
        gallery.db.execute("UPDATE frames SET inbound_json='{}' WHERE id='1'")
    if bad == "duplicate":
        chosen.append(chosen[0])
    if bad == "ticket":
        request(
            "checkProof", token=token, frame="1", instruction="Exposure -0.1"
        ).raise_for_status()
    if bad == "scope":
        gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='1'")
    if bad == "grade":
        color_grading.save_sidecar(gallery.root, "a", "1", {"grain": {"amount": 14}})
    if bad == "expiry":
        now = time.monotonic()
        monkeypatch.setattr(time, "monotonic", lambda: now + 610)
    if bad == "mismatch":
        chosen[1]["ticket"] = chosen[0]["ticket"]
    if bad == "missing":
        params["selected"] = None
    if bad == "foreign":
        chosen[1]["frame"] = "2"
    if bad == "race":
        write = Changes._write

        def race(self, *args, **kwargs):
            gallery.db.execute("UPDATE frames SET rating=5 WHERE id='1'")
            return write(self, *args, **kwargs)

        monkeypatch.setattr(Changes, "_write", race)
    assert request("applyChecked", **params).status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_changes")
    assert json.loads(gallery.prediction("0")["sliders_json"])[0]["value"] == 0


@pytest.mark.parametrize("mode", ["renew", "whole", "limit", "failed"])
def test_checked_sheet_only_successful_trials_renew_checked_tickets(
    sheet, monkeypatch, mode
):
    request, start = sheet
    token = start()["token"]
    clock = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: clock)

    def check(i, **extra):
        return request("checkProof", token=token, frame=str(i), **extra)

    first = check(0).json()
    clock += 550
    if mode == "failed":
        assert check(1, instruction="export").status_code == 409
    else:
        assert check(1).json()["secondsLeft"] >= 595
    if mode == "limit":
        clock += 550
        check(1).raise_for_status()
        clock += 550
        assert 140 <= check(2).json()["secondsLeft"] <= 150
        clock += 160
        assert check(2).status_code == 409
    else:
        clock += 80
    if mode == "whole":
        assert request("apply", token=token, confirm=True).status_code == 409
        return
    selected = [{"frame": "0", "ticket": first["ticket"]}]
    result = request("applyChecked", token=token, selected=selected, confirm=True)
    if mode == "renew":
        assert result.json()["frames"] == ["0"]
    else:
        assert result.status_code == 409


def test_proof_measurements_detect_channel_and_edge_growth():
    from aos_engine.studio_proofs import readings

    def photo(color, edge=100):
        im = Image.new("RGB", (edge, 100), color)
        buf = BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()

    gray = photo("gray")
    assert readings(gray, photo((255, 60, 54)))["reasons"] == ["colorHighlights"]
    assert readings(gray, photo((20, 60, 0)))["reasons"] == ["colorShadows"]
    assert readings(gray, photo("black"))["reasons"] == ["shadows"]
    assert not readings(photo("white"), photo("white"))["reasons"]
    with pytest.raises(ValueError):
        readings(gray, photo("black", 101))


@pytest.mark.parametrize(
    "mode", ["half", "quarter", "stale", "unchanged", "new_channel", "no_gain"]
)
def test_checked_sheet_gentler_needs_evidence_and_fresh_inclusion(
    sheet, gallery, monkeypatch, mode
):
    request, start = sheet
    token = start()["token"]

    def read(i, **extra):
        return request("checkProof", frame=str(i), token=token, **extra)

    clean = read(0).json()
    assert read(0, gentler=clean["ticket"]).status_code == 409
    first = read(1).json()
    assert read(1, gentler=clean["ticket"]).status_code == 409
    assert read(1, gentler=first["ticket"], instruction="brighter").status_code == 409
    render = gallery.adjustment_proof

    def controlled(fid, key, value, *args, **kwargs):
        if key == "studio_current":
            return render(fid, key, value, *args, **kwargs)
        if mode == "new_channel":
            buf = BytesIO()
            Image.new("RGB", (120, 110), (0, 150, 150)).save(buf, "PNG")
            return buf.getvalue()
        if mode == "unchanged" or (mode == "quarter" and value > 0.15):
            return render(fid, key, 0.3)
        return render(fid, key, value, *args, **kwargs)

    monkeypatch.setattr(gallery, "adjustment_proof", controlled)
    if mode == "no_gain":
        from aos_engine import studio_proofs

        meter = studio_proofs.readings

        def inconclusive(*a, **kw):
            report = meter(*a, **kw)
            report["after"] = first["after"]
            return report

        monkeypatch.setattr(studio_proofs, "readings", inconclusive)
    result = read(1, gentler=first["ticket"])
    assert not gallery.db.query("SELECT * FROM studio_changes")
    selected = [{"frame": "1", "ticket": first["ticket"]}]

    def apply():
        return request("applyChecked", token=token, selected=selected, confirm=True)

    if mode in ("unchanged", "no_gain", "new_channel"):
        assert result.status_code == 409
        assert apply().json()["frames"] == ["1"]
        return
    replacement = result.json()
    assert replacement["strength"] == (0.25 if mode == "quarter" else 0.5)
    assert replacement["reasons"] == []
    assert read(1, gentler=first["ticket"]).status_code == 409
    if mode == "stale":
        assert apply().status_code == 409
        return
    selected[0]["ticket"] = replacement["ticket"]
    assert apply().json()["frames"] == ["1"]
    assert json.loads(gallery.prediction("1")["sliders_json"])[0]["value"] == (
        0.15 if mode == "quarter" else 0.2
    )
    assert request("undo", token=token, confirm=True).json()["count"] == 1


def test_gentler_preview_can_return_toward_the_catalog_but_must_improve_every_warning():
    from aos_engine.studio_proofs import _improved

    # A brighter edit opens shadows but increases both red and blue highlights.
    def edge(low, red, blue):
        return {
            "RGB": (low, 0),
            "Red": (low, red),
            "Blue": (low, blue),
            "Green": (low, 0),
        }

    previous = edge(3, 2.5, 1.02)

    def accepted(low, red, blue):
        return _improved(
            previous,
            {"before": edge(6, 0, 0), "after": edge(low, red, blue), "reasons": []},
        )

    assert accepted(5, 0.7, 0.6)
    assert not accepted(6.1, 0.7, 0.6)
    assert not accepted(5, 0.7, 0.99)


@pytest.fixture
def neutral_spots(gallery, monkeypatch, client):
    e = gallery
    rows = json.loads(e.prediction("0")["sliders_json"])
    for key, base in [("Temperature", 5400), ("Tint", 0)]:
        rows.append(
            {
                **rows[0],
                "name": key,
                "value": base,
                "band_lo": base - 600,
                "band_hi": base + 600,
            }
        )
    e.db.execute(
        "UPDATE predictions SET sliders_json=? WHERE frame_id IN ('0','1')",
        (json.dumps(rows),),
    )
    settings = {
        "color": (156, 142, 128),
        "right": None,
        "busy": False,
        "after": False,
        "clipped": False,
    }

    def render(fid, key, value, additional=None, **kw):
        if settings["busy"]:
            return None
        base = settings["color"]
        dt = ((additional or {key: value}).get("Temperature", 5400) - 5400) / 20
        color = (
            base
            if key == "studio_current"
            else (int(base[0] + dt), base[1], int(base[2] - dt))
        )
        im = Image.new("RGB", (300, 220), color)
        if settings["right"]:
            im.paste(settings["right"], (150, 0, 300, 220))
        if settings["after"] and key != "studio_current":
            im.paste((92, 92, 92), (0, 0, 10, 10))
        if settings["clipped"] and key != "studio_current":
            im.paste((255, 255, 255), (0, 0, 50, 50))
        out = BytesIO()
        im.save(out, "PNG")
        return out.getvalue()

    monkeypatch.setattr(e, "adjustment_proof", render)

    def req(action="open", frame="0", **kw):
        return client.post(
            "/studio/a/balance",
            headers=AUTH,
            json={"frame": frame, "action": action, **kw},
        )

    return req, settings


def test_color_check_measures_both_choices_and_undo(gallery, neutral_spots, client):
    req, _ = neutral_spots
    snap = gallery.prediction("0")["sliders_json"]
    version = req().json()["version"]
    marks = [{"x": 0.25, "y": 0.5}, {"x": 0.75, "y": 0.5}]
    report = req("compare", version=version, points=marks).json()
    assert report["samples"] == [[156, 142, 128]] * 2
    a, b = report["options"]
    assert a["name"] == "balanced" and b["name"] == "subtle"
    assert a["changes"] == {"Temperature": -280}
    assert a["samples"][0] == [142] * 3
    assert b["changes"] == {"Temperature": -140}
    assert gallery.prediction("0")["sliders_json"] == snap
    for payload in (
        {"confirm": False},
        {"confirm": 1},
        {"confirm": True, "scope": "shoot"},
        {"confirm": True, "changes": {"Tint": 1}},
    ):
        assert (
            req("apply", version=version, ticket=a["ticket"], **payload).status_code
            == 409
        )
    receipt = req("apply", ticket=b["ticket"], version=version, confirm=True).json()
    assert receipt["frames"] == ["0"] and receipt["count"] == 1
    assert json.loads(gallery.prediction("0")["sliders_json"])[1]["value"] == 5260
    assert gallery.prediction("1")["sliders_json"] == snap
    assert client.post(
        "/studio/a/adjust",
        headers=AUTH,
        json={"action": "undo", "token": receipt["token"], "confirm": True},
    ).is_success
    assert gallery.prediction("0")["sliders_json"] == snap
    for opt in a, b:
        assert (
            req(
                "apply", ticket=opt["ticket"], version=version, confirm=True
            ).status_code
            == 409
        )


@pytest.mark.parametrize(
    "case",
    [
        "unchanged",
        "mixed",
        "locked",
        "black",
        "white",
        "saturated",
        "near",
        "duplicate",
        "missing",
        "pressure",
        "wrong",
        "inbound",
        "busy",
        "manual",
        "negative",
        "overflow",
        "boolean",
    ],
)
def test_color_check_abstains(gallery, neutral_spots, case):
    req, settings = neutral_spots
    marks = [{"x": 0.25, "y": 0.5}]
    expected = None
    if case == "mixed":
        settings["right"] = (130, 142, 154)
        marks.append({"x": 0.75, "y": 0.5})
        expected = "mixed"
    if case in ("locked", "manual"):
        rows = json.loads(gallery.prediction("0")["sliders_json"])
        for r in rows:
            if case == "manual":
                r.update(source="manual-after", override=r["value"])
            else:
                r["locked"] = True
        gallery.db.execute(
            "UPDATE predictions SET sliders_json=? WHERE frame_id='0'",
            (json.dumps(rows),),
        )
        expected = "protected"
    if case == "unchanged":
        settings["color"] = (128, 128, 128)
        expected = "neutral"
    if case == "pressure":
        settings["clipped"] = True
        expected = "pressure"
    if case == "black":
        settings["color"] = (0, 0, 0)
    if case == "white":
        settings["color"] = (255, 255, 255)
    if case == "saturated":
        settings["color"] = (178, 20, 90)
    if case == "near":
        marks.append({"x": 0.26, "y": 0.5})
    if case == "duplicate":
        marks *= 2
    if case == "missing":
        marks = []
    if case == "negative":
        marks[0]["x"] = -0.1
    if case == "overflow":
        marks[0]["y"] = 1.1
    if case == "boolean":
        marks[0]["x"] = False
    original = req().json()["version"]
    if case == "wrong":
        original = "not-current"
    if case == "inbound":
        gallery.db.execute("UPDATE frames SET inbound_json='{}' WHERE id='0'")
    if case == "busy":
        settings["busy"] = True
    response = req("compare", version=original, points=marks)
    if expected:
        assert response.json()["status"] == expected and not response.json()["options"]
    else:
        assert response.status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_changes")


@pytest.mark.parametrize(
    "case", ["stale", "resample", "other", "after", "expired", "transaction"]
)
def test_color_check_approval_cannot_drift(gallery, monkeypatch, neutral_spots, case):
    from aos_engine.studio_edits import Changes

    req, settings = neutral_spots
    v = req().json()["version"]

    def preview():
        return req("compare", version=v, points=[{"x": 0.25, "y": 0.5}]).json()

    ticket = preview()["options"][0]["ticket"]
    if case == "stale":
        gallery.db.execute("UPDATE frames SET rating=5 WHERE id='0'")
    if case == "resample":
        preview()
    if case == "after":
        settings["after"] = True
    if case == "expired":
        clock = time.monotonic()
        monkeypatch.setattr(time, "monotonic", lambda: clock + 610)
    if case == "transaction":
        write = Changes._write

        def race(*args, **kwargs):
            gallery.db.execute("UPDATE frames SET rating=1 WHERE id='0'")
            return write(*args, **kwargs)

        monkeypatch.setattr(Changes, "_write", race)
    reject = req(
        "apply",
        frame="1" if case == "other" else "0",
        version=v,
        ticket=ticket,
        confirm=True,
    )
    assert reject.status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_changes")


def test_balance_source_recovers_busy_render_only(neutral_spots, monkeypatch):
    from aos_engine import studio_balance, studio_proofs

    req, _ = neutral_spots
    initial = req().json()["version"]
    original = studio_proofs._baseline
    waits = []
    monkeypatch.setattr(studio_balance.time, "sleep", waits.append)

    def busy(*args):
        if len(waits) < 2:
            raise ValueError(studio_proofs.BUSY)
        return original(*args)

    monkeypatch.setattr(studio_proofs, "_baseline", busy)
    assert req().json()["version"] == initial
    assert waits == [0.15, 0.3]
    waits.clear()
    assert (
        req("compare", version=initial, points=[{"x": 0.4, "y": 0.7}]).status_code
        == 409
    )
    assert not waits

    def offline(*args):
        raise ValueError("Reconnect the original.")

    monkeypatch.setattr(studio_proofs, "_baseline", offline)
    assert req().status_code == 409
    assert not waits


def test_balance_agent_cannot_change_catalog_or_borrow_approval(
    client, data_root, gallery, neutral_spots
):
    req, settings = neutral_spots

    def auth(previews):
        client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "shoot": "a",
                "confirm": True,
                "details": True,
                "previews": previews,
            },
        ).raise_for_status()
        return {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

    def agent(name, **args):
        return client.post(
            "/studio-agent", headers=headers, json={"name": name, "arguments": args}
        )

    def first():
        return agent("list_photos", selection="edited", limit=3, offset=0).json()[
            "photos"
        ][0]["photo"]

    headers = auth(False)
    old = first()
    assert agent("white_balance_source", photo=old).status_code == 403
    headers = auth(True)
    assert agent("white_balance_source", photo=old).status_code == 403
    handle = first()
    src = agent("white_balance_source", photo=handle).json()
    assert len(src["_images"]) == 1
    args = {
        "photo": handle,
        "version": src["version"],
        "points": [{"x": 0.34, "y": 0.52}],
    }
    internal = req("compare", version=src["version"], points=args["points"]).json()
    settings["right"] = (255, 255, 255)
    other = agent("white_balance_source", photo=handle).json()
    result = agent(
        "preview_white_balance",
        photo=handle,
        version=other["version"],
        points=[*args["points"], {"x": 0.78, "y": 0.52}],
    ).json()
    assert result["status"] == "resample"
    assert result["guidance"].startswith("Spot 2")
    assert not result["options"] and not result["samples"] and not result["applied"]
    assert set(result) == {
        "photo",
        "status",
        "guidance",
        "options",
        "samples",
        "note",
        "applied",
    }
    settings["right"] = None
    preview = agent("preview_white_balance", **args).json()
    assert preview["applied"] is False
    assert preview["options"][0]["changes"] == internal["options"][0]["changes"]
    assert not any(
        s in json.dumps(preview)
        for s in ("ticket", "image", "path", "filename", "_recipe", "_render")
    )
    for bad in (
        {"points": []},
        {"points": [{"x": 0, "y": True}]},
        {"points": args["points"] * 3},
        {"points": args["points"] * 2},
        {"confirm": True},
        {"frame": "0"},
    ):
        assert agent("propose_white_balance", **{**args, **bad}).status_code == 400
    assert agent("propose_white_balance", **args).json() == {
        "queued": True,
        "applied": False,
    }
    assert not gallery.db.query("SELECT * FROM studio_changes")
    assert req(
        "apply",
        version=src["version"],
        ticket=internal["options"][0]["ticket"],
        confirm=True,
    ).is_success
    assert agent("propose_white_balance", **args).status_code == 409
    client.post(
        "/studio/agents", headers=AUTH, json={"action": "disconnect"}
    ).raise_for_status()
    assert agent("preview_white_balance", **args).status_code == 403


@pytest.mark.parametrize(
    "field,base,limit", [("Temperature", 5500, 800), ("Tint", 2, 12)]
)
def test_color_check_keeps_rounded_values_inside_safety_band(field, base, limit):
    from aos_engine.studio_balance import _bounded

    for part in (0.001, 0.485, 0.5, 0.51, 0.999):
        for move in (limit, -limit):
            for value in (base + part, base - part):
                bounded = _bounded(field, value, move)
                assert abs(round(value + bounded) - value) <= limit
                assert abs(move - bounded) <= 1


@pytest.fixture
def critique(sheet, monkeypatch):
    from aos_engine import studio_sight

    req, _ = sheet

    def locate(_):
        return {
            "areas": [
                {
                    "kind": "face",
                    "label": "Face",
                    "area": {"left": 0.0, "top": 0.0, "right": 0.2, "bottom": 0.2},
                }
            ],
            "unavailable": ["scene"],
        }

    monkeypatch.setattr(studio_sight, "locate", locate)

    def begin():
        r = req("preview", frame="1", scope="frame", control="Exposure2012", delta=0.2)
        r.raise_for_status()
        return r.json()["token"]

    return req, begin


def test_critique_compares_pending_alternative_and_undo(critique, gallery):
    req, begin = critique
    original = gallery.prediction("1")["sliders_json"]
    token = begin()
    report = req("critique", token=token, frame="1").json()
    assert report["attention"] == 1 and report["unavailable"] == ["scene"]
    assert report["areas"][0]["proposed"]["edges"][0] == {
        "channel": "RGB",
        "end": "white",
        "was": 0,
        "now": 100,
        "gentle": 0,
    }
    assert report["areas"][1]["gentle"]["edges"] == []
    assert report["alternative"]["changes"] == {"Exposure2012": 0.1}
    assert report["current"] and report["proposed"] and report["alternative"]["image"]
    assert gallery.prediction("1")["sliders_json"] == original
    params = {
        "token": token,
        "selected": [{"frame": "1", "ticket": report["alternative"]["ticket"]}],
    }
    assert req("applyChecked", **params).status_code == 409
    assert req("applyChecked", **params, confirm=True).json()["frames"] == ["1"]
    assert json.loads(gallery.prediction("1")["sliders_json"])[0]["value"] == 0.2
    assert req("applyChecked", **params, confirm=True).status_code == 409
    assert req("undo", token=token, confirm=True).json()["frames"] == ["1"]
    assert gallery.prediction("1")["sliders_json"] == original


@pytest.mark.parametrize(
    "condition",
    [
        "scope",
        "frame",
        "unshown",
        "expired",
        "replaced",
        "changed",
        "race",
        "unsupported",
        "foreign",
        "render",
    ],
)
def test_critique_fails_closed(condition, critique, gallery, monkeypatch):
    from aos_engine import studio_critique, studio_edits

    req, begin = critique
    token = begin()
    params = {"token": token, "frame": "1"}
    if condition == "scope":
        params["confirm"] = True
    if condition == "frame":
        params["frame"] = "2"
    if condition == "unshown":
        params["token"] = "missing"
    if condition == "expired":
        now = time.monotonic()
        monkeypatch.setattr(time, "monotonic", lambda: now + 610)
    if condition == "replaced":
        begin()
    if condition == "render":
        original = gallery.adjustment_proof
        monkeypatch.setattr(
            gallery,
            "adjustment_proof",
            lambda fid, key, value, *args, **kw: original(fid, key, 0),
        )
    if condition == "unsupported":
        original = studio_critique.analyze

        def delayed(*a, **kwargs):
            result = original(*a, **kwargs)
            gallery.db.execute("update frames set rating=5 where id='1'")
            return result

        monkeypatch.setattr(studio_critique, "analyze", delayed)
    r = req("critique", **params)
    if condition in ("changed", "race", "foreign"):
        key = r.json()["alternative"]["ticket"]
        if condition == "changed":
            gallery.db.execute("update frames set rating=5 where id='1'")
        if condition == "race":
            old = studio_edits.Changes._write

            def race(*a, **kw):
                gallery.db.execute("update frames set rating=5 where id='1'")
                return old(*a, **kw)

            monkeypatch.setattr(studio_edits.Changes, "_write", race)
        r = req(
            "applyChecked",
            token=token,
            confirm=True,
            selected=[{"frame": "2" if condition == "foreign" else "1", "ticket": key}],
        )
    assert r.status_code == 409
    assert not gallery.db.query("select * from studio_changes")


def test_critique_group_is_only_the_displayed_photo(critique, sheet):
    req, _ = critique
    token = sheet[1]()["token"]
    assert req("critique", token=token, frame="1").status_code == 409
    req("sample", token=token, frame="1").raise_for_status()
    reviewed = req("critique", token=token, frame="1").json()
    assert "alternative" not in reviewed
    assert reviewed["areas"][0]["proposed"]["edges"]
    assert req("critique", token=token, frame="0").status_code == 409
    assert req("apply", token=token, confirm=True).json()["count"] == 3


def test_critique_measures_local_color_edges_and_vetoes_new_damage(monkeypatch):
    from aos_engine import studio_critique, studio_sight

    regions = [
        {
            "kind": kind,
            "label": kind,
            "area": {
                "left": i * 0.2,
                "top": 0.0,
                "right": i * 0.2 + 0.1,
                "bottom": 0.1,
            },
        }
        for i, kind in enumerate(("face", "background", "cheek"))
    ]
    monkeypatch.setattr(
        studio_sight, "locate", lambda _: {"areas": regions, "unavailable": []}
    )

    def render(r, g=110, c=130):
        image = Image.new("RGB", (300, 300), (125,) * 3)
        image.paste((r, 102, 81), (0, 0, 28, 28))
        image.paste((g,) * 3, (60, 0, 90, 30))
        image.paste((c, 124, 97), (120, 0, 150, 30))
        out = BytesIO()
        image.save(out, "PNG")
        return out.getvalue()

    angles = []

    def attempt(scale):
        angles.append(scale)
        return (
            render(201, 255 if scale == 0.5 else 111, 155),
            {"Exposure2012": 0.1},
            scale,
        )

    result, choice = studio_critique.analyze(
        render(148), render(255, 140, 190), attempt
    )
    assert choice == 0.25 and angles == [0.5, 0.25]
    whole, face, background, cheek = result["areas"]
    assert not whole["proposed"]["edges"] and result["attention"] == 1
    assert face["proposed"]["edges"][0]["channel"] == "Red"
    assert cheek["proposed"]["colorShift"] >= 7 and cheek["proposed"]["redGreen"] > 0
    assert background["proposed"]["after"] - background["proposed"]["before"] == 30
    assert "gentle" in face
    for alt in [
        render(255),
        render(148),
        render(231, 15),
        render(195, 250),
        render(186, 110, 255),
    ]:
        evidence, choice = studio_critique.analyze(
            render(148), render(255, 140, 190), lambda _, alt=alt: (alt, {}, 1)
        )
        assert choice is None and "alternative" not in evidence


def test_critique_quiet_and_unavailable_are_not_approval(monkeypatch):
    from aos_engine import studio_critique, studio_sight

    monkeypatch.setattr(
        studio_sight,
        "locate",
        lambda _: {"areas": [], "unavailable": ["faces", "people", "scene"]},
    )
    img = BytesIO()
    Image.new("RGB", (166, 112), "gray").save(img, "PNG")
    original = img.getvalue()
    result, choice = studio_critique.analyze(
        original, original, lambda _: pytest.fail()
    )
    assert result["unavailable"] == ["faces", "people", "scene"]
    assert (
        result["changed"]["percentChangedBy4"] == 0
        and not choice
        and len(result["areas"]) == 1
    )
    Image.new("RGB", (112, 166), "gray").save((rotated := BytesIO()), "PNG")
    with pytest.raises(ValueError):
        studio_critique.analyze(original, rotated.getvalue())


def test_critique_agent_only_sends_measurements(critique, client, data_root, gallery):
    def connect(previews):
        client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "shoot": "a",
                "details": True,
                "previews": previews,
                "confirm": True,
            },
        ).raise_for_status()
        return {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

    def call(name, **args):
        return client.post(
            "/studio-agent", headers=auth, json={"name": name, "arguments": args}
        )

    def second():
        return call("list_photos", selection="edited", limit=3, offset=0).json()[
            "photos"
        ][1]["photo"]

    req, begin = critique
    token = begin()
    ticket = req("critique", token=token, frame="1").json()["alternative"]["ticket"]
    recipe = {"Exposure2012": 0.2}
    auth = connect(False)
    old = second()
    assert call("critique_recipe", photo=old, changes=recipe).status_code == 403
    auth = connect(True)
    assert call("critique_recipe", photo=old, changes=recipe).status_code == 403
    handle = second()
    report = call("critique_recipe", photo=handle, changes=recipe).json()
    assert report["photo"] == handle and report["applied"] is False
    assert report["alternative"]["effective"] == {"Exposure2012": 0.1}
    assert not any(
        x in json.dumps(report)
        for x in ("ticket", "file", "path", "_images", '"image"', '"token"')
    )
    # The original request and the actually rendered movement differ. The
    # agent must send back a usable delta matching the exact in-app choice.
    row = json.loads(gallery.prediction("1")["sliders_json"])
    row[0]["value"] = 0.101
    gallery.db.execute(
        "update predictions set sliders_json=? where frame_id='1'", (json.dumps(row),)
    )
    params = {"Exposure2012": 0.35}
    proposal = req("preview", frame="1", scope="frame", changes=params).json()
    local = req("critique", token=proposal["token"], frame="1").json()
    external = call("critique_recipe", photo=handle, changes=params).json()
    assert local["areas"] == external["areas"]
    assert (
        local["alternative"]["changes"]
        == external["alternative"]["changes"]
        == {"Exposure2012": 0.179}
    )
    ticket = local["alternative"]["ticket"]
    token = proposal["token"]
    for args in [
        {"confirm": True},
        {"token": token},
        {"frame": "1"},
        {"changes": {"Exposure2012": 1}},
    ]:
        assert (
            call(
                "critique_recipe", **{"photo": handle, "changes": recipe, **args}
            ).status_code
            == 400
        )
    assert not gallery.db.query("select * from studio_changes")
    assert client.get("/studio/agents", headers=AUTH).json()["pending"] == []
    assert req(
        "applyChecked",
        token=token,
        confirm=True,
        selected=[{"frame": "1", "ticket": ticket}],
    ).is_success


@pytest.mark.parametrize("dark", [True, False])
def test_critique_local_contrast_before_clipping(dark, monkeypatch):
    from aos_engine import studio_critique, studio_sight

    area = {"left": 0.0, "top": 0.0, "right": 0.25, "bottom": 0.25}
    monkeypatch.setattr(
        studio_sight,
        "locate",
        lambda _: {
            "areas": [{"kind": "light", "label": "Fabric", "area": area}],
            "unavailable": [],
        },
    )

    def proof(low, high):
        im = Image.new("RGB", (400, 400), "gray")
        for n, value in enumerate((low, high)):
            c = 255 - value if dark else value
            im.paste((c,) * 3, (n * 50, 0, n * 50 + 50, 100))
        out = BytesIO()
        im.save(out, "PNG")
        return out.getvalue()

    def weaker(scale):
        return (
            proof(225, 247) if scale == 0.5 else proof(198, 239),
            {"Exposure2012": 0.15},
            scale,
        )

    result, chosen = studio_critique.analyze(proof(180, 236), proof(235, 247), weaker)
    assert chosen == 0.25 and result["attention"] == 1
    whole, part = result["areas"]
    assert not whole["proposed"]["compressed"]
    assert not part["proposed"]["edges"] and part["proposed"]["compressed"]
    assert (
        part["proposed"]["spreadBefore"] == 56 and part["proposed"]["spreadAfter"] == 12
    )
    assert not part["gentle"]["compressed"]
    for a, b in (
        (proof(225, 233), proof(238, 239)),
        (proof(100, 200), proof(146, 166)),
        (proof(205, 245), proof(214, 249)),
    ):
        quiet, _ = studio_critique.analyze(a, b, lambda _: pytest.fail())
        assert not quiet["areas"][1]["proposed"]["compressed"]


def test_interleaved_studio_proofs_wait_once_and_recover_on_error(gallery, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from aos_engine.studio_edits import Changes

    changes = Changes(gallery, looks.Looks(gallery.root))
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def render(name, *, studio_sample=False):
        calls.append((name, studio_sample))
        if name == "agent":
            entered.set()
            assert release.wait(4)
            raise ValueError("interrupted")
        return b"sample" if studio_sample else None

    monkeypatch.setattr(gallery, "adjustment_proof", render)
    with ThreadPoolExecutor(max_workers=2) as workers:
        agent = workers.submit(changes._proof, "agent")
        assert entered.wait(2)
        chat = workers.submit(changes._proof, "chat")
        try:
            for _ in range(100):
                with changes._proof_ready:
                    if len(changes._proof_turns) == 2:
                        break
                time.sleep(0.005)
            assert len(changes._proof_turns) == 2
            assert changes._proof("extra") is None
            assert calls == [("agent", False)]
        finally:
            release.set()
        with pytest.raises(ValueError, match="interrupted"):
            agent.result(timeout=2)
        assert chat.result(timeout=2) == b"sample"
    assert calls[1:] == [("chat", False), ("chat", True)]
    assert changes._proof_turns == []
    # A timed-out waiter cannot block a later preview or render its stale request.
    with monkeypatch.context() as patch:
        patch.setattr(changes._proof_ready, "wait_for", lambda *a, **kw: False)
        assert changes._proof("expired") is None
    assert changes._proof_turns == []
    assert changes._proof("new") == b"sample"
    assert ("expired", False) not in calls


def test_gallery_two_signals_one_row_without_reversing_the_pair():
    from aos_engine.studio_gallery import merge

    faces = [
        {"id": "kept", "kept": "token"},
        {"id": "second", "kept": None},
        {"id": "face", "kept": None},
    ]

    def match(a, b, pair=True):
        return {"frames": [{"id": a}, {"id": b}], "pair": pair}

    nearby = [
        match("first", "second"),
        match("a", "b"),
        match("c", "kept"),
        match("solo", "d", False),
    ]
    assert merge(faces, nearby) == [
        {"id": "second", "face": 1, "nearby": 0},
        {"id": "face", "face": 2},
        {"id": "solo", "nearby": 3},
        {"id": "a", "nearby": 1},
        {"id": "kept", "face": 0, "nearby": 2},
    ]
    assert nearby[0]["frames"][0]["id"] == "first"


def test_gallery_evidence_scope_and_interrupt(gallery, face_light, monkeypatch):
    from aos_engine import studio_gallery

    gallery.db.execute("delete from predictions where frame_id='2'")
    gallery.db.execute("update frames set rating=5 where id='1'")
    (gallery.root / "3.jpg").unlink()
    report = studio_gallery.scan(gallery, "a", "shoot")
    assert (report["total"], report["eligible"], report["read"]) == (5, 4, 3)
    assert report["incomplete"] == ["3"] and report["unedited"] == ["2"]
    assert studio_gallery.scan(gallery, "a", "stars")["total"] == 1
    assert studio_gallery.scan(gallery, "a", "shortlist")["total"] == 4
    assert studio_gallery.scan(gallery, "a", "edited")["total"] == 4
    with pytest.raises(ValueError):
        studio_gallery.scan(gallery, "a", "shoot", ["0", "0"])

    def cancel(phase, i, n):
        if phase == 1:
            raise ValueError("Stopped")

    with pytest.raises(ValueError, match="Stopped"):
        studio_gallery.scan(gallery, "a", "shoot", progress=cancel)
    monkeypatch.setattr(face_light, "regions", lambda im: None)
    report = studio_gallery.scan(gallery, "a", "stars")
    assert report["incomplete"] == ["1"] and report["read"] == 1
    assert report["unmatched"] == 1 and not report["rows"]

    def change(phase, i, n):
        if phase == 0 and i == n:
            Image.new("RGB", (200, 200)).save(gallery.root / "1.jpg")

    with pytest.raises(ValueError, match="changed"):
        studio_gallery.scan(gallery, "a", "shoot", progress=change)


def test_gallery_review_bound_to_shoot_snapshot_and_kept_light(
    client, gallery, face_light
):
    from aos_engine import studio_gallery, studio_sequence

    def start(scope):
        response = client.post("/studio/a/gallery", headers=AUTH, json={"scope": scope})
        job = response.json()["job_id"]
        for _ in range(500):
            status = gallery.get_job(job)
            if status["status"] == "done":
                return job, status["result"]
            time.sleep(0.01)
        pytest.fail(status["status"])

    for body in ({"scope": "story"}, {"scope": "shoot", "ids": ["0"]}, {}):
        assert (
            client.post("/studio/a/gallery", headers=AUTH, json=body).status_code == 409
        )
    job, report = start("shortlist")
    url = f"/studio/a/gallery/{job}"
    assert (
        client.get(url + "/0", headers=AUTH).content
        == (gallery.root / "0.jpg").read_bytes()
    )
    assert client.get(url + "/4", headers=AUTH).status_code == 409
    assert client.get(url + "/0").status_code in (401, 403)

    row = next(r for r in report["rows"] if r["id"] == "0")
    i = row["face"]

    def action(action, suffix=":faces", **extra):
        return client.post(
            "/studio/a/lighting",
            headers=AUTH,
            json={"job": job + suffix, "index": i, "action": action, **extra},
        )

    for invalid in ("", ":", ":faces:faces", ":wrong"):
        assert action("open", invalid).status_code == 409
    with pytest.raises(ValueError):
        studio_sequence.completed(gallery, "other", {"job": job + ":faces", "index": i})
    assert action("open").json()["id"] == "0"
    kept = action("keep", confirm=True, indices=[i]).json()
    reopened = client.get(url, headers=AUTH).json()
    assert reopened["faces"]["checks"][i]["kept"] == kept["receipt"]

    assert (
        studio_gallery.scan(gallery, "a", "shortlist")["faces"]["checks"][i]["kept"]
        == kept["receipt"]
    )
    assert action(
        "restore", confirm=True, indices=[i], receipt=kept["receipt"]
    ).is_success
    gallery.db.execute("update frames set pick=0 where id='0'")
    assert client.get(url, headers=AUTH).status_code == 409
    assert client.get(url + "/0", headers=AUTH).status_code == 409
    assert action("open").status_code == 409
    lighting_fixture(gallery)
    job, report = start("shoot")
    assert report["nearby"]["checks"]
    i = 0
    assert action("open", ":nearby").is_success


def test_gallery_agent_session_privacy_cancellation_and_failure(
    client, gallery, face_light, monkeypatch
):
    import threading

    from aos_engine import studio_gallery

    def connect(previews):
        assert client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "confirm": True,
                "shoot": "a",
                "details": True,
                "previews": previews,
            },
        ).is_success
        ticket = json.loads((gallery.root / "Studio session.json").read_text())[
            "ticket"
        ]

        def agent(name, **args):
            return client.post(
                "/studio-agent",
                headers={"X-Studio-Session": ticket},
                json={"name": name, "arguments": args},
            )

        return agent, [
            p["photo"]
            for p in agent("list_photos", selection="shoot", offset=0, limit=5).json()[
                "photos"
            ]
        ]

    agent, ids = connect(False)
    assert agent("audit_gallery", photos=ids).status_code == 403
    agent, handles = connect(True)
    assert agent("audit_gallery", photos=ids).status_code == 403
    assert agent("audit_gallery", photos=handles * 2).status_code == 400

    def start():
        return agent("audit_gallery", photos=handles[:2]).json()["review"]

    def poll(review):
        for _ in range(200):
            response = agent(
                "gallery_status", review=review, section="attention", offset=0
            )
            if response.json().get("status") != "running":
                return response
            time.sleep(0.01)
        pytest.fail("Review stalled")

    result = poll(start())
    topics = result.json()["topics"]
    assert topics["backlight"] == 1 and topics["white"] == 1
    filtered = agent(
        "gallery_status", review=result.json()["review"], section="backlight", offset=0
    ).json()
    assert [row["photo"] for row in filtered["rows"]] == [handles[0]]
    assert result.json()["status"] == "done" and result.json()["total"] == 2
    assert {r["photo"] for r in result.json()["rows"]} == set(handles[:2])
    assert all(
        x not in result.text
        for x in ("jpg", "/private", "stamp", "version", "receipt", "Private")
    )
    ready, release = threading.Event(), threading.Event()

    def slow(*args):
        ready.set()
        release.wait(4)
        raise ValueError("/private/path.jpg")

    monkeypatch.setattr(studio_gallery, "scan", slow)
    review = start()
    try:
        assert ready.wait(2)
        assert agent("audit_gallery", photos=handles).status_code == 409
        assert agent("cancel_gallery", review=review).json()["status"] == "cancelled"
        assert poll(review).json()["status"] == "cancelled"
        review = start()
        old = agent
        agent, handles = connect(True)
        assert old("cancel_gallery", review=review).status_code == 403
        assert poll(review).status_code == 403
    finally:
        release.set()
    failed = poll(start())
    assert failed.json()["status"] == "failed" and "private" not in failed.text
    assert client.get("/studio/agents", headers=AUTH).json()["pending"] == []


def test_gallery_corrections_are_the_exact_subset_and_undo_once(
    client, gallery, light_cards
):
    from aos_engine import studio_gallery

    before = gallery.db.query(
        "SELECT frame_id,sliders_json FROM predictions ORDER BY frame_id"
    )
    gallery.db.execute("UPDATE frames SET inbound_json='{}' WHERE id='2'")
    gallery.db.execute("UPDATE frames SET rating=5 WHERE id IN ('0','1','2','4')")
    snapshot = studio_gallery.scan(gallery, "a", "stars")
    key = gallery.create_job("studio-gallery", "a")["id"]
    gallery.finish_job(key, snapshot)
    path = f"/studio/a/gallery/{key}/fixes"

    def start(**extra):
        return client.post(
            path,
            headers=AUTH,
            json={"topic": "backlight", "care": "highlights", **extra},
        )

    for bad in (
        {"topic": "black"},
        {"topic": "warmth"},
        {"care": "unknown"},
        {"frames": ["3"]},
        {"topic": "red"},
    ):
        assert start(**bad).status_code == 409
    job = start().json()["job"]
    projected = gallery.get_job(job)["result"]
    assert [r["id"] for r in projected["checks"]] == ["0", "1"]
    assert projected["protected"] == 1

    def request(action, **args):
        return client.post(
            "/studio/a/lighting",
            headers=AUTH,
            json={"job": job, "action": action, **args},
        )

    assert request("open", index=0).status_code == 409
    assert request("lightOption", index=2).status_code == 409
    cards = [request("lightOption", index=i).json() for i in range(2)]
    assert all(not c["trial"]["protection"]["held"] for c in cards)
    choices = [{"index": i, "ticket": c["ticket"]} for i, c in enumerate(cards)]

    def apply(**kw):
        return request("applyLights", selected=choices, confirm=True, **kw)

    assert apply(job=start(care="standard").json()["job"]).status_code == 409
    gallery.db.execute("UPDATE frames SET rating=3 WHERE id='1'")
    assert start().status_code == 409 and apply().status_code == 409
    assert (
        gallery.db.query(
            "SELECT frame_id,sliders_json FROM predictions ORDER BY frame_id"
        )
        == before
    )
    gallery.db.execute("UPDATE frames SET rating=5 WHERE id='1'")
    receipt = apply().json()
    assert receipt["frames"] == ["0", "1"] and apply().status_code == 409
    assert (
        client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": "undo", "token": receipt["token"], "confirm": True},
        ).json()["count"]
        == 2
    )
    assert (
        gallery.db.query(
            "SELECT frame_id,sliders_json FROM predictions ORDER BY frame_id"
        )
        == before
    )
    assert not list(gallery.root.rglob("*.xmp"))


def test_gallery_protected_preview_checks_local_losses_even_when_totals_cancel(
    client, gallery, light_cards, monkeypatch
):
    from aos_engine import studio_detail as detail
    from aos_engine import studio_face_light as light
    from aos_engine import studio_gallery

    original = Image.new("RGB", (420, 330), (205,) * 3)
    original.paste((40,) * 3, (100, 76, 320, 254))
    original.paste("white", (10, 10, 34, 34))
    trial = original.copy()
    trial.paste((205,) * 3, (10, 10, 34, 34))
    trial.paste("white", (350, 10, 374, 34))
    meter = detail.measure(original)["meter"]
    assert meter == detail.measure(trial)["meter"]
    check = light._highlight_effect(
        light._highlight_plane(original, original.size), trial, meter, meter
    )
    assert check["held"] and check["newWhite"] > 0.3
    original.save(gallery.root / "0.jpg", quality=99)

    def preview(fid, control, value, *args, **kwargs):
        frame = trial.copy()
        frame.paste((49,) * 3, (100, 76, 320, 254))
        buf = BytesIO()
        frame.save(buf, format="JPEG", quality=99)
        return buf.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", preview)
    report = studio_gallery.scan(gallery, "a", "shoot", ["0"])

    def option(care):
        projection = studio_gallery.corrections(gallery, "a", report, "backlight", care)
        job = studio_gallery.open_corrections(gallery, "a", projection)
        return client.post(
            "/studio/a/lighting",
            headers=AUTH,
            json={"job": job, "index": 0, "action": "lightOption"},
        ).json()

    assert option("standard").get("ticket")
    guarded = option("highlights")
    assert not guarded.get("ticket") and guarded["trial"]["protection"]["held"]
    assert guarded["trial"]["caution"] == "highlights"


def test_gallery_agent_topic_is_opaque_revocable_and_human_reviewed(
    client, gallery, face_light, monkeypatch
):
    proof_image = Image.new("RGB", (420, 330), (205,) * 3)
    proof_image.paste((49,) * 3, (100, 76, 320, 254))
    buf = BytesIO()
    proof_image.save(buf, format="JPEG", quality=97)
    monkeypatch.setattr(gallery, "adjustment_proof", lambda *a, **kw: buf.getvalue())

    assert client.post(
        "/studio/agents",
        headers=AUTH,
        json={
            "action": "connect",
            "details": True,
            "previews": True,
            "shoot": "a",
            "confirm": True,
        },
    ).is_success
    ticket = json.loads((gallery.root / "Studio session.json").read_text())["ticket"]

    def tool(name, **args):
        return client.post(
            "/studio-agent",
            headers={"X-Studio-Session": ticket},
            json={"name": name, "arguments": args},
        )

    def manage(**args):
        return client.post("/studio/agents", headers=AUTH, json=args)

    handles = [
        r["photo"]
        for r in tool("list_photos", selection="shoot", offset=0, limit=5).json()[
            "photos"
        ]
    ]

    def begin():
        review = tool("audit_gallery", photos=handles[:2]).json()["review"]
        for _ in range(200):
            if (
                tool(
                    "gallery_status", review=review, section="backlight", offset=0
                ).json()["status"]
                == "done"
            ):
                return review
            time.sleep(0.01)
        pytest.fail("never completed")

    def propose(token, **args):
        return tool(
            "propose_gallery_fixes",
            **{"review": token, "topic": "backlight", "care": "highlights", **args},
        )

    def pending():
        return client.get("/studio/agents", headers=AUTH).json()["pending"]

    def measure(token, photo):
        return tool(
            "measure_gallery_fix",
            review=token,
            photo=photo,
            topic="backlight",
            care="highlights",
        )

    n = gallery.db.query_one("SELECT COUNT(*) AS n FROM jobs")["n"]
    first = begin()
    assert measure(first, handles[1]).status_code == 409
    assert measure(first, handles[2]).status_code == 409
    proof = measure(first, handles[0]).json()
    assert proof["photo"] == handles[0] and not proof["applied"]
    assert proof["tested"] >= 1 and proof["eligibleForReview"]
    assert proof["faces"][0]["target"] and proof["faces"][0]["remaining"] == "backlight"
    assert proof["faces"][0]["before"] < proof["faces"][0]["after"]
    assert not pending()
    for forbidden in ("ticket", "crop", ".jpg", "image", "stamp", "recipe"):
        assert forbidden not in json.dumps(proof)
    assert propose(first, photos=handles).status_code == 400
    assert propose(first, topic="light").status_code == 400
    assert propose(first, topic="white").status_code == 409
    assert propose(first, topic="red", care="standard").status_code == 409
    result = propose(first)
    assert result.json() == {
        "queued": True,
        "applied": False,
        "count": 1,
        "topic": "backlight",
        "care": "highlights",
    }
    old = pending()[0]
    assert old["group"] == ["0"]
    second = begin()
    assert measure(first, handles[0]).status_code == 403
    assert propose(first).status_code == 403 and not pending()
    assert manage(action="review", shoot="a", id=old["id"]).status_code == 409
    assert propose(second).is_success
    new = pending()[0]
    assert gallery.db.query_one("SELECT COUNT(*) AS n FROM jobs")["n"] == n
    selected = manage(action="review", shoot="a", id=new["id"]).json()
    assert not pending()
    report = gallery.get_job(selected["job"])["result"]
    assert report["topic"] == "backlight" and [c["id"] for c in report["checks"]] == [
        "0"
    ]
    assert manage(action="review", shoot="a", id=new["id"]).status_code == 409
    local = client.post(
        "/studio/a/lighting",
        headers=AUTH,
        json={"job": selected["job"], "index": 0, "action": "lightOption"},
    ).json()
    assert local["trial"]["remaining"] == proof["faces"][0]["remaining"]
    assert local["trial"]["after"]["median"] == proof["faces"][0]["after"]
    assert local["trial"]["effective"] == proof["change"]
    assert (
        local["ticket"]
        and measure(second, handles[0]).json()["faces"] == proof["faces"]
    )
    Image.new("RGB", (420, 330), "white").save(gallery.root / "0.jpg")
    assert measure(second, handles[0]).status_code == 409
    assert (
        client.post(
            "/studio/a/lighting",
            headers=AUTH,
            json={"job": selected["job"], "index": 0, "action": "lightOption"},
        ).status_code
        == 409
    )
    assert not gallery.db.query("SELECT * FROM studio_changes")
    assert manage(action="disconnect").is_success
    assert propose(second).status_code == 403
    assert measure(second, handles[0]).status_code == 403


def test_gallery_local_preview_recovery_preserves_agent_read_boundary(
    client, gallery, lit_run, monkeypatch
):
    from aos_engine import studio_gallery, training_edits

    gallery.db.execute(
        "UPDATE predictions SET after_path=NULL WHERE frame_id IN ('0','1','4')"
    )
    calls = []

    def refresh(fid):
        calls.append(fid)
        path = str(gallery.root / f"{fid}.jpg")
        gallery.db.execute(
            "UPDATE predictions SET after_path=? WHERE frame_id=?", (path, fid)
        )
        return {"after_path": path}

    monkeypatch.setattr(gallery, "review_prediction", refresh)
    monkeypatch.setattr(training_edits, "local_file", lambda path: path.name != "1.jpg")
    report = studio_gallery.scan(gallery, "a", "shoot")
    assert report["incomplete"] == ["0", "1"] and not calls
    job = client.post(
        "/studio/a/gallery", headers=AUTH, json={"scope": "shoot"}
    ).json()["job_id"]
    for _ in range(300):
        info = gallery.get_job(job)
        if info["status"] != "running":
            break
        time.sleep(0.01)
    assert info["status"] == "done"
    assert info["result"]["incomplete"] == ["1"] and calls == ["0"]
    assert info["result"]["read"] == 3


@pytest.mark.parametrize("matched", [False, True])
@pytest.mark.parametrize("strong", [False, True])
def test_gallery_face_brush_dry_review_xmp_and_undo(
    client, gallery, data_root, face_light, monkeypatch, strong, matched
):
    import numpy as np

    from aos_engine import portrait_brush, studio_face_fill, studio_gallery

    gallery.db.execute("UPDATE frames SET width=420,height=330,orientation=1")
    changed = False

    def proof(fid, control, value, local, **kwargs):
        assert control == "studio_local"
        with Image.open(gallery.root / f"{fid}.jpg") as im:
            rgb = np.asarray(im, np.float32) / 255
        pixels = gallery._apply_local(rgb, {"local": local}, gallery.get_frame(fid))
        buf = BytesIO()
        Image.fromarray(np.rint(pixels * 255).astype("uint8")).save(
            buf, format="JPEG", quality=97
        )
        return buf.getvalue() + (b"x" if changed else b"")

    monkeypatch.setattr(gallery, "adjustment_proof", proof)
    report = studio_gallery.scan(gallery, "a", "shoot", ["0"])
    plan = studio_gallery.corrections(gallery, "a", report, "backlight", "face")
    with pytest.raises(ValueError):
        studio_gallery.corrections(gallery, "a", report, "white", "face")
    job = studio_gallery.open_corrections(gallery, "a", plan)

    def call(action, **args):
        return client.post(
            "/studio/a/lighting",
            headers=AUTH,
            json=dict(job=job, action=action, **args),
        )

    from aos_engine import studio_camera_raw as adobe

    monkeypatch.setattr(adobe, "available", lambda raw: True)
    card = call("lightOption", index=0).json()
    assert card.get("ticket"), str(
        card.get("unavailable") or card["trial"].get("caution")
    )
    assert card["trial"]["remaining"] == "backlight"
    more = card["moreLight"]
    assert more["ticket"] != card["ticket"]
    assert more["trial"]["after"]["median"] >= card["trial"]["after"]["median"] + 3
    assert more["trial"]["effective"] > 0.5
    assert more["trial"]["newClips"] <= 0.5
    ticket = (more if strong else card)["ticket"]
    assert card["canProof"] and more["canProof"]
    verify = {"index": 0, "ticket": ticket, "face": card["face"], "confirm": True}
    renders = []

    def camera(raw, stamp, before, after):
        assert not portrait_brush.read(before, 1)
        assert portrait_brush.read(after, 1)[0][3] == pytest.approx(
            (more if strong else card)["trial"]["effective"]
        )
        renders.append(stamp)
        return tuple(Image.new("RGB", (420, 330), (c, c, c)) for c in (40, 70))

    monkeypatch.setattr(adobe, "render", camera)
    for override in (
        {"index": False},
        {"face": "other"},
        {"confirm": 1},
        {"ticket": "unknown"},
        {"path": "RAW"},
    ):
        assert call("cameraRaw", **(verify | override)).status_code == 409
    assert not renders
    response = call("cameraRaw", **verify)
    assert response.status_code == 200, response.text[:180]
    assert response.headers["cache-control"] == "no-store"
    assert len(response.json()["baseline"]) == 64
    assert response.json()["gain"] == 30 and response.json()["ticket"] == ticket
    assert len(renders) == 1
    assert not gallery.prediction("0").get("local")
    assert not list(gallery.root.rglob("*.xmp"))

    def soft(raw, stamp, before, after):
        assert not portrait_brush.read(before, 1)
        ev = portrait_brush.read(after, 1)[0][3]
        assert 0 < ev <= 0.5
        renders.append(ev)
        current = Image.new("RGB", (420, 330), (40,) * 3)
        trial = current.copy()
        trial.paste((40 + response.json()["studioGain"],) * 3, (130, 115, 290, 215))
        return current, trial

    monkeypatch.setattr(adobe, "render", soft)
    key = response.json()["matchKey"]
    assert call("cameraRaw", **verify, match=False).status_code == 409
    assert call("cameraRaw", **verify, match="forged").status_code == 409
    assert call("cameraRaw", **verify, match=key, ev=0.18).status_code == 409
    assert (
        call(
            "cameraRaw",
            **dict(verify, ticket=(card if strong else more)["ticket"]),
            match=key,
        ).status_code
        == 409
    )
    assert len(renders) == 1
    adjusted = call("cameraRaw", **verify, match=key)
    assert adjusted.status_code == 200, adjusted.text[:160]
    result = adjusted.json()
    assert result["matchedTicket"] != ticket and result["attempts"] == 1
    assert result["gain"] == response.json()["studioGain"]
    assert result["xmpEV"] == pytest.approx(renders[-1])
    with monkeypatch.context() as failed:

        def no_match(*args):
            raise adobe.NoMatch("No closer setting.")

        failed.setattr(adobe, "match", no_match)
        held = call("cameraRaw", **verify, match=key)
        assert held.status_code == 200 and held.json() == {
            "ticket": ticket,
            "baseline": result["baseline"],
            "unavailable": "No closer setting.",
        }
        assert call("cameraRaw", **verify, match=key).status_code == 409
    assert not gallery.prediction("0").get("local")
    assert not list(gallery.root.rglob("*.xmp"))

    def edited_during_proof(*args):
        nonlocal changed
        changed = True
        return camera(*args)

    monkeypatch.setattr(adobe, "render", edited_during_proof)
    assert call("cameraRaw", **verify).status_code == 409
    changed = False
    sibling = card if strong else more
    if strong:
        card = more
    t = card["trial"]
    import base64

    with Image.open(BytesIO(base64.b64decode(t["mask"]))) as mask:
        assert mask.mode == "RGBA" and mask.getpixel((210, 165))[3] > 170
        assert mask.getpixel((0, 0))[3] == 0
    assert t["control"] == "faceFill" and t["tested"] == 3 and t["spill"] < 0.1
    assert not gallery.prediction("0").get("local")
    choices = [
        {"index": 0, "ticket": result["matchedTicket"] if matched else card["ticket"]}
    ]
    original_choice = [{"index": 0, "ticket": ticket}]
    assert (
        call(
            "applyLights", selected=choices + original_choice, confirm=True
        ).status_code
        == 409
    )
    other = [{"index": 0, "ticket": sibling["ticket"]}]
    assert (
        call("applyLights", selected=choices + other, confirm=True).status_code == 409
    )
    changed = True
    assert call("applyLights", selected=choices, confirm=True).status_code == 409
    assert not gallery.prediction("0").get("local")
    changed = False
    adjacent = Path(gallery.get_frame("0")["path"]).with_suffix(".xmp")
    adjacent.write_text("protected")
    assert call("applyLights", selected=choices, confirm=True).status_code == 409
    assert adjacent.read_text() == "protected"
    adjacent.unlink()
    from aos_engine.studio_edits import Changes

    write = Changes._write

    def raced(*args, **kwargs):
        adjacent.write_text("concurrent")
        return write(*args, **kwargs)

    with monkeypatch.context() as race:
        race.setattr(Changes, "_write", raced)
        assert call("applyLights", selected=choices, confirm=True).status_code == 409
        assert adjacent.read_text() == "concurrent"
        assert not gallery.prediction("0").get("local")
    adjacent.unlink()
    receipt = call("applyLights", selected=choices, confirm=True).json()
    assert receipt["frames"] == ["0"]
    assert call("applyLights", selected=choices, confirm=True).status_code == 409
    pred = gallery.prediction("0")
    key = studio_face_fill.KEY
    assert pred["local"][key]["ev"] == t["effective"]
    assert (
        gallery._local_recipe(pred, {"skin": 0.2, key: {"ev": 1}})[key]
        == pred["local"][key]
    )
    assert not list(gallery.root.rglob("*.xmp"))
    packet = gallery.write_xmp("a", delivery_frame=gallery.get_frame("0"))["text"]
    approved_ev = result["xmpEV"] if matched else t["effective"]
    assert portrait_brush.read(packet, 1)[0][3] == pytest.approx(approved_ev)
    assert ("adobe" in pred["local"][key]) is matched
    planned = client.get("/studio/a/inspect/0", headers=AUTH).json()["faceBrush"]
    assert planned["matched"] is matched and planned["enabled"]
    assert planned["studioEV"] == t["effective"] and planned["xmpEV"] == approved_ev
    assert ("atApproval" in planned) is matched
    for previews in (False, True):
        client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "shoot": "a",
                "confirm": True,
                "details": True,
                "previews": previews,
            },
        ).raise_for_status()
        headers = {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

        def agent(name, headers=headers, **args):
            response = client.post(
                "/studio-agent", headers=headers, json={"name": name, "arguments": args}
            )
            response.raise_for_status()
            return response.json()

        photo = agent("list_photos", selection="edited", limit=3, offset=0)["photos"][
            0
        ]["photo"]
        detail = agent("inspect_photo", photo=photo)["faceBrush"]
        report = agent("lightroom_readiness", scope="shoot")
        assert report["checkFirst"] == ([] if matched else [photo])
        assert report["faceBrushes"]["matched" if matched else "original"] == 1
        assert "token" not in report and "ids" not in report
        assert detail == {
            k: v for k, v in planned.items() if previews or k != "atApproval"
        }
        assert not {"ticket", "points", "radius", "frame", "path"}.intersection(detail)

    def stage():
        return gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)

    path = Path(stage()["files"][0])
    assert path.parent == gallery.root / "sidecars/a"
    assert stage()["files_updated"] == 1
    assert len(portrait_brush.read(path.read_text(), 1)) == 1
    assert portrait_brush.read(path.read_text(), 1)[0][3] == pytest.approx(approved_ev)
    first = path.read_bytes()
    path.write_bytes(first + b" ")
    assert stage()["files_updated"] == 0 and path.read_bytes() == first + b" "
    path.write_bytes(first)
    assert (
        client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": "undo", "token": receipt["token"], "confirm": True},
        ).json()["count"]
        == 1
    )
    assert not gallery.prediction("0").get("local")
    assert client.get("/studio/a/inspect/0", headers=AUTH).json()["faceBrush"] is None
    assert call("applyLights", selected=other, confirm=True).status_code == 409
    assert (
        call("applyLights", selected=original_choice, confirm=True).status_code == 409
    )
    assert call("cameraRaw", **verify, match=key).status_code == 409
    assert stage()["files_updated"] == 1
    assert not portrait_brush.read(path.read_text(), 1)
    assert not (gallery.root / "0.xmp").exists()


def test_lightroom_readiness_limits_to_eligible_brushes(client, gallery, data_root):
    from aos_engine.studio_face_fill import KEY

    fill = {"points": [[0.2, 0.25]] * 3, "radius": 0.08, "ev": 0.5}
    for i in range(5):
        recipe = {KEY: fill if i != 2 else {**fill, "ev": 9}, "enabled": i != 3}
        gallery.db.execute(
            "UPDATE predictions SET local_json=? WHERE frame_id=?",
            (json.dumps(recipe), str(i)),
        )
    protected = data_root / "1.xmp"
    protected.write_text("existing")
    gallery.db.execute("UPDATE frames SET rating=5 WHERE id='0'")

    def check(scope):
        return client.get(
            "/studio/a/lightroom-readiness", headers=AUTH, params={"scope": scope}
        )

    assert check("scene").status_code == 409
    report = check("shoot").json()
    assert report["eligible"] == 2 and report["checkFirst"] == ["0"]
    assert report["existing"] == report["protected"] == report["rejected"] == 1
    assert report["faceBrushes"] == {
        "matched": 0,
        "original": 1,
        "invalid": 1,
        "disabled": 1,
    }
    assert check("stars").json()["total"] == 1
    client.post(
        "/studio/agents",
        headers=AUTH,
        json={
            "action": "connect",
            "shoot": "a",
            "confirm": True,
            "details": False,
            "previews": False,
        },
    ).raise_for_status()
    ticket = json.loads((data_root / "Studio session.json").read_text())["ticket"]
    public = client.post(
        "/studio-agent",
        headers={"X-Studio-Session": ticket},
        json={"name": "lightroom_readiness", "arguments": {"scope": "shoot"}},
    ).json()
    assert public == {
        k: v for k, v in report.items() if k not in ("checkFirst", "faceBrushes")
    }
    assert not {"ids", "token"}.intersection(report)
    assert protected.read_text() == "existing" and list(data_root.rglob("*.xmp")) == [
        protected
    ]


def test_sync_keeps_reviewed_face_brush_on_its_own_frame(gallery, monkeypatch):
    from aos_engine.studio_face_fill import KEY
    from aos_photo import transfer

    monkeypatch.setattr(transfer, "_refresh", lambda *args: {})
    for i in ["0", "1"]:
        local = {
            "enabled": True,
            "skin": 0.4 if i == "0" else 0.1,
            KEY: {
                "points": [[0.1 + int(i) * 0.35, 0.2]] * 3,
                "radius": 0.06,
                "ev": 0.32,
            },
        }
        gallery.db.execute(
            "UPDATE predictions SET local_json=? WHERE frame_id=?",
            (json.dumps(local), i),
        )
    saved = gallery.prediction("1")["local"][KEY]
    transfer.apply_transfer(
        gallery, "a", "0", ["1", "2"], {"local_masks": True}, set(), {}
    )
    assert gallery.prediction("1")["local"][KEY] == saved
    assert gallery.prediction("1")["local"]["skin"] == 0.4
    assert KEY not in gallery.prediction("2")["local"]


def test_one_photo_brush_keeps_scope_and_never_uses_an_ordinary_lighting_job(
    client, gallery, face_light, monkeypatch
):
    gallery.db.execute("UPDATE frames SET width=420,height=330,orientation=1")
    route = "/studio/a/lighting"

    def call(**body):
        return client.post(route, headers=AUTH, json=body)

    def scan(**kw):
        return call(
            **{
                "action": "scan",
                "scope": "photo",
                "frame": "0",
                "faces": "shade",
                "care": "face",
                **kw,
            }
        )

    for bad in [
        {"scope": "shoot"},
        {"scope": "group", "group": ["0"]},
        {"faces": "bright"},
        {"frame": "absent"},
        {"photo": "0"},
        {"points": [[0.1, 0.1]]},
        {"care": "standard"},
    ]:
        assert scan(**bad).status_code == 409

    def complete(reply):
        job = reply.json()["job_id"]
        for _ in range(150):
            status = gallery.get_job(job)
            if status["status"] == "done":
                return job, status["result"]
            time.sleep(0.01)
        pytest.fail("Lighting job did not finish")

    other, _ = complete(call(action="scan", scope="photo", frame="0", faces="shade"))
    assert call(action="lightOption", job=other, index=0).status_code == 409
    job, result = complete(scan())
    assert result["care"] == "face" and [x["id"] for x in result["checks"]] == ["0"]
    assert call(action="try", job=job, index=0).status_code == 409
    assert call(action="lightOption", job=job, index=1).status_code == 409

    def proof(fid, control, delta, settings, **kw):
        assert (
            fid == "0"
            and control == "studio_local"
            and "studio_face_fill_v1" in settings
        )
        with Image.open(gallery.root / "0.jpg") as im:
            im.paste((48, 48, 48), (113, 91, 307, 239))
            buf = BytesIO()
            im.save(buf, format="JPEG", quality=97)
            return buf.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", proof)
    card = call(action="lightOption", job=job, index=0).json()
    assert card["trial"]["control"] == "faceFill" and card["ticket"]
    assert not gallery.prediction("0").get("local")
    assert call(
        action="applyLights",
        job=job,
        selected=[{"index": 0, "ticket": card["ticket"]}],
        confirm=True,
    ).json()["frames"] == ["0"]
    assert not gallery.prediction("1").get("local")


def test_group_face_agent_retargets_only_same_review_area(
    client, gallery, face_light, monkeypatch
):
    import numpy as np

    boxes = [
        {"left": 0.12, "top": 0.25, "right": 0.34, "bottom": 0.65},
        {"left": 0.62, "top": 0.25, "right": 0.87, "bottom": 0.65},
    ]
    monkeypatch.setattr(face_light, "regions", lambda _: [*boxes])
    gallery.db.execute("UPDATE frames SET width=420,height=330,orientation=1")
    im = Image.new("RGB", (420, 330), (205,) * 3)
    im.paste((47,) * 3, (50, 82, 144, 215))
    im.paste((42,) * 3, (260, 82, 366, 215))
    im.save(gallery.root / "0.jpg", quality=97)

    def proof(fid, control, value, local, **kwargs):
        assert control == "studio_local"
        with Image.open(gallery.root / f"{fid}.jpg") as source:
            rgb = np.asarray(source, np.float32) / 255
        pixels = gallery._apply_local(rgb, {"local": local}, gallery.get_frame(fid))
        out = BytesIO()
        Image.fromarray(np.rint(pixels * 255).astype("uint8")).save(
            out, format="JPEG", quality=97
        )
        return out.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", proof)
    assert client.post(
        "/studio/agents",
        headers=AUTH,
        json={
            "action": "connect",
            "details": True,
            "previews": True,
            "shoot": "a",
            "confirm": True,
        },
    ).is_success
    token = json.loads((gallery.root / "Studio session.json").read_text())["ticket"]

    def call(name, **args):
        return client.post(
            "/studio-agent",
            headers={"X-Studio-Session": token},
            json={"name": name, "arguments": args},
        )

    photo = call("list_photos", selection="shoot", offset=0, limit=5).json()["photos"][
        0
    ]["photo"]

    def begin():
        review = call("audit_gallery", photos=[photo]).json()["review"]
        for _ in range(150):
            status = call(
                "gallery_status", review=review, section="backlight", offset=0
            ).json()
            if status["status"] == "done":
                return {"photo": photo, "review": review, "topic": "backlight"}
            time.sleep(0.01)
        pytest.fail("audit failed")

    start = gallery.db.query_one("SELECT count(*) AS n FROM jobs")
    args = begin()
    proof = call("measure_gallery_fix", **args, care="face").json()
    assert proof["targetFace"] == 2 and proof["faces"][0]["centerPct"] == [23, 45]
    region = proof["faces"][0]["region"]
    request = {"region": region, **args}
    trial = call("measure_group_face", **request).json()
    assert trial["targetFace"] == 1 and trial["control"] == "faceFill"
    assert trial["faces"][0]["after"] > trial["faces"][0]["before"]
    assert trial["faces"][1]["after"] == trial["faces"][1]["before"]
    assert trial["guidance"] and "Adobe" in trial["renderer"]
    assert not trial["applied"] and not gallery.prediction("0").get("local")
    for forbidden in ("ticket", ".jpg", "recipe", "image", "crop", "stamp"):
        assert forbidden not in json.dumps(trial)
    assert call("measure_group_face", **request, care="standard").status_code == 400
    assert call("measure_group_face", **args, region="0" * 24).status_code == 409
    assert call("measure_group_face", **args, region=1).status_code == 400
    assert call("cameraRaw", **args).status_code == 400
    assert call("measure_group_face", **begin(), region=region).status_code == 409
    assert call("measure_group_face", **request).status_code == 403
    assert not client.get("/studio/agents", headers=AUTH).json()["pending"]
    assert gallery.db.query_one("SELECT count(*) AS n FROM jobs") == start


def test_face_preview_waits_for_an_editor_refresh_only(
    light_cards, gallery, lit_run, monkeypatch
):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from aos_engine import studio_light_set

    call, _ = lit_run()
    lock = gallery._preview_lock
    entered = threading.Event()
    waits = []

    class Observe:
        def acquire(self, *, timeout):
            waits.append(timeout)
            entered.set()
            return lock.acquire(timeout=timeout)

        def release(self):
            lock.release()

    monkeypatch.setattr(gallery, "_preview_lock", Observe())
    with ThreadPoolExecutor(max_workers=1) as pool:
        with lock:
            future = pool.submit(call, "lightOption", 0)
            assert entered.wait(timeout=2)
        card = future.result(timeout=4).json()
        assert card["ticket"] and waits[0] == studio_light_set.PREVIEW_WAIT
        choices = [{"index": 0, "ticket": card["ticket"]}]
        with lock:
            denied = call("applyLights", selected=choices, confirm=True)
        assert denied.status_code == 409 and waits[-1] == 0
    assert not gallery.db.query("select * from studio_changes")


def _proof_versions(request, **extra):
    moves = {"Exposure2012": 0.2}
    return request(
        "preview",
        **{
            "scope": "group",
            "group": ["0", "1", "2", "3"],
            "frame": "0",
            "changes": moves,
            "proofVersions": {
                "take": 2,
                "takes": [{"Exposure2012": -0.1}, moves, None, {"Exposure2012": 0.35}],
            },
            **extra,
        },
    )


@pytest.mark.parametrize("borrowed", [True, False])
def test_individual_proof_versions_replace_moves_and_undo_together(
    gallery, sheet, borrowed
):
    request, start = sheet
    if borrowed:
        plan = _proof_versions(request).json()
        assert plan["proofVersions"] == {"take": 2, "available": [1, 2, 4]}
        assert len(plan["takes"]) == 1  # No injection into local chat history.
    else:
        plan = request(
            "revise", token=start()["token"], frame="0", changes={"Exposure2012": -0.1}
        ).json()
        assert plan["proofVersions"] == {"take": 2, "available": [1, 2]}
    key = plan["token"]

    def sliders():
        return [
            r["sliders_json"]
            for r in gallery.db.query(
                "select sliders_json from predictions order by frame_id"
            )
        ]

    before = sliders()

    def trial(frame, **kw):
        return request("checkProof", token=key, frame=frame, **kw)

    batch = trial("0").json()
    assert batch["take"] == 2
    sample = trial("1", take=1).json()
    adjusted = trial("1", take=1, instruction="exposure +0.05").json()
    assert sample["changes"] == {"Exposure2012": -0.1 if borrowed else 0.2}
    assert adjusted["changes"] == {"Exposure2012": -0.05 if borrowed else 0.25}
    assert len({sample["ticket"], adjusted["ticket"], batch["ticket"]}) == 3
    for value in [None, 0, 3, 9, True, 1.0, "2", ["2"]]:
        assert trial("1", take=value).status_code == 409
    assert trial("3", take=1).status_code == 409
    assert trial("1", take=1, changes={"Exposure2012": 0.7}).status_code == 409
    assert trial("1", take=1, gentler=adjusted["ticket"]).status_code == 409
    assert sliders() == before
    selected = [{"frame": p["frame"], "ticket": p["ticket"]} for p in [batch, adjusted]]
    saved = request("applyChecked", token=key, selected=selected, confirm=True).json()
    assert saved["frames"] == ["0", "1"]
    after = sliders()
    assert after[2:] == before[2:]
    assert [json.loads(row)[0]["value"] for row in after[:2]] == (
        [0.2, 0.05] if borrowed else [-0.1, 0.35]
    )
    assert request("undo", token=saved["undo"]["token"], confirm=True).is_success
    assert sliders() == before


def test_version_ticket_replacement_and_protected_proof_instructions(gallery, sheet):
    request, _ = sheet
    for i in range(3):
        row = gallery.db.query_one(
            "SELECT sliders_json FROM predictions WHERE frame_id=?", (str(i),)
        )
        rows = json.loads(row["sliders_json"])
        rows.append(
            {
                "name": "Contrast2012",
                "value": 5,
                "band_lo": -6,
                "band_hi": 8,
                "locked": i == 1,
                "override": 5 if i == 2 else None,
            }
        )
        gallery.db.execute(
            "UPDATE predictions SET sliders_json=? WHERE frame_id=?",
            (json.dumps(rows), str(i)),
        )
    moves = {"Exposure2012": 0.2}
    pair = {"take": 1, "takes": [moves, {"Contrast2012": 6}]}
    for bad in [
        True,
        None,
        {},
        {"take": True, "takes": [moves, moves]},
        {"take": 2, "takes": pair["takes"]},
        {"take": 1, "takes": [moves] * 9},
        {"take": 1, "takes": [moves, {"Exposure2012": 1}]},
        {"take": 1, "takes": [moves, {"Exposure2012": True}]},
        {"take": 1, "takes": [moves, {"grain": 1}]},
    ]:
        assert _proof_versions(request, proofVersions=bad).status_code == 409
    assert (
        _proof_versions(
            request, proofVersions=pair, preserve=["Contrast2012"]
        ).status_code
        == 409
    )
    token = _proof_versions(request, preserve=["Contrast2012"]).json()["token"]
    assert (
        request(
            "checkProof", frame="0", token=token, instruction="contrast +5"
        ).status_code
        == 409
    )
    assert (
        request(
            "checkProof", frame="0", token=token, take=1, instruction="contrast +5"
        ).status_code
        == 409
    )
    token = _proof_versions(request, proofVersions=pair).json()["token"]
    first = request("checkProof", frame="0", token=token).json()
    for frame in ["1", "2"]:
        assert (
            request("checkProof", frame=frame, token=token, take=2).status_code == 409
        )
    other = request("checkProof", frame="0", token=token, take=2).json()
    assert other["changes"] == {"Contrast2012": 6}
    assert (
        request(
            "applyChecked",
            token=token,
            selected=[{"frame": "0", "ticket": first["ticket"]}],
            confirm=True,
        ).status_code
        == 409
    )
    assert not gallery.db.query("select * from studio_changes")


@pytest.mark.parametrize("mode", ["normal", "different", "late", "expired"])
def test_proof_detail_verifies_both_images_without_changing_approval(
    gallery, sheet, monkeypatch, mode
):
    request, _ = sheet
    token = _proof_versions(request).json()["token"]
    first = request("checkProof", token=token, frame="1").json()
    clock = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: clock)
    candidate = request("checkProof", token=token, frame="1", take=1).json()
    selected = {"frame": "1", "ticket": candidate["ticket"]}

    def detail(**options):
        return request(
            "proofDetail", **{"token": token, **selected, "batch": False, **options}
        )

    for extra in [
        {"batch": 1},
        {"ticket": first["ticket"]},
        {"frame": "2"},
        {"take": 1},
        {"confirm": True},
    ]:
        assert detail(**extra).status_code == 409
    clock += 400
    pair = detail(batch=True).json()
    assert pair["ticket"] == candidate["ticket"] and pair["batch"]
    baseline = detail().json()
    assert pair["right"] == baseline["right"]
    assert len({pair["right"], pair["left"], baseline["left"]}) == 3
    if mode == "different":
        original = gallery.adjustment_proof
        monkeypatch.setattr(
            gallery, "adjustment_proof", lambda *a, **kw: original("1", "exposure", 0.9)
        )
        assert detail().status_code == 409
    if mode == "late":
        from aos_engine import studio_proofs

        original = studio_proofs._baseline

        def interrupt(*args, **kwargs):
            monkeypatch.setattr(studio_proofs, "_baseline", original)
            assert request("checkProof", token=token, frame="1", take=4).is_success
            return original(*args, **kwargs)

        monkeypatch.setattr(studio_proofs, "_baseline", interrupt)
        assert detail().status_code == 409
    if mode == "expired":
        clock += 202
        assert detail().status_code == 409
    assert not gallery.db.query("select * from studio_changes")
    result = request("applyChecked", token=token, selected=[selected], confirm=True)
    assert result.is_success == (mode == "normal")


def test_proof_edge_map_matches_meter_new_pixels_and_channel_overlap():
    import base64

    from aos_engine.studio_find import limits, meter
    from aos_engine.studio_proofs import _edge_map

    def marks(a, b):
        def reading(img):
            return limits(meter(img))

        raw = base64.b64decode(_edge_map(a, b, reading(a), reading(b)))
        with Image.open(BytesIO(raw)) as im:
            return [im.getpixel((x, 0)) for x in range(im.width)]

    before = Image.new("RGB", (6, 1), (124, 124, 124))
    before.putpixel((0, 0), (0, 0, 0))
    before.putpixel((1, 0), (255, 255, 255))
    after = before.copy()
    after.putpixel((2, 0), (252, 252, 252))
    after.putpixel((3, 0), (3, 3, 3))
    after.putpixel((4, 0), (251, 251, 251))
    after.putpixel((5, 0), (4, 4, 4))
    transparent = (0, 0, 0, 0)
    blue = (36, 160, 255, 220)
    orange = (255, 87, 54, 220)
    assert marks(before, after) == [
        transparent,
        transparent,
        orange,
        blue,
        transparent,
        transparent,
    ]
    after = before.copy()
    after.putpixel((2, 0), (255, 200, 128))
    after.putpixel((3, 0), (200, 0, 128))
    after.putpixel((4, 0), (253, 0, 128))
    assert marks(before, after) == [
        transparent,
        transparent,
        orange,
        blue,
        (196, 95, 255, 225),
        transparent,
    ]
    assert marks(before, before) == [transparent] * 6


def test_proof_detail_map_is_only_for_warnings_and_never_applied(sheet):
    request, start = sheet
    token = start()["token"]

    def view(fid, **extra):
        item = request("checkProof", token=token, frame=fid, **extra).json()
        return request(
            "proofDetail", frame=fid, token=token, ticket=item["ticket"], batch=False
        ).json()

    assert not view("0")["overlay"]
    bright = view("1")
    assert bright["overlay"]
    normal = view("1", instruction="exposure -0.1")
    assert not normal["overlay"]
    assert request(
        "applyChecked",
        token=token,
        confirm=True,
        selected=[{"frame": "1", "ticket": normal["ticket"]}],
    ).is_success


def test_agent_refines_one_pending_recipe_without_retargeting_or_applying(
    client, gallery, data_root
):
    def manage(action, **args):
        return client.post(
            "/studio/agents", headers=AUTH, json=dict(action=action, shoot="a", **args)
        )

    def pending():
        return client.get("/studio/agents", headers=AUTH).json()["pending"]

    def connect(details):
        assert manage("connect", confirm=True, details=details).is_success
        return {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

    def call(name, **args):
        return client.post(
            "/studio-agent", headers=auth, json={"name": name, "arguments": args}
        )

    auth = connect(False)
    assert call("pending_edits").status_code == 403
    assert manage("disconnect").is_success
    auth = connect(True)
    handles = [
        p["photo"]
        for p in call("list_photos", selection="shoot", limit=3, offset=0).json()[
            "photos"
        ]
    ]
    group = handles[:2][::-1]
    assert call(
        "propose_selection_edit", photos=group, request="warmer and softer"
    ).is_success
    first = pending()[0]
    (edit,) = call("pending_edits").json()["edits"]
    rev = edit["revision"]
    assert edit == {
        "revision": rev,
        "photos": group,
        "changes": {"Temperature": 220, "Clarity2012": -8},
    }
    assert first["id"] != rev and manage("review", id=rev).status_code == 409

    def change(r, **args):
        return call("revise_pending_edit", revision=r, **args)

    for extra in ({"photos": handles}, {"apply": True}, {"scope": "shoot"}):
        assert change(rev, changes={"Temperature": 110}, **extra).status_code == 400
    for invalid in ({}, {"Exposure2012": 2}, {"Tint": True}, {"Texture": 0}):
        assert change(rev, changes=invalid).status_code == 400
    assert change(rev, changes=edit["changes"]).status_code == 409
    assert pending() == [first]
    for _ in range(7):
        assert call("propose_history", photo=handles[0]).is_success
    rest = pending()[1:]
    amounts = {"Temperature": 110, "Clarity2012": -8}
    result = change(rev, changes=amounts).json()
    assert result["queued"] and not result["applied"] and result["count"] == 2
    assert pending()[1:] == rest and pending()[0]["id"] != first["id"]
    assert manage("review", id=first["id"]).status_code == 409
    assert change(rev, changes={"Tint": 2}).status_code == 409
    assert (
        change(result["revision"], changes={"Tint": 2}, photos=group).status_code == 400
    )
    gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='0'")
    assert change(result["revision"], changes={"Tint": 2}).status_code == 409
    gallery.db.execute("UPDATE frames SET pick=1 WHERE id='0'")
    reviewed = manage("review", id=pending()[0]["id"]).json()
    assert reviewed["group"] == first["group"] and reviewed["changes"] == amounts
    assert reviewed["revised"] and reviewed["reviewSet"]
    assert call("pending_edits").json()["edits"] == []
    assert change(result["revision"], changes={"Tint": 2}).status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_changes")
    assert manage("disconnect").is_success
    assert call("pending_edits").status_code == 403


def test_shoot_tickets_cover_only_intended_eligible_frames(client, gallery, data_root):
    def manage(action, **args):
        return client.post(
            "/studio/agents", headers=AUTH, json=dict(action=action, shoot="a", **args)
        )

    def connect(details):
        assert manage("connect", confirm=True, details=details).is_success
        return {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

    def call(name, **args):
        return client.post(
            "/studio-agent", headers=auth, json={"name": name, "arguments": args}
        )

    def review():
        (item,) = client.get("/studio/agents", headers=AUTH).json()["pending"]
        return manage("review", id=item["id"]).json()

    def plan(scope="shoot"):
        return call("prepare_shoot", scope=scope).json()

    auth = connect(False)
    assert call("prepare_shoot", scope="shoot").status_code == 403
    auth = connect(True)
    db = gallery.db
    db.execute("DELETE FROM predictions WHERE frame_id='3'")
    db.execute("UPDATE frames SET inbound_json='{}' WHERE id='2'")
    assert plan("stars")["total"] == 0
    assert plan("shortlist")["total"] == 4
    result = plan()
    assert result["counts"] == {"first": 1, "edited": 2, "protected": 1, "excluded": 1}
    assert result["total"] == 5 and "jpg" not in json.dumps(result)
    first, edited = result["batches"]
    ref = edited["samples"][0]
    assert (
        call("propose_create_profile", photo=ref, profile="Portrait 204").status_code
        == 409
    )
    assert call("propose_create_profile", photo=ref, profile="Summer").is_success
    item = review()
    assert (
        item["mode"] == "create" and item["target"] == "0" and item["name"] == "Summer"
    )
    assert call("propose_batch_first", batch=edited["batch"]).status_code == 409
    assert call("propose_batch_first", batch=first["batch"]).json()["count"] == 1
    assert call("propose_batch_first", batch=first["batch"]).status_code == 409
    assert review()["group"] == ["3"]
    assert (
        call(
            "propose_batch_match", batch=edited["batch"], reference=ref, strength=65
        ).json()["count"]
        == 1
    )
    item = review()
    assert item["group"] == ["1"] and item["referenceFrame"] == "0"
    profile = {"profile": "Summer", "strength": 50}
    assert call(
        "propose_batch_profile", batch=plan()["batches"][1]["batch"], **profile
    ).is_success
    batch = plan()["batches"][1]["batch"]
    assert call("propose_batch_profile", batch=batch, **profile).status_code == 409
    assert review()["group"] == ["0", "1"]
    assert call(
        "propose_batch_delivery",
        batch=batch,
        format="jpeg",
        prefix="Proof",
        start=1001,
        long_edge=2000,
    ).is_success
    assert review()["delivery"]["start"] == 1001
    batch = plan()["batches"][1]["batch"]
    db.execute("UPDATE frames SET pick=-1 WHERE id='1'")
    assert call("propose_batch_profile", batch=batch, **profile).status_code == 409
    auth = connect(True)
    assert call("propose_batch_profile", batch=batch, **profile).status_code == 409
    assert not (gallery.root / "Studio profiles.json").exists()
    assert not gallery.prediction("3")


def test_shoot_partition_no_truncation_or_duplicate_frames(gallery):
    from aos_photo.agent_batches import prepare

    gallery.db.execute("""WITH RECURSIVE seq(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM seq WHERE i<2001)
        INSERT INTO frames(id, shoot_id, filename, path, captured_at, sort_index)
        SELECT 'raw'||i, 'a', i||'.arw', '/sample/'||i, 'later', i FROM seq""")
    session = {}
    plan = prepare(gallery, "a", session, "shoot", str)
    assert [b["count"] for b in plan["batches"]] == [1000, 1000, 1, 4]
    ids = [
        fid
        for _, stage, _, group in session["batches"].values()
        if stage == "first"
        for fid in group
    ]
    assert ids == [f"raw{i}" for i in range(1, 2002)]


def test_shoot_receipt_after_lost_reply_stale_edits_disconnect_and_disk_failure(
    client, gallery, data_root, monkeypatch
):
    import sqlite3

    from aos_photo import agent_receipts

    def manage(action, **args):
        return client.post(
            "/studio/agents", headers=AUTH, json=dict(action=action, shoot="a", **args)
        )

    def connect(details=True):
        assert manage("connect", confirm=True, details=details).is_success
        return {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

    def call(name, **args):
        return client.post(
            "/studio-agent", headers=auth, json={"name": name, "arguments": args}
        )

    def plan():
        return call("prepare_shoot", scope="shoot").json()["batches"][0]

    def status():
        return call("batch_status", batch=ticket).json()

    def pending():
        return client.get("/studio/agents", headers=AUTH).json()["pending"]

    def queue():
        return call("propose_batch_match", batch=ticket, reference=ref, strength=45)

    def full():
        raise sqlite3.OperationalError("private disk full")

    db = gallery.db
    auth = connect()
    first = plan()
    ticket, ref = first["batch"], first["samples"][0]
    assert status() == {"state": "unused"}
    with monkeypatch.context() as patch:
        patch.setattr(db, "transaction", full)
        response = queue()
        assert response.status_code == 409 and "private" not in response.text
    assert not pending() and status() == {"state": "unused"}
    assert queue().is_success
    assert status() == {
        "state": "waiting",
        "operation": "propose_batch_match",
        "count": 3,
        "changed": 0,
        "missing": 0,
        "sampleChanged": False,
        "completion": "unverified",
    }
    assert not queue().is_success
    (item,) = pending()
    # Preparing again expires unspent tickets but must not lose pending receipts.
    plan()
    assert status()["state"] == "waiting"
    db.execute("UPDATE predictions SET local_json='[]' WHERE frame_id='0'")
    assert status()["sampleChanged"] and status()["changed"] == 0
    assert manage("review", id=item["id"]).status_code == 409
    assert pending() == [item]
    assert manage("dismiss", id=item["id"]).is_success
    assert status()["state"] == "dismissed"
    ticket = plan()["batch"]
    assert queue().is_success
    (item,) = pending()
    grade = data_root / "color" / "a" / "1.json"
    grade.parent.mkdir(parents=True, exist_ok=True)
    grade.write_text("{}")
    assert status()["changed"] == 1
    assert manage("review", id=item["id"]).status_code == 409
    grade.unlink()
    with monkeypatch.context() as patch:
        patch.setattr(db, "transaction", full)
        assert manage("review", id=item["id"]).status_code == 409
    assert status()["state"] == "waiting"
    assert manage("review", id=item["id"]).is_success
    assert status()["state"] == "opened"
    db.execute("UPDATE predictions SET crop_json='{}' WHERE frame_id='2'")
    assert status()["changed"] == 1 and status()["completion"] == "unverified"
    opened = ticket
    ticket = plan()["batch"]
    assert queue().is_success
    assert manage("disconnect").is_success
    assert call("batch_status", batch=ticket).status_code == 403
    auth = connect(False)
    assert call("batch_status", batch=ticket).status_code == 403
    auth = connect()
    assert status()["state"] == "interrupted" and not pending()
    assert not queue().is_success
    assert call("batch_status", batch=opened).json()["state"] == "opened"
    assert agent_receipts.status(gallery, {"shoot": "b"}, opened) == {
        "state": "unknown"
    }
    db.execute("DELETE FROM frames WHERE id='2'")
    assert status()["missing"] == 1
    db.execute("DELETE FROM shoots WHERE id='a'")
    assert not db.query("SELECT batch FROM studio_batch_receipts")


def test_recover_bright_detail_scoped_measured_preview_and_review(
    client, gallery, data_root, monkeypatch
):
    import numpy as np

    from aos_engine import studio_sight

    db = gallery.db
    sliders = json.dumps(
        [
            {"name": k, "value": 0, "locked": False, "band_lo": -40, "band_hi": 40}
            for k in ("Highlights2012", "Contrast2012", "Exposure2012")
        ]
    )
    db.execute("UPDATE predictions SET sliders_json=? WHERE frame_id='0'", (sliders,))
    area = {"left": 0.5, "top": 0, "right": 1, "bottom": 1}
    face = {"left": 0, "top": 0, "right": 0.5, "bottom": 1}

    def proof(_, control, value, **kwargs):
        _y, x = np.mgrid[:128, :192]
        variant = control == "Contrast2012"
        texture = (13 if variant else 6) * np.sin(x / 3)
        light = 160 if not variant else (156 if value == -10 else 152)
        image = Image.fromarray(
            np.where(x < 96, light, 230 + texture).astype("uint8")
        ).convert("RGB")
        buf = BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", proof)
    monkeypatch.setattr(
        studio_sight,
        "locate",
        lambda im: {
            "areas": [{"kind": "face", "label": "Face", "area": face}],
            "unavailable": [],
        },
    )

    def detail(action, **args):
        return client.post(
            "/studio/a/detail",
            headers=AUTH,
            json={"action": action, "frame": "0", **args},
        )

    version = detail("open").json()["version"]
    req = {"area": area, "end": "high", "version": version}
    assert detail("recover", **{**req, "end": "low"}).status_code == 409
    report = detail("recover", **req).json()
    assert report["suggestion"]["changes"] == {"Contrast2012": -10}
    assert report["suggestion"]["faceShift"] == 4
    assert report["attempts"][-1]["hold"] == "face"
    preview = report["preview"]
    assert preview["control"] == "Contrast2012"
    opt = preview["options"][0]
    assert "token" not in report and opt["frame"] != preview["originalFrame"]
    assert detail("recover", **{**req, "area": face}).json()["hold"] == "area"
    pick = {**req, "control": "Contrast2012", "delta": -10}
    assert detail("review", render="stale", **pick).status_code == 409
    assert detail("review", render=opt["render"], **pick).json()["token"]

    def connection(enabled):
        client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "confirm": True,
                "details": True,
                "previews": enabled,
                "shoot": "a",
            },
        ).raise_for_status()
        return {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

    def call(name, **args):
        return client.post(
            "/studio-agent", headers=auth, json={"name": name, "arguments": args}
        )

    def handle():
        return call("list_photos", selection="shoot", offset=0, limit=1).json()[
            "photos"
        ][0]["photo"]

    tool = "preview_highlight_detail"
    auth = connection(False)
    old = handle()
    assert call(tool, photo=old, area=area).status_code == 403
    auth = connection(True)
    assert call(tool, photo=old, area=area).status_code == 403
    photo = handle()
    result = call(tool, photo=photo, area=area).json()
    assert result["suggestion"] == report["suggestion"] and not result["applied"]
    assert not any(
        k in json.dumps(result)
        for k in ('"token"', '"frame"', '"image"', '"preview"', "jpg", "path")
    )
    assert not client.get("/studio/agents", headers=AUTH).json()["pending"]
    assert (
        db.query_one("SELECT sliders_json FROM predictions WHERE frame_id='0'")[
            "sliders_json"
        ]
        == sliders
    )
    monkeypatch.setattr(
        studio_sight, "locate", lambda im: {"areas": [], "unavailable": ["faces"]}
    )
    assert call(tool, photo=photo, area=area).json()["hold"] == "vision"
    db.execute("UPDATE frames SET inbound_json='{}' WHERE id='0'")
    assert call(tool, photo=photo, area=area).status_code == 409
    assert detail("recover", **req).status_code == 409


def test_local_highlight_study_checks_shape_and_rejects_false_gains():
    import numpy as np

    from aos_engine import studio_fabric as fab

    y, x = np.mgrid[:160, :240]
    area = {"left": 0.25, "top": 0.25, "right": 0.75, "bottom": 0.75}

    def stripes(amp, axis, offset=235):
        return Image.fromarray(
            (offset + amp * np.sin(axis / 2)).astype(np.uint8)
        ).convert("RGB")

    before = stripes(6, x)
    after = fab._confine(before, stripes(15, x, 229), area)
    changed = np.asarray(after) != np.asarray(before)
    assert changed.any()
    changed[41:119, 61:179] = False
    assert not changed.any()
    assert fab._assess(before, after, area, [])["hold"] is None
    assert fab._assess(before, after, area, [area])["hold"] == "face"
    swapped = fab._confine(before, stripes(15, y, 229), area)
    assert fab._assess(before, swapped, area, [])["hold"] == "weak"
    assert fab._assess(before, stripes(15, x, 229), area, [])["hold"] == "spill"
    flat = Image.new("RGB", (240, 160), "white")
    assert fab._support(flat, after) == 0
    with pytest.raises(ValueError):
        fab._confine(before, after.resize((60, 120)), area)


def test_local_highlight_study_permissions_and_interruptions(
    client, gallery, data_root, monkeypatch
):
    import numpy as np

    from aos_engine import studio_edits
    from aos_engine import studio_fabric as fab

    changes = studio_edits.Changes(gallery, None)
    area = {"left": 0.22, "top": 0.24, "right": 0.7, "bottom": 0.72}
    tool = "study_local_highlights"

    def connect(enabled):
        client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "confirm": True,
                "shoot": "a",
                "details": True,
                "previews": enabled,
            },
        ).raise_for_status()
        auth = {
            "X-Studio-Session": json.loads(
                (data_root / "Studio session.json").read_text()
            )["ticket"]
        }

        def call(name, **args):
            return client.post(
                "/studio-agent", headers=auth, json={"name": name, "arguments": args}
            )

        return call, call("list_photos", selection="shoot", offset=0, limit=1).json()[
            "photos"
        ][0]["photo"]

    call, old = connect(False)
    assert call(tool, photo=old, area=area).status_code == 403
    call, photo = connect(True)
    assert call(tool, photo=old, area=area).status_code == 403
    assert call(tool, photo=photo, area=area).status_code == 409  # JPEG
    raw = data_root / "test.ARW"
    raw.write_bytes(b"local")
    gallery.db.execute(
        "UPDATE frames SET path=?, width=420,height=330,orientation=1 WHERE id='0'",
        (str(raw),),
    )
    assert call(tool, photo=photo, area=area).status_code == 409  # no cache
    cache = np.full((330, 420, 3), 0.9, dtype=np.float32)
    monkeypatch.setattr(
        gallery,
        "_linear",
        lambda frame, cache_only: cache if cache_only else pytest.fail(),
    )
    monkeypatch.setattr(gallery, "_develop_review", lambda frame, pred, source: source)
    flat = call(tool, photo=photo, area=area).json()
    assert flat["hold"] == "flat" and flat["selectedStops"] is None
    cache[:, :, :] += (0.04 * np.sin(np.arange(420) / 2))[None, :, None]
    original = cache.copy()
    monkeypatch.setattr(
        fab.sight, "report", lambda im: {"unavailable": ["faces"], "areas": []}
    )
    assert call(tool, photo=photo, area=area).json()["hold"] == "vision"
    monkeypatch.setattr(
        fab.sight, "report", lambda im: {"unavailable": [], "areas": []}
    )

    def revoke():
        if revoke.calls == 2:
            raise PermissionError("disconnected")
        revoke.calls += 1

    revoke.calls = 0
    with pytest.raises(PermissionError):
        fab.compare(changes, "a", "0", area, check=revoke)
    assert not fab.compare(changes, "a", "0", area, check=lambda: None)["applied"]
    assert np.array_equal(original, cache)

    with fab._SLOT:
        assert call(tool, photo=photo, area=area).status_code == 409

    # Model a shoulder in the tone curve. Light pulled down before development
    # recovers the original pattern, without granting an editable proposal.
    def develop(frame, pred, source):
        if source is cache or source.min() > 0.73:
            return cache  # unchanged at the first, gentlest strength
        return 0.86 + (cache - 0.9) * 1.8

    monkeypatch.setattr(gallery, "_develop_review", develop)
    response = call(tool, photo=photo, area=area).json()
    assert response["order"] == ["current", "local simulation"]
    assert response["attempts"][0]["hold"] == "weak"
    assert response["selectedStops"] == response["attempts"][-1]["stops"] == -0.33
    assert len(response["_images"]) == 2
    assert response["_images"][0] != response["_images"][1]
    assert response["attempts"][0]["faceMax"] is None
    assert not response["applied"] and "token" not in response

    def stale(im):
        gallery.db.execute("UPDATE frames SET rating=4 WHERE id='0'")
        return {"unavailable": [], "areas": []}

    monkeypatch.setattr(fab.sight, "report", stale)
    assert call(tool, photo=photo, area=area).status_code == 409
    assert raw.read_bytes() == b"local"
    assert not client.get("/studio/agents", headers=AUTH).json()["pending"]


def test_agent_order_matches_studio_grid_across_cameras_and_pages(
    client, gallery, data_root, monkeypatch
):
    from aos_photo import agent_batches

    db = gallery.db
    db.execute(
        "UPDATE frames SET captured_at=CASE WHEN id='4' THEN NULL ELSE 20-sort_index END"
    )
    db.execute("UPDATE frames SET sort_index=0, filename='!first.ARW' WHERE id='2'")
    db.execute("UPDATE frames SET rating=5 WHERE id IN ('2','3')")
    db.execute("DELETE FROM predictions WHERE frame_id IN ('1','2')")
    ids = [f["id"] for f in gallery.list_frames("a")]
    assert ids == ["2", "0", "1", "3", "4"]
    assert [
        f["id"] for f in client.get("/studio/a/summary", headers=AUTH).json()["frames"]
    ] == ids
    client.post(
        "/studio/agents",
        headers=AUTH,
        json={"action": "connect", "shoot": "a", "confirm": True, "details": True},
    ).raise_for_status()
    headers = {
        "X-Studio-Session": json.loads((data_root / "Studio session.json").read_text())[
            "ticket"
        ]
    }

    def page(selection, offset=0):
        reply = (
            client.post(
                "/studio-agent",
                headers=headers,
                json={
                    "name": "list_photos",
                    "arguments": {"selection": selection, "offset": offset, "limit": 2},
                },
            )
            .raise_for_status()
            .json()
        )
        return reply["photos"]

    photos = page("shoot") + page("shoot", 2) + page("shoot", 4)
    handles = [p["photo"] for p in photos]
    assert [bool(p["edited"]) for p in photos] == [False, True, False, True, True]
    assert [p["photo"] for p in page("stars")] == [handles[0], handles[3]]
    assert [p["photo"] for p in page("unedited")] == [handles[0], handles[2]]
    assert agent_batches.partition(gallery, "a", "shoot")["first"] == ["2", "1"]
    monkeypatch.setattr(
        agent_batches.studio_story,
        "read",
        lambda *a: {"selected": ["3", "0", "1", "2"]},
    )
    assert [p["photo"] for p in page("story")] == [handles[3], handles[1]]
    assert agent_batches.partition(gallery, "a", "story")["first"] == ["1", "2"]


def test_desktop_tools_revoked_and_bound_to_shoot(client, gallery):
    route = "/studio/desktop-tools"
    assert client.get(route).status_code == 401
    assert not client.get(route, headers=AUTH).json()["active"]
    connect = dict(action="connect", shoot="a", confirm=True, details=True)
    client.post("/studio/agents", headers=AUTH, json=connect).raise_for_status()
    session = client.get(route, headers=AUTH).json()
    assert "ticket" not in session

    def call(**extra):
        body = dict(session, name="shoot_summary", arguments={}, confirm=True)
        body.update(extra)
        return client.post(route, headers=AUTH, json=body)

    assert call().json()["total"] == 5
    assert call(confirm=False).status_code == 409
    assert call(shoot="wrong").status_code == 409
    assert call(name="execute").status_code == 400
    assert call(name="inspect_photo", arguments={"photo":"0"*24},frame="wrong").status_code == 409
    assert call(name="inspect_photo", arguments={"photo":"0"*24},frame="0").status_code == 200
    client.post("/studio/agents", headers=AUTH, json=connect).raise_for_status()
    assert call().status_code == 409


def test_desktop_openai_consent_history_tools_and_verification(client, monkeypatch):
    from aos_engine import studio_director as d
    import base64
    import httpx

    pref = "/studio/planner-mode"
    assert client.get(pref,headers=AUTH).json()=={"cloud":False}
    assert client.post(pref,headers=AUTH,json={"cloud":1}).status_code==400
    client.post(pref,headers=AUTH,json={"cloud":True}).raise_for_status()
    assert client.get(pref,headers=AUTH).json()=={"cloud":True}
    seen=[]
    selected=["adjust",dict(scope="frame",description="Softer light",moves={"Exposure2012":.3,"Contrast2012":-7})]

    def mock(self,url,**options):
        seen.append(options["json"])
        return httpx.Response(200,request=httpx.Request("POST",url),json={"status":"completed","output":[
            {"type":"function_call","name":selected[0],"arguments":json.dumps(selected[1])}]})

    monkeypatch.setattr(httpx.Client,"post",mock)
    q="Edit entire set to look light and airy"
    def ask(consent=True,**extra):
        return client.request("POST","/studio/director",headers=AUTH,json={
            "key":"test-fake-credential","consent":consent,"request":{"prompt":q,**extra}})
    assert ask(False).status_code==400
    assert ask(history=["sk-abc"]).status_code==400
    assert ask(images=["example"]).status_code==400
    assert ask(history=["a"]*7).status_code==400
    assert not seen
    def result(**kw):
        return json.loads(ask(**kw).json()["plan"])
    assert result(history=["edit this one"])["scope"]=="shoot"
    assert seen[-1]["store"] is False and "test-fake" not in str(seen)
    assert seen[-1]["tool_choice"]["name"]=="adjust"
    selected[1]["moves"]["Exposure2012"]=5
    assert ask().status_code==502
    selected[:]=["shoot_summary",{}]
    assert result(tools=True)["intent"]=="tool"
    assert {t["name"] for t in seen[-1]["tools"]}==set(studio_mcp.TOOLS)|{"answer"}
    assert ask().status_code==502
    selected[:]=["check_pair",dict(verdict="uncertain",reason="Check the whites.")]
    buf=BytesIO()
    Image.new("RGB",(20,14)).save(buf,"JPEG",exif=b"Exif\x00\x00PrivateMetadata")
    small=base64.b64encode(buf.getvalue()).decode()
    assert ask(review=True,vision=True,images=[small]).status_code==400
    assert result(review=True,vision=True,images=[small,small])["verdict"]=="uncertain"
    for item in seen[-1]["input"][0]["content"][1:]:
        assert b"PrivateMetadata" not in base64.b64decode(item["image_url"].split(",")[1])


def test_desktop_preserves_explicit_ev_and_current_photo():
    from aos_engine.studio_director import parse

    def proposal(prompt,scope="frame"):
        return parse("propose_photo_edit",dict(scope=scope,photo="1"*24,
                    control="Exposure2012",delta=200),review=False,tools=True,prompt=prompt)

    result=proposal("MCP: propose a small exposure lift of 0.2 EV on the current photo only")
    assert result["args"]["delta"]==.2
    assert result["args"]["photo"]=="0"*24
    assert proposal("lower exposure by 0.3 stops")["args"]["delta"]==-.3
    for request in ["lift brightness", "raise by 3 EV", "0.2 EV or 0.4 EV"]:
        with pytest.raises(ValueError):
            proposal(request)
    with pytest.raises(ValueError):
        proposal("this photo only 0.1 EV",scope="shoot")


def test_mcp_editor_display_is_permission_bound_cached_and_revision_checked(client, gallery, monkeypatch):
    from aos_engine import adobe_develop
    def connect(allow):
        client.post("/studio/agents", headers=AUTH, json=dict(
            action="connect", shoot="a", confirm=True, details=True, previews=allow)).raise_for_status()
        ticket = json.loads((gallery.root / "Studio session.json").read_text())["ticket"]
        def call(name, **args):
            return client.post("/studio-agent", headers={"X-Studio-Session": ticket},
                               json={"name": name, "arguments": args})
        h = call("list_photos", selection="shoot", offset=0, limit=5).json()["photos"][0]["photo"]
        return lambda view: call("photo_preview", photo=h, view=view)
    def proof(engine, fid, *, cached_only):
        assert cached_only and fid == "0"
        return next(paths)
    monkeypatch.setattr(adobe_develop, "preview", proof)
    paths = iter([])
    assert connect(False)("renderers").status_code == 403
    preview = connect(True)
    display = str(gallery.root / "2.jpg")
    paths = iter([None, None, display, display, display, display, display, None])
    native = preview("catalog").json()
    assert native["renderer"] == "catalog fallback"
    assert preview("renderers").status_code == 409
    saved = preview("catalog").json()
    assert saved["renderer"] == "Adobe display"
    pair = preview("renderers").json()
    assert pair["order"] == ["native", "Adobe display"]
    assert "aligned" in pair["displayDifference"]
    assert pair["_images"] == native["_images"] + saved["_images"]
    assert pair["_images"][0] != pair["_images"][1]
    assert preview("renderers").status_code == 409
