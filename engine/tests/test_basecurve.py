"""Fitted Sony base curve, white point, and display orientation."""

from pathlib import Path

import numpy as np

from aos_engine.basecurve import FALLBACK_CAMERA, apply_base_render, apply_log_lut, curve_for, load_curve
from aos_engine.pipeline import PROFILE_BASELINE_EV, apply_develop
from aos_engine.raw_decode import apply_libraw_flip


def test_profile_baseline_is_not_a_second_lift():
    assert PROFILE_BASELINE_EV == 0.0


def test_exposure2012_is_one_linear_stop_before_the_curve():
    """+1 EV is a doubling of the linear image, before the fitted curve."""
    gray = np.full((2, 2, 3), 0.04, dtype=np.float32)
    neutral = {"Temperature": 5500.0, "Tint": 0.0}
    at_zero = apply_develop(gray, {**neutral, "Exposure2012": 0.0}, 5500, 0, camera="ILCE-7M3")
    doubled = apply_develop(gray * np.float32(2), {**neutral, "Exposure2012": 0.0}, 5500, 0, camera="ILCE-7M3")
    plus_one = apply_develop(gray, {**neutral, "Exposure2012": 1.0}, 5500, 0, camera="ILCE-7M3")
    assert np.allclose(doubled, plus_one, atol=1e-6)
    assert float(plus_one.mean()) > float(at_zero.mean())


def test_curves_are_lift_plus_monotonic_lut_without_a_matrix():
    a7iii = load_curve("ILCE-7M3")
    a7rii = load_curve("ILCE-7RM2")
    assert a7iii["ccm"] is None and a7rii["ccm"] is None
    assert abs(a7iii["baseline_ev"] - 1.2301755081299937) < 1e-9
    assert abs(a7rii["baseline_ev"] - 1.2058037949548237) < 1e-9
    for curve in (a7iii, a7rii):
        assert curve["lut"][0] == 0.0
        assert np.all(np.diff(curve["lut"]) >= -1e-8)
        assert curve["lut"][-1] > 0.9
        assert curve["xs"][0] == -14.0
        assert abs(curve["xs"][-1] - 0.5) < 1e-9


def test_unknown_camera_uses_the_a7iii_curve():
    gray = np.full((4, 4, 3), 0.08, dtype=np.float32)
    a7iii = apply_base_render(gray, "ILCE-7M3")
    unknown = apply_base_render(gray, "NIKON Z 6")
    missing = apply_base_render(gray, None)
    a7rii = apply_base_render(gray, "ILCE-7RM2")
    assert curve_for("something else")["camera"] == FALLBACK_CAMERA
    assert np.allclose(a7iii, unknown)
    assert np.allclose(a7iii, missing)
    assert not np.allclose(a7iii, a7rii)
    # Friendly names resolve to the matching body.
    assert np.allclose(apply_base_render(gray, "Sony A7 III"), a7iii)
    assert np.allclose(apply_base_render(gray, "A7R II"), a7rii)


def test_base_render_is_brighter_than_the_unlifted_curve():
    """The baseline EV is inside the base stage. The CSV is the curve without it."""
    from pathlib import Path

    gray = np.full((2, 2, 3), 0.05, dtype=np.float32)
    curve = curve_for("ILCE-7M3")
    lifted = apply_base_render(gray, "ILCE-7M3")
    bare = np.clip(apply_log_lut(gray, curve["xs"], curve["lut"]), 0, 1)
    assert float(lifted.mean()) > float(bare.mean()) + 0.05
    csv_path = Path(__file__).resolve().parents[1] / "aos_engine" / "basecurves" / "basecurve_ILCE-7M3_lut4096.csv"
    rows = np.loadtxt(csv_path, delimiter=",")
    x = np.linspace(0, 1, 4096, dtype=np.float32)
    encoded = np.clip(apply_log_lut(x, curve["xs"], curve["lut"]), 0, 1)
    assert rows.shape == (4096, 2)
    assert np.allclose(rows[:, 0], x, atol=1e-5)
    assert np.allclose(rows[:, 1], encoded, atol=1e-4)


def test_develop_uses_the_camera_curve_and_keeps_exposure_on_top():
    gray = np.full((8, 8, 3), 0.06, dtype=np.float32)
    sliders = {"Exposure2012": 0, "Temperature": 5500, "Tint": 0}
    a7iii = apply_develop(gray, sliders, 5500, 0, camera="ILCE-7M3")
    a7rii = apply_develop(gray, sliders, 5500, 0, camera="ILCE-7RM2")
    base = apply_base_render(gray, "ILCE-7M3")
    assert np.allclose(a7iii, base, atol=1e-5)
    assert not np.allclose(a7iii, a7rii, atol=1e-3)


def test_base_render_stats_read_the_neutral_image():
    from aos_engine.features import BASE_RENDER_STATS, base_render_stats

    assert base_render_stats(None).shape == (BASE_RENDER_STATS,)
    assert float(base_render_stats(None)[-1]) == 0.0
    gray = np.full((20, 20, 3), 0.5, dtype=np.float32)
    stats = base_render_stats(gray)
    assert stats.shape == (BASE_RENDER_STATS,)
    assert float(stats[-1]) == 1.0
    # 8-bin histogram. 0.5 lands in bin 4.
    assert abs(float(stats[:8].sum()) - 1.0) < 1e-5
    assert float(stats[4]) == 1.0
    # Shadow and highlight fractions are the next slots after 8 bins + 5 fractions + 5 means.
    shadow = float(stats[18])
    highlight = float(stats[19])
    assert shadow == 0.0
    assert highlight == 0.0
    bright = np.full((20, 20, 3), 0.95, dtype=np.float32)
    bright_stats = base_render_stats(bright)
    assert float(bright_stats[19]) == 1.0
    assert float(bright_stats[20]) > float(stats[20])


def test_libraw_flip_keeps_a_vertical_frame_portrait():
    sensor = np.zeros((6, 10, 3), dtype=np.float32)
    sensor[0, 0] = (1, 0, 0)
    assert apply_libraw_flip(sensor, 0).shape == (6, 10, 3)
    assert np.all(apply_libraw_flip(sensor, 0)[0, 0] == sensor[0, 0])
    ccw = apply_libraw_flip(sensor, 5)
    cw = apply_libraw_flip(sensor, 6)
    half = apply_libraw_flip(sensor, 3)
    assert ccw.shape == (10, 6, 3)
    assert cw.shape == (10, 6, 3)
    assert half.shape == (6, 10, 3)
    # 90° CCW moves the top-left sample to the bottom-left.
    assert np.all(ccw[-1, 0] == sensor[0, 0])
    # 90° CW moves it to the top-right.
    assert np.all(cw[0, -1] == sensor[0, 0])
    assert np.all(half[-1, -1] == sensor[0, 0])


def test_render_linear_white_point_and_explicit_flip(monkeypatch):
    import rawpy

    from aos_engine.raw_decode import XYZ_RGB_SRGB

    captured = {}

    class _Raw:
        def __init__(self):
            # postprocess clears the flip, matching rawpy on a portrait ARW.
            self.sizes = type("Sizes", (), {"flip": 6})()
            # inv(xyz_rgb) makes the dcraw matrix the identity, so the corner stays 1.
            self.rgb_xyz_matrix = np.linalg.inv(XYZ_RGB_SRGB)
            self.camera_whitebalance = [1.0, 1.0, 1.0, 1.0]

        def postprocess(self, **kwargs):
            captured.update(kwargs)
            image = np.zeros((4, 12, 3), dtype=np.uint16)
            image[0, 0] = 65535
            self.sizes.flip = 0
            return image

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(rawpy, "imread", lambda path: _Raw())
    from aos_engine.raw_decode import render_full, render_linear

    linear = render_linear("ignored.ARW", long_side=64)
    assert captured["user_sat"] == 15360
    assert captured["user_black"] == 512
    assert captured["user_flip"] == 0
    assert captured["use_camera_wb"] is False
    assert captured["user_wb"] == [1.0, 1.0, 1.0, 1.0]
    assert captured["output_color"] == rawpy.ColorSpace.raw
    assert captured["no_auto_bright"] is True
    assert captured["gamma"] == (1, 1)
    assert captured["half_size"] is True
    # flip 6 is 90° clockwise: a 4×12 sensor raster becomes 12×4, portrait.
    assert linear.shape == (12, 4, 3)
    assert linear[0, -1, 0] == 1.0

    render_full("ignored.ARW")
    assert captured["half_size"] is False


def test_public_fixture_stays_portrait_when_rawpy_clears_flip(monkeypatch):
    """The CC0 A7 III frame, with the portrait flip a vertical Sony file reports.

    rawpy's postprocess sets sizes.flip to 0. Reading the flip afterwards
    leaves the frame sideways. Flip 5 is 90° counter-clockwise, EXIF orientation 8.
    """
    import rawpy

    from aos_engine.raw_decode import render_linear

    path = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot" / "a7iii-dsc0009.ARW"
    real_imread = rawpy.imread

    class _Proxy:
        def __init__(self, raw):
            self._raw = raw
            self.sizes = type("Sizes", (), {"flip": 5})()

        def postprocess(self, **kwargs):
            image = self._raw.postprocess(**kwargs)
            self.sizes.flip = 0
            return image

        def __getattr__(self, name):
            return getattr(self._raw, name)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self._raw.close()
            return False

    monkeypatch.setattr(rawpy, "imread", lambda name: _Proxy(real_imread(name)))
    linear = render_linear(path, long_side=48)
    assert linear.shape[0] > linear.shape[1]
    assert float(linear.max()) > 0.0
