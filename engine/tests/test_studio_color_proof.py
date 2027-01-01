"""Camera-specific Lightroom color is a reviewed delivery preference, never a profile."""

import json
from io import BytesIO
from xml.etree import ElementTree as ET

import numpy as np
import pytest
import test_studio_assistant as fixtures
from PIL import Image

from aos_engine import studio_camera_raw as adobe
from aos_engine import studio_color_proof as color
from aos_engine import (
    studio_face_light,
    xmp,
)
from aos_photo.transfer import apply_transfer

AUTH = fixtures.AUTH
gallery = fixtures.gallery
neutral_spots = fixtures.neutral_spots


def sample(red=0, blue=0):
    channel = np.tile(np.linspace(65, 180, 300, dtype=np.int16), (220, 1))
    return Image.fromarray(
        np.stack((channel + red, channel, channel + blue), axis=-1)
        .clip(0, 255)
        .astype("uint8")
    )


@pytest.mark.parametrize(
    "case",
    [
        "closer",
        "farther",
        "similar",
        "framing",
        "detail",
        "detector",
        "clipping",
        "face",
        "mixed",
    ],
)
def test_color_metric_declines_unsafe_or_weak_evidence(case):
    native, old, new = sample(), sample(36, -24), sample(5, -3)
    areas = []
    if case == "farther":
        old, new = new, old
    if case == "similar":
        new = old
    if case == "framing":
        new = new.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if case == "detail":
        native, old, new = [
            im.point(lambda v: 0 if v < 160 else v) for im in (native, native, native)
        ]
    if case == "detector":
        areas = None
    if case == "clipping":
        new.paste((255, 180, 180), (230, 0, 300, 25))
    if case == "face":
        areas = [{"left": 0.4, "right": 0.6, "top": 0.3, "bottom": 0.7}]
        new.paste((190, 90, 125), (120, 66, 180, 154))
    if case == "mixed":
        new.paste(sample(-38, 44).crop((0, 0, 100, 220)), (0, 0))
    report = color.measure(native, (old, new), areas)
    assert report["reason"] == case, report
    if case == "clipping":
        assert report["risks"][0]["channel"] == "Red"
        assert report["risks"][0]["end"] == "highlights"


def test_center_trim_needs_registered_content_and_complete_face():
    y, x = np.mgrid[:240, :400]
    tone = (
        119
        + 20 * np.sin(0.07 * y + x / 13)
        + 30 * np.cos(x / 17 - y / 11)
        + 35 * np.exp(-((x - 100) ** 2 + (y - 110) ** 2) / 475)
    ).astype(np.uint8)
    native = Image.fromarray(np.dstack([tone] * 3))

    def pair(start, width):
        crop = np.asarray(native.crop((start, 0, start + width, 240)))
        old = crop.copy()
        old[:, :, 0] += 36
        return Image.fromarray(old), Image.fromarray(crop)

    face = {"left": 0.1, "top": 0.12, "right": 0.3, "bottom": 0.35}
    accepted = color.measure(native, pair(5, 390), [face])
    assert accepted["reason"] == "closer" and accepted["trimmed"]
    for candidate, box in [
        (pair(0, 390), face),
        (pair(10, 380), face),
        (pair(5, 390), dict(face, left=0.002)),
    ]:
        assert color.measure(native, candidate, [box]) == {"reason": "framing"}


def test_leveled_frame_checks_both_views_for_zoom_even_at_equal_aspect():
    rng = np.random.default_rng(177)
    tone = Image.fromarray(rng.integers(55, 182, (12, 18), dtype=np.uint8))
    native = tone.resize((480, 320), Image.Resampling.BICUBIC).convert("RGB")
    zoom = native.crop((12, 8, 468, 312)).resize(native.size)
    assert (
        color.measure(native, (native, native), [], verify_level=True)["reason"]
        == "similar"
    )
    for pair in ((native, zoom), (zoom, native)):
        # A low-resolution similarity test alone would let this through.
        assert color.measure(native, pair, [])["reason"] == "similar"
        assert color.measure(native, pair, [], verify_level=True) == {
            "reason": "framing"
        }


@pytest.fixture
def camera(gallery, neutral_spots, monkeypatch):
    req, _ = neutral_spots
    calls = []

    def render(raw, stamp, before, after):
        calls.append((before, after))
        return sample(36, -24), sample(5, -3)

    def proof(*args, **kwargs):
        stream = BytesIO()
        sample().save(stream, "PNG")
        return stream.getvalue()

    monkeypatch.setattr(adobe, "available", lambda path: True)
    monkeypatch.setattr(adobe, "render", render)
    monkeypatch.setattr(studio_face_light, "regions", lambda im: [])
    monkeypatch.setattr(gallery, "adjustment_proof", proof)
    return req, calls


def test_color_staged_roundtrip_and_reset(gallery, client, camera):
    req, calls = camera
    snap = req().json()
    assert snap["lightroomColor"] == "available" and not calls
    params = {"version": snap["version"], "confirm": True}
    old = gallery.prediction("0")
    preview_key = gallery._preview_token("0")
    assert req("compareColor", version=snap["version"]).status_code == 409
    assert req("compareColor", path="/private", **params).status_code == 409
    assert not calls
    result = req("compareColor", **params)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    assert len(calls) == 1
    ticket = result.json()["ticket"]
    assert not gallery.prediction("0").get("local")
    assert not list(gallery.root.rglob("*.xmp"))
    assert req("useCameraColor", ticket=ticket, frame="1", **params).status_code == 409
    assert (
        req("useCameraColor", ticket=ticket, temperature=4000, **params).status_code
        == 409
    )
    receipt = req("useCameraColor", ticket=ticket, **params).json()
    assert receipt["frames"] == ["0"] and receipt["lightroomColor"] == "asShot"
    assert req("useCameraColor", ticket=ticket, **params).status_code == 409
    current = gallery.prediction("0")
    assert current["sliders_json"] == old["sliders_json"]
    assert gallery._preview_token("0") == preview_key
    assert current["after_path"] == old["after_path"]
    pixels = np.asarray(sample(), dtype=np.float32) / 255
    assert gallery._apply_local(pixels, current) is pixels
    changed = json.loads(json.dumps(current))
    temp = next(r for r in changed["sliders"] if r["name"] == "Temperature")
    temp["override"] = 5300
    assert color.saved("0", changed) == "inactive"
    assert (
        color.saved("0", current) == "asShot"
        and color.saved("1", current) == "inactive"
    )
    assert not list(gallery.root.rglob("*.xmp"))
    assert (
        gallery._local_recipe(current, {"subject": 0.4})[color.KEY]
        == current["local"][color.KEY]
    )

    def stage():
        response = gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)
        assert response["files_updated"] == 1
        return (gallery.root / "sidecars/a/0.xmp").read_text()

    packet = stage()
    assert packet == calls[0][1]

    def attrs(text):
        return xmp._description(ET.fromstring(text)).attrib

    wb = {xmp._q("crs", k) for k in ("WhiteBalance", "Temperature", "Tint")}
    assert attrs(packet)[xmp._q("crs", "WhiteBalance")] == "As Shot"
    assert len(wb.intersection(attrs(packet))) == 1
    assert {k: v for k, v in attrs(packet).items() if k not in wb} == {
        k: v for k, v in attrs(calls[0][0]).items() if k not in wb
    }

    def undo(token):
        response = client.post(
            "/studio/a/adjust",
            headers=AUTH,
            json={"action": "undo", "token": token, "confirm": True},
        )
        assert response.json()["count"] == 1

    ready = req().json()
    assert ready["lightroomColor"] == "asShot"
    reset = req("resetColor", version=ready["version"], confirm=True).json()
    assert reset["lightroomColor"] == "custom"
    assert attrs(stage())[xmp._q("crs", "WhiteBalance")] == "Custom"
    undo(reset["token"])
    assert attrs(stage())[xmp._q("crs", "WhiteBalance")] == "As Shot"
    undo(receipt["token"])
    assert not gallery.prediction("0").get("local")
    assert attrs(stage())[xmp._q("crs", "WhiteBalance")] == "Custom"
    assert not (gallery.root / "0.xmp").exists()


def test_sync_cannot_copy_color_or_clear_other_masks(gallery, camera):
    req, _ = camera
    options = {"version": req().json()["version"], "confirm": True}
    req(
        "useCameraColor",
        ticket=req("compareColor", **options).json()["ticket"],
        **options,
    ).raise_for_status()
    choice = gallery.prediction("0")["local"][color.KEY]
    masks = {"skin": 0.23, "enabled": True}
    gallery.db.execute(
        "UPDATE predictions SET local_json=? WHERE frame_id='1'", (json.dumps(masks),)
    )

    def paste(source, dest):
        return apply_transfer(
            gallery, "a", source, [dest], {"local_masks": True}, [], None
        )["applied"]

    assert paste("0", "1") == []
    assert gallery.prediction("1")["local"] == masks
    assert paste("1", "0") == ["0"]
    assert gallery.prediction("0")["local"] == {**masks, color.KEY: choice}


@pytest.mark.parametrize(
    "case",
    ["unhelpful", "locked", "changed", "sidecar", "reopen", "expired", "interrupted"],
)
def test_color_proof_guardrails(gallery, camera, case, monkeypatch):
    req, _calls = camera
    if case == "locked":
        rows = gallery.prediction("0")["sliders"]
        rows[1]["locked"] = True
        gallery.db.execute(
            "UPDATE predictions SET sliders_json=? WHERE frame_id='0'",
            (json.dumps(rows),),
        )
    if case == "unhelpful":
        monkeypatch.setattr(adobe, "render", lambda *a: (sample(), sample(40, -17)))
    if case == "changed":

        def raced(*args):
            gallery.db.execute("UPDATE frames SET rating=3 WHERE id='0'")
            return sample(40), sample()

        monkeypatch.setattr(adobe, "render", raced)
    if case == "interrupted":

        def interrupted(*args):
            raise ValueError("Interrupted")

        monkeypatch.setattr(adobe, "render", interrupted)
    params = {"version": req().json()["version"], "confirm": True}
    result = req("compareColor", **params)
    if case == "unhelpful":
        assert result.json()["reason"] == "farther" and "ticket" not in result.json()
    elif case in ("locked", "changed", "interrupted"):
        assert result.status_code == 409
    else:
        ticket = result.json()["ticket"]
        if case == "sidecar":
            (gallery.root / "0.xmp").write_text("protected")
        if case == "reopen":
            req()
        if case == "expired":
            now = color.time.monotonic()
            monkeypatch.setattr(color.time, "monotonic", lambda: now + 601)
        assert req("useCameraColor", ticket=ticket, **params).status_code == 409
        if case == "sidecar":
            assert (gallery.root / "0.xmp").read_text() == "protected"
    assert not gallery.prediction("0").get("local")


def test_mcp_requests_exact_color_review_without_photoshop(camera, client, data_root):
    req, calls = camera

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
        token = json.loads((data_root / "Studio session.json").read_text())["ticket"]

        def tool(name, **args):
            return client.post(
                "/studio-agent",
                headers={"X-Studio-Session": token},
                json={"name": name, "arguments": args},
            )

        handle = tool("list_photos", selection="edited", offset=0, limit=1).json()[
            "photos"
        ][0]["photo"]
        return tool, handle

    op = "propose_lightroom_color"
    tool, photo = connect(False)
    version = req().json()["version"]
    assert tool(op, photo=photo, version=version).status_code == 403
    tool, photo = connect(True)
    src = tool("white_balance_source", photo=photo).json()
    assert src["lightroomColor"] == "available"
    assert tool(op, photo=photo, version=version, confirm=True).status_code == 400
    assert tool(op, photo=photo, version="f" * 64).status_code == 409
    assert tool(op, photo=photo, version=version).json() == {
        "queued": True,
        "applied": False,
    }
    pending = client.get("/studio/agents", headers=AUTH).json()["pending"]
    assert (
        len(pending) == 1
        and pending[0]["mode"] == "lightroomColor"
        and pending[0]["target"] == "0"
    )
    assert pending[0]["balanceVersion"] == version
    assert not calls
    review = pending[0]["id"]
    proposal = client.post(
        "/studio/agents",
        headers=AUTH,
        json={"action": "review", "shoot": "a", "id": review},
    ).json()
    assert proposal["id"] == review

    def read():
        return (
            tool("white_balance_source", photo=photo).json().get("lightroomComparison")
        )

    options = {"confirm": True, "version": version}
    assert read() is None
    req("compareColor", **options).raise_for_status()
    assert read() is None
    req("compareColor", review="f" * 20, **options).raise_for_status()
    assert read() is None
    proof = req("compareColor", review=review, **options).json()
    reading = read()
    assert reading["reason"] == "closer" and reading["cameraGap"] == proof["cameraGap"]
    assert not {"ticket", "current", "camera", "version", "frame", "path"}.intersection(
        reading
    )
    assert len(calls) == 3
    other, handle = connect(True)
    assert (
        "lightroomComparison" not in other("white_balance_source", photo=handle).json()
    )
    req("useCameraColor", ticket=proof["ticket"], **options).raise_for_status()
    assert other("inspect_photo", photo=handle).json()["lightroomColor"] == "asShot"


def test_color_readiness_only_counts_eligible_and_reports_changed_choices(
    camera, gallery, client, data_root
):
    req, _ = camera
    options = {"confirm": True, "version": req().json()["version"]}
    proof = req("compareColor", **options).json()
    req("useCameraColor", ticket=proof["ticket"], **options).raise_for_status()

    def read():
        return client.get(
            "/studio/a/lightroom-readiness", headers=AUTH, params={"scope": "shoot"}
        ).json()

    assert read()["lightroomColor"] == {"asShot": 1, "inactive": 0}
    assert (
        client.get("/studio/a/inspect/0", headers=AUTH).json()["lightroomColor"]
        == "asShot"
    )
    client.post(
        "/studio/agents",
        headers=AUTH,
        json={"action": "connect", "shoot": "a", "confirm": True},
    ).raise_for_status()
    token = json.loads((data_root / "Studio session.json").read_text())["ticket"]
    restricted = client.post(
        "/studio-agent",
        headers={"X-Studio-Session": token},
        json={"name": "lightroom_readiness", "arguments": {"scope": "shoot"}},
    )
    restricted.raise_for_status()
    assert "lightroomColor" not in restricted.json()
    gallery.db.execute("UPDATE predictions SET intensity=0.73 WHERE frame_id='0'")
    assert read()["lightroomColor"] == {"asShot": 0, "inactive": 1}
    assert (
        client.get("/studio/a/inspect/0", headers=AUTH).json()["lightroomColor"]
        == "inactive"
    )
    (data_root / "0.xmp").write_text("untouched")
    assert "lightroomColor" not in read()
    assert (data_root / "0.xmp").read_text() == "untouched"
