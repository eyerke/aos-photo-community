"""Exercise a synthetic two-camera JPEG event in a new isolated library."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from xml.etree import ElementTree

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def phase(root, step, count, picks):
    os.environ.update(AOS_DATA_DIR=str(root / "library"), AOS_ENGINE_TOKEN="isolated-drill")
    from aos_photo.server import create_app
    app = create_app(root / "library")
    engine = app.state.engine
    card = root / "Event"
    state = root / "state.json"
    data = json.loads(state.read_text()) if state.exists() else {}
    if step in ("ingest", "review-stop"):
        card.mkdir()
        for i in range(count):
            path = card / f"CAM_{i % 2}_{i:05}.jpg"
            photo = Image.new("RGB", (320, 216), (32 + i % 190, 94, 123))
            ImageDraw.Draw(photo).text((12, 42), path.stem, fill="white")
            tags = Image.Exif()
            tags[272] = f"Camera {i % 2}"
            photo.save(path, exif=tags)
        data["manifest"] = {p.name: digest(p) for p in card.iterdir()}
        job = engine.create_job("import")["id"]
        result = engine.import_folder(str(card), "Event", job)
        engine.finish_job(job, result)
        assert result["imported"] == count and not result["skipped"], str(result)[:400]
        sid = data["sid"] = result["shoot_id"]
        rows = engine.db.query("SELECT id,camera FROM frames WHERE shoot_id=? ORDER BY sort_index", (sid,))
        assert len(rows) == count and len({r["camera"] for r in rows}) == 2
        data["ids"] = [rows[i * count // picks]["id"] for i in range(picks)]
        if step == "review-stop":
            state.write_text(json.dumps(data))
        for i, fid in enumerate(data["ids"], 1):
            engine.set_flag(fid, pick=1, rating=5)
            if step == "review-stop" and i == picks // 2:
                os._exit(71)
    elif step == "review-resume":
        saved = engine.db.query("SELECT id FROM frames WHERE shoot_id=? AND rating=5 AND pick=1 "
                                "AND user_rating=5 AND user_pick=1", (data["sid"],))
        assert {row["id"] for row in saved} == set(data["ids"][:picks // 2])
        print(f"Verified {len(saved)} saved ratings after forced exit", flush=True)
        for fid in data["ids"][picks // 2:]:
            engine.set_flag(fid, pick=1, rating=5)
    else:
        resume(app, data, step, card)
    state.write_text(json.dumps(data))


def resume(app, data, step, card):
    engine = app.state.engine
    from aos_photo.transfer import apply_transfer, history
    sid, ids = data["sid"], data["ids"]
    rows = engine.db.query("SELECT id FROM frames WHERE shoot_id=? AND rating=5 AND pick=1", (sid,))
    assert {row["id"] for row in rows} == set(ids)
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
        verify_sidecars(engine.root, data)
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
            assert {p.name: digest(p) for p in card.iterdir()} == data["manifest"]
            print(json.dumps({"frames": len(data["manifest"]), "picks": len(ids),
                              "verified_exports": len(outputs), "synced": len(batch["eligible"])}))


def restart_delivery(app, data, step, split):
    from fastapi.testclient import TestClient
    from aos_engine import exporting

    engine = app.state.engine
    sid, ids = data["sid"], data["ids"]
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
        assert state["remaining"] == len(ids) - split + 1 and state["frame_ids"] == ids
        plan = {"resume_job": state["job_id"]}
    job = client.post(prefix + "/delivery", json=plan).raise_for_status().json()
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        job_state = engine.get_job(job["job_id"])
        if job_state["status"] != "running":
            break
        time.sleep(.2)
    assert step == "recover" and job_state["status"] == "done", job_state["message"]
    result = job_state["result"]
    assert not result["skipped"] and len(result["files"]) == 2 * len(ids), result["skipped"][:1]
    photos, sidecars = set(folder.rglob("*.jpg")), set(folder.rglob("*.xmp"))
    assert {Path(p) for p in result["files"]} == photos | sidecars
    assert len(photos) == len(sidecars) == len(ids)
    assert {p.with_suffix(".xmp") for p in photos} == sidecars
    predictions = engine.predictions_for(sid)
    from aos_engine.xmp import NAMESPACES, read_lightroom_sidecar
    for path in sidecars:
        seq = int(path.stem.split("-")[-1])
        assert 1 <= seq <= len(ids) and path.stem == f"Event-{seq:04d}"
        fid = ids[seq - 1]
        desc = ElementTree.parse(path).find(".//rdf:Description", NAMESPACES)
        assert desc.get("{%s}PredictionId" % NAMESPACES["aos"]) == predictions[fid]["prediction_id"]
        settings = read_lightroom_sidecar(path)
        assert settings["rating"] == 5 and settings["pick"] == 1
        if fid in ids[:11]:
            assert settings["sliders"]["Exposure2012"] == .35
    print(f"Verified {len(sidecars)} paired sidecars against prediction IDs, stars and picks", flush=True)
    for name, value in saved.items():
        path = Path(name)
        assert [digest(path), path.stat().st_ino, path.stat().st_mtime_ns] == value
    print(f"Verified {len(saved)} unchanged files after forced exit", flush=True)
    return result


def verify_sidecars(library, data):
    files = list((library / "sidecars" / data["sid"]).glob("*.xmp"))
    assert len(files) == len(data["ids"][1:11])
    for path in files:
        key = "{http://ns.adobe.com/camera-raw-settings/1.0/}Exposure2012"
        assert any(float(node.get(key)) == .35 for node in ElementTree.parse(path).iter() if key in node.attrib)


def main():
    if not __debug__:
        raise SystemExit("Run without -O so the integrity checks execute.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", type=int, default=3000)
    parser.add_argument("--picks", type=int, default=400)
    parser.add_argument("--interrupt", action="store_true", help="Force exits during review, settings sync and delivery, then verify recovery")
    parser.add_argument("--phase", choices=["ingest", "review-stop", "review-resume", "edit", "sync-stop", "sync", "deliver", "finish", "interrupt", "recover"], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 2 <= args.picks <= args.frames:
        parser.error("Choose at least two picks within the frame count")
    if args.phase:
        phase(Path(os.environ["AOS_DRILL_ROOT"]), args.phase, args.frames, args.picks)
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
