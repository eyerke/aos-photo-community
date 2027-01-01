"""Review checkpoints are inputs to a new preview. Only newly rendered choices can write."""
# ruff: noqa: F811

import pytest
from test_studio_assistant import AUTH, _proof_versions, gallery, sheet  # noqa: F401
from test_studio_conversations import DEFAULT, TURN, A, B, C, ask  # noqa: F401


def mark(trial, kind="chosen"):
    return {"frame": trial["frame"], "ticket": trial["ticket"], "kind": kind}


def apply(request, key, item):
    return request(
        "applyChecked",
        token=key,
        selected=[{"frame": item["frame"], "ticket": item["ticket"]}],
        confirm=True,
    )


@pytest.fixture
def review(ask, sheet):
    request, _ = sheet
    ask(key=B, kind="project")
    ask(key=C, events=TURN)
    ask(events=TURN, setup={**DEFAULT, "project": B})
    key = _proof_versions(request, preserve=["Tint"]).json()["token"]
    first = request(
        "checkProof", token=key, frame="0", take=4, instruction="exposure -0.05"
    ).json()
    skip = request("checkProof", token=key, frame="1").json()
    other = request("checkProof", token=key, frame="2", take=1).json()
    payload = {
        "token": key,
        "chat": A,
        "version": 1,
        "position": "2",
        "sources": [{"id": C, "version": 1}],
        "marks": [mark(first), mark(skip, "skipped"), mark(other, "aside")],
    }
    return request, payload


def save(review):
    request, payload = review
    response = request("saveReview", **payload)
    assert response.is_success, response.text
    return {"chat": A, "rev": response.json()["rev"]}


def resume(request, ref):
    r = request("resumeReview", **ref)
    assert r.is_success, r.text
    return r.json()


def test_draft_rechecks_exact_choices_and_one_undo(review, gallery, ask):
    req, payload = review
    ref = save(review)
    original = gallery.prediction("0")["sliders_json"]
    stored = gallery.db.query_one("SELECT * FROM studio_review_drafts")
    for secret in [
        payload["token"],
        "exposure -0.05",
        "Warm room",
        "/private",
        "jpg",
        "ticket",
        "proof",
        "base64",
        "sliders_json",
        *[i["ticket"] for i in payload["marks"]],
    ]:
        assert secret not in stored["inputs"]
    assert not req("apply", token=payload["token"], confirm=True).is_success
    row = next(x for x in ask("list")["items"] if x["id"] == A)
    assert row["draft"] == {
        "rev": ref["rev"],
        "count": 3,
        "chosen": 1,
        "skipped": 1,
        "adjusted": 2,
    }
    ask("record", version=1, events=TURN)
    fork = ask("branch", version=2, through=2)
    assert req("resumeReview", chat=fork["id"], rev=ref["rev"]).status_code == 409
    plan = resume(req, ref)
    assert plan["proofVersions"]["available"] == [1, 2, 4]
    assert plan["preserve"] == ["Tint"]
    assert plan["resume"] == {
        "position": "2",
        "marks": {
            "0": {"kind": "chosen", "custom": True},
            "1": {"kind": "skipped", "custom": False},
            "2": {"kind": "aside", "custom": True},
        },
    }
    key = plan["token"]
    assert req("revise", token=key, frame="0", take=1).status_code == 409
    assert req("apply", token=key, confirm=True).status_code == 409
    assert apply(req, key, payload["marks"][0]).status_code == 409
    key = resume(req, ref)["token"]
    for invalid in [{"take": 4}, {"instruction": "brighter"}, {"saved": 1}]:
        assert (
            req(
                "checkProof", token=key, frame="0", **{"saved": True, **invalid}
            ).status_code
            == 409
        )
    first = req("checkProof", token=key, frame="0", saved=True).json()
    assert first["take"] == 4 and first["changes"] == {"Exposure2012": 0.3}
    assert first["initial"]["changes"] == {"Exposure2012": 0.2}
    assert first["ticket"] != payload["marks"][0]["ticket"]
    assert req(
        "proofDetail", token=key, frame="0", ticket=first["ticket"], batch=True
    ).is_success
    retry = req("checkProof", token=key, frame="0", saved=True).json()
    assert retry["ticket"] != first["ticket"] and retry["changes"] == first["changes"]
    assert (
        req(
            "proofDetail", token=key, frame="0", ticket=first["ticket"], batch=True
        ).status_code
        == 409
    )
    assert gallery.prediction("0")["sliders_json"] == original
    receipt = apply(req, key, retry).json()
    assert receipt["frames"] == ["0"]
    assert not gallery.db.query("SELECT * FROM studio_review_drafts")
    assert req("undo", token=receipt["undo"]["token"], confirm=True).is_success
    assert gallery.prediction("0")["sliders_json"] == original
    assert req("resumeReview", **ref).status_code == 409


@pytest.mark.parametrize(
    "change",
    [
        "source",
        "instructions",
        "other",
        "parent",
        "reject",
        "deleted",
        "render",
        "file",
        "scope",
    ],
)
def test_resume_fails_closed_on_changes(
    review, gallery, ask, client, monkeypatch, change
):
    req, _ = review
    ref = save(review)
    if change == "source":
        ask("record", key=C, version=1, events=TURN)
    elif change == "instructions":
        ask(version=1, setup={**DEFAULT, "instructions": "Don't change exposure"})
    elif change == "other":
        assert (
            client.post(
                "/studio/b/adjust",
                headers=AUTH,
                json=dict(action="resumeReview", **ref),
            ).status_code
            == 409
        )
        assert req("resumeReview", **dict(ref, chat=C)).status_code == 409
        assert req("resumeReview", **ref).is_success
        return
    elif change == "parent":
        ask("pin", key=B, version=1, value=True)
    elif change == "deleted":
        ask("archive", version=1, value=True)
        assert req("resumeReview", **ref).status_code == 409
        ask("delete", version=2, confirm=True)
        assert not gallery.db.query("SELECT * FROM studio_review_drafts")
    elif change == "reject":
        gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='2'")
    elif change == "scope":
        gallery.db.execute(
            "UPDATE predictions SET sliders_json=replace(sliders_json,'true','false') WHERE frame_id='3'"
        )
    else:
        key = resume(req, ref)["token"]
        if change == "render":
            old = gallery.adjustment_proof
            monkeypatch.setattr(
                gallery, "adjustment_proof", lambda *a, **kw: old(*a, **kw) + b"x"
            )
        else:
            gallery.db.execute("UPDATE frames SET rating=4 WHERE id='0'")
        assert req("checkProof", token=key, frame="0", saved=True).status_code == 409
        assert not gallery.db.query("SELECT * FROM studio_changes")
        return
    assert req("resumeReview", **ref).status_code == 409
    assert not gallery.db.query("SELECT * FROM studio_changes")


@pytest.mark.parametrize("conflict", ["clear", "changed", "source", "rollback"])
def test_saved_review_guard_survives_until_commit(review, ask, gallery, conflict):
    req, _ = review
    ref = save(review)
    key = resume(req, ref)["token"]
    trial = req("checkProof", frame="0", token=key, saved=True).json()
    if conflict == "clear":
        assert req("clearReview", **ref).is_success
    elif conflict == "source":
        ask("archive", key=C, version=1, value=True)
    elif conflict == "changed":
        ask(version=1, setup={**DEFAULT, "instructions": "Different"})
    else:
        gallery.db.execute("UPDATE frames SET rating=2 WHERE id='0'")
    assert apply(req, key, trial).status_code == 409
    assert bool(gallery.db.query("SELECT * FROM studio_review_drafts")) == (
        conflict != "clear"
    )
    assert not gallery.db.query("SELECT * FROM studio_changes")


def test_draft_replacement_partial_pages_and_conflicts(review, gallery):
    req, payload = review
    for bad in [
        {"chat": B},
        {"version": True},
        {"marks": []},
        {"position": "3"},
        {"marks": payload["marks"] * 2},
        {"marks": [dict(payload["marks"][0], ticket=None)]},
    ]:
        assert req("saveReview", **{**payload, **bad}).status_code == 409
    ref = save(review)
    key = resume(req, ref)["token"]
    fresh = req("checkProof", frame="0", token=key, saved=True).json()
    next_marks = [
        mark(fresh, "skipped"),
        {"frame": "2", "ticket": None, "kind": "aside"},
    ]
    payload.update(token=key, position="0", marks=next_marks)
    assert (
        req(
            "saveReview",
            **dict(payload, marks=[{"frame": "1", "ticket": None, "kind": "chosen"}]),
        ).status_code
        == 409
    )
    updated = save(review)
    assert updated != ref and req("clearReview", **ref).status_code == 409
    plan = resume(req, updated)
    assert plan["resume"]["position"] == "0"
    assert plan["resume"]["marks"]["0"]["kind"] == "skipped"
    assert (
        req("checkProof", token=plan["token"], frame="2", saved=True).json()["take"]
        == 1
    )
    assert req("clearReview", **updated).is_success
    assert not gallery.db.query("SELECT * FROM studio_review_drafts")


def test_gentler_checkpoint(ask, sheet):
    ask()
    req, start = sheet
    key = start()["token"]
    trial = req("checkProof", frame="1", token=key).json()
    soft = req("checkProof", frame="1", token=key, gentler=trial["ticket"]).json()
    ref = save(
        (
            req,
            {
                "chat": A,
                "version": 1,
                "token": key,
                "sources": [],
                "position": "1",
                "marks": [mark(soft)],
            },
        )
    )
    back = resume(req, ref)
    check = req("checkProof", token=back["token"], frame="1", saved=True).json()
    assert (
        check["strength"] == soft["strength"]
        and check["batch"]["reasons"] == trial["reasons"]
    )
    assert check["proposed"] == soft["proposed"]


@pytest.mark.parametrize("change", ["time", "pixels", "profile"])
def test_restart_draft_only_tolerates_srgb_creation_time(
    ask, sheet, gallery, monkeypatch, change
):
    from io import BytesIO

    from PIL import Image

    from aos_engine.pipeline import srgb_icc

    ask()
    req, start = sheet
    stamp = srgb_icc()
    color = 130

    def render(fid, field, *args, **kwargs):
        buf = BytesIO()
        level = 80 if field == "studio_current" else color
        Image.new("RGB", (120, 110), (level,) * 3).save(buf, "JPEG", icc_profile=stamp)
        return buf.getvalue()

    monkeypatch.setattr(gallery, "adjustment_proof", render)
    key = start()["token"]
    before = req("checkProof", token=key, frame="0").json()
    ref = save(
        (
            req,
            {
                "token": key,
                "chat": A,
                "version": 1,
                "position": "0",
                "marks": [mark(before)],
                "sources": [],
            },
        )
    )
    stamp = stamp[:24] + bytes.fromhex("07ee000c0001000a00030008") + stamp[36:]
    if change == "profile":
        stamp = stamp[:112] + b"test" + stamp[116:]
    if change == "pixels":
        color += 5
    restored = resume(req, ref)
    check = req("checkProof", frame="0", token=restored["token"], saved=True)
    assert check.status_code == (200 if change == "time" else 409)
