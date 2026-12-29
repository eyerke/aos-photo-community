import numpy as np

from aos_engine.raw_decode import _repair_sony_white


def test_neutralize_only_false_magenta_at_sensor_white():
    camera = np.full((259, 5, 3), 65535, np.uint16)
    camera[:, 1, 1] = 19000  # actual magenta light
    camera[:, 2] = [39000, 64000, 58000]
    camera[:, 3] = 63000
    linear = np.full(camera.shape, [1.90, .07, 3.53], np.float32)
    linear[:, 4] = [1.2, 1., 1.9]
    original = linear.copy()
    _repair_sony_white(camera, linear)
    np.testing.assert_allclose(linear[:, 0], 3.53)
    np.testing.assert_array_equal(linear[:, [1, 2, 4]], original[:, [1, 2, 4]])
    assert np.all(linear[:, 3, 1] > original[:, 3, 1])
    assert np.all(linear[:, 3, 1] < linear[:, 0, 1])
    np.testing.assert_array_equal(linear[0], linear[-1])
