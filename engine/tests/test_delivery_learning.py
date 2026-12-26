import json
from pathlib import Path

import numpy as np
import pytest

from aos_engine import finish_color, learning
from aos_engine.db import DB
from aos_engine.finished_edits import read_final
from aos_engine.train import KEY_SLIDERS

PROFILE = "personal-local"
GOOD = {"files": ["delivery.jpg"]}


def mock_edits(tmp_path):
    db = DB(tmp_path/"scratch.db")
    rows = [{"name":"Exposure2012", "value":v, "predicted":0., "override":v, "source":"manual-after"}
            for v in (.2, .2, 2., .3)]
    for i, row in enumerate(rows):
        db.execute("""INSERT INTO frames(id,shoot_id,filename,path,file_hash,camera)
                      VALUES (?,'s','sample.ARW','/offline/sample.ARW',?,?)""",
                   (str(i), f"identity{i}", "A" if i < 3 else "B"))
        db.execute("""INSERT INTO predictions(frame_id,shoot_id,prediction_id,sliders_json,
                      preset,model_version,intensity) VALUES (?,'s','p',?,'ey@1',?,1)""",
                   (str(i), json.dumps([row]), PROFILE))
    return db


def test_disabled_partial_and_stale_deliveries_do_not_teach(tmp_path):
    db = mock_edits(tmp_path)
    assert not learning.begin(db, "s", {})
    learning.configure(db, True)
    assert not learning.begin(db, "s", {"resume_job":"old"})
    snapshot = learning.begin(db, "s", {})
    for key in ("cancelled","remaining","skipped","low_space","gallery_error"):
        learning.complete(db, "s", snapshot, {**GOOD,key:True})
    learning.complete(db, "s", snapshot, {"files":["only.xmp"]})
    assert not learning.status(db, PROFILE)["examples"]
    learning.configure(db, True, reset=True)
    learning.complete(db, "s", snapshot, GOOD)
    assert not learning.status(db, PROFILE)["examples"]
    snapshot = learning.begin(db, "s", {})
    db.execute("UPDATE predictions SET prediction_id='new'")
    learning.complete(db, "s", snapshot, GOOD)
    assert not learning.status(db, PROFILE)["examples"]


def test_per_camera_reversible_bounded_vote(tmp_path):
    db = mock_edits(tmp_path)
    learning.configure(db, True)
    two = learning.begin(db, "s", {"frame_ids":["0","1"]})
    for _ in range(3):
        learning.complete(db, "s", two, GOOD)
    assert learning.status(db, PROFILE)["examples"] == 2
    assert not learning.adjustments(db, PROFILE)["A"]
    learning.complete(db, "s", learning.begin(db, "s", {}), GOOD)
    assert learning.adjustments(db, PROFILE)["A"]["Exposure2012"] == pytest.approx(.075)
    assert not learning.adjustments(db, PROFILE)["B"]
    assert not learning.adjustments(db, "personal-other")
    learning.configure(db, False)
    assert not learning.adjustments(db, PROFILE)
    assert learning.status(db, PROFILE)["examples"] == 4
    learning.configure(db, True, True)
    assert not learning.status(db, PROFILE)["examples"]


def test_rendered_files_with_camera_exif_never_teach_raw_edits(tmp_path):
    db = mock_edits(tmp_path)
    db.execute("UPDATE frames SET path='/offline/sample.JPG' WHERE id='0'")
    db.execute("UPDATE frames SET inbound_json='{}' WHERE id='1'")
    db.execute("UPDATE predictions SET intensity=.5 WHERE frame_id='2'")
    learning.configure(db, True)
    learning.complete(db, "s", learning.begin(db, "s", {}), GOOD)
    assert learning.status(db, PROFILE)["examples"] == 1
    assert db.query_one("SELECT identity FROM style_corrections")["identity"] == "identity3"


def test_only_individual_manual_overrides_count():
    row = dict(name="Exposure2012", source="manual-after", override=.6, value=.6, predicted=.45, learned=.05)
    assert learning._corrections([row])["Exposure2012"] == pytest.approx(.2)
    for source in ("sync","xmp","preset","manual-after-scene","raw","manual-before","match-look"):
        assert not learning._corrections([{**row,"source":source}])
    assert not learning._corrections([{**row,"locked":True}])
    assert learning._corrections([{**row,"predicted":-4}])["Exposure2012"] == .45


def test_settings_require_local_authorization(client):
    path = "/personal-style/learning"
    assert client.post(path,json={"enabled":True}).status_code in (401,403)
    headers = {"Authorization": "Bearer test-token"}
    assert client.post(path,headers=headers,json={"enabled":"yes"}).status_code == 400
    result = client.post(path,headers=headers,json={"enabled":True}).json()
    assert result["learning"] == {"enabled":True,"minimum":3,"examples":0}


def test_finish_calibration_learns_aligned_pixels_without_carrying_samples():
    rgb = np.random.default_rng(121).uniform(.15, .82, (800,3)).astype(np.float32)
    target = rgb + [.02, 0., -.04]
    rows = [dict(colors=(rgb,target),signals=dict(camera="A",as_shot_temp=5500),
                 sliders=dict(Temperature=5500)) for _ in range(8)]
    manifest = {"finish_color": finish_color.fit(rows)}
    assert all("colors" not in row for row in rows)
    assert not finish_color.freeze(manifest, "B", 5500, 5500)
    matrix = finish_color.freeze(manifest, "A", 5500, 5500)
    frame = rgb.reshape(200,4,3)
    assert np.array_equal(finish_color.apply(frame, matrix, 0),frame)
    assert np.mean(abs(finish_color.apply(frame, matrix, 1)-target.reshape(frame.shape))) < .003
    assert np.max(abs(finish_color.apply(frame,np.ones((8,3))*20,1)-frame)) < .141
    blank = np.zeros((128,192,3), dtype=np.uint8)
    assert finish_color.correspondences(blank,blank) is None


def test_camera_raw_namespace_and_identity(tmp_path):
    from PIL import Image
    name = tmp_path/"Test.jpg"
    raw = Path("Test.arw")
    tags = Image.Exif()
    tags[272] = "A"
    tags[34665] = {36867:"2024:04:04 11:04:05",41993:0}
    fields = {k:0 for k in KEY_SLIDERS}
    fields.update(Temperature=5400, Saturation=-5, RawFileName="Test.ARW")
    def write():
        attributes = " ".join(f'crs:{k}="{v}"' for k,v in fields.items())
        xml = f'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" {attributes}/></rdf:RDF>'
        Image.new("RGB",(64,64)).save(name,exif=tags,xmp=xml.encode())
    write()
    signals = {"camera":"A","captured_at":"2024-04-04T11:04:05.78"}
    assert read_final(name,raw,signals)["Saturation"] == -5
    for wrong in [{"camera":"B"},{"captured_at":"2024-04-04T11:04:06"}]:
        with pytest.raises(ValueError):
            read_final(name,raw,{**signals, **wrong})
    with pytest.raises(ValueError):
        read_final(name,Path("other.arw"),signals)
    fields["Temperature"]="nan"
    write()
    with pytest.raises(ValueError):
        read_final(name,raw,signals)
