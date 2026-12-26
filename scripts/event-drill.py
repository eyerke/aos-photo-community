"""Exercise a two-camera JPEG event in a new isolated library."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from xml.etree import ElementTree

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def volliq_manifest(source, card, count, picks):
    """Stage the fixed public match brief without writing to the dataset."""
    if (count, picks) != (3000, 400):
        raise ValueError("The VolliQ brief requires 3000 frames and 400 picks")
    starts = (200, 800, 2000, 3400, 4700, 6100, 7300, 8800, 10200, 12500,
              14700, 17000, 19400, 21500, 24200)
    manifest, brief = {}, []
    for i, number in enumerate(n for start in starts for n in range(start, start + 100)):
        for angle in ("AN01", "AN02"):
            key = f"{angle}/frames/frame_{number:04d}.jpg"
            target = card / key
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / key, target)
            manifest[key] = digest(target)
            if i % 15 in (0, 7):
                brief.append(key)
    fingerprint = hashlib.sha256(json.dumps([manifest, brief], sort_keys=True).encode()).hexdigest()
    assert fingerprint == "180b8e3f26a94875ad350af87d719d619a68410d0f9f63d7c36d6af276856497", fingerprint
    assert len(set(manifest.values())) == count and len(brief) == picks
    print(f"Verified source and selection manifest {fingerprint}", flush=True)
    return manifest, brief


def source_manifest(card):
    return {str(p.relative_to(card)): digest(p) for p in card.rglob("*") if p.is_file()}


def phase(root, step, count, picks, source, paired, receipt):
    os.environ.update(AOS_DATA_DIR=str(root / "library"), AOS_ENGINE_TOKEN="isolated-drill")
    from aos_photo.server import create_app
    app = create_app(root / "library")
    engine = app.state.engine
    card = root / "Event"
    state = root / "state.json"
    data = json.loads(state.read_text()) if state.exists() else {}
    if step in ("ingest", "review-stop"):
        card.mkdir()
        if source:
            data["manifest"], brief = volliq_manifest(source, card, count, picks)
        else:
            for i in range(count):
                path = card / f"CAM_{i % 2}_{i:05}.jpg"
                if paired:
                    path = card / f"CAM_{i % 2}" / f"IMG_{i // 2:05}.jpg"
                    path.parent.mkdir(exist_ok=True)
                photo = Image.new("RGB", (320, 216), (32 + i % 190, 94, 123))
                ImageDraw.Draw(photo).text((12, 42), path.stem, fill="white")
                tags = Image.Exif()
                tags[272] = f"Camera {i % 2}"
                photo.save(path, exif=tags)
            data["manifest"] = source_manifest(card)
        job = engine.create_job("import")["id"]
        result = engine.import_folder(str(card), "Event", job)
        engine.finish_job(job, result)
        assert result["imported"] == count and not result["skipped"], str(result)[:400]
        sid = data["sid"] = result["shoot_id"]
        rows = engine.db.query("SELECT id,path,camera FROM frames WHERE shoot_id=? ORDER BY sort_index", (sid,))
        index = {str(Path(r["path"]).relative_to(card)): r["id"] for r in rows}
        assert len(rows) == count and index.keys() == data["manifest"].keys()
        if source:
            data["ids"] = [index[key] for key in brief]
        else:
            assert len({r["camera"] for r in rows}) == 2
            if paired:
                keys = sorted(index, key=lambda key: (Path(key).name, key))
                data["ids"] = [index[key] for key in keys[:picks]]
            else:
                data["ids"] = [rows[i * count // picks]["id"] for i in range(picks)]
        data["index"] = index
        if step == "review-stop":
            state.write_text(json.dumps(data))
        for i, fid in enumerate(data["ids"], 1):
            engine.set_flag(fid, pick=1, rating=5)
            if step == "review-stop" and i == picks // 2:
                os._exit(71)
    elif step == "review-resume":
        saved = set(data["ids"][:picks // 2])
        verify_decisions(engine, data, card, saved)
        print(f"Verified {len(saved)} saved ratings after forced exit", flush=True)
        for fid in data["ids"][picks // 2:]:
            engine.set_flag(fid, pick=1, rating=5)
    else:
        resume(app, data, step, card)
    state.write_text(json.dumps(data))
    if step == "recover":
        if source:
            assert all(digest(source / key) == value for key, value in data["manifest"].items())
        if receipt:
            with receipt.open("x") as out:
                json.dump({"source_sha256": data["manifest"], **data["audit"]}, out, indent=2)


def resume(app, data, step, card):
    engine = app.state.engine
    from aos_photo.transfer import apply_transfer, history
    sid, ids = data["sid"], data["ids"]
    verify_decisions(engine, data, card, set(ids))
    if step == "edit":
        job = engine.create_job("edit", sid)["id"]
        result = engine.edit(sid, "ey", None, job, frame_ids=ids)
        engine.finish_job(job, result)
        assert set(engine.predictions_for(sid)) == set(ids)
    elif step in ("sync", "sync-stop"):
        from aos_photo import transfer
        checkpoint = engine.root / "before-sync.json"
        engine.override(ids[0], "Exposure2012", .35)
        with engine.db.transaction() as conn:
            before = [transfer._read(conn, sid, fid) for fid in ids[1:11]]
        if step == "sync-stop":
            checkpoint.write_text(json.dumps(before))
            write = transfer._write

            def stop_inside_transaction(conn, fid, state):
                write(conn, fid, state)
                if fid == ids[max(1, len(before) // 2)]:
                    os._exit(71)

            transfer._write = stop_inside_transaction
        elif checkpoint.exists():
            assert before == json.loads(checkpoint.read_text())
            assert not engine.db.query("SELECT * FROM transfer_history WHERE shoot_id=?", (sid,))
            print(f"Verified atomic rollback for {len(before)} sync targets", flush=True)
        result = apply_transfer(engine, sid, ids[0], ids[1:11], {}, ["Exposure2012"], False)
        assert not result["refresh_failed"] and set(result["applied"]) == set(ids[1:11])
        data["token"] = result["history"]["token"]
    else:
        batch = history(engine, sid)["history"]
        assert batch["token"] == data["token"] and set(batch["eligible"]) == set(ids[1:11])
        verify_sidecars(engine, data)
        split = len(ids) // 2
        outputs = data.setdefault("outputs", {})
        if step in ("interrupt", "recover"):
            result = restart_delivery(app, data, step, split)
        else:
            selected = ids[:split] if step == "deliver" else ids[split:]
            result = engine.export_frames(sid, selected, "jpeg")
            assert not result["skipped"] and len(result["files"]) == len(selected)
        for name in result["files"]:
            if Path(name).suffix == ".xmp":
                continue
            with Image.open(name) as image:
                image.load()
                assert image.format == "JPEG" and image.info.get("icc_profile")
            outputs[name] = digest(Path(name))
        if step in ("finish", "recover"):
            assert len(outputs) == len(ids)
            assert all(digest(Path(k)) == v for k, v in outputs.items())
            verify_decisions(engine, data, card, set(ids))
            assert source_manifest(card) == data["manifest"]
            print(json.dumps({"frames": len(data["manifest"]), "picks": len(ids),
                              "verified_exports": len(outputs), "synced": len(batch["eligible"])}))


def check_shortcut(engine, status):
    if sys.platform != "darwin":
        return
    helper = Path(__file__).with_name("shortcut-status.sh")
    result = json.loads(subprocess.check_output(
        ["/bin/sh", helper], env=dict(os.environ, AOS_DATA_DIR=str(engine.root))))
    assert result.keys() == {"task", "status", "age_seconds", "percent"}
    assert result["task"] == "export" and result["status"] == status, result
    print(f"Shortcuts helper reported {status} at {result['percent']}%", flush=True)


def restart_delivery(app, data, step, split):
    from fastapi.testclient import TestClient
    from aos_engine import exporting

    engine = app.state.engine
    sid, ids = data["sid"], data["ids"]
    # Catalog order determines sequence numbers even if review interleaves cameras.
    selected = set(ids)
    order = [fid for _, fid in sorted(data["index"].items()) if fid in selected]
    assert len(order) == len(ids)
    prefix = f"/shoots/{sid}/export"
    folder = engine.root / "exports" / sid
    client = TestClient(app, headers={"Authorization": "Bearer isolated-drill"})
    if step == "interrupt":
        from aos_photo.export_presets import PresetStore
        preset = PresetStore(engine.root).upsert(dict(name="Event pairs", xmp=True, quality=95))
        plan = {"frame_ids": ids, "preset_ids": [preset["id"]], "template": "Event-{seq:04d}"}
        original = exporting.publish_unique
        saved = {}

        def interrupt_after_link(*args, **kwargs):
            path = original(*args, **kwargs)
            saved[str(path)] = [digest(path), path.stat().st_ino, path.stat().st_mtime_ns]
            if len(saved) == split:
                # The last JPEG exists, but its companion XMP hasn't been written.
                for companion in folder.rglob("*.xmp"):
                    st = companion.stat()
                    saved[str(companion)] = [digest(companion), st.st_ino, st.st_mtime_ns]
                (engine.root / "checkpoint.json").write_text(json.dumps(saved))
                os._exit(71)
            return path

        exporting.publish_unique = interrupt_after_link
    else:
        saved = json.loads((engine.root / "checkpoint.json").read_text())
        state = client.get(prefix + "/unfinished").raise_for_status().json()
        assert state["interrupted"] and state["saved"] == len(saved) == 2 * split - 1
        assert state["remaining"] == len(ids) - split + 1 and state["frame_ids"] == order
        check_shortcut(engine, "interrupted")
        plan = {"resume_job": state["job_id"]}
    job = client.post(prefix + "/delivery", json=plan).raise_for_status().json()
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        job_state = engine.get_job(job["job_id"])
        if job_state["status"] != "running":
            break
        time.sleep(.2)
    assert step == "recover" and job_state["status"] == "done", job_state["message"]
    check_shortcut(engine, "done")
    result = job_state["result"]
    assert not result["skipped"] and len(result["files"]) == 2 * len(ids), result["skipped"][:1]
    photos, sidecars = set(folder.rglob("*.jpg")), set(folder.rglob("*.xmp"))
    assert {Path(p) for p in result["files"]} == photos | sidecars
    assert len(photos) == len(sidecars) == len(ids)
    assert {p.with_suffix(".xmp") for p in photos} == sidecars
    predictions = engine.predictions_for(sid)
    from aos_engine.xmp import NAMESPACES, read_lightroom_sidecar
    assert {path.stem for path in photos} == {f"Event-{i:04d}" for i in range(1, len(ids) + 1)}
    paths = {fid: key for key, fid in data["index"].items()}
    pairs = []
    for path in sorted(sidecars):
        seq = int(path.stem.split("-")[-1])
        assert 1 <= seq <= len(ids) and path.stem == f"Event-{seq:04d}"
        fid = order[seq - 1]
        desc = ElementTree.parse(path).find(".//rdf:Description", NAMESPACES)
        assert desc.get("{%s}PredictionId" % NAMESPACES["aos"]) == predictions[fid]["prediction_id"]
        pairs.append({"source": paths[fid], "stem": path.stem, "prediction_id": predictions[fid]["prediction_id"],
                      "jpeg_sha256": digest(path.with_suffix(".jpg")), "xmp_sha256": digest(path)})
        settings = read_lightroom_sidecar(path)
        assert settings["rating"] == 5 and settings["pick"] == 1
        if fid in ids[:11]:
            assert settings["sliders"]["Exposure2012"] == .35
    print(f"Verified {len(sidecars)} paired sidecars against prediction IDs, stars and picks", flush=True)
    for name, value in saved.items():
        path = Path(name)
        assert [digest(path), path.stat().st_ino, path.stat().st_mtime_ns] == value
    print(f"Verified {len(saved)} unchanged files after forced exit", flush=True)
    verify_pixels(engine, data, photos, order)
    data["audit"] = {"preserved_files": len(saved), "review_order": [paths[fid] for fid in ids],
                     "synced": [paths[fid] for fid in ids[1:11]], "verified_pairs": pairs}
    return result


def verify_decisions(engine, data, card, selected):
    rows = engine.db.query(
        "SELECT id,path,rating,pick,user_rating,user_pick,locked_manual FROM frames WHERE shoot_id=?",
        (data["sid"],),
    )
    assert len(rows) == len(data["manifest"])
    assert {str(Path(row["path"]).relative_to(card)): row["id"] for row in rows} == data["index"]
    for row in rows:
        actual = tuple(row[key] for key in ("rating", "pick", "user_rating", "user_pick", "locked_manual"))
        expected = (5, 1, 5, 1, 1) if row["id"] in selected else (None, None, None, None, 0)
        assert actual == expected, (row["id"], actual)


def verify_sidecars(engine, data):
    from aos_engine.xmp import NAMESPACES, sidecar_name
    staging = engine.root / "sidecars" / data["sid"]
    targets = set(data["ids"][1:11])
    paths = {fid: Path(key) for key, fid in data["index"].items()}
    names = Counter(sidecar_name(p) for p in paths.values())
    expected = {}
    for fid in targets:
        name = sidecar_name(paths[fid])
        expected[(staging / fid if names[name] > 1 else staging) / name] = fid
    assert set(staging.rglob("*.xmp")) == expected.keys()
    for path, fid in expected.items():
        desc = ElementTree.parse(path).find(".//rdf:Description", NAMESPACES)
        assert desc.get("{%s}PredictionId" % NAMESPACES["aos"]) == engine.prediction(fid)["prediction_id"]
        assert float(desc.get("{%s}Exposure2012" % NAMESPACES["crs"])) == .35


def verify_pixels(engine, data, photos, order):
    """Replay by source ID outside the delivery queue, ignoring JPEG metadata."""
    from aos_engine.pipeline import save_jpeg
    from aos_photo.export_presets import _render_developed

    frames = {f["id"]: f for f in engine.list_frames(data["sid"])}
    with tempfile.TemporaryDirectory() as directory:
        reference = Path(directory) / "expected.jpg"
        for path in sorted(photos):
            fid = order[int(path.stem.split("-")[-1]) - 1]
            save_jpeg(_render_developed(engine, frames[fid]), reference, quality=95)
            with Image.open(reference) as expected, Image.open(path) as actual:
                assert actual.size == expected.size and actual.tobytes() == expected.tobytes(), path.name
    print(f"Verified {len(photos)} decoded images against individual source renders", flush=True)


def main():
    if not __debug__:
        raise SystemExit("Run without -O so the integrity checks execute.")
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--paired-names", action="store_true", help="Reuse synthetic names across cameras")
    parser.add_argument("--receipt", type=Path, help="Save checksums to a new JSON file after recovery")
    inputs.add_argument("--volliq", type=Path, help="Path to the extracted VolliQ M1 directory")
    parser.add_argument("--frames", type=int, default=3000)
    parser.add_argument("--picks", type=int, default=400)
    parser.add_argument("--interrupt", action="store_true", help="Force exits during review, settings sync and delivery, then verify recovery")
    parser.add_argument("--phase", choices=["ingest", "review-stop", "review-resume", "edit", "sync-stop", "sync", "deliver", "finish", "interrupt", "recover"], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 2 <= args.picks <= args.frames:
        parser.error("Choose at least two picks within the frame count")
    if args.receipt and not args.interrupt:
        parser.error("--receipt requires --interrupt")
    if args.receipt and (args.receipt.exists() or not args.receipt.parent.is_dir()):
        parser.error("Choose a new receipt filename in an existing directory")
    if args.phase:
        phase(Path(os.environ["AOS_DRILL_ROOT"]), args.phase, args.frames, args.picks, args.volliq,
              args.paired_names, args.receipt)
        return
    with tempfile.TemporaryDirectory(prefix="aos-event-") as directory:
        phases = ("ingest", "edit", "sync", "deliver", "finish")
        if args.interrupt:
            phases = ("review-stop", "review-resume", "edit", "sync-stop", "sync", "interrupt", "recover")
        for step in phases:
            start = time.monotonic()
            child = subprocess.run([sys.executable, __file__, *sys.argv[1:], "--phase", step],
                           env=dict(os.environ, AOS_DRILL_ROOT=directory))
            if child.returncode != (71 if step in {"review-stop", "sync-stop", "interrupt"} else 0):
                raise SystemExit(f"Unexpected exit {child.returncode} in {step}")
            print(step, round(time.monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    main()
