import json
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

from scripts import sony_iso_proof as proof

TAGS = {"IFD0:Model": "ILCE-7RM2", "ExifIFD:ISO": 80, "IFD0:Orientation": 8}


@pytest.mark.parametrize(
    "iso,offset", [(50, -1), (64, -0.643856), (80, -0.321928), (100, 0), (800, 0)]
)
def test_iso_trial_never_leaks_into_adobe_settings(iso, offset):
    _, _, ev, packet = proof.settings({**TAGS, "ExifIFD:ISO": iso})
    assert ev == pytest.approx(offset, abs=0.000001)
    assert 'crs:WhiteBalance="As Shot"' in packet and 'tiff:Orientation="8"' in packet
    assert 'crs:CameraProfile="Adobe Standard"' in packet
    assert float(proof.xmp.parse_xmp_sliders(packet)["Exposure2012"]) == 0
    assert "Temperature" not in packet and "PredictionId" not in packet


@pytest.mark.parametrize(
    "key,value",
    [
        ("IFD0:Model", "ILCE-7M4"),
        ("ExifIFD:ISO", True),
        ("ExifIFD:ISO", 70),
        ("ExifIFD:ISO", "50"),
        ("ExifIFD:ISO", None),
        ("IFD0:Orientation", True),
        ("IFD0:Orientation", 0),
    ],
)
def test_unknown_metadata_is_not_a_control(key, value):
    with pytest.raises(ValueError):
        proof.settings({**TAGS, key: value})


def scene():
    grid = np.arange(200 * 320).reshape(200, 320)
    v = (125 + 35 * np.sin(grid / 15) + 32 * np.sin(grid // 320 / 15)).astype(np.uint8)
    return Image.fromarray(np.repeat(v[:, :, None], 3, axis=2))


def test_samples_fixed_and_no_face_identity_or_pixels(monkeypatch):
    im = scene()
    calls = []

    def regions(image):
        calls.append(image)
        return [{"left": 0.25, "top": 0.25, "right": 0.75, "bottom": 0.75}]

    monkeypatch.setattr(proof.studio_proof_regions, "regions", regions)
    row = proof.measure(im, im.point(lambda n: n - 8), im.point(lambda n: n - 11))
    assert calls == [im]
    assert row["current"]["faces"] == [-11] and row["trial"]["faces"] == [-3]
    assert row["trial"]["gap"] == 3 and row["trial"]["ab"] < 0.05
    assert not any(s in json.dumps(row) for s in ("left", "pixels", "preview", "file"))


def test_no_score_for_misaligned_or_sparse(monkeypatch):
    im = scene()
    assert proof.measure(im, im.rotate(180), im) == {"aligned": False}
    assert proof.measure(im, im, im.crop((0, 0, 80, 200))) == {"aligned": False}
    monkeypatch.setattr(proof.color, "_registered", lambda planes: True)
    monkeypatch.setattr(proof.studio_proof_regions, "regions", lambda im: None)
    row = proof.measure(im, im, Image.new("RGB", im.size))
    assert row["current"]["ab"] is None and row["detected"] is None
    assert "faces" not in row["trial"]


@pytest.mark.parametrize("suffix", [".XMP", ".xmp"])
def test_existing_work_blocks_before_decode(tmp_path, monkeypatch, suffix):
    monkeypatch.setattr(proof.adobe, "available", lambda path: True)
    raw = tmp_path / "portrait.ARW"
    raw.write_bytes(b"RAW")
    raw.with_suffix(suffix).write_bytes(b"original")
    with pytest.raises(ValueError, match="existing XMP"):
        proof.run(raw)
    assert (
        raw.read_bytes() == b"RAW"
        and raw.with_suffix(suffix).read_bytes() == b"original"
    )


def test_source_change_discards_measurement(monkeypatch, tmp_path):
    monkeypatch.setattr(proof.adobe, "available", lambda path: True)
    monkeypatch.setattr(proof.raw_decode, "read_exif", lambda path: TAGS)
    monkeypatch.setattr(
        proof.raw_decode, "render_linear", lambda *_: np.zeros((80, 100, 3))
    )
    raw = tmp_path / "portrait.ARW"
    raw.write_bytes(b"RAW")

    def render(*_):
        raw.write_bytes(b"replacement")
        return scene()

    monkeypatch.setattr(proof.adobe, "render_one", render)
    with pytest.raises(ValueError, match="Source changed"):
        proof.run(raw, inspect=lambda *_: pytest.fail("stale image returned"))


def test_explicit_consent_and_error_output(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["sony_iso_proof", "private.ARW"])
    with pytest.raises(SystemExit):
        proof.main()
    capsys.readouterr()
    monkeypatch.setattr(
        sys,
        "argv",
        ["sony_iso_proof", "--camera-raw", "--full-stop", "private.ARW", "other.ARW"],
    )

    def compare(path, full_stop):
        assert full_stop
        if path.name == "private.ARW":
            raise subprocess.TimeoutExpired(str(path), 10)
        return {"aligned": True}

    monkeypatch.setattr(proof, "run", compare)
    assert proof.main() == 1
    output = capsys.readouterr().out
    assert "ARW" not in output
    assert list(map(json.loads, output.splitlines())) == [
        {"sample": 1, "error": "TimeoutExpired"},
        {"sample": 2, "aligned": True},
    ]
