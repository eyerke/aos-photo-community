"""Native calibration never changes the model features, saved settings or XMP."""

import json
import shutil
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from aos_engine import display_p3, raw_decode, service, sony_white
from aos_engine.brains import shipped_brain_dir
from aos_engine.features import as_shot_temp_tint
from aos_engine.intensity import apply_intensity_rows
from aos_engine.pipeline import apply_develop, slider_rows
from PIL import Image

FIXTURES = Path(__file__).resolve().parents[2] / "tests/fixtures/raws/sample-shoot"


def sample(filename="a7iii-dsc0009.ARW"):
    path = FIXTURES / filename
    tags = raw_decode.read_exif(path)
    recorded = raw_decode._white_balance_levels(tags)
    temp, tint = as_shot_temp_tint(recorded)
    frame = {
        "id": "frame",
        "camera": tags["IFD0:Model"],
        "path": str(path),
        "wb_rggb": recorded,
        "as_shot_temp": temp,
        "as_shot_tint": tint,
    }
    target = {"Exposure2012": 0.12, "Temperature": 3500, "Tint": 18}
    return frame, slider_rows(target, target, {}, {}, [])


@pytest.mark.parametrize("name", ["a7iii-dsc0009.ARW", "a7rii-12bit-compressed.ARW"])
def test_calibrated_review_and_export_use_same_bounded_transform(name, monkeypatch):
    frame, rows = sample(name)
    original = deepcopy(rows)
    sony_white.freeze(frame, rows)
    stamp = rows[0].pop(sony_white.KEY)
    assert original == rows and str(FIXTURES) not in json.dumps(stamp)
    rows[0][sony_white.KEY] = json.loads(json.dumps(stamp))
    monkeypatch.setattr(
        raw_decode, "read_exif", lambda *_: pytest.fail("read while rendering")
    )
    camera = frame["camera"]
    neutral = frame["as_shot_temp"], frame["as_shot_tint"]
    values = sony_white.render_values(frame["id"], rows)
    plain = sony_white.render_values("another", rows)
    assert sony_white.KEY not in plain
    # Exercise overlapping export strips with both local tone and detail.
    pixels = np.random.default_rng(71).uniform(0, 0.45, (1200, 1501, 3)).astype("f")
    before = pixels.copy()
    values.update(Texture=-10, Shadows2012=20)
    plain.update(Texture=-10, Shadows2012=20)
    relative = np.eye(3, dtype="f") + np.asarray(stamp["delta"], dtype="f")
    expected = apply_develop(cv2.transform(pixels, relative), plain, *neutral, camera)
    actual = apply_develop(pixels, values, *neutral, camera)
    np.testing.assert_allclose(actual, expected, atol=2e-6)
    np.testing.assert_array_equal(before, pixels)
    assert np.mean(abs(actual - apply_develop(pixels, plain, *neutral, camera))) > 0.005
    # Display P3 must measure the signed, corrected source too.
    signed = pixels[:251, :200] - 0.15
    edit = actual[:251, :200]
    observed = display_p3.raw_chroma(
        signed.copy(), edit.copy(), values, *neutral, camera=camera
    )
    expected = display_p3.raw_chroma(
        cv2.transform(signed, relative), edit.copy(), plain, *neutral
    )
    np.testing.assert_allclose(observed, expected, atol=2e-6)
    apply_intensity_rows(rows, 0, as_shot_temp=neutral[0], as_shot_tint=neutral[1])
    off = sony_white.render_values("frame", rows)
    assert sony_white.transform(pixels, off, camera) is pixels
    apply_intensity_rows(rows, 1, as_shot_temp=neutral[0], as_shot_tint=neutral[1])
    assert sony_white.render_values("frame", rows)[sony_white.KEY] == stamp
    rows[-1]["source"] = "xmp"
    assert sony_white.KEY not in sony_white.render_values("frame", rows)


def test_only_bundled_starter_can_freeze(monkeypatch, tmp_path):
    brain = SimpleNamespace(
        dir=shipped_brain_dir(), version="lgbm-personal-catalog-1.227.0"
    )
    monkeypatch.setattr(sony_white, "ciraw_available", lambda: False)
    assert sony_white.supported(brain, "ey")
    assert not sony_white.supported(brain, "natural")
    assert not sony_white.supported(
        SimpleNamespace(dir=tmp_path, version=brain.version), "ey"
    )
    assert not sony_white.supported(
        SimpleNamespace(dir=brain.dir, version="Portrait 204"), "ey"
    )
    monkeypatch.setattr(sony_white, "ciraw_available", lambda: True)
    assert not sony_white.supported(brain, "ey")


def test_no_extra_read_for_excluded_edits(monkeypatch):
    frame, rows = sample()
    monkeypatch.setattr(
        sony_white, "_measure", lambda *_: pytest.fail("unnecessary read")
    )
    for change in [
        {"camera": "other"},
        {"path": "IMG.JPG"},
        {"blink_patch": {"id": 1}},
        {"preview_only": True},
        {"wb_rggb": []},
    ]:
        sony_white.freeze({**frame, **change}, rows)
    for change in [
        {"source": "xmp"},
        {"locked": True},
        {"source": "manual"},
        {"override": 3450},
        {"predicted": 5000},
        {"predicted": 2800},
    ]:
        edited = deepcopy(rows)
        edited[1].update(change)
        sony_white.freeze(frame, edited)
        assert sony_white.KEY not in edited[0]
    assert sony_white.KEY not in rows[0]


def test_offline_or_invalid_metadata_leaves_legacy_recipe_intact(monkeypatch, tmp_path):
    frame, rows = sample()
    sony_white.freeze({**frame, "path": str(tmp_path / "offline.ARW")}, rows)
    sony_white.freeze({**frame, "wb_rggb": [1, 1, 1, 1]}, rows)
    tags = raw_decode.read_exif(Path(frame["path"]))
    monkeypatch.setattr(raw_decode, "read_exif", lambda *_: tags)
    corrupt = tmp_path / "bad.ARW"
    corrupt.write_bytes(b"invalid")
    sony_white.freeze({**frame, "path": str(corrupt)}, rows)
    for levels in ["", "0 0 0", "nan 1024 2512", "100 1 2"]:
        tags["SR2SubIFD:WB_RGBLevels3200K"] = levels
        sony_white.freeze(frame, rows)
    assert sony_white.KEY not in rows[0]


def test_invalid_or_misplaced_stamp_never_changes_pixels():
    frame, rows = sample()
    sony_white.freeze(frame, rows)
    values = sony_white.render_values("frame", rows)
    pixels = np.ones((2, 2, 3), dtype=np.float32)
    for body in ["ILCE-7RM2", "JPEG", None]:
        assert sony_white.transform(pixels, values, body) is pixels
    for bad in [None, {}, [1], [[float("nan")] * 3] * 3, [[4.0] * 3] * 3]:
        values[sony_white.KEY]["delta"] = bad
        assert sony_white.transform(pixels, values, frame["camera"]) is pixels


def test_no_correction_inside_reference_interval_and_gradual_at_edge(monkeypatch):
    frame, rows = sample()
    tags = raw_decode.read_exif(Path(frame["path"]))
    monkeypatch.setattr(raw_decode, "read_exif", lambda *_: tags)
    # The sample's as-shot blue gain is 1800/1024. Simulate a reference
    # interval that spans it, then move the boundary in measured steps.
    energies = []
    for blue in (1750, 1800, 1801, 1856, 1920):
        tags["SR2SubIFD:WB_RGBLevels4500K"] = f"2124 1024 {blue}"
        current = deepcopy(rows)
        sony_white.freeze(frame, current)
        stamp = current[0].get(sony_white.KEY)
        energies.append(np.linalg.norm(stamp["delta"]) if stamp else 0)
    assert energies[0] == energies[1] == 0
    assert 0 < energies[2] < energies[3] < energies[4]


def test_curve_compensation_is_bounded_and_tapers_for_deep_lifts(monkeypatch):
    frame, original = sample()
    monkeypatch.setattr(sony_white, "_measure", lambda *_: (np.eye(3), 1.0))

    def transform(ev, dial):
        rows = deepcopy(original)
        rows[0].update(predicted=ev, value=dial)
        sony_white.freeze(frame, rows)
        return np.eye(3) + np.array(rows[0][sony_white.KEY]["delta"])

    full = transform(1, 1)
    lifted = transform(1.75, 1.75)
    np.testing.assert_array_equal(full, transform(1, 2))
    np.testing.assert_array_equal(lifted, transform(3, 3))
    np.testing.assert_allclose(full, 2**-0.15 * lifted, atol=1e-7)
    np.testing.assert_allclose(transform(1.5, 1.5), 2**-0.075 * lifted, atol=1e-7)


def test_starter_review_round_trip_keeps_xmp_and_model_inputs_scalar(
    data_root, monkeypatch
):
    root = data_root / "source"
    root.mkdir()
    raw = root / "camera.ARW"
    shutil.copyfile(FIXTURES / "a7iii-dsc0009.ARW", raw)
    engine = service.Engine(data_root)
    job = engine.create_job("import", None)
    sid = engine.import_folder(str(root), "public", job["id"])["shoot_id"]
    (frame,) = engine.list_frames(sid)
    fid = frame["id"]
    guard = service.apply_guardrails

    def tungsten(*args, **kwargs):
        values, notes = guard(*args, **kwargs)
        return {**values, "Temperature": 3500, "Tint": 18}, notes

    monkeypatch.setattr(service, "apply_guardrails", tungsten)
    engine.edit(sid, "ey", None, "")
    pred = engine.prediction(fid)
    assert sony_white.KEY in pred["sliders"][0]
    assert sony_white.KEY not in engine._develop_values(fid, pred)
    text = engine.write_xmp(sid, delivery_frame=frame)["text"]
    assert 'crs:Temperature="3500"' in text and 'crs:Tint="+18"' in text
    assert sony_white.KEY not in text and "delta" not in text
    first = np.asarray(Image.open(pred["after_path"]))
    engine.set_intensity(sid, 0)
    assert not np.array_equal(np.asarray(Image.open(pred["after_path"])), first)
    engine.set_intensity(sid, 1)
    engine = service.Engine(data_root)
    assert engine._render_review(fid)
    np.testing.assert_array_equal(np.asarray(Image.open(pred["after_path"])), first)
    assert engine.write_xmp(sid, delivery_frame=frame)["text"] == text
    old = engine.prediction(fid)["sliders"]
    old[0].pop(sony_white.KEY)
    engine.db.execute(
        "UPDATE predictions SET sliders_json=? WHERE frame_id=?", (json.dumps(old), fid)
    )
    assert engine.write_xmp(sid, delivery_frame=frame)["text"] == text
    engine.edit(sid, "ey", None, "")
    assert sony_white.KEY not in engine.prediction(fid)["sliders"][0]
    assert list(root.iterdir()) == [raw]
