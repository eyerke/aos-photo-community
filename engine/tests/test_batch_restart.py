"""Crash real engine processes on either side of starter publication."""

import hashlib
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

import pytest

from aos_engine.service import Engine

CHILD = """
import os, signal, sys
from aos_engine.service import Engine
from aos_engine.untouched import UntouchedBatch

root, sid, job, point = sys.argv[1:]
e = Engine(root)
ids = [f['id'] for f in e.list_frames(sid)]

def crash():
    os.kill(os.getpid(), signal.SIGKILL)

if point == 'render':
    save = e._save_review
    def interrupt(*args):
        save(*args)
        crash()
    e._save_review = interrupt
elif point == 'commit':
    from contextlib import contextmanager
    transaction = e.db.transaction
    @contextmanager
    def interrupted():
        with transaction() as conn:
            yield conn
            if conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0] == len(ids):
                crash()
    e.db.transaction = interrupted
elif point == 'predict':
    e._edit_brain = lambda *a: crash()
else:
    publish = UntouchedBatch.publish
    def interrupt(*args, **kwargs):
        assert publish(*args, **kwargs)
        crash()
    UntouchedBatch.publish = interrupt

e.edit(sid, 'ey', None, job, frame_ids=ids, unedited_only=True)
"""


@pytest.mark.parametrize("point", ["render", "published", "predict", "commit"])
def test_restart_during_real_raw_edit(data_root, point):
    root = data_root / "catalog"
    e = Engine(root)
    photos = data_root / "photos"
    photos.mkdir()
    for name in ("a7iii-dsc0009.ARW", "a7rii-12bit-compressed.ARW"):
        shutil.copyfile(Path(os.environ["AOS_FIXTURE_DIR"]) / name, photos / name)

    def hashes():
        return {
            p.name: hashlib.sha256(p.read_bytes()).digest() for p in photos.iterdir()
        }

    originals = hashes()
    ingest = e.create_job("import")["id"]
    result = e.import_folder(str(photos), "Restart", ingest)
    e.finish_job(ingest, result)
    sid = result["shoot_id"]
    job = e.create_job("studio-starter", sid)["id"]
    run = subprocess.run(
        [sys.executable, "-c", CHILD, str(root), sid, job, point],
        cwd=Path(__file__).resolve().parents[1],
        timeout=120,
        check=False,
    )
    assert run.returncode == -signal.SIGKILL
    parent = root / "renders" / sid
    if point == "render":
        assert list(parent.rglob("*-after.jpg"))
    unrelated = parent / "batch-untracked"
    unrelated.mkdir(parents=True)
    keep = unrelated / "keep.jpg"
    keep.write_bytes(b"unrelated")
    for _ in range(2):
        restarted = Engine(root)
        status = restarted.get_job(job)
        ids = [f["id"] for f in restarted.list_frames(sid)]
        if point == "published":
            assert status["status"] == "done"
            assert status["result"]["frames"] == 2
            assert restarted.get_shoot(sid)["status"] == "edited"
            assert all(
                Path(restarted.review_prediction(i)["after_path"]).is_file()
                for i in ids
            )
        else:
            assert status["status"] == "error"
            assert status["step"] == "interrupted"
            assert not any(restarted.prediction(i) for i in ids)
            assert list(parent.iterdir()) == [unrelated]
        assert keep.read_bytes() == b"unrelated"
    if point != "published":
        retry = restarted.create_job("studio-starter", sid)["id"]
        assert (
            restarted.edit(sid, "ey", None, retry, frame_ids=ids, unedited_only=True)[
                "frames"
            ]
            == 2
        )
    assert len(restarted.write_xmp(sid, beside=False)["files"]) == 2
    assert hashes() == originals
