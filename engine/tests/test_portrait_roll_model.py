import json
from types import SimpleNamespace

import numpy as np
import pytest

from aos_engine import portrait_roll_model as roll


def dataset():
    y = np.tile(np.linspace(-1.8, 1.8, 80), 4)
    x = np.zeros((len(y), 58))
    x[:, 0] = x[:, 48] = y
    x[:, -2] = 40
    return x, y, np.repeat(np.arange(4), 80)


def test_training_and_opt_in(tmp_path):
    x, y, groups = dataset()
    payload = roll.fit(x, y, groups)
    brain = SimpleNamespace(dir=tmp_path, manifest={})
    path = tmp_path / roll.NAME
    path.write_text(json.dumps(payload))
    assert roll.PortraitRoll.load(brain) is None
    brain.manifest["portrait_roll"] = True
    model = roll.PortraitRoll.load(brain)
    turns = model.predict(x)
    assert np.mean(abs(y-turns)) < np.mean(abs(y)) / 2
    assert np.max(abs(turns)) <= 1.5
    assert np.allclose(turns, -turns[::-1])
    assert not turns[40]
    with pytest.raises(ValueError):
        model.predict(x, np.zeros((len(x), 6)))
    for invalid in ("bad json", "null", '{"geometry":false}', '{"geometry":true}'):
        path.write_text(invalid)
        assert roll.PortraitRoll.load(brain) is None


def test_groups_and_bad_labels():
    x, y, groups = dataset()
    with pytest.raises(ValueError):
        roll.fit(x, y, groups % 2)
    with pytest.raises(ValueError):
        roll.fit(x, y * 10, groups)
    with pytest.raises(ValueError, match="No threshold"):
        roll.fit(x, y * 0, groups)


def test_guardrails():
    heads = np.array([[.6, -.5, .7], [.6, 1.6, .7], [.3, .35, .38],
                      [-2., -2., -2.], [-.6, -.5, -.55]])
    assert roll._accept(heads, .4).tolist() == [0, 0, 0, -1.5, -.55]


def test_description(monkeypatch):
    monkeypatch.setattr(roll, "_vision_angle", lambda image: None)
    model = object.__new__(roll.PortraitRoll)
    model.geometry = False
    assert model.suggest(np.zeros((340, 240, 3), np.uint8)) is None
    assert model.suggest(np.zeros((10, 20, 3), np.uint8)) is None
    with pytest.raises(ValueError):
        roll.describe(np.zeros((640, 320)))
    image = np.random.default_rng(23).integers(0, 255, (600, 400, 3), dtype=np.uint8)
    x = roll.describe(image, 50)[None]
    assert x.shape == (1, 58) and np.isfinite(x).all()
    assert roll._inputs(x, np.ones((1, 6))).shape == (2, 95)
    with pytest.raises(ValueError):
        roll._inputs(x, np.full((1, 6), np.nan))


def test_training_pairs_reject_ambiguous_and_missing(tmp_path):
    from scripts.train_portrait_roll import pairs
    for name in ["level", "tilt", "large", "ambiguous", "missing"]:
        (tmp_path / (name + ".ARW")).touch()
    (tmp_path / "ambiguous.NEF").touch()
    for name, angle in (("level", "0"), ("tilt", "-1.22"), ("large", "6"),
                        ("ambiguous", "1"), ("missing", "bad")):
        (tmp_path / (name + ".xmp")).write_text(
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
            'xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">'
            f'<rdf:Description crs:CropAngle="{angle}"/></rdf:RDF>')
    assert {raw.stem: angle for raw, angle in pairs(tmp_path)} == {"level": 0, "tilt": -1.22}


def test_research_adapter_is_separate_and_abstains(tmp_path, monkeypatch):
    from scripts.train_portrait_roll import PairedGeometry
    path = tmp_path / "pinhole.tar"
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="checkpoint"):
        PairedGeometry(path)
    x, y, groups = dataset()
    extra = np.zeros((len(x), 6))
    extra[:, 0] = extra[:, 3] = y
    model = roll.PortraitRoll(roll.fit(x, y, groups, extra))
    monkeypatch.setattr(roll, "describe", lambda rgb, focal: x[-1])
    assert model.suggest(None) is None
    assert model.suggest(None, measure=lambda _: [np.nan] * 6) is None
    assert model.suggest(None, measure=lambda _: extra[-1]) > 0


def test_corroboration_respects_conflict_and_abstention():
    check = roll.corroborated_turn
    assert check(.8, 1.) == .8
    assert check(-.75, -.4) == -.75
    assert check(.8, 1., -.6) == 0
    assert check(.6, .61) == 0
    assert check(1.5, .9) == 0
    assert check(None, .95) == 0
    assert check(1., None) == 0
