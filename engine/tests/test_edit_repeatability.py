"""A display name is not a lighting measurement. Keep real profile contracts separate."""

import hashlib
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from aos_engine.brains import shipped_brain_dir
from aos_engine.service import Engine, _edit_catalog_signal
from aos_engine.xmp import read_lightroom_sidecar


@pytest.mark.parametrize(
    "name", ["Study", "Check", "sample_wedding", "sample_portrait", "東京"]
)
def test_only_bundled_editor_uses_missing_catalog(name, tmp_path):
    version = "lgbm-personal-catalog-1.227.0"
    bundled = SimpleNamespace(dir=shipped_brain_dir(), version=version)
    assert _edit_catalog_signal(bundled, name) == ""
    # A version label alone must never change a personal model's feature contract.
    for other in (
        SimpleNamespace(dir=tmp_path, version=version),
        SimpleNamespace(dir=shipped_brain_dir(), version="other"),
        SimpleNamespace(version="legacy"),
    ):
        assert _edit_catalog_signal(other, name) == name


def test_edit_and_staged_xmp_are_independent_of_title(data_root):
    fixture = Path(__file__).resolve().parents[2] / "tests/fixtures/raws/sample-shoot"
    folder = data_root / "photos"
    folder.mkdir()
    for name in ("a7iii-dsc0009.ARW", "a7rii-12bit-compressed.ARW"):
        shutil.copyfile(fixture / name, folder / name)

    engine = Engine(data_root)
    version = engine.brain().version

    def run(sid, pinned):
        job = engine.create_job("edit", sid)["id"]
        result = engine.edit(
            sid, "ey", None, job, profile_version=version if pinned else None
        )
        engine.finish_job(job, result)
        packets = engine.write_xmp(sid, beside=False)
        assert len(packets["files"]) == 2
        settings = {
            Path(p).stem: read_lightroom_sidecar(Path(p), include_detail=True)
            for p in packets["files"]
        }
        values = {}
        for frame in engine.list_frames(sid):
            prediction = engine.prediction(frame["id"])
            saved = settings[Path(frame["filename"]).stem]
            assert "Exposure2012" in saved["sliders"]
            values[frame["filename"]] = (
                {s["name"]: s["value"] for s in prediction["sliders"]},
                hashlib.sha256(Path(prediction["after_path"]).read_bytes()).hexdigest(),
                saved["sliders"],
                saved["crop_sliders"],
            )
        return values

    job = engine.create_job("import")["id"]
    imported = engine.import_folder(str(folder), "Study", job)
    engine.finish_job(job, imported)
    sid = imported["shoot_id"]
    first = run(sid, False)
    engine.db.execute("UPDATE shoots SET name=? WHERE id=?", ("sample_wedding", sid))
    assert run(sid, True) == first
    assert not list(folder.glob("*.[xX][mM][pP]"))
