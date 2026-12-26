"""Verify the packaged Mac cutout on a supplied public portrait in a disposable library."""
import argparse
import hashlib
import shutil
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from mac_camera_check import engine


def verify(app, portrait):
    digest = hashlib.sha256(portrait.read_bytes()).digest()
    with tempfile.TemporaryDirectory(prefix="aos-finish-") as directory:
        root = Path(directory)
        source = root / "sample"
        source.mkdir()
        photo = source / "portrait.jpg"
        shutil.copyfile(portrait, photo)
        with engine(app, root) as request:
            shoot = request("/shoots", dict(path=str(source), workflow="edit"))["shoot_id"]
            frame, = request(f"/shoots/{shoot}/frames?review=true")["frames"]
            route = "/frames/" + frame["id"] + "/finish"
            base = request(route, {})
            strokes = [
                dict(mode="erase", radius=.01, points=[[.01,.02],[.02,.02]]),
                dict(mode="restore", radius=.02, points=[[.04,.04]]),
                dict(mode="hide", radius=.02, points=[[.96,.96]]),
            ]
            settings = dict(strokes=strokes, revision=base["revision"], double=True, cutout=True)
            preview = request(route, settings)
            assert preview["preview"] and base["vision"]
            saved = []
            for _ in range(2):
                result = request(route, dict(settings, save=True))
                path = Path(result["folder"]) / result["filename"]
                assert path.parent == root / "library/exports/Finished"
                assert path not in saved
                saved.append(path)
            for path in saved:
                with Image.open(path) as image:
                    assert image.mode == "RGBA"
                    assert image.size == (base["width"] * 2, base["height"] * 2)
                    assert image.info["icc_profile"] and not image.getexif()
                    rgba = np.asarray(image)
                    alpha = rgba[:, :, 3]
                    assert np.any((alpha > 0) & (alpha < 255))
                    assert alpha.min() == 0 and alpha.max() == 255
                    assert not np.any(rgba[alpha == 0, :3])
                    assert alpha[round(.04 * image.height), round(.04 * image.width)] == 255
                    assert alpha[round(.96 * image.height), round(.96 * image.width)] == 0
            assert hashlib.sha256(photo.read_bytes()).digest() == digest
            print("Verified Vision, ordered edge corrections, two distinct 2× PNGs and intact input.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("public_portrait", type=Path, help="Public JPEG with a distinct subject, up to 26 MP")
    args = parser.parse_args()
    verify(args.app, args.public_portrait)
