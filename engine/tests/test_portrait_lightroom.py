"""Exercise actual files, crash recovery and the authenticated handoff job."""
import errno
import json
import time
from xml.etree import ElementTree as ET

from fastapi.testclient import TestClient
import pytest

from aos_engine import portrait_lightroom as lr, xmp
from aos_engine.api import create_app
from aos_engine.portrait_benchmark import digest
from aos_engine.portrait_desk import PortraitDesk
from test_portrait_desk import desk, cast

ORIGINAL = b'''<x:xmpmeta xmlns:x="adobe:ns:meta/">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="5" xmp:Label="Red"/>
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:subject><rdf:Bag><rdf:li>Family</rdf:li></rdf:Bag></dc:subject>
</rdf:Description></rdf:RDF></x:xmpmeta>'''


@pytest.fixture
def batch(desk):
    key, folder = next(desk.folders())
    source = desk.archive.parent / 'raw'
    manifest = folder/'Review.json'
    data = json.loads(manifest.read_text())
    for i, r in enumerate(data['records']):
        p = folder/'XMP'/f'+photo{i}.xmp'
        p.write_text(xmp.render_xmp({'Exposure2012':1.25}, {}, 'test', str(i)))
        r['xmp'] = digest(p)
    manifest.write_text(json.dumps(data))
    desk.connect(key,source)
    (source/'+photo1.XMP').write_bytes(ORIGINAL)
    (source/'other.xmp').write_bytes(b'not part of this shoot')
    return desk, key, folder, source


def run(batch, **kwargs):
    desk, key, _, _ = batch
    return lr.run(desk, key, desk.open(key)['revision'], **kwargs)


def snapshot(path):
    return {p.name:p.read_bytes() for p in path.iterdir() if p.is_file()}


def test_all_no_approval_preserves_metadata_case_and_undo(batch):
    desk,key,folder,src = batch
    cast(desk,key,0,'skip')
    cast(desk,key,2,'adjust')
    before, source, edits = desk.open(key), snapshot(src), snapshot(folder/'XMP')
    (src / '+photo3.xmp').write_bytes(edits['+photo3.xmp'])
    source = snapshot(src)
    result = run(batch)
    assert result['state']=='ready' and result['total']==4 and result['backed']==1 and result['unchanged']==1
    assert (src/'+photo0.xmp').read_bytes()==edits['+photo0.xmp']
    assert (src/'+photo2.xmp').read_bytes()==edits['+photo2.xmp']
    merged=ET.parse(src/'+photo1.XMP')
    desc=merged.find('.//{*}Description')
    assert desc.get(xmp._q('xmp','Rating'))=='5' and desc.get(xmp._q('xmp','Label'))=='Red'
    assert merged.find('.//{*}li').text=='Family'
    assert float(desc.get(xmp._q('crs','Exposure2012')))==1.25
    assert lr.reveal(desk,key,False)==src
    assert snapshot(lr.reveal(desk,key,True))=={'+photo1.XMP':ORIGINAL}
    assert run(batch)==result
    assert lr.status(PortraitDesk(desk.archive.parent),key)==result
    assert run(batch, restore=result['id'])['state']=='restored'
    assert snapshot(src)==source and snapshot(folder/'XMP')==edits and desk.open(key)==before
    assert lr.status(desk,key) is None


def test_existing_develop_requires_batch_consent_bound_to_current_files(batch):
    desk,key,folder,src=batch
    side=src/'+photo2.xmp'
    side.write_text(xmp.apply_develop(ORIGINAL.decode(),{'Exposure2012':-1}))
    before=snapshot(src)
    check=run(batch)
    assert check['state']=='confirm' and check['conflicts']==1 and snapshot(src)==before
    assert not (folder/'Lightroom.json').exists()
    side.write_text(xmp.apply_develop(ORIGINAL.decode(),{'Exposure2012':-.5}))
    next_check=run(batch,confirm=check['token'])
    assert next_check['state']=='confirm' and next_check['token']!=check['token']
    before=snapshot(src)
    result=run(batch,confirm=next_check['token'])
    assert result['backed']==2 and result['state']=='ready'
    assert snapshot(lr.reveal(desk,key,True))[side.name]==before[side.name]
    run(batch, restore=result['id'])
    assert snapshot(src)==before


@pytest.mark.parametrize('fault',['missing','raw','prediction','link','xml','acr','alias','disk','revision'])
def test_preflight_is_all_or_nothing(batch,fault,monkeypatch):
    desk,key,folder,src=batch
    rev=desk.open(key)['revision']
    raw=src/'+photo3.ARW'
    side=src/'+photo3.xmp'
    if fault=='missing':raw.unlink()
    if fault=='raw':raw.write_bytes(b'other camera')
    if fault=='prediction':(folder/'XMP'/side.name).write_text('damaged')
    if fault=='link':side.symlink_to(src/'other.xmp')
    if fault=='xml':side.write_bytes(b'broken XMP')
    if fault=='acr':side.with_suffix('.acr').touch()
    if fault=='alias':raw.unlink();raw.symlink_to(src/'+photo2.ARW')
    if fault=='disk':
        usage=lr.shutil.disk_usage(src)
        monkeypatch.setattr(lr.shutil,'disk_usage',lambda p: usage._replace(free=1))
    if fault=='revision':cast(desk,key,1,'keep')
    before=snapshot(src)
    with pytest.raises(ValueError):lr.run(desk,key,rev)
    assert snapshot(src)==before and not (folder/'Lightroom.json').exists()


@pytest.mark.parametrize('fault',['later','missing','corrupt','receipt'])
def test_restore_preflights_all_newer_files_and_backup(batch,fault):
    desk,key,folder,src=batch
    result=run(batch)
    if fault=='later':(src/'+photo3.xmp').write_bytes(b'newer Lightroom work')
    if fault=='missing':(src/'+photo3.xmp').unlink()
    if fault=='corrupt':(lr.reveal(desk,key,True)/'+photo1.XMP').write_bytes(b'changed')
    if fault=='receipt':result['id']='f'*32
    before=snapshot(src)
    with pytest.raises(ValueError):run(batch,restore=result['id'])
    assert snapshot(src)==before


def test_failed_mid_publish_rolls_back_and_retries(batch,monkeypatch):
    _,_,_,src=batch
    before=snapshot(src)
    publish=lr._publish
    def fail(temp,target,data):
        if target.name=='+photo2.xmp':
            raise OSError('unavailable')
        publish(temp,target,data)
    with monkeypatch.context() as m:
        m.setattr(lr,'_publish',fail)
        with pytest.raises(lr.HandoffError,match='restored'):run(batch)
    assert snapshot(src)==before and all(p.is_file() for p in src.iterdir())
    assert run(batch)['state']=='ready'


def test_recover_on_restart_after_interrupted_write(batch,monkeypatch):
    desk,key,folder,src=batch
    before=snapshot(src)
    publish=lr._publish
    def stop(temp,target,data):
        if target.name=='+photo1.XMP':raise SystemExit()
        publish(temp,target,data)
    with monkeypatch.context() as m:
        m.setattr(lr,'_publish',stop)
        with pytest.raises(SystemExit):run(batch)
    reopened=PortraitDesk(desk.archive.parent)
    state=lr.status(reopened,key)
    assert state['state']=='interrupted'
    with pytest.raises(lr.HandoffError,match='interrupted'):run(batch)
    run((reopened,key,folder,src),restore=state['id'])
    assert snapshot(src)==before


def test_external_volume_without_exclusive_rename(batch,monkeypatch):
    def unsupported(*args):raise OSError(errno.ENOTSUP,'unsupported')
    monkeypatch.setattr(lr,'_move',unsupported)
    original=snapshot(batch[-1])
    result=run(batch)
    run(batch,restore=result['id'])
    assert snapshot(batch[-1])==original


def test_authenticated_async_export_and_restore(batch,monkeypatch):
    desk,key,_,src=batch
    root=desk.archive.parent
    monkeypatch.setenv('AOS_DATA_DIR',str(root))
    monkeypatch.setenv('AOS_ENGINE_TOKEN','test-local')
    client=TestClient(create_app(root))
    path=f'/portraits/{key}'
    body={'revision':desk.open(key)['revision']}
    assert client.post(path+'/lightroom',json=body).status_code==401
    assert client.post(path+'/lightroom/show').status_code==401
    client.headers['Authorization']='Bearer test-local'
    assert client.post(path+'/lightroom',json={'revision':'stale'}).status_code==409
    def post(data):
        job=client.post(path+'/lightroom',json=data).json()['job_id']
        for _ in range(250):
            state=client.get('/jobs/'+job).json()
            if state['status']!='running':break
            time.sleep(.02)
        assert state['status']=='done',state.get('error')
        return state['result']
    original=snapshot(src)
    result=post(body)
    assert client.get(path).json()['lightroom']==result
    assert post(dict(body,restore=result['id']))['state']=='restored'
    assert snapshot(src)==original


def test_external_writer_wins_during_publish(batch,monkeypatch):
    desk,key,_,src=batch
    original=lr._publish
    def race(temp,target,data):
        if target.name=='+photo2.xmp':
            target.write_bytes(b'new client edit')
        original(temp,target,data)
    monkeypatch.setattr(lr,'_publish',race)
    with pytest.raises(lr.HandoffError):run(batch)
    assert (src/'+photo2.xmp').read_bytes()==b'new client edit'
    assert (src/'+photo1.XMP').read_bytes()==ORIGINAL
    assert not (src/'+photo0.xmp').exists()
    assert lr.status(desk,key)['state']=='interrupted'


def test_receipt_tamper_never_removes_a_sidecar(batch):
    desk,key,folder,src=batch
    result=run(batch)
    previous=snapshot(src)
    receipt=folder/'Lightroom.json'
    log=json.loads(receipt.read_text())
    log['receipt']['items'][1]['before']=None
    receipt.write_text(json.dumps(log))
    with pytest.raises(lr.HandoffError):run(batch,restore=result['id'])
    assert snapshot(src)==previous
