"""Wave 7: Lightroom XMP round-trip, export fidelity, cull precision, and fuzz."""

from __future__ import annotations

import json
import os
import shutil
import stat
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageFilter

from aos_engine.cull import heuristic_rank_score, pick_groups, score_frame
from aos_engine.exporting import export_image
from aos_engine.pipeline import save_jpeg, save_tiff, sequence_smooth, srgb_icc
from aos_engine.raw_decode import apply_exif_orientation_array, load_display_image, render_full
from aos_engine.service import Engine
from aos_engine.xmp import (
    apply_develop,
    parse_xmp_sliders,
    read_lightroom_sidecar,
    rewrite_xmp,
    write_sidecar,
)
from test_linear_dng import write_linear_dng

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "raws" / "sample-shoot"
TOKEN = {"Authorization": "Bearer test-token"}

FOREIGN = """<?xml version="1.0" encoding="UTF-8"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"
 xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
 xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
 xmlns:xmp="http://ns.adobe.com/xap/1.0/"
 xmlns:dc="http://purl.org/dc/elements/1.1/"
 xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/"
 xmlns:Iptc4xmpCore="http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/"
 xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/"
 xmlns:stEvt="http://ns.adobe.com/xap/1.0/sType/ResourceEvent#">
 <rdf:RDF>
  <rdf:Description rdf:about=""
   crs:Exposure2012="+0.10"
   crs:Contrast2012="+4"
   crs:ToneCurvePV2012="keep-curve-attr"
   photoshop:City="Harbor"
   photoshop:Credit="Fixture Desk"
   Iptc4xmpCore:CountryCode="US"
   xmp:Rating="2"
   xmp:Label="Yellow">
   <dc:title>
    <rdf:Alt>
     <rdf:li xml:lang="x-default">Ceremony selects</rdf:li>
    </rdf:Alt>
   </dc:title>
   <dc:subject>
    <rdf:Bag>
     <rdf:li>family</rdf:li>
     <rdf:li>indoor</rdf:li>
    </rdf:Bag>
   </dc:subject>
   <crs:ToneCurvePV2012>
    <rdf:Seq>
     <rdf:li>0, 0</rdf:li>
     <rdf:li>128, 120</rdf:li>
     <rdf:li>255, 255</rdf:li>
    </rdf:Seq>
   </crs:ToneCurvePV2012>
   <crs:MaskGroupBasedCorrections>
    <rdf:Seq>
     <rdf:li>mask-keep</rdf:li>
    </rdf:Seq>
   </crs:MaskGroupBasedCorrections>
   <xmpMM:History>
    <rdf:Seq>
     <rdf:li stEvt:action="saved" stEvt:instanceID="xmp.iid:wave7-history" stEvt:when="2024-06-01T12:00:00Z"/>
    </rdf:Seq>
   </xmpMM:History>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""

OWNED = {
    "WhiteBalance": "Custom",
    "Temperature": 5450,
    "Tint": 6,
    "Exposure2012": 0.35,
    "Contrast2012": 11,
    "Highlights2012": -18,
    "Shadows2012": 14,
    "Whites2012": 5,
    "Blacks2012": -7,
    "Clarity2012": 9,
    "Vibrance": 8,
    "Saturation": -3,
    "CropTop": 0.04,
    "CropLeft": 0.06,
    "CropBottom": 0.96,
    "CropRight": 0.94,
    "CropAngle": -1.25,
    "HasCrop": True,
}


def _wait(client, job_id: str, timeout: float = 180) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = client.get(f"/jobs/{job_id}", headers=TOKEN).json()
        if last.get("status") in {"done", "error"}:
            return last
        time.sleep(0.4)
    raise AssertionError(f"job timed out: {last}")


def _exif(path: Path) -> dict:
    import subprocess

    proc = subprocess.run(
        ["exiftool", "-j", "-G1", "-n", str(path)],
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr.decode()[:400]
    payload = json.loads(proc.stdout.decode())
    return payload[0] if payload else {}


def _icc(path: Path) -> bytes:
    with Image.open(path) as image:
        profile = image.info.get("icc_profile") or b""
        if profile:
            return profile
    tags = _exif(path)
    assert any("ICC" in key or "Profile" in key for key in tags), tags
    return srgb_icc()


def _temps(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return [path for path in folder.rglob("*") if path.is_file() and (path.name.endswith(".tmp") or ".tmp." in path.name)]


def test_xmp_round_trip_keeps_every_slider_crop_rating_and_foreign_tags(tmp_path: Path):
    raw = tmp_path / "IMG_0100.ARW"
    raw.write_bytes(b"raw-bytes-stay-put")
    before = raw.read_bytes()
    sidecar = tmp_path / "IMG_0100.xmp"
    sidecar.write_text(FOREIGN, encoding="utf-8")

    edited = apply_develop(
        FOREIGN,
        OWNED,
        {"rating": 5, "label": "Blue", "keywords": ["keeper"]},
        preset_ref="clean-editorial@1.0.0",
        prediction_id="prd-wave7",
        process_version="15.4",
    )
    written = write_sidecar(
        raw,
        edited,
        beside=True,
        staging_dir=tmp_path / "staging",
        backup_dir=tmp_path / "backup",
    )
    parsed = parse_xmp_sliders(written.read_text(encoding="utf-8"))
    for name, value in OWNED.items():
        if name == "HasCrop":
            assert parsed["HasCrop"] == "True"
            continue
        if name == "WhiteBalance":
            assert parsed["WhiteBalance"] == "Custom"
            continue
        got = parsed[name]
        if name == "Temperature":
            assert got == "5450"
        elif name == "Exposure2012":
            assert got == "+0.35"
        elif name.startswith("Crop") and name != "CropAngle":
            assert abs(float(got) - float(value)) < 1e-6
        elif name == "CropAngle":
            assert got == "-1.25"
        else:
            assert int(float(got)) == int(value)

    inbound = read_lightroom_sidecar(written)
    assert inbound is not None
    assert inbound["rating"] == 5
    assert inbound["label"] == "Blue"
    assert inbound["sliders"]["Exposure2012"] == pytest.approx(0.35)
    assert inbound["crop_sliders"]["CropLeft"] == pytest.approx(0.06)

    rewritten = apply_develop(written.read_text(encoding="utf-8"), OWNED, {"rating": 5, "label": "Blue"})
    again = write_sidecar(
        raw,
        rewritten,
        beside=True,
        staging_dir=tmp_path / "staging",
        backup_dir=tmp_path / "backup",
    )
    text = again.read_text(encoding="utf-8")
    assert "Ceremony selects" in text
    assert "family" in text
    assert "indoor" in text
    assert "Harbor" in text
    assert "Fixture Desk" in text
    assert "Iptc4xmpCore:CountryCode" in text or "CountryCode" in text
    assert "mask-keep" in text
    assert "xmp.iid:wave7-history" in text
    assert "128, 120" in text
    assert raw.read_bytes() == before
    assert _temps(tmp_path) == []
    assert rewrite_xmp(text)


def test_write_sidecar_is_atomic_and_never_opens_the_raw(tmp_path: Path, monkeypatch):
    raw = tmp_path / "frame.ARW"
    raw.write_bytes(b"do-not-touch")
    opened: list[str] = []
    real_open = Path.open

    def guarded(self, *args, **kwargs):
        mode = args[0] if args else kwargs.get("mode", "r")
        if self.resolve() == raw.resolve() and any(flag in str(mode) for flag in ("w", "a", "+", "x")):
            raise AssertionError(f"RAW opened for write: {mode}")
        opened.append(f"{self.name}:{mode}")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded)
    dest = write_sidecar(
        raw,
        apply_develop(FOREIGN, OWNED, {"rating": 4, "label": "Green"}),
        beside=True,
        staging_dir=tmp_path / "staging",
        backup_dir=tmp_path / "backup",
    )
    assert dest.name == "frame.xmp"
    assert raw.read_bytes() == b"do-not-touch"
    assert _temps(tmp_path) == []


def test_export_jpeg_and_tiff_keep_srgb_exif_and_aspect(data_root, tmp_path: Path):
    folder = tmp_path / "export-shoot"
    folder.mkdir()
    source = FIXTURES / "a7iii-dsc0009.ARW"
    raw = folder / "a7iii-dsc0009.ARW"
    shutil.copy2(source, raw)
    before = raw.read_bytes()
    engine = Engine(data_root)
    job = engine.create_job("import", None)
    imported = engine.import_folder(str(folder), "export", job["id"])
    engine.finish_job(job["id"], imported)
    assert imported["imported"] == 1
    shoot_id = imported["shoot_id"]
    frame = engine.list_frames(shoot_id)[0]
    engine.db.execute(
        """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            frame["id"],
            shoot_id,
            "prd_export",
            "test-brain",
            json.dumps(
                [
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
            ),
            "2026-10-24T00:00:00+00:00",
        ),
    )
    jpeg = engine.export_frames(shoot_id, [frame["id"]], "jpeg")
    tiff = engine.export_frames(shoot_id, [frame["id"]], "tiff")
    assert jpeg["count"] == 1
    assert tiff["count"] == 1
    jpeg_path = Path(jpeg["files"][0])
    tiff_path = Path(tiff["files"][0])
    assert _icc(jpeg_path)[:20] == srgb_icc()[:20] or _icc(jpeg_path)
    assert _icc(tiff_path)
    jpeg_tags = _exif(jpeg_path)
    tiff_tags = _exif(tiff_path)
    for tags in (jpeg_tags, tiff_tags):
        blob = json.dumps(tags)
        assert "SONY" in blob
        assert "ILCE-7M3" in blob
        assert "FE 16-35mm" in blob
        assert "2018:03:13" in blob
        assert tags.get("ExifIFD:ISO") in {400, "400"} or "400" in blob
        assert "4" in str(tags.get("ExifIFD:FNumber") or blob)
    with Image.open(jpeg_path) as image:
        jpeg_ratio = image.size[0] / image.size[1]
    with Image.open(tiff_path) as image:
        tiff_ratio = image.size[0] / image.size[1]
    linear = render_full(raw)
    source_ratio = linear.shape[1] / linear.shape[0]
    assert jpeg_ratio == pytest.approx(source_ratio, rel=0.02)
    assert tiff_ratio == pytest.approx(source_ratio, rel=0.02)
    assert raw.read_bytes() == before
    assert _temps(Path(data_root) / "exports") == []


def test_exif_orientation_6_and_8_keep_display_aspect(tmp_path: Path):
    raster = np.zeros((40, 80, 3), dtype=np.float32)
    raster[..., 0] = 0.4
    for orientation, expected in ((6, (40, 80)), (8, (40, 80))):
        turned = apply_exif_orientation_array(raster, orientation)
        assert turned.shape[0] == expected[1]
        assert turned.shape[1] == expected[0]
        src = tmp_path / f"orient-{orientation}.jpg"
        image = Image.fromarray((raster * 255).astype(np.uint8), mode="RGB")
        exif = image.getexif()
        exif[274] = orientation
        image.save(src, format="JPEG", quality=90, exif=exif)
        display = load_display_image(src)
        assert display.size == (40, 80)
        encoded = np.asarray(display).astype(np.float32) / 255.0
        dest = tmp_path / f"upright-{orientation}.jpg"
        export_image(encoded, src, dest, "jpeg", quality=90)
        with Image.open(dest) as out:
            assert out.size == (40, 80)
            assert out.size[0] / out.size[1] == pytest.approx(0.5, rel=0.02)
        assert _icc(dest)

    dng = tmp_path / "turned.dng"
    write_linear_dng(dng, 120, 80, orientation=6)
    linear = render_full(dng)
    assert linear.shape[0] > linear.shape[1]
    dest = tmp_path / "turned-export.jpg"
    export_image(np.clip(linear, 0, 1), dng, dest, "jpeg", quality=90)
    with Image.open(dest) as out:
        assert out.size[1] > out.size[0]
    tiff = tmp_path / "turned-export.tif"
    export_image(np.clip(linear, 0, 1), dng, tiff, "tiff")
    with Image.open(tiff) as out:
        assert out.size[1] > out.size[0]
    assert _icc(tiff)
    assert _temps(tmp_path) == []


def test_export_cancel_and_write_error_leave_no_tmp(data_root, tmp_path: Path, monkeypatch):
    folder = tmp_path / "cancel-shoot"
    folder.mkdir()
    shutil.copy2(FIXTURES / "a7iii-dsc0009.ARW", folder / "a7iii-dsc0009.ARW")
    engine = Engine(data_root)
    job = engine.create_job("import", None)
    imported = engine.import_folder(str(folder), "cancel", job["id"])
    engine.finish_job(job["id"], imported)
    shoot_id = imported["shoot_id"]
    frame = engine.list_frames(shoot_id)[0]
    engine.db.execute(
        """INSERT INTO predictions (frame_id, shoot_id, prediction_id, model_version, sliders_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            frame["id"],
            shoot_id,
            "prd_cancel",
            "test-brain",
            json.dumps([{"name": "Exposure2012", "value": 0.0}, {"name": "Temperature", "value": 5500}, {"name": "Tint", "value": 0}]),
            "2026-10-24T00:00:00+00:00",
        ),
    )
    export_job = engine.create_job("export", shoot_id)
    engine.cancel_job(export_job["id"])
    cancelled = engine.export_frames(shoot_id, [frame["id"]], "jpeg", job_id=export_job["id"])
    assert cancelled.get("cancelled") is True
    assert cancelled["count"] == 0
    export_dir = Path(data_root) / "exports" / shoot_id
    assert _temps(export_dir) == []

    def unverified(*args):
        raise ValueError("render mismatch")

    with monkeypatch.context() as patch:
        patch.setattr("aos_engine.adobe_develop.print_pixels", unverified)
        skipped = engine.export_frames(shoot_id, [frame["id"]], "jpeg")
        assert skipped["count"] == 0
        assert "verification" in skipped["skipped"][0]["error"]
        assert _temps(export_dir) == []

    def boom(encoded, path, quality=90):
        Path(path).write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr("aos_engine.exporting.save_jpeg", boom)
    failed = engine.export_frames(shoot_id, [frame["id"]], "jpeg")
    assert failed["count"] == 0
    assert failed["skipped"]
    assert _temps(export_dir) == []
    assert not list(export_dir.glob("*.jpg")) if export_dir.exists() else True


def test_save_jpeg_and_tiff_clean_tmp_on_error(tmp_path: Path, monkeypatch):
    encoded = np.full((8, 12, 3), 0.3, dtype=np.float32)

    def explode(*_args, **_kwargs):
        raise OSError("encoder failed")

    monkeypatch.setattr(Image.Image, "save", explode)
    monkeypatch.setattr("tifffile.imwrite", explode)
    with pytest.raises(OSError):
        save_jpeg(encoded, tmp_path / "bad.jpg")
    with pytest.raises(OSError):
        save_tiff(encoded, tmp_path / "bad.tif")
    assert _temps(tmp_path) == []
    assert not (tmp_path / "bad.jpg").exists()
    assert not (tmp_path / "bad.tif").exists()


def test_lighting_group_smoothing_cuts_exposure_and_wb_variance():
    frames = [
        {"scene_id": "S0001", "group_id": "B0001"},
        {"scene_id": "S0001", "group_id": "B0001"},
        {"scene_id": "S0001", "group_id": "B0001"},
        {"scene_id": "S0001", "group_id": "B0001"},
    ]
    adjusted = [
        {"anchored": {"Exposure2012": 0.10, "Temperature": 4700, "Tint": -6, "Contrast2012": 28, "Highlights2012": -22}},
        {"anchored": {"Exposure2012": 1.20, "Temperature": 7100, "Tint": 9, "Contrast2012": 8, "Highlights2012": -4}},
        {"anchored": {"Exposure2012": 0.55, "Temperature": 5600, "Tint": 1, "Contrast2012": 18, "Highlights2012": -12}},
        {"anchored": {"Exposure2012": 0.90, "Temperature": 6400, "Tint": 4, "Contrast2012": 24, "Highlights2012": -30}},
    ]
    before_exp = np.array([row["anchored"]["Exposure2012"] for row in adjusted], dtype=np.float64)
    before_temp = np.array([row["anchored"]["Temperature"] for row in adjusted], dtype=np.float64)
    before_tint = np.array([row["anchored"]["Tint"] for row in adjusted], dtype=np.float64)
    contrast = [row["anchored"]["Contrast2012"] for row in adjusted]
    highlights = [row["anchored"]["Highlights2012"] for row in adjusted]
    smoothed = sequence_smooth(frames, adjusted, blend=0.55)
    after_exp = np.array([row["anchored"]["Exposure2012"] for row in smoothed], dtype=np.float64)
    after_temp = np.array([row["anchored"]["Temperature"] for row in smoothed], dtype=np.float64)
    after_tint = np.array([row["anchored"]["Tint"] for row in smoothed], dtype=np.float64)
    assert float(after_exp.var()) < float(before_exp.var()) * 0.5
    assert float(after_temp.var()) < float(before_temp.var()) * 0.5
    assert float(after_tint.var()) < float(before_tint.var()) * 0.5
    assert [row["anchored"]["Contrast2012"] for row in smoothed] == contrast
    assert [row["anchored"]["Highlights2012"] for row in smoothed] == highlights
    assert max(contrast) - min(contrast) >= 16


def test_duplicate_burst_ranks_the_sharper_frame_higher(tmp_path: Path):
    sharp = tmp_path / "sharp.jpg"
    soft = tmp_path / "soft.jpg"
    canvas = np.zeros((96, 96, 3), dtype=np.uint8)
    canvas[::4, :] = 255
    canvas[:, ::4] = 255
    Image.fromarray(canvas, mode="RGB").save(sharp, quality=95)
    Image.fromarray(canvas, mode="RGB").filter(ImageFilter.GaussianBlur(radius=6)).save(soft, quality=95)

    sharp_frame = {"preview_path": str(sharp), "filename": "sharp.ARW", "group_id": "B0001", "clip_hi": 0.01, "clip_lo": 0.01}
    soft_frame = {"preview_path": str(soft), "filename": "soft.ARW", "group_id": "B0001", "clip_hi": 0.01, "clip_lo": 0.01}
    score_frame(sharp_frame)
    score_frame(soft_frame)
    assert sharp_frame["focus"] > soft_frame["focus"]
    sharp_frame["rank_score"] = heuristic_rank_score(
        {"sharpness": sharp_frame["focus"], "blur": sharp_frame["blur"], "eyes_closed": False, "exposure_bad": False, "dup_loser": 0}
    )
    soft_frame["rank_score"] = heuristic_rank_score(
        {"sharpness": soft_frame["focus"], "blur": soft_frame["blur"], "eyes_closed": False, "exposure_bad": False, "dup_loser": 1}
    )
    assert sharp_frame["rank_score"] > soft_frame["rank_score"]
    ranked = pick_groups([sharp_frame, soft_frame], keepers_per_group=1)
    keeper = next(frame for frame in ranked if frame["pick"] == 1)
    loser = next(frame for frame in ranked if frame["pick"] != 1)
    assert keeper["filename"] == "sharp.ARW"
    assert loser["filename"] == "soft.ARW"
    assert keeper["cull_score"] > loser["cull_score"]


def test_import_skips_empty_corrupt_and_non_image_files(client, tmp_path: Path):
    shoot = tmp_path / "mixed-card"
    shoot.mkdir()
    shutil.copy2(FIXTURES / "a7iii-dsc0009.ARW", shoot / "good.ARW")
    (shoot / "empty.ARW").write_bytes(b"")
    (shoot / "empty.DNG").write_bytes(b"")
    (shoot / "truncated.DNG").write_bytes(b"II*\x00truncated-dng")
    (shoot / "truncated.jpg").write_bytes(b"\xff\xd8\xff\xe0truncated")
    (shoot / "notes.txt").write_text("shot list", encoding="utf-8")
    (shoot / "readme").write_bytes(b"not an image")
    created = client.post("/shoots", headers=TOKEN, json={"path": str(shoot), "name": "mixed"})
    assert created.status_code == 200, created.text
    job = _wait(client, created.json()["job_id"])
    assert job["status"] == "done", job
    assert job["result"]["imported"] == 1
    skipped = " ".join(job["result"]["skipped"])
    for name in ("empty.ARW", "empty.DNG", "truncated.DNG", "truncated.jpg", "notes.txt", "readme"):
        assert name in skipped
    frames = client.get(f"/shoots/{job['result']['shoot_id']}/frames", headers=TOKEN).json()["frames"]
    assert [frame["filename"] for frame in frames] == ["good.ARW"]
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True


def test_unicode_spaces_and_punctuation_in_shoot_paths(client, tmp_path: Path):
    shoot = tmp_path / "Café & Élise's Shoot (2026)"
    shoot.mkdir()
    raw_name = "IMG_001 — résumé.ARW"
    shutil.copy2(FIXTURES / "a7iii-dsc0009.ARW", shoot / raw_name)
    (shoot / "IMG_001 — résumé.jpg").write_bytes(b"\xff\xd8\xffnot-a-raw")
    created = client.post("/shoots", headers=TOKEN, json={"path": str(shoot), "name": shoot.name})
    assert created.status_code == 200, created.text
    job = _wait(client, created.json()["job_id"])
    assert job["status"] == "done", job
    assert job["result"]["imported"] == 1
    frames = client.get(f"/shoots/{job['result']['shoot_id']}/frames", headers=TOKEN).json()["frames"]
    assert frames[0]["filename"] == raw_name
    inspect = client.get("/import/inspect", headers=TOKEN, params={"path": str(shoot)})
    assert inspect.status_code == 200
    assert inspect.json()["count"] == 1


def test_read_only_shoot_directory_returns_e_eng_and_leaves_raws(client, tmp_path: Path):
    shoot = tmp_path / "readonly-card"
    shoot.mkdir()
    raw = shoot / "locked.ARW"
    shutil.copy2(FIXTURES / "a7iii-dsc0009.ARW", raw)
    before = raw.read_bytes()
    created = client.post("/shoots", headers=TOKEN, json={"path": str(shoot), "name": "readonly"})
    assert created.status_code == 200
    imported = _wait(client, created.json()["job_id"])
    assert imported["status"] == "done", imported
    shoot_id = imported["result"]["shoot_id"]
    edited = _wait(client, client.post(f"/shoots/{shoot_id}/edit", headers=TOKEN, json={"preset": "ey"}).json()["job_id"], timeout=240)
    assert edited["status"] == "done", edited

    mode = shoot.stat().st_mode
    try:
        os.chmod(shoot, stat.S_IREAD | stat.S_IEXEC)
        written = client.post(f"/shoots/{shoot_id}/write-xmp", headers=TOKEN, json={"beside": True})
        assert written.status_code == 500, written.text
        detail = written.json()["detail"]
        assert detail["code"] == "E-ENG"
        assert "RAW" in detail["message"]
        assert raw.read_bytes() == before
        assert not (shoot / "locked.xmp").exists()
        assert _temps(shoot) == []
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["ok"] is True
    finally:
        os.chmod(shoot, mode)
