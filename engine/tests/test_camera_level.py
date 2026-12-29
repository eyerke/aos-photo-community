"""Physical camera angles, broken shorelines and converging architectural lines."""
import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from aos_engine import level, raw_decode
from aos_engine.auto_geometry import detect_straighten, recipe_with_straighten
from aos_engine.geometry import apply_geometry
from aos_engine.service import sidecar_geometry


@pytest.mark.parametrize("orientation,roll,expected", [
    (1, 2.3, -2.3), (1, -1.6, 1.6), (8, -92.8, 2.8), (6, 91, -1),
    (3, -179, -1), (8, -90, 0), (8, -89.9, -.1), (1, 5, -5),
])
def test_canon_roll_survives_native_and_adobe_round_trip(orientation, roll, expected):
    angle = level.canon_level({"Canon:RollAngle":roll, "Canon:PitchAngle":-7, "IFD0:Orientation":orientation})
    assert angle == expected
    decision = detect_straighten(np.zeros((320, 480, 3), np.uint8), camera_level=angle)
    assert decision["apply"] == (abs(expected) >= .35)
    for prior in (None, {"lightroom_angle": True, "angle": 3}):
        recipe = recipe_with_straighten(prior, decision)
        result = sidecar_geometry(480, 320, recipe)
        assert result["CropAngle"] == result["StraightenAngle"] == (
            expected if decision["apply"] else (3 if prior else 0))


@pytest.mark.parametrize("roll,pitch,orientation", [
    (94, 1, 1), (-89, 1, 6), (0, 2, 2), (18, 0, 1), (1, 85, 1), (1, None, 1),
    ("1", 0, 1), (np.nan, 0, 1), (0, np.inf, 1), (True, 0, 1), (1, 0, None),
])
def test_unreliable_level_abstains(roll, pitch, orientation):
    assert level.canon_level({"Canon:RollAngle":roll, "Canon:PitchAngle":pitch,
                              "IFD0:Orientation":orientation}) is None


def test_fast_import_retains_maker_notes_for_canon_only(tmp_path, monkeypatch):
    paths = [tmp_path/(str(i)+ext) for i, ext in enumerate([".ARW",".CR3",".ARW",".cr3"])]
    for p in paths:
        p.write_bytes(b"raw")
    calls = []
    def read(cmd, **kwargs):
        calls.append(cmd)
        payload = [dict(SourceFile=p, FileType="RAW", Orientation=1) for p in cmd[5:]]
        return SimpleNamespace(stdout=json.dumps(payload))
    monkeypatch.setattr(raw_decode.subprocess, "run", read)
    assert len(raw_decode.batch_exif(paths)) == 4
    for command in calls:
        assert all(("-fast2" in command) == p.endswith(".ARW") for p in command[5:])


@pytest.mark.parametrize("angle", [-2.3, 1.7, 0])
def test_covered_lakeshore_with_no_sky(angle):
    h, w = 540, 840
    y, x = np.indices((h, w))
    above = y < 270 + np.tan(np.deg2rad(angle))*(x-w/2)
    im = np.where(above[...,None], [22,35,45], [162,152,144]).astype(np.uint8)
    im[100:, 313:531] = 50
    result = level.measured_axes(im)
    assert result and result[1] == "boundary" and result[0] == pytest.approx(angle, abs=.18)
    decision = detect_straighten(im)
    assert decision["apply"] == (angle != 0)
    if angle:
        upright = apply_geometry(im.astype("f")/255, recipe_with_straighten(None, decision))
        assert abs(level.measured_axes(np.rint(upright*255).astype(np.uint8))[0]) < .2


@pytest.mark.parametrize("angle", [-2., 1.5, 0])
def test_converging_verticals_estimate_center(angle):
    im = np.full((600, 800, 3), 140, np.uint8)
    for x in (100, 210, 340, 480, 610, 710):
        tilt = angle+(x-400)/800*8
        offset = round(270*np.tan(np.deg2rad(tilt)))
        cv2.line(im, (x+offset,30), (x-offset,570), (45,45,45), 6)
    estimate = level.measured_axes(im)
    assert estimate and estimate[1] == "verticals"
    assert estimate[0] == pytest.approx(angle, abs=.2)


def test_unsupported_lines_and_blank_frames(monkeypatch):
    monkeypatch.setattr(level, "_vision_angle", lambda _: 2.)
    for stop in (220, 719):
        image = np.full((480, 720, 3), 215, np.uint8)
        cv2.line(image, (0, 210), (stop, 240), (55,55,55), 2)
        assert level.measured_axes(image) is None
        assert level.corroborated_edge(image) is None
    assert level.measured_axes(np.zeros((20, 100, 3), np.uint8)) is None


@pytest.mark.parametrize("roll,expected", [(0.,0.),(-.4,0.),(.5,0.),(-2.,-1.),(4.8,1.25),(-5.,-1.25)])
def test_batch_level_is_more_conservative_than_explicit_level(roll, expected):
    assert level.auto_camera_angle(roll) == expected


@pytest.mark.parametrize("angle", [-2.4, 1.8, 0])
def test_interrupted_rows_behind_subject(angle):
    y, x = np.indices((640, 440))
    offset = (y - np.tan(np.radians(angle))*x) % 34
    gray = np.where(offset < 5, 90, 130)
    gray[:, 150:290] = 145
    rgb = cv2.GaussianBlur(np.repeat(gray[:, :, None], 3, 2).astype(np.uint8), (15,15), 3.1)
    assert level.interrupted_rows(rgb) == pytest.approx(angle*.75, abs=.17)
    rgb[:, 285:] = 145
    assert level.interrupted_rows(rgb) is None


def test_camera_angle_is_not_inferred_from_a_sidecar_value():
    tags = {"XMP:RollAngle":-1.2,"IFD0:Orientation":1,"Canon:PitchAngle":0}
    assert level.canon_level(tags) is None


def test_batch_camera_checks_geometry_before_turning():
    def measure(roll, axis, source="measured-verticals"):
        return level.auto_camera_angle(roll, (axis, .8, source))
    assert measure(2., -.9) == 0
    assert measure(-3., 0.) == 0
    assert measure(-2., -1.2) == -1.2
    assert measure(.2, 1.4, "vision-edge") == 0
    assert measure(-1., -.6, "measured-rows") == -.6
    assert measure(1.5, 3., "vision-edge") == 1.12
    assert measure(1.5, 2.) == 1.25
