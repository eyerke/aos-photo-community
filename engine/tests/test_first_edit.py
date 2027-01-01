"""Disposable full-pipeline tests. Never use the photographer's catalog."""
import json
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from aos_engine.first_edit import Draft, FirstEdit, STYLES
from aos_engine.service import Engine

AUTH = {"Authorization": "Bearer test-token"}

@pytest.fixture(autouse=True)
def isolated_trial(monkeypatch):
    monkeypatch.setenv("AOS_EXPERIMENTAL_FIRST_EDIT", "1")


@pytest.fixture
def shoot(client, tmp_path):
    engine = client.app.state.engine
    folder = tmp_path / "inputs"
    folder.mkdir()
    for i in range(4):
        data = np.random.default_rng(i).integers(30, 190+i*10, (180, 280, 3), dtype=np.uint8)
        Image.fromarray(data).save(folder / f"frame{i}.jpg")
    job = engine.create_job("import")["id"]
    result = engine.import_folder(str(folder), "Test", job)
    engine.finish_job(job, result)
    sid = result["shoot_id"]
    frames = [row["id"] for row in engine.list_frames(sid)]
    assert len(frames) == 4
    for i, fid in enumerate(frames):
        engine.db.execute("UPDATE frames SET group_id=?, scene_id=? WHERE id=?", (str(i), str(i), fid))
    return engine, sid, frames


def request(frames, **kw):
    return dict({"style": "natural", "frame_ids": frames, "samples": frames[:2]}, **kw)


def approve(proof):
    return dict(token=proof["token"], frame_ids=proof["frames"], approve=True)


def test_standard_app_keeps_previous_generator_and_can_undo_earlier_trials(shoot, monkeypatch):
    from fastapi.testclient import TestClient
    from aos_photo.server import create_app
    engine, sid, frames = shoot
    flow = FirstEdit(engine)
    batch = publish(flow, sid, flow.preview(sid, request(frames)))["batch"]
    monkeypatch.delenv("AOS_EXPERIMENTAL_FIRST_EDIT")
    base = f"/shoots/{sid}/first-edit"
    with TestClient(create_app(engine.root)) as normal:
        assert normal.get("/presets", headers=AUTH).json()["experimental_first_edit"] is False
        for action in ("preview", "apply", "preferences"):
            assert normal.post(base+"/"+action, headers=AUTH, json=request(frames, action="save")).status_code == 409
        assert normal.get(base, headers=AUTH).json()["batch"] == batch
        assert normal.post(base+"/undo", headers=AUTH, json={"token":batch["token"]}).is_success
        assert not engine.prediction(frames[0])

def test_real_preview_apply_restart_undo(shoot, client):
    engine, sid, frames = shoot
    base = f"/shoots/{sid}/first-edit"
    def post(action, payload):
        response = client.post(base+"/"+action, headers=AUTH, json=payload)
        assert response.status_code == 200, response.text[:400]
        return response.json()
    assert client.get(base).status_code == 401
    images = []
    for style in STYLES:
        proof = post("preview", request(frames[:3], style=style))
        assert proof["frames"] == frames[:3]
        images.append(proof["images"][frames[0]]["result"])
    assert len(set(images)) == 3
    assert not engine.db.query("SELECT * FROM predictions")
    assert not engine.db.query("SELECT * FROM first_edits")
    job = post("apply", approve(proof))["job_id"]
    for _ in range(200):
        status = engine.get_job(job)
        if status["status"] != "running":
            break
        time.sleep(.05)
    assert status["status"] == "done", status
    restarted = FirstEdit(Engine(engine.root))
    batch = restarted.status(sid)["batch"]
    assert batch["frames"] == frames[:3]
    assert not engine.prediction(frames[-1])
    assert all(Path(engine.prediction(i)["after_path"]).is_file() for i in frames[:3])
    engine.set_flag(frames[0], rating=4)
    with pytest.raises(RuntimeError):
        restarted.approved(sid, approve(proof))
    assert restarted.undo(sid, batch["token"]) == {"restored": 3}
    assert engine.get_frame(frames[0])["rating"] == 4
    assert engine.get_shoot(sid)["status"] == "ingested"
    assert not engine.db.query("SELECT * FROM predictions")
    assert not list(engine.root.rglob("*.xmp"))


def publish(flow, sid, proof):
    plan = flow.approved(sid, approve(proof))
    job = flow.engine.create_job("first-edit", sid)["id"]
    return flow.apply(plan, job)


def test_conflict_scope_and_late_manual_changes(shoot):
    engine, sid, frames = shoot
    flow = FirstEdit(engine)
    for subset in [[], None, frames+["other"], frames[:1]*2, "all"]:
        with pytest.raises(ValueError):
            flow.preview(sid, request(frames, frame_ids=subset))
    with pytest.raises(ValueError):
        flow.preview(sid, request(frames, style="ey"))
    sidecar = Path(engine.get_frame(frames[0])["path"]).with_suffix(".XMP")
    sidecar.write_bytes(b"existing")
    engine.set_pre_slider(frames[1], "Exposure2012", .2)
    proof = flow.preview(sid, request(frames))
    assert proof["frames"] == frames[2:] and proof["samples"] == frames[2:]
    with pytest.raises(ValueError):
        flow.approved(sid, dict(approve(proof), frame_ids=frames))
    with pytest.raises(ValueError):
        flow.approved(sid, dict(approve(proof), approve=False))
    with pytest.raises(RuntimeError):
        flow.approved("other", approve(proof))
    batch = publish(flow, sid, proof)["batch"]
    engine.db.execute("UPDATE predictions SET intensity=0.5 WHERE frame_id=?", (frames[-1],))
    with pytest.raises(RuntimeError, match="protected"):
        flow.undo(sid, batch["token"])
    assert engine.prediction(frames[-1])["intensity"] == .5
    assert engine.prediction(frames[2]) and sidecar.read_bytes() == b"existing"
    with pytest.raises(ValueError, match="untouched"):
        flow.preview(sid, request(frames))


@pytest.mark.parametrize("failure", ["cancel", "original", "sidecar", "flag", "edit", "disk"])
def test_interruption_never_publishes_part_of_a_batch(shoot, failure, monkeypatch):
    engine, sid, frames = shoot
    flow = FirstEdit(engine)
    plan = flow.approved(sid, approve(flow.preview(sid, request(frames))))
    job = engine.create_job("first-edit", sid)["id"]
    source = Path(engine.get_frame(frames[0])["path"])
    stage = Draft.stage

    def interrupt(draft, *args):
        stage(draft, *args)
        if len(draft.rows) != 1:
            return
        if failure == "cancel":
            engine.cancel_job(job)
        elif failure == "original":
            source.touch()
        elif failure == "sidecar":
            source.with_suffix(".xmp").write_bytes(b"later")
        elif failure == "flag":
            engine.set_flag(frames[-1], rating=2)
        elif failure == "edit":
            engine.set_pre_slider(frames[0], "Exposure2012", -.1)
        else:
            raise OSError("Disk full")

    monkeypatch.setattr(Draft, "stage", interrupt)
    if failure == "cancel":
        assert flow.apply(plan, job)["cancelled"]
    else:
        with pytest.raises((RuntimeError, OSError)):
            flow.apply(plan, job)
    assert not engine.db.query("SELECT * FROM predictions")
    assert not flow.status(sid)["batch"]
    if failure == "sidecar":
        assert source.with_suffix(".xmp").read_bytes() == b"later"
    from aos_photo.server import create_app
    recovered = create_app(engine.root).state.engine.get_job(job)
    assert recovered["status"] == ("cancelled" if failure == "cancel" else "error")


def test_opt_in_one_control_per_pair_and_version_lifecycle(shoot, monkeypatch):
    engine, sid, frames = shoot
    flow = FirstEdit(engine)
    baseline = flow.preview(sid, request(frames))
    opts = request(frames, axis="Contrast2012", mode="less")
    with pytest.raises(ValueError, match="opt in"):
        flow.preview(sid, opts)
    opts.update(consent=True)
    values = []
    stage = Draft.stage

    def capture(draft, frame, prediction, sliders, *args):
        values.append({row["name"]:row["value"] for row in sliders})
        stage(draft, frame, prediction, sliders, *args)
    monkeypatch.setattr(Draft, "stage", capture)
    a = flow.preview(sid, opts)
    b = flow.preview(sid, dict(opts, mode="more"))
    for low, high in zip(values[:2], values[2:]):
        assert [key for key in high if high[key] != low[key]] == ["Contrast2012"]
    with pytest.raises(ValueError):
        flow.approved(sid, approve(a))
    proposal = dict(opts, less=a["token"], more=b["token"], mode="proposal")
    for votes in [{}, {frames[0]:1}, {frames[0]:0, frames[1]:1}, {frames[0]:-1, frames[1]:1},
                  {frames[0]:1, frames[3]:1}]:
        with pytest.raises(ValueError):
            flow.preview(sid, dict(proposal, votes=votes))
    with pytest.raises(RuntimeError):
        flow.preview(sid, dict(proposal, axis="Vibrance"))
    assert not flow.status(sid)["preferences"]["versions"]
    for revision, direction in enumerate([1,-1]):
        if revision:
            proposal.update(less=flow.preview(sid, opts)["token"],
                            more=flow.preview(sid, dict(opts, mode="more"))["token"])
        proof = flow.preview(sid, dict(proposal, votes={f:direction for f in frames[:2]}))
        assert proof["changes"] == {"Contrast2012":direction*6}
        action = dict(action="save", token=proof["token"], revision=revision, approve=True)
        with pytest.raises(RuntimeError):
            flow.preferences(sid, dict(action, approve=False))
        assert flow.preferences(sid, action)["active"] == revision+1
        with pytest.raises(RuntimeError):
            flow.preferences(sid, action)
    with pytest.raises(RuntimeError):
        flow.approved(sid, approve(baseline))
    restored = flow.preview(sid, request(frames, version=1, mode="saved"))
    assert restored["changes"] == {"Contrast2012":6}
    assert flow.preferences(sid, dict(action="restore", token=restored["token"], revision=2, approve=True))["active"] == 1
    assert flow.preview(sid, request(frames))["changes"] == {}
    proof = flow.preview(sid, request(frames, version=1, mode="saved"))
    publish(flow, sid, proof)
    before = engine.prediction(frames[0])
    history = flow.preferences(sid, dict(action="reset", revision=3, approve=True))
    assert history["active"] is None and len(history["versions"]) == 2
    assert before == engine.prediction(frames[0])
    assert before["sliders"][0]["starter"]["preference"] == 1
    assert not engine.db.query("SELECT * FROM style_corrections")


def test_legacy_xmp_routes_do_not_expand_or_overwrite(shoot, client):
    engine, sid, frames = shoot
    flow = FirstEdit(engine)
    publish(flow, sid, flow.preview(sid, request(frames)))
    paths = [Path(engine.get_frame(i)["path"]).with_suffix(".xmp") for i in frames]
    paths[0].write_bytes(b"outside edits")
    for route in ["/write_xmp", "/export", f"/shoots/{sid}/export", f"/shoots/{sid}/xmp/sync"]:
        args = dict(action="write", shoot_id=sid, frame_ids=[frames[0]], beside=True)
        for opts in [dict(frame_ids=None), dict(beside="false"), dict(frame_ids=[])]:
            assert client.post(route, headers=AUTH, json={**args, **opts}).status_code == 400
        result = client.post(route, headers=AUTH, json=args).json()
        assert result["files_updated"] == 0 and len(result["failures"]) == 1
        assert paths[0].read_bytes() == b"outside edits" and not any(p.exists() for p in paths[1:])


def test_uncertain_evidence_counts_sources_and_bursts_only_once():
    from aos_engine.first_edit import infer
    for a, b in [("first", "first"), ("second", "first")]:
        eligible = {"a": dict(group="1", source=a, duplicate=None),
                    "b": dict(group="1" if a != b else "2", source=b, duplicate=None)}
        with pytest.raises(ValueError):
            infer(eligible, ["a","b"], "Vibrance", {"a":1,"b":1})


def test_preview_work_bounded_and_scope_consistent(shoot, monkeypatch):
    engine, sid, frames = shoot
    source = engine.get_frame(frames[0])
    for i in range(20):
        engine.db.execute("""INSERT INTO frames(id,shoot_id,path,filename,camera,sort_index)
            VALUES (?,?,?,?,?,?)""", (f"new{i}",sid,source["path"],str(i)+".jpg","JPEG",100+i))
    flow = FirstEdit(engine)
    all_ids = [f["id"] for f in engine.list_frames(sid)]
    visited = set()
    original = engine._linear
    def track(frame, **kw):
        visited.add(frame["id"])
        return original(frame, **kw)
    monkeypatch.setattr(engine, "_linear", track)
    proof = flow.preview(sid, request(all_ids, samples=all_ids[:1]))
    assert len(visited) <= 6 and all_ids[-1] not in visited
    batch = publish(flow, sid, proof)["batch"]
    assert batch["frames"] == all_ids and visited == set(all_ids)
    with pytest.raises(RuntimeError):
        flow.approved(sid, approve(proof))


def test_two_operations_survive_restart_and_undo_in_reverse_order(shoot):
    engine, sid, frames = shoot
    flow = FirstEdit(engine)
    first, second = [publish(flow,sid,flow.preview(sid,request(part)))["batch"] for part in (frames[:2],frames[2:])]
    flow = FirstEdit(Engine(engine.root))
    with pytest.raises(RuntimeError):
        flow.undo(sid,first["token"])
    assert flow.undo(sid,second["token"])["restored"] == 2
    assert flow.status(sid)["batch"]["token"] == first["token"]
    assert flow.undo(sid,first["token"])["restored"] == 2
    assert not flow.status(sid)["batch"]
    assert engine.get_shoot(sid)["status"] == "ingested"


def test_stage_receipt_only_refreshes_own_unchanged_bytes(shoot):
    engine, sid, frames = shoot
    flow = FirstEdit(engine)
    publish(flow, sid, flow.preview(sid,request(frames)))
    def stage():
        return engine.write_xmp(sid,beside=False,frame_ids={frames[0]})
    first = stage()
    path = Path(first["files"][0])
    assert stage()["files_updated"]==1
    path.write_bytes(path.read_bytes()+b" ")
    prior = path.read_bytes()
    assert stage()["files_updated"]==0
    assert path.read_bytes()==prior


def test_blind_pilot_uses_only_the_approved_snapshot_and_separate_shoot(shoot, tmp_path):
    import sqlite3
    import json
    import shutil
    from conftest import FIXTURES
    from aos_engine import pilot
    from aos_engine.raw_decode import content_hash

    engine, sid, frames = shoot
    flow = FirstEdit(engine)
    options = request(frames, axis="Texture", consent=True)
    proof = flow.preview(sid, dict(options, mode="proposal", votes={f:-1 for f in frames[:2]},
                                  less=flow.preview(sid, dict(options, mode="less"))["token"],
                                  more=flow.preview(sid, dict(options, mode="more"))["token"]))
    saved = flow.preferences(sid, dict(action="save", token=proof["token"], revision=0, approve=True))
    snapshot = tmp_path/"approved.db"
    with engine.db._connect() as src, sqlite3.connect(snapshot) as dest:
        src.backup(dest)
    before = content_hash(snapshot)
    version = saved["versions"][0]
    args = (version["model"], version["preset"])
    with pytest.raises(ValueError, match="separate"):
        pilot._approved_preference(snapshot, 1, {engine.get_frame(frames[-1])["file_hash"]}, *args)
    with pytest.raises(ValueError, match="active"):
        pilot._approved_preference(snapshot, 2, set(), *args)
    with pytest.raises(ValueError, match="original model"):
        pilot._approved_preference(snapshot, 1, set(), "another-model", version["preset"])
    held, out = tmp_path/"held", tmp_path/"trial"
    held.mkdir()
    shutil.copyfile(next(FIXTURES.glob("*.ARW")), held/"untouched.ARW")
    receipt = pilot.predict(held, out, approved_snapshot=snapshot, approved_version=1)
    lock, originals, packets = pilot._verified(held, out, receipt)
    assert set(packets) == {"first","approved","default"} and not lock["starter_probe"]["scripted"]
    assert sid not in json.dumps(lock) and "evidence" not in json.dumps(lock)
    key = next(iter(originals))
    def values(arm):
        return pilot.parse_xmp_sliders(packets[arm][key].decode())
    first, approved = values("first"), values("approved")
    assert float(first.pop("Texture")) - float(approved.pop("Texture")) == 6
    assert first == approved
    order = pilot.blind(held, out, receipt)
    with pytest.raises(ValueError, match="gallery"):
        pilot.tally(out, order)
    assert before == content_hash(snapshot) and flow.status(sid)["preferences"] == saved
    assert not list(held.glob("*.xmp"))
