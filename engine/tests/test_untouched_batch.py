"""Assistant and workflow batches must not clobber edits made during rendering."""

import sqlite3
from pathlib import Path

import pytest
from PIL import Image

from aos_engine.service import Engine


@pytest.fixture
def batch(data_root):
    engine = Engine(data_root)
    source = data_root / "photos"
    source.mkdir()
    for i in range(3):
        Image.new("RGB", (320, 240), (97, 120, 160 + i)).save(source / f"{i}.jpg")
    job = engine.create_job("import")["id"]
    result = engine.import_folder(str(source), "Test", job)
    engine.finish_job(job, result)
    sid = result["shoot_id"]
    ids = [f["id"] for f in engine.list_frames(sid)]
    assert len(ids) == 3
    return engine, sid, ids, engine.create_job("edit", sid)["id"]


def run(batch):
    e, sid, ids, job = batch
    return e.edit(sid, "ey", None, job, frame_ids=ids[:2], unedited_only=True)


@pytest.mark.parametrize(
    "event", ["race", "disk", "cancel", "decode", "scope", "inbound", "sql"]
)
def test_failure_at_last_frame_leaves_no_partial_batch(batch, monkeypatch, event):
    e, sid, ids, job = batch
    original = e._save_review
    linear = e._linear
    winner = {}

    def intervene(frame, image, path):
        if frame["id"] == ids[1]:
            if event == "race":
                other = Engine(e.root)
                other_job = other.create_job("edit", sid)["id"]
                result = other.edit(sid, "natural", None, other_job, frame_ids=[ids[1]])
                other.finish_job(other_job, result)
                winner.update(other.prediction(ids[1]))
                winner["bytes"] = Path(winner["after_path"]).read_bytes()
            if event == "scope":
                e.db.execute("UPDATE frames SET pick=-1 WHERE id=?", (ids[0],))
            if event == "inbound":
                e.db.execute(
                    "UPDATE frames SET inbound_json='{}' WHERE id=?", (ids[0],)
                )
            if event == "sql":
                e.db.execute("""CREATE TRIGGER abort_second BEFORE INSERT ON predictions
                    WHEN (SELECT COUNT(*) FROM predictions)=1
                    BEGIN SELECT RAISE(ABORT, 'second insert'); END""")
            if event == "disk":
                raise OSError(28, "No space left on device")
            if event == "cancel":
                e.cancel_job(job)
        original(frame, image, path)

    monkeypatch.setattr(e, "_save_review", intervene)
    if event == "decode":
        monkeypatch.setattr(
            e, "_linear", lambda f: None if f["id"] == ids[1] else linear(f)
        )
    if event == "cancel":
        assert run(batch)["cancelled"]
    elif event == "sql":
        with pytest.raises(sqlite3.IntegrityError, match="second insert"):
            run(batch)
    else:
        with pytest.raises(OSError if event == "disk" else RuntimeError):
            run(batch)
    assert e.prediction(ids[0]) is None
    assert e.prediction(ids[2]) is None
    files = set((e.root / "renders" / sid).rglob("*.jpg"))
    if event == "race":
        expected = winner.pop("bytes")
        assert e.prediction(ids[1]) == winner
        assert Path(winner["after_path"]).read_bytes() == expected
        assert files == {Path(winner[k]) for k in ("before_path", "after_path")}
    else:
        assert e.prediction(ids[1]) is None
        assert not files


def test_batch_survives_restart_and_stages_only_requested_photos(batch):
    e, sid, ids, job = batch
    result = run(batch)
    assert result["frames"] == 2
    e.finish_job(job, result)
    restarted = Engine(e.root)
    for fid in ids[:2]:
        pred = restarted.review_prediction(fid)
        for key in ("before_path", "after_path"):
            with Image.open(pred[key]) as img:
                img.verify()
    assert restarted.prediction(ids[2]) is None
    assert len(restarted.write_xmp(sid, beside=False)["files"]) == 2
    assert not list((e.root / "photos").glob("*.xmp"))


def test_approved_studio_action_rechecks_scope_and_requires_fresh_approval(
    batch, monkeypatch
):
    from aos_photo.studio_actions import Actions

    e, sid, ids, job = batch
    e.db.execute("UPDATE frames SET pick=1, misfire=0 WHERE shoot_id=?", (sid,))
    e.db.execute("UPDATE frames SET pick=-1 WHERE id=?", (ids[2],))
    actions = Actions(e, lambda kind, shoot, work: work(job))
    request = {"kind": "starter", "scope": "shortlist"}
    preview = actions.request(sid, dict(request, action="preview"))
    assert set(preview["ids"]) == set(ids[:2])
    command = dict(request, action="run", confirm=True, token=preview["token"])
    original = e._save_review

    def change_selection(*args):
        original(*args)
        e.db.execute("UPDATE frames SET pick=-1 WHERE id=?", (ids[1],))

    with monkeypatch.context() as patch:
        patch.setattr(e, "_save_review", change_selection)
        with pytest.raises(RuntimeError, match="changed"):
            actions.request(sid, command)
    assert all(e.prediction(fid) is None for fid in ids)
    with pytest.raises(ValueError, match="approval"):
        actions.request(sid, command)
    fresh = actions.request(sid, dict(request, action="preview"))
    assert fresh["ids"] == [ids[0]]
    assert actions.request(sid, dict(command, token=fresh["token"]))["frames"] == 1
    assert e.prediction(ids[0]) and all(e.prediction(fid) is None for fid in ids[1:])


def test_startup_leaves_live_batch_then_recovers_only_its_private_previews(batch):
    import os

    from aos_engine.untouched import UntouchedBatch

    e, sid, ids, job = batch
    pending = UntouchedBatch()
    pending.begin(e, sid, job)
    folder = pending.folder
    preview = folder / f"{ids[0]}-before.jpg"
    preview.write_bytes(b"render")
    scratch = folder / ".aos-abcdefgh.tmp"
    scratch.write_bytes(b"partial")
    keep = folder / "mine.jpg"
    keep.write_bytes(b"not a preview")
    link = folder / f"{ids[1]}-after.jpg"
    link.symlink_to(keep)
    try:
        assert Engine(e.root).get_job(job)["status"] == "running"
        assert preview.is_file()
    finally:
        os.close(pending.fd)
    assert Engine(e.root).get_job(job)["step"] == "interrupted"
    assert not preview.exists() and not scratch.exists()
    assert link.is_symlink() and keep.read_bytes() == b"not a preview"
    assert not e.db.query("SELECT * FROM pending_starter_batches")


def test_replaced_batch_folder_never_cleaned(batch):
    import os

    from aos_engine.untouched import UntouchedBatch

    e, sid, ids, job = batch
    pending = UntouchedBatch()
    pending.begin(e, sid, job)
    folder = pending.folder
    folder.rename(folder.with_name("old"))
    folder.mkdir()
    unrelated = folder / f"{ids[0]}-after.jpg"
    unrelated.write_bytes(b"not ours")
    os.close(pending.fd)
    Engine(e.root)
    assert unrelated.read_bytes() == b"not ours"


def test_workflow_still_has_work_to_do_after_starter(batch):
    e, sid, ids, _ = batch
    job = e.create_job("workflow")["id"]
    result = run((e, sid, ids, job))
    assert result["frames"] == 2
    assert e.get_job(job)["status"] == "running"
    assert e.get_shoot(sid)["status"] == "edited"
    assert not e.db.query("SELECT * FROM pending_starter_batches")


def test_preview_maintenance_failure_keeps_completed_job(batch, monkeypatch):
    e, _sid, ids, job = batch

    def fail(*args):
        raise OSError("Cache unavailable")

    monkeypatch.setattr(e, "_invalidate_preview_cache", fail)
    result = run(batch)
    assert result["maintenance_pending"]
    assert e.get_job(job)["status"] == "done"
    assert e.cancel_job(job)["status"] == "done"
    assert e.get_job(job)["result"]["frames"] == 2
    assert all(Path(e.screen_preview(i)).is_file() for i in ids[:2])


def test_receipt_never_claims_failed_or_unrelated_writes(batch):
    import json

    from fastapi import HTTPException

    from aos_photo.agent_receipts import snapshots, status
    from aos_photo.studio_actions import Actions

    e, sid, ids, job = batch
    ticket = "a" * 24
    e.db.execute(
        """INSERT INTO studio_batch_receipts(shoot,batch,operation,state,stamps)
           VALUES (?,?,'propose_batch_first','opened',?)""",
        (sid, ticket, json.dumps(snapshots(e, sid, ids[:2]))),
    )
    actions = Actions(e, lambda kind, shoot, work: work(job))
    request = {
        "action": "preview",
        "scope": "group",
        "kind": "starter",
        "group": ids[:2],
        "starterReceipt": ticket,
    }
    with pytest.raises(HTTPException, match="changed"):
        actions.request(sid, {**request, "group": ids})
    with pytest.raises(HTTPException, match="changed"):
        actions.request(sid, {**request, "starterReceipt": "b" * 24})
    preview = actions.request(sid, request)
    e.db.execute("""CREATE TRIGGER fail_after_receipt BEFORE INSERT ON predictions
        WHEN (SELECT saved_count FROM studio_batch_receipts) IS NOT NULL
        BEGIN SELECT RAISE(ABORT, 'rollback receipt'); END""")
    with pytest.raises(sqlite3.IntegrityError, match="rollback receipt"):
        actions.request(
            sid,
            {**request, "action": "run", "confirm": True, "token": preview["token"]},
        )
    assert not any(e.prediction(fid) for fid in ids)
    assert status(e, {"shoot": sid}, ticket)["completion"] == "unverified"
    assert run(batch)["frames"] == 2
    receipt = status(e, {"shoot": sid}, ticket)
    assert receipt["completion"] == "unverified" and receipt["changed"] == 2


def test_upgrading_older_receipts_keeps_them_unverified(data_root):
    from aos_photo.agent_receipts import status

    with sqlite3.connect(data_root / "app.db") as conn:
        conn.execute("""CREATE TABLE studio_batch_receipts (
            shoot TEXT NOT NULL, batch TEXT NOT NULL, operation TEXT NOT NULL,
            state TEXT NOT NULL, stamps TEXT NOT NULL, sample TEXT, PRIMARY KEY(shoot,batch))""")
        conn.execute("""INSERT INTO studio_batch_receipts VALUES
            ('example', 'legacy', 'propose_batch_first', 'opened', '{"photo":"prior"}', NULL)""")
    for _ in range(2):
        e = Engine(data_root)
        row = status(e, {"shoot": "example"}, "legacy")
        assert row["state"] == "opened" and row["count"] == 1
        assert row["completion"] == "unverified" and "saved" not in row
