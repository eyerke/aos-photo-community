"""YuNet is the MIT CPU face detector used when MediaPipe is absent."""

import numpy as np

from aos_engine.faces import detect_faces, faces_from_boxes, yunet_path


def test_yunet_weights_are_the_mit_opencv_zoo_file():
    path = yunet_path()
    assert path.is_file()
    assert path.stat().st_size > 100_000
    license_text = (path.parent / "YUNET-LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Shiqi Yu" in license_text


def test_blank_frame_returns_no_faces_not_a_missing_backend():
    image = np.zeros((180, 240, 3), dtype=np.uint8)
    found = detect_faces(image)
    assert found == []


def test_yunet_eye_points_move_the_mesh_off_the_box_defaults():
    canvas = np.full((120, 120, 3), 200, dtype=np.uint8)
    canvas[40:50, 34:46] = 20
    canvas[40:50, 74:86] = 20
    boxed = faces_from_boxes(canvas, [(20, 16, 80, 90)])
    eyed = faces_from_boxes(canvas, [(20, 16, 80, 90)], eyes=[((40.0, 45.0), (80.0, 45.0))])
    assert boxed[0].landmarks[33, 0] != eyed[0].landmarks[33, 0]
    assert abs(float(eyed[0].landmarks[33, 0]) - 40.0) < 12
