"""Interrupt an actual Studio export and verify explicit recovery using disposable RAW copies."""

import hashlib
import secrets
import sys
import tempfile
import time
from pathlib import Path

from benchmark import (
    free_port,
    http_call,
    sample_raws,
    start_engine,
    stop_engine,
    wait_healthy,
    wait_job,
    working_set,
)
from PIL import Image


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def check(root):
    data = root / "catalog"
    data.mkdir()
    photos = root / "photos"
    inputs = {path: digest(path) for path in working_set(len(sample_raws()), photos)}
    assert len(inputs) > 1

    def call(path, body=None, expected=200):
        code, value = http_call(
            port, "GET" if body is None else "POST", path, token, body
        )
        assert code == expected, (code, str(value)[:160])
        return value

    def run(path, body):
        return wait_job(port, token, call(path, body)["job_id"], 180)["result"]

    for phase in ("start", "resume"):
        token = secrets.token_urlsafe(32)
        port = free_port()
        proc = start_engine(Path(sys.executable), data, port, token)
        try:
            wait_healthy(port, proc, 90)
            if phase == "start":
                sid = run("/shoots", {"path": str(photos), "name": "Recovery"})[
                    "shoot_id"
                ]
                run("/predict_sliders", {"shoot_id": sid})
                last = call(f"/studio/{sid}/summary")["frames"][-1]["id"]
                call(f"/frames/{last}/flag", {"rating": 4})
                draft = call(f"/studio/{sid}/delivery", {"scope": "shoot"})
                frames = draft["frames"]
                assert len(frames) == len(inputs)
                folder = Path(draft["destination"])
                assert folder.resolve().is_relative_to(data.resolve())
                route = f"/shoots/{sid}/export"
                payload = {
                    "frame_ids": [f["id"] for f in frames],
                    "studio_delivery": draft["review"],
                    "preset_ids": ["web"],
                    "template": "Gallery-{seq:03d}",
                }
                job = call(route + "/delivery", payload)["job_id"]
                first = folder / "Gallery-001.jpg"
                deadline = time.monotonic() + 90
                while not first.exists():
                    assert time.monotonic() < deadline and proc.poll() is None
                    time.sleep(0.01)
                proc.kill()
                proc.wait(timeout=10)
                initial = digest(first)
                print("Killed isolated worker after first JPEG", flush=True)
            else:
                saved = call(route + "/unfinished")
                print(
                    "Recovered",
                    saved.get("saved"),
                    "published,",
                    saved.get("remaining"),
                    "pending",
                    flush=True,
                )
                assert (
                    saved["job_id"] == job
                    and saved["interrupted"]
                    and saved["saved"] == 1
                )
                assert saved["remaining"] == len(inputs) - 1
                resume = {"resume_job": job}
                frame = next(f for f in frames if f["id"] == last)
                rating = frame["rating"]
                assert rating is not None
                flag = "/frames/" + frame["id"] + "/flag"
                call(flag, {"rating": (rating + 1) % 6})
                call(route + "/delivery", resume, 409)
                assert call(route + "/unfinished") == saved
                call(flag, {"rating": rating})
                result = run(route + "/delivery", resume)
                assert result["origins"] == payload["frame_ids"]
                assert not result["skipped"] and not result.get("remaining")
                assert not call(route + "/unfinished")
                assert initial == digest(first)
                assert sorted(p.name for p in folder.iterdir()) == [
                    f"Gallery-{n + 1:03d}.jpg" for n in range(len(inputs))
                ]
                for name in result["files"]:
                    with Image.open(name) as image:
                        image.verify()
                assert {path: digest(path) for path in photos.iterdir()} == inputs
                print(
                    "Stale resume blocked, restored selection resumed, complete numbered gallery, intact RAWs"
                )
        finally:
            if proc.poll() is None:
                stop_engine(proc)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so the checks execute.")
    with tempfile.TemporaryDirectory(prefix="studio-delivery-") as tmp:
        check(Path(tmp))
