import numpy as np
import pytest

from aos_engine import camera_finish as lens, calibrated_portrait as profile
from aos_engine import portrait_brush as brush, portrait_benchmark as benchmark
from aos_engine.xmp import read_lightroom_sidecar, write_native_finish

TEXT = ('<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
        '<rdf:Description crs:Exposure2012="+0.30" crs:Texture="-20"/></rdf:RDF>')


@pytest.mark.parametrize("orientation", range(1, 9))
def test_sensor_brush_roundtrip(orientation, tmp_path):
    taps = [('Face', [(.17,.62)], .055, .21), ('Subject', [(.3,.1),(.61,.18)], .031, -.1)]
    matrix = np.zeros((lens.SIZE, 3)).tolist()
    doc = profile.packet(TEXT, {'Exposure2012': .75}, matrix, taps, orientation)
    assert 'Mask/Paint' in doc and 'Mask/Image' not in doc
    assert 'LensProfileEnable="1"' in doc and 'AutoLateralCA="1"' in doc
    p = tmp_path/'test.xmp'
    p.write_text(doc)
    native = read_lightroom_sidecar(p, source_orientation=orientation, include_detail=True)['native_finish']
    assert native['optics'] == matrix
    for a, b in zip(native['light_brushes'], taps, strict=True):
        assert a[0] == b[0]
        np.testing.assert_allclose(a[1], b[1])
        np.testing.assert_allclose(a[2:], b[2:])
    assert not brush.read(doc.replace('MaskActive="true"', 'MaskActive="false"'), orientation)
    assert 'native_finish' not in read_lightroom_sidecar(p)
    reissued = write_native_finish(doc, [dict(source="xmp", native_finish=native)], 1)
    p.write_text(reissued.replace('LensProfileEnable="1"', 'LensProfileEnable="0"'))
    assert "optics" not in read_lightroom_sidecar(p, include_detail=True)['native_finish']
    with pytest.raises(ValueError, match='preserved'):
        profile.packet(doc, {}, matrix, taps, orientation)


def test_invalid_mask_and_region_clipping():
    for x in [0., 1.5, np.nan]:
        with pytest.raises(ValueError):
            brush.write(TEXT, [('Subject', [(x,.5)], .02, .2)], 1)
    image = np.full((125,175,3),.5,np.float32)
    painted = brush.apply(image, [('Face',[(.5,.5)],.15,-.2)])
    assert painted[62,87,0] < .5 and painted[3,3,0] == .5
    assert np.all(image == .5)


def test_lens_registration_and_fallback():
    im = np.full((202,300,3),.42,np.float32)
    coeff = np.zeros((lens.SIZE,3))
    coeff[8,:] = .14
    out = lens.apply(im, coeff.tolist())
    assert out[0,0,0] > .55 and abs(out[100,150,0]-.42)<.0001
    np.testing.assert_allclose(np.rot90(out),lens.apply(np.rot90(im),coeff.tolist()),atol=1.e-6)
    assert lens.freeze({}, {'camera':'unknown'}, {}) is None
    coeff[0,0]=np.inf
    assert lens.apply(im, coeff.tolist()) is im


def test_robust_optical_fit():
    rng = np.random.default_rng(4)
    frame = dict(camera='x', lens='y', aperture=2)
    v = dict(Temperature=5500, Tint=0, Contrast2012=45, Exposure2012=1)
    pairs = []
    for _ in range(16):
        rgb = rng.uniform(.15,.7,(150,3))
        radius = rng.uniform(0.,1.,150)
        pairs.append((frame,v,rgb,radius,rgb+.12*radius[:,None]))
    model = lens.fit(pairs)
    fit = lens.freeze(model,frame,v)
    assert lens.freeze(model,dict(frame,lens='z'),v) is None
    assert lens.valid(fit)
    assert np.abs(lens.basis(rgb,radius) @ fit-.12*radius[:,None]).mean()<.004


def test_settings_model_and_fold_guard():
    with pytest.raises(ValueError):
        profile.fit([dict(vector=np.ones(10),target=dict.fromkeys(profile.DYNAMIC,0),shoot=1)])
    t = dict.fromkeys(profile.DYNAMIC+profile.STYLE,0)
    t.update(Vibrance=5, Saturation=-5, Temperature=5000, Texture=-10)
    rows = [dict(vector=np.array([0,5000,0,0,0,0,0,0,i]),target=t,shoot=i%3)for i in range(30)]
    model = profile.fit(rows)
    assert profile.predict(model,rows[0]['vector'])==t


def test_benchmark_guards_and_weighting(tmp_path):
    a,b = [tmp_path/name for name in ['a','b']]
    a.write_bytes(b'one')
    b.write_bytes(b'two')
    with pytest.raises(ValueError):
        benchmark.validate_split([benchmark.digest(a)],[],[benchmark.digest(a)])
    with pytest.raises(ValueError):
        benchmark.validate_split([benchmark.digest(b)]*2,[],[])
    lock = tmp_path/'lock'
    obj = benchmark.write_lock(lock,a,[(a,b),(b,a)],[],[])
    with pytest.raises(FileExistsError):
        benchmark.write_lock(lock,a,[(a,b)],[],[])
    with pytest.raises(ValueError):
        benchmark.compare(obj,{})
    proof = {}
    for i,row in enumerate(obj['predictions']):
        ref=np.zeros((5+i*50,3))
        proof[row['raw']]=dict(xmp=row['xmp'],D=ref,C=ref+[i,0,0],V=ref+[1,0,0])
    assert benchmark.compare(obj,proof)==dict(frames=2,improved=1,worse=0,baseline=1.,candidate=.5)
    proof[benchmark.digest(b)]['xmp']='changed'
    with pytest.raises(ValueError,match="changed"):
        benchmark.compare(obj,proof)


def test_scene_metering_with_no_faces():
    values = dict.fromkeys(profile.DYNAMIC + profile.STYLE, 0)
    values.update(Temperature=5500, Exposure2012=.5)
    frame = dict(camera="ILCE-7M3", as_shot_temp=5300, aperture=1.8)
    rgb = np.full((64, 96, 3), .21, dtype=np.float32)
    features = profile.scene(frame, rgb, [], values)
    np.testing.assert_allclose(features[:len(profile.DYNAMIC)],
                               [values[k] for k in profile.DYNAMIC])
    assert np.isfinite(features).all() and features[-2] == 0
