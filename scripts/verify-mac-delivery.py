"""Exercise the packaged engine on an isolated library, without opening user photos."""
import argparse
from collections import Counter
import base64
import io
import json
import hashlib
import shutil
import secrets
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlencode

from PIL import Image

from catalog_fixture import create_catalog
from benchmark import free_port, http_call, stop_engine, wait_healthy, wait_job, working_set



def verify_catalog(root, request, sid, item, exiftool):
    """Compare a real engine sidecar against a disposable Lightroom-shaped DB."""
    import sqlite3
    from contextlib import closing

    cat = root / "Metadata #1.lrcat"
    path = Path(item["beside"])
    attrs = ET.parse(path).find(".//{http://www.w3.org/1999/02/22-rdf-syntax-ns#}Description").attrib
    rating = int(attrs.get("{http://ns.adobe.com/xap/1.0/}Rating", "0"))
    pick = int(attrs.get("{http://ns.adobe.com/xmp/1.0/DynamicMedia/}pick", "0"))
    exposure = float(attrs["{http://ns.adobe.com/camera-raw-settings/1.0/}Exposure2012"])
    create_catalog(cat, path.parent / item["filename"], rating, pick, f"s = {{ Exposure2012 = {exposure} }}")
    base = f"/shoots/{sid}"
    fid = item["id"]
    row = next(i for i in request(base+"/write-plan", {})["items"] if i["id"] == fid)
    body = {"path":str(cat), "revisions":{fid:row["revision"]}}
    before = cat.read_bytes()
    check = request(base+"/check-catalog", body)
    if check["issues"] != {fid: []} or cat.read_bytes() != before:
        raise RuntimeError("Catalog check did not match the engine sidecar")
    with closing(sqlite3.connect(cat)) as db:
        db.execute("UPDATE Adobe_images SET rating=?", (1 if rating != 1 else 2,))
        db.commit()
    before = cat.read_bytes()
    sidecar = path.read_bytes()
    changed = request(base+"/check-catalog", body)
    if (changed["issues"] != {fid:["Rating"]} or changed["revision"] == check["revision"]
            or changed["comparisons"] != {fid: {"Rating": [1 if rating != 1 else 2, rating]}}
            or cat.read_bytes() != before or path.read_bytes() != sidecar):
        raise RuntimeError("External catalog rating was missed or changed")
    print("Verified a catalog match and an external rating difference without modifying either input.", flush=True)
    with closing(sqlite3.connect(cat)) as db:
        db.execute("UPDATE Adobe_images SET rating=?", (rating,))
        texture = attrs.get("{http://ns.adobe.com/camera-raw-settings/1.0/}Texture")
        old_texture = None if texture is None else float(texture)
        new_texture = 5 if old_texture != 5 else 6
        settings = ("s = { Exposure2012 = " + str(exposure) + ", Texture = " + str(new_texture) +
                    ', CameraProfile="Private profile", ParametricShadows=-14, ParametricMidtoneSplit=53, '
                    'Look={ Name="Private look", Parameters={ParametricShadows=-20} }' +
                    ", ToneCurvePV2012Blue = {0,0,128,134,255,255}" +
                    ", CropTop = 0, CropBottom = 1, CropLeft = 0.125, CropRight = 1, "
                    "MaskGroupBasedCorrections = { { Exposure2012 = 4 } } }")
        db.execute("UPDATE Adobe_imageDevelopSettings SET text=?", (settings,))
        db.commit()
    before = cat.read_bytes()
    changed = request(base+"/check-catalog", body)
    if (changed["issues"] != {fid:["Texture", "Curve shadows", "Midtone split", "Camera profile",
                                    "Creative profile needs review", "Crop Left", "Blue curve", "Local edits need review"]}
            or changed["comparisons"] != {fid: {"Texture": [new_texture, old_texture], "Curve shadows": [-14, 0],
                                                "Midtone split": [53, 50], "Crop Left": [.125, 0]}}
            or cat.read_bytes() != before or path.read_bytes() != sidecar):
        raise RuntimeError("Crop or mask difference was missed or modified")
    print("Verified camera and creative profiles, parametric and blue curves, texture, crop and local edits on the packaged reader.", flush=True)

    # Exercise expanded RDF written independently by the bundled ExifTool.
    edits = dict(SplitToningShadowHue=214, SplitToningShadowSaturation=17, ColorGradeShadowLum=-9,
                 ColorGradeMidtoneHue=32, ColorGradeMidtoneSat=8, ColorGradeMidtoneLum=3,
                 SplitToningHighlightHue=40, SplitToningHighlightSaturation=11, ColorGradeHighlightLum=6,
                 ColorGradeGlobalHue=220, ColorGradeGlobalSat=13, ColorGradeGlobalLum=4,
                 ColorGradeBlending=70, SplitToningBalance=-15, PostCropVignetteAmount=-12,
                 PostCropVignetteMidpoint=37, PostCropVignetteFeather=60, PostCropVignetteRoundness=10,
                 GrainAmount=9, GrainSize=22, GrainFrequency=45, ShadowTint=-4,
                 RedHue=-8, RedSaturation=4, GreenHue=-3, GreenSaturation=7, BlueHue=12, BlueSaturation=9)
    with closing(sqlite3.connect(cat)) as db:
        db.execute("UPDATE Adobe_imageDevelopSettings SET text=?", (f"s = {{ Exposure2012 = {exposure} }}",))
        db.commit()
    original = path.read_bytes()
    try:
        subprocess.run([exiftool, "-overwrite_original", *[f"-XMP-crs:{k}={v}" for k,v in edits.items()],
                        path], check=True, stdout=subprocess.DEVNULL)
        edited = path.read_bytes()
        # Read the third-party packet in place. Test Apple compatibility on
        # the actual AOS metadata-only output, without rewriting the input.
        metadata = dict(frame_ids=[fid], beside=False, action="preview", metadata=dict(city="Lyon"))
        entry, = request(base+"/write-iptc", metadata)["items"]
        metadata.update(action="apply", tokens={fid:entry["token"]})
        saved = request(base+"/write-iptc", metadata)
        if saved["failures"] or len(saved["items"]) != 1 or path.read_bytes() != edited:
            raise RuntimeError("Could not stage the external XMP independently")
        staged = Path(saved["items"][0]["path"])
        if staged == path or not staged.resolve().is_relative_to(root.resolve()):
            raise RuntimeError("Unexpected metadata staging path")
        subprocess.run(["xcrun", "swift", Path(__file__).with_name("verify-mac-metadata.swift"),
                        "--effects", staged, json.dumps(edits)], check=True)
        row = next(i for i in request(base+"/write-plan", {})["items"] if i["id"] == fid)
        body["revisions"][fid] = row["revision"]
        before = cat.read_bytes()
        report = request(base+"/check-catalog", body)
        if (len(report["issues"][fid]) != len(edits) or len(report["comparisons"][fid]) != len(edits)
                or report["comparisons"][fid].get("Shadow hue") != [0,214]
                or report["comparisons"][fid].get("Grading blending") != [50,70]
                or cat.read_bytes() != before or path.read_bytes() != edited):
            raise RuntimeError(f"External grading check failed: {report['issues'][fid]}")
        with closing(sqlite3.connect(cat)) as db:
            text = "s = { Exposure2012 = " + str(exposure) + ", "
            text += ", ".join(f"{k}={v}" for k,v in edits.items()) + " }"
            db.execute("UPDATE Adobe_imageDevelopSettings SET text=?", (text,))
            db.commit()
        before = cat.read_bytes()
        if (request(base+"/check-catalog", body)["issues"] != {fid: []}
                or cat.read_bytes() != before or path.read_bytes() != edited):
            raise RuntimeError("Matching color and effects did not clear the catalog warning")
        print("Verified 28 external color and effect differences and a subsequent match.", flush=True)
    finally:
        path.write_bytes(original)


def verify_eye_review(request, sid, originals):
    """Compare stored cull results with a second detector pass over each preview."""
    frames = request(f"/shoots/{sid}/frames?review=true")["frames"]
    if Counter(f["filename"] for f in frames) != Counter(p.name for p in originals):
        raise RuntimeError("Eye review and staged inventories differ")
    states = Counter()
    for frame in frames:
        payload = request(f"/frames/{frame['id']}/eye-zoom")
        faces = {face["face_idx"]: face for face in frame["faces"]}
        crops = payload["crops"]
        if len(faces) != len(frame["faces"]) or Counter(c["face_idx"] for c in crops) != Counter(faces.keys()):
            raise RuntimeError("Eye crops lost or duplicated a detection")
        if payload["eyes"] != frame["eyes"]:
            raise RuntimeError("Inspector summary differs from saved cull")
        for crop in crops:
            face = faces[crop["face_idx"]]
            if face["bbox"] != crop["bbox"]:
                raise RuntimeError("A crop points at the wrong face")
            score = face["eye_open_score"]
            state = ("unknown" if face["eyes_unmeasured"] else "open" if score >= .55
                     else "partial" if score >= .35 else "closed")
            expected = None if state == "unknown" else state == "open"
            if crop["eyes"] != state or crop["eyes_open"] is not expected or crop["blink"] is not (state == "closed"):
                raise RuntimeError("Inconsistent eye assessment")
            states[state] += 1
    if not states:
        raise RuntimeError("Use a sample with detected faces")
    for path, digest in originals.items():
        if hashlib.sha256(path.read_bytes()).digest() != digest:
            raise RuntimeError("A staged source changed during face review")
    print(json.dumps({"photos": len(frames), "multiple_faces": sum(len(f["faces"]) > 1 for f in frames),
                      "faces": sum(states.values()), "states": states}))


# CC0 samples from raw.pixls.us, named by repository ID.
CAMERA_SAMPLES = {
    "771.CR2": "ec069b178b9383d80c72f8cdc1b79bd54ca451e7c20793b109d8ad73bef6bdf6",
    "3069.RAF": "929d4ab996145d06787a684154585d00b01c68240e3aead0a3193232259c1849",
    "2783.RAF": "95b33021160b239ceb1a09d46a1b29cb60cb7dd47581feb126b337c219091754",
    "865.RAF": "f756ad5be551a8b3e1b503a8a6f7e8e637fba519c0b0f8c79dd58e94b0287602",
    "898.NEF": "f90deb2819863f5a6ca9913c255fdd83a94963f4284eb88df9d389da7a6c7665",
    "4659.CR3": "74abb0a113d075ad9887a058082f40dd2a938c4813a08474d82356f11a027778",
    "2545.RW2": "e7ba64725da183b07af44eb3ff66d4e84c08480dd6b2fff7eb3312bb4989df50",
    "772.CR2": "bca87871cd91523e0ff4450a51a1a677de9241c3110b213b99198b9ed3751f66",
}


def stage_cameras(folder, source, originals, dimensions):
    import rawpy

    source.mkdir()
    for name, expected in CAMERA_SAMPLES.items():
        path = folder / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing public fixture {name}")
        copy = Path(shutil.copyfile(path, source / name))
        digest = hashlib.sha256(copy.read_bytes()).digest()
        if digest.hex() != expected:
            raise ValueError(f"Unexpected public fixture digest for {name}")
        originals[copy] = digest
        with rawpy.imread(str(copy)) as raw:
            dimensions[name] = (raw.sizes.width, raw.sizes.height)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--frames", type=int, default=3)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--camera-folder", type=Path, help="Use the eight public CC0 camera fixtures")
    inputs.add_argument("--jpeg-folder", type=Path, help="Use isolated copies of public JPEG fixtures")
    parser.add_argument("--eyes-only", action="store_true", help="Check culling and eye crops instead of delivery")
    args = parser.parse_args()
    if args.camera_folder:
        args.frames = len(CAMERA_SAMPLES)
    if args.frames < 3:
        parser.error("Use at least three frames.")
    subprocess.run(["bash", Path(__file__).with_name("verify-mac-runtime.sh"), args.app], check=True)
    app = args.app.resolve()
    subprocess.run(["codesign", "--verify", "--strict", "--deep", app], check=True)
    resources = app / "Contents/Resources"
    port = free_port()
    token = secrets.token_urlsafe(36)

    def request(route, body=None):
        status, result = http_call(port, "GET" if body is None else "POST", route, token, body)
        if status != 200 or not isinstance(result, dict):
            raise RuntimeError(f"{route} returned {status}")
        return result

    with tempfile.TemporaryDirectory(prefix="aos-release-") as tmp:
        root = Path(tmp)
        source = root / "samples"
        originals = {}
        dimensions = {}
        if args.camera_folder:
            stage_cameras(args.camera_folder, source, originals, dimensions)
        elif args.jpeg_folder:
            source.mkdir()
            for path in args.jpeg_folder.iterdir():
                if path.is_file() and path.suffix.lower() in (".jpg", ".jpeg"):
                    copy = Path(shutil.copyfile(path, source / path.name))
                    originals[copy] = hashlib.sha256(copy.read_bytes()).digest()
                    with Image.open(copy) as im:
                        dimensions[copy.name] = sorted(im.size)
            if len(originals) != args.frames:
                parser.error("Expected --frames JPEG samples in the specified folder")
        else:
            for copy in working_set(args.frames, source):
                originals[copy] = hashlib.sha256(copy.read_bytes()).digest()
        env = dict(AOS_DATA_DIR=str(root / "library"), AOS_ENGINE_TOKEN=token, AOS_ENGINE_PORT=str(port),
                   HOME=tmp, OMP_NUM_THREADS="1", PATH=f"{resources}/exiftool:/usr/bin:/bin")
        start = time.monotonic()
        with (root / "engine.log").open("w") as log:
            proc = subprocess.Popen([resources / "engine/aos-engine"], cwd=root, env=env,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            wait_healthy(port, proc, 90)
            boot = time.monotonic()
            report = request("/import/inspect?" + urlencode({"path": str(source), "previews": "true"}))
            if report["count"] != args.frames or len(report["previews"]) != 3:
                raise RuntimeError("Missing folder previews or incorrect photo count")
            for item in report["previews"]:
                with Image.open(io.BytesIO(base64.b64decode(item["jpeg"], validate=True))) as preview:
                    preview.load()
                    if preview.format != "JPEG" or max(preview.size) > 320 or preview.getexif():
                        raise RuntimeError("Unexpected folder thumbnail format or metadata")
            print("Verified 3 folder previews", flush=True)
            if args.eyes_only:
                job = request("/shoots", {"path": str(source), "workflow": "cull"})
                sid = wait_job(port, token, job["job_id"], 1200)["shoot_id"]
                verify_eye_review(request, sid, originals)
                return
            job = request("/shoots", {"path": str(source), "workflow": "edit"})
            sid = wait_job(port, token, job["job_id"], 600)["shoot_id"]
            frames = request(f"/shoots/{sid}/proof")["frames"]
            if len(frames) != args.frames or not all(f["rendered"] for f in frames):
                raise RuntimeError("Missing edited previews")
            if args.camera_folder:
                offsets = {"865.RAF": 1, "3069.RAF": -1}
                for frame in frames:
                    row = request(f"/frames/{frame['id']}")
                    if row["raf_ev"] != offsets.get(row["filename"], 0):
                        raise RuntimeError("Incorrect RAF exposure offset")
            proof = time.monotonic()
            print(f"Verified {len(frames)} edited previews", flush=True)
            # Check scoped staging and adjacent writes in this disposable directory.
            plan = request(f"/shoots/{sid}/write-plan", {})
            items = plan["items"]
            if len(items) != len(frames):
                raise RuntimeError("Missing edited photos in XMP plan")
            target = items[1]
            for beside in (False, True):
                key = "beside" if beside else "staged"
                path = Path(target[key])
                if not path.resolve().is_relative_to(root.resolve()):
                    raise RuntimeError("XMP destination outside test library")
                revision = target["revision" if beside else "staged_revision"]
                payload = {"frame_ids": [target["id"]], "beside": beside,
                           "revisions": {target["id"]: revision}}
                output = request(f"/shoots/{sid}/write-xmp", payload)
                if output["failures"] or output["files"] != [str(path)]:
                    raise RuntimeError("Incorrect XMP selection")
                ET.parse(path)
                if "crs:Exposure2012" not in path.read_text(encoding="utf-8"):
                    raise RuntimeError("Missing exposure in XMP")
                if any(Path(item[key]).exists() for item in items if item != target):
                    raise RuntimeError("Unexpected XMP output for an unselected photo")
                if not beside:
                    staged = path.read_bytes()
                    current = request(f"/shoots/{sid}/write-plan", {})
                    review = next(row for row in current["items"] if row["id"] == target["id"])
                    if not review["staged_existing"]:
                        raise RuntimeError("Staged replacement absent from plan")
                    payload["revisions"][target["id"]] = review["staged_revision"]
                    external = staged + b"<!-- outside edit -->"
                    path.write_bytes(external)
                    refused = request(f"/shoots/{sid}/write-xmp", payload)
                    if refused["files"] or len(refused["failures"]) != 1 or path.read_bytes() != external:
                        raise RuntimeError("An unreviewed staged modification was overwritten")
                    print("Verified changed staged XMP was preserved", flush=True)
            print("Verified selected XMP in staging and beside the original", flush=True)
            verify_catalog(root, request, sid, target, resources / "exiftool/exiftool")
            checked = set()
            # The public A7R II facade has detail at all four corners.
            # A rotated, expanded black canvas used to pass the size check.
            facade = None
            if not dimensions and args.frames == 3:
                facade = next(f for f in frames if f["filename"].endswith("a7rii-12bit-compressed.ARW"))
            corners_checked = set()
            for fmt, selected in (("jpeg", frames), ("tiff", [facade] if facade else frames[:1])):
                for i in range(0, len(selected), 6):
                    batch = selected[i:i+6]
                    result = request("/export", {"shoot_id": sid, "format": fmt, "frame_ids": [f["id"] for f in batch]})
                    if result["skipped"] or len(result["files"]) != len(batch):
                        raise RuntimeError(f"Incomplete {fmt} delivery")
                    for path in result["files"]:
                        with Image.open(path) as image:
                            image.load()
                            if image.format.lower() != fmt or not image.info.get("icc_profile") or (not dimensions and max(image.size) < 5000):
                                raise RuntimeError(f"Invalid full resolution {fmt}")
                            if fmt == "tiff" and image.tag_v2[258] != (16, 16, 16):
                                raise RuntimeError("Invalid TIFF bit depth")
                            if facade and Path(path).stem == Path(facade["filename"]).stem:
                                w, h = image.size
                                for xy in ((0, 0), (w-1, 0), (0, h-1), (w-1, h-1)):
                                    if max(image.getpixel(xy)) < 10:
                                        raise RuntimeError(f"Black fill at {xy} in straightened {fmt}")
                                corners_checked.add(fmt)
                        checked.add(path)
            if facade:
                if corners_checked != {"jpeg", "tiff"}:
                    raise RuntimeError("Missing straightened sample in print or archive")
                print("Verified four populated corners in the A7R II JPEG and TIFF", flush=True)
            exported = time.monotonic()
            if args.camera_folder or (not args.jpeg_folder and args.frames == 3):
                pair_job = request(f"/shoots/{sid}/export/delivery", {
                    "preset_ids": ["archive", "display-p3"], "template": "{original}",
                    "frame_ids": [f["id"] for f in frames],
                })
                pair = wait_job(port, token, pair_job["job_id"], 1200)["result"]
                if pair.get("skipped") or len(set(pair["files"])) != 2 * len(frames):
                    raise RuntimeError("Incomplete RAW color delivery")
                if args.camera_folder:
                    expected = {Path(name).stem: size for name, size in dimensions.items()}
                    for preset in ("archive", "display-p3"):
                        for stem, size in expected.items():
                            with Image.open(Path(pair["output_folder"]) / preset / (stem + ".tif")) as tif:
                                if tif.size != size:
                                    raise RuntimeError(f"{stem} expected {size}, received {tif.size}")
                subprocess.run([sys.executable, Path(__file__).with_name("verify-mac-color.py"),
                                "--delivery", pair["output_folder"], "--raw-check"], check=True)
                print(f"Verified {2 * len(frames)} additional 16-bit archive and Display P3 TIFFs", flush=True)
            # Only the disposable sample shoot is reset. Compare the recipe and
            # override history after the last export, when the shoot has advanced.
            base = f"/shoots/{sid}"
            fid = target["id"]
            request(f"/frames/{fid}/flag", {"pick": 1, "rating": 4, "label": "Blue"})
            request(base + "/overrides", {"frame_id": fid, "slider": "Exposure2012", "value": 0.45})
            stage = request(base)["status"]
            def recipes():
                return [request(f"/frames/{item['id']}")["prediction"] for item in items]
            before = recipes()
            if not all(before):
                raise RuntimeError("Missing Develop recipe before undo")
            request(base + "/undo-cull", {})
            photo = request(f"/frames/{fid}")
            if (before != recipes() or request(base)["status"] != stage or photo["cull_score"] is not None
                    or (photo["pick"], photo["rating"], photo["label"], photo["locked_manual"]) != (1, 4, "Blue", 1)):
                raise RuntimeError("Undo cull altered saved edits, status or manual decisions")
            if any(row["cull_score"] is not None for row in request(base + "/frames")["frames"]):
                raise RuntimeError("Automated culling results remain after undo")
            print("Verified Undo cull preserves edits, manual decisions and delivery stage", flush=True)
            for path, digest in originals.items():
                if hashlib.sha256(path.read_bytes()).digest() != digest:
                    raise RuntimeError("Original modified during delivery or undo")
            if dimensions:
                sizes = []
                for path in checked:
                    with Image.open(path) as image:
                        if image.format == "JPEG":
                            sizes.append(image.size if args.camera_folder else sorted(image.size))
                if sorted(sizes) != sorted(dimensions.values()):
                    raise RuntimeError("JPEG dimensions changed during export")
            if len(checked) != len(frames) + 1:
                raise RuntimeError("Output filename collision")
            print(json.dumps({"sample_frames": len(frames), "verified_files": len(checked),
                              "boot_seconds": round(boot-start, 2), "import_to_proof_seconds": round(proof-boot, 2),
                              "export_and_check_seconds": round(exported-proof, 2)}))
        finally:
            stop_engine(proc)


if __name__ == "__main__":
    main()
