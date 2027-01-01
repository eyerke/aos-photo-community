"""Lightroom contact sheet. Verify narrow scopes, consent, rollback and proof identity."""

import json
import threading
from pathlib import Path

import pytest
import test_studio_color_proof as fixtures

from aos_engine import studio_camera_raw as adobe
from aos_engine import studio_color_proof as color
from aos_engine import studio_story
from aos_photo import studio_color_set as sets

AUTH = fixtures.AUTH
camera = fixtures.camera
neutral_spots = fixtures.neutral_spots
gallery = fixtures.gallery


def test_sampling_deterministic_spreads_light_and_cameras():
    rows = [
        {
            "id": str(i),
            "scene_id": "burst" if i < 90 else str(i),
            "camera": "A" if i < 99 else "B",
            "iso": 100,
            "lens": "50",
            "as_shot_temp": 5400,
            "wb": {"Temperature": 5200, "Tint": 0},
        }
        for i in range(100)
    ]
    rows[29]["as_shot_temp"] = 9300
    rows[96]["wb"]["Temperature"] = 2900
    result = sets.choose(rows, 6)
    assert result == sets.choose(rows, 6)
    assert result == sets.choose(rows, 12)[:6]
    assert {r["camera"] for r in result[:2]} == {"A", "B"}
    assert {"29", "96", "99"} <= {r["id"] for r in result}
    assert len({r["scene_id"] for r in result}) == 6


@pytest.fixture
def sheet(camera, client):
    def req(action, **kw):
        return client.post(
            "/studio/a/color-check", headers=AUTH, json=dict(action=action, **kw)
        )

    return req


def test_choose_only_approved_one_and_no_writes(
    sheet, client, camera, gallery, data_root
):
    assert client.post("/studio/a/color-check", json={}).status_code == 401
    for params in (
        {"size": 99, "scope": "shoot"},
        {"size": 6, "scope": "group"},
        {"size": True, "scope": "story"},
        {"size": 6, "scope": "shoot", "frames": ["0"]},
    ):
        assert sheet("plan", **params).status_code == 409
    response = sheet("plan", scope="shoot", size=6)
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["total"] == 5 and data["ready"] == 4 and data["available"] == 2
    assert {r["id"] for r in data["items"]} == {"0", "1"}
    assert not camera[1]
    key = data["key"]
    assert sheet("compare", key=key, frame="0").status_code == 409
    assert sheet("compare", key=key, frame="4", confirm=True).status_code == 409
    assert not camera[1]

    def compare(fid):
        return sheet("compare", frame=fid, key=key, confirm=True).json()

    first = compare("0")
    second = compare("1")
    assert (
        first["reason"] == "closer"
        and first["camera"]
        and first["studio"]
        and first["current"]
    )

    def save(choices):
        return sheet("save", key=key, choices=choices, confirm=True)

    for invalid in (
        {},
        {"1": first["ticket"]},
        {"0": second["ticket"]},
        {"2": "x"},
        {"0": True},
    ):
        assert save(invalid).status_code == 409
    assert sheet("save", key=key, choices={"1": second["ticket"]}).status_code == 409
    assert not gallery.prediction("0").get("local")
    receipt = save({"1": second["ticket"]}).json()
    assert receipt["frames"] == ["1"] and receipt["count"] == 1
    assert color.saved("1", gallery.prediction("1")) == "asShot"
    assert color.saved("0", gallery.prediction("0")) is None
    assert save({"0": first["ticket"]}).status_code == 409
    assert not list(data_root.rglob("*.xmp"))


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "close",
        "sidecar",
        "scope",
        "new",
        "expired",
        "retake",
        "story",
        "trial",
        "write",
    ],
)
def test_all_or_nothing(sheet, client, camera, gallery, data_root, monkeypatch, change):
    e = gallery
    story = studio_story.storage(e, "a") / "story.json"
    story.write_text(json.dumps({"selected": ["0", "1"]}))
    key = sheet("plan", scope="story", size=12).json()["key"]
    opts = {"key": key, "confirm": True}
    choices = {
        fid: sheet("compare", frame=fid, **opts).json()["ticket"] for fid in ("0", "1")
    }
    if change == "close":
        assert sheet("close", key=key).json()["closed"]
    if change == "sidecar":
        (data_root / "1.xmp").write_text("existing")
    if change == "scope":
        e.db.execute("UPDATE frames SET pick=-1 WHERE id='1'")
    if change == "new":
        sheet("plan", scope="stars", size=6).raise_for_status()
    if change == "expired":
        from types import SimpleNamespace

        monkeypatch.setattr(
            sets, "time", SimpleNamespace(monotonic=lambda: float("inf"))
        )
    if change == "retake":
        sheet("compare", frame="0", **opts).raise_for_status()
    if change == "story":
        story.write_text(json.dumps({"selected": ["0"]}))
    if change == "trial":
        monkeypatch.setattr(e, "adjustment_proof", lambda *args, **kwargs: None)
    if change == "write":
        e.db.execute("""CREATE TRIGGER abort_second BEFORE UPDATE OF local_json ON predictions
                        WHEN OLD.frame_id='1' BEGIN SELECT RAISE(ABORT,'test'); END""")
    if change == "write":
        import sqlite3

        with pytest.raises(sqlite3.IntegrityError):
            sheet("save", choices=choices, **opts)
    else:
        result = sheet("save", choices=choices, **opts)
        if change == "none":
            assert result.json()["frames"] == ["0", "1"]
            undo = client.post(
                "/studio/a/adjust",
                headers=AUTH,
                json={
                    "action": "undo",
                    "token": result.json()["token"],
                    "confirm": True,
                },
            )
            assert undo.json()["count"] == 2
        else:
            assert result.status_code == 409
    assert all(not e.prediction(i).get("local") for i in choices)
    assert not e.db.query("SELECT * FROM studio_changes")
    if change == "sidecar":
        assert (data_root / "1.xmp").read_text() == "existing"


def test_interrupt_busy_and_retry(sheet, camera, monkeypatch, gallery):
    key = sheet("plan", scope="shortlist", size=6).json()["key"]
    entered = threading.Event()
    resume = threading.Event()

    def slow(*_):
        entered.set()
        assert resume.wait(5)
        raise ValueError("Photoshop took too long.")

    opts = {"frame": "0", "key": key, "confirm": True}
    real = adobe.render
    monkeypatch.setattr(adobe, "render", slow)
    responses = []
    thread = threading.Thread(target=lambda: responses.append(sheet("compare", **opts)))
    thread.start()
    try:
        assert entered.wait(5)
        assert sheet("compare", **opts).status_code == 409
        assert sheet("plan", scope="shoot", size=6).status_code == 409
    finally:
        resume.set()
        thread.join(5)
    assert responses[0].status_code == 409
    monkeypatch.setattr(adobe, "render", real)
    assert sheet("compare", **opts).json()["reason"] == "closer"
    assert not gallery.prediction("0").get("local")


def test_held_and_changed_measurement(sheet, camera, monkeypatch, gallery):
    key = sheet("plan", scope="shortlist", size=6).json()["key"]
    monkeypatch.setattr(
        adobe, "render", lambda *args: (fixtures.sample(), fixtures.sample())
    )
    opts = {"frame": "0", "key": key, "confirm": True}
    r = sheet("compare", **opts).json()
    assert r["reason"] == "similar" and "ticket" not in r
    assert sheet("save", key=key, choices={"0": "x"}, confirm=True).status_code == 409

    def raced(*args):
        gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='0'")
        return fixtures.sample(38), fixtures.sample()

    monkeypatch.setattr(adobe, "render", raced)
    assert sheet("compare", **opts).status_code == 409


def test_current_xmp_priorities_only_use_the_shared_baseline():
    path = Path(__file__).resolve().parents[2] / "tests/fixtures/studio-sample-review.json"
    data = json.loads(path.read_text())
    for row in data["rows"]:
        row.update(
            cameraLight={"gap": 70, "shift": 65, "faces": [100]},
            heldFaces={"camera": "held"},
            refined={"light": {"gap": 99}},
        )
    assert sets.current_xmp_review(data["rows"]) == data["expected"]
    assert not sets.current_xmp_review([])["first"]
    measured = sets.current_xmp_review(data["rows"][:6])
    assert measured["first"] == [
        {"photo": "portrait", "reason": "faces"},
        {"photo": "sky", "reason": "light"},
        {"photo": "cast", "reason": "color"},
    ]


def test_mcp_contact_sheet_opt_in(sheet, camera, client, data_root, monkeypatch):
    def render(raw, stamp, left, right):
        return fixtures.sample(10, -10).point(
            lambda v: v - 15
        ), fixtures.sample().point(lambda v: v - 22)

    monkeypatch.setattr(adobe, "render", render)

    def connect(previews):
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
        token = json.loads((data_root / "Studio session.json").read_text())["ticket"]

        def tool(name="lightroom_readiness", scope="shoot", **args):
            return client.post(
                "/studio-agent",
                headers={"X-Studio-Session": token},
                json={"name": name, "arguments": dict(scope=scope, **args)},
            )

        return tool

    proposal = "propose_lightroom_sample"
    assert connect(False)(proposal).status_code == 403
    tool = connect(True)
    assert tool(proposal, confirm=True).status_code == 400
    assert tool(proposal, recommended=True).status_code == 400
    assert tool(proposal).json() == {"queued": True, "applied": False}
    item = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    assert item["intent"] == "colorSet" and not camera[1]
    client.post(
        "/studio/agents",
        headers=AUTH,
        json={"action": "review", "id": item["id"], "shoot": "a"},
    ).raise_for_status()
    for scope, review in [
        ("shoot", {}),
        ("shortlist", {"review": item["id"]}),
        ("shoot", {"review": item["id"]}),
    ]:
        key = sheet("plan", scope=scope, size=6).json()["key"]
        measured = sheet("compare", key=key, frame="0", confirm=True, **review).json()
        if not review or scope != "shoot":
            assert "colorSample" not in tool(scope=scope).json()
            continue
        report = tool().json()["colorSample"]
        assert report["measured"] == 1 and report["sample"] == 2
        row = report["readings"][0]
        assert row["photo"] != "0" and row["reason"] == "closer"
        assert report["currentXmpReview"]["first"] == [
            {"photo": row["photo"], "reason": "light"}
        ]
        assert report["currentXmpReview"]["darker"] == 1
        assert row["lightCheck"] == {
            "start": "camera",
            "attention": "brightness",
            "gap": 22.0,
        }
        for secret in ("currentLightKey", "cameraLightKey", "ticket"):
            assert measured[secret] not in json.dumps(report)
        # Both keys are valid manually, but only As Shot is the displayed batch starting point.
        assert (
            sheet(
                "matchLight",
                key=key,
                frame="0",
                confirm=True,
                recommended=True,
                lightKey=measured["currentLightKey"],
            ).status_code
            == 409
        )
        assert not {
            "ticket",
            "frame",
            "path",
            "studio",
            "camera",
            "current",
        }.intersection(row)
        assert "colorSample" not in tool(scope="shortlist").json()
        assert "colorSample" not in connect(True)().json()
        assert tool().status_code == 403


@pytest.mark.parametrize(
    "shift,expected",
    [
        ((0, 18), "yellow"),
        ((0, -18), "blue"),
        ((-14, 0), "green"),
        ((18, 18), "orange"),
        ((3, 1), None),
    ],
)
def test_only_describe_consistent_measured_midtone_shifts(shift, expected):
    import numpy as np

    base = np.full((30, 30, 3), 20, dtype=np.float32)
    mask = np.ones(base.shape[:2], dtype=bool)
    changed = base.copy()
    changed[:, :, 1:] += shift
    assert color._direction(base, changed, mask) == expected
    changed[:14, :, 1:] -= np.array(shift) * 2
    assert color._direction(base, changed, mask) is None
    mask[:14, :] = False
    assert color._direction(base, changed, mask) == expected


@pytest.fixture
def responsive(camera, monkeypatch):
    calls = camera[1]

    def photo(text):
        attrs = fixtures.xmp._description(fixtures.ET.fromstring(text)).attrib
        if attrs[fixtures.xmp._q("crs", "WhiteBalance")] == "As Shot":
            return fixtures.sample(28, -20)
        k, t = (
            int(attrs[fixtures.xmp._q("crs", key)]) for key in ("Temperature", "Tint")
        )
        delta = round(0.6 * (1e6 / k - 1e6 / 5400))
        return fixtures.sample(40 - delta + t, -30 + delta + t)

    def render(raw, stamp, before, after):
        calls.append((before, after))
        return photo(before), photo(after)

    monkeypatch.setattr(adobe, "render", render)
    return calls


def test_refinement_only_verified_packet_and_matching_ticket(
    sheet, responsive, gallery, camera, client
):
    key = sheet("plan", scope="shoot", size=6).json()["key"]
    args = {"key": key, "confirm": True, "frame": "0"}
    assert sheet("refine", **args).status_code == 409
    initial = sheet("compare", **args).json()
    assert initial["canRefine"] and initial["ticket"]
    assert sheet("refine", **args, temperature=5100).status_code == 409
    assert sheet("refine", key=key, frame="0").status_code == 409
    assert len(responsive) == 1
    proposal = sheet("refine", **args).json()
    assert (
        proposal["reason"] == "closer" and proposal["cameraGap"] < initial["cameraGap"]
    )
    assert proposal["ticket"] != initial["ticket"] and len(responsive) == 4
    assert sheet("refine", **args).status_code == 409
    assert responsive[-1][1] == color.packet(
        responsive[0][0], (proposal["temperature"], proposal["tint"])
    )
    assert not list(gallery.root.rglob("*.xmp"))
    assert not gallery.prediction("0").get("local")
    second = sheet("compare", key=key, frame="1", confirm=True).json()

    def save(choices):
        return sheet("save", key=key, choices=choices, confirm=True)

    assert save({"1": proposal["ticket"]}).status_code == 409
    before = gallery._preview_token("0")
    receipt = save({"0": proposal["ticket"], "1": second["ticket"]}).json()
    assert receipt["count"] == 2 and receipt["matched"] == 1
    assert gallery._preview_token("0") == before
    pred = gallery.prediction("0")
    assert color.saved("0", pred) == "matched" and color.saved("1", pred) == "inactive"
    assert color.saved("1", gallery.prediction("1")) == "asShot"
    assert sets.studio_actions.readiness(gallery, "a", "shoot")["lightroomColor"] == {
        "asShot": 1,
        "matched": 1,
        "inactive": 0,
    }
    assert not list(gallery.root.rglob("*.xmp"))
    pred["local"][color.KEY]["temperature"] += 1
    assert color.saved("0", pred) == "inactive"
    assert (
        gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)["files_updated"]
        == 1
    )
    assert (gallery.root / "sidecars/a/0.xmp").read_text() == responsive[3][1]
    req = camera[0]
    current = req().json()
    assert current["lightroomColor"] == "matched"
    reset = req("resetColor", version=current["version"], confirm=True).json()
    assert not gallery.prediction("0").get("local")
    for result in (reset, receipt):
        client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": "undo", "confirm": True, "token": result["token"]},
        ).raise_for_status()
    assert not any(gallery.prediction(fid).get("local") for fid in ("0", "1"))


@pytest.mark.parametrize(
    "hazard", ["flat", "drift", "clip", "sidecar", "interrupt", "expired"]
)
def test_refinement_holds_weak_or_changed_evidence(
    sheet, responsive, gallery, monkeypatch, hazard
):
    key = sheet("plan", scope="shoot", size=6).json()["key"]
    args = {"key": key, "confirm": True, "frame": "0"}
    sheet("compare", **args).raise_for_status()
    real = adobe.render

    def simulate(*args):
        a, b = real(*args)
        if hazard == "drift":
            return fixtures.sample(41, -30), b
        if hazard == "interrupt":
            raise ValueError("Interrupted")
        if hazard == "sidecar":
            (gallery.root / "0.xmp").write_text("existing")
        if hazard == "flat" and len(responsive) == 3:
            return a, a
        if hazard == "clip" and len(responsive) >= 4:
            b.paste((255, 180, 180), (230, 0, 300, 25))
        return a, b

    monkeypatch.setattr(adobe, "render", simulate)
    if hazard == "expired":
        from types import SimpleNamespace

        now = sets.time.monotonic()
        monkeypatch.setattr(sets, "time", SimpleNamespace(monotonic=lambda: now + 620))
    result = sheet("refine", **args)
    if hazard in ("flat", "clip"):
        assert "unavailable" in result.json() and "ticket" not in result.json()
    else:
        assert result.status_code == 409
    assert len(responsive) <= 5
    assert not gallery.prediction("0").get("local")


@pytest.mark.parametrize(
    "change", ["none", "switch", "reopen", "sidecar", "wrong", "interrupted"]
)
def test_single_photo_refine_tickets(
    camera, responsive, gallery, client, change, monkeypatch
):
    req, _ = camera
    params = {"version": req().json()["version"], "confirm": True}
    result = req("compareColor", **params).json()
    key = result["refineKey"]
    assert req("refineColor", key=result["ticket"], **params).status_code == 409
    assert req("refineColor", key=key, temperature=3500, **params).status_code == 409
    assert req("refineColor", key=key, version=params["version"]).status_code == 409
    assert len(responsive) == 1
    if change == "interrupted":
        real = adobe.render

        def stopped(*args):
            raise ValueError("Unavailable")

        monkeypatch.setattr(adobe, "render", stopped)
        assert req("refineColor", key=key, **params).status_code == 409
        monkeypatch.setattr(adobe, "render", real)
    trial = req("refineColor", key=key, **params).json()
    assert trial["cameraGap"] < result["cameraGap"]
    assert req("refineColor", key=key, **params).status_code == 409
    assert not gallery.prediction("0").get("local")
    if change == "switch":
        req("useCameraColor", ticket=result["ticket"], **params).raise_for_status()
        assert color.saved("0", gallery.prediction("0")) == "asShot"
        return
    if change == "reopen":
        req()
    if change == "sidecar":
        (gallery.root / "0.xmp").write_text("already here")
    if change == "wrong":
        assert (
            req("useRefinedColor", ticket=result["ticket"], **params).status_code == 409
        )
        assert (
            req("useCameraColor", ticket=trial["ticket"], **params).status_code == 409
        )
    saved = req("useRefinedColor", ticket=trial["ticket"], **params)
    if change in ("sidecar", "reopen"):
        assert saved.status_code == 409
        assert not gallery.prediction("0").get("local")
        return
    assert saved.json()["lightroomColor"] == "matched"
    assert req("useRefinedColor", ticket=trial["ticket"], **params).status_code == 409
    assert (
        gallery.write_xmp("a", delivery_frame=gallery.get_frame("0"))["text"]
        == responsive[-1][1]
    )
    assert not list(gallery.root.rglob("*.xmp"))


@pytest.fixture
def warm(gallery, camera, data_root):
    for fid in ["0", "1"]:
        raw = data_root / (fid + ".ARW")
        raw.write_bytes(b"local raw fixture")
        gallery.db.execute(
            """UPDATE frames SET camera='ILCE-7M3',path=?,filename=?,
            wb_rggb='[1750,1024,1024,2760]',as_shot_temp=7600,as_shot_tint=4
            WHERE id=?""",
            (str(raw), raw.name, fid),
        )
        rows = gallery.prediction(fid)["sliders"]
        for row in rows:
            row["source"] = "preset"
        gallery.db.execute(
            """UPDATE predictions SET preset='ey@1.0.0',model_version='lgbm-personal-catalog-1.227.0',
            sliders_json=? WHERE frame_id=?""",
            (json.dumps(rows), fid),
        )

    def targets():
        return {
            r["id"]: r["color_review"]["token"]
            for r in gallery.write_plan("a")["items"]
            if "color_review" in r
        }

    return targets


def test_handoff_exceptions_scoped_confirmed_and_undoable(
    sheet, camera, warm, gallery, client
):
    tokens = warm()
    assert set(tokens) == {"0", "1"}
    assert sets.studio_actions.readiness(gallery, "a", "shoot")["colorReview"] == 2
    assert "colorReview" not in sets.studio_actions.readiness(gallery, "a", "stars")
    for bad in (
        {},
        [],
        {"2": tokens["0"]},
        {"1": tokens["0"]},
        {"1": True},
        {str(i): "a" * 64 for i in range(13)},
    ):
        assert sheet("review", targets=bad).status_code == 409
    assert sheet("review", targets=tokens, scope="shoot").status_code == 409
    data = sheet("review", targets={"1": tokens["1"]}).json()
    assert [item["id"] for item in data["items"]] == ["1"]
    assert data["total"] == data["ready"] == data["available"] == 1
    key = data["key"]
    for params in [
        {"frame": "0", "confirm": True},
        {"frame": "1"},
        {"frame": "1", "confirm": True, "review": "x" * 20},
    ]:
        assert sheet("compare", key=key, **params).status_code == 409
    assert not camera[1]
    result = sheet("compare", frame="1", key=key, confirm=True).json()
    assert result["ticket"] and len(camera[1]) == 1
    assert warm() == tokens
    receipt = sheet(
        "save", key=key, choices={"1": result["ticket"]}, confirm=True
    ).json()
    assert receipt["frames"] == ["1"]
    assert warm() == {"0": tokens["0"]}
    undo = client.post(
        "/studio/a/adjust",
        headers=AUTH,
        json={"action": "undo", "token": receipt["token"], "confirm": True},
    )
    assert undo.status_code == 200 and set(warm()) == set(tokens)
    assert not list(gallery.root.rglob("*.xmp"))


@pytest.mark.parametrize(
    "change", ["existing", "metadata", "sidecar_edit", "reject", "manual", "profile"]
)
def test_handoff_rechecks_without_launching_adobe(
    sheet, warm, camera, gallery, data_root, change
):
    tokens = warm()
    key = sheet("review", targets=tokens).json()["key"]
    if change == "existing":
        (data_root / "0.xmp").write_bytes(b"private")
    elif change == "metadata":
        gallery.db.execute("UPDATE frames SET as_shot_temp=7500 WHERE id='0'")
    elif change == "sidecar_edit":
        gallery.db.execute("UPDATE frames SET inbound_json='{}' WHERE id='0'")
    elif change == "reject":
        gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='0'")
    elif change == "profile":
        gallery.db.execute(
            "UPDATE predictions SET model_version='Portrait 204' WHERE frame_id='0'"
        )
    else:
        rows = gallery.prediction("0")["sliders"]
        rows[-1]["locked"] = True
        gallery.db.execute(
            "UPDATE predictions SET sliders_json=? WHERE frame_id='0'",
            (json.dumps(rows),),
        )
    assert sheet("compare", frame="0", key=key, confirm=True).status_code == 409
    assert sheet("review", targets=tokens).status_code == 409
    assert not camera[1]
    if change == "existing":
        assert (data_root / "0.xmp").read_bytes() == b"private"


def test_handoff_reserves_diverse_examples_and_handles_missing_metadata(gallery, warm):
    from aos_engine.white_balance_review import hint

    frame = next(f for f in gallery.list_frames("a") if f["id"] == "0")
    pred = gallery.prediction("0")
    assert hint(frame, pred, "token")
    for values in [
        None,
        [],
        "bad",
        [0, 0, 0, 0],
        [1, 1, 1, float("nan")],
        [2300, 1024, 1024, 1550],
        [1800, 1024, 1011, 2800],
    ]:
        assert hint(dict(frame, wb_rggb=values), pred, "token") is None
    assert hint(dict(frame, camera="unverified"), pred, "token") is None
    assert hint(dict(frame, blink_patch=True), pred, "token") is None
    assert hint(frame, dict(pred, local_json="broken", local=None), "token") is None
    rows = [
        {
            "id": str(i),
            "scene_id": "burst" if i < 10 else str(i),
            "camera": "A" if i < 10 else "B",
            "lens": "50",
            "iso": 100,
            "as_shot_temp": 5400,
            "wb": {"Temperature": 5200, "Tint": 0},
        }
        for i in range(15)
    ]
    flagged = {str(i): {"priority": float(i + 1)} for i in range(10)}
    sample = sets.choose(rows, 6, flagged)
    assert [r["id"] for r in sample[:3]] == ["9", "8", "7"]
    assert all(r["camera"] == "B" for r in sample[3:])


def test_no_photoshop_keeps_exact_manual_check_without_proof_handles(
    sheet, warm, camera, monkeypatch, client, data_root
):
    monkeypatch.setattr(adobe, "available", lambda _: False)
    data = sheet("review", targets={"1": warm()["1"]}).json()
    assert data["manual"] and not data["available"]
    assert [r["id"] for r in data["items"]] == ["1"]
    assert sheet("compare", key=data["key"], frame="1", confirm=True).status_code == 409
    assert not camera[1]
    local = client.get(
        "/studio/a/lightroom-readiness?scope=shoot&selection=true", headers=AUTH
    )
    assert local.headers["cache-control"] == "no-store"
    assert "4" not in local.json()["selection"] and local.json()["colorReview"] == 2
    for details in (False, True):
        client.post(
            "/studio/agents",
            headers=AUTH,
            json={
                "action": "connect",
                "shoot": "a",
                "confirm": True,
                "details": details,
                "previews": False,
            },
        ).raise_for_status()
        ticket = json.loads((data_root / "Studio session.json").read_text())["ticket"]
        report = client.post(
            "/studio-agent",
            headers={"X-Studio-Session": ticket},
            json={"name": "lightroom_readiness", "arguments": {"scope": "shoot"}},
        ).json()
        assert "selection" not in report and "eligible" in report
        assert ("colorReview" in report) == details


def test_rounding_and_guard_band_do_not_hide_a_mixed_light_review(gallery, warm):
    from aos_engine import sony_white
    from aos_engine.white_balance_review import hint

    frame = next(f for f in gallery.list_frames("a") if f["id"] == "0")
    pred = gallery.prediction("0")
    rows = pred["sliders"]
    temp = next(r for r in rows if r["name"] == "Temperature")
    temp["value"] = 3401.17
    frame.update(as_shot_temp=7476, wb_rggb=[1676, 1024, 1024, 2520])
    stamp = rows[0][sony_white.KEY] = {
        "frame": "0",
        "body": frame["camera"],
        "anchor": 3401.1667,
        "as_shot": 7476,
        "delta": [[0.006, 0, 0], [0, 0, 0], [0, 0, -0.009]],
    }
    assert hint(frame, pred, "token")["priority"] > 1
    stamp["delta"][0][0] = 0.20
    assert 0.75 <= hint(frame, pred, "token")["priority"] < 1
    stamp["delta"][0][0] = 0.52
    assert hint(frame, pred, "token") is None
    stamp["delta"] = [[0, 0, 0]] * 3
    stamp["anchor"] = 3420
    assert hint(frame, pred, "token") is None


def test_backoff_respects_most_sensitive_rgb_or_channel_limit():
    from aos_engine.studio_color_match import _backoff

    def risk(channel, delta):
        return {"channel": channel, "before": 1.0, "after": 1.0 + delta}

    red = risk("Red", 2.08)
    rgb = risk("RGB", 0.52)
    a = _backoff({"risks": [red]})
    assert 0.28 < a < 0.36
    assert _backoff({"risks": [rgb]}) == pytest.approx(a)
    assert _backoff({"risks": [red, risk("RGB", 1)]}) < a
    assert _backoff({"reason": "face"}) < 0.6


@pytest.mark.parametrize(
    "mode", ["second", "first", "flat", "missing", "drift", "interrupt"]
)
def test_residual_trial_saves_only_the_best_measured_packet(
    mode, sheet, responsive, gallery, monkeypatch
):
    real = adobe.render

    def render(*args):
        left, right = real(*args)
        i = len(responsive)
        if i <= 2:
            return left, left
        if i == 4:
            return left, fixtures.sample(23, -18)
        if i == 5:
            if mode == "second":
                # Model a measured improvement, independent of the proposed WB.
                right = fixtures.sample(4, -2)
            if mode == "drift":
                return fixtures.sample(44, -35), right
            if mode == "interrupt":
                raise ValueError("Interrupted")
            if mode == "first":
                right = fixtures.sample(4, -2)
                right.paste((255, 150, 180), (230, 0, 300, 25))
            if mode == "flat":
                right = fixtures.sample(23, -18)
            if mode == "missing":
                right = fixtures.sample().transpose(
                    fixtures.Image.Transpose.FLIP_LEFT_RIGHT
                )
        return left, right

    monkeypatch.setattr(adobe, "render", render)
    key = sheet("plan", scope="shortlist", size=6).json()["key"]
    args = {"key": key, "frame": "0", "confirm": True}
    initial = sheet("compare", **args).json()
    assert initial["reason"] == "similar"
    response = sheet("refine", **args)
    assert len(responsive) == 5 and responsive[3][1] != responsive[4][1]
    if mode in ("drift", "interrupt"):
        assert response.status_code == 409 and not gallery.prediction("0").get("local")
        return
    option = response.json()
    assert option["reason"] == "closer" and not option["clipping"]
    assert not gallery.prediction("0").get("local")
    sheet(
        "save", key=key, choices={"0": option["ticket"]}, confirm=True
    ).raise_for_status()
    assert (
        gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)["files_updated"]
        == 1
    )
    assert (gallery.root / "sidecars/a/0.xmp").read_text() == responsive[
        4 if mode == "second" else 3
    ][1]


def test_refinement_preserves_individual_face_detail_and_detects_weak_readings():
    from aos_engine.studio_color_match import _preserves_light

    frame = fixtures.sample()
    normal = {"cameraLight": {"gap": 8}, "currentLight": {"gap": 8}, "trimmed": False}
    face = {"left": 0.36, "top": 0.42, "right": 0.57, "bottom": 0.68}
    hot = frame.copy()
    hot.paste((255, 105, 90), (130, 112, 146, 127))
    assert _preserves_light(frame, (frame, frame), [face], normal)
    assert not _preserves_light(frame, (frame, hot), [face], normal)
    assert not _preserves_light(
        frame, (frame, frame), [{**face, "right": 0.37, "bottom": 0.43}], normal
    )
    assert not _preserves_light(
        frame, (frame, frame), [], {**normal, "cameraLight": {"gap": 12}}
    )


@pytest.mark.parametrize("pressure", [7 / 6, 3, float("inf")])
def test_light_retry_is_measured_then_checked_again(
    pressure, sheet, responsive, monkeypatch, gallery
):
    from aos_engine import studio_color_match as match

    reports = []

    def assess(*args):
        reports.append(args[-1])
        return pressure if len(reports) == 1 else 1.1

    monkeypatch.setattr(match, "_light_pressure", assess)
    key = sheet("plan", scope="shortlist", size=6).json()["key"]
    args = {"key": key, "frame": "0", "confirm": True}
    sheet("compare", **args).raise_for_status()
    result = sheet("refine", **args).json()
    assert "ticket" not in result and "unavailable" in result
    assert not gallery.prediction("0").get("local")
    assert reports
    if pressure == float("inf"):
        assert len(responsive) == 4
        return
    assert len(responsive) == 5

    def shift(text):
        attrs = fixtures.xmp._description(fixtures.ET.fromstring(text)).attrib
        return 1e6 / int(attrs[fixtures.xmp._q("crs", "Temperature")]) - 1e6 / 5400

    ratio = shift(responsive[4][1]) / shift(responsive[3][1])
    assert ratio == pytest.approx(
        0.78 / pressure if pressure < 2 else 0.40 / 0.85, abs=0.01
    )
    assert len(reports) == 2


@pytest.mark.parametrize("problem", ["tiny", "wrong", "nonfinite", "unstable"])
def test_unreliable_residual_is_not_extrapolated(problem):
    import numpy as np

    from aos_engine.studio_color_match import _follow_up

    initial = np.array([12.0, 25.0])
    probes = [np.array([10.0, 17.0]), np.array([7.0, 25.0])]
    where = np.array([45.0, -4.0])
    residual = np.array([6.0, 15.0])
    if problem == "tiny":
        residual = initial - 1
    if problem == "wrong":
        residual = initial + 10
    if problem == "nonfinite":
        residual[1] = float("nan")
    if problem == "unstable":
        probes = [initial, initial]
    assert _follow_up(initial, residual, probes, 30, -12, where) is None


@pytest.fixture
def joint_renders(responsive, monkeypatch):
    """A WB-only proposal loses light. A paired tone curve can recover it."""
    original = adobe.render
    mode = {"last": "pass"}

    def render(*args):
        left, right = original(*args)
        call = len(responsive)
        if call == 3:  # Temperature and tint probes
            return left, right
        base = left.point(lambda v: v - 20)
        if call <= 2:
            return base, base
        if call == 4:
            return base, fixtures.sample(6, -4).point(lambda v: v - 28)
        if call == 5:
            return base, fixtures.sample(22, -14).point(lambda v: v - 12) if mode[
                "last"
            ] in ("fallback", "fallbackShadow") else base
        assert call in (6, 7)
        if call == 7 and mode["last"] == "stopShadow":
            raise ValueError("Interrupted")
        if call == 7 and mode["last"] == "driftShadow":
            return left, right
        if mode["last"] == "interrupted":
            raise ValueError("Interrupted")
        if mode["last"] == "drift":
            return left, right
        corrected = fixtures.sample(2, -2).point(lambda v: v - 3)
        if "risk" in mode and (
            call == 6 or mode["last"] in ("repeat", "fallbackShadow")
        ):
            corrected.paste(mode["risk"], (10, 80, 50, 110))
        if mode["last"] in ("clip", "fallback"):
            corrected.paste((255, 255, 255), (10, 80, 50, 110))
        if mode["last"] == "color":
            corrected = fixtures.sample(48, -30)
        if mode["last"] == "dim":
            corrected = corrected.point(lambda v: v - 30)
        return base, corrected

    monkeypatch.setattr(adobe, "render", render)
    return responsive, mode


@pytest.mark.parametrize("single", [True, False])
@pytest.mark.parametrize("channel", [None, "Blue", "Red", "Green"])
def test_joint_refinement_requires_exact_approval_and_roundtrips(
    single, channel, sheet, camera, joint_renders, gallery, client
):
    calls, mode = joint_renders
    if channel:
        mode["risk"] = tuple(
            0 if c == channel else 80 for c in ("Red", "Green", "Blue")
        )
    req, _ = camera
    before = gallery._preview_token("0")
    if single:
        opts = {"confirm": True, "version": req().json()["version"]}
        sample = req("compareColor", **opts).json()
        key = sample["refineKey"]

        def run(**kwargs):
            return req("refineColor", **opts, key=key, **kwargs)
    else:
        key = sheet("plan", scope="shortlist", size=6).json()["key"]
        opts = {"confirm": True, "frame": "0", "key": key}
        sample = sheet("compare", **opts).json()

        def run(**kwargs):
            return sheet("refine", **opts, **kwargs)

    assert sample["canRefineLight"]
    assert sample["canRefineShadows"]
    assert run(allowShadow=True).status_code == 409
    assert run(allowCurve=True, allowShadow=1).status_code == 409
    assert (
        run(allowCurve=True, allowShadow=True, shadowChannel="Red").status_code == 409
    )
    assert run(allowCurve=1).status_code == 409
    assert run(allowCurve=True, curve=[1, 2]).status_code == 409
    assert len(calls) == 1
    proof = run(allowCurve=True, allowShadow=True).json()
    assert (
        len(calls) == (7 if channel else 6)
        and proof["ticket"]
        and len(proof["curve"]) == 9
    )
    assert proof.get("shadowChannel") == channel
    if channel:
        curves = fixtures.xmp.parse_tone_curves(calls[-1][1], strict=True)
        for c in ("Red", "Green", "Blue"):
            points = curves["ToneCurvePV2012" + c]
            assert (points[0], points[-1]) == ("0, 0", "255, 255")
            assert (
                ("16, 20" in points)
                if c == channel
                else (points == ["0, 0", "255, 255"])
            )
    assert (
        not {"_transfer", "source", "base", "cameraLightKey", "cameraFaceKey"}
        & proof.keys()
    )
    assert proof["cameraGap"] < proof["currentGap"]
    assert proof["cameraLight"]["gap"] < proof["currentLight"]["gap"]
    assert not gallery.prediction("0").get("local")
    assert not list(gallery.root.rglob("*.xmp"))
    if single:
        assert req("useRefinedColor", ticket=proof["ticket"], **opts).status_code == 409
        receipt = req("useBalancedLight", ticket=proof["ticket"], **opts).json()
    else:
        assert (
            sheet(
                "save", choices={"1": proof["ticket"]}, key=key, confirm=True
            ).status_code
            == 409
        )
        receipt = sheet(
            "save", choices={"0": proof["ticket"]}, key=key, confirm=True
        ).json()
    assert gallery._preview_token("0") == before
    assert color.saved("0", gallery.prediction("0")) == "balanced"
    assert not gallery.prediction("1").get("local")
    assert (
        gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)["files_updated"]
        == 1
    )
    path = gallery.root / "sidecars/a/0.xmp"
    assert path.read_text() == calls[-1][1]
    if channel:
        tampered = gallery.prediction("0")
        tampered["local"][color.KEY]["transfer"]["shadow"] = (
            "Blue" if channel == "Red" else "Red"
        )
        assert color.saved("0", tampered) == "inactive"
        gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)
        assert path.read_text() == calls[-1][1]
    client.post(
        "/studio/a/adjust",
        headers=AUTH,
        json={"action": "undo", "confirm": True, "token": receipt["token"]},
    ).raise_for_status()
    assert not gallery.prediction("0").get("local")
    assert path.read_text() == calls[-1][1]
    if channel:
        gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)
        assert path.read_text() == calls[0][0]


@pytest.mark.parametrize(
    "case",
    [
        "original",
        "highlight",
        "multi",
        "repeat",
        "stopShadow",
        "driftShadow",
        "fallbackShadow",
    ],
)
def test_shadow_recheck_bounded_and_fails_closed(case, sheet, joint_renders, gallery):
    calls, mode = joint_renders
    mode["risk"] = {"multi": (80, 0, 0), "highlight": (80, 80, 255)}.get(
        case, (80, 80, 0)
    )
    mode["last"] = case
    args = {
        "key": sheet("plan", scope="shortlist", size=6).json()["key"],
        "confirm": True,
        "frame": "0",
    }
    sheet("compare", **args).raise_for_status()
    if case != "original":
        args["allowShadow"] = True
    result = sheet("refine", allowCurve=True, **args)
    assert len(calls) == (6 if case in ("original", "highlight", "multi") else 7)
    assert not gallery.prediction("0").get("local")
    assert not list(gallery.root.rglob("*.xmp"))
    if case in ("stopShadow", "driftShadow"):
        assert result.status_code == 409
    elif case == "fallbackShadow":
        assert "ticket" in result.json() and "curve" not in result.json()
    else:
        assert "unavailable" in result.json() and "ticket" not in result.json()


@pytest.mark.parametrize(
    "case",
    ["legacy", "clip", "color", "dim", "drift", "interrupted", "fallback", "protected"],
)
def test_joint_retry_keeps_guardrails_and_regular_fallback(
    case, sheet, joint_renders, gallery, monkeypatch
):
    from aos_engine import studio_transfer_light as light

    calls, state = joint_renders
    state["last"] = case
    if case == "protected":
        monkeypatch.setattr(light, "open_controls", lambda _: False)
    key = sheet("plan", scope="shortlist", size=6).json()["key"]
    args = {"key": key, "frame": "0", "confirm": True}
    sample = sheet("compare", **args).json()
    if case != "legacy":
        args["allowCurve"] = True
    result = sheet("refine", **args)
    assert not gallery.prediction("0").get("local")
    if case == "protected":
        assert not sample.get("canRefineLight")
        assert result.status_code == 409 and len(calls) == 1
        return
    assert len(calls) == (5 if case == "legacy" else 6)
    if case in ("drift", "interrupted"):
        assert result.status_code == 409
    elif case == "fallback":
        assert "ticket" in result.json() and "curve" not in result.json()
        sheet(
            "save", choices={"0": result.json()["ticket"]}, key=key, confirm=True
        ).raise_for_status()
        assert (
            gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)[
                "files_updated"
            ]
            == 1
        )
        assert (gallery.root / "sidecars/a/0.xmp").read_text() == calls[4][1]
    else:
        assert "unavailable" in result.json() and "ticket" not in result.json()


def test_joint_readout_is_session_scoped_and_never_releases_the_packet(
    sheet, joint_renders, client, data_root
):
    client.post(
        "/studio/agents",
        headers=AUTH,
        json={
            "action": "connect",
            "shoot": "a",
            "confirm": True,
            "details": True,
            "previews": True,
        },
    ).raise_for_status()
    token = json.loads((data_root / "Studio session.json").read_text())["ticket"]

    def tool(name="lightroom_readiness", scope="shoot", **kwargs):
        return client.post(
            "/studio-agent",
            headers={"X-Studio-Session": token},
            json={"name": name, "arguments": dict(scope=scope, **kwargs)},
        )

    tool("propose_lightroom_sample").raise_for_status()
    item = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    client.post(
        "/studio/agents",
        headers=AUTH,
        json={"action": "review", "id": item["id"], "shoot": "a"},
    ).raise_for_status()
    args = {
        "key": sheet("plan", scope="shoot", size=6).json()["key"],
        "frame": "0",
        "confirm": True,
    }
    sheet("compare", review=item["id"], **args).raise_for_status()
    assert tool("propose_lightroom_sample", allowCurve=True).status_code == 400
    assert tool("propose_lightroom_sample", allowShadow=True).status_code == 400
    assert len(joint_renders[0]) == 1
    joint_renders[1]["risk"] = (80, 80, 0)
    option = sheet("refine", allowCurve=True, allowShadow=True, **args).json()
    assert "colorSample" not in tool(scope="shortlist").json()
    result = tool().json()["colorSample"]["readings"][0]
    assert result["canRefine"] is False
    assert result["refined"]["pointCurve"] is True
    assert result["refined"]["shadowCurve"] is True
    assert "shadowChannel" not in result["refined"]
    assert result["refined"]["gap"] == option["cameraGap"]
    assert result["refined"]["light"] == option["cameraLight"]
    encoded = json.dumps(result)
    for secret in (
        option["ticket"],
        option["camera"],
        args["key"],
        '"curve"',
        '"source"',
        '"path"',
        '"temperature"',
        '"tint"',
    ):
        assert secret not in encoded
    sheet("close", key=args["key"]).raise_for_status()
    assert "colorSample" not in tool().json()


def test_personal_camera_review_is_advisory_and_revision_bound(gallery, warm):
    from copy import deepcopy
    from aos_engine.white_balance_review import hint

    frame = next(f for f in gallery.list_frames("a") if f["id"] == "0")
    frame.update(camera="ILCE-7RM2", wb_rggb=[1892, 1024, 1024, 2208])
    pred = gallery.prediction("0")
    pred.update(model_version="personal-123456abcdef", intensity=1.0)
    rows = pred["sliders"]
    rows[0]["personal_finish"] = {"style": "test"}
    temp = next(s for s in rows if s["name"] == "Temperature")
    temp["value"] = 4290
    before = deepcopy(pred)
    result = hint(frame, pred, "revision")
    assert result and result["priority"] >= 1 / 3
    assert hint(frame, pred, "new")["token"] != result["token"]
    assert hint(frame, dict(pred, model_version="personal-000000000000"), "revision")["token"] != result["token"]
    assert before == pred
    for change in (dict(intensity=0.8), dict(model_version="Portrait 204"),
                   dict(model_version="personal-other"), dict(model_version="lgbm-personal-catalog-1.227.0")):
        assert hint(frame, dict(pred, **change), "revision") is None
    for value in (3200, 4600):
        temp["value"] = value
        assert hint(frame, pred, "revision") is None
    temp["value"] = 4290
    temp["source"] = "manual"
    assert hint(frame, pred, "revision") is None
    temp["source"] = "preset"
    temp["locked"] = True
    assert hint(frame, pred, "revision") is None
    temp["locked"] = False
    del rows[0]["personal_finish"]
    assert hint(frame, pred, "revision") is None


def test_color_sample_reserves_distinct_sensor_balance_without_new_warning():
    rows = [
        dict(id=str(i), scene_id="shared", camera="ILCE-7M3", lens="35", iso=100,
             as_shot_temp=5500, wb={"Temperature": 5000, "Tint": 5},
             model_version="personal-aabbccddeeff", wb_rggb="[2250,1024,1024,1800]")
        for i in range(16)
    ]
    ordinary = sets.choose(rows, 6)
    other = next(row for row in rows if row not in ordinary)
    other["wb_rggb"] = "[1800,1024,1024,2250]"
    flags = {ordinary[0]["id"]: {"priority": 2.0}}
    sample = sets.choose(rows, 6, flags)
    assert sample[:5] == ordinary[:5]
    assert other in sample and sample == sets.choose(rows, 12, flags)[:6]
    assert len(flags) == 1 and len({r["id"] for r in sample}) == 6
    assert sets.choose([r for r in rows if r is not other], 6) != sample
    for invalid in ("[0, 0, 0, 0]", "[1700,1024,1030,2100]", "null", "{}", "broken"):
        assert sets.choose([dict(r, wb_rggb=invalid) if r is other else r for r in rows], 6) == ordinary
    for model in ("Portrait 204", "personal-unknown", None):
        assert [r["id"] for r in sets.choose([dict(r, model_version=model) for r in rows], 6)] == [
            r["id"] for r in ordinary
        ]


@pytest.mark.parametrize("dimension", ["lens", "camera", "scene_id"])
def test_sensor_sample_preserves_otherwise_missing_coverage(dimension):
    rows = [
        dict(id=str(i), scene_id="shared", camera="ILCE-7M3", lens="35", iso=100,
             as_shot_temp=5500, wb={"Temperature": 5000, "Tint": 5},
             model_version="personal-aabbccddeeff", wb_rggb="[2250,1024,1024,1800]")
        for i in range(9)
    ]
    # Check diversity even when priority photos share a camera.
    for i, row in enumerate(rows[:6]):
        row[dimension] = "ILCE-7RM2" if dimension == "camera" else f"unique-{i}"
    rows[6]["wb_rggb"] = "[1800,1024,1024,2250]"
    flags = {str(i): {"priority": 10-i} for i in range(3)}
    result = sets.choose(rows, 6, flags)
    assert [row["id"] for row in result[:3]] == ["0", "1", "2"]
    assert len({row[dimension] for row in result}) >= (2 if dimension == "camera" else 5)


def test_sensor_sample_does_not_displace_a_later_lens():
    rows = [
        dict(id=str(i), scene_id=scene, camera="ILCE-7M3", lens=lens, iso=100,
             as_shot_temp=5500, wb={"Temperature": 5000, "Tint": 5},
             model_version="personal-aabbccddeeff", wb_rggb="[2250,1024,1024,1800]")
        for i, (scene, lens) in enumerate(zip("0000100000010111", "5643313645613306"))
    ]
    original = sets.choose(rows, 12)
    assert rows[14] in original and rows[3] not in original
    rows[3]["wb_rggb"] = "[1800,1024,1024,2250]"
    result = sets.choose(rows, 12)
    assert rows[3] in result[:6] and rows[14] in result
    assert result[6:] == original[6:]
    assert result[:6] == sets.choose(rows, 6)
    rows[3]["wb_rggb"] = rows[0]["wb_rggb"]
    rows[14]["wb_rggb"] = "[1800,1024,1024,2250]"
    swapped = sets.choose(rows, 12)
    assert rows[14] in swapped[:6]
    assert sorted(r["id"] for r in swapped) == sorted(r["id"] for r in original)
