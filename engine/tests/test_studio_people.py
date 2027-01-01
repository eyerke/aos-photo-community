"""A face brush can be reviewed across a set, never implicitly across a whole frame."""

import json
import shutil
import time
from io import BytesIO

import pytest
from PIL import Image
from test_studio_assistant import AUTH, face_light, gallery  # noqa: F401

from aos_engine import studio_planner


@pytest.mark.parametrize(
    ("text", "scope"),
    [
        ("Lift only the people in shadow across the shoot", "shoot"),
        ("Brighten just the faces in these photos", "group"),
        ("Just lift the faces in those, leave the sky alone", "group"),
        ("Brighten faces in my selection", "group"),
        ("Make just the faces a bit brighter in these photos", "group"),
        ("Make the people in shadow brighter across the shoot", "shoot"),
        (
            "Lift dark faces in my edited photos without changing the background",
            "edited",
        ),
        ("Fix dark faces in my shortlist without changing the background", "shortlist"),
        ("Brighten only faces in shadow in my shortlist", "shortlist"),
        ("Please brighten people in shadow but leave the background alone.", "context"),
        ("Dodge the faces in my five-star photos", "stars"),
    ],
)
def test_brush_plan(text, scope):
    assert json.loads(studio_planner.plan({"prompt": text})["plan"]) == {
        "intent": "faceBrushSet",
        "scope": scope,
    }


@pytest.mark.parametrize(
    "text",
    [
        "Fix both faces in this photo",
        "Lift only the faces in these photos and change the sky",
        "Brighten just the faces in my shortlist and my shoot",
        "Brighten people in shadow in the story",
        "Lift faces in my selection except the first",
        "Brighten just the faces in the 5 darkest frames",
        "Brighten all faces in this photo",
    ],
)
def test_ambiguous_faces_never_fall_back_to_a_single_subject(text):
    assert json.loads(studio_planner.plan({"prompt": text})["plan"])["intent"] == "help"


@pytest.fixture
def review(client, gallery, face_light, monkeypatch):  # noqa: F811
    gallery.db.execute("UPDATE frames SET width=420,height=330,orientation=1")
    shutil.copyfile(gallery.root / "0.jpg", gallery.root / "1.jpg")

    def proof(fid, control, delta, settings, **kw):
        assert control == "studio_local" and "studio_face_fill_v1" in settings
        with Image.open(gallery.root / f"{fid}.jpg") as im:
            im.paste((round(40 + 16 * delta),) * 3, (113, 91, 307, 239))
            buf = BytesIO()
            im.save(buf, format="JPEG", quality=97)
            return buf.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", proof)

    def call(action="scan", **args):
        body = {"action": action}
        if action == "scan":
            body.update(scope="edited", faces="shade", care="face")
        body.update(args)
        return client.post("/studio/a/lighting", headers=AUTH, json=body)

    def scan(**args):
        job = call(**args).json()["job_id"]
        for _ in range(300):
            j = gallery.get_job(job)
            if j["status"] == "done":
                assert j["result"]["care"] == args.get("care", "face")
                return job, j["result"]
            time.sleep(0.01)
        pytest.fail("Scan did not finish")

    return gallery, call, scan


@pytest.mark.parametrize(
    "args",
    [
        {"scope": "group", "group": []},
        {"scope": "group", "group": ["0", "0"]},
        {"scope": "group", "group": ["0", "4"]},
        {"scope": "group", "group": ["missing"]},
        {"scope": "group", "group": ["0"], "sourceScope": "stars"},
        {"scope": "group", "group": ["0"], "sourceScope": "story"},
        {"scope": "group", "group": ["0"] * 61},
        {"scope": "edit"},
        {"scope": "story"},
        {"frame": "0"},
        {"faces": "bright"},
        {"faces": "all"},
        {"sourceScope": "shortlist"},
        {"group": ["0"]},
        {"care": "global"},
        {"points": []},
    ],
)
def test_strict_scope(review, args):
    _, call, _ = review
    assert call(**args).status_code == 409


def test_scoped_brush_is_atomic_and_undoable(review, client):
    e, call, scan = review
    before = [e.prediction(str(i))["sliders"] for i in range(5)]
    job, report = scan(scope="shortlist")
    assert report["total"] == 4 and {x["id"] for x in report["checks"]} == {"0", "1"}
    assert call("try", job=job, index=0).status_code == 409
    cards = [call("lightOption", job=job, index=i).json() for i in range(2)]
    assert all(
        c["trial"]["mask"] and c["trial"]["control"] == "faceFill" for c in cards
    )
    choices = [{"index": c["index"], "ticket": c["ticket"]} for c in cards]

    def apply(items):
        return call("applyLights", job=job, selected=items, confirm=True)

    assert apply(choices[:1] * 2).status_code == 409
    assert apply([choices[0], dict(choices[1], ticket="invalid")]).status_code == 409
    assert not any(e.prediction(str(i)).get("local") for i in range(5))
    applied = apply(choices).json()
    assert set(applied["frames"]) == {"0", "1"}
    assert apply(choices).status_code == 409
    assert all("studio_face_fill_v1" in e.prediction(str(i))["local"] for i in range(2))
    assert not any(e.prediction(str(i)).get("local") for i in range(2, 5))
    assert before == [e.prediction(str(i))["sliders"] for i in range(5)]
    assert client.post(
        "/studio/a/adjust",
        headers=AUTH,
        json={"action": "undo", "token": applied["token"], "confirm": True},
    ).is_success
    assert not any(e.prediction(str(i)).get("local") for i in range(5))
    assert not list(e.root.rglob("*.xmp"))


def test_unchosen_source_member_moving_blocks_entire_selection(review):
    e, call, scan = review
    job, r = scan(scope="group", group=["0", "2"], sourceScope="shortlist")
    assert r["members"] == ["0", "2"] and [c["id"] for c in r["checks"]] == ["0"]
    ticket = call("lightOption", job=job, index=0).json()["ticket"]
    e.db.execute("UPDATE frames SET pick=0 WHERE id='2'")
    assert call("lightOption", job=job, index=0).status_code == 409
    assert (
        call(
            "applyLights",
            job=job,
            confirm=True,
            selected=[{"index": 0, "ticket": ticket}],
        ).status_code
        == 409
    )
    assert not e.prediction("0").get("local")


def test_member_moves_during_final_render(review, monkeypatch):
    e, call, scan = review
    job, _ = scan(scope="group", group=["0", "2"], sourceScope="shortlist")
    ticket = call("lightOption", job=job, index=0).json()["ticket"]
    proof = e.adjustment_proof

    def render(*args, **kw):
        e.db.execute("UPDATE frames SET pick=0 WHERE id='2'")
        return proof(*args, **kw)

    monkeypatch.setattr(e, "adjustment_proof", render)
    assert (
        call(
            "applyLights",
            job=job,
            confirm=True,
            selected=[{"index": 0, "ticket": ticket}],
        ).status_code
        == 409
    )
    assert not e.prediction("0").get("local")


def test_agent_retries_only_missing_catalog_previews_with_permission(
    review, client, monkeypatch
):
    from aos_engine import training_edits

    e, _, _ = review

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
        ticket = json.loads((e.root / "Studio session.json").read_text())["ticket"]

        def run(name, **kwargs):
            return client.post(
                "/studio-agent",
                headers={"X-Studio-Session": ticket},
                json={"name": name, "arguments": kwargs},
            )

        return run, [
            r["photo"]
            for r in run("list_photos", selection="shoot", offset=0, limit=5).json()[
                "photos"
            ]
        ]

    e.db.execute("UPDATE predictions SET after_path=NULL WHERE frame_id='0'")
    attempts = []

    def rebuild(fid):
        attempts.append(fid)
        assert fid == "0"
        path = str(e.root / "0.jpg")
        e.db.execute("UPDATE predictions SET after_path=? WHERE frame_id='0'", (path,))
        return {"after_path": path}

    monkeypatch.setattr(e, "review_prediction", rebuild)
    run, ids = connect(False)
    assert (
        run(
            "audit_face_light", photos=ids[:1], mode="shade", view="catalogRefresh"
        ).status_code
        == 403
    )
    run, ids = connect(True)

    def audit(view, keys):
        return run("audit_face_light", photos=keys, mode="shade", view=view)

    r = audit("catalog", ids).json()
    assert r["retryPhotos"] == ids[:1] and r["missing"] == 1 and not attempts
    assert audit("catalogRefresh", ids).status_code == 409
    with monkeypatch.context() as patch:
        patch.setattr(training_edits, "local_file", lambda _: False)
        assert audit("catalogRefresh", ids[:1]).json()["missing"] == 1 and not attempts
    a = audit("catalogRefresh", r["retryPhotos"]).json()
    assert a["missing"] == 0 and a["checks"][0]["photo"] == ids[0]
    assert attempts == ["0"] and "retryPhotos" not in audit("catalog", ids).json()
    assert not e.db.query("SELECT * FROM studio_changes")
    assert not client.get("/studio/agents", headers=AUTH).json()["pending"]


@pytest.fixture
def brushed(review, monkeypatch):
    e, call, scan = review
    job, _report = scan(scope="group", group=["0", "1"])
    cards = [call("lightOption", job=job, index=i).json() for i in range(2)]
    receipt = call(
        "applyLights",
        job=job,
        selected=[{"index": c["index"], "ticket": c["ticket"]} for c in cards],
        confirm=True,
    ).json()
    assert set(receipt["frames"]) == {"0", "1"}

    def render(fid, control, value, settings=None, **kw):
        assert control in {"studio_local", "studio_current"}
        local = settings if settings else e.prediction(fid)["local"]
        v = round(40 + 16 * local["studio_face_fill_v1"]["ev"])
        with Image.open(e.root / f"{fid}.jpg") as im:
            im.paste((v,) * 3, (113, 91, 307, 239))
            buf = BytesIO()
            im.save(buf, format="JPEG", quality=97)
            return buf.getvalue()

    monkeypatch.setattr(e, "adjustment_proof", render)

    def preview(frame="0", amount="less", **kw):
        return call(
            "brushPreview",
            **{"token": receipt["token"], "frame": frame, "amount": amount, **kw},
        )

    def apply(*selected, **kw):
        return call(
            "applyBrushReview",
            **{
                "token": receipt["token"],
                "selected": list(selected),
                "confirm": True,
                **kw,
            },
        )

    return e, preview, apply, receipt


def take(trial):
    assert trial.is_success, trial.text[:180]
    return {k: trial.json()[k] for k in ("frame", "ticket")}


def test_smaller_brush_preserves_placement_and_restores_in_two_undos(brushed, client):
    e, preview, apply, original = brushed

    def undo(token):
        return client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": "undo", "token": token, "confirm": True},
        ).json()

    summary = client.get("/studio/a/summary", headers=AUTH).json()
    assert summary["undo"]["brushFrames"] == original["frames"]
    before = [e.prediction(str(i)) for i in range(2)]
    trial = preview()
    assert trial.headers["cache-control"] == "no-store"
    assert trial.json()["old"] == 0.50 and trial.json()["new"] == 0.32
    for k in ["current", "preview", "detail", "afterDetail", "mask"]:
        assert trial.json()[k]
    assert trial.json()["detail"] != trial.json()["afterDetail"]
    assert "points" not in trial.json() and "radius" not in trial.json()
    assert before == [e.prediction(str(i)) for i in range(2)]
    key = "studio_face_fill_v1"
    final = apply(take(trial)).json()
    assert final["frames"] == ["0"] and final["token"] != original["token"]
    local = e.prediction("0")["local"]
    assert local == {**before[0]["local"], key: {**before[0]["local"][key], "ev": 0.32}}
    assert e.prediction("0")["sliders"] == before[0]["sliders"]
    assert e.prediction("1")["local"] == before[1]["local"]
    assert preview().status_code == 409
    assert undo(final["token"])["undo"]["token"] == original["token"]
    assert e.prediction("0")["local"] == before[0]["local"]
    assert apply(take(trial)).status_code == 409
    undo(original["token"])
    assert not any(e.prediction(str(i)).get("local") for i in range(2))
    assert not list(e.root.rglob("*.xmp"))


def test_approval_cannot_be_reused_on_another_person_or_strength(brushed):
    _e, preview, apply, _ = brushed
    first = take(preview())
    half = preview(amount="half")
    assert half.json()["new"] == 0.18
    fresh = take(half)
    other = take(preview("1"))
    for invalid in [
        first,
        {**fresh, "frame": "1"},
        {**fresh, "delta": 0.9},
        {**fresh, "ticket": other["ticket"]},
    ]:
        assert apply(invalid).status_code == 409
    assert apply(fresh, fresh).status_code == 409
    assert apply(fresh, confirm=1).status_code == 409
    assert apply(fresh, amount="less").status_code == 409
    for invalid in [
        {"frame": "3"},
        {"frame": "4"},
        {"token": "old"},
        {"scope": "shoot"},
        {"points": []},
        {"amount": "strong"},
    ]:
        assert preview(**invalid).status_code == 409
    r = apply(fresh, other).json()
    assert r["frames"] == ["0", "1"]
    assert "gentlest" in preview(token=r["token"]).text


@pytest.mark.parametrize(
    "what", ["rating", "source", "orientation", "mask", "reject", "grade", "kept"]
)
def test_changed_source_cancels_all_brush_revisions(brushed, what, monkeypatch):
    e, preview, apply, _ = brushed
    a, b = take(preview()), take(preview("1"))
    before = e.prediction("0")["local"]
    if what == "source":
        (e.root / "1.jpg").touch()
    elif what == "mask":
        e.db.execute("UPDATE predictions SET local_json=NULL WHERE frame_id='1'")
    elif what == "grade":
        from aos_engine import studio_edits

        monkeypatch.setattr(
            studio_edits.Changes, "_read_grade", lambda *a: {"amount": 1}
        )
    elif what == "kept":
        e.db.execute(
            "INSERT INTO studio_light_kept(shoot_id,frame_id,stamp,receipt) VALUES('a','1','light','kept')"
        )
    else:
        field = {
            "rating": "rating=2",
            "orientation": "orientation=6",
            "reject": "pick=-1",
        }[what]
        e.db.execute("UPDATE frames SET " + field + " WHERE id='1'")
    assert apply(a, b).status_code == 409
    assert e.prediction("0")["local"] == before


def test_same_recipe_different_render_rejected(brushed, monkeypatch):
    e, preview, apply, _ = brushed
    proof = take(preview())
    render = e.adjustment_proof
    monkeypatch.setattr(
        e, "adjustment_proof", lambda *a, **kw: render(*a, **kw) + b"changed"
    )
    assert apply(proof).status_code == 409


def test_confirmation_rechecks_earlier_frame_inside_transaction(brushed, monkeypatch):
    e, preview, apply, _ = brushed
    a, b = take(preview()), take(preview("1"))
    render = e.adjustment_proof

    def change(fid, *args, **kwargs):
        if fid == "1":
            e.db.execute("UPDATE frames SET rating=5 WHERE id='0'")
        return render(fid, *args, **kwargs)

    monkeypatch.setattr(e, "adjustment_proof", change)
    assert apply(a, b).status_code == 409


@pytest.mark.parametrize(
    "request_text",
    [
        "Reduce the light on his face by half",
        "Soften the last face brush",
        "Half as much light on the faces",
    ],
)
def test_no_generic_planner_fallback_for_brush_weakening(request_text):
    assert (
        json.loads(studio_planner.plan({"prompt": request_text})["plan"])["intent"]
        == "help"
    )


def test_matched_brush_not_downgraded_or_unlinked(brushed):
    from aos_engine import studio_edits

    e, preview, _, _ = brushed
    row = e.db.query_one("SELECT * FROM predictions WHERE frame_id='0'")
    local = json.loads(row["local_json"])
    local["studio_face_fill_v1"]["adobe"] = {
        "v": 1,
        "stops100": 25,
        "before": 40,
        "after": 48,
        "firstBefore": 40,
        "first": 56,
        "target": 8,
    }
    value = json.dumps(local)
    history = json.loads(
        e.db.query_one("SELECT plan FROM studio_changes WHERE shoot='a'")["plan"]
    )
    item = next(p for p in history if p["frame"] == "0")
    item["new"] = value
    item["after"] = studio_edits.fingerprint({**row, "local_json": value})
    e.db.execute("UPDATE predictions SET local_json=? WHERE frame_id='0'", (value,))
    e.db.execute(
        "UPDATE studio_changes SET plan=? WHERE shoot='a'", (json.dumps(history),)
    )
    r = preview()
    assert r.status_code == 409 and "Camera Raw match" in r.text
    assert e.prediction("0")["local"] == local


def test_brush_ticket_lost_on_restart_but_prior_edit_can_be_reviewed(brushed):
    from aos_engine import look_library, studio_brush_review
    from aos_engine.studio_edits import Changes

    e, preview, _, receipt = brushed
    choice = take(preview())
    prior = e.prediction("0")
    fresh = Changes(e, look_library.Looks(e.root))
    body = {
        "action": "applyBrushReview",
        "token": receipt["token"],
        "confirm": True,
        "selected": [choice],
    }
    with pytest.raises(ValueError, match="has changed"):
        studio_brush_review.request(fresh, "a", body)
    assert e.prediction("0") == prior
    trial = studio_brush_review.request(
        fresh,
        "a",
        {
            "action": "brushPreview",
            "token": receipt["token"],
            "frame": "0",
            "amount": "less",
        },
    )
    assert trial["ticket"] != choice["ticket"]
    body["selected"][0]["ticket"] = trial["ticket"]
    assert studio_brush_review.request(fresh, "a", body)["frames"] == ["0"]


def test_time_limit_discards_whole_brush_group(brushed, monkeypatch):
    from types import SimpleNamespace

    from aos_engine import studio_brush_review

    e, preview, apply, _ = brushed
    saved = [e.prediction(str(i)) for i in range(2)]
    clock = [200.0]
    monkeypatch.setattr(
        studio_brush_review, "time", SimpleNamespace(monotonic=lambda: clock[0])
    )
    first = take(preview())
    clock[0] += 1199
    second = take(preview("1"))
    clock[0] += 1
    assert apply(second, first).status_code == 409
    assert [e.prediction(str(i)) for i in range(2)] == saved
    assert apply(second, take(preview())).is_success


@pytest.mark.parametrize(
    ("text", "scope"),
    [
        ("Tone down bright faces in my edited photos", "edited"),
        ("Please darken only the faces in those, leave the sky alone", "group"),
        ("Make the faces a little less bright in this selection", "group"),
        ("Tone down those faces", "group"),
        ("Tone down the highlights on these faces", "group"),
        ("These faces look a little too bright", "group"),
        ("Burn the bright faces across the shoot", "shoot"),
        ("Reduce the brightness on faces in my five-star photos", "stars"),
        ("Soften highlights on faces in my shortlist", "shortlist"),
    ],
)
def test_bright_face_requests_stay_local(text, scope):
    assert studio_planner.everyday(text) == {
        "intent": "faceBrushSet",
        "scope": scope,
        "care": "faceDim",
    }


@pytest.mark.parametrize(
    "text",
    [
        "Tone down bright faces in these photos and lift the background",
        "Make only the faces darker in the second half",
        "Dim the faces in this selection except the bride",
        "Tone down faces across the shoot and my gallery",
    ],
)
def test_compound_face_request_never_guesses_a_group(text):
    assert studio_planner.everyday(text)["intent"] == "help"


@pytest.fixture
def bright_review(review, monkeypatch):
    import numpy as np

    e, call, scan = review
    for i, v in enumerate([250, 174, 40]):
        im = Image.new("RGB", (420, 330), (204,) * 3)
        im.paste((v,) * 3, (100, 76, 320, 254))
        im.save(e.root / f"{i}.jpg", quality=97)

    def render(fid, control, value, local=None, **kw):
        assert control in ("studio_local", "studio_current")
        with Image.open(e.root / f"{fid}.jpg") as im:
            rgb = np.asarray(im, np.float32) / 255
        pixels = e._apply_local(
            rgb, {"local": local or e.prediction(fid)["local"]}, e.get_frame(fid)
        )
        buf = BytesIO()
        Image.fromarray(np.rint(pixels * 255).astype("uint8")).save(
            buf, format="JPEG", quality=97
        )
        return buf.getvalue()

    monkeypatch.setattr(e, "adjustment_proof", render)

    def start(**args):
        return scan(care="faceDim", faces="bright", **args)

    return e, call, start


def test_bright_groups_need_real_warning_and_never_fall_back(bright_review):
    e, call, start = bright_review
    for args in [
        {"faces": "all"},
        {"care": "faceDim", "faces": "shade"},
        {"care": "face", "faces": "bright"},
        {"care": "faceDim", "faces": "bright", "points": []},
    ]:
        assert call(**args).status_code == 409
    job, report = start(scope="group", group=["0", "1", "2"])
    assert [c["id"] for c in report["checks"]] == ["0"]
    assert call("try", job=job, index=0).status_code == 409
    card = call("lightOption", job=job, index=0).json()
    assert card["trial"]["control"] == "faceFill" and card["trial"]["effective"] < 0
    assert card["trial"]["after"]["bright"] < card["reading"]["bright"]
    assert card["ticket"] and "moreLight" not in card and card["trial"]["mask"]
    changed = e.root / "0.jpg"
    changed.write_bytes(changed.read_bytes() + b"x")
    assert (
        call(
            "applyLights",
            job=job,
            selected=[{"index": 0, "ticket": card["ticket"]}],
            confirm=True,
        ).status_code
        == 409
    )
    assert not e.prediction("0").get("local")


def test_requested_face_is_not_a_warning_and_can_return_toward_zero(
    bright_review, client
):
    e, call, start = bright_review
    job, report = start(scope="photo", frame="1")
    assert report["checks"][0]["reason"] == "manual"
    first = call("lightOption", job=job, index=0).json()
    card = call("lightOption", job=job, index=0).json()
    assert card["trial"]["effective"] == -0.14

    def apply(c):
        return call(
            "applyLights",
            job=job,
            selected=[{"index": 0, "ticket": c["ticket"]}],
            confirm=True,
        )

    assert apply(first).status_code == 409
    before = e.prediction("1")["sliders"]
    receipt = apply(card).json()
    assert receipt["softened"] and receipt["frames"] == ["1"]
    assert e.prediction("1")["local"]["studio_face_fill_v1"]["ev"] == -0.14
    trial = call("brushPreview", token=receipt["token"], frame="1", amount="half")
    assert trial.json()["new"] == -0.08
    weaker = call(
        "applyBrushReview", token=receipt["token"], selected=[take(trial)], confirm=True
    ).json()
    assert weaker["softened"]
    assert e.prediction("1")["local"]["studio_face_fill_v1"]["ev"] == -0.08
    assert e.prediction("1")["sliders"] == before
    for r in [weaker, receipt]:
        client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": "undo", "confirm": True, "token": r["token"]},
        ).raise_for_status()
    assert not e.prediction("1").get("local")
    assert not list(e.root.rglob("*.xmp"))
    job, _ = start(scope="photo", frame="2")
    held = call("lightOption", job=job, index=0).json()
    assert "ticket" not in held and held["trial"]["caution"]


def test_bright_gallery_supports_only_right_direction(bright_review):
    from aos_engine import studio_camera_raw, studio_gallery, studio_light_set

    e, call, _ = bright_review
    report = studio_gallery.scan(e, "a", "shoot", ["0"])
    with pytest.raises(ValueError):
        studio_gallery.corrections(e, "a", report, "black", "faceDim")
    plan = studio_gallery.corrections(e, "a", report, "white", "faceDim")
    job = studio_gallery.open_corrections(e, "a", plan)
    result = call("lightOption", job=job, index=0).json()
    assert result["trial"]["effective"] < 0 and result["ticket"]
    before = Image.new("RGB", (260, 260), (216,) * 3)
    after = Image.new("RGB", (260, 260), (208,) * 3)
    boxes = [{"left": 0.2, "right": 0.8, "top": 0.2, "bottom": 0.8}]
    proof = studio_camera_raw.compare((before, after), boxes, 0, -7)
    assert (
        proof["gain"] == -8
        and studio_camera_raw.observation((before, after), proof) is None
    )
    with pytest.raises(ValueError):
        studio_camera_raw.compare((after, before), boxes, 0, -7)
    assert "reduces exposure" in studio_light_set._advice(
        {
            "control": "faceFill",
            "change": -0.14,
            "faces": [{"target": True, "remaining": None}],
            "eligibleForReview": True,
        }
    )


def test_explicit_lift_is_photo_only_and_never_creates_a_shadow_warning(
    bright_review, review
):
    e, call, scan = review
    _, group = scan(scope="group", group=["0", "1", "2"])
    assert "1" not in [c["id"] for c in group["checks"]]
    _, blocked = scan(scope="photo", frame="0")
    assert not blocked["checks"]
    job, report = scan(scope="photo", frame="1")
    assert [c["reason"] for c in report["checks"]] == ["manual"]
    card = call("lightOption", job=job, index=0).json()
    assert "ticket" in card and "moreLight" not in card
    assert card["trial"]["effective"] > 0 and card["trial"]["newClips"] <= 0.5
    assert not e.prediction("1").get("local")
    selection = [{"index": 0, "ticket": card["ticket"]}]
    assert (
        call("applyLights", job=job, selected=selection, confirm=False).status_code
        == 409
    )
    assert call("applyLights", job=job, selected=selection, confirm=True).json()[
        "frames"
    ] == ["1"]
    assert (
        e.prediction("1")["local"]["studio_face_fill_v1"]["ev"]
        == card["trial"]["effective"]
    )


@pytest.mark.parametrize("narrow", [True, False])
@pytest.mark.parametrize("remaining", ["backlight", None])
def test_agent_explains_contained_retry_without_suggesting_more_light(
    narrow, remaining
):
    from aos_engine import studio_light_set

    result = {
        "faces": [{"target": True, "remaining": remaining}],
        "eligibleForReview": True,
        "control": "faceFill",
        "change": 0.1,
        "highlightLimited": True,
        "narrow": narrow,
    }
    text = studio_light_set._advice(result)
    assert "bright detail" in text and "stronger" not in text
    assert ("still in shadow" in text) == bool(remaining)
    assert ("smaller brush" if narrow else "lighter touch") in text
    result["eligibleForReview"] = False
    assert "Keep the current light" in studio_light_set._advice(result)
