"""Train a private, opt-in roll model from separate shoot directories.

Run from engine with python -m scripts.train_portrait_roll --output NEW_DIR SHOOT ...
Each directory is one training group. Keep entire evaluation sessions separate.
The output is a candidate only. This command never updates an active profile.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from aos_engine import raw_decode
from aos_engine.portrait_roll_model import NAME, describe, fit
from aos_engine.xmp import parse_xmp_sliders


def pairs(folder):
    by_stem = {}
    for p in folder.iterdir():
        if p.name.startswith(".") or p.is_symlink() or not p.is_file():
            continue
        if p.suffix.lower() in {".arw", ".cr3", ".cr2", ".nef", ".raf", ".dng", ".xmp"}:
            by_stem.setdefault(p.stem.casefold(), []).append(p)
    for files in by_stem.values():
        if len(files) != 2:
            continue
        raw, xmp = sorted(files, key=lambda p: p.suffix.lower())
        if raw.suffix.lower() == ".xmp" or xmp.suffix.lower() != ".xmp":
            continue
        sliders = parse_xmp_sliders(xmp.read_text(encoding="utf-8-sig"))
        angle = sliders.get("CropAngle")
        try:
            angle = float(angle)
        except (TypeError, ValueError):
            continue
        if math.isfinite(angle) and abs(angle) <= 5:
            yield raw, float(angle)


class PairedGeometry:
    """Optional research adapter for ETH Zurich GeoCalib v1.0. No downloads."""

    def __init__(self, checkpoint):
        with checkpoint.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != "86d6aeacd8bbd974c59ce39f61854e00d36911c732ad89be471476fd708722ac":
            raise ValueError("Expected the GeoCalib v1.0 pinhole checkpoint")
        import torch
        from geocalib import GeoCalib
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.model = GeoCalib(str(checkpoint.resolve())).eval().to(self.device)

    def __call__(self, rgb):
        import torch
        pair = np.stack([rgb, rgb[:, ::-1]])
        with torch.inference_mode(), torch.random.fork_rng(devices=[], device_type=self.device):
            torch.manual_seed(168)
            batch = torch.from_numpy(pair).permute(0, 3, 1, 2).float().div_(255)
            out = self.model.calibrate(batch.to(self.device))
            values = (-out["gravity"].roll, out["roll_uncertainty"], out["gravity"].pitch)
            measured = torch.stack([v.ravel() for v in values], dim=1).cpu().numpy()
        measured[1, 0] *= -1
        return np.degrees(measured.ravel())


def train(folders, measure=None):
    features, angles, groups, geometry = [], [], [], []
    seen = set()
    with TemporaryDirectory() as tmp:
        for group, folder in enumerate(dict.fromkeys(p.resolve() for p in folders)):
            for raw, angle in sorted(pairs(folder)):
                path = Path(tmp) / "preview.jpg"
                path.unlink(missing_ok=True)
                if not raw_decode.extract_preview(raw, path):
                    continue
                digest = hashlib.sha256(path.read_bytes()).digest()
                if digest in seen:
                    continue
                tags = raw_decode.read_exif(raw)
                orientation = raw_decode._first_int(raw_decode._pick(tags, "Orientation")) or 1
                focal = raw_decode._numbers(raw_decode._pick(tags, "FocalLength"))
                raw_decode.finalize_preview(path, orientation, 1024)
                rgb = np.asarray(raw_decode.load_display_image(path).convert("RGB"))
                x = describe(rgb, focal[0] if focal else 0)
                if x is not None:
                    if measure is not None:
                        z = measure(rgb)
                        if not np.isfinite(z).all():
                            continue
                        geometry.append(z)
                    features.append(x)
                    angles.append(angle)
                    groups.append(group)
                    seen.add(digest)
    return fit(features, angles, groups, geometry or None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--geocalib", type=Path, help="Optional local pinhole.tar for research")
    parser.add_argument("shoots", nargs="+", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new folder for the candidate model")
    result = train(args.shoots, PairedGeometry(args.geocalib) if args.geocalib else None)
    args.output.mkdir(mode=0o700)
    with (args.output / NAME).open("x") as stream:
        json.dump(result, stream, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items() if k != "models"}))


if __name__ == "__main__":
    main()
