"""The saved-story benchmark checks proofs before counting and shares only totals."""

import hashlib
import json
import runpy
import sys
from pathlib import Path

import pytest
from aos_engine import studio_sight
from PIL import Image


@pytest.fixture
def audit(monkeypatch):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    return runpy.run_path(
        str(
            Path(__file__).resolve().parents[2] / "scripts/benchmark-studio-lighting.py"
        )
    )


def test_saved_story_region_counts_do_not_leak_proof_or_frame_data(
    audit, tmp_path, monkeypatch
):
    photo = tmp_path / "draft.jpg"
    Image.new("RGB", (300, 240), "gray").save(photo)
    key = hashlib.sha256(photo.read_bytes()).hexdigest()
    target = photo.rename(tmp_path / ("proof-" + key + ".jpg"))
    (tmp_path / "story.json").write_text(
        json.dumps(
            {
                "selected": ["private-photo"],
                "candidates": [{"id": "private-photo", "proof": key}],
            }
        )
    )
    parent = {"left": 0.1, "right": 0.9, "top": 0.1, "bottom": 0.9}
    cheek = {"left": 0.2, "right": 0.3, "top": 0.4, "bottom": 0.5}
    data = {
        "areas": [
            {"label": "Face", "kind": "face", "area": parent},
            {"label": "Cheek", "kind": "cheek", "area": cheek},
        ],
        "unavailable": [],
    }
    monkeypatch.setattr(studio_sight, "locate", lambda _: data)

    def run():
        return audit["regions"](audit["proofs"](tmp_path))

    result = run()
    assert result["photos"] == 1 and result["regions"] == {"face": 1, "cheek": 1}
    assert result["wholeImageOnly"] == 0
    assert all(
        s not in json.dumps(result)
        for s in ("left", "right", "private-photo", key, str(tmp_path))
    )
    cheek["left"] = 0.01
    with pytest.raises(ValueError, match="outside"):
        run()
    target.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        run()


def test_count_missing_analysis_as_missing_not_an_all_clear(audit, monkeypatch):
    monkeypatch.setattr(
        studio_sight,
        "locate",
        lambda _: {"areas": [], "unavailable": ["people", "scene"]},
    )
    result = audit["regions"]([Image.new("RGB", (180, 90))])
    assert result["wholeImageOnly"] == 1
    assert result["unavailable"] == {"people": 1, "scene": 1}
    assert not result["photosWithRegion"]
