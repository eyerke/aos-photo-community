"""Exercise a real previous-to-current engine migration using only disposable public RAW copies."""
import argparse
import hashlib
import shutil
import tempfile
from pathlib import Path

from benchmark import SAMPLE_SHOOT
from mac_camera_check import engine


def hashes(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in folder.iterdir() if p.is_file()}


def snapshot(request, sid, *, legacy=False):
    rows = request(f"/shoots/{sid}/frames")["frames"]
    result = {}
    for row in rows:
        frame = request("/frames/" + row["id"])
        pred = frame["prediction"]
        result[row["id"]] = dict(filename=frame["filename"], pick=frame["pick"], rating=frame["rating"],
                                 label=frame["label"], locked=frame["locked_manual"],
                                 version=pred["model_version"], crop=pred["crop_json"],
                                 sliders=pred["sliders"], intensity=pred.get("intensity", 1.0) if legacy else pred["intensity"])
    return result


def verify(previous, current, root):
    samples = root / "Public"
    shutil.copytree(SAMPLE_SHOOT, samples)
    before = hashes(samples)
    with engine(previous, root) as request:
        job = request("/shoots", {"path": str(samples), "workflow": "edit"})
        # Early desktop builds only set the ID in the completed import result.
        legacy = not job.get("shoot_id")
        sid = job["result"]["shoot_id"] if legacy else job["shoot_id"]
        assert sid, "The previous app did not return a shoot ID"
        frames = request(f"/shoots/{sid}/frames")["frames"]
        assert len(frames) == 3
        if legacy:
            request(f"/shoots/{sid}/edit", {})
        fid = frames[0]["id"]
        # Use the flag API shared by the first public release and current builds.
        for change in ({"pick": 1}, {"label": "Blue"}, {"rating": 4}):
            request(f"/frames/{fid}/flag", change)
        request(f"/shoots/{sid}/overrides", {"frame_id": fid, "slider": "Exposure2012", "value": .37})
        expected = snapshot(request, sid, legacy=legacy)
        assert expected[fid]["pick"] == 1 and expected[fid]["rating"] == 4 and expected[fid]["label"] == "Blue"
        assert any(s["name"] == "Exposure2012" and s["value"] == .37 for s in expected[fid]["sliders"])
    with engine(current, root) as request:
        assert snapshot(request, sid) == expected
        compact = request(f"/shoots/{sid}/frames")["frames"]
        full = request(f"/shoots/{sid}/frames?include_embeddings=true")["frames"]
        assert compact == [{k: v for k, v in f.items() if k != "embedding_json"} for f in full]
        assert all(f["has_edit"] for f in compact)
        pred = request("/frames/" + fid)["prediction"]
        saved = request(f"/frames/{fid}/favorite", {"favorite": True, "prediction_id": pred["prediction_id"],
                        "values": {s["name"]: s["value"] for s in pred["sliders"]}})
        assert saved["count"] == 1
    with engine(current, root) as request:
        assert snapshot(request, sid) == expected
        assert request("/personal-style/favorites")["items"][0]["token"] == saved["token"]
        assert request("/frames/" + fid)["favorite_token"] == saved["token"]
        assert request(f"/frames/{fid}/favorite", {"favorite": False, "token": saved["token"]})["count"] == 0
        assert snapshot(request, sid) == expected
    assert hashes(samples) == before
    print("Three edited RAWs survived upgrade and restart. Decisions, slider edits, favorite and hashes verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aos-upgrade-") as folder:
        verify(args.previous, args.current, Path(folder))
