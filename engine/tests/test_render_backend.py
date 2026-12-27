"""Camera 3x3, the rawpy fallback, and the CIRAWFilter platform gate."""

import sys
from pathlib import Path

import numpy as np
import pytest

from aos_engine.ciraw import NEEDS_MAC_VERIFICATION, ciraw_available, render_backend, render_ciraw
from aos_engine.raw_decode import XYZ_RGB_SRGB, camera_to_srgb_matrix


def test_identity_camera_matrix_is_recovered_from_the_dcraw_xyz():
    matrix = camera_to_srgb_matrix(np.linalg.inv(XYZ_RGB_SRGB))
    assert matrix is not None
    assert np.allclose(matrix, np.eye(3), atol=1e-5)


def test_missing_camera_matrix_is_rejected():
    assert camera_to_srgb_matrix(None) is None
    assert camera_to_srgb_matrix(np.zeros((4, 3))) is None
    assert camera_to_srgb_matrix([[1, 0], [0, 1]]) is None


def test_degenerate_matrix_falls_back_to_libraw_srgb(monkeypatch):
    import rawpy

    captured = {}

    class _Raw:
        def __init__(self):
            self.sizes = type("Sizes", (), {"flip": 0})()
            self.rgb_xyz_matrix = np.zeros((4, 3))
            self.camera_whitebalance = [1.0, 1.0, 1.0, 1.0]

        def postprocess(self, **kwargs):
            captured.update(kwargs)
            return np.zeros((2, 2, 3), dtype=np.uint16)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(rawpy, "imread", lambda path: _Raw())
    from aos_engine.raw_decode import render_linear

    render_linear("ignored.ARW", long_side=8)
    assert captured["use_camera_wb"] is True
    assert captured["output_color"] == rawpy.ColorSpace.sRGB
    assert captured["half_size"] is True


def test_calibrated_default_on_all_platforms(monkeypatch):
    monkeypatch.delenv("AOS_RAW_BACKEND", raising=False)
    assert ciraw_available() is False
    assert render_backend() == "rawpy"
    assert NEEDS_MAC_VERIFICATION is True


def test_backend_name_follows_the_gate(monkeypatch):
    import aos_engine.ciraw as ciraw

    monkeypatch.setattr(ciraw, "ciraw_available", lambda: False)
    assert ciraw.render_backend() == "rawpy"
    monkeypatch.setattr(ciraw, "ciraw_available", lambda: True)
    assert ciraw.render_backend() == "ciraw"


def test_render_ciraw_refuses_without_the_mac_gate(monkeypatch):
    monkeypatch.delenv("AOS_RAW_BACKEND", raising=False)
    with pytest.raises(RuntimeError, match="macOS"):
        render_ciraw(Path("ignored.ARW"), full_resolution=True, long_side=None)


def test_open_gate_prefers_ciraw_over_rawpy(monkeypatch):
    import aos_engine.ciraw as ciraw

    calls = {}

    def fake(path, *, full_resolution, long_side):
        calls["full"] = full_resolution
        calls["long_side"] = long_side
        return np.ones((3, 5, 3), dtype=np.float32)

    monkeypatch.setattr(ciraw, "ciraw_available", lambda: True)
    monkeypatch.setattr(ciraw, "render_ciraw", fake)
    from aos_engine.raw_decode import render_full, render_linear

    preview = render_linear("ignored.ARW", long_side=1400)
    assert calls == {"full": False, "long_side": 1400}
    assert preview.shape == (3, 5, 3)
    export = render_full("ignored.ARW")
    assert calls["full"] is True
    assert calls["long_side"] is None
    assert export.shape == (3, 5, 3)


def test_explicit_matrix_matches_libraw_srgb_on_the_public_a7iii():
    """The 3x3 plus as-shot gains reproduce LibRaw sRGB on a real ARW.

    Half-size only. Full resolution is the export path and is not decoded here.
    """
    import rawpy

    from aos_engine.raw_decode import _as_shot_wb_gains, apply_libraw_flip

    path = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot" / "a7iii-dsc0009.ARW"
    with rawpy.imread(str(path)) as raw:
        flip = int(getattr(raw.sizes, "flip", 0) or 0)
        matrix = camera_to_srgb_matrix(raw.rgb_xyz_matrix)
        gains = _as_shot_wb_gains(raw.camera_whitebalance)
        common = dict(
            user_sat=15360,
            user_black=512,
            half_size=True,
            no_auto_bright=True,
            output_bps=16,
            gamma=(1, 1),
            user_flip=0,
            demosaic_algorithm=rawpy.DemosaicAlgorithm.LINEAR,
        )
        reference = raw.postprocess(use_camera_wb=True, output_color=rawpy.ColorSpace.sRGB, **common)
    with rawpy.imread(str(path)) as raw:
        camera = raw.postprocess(
            use_camera_wb=False,
            user_wb=[1.0, 1.0, 1.0, 1.0],
            output_color=rawpy.ColorSpace.raw,
            **common,
        )
    assert matrix is not None
    linear = np.ascontiguousarray(camera.astype(np.float32) / 65535.0)
    linear = np.maximum(linear * gains.reshape(1, 1, 3), 0)
    linear = np.tensordot(linear, matrix, axes=([2], [1])).astype(np.float32)
    rendered = apply_libraw_flip(np.maximum(linear, 0), flip)
    expected = apply_libraw_flip(np.ascontiguousarray(reference.astype(np.float32) / 65535.0), flip)
    assert float(np.mean(np.abs(rendered - expected))) < 0.01

@pytest.mark.skipif(sys.platform != "darwin", reason="Core Image requires macOS")
def test_mac_bitmap_orientation(monkeypatch):
    pytest.importorskip("Quartz")
    monkeypatch.setenv("AOS_RAW_BACKEND", "ciraw")
    from aos_engine.raw_decode import _render_rawpy
    from PIL import Image
    path = Path(__file__).resolve().parents[2] / "tests/fixtures/raws/sample-shoot/a7iii-dsc0009.ARW"
    def small(rgb):
        return np.asarray(Image.fromarray(rgb.mean(axis=2)).resize((90, 60)))
    expected = small(_render_rawpy(path, half_size=True))
    actual = small(render_ciraw(path, full_resolution=False, long_side=640))
    assert np.isfinite(actual).all()
    assert np.corrcoef(actual.ravel(), expected.ravel())[0, 1] > 0.6
    assert np.corrcoef(actual[::-1].ravel(), expected.ravel())[0, 1] < 0.4


def test_raf_sensor_bias_is_scoped_and_preserves_signed_gamut():
    from aos_engine.raw_decode import normalize_raf, raf_exposure_offset

    pixels = np.array([[[-0.02, .22, .8]]], dtype=np.float32)
    for bias, ev in [(-1.72, 1), (.28, -1), (-.72, 0), (-.82, 0), (None, 0),
                     (float("nan"), 0), ("-1.72", 0), (-3.72, 0)]:
        tags = {"RAF:RawExposureBias": bias, "ExifIFD:ExposureCompensation": 2}
        assert raf_exposure_offset(Path("photo.RaF"), tags) == ev
        assert raf_exposure_offset(Path("photo.ARW"), tags) == 0
        np.testing.assert_array_equal(normalize_raf(pixels.copy(), ev), pixels * 2.0 ** ev)
    assert raf_exposure_offset(Path("photo.RAF"), {"XMP:RawExposureBias": .28}) == 0
    for legacy in (0, None, 999):
        np.testing.assert_array_equal(normalize_raf(pixels.copy(), legacy), pixels)


def test_review_color_matches_full_matrix_including_last_partial_band():
    from aos_engine.raw_decode import _review_color

    rng = np.random.default_rng(116)
    rgb = rng.integers(0, 65536, size=(817, 733, 3), dtype=np.uint16)
    rgb.flags.writeable = False
    gains = np.array([1.91, 1.0, 1.37], dtype=np.float32)
    matrix = np.array([[1.6, -.4, -.2], [-.18, 1.2, -.02], [.06, -.16, 1.10]], dtype=np.float32)
    work = np.maximum(rgb.astype(np.float32) / 65535.0 * gains.reshape(1, 1, 3), 0)
    expected = np.maximum(np.tensordot(work, matrix, axes=([2], [1])), 0)
    actual = _review_color(rgb, gains, matrix)
    assert actual.dtype == np.float32
    np.testing.assert_allclose(actual, expected, rtol=0, atol=5e-7)


@pytest.mark.parametrize("turns", [0, 1])
def test_parallel_float_resize_matches_serial_planes(turns):
    from PIL import Image

    from aos_engine.raw_decode import _resize_linear

    source = np.random.default_rng(135).normal(size=(1111, 987, 3)).astype(np.float32)
    pixels = np.rot90(source, turns)
    pixels.flags.writeable = False
    h, w = pixels.shape[:2]
    scale = 771 / max(h, w)
    size = (round(w * scale), round(h * scale))
    expected = np.stack([
        np.asarray(Image.fromarray(np.ascontiguousarray(plane)).resize(size, Image.Resampling.BOX))
        for plane in np.moveaxis(pixels, -1, 0)
    ], axis=-1)
    np.testing.assert_array_equal(_resize_linear(pixels, 771), np.maximum(expected, 0))


def test_review_orientation_reuses_import_then_rechecks_replacements(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    from aos_engine import raw_decode as raw

    original, second = tmp_path / "raw.ARW", tmp_path / "other.ARW"
    original.write_bytes(b"one")
    second.write_bytes(b"two")
    batch = [{"SourceFile": str(path), "File:FileType": "ARW", "IFD0:Orientation": code}
             for path, code in [(original, 8), (second, 3)]]
    monkeypatch.setattr(raw.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=json.dumps(batch)))
    assert len(raw.batch_exif([original, second])) == 2
    reads = []

    def fresh(path):
        reads.append(path)
        if len(reads) == 1:
            raise OSError("temporarily disconnected")
        return {"IFD0:Orientation": 6}

    monkeypatch.setattr(raw, "read_exif", fresh)
    assert raw._review_orientation(original) == 8
    assert raw._review_orientation(second) == 3
    assert reads == []
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"new")
    replacement.replace(original)
    assert raw._review_orientation(original) == 1
    assert raw._review_orientation(original) == 6
    assert raw._review_orientation(original) == 6
    assert reads == [original, original]
