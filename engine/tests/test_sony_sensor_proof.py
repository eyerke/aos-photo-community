from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from scripts import sony_sensor_proof as proof

TAGS = {
    "SR2SubIFD:WB_RGBLevels3200K": "1600 1000 2400",
    "SR2SubIFD:WB_RGBLevels4500K": "2100 1000 1800",
    "SR2SubIFD:WB_RGBLevels6000K": "2500 1000 1500",
    "SR2SubIFD:WB_RGBLevels8500K": "3000 1000 1250",
}


def test_sensor_identity_at_known_neutral_and_interpolation():
    gains = np.array([2.1, 1, 1.8])
    matrix = np.array([[1.1, -0.1, 0], [-0.12, 1.12, 0], [0.05, 0, 0.95]])
    for t in [4500, 4500.0001, 4499.9999]:
        assert np.allclose(
            proof.sensor_matrix(TAGS, matrix, gains, t, 0), np.eye(3), atol=1e-6
        )
    mid = 2 / (1 / 4500 + 1 / 6000)
    assert np.allclose(
        np.diag(proof.sensor_matrix(TAGS, np.eye(3), gains, mid, 0)),
        np.sqrt([2.5 / 2.1, 1, 1.5 / 1.8]),
    )


@pytest.mark.parametrize("temp", [3199, 8501, np.nan, np.inf])
def test_no_extrapolation(temp):
    with pytest.raises(ValueError):
        proof.sensor_matrix(TAGS, np.eye(3), np.ones(3), temp, 0)


def test_unknown_metadata_cannot_create_a_color_adjustment():
    for tags in ({}, dict.fromkeys(TAGS, "1 1 1")):
        with pytest.raises(ValueError):
            proof.sensor_matrix(tags, np.eye(3), np.ones(3), 5000, 0)


def test_gamut_bounds_precede_rounding_and_preserve_display_luma():
    rng = np.random.default_rng(345)
    a, b = rng.integers(0, 256, (2, 128, 128, 3), dtype=np.uint8)
    a[0, 0] = [0, 0, 0]
    a[0, 1] = [255, 255, 255]
    x, y = map(Image.fromarray, (a, b))
    mixed = np.asarray(proof.mix(x, y))
    assert (
        np.max(abs((mixed.astype(float) - a) @ np.array([0.299, 0.587, 0.114])))
        <= 0.50001
    )
    assert np.array_equal(mixed[0, :2], a[0, :2])
    assert np.array_equal(np.asarray(x), a) and np.array_equal(np.asarray(y), b)
    assert np.array_equal(np.asarray(proof.mix(x, x)), a)
    assert np.mean(abs(mixed.astype(float) - a)) > 1
    with pytest.raises(ValueError):
        proof.mix(x, y.rotate(10).resize((22, 22)))


def test_require_registration_and_one_shared_support(monkeypatch):
    im = Image.new("RGB", (384, 256), "gray")
    sparse = im.copy()
    sparse.paste("white", (0, 0, 320, 256))
    assert proof.scores([im] * 5) == {"aligned": False}
    monkeypatch.setattr(proof.color, "_registered", lambda _: True)
    assert "ab" not in proof.scores([im] * 4 + [sparse])
    assert proof.scores([im] * 5)["ab"] == dict.fromkeys(proof.VIEWS[1:], 0.0)
    assert proof.scores([im] * 4 + [im.rotate(90, expand=True)]) == {"aligned": False}


@pytest.mark.parametrize(
    "change",
    [
        {"iso": 100},
        {"blink_patch": True},
        {"inbound_json": "{}"},
        {"preview_only": True},
    ],
)
def test_nonfixtures_fail_before_camera_raw(change):
    frame = {"path": "photo.ARW", "iso": 80, **change}
    engine = SimpleNamespace(
        get_frame=lambda _: frame, prediction=lambda _: {"sliders": []}
    )
    with pytest.raises(ValueError, match="isolated"):
        proof.compare(engine, "test")
