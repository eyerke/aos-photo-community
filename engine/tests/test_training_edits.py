import shutil

import pytest

from aos_engine import catalog_style, personal_style, training_edits, xmp
from aos_engine.personal_develop import TARGETS
from test_catalog_style import make_catalog
from test_personal_style import XMP, _sample_raw


def packet(attrs, body=""):
    return f"""<rdf:RDF xmlns:rdf="{xmp.NAMESPACES['rdf']}" xmlns:crs="{xmp.NAMESPACES['crs']}">
    <rdf:Description {attrs}>{body}</rdf:Description></rdf:RDF>"""


def test_catalog_xmp_normalized_equivalence():
    curve = '<crs:ToneCurvePV2012><rdf:Seq><rdf:li>0, 0</rdf:li><rdf:li>255, 249</rdf:li></rdf:Seq></crs:ToneCurvePV2012>'
    mask = '<crs:MaskGroupBasedCorrections><rdf:Seq><rdf:li crs:Exposure2012="3"/></rdf:Seq></crs:MaskGroupBasedCorrections>'
    props = dict(Exposure2012=0, Clarity2012=-8, Texture=-15, CropAngle=.8, GrainAmount=20, HasCrop=True)
    sidecar = training_edits.from_xmp(packet(' '.join(f'crs:{k}="{v}"' for k,v in props.items()), curve+mask))
    catalog = training_edits.from_catalog("""s = { Exposure2012 = 0, Clarity2012 = -8, Texture = -15,
        CropAngle = .8, HasCrop = true, GrainAmount = 20, ToneCurvePV2012 = { 0, 0, 255, 249, },
        MaskGroupBasedCorrections = { Exposure2012 = 3, }, }""")
    assert sidecar == catalog
    assert catalog.local_adjustments and catalog.values["Exposure2012"] == 0
    assert catalog.finish["curves"]["ToneCurvePV2012"] == ["0, 0", "255, 249"]


@pytest.mark.parametrize("attr", ['crs:PresetType="Normal"', 'crs:ConvertToGrayscale="True"',
    'crs:HasSettings="False"', 'crs:Texture="-101"', 'crs:Tint="nan"', 'crs:Temperature="999999"'])
def test_ineligible_input(attr):
    with pytest.raises(ValueError):
        training_edits.from_xmp(packet('crs:Exposure2012=".4" '+attr))


def test_missing_and_as_shot_wb():
    a = training_edits.from_catalog('s = { Exposure2012 = 0.3, WhiteBalance = "Custom", CustomTemperature = 5400, CustomTint = 0 }')
    assert a.values["Temperature"] == 5400 and a.values["Tint"] == 0
    b = training_edits.from_xmp(packet('crs:WhiteBalance="As Shot" crs:Temperature="5000" crs:Tint="3" crs:Exposure2012=".3"'))
    assert b.values == {"Exposure2012": .3}
    for text in ("<!DOCTYPE x>"+packet('crs:Exposure2012=".2"'), packet('crs:Exposure2012="0"'), packet('')):
        with pytest.raises(ValueError):
            training_edits.from_xmp(text)


def test_holdout_reserves_unlabeled_copies_and_duplicate_bytes(tmp_path, monkeypatch):
    root = tmp_path/"shoots"
    held = root/"held"
    held.mkdir(parents=True)
    monkeypatch.setattr(personal_style, "_features", lambda *args: ([0.]*16, {}, 5100, 1., True))
    for path, data in [(held/"a", b"one"), (held/"b", b"two"), (root/"renamed", b"one"),
                       (root/"copy", b"two"), (root/"other", b"three"), (root/"again", b"three")]:
        path.with_suffix(".ARW").write_bytes(data)
        if path.name != "b":
            path.with_suffix(".xmp").write_text(XMP.format(exposure=.3))
    validation = []
    rows, skipped = personal_style.build_rows(root, tmp_path/"p", validation=validation, holdout=held)
    assert (len(rows), len(validation), skipped) == (1, 1, 3)
    with pytest.raises(ValueError):
        personal_style.build_rows(root, tmp_path/"p", validation=[], holdout=root/"wrong")
    assert len(personal_style.build_rows(root, tmp_path/"p")[0]) == 3


def test_sparse_small_profile_learns_only_explicit_values(tmp_path, monkeypatch):
    monkeypatch.setattr(personal_style, "_features", lambda *args: ([0.]*16, {}, 5100, 1., True))
    from aos_engine.train import load_booster
    import numpy as np
    root = tmp_path/"shoots"
    root.mkdir()
    for j in range(8):
        (root/f"{j}.ARW").write_bytes(bytes([j]))
        extra = ' crs:Contrast2012="30"' if j < 2 else ""
        (root/f"{j}.xmp").write_text(packet('crs:Exposure2012=".4"'+extra))
    (root/"1.acr").write_bytes(b"untouched")
    dest = tmp_path/"model"
    result = personal_style.train_personal(root, dest)
    coverage = result["coverage"]
    assert coverage["measured"]["Contrast2012"] == 2 and coverage["measured"]["Temperature"] == 0
    assert coverage["companion_files_seen"] == 1 and (root/"1.acr").read_bytes()==b"untouched"
    model = load_booster(dest/"Contrast2012.txt")
    assert model.predict(np.zeros((1, model.num_feature())))[0] == pytest.approx(30.)


def test_real_raw_catalog_and_sidecar_match(tmp_path):
    import sqlite3
    import numpy as np
    source = _sample_raw()
    catalog = make_catalog(tmp_path)
    shutil.copyfile(source, tmp_path/"train/0.ARW")
    with sqlite3.connect(catalog) as db:
        db.execute("DELETE FROM Adobe_images WHERE id_local != 0")
        db.execute("UPDATE Adobe_imageDevelopSettings SET text='s = { Exposure2012 = 0.25, Texture = -12, Clarity2012 = -9, }'")
    (tmp_path/"train/0.xmp").write_text(packet('crs:Exposure2012=".25" crs:Texture="-12" crs:Clarity2012="-9"'))
    report, _ = catalog_style.scan(catalog)
    rows, _, _ = catalog_style.build(catalog, tmp_path/"a", report["revision"], None)
    other, _ = personal_style.build_rows(tmp_path/"train", tmp_path/"b")
    assert rows[0]["develop"]["y"][TARGETS.index("Texture")] == -12
    assert rows[0]["develop"]["y"] == other[0]["develop"]["y"]
    np.testing.assert_allclose(rows[0]["develop"]["x"], other[0]["develop"]["x"])
    np.testing.assert_allclose(rows[0]["features"], other[0]["features"])


def test_two_raw_types_cannot_learn_the_same_sidecar(tmp_path):
    (tmp_path/"card.ARW").write_bytes(b"first camera")
    (tmp_path/"card.NEF").write_bytes(b"second camera")
    (tmp_path/"card.xmp").write_text(XMP.format(exposure=.2))
    assert personal_style.build_rows(tmp_path, tmp_path/"preview") == ([], 2)
