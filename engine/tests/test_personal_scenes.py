"""Personal style must use the same scene inputs at fit, validation and edit."""
import numpy as np
import pytest

from aos_engine.brains import Brain
from aos_engine.catalog_style import score
from aos_engine.train import (KEY_SLIDERS, pack_features, personal_capture_weights,
                              personal_scene_features, train_models)


def test_scene_does_not_depend_on_shoot_name_or_decoder_stats():
    features = [.4, .1, .5, .9, .01, .02, .25, 1, 1.1, .9, .6, .5, .45, 1, 0, 1.6]
    signals = {"camera":"A", "iso":400, "catalog":"personal"}
    def project():
        return personal_scene_features(pack_features(features, [], [], signals))
    first = project()
    signals.update(catalog="Another shoot", blur=True, dup_cluster_size=9, sharpness=15)
    for i in (4, 5, 7, 13, 14):
        features[i] = 0
    np.testing.assert_equal(first, project())
    features[8], features[9] = features[9], features[8]
    assert first[13] == pytest.approx(-project()[13])
    assert first[13] > 0
    signals["iso"] = 6400
    assert np.count_nonzero(first != project()) >= 2


def test_bursts_and_missing_capture_dates():
    burst = {"signals":{"camera":"A", "captured_at":"2026-01-01T11:45:10"}}
    weights = personal_capture_weights([burst]*12 + [{}, {}, {"signals":{"camera":"B", "captured_at":"2026-01-01T11:45:11"}}])
    assert weights[-1] == weights[-2] == weights[-3] == 2*weights[0]
    assert weights.mean() == pytest.approx(1)


def test_scene_fit_ignores_unmeasured_targets_and_serves_identical_predictions(tmp_path):
    rows = []
    for i in range(100):
        features = [.45, .1, .4, .9, 0, 0, .2, 0, 1.1, .9] + [0]*6
        signals = {"iso": 400 if i%2 else 3200, "camera":"A"}
        values = dict.fromkeys(KEY_SLIDERS, 0.)
        values.update(Temperature=5400, Tint=12 if i<20 else 0, Exposure2012=.1 if i%2 else 1.)
        rows.append(dict(features=pack_features(features, [], [], signals), engine_features=features,
                         signals=signals, group="a", relevance=0, sliders=values,
                         measured=[k for k in values if k!="Tint" or i<20]))
    dest = tmp_path / "scene"
    manifest = train_models(dest, rows, data_source="personal-xmp")
    assert manifest["personal_scene_sliders"] == list(KEY_SLIDERS)
    brain = Brain(tmp_path, verified_dir=dest)
    brain.ensure()
    results = [brain.predict_sliders(row["engine_features"], {}, row["signals"]) for row in rows[:2]]
    assert results[0]["Tint"] == pytest.approx(12)
    assert results[0]["Exposure2012"] > results[1]["Exposure2012"] + .8
    assert score(dest,rows)["Exposure2012"]["mae"] < .01
