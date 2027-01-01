from io import BytesIO
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from aos_engine import adobe_proxy as ap, studio_story
from aos_engine.service import Engine


@pytest.fixture()
def batch(monkeypatch, tmp_path):
    monkeypatch.setattr(ap, "converter", lambda: Path("fake"))
    monkeypatch.setattr(ap.shutil, "disk_usage", lambda root: SimpleNamespace(free=2**39))
    return ap.ImportPreviews(tmp_path, lambda: False)


def sample(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 4096)
    return path


def jpeg():
    out = BytesIO()
    Image.new("RGB", (1440, 960), "blue").save(out, "JPEG")
    return out.getvalue()


def test_isolated_names_and_source_changes(batch, tmp_path, monkeypatch):
    files = [sample(tmp_path / d / "shared.ARW") for d in ("a", "b")]
    sidecar = files[0].with_suffix(".xmp")
    sidecar.write_bytes(b"do not touch")

    def convert(binary, staged, out, cancel):
        assert len(staged) == 2
        for src in staged:
            assert src.parent == out.parent and not src.with_suffix(".xmp").exists()
            assert src not in files
            src.write_bytes(b"changed by external process")

    monkeypatch.setattr(ap, "_convert", convert)
    monkeypatch.setattr(ap, "_read", lambda dng: jpeg())
    batch.prepare(files)
    assert not list(tmp_path.glob(".adobe-*"))
    assert sidecar.read_bytes() == b"do not touch"
    assert all(p.read_bytes() == b"x" * 4096 for p in files)
    native = tmp_path / "frm_first.jpg"
    native.write_bytes(b"camera")
    before = ap.file_identity(files[0])
    files[0].write_bytes(b"new source")
    batch.publish(files[0], before, native, 8)
    assert ap.working_preview(native) == native
    batch.publish(files[1], ap.file_identity(files[1]), native, 8)
    assert native.read_bytes() == b"camera" and batch.count == 1
    with Image.open(ap.working_preview(native)) as im:
        assert im.size == (960, 1440) and im.info["icc_profile"] and not im.getexif()


@pytest.mark.parametrize("failure", ["timeout", "cancel", "disk", "invalid", "missing"])
def test_soft_failure(batch, monkeypatch, tmp_path, failure):
    raw = sample(tmp_path / "card.ARW")

    def convert(binary, staged, out, cancel):
        if failure == "timeout":
            raise TimeoutError
        if failure == "cancel":
            batch.cancelled = lambda: True
        (out / "frame000.dng").write_bytes(b"damaged")

    if failure == "missing":
        monkeypatch.setattr(ap, "converter", lambda: None)
    if failure == "disk":
        monkeypatch.setattr(ap.shutil, "disk_usage", lambda _: SimpleNamespace(free=1))
    monkeypatch.setattr(ap, "_convert", convert)
    batch.prepare([raw])
    assert not batch.ready and raw.stat().st_size == 4096
    assert not list(tmp_path.glob(".adobe-*"))
    if failure == "timeout":
        assert batch.binary is None


def test_bypass_dng_jpeg_and_disabled(monkeypatch, tmp_path):
    monkeypatch.setenv("AOS_ADOBE_PREVIEWS", "0")
    assert ap.converter() is None
    batch = ap.ImportPreviews(tmp_path, lambda: False)
    batch.prepare([tmp_path / name for name in ["a.dng", "a.JPG", "a.xmp"]])
    assert not batch.checked


@pytest.mark.skipif(sys.platform == "win32", reason="Mac workspace uses POSIX leases")
def test_reap_abandoned_batches_only(tmp_path):
    stale = tmp_path / ".adobe-previous"
    stale.mkdir()
    (stale / ".lease").write_bytes(b"studio-y-dng-v1")
    sample(stale / "frame001.arw")
    sample(stale / "out/frame001.dng")
    unrelated = sample(tmp_path / ".adobe-unknown/frame001.arw")
    with ap._workspace(tmp_path) as active:
        sample(active / "frame002.arw")
        with ap._workspace(tmp_path):
            assert (active / "frame002.arw").is_file()
            assert not stale.exists() and unrelated.exists()


def test_real_raw_import_preserves_camera_preview_and_xmp(data_root, monkeypatch, batch):
    source = Path(__file__).resolve().parents[2] / "tests/fixtures/raws/sample-shoot/a7iii-dsc0009.ARW"
    if not source.is_file():
        pytest.skip("public RAW fixture unavailable")
    card = data_root / "card"
    card.mkdir()
    raw = card / source.name
    shutil.copyfile(source, raw)
    sidecar = raw.with_suffix(".xmp")
    sidecar.write_bytes(b'<x:xmpmeta xmlns:x="adobe:ns:meta/"/>')
    before = ap.file_identity(raw), ap.file_identity(sidecar)
    monkeypatch.setattr(ap, "_convert", lambda *args: None)
    monkeypatch.setattr(ap, "_read", lambda _: jpeg())
    e = Engine(data_root)
    result = e.import_folder(str(card), "test", e.create_job("import")["id"])
    assert result["adobe_previews"] == result["imported"] == 1
    f, = e.list_frames(result["shoot_id"])
    target = Path(e.screen_preview(f["id"]))
    assert target == Path(e.original_preview(f["id"])) == studio_story.paths(e, f)
    assert target.name.endswith(".adobe.jpg") and target != Path(f["preview_path"])
    assert Path(f["path"]) == raw and before == (ap.file_identity(raw), ap.file_identity(sidecar))
    target.unlink()
    assert e.screen_preview(f["id"]) == f["preview_path"]


def test_decline_unsigned_converter(monkeypatch):
    monkeypatch.delenv("AOS_ADOBE_PREVIEWS", raising=False)
    monkeypatch.setattr(ap.sys, "platform", "darwin")
    monkeypatch.setattr(ap, "file_identity", lambda _: (1, 2))
    monkeypatch.setattr(ap, "_verified", {})
    monkeypatch.setattr(Path, "is_file", lambda _: True)
    monkeypatch.setattr(Path, "resolve", lambda p: p)
    monkeypatch.setattr(ap.os, "access", lambda *_: True)
    calls = []

    def reject(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(ap.subprocess, "run", reject)
    assert ap.converter() is None
    assert calls and all(cmd[0] == "/usr/bin/codesign" and "JQ525L2MZD" in cmd[3] for cmd in calls)


@pytest.mark.skipif(sys.platform == "win32", reason="macOS converter uses a POSIX executable")
def test_cancel_terminates_conversion(tmp_path):
    executable = tmp_path / "converter"
    executable.write_text("#!/bin/sh\nexec /bin/sleep 30\n")
    executable.chmod(0o700)
    start = ap.time.monotonic()
    ap._convert(executable, [], tmp_path, lambda: True)
    assert ap.time.monotonic() - start < 5


def test_partial_batch_stays_partial(batch, tmp_path, monkeypatch):
    first, second = [sample(tmp_path / name) for name in ("a.ARW", "b.NEF")]
    monkeypatch.setattr(ap, "_convert", lambda *args: None)
    monkeypatch.setattr(ap, "_read", lambda _: None)
    batch.prepare([first])
    monkeypatch.setattr(ap, "_read", lambda _: jpeg())
    batch.prepare([second])
    batch.publish(second, ap.file_identity(second), tmp_path / "frm_late.jpg", 1)
    assert batch.count == 1 and batch.status == "partial"
