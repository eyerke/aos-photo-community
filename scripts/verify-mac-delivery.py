"""Exercise the packaged engine on an isolated library, without opening user photos."""
import argparse
import base64
import io
import json
import hashlib
import shutil
import secrets
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlencode

from PIL import Image

from benchmark import free_port, http_call, stop_engine, wait_healthy, wait_job, working_set


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--frames", type=int, default=3)
    parser.add_argument("--jpeg-folder", type=Path, help="Use isolated copies of public JPEG fixtures")
    args = parser.parse_args()
    if args.frames < 3:
        parser.error("Use at least three frames.")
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
        if args.jpeg_folder:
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
            job = request("/shoots", {"path": str(source), "workflow": "edit"})
            sid = wait_job(port, token, job["job_id"], 600)["shoot_id"]
            frames = request(f"/shoots/{sid}/proof")["frames"]
            if len(frames) != args.frames or not all(f["rendered"] for f in frames):
                raise RuntimeError("Missing edited previews")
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
            checked = set()
            for fmt, selected in (("jpeg", frames), ("tiff", frames[:1])):
                for i in range(0, len(selected), 6):
                    batch = selected[i:i+6]
                    result = request("/export", {"shoot_id": sid, "format": fmt, "frame_ids": [f["id"] for f in batch]})
                    if result["skipped"] or len(result["files"]) != len(batch):
                        raise RuntimeError(f"Incomplete {fmt} delivery")
                    for path in result["files"]:
                        with Image.open(path) as image:
                            image.load()
                            if image.format.lower() != fmt or not image.info.get("icc_profile") or (not args.jpeg_folder and max(image.size) < 5000):
                                raise RuntimeError(f"Invalid full resolution {fmt}")
                            if fmt == "tiff" and image.tag_v2[258] != (16, 16, 16):
                                raise RuntimeError("Invalid TIFF bit depth")
                        checked.add(path)
            exported = time.monotonic()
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
            if args.jpeg_folder:
                sizes = []
                for path in checked:
                    with Image.open(path) as image:
                        if image.format == "JPEG":
                            sizes.append(sorted(image.size))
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
