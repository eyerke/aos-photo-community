"""Offline comparison must withhold uncertain evidence and keep paths private."""
import json
import runpy
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image


@pytest.fixture
def audit(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    return runpy.run_path(
        str(Path(__file__).resolve().parents[2] / "scripts/benchmark-gallery-finish.py")
    )


def sample(seed):
    rng = np.random.default_rng(seed)
    image = Image.fromarray(rng.integers(20, 190, (45, 60, 3), dtype=np.uint8))
    return image.resize((240, 180))


def test_match_renumbered_reject_burst_in_either_direction(audit):
    match = audit["reciprocal_matches"]
    a, b, c = map(sample, range(3))
    assert [(i, j) for i, j, *_ in match([a, b, c], [c, a, b])] == [
        (0, 1), (1, 2), (2, 0)
    ]
    for left, right in [([a, b, c], [a, a, c]), ([a, a, c], [a, b, c])]:
        assert [(i, j) for i, j, *_ in match(left, right)] == [(2, 2)]
    assert not match([a], [a])
    assert not match([a, b], [Image.new("L", a.size)] * 2)


def triplet(folder, seed, favorite):
    row = {"favorite": favorite}
    photo = sample(seed)
    for view, shift in zip(("start", "edit", "finish"), (30, 5, 0)):
        path = folder / f"private-{seed}-{view}.png"
        photo.point(lambda v: v + shift).save(path)
        row[view] = str(path)
    return row


def test_report_paired_tails_failures_and_privacy(audit, tmp_path):
    rows = [triplet(tmp_path, i, i == 0) for i in range(5)]
    reverse = rows[1]
    reverse["start"], reverse["edit"] = reverse["edit"], reverse["start"]
    Path(rows[2]["finish"]).unlink()
    sample(8).rotate(90, expand=True).save(rows[3]["edit"])
    sample(9).save(rows[4]["finish"])
    report = audit["benchmark"](rows)
    assert "private" not in json.dumps(report)
    all_rows = report["all"]
    assert all_rows["status"] == {
        "direct": 2, "unreadable": 1, "aspect": 1, "unaligned": 1
    }
    assert all_rows["closer"] == all_rows["farther"] == 1
    assert all_rows["assumed_srgb"] == 2
    assert all_rows["edit"]["p90"] > all_rows["edit"]["median"]
    assert report["favorites"]["closer"] == report["favorites"]["total"] == 1


def test_no_invented_metrics_or_repeated_pairs(audit, tmp_path):
    row = triplet(tmp_path, 1, False)
    assert audit["benchmark"]([row])["favorites"] == dict(total=0, measured=0, status={})
    for bad in ([], [row, row], [dict(row, favorite=1)], [dict(row, start="relative")]):
        with pytest.raises(ValueError):
            audit["benchmark"](bad)


def test_paired_gallery_keeps_weak_evidence_and_misses_visible(audit, tmp_path):
    rows = []
    for i, shift in enumerate((0, 40, 0, 30, 0)):
        row = triplet(tmp_path, i, i == 0)
        alt = tmp_path / f"trial-{i}.png"
        sample(i).point(lambda v: v + shift).save(alt)
        rows.append(dict(row, alternative=str(alt), flagged=i in (0, 1, 4)))
    Path(rows[3]["alternative"]).unlink()
    rows[4].update(finish=None, favorite=None)
    report = audit["benchmark"](rows)
    assert "private" not in json.dumps(report)
    trial = report["trial"]
    assert report["all"]["measured"] == trial["all"]["measured"] == 3
    assert trial["flagged"]["total"] == 3
    assert trial["flagged"]["status"]["unmatched"] == 1
    assert trial["flagged"]["farther"] == trial["flagged"]["closer"] == 1
    assert trial["unflagged"]["closer"] == trial["unflagged"]["status"]["unreadable"] == 1
    assert trial["favorites"]["alternative"]["median"] == 0
    assert trial["favorites"]["edit_light"]["median"] > 0
    assert trial["favorites"]["alternative_warmth"]["median"] == 0


def test_paired_gallery_rejects_partial_or_aliased_inputs(audit, tmp_path):
    row = triplet(tmp_path, 1, False)
    alt = str(tmp_path / "alternative.png")
    for changes in [
        {"alternative": alt}, {"flagged": False},
        {"alternative": row["edit"], "flagged": False},
        {"alternative": alt, "flagged": False, "finish": None},
    ]:
        with pytest.raises(ValueError):
            audit["benchmark"]([dict(row, **changes)])


def test_detail_votes_withhold_ambiguous_and_duplicate_candidates(audit):
    choose = audit["detail_matches"]
    assert choose(np.array([[60, 20, 3], [4, 45, 6], [12, 5, 19]])) == [(0, 0), (1, 1)]
    assert not choose(np.array([[80, 75], [30, 0]]))
    assert not choose(np.array([[80, 30], [75, 0]]))
    assert not choose(np.array([[100]]))


def test_crop_trial_uses_common_geometry_and_rejects_moved_subjects(audit, tmp_path):
    # Known 10% trim on all four edges. A four-way comparison may not
    # independently reposition one white balance to improve its score.
    image = sample(42).resize((512, 384))
    row = {}
    for key, shift in [("start", 20), ("edit", 15), ("alternative", 0), ("finish", 0)]:
        source = image.point(lambda v: v + shift)
        if key == "finish":
            source = source.crop((51, 38, 461, 346))
        path = tmp_path / (key + ".png")
        source.save(path)
        row[key] = str(path)
    assert audit["compare"](row)["status"] == "unaligned"
    result = audit["crop_trial"](row)
    assert result["status"] == "crop"
    assert result["alternative"] < 2 < result["edit"]
    # Same setting with a different subject can still pass global correlation.
    changed = image.copy()
    changed.paste(image.crop((204, 153, 254, 190)).point(lambda v: 210 - v), (204, 153))
    changed.save(row["alternative"])
    assert audit["crop_trial"](row)["status"] == "local_mismatch"
    sample(88).resize(image.size).save(row["alternative"])
    assert audit["crop_trial"](row)["status"] == "structure_failed"
    image.rotate(90, expand=True).save(row["alternative"])
    assert audit["crop_trial"](row)["status"] == "inconsistent"
    image.save(row["alternative"])
    Image.new("RGB", image.size).save(row["finish"])
    assert audit["crop_trial"](row)["status"] == "featureless"


def test_detail_proposals_recover_reordered_crops_without_edit_pixels(audit):
    a, b = (sample(i).resize((512, 384)) for i in (4, 8))
    assert audit["detail_proposals"]([a, b], [b.crop((60, 40, 450, 342)), a]) == [(0, 1), (1, 0)]
    assert not audit["detail_proposals"]([a, b], [a, a])
    assert not audit["detail_proposals"]([a, b], [])
