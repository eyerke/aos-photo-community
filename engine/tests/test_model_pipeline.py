"""ONNX head and the develop pipeline."""

import numpy as np

from aos_engine.model import RESIDUAL_KEYS, OnnxStyleModel, build_onnx
from aos_engine.pipeline import apply_develop, apply_guardrails, linear_to_uint8
from aos_engine.presets import builtin_ey


def test_onnx_head_runs_and_responds_to_luma(tmp_path):
    path = build_onnx(tmp_path / "ey_residual.onnx")
    model = OnnxStyleModel(path)
    dark = np.zeros(16, dtype=np.float32)
    dark[0] = 0.15
    bright = np.zeros(16, dtype=np.float32)
    bright[0] = 0.85
    dark_out = model.predict(dark)
    bright_out = model.predict(bright)
    assert dark_out.shape == (len(RESIDUAL_KEYS),)
    # Darker mean luma -> higher exposure residual (weight on feature 0 is negative,
    # and the feature itself is lower, so -0.85 * 0.15 > -0.85 * 0.85).
    assert dark_out[0] > bright_out[0]
    assert model.provider == "CPUExecutionProvider"


def _display(linear: np.ndarray) -> np.ndarray:
    return linear_to_uint8(linear).astype(np.float32) / 255.0


def test_exposure_changes_pixels():
    ramp = np.linspace(0.02, 0.18, 64 * 64, dtype=np.float32).reshape(64, 64, 1)
    linear = np.repeat(ramp, 3, axis=2)
    base = apply_develop(linear, {"Exposure2012": 0, "Temperature": 5500, "Tint": 0}, 5500)
    plus = apply_develop(linear, {"Exposure2012": 1, "Temperature": 5500, "Tint": 0}, 5500)
    # The fitted curve compresses a doubled exposure, so the mean ratio is
    # below a linear 2x. It still has to be a clear step.
    assert float(plus.mean()) > float(base.mean()) * 1.15
    jpeg = linear_to_uint8(plus)
    assert jpeg.dtype == np.uint8
    assert jpeg.shape == linear.shape
    assert int(jpeg.max()) == int(round(float(plus.max()) * 255.0))


def test_warmer_temperature_raises_red_against_blue():
    gray = np.full((32, 32, 3), 0.22, dtype=np.float32)
    neutral = _display(apply_develop(gray, {"Temperature": 5500, "Tint": 0, "Exposure2012": 0}, 5500, 0))
    warm = _display(apply_develop(gray, {"Temperature": 7500, "Tint": 0, "Exposure2012": 0}, 5500, 0))
    neutral_ratio = float(neutral[..., 0].mean() / max(neutral[..., 2].mean(), 1e-4))
    warm_ratio = float(warm[..., 0].mean() / max(warm[..., 2].mean(), 1e-4))
    assert warm_ratio > neutral_ratio + 0.05


def test_whites_move_the_top_more_than_the_mid():
    # Stay under the base curve's white point so the top is not already clipped.
    ramp = np.linspace(0.004, 0.22, 80 * 40, dtype=np.float32).reshape(80, 40, 1)
    linear = np.repeat(ramp, 3, axis=2)
    base = _display(apply_develop(linear, {"Temperature": 5500, "Whites2012": 0}, 5500))
    lifted = _display(apply_develop(linear, {"Temperature": 5500, "Whites2012": 40}, 5500))
    delta = lifted.mean(axis=2) - base.mean(axis=2)
    # Rows 8–22 sit around middle gray. Rows 60–78 are the highlight.
    mid = float(delta[8:22].mean())
    top = float(delta[60:78].mean())
    assert top > mid + 0.02


def test_negative_blacks_crush_the_bottom_more_than_the_mid():
    ramp = np.linspace(0.004, 0.22, 80 * 40, dtype=np.float32).reshape(80, 40, 1)
    linear = np.repeat(ramp, 3, axis=2)
    base = _display(apply_develop(linear, {"Temperature": 5500, "Blacks2012": 0}, 5500))
    crushed = _display(apply_develop(linear, {"Temperature": 5500, "Blacks2012": -50}, 5500))
    delta = base.mean(axis=2) - crushed.mean(axis=2)
    bottom = float(delta[:12].mean())
    mid = float(delta[34:50].mean())
    assert bottom > mid + 0.01
    assert bottom > 0


def test_profile_baseline_is_not_stacked_on_the_exposure_slider():
    from aos_engine.pipeline import PROFILE_BASELINE_EV

    assert PROFILE_BASELINE_EV == 0.0


def test_contrast_zero_is_the_fitted_curve_not_a_flat_encode():
    """Contrast 0 still runs the camera baseline and the fitted LUT."""
    ramp = np.linspace(0.04, 0.35, 64 * 64, dtype=np.float32).reshape(64, 64, 1)
    linear = np.repeat(ramp, 3, axis=2)
    developed = _display(apply_develop(linear, {"Exposure2012": 0, "Contrast2012": 0, "Temperature": 5500, "Tint": 0}, 5500))
    x = np.clip(linear, 0, 1)
    flat = np.where(x <= np.float32(0.0031308), np.float32(12.92) * x, np.float32(1.055) * np.power(x, np.float32(1.0 / 2.4)) - np.float32(0.055))
    assert float(developed.mean()) > float(flat.mean()) + 0.05
    assert not np.allclose(developed, flat, atol=0.02)


def test_delta_e_and_ssim_match_an_identical_image():
    from aos_engine.render_check import delta_e76, ssim_luma

    rgb = np.linspace(0.05, 0.9, 48 * 48 * 3, dtype=np.float64).reshape(48, 48, 3)
    assert delta_e76(rgb, rgb) < 1e-6
    assert ssim_luma(rgb, rgb) > 0.99
    shifted = np.clip(rgb * 0.4, 0, 1)
    assert delta_e76(rgb, shifted) > 5


def test_compressed_highlight_guard_and_12bit_shadows():
    preset = builtin_ey()
    sliders = {"Highlights2012": -100, "Shadows2012": 80, "Exposure2012": 3.0, "Contrast2012": 10}
    guarded, notes = apply_guardrails(
        sliders,
        {"compressed": True, "bit_depth": 12, "iso": 100, "camera": "ILCE-7M3", "edge_risk": 0},
        preset,
    )
    assert guarded["Highlights2012"] == -70
    assert guarded["Shadows2012"] == 20
    assert guarded["Exposure2012"] == preset["base_preset"]["Exposure2012"] + 1.5
    assert "compressed-arw-highlights" in notes
    assert "12bit-shadows" in notes
    assert "12bit-exposure" in notes


def test_banded_develop_has_no_seams_or_portrait_radius_change():
    from aos_engine.pipeline import _develop_strip

    sliders = {"Temperature": 6100, "Tint": -9, "Shadows2012": 57, "Highlights2012": -34,
               "Texture": 83, "Clarity2012": 42, "Vibrance": 29, "ToneCurvePV2012": [[0, 0], [128, 114], [255, 255]]}
    rng = np.random.default_rng(108)
    for h, w in [(2371, 1300), (1300, 2371), (1365, 2048), (2048, 1365)]:
        pixels = rng.random((h, w, 3), dtype=np.float32)
        expected = _develop_strip(pixels, sliders, 5500, 0, None, round(max(h, w)/80))
        actual = apply_develop(pixels, sliders)
        np.testing.assert_allclose(actual, expected, atol=2e-5)


def test_blur_matches_reference_at_edges_and_on_single_channels():
    from aos_engine.pipeline import _box_blur

    for channels in (1, 3):
        image = np.random.default_rng(1).random((21, 24, channels), dtype=np.float32)
        for r in (1, 8):
            padded = np.pad(image, ((r-1, r), (r-1, r), (0, 0)), mode="edge")
            windows = np.lib.stride_tricks.sliding_window_view(padded, (2*r, 2*r), axis=(0, 1))
            np.testing.assert_allclose(_box_blur(image, r), windows.mean(axis=(-1,-2), dtype=np.float64), atol=1e-6)


def test_archive_tiff_preserves_16_bit_srgb(tmp_path):
    import tifffile
    from aos_engine.pipeline import save_tiff, srgb_icc
    ramp = np.linspace(0, 1, 4096, dtype=np.float32).reshape(64, 64)
    image = np.stack([ramp, ramp[::-1], ramp.T], axis=2)
    path = tmp_path / "archive.tif"
    save_tiff(image, path)
    with tifffile.TiffFile(path) as tiff:
        page = tiff.pages[0]
        assert page.tags[305].value == "Studio-Y Photo"
        assert page.bitspersample == 16
        assert page.tags[34675].value == srgb_icc()
        np.testing.assert_allclose(page.asarray() / 65535, image, atol=1/65535)


def test_texture_changes_fine_detail_but_preserves_flat_color():
    linear = np.full((48, 48, 3), .20, dtype=np.float32)
    linear[16:32:2, 16:32] += .028
    neutral = apply_develop(linear, {})
    np.testing.assert_array_equal(neutral, apply_develop(linear, {"Texture": 0}))
    softer = apply_develop(linear, {"Texture": -80})
    sharper = apply_develop(linear, {"Texture": 80})
    detail = np.s_[18:29, 18:29, 0]
    assert softer[detail].std() < neutral[detail].std() < sharper[detail].std()
    for altered in (softer, sharper):
        np.testing.assert_allclose(altered[:10], neutral[:10], atol=1e-6)


def test_review_point_adjustments_preserve_every_band_and_input():
    from aos_engine.pipeline import _develop_strip

    rng = np.random.default_rng(526)
    pixels = rng.random((1423, 1303, 3), dtype=np.float32)
    pixels.flags.writeable = False
    for sliders in ({}, {"Temperature": 6280, "Tint": 9, "Exposure2012": -.43, "Contrast2012": 22}):
        expected = _develop_strip(pixels, sliders, 5500, 0, None, round(max(pixels.shape)/80))
        actual = apply_develop(pixels, sliders)
        np.testing.assert_array_equal(actual, expected)
