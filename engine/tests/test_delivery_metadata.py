"""Test the files a client actually receives, including metadata after recompression."""

import json
import shutil
import subprocess

import numpy as np
import pytest
from PIL import Image

from aos_engine.exporting import delivery_metadata, export_image
from aos_engine.pipeline import srgb_icc
from aos_photo.export_presets import run_delivery


@pytest.mark.parametrize("body", [
    {"include_source_metadata": "false"}, {"iptc": None}, {"iptc": {"rating": "5"}},
    {"iptc": {"title": "x" * 257}}, {"iptc": {"caption": "bad\x00"}},
    {"iptc": {"keywords": ", , ,"}},
])
def test_invalid_publication_fields(body):
    with pytest.raises(ValueError):
        delivery_metadata(body)


@pytest.mark.parametrize("body", [
    {"include_source_metadata": False}, {"iptc": {"creator": "Studio"}},
])
def test_sidecar_conflict_before_writing(tmp_path, body):
    class Engine:
        root = tmp_path

    with pytest.raises(ValueError, match="XMP|JPEG"):
        run_delivery(Engine(), "shoot", {"preset_ids": ["xmp"], **body})
    assert not (tmp_path / "exports").exists()


@pytest.fixture
def source(tmp_path):
    if not shutil.which("exiftool"):
        pytest.skip("ExifTool required")
    photo = tmp_path / "input.jpg"
    Image.new("RGB", (64, 64)).save(photo)
    subprocess.run(["exiftool", "-overwrite_original", "-Artist=Camera owner", "-Copyright=Old",
                    "-Make=Camera", "-XMP:Rating=4", "-Label=Blue", "-Subject=AI|Cull|Review",
                    "-GPSLatitude=35", "-GPSLongitude=20", "-ImageDescription=Internal", photo], check=True)
    before = photo.read_bytes()
    yield photo
    assert photo.read_bytes() == before


def tags(path):
    return json.loads(subprocess.check_output(["exiftool", "-j", "-n", path]))[0]


@pytest.mark.parametrize("fmt", ["jpeg", "tiff"])
@pytest.mark.parametrize("include", [False, True])
def test_publication_fields(source, tmp_path, fmt, include):
    values = dict(creator="José", rights="© Garden", title="Summer <3", city="Montréal",
                  caption="Café & garden\n-Artist=Other", keywords="Garden, Portrait, Garden")
    meta = delivery_metadata({"include_source_metadata": include, "iptc": values})
    pixels = np.random.default_rng(17).random((320, 320, 3), dtype=np.float32)
    result = export_image(pixels, source, tmp_path / "output", fmt, metadata=meta,
                          quality=100, max_bytes=85000 if fmt == "jpeg" else None)
    info = tags(result)
    assert info["Creator"] == "José" and info["Rights"] == "© Garden"
    assert info["Description"] == values["caption"] and info["City"] == values["city"]
    assert info["Title"] == values["title"] and info["Subject"] == ["Garden", "Portrait"]
    assert ("Make" in info) == include
    assert not {"Artist", "Copyright", "Rating", "Label", "GPSLatitude", "GPSLongitude", "ImageDescription"} & info.keys()
    assert info["Orientation"] == 1
    with Image.open(result) as image:
        assert image.info["icc_profile"] == srgb_icc()
    if fmt == "jpeg":
        assert result.stat().st_size <= 85000


@pytest.mark.parametrize("include", [False, True])
def test_no_credit_or_description_invented(source, tmp_path, include):
    options = {} if include else {"metadata": delivery_metadata({"include_source_metadata": False})}
    path = export_image(np.ones((32, 32, 3)), source, tmp_path / "out", "jpeg", **options)
    info = tags(path)
    assert info.get("Artist") == ("Camera owner" if include else None)
    assert info.get("Copyright") == ("Old" if include else None)
    assert not {"Description", "ImageDescription", "Subject", "Rating", "GPSLatitude"} & info.keys()


def test_unverified_credit_never_published(source, tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], 0))
    dest = tmp_path / "final.jpg"
    with pytest.raises(OSError, match="verify"):
        export_image(np.ones((32, 32, 3)), source, dest, "jpeg",
                     metadata=delivery_metadata({"iptc": {"creator": "Studio"}}))
    assert not dest.exists()
