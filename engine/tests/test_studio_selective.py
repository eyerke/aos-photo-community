"""Scoped, reversible looks with held slider families on a disposable catalog."""

import base64
import json
from io import BytesIO

import numpy as np
import pytest
from PIL import Image
from test_studio_assistant import AUTH, gallery  # noqa: F401

from aos_engine import studio_profiles
from aos_engine.studio_edits import LIMITS
from aos_photo import color_grading as grade

LIGHT = ["Exposure2012", "Highlights2012", "Shadows2012", "Contrast2012"]
COLOR = ["Temperature", "Tint", "Vibrance", "Saturation"]
DETAIL = ["Texture", "Clarity2012"]


@pytest.fixture
def look(gallery, client, monkeypatch):  # noqa: F811
    engine = gallery
    monkeypatch.setattr(engine, "adjustment_proof", lambda *a, **kw: b"proof")
    for i in range(5):
        rows = [
            {
                "name": k,
                "band_lo": -200,
                "band_hi": 200,
                "value": 5100 + i if k == "Temperature" else 0,
                "locked": i == 3 and k == "Exposure2012",
            }
            for k in LIMITS
        ]
        engine.db.execute(
            "UPDATE predictions SET sliders_json=? WHERE frame_id=?",
            (json.dumps(rows), str(i)),
        )

    def request(action="preview", status=200, **kw):
        body = {"action": action}
        if action == "preview":
            body.update(frame="0", scope="frame")
        response = client.post("/studio/a/adjust", headers=AUTH, json={**body, **kw})
        assert response.status_code == status, response.text[:140]
        return response.json()

    return engine, request


def test_selective_profile_holds_through_apply_and_exact_undo(look):
    e, post = look
    extra = grade.default_settings()
    extra["grain"]["amount"] = 20
    recipe = {
        "changes": {
            "Exposure2012": 0.34,
            "Texture": -5,
            "Temperature": 320,
            "Vibrance": 8,
        },
        "grade": extra,
    }
    saved = studio_profiles.save(e.root, "Soft", 0, recipe, "fixture")
    both = {
        "control": "profile",
        "profileId": saved["id"],
        "extras": {"Exposure2012": 0.08, "Tint": 1},
    }

    def snapshot():
        return [
            [(s["name"], s["value"]) for s in e.prediction(str(i))["sliders"]]
            for i in range(5)
        ]

    before = snapshot()
    original = post(**both)
    color = post(**both, preserve=LIGHT + DETAIL, scope="shoot")
    assert color["count"] == 4 and color["finishOmitted"]
    assert set(color["proposed"]) == {"Temperature", "Tint", "Vibrance"}
    assert snapshot() == before
    post("apply", 409, token=original["token"], confirm=True)
    post("apply", token=color["token"], confirm=True)
    for i, values in enumerate(snapshot()):
        changed = {k for k, n in values if n != dict(before[i])[k]}
        assert changed == ({"Temperature", "Tint", "Vibrance"} if i != 4 else set())
        assert not grade.sidecar_path(e.root, "a", str(i)).exists()
    post("undo", token=color["token"], confirm=True)
    assert snapshot() == before
    assert studio_profiles.lookup(e.root, saved["id"]) == recipe
    post(
        **both,
        scope="group",
        group=["0", "1"],
        perPhoto={"1": {"Exposure2012": 0.2}},
        preserve=LIGHT,
        status=409,
    )


def test_reference_estimates_and_extras_are_filtered_per_frame(look):
    e, post = look
    steps = np.linspace(28, 191, 420, dtype=np.uint8)
    rgb = np.repeat(np.repeat(steps[None, :, None], 330, axis=0), 3, axis=2)
    for i in range(4):
        Image.fromarray(rgb + i * 2).save(e.root / f"{i}.jpg")
    target = BytesIO()
    Image.fromarray(rgb + np.array([42, 33, 27], dtype=np.uint8)).save(
        target, format="JPEG"
    )
    options = {
        "control": "reference",
        "image": base64.b64encode(target.getvalue()).decode(),
        "extras": {"Texture": -5, "Temperature": 15},
    }
    post(**options, status=409)
    post(**options, preserve=COLOR, status=409)
    mixed = post(**options, preserve=COLOR + DETAIL)
    assert set(mixed["proposed"]) <= set(LIGHT)
    rgb[:, :, 0] += 11
    for i in range(4):
        Image.fromarray(rgb + i * 2).save(e.root / f"{i}.jpg")
    full = post(**options)
    assert "Temperature" in full["proposed"] and "Exposure2012" in full["proposed"]
    filtered = post(**options, preserve=COLOR + DETAIL, scope="shoot")
    assert filtered["count"] == 3 and filtered["skipped"]["protected"] == 1
    assert set(filtered["proposed"]) <= set(LIGHT)
    post("apply", confirm=True, token=filtered["token"])
    for i in range(5):
        for s in e.prediction(str(i))["sliders"]:
            if s["name"] in COLOR + DETAIL:
                assert s["value"] == (5100 + i if s["name"] == "Temperature" else 0)
    post("undo", confirm=True, token=filtered["token"])
    post(**options, preserve=list(LIMITS), status=409)


def test_lock_survives_revision_and_invalid_or_empty_locks_fail(look):
    e, post = look
    changes = {"Temperature": 110, "Exposure2012": 0.12}
    for bad in (
        None,
        True,
        ["Exposure"],
        ["Tint", "Tint"],
        "color",
        [{}],
        ["Temperature", "Exposure2012"],
    ):
        post(status=409, changes=changes, preserve=bad)
    post(status=409, control="grain", delta=5, preserve=COLOR)
    first = post(changes=changes, preserve=COLOR)
    assert first["takes"] == [{"Exposure2012": 0.12}]
    post("revise", 409, frame="0", token=first["token"], changes=changes)
    next_take = post(
        "revise", frame="0", token=first["token"], changes={"Exposure2012": 0.07}
    )
    assert next_take["preserve"] == COLOR
    assert list(next_take["proposed"]) == ["Exposure2012"]
    assert not e.db.query("SELECT * FROM studio_changes")
