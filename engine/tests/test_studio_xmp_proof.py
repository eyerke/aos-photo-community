import json
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
import test_studio_color_proof as fixtures
from PIL import Image

from aos_engine import studio_camera_raw as adobe
from aos_engine import studio_xmp_proof as proof

AUTH = fixtures.AUTH
camera = fixtures.camera
gallery = fixtures.gallery
neutral_spots = fixtures.neutral_spots


@pytest.fixture
def proof_request(camera, gallery, monkeypatch):
    req, _ = camera
    calls = []
    y, x = np.mgrid[:220, :320]
    values = np.uint8(130 + 27 * np.cos(y / 9 + x / 21) + 45 * np.sin(x / 28))
    im = Image.fromarray(np.dstack([values] * 3))
    payload = BytesIO()
    im.save(payload, "PNG")
    monkeypatch.setattr(
        gallery, "adjustment_proof", lambda *_a, **_kw: payload.getvalue()
    )
    monkeypatch.setattr(
        proof.studio_face_light,
        "regions",
        lambda _: [{"left": 0.1, "top": 0.12, "right": 0.6, "bottom": 0.65}],
    )

    def single(raw, stamp, text):
        calls.append(text)
        return im.point(lambda v: v - 17)

    monkeypatch.setattr(adobe, "render_one", single)
    source = req("openXmp").json()
    args = {"version": source["version"], "plan": source["plan"], "confirm": True}
    return req, args, calls


def test_packet_and_images_are_read_only(proof_request, gallery):
    req, args, calls = proof_request
    state = gallery.prediction("0")
    path = Path(gallery.get_frame("0")["path"])
    pixels = path.read_bytes()
    actual = req("compareXmp", **args)
    assert actual.status_code == 200 and actual.headers["cache-control"] == "no-store"
    result = actual.json()
    assert set(result) == {"adobe", "areas", "light", "lightKey"}
    assert result["light"]["shift"] == -17
    assert result["light"]["faces"] == [-17]
    assert result["areas"][0]["before"] - result["areas"][0]["after"] == 17
    assert calls == [
        gallery.write_xmp("a", delivery_frame=gallery.get_frame("0"))["text"]
    ]
    assert gallery.prediction("0") == state and path.read_bytes() == pixels
    assert not list(gallery.root.rglob("*.xmp"))


@pytest.mark.parametrize(
    "changes",
    [
        {"confirm": 1},
        {"confirm": False},
        {"version": "1"},
        {"plan": None},
        {"review": None},
        {"review": "unbound"},
        {"path": "/tmp"},
        {"frame": "4"},
        {"frame": "1"},
        {"packet": "unsafe"},
        {"frame": "missing"},
    ],
)
def test_refuse_unconfirmed_or_stale(proof_request, changes):
    req, args, calls = proof_request
    assert req("compareXmp", **(args | changes)).status_code == 409
    assert not calls


@pytest.mark.parametrize("change", ["plan", "frame", "file", "sidecar"])
def test_no_stale_readings_after_render(proof_request, gallery, monkeypatch, change):
    req, args, _ = proof_request
    render = adobe.render_one

    def interrupt(raw, stamp, packet):
        if change == "plan":
            monkeypatch.setattr(
                gallery, "write_xmp", lambda *_a, **_kw: {"text": "different"}
            )
        if change == "file":
            raw.rename(raw.with_suffix(".offline"))
        if change == "frame":
            gallery.db.execute("UPDATE frames SET pick=-1 WHERE id='0'")
        if change == "sidecar":
            raw.with_suffix(".xmp").write_text("User edits")
        return render(raw, stamp, packet)

    monkeypatch.setattr(adobe, "render_one", interrupt)
    assert req("compareXmp", **args).status_code == 409


def test_no_measurements_for_nonmatching_frame_or_unavailable_detector(
    proof_request, monkeypatch
):
    req, args, _ = proof_request
    render = adobe.render_one
    monkeypatch.setattr(adobe, "render_one", lambda *a: render(*a).rotate(180))
    result = req("compareXmp", **args).json()
    assert result["adobe"] and "light" not in result and not result["areas"]
    monkeypatch.setattr(adobe, "render_one", render)
    monkeypatch.setattr(proof.studio_face_light, "regions", lambda im: None)
    result = req("compareXmp", **args).json()
    assert result["light"]["detected"] is None and not result["areas"]


def test_proof_includes_already_reviewed_delivery_choice(camera, gallery, monkeypatch):
    req, calls = camera
    args = {"confirm": True, "version": req().json()["version"]}
    ticket = req("compareColor", **args).json()["ticket"]
    assert req("useCameraColor", **args, ticket=ticket).status_code == 200
    actual = []
    monkeypatch.setattr(
        adobe, "render_one", lambda _f, _s, p: actual.append(p) or fixtures.sample()
    )
    source = req("openXmp").json()
    assert (
        req(
            "compareXmp", version=source["version"], plan=source["plan"], confirm=True
        ).status_code
        == 200
    )
    assert actual == [calls[0][1]]
    assert not list(gallery.root.rglob("*.xmp"))


def test_mcp_permission_lifecycle(proof_request, client, data_root, monkeypatch):
    req, args, calls = proof_request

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

        def tool(name, **params):
            return client.post(
                "/studio-agent",
                headers={"X-Studio-Session": token},
                json={"name": name, "arguments": params},
            )

        photo = tool("list_photos", selection="edited", offset=0, limit=1).json()[
            "photos"
        ][0]["photo"]
        return tool, photo

    op = "propose_lightroom_proof"
    for allowed in (False, True):
        tool, handle = connect(allowed)
        version = args["version"]
        if not allowed:
            assert tool(op, photo=handle, version=version).status_code == 403
            continue
        assert tool(op, photo=handle, version=version, confirm=True).status_code == 400
        assert tool(op, photo=handle, version="a" * 64).status_code == 409
        assert tool(op, photo=handle, version=version).json() == {
            "applied": False,
            "queued": True,
        }
    assert not calls
    item = client.get("/studio/agents", headers=AUTH).json()["pending"][0]
    assert item["mode"] == "lightroomProof"
    client.post(
        "/studio/agents",
        headers=AUTH,
        json={
            "action": "review",
            "id": item["id"],
            "shoot": "a",
        },
    ).raise_for_status()
    assert not calls

    def read():
        return tool("white_balance_source", photo=handle).json().get("plannedXmp")

    req("compareXmp", **args).raise_for_status()
    assert read() is None
    req("compareXmp", **args, review=item["id"]).raise_for_status()
    result = read()
    assert result["faces"] == [-17] and result["aligned"]
    assert result["ranges"]["midtones"]["shift"] == -17
    assert result["ranges"]["midtones"]["colorGap"] < 0.2
    assert 0 < result["ranges"]["midtones"]["colorPercent"] <= 100
    assert result["ranges"]["highlights"]["gap"] == 17
    assert not set(result).intersection(
        {"plan", "areas", "version", "adobe", "image", "target"}
    )
    now = proof.time.monotonic()
    monkeypatch.setattr(proof.time, "monotonic", lambda: now + 601)
    assert read() is None


@pytest.fixture
def matching(proof_request, monkeypatch):
    req, args, _ = proof_request
    original = adobe.render_one
    pairs = []

    def adjust(raw, stamp, text, changed):
        before = original(raw, stamp, text)
        pairs.append(changed)
        return before, before.point(lambda v: v + 13)

    monkeypatch.setattr(adobe, "render", adjust)
    initial = req("compareXmp", **args).json()
    assert "ticket" not in initial and initial["light"]["gap"] == 17
    return (
        req,
        initial["lightKey"],
        {"confirm": True, "version": args["version"]},
        pairs,
    )


def test_closer_light_is_optional_exact_and_reversible(matching, gallery):
    req, key, args, pairs = matching

    def plan():
        return gallery.write_xmp("a", delivery_frame=gallery.get_frame("0"))["text"]

    baseline = plan()
    current = gallery.prediction("0")
    assert req("matchXmpLight", key=key, **args, gain=2).status_code == 409
    assert req("matchXmpLight", key=key, **(args | {"confirm": 1})).status_code == 409
    assert req("matchXmpLight", key=key, frame="1", **args).status_code == 409
    assert req("matchXmpLight", key="stale", **args).status_code == 409
    assert not pairs
    trial = req("matchXmpLight", key=key, **args).json()
    assert trial["light"]["gap"] == 4 and trial["light"]["faces"] == [-4]
    assert trial["areas"][0]["after"] == trial["areas"][0]["before"] - 4
    assert trial["ticket"] != key and len(pairs) == 1
    assert req("matchXmpLight", key=key, **args).status_code == 409
    assert plan() == baseline and gallery.prediction("0") == current
    ticket = trial["ticket"]
    assert req("useBalancedLight", ticket=key, **args).status_code == 409
    assert (
        req("useBalancedLight", ticket=ticket, **args).json()["lightroomColor"]
        == "balanced"
    )
    assert req("useBalancedLight", ticket=ticket, **args).status_code == 409
    assert plan() == pairs[0]
    assert (
        req("resetColor", confirm=True, version=req().json()["version"]).status_code
        == 200
    )
    assert plan() == baseline and not list(gallery.root.rglob("*.xmp"))


@pytest.mark.parametrize(
    "case", ["superseded", "moved", "conflict", "unchanged", "unmeasured", "worse face"]
)
def test_guarded_match_blocks_stale_or_unsafe_proposals(
    matching, gallery, monkeypatch, case
):
    req, key, args, pairs = matching
    if case == "superseded":
        req().raise_for_status()
    if case == "conflict":
        (gallery.root / "0.xmp").write_text("Edited elsewhere")
    if case == "moved":
        (gallery.root / "0.jpg").rename(gallery.root / "missing.jpg")
    if case == "unchanged":

        def no_change(raw, stamp, text, _changed):
            image = adobe.render_one(raw, stamp, text)
            return image, image

        monkeypatch.setattr(adobe, "render", no_change)
    if case == "unmeasured":
        monkeypatch.setattr(proof, "_report", lambda *_: {})
    if case == "worse face":
        actual = proof._report

        def changed(*a):
            report = actual(*a)
            report["light"]["faces"][0] = -18
            return report

        monkeypatch.setattr(proof, "_report", changed)
    res = req("matchXmpLight", key=key, **args)
    if case in ("superseded", "moved", "conflict"):
        assert res.status_code == 409 and not pairs
    else:
        assert res.json()["unavailable"] and "ticket" not in res.json()
    assert not gallery.prediction("0").get("local")
    assert req("useBalancedLight", ticket=key, **args).status_code == 409


def test_repeated_face_count_cannot_hide_different_regions(matching, monkeypatch):
    req, key, args, _ = matching
    actual = proof._report

    def shifted(*a):
        report = actual(*a)
        assert len(report["_regions"]) == 1
        report["_regions"][0]["left"] += 0.02
        return report

    monkeypatch.setattr(proof, "_report", shifted)
    result = req("matchXmpLight", key=key, **args).json()
    assert result["unavailable"] and "ticket" not in result
    assert "_regions" not in result


def test_stale_during_final_measurement_invalidates_ticket(
    matching, gallery, monkeypatch
):
    req, key, args, _ = matching
    actual = proof._report

    def changed(*a):
        report = actual(*a)
        (gallery.root / "0.XMP").write_text("Another editor")
        return report

    monkeypatch.setattr(proof, "_report", changed)
    assert req("matchXmpLight", key=key, **args).status_code == 409
    assert (gallery.root / "0.XMP").read_text() == "Another editor"
    assert not gallery.prediction("0").get("local")


@pytest.mark.parametrize("case", ["missing", "worse", "changed coverage"])
def test_better_frame_cannot_hide_damaged_tone_range(matching, monkeypatch, case):
    req, key, args, _ = matching
    actual = proof._report

    def changed(*a):
        report = actual(*a)
        ranges = report["light"]["ranges"]
        if case == "missing":
            del ranges["highlights"]
        elif case == "worse":
            ranges["highlights"]["gap"] = 19
        else:
            ranges["highlights"]["percent"] += 1
        return report

    monkeypatch.setattr(proof, "_report", changed)
    result = req("matchXmpLight", key=key, **args).json()
    assert result["unavailable"] and "ticket" not in result


def test_ranges_follow_reference_across_boundaries_and_opposing_changes():
    values = np.repeat(np.array([[63, 64, 191, 192]], np.float32), 100, axis=0)
    delta = np.tile([20, 14, -14, -12], (100, 1))
    assert proof.light._tone_ranges(values, delta) == {
        "shadows": {"percent": 25, "shift": 20, "gap": 20},
        "midtones": {"percent": 50, "shift": 0, "gap": 14},
        "highlights": {"percent": 25, "shift": -12, "gap": 12},
    }


@pytest.mark.parametrize("count,total", [(63, 1000), (99, 10000)])
def test_sparse_ranges_are_unknown_not_zero(count, total):
    values = np.zeros(total)
    values[:count] = 240
    assert set(proof.light._tone_ranges(values, values)) == {"shadows"}


def test_brightness_guard_uses_fixed_color_support_across_all_views():
    target = np.full((100, 100), 100)
    target[:10] = 55
    planes = [np.zeros((100, 100, 3), np.float32) for _ in range(3)]
    for p in planes:
        p[..., 0] = 50
    planes[1][..., 1] = 4
    planes[2][:10, :, 1] = 8
    planes[2][:3, :, 0] = 99
    planes[1][3:4, :, 0] = 1
    assert list(proof.light._range_chroma(target, planes)) == [
        ("shadows", 6, [4, 8]),
        ("midtones", 90, [4, 0]),
    ]
    with pytest.raises(adobe.NoMatch, match="color"):
        proof.light._protect_range_color(target, planes)
    planes[2][:10, :, 1] = 5
    proof.light._protect_range_color(target, planes)
    planes[2][:80, :, 0] = 99
    assert not list(proof.light._range_chroma(target, planes))


def test_planned_match_requires_range_color_check(matching, monkeypatch):
    req, key, args, _ = matching
    calls = []

    def hold(target, planes):
        calls.append(len(planes))
        raise adobe.NoMatch("Color risk")

    monkeypatch.setattr(proof.light, "_protect_range_color", hold)
    result = req("matchXmpLight", key=key, **args).json()
    assert calls and set(calls) == {3}
    assert result["unavailable"] and "ticket" not in result


def test_relative_cast_stays_in_its_own_range(monkeypatch):
    # The same neutral reference has cooler shadows and warmer highlights in
    # the other render. Neither direction should become a whole-photo claim.
    monkeypatch.setattr(proof.studio_face_light, "regions", lambda im: [])
    y, x = np.mgrid[:256, :384]
    gray = (np.choose(x // 128, [51, 130, 205]) + 6 * np.sin(y / 9)).astype(np.uint8)
    base = np.repeat(gray[..., None], 3, axis=2)
    changed = base.copy()
    changed[:, :128, 2] += 32
    changed[:, :128, 1] += 12
    changed[:, 256:, 2] -= 32
    values = proof._report(Image.fromarray(base), Image.fromarray(changed))["light"]
    assert "relativeCast" not in values
    assert values["ranges"]["shadows"]["relativeCast"] == "blue"
    assert values["ranges"]["highlights"]["relativeCast"] == "yellow"
    assert "relativeCast" not in values["ranges"]["midtones"]


def test_mixed_colors_do_not_get_one_label(monkeypatch):
    monkeypatch.setattr(proof.studio_face_light, "regions", lambda im: [])
    y, x = np.mgrid[:256, :384]
    gray = (130 + 26 * np.sin(x / 19) + 12 * np.cos(y / 11)).astype(np.uint8)
    base = np.repeat(gray[..., None], 3, axis=2)
    changed = base.copy()
    changed[:128, :, 2] += 35
    changed[128:, :, 2] -= 35
    data = proof._report(Image.fromarray(base), Image.fromarray(changed))["light"][
        "ranges"
    ]["midtones"]
    assert data["colorGap"] > 8 and "relativeCast" not in data


def test_structural_reading_has_no_offer_even_with_measurable_gap(
    proof_request, monkeypatch
):
    req, args, _ = proof_request
    monkeypatch.setattr(proof.color, "registration", lambda planes: "structure")
    result = req("compareXmp", **args).json()
    assert result["light"]["measurementOnly"]
    assert result["light"]["gap"] == 17 and result["areas"]
    assert "lightKey" not in result


def test_structural_trial_cannot_unlock_ticket(matching, monkeypatch):
    req, key, args, _ = matching
    monkeypatch.setattr(proof.color, "registration", lambda planes: "structure")
    result = req("matchXmpLight", key=key, **args).json()
    assert result["unavailable"] and "ticket" not in result
    assert req("useBalancedLight", ticket=key, **args).status_code == 409


def _tone_pair():
    gray = proof.color.cv2.resize(
        np.random.default_rng(701).uniform(0.01, 0.99, (20, 40)), (384, 256)
    )
    return [
        np.repeat((v * 100).astype(np.float32)[..., None], 3, axis=2)
        for v in (gray, gray**4)
    ]


def test_rank_check_is_only_supplemental_and_never_changes_pixels():
    a, b = _tone_pair()
    copies = [p.copy() for p in (a, b)]
    assert not proof.color._registered([a, b])
    assert proof.color.registration([a, a]) == "direct"
    assert proof.color.registration([a, b, a]) == "structure"
    assert proof.color.registration([b, a]) == "structure"
    assert all(np.array_equal(p, original) for p, original in zip((a, b), copies))


@pytest.mark.parametrize(
    "mode", ["shift", "rotate", "zoom", "flip", "crop", "flat", "one_corner", "damaged"]
)
def test_structure_never_rescues_bad_geometry_or_missing_support(mode):
    a, b = _tone_pair()
    cv = proof.color.cv2
    if mode == "shift":
        b = np.roll(b, 5, axis=1)
    elif mode in ("rotate", "zoom"):
        transform = cv.getRotationMatrix2D(
            (192, 128), 2 if mode == "rotate" else 0, 1.04 if mode == "zoom" else 1
        )
        b = cv.warpAffine(b, transform, (384, 256))
    elif mode == "flip":
        b = b[::-1].copy()
    elif mode == "crop":
        b = b[:200]
    elif mode == "flat":
        b[:] = 20
    elif mode == "one_corner":
        for view in (a, b):
            view[75:] = 0
            view[:, 115:] = 0
    elif mode == "damaged":
        b[20, 40, 0] = np.nan
    assert proof.color.registration([a, a, b]) is None


def test_structural_check_requires_agreement_in_both_directions(monkeypatch):
    a, b = _tone_pair()
    attempts = iter([True, False])
    monkeypatch.setattr(proof.color, "_tracks_agree", lambda *_: next(attempts))
    assert proof.color.registration([a, b]) is None


def test_current_xmp_uses_displayed_preview_and_rejects_replacement(proof_request, tmp_path, monkeypatch):
    request, native, calls = proof_request
    settled = tmp_path / "display.jpg"
    Image.new("RGB", (320, 220), "#cc8844").save(settled)
    monkeypatch.setattr(proof.adobe_develop, "preview", lambda *a, **kw: str(settled))
    source = request("openXmp").json()
    assert source["plan"] != native["plan"]
    args = dict(native, plan=source["plan"], version=source["version"])
    Image.new("RGB", (320, 220), "#996644").save(settled)
    assert request("compareXmp", **args).status_code == 409
    assert calls == []
    refreshed = request("openXmp").json()
    args.update(plan=refreshed["plan"], version=refreshed["version"])
    observed = []
    monkeypatch.setattr(proof, "_report", lambda current, rendered: observed.append(current.getpixel((0, 0))) or {})
    assert request("compareXmp", **args).status_code == 200
    with Image.open(settled) as image:
        assert observed == [image.getpixel((0, 0))]
