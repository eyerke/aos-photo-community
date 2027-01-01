"""All notebook tests use a disposable catalog with fake photos."""

import base64
from io import BytesIO

import pytest
from PIL import Image
from test_studio_assistant import AUTH, gallery  # noqa: F401

from aos_engine.studio_conversations import DEFAULT, Conversations

A, B, C, D = [letter * 32 for letter in "abcd"]
TURN = [
    {"role": "user", "text": "Warm this one", "frame": "1"},
    {
        "role": "studio",
        "text": "Preview only",
        "frame": "1",
        "changes": {"Temperature": 110},
    },
]


@pytest.fixture
def ask(gallery, client):  # noqa: F811
    gallery.db.execute(
        "INSERT INTO shoots(id,name,path,status,created_at) VALUES('b','Other','/other','ready','now')"
    )

    def call(action="save", key=A, shoot="a", err=False, **data):
        payload = {"action": action, "shoot": shoot}
        if action not in ("list", "search"):
            payload["id"] = key
        if action == "save":
            payload.update(
                {
                    "title": "Warm room",
                    "kind": "chat",
                    "setup": dict(DEFAULT),
                    "version": 0,
                    "events": [],
                }
            )
        r = client.post("/studio/conversations", headers=AUTH, json={**payload, **data})
        assert r.status_code == (409 if err else 200), r.text[:150]
        return r.json()

    return call


def test_linked_settings_and_history_reopen(ask):
    ask(
        key=A,
        kind="agent",
        setup={**DEFAULT, "level": "quiet", "instructions": "Lift the shadows"},
    )
    ask(
        key=B,
        kind="project",
        setup={**DEFAULT, "agent": A, "examples": [{"kind": "frame", "id": "2"}]},
    )
    thread = ask(key=C, setup={**DEFAULT, "project": B}, events=TURN)
    assert thread["count"] == 2 and "events" not in thread
    assert ask("open", C)["events"] == TURN
    updated = ask("record", C, version=1, events=TURN * 50)
    assert updated["count"] == 100
    ask("record", C, version=1, events=TURN, err=True)
    ask("record", C, version=2, events=TURN, err=True)
    ask(key=C, version=2, title="A different title", setup={**DEFAULT, "project": B})
    read = ask("open", C)
    assert read["title"] == "A different title" and read["events"] == TURN * 50
    ask("pin", C, version=3, value=True)
    assert ask("list")["items"][0]["id"] == C
    assert [i["id"] for i in ask("list", shoot="b")["items"]] == [A]
    ask("open", C, shoot="b", err=True)
    ask(key=D, shoot="b", setup={**DEFAULT, "project": B}, err=True)
    ask(
        key=D,
        kind="agent",
        setup={**DEFAULT, "examples": [{"kind": "frame", "id": "1"}]},
        err=True,
    )
    ask(key=D, setup={**DEFAULT, "profile": "unknown"}, err=True)
    ask("open", C, shoot="gone", err=True)


def test_stale_writer_and_deleted_conversation_cannot_resurrect(ask):
    ask(events=TURN)
    ask("delete", version=1, confirm=True, err=True)
    ask("archive", version=1, value=True)
    ask("record", version=2, events=TURN, err=True)
    ask("archive", version=2, value=False)
    ask("archive", version=3, value=True)
    ask("delete", version=4, confirm=1, err=True)
    ask("delete", version=4, confirm=True)
    ask("record", version=4, events=TURN, err=True)
    ask("open", err=True)
    assert not ask("list")["items"]


def test_scope_cleanup_and_service_restart(ask, client):
    ask(kind="agent")
    ask(key=B, events=TURN)
    engine = client.app.state.engine
    reloaded = Conversations(engine, None)
    assert reloaded.request({"action": "open", "shoot": "a", "id": B})["events"] == TURN
    engine.db.execute("DELETE FROM shoots WHERE id='a'")
    assert [i["id"] for i in engine.db.query("SELECT id FROM studio_threads")] == [A]


def test_private_values_and_authority_never_roundtrip(ask, client):
    for field in ("token", "plan", "proof", "url", "path", "confirm", "apply", "image"):
        ask(events=[{**TURN[0], field: "private"}], err=True)
    for delta in (True, 0, 801):
        ask(events=[{**TURN[1], "changes": {"Temperature": delta}}], err=True)
    secret = "sk-proj-" + "x" * 25
    ask(
        events=[{**TURN[0], "text": secret, "frame": "alien"}],
        title=secret,
        setup={**DEFAULT, "instructions": secret},
    )
    assert secret not in str(ask("list"))
    assert ask("open")["events"] == [{"role": "user", "text": "[private]"}]
    assert client.post(
        "/studio/conversations", json={"action": "list", "shoot": "a"}
    ).status_code in (401, 403)


def test_photo_copy_is_sanitized_and_scoped(ask, client):
    image = Image.new("RGB", (1350, 450), "navy")
    buf = BytesIO()
    image.save(buf, "JPEG", exif=b"Exif\x00\x00private")
    upload = {"upload": base64.b64encode(buf.getvalue()).decode()}
    ask(setup={**DEFAULT, "examples": [{"upload": "!"}]}, err=True)
    ask(setup={**DEFAULT, "examples": [upload] * 7}, err=True)
    saved = ask(setup={**DEFAULT, "examples": [upload]})
    ex = saved["setup"]["examples"][0]
    assert ex["kind"] == "image" and "upload" not in ex
    url = "/studio/conversations/" + A + "/example/" + ex["id"]

    def get(shoot):
        return client.get(url + "?shoot=" + shoot, headers=AUTH)

    assert get("b").status_code == 409
    assert client.get(url + "?shoot=a").status_code in (401, 403)
    assert get("a").headers.get("cache-control") == "no-store"
    assert b"private" not in get("a").content
    assert Image.open(BytesIO(get("a").content)).width == 1280
    ask(key=B, setup={**DEFAULT, "examples": [ex]}, err=True)
    ask(version=1, setup={**DEFAULT, "examples": [ex]})
    ask(version=2, setup=DEFAULT)
    assert get("a").status_code == 409


def test_private_full_text_search(ask):
    ask(events=TURN)
    assert ask("search", query="WARM THIS") == {"ids": [A]}
    assert ask("search", shoot="b", query="WARM THIS") == {"ids": []}
    assert ask("search", query="frame") == {"ids": []}


def test_protecting_highlights_does_not_raise_them():
    import json

    from aos_engine.studio_planner import plan

    for text in (
        "Lift the shadows but protect highlights",
        "Open up shadows while preserving the highlights.",
    ):
        change = json.loads(plan({"prompt": text})["plan"])
        assert change["changes"] == {"Shadows2012": 18, "Highlights2012": -12}
        assert change["scope"] == "frame"


def test_branch_copies_a_saved_prefix_and_owns_its_example(ask, client):
    img = BytesIO()
    Image.new("RGB", (260, 300), "gold").save(img, "JPEG")
    saved = ask(
        setup={
            **DEFAULT,
            "examples": [{"upload": base64.b64encode(img.getvalue()).decode()}],
        },
        events=TURN * 3,
    )
    for through in (True, 0, 1, 7):
        ask("branch", version=1, through=through, err=True)
    ask("branch", version=2, through=2, err=True)
    ask("branch", version=1, through=2, shoot="b", err=True)
    copy = ask("branch", version=1, through=2)
    assert copy["id"] != A and copy["events"] == TURN and copy["version"] == 1
    assert copy["setup"]["examples"] != saved["setup"]["examples"]
    ask(
        "record",
        copy["id"],
        version=1,
        events=[*TURN, {"role": "user", "text": "Another idea"}],
    )
    assert ask("open")["events"] == TURN * 3
    ask("archive", version=1, value=True)
    ask("branch", version=2, through=2, err=True)
    ask("delete", version=2, confirm=True)
    url = f"/studio/conversations/{copy['id']}/example/{copy['setup']['examples'][0]['id']}?shoot=a"
    assert client.get(url, headers=AUTH).status_code == 200


def test_library_profile_version_is_explicit_and_bad_profile_data_does_not_block_history(
    ask, client
):
    from aos_engine import studio_profiles

    root = client.app.state.engine.root
    one = studio_profiles.save(
        root, "Amber", 0, {"changes": {"Temperature": 155}}, "private example"
    )
    agent = ask(shoot="", kind="agent", setup={**DEFAULT, "profile": one["id"]})
    two = studio_profiles.save(
        root, "Amber", 1, {"changes": {"Temperature": 205}}, "private example"
    )
    result = ask("list", shoot="")
    assert not result["profilesUnavailable"]
    assert result["profiles"] == [
        {"id": i["id"], "name": "Amber", "version": i["version"]} for i in (two, one)
    ]
    assert ask("open", shoot="b")["setup"]["profile"] == one["id"]
    (root / "Studio profiles.json").write_text("{")
    assert ask("list")["profilesUnavailable"]
    assert ask("list")["items"] == [agent]


def test_exact_photo_bookmark_is_scoped_to_the_chat_and_branch(ask, gallery):  # noqa: F811
    saved = {
        "ids": ["3", "1", "0"],
        "count": 3,
        "part": "light",
        "held": ["Highlights2012"],
    }
    turn = {"role": "studio", "text": "Review these three", "selection": saved}
    events = [*TURN, turn]
    chat = ask(events=events)
    assert "events" not in chat
    assert ask("open")["events"] == events
    assert "events" not in ask("list")["items"][0]
    assert "selection" not in ask("branch", version=1, through=2)["events"][-1]
    branch = ask("branch", version=1, through=3)
    assert branch["events"] == events
    ask(
        "record",
        version=1,
        events=[*TURN, {**turn, "selection": {**saved, "ids": ["1"], "count": 1}}],
    )
    ask("record", version=1, events=events, err=True)
    assert ask("open")["events"][-1]["selection"]["ids"] == ["1"]
    assert ask("open", branch["id"])["events"] == events
    ask("open", branch["id"], shoot="b", err=True)
    gallery.db.execute("UPDATE frames SET shoot_id='b' WHERE id='3'")
    reopened = ask("open", branch["id"])["events"]
    assert reopened[-1]["selection"] == {**saved, "ids": ["1", "0"]}
    copied = ask("branch", branch["id"], version=1, through=3)
    assert copied["events"] == reopened
    ask("record", copied["id"], version=1, events=[*reopened, TURN[0]])
    assert ask("open", copied["id"])["events"][2] == reopened[-1]
    ask(key=D, shoot="b", events=[turn])
    assert ask("open", D, shoot="b")["events"][0]["selection"] == {
        **saved,
        "ids": ["3"],
    }


def test_bookmarks_do_not_carry_actions_or_approval(ask):
    valid = {"ids": ["1"], "count": 1, "part": "all", "held": []}
    event = {"role": "studio", "text": "Check photos", "selection": valid}
    for bad in [
        None,
        {},
        [],
        {"ids": "1"},
        {"ids": ["1", "1"], "count": 2},
        {"ids": [1]},
        {"ids": [""]},
        {"ids": ["a" * 129]},
        {"ids": [{}]},
        {"count": True},
        {"count": 0},
        {"count": 1001},
        {"part": "export"},
        {"held": ["unknown"]},
        {"held": ["Tint", "Tint"]},
        {"held": [{}]},
        {"token": "token"},
        {"action": "preview"},
        {"scope": "shoot"},
        {"changes": {"Temperature": 200}},
        {"image": "bytes"},
        {"group": ["2"]},
        {"profileId": "version"},
    ]:
        ask(
            events=[
                {
                    **event,
                    "selection": {**valid, **bad}
                    if isinstance(bad, dict) and bad
                    else bad,
                }
            ],
            err=True,
        )
    ask(events=[{**event, "role": "user"}], err=True)
    ask(events=[{**TURN[1], "selection": valid}], err=True)
    ask(shoot="", events=[event], err=True)
    assert ask("list")["items"] == []


SEED = {
    "v": 1,
    "origin": "preview",
    "changes": {"Exposure2012": 0.21},
    "held": ["Temperature", "Tint"],
}


def test_assistant_keeps_only_the_chosen_recipe_across_shoots_and_restart(ask, client):
    made = ask(kind="agent", setup={**DEFAULT, "seed": SEED})
    assert made["setup"]["seed"] == SEED
    service = Conversations(client.app.state.engine, None)
    entry = service.request({"action": "open", "id": A, "shoot": "b"})
    assert entry["setup"] == {**DEFAULT, "seed": SEED}
    assert entry["events"] == [] and not entry["frame"]
    renamed = ask(kind="agent", version=1, title="Changed")
    assert renamed["setup"]["seed"] == SEED
    ask(kind="agent", version=1, setup={**DEFAULT, "seed": None}, err=True)
    assert ask("open")["setup"]["seed"] == SEED
    assert (
        ask(kind="agent", version=2, setup={**DEFAULT, "seed": None})["setup"]
        == DEFAULT
    )


def test_assistant_never_saves_a_write_ticket_or_a_photo_as_adjustments(ask):
    for kind in ("project", "chat"):
        ask(kind=kind, setup={**DEFAULT, "seed": SEED}, err=True)
    for bad in [
        None,
        False,
        {},
        *[
            dict(SEED, **extra)
            for extra in [
                {"v": True},
                {"v": 2},
                {"origin": "training"},
                {"image": "foo"},
                {"token": "abc"},
                {"frame": "0"},
                {"held": ["Temperature", "Temperature"]},
                {"held": ["Exposure2012"]},
                {"held": ["crop"]},
                {"held": "Texture"},
                {"changes": {}},
                {"changes": {"Exposure2012": True}},
                {"changes": {"Temperature": 820}},
                {"changes": {"Texture": 0}},
                {"changes": {"delete": 1}},
                {"changes": {"Exposure2012": "0.2"}},
            ]
        ],
    ]:
        ask(kind="agent", setup={**DEFAULT, "seed": bad}, err=True)
    assert not ask("list")["items"]


def test_try_assistant_leaves_preview_approval_and_undo_intact(
    ask, client, monkeypatch
):
    e = client.app.state.engine
    monkeypatch.setattr(e, "adjustment_proof", lambda *a: b"sample")

    def current():
        return e.db.query(
            "SELECT frame_id,sliders_json FROM predictions ORDER BY frame_id"
        )

    def adjust(action, **kw):
        return client.post(
            "/studio/a/adjust", headers=AUTH, json=dict(action=action, **kw)
        )

    def test_photo(**extra):
        return adjust("tryAssistant", **{"seed": SEED, "frame": "1", **extra})

    before = current()
    pending = adjust(
        "preview", frame="0", scope="frame", changes=SEED["changes"]
    ).json()
    for bad in [
        {"frame": "3"},
        {"frame": "4"},
        {"frame": "gone"},
        {"group": ["1", "2"]},
        {"token": pending["token"]},
        {"confirm": True},
        {"scope": "shoot"},
        {"seed": {**SEED, "held": ["Exposure2012"]}},
    ]:
        assert test_photo(**bad).status_code == 409
    assert (
        client.post(
            "/studio/b/adjust",
            headers=AUTH,
            json={"action": "tryAssistant", "seed": SEED, "frame": "1"},
        ).status_code
        == 409
    )
    result = test_photo()
    assert result.status_code == 200, result.text
    assert result.json() == {
        "frame": "1",
        "proof": base64.b64encode(b"sample").decode(),
        "effective": SEED["changes"],
    }
    assert before == current()
    ask(kind="agent", setup={**DEFAULT, "seed": SEED})
    assert adjust("apply", token=pending["token"], confirm=True).is_success
    after = current()
    assert before != after
    assert test_photo().is_success and current() == after
    assert adjust("undo", token=pending["token"], confirm=True).is_success
    assert before == current()
    assert (
        client.post("/studio/a/taste", json={"action": "read"}, headers=AUTH).json()[
            "items"
        ]
        == {}
    )


def test_try_assistant_rechecks_photo_after_render(client, gallery, monkeypatch):  # noqa: F811
    def reject(*args):
        gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='1'")
        return b"stale proof"

    monkeypatch.setattr(gallery, "adjustment_proof", reject)
    result = client.post(
        "/studio/a/adjust",
        headers=AUTH,
        json={"action": "tryAssistant", "seed": SEED, "frame": "1"},
    )
    assert result.status_code == 409


@pytest.fixture
def compare_versions(ask, client, monkeypatch):
    engine = client.app.state.engine

    def request(payload, ok=True, sid="a"):
        res = client.post("/studio/" + sid + "/adjust", headers=AUTH, json=payload)
        assert res.status_code == (200 if ok else 409), res.text[:140]
        return res.json()

    monkeypatch.setattr(engine, "adjustment_proof", lambda *a: repr(a).encode())
    a = request(
        {
            "action": "preview",
            "frame": "0",
            "scope": "frame",
            "changes": {"Exposure2012": 0.24},
            "preserve": ["Tint"],
        }
    )
    b = request(
        {
            "action": "revise",
            "frame": "0",
            "token": a["token"],
            "changes": {"Exposure2012": 0.12},
        }
    )
    c = request(
        {
            "action": "revise",
            "frame": "0",
            "token": b["token"],
            "changes": {"Exposure2012": 0.18},
        }
    )

    def item(p):
        return {
            "role": "studio",
            "text": "Proposed",
            "frame": "0",
            "changes": p["takes"][p["take"] - 1],
            "versions": {
                **{k: p[k] for k in ["takes", "take", "prints", "base"]},
                "held": p["preserve"],
            },
        }

    events = [dict(TURN[0], frame="0"), item(b), item(c)]
    ask(events=events)
    body = {
        "action": "reopenVersions",
        "frame": "0",
        "id": A,
        "version": 1,
        "through": 3,
        "take": 2,
        "preserve": ["Temperature"],
    }
    return engine, request, body, events, (a, b, c)


def test_reopen_versions_checks_every_proof_and_reissues_only_one_approval(
    ask, compare_versions
):
    e, call, body, events, (a, b, c) = compare_versions

    def recipes():
        return e.db.query(
            "SELECT frame_id,sliders_json FROM predictions ORDER BY frame_id"
        )

    before = recipes()
    assert ask("open")["events"] == events
    replay = call(body)
    assert replay["token"] not in (a["token"], b["token"], c["token"])
    assert replay["proof"] == b["proof"]
    assert replay["comparisons"] == {"1": a["proof"], "3": c["proof"]}
    assert replay["take"] == 2 and replay["takes"] == c["takes"]
    assert replay["preserve"] == ["Temperature", "Tint"]
    assert recipes() == before
    call({"action": "apply", "token": c["token"], "confirm": True}, False)
    revised = call(
        {"action": "revise", "token": replay["token"], "frame": "0", "take": 1}
    )
    assert revised["prints"] == c["prints"] and revised["proof"] == a["proof"]
    call({"action": "apply", "token": revised["token"], "confirm": True})
    assert recipes() != before
    call(body, False)
    call({"action": "undo", "token": revised["token"], "confirm": True})
    assert recipes() == before
    assert call(body)["proof"] == b["proof"]


def test_version_history_branch_keeps_only_the_versions_seen_at_that_reply(
    ask, compare_versions
):
    e, call, body, events, (_, b, _) = compare_versions
    copied = ask("branch", through=2, version=1)
    branch = {**body, "id": copied["id"], "through": 2}
    assert copied["events"] == events[:2]
    call(branch, False, "b")
    call({**branch, "take": 3}, False)
    call({**branch, "through": 3}, False)
    assert call(branch)["takes"] == b["takes"]
    ask("archive", version=1, value=True)
    call({**body, "version": 2}, False)
    assert call(branch)["prints"] == b["prints"]
    e.db.execute("DELETE FROM frames WHERE id='0'")
    call(branch, False)
    assert ask("open", copied["id"])["events"][-1] == {
        "role": "studio",
        "text": "Proposed",
    }


def test_versions_are_bounded_and_cannot_carry_instructions_or_pixels(
    ask, compare_versions
):
    _, call, body, events, _ = compare_versions
    item = events[-1]
    saved = item["versions"]
    for extra in [
        {"token": "approval"},
        {"proof": "bytes"},
        {"photos": []},
        {"changes": {}},
        {"take": True},
        {"against": True},
        {"against": 3},
        {"against": 4},
        {"take": 1},
        {"take": 0},
        {"held": ["Tint", "Tint"]},
        {"held": ["Exposure2012"]},
        {"base": "not a digest"},
        {"prints": saved["prints"][:1]},
        {"takes": [saved["takes"][0]] * 3},
        {"takes": saved["takes"] * 3, "prints": saved["prints"] * 3},
        {"takes": [{"Temperature": 7000}, *saved["takes"][1:]]},
    ]:
        ask(key=B, events=[{**item, "versions": {**saved, **extra}}], err=True)
    ask(key=B, events=[{**item, "role": "user"}], err=True)
    for extra in [
        {"id": C},
        {"version": 2},
        {"through": 1},
        {"frame": "1"},
        {"confirm": True},
        {"through": True},
        {"take": True},
        {"take": 0},
        {"take": 4},
        {"images": []},
        {"preserve": ["Exposure2012"]},
        {"scope": "group"},
        {"token": "old"},
        {"takes": saved["takes"]},
    ]:
        call({**body, **extra}, False)
    assert call(body)["take"] == 2


@pytest.mark.parametrize(
    "case",
    [
        "changed proof",
        "late rejection",
        "late edit",
        "changed conversation",
        "interruption",
        "other preview",
    ],
)
def test_reopen_failure_leaves_existing_or_newer_approval_intact(
    compare_versions, monkeypatch, case
):
    e, call, body, _, _ = compare_versions
    other = call(
        {
            "action": "preview",
            "frame": "2",
            "scope": "frame",
            "changes": {"Exposure2012": 0.09},
        }
    )
    original = e.adjustment_proof
    count = 0

    def render(*args, **kwargs):
        nonlocal count, other
        count += 1
        if count == 3:
            if case == "changed proof":
                return b"other pixels"
            if case == "late rejection":
                e.db.execute("UPDATE frames SET pick=-1 WHERE id='0'")
            if case == "late edit":
                e.db.execute(
                    "UPDATE predictions SET sliders_json='[]' WHERE frame_id='0'"
                )
            if case == "changed conversation":
                e.db.execute(
                    "UPDATE studio_threads SET version=version+1 WHERE id=?", (A,)
                )
            if case == "interruption":
                raise ValueError("Stopped")
        return original(*args, **kwargs)

    if case == "other preview":
        from aos_engine import studio_edits

        # Start an independent preview between renders, after releasing the render queue.
        real = studio_edits.Changes._proof

        def race(self, *args, **kwargs):
            nonlocal other
            value = real(self, *args, **kwargs)
            monkeypatch.setattr(studio_edits.Changes, "_proof", real)
            other = self.preview(
                "a", {"frame": "2", "scope": "frame", "changes": {"Exposure2012": 0.14}}
            )
            return value

        monkeypatch.setattr(studio_edits.Changes, "_proof", race)
    else:
        monkeypatch.setattr(e, "adjustment_proof", render)
    call(body, False)
    assert call({"action": "apply", "token": other["token"], "confirm": True})[
        "frames"
    ] == ["2"]


def test_comparing_across_launches_checks_pixels_and_color_but_not_icc_creation_time():
    from aos_engine.pipeline import srgb_icc
    from aos_engine.studio_edits import comparison_stamp

    image = Image.new("RGB", (120, 80), (42, 110, 165))

    def proof(profile):
        out = BytesIO()
        image.save(out, "JPEG", icc_profile=profile)
        return out.getvalue()

    icc = srgb_icc()
    original = proof(icc)
    later = proof(icc[:24] + bytes.fromhex("07ef00010001000a00030008") + icc[36:])
    assert original != later and comparison_stamp(original) == comparison_stamp(later)
    assert comparison_stamp(proof(icc[:112] + b"test" + icc[116:])) != comparison_stamp(
        original
    )
    assert comparison_stamp(proof(icc[:-1])) != comparison_stamp(original)
    image.paste((178, 138, 90), (60, 0, 120, 80))
    assert comparison_stamp(proof(icc)) != comparison_stamp(original)
