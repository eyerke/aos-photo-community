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


def test_inspect_folder_counts_unpaired_jpegs_alongside_raws(data_root, tmp_path):
    folder = tmp_path / "card"
    folder.mkdir()
    (folder / "IMG_0001.ARW").write_bytes(b"raw")
    (folder / "._IMG_0001.ARW").write_bytes(b"appledouble")
    (folder / "._IMG_0002.ARW").write_bytes(b"appledouble")
    (folder / ".DS_Store").write_bytes(b"store")
    (folder / "note.jpg").write_bytes(b"jpeg")

    report = Engine(data_root).inspect_folder(str(folder))

    assert report["count"] == 2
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
    assert report["count"] == 9 and report["formats"] == {"NEF": 1, "ARW": 1, "JPEG": 7}
    assert report["excluded_jpegs"] == 0 and report["excluded"] == 1
    assert report["previews"]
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


def test_pairing_requires_unique_names_in_the_same_directory(tmp_path):
    from aos_engine.import_scan import inventory

    (tmp_path / "B").mkdir()
    for name in ("A.NEF", "a.JpEg", "B/a.JPG", "C.ARW", "C.JPG", "C.jpeg", "D.NEF", "D.CR2", "D.jpg"):
        (tmp_path / name).write_bytes(b"stub")
    report = inventory(tmp_path)
    assert report.reasons == {"a.JpEg": "Paired JPEG"}
    assert len(report.files) == 8
    assert len(inventory(tmp_path, True).files) == 9


def test_mixed_import_receipt_and_review_projection(client, tmp_path):
    import shutil
    from pathlib import Path
    from PIL import Image

    token = {"Authorization": "Bearer test-token"}
    root = tmp_path / "card"
    root.mkdir()
    (root / "B").mkdir()
    sample = Path(__file__).resolve().parents[2] / "tests/fixtures/raws/sample-shoot/a7iii-dsc0009.ARW"
    shutil.copyfile(sample, root / "hero.ARW")
    for name in ("hero.JPG", "B/hero.jpg", "candid.jpeg"):
        Image.new("RGB", (500, 350), "orange").save(root / name)
    (root / "empty.jpg").touch()
    (root / "notes.txt").write_text("notes")
    (root / "hero.xmp").write_text('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="4"/></rdf:RDF></x:xmpmeta>')
    (root / "unmatched.xmp").write_bytes((root / "hero.xmp").read_bytes())
    originals = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    engine = client.app.state.engine
    report = engine.inspect_folder(str(root))
    assert report["count"] == 3 and report["unavailable"] == 1 and report["pair_examples"] == ["hero.JPG"]
    assert client.post("/shoots", headers=token, json={"path": str(root), "include_pairs": "false"}).status_code == 400
    for both in (False, True):
        result = engine.import_folder(str(root), None, engine.create_job("import")["id"], include_pairs=both)
        assert result["imported"] == 3 + int(both)
        assert result["skip_reasons"]["empty.jpg"] == "Empty file"
        assert set(result["skip_reasons"]) == set(result["skipped"])
        assert ("hero.JPG" in result["skipped"]) != both
        assert "hero.xmp" not in result["skipped"]
        assert result["skip_reasons"]["unmatched.xmp"] == "Sidecar"
        url = f"/shoots/{result['shoot_id']}/frames"
        full = client.get(url, headers=token).json()["frames"]
        compact = client.get(url + "?review=true", headers=token).json()["frames"]
        assert len(compact) == len(full) == result["imported"]
        for row, old in zip(compact, full):
            # The review projection includes a shoot-local camera index only.
            assert "body_key" not in row and isinstance(row["camera_group"], int)
            assert row == {k: row[k] if k == "camera_group" else old[k] for k in row}
        assert all("features_json" not in row and "inbound_json" not in row for row in compact)
        assert [row["filename"] for row in compact if row["rating"] == 4] == ["hero.ARW"]
    assert originals == {p: p.stat().st_mtime_ns for p in root.rglob("*")}


def test_cached_grid_thumbnail_never_loads_a_shoot_or_decodes_neighbors(data_root, tmp_path, monkeypatch):
    from PIL import Image

    folder = tmp_path / "grid"
    folder.mkdir()
    Image.new("RGB", (360, 240), "green").save(folder / "shot.jpg")
    engine = Engine(data_root)
    result = engine.import_folder(str(folder), None, engine.create_job("import")["id"])
    frame = engine.list_frames(result["shoot_id"])[0]

    def unexpected(*args, **kwargs):
        raise AssertionError("browsing should only read the cached JPEG")

    for method in ("get_frame", "list_frames", "_linear", "_developed_preview"):
        monkeypatch.setattr(engine, method, unexpected)
    assert engine.screen_preview(frame["id"]) == frame["preview_path"]
    assert engine.screen_preview("missing") is None


def test_import_large_previews_are_bounded_oriented_and_private(client, tmp_path):
    import base64
    from io import BytesIO
    from PIL import Image

    folder = tmp_path / "event"
    folder.mkdir()
    originals = {}
    for n in range(5):
        exif = Image.Exif()
        exif[274] = 6 if n == 0 else 1
        exif[315] = "private"
        path = folder / f"{n}.jpg"
        Image.new("RGB", (1600, 1200), "green").save(path, exif=exif)
        originals[path] = path.read_bytes()

    url = "/import/inspect"
    headers = {"Authorization": "Bearer test-token"}
    params = {"path": str(folder), "large_previews": True}
    assert not client.get(url, headers=headers, params=params).json()["previews"]
    params["previews"] = True
    assert client.get(url, params=params).status_code == 401
    result = client.get(url, headers=headers, params=params).json()
    assert [row["name"] for row in result["previews"]] == ["0.jpg", "2.jpg", "4.jpg"]
    for i, row in enumerate(result["previews"]):
        with Image.open(BytesIO(base64.b64decode(row["jpeg"]))) as preview:
            assert preview.size == ((720, 960) if i == 0 else (512, 384))
            assert not preview.getexif()
    assert {path: path.read_bytes() for path in folder.iterdir()} == originals
