from hashlib import sha256
from pathlib import Path
import threading
import time

import pytest
from aos_photo import backup

AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture
def card(tmp_path):
    source, a, b = [tmp_path / p for p in ("Wedding", "A", "B")]
    for folder in (source, a, b, source / "Second"):
        folder.mkdir()
    for name in ("frame.ARW", "frame.jpg", "frame.XMP", "Second/frame.jpg", ".secret.jpg", "readme.txt"):
        (source / name).write_bytes(name.encode())
    return source, a, b


def run(card, cancel=None, progress=lambda *_: None):
    source, a, b = card
    args = backup.plan(str(source), [str(a), str(b)])
    return backup.execute(*args, cancel or threading.Event(), progress)


def test_backup_integrity_and_resume(card):
    source, a, b = card
    rows = run(card)
    assert len(rows) == 8 and all(row["copied"] for row in rows)
    for row in rows:
        data = (source / row["name"]).read_bytes()
        assert row["sha256"] == sha256(data).hexdigest()
        assert (a / source.name / row["name"]).read_bytes() == (b / source.name / row["name"]).read_bytes() == data
    assert not any(row["copied"] for row in run(card))
    assert not (a / source.name / ".secret.jpg").exists()
    assert not (b / source.name / "readme.txt").exists()
    (a / source.name / "frame.jpg").unlink()
    assert sum(r["copied"] for r in run(card)) == 1


def test_reject_conflict_beyond_first_megabyte(card):
    source, a, _ = card
    data = b"x" * (2**20 + 20)
    (source / "frame.ARW").write_bytes(data)
    run(card)
    other = a / source.name / "frame.ARW"
    other.write_bytes(data[:-1] + b"y")
    with pytest.raises(backup.BackupError, match="Different contents"):
        run(card)
    assert other.read_bytes()[-1:] == b"y"
    assert (source / "frame.ARW").read_bytes() == data


def test_pause_mid_file_and_recheck(card):
    cancel = threading.Event()
    def pause(n, name, i):
        if n == 2 and i == 1:
            cancel.set()
    with pytest.raises(backup.Paused):
        run(card, cancel, pause)
    assert not list(card[2].rglob("*.partial"))
    assert sum(row["copied"] for row in run(card)) == 6


def test_never_overwrite_a_racing_file(card, monkeypatch):
    original = backup._publish
    def race(temp, target):
        target.write_bytes(b"someone else")
        original(temp, target)
    monkeypatch.setattr(backup, "_publish", race)
    with pytest.raises(FileExistsError) as error:
        run(card)
    assert Path(error.value.filename).exists() or error.value.filename2
    assert (card[1] / "Wedding/frame.ARW").read_bytes() == b"someone else"
    assert not list(card[1].rglob("*.partial"))


def test_overlapping_linked_and_unavailable_destinations(card, tmp_path):
    source, a, b = card
    for invalid in (a, source, source/"Second", tmp_path):
        with pytest.raises(backup.BackupError):
            run((source, a, invalid))
    (b / "Wedding").symlink_to(a, target_is_directory=True)
    with pytest.raises(backup.BackupError):
        run(card)
    assert not list(a.iterdir())
    (b / "Wedding").unlink()
    (source / "link.jpg").symlink_to(source / "frame.jpg")
    with pytest.raises(backup.BackupError):
        run(card)


def test_space_is_aggregated_for_same_volume(card, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(backup.shutil, "disk_usage", lambda p: SimpleNamespace(free=50))
    with pytest.raises(backup.BackupError, match="free space"):
        run(card)
    assert not list(card[1].iterdir())


def test_final_check_fails_if_an_earlier_file_changes(card):
    def change(n, *_):
        if n == 4:
            (card[1] / "Wedding/frame.ARW").write_bytes(b"changed")
    with pytest.raises(backup.BackupError, match="Destination changed"):
        run(card, progress=change)


def test_backup_routes_and_stale_plan(client, card):
    source, a, b = card
    payload = {"source": str(source), "destinations": [str(a), str(b)]}
    assert client.get("/backups/latest").status_code == 401
    assert client.post("/backups/plan", json=payload).status_code == 401
    assert client.post("/backups", json=payload).status_code == 401
    plan = client.post("/backups/plan", headers=AUTH, json=payload).json()
    assert plan["count"] == 4 and plan["ignored"] == 1 and plan["same_volume"]
    (source / "new.jpg").write_bytes(b"new")
    assert client.post("/backups", headers=AUTH, json=plan).status_code == 409
    assert not list(a.iterdir())
    plan = client.post("/backups/plan", headers=AUTH, json=payload).json()
    job = client.post("/backups", headers=AUTH, json=plan).json()["id"]
    for _ in range(100):
        current = client.get("/backups/latest", headers=AUTH).json()["run"]
        if current["state"] != "running":
            break
        time.sleep(.05)
    assert current["state"] == "verified" and current["completed"] == 10
    assert client.get(f"/backups/{job}/receipt").status_code == 401
    assert client.get(f"/backups/{job}/receipt", headers=AUTH).json()["total"] == 10


def test_reject_unrelated_photos_before_and_during_backup(card):
    source, a, b = card
    other = a / source.name / "other.jpg"
    other.parent.mkdir()
    other.write_bytes(b"another shoot")
    with pytest.raises(backup.BackupError, match="Unrelated file"):
        run(card)
    assert not list(b.iterdir())
    other.unlink()
    with pytest.raises(backup.BackupError, match="Unrelated file"):
        run(card, progress=lambda *_: other.write_bytes(b"another shoot"))
    assert other.read_bytes() == b"another shoot"


def test_pause_api_and_reject_concurrent_job(client, card, monkeypatch):
    source, a, b = card
    payload = {"source": str(source), "destinations": [str(a), str(b)]}
    plan = client.post("/backups/plan", headers=AUTH, json=payload).json()
    started = threading.Event()

    def wait_for_pause(path, cancel, writers=()):
        started.set()
        assert cancel.wait(5)
        raise backup.Paused

    monkeypatch.setattr(backup, "_digest", wait_for_pause)
    job = client.post("/backups", headers=AUTH, json=plan).json()["id"]
    assert started.wait(3)
    assert client.post("/backups", headers=AUTH, json=plan).status_code == 409
    assert client.post(f"/backups/{job}/pause").status_code == 401
    client.post(f"/backups/{job}/pause", headers=AUTH)
    for _ in range(100):
        current = client.get("/backups/latest", headers=AUTH).json()["run"]
        if current["state"] != "running":
            break
        time.sleep(.05)
    assert current["state"] == "paused"
    assert not list(a.rglob("*.partial"))
    assert client.get(f"/backups/{job}/receipt", headers=AUTH).status_code == 404


def test_restart_recovers_incomplete_run(client, card):
    import json
    source, a, b = card
    engine = client.app.state.engine
    summary = backup.plan(str(source), [str(a), str(b)])[0]
    engine.db.execute("INSERT INTO backup_runs(id,state,summary) VALUES (?,'running',?)",
                      ("abandoned", json.dumps(summary)))
    manager = backup.BackupManager(engine)
    assert manager.latest()["state"] == "paused"
    assert manager.latest()["summary"] == summary
    manager.start(summary)
    assert manager.lock.acquire(timeout=5)
    manager.lock.release()
    assert manager.latest()["state"] == "verified"
    assert manager.latest()["id"] != "abandoned"


@pytest.mark.parametrize("failure", ["full", "read", "publish"])
def test_backup_io_fault_preserves_verified_files_and_retry(client, card, monkeypatch, failure):
    """Exercise real writes and verification with one simulated destination fault."""
    import errno

    source, primary, secondary = card
    originals = {p.relative_to(source): p.read_bytes() for p in source.rglob("*") if p.is_file()}
    manager = backup.BackupManager(client.app.state.engine)
    first = backup.plan(str(source), [str(primary), str(secondary)])[0]
    digest, publish = backup._digest, backup._publish

    def interrupt_digest(path, cancel, writers=()):
        if failure == "full" and writers:
            for writer in writers:
                writer.write(b"partial")
            raise OSError(errno.ENOSPC, "No space left on device")
        if failure == "read" and secondary in path.parents:
            raise OSError(errno.EIO, "Read failed")
        return digest(path, cancel, writers)

    def interrupt_publish(temp, target):
        if failure == "publish" and secondary in target.parents:
            raise OSError(errno.ENODEV, "Drive unavailable")
        publish(temp, target)

    def finish(plan):
        job = manager.start(plan)
        assert manager.lock.acquire(timeout=5)
        manager.lock.release()
        return job

    with monkeypatch.context() as patch:
        patch.setattr(backup, "_digest", interrupt_digest)
        patch.setattr(backup, "_publish", interrupt_publish)
        interrupted = finish(first)
    assert manager.latest()["state"] == "paused"
    assert client.get(f"/backups/{interrupted}/receipt", headers=AUTH).status_code == 404
    assert not list(secondary.rglob("*.partial")) and not list(primary.rglob("*.partial"))
    assert not any(p.is_file() for p in secondary.rglob("*"))
    saved = {p: p.stat().st_ino for p in primary.rglob("*") if p.is_file()}
    assert len(saved) == (1 if failure == "publish" else 0)

    retry = finish(backup.plan(str(source), [str(primary), str(secondary)])[0])
    assert manager.latest()["state"] == "verified"
    assert client.get(f"/backups/{retry}/receipt", headers=AUTH).json()["total"] == 8
    assert all(p.stat().st_ino == inode for p, inode in saved.items())
    assert all((source / name).read_bytes() == data for name, data in originals.items())
    for base in (primary, secondary):
        copies = [p for p in base.rglob("*") if p.is_file()]
        assert len(copies) == 4
        assert all(p.read_bytes() == originals[p.relative_to(base / source.name)] for p in copies)


def test_exclusive_copy_on_volumes_without_rename(card, monkeypatch):
    import errno

    def unsupported(*_):
        raise OSError(errno.ENOTSUP, "Exclusive rename unavailable")

    monkeypatch.setattr(backup, "_publish", unsupported)
    assert sum(row["copied"] for row in run(card)) == 8
    assert not any(row["copied"] for row in run(card))
    assert not list(card[1].rglob("*.partial"))


def test_exclusive_copy_cancellation_and_conflict(tmp_path):
    src, dest = tmp_path / "temp", tmp_path / "photo.jpg"
    src.write_bytes(b"sample")
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(backup.Paused):
        backup._publish_exclusive(src, dest, "", cancel)
    assert not dest.exists()
    cancel.clear()
    with pytest.raises(backup.BackupError, match="Verification failed"):
        backup._publish_exclusive(src, dest, "bad digest", cancel)
    assert not dest.exists()
    dest.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        backup._publish_exclusive(src, dest, "", cancel)
    assert dest.read_bytes() == b"existing"


def test_replacement_during_second_publication_cannot_receive_receipt(card, monkeypatch):
    publish = backup._publish

    def replace_first(temp, dest):
        publish(temp, dest)
        if dest.is_relative_to(card[2]):
            first = card[1] / dest.relative_to(card[2])
            first.unlink()
            first.write_bytes(b"different contents")

    monkeypatch.setattr(backup, "_publish", replace_first)
    with pytest.raises(backup.BackupError, match="Destination changed"):
        run(card)


def test_audit_after_remount_without_card(client, card, tmp_path):
    source, a, b = card
    plan = backup.plan(str(source), [str(a), str(b)])[0]

    def wait(run):
        for _ in range(200):
            current = client.get("/backups/latest", headers=AUTH).json()["run"]
            assert current["id"] == run
            if current["state"] != "running":
                return current
            time.sleep(.02)
        pytest.fail("Backup did not finish")

    job = client.post("/backups", headers=AUTH, json=plan).json()["id"]
    assert wait(job)["state"] == "verified"
    source.rename(tmp_path / "offline")
    b = b.rename(tmp_path / "remounted")
    url = f"/backups/{job}/audit"
    body = {"destinations": [str(a), str(b)]}
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, headers=AUTH, json={"destinations": [str(a)]*2}).status_code == 409
    assert client.post("/backups/missing/audit", headers=AUTH, json=body).status_code == 409

    def audit():
        run_id = client.post(url, headers=AUTH, json=body).json()["id"]
        current = wait(run_id)
        assert current["summary"]["audit_of"] == job
        assert current["summary"]["destinations"] == body["destinations"]
        return current

    good = audit()
    assert good["state"] == "verified" and good["completed"] == 8
    unrelated = a / source.name / "unexpected.jpg"
    unrelated.write_bytes(b"other shoot")
    assert "Unrelated file" in audit()["message"]
    assert unrelated.read_bytes() == b"other shoot"
    unrelated.unlink()
    file = b / source.name / "frame.jpg"
    file.write_bytes(b"x"*file.stat().st_size)
    changed = audit()
    assert changed["state"] == "paused" and "mismatch" in changed["message"]
    assert client.get(f"/backups/{changed['id']}/receipt", headers=AUTH).status_code == 404
    assert file.read_bytes() == b"x"*len(b"frame.jpg")
    file.unlink()
    missing = audit()
    assert missing["state"] == "paused" and not file.exists()
    assert "Missing from the second backup · frame.jpg" in missing["message"]
    assert "rebuild" in missing["message"]
    assert client.get(f"/backups/{missing['id']}/receipt", headers=AUTH).status_code == 404
    first = a / source.name / file.name
    first.rename(file)
    assert "Missing from the primary backup · frame.jpg" in audit()["message"]
    file.rename(first)
    file.hardlink_to(a / source.name / file.name)
    assert "same file" in audit()["message"]
    file.unlink()
    file.symlink_to(a / source.name / file.name)
    assert "Linked destination" in audit()["message"]
    assert not source.exists()
    assert client.get(f"/backups/{job}/receipt", headers=AUTH).json()["total"] == 8



def test_verified_history_has_stable_pages_and_omits_unfinished_runs(client, card):
    import json
    db = client.app.state.engine.db
    source, a, b = card
    summary = backup.plan(str(source), [str(a), str(b)])[0]

    def insert(i, state):
        db.execute("INSERT INTO backup_runs(id,state,summary,receipts) VALUES (?,?,?,?)",
                   (str(i), state, json.dumps(summary), "[]"))

    for i in range(12):
        insert(i, "verified")
    insert(12, "paused")
    assert client.get("/backups/history").status_code == 401
    first = client.get("/backups/history", headers=AUTH).json()
    assert [item["id"] for item in first["items"]] == list(map(str, range(11, 1, -1)))
    assert all("receipts" not in item for item in first["items"])
    insert(13, "verified")
    last = client.get("/backups/history", headers=AUTH, params={"before": first["next"]}).json()
    assert last["next"] is None
    assert [item["id"] for item in last["items"]] == ["1", "0"]


def test_card_free_rebuild_from_remounted_secondary(client, card, tmp_path):
    source, a, b = card
    request = backup.plan(str(source), [str(a), str(b)])[0]

    def finish(job):
        assert job.status_code == 200, job.text
        for _ in range(250):
            status = client.get("/backups/latest", headers=AUTH).json()["run"]
            assert status["id"] == job.json()["id"]
            if status["state"] != "running":
                return status
            time.sleep(.02)
        pytest.fail("Backup worker did not stop")

    first = finish(client.post("/backups", headers=AUTH, json=request))
    assert first["state"] == "verified"
    receipt = f"/backups/{first['id']}/receipt"
    original = client.get(receipt, headers=AUTH).json()
    source.rename(tmp_path / "offline")
    a.rename(tmp_path / "lost")
    b = b.rename(tmp_path / "remounted")
    new = tmp_path / "replacement"
    new.mkdir()
    route = f"/backups/{first['id']}/rebuild"
    body = {"destinations": [str(b), str(new)]}
    assert client.post(route + "/plan", json=body).status_code == 401
    assert client.post(route, json=body).status_code == 401
    assert client.post(route, headers=AUTH, json=body).status_code == 409
    assert client.post(route+"/plan", headers=AUTH, json={"destinations":[str(b)]*2}).status_code == 409

    def plan():
        response = client.post(route+"/plan", headers=AUTH, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    stale = plan()
    assert stale["outputs"][1]["bytes"] == first["summary"]["size"]
    survivor = b / "Wedding/frame.XMP"
    old = survivor.read_bytes()
    survivor.write_bytes(b"x" * len(old))
    assert client.post(route, headers=AUTH, json=stale).status_code == 409
    bad = finish(client.post(route, headers=AUTH, json=plan()))
    assert bad["state"] == "paused" and "Receipt mismatch" in bad["message"]
    assert not list(new.iterdir())
    assert client.get(f"/backups/{bad['id']}/receipt", headers=AUTH).status_code == 404
    survivor.write_bytes(old)
    (new / "Wedding").mkdir()
    target = new / "Wedding/frame.XMP"
    target.write_bytes(b"z" * len(old))
    conflict = finish(client.post(route, headers=AUTH, json=plan()))
    assert conflict["state"] == "paused"
    assert list(target.parent.iterdir()) == [target] and target.read_bytes() == b"z" * len(old)
    target.write_bytes(old)
    check = backup._stamp(target)
    summary = plan()
    assert summary["outputs"][1]["existing"] == 1
    result = finish(client.post(route, headers=AUTH, json=summary))
    assert result["state"] == "verified" and result["completed"] == 8
    assert result["summary"]["rebuild_of"] == first["id"]
    assert backup._stamp(target) == check
    rows = client.get(f"/backups/{result['id']}/receipt", headers=AUTH).json()["items"]
    assert len(rows) == 8 and sum(r["copied"] for r in rows) == 3
    for row in rows:
        path = (new if row["destination"] else b) / "Wedding" / row["name"]
        assert sha256(path.read_bytes()).hexdigest() == row["sha256"]
    assert client.get(receipt, headers=AUTH).json() == original
    assert client.post(route+"/plan", headers=AUTH, json=body).status_code == 409
    audit = finish(client.post(f"/backups/{result['id']}/audit", headers=AUTH, json=body))
    assert audit["state"] == "verified" and "rebuild_of" not in audit["summary"]


def test_rebuild_pause_and_race_never_publish_unverified_bytes(client, card, tmp_path):
    source, a, b = card
    db = client.app.state.engine.db
    manager = backup.BackupManager(client.app.state.engine)
    job = manager.start(backup.plan(str(source), [str(a), str(b)])[0])
    assert manager.lock.acquire(timeout=5)
    manager.lock.release()
    replacement = tmp_path / "new"
    replacement.mkdir()
    plan = backup._rebuild_plan(db, job, [str(a), str(replacement)])
    cancel = threading.Event()

    def pause(n, name, step):
        if step == 2 and n == 1:
            cancel.set()

    with pytest.raises(backup.Paused):
        backup._rebuild(*plan, cancel, pause)
    assert not list(replacement.rglob("*.partial"))
    resumed = backup._rebuild_plan(db, job, [str(a), str(replacement)])
    assert resumed[0]["outputs"][1]["existing"] == 1

    def race(n, name, step):
        if step == 2 and n == 1:
            (a / "Wedding" / name).write_bytes(b"changed")

    with pytest.raises(backup.BackupError, match="changed"):
        backup._rebuild(*resumed, threading.Event(), race)
    assert len(backup._inventory(replacement)[0]) == 1


@pytest.mark.parametrize("change", ["added", "missing", "replaced", "link", "offline", "legacy"])
def test_primary_handoff_checks_current_shoot(client, card, change):
    import json
    source, a, b = card
    manager = backup.BackupManager(client.app.state.engine)

    def verified(*args, **kwargs):
        job = manager.start(*args, **kwargs)
        assert manager.lock.acquire(timeout=5)
        manager.lock.release()
        assert manager.latest()["state"] == "verified"
        assert "primary_snapshot" not in manager.latest()["summary"]
        return f"/backups/{job}/primary"

    destinations = [str(a), str(b)]
    route = verified(backup.plan(str(source), destinations)[0])
    folder = a / source.name
    source.rename(source.with_name("Offline"))
    assert client.post(route).status_code == 401
    assert client.post(route, headers=AUTH).json() == {"path": str(folder)}
    frame = folder / "frame.jpg"
    if change == "legacy":
        job = manager.latest()["id"]
        manager.db.execute("UPDATE backup_runs SET summary=? WHERE id=?", (json.dumps(manager.latest()["summary"]), job))
        assert client.post(route, headers=AUTH).status_code == 409
        route = verified({"destinations": destinations}, audit_of=job)
        assert client.post(route, headers=AUTH).json() == {"path": str(folder)}
        return
    b.rename(b.with_name("Unplugged"))
    assert client.post(route, headers=AUTH).status_code == 200
    if change == "added":
        (folder / "new.jpg").write_bytes(b"extra")
    elif change == "missing":
        (folder / "frame.XMP").unlink()
    elif change == "replaced":
        frame.write_bytes(b"x" * frame.stat().st_size)
    else:
        moved = folder.rename(folder.with_name("Other"))
        if change == "link":
            folder.symlink_to(moved)
    assert client.post(route, headers=AUTH).status_code == 409
    assert client.get(route.replace("/primary", "/receipt"), headers=AUTH).json()["total"] == 8


def test_drive_replaced_while_sealing_receipt(card, monkeypatch):
    _, a, _ = card
    snapshot = backup._snapshot

    def replace_primary(entries):
        a.rename(a.with_name("Old"))
        a.mkdir()
        return snapshot(entries)

    monkeypatch.setattr(backup, "_snapshot", replace_primary)
    with pytest.raises(backup.BackupError, match="Destination changed"):
        run(card)


def test_two_device_recovery_rehearsal(client, tmp_path):
    """Opt in with a disposable destination parent on a second device."""
    import os
    import shutil
    from tempfile import TemporaryDirectory

    external = os.environ.get("AOS_REHEARSAL_VOLUME")
    if not external:
        pytest.skip("Set AOS_REHEARSAL_VOLUME to exercise a real second drive")
    volume = Path(external).resolve(strict=True)
    assert volume.is_mount() and volume.stat().st_dev != tmp_path.stat().st_dev
    fixtures = Path(__file__).resolve().parents[2] / "tests/fixtures/raws/sample-shoot"
    source = tmp_path / "Camera"
    source.mkdir()
    for raw in fixtures.glob("*.ARW"):
        shutil.copyfile(raw, source / raw.name)
        (source / raw.with_suffix(".xmp").name).write_text("<xmp>rehearsal</xmp>")

    def hashes(folder):
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()
                if p.is_file() and not p.name.startswith(".")}

    original = hashes(source)
    assert len(original) >= 6
    primary = tmp_path / "Primary"
    replacement = tmp_path / "Replacement"
    primary.mkdir()
    replacement.mkdir()
    with TemporaryDirectory(dir=volume, prefix=".studio-verify-") as scratch:
        secondary = Path(scratch)
        card = source, primary, secondary
        cancel = threading.Event()

        def pause(n, name, step):
            if n == 2 and step == 1:
                cancel.set()

        with pytest.raises(backup.Paused):
            run(card, cancel, pause)
        assert not list(secondary.rglob("*.partial"))
        engine = client.app.state.engine
        manager = backup.BackupManager(engine)
        plan = backup.plan(str(source), [str(primary), scratch])[0]
        assert plan["outputs"][1]["existing"] > 0
        job = manager.start(plan)
        assert manager.lock.acquire(timeout=90)
        manager.lock.release()
        assert hashes(source) == hashes(primary / source.name) == hashes(secondary / source.name) == original
        source.rename(tmp_path / "Card offline")
        primary.rename(tmp_path / "Primary offline")
        recovery = backup._rebuild_plan(engine.db, job, [scratch, str(replacement)])
        backup._rebuild(*recovery, threading.Event(), lambda *_: None)
        assert hashes(replacement / source.name) == hashes(secondary / source.name) == original
