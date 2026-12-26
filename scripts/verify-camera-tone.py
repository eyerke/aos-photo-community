"""Check opt-in tone suggestions on two CC0 X-T3 RAWs, including actual exports."""
import argparse
import hashlib
import io
from pathlib import Path
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image
import rawpy

from mac_camera_check import engine, lab

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from aos_photo.xmp import read_curves
from aos_engine.raw_decode import orient_image

FILES = {
    "2783.RAF": "95b33021160b239ceb1a09d46a1b29cb60cb7dd47581feb126b337c219091754",
    "2784.RAF": "24abd27b4a200f3170ea1579672944b807d0eb35bf21422a3937bb644f27f2eb",
}


RESERVED = {
    "799.CR2": "360842779d08fe4805b4a2fe4979f06fdc6da982c85c3acb181f25bcf4c9f536",
    "980.CR2": "85bfec149261ffbae90797e45caae5e204e1e61ac62b92783925b5ee0f267d76",
    "1835.NEF": "31b7fe298a5c91694c6ca8b3284a0a016e572a02c3964b502d4732e8e9283da8",
    "3580.NEF": "b4cdb8ecf8a971ec023dd242251c6cbfb19966914e37c2311dc9813a7ab5e15f",
    "2043.ARW": "f1caa23068f7352abf883f249851e0011abc25fc7c24a5251f2e641f9da70761",
    "6928.ARW": "626e1f3235e28f2c642814e0aefad404ea767c06943934db87d2b0072ba8e8b9",
    "2348.RW2": "16282357ce0143ff7d36737f82074662db7aa0790ecd309196f406baf0f586a7",
    "6339.RW2": "3615c85207097180b231f0c89d018eb3f1a71988780612921eb0a05246bca706",
    "1865.RAF": "03d6e79ae79107c51d0e1c1c9e488a0ab20268cd9fe43f47d8ea3ea310df35c6",
    "2115.RAF": "9cea5b0d4dd3682f8850dc34e93f0045e0e28fa69f9715576d40c5a8a59e8ae9",
    "2421.RAF": "e994a1fd6e87e392432fe146a35b0b88584dc2bd50bee2c8c7e886ac2b59fcde",
    "7748.RAF": "c76ce546e15727abb4ba201471010c554403176963a1a6b8cc017462606429e5",
}


def run(app, samples, root, reserved=False):
    fixtures = RESERVED if reserved else FILES
    offered = 0
    regressions = []
    source = root / "samples"
    source.mkdir()
    for name, digest in fixtures.items():
        raw = source / name
        shutil.copyfile(samples / name, raw)
        if hashlib.sha256(raw.read_bytes()).hexdigest() != digest:
            raise RuntimeError(f"Unexpected fixture {name}")
    with engine(app, root) as request:
        sid = request("/shoots", {"path": str(source), "workflow": "edit"})["shoot_id"]
        frames = request(f"/shoots/{sid}/frames")["frames"]
        if sorted(f["filename"] for f in frames) != sorted(fixtures):
            raise RuntimeError("Wrong sample inventory")
        for frame in frames:
            fid, name = frame["id"], frame["filename"]
            route = f"/frames/{fid}/tone-curve"

            initial = request(route)["curves"]
            preview = request(f"/frames/{fid}/camera-tone", {})
            if request(route)["curves"] != initial:
                raise RuntimeError("Preview changed the saved curves")
            if not preview["suggestion"]:
                if not reserved:
                    raise RuntimeError(f"Expected a suggestion for {name}")
                print(name, "no suggestion", flush=True)
                continue
            offered += 1
            with rawpy.imread(str(source / name)) as photo:
                with Image.open(io.BytesIO(photo.extract_thumb().data)) as image:
                    target = lab(orient_image(image, frame.get("orientation") or 1))

            def deliver():
                result = request("/export", {"shoot_id": sid, "format": "jpeg", "frame_ids": [fid]})
                if result["skipped"] or len(result["files"]) != 1:
                    raise RuntimeError("Incomplete delivery")
                with Image.open(result["files"][0]) as image:
                    diff = np.linalg.norm(lab(image) - target, axis=2)
                    return float(np.median(diff)), hashlib.sha256(image.convert("RGB").tobytes()).digest()

            before, original = deliver()
            expected = {**initial, "ToneCurvePV2012": preview["suggestion"]["points"]}
            applied = request(route, {"curves": expected, "expected": initial, "revision": preview["revision"]},
                              method="PUT")
            if applied["curves"] != expected:
                raise RuntimeError("Saved points changed")
            after, _ = deliver()
            print(name, "JPEG median grid dE76", round(before, 3), "to", round(after, 3), flush=True)
            if after >= before:
                regressions.append(name)
            written = request("/write_xmp", {"shoot_id": sid, "beside": False})
            sidecar = next(Path(f) for f in written["files"] if Path(f).stem == Path(name).stem)
            if read_curves(sidecar) != expected:
                raise RuntimeError("Staged XMP lost the curve")
            request(route, {"curves": initial, "expected": expected}, method="PUT")
            if deliver()[1] != original:
                raise RuntimeError("Undo did not restore the original export")
            print(name, "XMP and pixel-exact undo verified", flush=True)


    for name, digest in fixtures.items():
        if hashlib.sha256((source / name).read_bytes()).hexdigest() != digest:
            raise RuntimeError("Source changed")
    print("Offered", offered, "of", len(fixtures), "regressions", regressions)
    if not offered or regressions:
        raise RuntimeError("No measurable improvement or delivery regression")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("samples", type=Path)
    parser.add_argument("--reserved", action="store_true", help="Use twelve additional cross-camera fixtures")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aos-tone-") as temp:
        run(args.app, args.samples, Path(temp), args.reserved)
