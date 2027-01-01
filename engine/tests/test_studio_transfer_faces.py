"""Only a reproduced, measured face alternative can become an Adobe delivery choice."""

import copy
import json
from xml.etree import ElementTree as ET

import numpy as np
import pytest
import test_studio_color_proof as fixtures
import test_studio_color_set as samples
from aos_engine import portrait_brush, studio_face_light, xmp
from aos_engine import studio_camera_raw as adobe
from aos_engine import studio_color_proof as color
from aos_engine import studio_transfer_faces as portrait
from aos_photo import studio_actions
from PIL import Image

gallery = fixtures.gallery
neutral_spots = fixtures.neutral_spots
camera = fixtures.camera
sheet = samples.sheet
LEFT = {"left": 0.2, "right": 0.4, "top": 0.25, "bottom": 0.55}
RIGHT = {"left": 0.63, "right": 0.83, "top": 0.25, "bottom": 0.55}


@pytest.fixture
def group(camera, gallery, monkeypatch):
    gallery.db.execute("UPDATE frames SET orientation=1,width=300,height=220")
    monkeypatch.setattr(studio_face_light, "regions", lambda im: [LEFT, RIGHT])
    seen = []

    def render(raw, stamp, before, after):
        seen.append(after)
        # Left needs light, right needs shade. Apply the packet's actual dabs.
        image = np.asarray(fixtures.sample()).astype(np.int16)
        image[55:121, 60:120] -= 16
        image[55:121, 189:249] += 12
        shifts = portrait_brush.read(after, 1)
        output = image.copy()
        for _, pts, _, v in shifts:
            x = pts[1][0]
            output[55:121, 60:120] += round(50 * v) if x < 0.5 else 0
            output[55:121, 189:249] += round(50 * v) if x > 0.5 else 0
        return Image.fromarray(image.astype("uint8")), Image.fromarray(
            output.astype("uint8")
        )

    monkeypatch.setattr(adobe, "render", render)
    return camera[0], seen


def start(group):
    req, _ = group
    p = {"confirm": True, "version": req().json()["version"]}
    comparison = req("compareColor", **p).json()
    assert comparison["currentLight"]["faces"] == [-16, 12]
    return req, p, comparison["currentFaceKey"]


def test_two_directions_approved_repeat_stage_and_reset(group, gallery):
    req, p, key = start(group)
    assert req("matchFaces", version=p["version"], key=key).status_code == 409
    for extra in (
        {"frame": "1"},
        {"key": "fake"},
        {"points": [0.3, 0.5]},
        {"amounts": [22, 22]},
    ):
        assert req("matchFaces", **(p | {"key": key} | extra)).status_code == 409
    assert req("matchLight", key=key, **p).status_code == 409
    result = req("matchFaces", key=key, **p).json()
    assert 25 <= result["amounts"][0] <= 34 and -28 <= result["amounts"][1] <= -18
    assert max(map(abs, result["after"]["faces"])) <= 2 and result["spill"] == 0
    assert len(result["crops"]) == 2
    assert not gallery.prediction("0").get("local")
    assert req("matchFaces", key=key, **p).status_code == 409
    for action in ("useCameraColor", "useBalancedLight", "useRefinedColor"):
        assert req(action, ticket=result["ticket"], **p).status_code == 409
    receipt = req("useMatchedFaces", ticket=result["ticket"], **p).json()
    assert receipt["lightroomColor"] == "faces"
    assert req("useMatchedFaces", ticket=result["ticket"], **p).status_code == 409
    assert (
        studio_actions.readiness(gallery, "a", "shoot")["lightroomColor"]["faces"] == 1
    )

    def stage():
        out = gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)
        assert out["files_updated"] == 1, out["failures"]
        return (gallery.root / "sidecars/a/0.xmp").read_text()

    assert stage() == stage() == group[1][-1]
    assert not (gallery.root / "0.xmp").exists()
    req("resetColor", confirm=True, version=req().json()["version"]).raise_for_status()
    # The initial comparison pairs Current with As Shot. The next trial uses Current.
    assert stage() == group[1][1]


@pytest.mark.parametrize(
    "case",
    ["spill", "stale", "clipping", "interrupt", "overlap", "other", "weak", "color"],
)
def test_hold_or_interrupt_without_changes(group, case, gallery, monkeypatch):
    if case == "overlap":
        # Exercise overlapping footprints in an unchanged detection layout.
        monkeypatch.setattr(studio_face_light, "regions", lambda _: [LEFT, LEFT])
        req, _ = group
        p = {"confirm": True, "version": req().json()["version"]}
        key = req("compareColor", **p).json()["currentFaceKey"]
    else:
        req, p, key = start(group)
    original = adobe.render

    def render(*args):
        left, right = original(*args)
        if len(group[1]) >= 3:
            if case == "interrupt":
                raise ValueError("Interrupted")
            if case == "stale":
                left.paste("black", (0, 0, 15, 15))
            if case == "spill":
                right.paste("red", (240, 125, 300, 210))
            if case == "weak":
                return left, left
            if case in ("clipping", "color"):
                for x in (60, 189):
                    right.paste(
                        "white" if case == "clipping" else "orange",
                        (x, 55, x + 60, 121),
                    )
            if case == "other":
                if len(group[1]) == 3:
                    right.paste(left.crop((60, 55, 120, 121)), (60, 55))
                else:
                    right.paste("black", (60, 55, 120, 121))
        return left, right

    monkeypatch.setattr(adobe, "render", render)
    out = req("matchFaces", key=key, **p)
    assert "ticket" not in out.json()
    if case in ("interrupt", "stale"):
        assert out.status_code == 409
    else:
        assert out.json()["unavailable"]
    assert not gallery.prediction("0").get("local") and not list(
        gallery.root.rglob("*.xmp")
    )


def test_sensor_geometry_and_owned_draft(group, gallery):
    req, p, key = start(group)
    result = req("matchFaces", key=key, **p).json()
    req("useMatchedFaces", ticket=result["ticket"], **p).raise_for_status()
    pred = gallery.prediction("0")
    transfer = pred["local"][color.KEY]["transfer"]
    assert portrait.valid(transfer)
    for k, v in (
        ("ev100", 51),
        ("ev100", True),
        ("radius", 0.65),
        ("points", [[0.1, 0.1]]),
    ):
        invalid = copy.deepcopy(transfer)
        invalid["brushes"][0][k] = v
        assert not portrait.valid(invalid)
    transfer["brushes"][0]["ev100"] = 11
    assert color.saved("0", pred) == "inactive"

    def write():
        return gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)[
            "files_updated"
        ]

    assert write() == 1
    old = studio_actions.readiness(gallery, "a", "shoot")["eligible"]
    gallery.db.execute("UPDATE frames SET orientation=8 WHERE id='0'")
    assert studio_actions.readiness(gallery, "a", "shoot")["eligible"] == old - 1
    assert not write()
    gallery.db.execute("UPDATE frames SET orientation=1 WHERE id='0'")
    draft = gallery.root / "sidecars/a/0.xmp"
    edited = draft.read_bytes() + b"  "
    draft.write_bytes(edited)
    assert not write() and draft.read_bytes() == edited


def test_mask_conflict_and_geometry():
    raw = ET.Element(xmp._q("rdf", "RDF"))
    ET.SubElement(raw, xmp._q("rdf", "Description"))
    text = xmp._serialize(raw)
    frame = {"orientation": 1, "width": 400, "height": 300}
    assert portrait.available(text, frame)
    assert not portrait.available(text, dict(frame, orientation=None))
    brush = ("Face", [[0.5, 0.5]], 0.02, 0.12)
    assert not portrait.available(portrait_brush.write(text, [brush], 1), frame)
    placements = [{"points": [[x, 0.40]], "radius": 0.1} for x in (0.4, 0.55, 0.94)]
    assert portrait._separate(placements, frame) == [True, True, True]
    assert placements[0]["radius"] + placements[1]["radius"] < 0.15
    assert placements[2]["radius"] == 0.1


def test_sample_scope_approval_and_undo(sheet, group, gallery, client):
    args = {"confirm": True, "key": sheet("plan", scope="shoot", size=6).json()["key"]}
    results = [sheet("compare", **args, frame=fid).json() for fid in ("0", "1")]
    key = results[0]["currentFaceKey"]
    assert sheet("matchFaces", frame="1", **args, faceKey=key).status_code == 409
    out = sheet("matchFaces", frame="0", **args, faceKey=key).json()
    assert sheet("save", choices={"1": out["ticket"]}, **args).status_code == 409
    receipt = sheet("save", choices={"0": out["ticket"]}, **args).json()
    assert receipt["matched"] == 1 and receipt["frames"] == ["0"]
    assert color.saved("0", gallery.prediction("0")) == "faces"
    assert not gallery.prediction("1").get("local")
    client.post(
        "/studio/a/adjust",
        headers=fixtures.AUTH,
        json={"action": "undo", "confirm": True, "token": receipt["token"]},
    ).raise_for_status()
    assert not gallery.prediction("0").get("local")


@pytest.mark.parametrize("fixture", ["group", "curve_group"])
def test_mcp_faces_require_explicit_sharing_and_never_send_crops(
    fixture, request, client, data_root
):
    req, _ = request.getfixturevalue(fixture)

    def session(**body):
        reply = client.post("/studio/agents", headers=fixtures.AUTH, json=body)
        reply.raise_for_status()
        return reply.json()

    session(action="connect", shoot="a", details=True, previews=True, confirm=True)
    key = json.loads((data_root / "Studio session.json").read_text())["ticket"]

    def tool(name, **arguments):
        return client.post(
            "/studio-agent",
            headers={"X-Studio-Session": key},
            json={"name": name, "arguments": arguments},
        )

    photo = tool("list_photos", selection="edited", offset=0, limit=1).json()["photos"][
        0
    ]["photo"]

    def source():
        return tool("white_balance_source", photo=photo).json()

    p = {"version": req().json()["version"], "confirm": True}
    tool(
        "propose_lightroom_color", photo=photo, version=p["version"]
    ).raise_for_status()
    pending = client.get("/studio/agents", headers=fixtures.AUTH).json()["pending"][0]
    session(action="review", shoot="a", id=pending["id"])
    for shared in (False, True):
        result = req(
            "compareColor", **p, **({"review": pending["id"]} if shared else {})
        ).json()
        curve = fixture == "curve_group"
        label = "balanced" if curve else "current"
        selected = result["faceTargets"][1]
        target = result["currentFaceKey"]
        if curve:
            target = req("matchLight", key=result["currentLightKey"], **p).json()[
                "cameraFaceKey"
            ]
        matched = req(
            "matchFaces",
            key=target,
            **p,
            **({"targets": [selected["id"]]} if curve else {}),
        ).json()
        reply = source()
        if not shared:
            assert "lightroomComparison" not in reply
            continue
        evidence = reply["lightroomComparison"]
        trial = evidence["faceTrials"][label]
        assert trial["adjusted"] == ([2] if curve else [1, 2])
        assert trial["after"] == matched["after"]["faces"]
        if curve:
            assert trial["pointCurve"] and trial["whiteBalance"] == "current"
        assert not evidence["faceOptions"]
        assert not any(
            secret in json.dumps(evidence)
            for secret in (
                "crops",
                "points",
                "amounts",
                "brushes",
                "ticket",
                "FaceKey",
                "faceTargets",
                "_regions",
                selected["image"],
                selected["id"],
                target,
                matched["camera"],
                matched["ticket"],
                matched["crops"][0][1],
            )
        )
    session(action="disconnect")
    assert tool("white_balance_source", photo=photo).status_code == 403


@pytest.mark.parametrize("hazard", ["geometry", "raw", "sidecar", "timeout"])
def test_no_replay_after_change(group, gallery, hazard, client, monkeypatch):
    req, p, key = start(group)
    ticket = req("matchFaces", key=key, **p).json()["ticket"]
    if hazard == "geometry":
        gallery.db.execute("UPDATE frames SET width=299 WHERE id='0'")
    elif hazard == "sidecar":
        (gallery.root / "0.xmp").write_text("existing")
    elif hazard == "timeout":
        import time

        clock = time.monotonic()
        monkeypatch.setattr(time, "monotonic", lambda: clock + 601)
    else:
        raw = gallery.root / "0.jpg"
        raw.write_bytes(raw.read_bytes())
    assert req("useMatchedFaces", ticket=ticket, **p).status_code == 409
    assert not gallery.prediction("0").get("local")
    if hazard == "sidecar":
        assert (gallery.root / "0.xmp").read_text() == "existing"


def test_exclude_restore_exact_face_retire_old_ticket_and_recheck_layout(
    group, monkeypatch
):
    req, p, key = start(group)
    both = req("matchFaces", key=key, **p).json()
    left, right = both["faceKeys"]
    assert left and right
    assert req("matchFaces", key=left, indices=[2], **p).status_code == 409
    one = req("matchFaces", key=left, **p).json()
    assert one["amounts"] == [0, both["amounts"][1]]
    assert one["faceKeys"][1] is None
    assert one["after"]["faces"][0] == both["before"]["faces"][0]
    assert req("matchFaces", key=right, **p).status_code == 409
    assert req("useMatchedFaces", ticket=both["ticket"], **p).status_code == 409
    back = req("matchFaces", key=one["faceKeys"][0], **p).json()
    assert back["amounts"] == both["amounts"] and back["ticket"] != both["ticket"]
    assert req("useMatchedFaces", ticket=one["ticket"], **p).status_code == 409
    monkeypatch.setattr(studio_face_light, "regions", lambda _: [RIGHT, LEFT])
    assert req("matchFaces", key=back["faceKeys"][0], **p).status_code == 409


def test_failed_subset_never_replaces_reviewed_packet(
    group, sheet, gallery, monkeypatch
):
    args = {"confirm": True, "key": sheet("plan", scope="shoot", size=6).json()["key"]}
    first = sheet("compare", frame="0", **args).json()
    both = sheet(
        "matchFaces", frame="0", faceKey=first["currentFaceKey"], **args
    ).json()
    real = adobe.render

    def bad(raw, stamp, text, packet):
        before, after = real(raw, stamp, text, packet)
        if portrait_brush.read(packet, 1):
            after.paste("white", (255, 155, 300, 220))
        return before, after

    monkeypatch.setattr(adobe, "render", bad)
    held = sheet("matchFaces", frame="0", faceKey=both["faceKeys"][0], **args).json()
    assert "ticket" not in held and held["unavailable"]
    monkeypatch.setattr(adobe, "render", real)
    one = sheet("matchFaces", frame="0", faceKey=both["faceKeys"][1], **args).json()
    assert sheet("save", choices={"0": both["ticket"]}, **args).status_code == 409
    sheet("save", choices={"0": one["ticket"]}, **args).raise_for_status()
    text = gallery.write_xmp("a", delivery_frame=gallery.get_frame("0"))["text"]
    brushes = portrait_brush.read(text, 1)
    assert len(brushes) == 1 and brushes[0][1][0][0] < 0.5


@pytest.fixture
def curve_group(camera, gallery, monkeypatch):
    """Whole-frame underexposure plus two residual offsets after the curve."""
    gallery.db.execute("UPDATE frames SET orientation=1,width=300,height=220")
    monkeypatch.setattr(studio_face_light, "regions", lambda _: [LEFT, RIGHT])
    calls = []

    def develop(packet):
        applied = bool(xmp.parse_tone_curves(packet))
        image = np.array(fixtures.sample(), dtype=np.int16)
        image -= 3 if applied else 19
        image[55:121, 60:120] -= 9
        image[55:121, 189:249] -= 6
        for _, pts, _, v in portrait_brush.read(packet, 1):
            col = 60 if pts[1][0] < 0.5 else 189
            image[55:121, col : col + 60] += round(50 * v)
        return Image.fromarray(image.astype("uint8"))

    def render(raw, stamp, left, right):
        calls.append((left, right))
        return develop(left), develop(right)

    monkeypatch.setattr(adobe, "render", render)
    return camera[0], calls


def balanced_group(curve_group):
    req, calls = curve_group
    p = {"version": req().json()["version"], "confirm": True}
    start = req("compareColor", **p).json()
    light = req("matchLight", key=start["currentLightKey"], **p).json()
    assert light["after"]["faces"] == [-12, -8]
    assert light["cameraFaceKey"] != start["currentFaceKey"]
    return req, p, light, calls[-1][1]


def test_combined_curve_and_brush_exact_packet_and_subset(curve_group, gallery):
    req, p, light, curve = balanced_group(curve_group)
    key = light["cameraFaceKey"]
    assert req("matchFaces", key=key, curve=light["curve"], **p).status_code == 409
    assert req("matchFaces", key=light["ticket"], **p).status_code == 409
    assert req("useMatchedFaces", ticket=light["ticket"], **p).status_code == 409
    result = req("matchFaces", key=key, **p).json()
    assert result["curveSource"] == "balanced"
    assert result["before"] == light["after"]
    assert max(map(abs, result["after"]["faces"])) <= 2
    assert not gallery.prediction("0").get("local")
    subset = req("matchFaces", key=result["faceKeys"][1], **p).json()
    assert subset["curveSource"] == "balanced"
    assert subset["after"]["faces"] == [result["after"]["faces"][0], -8]
    assert subset["amounts"][1] == 0
    assert req("useMatchedFaces", ticket=result["ticket"], **p).status_code == 409
    assert req("useBalancedLight", ticket=subset["ticket"], **p).status_code == 409
    req("useMatchedFaces", ticket=subset["ticket"], **p).raise_for_status()
    saved = gallery.prediction("0")
    assert color.saved("0", saved) == "faces"
    data = saved["local"][color.KEY]["transfer"]
    assert portrait.valid(data)
    data["curve"][2] += 1
    assert color.saved("0", saved) == "inactive"
    assert not portrait.valid({**data, "curve": [0] * 8})
    assert not portrait.valid({**data, "mix": ["Red", 3, 4]})
    assert not portrait.valid({**data, "other": 1})

    def stage():
        out = gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)
        assert out["files_updated"] == 1, out["failures"]
        return (gallery.root / "sidecars/a/0.xmp").read_text()

    text = stage()
    assert text == stage() == curve_group[1][-1][1]
    assert len(portrait_brush.read(text, 1)) == 1
    assert xmp.parse_tone_curves(text) == xmp.parse_tone_curves(curve)
    req("resetColor", confirm=True, version=req().json()["version"]).raise_for_status()
    assert stage() == curve_group[1][0][0]
    assert not (gallery.root / "0.xmp").exists()


@pytest.mark.parametrize(
    "case", ["original", "parent", "layout", "interrupt", "lost_gain", "no_gain"]
)
def test_combined_curve_requires_reproduction_and_keeps_standalone_choice(
    curve_group, case, gallery, monkeypatch
):
    req, p, light, curve = balanced_group(curve_group)
    render = adobe.render

    def changed(*args):
        left, right = render(*args)
        if case == "interrupt":
            raise ValueError("Comparison interrupted")
        if case in ("original", "parent"):
            (left if case == "original" else right).paste("black", (0, 0, 40, 40))
        if case == "no_gain" and portrait_brush.read(args[3], 1):
            return left, left
        return left, right

    monkeypatch.setattr(adobe, "render", changed)
    if case == "layout":
        monkeypatch.setattr(studio_face_light, "regions", lambda _: [RIGHT, LEFT])
    if case == "lost_gain":
        from aos_engine import studio_transfer_light as light_module

        def reject(*args):
            raise adobe.NoMatch("Lost the curve improvement")

        monkeypatch.setattr(light_module, "_judge", reject)
    out = req("matchFaces", key=light["cameraFaceKey"], **p)
    assert "ticket" not in out.json()
    if case in ("lost_gain", "no_gain"):
        assert out.json()["unavailable"]
    else:
        assert out.status_code == 409
    assert not gallery.prediction("0").get("local")
    assert not list(gallery.root.rglob("*.xmp"))
    if case in ("lost_gain", "no_gain"):
        req("useBalancedLight", ticket=light["ticket"], **p).raise_for_status()
        gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)
        assert (gallery.root / "sidecars/a/0.xmp").read_text() == curve


@pytest.mark.parametrize("drift", [False, True])
def test_as_shot_curve_parent_stays_bound_to_its_white_balance(
    curve_group, gallery, monkeypatch, drift
):
    develop = adobe.render
    stale = False

    def render(raw, stamp, left, right):
        pair = develop(raw, stamp, left, right)

        def tint(text, im):
            if "As Shot" in text:
                if stale and not xmp.parse_tone_curves(text):
                    return fixtures.sample(48, 0)
                return im
            a = np.array(im)
            a[:, :, 0] += 17
            a[:, :, 2] -= 12
            return Image.fromarray(a)

        return tint(left, pair[0]), tint(right, pair[1])

    monkeypatch.setattr(adobe, "render", render)
    req, _ = curve_group
    p = {"confirm": True, "version": req().json()["version"]}
    start = req("compareColor", **p).json()
    assert start["reason"] == "closer"
    light = req("matchLight", key=start["cameraLightKey"], **p).json()
    stale = drift
    reply = req("matchFaces", key=light["cameraFaceKey"], **p)
    if drift:
        assert reply.status_code == 409
        assert not gallery.prediction("0").get("local")
        return
    r = reply.json()
    assert r["curveSource"] == "balanced" and r["before"] == light["after"]
    req("useMatchedFaces", ticket=r["ticket"], **p).raise_for_status()
    transfer = gallery.prediction("0")["local"][color.KEY]["transfer"]
    assert transfer["wb"] == "asShot" and transfer["curve"] == light["curve"]
    assert (
        gallery.write_xmp("a", frame_ids={"0"}, preserve_recipe=True)["files_updated"]
        == 1
    )
    assert (gallery.root / "sidecars/a/0.xmp").read_text() == curve_group[1][-1][1]


def test_face_transfer_preserves_optional_hue_or_channel_and_rejects_mixed_payloads(
    curve_group, gallery
):
    req, p, light, _ = balanced_group(curve_group)
    r = req("matchFaces", key=light["cameraFaceKey"], **p).json()
    req("useMatchedFaces", ticket=r["ticket"], **p).raise_for_status()
    transfer = gallery.prediction("0")["local"][color.KEY]["transfer"]
    base = curve_group[1][0][0]
    shadow = dict(transfer, wb=[4800, 12], shadow="Blue")
    mixed = dict(transfer, mix=["Green", 3, 7])
    for record in (shadow, mixed):
        result = portrait.packet(base, record)
        assert len(portrait_brush.read(result, 1)) == 2
        assert "ToneCurvePV2012" in xmp.parse_tone_curves(result)
        if record is shadow:
            assert "ToneCurvePV2012Blue" in xmp.parse_tone_curves(result)
        else:
            assert 'HueAdjustmentGreen="+3"' in result
        with pytest.raises(ValueError):
            portrait.packet(result, record)
    assert not portrait.valid(dict(shadow, mix=mixed["mix"]))
    assert not portrait.valid(dict(transfer, shadow="Blue"))


def test_selection_excludes_other_faces_from_probe_packet_and_undo(
    curve_group, sheet, gallery, client
):
    args = {"confirm": True, "key": sheet("plan", scope="shoot", size=6).json()["key"]}
    current, other = [sheet("compare", frame=fid, **args).json() for fid in ("0", "1")]
    assert "_regions" not in current and len(current["faceTargets"]) == 2
    assert all(set(t) == {"id", "image"} and t["image"] for t in current["faceTargets"])
    light = sheet(
        "matchLight", frame="0", lightKey=current["currentLightKey"], **args
    ).json()
    key = light["cameraFaceKey"]
    chosen = current["faceTargets"][1]["id"]
    untrusted = other["faceTargets"][1]["id"]
    count = len(curve_group[1])
    for ids in (
        [],
        None,
        chosen,
        [chosen, chosen],
        [1],
        [{}],
        [untrusted],
        [chosen, untrusted],
    ):
        assert (
            sheet("matchFaces", frame="0", faceKey=key, targets=ids, **args).status_code
            == 409
        )
    assert len(curve_group[1]) == count
    result = sheet(
        "matchFaces", frame="0", faceKey=key, targets=[chosen], **args
    ).json()
    assert result["amounts"][0] == 0 and result["amounts"][1] > 0
    assert result["faceKeys"] == [None, None]
    assert result["before"]["faces"][0] == result["after"]["faces"][0]
    for _, packet in curve_group[1][count + 1 :]:
        brushes = portrait_brush.read(packet, 1)
        assert len(brushes) == 1 and brushes[0][1][1][0] > 0.5
    saved = sheet("save", choices={"0": result["ticket"]}, **args).json()
    assert saved["frames"] == ["0"]
    assert len(gallery.prediction("0")["local"][color.KEY]["transfer"]["brushes"]) == 1
    client.post(
        "/studio/a/adjust",
        headers=fixtures.AUTH,
        json={"action": "undo", "confirm": True, "token": saved["token"]},
    ).raise_for_status()
    assert not gallery.prediction("0").get("local")


def test_held_face_selection_allows_another_person_without_replacing_curve(
    curve_group, monkeypatch
):
    req, _ = curve_group
    p = {"confirm": True, "version": req().json()["version"]}
    start = req("compareColor", **p).json()
    light = req("matchLight", key=start["currentLightKey"], **p).json()
    key = light["cameraFaceKey"]
    ids = [t["id"] for t in start["faceTargets"]]
    original = adobe.render

    def skip_first(*args):
        left, right = original(*args)
        brushes = portrait_brush.read(args[-1], 1)
        return left, left if brushes and brushes[0][1][1][0] < 0.5 else right

    monkeypatch.setattr(adobe, "render", skip_first)
    assert req("matchFaces", key=key, targets=[ids[0]], **p).json()["retryFaces"]
    assert req("matchFaces", key=key, targets=[ids[1]], **p).json()["amounts"][0] == 0
    req("useBalancedLight", ticket=light["ticket"], **p).raise_for_status()


def test_combined_curve_retry_must_pass_every_check_and_never_changes_a_reproof(
    curve_group, monkeypatch
):
    from aos_engine import studio_transfer_light as light

    req, p, parent, _ = balanced_group(curve_group)
    judge = light._judge
    trials = []

    def guard(*args):
        result = judge(*args)
        trials.append(portrait_brush.read(curve_group[1][-1][1], 1))
        if len(trials) != 2:
            raise adobe.NoMatch("Face color moved too far")
        return result

    monkeypatch.setattr(light, "_judge", guard)
    trial = req("matchFaces", **p, key=parent["cameraFaceKey"]).json()
    assert trial["curveSource"] == "balanced"
    assert len(trials) == 2 and len(trials[0]) == len(trials[1]) == 2
    assert all(abs(before[-1]) > abs(after[-1]) for before, after in zip(*trials))
    recheck = req("matchFaces", **p, key=trial["faceKeys"][0]).json()
    assert "unavailable" in recheck and len(trials) == 3
    req("useMatchedFaces", ticket=trial["ticket"], **p).raise_for_status()
