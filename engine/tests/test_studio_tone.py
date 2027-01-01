"""The qualifying light is never the direction or size of the requested edit."""

# ruff: noqa: F811
import json
import time
from io import BytesIO
from threading import Event

import pytest
from PIL import Image
from test_studio_assistant import AUTH, gallery, sheet  # noqa: F401
from test_studio_conversations import TURN, A, ask  # noqa: F401
from test_studio_drafts import apply, mark, resume, save

from aos_engine import studio_planner, studio_tone

DARK = "Brighten the dark photos in my shortlist"


@pytest.mark.parametrize(
    "prompt,scope,side,n,control,move",
    [
        (DARK, "shortlist", "dark", None, "Exposure2012", 1),
        (
            "Brighten the dark photos, leave the others alone",
            "context",
            "dark",
            None,
            "Exposure2012",
            1,
        ),
        (
            "Fix just the underexposed pictures",
            "context",
            "dark",
            None,
            "Exposure2012",
            1,
        ),
        ("Make the darker ones brighter", "context", "dark", None, "Exposure2012", 1),
        (
            "Lift shadows on the darkest 5 photos",
            "context",
            "dark",
            5,
            "Shadows2012",
            12,
        ),
        (
            "Tone down the brightest shots in my story",
            "story",
            "bright",
            None,
            "Exposure2012",
            -1,
        ),
        (
            "Warm up the dark photos in my shoot",
            "shoot",
            "dark",
            None,
            "Temperature",
            180,
        ),
        (
            "Reduce highlights in the 2 brightest frames in my selection",
            "group",
            "bright",
            2,
            "Highlights2012",
            -12,
        ),
        (
            "Please brighten only the five darkest photos in my shortlist by 0.25 EV",
            "shortlist",
            "dark",
            5,
            "Exposure2012",
            0.25,
        ),
        (
            "Make the overexposed pictures darker by -0.3 stops",
            "context",
            "bright",
            None,
            "Exposure2012",
            -0.3,
        ),
        (
            "Fix photos that are too dark in my five-star photos",
            "stars",
            "dark",
            None,
            "Exposure2012",
            1,
        ),
    ],
)
def test_directions(prompt, scope, side, n, control, move):
    parsed = json.loads(
        studio_planner.plan({"prompt": prompt, "consent": True})["plan"]
    )
    assert parsed == {
        "intent": "tone",
        "scope": scope,
        "side": side,
        "limit": n,
        "control": control,
        "move": move,
    }


@pytest.mark.parametrize(
    "prompt",
    [
        "Brighten the dark photos except the ceremony",
        "Make the 3 darkest photos warmer and brighter",
        "Brighten the dark photos by -0.2",
        "Brighten the dark photos by 2 stops",
        "Brighten the darkest 1001 photos",
        "Brighten the dark photos in my shortlist and export",
        "Don't brighten the dark photos",
        "Warm up the darkest three photos by 0.25 EV",
        "Brighten the darkest 0 photos",
        "Lower exposure on the brightest shots by +0.2 EV",
        "Brighten only the dark photos in my story except the last two",
    ],
)
def test_unsupported_never_broadens(prompt):
    assert (
        json.loads(studio_planner.plan({"prompt": prompt, "consent": True})["plan"])[
            "intent"
        ]
        == "help"
    )
    with pytest.raises(ValueError):
        studio_tone.request({"prompt": prompt})


def test_keep_find_and_single_photo():
    assert studio_tone.command("Find my darkest photos") is None
    assert studio_tone.command("Lift the dark areas in this photo") is None


@pytest.fixture
def meter(client, gallery, sheet, monkeypatch):
    levels = {"0": 71, "1": 38, "2": 210, "3": 17}

    def render(fid, key, value, *args, **kwargs):
        assert fid != "4"
        level = levels[fid] if key == "studio_current" else 140
        data = BytesIO()
        Image.new("RGB", (120, 110), (level,) * 3).save(data, "JPEG")
        return data.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", render)

    def scan(prompt=DARK, **opts):
        start = client.post(
            "/studio/a/tone", headers=AUTH, json={"prompt": prompt, **opts}
        )
        assert start.is_success, start.text
        jid = start.json()["job_id"]
        for _ in range(200):
            job = gallery.get_job(jid)
            if job["status"] in {"done", "error", "cancelled"}:
                break
            time.sleep(0.01)
        assert job["status"] == "done", job["message"]
        assert all(
            secret not in job["result_json"]
            for secret in [prompt, ".jpg", "/private", "base64", "ticket", "token"]
        )
        return "/studio/a/tone/" + jid

    def preview(*args, **kwargs):
        r = client.post(scan(*args, **kwargs), json={}, headers=AUTH)
        assert r.is_success, r.text
        return r.json()

    return scan, preview, levels, sheet[0]


def test_current_pixels_variable_lift_explicit_subset_and_undo(meter, gallery):
    _, preview, _, req = meter

    def sliders():
        return [gallery.prediction(str(i))["sliders_json"] for i in range(5)]

    initial = sliders()
    p = preview()
    assert p["frames"] == ["1", "0"]
    assert p["tone"]["total"] == 4 and p["tone"]["skipped"]["outside"] == 1
    assert p["skipped"]["protected"] == 1
    assert not any(k in json.dumps(p) for k in ('"stamp"', '"render"', '"snapshot"'))
    token = p["token"]
    assert not req("apply", token=token, confirm=True).is_success
    assert not req(
        "revise", token=token, frame="1", changes={"Exposure2012": 0.3}
    ).is_success

    def check(fid):
        return req("checkProof", token=token, frame=fid)

    assert all(not check(str(i)).is_success for i in (2, 3, 4))
    a, b = check("1").json(), check("0").json()
    assert 0.45 >= a["changes"]["Exposure2012"] > b["changes"]["Exposure2012"] > 0
    assert sliders() == initial
    result = apply(req, token, b).json()
    assert (
        result["frames"] == ["0"]
        and sliders()[1:] == initial[1:]
        and sliders()[0] != initial[0]
    )
    assert req("undo", token=result["undo"]["token"], confirm=True).is_success
    assert sliders() == initial


def test_rank_no_substitution_group_single_resume(meter, gallery, ask):
    _, preview, _, req = meter
    assert preview("Brighten the darkest 1 photos")["count"] == 0  # locked
    p = preview(
        "Darken the brightest 1 photos in my selection by 0.2 EV", group=["0", "1", "2"]
    )
    assert p["frames"] == p["samples"] == ["2"]
    assert p["tone"]["total"] == 3 and p["tone"]["scope"] == "group"
    ask(events=TURN)
    a = req("checkProof", token=p["token"], frame="2").json()
    assert a["changes"] == {"Exposure2012": -0.2}
    ref = save(
        (
            req,
            {
                "token": p["token"],
                "chat": A,
                "version": 1,
                "marks": [mark(a)],
                "sources": [],
                "position": "2",
            },
        )
    )
    b = resume(req, ref)
    assert b["tone"] == p["tone"]
    assert not req("apply", token=b["token"], confirm=True).is_success
    checked = req("checkProof", token=b["token"], frame="2", saved=True).json()
    assert checked["ticket"] != a["ticket"]
    assert apply(req, b["token"], checked).json()["frames"] == ["2"]


def test_no_hits_protected_and_missing(client, meter, gallery, monkeypatch):
    _, preview, _, _req = meter
    for extra in (
        {"preserve": ["Exposure2012"]},
        {"group": ["1"]},
        {"sourceScope": "stars"},
        {"token": "anything"},
    ):
        assert (
            client.post(
                "/studio/a/tone", json={"prompt": DARK, **extra}, headers=AUTH
            ).status_code
            == 409
        )
    for ids in [[], ["0", "0"], None]:
        assert (
            client.post(
                "/studio/a/tone",
                json={"prompt": "Fix these dark photos", "group": ids},
                headers=AUTH,
            ).status_code
            == 409
        )
    p = preview("Brighten dark photos", group=["2"])
    assert p["count"] == 0 and "token" not in p and p["tone"]["skipped"]["outside"] == 1
    gallery.db.execute("UPDATE frames SET inbound_json='{}' WHERE id='0'")
    gallery.db.execute("DELETE FROM predictions WHERE frame_id='2'")
    gallery.db.execute("UPDATE frames SET path='/missing/does-not-exist' WHERE id='1'")
    p = preview("Brighten dark photos")
    assert p["count"] == 0 and "token" not in p
    assert p["tone"]["skipped"] == {
        "kept": 0,
        "rejected": 1,
        "unedited": 1,
        "protected": 1,
        "offline": 1,
        "outside": 0,
    }


def test_conflicts_before_after_and_during_review(client, meter, gallery):
    scan, preview, levels, req = meter
    route = scan()
    assert client.post(route, headers=AUTH, json={"group": ["4"]}).status_code == 409
    assert (
        client.post(route.replace("/a/", "/b/"), headers=AUTH, json={}).status_code
        == 409
    )
    gallery.db.execute("UPDATE frames SET pick=0 WHERE id='0'")
    assert client.post(route, headers=AUTH, json={}).status_code == 409
    p = preview()
    levels["1"] = 186
    assert req("checkProof", token=p["token"], frame="1").status_code == 409
    levels["1"] = 38
    a = req("checkProof", token=p["token"], frame="1").json()
    old = gallery.prediction("1")["sliders_json"]
    gallery.db.execute("UPDATE frames SET pick=0 WHERE id='1'")
    assert not apply(req, p["token"], a).is_success
    assert gallery.prediction("1")["sliders_json"] == old


def test_stop_mid_measurement(client, meter, gallery, monkeypatch):
    entered, release, returned = Event(), Event(), Event()
    original = gallery.adjustment_proof

    def wait(*args, **kw):
        entered.set()
        release.wait(3)
        returned.set()
        return original(*args, **kw)

    monkeypatch.setattr(gallery, "adjustment_proof", wait)
    jid = client.post("/studio/a/tone", headers=AUTH, json={"prompt": DARK}).json()[
        "job_id"
    ]
    try:
        assert entered.wait(2)
        gallery.cancel_job(jid)
    finally:
        release.set()
    assert returned.wait(2)
    assert (
        client.post("/studio/a/tone/" + jid, headers=AUTH, json={}).status_code == 409
    )
    assert gallery.get_job(jid)["status"] == "cancelled"
    assert not gallery.db.query("SELECT * FROM studio_changes")


def test_followups_narrow_never_replace_locked_photos_or_reuse_tickets(
    client, meter, gallery, monkeypatch
):
    _, preview, _, req = meter
    p = preview("Brighten the dark photos in my shortlist by 0.32 EV")
    assert p["frames"] == ["1", "0"]
    ticket = req("checkProof", token=p["token"], frame="1").json()

    def refine(p, text):
        return client.post(
            "/studio/a/tone/refine",
            headers=AUTH,
            json={"token": p["token"], "prompt": text},
        )

    for q in [
        "Just the brightest two",
        "Just the darkest 4",
        "Half as much and export",
        "only the darkest zero",
    ]:
        assert refine(p, q).status_code == 409
    half = refine(p, "Half as much").json()
    assert half["frames"] == p["frames"]
    assert not apply(req, p["token"], ticket).is_success
    assert not refine(p, "Half as much").is_success
    less = refine(half, "Just the two darkest").json()
    # The darkest is locked and cannot be replaced by number three.
    assert less["frames"] == ["1"] and less["tone"]["limit"] == 2
    assert not req("apply", token=less["token"], confirm=True).is_success
    checked = req("checkProof", token=less["token"], frame="1").json()
    assert checked["changes"]["Exposure2012"] == 0.16
    assert apply(req, less["token"], checked).json()["frames"] == ["1"]


def test_kept_light_precedes_scan_and_wins_race_before_apply(meter, gallery):
    _, preview, _, req = meter

    def keep(fid):
        gallery.db.execute(
            "INSERT INTO studio_light_kept(shoot_id,frame_id,stamp,receipt) VALUES('a',?,'keep','review')",
            (fid,),
        )

    keep("0")
    p = preview()
    assert p["tone"]["skipped"]["kept"] == 1 and p["frames"] == ["1"]
    a = req("checkProof", token=p["token"], frame="1").json()
    keep("1")
    assert not req("checkProof", token=p["token"], frame="1").is_success
    assert not apply(req, p["token"], a).is_success
    assert not gallery.db.query("SELECT * FROM studio_changes")


def test_unqualified_single_frame_and_normal_set_edits_are_unchanged():
    assert studio_tone.command("Fix this underexposed photo") is None
    assert studio_tone.command("Make all my photos brighter") is None
    assert (
        studio_tone.command("Brighten the darkest photo in my shortlist")["limit"] == 1
    )


@pytest.mark.parametrize(
    "query,control,start,expected",
    [
        ("Warm up the dark photos in my shortlist", "Temperature", 5000, 180),
        ("Lift shadows on my dark photos", "Shadows2012", 0, 12),
        ("Recover highlights in the bright photos", "Highlights2012", 0, -12),
    ],
)
def test_filter_does_not_sneak_in_exposure(
    query, control, start, expected, gallery, meter
):
    _, preview, _, req = meter
    for key in ("0", "1", "2"):
        original = json.loads(gallery.prediction(key)["sliders_json"])
        original.append(
            {
                "name": control,
                "value": start,
                "band_lo": start - 500,
                "band_hi": start + 500,
                "locked": False,
            }
        )
        gallery.db.execute(
            "UPDATE predictions SET sliders_json=? WHERE frame_id=?",
            (json.dumps(original), key),
        )
    p = preview(query, preserve=["Exposure2012"])
    assert p["frames"] == (["2"] if expected < 0 else ["1", "0"])
    assert sum(p["tone"]["distribution"]) == 4
    sample = req("checkProof", token=p["token"], frame=p["frames"][0]).json()
    assert sample["changes"] == {control: expected}
    assert not gallery.db.query("SELECT * FROM studio_changes")


def test_five_star_and_story_scopes_revalidate_before_ticket(client, meter, gallery):
    from aos_engine import studio_story

    _, preview, _, req = meter
    gallery.db.execute("UPDATE frames SET rating=5 WHERE id='0'")
    p = preview("Brighten the dark photos in my five-star photos")
    assert p["frames"] == ["0"] and p["tone"]["sourceScope"] == "stars"
    gallery.db.execute("UPDATE frames SET rating=0 WHERE id='0'")
    assert not req("checkProof", token=p["token"], frame="0").is_success
    path = studio_story.storage(gallery, "a") / "story.json"
    path.write_text(json.dumps({"version": 5, "selected": ["1"]}))
    p = preview("Brighten the dark photos in my story")
    assert p["frames"] == ["1"] and p["tone"]["storyVersion"] == 5
    path.write_text(json.dumps({"version": 6, "selected": ["1"]}))
    assert not req("checkProof", token=p["token"], frame="1").is_success
