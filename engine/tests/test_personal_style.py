"""A photographer folder of raw + .xmp becomes a personal slider directory."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from aos_engine.brains import shipped_brain_dir
from aos_engine.personal_style import MIN_FRAMES, main, train_personal

XMP = """<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description
   crs:Exposure2012="{exposure}"
   crs:Contrast2012="12"
   crs:Temperature="5400"
   crs:Tint="3"
   crs:Highlights2012="-15"
   crs:Shadows2012="10"
   crs:Whites2012="4"
   crs:Blacks2012="-6"
   crs:Vibrance="8"
   crs:Saturation="0"/>
 </rdf:RDF>
</x:xmpmeta>
"""


def _sample_raw() -> Path:
    folder = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot"
    found = sorted(folder.glob("*.ARW"))
    if not found:
        pytest.skip("sample raw is not in the tree")
    return found[0]


def _shoots(tmp_path: Path, count: int) -> Path:
    root = tmp_path / "shoots"
    root.mkdir()
    first = root / "IMG_0001.ARW"
    source = _sample_raw()
    try:
        os.link(source, first)
    except OSError:
        shutil.copyfile(source, first)
    (root / "IMG_0001.xmp").write_text(XMP.format(exposure="0.20"), encoding="utf-8")
    for index in range(2, count + 1):
        raw = root / f"IMG_{index:04d}.ARW"
        # Different filenames pointing at the same bytes count as one original.
        shutil.copyfile(first, raw)
        with raw.open("ab") as stream:
            stream.write(bytes([index]))
        (root / f"IMG_{index:04d}.xmp").write_text(XMP.format(exposure=f"{index / 10:.2f}"), encoding="utf-8")
    (root / "._IMG_0001.ARW").write_bytes(b"appledouble")
    (root / "notes.txt").write_text("not a raw", encoding="utf-8")
    return root


def test_personal_style_needs_eight_edited_frames(tmp_path: Path):
    folder = _shoots(tmp_path, 3)
    with pytest.raises(RuntimeError, match="at least 8"):
        train_personal(folder, tmp_path / "brain")


def test_personal_style_writes_sliders_and_keeps_the_shipped_cull(tmp_path: Path):
    folder = _shoots(tmp_path, MIN_FRAMES)
    dest = tmp_path / "models" / "personal-style"
    shipped_cull = (shipped_brain_dir() / "cull_lambdarank.txt").read_bytes()
    shipped_exposure = (shipped_brain_dir() / "Exposure2012.txt").read_bytes()
    manifest = train_personal(folder, dest)
    assert manifest["version"] == "personal-style-1"
    assert manifest["data_source"] == "personal-xmp"
    assert manifest["relative_wb"] is False
    assert manifest["rows_used_for_sliders"] == MIN_FRAMES
    assert manifest["cull_source"] == "shipped"
    assert (dest / "Exposure2012.txt").is_file()
    assert (dest / "Temperature.txt").is_file()
    assert (dest / "cull_lambdarank.txt").read_bytes() == shipped_cull
    assert (shipped_brain_dir() / "Exposure2012.txt").read_bytes() == shipped_exposure
    assert not (dest / "_previews").exists()


def test_cli_asks_for_a_folder():
    assert main([]) == 2
