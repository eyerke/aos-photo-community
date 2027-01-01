"""Measured, review-only light adjustments on the Lightroom copy."""

import json
from xml.etree import ElementTree as ET

import numpy as np
import pytest
import test_studio_color_proof as fixtures
import test_studio_color_set as samples
from aos_engine import studio_camera_raw as adobe
from aos_engine import studio_color_proof as color
from aos_engine import studio_transfer_light as light
from aos_engine import xmp
from aos_photo import studio_actions
from PIL import Image

AUTH = fixtures.AUTH
gallery = fixtures.gallery
neutral_spots = fixtures.neutral_spots
camera = fixtures.camera
sheet = samples.sheet


def darker(n=19):
    return fixtures.sample().point(lambda v: max(0, v - n))


@pytest.fixture
def renders(camera, monkeypatch):
    calls = []

    def simulate(raw, stamp, first, second):
        calls.append((first, second))
        return darker(), darker(3 if xmp.parse_tone_curves(second) else 19)

    monkeypatch.setattr(adobe, "render", simulate)
    return calls


def reviewed(req):
    args = {"confirm": True, "version": req().json()["version"]}
    r = req("compareColor", **args).json()
    assert "ticket" not in r and r["currentLight"]["shift"] == -19
    return args, r["currentLightKey"]


def test_exact_scope_repeat_staging_tamper_and_reset(gallery, camera, renders, client):
    req = camera[0]
    initial = gallery._preview_token("0")
    args, key = reviewed(req)
    for extra in (
        {"key": "x"},
        {"key": key, "curve": [0, 1]},
        {"key": key, "frame": "1"},
    ):
        assert req("matchLight", **args, **extra).status_code == 409
    assert req("matchLight", key=key, version=args["version"]).status_code == 409
    assert len(renders) == 1
    r = req("matchLight", key=key, **args).json()
    assert r["before"]["gap"] == 19 and r["after"]["gap"] == 3 and r["ticket"]
    assert len(renders) == 3
    assert req("matchLight", key=key, **args).status_code == 409
    assert req("useBalancedLight", ticket=key, **args).status_code == 409
    for action in ("useCameraColor", "useRefinedColor"):
        assert req(action, ticket=r["ticket"], **args).status_code == 409
    assert not list(gallery.root.rglob("*.xmp"))
    assert not gallery.prediction("0").get("local")
    receipt = req("useBalancedLight", ticket=r["ticket"], **args).json()
    assert receipt["lightroomColor"] == "balanced" and receipt["frames"] == ["0"]
    assert req("useBalancedLight", ticket=r["ticket"], **args).status_code == 409
    assert gallery._preview_token("0") == initial
    assert (
        studio_actions.readiness(gallery, "a", "shoot")["lightroomColor"]["balanced"]
        == 1
    )
    pred = gallery.prediction("0")
    assert color.saved("0", pred) == "balanced" and color.saved("1", pred) == "inactive"
    pred["local"][color.KEY]["transfer"]["curve"][3] += 1
    assert color.saved("0", pred) == "inactive"
    p = gallery.prediction("0")
    p["sliders"][0]["override"] = 1.0
    assert color.saved("0", p) == "inactive"

    def stage():
        assert (
            gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)[
                "files_updated"
            ]
            == 1
        )
        return (gallery.root / "sidecars/a/0.xmp").read_text()

    assert stage() == stage() == renders[-1][1]
    assert not (gallery.root / "0.xmp").exists()
    assert req().json()["lightroomColor"] == "balanced"
    req("resetColor", confirm=True, version=req().json()["version"]).raise_for_status()
    assert stage() == renders[0][0]


def test_replaced_source_after_approval_excluded_from_finish_and_staging(
    gallery, camera, renders
):
    req = camera[0]
    args, key = reviewed(req)
    ticket = req("matchLight", key=key, **args).json()["ticket"]
    req("useBalancedLight", ticket=ticket, **args).raise_for_status()
    before = studio_actions.readiness(gallery, "a", "shoot")
    assert before["lightroomColor"]["balanced"] == 1
    # Replace the original with a same-size copy at the exact same path.
    raw = gallery.root / "0.jpg"
    replacement = raw.with_suffix(".copy")
    replacement.write_bytes(raw.read_bytes())
    replacement.replace(raw)
    after = studio_actions.readiness(gallery, "a", "shoot")
    assert after["eligible"] == before["eligible"] - 1
    assert after["protected"] == before["protected"] + 1
    for beside in (True, False):
        result = gallery.write_xmp(
            "a", beside=beside, frame_ids={"0"}, preserve_recipe=True
        )
        assert result["files_updated"] == 0
        assert "original changed" in result["failures"][0]["error"]
    assert not list(gallery.root.rglob("*.xmp"))


@pytest.mark.parametrize(
    "hazard", ["changed", "sidecar", "interrupt", "weak", "clip", "face", "locked"]
)
def test_hold_unsafe_no_writes(hazard, gallery, renders, camera, monkeypatch):
    req = camera[0]
    if hazard == "face":
        monkeypatch.setattr(
            fixtures.studio_face_light,
            "regions",
            lambda image: [{"top": 0.2, "bottom": 0.5, "left": 0.3, "right": 0.6}],
        )
    if hazard == "locked":
        rows = gallery.prediction("0")["sliders"]
        rows[0]["locked"] = True
        gallery.db.execute(
            "UPDATE predictions SET sliders_json=? WHERE frame_id='0'",
            (json.dumps(rows),),
        )
        result = req(
            "compareColor", version=req().json()["version"], confirm=True
        ).json()
        assert not result.get("currentLightKey")
        return
    args, key = reviewed(req)
    real = adobe.render

    def trial(*args):
        first, second = real(*args)
        if hazard == "sidecar":
            (gallery.root / "0.xmp").write_text("protect")
        if hazard == "interrupt":
            raise ValueError("Interrupted")
        if hazard == "changed":
            return darker(12), darker(12)
        if len(renders) > 2:
            if hazard == "weak":
                second = darker(18)
            if hazard == "clip":
                second.paste((255, 240, 240), (0, 0, 70, 50))
            if hazard == "face":
                second.paste((205, 205, 205), (90, 44, 180, 110))
        return first, second

    monkeypatch.setattr(adobe, "render", trial)
    r = req("matchLight", key=key, **args)
    assert "ticket" not in r.json()
    if hazard in ("changed", "sidecar", "interrupt"):
        assert r.status_code == 409
    else:
        assert r.json()["unavailable"]
    assert not gallery.prediction("0").get("local")
    if hazard == "sidecar":
        assert (gallery.root / "0.xmp").read_text() == "protect"


def test_sampling_light_choice_and_undo(sheet, renders, gallery, client):
    key = sheet("plan", scope="shoot", size=6).json()["key"]
    args = {"confirm": True, "key": key}
    rows = [sheet("compare", **args, frame=fid).json() for fid in ("0", "1")]
    assert (
        sheet(
            "matchLight", frame="1", **args, lightKey=rows[0]["currentLightKey"]
        ).status_code
        == 409
    )
    out = sheet(
        "matchLight", frame="0", **args, lightKey=rows[0]["currentLightKey"]
    ).json()
    assert not gallery.prediction("0").get("local")
    assert sheet("save", choices={"1": out["ticket"]}, **args).status_code == 409
    receipt = sheet("save", choices={"0": out["ticket"]}, **args).json()
    assert receipt["count"] == 1 and receipt["frames"] == ["0"]
    assert color.saved("0", gallery.prediction("0")) == "balanced"
    assert not gallery.prediction("1").get("local")
    client.post(
        "/studio/a/adjust",
        headers=AUTH,
        json={"action": "undo", "confirm": True, "token": receipt["token"]},
    ).raise_for_status()
    assert not gallery.prediction("0").get("local")


def test_cool_hue_requires_support_and_agreement():
    def mix(a, b):
        lab = [color._lab(Image.fromarray(x.astype(np.uint8))) for x in [a, b]]
        return light._mix((a, b), lab)

    a = np.full((100, 100, 3), [10, 25, 135], np.float32)
    assert not mix(a, np.full_like(a, [50, 87, 115]))  # ambiguous aqua/blue boundary
    b = np.full_like(a, [50, 74, 115])
    assert mix(a, b)[1][0] == "Blue"
    assert not mix(a, a)
    b[:98] = a[:98]
    assert not mix(a, b)
    assert not mix(np.full_like(a, [240, 100, 90]), np.full_like(b, [220, 120, 80]))


def test_existing_edits_block_curve_or_hue_and_digest_drift(gallery, camera):
    base = gallery.write_xmp("a", delivery_frame=gallery.get_frame("0"))["text"]
    data = {
        "wb": "current",
        "base": light._signature(base),
        "source": "f" * 64,
        "curve": [0, 1, 3, 8, 10, 8, 5, 1, 0],
        "mix": ["Blue", 12, 20],
    }
    assert light._valid(data)
    assert not light._valid(dict(data, mix=["Red", 1, 2]))
    assert not light._valid(dict(data, curve=[0, 0, 0, 18, -17, 0, 0, 0, 0]))
    root = ET.fromstring(base)
    desc = xmp._description(root)
    xmp._set_attr(desc, "crs", "HueAdjustmentBlue", "+5")
    changed = xmp._serialize(root)
    with pytest.raises(ValueError):
        light.packet(changed, data)
    with pytest.raises(ValueError):
        light.packet(changed, dict(data, base=light._signature(changed)))
    xmp._set_curve(desc, "ToneCurvePV2012", ["0, 0", "60, 70", "255, 255"])
    assert not light.open_packet(xmp._serialize(root))


def test_clipping_response_retests_limited_end(camera, renders, monkeypatch):
    req = camera[0]
    args, key = reviewed(req)
    real = adobe.render

    def limited(*args):
        left, right = real(*args)
        if len(renders) == 3:
            right.paste((255, 255, 255), (270, 0, 300, 12))
        return left, right

    monkeypatch.setattr(adobe, "render", limited)
    out = req("matchLight", key=key, **args).json()
    assert "ticket" in out and len(renders) == 4
    assert out["curve"][-2] <= -1 and out["curve"][-3] <= 0
    assert xmp.parse_tone_curves(renders[-1][1])["ToneCurvePV2012"][-2] == "224, 223"


def test_channel_proof_rejects_custom_or_unbound_curve(gallery, camera):
    base = gallery.write_xmp("a", delivery_frame=gallery.get_frame("0"))["text"]
    data = {
        "wb": [4100, 8],
        "base": light._signature(base),
        "source": "f" * 64,
        "curve": [0, 1, 3, 8, 10, 8, 5, 1, 0],
        "mix": None,
        "shadow": "Blue",
    }
    assert light._valid(data)
    for bad in (
        {"shadow": True},
        {"shadow": None},
        {"shadow": "RGB"},
        {"shadow": ["Blue", 6]},
        {"wb": "asShot"},
        {"curve": [0] * 9},
        {"mix": ["Blue", 3, 4]},
        {"override": 3},
    ):
        with pytest.raises(ValueError):
            light.packet(base, dict(data, **bad))
    for name in xmp.TONE_CURVES:
        root = ET.fromstring(base)
        desc = xmp._description(root)
        xmp._set_curve(desc, name, ["0, 0", "60, 70", "255, 255"])
        custom = xmp._serialize(root)
        with pytest.raises(ValueError):
            light.packet(custom, dict(data, base=light._signature(custom)))


@pytest.mark.parametrize("case", ["pass", "drift", "regression", "face", "interrupted"])
def test_recommended_camera_light_rechecks_original_and_exact_scope(
    sheet, gallery, monkeypatch, case
):
    """A neutral, brighter render can still lose the original face or luminance."""
    calls = []
    current = fixtures.sample(10, -10).point(lambda v: v - 2)
    before = darker(24)
    if case == "face":
        monkeypatch.setattr(
            fixtures.studio_face_light,
            "regions",
            lambda im: [{"left": 0.3, "right": 0.6, "top": 0.2, "bottom": 0.7}],
        )

    def render(raw, stamp, left, right):
        calls.append((left, right))
        if len(calls) == 1:
            return current, before
        if len(calls) == 2:
            return (darker(15) if case == "drift" else current), before
        if case == "interrupted" and len(calls) == 3:
            raise ValueError("Photoshop interrupted")
        if not xmp.parse_tone_curves(right):
            return current, before
        after = darker(14 if case == "regression" else 2)
        if case == "face":
            after.paste(before.crop((90, 44, 180, 154)), (90, 44))
        return before, after

    monkeypatch.setattr(adobe, "render", render)
    key = sheet("plan", scope="shoot", size=6).json()["key"]
    args = {"frame": "0", "confirm": True, "key": key}
    original = sheet("compare", **args).json()
    assert original["lightCheck"] == {
        "start": "camera",
        "gap": 24.0,
        "attention": "face" if case == "face" else "brightness",
    }
    opts = {**args, "lightKey": original["cameraLightKey"]}
    for extra in [
        {"recommended": 1},
        {"recommended": False},
        {"recommended": True, "start": "current"},
        {"recommended": True, "frame": "1"},
        {"recommended": True, "confirm": False},
    ]:
        assert sheet("matchLight", **{**opts, **extra}).status_code == 409
    assert len(calls) == 1
    reply = sheet("matchLight", recommended=True, **opts)
    if case == "interrupted":
        assert reply.status_code == 409
        reply = sheet("matchLight", recommended=True, **opts)
    if case == "drift":
        assert reply.status_code == 409 and len(calls) == 2
    elif case in ("regression", "face"):
        assert "ticket" not in reply.json()
        assert "current XMP" in reply.json()["unavailable"]
    else:
        assert reply.json()["ticket"] != original["ticket"]
        assert reply.json()["after"]["gap"] == 2.0
    if case != "drift":
        assert sheet("matchLight", recommended=True, **opts).status_code == 409
    assert not gallery.prediction("0").get("local")
    assert not list(gallery.root.rglob("*.xmp"))


def test_recommendation_tracks_verified_color_and_never_falls_back():
    from aos_engine.studio_color_match import Review

    def reading(gap):
        return {"gap": gap, "shift": -gap, "faces": [-gap]}

    result = {
        "allowLight": True,
        "current": "base",
        "camera": "as-shot",
        "reason": "closer",
        "currentGap": 11,
        "cameraGap": 8,
        "currentLight": reading(12),
        "cameraLight": reading(11),
    }
    proof = Review("v", "s", "base", result)
    assert proof.light_check()["start"] == "camera"
    assert proof.light_check()["attention"] == "difference"
    proof.reading["refined"] = {"available": True, "light": reading(11)}
    assert proof.light_check() is None
    proof.reading["lightOptions"].append("refined")
    assert proof.light_check()["start"] == "refined"
    proof.reading["lightTrials"] = {"refined": {"available": False}}
    assert proof.light_check() is None
    proof.reading.pop("lightTrials")
    proof.expires = 0
    assert proof.light_check() is None
