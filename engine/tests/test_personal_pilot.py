import json

import pytest

from aos_engine import learning, pilot, xmp
from aos_engine.db import DB
from aos_engine.raw_decode import content_hash
from conftest import auth
from test_delivery_learning import PROFILE


def returned(db, path, frame):
    raw = path/(frame+".ARW")
    raw.write_bytes(frame.encode())
    db.execute("""INSERT INTO frames(id,shoot_id,filename,path,file_hash,camera)
                  VALUES (?,'s','one.ARW',?,?,'Sony')""", (frame, str(raw), content_hash(raw)))
    rows = [{"name":"Exposure2012", "predicted":.204, "learned":.1},
            {"name":"Texture", "predicted":0.}, {"name":"Tint", "predicted":0., "locked":True}]
    db.execute("""INSERT INTO predictions(frame_id,shoot_id,prediction_id,sliders_json,
                  preset,model_version,intensity) VALUES (?,'s',?,?,'ey@1',?,1)""",
               (frame, "p"+frame, json.dumps(rows), PROFILE))
    packet = xmp.render_xmp(dict(Exposure2012=.2, Texture=-15, Tint=3), {}, "ey@1", "p"+frame)
    raw.with_suffix(".xmp").write_text(packet)
    return {"frame_id":frame, "prediction_id":"p"+frame}


def test_api_review_requires_consent_and_current_packet(client, data_root):
    db = DB(data_root/"app.db")
    body = returned(db, data_root, "one")
    review, approve = "/personal-style/review-xmp", "/personal-style/approve-xmp"
    assert client.post(review, json=body).status_code in (401, 403)
    def post(route, data):
        return client.post(route, json=data, headers=auth())
    assert post(review, body).status_code == 409
    learning.configure(db, True)
    reply = post(review, body).json()
    assert reply["corrections"] == {"Texture":-8}
    assert learning.status(db, PROFILE)["examples"] == 0
    consent = dict(body, revision=reply["revision"])
    assert post(approve, consent).status_code == 409
    consent["approved"] = True
    sidecar = data_root/"one.xmp"
    sidecar.write_text(sidecar.read_text()+" ")
    assert post(approve, consent).status_code == 409
    consent["revision"] = post(review, body).json()["revision"]
    learning.configure(db, True, reset=True)
    assert post(approve, consent).status_code == 409
    consent["revision"] = post(review, body).json()["revision"]
    assert post(approve, consent).status_code == 200
    assert post(approve, consent).status_code == 409
    assert learning.adjustments(db, PROFILE)["Sony"] == {}
    for fid in ("two","three"):
        row = returned(db, data_root, fid)
        revision = post(review, row).json()["revision"]
        assert post(approve, dict(row, revision=revision, approved=True)).status_code == 200
    assert learning.adjustments(db, PROFILE)["Sony"] == {"Texture": -3.}
    assert learning.adjustments(db, "personal-other") == {}
    sidecar.write_text((data_root/"two.xmp").read_text())
    assert post(review, body).status_code == 409
    (data_root/"two.ARW").write_bytes(b"replaced")
    assert post(review, row | {"frame_id":"two","prediction_id":"ptwo"}).status_code == 409


def test_pilot_split_and_lock(tmp_path):
    held, training, out = (tmp_path/name for name in ("test","train","result"))
    held.mkdir()
    training.mkdir()
    raw = held/"private.ARW"
    raw.write_bytes(b"example")
    other = training/"renamed.ARW"
    other.write_bytes(raw.read_bytes())
    with pytest.raises(ValueError, match="also appears"):
        pilot.predict(held, out, training)
    assert not out.exists()
    other.write_bytes(b"different")
    digest, = pilot._split(training, held)
    name = digest.split(":")[1]
    (out/"default").mkdir(parents=True)
    prediction = out/"default"/(name+".xmp")
    prediction.write_text(xmp.render_xmp(dict(Exposure2012=.3), {}, "ey", "p"))
    hashes = {name: pilot._digest(prediction.read_bytes())}
    data = json.dumps({"arms":{"default":{"hashes":hashes}}, "training_rows":0}).encode()
    receipt = pilot._digest(data)
    (out/"predictions.json").write_bytes(data)
    with pytest.raises(ValueError, match="No usable"):
        pilot.score(held, out, receipt)
    raw.with_suffix(".xmp").write_text(xmp.render_xmp(dict(Exposure2012=.4, CropAngle=1.2, Texture=-20), {}, "", ""))
    report = pilot.score(held, out, receipt)
    metrics = report["arms"]["default"]
    assert "private" not in str(report)
    assert metrics["Exposure2012"]["mae"] == .1
    assert metrics["CropAngle"]["tilted"] == 1 and metrics["CropAngle"]["improved"] == 0
    assert metrics["Texture"] == {"labels":1, "scored":0}
    with pytest.raises(ValueError, match="receipt"):
        pilot.score(held, out, "other")
    prediction.write_text("changed")
    with pytest.raises(ValueError, match="changed"):
        pilot.score(held, out, receipt)


def test_blind_ballot_hides_arm_and_counts_delivery(tmp_path, monkeypatch):
    from aos_engine.training_edits import read_sidecar
    held, out = tmp_path/"held", tmp_path/"out"
    held.mkdir()
    raw = held/"private.ARW"
    raw.write_bytes(b"sample")
    name = content_hash(raw).split(":")[1]
    batch = {}
    for arm, ev in (("default", .3), ("personal", .6)):
        (out/arm).mkdir(parents=True)
        data = xmp.render_xmp(dict(Exposure2012=ev), {}, "ey@"+arm, arm).encode()
        (out/arm/(name+".xmp")).write_bytes(data)
        batch[arm] = {"hashes":{name:pilot._digest(data)}}
    manifest = json.dumps({"arms":batch, "training_rows":10}).encode()
    (out/"predictions.json").write_bytes(manifest)
    monkeypatch.setattr(pilot.secrets, "randbits", lambda _: 1)
    receipt = pilot.blind(held, out, pilot._digest(manifest))
    packet = out/"review"/"A"/(name+".xmp")
    assert "personal" not in packet.read_text()
    assert float(xmp.parse_xmp_sliders(packet.read_text())["Exposure2012"]) == .6
    with pytest.raises(ValueError, match="approval"):
        read_sidecar(packet)
    with pytest.raises(ValueError, match="votes"):
        pilot.tally(out, receipt)
    votes = out/"review"/"choices.csv"
    votes.write_text(votes.read_text().replace(",,,",",A,yes,no"))
    result = pilot.tally(out, receipt)
    assert result["personal"] == result["deliver_personal"] == 1 and not result["default"]
    with pytest.raises(ValueError, match="changed"):
        pilot.tally(out, "other")
