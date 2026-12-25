"""The backlit exposure loss pulls too-bright predictions harder than too-dark ones."""

import numpy as np

from scripts.slider_cycle import exposure_high_grad, exposure_row_hot


def test_over_bright_high_key_rows_get_the_extra_penalty():
    residual = np.array([0.2, 0.2, -0.2, 0.8], dtype=np.float64)
    hot = np.array([True, False, True, True])
    grad, hess = exposure_high_grad(residual, hot, alpha=0.5, penalty=3.0)
    assert abs(grad[0] - 0.6) < 1e-9
    assert abs(hess[0] - 3.0) < 1e-9
    assert abs(grad[1] - 0.2) < 1e-9
    assert abs(hess[1] - 1.0) < 1e-9
    assert abs(grad[2] - (-0.2)) < 1e-9
    assert abs(hess[2] - 1.0) < 1e-9
    # Past the Huber width the gradient is alpha, then times the penalty.
    assert abs(grad[3] - 1.5) < 1e-9


def test_hot_rows_are_backlit_or_high_key():
    data = {
        "clip_hi": np.array([0.02, 0.0, 0.0, 0.02]),
        "clip_lo": np.array([0.03, 0.03, 0.0, 0.0]),
        "scene": np.array([0.6, 0.6, 0.2, 0.2]),
        "luma": np.array([0.3, 0.7, 0.4, 0.4]),
    }
    hot = exposure_row_hot(data, np.array([0, 1, 2, 3]))
    assert hot.tolist() == [True, True, False, False]
