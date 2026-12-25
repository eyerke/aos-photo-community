"""Offline, read-only comparison of Imagen master ratings and AOS preview culling.

Close the source apps first. One project per run. Ratings and group IDs are
used for reporting only. Cached Lightroom previews can include edits and
selection bias, so this reports overlap, never accuracy or RAW parity.
"""
import argparse
import json
import sqlite3
import sys
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_engine.embeddings import resolve_embedding
from aos_engine.features import catalog_exposure_to_physical, features_from_preview
from aos_engine.service import Engine


def local(path):
    return path.is_file() and (sys.platform != "darwin" or not (path.stat().st_flags & 0x40000000))


def read_only(path):
    if not local(path):
        raise ValueError("A local database is required.")
    if Path(str(path) + "-wal").exists():
        snapshot = sqlite3.connect(":memory:")
        source = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            source.backup(snapshot)
        finally:
            source.close()
        return snapshot
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def compare(project, catalog, zone, root, sensitivity=0.25, keepers=1):
    source = read_only(project)
    lr = read_only(catalog)
    previews = catalog.with_name(catalog.stem + " Previews.lrdata")
    cache = read_only(previews / "previews.db")
    pointers = {i: (u, h, o) for i, u, h, o in cache.execute(
        "SELECT imageId,uuid,digest,orientation FROM ImageCacheEntry")}
    lookup = defaultdict(list)
    for i, name, t, av, tv, iso in lr.execute("""
            SELECT a.id_local,f.baseName,a.captureTime,e.aperture,e.shutterSpeed,e.isoSpeedRating
            FROM Adobe_images a JOIN AgLibraryFile f ON f.id_local=a.rootFile
            LEFT JOIN AgHarvestedExifMetadata e ON e.image=a.id_local WHERE a.masterImage IS NULL"""):
        if name and t:
            lookup[name.casefold(), t[:19]].append((i, av, tv, iso))
    entries = source.execute("""
        SELECT i.file_path,i.datetime_original,i.group_id,m.star_rating,i.camera_model
        FROM images i JOIN image_versions v ON i.image_id=v.image_id
        JOIN image_metadata m ON v.id=m.image_version_id WHERE v.is_master=1""").fetchall()
    candidates = defaultdict(list)
    for path, timestamp, group, rating, camera in entries:
        if not timestamp or rating is None:
            continue
        stamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            continue
        key = Path(path).stem.casefold(), stamp.astimezone(zone).strftime("%Y-%m-%dT%H:%M:%S")
        candidates[key].append((group, rating, camera))
    engine = Engine(root)
    frames = []
    labels = {}
    started = perf_counter()
    for key, matches in candidates.items():
        if len(matches) != 1 or len(lookup[key]) != 1:
            continue
        i, av, tv, iso = lookup[key][0]
        if i not in pointers:
            continue
        uuid, digest, orientation = pointers[i]
        rotations = {"AB": 0, "DA": 270, "BC": 90, "CD": 180}
        if orientation not in rotations:
            continue
        files = [f for f in (previews / uuid[0] / uuid[:4]).glob(f"{uuid}-{digest}_*")
                 if local(f) and f.name.split("_")[-1].isdigit()]
        if not files:
            continue
        src = max(files, key=lambda f: int(f.name.split("_")[-1]))
        fid = str(len(frames) + 1)
        dest = root / (fid + ".jpg")
        with Image.open(src) as image:
            image.thumbnail((864, 864))
            image.rotate(rotations[orientation], expand=True).convert("RGB").save(dest, quality=95)
        group, rating, camera = matches[0]
        labels[fid] = group, rating
        aperture, shutter = catalog_exposure_to_physical(av, tv)
        feat = features_from_preview(str(dest), dict(aperture=aperture, shutter=shutter, iso=iso)).tolist()
        emb = resolve_embedding({"preview_path": str(dest)}, root=root)
        if emb["backend"] != "dinov2-onnx":
            raise RuntimeError("Production DINOv2 unavailable")
        frames.append((fid, "test", key[0], str(dest), str(dest), key[1], camera, iso, aperture, shutter,
                       json.dumps(feat), feat[4], feat[5], json.dumps(emb), len(frames)))
    if not frames:
        raise ValueError("No unambiguous local matches.")
    engine.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES ('test','','','ingested','')")
    engine.db.executemany("""INSERT INTO frames
        (id,shoot_id,filename,path,preview_path,captured_at,camera,iso,aperture,shutter,
         features_json,clip_hi,clip_lo,embedding_json,sort_index)
         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", frames)
    prepared = perf_counter()
    job = engine.create_job("cull", "test")
    summary = engine.cull("test", sensitivity, keepers, job["id"])
    ranked = engine.list_frames("test")
    default = {f["id"] for f in ranked if f["pick"] == 1}
    imagen = {fid for fid, (_, rating) in labels.items() if rating == 5}
    if not imagen:
        raise ValueError("No five-star selections to compare.")
    engine.select_top("test", len(imagen))
    selected = {f["id"] for f in engine.list_frames("test") if f["pick"] == 1}
    def metrics(ids):
        return {"selected": len(ids), "shared_with_imagen": len(ids & imagen),
                "capture_seconds": len({f["captured_at"] for f in ranked if f["id"] in ids}),
                "imagen_groups": len({labels[fid][0] for fid in ids if labels[fid][0] is not None})}
    return {"sensitivity": sensitivity, "keepers": keepers, "project_frames": len(entries), "matched": len(frames), "groups": summary["groups"],
            "vision_faces": engine.db.query_one("SELECT count(*) AS n FROM faces WHERE backend='vision'")["n"],
            "imagen_five_star": metrics(imagen), "aos_default": metrics(default), "aos_target": metrics(selected),
            "preview_prep_s": round(prepared-started, 3), "cull_and_select_s": round(perf_counter()-prepared, 3),
            "limitation": "Selected Lightroom preview subset. Overlap is not correctness."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--timezone", required=True, help="IANA camera timezone")
    parser.add_argument("--sensitivity", type=float, default=0.25)
    parser.add_argument("--keepers", type=int, default=1)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aos-cull-") as tmp:
        print(json.dumps(compare(args.project, args.catalog, ZoneInfo(args.timezone), Path(tmp), args.sensitivity, args.keepers), indent=2))
