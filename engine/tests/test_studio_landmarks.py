"""Studio review must find pixels, never infer appearance or move a face between people."""

from types import SimpleNamespace

import numpy as np
import pytest
from aos_engine import studio_landmarks as landmarks
from aos_engine import studio_sight as sight
from PIL import Image

BOX = (0.2, 0.2, 0.15, 0.25)


def outline(box=BOX, shape=(600, 1000)):
    x, y, w, h = box
    height, width = shape

    def points(*pairs):
        return (np.array(pairs) * [w, h] + [x, y]) * [width, height]

    return landmarks.Outline(
        box,
        0.91,
        0,
        0,
        {
            "leftEye": points((0.19, 0.26), (0.3, 0.23), (0.39, 0.26), (0.3, 0.30)),
            "rightEye": points((0.61, 0.26), (0.70, 0.23), (0.81, 0.26), (0.70, 0.30)),
            "nose": points((0.5, 0.32), (0.4, 0.51), (0.5, 0.58), (0.6, 0.51)),
            "outerLips": points((0.32, 0.62), (0.5, 0.64), (0.68, 0.62), (0.5, 0.8)),
            "faceContour": points(
                (0.12, 0.2),
                (0.07, 0.47),
                (0.2, 0.8),
                (0.5, 1),
                (0.8, 0.8),
                (0.93, 0.47),
                (0.88, 0.2),
            ),
        },
    )


def test_estimate_uses_geometry_and_support_not_a_target_tone():
    face = outline()
    matte = np.ones((600, 1000), np.float32)
    patches = [
        landmarks._cheek(face, np.full(matte.shape, n, np.uint8), matte)
        for n in (30, 120, 215)
    ]
    assert patches[0] == patches[1] == patches[2]
    p = patches[0]
    assert 0.275 < p["top"] < p["bottom"] < 0.355
    assert p["right"] < 0.26 or p["left"] > 0.29
    matte[:, :275] = 0
    right = landmarks._cheek(face, np.full(matte.shape, 140, np.uint8), matte)
    assert right["left"] > 0.29
    matte[:, 275:] = 0
    assert not landmarks._cheek(face, np.full(matte.shape, 140, np.uint8), matte)


@pytest.mark.parametrize(
    "reason",
    [
        "tilt",
        "profile",
        "weak",
        "invalid",
        "tiny",
        "texture",
        "nose",
        "mouth",
        "jaw",
        "overlap",
    ],
)
def test_uncertain_landmarks_do_not_guess_a_cheek(reason):
    gray = np.full((600, 1000), 115, np.uint8)
    face = outline()
    if reason == "tilt":
        face.roll = 55
    elif reason == "profile":
        face.yaw = 90
    elif reason == "weak":
        face.quality = 0.77
    elif reason == "invalid":
        face.parts["leftEye"][0, 0] = np.nan
    elif reason == "tiny":
        face = outline((0.2, 0.2, 0.046, 0.075))
    elif reason == "texture":
        gray[::2, :] = 220
    elif reason == "nose":
        face.parts["nose"] = face.parts["faceContour"]
    elif reason == "mouth":
        face.parts["outerLips"][:, 1] -= 50
    elif reason == "jaw":
        face.parts["faceContour"][:, 0] = 247
    else:
        face.parts["rightEye"] = face.parts["leftEye"].copy()
    assert landmarks._cheek(face, gray, np.ones_like(gray)) is None


def test_shifted_matches_cannot_borrow_a_neighbors_cheek(monkeypatch):
    pic = Image.new("RGB", (1000, 600), "gray")
    matte = np.ones((461, 768), np.float32)
    monkeypatch.setattr(landmarks, "_observe", lambda rgb: [outline()])

    def find(boxes):
        return landmarks.refine(pic, matte, boxes, set(), limit=8)[0]

    assert find({5: BOX})[5]
    assert find({5: BOX, 7: (0.25, 0.2, 0.15, 0.25)})[5] is None
    assert find({5: (0.68, 0.2, 0.15, 0.25)}) == {}
    monkeypatch.setattr(landmarks, "_observe", lambda rgb: [outline(), outline()])
    assert find({5: BOX})[5] is None


def test_crop_is_confirmed_in_its_own_coordinates_and_requires_people(monkeypatch):
    pic = Image.new("RGB", (1000, 600), "gray")
    matte = np.zeros((461, 768), np.float32)
    seen = []

    def observe(rgb):
        seen.append(rgb.shape)
        # A 600px crop with left=0 and top=0.
        return [outline((200 / 600, 120 / 600, 0.25, 0.25), rgb.shape[:2])]

    monkeypatch.setattr(landmarks, "_observe", observe)
    candidate = SimpleNamespace(bbox=BOX, roll=0)
    monkeypatch.setattr(
        landmarks.faces, "_yunet_faces", lambda _: [candidate, candidate]
    )
    monkeypatch.setattr(
        landmarks.portrait_regions,
        "person_matte",
        lambda rgb: np.ones(rgb.shape[:2], np.float32),
    )

    def search(tags):
        return landmarks.refine(pic, matte, {}, tags, limit=8)[1]

    assert not search({"statue"}) and not seen
    [(box, patch)] = search({"people"})
    assert box == pytest.approx(BOX) and len(seen) == 1
    assert patch["left"] >= 0.2 and patch["right"] <= 0.35
    monkeypatch.setattr(
        landmarks.portrait_regions,
        "person_matte",
        lambda rgb: np.zeros(rgb.shape[:2], np.float32),
    )
    assert not search({"people"})
    monkeypatch.setattr(landmarks, "_observe", lambda rgb: [])
    assert not search({"people"})


def test_closeup_matches_on_right_side_and_rejects_ambiguity(monkeypatch):
    rgb = np.full((700, 1300, 3), 140, np.uint8)
    candidate = (1100 / 1300, 540 / 700, 60 / 1300, 60 / 700)
    # The bottom-right edge clamps the 420px crop to (880,280).
    matches = [outline((220 / 420, 260 / 420, 60 / 420, 60 / 420), (420, 420))]
    monkeypatch.setattr(landmarks, "_observe", lambda rgb: matches)
    monkeypatch.setattr(
        landmarks.portrait_regions,
        "person_matte",
        lambda rgb: np.ones(rgb.shape[:2], np.float32),
    )
    box, patch = landmarks._close_up(rgb, candidate)
    assert box == pytest.approx(candidate)
    assert patch and patch["left"] > 1100 / 1300 and patch["top"] > 540 / 700
    matches.append(matches[0])
    assert not landmarks._close_up(rgb, candidate)


def test_no_expensive_search_on_small_or_missing_previews_and_crop_work_is_bounded(
    monkeypatch,
):
    calls = []
    monkeypatch.setattr(landmarks, "_close_up", lambda rgb, box: calls.append(box))
    monkeypatch.setattr(
        landmarks.faces,
        "_yunet_faces",
        lambda _: [
            SimpleNamespace(bbox=(i * 0.08, 0.3, 0.06, 0.12), roll=0) for i in range(10)
        ],
    )
    matte = np.ones((384, 768), np.float32)
    for size, support in [((768, 384), matte), ((1000, 500), None)]:
        assert landmarks.refine(
            Image.new("RGB", size), support, {}, {"people"}, limit=8
        ) == ({}, [])
    assert not calls
    assert not list(landmarks._missed(np.zeros((500, 1000, 3), np.uint8), [], 8))
    assert len(calls) == 3


def test_no_synthetic_eye_patch_or_fallback_after_contradiction(monkeypatch):
    pic = Image.new("RGB", (1000, 600), "gray")
    f = SimpleNamespace(bbox=BOX, backend="opencv", landmarks=np.zeros((478, 3)))
    for indices, x in [(sight.faces.LEFT_EYE, 188), (sight.faces.RIGHT_EYE, 234)]:
        f.landmarks[list(indices), :2] = [x, 125]
    monkeypatch.setattr(sight.faces, "detect_faces", lambda _: [f])
    monkeypatch.setattr(
        sight.portrait_regions,
        "person_matte",
        lambda rgb: np.ones(rgb.shape[:2], np.float32),
    )
    monkeypatch.setattr(sight, "_scene", lambda _: set())

    def missing(*args, **kwargs):
        raise RuntimeError("Unavailable")

    monkeypatch.setattr(landmarks, "refine", missing)

    def kinds():
        return [row["kind"] for row in sight.locate(pic)["areas"]]

    assert kinds() == ["face"]
    f.backend = "vision"
    assert kinds() == ["face", "cheek"]
    monkeypatch.setattr(landmarks, "refine", lambda *a, **kw: ({0: None}, []))
    assert kinds() == ["face"]


@pytest.mark.parametrize("blurred", [False, True])
def test_an_even_patch_intersecting_a_thin_rim_is_skipped(blurred):
    face = outline()
    matte = np.ones((600, 1000), np.float32)
    gray = np.full(matte.shape, 120, np.uint8)
    # Each plausible sample has modest overall deviation but spans one or
    # more narrow dark lines. The soft case has no sharp 44-level edge.
    for center in range(159, 226, 12):
        if blurred:
            for offset, amount in enumerate((30, 27, 22, 11, 5, 2)):
                gray[center + offset, :] = gray[center - offset, :] = 120 - amount
        else:
            gray[center, :] = 66
    assert gray[165:186, 235:256].std() < 27
    assert landmarks._cheek(face, gray, matte) is None
    gray[:, 275:] = 122
    clean = landmarks._cheek(face, gray, matte)
    assert clean and clean["left"] > 0.29


def test_confirmed_additions_preserve_face_and_cheek_pairing_after_sort():
    rgb = np.full((320, 480, 3), 125, np.uint8)
    right = (0.65, 0.3, 0.15, 0.25)
    left = (0.1, 0.3, 0.15, 0.25)

    def sample(l):
        return {"left": l, "right": l + 0.035, "top": 0.4, "bottom": 0.46}

    rows = sight._candidates(
        rgb, [right], None, set(), (), {0: sample(0.68)}, [(left, sample(0.13))]
    )
    assert [(r["label"], r["area"]["left"]) for r in rows] == [
        ("Face 1", 0.1),
        ("Face 2", 0.65),
        ("Cheek 1", 0.13),
        ("Cheek 2", 0.68),
    ]


def test_detail_reads_never_escape_the_preview_resolution(monkeypatch):
    image = Image.new("RGB", (2000, 3000), "gray")
    observed = []

    def only_once(rgb):
        observed.append(rgb.shape)
        return []

    monkeypatch.setattr(landmarks, "_observe", only_once)
    before = np.ones((768, 512), np.float32)
    assert landmarks.refine(image, before, {0: BOX}, set(), limit=8) == ({}, [])
    assert observed == [(1440, 960, 3)] and np.all(before == 1)


def test_review_map_pairs_sparse_samples_and_ranks_only_proposal_detail_risks():
    from aos_engine.studio_critique import _review_map

    def row(label, *, clipped=False, compressed=False):
        return {
            "label": label,
            "kind": label.split()[0].lower(),
            "proposed": {
                "after": 210,
                "before": 100,
                "colorShift": 22,
                "edges": [{"was": 1, "now": 18, "channel": "RGB"}] if clipped else [],
                "compressed": compressed,
                "spreadBefore": 45,
                "spreadAfter": 13,
            },
        }

    frame = [
        row("Whole photo"),
        row("Face 1", compressed=True),
        row("Face 2"),
        row("Face 3"),
        row("Cheek 2", clipped=True),
        row("Light fabric", clipped=True),
    ]
    assert _review_map(frame) == {
        "people": [
            {"face": 1, "cheek": None},
            {"face": 2, "cheek": 4},
            {"face": 3, "cheek": None},
        ],
        "detailRisks": [4, 1, 5],
    }
    assert _review_map([frame[0]]) == {"people": [], "detailRisks": []}
