"""Color parity checks run without installing Apple's ICC profiles."""
from types import SimpleNamespace

import numpy as np
import pytest

from aos_engine import display_p3
from aos_engine.geometry import apply_geometry, apply_geometry_pair
from aos_engine.pipeline import apply_develop, srgb_to_linear
from aos_photo import export_presets

# Linear sRGB -> linear P3 with D65 white. Avoid using the converter to
# generate its own reference values or bundling a macOS profile.
MATRIX = np.array([[.822462, .177538, 0], [.033194, .966806, 0],
                   [.017083, .072397, .910520]], dtype=np.float32)


@pytest.fixture(autouse=True)
def matrix(monkeypatch):
    monkeypatch.setattr(display_p3, "from_srgb", lambda: MATRIX.copy())


def projected(wide):
    assert np.isfinite(wide).all() and wide.min() >= 0 and wide.max() <= 1
    return srgb_to_linear(wide) @ np.linalg.inv(MATRIX).T


def test_retain_real_camera_color_and_respect_neutral_and_lifted_edits():
    scene = np.array([[[-.05, .8, .5], [-.05, .8, .5], [-.05, .8, .5]]], dtype=np.float32)
    edited = np.array([[[0, .8, .5], [.5, .5, .5], [.12, .8, .5]]], dtype=np.float32)
    extra = display_p3.raw_chroma(scene, edited, {}, 5500, 0)
    rgb = projected(display_p3.finish_raw(edited.copy(), extra))
    assert rgb[0, 0, 0] < -.02
    np.testing.assert_allclose(np.clip(rgb, 0, 1), srgb_to_linear(edited), atol=2e-6)


def test_preserve_edit_chroma_without_extending_gray():
    scene = np.full((1, 2, 3), .4, dtype=np.float32)
    edit = np.array([[[-.12, .8, .4], [-.1, -.1, -.1]]], dtype=np.float32)
    extra = display_p3.raw_chroma(scene, edit, {}, 5500, 0)
    assert edit.min() == 0
    rgb = projected(display_p3.finish_raw(edit, extra))
    assert rgb[0, 0, 0] < -.01
    assert not rgb[0, 1].any()


def test_heal_reuses_color_donor_for_extra_layer(monkeypatch):
    calls = []
    def donor(image, x, y, radius):
        calls.append(image.shape)
        return (4, 8)

    monkeypatch.setattr("aos_engine.geometry.suggest_source", donor)
    layer = np.zeros((17, 17, 3), dtype=np.float32)
    layer[8, 4] = [1, 0, 0]
    recipe = {"spots": [{"x": .5, "y": .5, "r": .12}]}
    _, result = apply_geometry_pair(layer * .5, layer, recipe)
    assert calls == [layer.shape]
    np.testing.assert_allclose(result[8, 8], [1, 0, 0])
    assert not layer[8, 8].any()


@pytest.mark.parametrize("adjustments", [
    {},
    {"Temperature": 3900, "Tint": 18, "Highlights2012": -45, "Vibrance": 30,
     "Contrast2012": 45, "Exposure2012": .5, "Clarity2012": 10},
    {"Saturation": -100},
    {"ToneCurvePV2012Red": [[0, 30], [128, 120], [255, 255]], "Saturation": 80},
])
def test_export_keeps_common_edit_through_geometry_and_grade(monkeypatch, tmp_path, adjustments):
    source = tmp_path / "sample.ARW"
    source.touch()
    scene = np.random.default_rng(42).uniform(-.1, 1.3, size=(143, 55, 3)).astype(np.float32)
    monkeypatch.setattr(display_p3, "raw_source", lambda path: scene.copy())
    recipe = {"rotation": 90, "flip_h": True, "crop": {"left": .1, "right": .9}}
    engine = SimpleNamespace(
        prediction=lambda fid: {"crop": recipe},
        db=SimpleNamespace(query_one=lambda *args: None),
        _develop_values=lambda *args: adjustments,
        _apply_local=lambda pixels, *args: pixels * .8,
        _grade=lambda frame, pixels: pixels ** 1.1,
    )
    wide = export_presets._render_developed(engine, {"id": "a", "path": str(source)}, wide=True)
    expected = apply_geometry(apply_develop(np.maximum(scene, 0), adjustments) * .8, recipe) ** 1.1
    mapped = np.clip(projected(wide), 0, 1)
    # Only the first encoded level may differ when the original has signed chroma.
    np.testing.assert_allclose(mapped, srgb_to_linear(expected), atol=.00031)
    visible = expected > (1 / 255)
    np.testing.assert_allclose(mapped[visible], srgb_to_linear(expected)[visible], atol=2e-6)
