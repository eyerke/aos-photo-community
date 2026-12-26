"""Full import → cull → edit → XMP round-trip on the staged shoots.

Skipped when the private testdata store or the fitted brain is absent.
sample_family has no catalog. The other three do. Raws are not modified.
"""

import json
import os
from pathlib import Path

import pytest

from aos_engine.ground_truth import available, shoot_dirs
from aos_engine.train import KEY_SLIDERS
from aos_engine.xmp import slider_mismatches

TOKEN = {"Authorization": "Bearer test-token"}
BRAIN = Path(os.environ.get("AOS_PERSONAL_BRAIN", "/tmp/aos-personal-brain"))
REPORT = Path("/opt/cursor/artifacts/testdata-e2e-report.json")


def _wait(client, job_id: str, timeout: float = 900) -> dict:
    import time

    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        if last.get("status") in {"done", "error", "cancelled"}:
            return last
        time.sleep(0.5)
    raise AssertionError(f"job timed out: {last}")


def _output_dir(tmp_path):
    keep = os.environ.get("AOS_E2E_DATA")
    if not keep:
        return tmp_path
    data = Path(keep)
    try:
        data.mkdir(parents=True, mode=0o700, exist_ok=False)
    except FileExistsError as exc:
        raise FileExistsError("Choose a new, unused AOS_E2E_DATA path") from exc
    return data


def test_persistent_output_never_replaces_existing_data(tmp_path, monkeypatch):
    monkeypatch.delenv("AOS_E2E_DATA", raising=False)
    assert _output_dir(tmp_path) == tmp_path
    output = tmp_path / "runs" / "review"
    monkeypatch.setenv("AOS_E2E_DATA", str(output))
    assert _output_dir(tmp_path) == output
    original = output / "original.raw"
    original.write_bytes(b"untouched")
    with pytest.raises(FileExistsError, match="AOS_E2E_DATA"):
        _output_dir(tmp_path)
    assert original.read_bytes() == b"untouched"


@pytest.fixture()
def live(tmp_path, monkeypatch):
    if not available():
        pytest.skip("testdata store is not mounted")
    if not (BRAIN / "manifest.json").exists():
        pytest.skip("real brain has not been fit")
    data = _output_dir(tmp_path)
    monkeypatch.setenv("AOS_BRAIN_DIR", str(BRAIN))
    monkeypatch.setenv("AOS_ENGINE_TOKEN", "test-token")
    monkeypatch.setenv("AOS_DATA_DIR", str(data))
    from fastapi.testclient import TestClient

    from aos_engine.api import create_app

    app = create_app(data)
    with TestClient(app) as client:
        yield client


def test_four_shoots_cull_edit_and_xmp_roundtrip(live):
    status = live.get("/status", headers=TOKEN)
    assert status.status_code == 200
    body = status.json()
    manifest = json.loads((BRAIN / "manifest.json").read_text(encoding="utf-8"))
    assert body["model"] == manifest["version"]
    assert body["training"]["data_source"] == "personal-lightroom"
    assert body["pairing_gate"] is False

    report = []
    for label, folder in shoot_dirs():
        created = live.post("/shoots", headers=TOKEN, json={"path": str(folder), "name": label})
        assert created.status_code == 200, created.text
        job = _wait(live, created.json()["job_id"])
        assert job["status"] == "done", job
        result = job["result"]
        shoot_id = result["shoot_id"]
        frames = live.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]
        assert frames, label
        assert all(not frame["preview_only"] for frame in frames)
        raw_sizes = {frame["filename"]: Path(frame["path"]).stat().st_size for frame in frames}

        culled = live.post(f"/shoots/{shoot_id}/cull", headers=TOKEN, json={"sensitivity": 0.5, "keepers_per_group": 2})
        cull_job = _wait(live, culled.json()["job_id"])
        assert cull_job["status"] == "done", cull_job

        edited = live.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset_id": "ey"})
        edit_job = _wait(live, edited.json()["job_id"], timeout=900)
        assert edit_job["status"] == "done", edit_job

        written = live.post("/write_xmp", headers=TOKEN, json={"shoot_id": shoot_id, "beside": False})
        assert written.status_code == 200, written.text
        payload = written.json()
        assert payload["files_updated"] == len(frames)
        assert payload["failures"] == []

        mismatches = []
        model_version = None
        for frame in live.get(f"/shoots/{shoot_id}/frames", headers=TOKEN).json()["frames"]:
            assert Path(frame["path"]).stat().st_size == raw_sizes[frame["filename"]]
            detail = live.get(f"/frames/{frame['id']}", headers=TOKEN).json()
            pred = detail["prediction"]
            model_version = pred["model_version"]
            sliders = {row["name"]: row["value"] for row in pred["sliders"]}
            match = [path for path in payload["files"] if Path(path).stem == Path(frame["filename"]).stem]
            assert match, frame["filename"]
            written_path = Path(match[0])
            text = written_path.read_text(encoding="utf-8")
            bad = slider_mismatches(text, sliders, KEY_SLIDERS)
            if bad:
                mismatches.append({"file": frame["filename"], "mismatches": bad})
            assert "aos:PredictionId" in text
            beside = Path(frame["path"]).with_suffix(".xmp")
            assert written_path.resolve() != beside.resolve()
            if beside.exists():
                original = beside.read_text(encoding="utf-8", errors="ignore")
                assert "aos:PredictionId" not in original

        assert mismatches == [], mismatches
        report.append(
            {
                "shoot": label,
                "folder": str(folder),
                "frames": len(frames),
                "catalog": label != "sample_family",
                "imported": result["imported"],
                "keepers": cull_job["result"]["keepers"],
                "rejects": cull_job["result"]["rejects"],
                "xmp": payload["files_updated"],
                "xmp_roundtrip": "matched",
                "model": model_version,
            }
        )

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert [row["shoot"] for row in report] == ["sample_wedding", "sample_portrait", "sample_shoot", "sample_family"]
    assert report[-1]["catalog"] is False
