import base64
import io
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from aos_photo import finish

AUTH = {"Authorization": "Bearer test-token"}
URL = "/frames/sample/finish"


@pytest.fixture()
def photo(client, monkeypatch):
    engine = client.app.state.engine
    rgb = np.full((100,160,3), .6, dtype=np.float32)
    rgb[48:52,78:82] = 0
    monkeypatch.setattr(engine,"get_frame",lambda _: dict(filename="portrait.ARW"))
    monkeypatch.setattr(finish,"_render_developed",lambda *_: rgb)
    return rgb


def request(client, **fields):
    return client.post(URL, headers=AUTH, json=fields)


def test_stroke_is_local_and_does_not_modify_source():
    rgb = np.full((100,160,3),140,np.uint8)
    rgb[48:52,78:82] = 0
    changed = finish.erase(rgb,[finish.Stroke(points=[(.48,.5),(.52,.5)],radius=.04)])
    assert changed[50,80].min()>130
    assert not rgb[50,80].any()
    np.testing.assert_array_equal(rgb[:45],changed[:45])


def test_copy_matches_preview_preserves_existing_and_blocks_stale_save(client, photo, monkeypatch):
    assert client.post(URL,json={}).status_code==401
    rev = request(client).json()["revision"]
    monkeypatch.setattr(finish,"foreground",lambda rgb: np.pad(np.full((80,140),255,np.uint8),10))
    opts = dict(revision=rev,cutout=True,double=True,strokes=[dict(points=[[.5,.5]],radius=.05)])
    preview = request(client,**opts).json()
    expected = Image.open(io.BytesIO(base64.b64decode(preview["preview"])))
    assert expected.mode=="RGBA" and expected.size==(320,200)
    assert expected.getpixel((0,0))[3]==0 and expected.getpixel((160,100))[3]==255
    paths = []
    for _ in range(2):
        result = request(client,save=True,**opts).json()
        path = Path(result["folder"])/result["filename"]
        assert path not in paths
        paths.append(path)
        with Image.open(path) as saved:
            assert saved.info["icc_profile"] and not saved.getexif()
            np.testing.assert_array_equal(saved, expected)
    photo[0,0]=0
    assert request(client,save=True,**opts).status_code==409
    assert set(paths[0].parent.iterdir())==set(paths)


def test_bad_masks_missing_vision_and_save_failure(client, photo, monkeypatch):
    rev = request(client).json()["revision"]
    for point in ([1.1,.2],[-.01,.5],["nan",.1]):
        assert request(client,revision=rev,strokes=[dict(radius=.04,points=[point])]).status_code==422
    assert request(client,revision=rev,save=True).status_code==422
    assert request(client,revision=rev,double=True,path="arbitrary").status_code==422
    monkeypatch.setattr(finish,"_vision",lambda:None)
    assert request(client,revision=rev,cutout=True).status_code==503
    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr(finish,"publish_unique",fail)
    assert request(client,revision=rev,save=True,double=True).status_code==422
    assert not list((client.app.state.engine.root/"exports"/"Finished").iterdir())


def test_restore_and_hide_preserve_visible_rgb_and_strip_hidden_pixels(monkeypatch):
    rgb = np.full((200,300,3), 123, np.uint8)
    monkeypatch.setattr(finish,"foreground",lambda rgb:np.zeros(rgb.shape[:2],np.uint8))
    recipe = finish.Recipe(cutout=True,strokes=[
        dict(mode="restore",radius=.09,points=[(.25,.5),(.75,.5)]),
        dict(mode="hide",radius=.04,points=[(.5,.5)])])
    out = np.asarray(finish.finish(rgb,recipe))
    visible = out[:,:,3] > 0
    np.testing.assert_array_equal(out[visible,:3],rgb[visible])
    assert not out[~visible,:3].any()
    assert out[100,95,3]==255 and out[100,150,3]==0
    assert np.any((out[:,:,3]>0)&(out[:,:,3]<255))
    with pytest.raises(ValueError):
        finish.Recipe(strokes=recipe.strokes)


def test_cleanup_and_layered_copy_review(client, photo):
    from psd_tools import PSDImage
    from psd_tools.constants import Resource
    rev=request(client).json()["revision"]
    params=dict(revision=rev,layered=True,noise=52,strokes=[dict(points=[[.5,.5]],radius=.055)])
    proof=request(client,**params).json()
    assert request(client,**params,save=True).status_code==409
    assert request(client,**dict(params,noise=90),save=True,reviewed=proof['reviewed']).status_code==409
    payload=request(client,**params,save=True,reviewed=proof['reviewed']).json()
    psd=PSDImage.open(Path(payload['folder'])/payload['filename'])
    assert psd.image_resources[Resource.ICC_PROFILE].data
    assert [l.name for l in psd]==["Studio edit","Noise reduction 52%","Spot cleanup"]
    merged=psd.topil(apply_icc=False)
    expected=Image.open(io.BytesIO(base64.b64decode(proof["preview"])))
    np.testing.assert_array_equal(merged,expected)
    visible=psd[1].topil(apply_icc=False).convert("RGB")
    layer=psd[2].topil(apply_icc=False)
    visible.paste(layer,(psd[2].left,psd[2].top),layer)
    np.testing.assert_array_equal(visible,expected)


def test_noise_edge_preservation_and_dust():
    from aos_photo.cleanup import denoise,dust_candidates
    rng=np.random.default_rng(92)
    rgb=rng.normal(70,8,(1100,600,3))
    rgb[:,300:]+=110
    rgb=rgb.astype(np.uint8)
    clean=denoise(rgb,75)
    assert clean[:,:280].std()<rgb[:,:280].std()*.7
    assert clean[:,300].mean()-clean[:,299].mean()>100
    np.testing.assert_array_equal(clean[506:518],denoise(rgb[456:564],75)[50:62])
    assert not dust_candidates(np.full_like(clean,140))
    field=np.full_like(clean,140)
    finish.cv2.circle(field,(182,462),6,(90,90,90),-1)
    field[:,410:]=72
    spots=dust_candidates(field)
    assert len(spots)==1 and abs(spots[0]["x"]-.304)<.005 and abs(spots[0]["y"]-.42)<.005


def test_filter_mix_and_skin_are_scoped(monkeypatch):
    from aos_photo.cleanup import filtered,soften
    from aos_engine import local_masks
    rgb=np.full((240,300,3),(182,143,100),np.uint8)
    for name in ("matte","noir","amber","slate","punch"):
        full=filtered(rgb,name,100)
        assert not np.array_equal(full,rgb)
        np.testing.assert_allclose(filtered(rgb,name,50),(full.astype(float)+rgb)/2,atol=1)
    monkeypatch.setattr(local_masks,"detect_mask_faces",lambda _:[])
    with pytest.raises(ValueError):
        soften(rgb,50)
    monkeypatch.setattr(local_masks,"detect_mask_faces",lambda _:[{"bbox":[.25,.2,.5,.6]}])
    monkeypatch.setattr(local_masks,"skin_mask",lambda *a:np.ones((240,300),np.float32))
    rgb[::2]+=8
    out=soften(rgb,90)
    np.testing.assert_array_equal(out[:45],rgb[:45])
    np.testing.assert_array_equal(out[100,120],rgb[100,120])
    assert not np.array_equal(out,rgb)
