"""Exercise metadata conflict recovery using public RAW copies and the bundled ExifTool."""
import hashlib
import json
import secrets
from contextlib import closing
import sqlite3
import subprocess
import tempfile
from argparse import ArgumentParser
from pathlib import Path

from PIL import Image

from catalog_fixture import create_catalog
from benchmark import free_port, http_call, stop_engine, wait_healthy, wait_job, working_set


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def verify(resources, root, adobe=None):
    port, token = free_port(), secrets.token_urlsafe(32)
    samples = root / "photos"
    originals = {p: digest(p) for p in working_set(3, samples)}
    side = next(iter(originals)).with_suffix(".xmp")
    env = dict(AOS_DATA_DIR=str(root / "data"), AOS_ENGINE_PORT=str(port), AOS_ENGINE_TOKEN=token,
               HOME=str(root), OMP_NUM_THREADS="1", PATH=f"{resources}/exiftool:/usr/bin:/bin")

    def exif(*args):
        return subprocess.check_output(["exiftool", *args], text=True, encoding="utf-8", env=env)

    def request(path, body=None):
        code, data = http_call(port, "GET" if body is None else "POST", path, token, body)
        if code != 200:
            raise RuntimeError(f"{path}: {code} {data}")
        return data

    def metadata(preview=None):
        body = dict(frame_ids=ids, beside=True, action="preview",
                    metadata=dict(caption="Café & Niños", title="New", keywords="Group, Family"))
        if preview:
            body.update(action="apply", tokens={i["id"]: i["token"] for i in preview["items"]})
        return request(base + "/write-iptc", body)

    exif("-o", side, next(iter(originals)))
    exif("-overwrite_original", "-XMP:Rating=4", "-XMP-crs:Exposure2012=0.73", "-XMP:Title=Prior", side)
    if exif("-s3", "-XMP-xmp:Rating", side).strip() != "4":
        raise RuntimeError("Initial rating was not set")
    with (root / "log").open("w") as log:
        process = subprocess.Popen([resources / "engine/aos-engine"], cwd=root, env=env,
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        wait_healthy(port, process, 90)
        job = request("/shoots", dict(name="Metadata QA", path=str(samples), workflow="edit"))
        sid = wait_job(port, token, job["job_id"], 600)["result"]["shoot_id"]
        base = "/shoots/" + sid
        ids = [i["id"] for i in request(base + "/frames")["frames"]]
        before = digest(side)
        preview = metadata()
        if len(preview["items"]) != 3 or list(samples.glob("*.xmp")) != [side] or digest(side) != before:
            raise RuntimeError(f"Invalid preview: {preview}")
        if adobe:
            side.write_bytes(subprocess.check_output([adobe, side]))
        else:
            exif("-overwrite_original", "-XMP:Rating=5", side)
        foreign = digest(side)
        result = metadata(preview)
        if len(result["failures"]) != 1 or len(result["items"]) != 2 or digest(side) != foreign:
            raise RuntimeError(f"Failed to isolate the external edit: {result}")
        retry = metadata(metadata())
        if retry["failures"] or len(retry["items"]) != 3 or sum(i["changed"] for i in retry["items"]) != 1:
            raise RuntimeError(f"Unexpected retry: {retry}")
        for photo, original in originals.items():
            path = photo.with_suffix(".xmp")
            row, = json.loads(exif("-j", "-Title", "-Rating", "-Exposure2012", "-Subject", "-Description", path))
            del row["SourceFile"]
            expected = dict(Description="Café & Niños", Subject=["Group", "Family"], Title="New")
            if path == side:
                expected.update(Title="Prior", Rating=5, Exposure2012=0.73)
            if row != expected or digest(photo) != original:
                raise RuntimeError(f"Unexpected metadata or changed original: {row}")
        print("Verified three RAW hashes, an external rating change and two unchanged files on retry.")

        if adobe:
            # Agree on every global value. Only the SDK packet contains a local edit.
            cat = root / "Recovered.lrcat"
            settings = ("s={Exposure2012=.73,CropTop=0,CropBottom=1,CropLeft=.125,CropRight=1,"
                        "ParametricShadows=-13,ParametricDarks=6,ParametricLights=8,ParametricHighlights=-16,"
                        "ParametricShadowSplit=22,ParametricMidtoneSplit=52,ParametricHighlightSplit=81,"
                        'CameraProfile="Camera Portrait",CameraProfileDigest="1234567890abcdef1234567890abcdef",'
                        "CropAngle=-2,HueAdjustmentBlue=-15,ToneCurvePV2012Blue={0,0,128,134,255,255}}")
            create_catalog(cat, next(iter(originals)), 5, 0, settings)
            before = digest(cat), digest(side)
            plan = request(base + "/write-plan", {})
            item, = [i for i in plan["items"] if Path(i["beside"]) == side]
            fid = item["id"]
            check = request(base + "/check-catalog", {"path": str(cat), "revisions": {fid: item["revision"]}})
            if check["issues"] != {fid: ["Local edits need review"]} or before != (digest(cat), digest(side)):
                raise RuntimeError(f"Recovered Adobe mask check failed: {check}")
            print("Verified the recovered Adobe mask alone blocks a global catalog match.")
            # Keep the original packet for both independent readers below.
            masked = side.read_bytes()
            side.write_bytes(subprocess.check_output([adobe, "--without-mask", side]))
            plan = request(base + "/write-plan", {})
            item, = [i for i in plan["items"] if i["id"] == fid]
            selection = {"path": str(cat), "revisions": {fid: item["revision"]}}
            for old, new, reason in [
                ("Camera Portrait", "Camera Neutral", "Camera profile"),
                ("12345678", "87654321", "Camera profile digest"),
                ("Shadows=-13", "Shadows=-10", "Curve shadows"),
                ("MidtoneSplit=52", "MidtoneSplit=51", "Midtone split"),
                ("", "", None),
            ]:
                with closing(sqlite3.connect(cat)) as db:
                    db.execute("UPDATE Adobe_imageDevelopSettings SET text=?", (settings.replace(old, new),))
                    db.commit()
                before = digest(cat), digest(side)
                report = request(base + "/check-catalog", selection)
                if report["issues"] != {fid: [reason] if reason else []}:
                    raise RuntimeError(f"Missed isolated catalog issue: {report}")
                body = dict(frame_ids=[fid], beside=True, revisions=selection["revisions"],
                            catalog_check=dict(path=str(cat), revision=report["revision"]))
                status, result = http_call(port, "POST", base + "/write-xmp", token, body)
                if reason:
                    if status != 409 or before != (digest(cat), digest(side)):
                        raise RuntimeError(f"Unsafe write on {reason}: {status}")
                elif (status != 200 or result["files"] != [str(side)] or result["failures"]
                      or digest(cat) != before[0] or digest(side) == before[1]):
                    raise RuntimeError(f"Matching write failed: {status} {result}")
            checked, = json.loads(exif("-j", "-CameraProfile", "-CameraProfileDigest",
                                        "-ParametricMidtoneSplit", side))
            if (checked.get("CameraProfile") != "Camera Portrait" or checked.get("ParametricMidtoneSplit") != 52
                    or str(checked.get("CameraProfileDigest")).lower() != "1234567890abcdef1234567890abcdef"
                    or any(digest(photo) != original for photo, original in originals.items())):
                raise RuntimeError(f"Guarded write lost camera metadata: {checked}")
            print("Verified four isolated write refusals and one matching profile write with ExifTool.")
            side.write_bytes(masked)
        # Publish only explicit information from a RAW with an existing working sidecar.
        raw_before = digest(side)
        frame, = [row for row in request(base + "/frames")["frames"]
                  if Path(row["filename"]).stem == side.stem]
        fields = dict(title="Garden study", caption="Café & garden", creator="Studio Y",
                      rights="© Studio Y", city="Lyon", keywords="Garden, Portrait")
        job = request(base + "/export/delivery", dict(frame_ids=[frame["id"]], preset_ids=["web", "archive"],
                      include_source_metadata=False, iptc=fields, resize={"mode": "long_edge", "long_edge": 1200}))
        delivery = wait_job(port, token, job["job_id"], 300)["result"]
        images = [Path(name) for name in delivery["files"]]
        if delivery.get("skipped") or len(images) != 2 or {f.suffix for f in images} != {".jpg", ".tif"}:
            raise RuntimeError("Expected one credited JPEG and one credited TIFF")
        for image in images:
            info, = json.loads(exif("-j", "-EXIF:Make", "-EXIF:Artist", "-EXIF:DateTimeOriginal",
                                    "-EXIF:Copyright", "-EXIF:ImageDescription", "-GPS:all", "-XMP:Rating",
                                    "-XMP:Label", "-XMP:Creator", "-XMP:Subject", image))
            del info["SourceFile"]
            if info != {"Creator": "Studio Y", "Subject": ["Garden", "Portrait"]}:
                raise RuntimeError(f"Unexpected published metadata in {image.name}: {info}")
            if adobe:
                packet = root / "delivery.xmp"
                with Image.open(image) as decoded:
                    packet.write_bytes(decoded.tag_v2[700] if decoded.format == "TIFF" else decoded.info["xmp"])
                subprocess.run([adobe, "--delivery", packet], check=True)
        subprocess.run(["xcrun", "swift", Path(__file__).with_name("verify-mac-metadata.swift"),
                        "--delivery", *images], check=True)
        if digest(side) != raw_before or any(digest(photo) != original for photo, original in originals.items()):
            raise RuntimeError("Delivery changed a source file or working sidecar")
        if adobe:
            print("Adobe XMPCore verified all six embedded fields in JPEG and TIFF without private review data.")
        raw_sidecar = side
        localized = root / "multilingual"
        localized.mkdir()
        photo = localized / "Wedding.jpg"
        Image.new("RGB", (640, 480), "gray").save(photo)
        exif("-overwrite_original", "-XMP-dc:Title-fr=Les mariés", "-XMP-dc:Description-es-MX=Familia",
             "-XMP-dc:Rights-de=Urheber", photo)
        baseline = digest(photo)
        job = request("/shoots", dict(name="Languages", path=str(localized)))
        sid = wait_job(port, token, job["job_id"], 120)["result"]["shoot_id"]
        base = "/shoots/" + sid
        frame, = request(base + "/frames")["frames"]
        fid = frame["id"]
        body = dict(frame_ids=[fid], beside=True, action="preview",
                    metadata=dict(caption="Replace", title="Replace", rights="Replace", city="Lyon"))
        item, = request(base + "/write-iptc", body)["items"]
        if set(item["kept"]) != {"title", "caption", "rights"} or item["fields"] != 1:
            raise RuntimeError("The packaged reader missed embedded language alternatives")
        body.update(action="apply", tokens={fid:item["token"]})
        result = request(base + "/write-iptc", body)
        side = photo.with_suffix(".xmp")
        row, = json.loads(exif("-j", "-XMP-photoshop:City", "-XMP-dc:Title*", "-XMP-dc:Description*",
                               "-XMP-dc:Rights*", side))
        del row["SourceFile"]
        if result["failures"] or row != {"City":"Lyon"} or digest(photo) != baseline:
            raise RuntimeError("Unexpected descriptive fields or changed original")
        subprocess.run(["xcrun", "swift", Path(__file__).with_name("verify-mac-metadata.swift"),
                        photo, side, raw_sidecar, *(["--adobe"] if adobe else [])], check=True)
        if adobe:
            embedded = root / "embedded.xmp"
            with Image.open(photo) as jpeg:
                embedded.write_bytes(jpeg.info["xmp"])
            subprocess.run([adobe, embedded, side, raw_sidecar], check=True)
            print("Adobe XMPCore verified translated fields, city, title, caption, keywords, exposure, rating, crop, blue hue, point and parametric curves, camera profile, digest and nested local exposure.")
        print("Verified three embedded translations and one new city without changing the JPEG.")
    finally:
        if process.poll() is None:
            stop_engine(process)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("resources", type=Path, help="Mac app Contents/Resources folder")
    parser.add_argument("--adobe", type=Path, help="Local test binary built by build-xmp-check.sh")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aos-iptc-") as tmp:
        verify(args.resources.resolve(), Path(tmp), args.adobe.resolve() if args.adobe else None)
