"""Sensor-space portability and containment of an explicitly reviewed fill."""

import numpy as np
import pytest
from PIL import Image

from aos_engine import geometry, portrait_brush
from aos_engine import studio_face_fill as fill

TEXT = (
    '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
    'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
    '<rdf:Description crs:Texture="-10"/></rdf:RDF>'
)


@pytest.mark.parametrize("orientation", range(1, 9))
@pytest.mark.parametrize(
    "ev", [0.50, -0.14, *fill.FINE, *portrait_brush.RECOVERY_STOPS]
)
@pytest.mark.parametrize(
    "crop",
    [
        {},
        {"angle": 6, "constrain": True, "rotation": 90, "flip_h": True},
        {
            "angle": -3.2,
            "lightroom_angle": True,
            "flip_v": True,
            "aspect": "free",
            "crop": {"left": 0.24, "right": 0.84, "top": 0.02, "bottom": 0.92},
        },
    ],
)
def test_fill_tracks_crop_and_sensor_through_xmp(crop, orientation, ev):
    w, h = (394, 620) if orientation >= 5 else (620, 394)
    frame = {"width": w, "height": h, "orientation": orientation}
    before = np.full((h, w, 3), 0.3, np.float32)
    display = geometry.apply_geometry(before, crop)
    dh, dw = display.shape[:2]
    region = {"left": 0.24, "right": 0.38, "top": 0.53, "bottom": 0.70}
    loc = {fill.KEY: dict(ev=ev, **fill._placement(frame, crop, (dw, dh), region))}
    native = fill.render(before, loc)
    result = geometry.apply_geometry(native, crop)
    center = result[int(0.615 * dh), int(0.31 * dw), 0]
    assert center < 0.295 if ev < 0 else center > (0.305 if ev in fill.FINE else 0.34)
    assert np.allclose(display[: dh // 4], result[: dh // 4])
    packet = fill.sidecar(TEXT, loc, orientation)
    brushes = portrait_brush.read(packet, orientation)
    assert len(brushes) == 1 and brushes[0][0] == ("Face" if ev <= 0.5 else "Recovery")
    assert brushes[0][3] == ev
    if ev > 0.5:
        assert result[int(0.615 * dh), int(0.31 * dw), 0] > 0.3 * 2 ** (0.6 / 2.2)
        assert not portrait_brush.read(
            packet.replace('StudioFaceFill="1"', 'StudioFaceFill="0"'), orientation
        )
    assert 'Texture="-10"' in packet
    assert np.allclose(portrait_brush.apply(before, brushes), native)
    with pytest.raises(OSError):
        fill.sidecar(packet, loc, orientation)


def test_fill_never_guesses_placement_or_falls_back_to_whole_frame():
    frame = {"width": 600, "height": 400, "orientation": 1}
    region = {"left": 0.3, "right": 0.42, "top": 0.36, "bottom": 0.50}
    for context, crop, size in [
        (frame, {}, (300, 450)),
        (dict(frame, orientation=None), {}, (600, 400)),
        (frame, {"spots": [{}]}, (600, 400)),
        (dict(frame, blink_patch=True), {}, (600, 400)),
    ]:
        with pytest.raises(ValueError):
            fill._placement(context, crop, size, region)
    valid = dict(ev=0.5, **fill._placement(frame, {}, (600, 400), region))
    for bad in [{"ev": 1}, {"points": []}, {"radius": float("nan")}, {"other": 1}]:
        with pytest.raises(OSError):
            fill.sidecar(TEXT, {fill.KEY: {**valid, **bad}}, 1)
    base = Image.new("RGB", (480, 320), (80, 80, 80))
    assert fill._spill(base, base, region) == 0
    assert fill._spill(base, Image.new("RGB", base.size, (95, 95, 95)), region) == 100


def test_recovery_does_not_change_legacy_validation_or_allow_stacking():
    point = [[0.5, 0.5]] * 3
    for invalid in [
        [("Face", point, 0.04, 0.68)],
        [("Recovery", point, 0.04, 0.70)],
        [("Recovery", point[:1], 0.04, 0.88)],
        [("Recovery", point, 0.04, 1.12)] * 2,
        [("Recovery", point, 0.04, 0.88, 2, 1, 0)],
    ]:
        with pytest.raises(ValueError):
            portrait_brush.write(TEXT, invalid, 1)
    image = np.full((120, 120, 3), 0.2, np.float32)
    legacy = [("Face", point, 0.06, 0.5)] * 2
    assert portrait_brush.apply(image, legacy)[60, 60, 0] == pytest.approx(
        0.2 * 2 ** (0.6 / 2.2)
    )


@pytest.mark.parametrize(
    "case", ["clip", "flat", "strong", "clear", "gentle", "retry", "spot"]
)
def test_recovery_guards_channels_and_offers_lowest_resolving_strength(
    monkeypatch, case
):
    from io import BytesIO

    frame = {"width": 400, "height": 400, "orientation": 1}
    box = {"left": 0.25, "right": 0.75, "top": 0.25, "bottom": 0.75}
    current = Image.new("RGB", (400, 400), (200,) * 3)
    # Changing just one corner of the face box escapes the central oval and
    # the whole-frame cumulative channel guards at this size.
    base = {"clear": 49, "gentle": 52}.get(case, 32)
    current.paste((base,) * 3, (100, 100, 300, 300))
    monkeypatch.setattr(fill, "_source", lambda *args: (frame, {}, {}))
    count = []

    def render(changes, fid, local, stroke):
        ev = stroke["ev"]
        count.append(ev)
        value = base + (min(int(ev * 10), 5) if case == "flat" else int(ev * 10))
        preview = current.copy()
        preview.paste((value,) * 3, (100, 100, 300, 300))
        if case == "spot" and ev > 0.5:
            preview.paste((base,) * 3, (100, 100, 180, 300))
        if ev > 0.5 and (
            case == "clip" or (case in ("retry", "spot") and stroke["radius"] > 0.24)
        ):
            preview.paste((254, value, value), (100, 100, 115, 115))
        buf = BytesIO()
        preview.save(buf, format="PNG")
        return buf.getvalue()

    monkeypatch.setattr(fill, "_render", render)
    choices = fill.search(
        None,
        "a",
        {"id": "0", "position": 0, "reason": "backlight"},
        current,
        [box],
        [fill.light.read(current, box)],
        None,
    )
    assert choices[0][2]["preferred"] and choices[0][2]["effective"] == 0.5
    assert len(count) == {"gentle": 3, "clip": 9, "retry": 9, "spot": 9}.get(case, 6)
    if case == "spot":
        assert len(choices) == 1 and choices[0][2]["recoveryHeld"]
    elif case in ("clip", "flat", "gentle"):
        assert len(choices) == 1
        assert choices[0][2].get("recoveryHeld") == {
            "clip": "highlights",
            "flat": "limited",
        }.get(case)
    else:
        assert len(choices) == 2
        assert choices[1][2]["narrow"] == (case == "retry")
        assert choices[1][2]["effective"] == (0.88 if case == "clear" else 1.12)


@pytest.mark.parametrize("channel", [0, 1, 2])
@pytest.mark.parametrize("safe_step", [True, False])
def test_gentle_fill_checks_small_highlights_before_ranking(
    monkeypatch, channel, safe_step
):
    from io import BytesIO

    frame = {"width": 400, "height": 400, "orientation": 1}
    box = {"left": 0.25, "right": 0.75, "top": 0.25, "bottom": 0.75}
    current = Image.new("RGB", (400, 400), (200,) * 3)
    current.paste((52,) * 3, (100, 100, 300, 300))
    patch = (100, 100, 115, 115)
    tint = [180] * 3
    tint[channel] = 245
    current.paste(tuple(tint), patch)
    monkeypatch.setattr(fill, "_source", lambda *args: (frame, {}, {}))

    def render(changes, fid, local, stroke):
        ev = stroke["ev"]
        preview = current.copy()
        preview.paste((52 + int(ev * 10),) * 3, (100, 100, 300, 300))
        color = tint.copy()
        if ev >= 0.5 or not safe_step:
            color[channel] = 254
        preview.paste(tuple(color), patch)
        buf = BytesIO()
        preview.save(buf, format="PNG")
        return buf.getvalue()

    monkeypatch.setattr(fill, "_render", render)
    choices = fill.search(
        None,
        "a",
        {"id": "0", "position": 0, "reason": "backlight"},
        current,
        [box],
        [fill.light.read(current, box)],
        None,
    )
    assert len(choices) == 1
    result = choices[0][2]
    if safe_step:
        assert result["preferred"] and result["effective"] == 0.32
        assert result["newClips"] == 0
    else:
        assert not result["preferred"] and result["caution"] == "highlights"
        assert result["newClips"] > 0.5


@pytest.mark.parametrize("reason", ["manual", "backlight"])
@pytest.mark.parametrize(
    "case", ["broad", "fine", "small", "hotspot", "blocked", "cancel"]
)
def test_highlight_retry_requires_even_containment(monkeypatch, reason, case):
    from io import BytesIO

    frame = {"width": 400, "height": 400, "orientation": 1}
    box = {"left": 0.3, "right": 0.7, "top": 0.3, "bottom": 0.7}
    current = Image.new("RGB", (400, 400), (210,) * 3)
    current.paste((54,) * 3, (120, 120, 280, 280))
    monkeypatch.setattr(fill, "_source", lambda *args: (frame, {}, {}))
    original = fill._placement(frame, {}, current.size, box)
    strokes = []
    calls = []

    def progress():
        calls.append(1)
        if case == "cancel" and len(calls) == 4:
            raise ValueError("Cancelled")

    def render(changes, fid, local, stroke):
        strokes.append(stroke)
        assert stroke["points"] == original["points"]
        scale = stroke["radius"] / original["radius"]
        trial = current.copy()
        trial.paste((60,) * 3, (120, 120, 280, 280))
        safe = (
            (case == "broad" and stroke["ev"] == 0.08)
            or (case == "fine" and stroke["ev"] == 0.10)
            or (case in ("small", "hotspot") and scale < 0.7)
        )
        if not safe:
            trial.paste((254, 54, 54), (120, 120, 136, 136))
        elif case == "hotspot":
            trial.paste((54,) * 3, (120, 120, 184, 280))
        out = BytesIO()
        trial.save(out, format="PNG")
        return out.getvalue()

    monkeypatch.setattr(fill, "_render", render)

    def search():
        return fill.search(
            None,
            "s",
            {"id": "f", "position": 0, "reason": reason},
            current,
            [box],
            [fill.light.read(current, box)],
            progress,
        )

    if case == "cancel":
        with pytest.raises(ValueError, match="Cancelled"):
            search()
        assert len(strokes) == 3
        return
    [(recipe, _, info)] = search()
    assert len(strokes) == info["tested"] == len(calls) <= 7
    if case in ("hotspot", "blocked"):
        assert not info["preferred"] and info["caution"] == "highlights"
        return
    assert info["preferred"] and not info["newClips"]
    assert recipe["fill"] == strokes[-1]
    assert info["highlightLimited"] and info["narrow"] == (case != "broad")
    assert info["effective"] == {"broad": 0.08, "fine": 0.10, "small": 0.18}[case]
