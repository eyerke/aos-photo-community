from types import SimpleNamespace

import pytest
from PIL import Image

from aos_engine import studio_proof_regions as proof


def face(x, y, width, height, roll=0):
    return SimpleNamespace(bbox=(x, y, width, height), roll=roll)


@pytest.fixture
def detect(monkeypatch):
    def run(passes, existing=()):
        primary = None if existing is None else list(existing)
        monkeypatch.setattr(proof.studio_face_light, "regions", lambda _: primary)
        source = iter(passes)
        monkeypatch.setattr(
            proof.studio_sight.faces, "_vision_faces", lambda _: next(source)
        )
        return proof.regions(Image.new("RGB", (1200, 800)))

    return run


def test_profile_consensus_reprojects_and_preserves_existing_order(detect):
    original = {"left": 0.04, "top": 0.3, "right": 0.14, "bottom": 0.45}
    keep = face(0.04, 0.3, 0.1, 0.15)
    result = detect(
        [
            [keep, face(0.5, 0.1, 0.1, 0.15, 60)],
            [face(0.86, 0.3, 0.1, 0.15), face(0.4, 0.1, 0.1, 0.15, -60)],
            [face(0.1, 0.4, 0.15, 0.1, 150)],
        ],
        [original],
    )
    assert result[0] == original and len(result) == 2
    assert result[1] == pytest.approx(
        {"left": 0.5, "top": 0.1, "right": 0.6, "bottom": 0.25}
    )


def test_mirror_and_rotated_view_only(detect):
    assert detect([None, [face(0.6, 0.3, 0.15, 0.2)], [face(0.3, 0.6, 0.2, 0.15, 90)]])[
        0
    ] == pytest.approx({"left": 0.25, "top": 0.3, "right": 0.4, "bottom": 0.5})


def test_no_evidence_is_not_a_face(detect):
    assert detect([], None) is None
    assert detect([None, None, None]) == []
    assert detect([[face(0.3, 0.4, 0.1, 0.15)] * 2, [], []]) == []
    assert detect([[face(0.3, 0.4, 0.1, 0.15)], [face(0.2, 0.4, 0.1, 0.15)], []]) == []


@pytest.mark.parametrize(
    "x,w,h,roll",
    [
        (0, 0.2, 0.2, 0),
        (0.4, 0.01, 0.02, 0),
        (0.4, 0.2, 0.2, 180),
        (0.4, 0.2, 0.2, float("nan")),
    ],
)
def test_refuse_unreliable_regions(detect, x, w, h, roll):
    assert (
        detect([[face(x, 0.3, w, h, roll)], [face(1 - x - w, 0.3, w, h, roll)], []])
        == []
    )


def test_reordered_observations_do_not_swap_the_two_subjects(detect):
    upright = [face(0.1, 0.25, 0.1, 0.15), face(0.45, 0.2, 0.12, 0.19)]
    mirror = [face(0.8, 0.25, 0.1, 0.15), face(0.43, 0.2, 0.12, 0.19)]
    first = detect([upright, mirror, None])
    second = detect([upright[::-1], mirror[::-1], None])
    assert len(first) == 2 and first == second
