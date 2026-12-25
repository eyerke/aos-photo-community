"""The cull trainer waits for labeled shoots and will not replace the live ranker."""

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]
SCRIPT = ENGINE / "scripts" / "train_cull_ranker.py"


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ENGINE) + os.pathsep + env.get("PYTHONPATH", "")
    env.pop("AOS_CULL_LABELED_CSV", None)
    env.pop("AOS_CULL_CANDIDATE", None)
    env.pop("AOS_CULL_FEATURE_DIR", None)
    env.pop("AOS_CULL_ARW_EXIF", None)
    env.pop("AOS_CULL_JPG_EXIF", None)
    return env


def _run(args: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=ENGINE,
        env=env or _env(),
        capture_output=True,
        text=True,
        check=False,
    )


def _write_labels(path: Path, *, extra_review: bool = True) -> None:
    header = ["shoot", "cull_label", "capture_hour", "error", *(f"packed_{index}" for index in range(76))]
    labels = ["delivered", "rejected", "kept", "undelivered"] * 2
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        for index, label in enumerate(labels):
            row = {name: "0" for name in header}
            row["shoot"] = "north-shore"
            row["cull_label"] = label
            row["capture_hour"] = "10"
            row["error"] = ""
            row["packed_0"] = str(index)
            row["packed_16"] = "1"
            writer.writerow(row)
        if extra_review:
            row = {name: "0" for name in header}
            row["shoot"] = "infant-session"
            row["cull_label"] = "delivered"
            row["capture_hour"] = "10"
            row["error"] = ""
            row["packed_16"] = "1"
            writer.writerow(row)


def test_trainer_exits_when_labels_are_not_mounted():
    result = _run([])
    assert result.returncode == 2
    assert "not mounted" in result.stderr
    missing = _run(["--labels", "/tmp/aos-labeled-shoots-not-here.csv"])
    assert missing.returncode == 2
    assert "not mounted" in missing.stderr


def test_trainer_refuses_the_live_ranker_name(tmp_path: Path):
    labels = tmp_path / "labels.csv"
    _write_labels(labels, extra_review=False)
    dest = tmp_path / "cull_lambdarank.txt"
    result = _run(["--labels", str(labels), "--write", str(dest)])
    assert result.returncode != 0
    assert "Refusing" in result.stderr
    assert not dest.exists()


def test_trainer_writes_a_candidate_from_synthetic_labels(tmp_path: Path):
    labels = tmp_path / "labels.csv"
    _write_labels(labels)
    dest = tmp_path / "cull_ranker_candidate.txt"
    result = _run(["--labels", str(labels), "--write", str(dest)])
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["graded_rows"] == 8
    assert report["review_only_rows_excluded"] == 1
    assert report["groups"] == 1
    assert report["live_ranker_untouched"] is True
    assert dest.is_file()
    assert dest.name != "cull_lambdarank.txt"
    from aos_engine.train import load_booster

    booster = load_booster(dest)
    assert booster.num_feature() > 0


def test_mac_mode_exits_when_the_feature_directory_is_empty(tmp_path: Path):
    report = tmp_path / "cull-mac.json"
    dest = tmp_path / "cull_ranker_candidate.txt"
    empty = tmp_path / "features"
    empty.mkdir()
    result = _run(["--features", str(empty), "--report", str(report), "--write", str(dest)])
    assert result.returncode == 2
    assert "feat-" in result.stderr
    assert not report.exists()
    assert not dest.exists()
    missing = tmp_path / "not-a-directory"
    absent = _run(["--features", str(missing), "--report", str(report)])
    assert absent.returncode == 2
    assert not report.exists()


def test_mac_mode_exits_when_the_grade_tables_are_missing(tmp_path: Path):
    features = tmp_path / "features"
    features.mkdir()
    (features / "feat-sample_labeled_b-01.csv").write_text("path,stem\n/shoot/A.ARW,A\n", encoding="utf-8")
    report = tmp_path / "cull-mac.json"
    dest = tmp_path / "cull_ranker_candidate.txt"
    result = _run(
        ["--features", str(features), "--report", str(report), "--write", str(dest)],
    )
    assert result.returncode == 2
    assert "Rebuilt labels" in result.stderr
    assert not report.exists()
    assert not dest.exists()
