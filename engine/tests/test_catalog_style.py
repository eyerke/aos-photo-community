import sqlite3
from pathlib import Path

import pytest

from aos_engine.catalog import CatalogError
from aos_engine.catalog_style import scan
from aos_engine.personal_style import train_personal


def make_catalog(root, original=None):
    catalog = root / "test.lrcat"
    with sqlite3.connect(catalog) as db:
        db.executescript("""
            CREATE TABLE Adobe_images (id_local INT, captureTime TEXT, rating INT, pick INT, fileFormat TEXT, rootFile INT, masterImage INT);
            CREATE TABLE AgLibraryFile (id_local INT, folder INT, baseName TEXT, extension TEXT);
            CREATE TABLE AgLibraryFolder (id_local INT, rootFolder INT, pathFromRoot TEXT);
            CREATE TABLE AgLibraryRootFolder (id_local INT, absolutePath TEXT);
            CREATE TABLE AgHarvestedExifMetadata (image INT, cameraModelRef INT, lensRef INT);
            CREATE TABLE AgInternedExifCameraModel (id_local INT, value TEXT);
            CREATE TABLE AgInternedExifLens (id_local INT, value TEXT);
            CREATE TABLE Adobe_imageDevelopSettings (image INT, text TEXT, processVersion TEXT, whiteBalance TEXT);
            INSERT INTO AgLibraryFolder VALUES (1,1,'train/'), (2,1,'validate/');
        """)
        db.execute("INSERT INTO AgLibraryRootFolder VALUES(1,?)", (str(root),))
        for i in range(12):
            folder = 1 if i<9 else 2
            path = root / ("train" if folder==1 else "validate") / f"{i}.ARW"
            path.parent.mkdir(exist_ok=True)
            if i!=11:
                if original:
                    import shutil
                    shutil.copyfile(original,path)
                with path.open("ab") as f:
                    f.write(bytes([0 if i==9 else i]))
            db.execute("INSERT INTO Adobe_images VALUES(?,NULL,5,1,'RAW',?,?)",(i,i,1 if i==10 else None))
            db.execute("INSERT INTO AgLibraryFile VALUES(?,?,?,'ARW')",(i,folder,str(i)))
            db.execute("INSERT INTO Adobe_imageDevelopSettings VALUES(?,?,NULL,NULL)",
                       (i, "s = { Exposure2012 = 0.5, Temperature = 5100, Contrast2012 = 12, }"))
    return catalog


def test_catalog_training_isolated(tmp_path, monkeypatch):
    from aos_engine import personal_style
    monkeypatch.setattr(personal_style, "_features", lambda *args: ([0.0]*16,{},5000,0,True))
    catalog = make_catalog(tmp_path)
    original = catalog.read_bytes()
    report, _ = scan(catalog)
    assert report["eligible"] == 10 and report["skipped"] == 1
    dest = tmp_path/"model"
    result = train_personal(catalog,dest,revision=report["revision"],holdout=str(tmp_path/"validate"))
    assert result["rows_used_for_sliders"] == 8
    assert result["validation"]["count"] == 1
    assert result["validation"]["errors"]["Exposure2012"]["mae"] < .01
    assert catalog.read_bytes() == original and not list(tmp_path.rglob("*.xmp"))
    before = (dest/"manifest.json").read_bytes()
    (tmp_path/"train/0.ARW").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        train_personal(catalog,dest,revision=report["revision"])
    assert (dest/"manifest.json").read_bytes() == before
    Path(str(catalog)+".lock").touch()
    with pytest.raises(CatalogError):
        scan(catalog)


def test_switch_retrain_restart_and_failed_save(tmp_path, monkeypatch):
    from aos_engine import personal_style, profile_store
    from aos_engine.service import Engine

    monkeypatch.delenv("AOS_BRAIN_DIR", raising=False)
    monkeypatch.setattr(personal_style, "_features", lambda *args: ([0.0]*16, {}, 5000, 0, True))
    catalog = make_catalog(tmp_path)
    root = tmp_path / "studio"
    engine = Engine(root)

    def train():
        return engine.train_personal_style(str(catalog), revision=scan(catalog)[0]["revision"])

    def exposure(service):
        return service.brain().predict_sliders([0.0]*16, {})["Exposure2012"]

    first = train()
    engine.activate_personal_style("personal")
    assert exposure(engine) == pytest.approx(.5, abs=.01)
    with sqlite3.connect(catalog) as db:
        db.execute("UPDATE Adobe_imageDevelopSettings SET text=replace(text,'0.5','-0.25')")
    second = train()
    assert second["version"] != first["version"]
    trial = engine._edit_brain(second["version"])
    assert trial.predict_sliders([0.0]*16, {})["Exposure2012"] == pytest.approx(-.25, abs=.01)
    assert exposure(engine) == pytest.approx(.5, abs=.01)
    with pytest.raises(RuntimeError, match="profile changed"):
        engine._edit_brain("no-longer-available")
    assert engine.personal_style_status()["active"] == "previous"
    assert exposure(Engine(root)) == pytest.approx(.5, abs=.01)
    engine.activate_personal_style("personal")
    assert exposure(engine) == pytest.approx(-.25, abs=.01)
    engine.activate_personal_style("previous")
    train()
    assert exposure(Engine(root)) == pytest.approx(.5, abs=.01)
    state = profile_store.read(root)
    with monkeypatch.context() as patch:
        def fail(*args):
            raise OSError("Disk full")
        patch.setattr(Path, "replace", fail)
        with pytest.raises(OSError):
            engine.activate_personal_style("personal")
    assert state == profile_store.read(root)
    assert exposure(engine) == pytest.approx(.5, abs=.01)
    (root / "models" / state["personal"] / "Temperature.txt").unlink()
    with pytest.raises(RuntimeError, match="unchanged"):
        engine.activate_personal_style("personal")
    assert exposure(Engine(root)) == pytest.approx(.5, abs=.01)
