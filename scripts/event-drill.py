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
    engine = create_app(root / "library").state.engine
    card = root / "Event"
    state = root / "state.json"
    data = json.loads(state.read_text()) if state.exists() else {}
    if step == "ingest":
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
        for fid in data["ids"]:
            engine.set_flag(fid, pick=1, rating=5)
    else:
        resume(engine, data, step, card)
    state.write_text(json.dumps(data))


def resume(engine, data, step, card):
    from aos_photo.transfer import apply_transfer, history
    sid, ids = data["sid"], data["ids"]
    rows = engine.db.query("SELECT id FROM frames WHERE shoot_id=? AND rating=5 AND pick=1", (sid,))
    assert {row["id"] for row in rows} == set(ids)
    if step == "edit":
        job = engine.create_job("edit", sid)["id"]
        result = engine.edit(sid, "ey", None, job, frame_ids=ids)
        engine.finish_job(job, result)
        assert set(engine.predictions_for(sid)) == set(ids)
    elif step == "sync":
        engine.override(ids[0], "Exposure2012", .35)
        result = apply_transfer(engine, sid, ids[0], ids[1:11], {}, ["Exposure2012"], False)
        assert not result["refresh_failed"] and set(result["applied"]) == set(ids[1:11])
        data["token"] = result["history"]["token"]
    else:
        batch = history(engine, sid)["history"]
        assert batch["token"] == data["token"] and set(batch["eligible"]) == set(ids[1:11])
        verify_sidecars(engine.root, data)
        split = len(ids) // 2
        selected = ids[:split] if step == "deliver" else ids[split:]
        result = engine.export_frames(sid, selected, "jpeg")
        assert not result["skipped"] and len(result["files"]) == len(selected)
        outputs = data.setdefault("outputs", {})
        for name in result["files"]:
            with Image.open(name) as image:
                image.load()
                assert image.format == "JPEG" and image.info.get("icc_profile")
            outputs[name] = digest(Path(name))
        if step == "finish":
            assert len(outputs) == len(ids)
            assert all(digest(Path(k)) == v for k, v in outputs.items())
            assert {p.name: digest(p) for p in card.iterdir()} == data["manifest"]
            print(json.dumps({"frames": len(data["manifest"]), "picks": len(ids),
                              "verified_exports": len(outputs), "synced": len(batch["eligible"])}))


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
    parser.add_argument("--phase", choices=["ingest", "edit", "sync", "deliver", "finish"], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 2 <= args.picks <= args.frames:
        parser.error("Choose at least two picks within the frame count")
    if args.phase:
        phase(Path(os.environ["AOS_DRILL_ROOT"]), args.phase, args.frames, args.picks)
        return
    with tempfile.TemporaryDirectory(prefix="aos-event-") as directory:
        for step in ("ingest", "edit", "sync", "deliver", "finish"):
            start = time.monotonic()
            subprocess.run([sys.executable, __file__, *sys.argv[1:], "--phase", step],
                           env=dict(os.environ, AOS_DRILL_ROOT=directory), check=True)
            print(step, round(time.monotonic() - start, 2), flush=True)


if __name__ == "__main__":
    main()
