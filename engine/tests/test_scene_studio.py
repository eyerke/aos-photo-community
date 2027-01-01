"""Isolated scene and Lightroom round trips. No personal profiles or images."""
import json
from pathlib import Path
import sqlite3
import time

from fastapi.testclient import TestClient
import pytest

from aos_engine import scene_studio as studio, scene_feedback as fb, xmp
from aos_engine.api import create_app
from aos_engine.portrait_benchmark import digest
from aos_engine.portrait_desk import _sidecar
from test_portrait_desk import desk, cast
from test_portrait_lightroom import batch, run, snapshot


@pytest.fixture
def scene(batch, monkeypatch):
    desk, key, folder, _ = batch
    path = folder/"Review.json"
    data = json.loads(path.read_text())
    for i, row in enumerate(data['records']):
        row['time'] = f"2026-01-01T12:00:0{i}"
        row['exposure'] = 1.25
    path.write_text(json.dumps(data))
    monkeypatch.setattr(studio, "study", lambda *args: {"face": [50, 1, 2], "clip": 0.0})
    return batch


def test_groups_camera_time_light_and_cap(scene):
    desk, key, *_ = scene
    rows = desk.open(key)['records']
    assert studio.groups(rows[::-1]) == [rows]
    for name, value in [('camera','B'),('scene','flash'),('time',None),('temperature',7500),
                        ('exposure',-1),('time','2026-01-01T12:01:20')]:
        assert len(studio.groups([*rows[:3],dict(rows[3],**{name:value})])) == 2
    assert list(map(len, studio.groups(rows*5))) == [18,2]


def test_adapt_face_light_and_headroom():
    a = dict(face=[50,3,4], clip=.01, color=[3,4], light=50)
    m = dict(Temperature=400, Exposure2012=.25, Tint=10, Texture=-10)
    b = studio.adapt(a,dict(a,face=[43,2,1]),m)
    assert .25 < b['Exposure2012'] <= .4 and b['Temperature'] > 400 and b['Texture']==-10
    assert studio.adapt(a,dict(a,clip=.5),m)['Exposure2012'] < .1
    for face in (None,[80,3,4],[50,18,28]):
        assert studio.adapt(a,dict(a,face=face),m)=={}
    assert studio.adapt(dict(a,face=None),dict(a,face=None),m)==m


@pytest.mark.parametrize("moves",[{"CropLeft":.1},{"Exposure2012":2.01},{"Exposure2012":float('nan')},
                                  {"Exposure2012":float('inf')}])
def test_bounds(scene, moves):
    packet = (scene[2]/'XMP/+photo0.xmp').read_bytes()
    with pytest.raises(ValueError):
        studio.adjust(packet, moves)


def test_preserves_non_global_and_caps():
    packet = xmp.render_xmp(dict(Exposure2012=4.9, Texture=-10, CropAngle=-1.25),
                            {"rating":4}, "example", "prediction")
    data, steps = studio.adjust(packet.encode(),dict(Exposure2012=.5,Texture=-6))
    assert steps == {"Exposure2012":.1,"Texture":-6}
    original = xmp._properties(packet)
    edited = xmp._properties(data.decode())
    assert ('aos','PredictionId') not in edited
    for key in original:
        if key[1] not in {"Exposure2012","Texture","PredictionId","StylePreset"}:
            assert edited[key]==original[key]
    assert studio.adjust(data,{"Exposure2012":1})==(data,{})


def test_save_protects_decisions_and_profile_score(scene):
    desk,key,folder,src=scene
    for n,v in enumerate(('adjust','keep','skip')):
        cast(desk,key,n,v)
    old=desk.open(key)
    before=(snapshot(folder), snapshot(src), snapshot(folder/'XMP'), desk.summary()['profiles'])
    a,b,c,d=[r['raw'] for r in old['records']]
    change={"Exposure2012":.3}
    edits=studio.plan(desk,key,a,change)
    assert edits=={a:change,d:change}
    for locked in (b,c):
        with pytest.raises(ValueError):
            studio.plan(desk,key,locked,change)
        with pytest.raises(ValueError):
            studio.save(desk,key,old['revision'],{locked:change})
    out=studio.save(desk,key,old['revision'],edits)
    branch=desk.open(out['key'])
    assert branch['parent']==key and branch['changed']==2
    assert [r['vote'] for r in branch['records']]==['','keep','skip','']
    for old_row,row in zip(old["records"],branch["records"],strict=True):
        assert (old_row['xmp']!=row['xmp'])==(row['raw'] in edits)
        assert studio.settings(_sidecar(desk.folder(out["key"]),row).read_bytes())['Exposure2012']==row['exposure']
    cast(desk,out['key'],0,'keep')
    assert desk.open(key)==old and before==(snapshot(folder),snapshot(src),snapshot(folder/'XMP'),desk.summary()['profiles'])


def test_wrong_raw_and_stale_previews_do_not_publish(scene):
    desk,key,folder,src=scene
    r=desk.open(key)
    change={r['records'][0]['raw']:{"Exposure2012":.1}}
    stamps=studio.identities(desk,key,change)
    (src/'+photo0.xmp').write_bytes(b'new')
    with pytest.raises(ValueError,match='expired'):
        studio.save(desk,key,r['revision'],change,stamps)
    (src/'+photo0.ARW').write_bytes(b'other original')
    with pytest.raises(ValueError,match='original'):
        studio.save(desk,key,r['revision'],change)
    assert list(desk.folders())==[(key,folder)]


def test_sidecar_return_explicit_receipt_and_read_only(scene):
    desk,key,_,src=scene
    rev=desk.open(key)['revision']
    with pytest.raises(ValueError):
        fb.scan(desk,key,rev)
    export=run(scene)
    path=src/'+photo1.XMP'
    path.write_bytes(studio.adjust(path.read_bytes(),dict(Exposure2012=.4))[0])
    (src/'+photo2.xmp').write_bytes(b'broken')
    (src/'+photo3.xmp').unlink()
    before=snapshot(src)
    result=fb.scan(desk,key,rev)
    assert result['skipped']==2 and result['receipt']==export['id']
    assert result['changed']==[dict(raw=desk.open(key)['records'][1]['raw'],values={'Exposure2012':.4})]
    assert snapshot(src)==before
    (src/'+photo0.ARW').write_bytes(b'replaced')
    with pytest.raises(ValueError,match="Original changed"):
        fb.scan(desk,key,rev)


def test_catalog_takes_only_closed_exact_unique_masters(scene):
    desk,key,_,src=scene
    run(scene)
    catalog=src.parent/'Example.lrcat'
    db=sqlite3.connect(catalog)
    db.executescript("""
        CREATE TABLE AgLibraryRootFolder(id_local,absolutePath);
        CREATE TABLE AgLibraryFolder(id_local,rootFolder,pathFromRoot);
        CREATE TABLE AgLibraryFile(id_local,folder,baseName,extension);
        CREATE TABLE Adobe_images(id_local,rating,pick,rootFile,masterImage);
        CREATE TABLE Adobe_imageDevelopSettings(image,text);
        INSERT INTO AgLibraryFolder VALUES (1,1,''),(2,1,'other/');
        INSERT INTO AgLibraryFile VALUES (1,1,'+photo0','ARW'),(2,2,'+photo1','ARW'),
                                          (3,1,'+photo2','ARW'),(4,1,'+photo3','ARW');
        INSERT INTO Adobe_images VALUES (1,5,0,1,NULL),(2,5,0,2,NULL),(3,5,0,3,1),
                                        (4,5,0,4,NULL),(5,5,0,4,NULL);
        INSERT INTO Adobe_imageDevelopSettings VALUES (1,'s = { Exposure2012 = 1.5 }');
    """)
    db.execute("INSERT INTO AgLibraryRootFolder VALUES (1,?)",(str(src),))
    db.commit()
    db.close()
    before=digest(catalog)
    rev=desk.open(key)['revision']
    report=fb.scan(desk,key,rev,str(catalog))
    assert report['skipped']==3 and report['changed'][0]['values']==dict(Exposure2012=.25)
    Path(str(catalog)+'.lock').touch()
    with pytest.raises(fb.CatalogError):
        fb.scan(desk,key,rev,str(catalog))
    assert digest(catalog)==before


def samples(values):
    return [dict(camera="A",scene="ambient",group=i,values=dict(Exposure2012=v)) for i,v in enumerate(values)]


def test_learning_requires_separate_scenes_and_improvement():
    # A lower average across three validation scenes can mask a bad reversal.
    assert not fb.learn(samples([.4]*11+[-.15]))
    assert not fb.learn(samples([.4]*11+[0]))
    rows=samples([.4]*8)
    assert not fb.learn(rows[:6]*40)
    assert not fb.learn(samples([.4]*6+[-.4,.4]))
    assert not fb.learn(samples([.4,.4,0,.4,.4,0,.4,.4]))
    assert not fb.learn(rows[:6]+[dict(r,camera="B") for r in rows[-2:]])
    item,=fb.learn(rows+[rows[0]]*80)
    assert item['improved']==2
    assert item['trained']==6 and item['held']==2 and 0<item['change']<.4 and item['after']<item['before']


def test_authenticated_endpoints_subset_replay_and_trial(scene,monkeypatch):
    desk,key,folder,src=scene
    root=desk.archive.parent
    monkeypatch.setenv('AOS_DATA_DIR',str(root))
    monkeypatch.setenv('AOS_ENGINE_TOKEN','local')
    client=TestClient(create_app(root))
    base=f'/portraits/{key}/scenes'
    r=desk.open(key)
    rev={'revision':r['revision']}
    assert client.get(base).status_code==401
    client.headers['Authorization']='Bearer local'
    assert len(client.get(base).json()['groups'])==1
    def post(route, **args):
        return client.post(base+'/'+route,json={**rev,**args})
    a,b,*_=[v['raw'] for v in r['records']]
    assert post("feedback").status_code==409
    assert post("match",raw=a,moves={"Exposure2012":.1},revision="old").status_code==409
    result=post("match",raw=a,moves={"Exposure2012":.1}).json()
    token=result["token"]
    for invalid in ([a,a],[a,"unknown"]):
        assert post("save",selected=invalid,token=token).status_code==409
    assert post("save",selected=[b],token=token).json()["changed"]==1
    assert post("save",selected=[b],token=token).status_code==409
    token=post("match",raw=a,moves={"Exposure2012":.1}).json()["token"]
    cast(desk,key,0,"skip")
    assert post("save",selected=[a],token=token).status_code==409
    rev['revision']=desk.open(key)['revision']
    receipt=run(scene)
    offer=fb.learn(samples([.3]*8))[0]
    monkeypatch.setattr(fb,"scan",lambda *args:dict(receipt=receipt['id'],offers=[offer],input='XMP'))
    job=post("feedback").json()['job_id']
    for _ in range(100):
        if client.get('/jobs/'+job).json()['status']=='done':
            break
        time.sleep(.02)
    assert post("trial",job=job,index=1).status_code==409
    saved=post("trial",job=job,index=0).json()
    assert saved["input"]=="XMP"
    assert {k:saved[k] for k in offer}==offer
    assert client.get(base).json()['lessons']==[saved]
    assert desk.open(key)['revision']==rev['revision']
    run(scene,restore=receipt['id'])
    assert post("trial",job=job,index=0).status_code==409

def test_no_preference_from_manually_restored_backup(scene):
    desk,key,_,src=scene
    before=src/'+photo1.XMP'
    original=xmp.render_xmp({'Exposure2012':.66},{},'older','123').encode()
    before.write_bytes(original)
    out=run(scene)
    if out['state']=='confirm':
        run(scene,confirm=out['token'])
    before.write_bytes(original)
    report=fb.scan(desk,key,desk.open(key)['revision'])
    assert report['skipped']==1 and not report['changed']


def test_single_frame_never_needs_its_neighbors(scene,monkeypatch):
    desk,key,folder,_=scene
    path=folder/'Review.json'
    manifest=json.loads(path.read_text())
    manifest['records'][0]['time']=None
    path.write_text(json.dumps(manifest))
    monkeypatch.setattr(studio,'study',lambda *_:pytest.fail('single frame should not be matched'))
    raw=desk.open(key)['records'][0]['raw']
    assert studio.plan(desk,key,raw,{'Exposure2012':.1})=={raw:{'Exposure2012':.1}}
