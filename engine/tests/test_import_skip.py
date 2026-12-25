"""Import skips macOS AppleDouble sidecars and other hidden names."""

from aos_engine.raw_decode import is_frame_file
from aos_engine.service import Engine


def test_is_frame_file_skips_appledouble_and_hidden_names(tmp_path):
    raw = tmp_path / "IMG_0001.ARW"
    raw.write_bytes(b"raw")
    apple = tmp_path / "._IMG_0001.ARW"
    apple.write_bytes(b"appledouble")
    hidden = tmp_path / ".hidden.ARW"
    hidden.write_bytes(b"hidden")
    jpeg = tmp_path / "note.jpg"
    jpeg.write_bytes(b"jpeg")

    assert is_frame_file(raw)
    assert not is_frame_file(apple)
    assert not is_frame_file(hidden)
    assert not is_frame_file(jpeg)
    assert not is_frame_file(tmp_path / "missing.ARW")
    assert not is_frame_file(tmp_path)


def test_inspect_folder_counts_only_real_raws(data_root, tmp_path):
    folder = tmp_path / "card"
    folder.mkdir()
    (folder / "IMG_0001.ARW").write_bytes(b"raw")
    (folder / "._IMG_0001.ARW").write_bytes(b"appledouble")
    (folder / "._IMG_0002.ARW").write_bytes(b"appledouble")
    (folder / ".DS_Store").write_bytes(b"store")
    (folder / "note.jpg").write_bytes(b"jpeg")

    report = Engine(data_root).inspect_folder(str(folder))

    assert report["count"] == 1
    assert report["suffix"] == "ARW"
