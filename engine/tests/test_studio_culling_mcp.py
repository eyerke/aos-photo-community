"""External clients can inspect a live review but never supply an applied change."""

import base64
import json
import subprocess
import sys
from io import BytesIO

import pytest
from PIL import Image
from test_shortlist import AUTH, catalog  # noqa: F401

from aos_engine import studio_mcp
from aos_photo import cull_session


@pytest.fixture
def setup(client, catalog):  # noqa: F811
    db = catalog.db
    folder = catalog.root / "previews" / "s"
    folder.mkdir(parents=True)
    for n, fid in enumerate("abcdef"):
        out = folder / f"{fid}.jpg"
        Image.new("RGB", (920, 500), (n * 20, 100, 30)).save(out, comment=b"private")
        db.execute(
            "UPDATE frames SET preview_path=?,group_id='one',captured_at=?,filename=? WHERE id=?",
            (str(out), f"2026-07-01T12:{n}0:00", "private-" + fid + ".arw", fid),
        )
    db.execute("UPDATE frames SET cull_score=3,pick=-1 WHERE id='d'")
    ticket = {}

    def manage(action, **kwargs):
        result = client.post(
            "/studio/agents",
            headers=AUTH,
            json={"action": action, "shoot": "s", **kwargs},
        )
        if action == "connect":
            assert result.is_success
            ticket["X-Studio-Session"] = json.loads(
                (catalog.root / "Studio session.json").read_text()
            )["ticket"]
        return result

    def call(name, **args):
        result = client.post(
            "/studio-agent", headers=ticket, json={"name": name, "arguments": args}
        )
        assert "private-" not in result.text and str(catalog.root) not in result.text
        return result

    def queue():
        return client.get("/studio/agents", headers=AUTH).json()["pending"]

    def flags():
        return db.query("SELECT id,pick,rating,locked_manual FROM frames ORDER BY id")

    return catalog, manage, call, queue, flags


def test_session_only_counts_then_paged_shortlist_review_and_revocation(setup):
    gallery, manage, call, queue, flags = setup
    before = flags()
    manage("connect", confirm=True)
    status = call("cull_status").json()
    assert status["total"] == 6 and status["flagged"] == 2 and status["scored"] == 5
    assert status["lastCompletedCull"]["ranker"] == "unrecorded"
    assert call("check_capture_times").json()["warnings"] == 0
    assert call("list_bursts", filter="all", offset=0, limit=4).status_code == 403
    opts = {"count": 3, "method": "timeline", "eyes": "include"}
    summary = call("preview_shortlist", **opts).json()
    assert (
        summary["selected"] == 3 and not summary["applied"] and "photos" not in summary
    )
    query = {
        "selection": "proposed",
        "offset": 0,
        "limit": 2,
        "review": summary["review"],
    }
    assert call("shortlist_page", **query).status_code == 403
    assert call("preview_shortlist", **{**opts, "count": True}).status_code == 400
    assert call("preview_shortlist", **opts, scope="subset").status_code == 400
    assert call("cull_status", shoot="other").status_code == 400
    manage("connect", confirm=True, details=True)
    assert call("shortlist_page", **query).status_code == 409
    query["review"] = call("preview_shortlist", **opts).json()["review"]
    first = call("shortlist_page", **query).json()
    assert len(first["items"]) == 2 and first["nextOffset"] == 2
    assert len(call("shortlist_page", **{**query, "offset": 2}).json()["items"]) == 1
    for _ in range(2):
        assert call("propose_shortlist", review=query["review"]).json() == {
            "applied": False,
            "queued": True,
        }
    (item,) = queue()
    assert item["options"] == opts
    assert flags() == before
    gallery.db.execute("UPDATE frames SET rating=1 WHERE id='c'")
    before = flags()  # Keep the intervening rating.
    assert manage("review", id=item["id"]).status_code == 409
    assert call("propose_shortlist", review=query["review"]).status_code == 409
    manage("dismiss", id=item["id"])
    new = call(
        "preview_shortlist", count=2, method="score", eyes="avoid-warnings"
    ).json()
    call("propose_shortlist", review=new["review"])
    (item,) = queue()
    assert manage("review", id=item["id"]).json()["intent"] == "shortlistPreview"
    assert manage("review", id=item["id"]).status_code == 409
    assert flags() == before
    manage("disconnect")
    assert call("cull_status").status_code == 403


def test_no_invented_timeline_coverage(setup):
    gallery, manage, call, queue, flags = setup
    gallery.db.execute("UPDATE frames SET captured_at='2026-07-01T12:01:00'")
    manage("connect", confirm=True)
    before = flags()
    assert (
        call(
            "preview_shortlist", count=3, method="timeline", eyes="include"
        ).status_code
        == 409
    )
    assert not queue() and flags() == before


def pair(call):
    page = call("list_bursts", filter="all", offset=0, limit=1).json()
    (row,) = page["items"]
    args = {"review": page["review"], "photo": row["photo"]}
    options = call("burst_alternatives", **args, offset=0, limit=1).json()
    assert options["nextOffset"] == 1
    assert row["firstAlternative"] == options["items"][0]["alternative"]
    return {**args, "alternative": row["firstAlternative"]}


@pytest.mark.parametrize("mode", ["both", "replace"])
def test_pair_requires_separate_in_app_approval_and_exact_ids(setup, client, mode):
    gallery, manage, call, queue, flags = setup
    before = flags()
    manage("connect", confirm=True, details=True)
    baseline = pair(call)
    assert call("compare_burst", **baseline).status_code == 403
    assert (
        call("propose_burst_choice", **baseline, choice=mode, confirm=True).status_code
        == 400
    )
    manage("connect", confirm=True, details=True, previews=True)
    assert call("compare_burst", **baseline).status_code == 409
    args = pair(call)
    assert (
        call("compare_burst", **{**args, "alternative": args["photo"]}).status_code
        == 409
    )
    result = call("compare_burst", **args).json()
    assert result["order"] == ["current", "alternative"] and len(result["_images"]) == 2
    for image in result["_images"]:
        decoded = Image.open(BytesIO(base64.b64decode(image)))
        assert (
            max(decoded.size) <= 768
            and not decoded.getexif()
            and "comment" not in decoded.info
        )
    receipt = call("propose_burst_choice", **args, choice=mode).json()
    assert receipt["flaggedAfter"] == 2 + (mode == "both")
    assert not receipt["applied"] and receipt["queued"]
    (proposal,) = queue()
    accepted = manage("review", id=proposal["id"]).json()
    assert accepted["target"] == "b"
    sid = "/shoots/s/shortlist/alternatives"
    body = {
        "action": "preview",
        "frame": "b",
        "partner": {"id": accepted["replacement"], "intent": mode},
    }
    plan = client.post(sid, headers=AUTH, json=body).json()
    assert plan["revision"] == proposal["cullRevision"]
    assert len(plan["pairs"][0]["options"]) == 1
    assert flags() == before and not queue()
    assert call("propose_burst_choice", **args, choice=mode).is_success
    (item,) = queue()
    gallery.db.execute("UPDATE frames SET locked_manual=1 WHERE id='b'")
    assert call("compare_burst", **args).status_code == 409
    assert manage("review", id=item["id"]).status_code == 409
    assert not gallery.db.query("SELECT token FROM shortlist_history")


def test_interrupted_queue_or_cache_escape_never_returns_pixels(setup, tmp_path):
    gallery, manage, call, queue, flags = setup
    manage("connect", confirm=True, details=True, previews=True)
    before = flags()
    job = gallery.create_job("cull", "s")
    assert call("cull_status").json()["busy"]
    assert call("list_bursts", filter="long", offset=0, limit=2).status_code == 409
    gallery.finish_job(
        job["id"],
        {"culling_model": {"ranker": "LightGBM LambdaRank", "dinov2_onnx": 4}},
    )
    assert call("cull_status").json()["lastCompletedCull"] == {
        "ranker": "LightGBM LambdaRank",
        "dinov2Frames": 4,
    }
    other = tmp_path / "b.jpg"
    Image.new("RGB", (200, 200)).save(other)
    gallery.db.execute("UPDATE frames SET preview_path=? WHERE id='b'", (str(other),))
    args = pair(call)
    assert call("compare_burst", **args).status_code == 409
    assert not queue() and flags() == before


def test_isolated_mcp_survives_valid_and_invalid_neutral_spots(tmp_path):
    assert cull_session.TOOLS <= studio_mcp.TOOLS.keys()
    args = {"photo": "a" * 24, "version": "b" * 64, "points": [{"x": 0.5, "y": 0.5}]}
    messages = [
        {"method": "initialize", "id": 1},
        {"method": "notifications/initialized"},
    ]
    for i, body in enumerate([args, {**args, "points": [{"x": False, "y": 0.2}]}], 2):
        messages.append(
            {
                "method": "tools/call",
                "id": i,
                "params": {"name": "preview_white_balance", "arguments": body},
            }
        )
    messages.append({"method": "ping", "id": 4})
    p = subprocess.run(
        [sys.executable, "-I", studio_mcp.__file__],
        text=True,
        env={"AOS_DATA_DIR": str(tmp_path)},
        capture_output=True,
        check=True,
        input="".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages),
        timeout=10,
    )
    replies = [json.loads(line) for line in p.stdout.splitlines()]
    assert replies[1]["result"]["isError"] and replies[2]["error"]["code"] == -32602
    assert replies[3]["result"] == {}


def test_agent_requests_coalesce_while_busy_and_report_actual_latest_run(setup, client):
    gallery, manage, call, queue, flags = setup
    before = flags()
    manage("connect", confirm=True)
    for _ in range(2):
        assert call("propose_cull").json() == {"applied": False, "queued": True}
    (proposal,) = queue()
    assert proposal["scope"] == "shoot"
    older = gallery.create_job("cull", "s")
    assert manage("review", id=proposal["id"]).status_code == 409
    assert call("propose_cull").status_code == 409
    gallery.finish_job(
        older["id"], {"culling_model": {"ranker": "unavailable", "dinov2_onnx": 0}}
    )
    prior = call("cull_status").json()["lastCullRun"]
    assert prior and prior != older["id"]
    assert manage("review", id=proposal["id"]).json()["intent"] == "cull"
    assert call("cull_status").json()["lastCullRun"] == prior
    assert not queue()
    new = gallery.create_job("studio-cull", "s")
    gallery.finish_job(
        new["id"],
        {"culling_model": {"ranker": "LightGBM LambdaRank", "dinov2_onnx": 6}},
    )
    completed = call("cull_status").json()["lastCullRun"]
    assert completed and completed != prior
    stopped = gallery.create_job("studio-cull", "s")
    gallery.cancel_job(stopped["id"])
    status = call("cull_status").json()
    assert status["lastCullRequest"] == "cancelled"
    assert status["lastCompletedCull"] == {
        "ranker": "LightGBM LambdaRank",
        "dinov2Frames": 6,
    }
    marker = status.pop("lastCullRun")
    assert marker and marker != completed
    assert client.get("/studio/s/cull-status", headers=AUTH).json() == status
    manage("connect", confirm=True)
    assert call("cull_status").json()["lastCullRun"] != marker
    assert not client.get("/studio/s/cull-status").is_success
    assert flags() == before
    job = gallery.create_job("workflow", "s")
    gallery.finish_job(
        job["id"], {"culling_model": {"ranker": "unavailable", "dinov2_onnx": 3}}
    )
    assert call("cull_status").json()["lastCompletedCull"]["dinov2Frames"] == 3
    gallery.db.execute(
        "UPDATE jobs SET result_json=? WHERE id=?", ("broken", job["id"])
    )
    assert call("cull_status").json()["lastCompletedCull"]["ranker"] == "unrecorded"


def test_failed_tool_calls_return_bounded_recovery_hints():
    assert "list_bursts" in studio_mcp._recovery(409, "propose_burst_choice")
    assert "preview_shortlist" in studio_mcp._recovery(409, "shortlist_page")
    assert "session_status" in studio_mcp._recovery(403, "compare_burst")


def test_every_advertised_tool_survives_an_isolated_client_without_access(tmp_path):
    """Exercise each public schema through the executable with no live session."""

    def example(key, schema):
        if key == "area":
            return {"left": 0.2, "top": 0.2, "right": 0.8, "bottom": 0.8}
        if key == "points":
            return [{"x": 0.5, "y": 0.4}]
        if "enum" in schema:
            return schema["enum"][0]
        if "pattern" in schema:
            return "a" * (64 if "{64}" in schema["pattern"] else 24)
        if schema["type"] == "object":
            field = next(iter(schema["properties"]))
            return {field: example(field, schema["properties"][field])}
        if schema["type"] == "array":
            return [f"{i:024x}" for i in range(schema["minItems"])]
        return schema["maximum"]

    messages = [
        {"id": 1, "method": "initialize"},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
    ]
    for i, (name, (_, schema)) in enumerate(studio_mcp.TOOLS.items(), 3):
        args = {key: example(key, rule) for key, rule in schema.items()}
        assert studio_mcp.valid(name, args), name
        messages.append(
            {
                "id": i,
                "method": "tools/call",
                "params": {"name": name, "arguments": args},
            }
        )
    messages.append({"id": 1000, "method": "ping"})
    result = subprocess.run(
        [sys.executable, "-I", studio_mcp.__file__],
        env={"AOS_DATA_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
        input="".join(json.dumps(dict(jsonrpc="2.0", **m)) + "\n" for m in messages),
    )
    replies = [json.loads(s) for s in result.stdout.splitlines()]
    assert len(replies) == len(messages) - 1
    assert replies[-1]["id"] == 1000 and replies[-1]["result"] == {}
    assert len(replies[1]["result"]["tools"]) == len(studio_mcp.TOOLS)
    assert all(reply["result"]["isError"] for reply in replies[2:-1])
    assert str(tmp_path) not in result.stdout


def test_filtered_pair_evidence_is_exact_and_private(setup):
    gallery, manage, call, queue, flags = setup
    db = gallery.db
    before = flags()
    for fid, key, score in [
        ("b", "private-track", 0.3),
        ("c", "private-track", 0.81),
        ("d", "private-track", 0.82),
        ("d", "other", 0.84),
    ]:
        db.execute(
            "INSERT INTO faces(frame_id,shoot_id,person_key,bbox_json,eye_open,main) VALUES (?,'s',?,'[0.22,0.21,0.23,0.35]',?,1)",
            (fid, key, score),
        )
    db.execute("UPDATE frames SET eyes='open' WHERE id='d'")
    manage("connect", confirm=True, details=True, previews=True)
    eyes = call("list_bursts", filter="eyes", offset=0, limit=4).json()
    groups = call("list_bursts", filter="groups", offset=0, limit=4).json()
    (entry,) = groups["items"]
    assert entry["matchingCount"] == 1 and entry["count"] == 2
    assert eyes["items"][0]["reason"] == "eyes"
    assert eyes["items"][0]["firstAlternative"] != entry["firstAlternative"]
    evidence = {"status": "unmatched", "current": 1, "alternative": 2, "matched": 1}
    assert entry["reason"] == "check" and entry["comparison"] == evidence
    args = {"review": groups["review"], "photo": entry["photo"]}
    options = call("burst_alternatives", **args, offset=0, limit=4).json()
    assert options["items"][1]["comparison"] == evidence
    assert options["items"][1]["alternative"] == entry["firstAlternative"]
    args["alternative"] = entry["firstAlternative"]
    for response in [
        call("compare_burst", **args),
        call("propose_burst_choice", **args, choice="both"),
    ]:
        content = response.json()
        assert content["comparison"] == evidence and content["reason"] == "check"
        content.pop("_images", None)
        for key in ("boxes", "tracks", "private-track", "0.22", "person_key", ".arw"):
            assert key not in json.dumps([content, groups, options])
    assert len(queue()) == 1 and flags() == before
    db.execute("UPDATE faces SET eye_open=NULL WHERE frame_id='d'")
    assert call("compare_burst", **args).status_code == 409


def test_percentage_has_same_count_and_recheck_as_manual_preview(setup, client):
    gallery, manage, call, queue, flags = setup
    manage("connect", confirm=True)
    before = flags()
    opts = {"method": "score", "eyes": "include"}
    for value in (-1, 0, 101, True, 1.5, "20%"):
        assert (
            call("preview_shortlist_percent", percent=value, **opts).status_code == 400
        )
    assert (
        call("preview_shortlist_percent", percent=25, count=2, **opts).status_code
        == 400
    )
    preview = call("preview_shortlist_percent", percent=25, **opts).json()
    assert preview["count"] == preview["selected"] == 2
    assert preview["percent"] == 25 and not preview["applied"]
    assert not queue() and before == flags()
    token = preview["review"]
    assert call("propose_shortlist", review=token).json()["queued"]
    (item,) = queue()
    assert item["count"] == 2 and item["options"]["percent"] == 25
    gallery.db.execute("UPDATE frames SET cull_score=18 WHERE id='b'")
    assert call("propose_shortlist", review=token).status_code == 409
    assert manage("review", id=item["id"]).status_code == 409
    assert flags() == before


def test_size_guide_agrees_across_studio_and_agent_and_protects_manual_flags(
    setup, client
):
    gallery, manage, call, queue, flags = setup
    db = gallery.db
    manage("connect", confirm=True)
    db.execute("UPDATE frames SET group_id='two' WHERE id IN ('c','d')")
    db.execute("UPDATE frames SET group_id='three',cull_score=7 WHERE id='f'")
    db.execute("UPDATE frames SET blur=1 WHERE id='f'")
    before = flags()

    def check(n):
        summary = call("cull_status").json()["target"]
        assert (
            summary
            == client.get("/shoots/s/frames?review=true", headers=AUTH).json()[
                "shortlist_target"
            ]
        )
        assert summary["suggested"] == n and summary["protected"] == 1
        assert summary["maximum"] == 5
        assert "private-" not in json.dumps(summary)

    check(2)
    db.execute("UPDATE frames SET eyes='open' WHERE id='d'")
    db.execute(
        "INSERT INTO faces(frame_id,shoot_id,eye_open,main) VALUES ('d','s',0.1,0)"
    )
    db.execute("UPDATE frames SET blur=1 WHERE id='c'")
    check(None)
    db.execute("UPDATE faces SET eye_open=0.9 WHERE frame_id='d'")
    check(2)
    db.execute("UPDATE frames SET group_id=NULL WHERE id='d'")
    check(None)
    db.execute("UPDATE frames SET cull_score=NULL WHERE id='f'")
    assert call("cull_status").json()["target"]["unscored"] == 1
    assert not queue() and flags() == before


def test_compare_methods_only_pages_the_real_difference_with_details(setup):
    gallery, manage, call, queue, flags = setup
    options = {"count": 2, "method": "score", "eyes": "include"}
    args = {"selection": "score_only", "offset": 0, "limit": 1}
    manage("connect", confirm=True)
    before = flags()
    summary = call("preview_shortlist", **options).json()
    assert "differences" not in summary and "score_only" not in json.dumps(summary)
    assert summary["sameCount"]["replaced"] == 1
    assert call("shortlist_page", review=summary["review"], **args).status_code == 403
    manage("connect", confirm=True, details=True)
    signatures = []
    for method in ("score", "timeline"):
        result = call("preview_shortlist", **{**options, "method": method}).json()
        review = result["review"]
        (left,) = call("shortlist_page", review=review, **args).json()["items"]
        (right,) = call(
            "shortlist_page", review=review, **{**args, "selection": "timeline_only"}
        ).json()["items"]
        assert left["photo"] != right["photo"]
        assert not left["protected"] and not right["protected"]
        assert left["selectedEyeWarning"] and not right["selectedEyeWarning"]
        assert not left["eyesUncertain"] and not right["eyesUncertain"]
        assert "private-" not in json.dumps([left, right])
        signatures.append([left["photo"], right["photo"]])
    assert signatures[0] == signatures[1]
    gallery.db.execute("UPDATE frames SET locked_manual=1 WHERE id='c'")
    assert call("shortlist_page", review=review, **args).status_code == 409
    gallery.db.execute(
        "UPDATE frames SET captured_at=NULL,locked_manual=0 WHERE id='c'"
    )
    gallery.db.execute("UPDATE frames SET captured_at=NULL")
    fresh = call("preview_shortlist", **options).json()
    assert fresh["sameCount"] is None
    assert call("shortlist_page", review=fresh["review"], **args).status_code == 409
    assert not queue() and before == flags()


def test_required_photos_are_bound_to_original_review_and_private(setup):
    gallery, manage, call, queue, flags = setup
    gallery.db.execute("UPDATE frames SET rating=5 WHERE id in ('a','d')")
    before = flags()
    opts = {"percent": 25, "method": "score", "eyes": "include"}
    manage("connect", confirm=True)
    base = call("preview_shortlist_percent", **opts).json()
    assert "fiveStarOutside" not in base
    assert (
        call(
            "protect_shortlist", review=base["review"], source="stars", photos=[]
        ).status_code
        == 403
    )
    manage("connect", confirm=True, details=True)
    base = call("preview_shortlist_percent", **opts).json()
    assert base["fiveStarOutside"] == 1
    token = base["review"]

    def page(review, selection):
        return call(
            "shortlist_page", review=review, selection=selection, offset=0, limit=10
        ).json()["items"]

    (photo,) = page(token, "five_star_outside")
    handle = photo["photo"]
    assert len(handle) == 24
    for source, ids in (
        ("stars", [handle]),
        ("photos", []),
        ("photos", [handle] * 2),
        ("photos", ["b"]),
        ("stars", None),
    ):
        assert (
            call(
                "protect_shortlist", review=token, source=source, photos=ids
            ).status_code
            == 400
        )
    assert (
        call(
            "protect_shortlist", review=token, source="photos", photos=["0" * 24]
        ).status_code
        == 403
    )
    data = call("protect_shortlist", review=token, source="stars", photos=[]).json()
    assert data["mustKeep"] == {
        "source": "stars",
        "required": 2,
        "recovered": 1,
        "displaced": 1,
        "extra": 0,
        "eyeWarnings": 1,
        "duplicatesOrMisfires": 0,
    }
    assert (
        data["fiveStarOutside"] == 0
        and data["percent"] == 25
        and data["count"] == data["selected"] == 2
    )
    kept = data["review"]
    assert kept != token
    assert len(page(kept, "required")) == 2
    assert page(kept, "recovered")[0]["photo"] == handle
    assert page(kept, "displaced")[0]["photo"] == page(token, "proposed")[1]["photo"]
    assert not page(kept, "extra")
    args = {"source": "photos", "photos": [handle]}
    assert call("protect_shortlist", review=kept, **args).status_code == 409
    named = call("protect_shortlist", review=token, **args).json()
    assert named["mustKeep"]["required"] == 1
    assert handle not in str(named) and '"d"' not in json.dumps(named)
    assert call("propose_shortlist", review=named["review"]).json()["queued"]
    (item,) = queue()
    review = manage("review", id=item["id"]).json()
    assert review["options"]["mustKeep"] == {"source": "photos", "photos": ["d"]}
    assert call("propose_shortlist", review=kept).json()["queued"]
    (item,) = queue()
    assert before == flags()
    gallery.db.execute("UPDATE frames SET rating=4 WHERE id='d'")
    assert manage("review", id=item["id"]).status_code == 409
    assert call("protect_shortlist", review=token, **args).status_code == 409
    assert call("propose_shortlist", review=kept).status_code == 409
    manage("connect", confirm=True, details=True)
    new = call("preview_shortlist_percent", **opts).json()
    assert call("protect_shortlist", review=new["review"], **args).status_code == 403


def test_audit_pages_and_add_only_proposals_require_details_and_fresh_flags(setup):
    gallery, manage, call, queue, flags = setup
    gallery.db.execute("UPDATE frames SET rating=5 WHERE id='d'")
    before = flags()
    manage("connect", confirm=True)
    summary = call("audit_cull").json()
    assert "items" not in summary and summary["candidates"] == 2
    query = {"selection": "all", "review": summary["review"], "limit": 1, "offset": 0}
    assert call("cull_audit_page", **query).status_code == 403
    manage("connect", confirm=True, details=True)
    assert call("cull_audit_page", **query).status_code == 409
    query["review"] = call("audit_cull").json()["review"]
    result = call("cull_audit_page", **query).json()
    assert result["nextOffset"] == 1 and "id" not in result["items"][0]
    first = result["items"][0]["photo"]
    second = call("cull_audit_page", **dict(query, offset=1)).json()["items"][0][
        "photo"
    ]
    assert first != second
    params = {"review": query["review"], "photos": [first, second]}
    assert (
        call(
            "propose_flag_additions", **dict(params, photos=[first, first])
        ).status_code
        == 400
    )
    wrong = call("list_photos", selection="shortlist", limit=1, offset=0).json()[
        "photos"
    ][0]["photo"]
    assert (
        call("propose_flag_additions", **dict(params, photos=[wrong])).status_code
        == 409
    )
    assert call("propose_flag_additions", **params).json() == {
        "before": 2,
        "after": 4,
        "applied": False,
        "queued": True,
    }
    (item,) = queue()
    assert manage("review", id=item["id"]).json()["additions"] == ["c", "d"]
    assert not queue() and before == flags()
    call("propose_flag_additions", **params)
    (item,) = queue()
    gallery.db.execute("UPDATE frames SET rating=1 WHERE id='d'")
    assert call("cull_audit_page", **query).status_code == 409
    assert call("propose_flag_additions", **params).status_code == 409
    assert manage("review", id=item["id"]).status_code == 409


def test_exchange_requires_details_and_binds_the_exact_removals(setup):
    gallery, manage, call, queue, flags = setup
    db = gallery.db
    db.execute(
        "UPDATE frames SET scene_id='w',captured_at='2026-01-01T01:00',eyes='open' WHERE id IN ('a','b')"
    )
    db.execute("UPDATE frames SET rating=5 WHERE id='c'")
    before = flags()
    name = "propose_flag_exchange"
    manage("connect", confirm=True)
    assert (
        call(
            name, review=call("audit_cull").json()["review"], photos=["0" * 24]
        ).status_code
        == 403
    )
    manage("connect", confirm=True, details=True)
    review = call("audit_cull").json()["review"]
    first = call(
        "cull_audit_page", selection="stars", review=review, offset=0, limit=10
    ).json()["items"][0]["photo"]
    params = {"review": review, "photos": [first]}
    assert call(name, **params, approval="apply").status_code == 400
    result = call(name, **params).json()
    assert result["queued"] and not result["applied"]
    assert result["after"] == result["before"] == 2
    assert len(result["leaving"][0]) == len(result["retained"][0]) == 24
    assert result["leaving"] != result["retained"] and "approval" not in result
    (item,) = queue()
    assert manage("review", id=item["id"]).json()["exchangeApproval"]
    assert not queue() and flags() == before
    call(name, **params)
    (item,) = queue()
    db.execute("INSERT INTO shoot_covers VALUES ('s','b')")
    assert manage("review", id=item["id"]).status_code == 409
    assert flags() == before


def test_story_selection_permissions_cache_revision_and_undo(setup, client, monkeypatch):
    import time
    from aos_engine import story_cull

    engine, manage, call, queue, flags = setup
    before = flags()
    args = dict(count=3, method="story", eyes="include")
    manage("connect", confirm=True, details=True)
    assert call("prepare_story_cull").status_code == 403
    assert call("preview_shortlist", **args).status_code == 403
    manage("connect", confirm=True, details=True, previews=True)
    assert call("preview_shortlist", **args).status_code == 409
    monkeypatch.setattr(story_cull.studio_story, "classifier", lambda: True)
    measured = []
    def describe(path):
        measured.append(path)
        return dict(chapter="Portraits", texture=False, soft=False, people=True)
    monkeypatch.setattr(story_cull, "describe", describe)
    for _ in range(80):
        info = call("prepare_story_cull").json()
        if info["status"] == "ready":
            break
        time.sleep(.02)
    assert len(measured) == info["measured"] == 6
    plan = call("preview_shortlist", **args).json()
    assert plan["story"]["chapters"] == {"Portraits": 3}
    assert call("propose_shortlist", review=plan["review"]).json()["queued"]
    (item,) = queue()
    assert flags() == before
    opts = dict(n=3, exact=True, story=True, revision=item["cullRevision"])
    path = "/shoots/s/select-top"
    assert client.post(path, headers=AUTH, json=dict(opts,story=False)).status_code == 400
    result = client.post(path, headers=AUTH, json=opts).json()
    assert result["selected"] == 3
    assert client.post("/shoots/s/shortlist/undo", headers=AUTH, json={"token":result["undo"]}).is_success
    assert flags() == before
    assert len(measured) == 6
    measured[0].write_bytes(b"changed")
    assert call("preview_shortlist", **args).status_code == 409
    assert flags() == before


def test_story_risks_are_deferred_not_deleted():
    from aos_engine.story_cull import choose
    frames = [dict(id=k, filename=k, cull_score=i, group_id=None, scene_id=None) for i,k in enumerate("abcdef")]
    times = dict(a=1,b=2,c=1,d=2,e=3,f=4)
    data = {k:dict(people=True, chapter="Portraits") for k in "abcd"}
    data.update(e=dict(texture=True), f=dict(soft=True))
    def select(n, pinned=()):
        return choose(frames,[f for f in frames if f["id"] not in pinned],pinned,n,set(),times,data)
    assert set(select(2)) == {"c","d"}
    assert set(select(4)) == set("abcd")
    assert set(select(3,("e",))) == set("cde")
    assert set(select(6)) == set("abcdef")


def test_story_detail_definition_and_surface_context(tmp_path, monkeypatch):
    import numpy as np
    from PIL import Image
    from aos_engine import story_cull

    path = tmp_path / "preview.png"
    info = dict(tags=["wood_processed", "material"], faces=0, vision=True, area=0)
    monkeypatch.setattr(story_cull.studio_story, "describe", lambda p: info)
    Image.new("L", (512, 384), 120).save(path)
    surfaces = story_cull.describe(path)
    assert surfaces["texture"] and surfaces["soft"]
    info["tags"].append("ring")
    assert not story_cull.describe(path)["texture"]
    grid = (np.indices((384, 512))[0] // 6 % 2 * 255).astype(np.uint8)
    Image.fromarray(grid).save(path)
    assert not story_cull.risk(story_cull.describe(path))
    info.update(tags=["brick"], faces=1, area=.1)
    assert not story_cull.describe(path)["texture"]
    info["vision"] = False
    with pytest.raises(ValueError):
        story_cull.describe(path)


def test_story_saves_small_detail_on_a_surface_and_protects_scene_diversity():
    import numpy as np
    from aos_engine.story_cull import choose, localized_detail

    texture = np.tile(np.arange(384) % 32, (384, 1)).astype("uint8")
    assert not localized_detail(texture)
    texture[44:82, 37:86] = 158
    assert localized_detail(texture)
    frames = [dict(id=k, filename=k, scene_id=scene, cull_score=score)
              for k, scene, score in [('a', 'portrait', 10), ('b', 'portrait', 9), ('c', 'detail', 2)]]
    times = dict.fromkeys('abc', 1)
    signals = {k: dict(people=True, chapter="Portraits") for k in 'ab'}
    signals['c'] = dict(chapter="Details")
    assert choose(frames, frames, [], 2, set(), times, signals) == ['a', 'c']


def test_story_preserves_usable_timeline_and_only_refills_weak_slots():
    from aos_engine import story_cull, shortlist_timeline

    frames = [dict(id=k, filename=k, scene_id=k, group_id=k, cull_score=i)
              for i, k in enumerate("abcdefgh")]
    times = {k: i % 2 for i, k in enumerate("abcdefgh")}
    initial = shortlist_timeline.choose(frames, frames, [], 4, set(), times)
    signals = {k: dict(people=k not in initial, chapter="Details") for k in times}
    def choose():
        return story_cull.choose(frames, frames, [], 4, set(), times, signals)
    assert choose() == initial
    signals[initial[0]]["soft"] = True
    revised = choose()
    assert len(set(revised)) == 4
    assert set(initial) - set(revised) == {initial[0]}


def test_story_recovers_unrepresented_minute_without_bypassing_eligibility():
    from aos_engine.story_cull import choose

    frames = [
        dict(id=k, filename=k, group_id=k, scene_id=k, cull_score=score,
             captured_at="2026-01-01T12:" + stamp)
        for k, score, stamp in [('a', 10, '00:10'), ('b', 9, '11:10'), ('c', 8, '06:10'),
                                ('d', 7, '07:45'), ('e', 1, '06:25')]
    ]
    signals = {k: dict(people=True, chapter="Moments") for k in 'abde'}
    signals['c'] = dict(soft=True)
    times = dict(a=1, b=2, c=1, d=1, e=1)
    assert set(choose(frames, frames, [], 3, set(), times, signals)) == set('abe')
    assert set(choose(frames, frames[:-1], [], 3, set(), times, signals)) == set('abd')


def test_wedding_cull_permission_model_separation_proposal_and_undo(setup, client, monkeypatch):
    import time
    from aos_engine import story_cull, wedding_moments

    engine, manage, call, queue, flags = setup
    manage("connect", confirm=True, details=True)
    args = dict(count=3, method="wedding", eyes="include")
    assert call("prepare_wedding_cull").status_code == 403
    assert call("preview_shortlist", **args).status_code == 403
    manage("connect", confirm=True, details=True, previews=True)
    monkeypatch.setattr(story_cull.studio_story, "classifier", lambda: True)
    assert call("prepare_wedding_cull").status_code == 409
    monkeypatch.setattr(wedding_moments, "FILES", {})

    class Local:
        def __init__(self, folder):
            pass

        def scores(self, path):
            return [.32 if name == "Signing" else .20 for name in wedding_moments.PROMPTS]

    monkeypatch.setattr(wedding_moments, "Model", Local)
    monkeypatch.setattr(story_cull, "describe", lambda path: dict(chapter="Moments", texture=False, soft=False))
    before = flags()
    for _ in range(80):
        if call("prepare_wedding_cull").json()["status"] == "ready":
            break
        time.sleep(.02)
    plan = call("preview_shortlist", **args).json()
    assert plan["wedding"]["moments"] == {"Signing": 3}
    assert plan["wedding"]["coverage"]["Ceremony"] == dict(shoot=6, shortlist=3)
    assert call("prepare_wedding_cull").json()["coverage"]["Ceremony"] == dict(shoot=6)
    assert call("preview_shortlist", **dict(args, method="story")).status_code == 409
    page = call("shortlist_page", review=plan["review"], selection="proposed", offset=0, limit=3).json()
    assert all(row["subject"]["moment"] == "Signing" for row in page["items"])
    assert call("propose_shortlist", review=plan["review"]).json()["queued"]
    item, = queue()
    assert item["options"]["method"] == "wedding" and flags() == before
    body = dict(n=3, exact=True, story=True, wedding=True, revision=item["cullRevision"])
    result = client.post("/shoots/s/select-top", headers=AUTH, json=body).json()
    assert result["selected"] == 3
    assert client.post("/shoots/s/shortlist/undo", headers=AUTH, json={"token": result["undo"]}).is_success
    assert flags() == before
    engine.db.execute("UPDATE frames SET captured_at=NULL WHERE id='a'")
    assert call("preview_shortlist", **args).status_code == 409


def test_personal_review_binds_profile(setup, client):
    from aos_engine import personal_cull
    from test_personal_cull import samples
    engine, manage, call, queue, flags = setup
    args = dict(count=3, method="personal", eyes="include")
    manage("connect", confirm=True)
    assert call("preview_shortlist", **args).status_code == 403
    manage("connect", confirm=True, details=True)
    assert call("preview_shortlist", **args).status_code == 409
    dest = engine.root / "personal-cull" / "candidate.json"
    dest.parent.mkdir()
    before = flags()
    dest.write_text(json.dumps(personal_cull.train([samples(1), samples(2)])))
    plan = call("preview_shortlist", **args).json()
    assert plan["personal"]["changed"] == 0
    assert call("propose_shortlist", review=plan["review"]).is_success
    dest.write_text(json.dumps(personal_cull.train([samples(1), samples(3)])))
    body = dict(n=3, exact=True, spread=True, personal=True, revision=queue()[0]["cullRevision"])
    response = client.post("/shoots/s/select-top", headers=AUTH, json=body)
    assert response.status_code == 400 and "shoot changed" in response.text
    assert before == flags()


def test_live_bridge_pins_the_first_connection_even_before_first_tool(tmp_path, monkeypatch):
    import time
    monkeypatch.setenv("AOS_DATA_DIR", str(tmp_path))
    path = tmp_path / "Studio session.json"
    early = studio_mcp._Connection()
    with pytest.raises(studio_mcp.ReviewError, match="Connect one shoot"):
        early.current()
    first = dict(ticket="a"*32, port=50001, until=int(time.time())+120)
    path.write_text(json.dumps(first))
    path.chmod(0o600)
    initialized = studio_mcp._Connection()
    assert early.current() == first
    replacement = dict(first, ticket="b"*32)
    path.write_text(json.dumps(replacement))
    for connection in (early, initialized):
        with pytest.raises(studio_mcp.ReviewError, match="restart") as error:
            connection.current()
        assert all(info["ticket"] not in str(error.value) for info in (first, replacement))
    assert studio_mcp._Connection().current() == replacement


def test_bridge_rejects_replaced_file_and_stale_grant(tmp_path, monkeypatch):
    import time
    monkeypatch.setenv("AOS_DATA_DIR", str(tmp_path))
    path = tmp_path / "Studio session.json"
    first = dict(ticket="x"*32, port=50001, until=int(time.time())+120)
    path.write_text(json.dumps(first))
    path.chmod(0o600)
    current = studio_mcp._Connection()
    for item in [dict(first, port=50002), dict(first, until=1), dict(first, until=False)]:
        path.write_text(json.dumps(item))
        with pytest.raises(studio_mcp.ReviewError):
            current.current()
    path.write_text(json.dumps(first))
    path.chmod(0o644)
    with pytest.raises(studio_mcp.ReviewError):
        current.current()
    path.chmod(0o600)
    target = path.rename(tmp_path / "moved")
    path.symlink_to(target)
    with pytest.raises(studio_mcp.ReviewError):
        current.current()


def test_library_access_explicit_switch_scope_and_revocation(setup, client):
    gallery, manage, call, queue, flags = setup
    gallery.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES ('other','Beach','hidden','culled','')")
    before = flags()
    manage("connect", confirm=True)
    assert call("list_shoots").status_code == 403
    manage("connect", confirm=True, library=True, details=True)
    old = studio_mcp._Connection()
    status = call("session_status").json()
    assert status["expires"] is None and status["remaining"] is None
    assert status["details"] and not status["previews"]
    listing = call("list_shoots")
    assert "hidden" not in listing.text
    other = next(x["shoot"] for x in listing.json()["shoots"] if not x["active"])
    assert call("select_shoot", shoot="0" * 24).status_code == 409
    assert call("propose_story", count=3).is_success
    assert call("select_shoot", shoot=other).status_code == 409
    assert manage("dismiss", id=queue()[0]["id"]).is_success
    assert call("select_shoot", shoot=other).is_success
    assert call("shoot_summary").status_code == 403
    with pytest.raises(studio_mcp.ReviewError):
        old.current()
    old.current("list_shoots")
    with pytest.raises(studio_mcp.ReviewError):
        old.current()
    state = client.get("/studio/agents", headers=AUTH).json()
    assert state["library"] and state["shootName"] == "Beach"
    assert manage("disconnect").is_success
    assert not (gallery.root / "Studio session.json").exists()
    assert flags() == before


def test_library_restart_preserves_access_but_rotates_ticket(setup):
    from aos_photo.server import create_app
    from fastapi.testclient import TestClient

    gallery, manage, _, _, _ = setup
    manage("connect", confirm=True, library=True, details=True, previews=True)
    connection = studio_mcp._Connection()
    ticket = connection.current()["ticket"]
    with TestClient(create_app(gallery.root)) as restarted:
        state = restarted.get("/studio/agents", headers=AUTH).json()
        assert state["active"] and state["library"] and state["previews"]
        assert connection.current()["ticket"] != ticket
        restarted.post("/studio/agents", headers=AUTH, json={"action": "disconnect"})
    with TestClient(create_app(gallery.root)) as restarted:
        assert not restarted.get("/studio/agents", headers=AUTH).json()["active"]


def test_wake_only_retries_before_request(monkeypatch):
    info = {"ticket": "initial", "library": "grant", "scope": "first"}
    monkeypatch.setattr(studio_mcp, "_read_session", lambda: info.copy())
    connection = studio_mcp._Connection()
    events = []

    class LostResponse:
        def request(self, *args, **kwargs):
            events.append("sent")

        def getresponse(self):
            raise ConnectionRefusedError()

        def close(self):
            events.append("closed")

    def connect(session):
        events.append(session["ticket"])
        if session["ticket"] == "initial":
            raise ConnectionRefusedError()
        return LostResponse()

    monkeypatch.setattr(studio_mcp, "_connect", connect)
    monkeypatch.setattr(studio_mcp, "_wake_desktop", lambda _: info.update(ticket="fresh"))
    with pytest.raises(ConnectionRefusedError):
        studio_mcp.call("propose_story", {"count": 2}, connection)
    assert events == ["initial", "fresh", "sent", "closed"]
