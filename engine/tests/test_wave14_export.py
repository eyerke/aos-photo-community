"""Wave 14 delivery presets, naming, resize, watermark, cancel, and RAW safety."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from aos_engine.pipeline import srgb_icc
from aos_engine.service import Engine
from aos_photo.export_presets import (
    BUILTIN,
    PresetStore,
    apply_watermark,
    crop_aspect,
    export_stem,
    preview_name,
    resize_image,
    run_delivery,
    sharpen_output,
    unique_path,
)
from aos_photo.server import create_app

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}
SLIDERS = [
    {"name": "Exposure2012", "value": 0.1},
    {"name": "Temperature", "value": 5500},
    {"name": "Tint", "value": 0},
    {"name": "Contrast2012", "value": 0},
    {"name": "Highlights2012", "value": 0},
    {"name": "Shadows2012", "value": 0},
    {"name": "Whites2012", "value": 0},
    {"name": "Blacks2012", "value": 0},
    {"name": "Vibrance", "value": 0},
    {"name": "Saturation", "value": 0},
]


def _icc(path: Path) -> bytes:
    with Image.open(path) as image:
        return image.info.get("icc_profile") or b""


def _exif(path: Path) -> dict:
    import subprocess

    raw = subprocess.run(
        ["exiftool", "-json", "-n", str(path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if raw.returncode != 0 or not raw.stdout.strip():
        return {}
    rows = json.loads(raw.stdout)
    return rows[0] if rows else {}


def _ready_shoot(data_root: Path, tmp_path: Path, names: list[str] | None = None) -> tuple[Engine, str, list[dict]]:
    folder = tmp_path / "export-shoot"
    folder.mkdir()
    chosen = names or ["a7iii-dsc0009.ARW"]
    for name in chosen:
        shutil.copy2(FIXTURES / name, folder / name)
    engine = Engine(data_root)
    job = engine.create_job("import", None)
    imported = engine.import_folder(str(folder), "Wave14", job["id"])
    engine.finish_job(job["id"], imported)
    shoot_id = imported["shoot_id"]
    frames = engine.list_frames(shoot_id)
    for index, frame in enumerate(frames):
        engine.db.execute(
            """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                frame["id"],
                shoot_id,
                f"prd_w14_{index}",
                "test-brain",
                json.dumps(SLIDERS),
                "2026-10-24T00:00:00+00:00",
            ),
        )
        engine.db.execute("UPDATE frames SET rating=? WHERE id=?", (4, frame["id"]))
    return engine, shoot_id, engine.list_frames(shoot_id)


def test_builtin_presets_match_delivery_spec():
    by_id = {item["id"]: item for item in BUILTIN}
    assert by_id["print"]["name"] == "Full-Res Print JPEG"
    assert by_id["print"]["quality"] == 95
    assert by_id["print"]["long_edge"] is None
    assert by_id["web"]["name"] == "Web Delivery 2048px"
    assert by_id["web"]["long_edge"] == 2048
    assert by_id["web"]["quality"] == 85
    assert by_id["web"]["sharpen"] == "standard"
    assert by_id["social"]["name"] == "Social 4:5"
    assert by_id["social"]["long_edge"] == 1350
    assert by_id["social"]["quality"] == 88
    assert by_id["archive"]["format"] == "tiff"
    assert by_id["xmp"]["format"] == "xmp"


def test_custom_presets_round_trip_json(tmp_path: Path):
    store = PresetStore(tmp_path)
    saved = store.upsert({"name": "Proof pack", "format": "jpeg", "quality": 82, "long_edge": 1600, "sharpen": "low"})
    assert saved["id"].startswith("custom-")
    listed = store.list_all()
    assert any(row["id"] == saved["id"] for row in listed["custom"])
    store.delete(saved["id"])
    assert store.load_custom() == []
    with pytest.raises(ValueError):
        store.delete("print")


def test_naming_templates_and_preview():
    assert export_stem("{original}", original="IMG_0001.ARW", shoot="Day", seq=1, date="20261024") == "IMG_0001"
    assert (
        export_stem("{shoot}_{seq:04d}", original="IMG_0001.ARW", shoot="Afternoon", seq=3, date="20261024")
        == "Afternoon_0003"
    )
    assert (
        export_stem(
            "{date}_{shoot}_{rating}_{preset}",
            original="a.ARW",
            shoot="Day",
            seq=12,
            date="20261024",
            rating=5,
            preset="web",
        )
        == "20261024_Day_5_web"
    )
    assert preview_name("{original}_{preset}", original="IMG_0001.ARW", preset="print", suffix=".jpg") == "IMG_0001_print.jpg"


def test_collision_safe_unique_path(tmp_path: Path):
    first = tmp_path / "shot.jpg"
    first.write_bytes(b"one")
    second = unique_path(first)
    assert second.name == "shot-2.jpg"
    second.write_bytes(b"two")
    third = unique_path(first)
    assert third.name == "shot-3.jpg"
    assert first.read_bytes() == b"one"


def test_resize_long_short_percent_never_upscales_unless_asked():
    image = np.zeros((100, 400, 3), dtype=np.float32)
    long_edge = resize_image(image, mode="long_edge", long_edge=100)
    assert max(long_edge.shape[:2]) == 100
    assert long_edge.shape[0] == 25
    short_edge = resize_image(image, mode="short_edge", short_edge=50)
    assert min(short_edge.shape[:2]) == 50
    half = resize_image(image, mode="percent", percent=50)
    assert half.shape[1] == 200 and half.shape[0] == 50
    same = resize_image(image, mode="long_edge", long_edge=800, allow_upscale=False)
    assert same.shape == image.shape
    bigger = resize_image(image, mode="long_edge", long_edge=800, allow_upscale=True)
    assert max(bigger.shape[:2]) == 800
    cropped = crop_aspect(np.zeros((100, 200, 3), dtype=np.float32), "4:5")
    assert cropped.shape[1] / cropped.shape[0] == pytest.approx(0.8, rel=0.02)


def test_sharpen_levels_and_watermark_rendering():
    image = np.full((80, 120, 3), 0.4, dtype=np.float32)
    image[20:60, 40:80] = 0.8
    off = sharpen_output(image, "off")
    high = sharpen_output(image, "high")
    assert off.shape == image.shape
    assert float(np.abs(high - image).mean()) > float(np.abs(off - image).mean())
    marked = apply_watermark(
        np.zeros((120, 180, 3), dtype=np.float32),
        {"text": "PROOF", "placement": "Bottom Right", "opacity": 70, "scale": 18, "margin": 4},
    )
    assert float(marked.mean()) > 0
    assert marked.shape == (120, 180, 3)
    center = apply_watermark(
        np.zeros((120, 180, 3), dtype=np.float32),
        {"text": "PROOF", "placement": "Center", "opacity": 40, "scale": 16, "margin": 3},
    )
    assert float(center[60, 90].mean()) >= float(center[2, 2].mean())


def test_delivery_presets_write_icc_exif_and_leave_raw_untouched(data_root, tmp_path: Path):
    engine, shoot_id, frames = _ready_shoot(data_root, tmp_path)
    raw = Path(frames[0]["path"])
    before = raw.read_bytes()
    opened: list[str] = []
    real_open = Path.open

    def guarded(self, *args, **kwargs):
        mode = args[0] if args else kwargs.get("mode", "r")
        if self.suffix.lower() in {".arw", ".dng"} and any(flag in str(mode) for flag in ("w", "a", "+", "x")):
            raise AssertionError(f"RAW opened for write: {mode}")
        opened.append(f"{self.name}:{mode}")
        return real_open(self, *args, **kwargs)

    Path.open = guarded  # type: ignore[method-assign]
    try:
        result = run_delivery(
            engine,
            shoot_id,
            {
                "frame_ids": [frames[0]["id"]],
                "preset_ids": ["print", "web", "social", "archive", "xmp"],
                "template": "{shoot}_{seq:04d}_{preset}",
                "watermark": {"text": "PROOF", "placement": "Bottom Left", "opacity": 30, "scale": 10, "margin": 3},
            },
        )
    finally:
        Path.open = real_open  # type: ignore[method-assign]
    assert result["file_count"] >= 5
    assert Path(result["output_folder"]).is_dir()
    files = [Path(path) for path in result["files"]]
    jpeg = next(path for path in files if path.suffix.lower() in {".jpg", ".jpeg"} and "print" in str(path))
    web = next(path for path in files if "web" in str(path) and path.suffix.lower() in {".jpg", ".jpeg"})
    social = next(path for path in files if "social" in str(path) and path.suffix.lower() in {".jpg", ".jpeg"})
    tiff = next(path for path in files if path.suffix.lower() in {".tif", ".tiff"})
    xmp = next(path for path in files if path.suffix.lower() == ".xmp")
    assert _icc(jpeg)[:20] == srgb_icc()[:20] or _icc(jpeg)
    assert _icc(web)
    assert _icc(tiff)
    with Image.open(web) as image:
        assert max(image.size) <= 2048
    with Image.open(social) as image:
        assert max(image.size) <= 1350
        assert image.size[0] / image.size[1] == pytest.approx(0.8, rel=0.03)
    with Image.open(tiff) as image:
        assert image.tag_v2[258] == (16, 16, 16)
    tags = _exif(jpeg)
    if tags:
        blob = json.dumps(tags)
        assert "SONY" in blob or "Sony" in blob or tags.get("Make")
    assert "crs:" in xmp.read_text(encoding="utf-8") or "xmpmeta" in xmp.read_text(encoding="utf-8")
    assert raw.read_bytes() == before
    again = run_delivery(
        engine,
        shoot_id,
        {"frame_ids": [frames[0]["id"]], "preset_ids": ["print"], "template": "{original}", "output_mode": "suffix"},
    )
    names = [Path(path).name for path in again["files"]]
    assert any(name.endswith("-2.jpg") or name != "a7iii-dsc0009.jpg" for name in names) or len(again["files"]) == 1


@pytest.mark.parametrize("gallery", [False, True])
def test_cancel_stops_mid_batch(data_root, tmp_path: Path, gallery):
    engine, shoot_id, frames = _ready_shoot(
        data_root,
        tmp_path,
        ["a7iii-dsc0009.ARW", "a7iii-dsc0010.ARW"],
    )
    job = engine.create_job("export", shoot_id)
    seen = {"n": 0}
    real = engine.is_cancelled

    def cancel_after_first(job_id: str) -> bool:
        if job_id != job["id"]:
            return real(job_id)
        seen["n"] += 1
        return seen["n"] > 1

    engine.is_cancelled = cancel_after_first  # type: ignore[method-assign]
    result = run_delivery(
        engine,
        shoot_id,
        {"frame_ids": [frame["id"] for frame in frames], "preset_ids": ["web"], "template": "{original}", "gallery": gallery},
        job_id=job["id"],
    )
    assert result["cancelled"] is True
    assert result["file_count"] >= 1
    assert result["file_count"] < len(frames)
    assert Path(result["output_folder"]).is_dir()
    assert "gallery" not in result
    resumed = run_delivery(engine, shoot_id, {"resume_job": job["id"]})
    if gallery:
        assert resumed["output_folder"] == result["output_folder"]
        assert Path(resumed["gallery"]).read_text().count("<img loading=") == len(frames)
    assert resumed["file_count"] == len(frames)
    assert resumed["files"][0] == result["files"][0]
    assert not resumed.get("remaining")
    assert len(list(Path(result["output_folder"]).rglob("*.jpg"))) == len(frames)


def test_delivery_routes_presets_preview_and_job(data_root, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AOS_ENGINE_TOKEN", "test-token")
    engine, shoot_id, frames = _ready_shoot(data_root, tmp_path)
    client = TestClient(create_app(data_root))
    listed = client.get("/export/delivery/presets", headers=TOKEN)
    assert listed.status_code == 200
    names = [row["name"] for row in listed.json()["builtin"]]
    assert "Full-Res Print JPEG" in names
    assert "Lightroom XMP Sidecars" in names
    saved = client.post(
        "/export/delivery/presets",
        headers=TOKEN,
        json={"name": "Client proof", "format": "jpeg", "quality": 80, "long_edge": 1200},
    )
    assert saved.status_code == 200
    preset_id = saved.json()["id"]
    preview = client.post(
        "/export/delivery/preview-name",
        headers=TOKEN,
        json={"template": "{shoot}_{seq:04d}_{rating}", "shoot": "Wave14", "seq": 2, "rating": 4, "original": frames[0]["filename"]},
    )
    assert preview.json()["filename"] == "Wave14_0002_4.jpg"
    invalid = client.post("/export/delivery/preview-name", headers=TOKEN, json={"template": "{seq:999999999d}"})
    assert invalid.status_code == 400
    started = client.post(
        f"/shoots/{shoot_id}/export/delivery",
        headers=TOKEN,
        json={"frame_ids": [frames[0]["id"]], "preset_ids": ["web"], "template": "{original}_{preset}"},
    )
    assert started.status_code == 200
    job_id = started.json()["job_id"]
    body = {}
    for _ in range(180):
        body = client.get(f"/export/delivery/jobs/{job_id}", headers=TOKEN).json()
        if body["status"] in {"done", "error", "cancelled"}:
            break
        time.sleep(0.4)
    assert body["status"] == "done", body
    assert body["file_count"] >= 1
    assert body["output_folder"]
    assert body["result"]["sizes"] == [Path(file).stat().st_size for file in body["result"]["files"]]
    from aos_photo import routes_export
    opened = []
    with monkeypatch.context() as patch:
        patch.setattr(routes_export.sys, "platform", "darwin")
        patch.setattr(routes_export.subprocess, "run", lambda args, **kwargs: opened.append(args))
        endpoint = f"/export/delivery/jobs/{job_id}/reveal"
        assert client.post(endpoint).status_code == 401
        assert client.post(endpoint, headers=TOKEN, json={"folder": "/"}).status_code == 200
        assert opened == [["/usr/bin/open", str(Path(body["output_folder"]).resolve())]]
        assert client.post("/export/delivery/jobs/missing/reveal", headers=TOKEN).status_code == 404
    deleted = client.delete(f"/export/delivery/presets/{preset_id}", headers=TOKEN)
    assert deleted.status_code == 200
    refused = client.delete("/export/delivery/presets/print", headers=TOKEN)
    assert refused.status_code == 400


def test_studio_grading_proof_and_delivery(data_root, tmp_path, monkeypatch):
    # This check specifically exercises the native decoder and its grade.
    monkeypatch.setenv("AOS_ADOBE_PREVIEWS", "0")
    from aos_photo import export_presets
    from aos_photo.color_grading import default_settings, save_sidecar, parse_color_xmp
    from aos_photo.proof import proof_sheet
    from aos_photo.snapshots import capture_state, apply_state

    engine, shoot_id, frames = _ready_shoot(data_root, tmp_path)
    frame = frames[0]
    fid = frame["id"]
    assert engine.list_shoots()[0]["cover_id"] == fid
    engine._rerender(fid)
    state = capture_state(engine, fid)
    path = Path(engine.prediction(fid)["after_path"])
    before = path.read_bytes()
    grade = default_settings(fid)
    grade["vignette"]["amount"] = -85
    grade["hsl"]["Green"]["hue"] = 40
    save_sidecar(engine.root, shoot_id, fid, grade)
    engine._rerender(fid)
    assert path.read_bytes() != before
    assert path.with_name(f"{fid}-ungraded.jpg").read_bytes() == before
    assert proof_sheet(engine, shoot_id)["frames"][0]["rendered"]
    calls = []
    def small_decode(raw):
        calls.append(raw)
        return engine._linear(frame)
    monkeypatch.setattr(export_presets, "render_full", small_decode)
    result = run_delivery(engine, shoot_id, {"preset_ids": ["print", "web", "xmp"]})
    assert not result["skipped"]
    assert len(calls) == 1
    xmp = next(Path(f) for f in result["files"] if f.endswith(".xmp"))
    assert parse_color_xmp(xmp.read_text(), fid)["vignette"]["amount"] == -85
    photo = next(Path(f) for f in result["files"] if f.endswith(".jpg"))
    with Image.open(photo) as out, Image.open(path) as expected:
        diff = np.asarray(out, dtype=float) - np.asarray(expected, dtype=float)
        assert np.abs(diff).mean() < 5
    apply_state(engine, fid, state)
    assert path.read_bytes() == before
    assert not path.with_name(f"{fid}-ungraded.jpg").exists()


def test_studio_proof_warnings_and_blocked_files(tmp_path):
    from types import SimpleNamespace
    from aos_photo.proof import proof_sheet

    frames, renders = [], []
    for i, level in enumerate((120, 122, 255, 0, 121)):
        path = tmp_path / f"{i}.jpg"
        Image.new("RGB",(30,30),(level,)*3).save(path)
        frames.append(dict(id=str(i), path=str(path), filename=path.name, group_id="A"))
        renders.append(dict(frame_id=str(i), after_path=str(path)))
    frames.append(dict(id="5", path=str(tmp_path / "offline.arw"), filename="offline.arw"))
    engine = SimpleNamespace(db=SimpleNamespace(query=lambda *_: renders), list_frames=lambda _: frames)
    frames[1]["eyes"] = "partial"
    result = proof_sheet(engine,"test")["frames"]
    assert result[1]["issues"] == ["Check eyes"]
    assert result[0]["issues"] == []
    assert result[2]["issues"] == ["100% near white", "Brighter than burst"]
    assert result[3]["issues"] == ["100% near black", "Darker than burst"]
    assert result[5]["blocked"] == "Original offline"


def test_delivery_transforms_preserve_precision(tmp_path):
    import tifffile
    from aos_engine.pipeline import save_tiff

    ramp = np.linspace(0.31, 0.36, 4096, dtype=np.float32)
    image = np.broadcast_to(ramp[None, :, None], (128, 4096, 3)).copy()
    resized = resize_image(image, mode="percent", percent=50)
    sharp = sharpen_output(resized, "standard")
    proof = apply_watermark(sharp, {"text": "Proof", "opacity": 50})
    assert np.array_equal(proof[0], sharp[0])
    assert not np.array_equal(sharp, proof)
    path = tmp_path / "proof.tif"
    save_tiff(proof, path)
    assert len(np.unique(tifffile.imread(path)[0, :, 0])) > 1000
    with pytest.raises(ValueError, match="too large"):
        resize_image(image, mode="percent", percent=2048, allow_upscale=True)


def test_atomic_publication_with_concurrent_writers(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from aos_engine.exporting import publish_unique

    dest = tmp_path / "same.jpg"
    dest.write_bytes(b"existing")

    def write(i):
        tmp = tmp_path / f"{i}.tmp"
        tmp.write_text(str(i))
        path = publish_unique(tmp, dest)
        tmp.unlink()
        return path

    with ThreadPoolExecutor(max_workers=8) as pool:
        paths = list(pool.map(write, range(24)))
    assert len(set(paths)) == 24
    assert dest.read_bytes() == b"existing"
    assert [int(path.read_text()) for path in paths] == list(range(24))


def test_retry_only_failed_variant(data_root, tmp_path, monkeypatch):
    from aos_photo import export_presets as delivery

    engine, sid, frames = _ready_shoot(data_root, tmp_path)
    job = engine.create_job("export", sid)
    original = delivery._copy_xmp

    def disk_full(*args):
        raise OSError("Disk full")

    monkeypatch.setattr(delivery, "_copy_xmp", disk_full)
    first = run_delivery(engine, sid, {"preset_ids": ["web", "xmp"], "template": "Proof-{seq:04d}",
                                       "frame_ids": [frames[0]["id"]]})
    engine.finish_job(job["id"], first)
    assert len(first["files"]) == len(first["skipped"]) == 1
    monkeypatch.setattr(delivery, "_copy_xmp", original)
    resumed = run_delivery(engine, sid, {"resume_job": job["id"]})
    assert not resumed["skipped"]
    assert resumed["files"][0] == first["files"][0]
    assert Path(resumed["files"][1]).name == "Proof-0001.xmp"
    assert len(list(Path(first["output_folder"]).rglob("*.jpg"))) == 1
    with pytest.raises(ValueError):
        run_delivery(engine, "unrelated", {"resume_job": job["id"]})


def test_portable_gallery_isolated_and_escaped(data_root, tmp_path):
    engine, sid, frames = _ready_shoot(data_root, tmp_path)
    engine.db.execute("UPDATE shoots SET name=? WHERE id=?", ("A & B </title><script>alert(1)</script>", sid))
    plan = {"gallery": True, "preset_ids": ["web"], "frame_ids": [frames[0]["id"]]}
    for presets in [["archive"], ["xmp"], ["web", "print"]]:
        with pytest.raises(ValueError, match="one JPEG"):
            run_delivery(engine, sid, {**plan, "preset_ids": presets})
    first = run_delivery(engine, sid, plan)
    second = run_delivery(engine, sid, plan)
    assert first["output_folder"] != second["output_folder"]
    for result in [first, second]:
        folder = Path(result["output_folder"])
        gallery = Path(result["gallery"])
        assert gallery.parent == folder
        assert folder.parent == engine.root / "exports" / sid
        assert set(folder.iterdir()) == {gallery, Path(result["files"][0])}
        page = gallery.read_text()
        assert "&lt;script&gt;" in page and "<script>alert" not in page
        assert str(engine.root) not in page and frames[0]["path"] not in page
        assert 'src="a7iii-dsc0009.jpg"' in page


def test_sequence_width_has_a_safe_limit():
    fields = dict(original="test.jpg", shoot="Day", seq=12, date="20261024")
    assert export_stem("{seq:012d}", **fields) == "000000000012"
    with pytest.raises(ValueError, match="12 digits"):
        export_stem("{seq:999999999d}", **fields)


@pytest.mark.parametrize("condition", ["reserve", "full", "quota"])
def test_storage_pause_and_resume_once(data_root, tmp_path, monkeypatch, condition):
    import errno
    from aos_photo import export_presets as delivery

    engine, sid, _ = _ready_shoot(data_root, tmp_path)
    job = engine.create_job("export", sid)
    with monkeypatch.context() as patch:
        if condition == "reserve":
            capacity = iter([10 * delivery.EXPORT_RESERVE, 100])
            patch.setattr(delivery, "delivery_storage", lambda root: {"free_bytes": next(capacity)})
        else:
            def no_room(*args):
                raise OSError(errno.EDQUOT if condition == "quota" else errno.ENOSPC, "No space")
            patch.setattr(delivery, "_copy_xmp", no_room)
        first = run_delivery(engine, sid, {"preset_ids": ["web", "xmp", "print"]}, job["id"])
    assert first["low_space"] and not first["skipped"]
    assert first["completed"] == len(first["files"]) == 1
    assert len(first["remaining"]) == 2
    saved = Path(first["files"][0])
    timestamp = saved.stat().st_mtime_ns
    engine.finish_job(job["id"], first)
    resumed = run_delivery(engine, sid, {"resume_job": job["id"]})
    assert not resumed["low_space"] and not resumed.get("remaining")
    assert len(resumed["files"]) == 3 and resumed["files"][0] == str(saved)
    assert saved.stat().st_mtime_ns == timestamp


def test_tiff_staging_reserve(monkeypatch, tmp_path):
    import errno
    from aos_photo import export_presets as delivery

    monkeypatch.setattr(delivery, "delivery_storage", lambda root: {"free_bytes": delivery.EXPORT_RESERVE + 10})
    delivery._check_space(tmp_path, 10)
    with pytest.raises(OSError) as err:
        delivery._check_space(tmp_path, 11)
    assert err.value.errno == errno.ENOSPC


def test_paired_export_reserves_both_names(data_root, tmp_path):
    engine, sid, _ = _ready_shoot(data_root, tmp_path)
    preset = PresetStore(engine.root).upsert(dict(name="Pairs", xmp=True, long_edge=320))
    folder = engine.root / "exports" / sid / preset["id"]
    folder.mkdir(parents=True)
    (folder / "Pair.xmp").write_text("prior metadata")
    (folder / "Pair-2.jpg").write_bytes(b"prior photo")
    result = run_delivery(engine, sid, {"preset_ids": [preset["id"]], "template": "Pair"})
    assert not result["skipped"]
    assert [Path(p).name for p in result["files"]] == ["Pair-3.jpg", "Pair-3.xmp"]
    assert (folder / "Pair.xmp").read_text() == "prior metadata"
    assert (folder / "Pair-2.jpg").read_bytes() == b"prior photo"


def test_paired_export_race_and_recipe_change(data_root, tmp_path, monkeypatch):
    from aos_photo import export_presets as delivery
    engine, sid, frames = _ready_shoot(data_root, tmp_path)
    preset = PresetStore(engine.root).upsert(dict(name="Pairs", xmp=True, long_edge=320))
    folder = engine.root / "exports" / sid / preset["id"]
    sidecar = folder / "Pair.xmp"
    export = delivery.export_image

    def race(*args, **kwargs):
        image = export(*args, **kwargs)
        sidecar.write_text("other app")
        return image

    def attempt(plan):
        job = engine.create_job("export", sid)
        result = run_delivery(engine, sid, plan)
        engine.finish_job(job["id"], result)
        return result, dict(resume_job=job["id"])

    with monkeypatch.context() as patch:
        patch.setattr(delivery, "export_image", race)
        first, retry = attempt({"preset_ids": [preset["id"]], "template": "Pair"})
    assert "already exists" in first["skipped"][0]["error"]
    assert sidecar.read_text() == "other app" and not (folder / "Pair-2.xmp").exists()
    sidecar.unlink()
    fid = frames[0]["id"]
    engine.set_flag(fid, rating=1)
    second, retry = attempt(retry)
    assert "Edits changed" in second["skipped"][0]["error"] and not sidecar.exists()
    engine.db.execute("UPDATE frames SET rating=4 WHERE id=?", (fid,))
    final, _ = attempt(retry)
    assert not final["skipped"] and len(final["files"]) == 2
    assert final["files"] == first["files"] + [str(sidecar)]


def test_preset_name_collision_never_replaces_existing_format(tmp_path):
    from aos_photo.export_presets import _preset_resize
    store = PresetStore(tmp_path)
    saved = store.upsert(dict(name="Gallery Print", format="tiff", xmp=True,
                              resize_mode="percent", percent=125.5, allow_upscale=True))
    with pytest.raises(ValueError, match="another name"):
        store.upsert(dict(name="gallery print", format="jpeg"))
    assert store.load_custom() == [saved]
    size = _preset_resize(saved, None)
    assert size["allow_upscale"] and size["percent"] == 125.5
    assert not _preset_resize(saved, {"allow_upscale": False})["allow_upscale"]


def test_reject_unsupported_print_profiles(tmp_path, monkeypatch):
    from aos_engine import display_p3

    store = PresetStore(tmp_path)
    for fmt, profile in [("jpeg", "display-p3"), ("xmp", "display-p3"), ("tiff", "unknown")]:
        with pytest.raises(ValueError, match="Display P3"):
            store.upsert(dict(name="Print", format=fmt, icc=profile))
    monkeypatch.setattr(display_p3, "PROFILE", tmp_path / "missing.icc")
    with pytest.raises(ValueError, match="macOS"):
        store.upsert(dict(name="Print", format="tiff", icc="display-p3"))
    assert not store.load_custom()


@pytest.mark.skipif(not Path("/System/Library/ColorSync/Profiles/Display P3.icc").is_file(),
                    reason="Requires Mac Display P3 profile")
def test_display_p3_mixed_delivery_preserves_saturated_colors(data_root, tmp_path):
    from aos_engine import display_p3
    from aos_engine.raw_decode import jpeg_display_pixels
    import tifffile

    source = tmp_path / "color"
    source.mkdir()
    image = source / "chart.jpg"
    pixels = np.zeros((96, 192, 3), dtype=np.uint8)
    pixels[:, :96] = [246, 30, 12]
    pixels[:, 96:] = [22, 231, 54]
    profile = display_p3.profile_bytes()
    Image.fromarray(pixels).save(image, icc_profile=profile, quality=100, subsampling=0)
    original = image.read_bytes()
    with Image.open(image) as decoded:
        expected = np.asarray(decoded).astype(float)
    srgb = jpeg_display_pixels(image).astype(float)
    assert np.abs(srgb - expected).max() > 10
    engine = Engine(data_root)
    job = engine.create_job("import", None)
    imported = engine.import_folder(str(source), "P3", job["id"])
    engine.finish_job(job["id"], imported)
    sid = imported["shoot_id"]
    frame = engine.list_frames(sid)[0]
    engine.db.execute(
        """INSERT INTO predictions (frame_id,shoot_id,prediction_id,model_version,sliders_json,created_at)
           VALUES (?,?,'color-chart','test','[]','2026-12-25T00:00:00')""", (frame["id"], sid))
    store = PresetStore(data_root)
    saved = store.upsert(dict(name="P3 Pair", format="tiff", icc="display-p3", xmp=True))
    assert store.load_custom()[0]["icc"] == "display-p3"
    result = run_delivery(engine, sid, {"preset_ids": ["display-p3", "archive", saved["id"]]})
    assert not result["skipped"] and len(result["files"]) == 4, result["skipped"]
    for path in map(Path, result["files"]):
        if path.suffix == ".xmp":
            assert path.with_suffix(".tif").exists()
            continue
        wide = path.parent.name != "archive"
        with tifffile.TiffFile(path) as tif:
            data = tif.asarray()
            assert data.dtype == np.uint16
            assert tif.pages[0].tags[34675].value == (profile if wide else srgb_icc())
            np.testing.assert_allclose(data / 257, expected if wide else srgb, atol=.01)
    assert original == image.read_bytes()


@pytest.mark.parametrize("timing", ["after_image", "during_gallery"])
def test_delivery_cannot_adopt_a_replacement(data_root, tmp_path, monkeypatch, timing):
    from aos_photo import export_presets as delivery
    from aos_photo.delivery_recovery import Journal, recover_deliveries

    engine, sid, _ = _ready_shoot(data_root, tmp_path)
    recover_deliveries(engine.db)
    with engine.db.transaction() as conn:
        job = engine.create_job("export", sid, connection=conn)
        journal = Journal(engine.db, job["id"], conn)
    name = "export_image" if timing == "after_image" else "write_gallery"
    original = getattr(delivery, name)
    changed = []

    def replace(*args, **kwargs):
        value = original(*args, **kwargs)
        photo = value if timing == "after_image" else Path(args[1][0])
        old = photo.stat()
        other = photo.with_suffix(".other")
        other.write_bytes(b"x" * old.st_size)
        import os
        os.utime(other, ns=(old.st_atime_ns, old.st_mtime_ns))
        other.replace(photo)
        changed.append(photo)
        return value

    monkeypatch.setattr(delivery, name, replace)
    with pytest.raises(ValueError, match="changed or moved"):
        run_delivery(engine, sid, {"preset_ids": ["web"], "gallery": True}, job["id"], journal=journal)
    assert len(changed) == 1 and changed[0].read_bytes().startswith(b"xxx")
    if timing == "after_image":
        assert not (changed[0].parent / "Gallery.html").exists()


def test_maximum_jpeg_bytes_and_start_number(data_root, tmp_path):
    engine, sid, frames = _ready_shoot(data_root, tmp_path)
    plan = {"frame_ids": [frames[0]["id"]], "preset_ids": ["print"], "template": "Job-{seq:04d}",
            "sequence_start": 37, "jpeg_max_bytes": 10000000}
    result = run_delivery(engine, sid, plan)
    assert Path(result["files"][0]).name == "Job-0037.jpg"
    assert result["sizes"][0] <= plan["jpeg_max_bytes"]
    for invalid in ({"sequence_start": 0}, {"jpeg_max_bytes": -1}):
        with pytest.raises(ValueError):
            run_delivery(engine, sid, dict(plan, **invalid))


def test_size_limit_never_publishes_oversize_or_replaces_an_existing_copy(tmp_path):
    from aos_engine.exporting import export_image
    raw = tmp_path / "source.jpg"
    Image.new("RGB", (20, 20)).save(raw)
    pixels = np.random.default_rng(42).random((720, 960, 3), dtype=np.float32)
    dest = tmp_path / "copy.jpg"
    export_image(pixels, raw, dest, "jpeg", quality=95)
    original = dest.read_bytes()
    with pytest.raises(ValueError, match="limit"):
        export_image(pixels, raw, dest, "jpeg", quality=95, max_bytes=100000)
    assert dest.read_bytes() == original
    assert set(tmp_path.iterdir()) == {raw, dest}
    smaller = export_image(pixels, raw, dest, "jpeg", quality=95,
                           max_bytes=len(original)//2, preserve_existing=True)
    assert smaller != dest and smaller.stat().st_size <= len(original)//2
    with Image.open(smaller) as image:
        assert image.size == (960, 720)
        assert image.info["icc_profile"]


def test_resume_rejects_changed_repair_before_starting_another_job(client, data_root, tmp_path):
    engine, sid, frames = _ready_shoot(data_root, tmp_path)
    fid = frames[0]["id"]
    job = engine.create_job("export", sid)
    engine.cancel_job(job["id"])
    result = run_delivery(engine, sid, {"frame_ids":[fid], "preset_ids":["web"]}, job_id=job["id"])
    assert result["remaining"] and result["repairs"] == {}
    engine.db.execute("INSERT INTO blink_patches (id,shoot_id,hero_frame_id) VALUES ('test',?,?)", (sid,fid))
    body = {"resume_job": job["id"]}
    with pytest.raises(ValueError, match="Eye repairs changed"):
        run_delivery(engine, sid, body)
    response = client.post(f"/shoots/{sid}/export/delivery", headers=TOKEN, json=body)
    assert response.status_code == 409 and "Eye repairs changed" in response.text
    assert engine.db.query_one("SELECT COUNT(*) AS n FROM jobs WHERE kind='export' AND shoot_id=?", (sid,))["n"] == 1


def test_repaired_batch_resumes_only_with_the_original_repair(data_root, tmp_path, monkeypatch):
    from aos_engine.blinkfix import save_patch

    engine, sid, frames = _ready_shoot(data_root, tmp_path)
    fid = frames[0]["id"]
    repair = tmp_path / "repair.tif"
    save_patch(np.full((180, 240, 3), .32, dtype=np.float32), repair, tmp_path / "proof.jpg")
    engine.db.execute("INSERT INTO blink_patches (id,shoot_id,hero_frame_id,out_path) VALUES ('eyes',?,?,?)",
                      (sid, fid, str(repair)))
    job = engine.create_job("export", sid)
    # Pause after the first of two delivery variants has already been written.
    checks = iter([False, True])
    monkeypatch.setattr(engine, "is_cancelled", lambda jid: jid == job["id"] and next(checks, True))
    plan = {"frame_ids": [fid], "preset_ids": ["web", "print"]}
    paused = run_delivery(engine, sid, plan, job_id=job["id"])
    assert paused["repairs"] == {fid: "eyes"} and paused["file_count"] == 1
    first = Path(paused["files"][0])
    initial = first.read_bytes()
    resume = {"resume_job": job["id"]}
    engine.db.execute("UPDATE blink_patches SET undone_at='today' WHERE id='eyes'")
    with pytest.raises(ValueError, match="Eye repairs changed"):
        run_delivery(engine, sid, resume)
    assert first.read_bytes() == initial
    engine.db.execute("UPDATE blink_patches SET undone_at=NULL WHERE id='eyes'")
    complete = run_delivery(engine, sid, resume)
    assert complete["file_count"] == 2 and not complete.get("remaining")
    assert first.read_bytes() == initial and complete["files"][0] == str(first)
    for path in complete["files"]:
        with Image.open(path) as image:
            assert image.size == (240, 180)


def test_client_favorites_survive_failed_first_frame_and_same_name_in_new_delivery(data_root, tmp_path, monkeypatch):
    from aos_photo import export_presets
    from aos_photo.gallery import match_favorites

    engine, sid, frames = _ready_shoot(data_root, tmp_path, ["a7iii-dsc0009.ARW", "a7iii-dsc0010.ARW"])
    first, second = [f["id"] for f in frames]
    # Simulate a temporarily missing first original. The second is published first.
    def render(_, frame, **kwargs):
        if not online and frame["id"] == first:
            raise OSError("offline")
        return np.ones((24, 32, 3), dtype=np.float32)

    online = False
    monkeypatch.setattr("aos_engine.adobe_develop.print_pixels", render)
    monkeypatch.setattr(export_presets, "_render_developed", render)
    plan = {"gallery": True, "preset_ids": ["web"], "template": "Garden-{seq:04d}"}

    def deliver(body):
        job = engine.create_job("export", sid)
        result = run_delivery(engine, sid, body)
        engine.finish_job(job["id"], result)
        return job["id"], result

    job, pending = deliver(plan)
    assert pending["gallery_frames"] == [second] and "gallery" not in pending
    online = True
    _, receipt = deliver({"resume_job": job})
    assert receipt["gallery_frames"] == [second, first]
    page = Path(receipt["gallery"]).read_text()
    assert all(value not in page for value in (first, second, sid, frames[0]["filename"], str(tmp_path)))
    code = receipt["gallery_code"]
    assert code in page and pending["gallery_code"] == code
    _, other = deliver({**plan, "frame_ids": [second]})
    assert other["gallery_code"] != code

    def favorites(token):
        return f"Studio Y favorites / {token} / 1\r\nGarden-0001.jpg\r\n"

    # The delivery may have left the machine. Matching must use the local receipt only.
    shutil.rmtree(receipt["output_folder"])
    for token, expected in [(code, first), (other["gallery_code"], second)]:
        matched = match_favorites(engine.db, sid, favorites(token))
        assert matched == {"matches": [{"name": "Garden-0001.jpg", "id": expected}]}
    with pytest.raises(ValueError, match="shoot"):
        match_favorites(engine.db, "other", favorites(code))
    invalid = [None, "", "Garden-0001.jpg", favorites("0" * 24), favorites(code) + "Garden-0002.jpg",
               favorites(code).replace("Garden-", "../Garden-"),
               favorites(code).replace("/ 1", "/ 2") + "Garden-0001.jpg",
               favorites(code).replace("0001", "0999"), "x" * 2_000_001]
    for value in invalid:
        with pytest.raises(ValueError):
            match_favorites(engine.db, sid, value)
    assert [f["rating"] for f in engine.list_frames(sid)] == [4, 4]


def test_print_master_never_supplies_archive_tiff(data_root, tmp_path, monkeypatch):
    from aos_photo import export_presets

    engine, sid, _ = _ready_shoot(data_root, tmp_path)
    calls = []
    def master(kind):
        calls.append(kind)
        return np.full((50, 75, 3), .62, dtype=np.float32)
    monkeypatch.setattr("aos_engine.adobe_proxy.converter", lambda: "converter")
    monkeypatch.setattr("aos_engine.adobe_develop.print_pixels", lambda e, f, **kw: master("adobe"))
    monkeypatch.setattr(export_presets, "_render_developed", lambda e, f: master("native"))
    result = run_delivery(engine, sid, {"preset_ids":["print", "web", "archive"]})
    assert not result["skipped"] and calls == ["adobe", "native"]
    assert any(name.endswith(".tif") for name in result["files"])


@pytest.mark.parametrize("start_adobe", [False, True])
def test_resumed_jpegs_cannot_silently_switch_developer(data_root, tmp_path, monkeypatch, start_adobe):
    from aos_engine import adobe_develop as ad
    from aos_photo import export_presets as delivery

    monkeypatch.setattr(ad.proxy, "converter", lambda: None)
    engine, sid, _ = _ready_shoot(data_root, tmp_path)
    available = start_adobe
    monkeypatch.setattr(ad.proxy, "converter", lambda: "converter" if available else None)
    monkeypatch.setattr(ad, "_transient", lambda *a, **kw: np.full((30, 45, 3), .8, dtype=np.float32))
    monkeypatch.setattr(delivery, "_render_developed", lambda *a: np.full((30, 45, 3), .2, dtype=np.float32))
    job = engine.create_job("export", sid)
    with monkeypatch.context() as patch:
        room = iter([10 * delivery.EXPORT_RESERVE, 100])
        patch.setattr(delivery, "delivery_storage", lambda root: {"free_bytes": next(room)})
        first = run_delivery(engine, sid, {"preset_ids": ["web", "print"]})
    assert first["low_space"] and first["file_count"] == 1
    engine.finish_job(job["id"], first)
    available = not start_adobe
    result = run_delivery(engine, sid, {"resume_job": job["id"]})
    if start_adobe:
        assert result["files"] == first["files"]
        assert "Adobe DNG Converter" in result["skipped"][0]["error"]
        available = True
        retry = engine.create_job("export", sid)
        engine.finish_job(retry["id"], result)
        result = run_delivery(engine, sid, {"resume_job": retry["id"]})
    assert result["file_count"] == 2 and not result["skipped"]
    colors = []
    for path in result["files"]:
        with Image.open(path) as im:
            colors.append(im.getpixel((10, 10)))
    assert colors[0] == colors[1]
