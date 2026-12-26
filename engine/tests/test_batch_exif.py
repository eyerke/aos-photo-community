import subprocess

from PIL import Image

from aos_engine import raw_decode, service


def photo(path, model):
    exif = Image.Exif()
    exif[272] = model
    Image.new("RGB", (96, 64), "gray").save(path, exif=exif)


def test_batch_keeps_source_identity_and_skips_errors(tmp_path):
    paths = [tmp_path / name for name in ("Café & A.jpg", "B.jpg", "bad.jpg", "missing.jpg")]
    for i in range(2):
        photo(paths[i], f"Camera {i}")
    paths[2].write_bytes(b"")
    rows = raw_decode.batch_exif(paths)
    assert set(rows) == {str(p) for p in paths[:2]}
    for i, path in enumerate(paths[:2]):
        stamp, tags = rows[str(path)]
        assert stamp == raw_decode.file_identity(path)
        assert raw_decode.decode_metadata(path, tags=tags).camera == f"Camera {i}"


def test_timeout_does_not_poison_batch(tmp_path, monkeypatch):
    paths = [tmp_path / "a.jpg", tmp_path / "b.jpg"]
    for path in paths:
        photo(path, "Camera")
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("exiftool", 60)
    monkeypatch.setattr(subprocess, "run", timeout)
    assert raw_decode.batch_exif(paths) == {}


def test_import_refreshes_replaced_file(client, tmp_path, monkeypatch):
    folder = tmp_path / "event"
    folder.mkdir()
    for name in ("one.jpg", "two.jpg"):
        photo(folder / name, "Old")
    def replace(paths):
        rows = raw_decode.batch_exif(paths)
        photo(folder / "new.jpg", "New")
        (folder / "new.jpg").replace(folder / "two.jpg")
        return rows
    monkeypatch.setattr(service, "batch_exif", replace)
    engine = client.app.state.engine
    result = engine.import_folder(str(folder), "Test", engine.create_job("import")["id"])
    frames = engine.list_frames(result["shoot_id"])
    assert {f["filename"]: f["camera"] for f in frames} == {"one.jpg": "Old", "two.jpg": "New"}
