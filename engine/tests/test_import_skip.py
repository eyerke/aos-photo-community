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


def test_inspection_previews_follow_import_policy_and_strip_metadata(tmp_path):
    import base64
    from io import BytesIO
    from PIL import Image
    from aos_engine.import_scan import inspect_folder, scan_folder

    card = tmp_path / "card"
    card.mkdir()
    (card / ".ignored").mkdir()
    (card / ".ignored" / "test.ARW").write_bytes(b"raw")
    for n in range(7):
        exif = Image.Exif()
        exif[274] = 6
        exif[315] = "private"
        Image.new("RGB", (800, 600), (n * 20, 50, 120)).save(card / f"{n}.jpg", exif=exif)
    (card / "notes.txt").write_text("test")
    assert not inspect_folder(card)["previews"]
    report = inspect_folder(card, previews=True)
    assert report["formats"] == {"JPEG": 7}
    assert report["excluded"] == 1
    assert [row["name"] for row in report["previews"]] == ["0.jpg", "3.jpg", "6.jpg"]
    for row in report["previews"]:
        with Image.open(BytesIO(base64.b64decode(row["jpeg"]))) as preview:
            assert preview.size == (240, 320)
            assert not preview.getexif()
    (card / "second").mkdir()
    (card / "second" / "image.NEF").write_bytes(b"raw")
    (card / "image.ARW").write_bytes(b"raw")
    report = inspect_folder(card, previews=True)
    assert report["count"] == 2 and report["formats"] == {"NEF": 1, "ARW": 1}
    assert report["excluded_jpegs"] == 7 and report["excluded"] == 8
    assert not report["previews"]
    assert len(scan_folder(card)[1]) == report["excluded"]


def test_authenticated_preview_is_opt_in(client, tmp_path):
    from PIL import Image

    Image.new("RGB", (64, 42)).save(tmp_path / "one.jpg")
    headers = {"Authorization": "Bearer test-token"}
    params = {"path": str(tmp_path)}
    url = "/import/inspect"
    assert not client.get(url, headers=headers, params=params).json()["previews"]
    params["previews"] = "true"
    assert client.get(url, params=params).status_code == 401
    response = client.get(url, headers=headers, params=params)
    assert response.json()["previews"][0]["name"] == "one.jpg"
