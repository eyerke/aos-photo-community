"""Compare unprepared detail renders and exact decoded pixels in two trusted Mac builds."""

import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
from statistics import median
import tempfile
import time

from benchmark import SAMPLE_SHOOT, free_port

host = runpy.run_path(str(Path(__file__).with_name("verify-mac-host.py")))


def sample(app, home):
    source = home / "samples"
    shutil.copytree(SAMPLE_SHOOT, source)
    originals = {p: hashlib.sha256(p.read_bytes()).digest() for p in source.glob("*.ARW")}
    assert len(originals) == 3
    times, photos = {}, {}
    port = free_port()
    for phase in ("import", "reopen"):
        # A second launch loses in-memory orientation data. Changing exposure
        # also invalidates the first render without deleting any cache files.
        with host["launch"](app, home, port) as api:
            if phase == "import":
                job = api("shoots", {"path": str(source), "workflow": "edit"})
                sid = host["wait"](api, job)["shoot_id"]
            frames = api(f"shoots/{sid}/frames")["frames"]
            assert sorted(row["filename"] for row in frames) == sorted(p.name for p in originals)
            times[phase], photos[phase] = [], {}
            for row in sorted(frames, key=lambda r: r["filename"]):
                fid, name = row["id"], row["filename"]
                if phase == "reopen":
                    api(f"shoots/{sid}/overrides", {"frame_id": fid, "slider": "Exposure2012", "value": .37})
                assert api(f"frames/{fid}/detail", head=True) == 204, "Expected an uncached edit"
                start = time.perf_counter()
                result = api(f"shoots/{sid}/frames/{fid}/prepare-detail", {})
                times[phase].append(round(1000 * (time.perf_counter() - start), 1))
                assert result["state"] == "built" and result["bytes"] > 0
                assert api(f"frames/{fid}/detail", head=True) == 200
                size, digest = api(f"frames/{fid}/preview?tier=full", pixels=True)
                photos[phase][name] = (size, digest)
                if phase == "reopen":
                    assert photos["import"][name] != photos[phase][name], f"Stale preview for {name}"
    assert all(hashlib.sha256(p.read_bytes()).digest() == digest for p, digest in originals.items())
    return times, photos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--pairs", type=int, default=3)
    args = parser.parse_args()
    if args.pairs < 1:
        parser.error("At least one pair is required")
    apps = [("previous", args.previous.resolve(strict=True)), ("current", args.current.resolve(strict=True))]
    reference = None
    measures = {label: {"import": [], "reopen": []} for label, _ in apps}
    for pair in range(args.pairs):
        for label, app in apps:
            with tempfile.TemporaryDirectory(prefix="studio-review-") as folder:
                times, photos = sample(app, Path(folder).resolve())
            if reference is None:
                reference = photos
            for phase, images in photos.items():
                for name, pixels in images.items():
                    assert pixels == reference[phase][name], f"Pixels changed in {label} {phase} for {name}"
                measures[label][phase].extend(times[phase])
            print(json.dumps({"pair": pair + 1, "app": label, "milliseconds": times}), flush=True)
        apps.reverse()
    for label, phases in measures.items():
        print(label, {phase: {"median_ms": median(ms), "range_ms": [min(ms), max(ms)]}
                      for phase, ms in phases.items()})


if __name__ == "__main__":
    main()
