import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from aos_engine import studio_camera_raw as acr


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "available", lambda p: p.suffix.lower() == ".arw")
    path = tmp_path / "private name.ARW"
    path.write_bytes(b"stand-in")
    return path


def test_proof_isolated_and_removed(raw, monkeypatch):
    paths = []

    def fake(folder, suffix):
        paths.append(folder)
        assert folder.stat().st_mode & 0o777 == 0o700
        assert suffix == ".ARW"
        for i, key in enumerate(("before", "after")):
            copy = folder / (key + suffix)
            assert not copy.samefile(raw) and copy.read_bytes() == b"stand-in"
            assert (folder / (key + ".xmp")).read_text() == str(i)
            copy.write_bytes(b"temporary edit")
            Image.new("RGB", (1600, 850), (i * 45, 0, 0)).save(folder / (key + ".png"))

    monkeypatch.setattr(acr, "_photoshop", fake)
    pair = acr.render(raw, acr.revision(raw), "0", "1")
    assert pair[1].getpixel((0, 0)) == (45, 0, 0)
    assert not paths[0].exists() and list(raw.parent.iterdir()) == [raw]
    assert raw.read_bytes() == b"stand-in"


@pytest.mark.parametrize(
    "condition", ["busy", "timeout", "refused", "missing", "conflict", "source"]
)
def test_no_partial_proof(raw, monkeypatch, condition):
    paths = []

    def fake(args, **opts):
        assert args[-1] == "two"
        folder = Path(args[-3])
        paths.append(folder)
        assert raw.name not in str(args)
        assert args[:2] == ["/usr/bin/osascript", "-e"] and opts["timeout"] <= 100
        if condition == "timeout":
            raise subprocess.TimeoutExpired(args, 20)
        if condition == "refused":
            raise subprocess.CalledProcessError(1, args, stderr=b"private info")
        if condition == "conflict":
            raw.with_suffix(".XMP").write_text("other editor")
        if condition == "source":
            raw.touch()
        if condition in ("source", "conflict"):
            for key in ("before", "after"):
                Image.new("RGB", (1600, 800)).save(folder / (key + ".png"))
        return SimpleNamespace(stdout=b"busy" if condition == "busy" else b"ready")

    monkeypatch.setattr(acr.subprocess, "run", fake)
    with pytest.raises(ValueError) as exc:
        acr.render(raw, acr.revision(raw), "base", "edit")
    assert "private" not in str(exc.value) and not paths[0].exists()
    assert not acr._BUSY.locked()
    if condition == "conflict":
        assert raw.with_suffix(".XMP").read_text() == "other editor"


def test_unavailable_and_conflicts_do_not_launch(raw, monkeypatch):
    monkeypatch.setattr(acr, "_photoshop", lambda *_: pytest.fail("launched"))
    stamp = acr.revision(raw)
    with acr._BUSY, pytest.raises(ValueError, match="already running"):
        acr.render(raw, stamp, "base", "edit")
    raw.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        acr.render(raw, stamp, "base", "edit")
    alias = raw.with_name("link.ARW")
    alias.symlink_to(raw)
    with pytest.raises(ValueError):
        acr.revision(alias)
    raw.with_suffix(".xmp").symlink_to(raw.parent / "offline")
    with pytest.raises(ValueError, match="existing XMP"):
        acr.revision(raw)


def test_disagreement_is_observable():
    a = Image.new("RGB", (600, 400), (30,) * 3)
    b = a.copy()
    boxes = [
        {"left": 0.1, "top": 0.2, "right": 0.3, "bottom": 0.5},
        {"left": 0.6, "top": 0.2, "right": 0.8, "bottom": 0.5},
    ]
    with pytest.raises(ValueError, match="no clear lift"):
        acr.compare((a, b), boxes, 1, 15)
    with pytest.raises(ValueError, match="crops differ"):
        acr.compare((a, b.resize((400, 600))), boxes, 1, 15)
    b.paste((80,) * 3, (360, 80, 480, 200))
    b.paste((37,) * 3, (60, 80, 180, 200))
    proof = acr.compare((a, b), boxes, 1, 15)
    assert (
        proof["gain"] == 50 and proof["studioGain"] == 15 and proof["otherShift"] == 7
    )
    assert proof["spill"] > 0.1 and not proof["newClips"]


def _calibration():
    from aos_engine import xmp

    region = {"left": 0.25, "right": 0.75, "top": 0.25, "bottom": 0.75}
    base = Image.new("RGB", (400, 400), (45,) * 3)
    reference = base.copy()
    reference.paste((75,) * 3, (120, 120, 280, 280))
    brush = {
        "ev": 1.12,
        "points": [[0.5, 0.46], [0.5, 0.50], [0.5, 0.54]],
        "radius": 0.08,
    }
    inputs = (
        (Path("a.ARW"), "rev", xmp.render_xmp({}, {}, "qa", "qa"), brush, 1),
        [region],
        0,
        10,
    )
    pair = base, reference
    return inputs, base, acr.observation(pair, acr.compare(pair, *inputs[1:]))


@pytest.mark.parametrize("direction", [-1, 1])
def test_interpolate_and_verify_bounded_retries(monkeypatch, direction):
    from aos_engine import portrait_brush

    inputs, base, initial = _calibration()
    trials = []
    checks = []

    def render(raw, revision, source, packet):
        assert raw == inputs[0][0] and revision == "rev" and source == inputs[0][2]
        trials.append(portrait_brush.read(packet, 1)[0][3])
        frame = base.copy()
        value = 55 + (direction * 6 if len(trials) == 1 else 0)
        frame.paste((value,) * 3, (120, 120, 280, 280))
        return base, frame

    monkeypatch.setattr(acr, "render", render)
    proof, receipt, n = acr.match(inputs, initial, lambda: checks.append(1))
    assert n == 2 and checks == [1]
    assert all(0 < ev <= 0.50 for ev in trials)
    assert (trials[0] - trials[1]) * direction > 0
    assert receipt["stops100"] == round(trials[1] * 100)
    assert proof["gain"] == 10 and receipt["target"] == 10


@pytest.mark.parametrize(
    "failure", ["changed", "spill", "clip", "nearby", "low", "cancelled", "drift"]
)
def test_unreliable_match_never_issues_a_recipe(monkeypatch, failure):
    inputs, base, initial = _calibration()
    other = {"left": 0.06, "top": 0.04, "right": 0.12, "bottom": 0.10}
    inputs[1].append(other)
    calls = []

    def render(*_):
        calls.append(1)
        a, b = base.copy(), base.copy()
        b.paste((55,) * 3, (120, 120, 280, 280))
        if failure == "changed":
            a.paste((20,) * 3, (0, 0, 350, 100))
        if failure == "drift":
            a.paste((48,) * 3, (140, 140, 260, 260))
        if failure == "spill":
            b.paste((80,) * 3, (0, 345, 400, 400))
        if failure == "clip":
            b.paste((255, 22, 12), (125, 120, 163, 160))
        if failure == "nearby":
            b.paste((49,) * 3, (24, 16, 48, 40))
        if failure in ("low", "cancelled"):
            b = base.copy()
        return a, b

    def check():
        if failure == "cancelled":
            raise ValueError("revoked")

    monkeypatch.setattr(acr, "render", render)
    with pytest.raises(ValueError):
        acr.match(inputs, initial, check)
    assert len(calls) == (2 if failure == "low" else 1)


@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
def test_match_roundtrip_uses_original_pixels_separate_delivery(orientation):
    import numpy as np

    from aos_engine import portrait_brush
    from aos_engine import studio_face_fill as fill

    inputs, _, _ = _calibration()
    _, _, text, brush, _ = inputs[0]
    receipt = {
        "v": 1,
        "target": 10,
        "before": 45,
        "after": 55,
        "firstBefore": 44,
        "first": 75,
        "stops100": 34,
    }
    raw = np.full((400, 400, 3), 0.26, np.float32)
    original = {fill.KEY: brush}
    matched = {fill.KEY: {**brush, "adobe": receipt}}
    assert np.array_equal(fill.render(raw, matched), fill.render(raw, original))
    assert fill.handoff(matched, readings=True)["atApproval"] == {
        "studioGain": 10,
        "firstGain": 31,
        "matchedGain": 10,
    }
    assert "atApproval" not in fill.handoff(matched, readings=False)
    assert fill.handoff({**matched, "enabled": False}, readings=True) == {
        "enabled": False
    }

    def read(local):
        packet = fill.sidecar(text, local, orientation)
        with pytest.raises(OSError):
            fill.sidecar(packet, matched, orientation)
        return portrait_brush.read(packet, orientation)[0]

    orig, changed = read(original), read(matched)
    assert orig[1:3] == changed[1:3]
    assert orig[3] == 1.12 and changed[3] == pytest.approx(0.34)
    for invalid in [
        {"v": True},
        {"stops100": False},
        {"stops100": 51},
        {"foo": 1},
        {"first": 48},
        {"firstBefore": 43},
        {"after": 59},
        {"v": 2},
        {"stops100": 0.33},
    ]:
        assert fill.handoff(
            {fill.KEY: {**brush, "adobe": {**receipt, **invalid}}}, readings=True
        ) == {"invalid": True}
        with pytest.raises(OSError):
            fill.sidecar(
                text,
                {fill.KEY: {**brush, "adobe": {**receipt, **invalid}}},
                orientation,
            )


@pytest.mark.parametrize("case", ["ok", "space", "timeout", "changed", "offline"])
def test_exactly_one_temporary_proof(raw, monkeypatch, case):
    folders = []

    def fake(args, **kwargs):
        assert args[-1] == "one"
        folder = Path(args[-3])
        folders.append(folder)
        assert sorted(p.name for p in folder.iterdir()) == ["before.ARW", "before.xmp"]
        assert (folder / "before.xmp").read_text() == "planned"
        assert (folder / "before.ARW").read_bytes() == raw.read_bytes()
        if case == "timeout":
            raise subprocess.TimeoutExpired(args, 100)
        if case == "offline":
            raw.rename(raw.with_suffix(".gone"))
        if case == "changed":
            raw.with_suffix(".XMP").write_text("Lightroom")
        Image.new("RGB", (1600, 900)).save(folder / "before.png")
        return SimpleNamespace(stdout=b"ready")

    def full(*_):
        raise OSError(28, "No space")

    monkeypatch.setattr(acr.subprocess, "run", fake)
    if case == "space":
        monkeypatch.setattr(acr.shutil, "copyfileobj", full)
    if case == "ok":
        assert acr.render_one(raw, acr.revision(raw), "planned").size == (1600, 900)
    else:
        with pytest.raises(ValueError):
            acr.render_one(raw, acr.revision(raw), "planned")
    assert len(folders) == int(case != "space")
    assert all(not folder.exists() for folder in folders)
    assert not acr._BUSY.locked()
    if case == "changed":
        assert raw.with_suffix(".XMP").read_text() == "Lightroom"
    assert (raw if raw.exists() else raw.with_suffix(".gone")).read_bytes() == b"stand-in"
