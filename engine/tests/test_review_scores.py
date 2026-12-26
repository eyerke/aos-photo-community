from pathlib import Path
import json
import runpy

from PIL import Image
import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
cull = runpy.run_path(str(SCRIPTS / "score-culling.py"))["score"]
build = runpy.run_path(str(SCRIPTS / "blind-review.py"))["build"]
edit = runpy.run_path(str(SCRIPTS / "score-review.py"))["score"]
LABELS = [{"id":"a", "label":"must"}, {"id":"b", "label":"acceptable", "moment":"rings"},
          {"id":"c", "label":"reject", "moment":"rings"}]


def test_unusable_frame_does_not_cover_a_required_moment():
    result = cull(LABELS, ["a","b"], ["a","c"])
    assert result["candidate"]["must_recall"] == 1
    assert not result["candidate"]["missed_moments"]
    assert result["reference"]["false_keeps"] == 1
    assert result["reference"]["missed_moments"] == ["rings"]


@pytest.mark.parametrize("selection", [["a"], ["a","a"], ["b","missing"], []])
def test_no_silent_changes_to_selection(selection):
    with pytest.raises(ValueError):
        cull(LABELS, ["a","b"], selection)


def test_masked_failures_and_partial_face(tmp_path):
    a, b, out = (tmp_path / n for n in "abc")
    a.mkdir()
    b.mkdir()
    for folder in (a, b):
        Image.new("RGB", (20, 20)).save(folder / "ok.jpg")
    Image.new("RGB", (20, 20)).save(a / "bad.jpg")
    (b / "bad.jpg").write_bytes(b"incomplete")
    build(a, b, out, ["ok.jpg", "bad.jpg", "missing.jpg"],
          {"ok.jpg":{"faces":[{"main":True, "bbox":[.75, 0, .5, .5]}]}})
    key = json.loads((out / "key.json").read_text())
    html = (out / "Review/index.html").read_text()
    assert "ok.jpg" not in html and "[0.75, 0, 0.25, 0.5]" in html
    report = edit(key, {"session":key["session"], "votes":{}, "total":1})
    assert report["expected"] == 3 and report["totals"]["missing"] == 1
    assert report["render_failures"] == [
        {"file":"bad.jpg", "failed":["reference"]},
        {"file":"missing.jpg", "failed":["candidate", "reference"]},
    ]
    assert "wilson_95" not in report
