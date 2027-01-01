import pytest

from aos_engine import studio_shortlist, wedding_moments as wm


def test_weak_or_generic_words_do_not_create_events():
    names = list(wm.PROMPTS)

    def scores(name, best, margin):
        return [best if k == name else best - margin for k in names]

    data = dict(a=scores("Toast", .258, .012), b=scores("Toast", .259, .011),
                c=scores("Signing", .248, .009), d=scores("Signing", .25, .001),
                e=scores("Other", .40, .10), f=scores("Kiss", .32, .04))
    signals = {i: {} for i in data}
    wm.annotate(signals, data, dict(a=5, b=10, c=4, d=11))
    assert signals["a"] == dict(moment="Toast", support="sequence")
    assert signals["f"] == dict(moment="Kiss", support="single")
    assert all(signals[k]["moment"] is None for k in "cde")


def test_no_model_fallback_or_identity_inference(tmp_path):
    with pytest.raises(RuntimeError):
        wm.verify(tmp_path)
    (tmp_path / next(iter(wm.FILES))).write_bytes(b"invalid")
    with pytest.raises(RuntimeError, match="checksum"):
        wm.verify(tmp_path)
    assert wm.clock("unknown") is None
    assert wm.clock(None) is None


def test_replacement_requires_redundancy_eligibility_and_context():
    frames = [dict(id=i, scene_id=i//2, cull_score=i, features_json=[.4, .2, .3, .7], filename=str(i),
                   captured_at=f"2026-10-20T12:00:{i:02d}") for i in range(42)]
    labels = {i: dict(moment="Group" if i<40 else "Toast", support="sequence",
                      texture=False, soft=False) for i in range(42)}
    periods = dict.fromkeys(labels, 1)
    baseline = list(range(40))

    def choose(eligible=frames, pins=(), warnings=()):
        return wm.select(frames, eligible, pins, baseline, set(warnings), periods, labels)

    ids, plan = choose()
    assert len(set(ids)) == 40 and 41 in ids and 1 in ids
    assert plan["moment_removed"] == [0]
    assert choose(pins=[0])[1]["moment_removed"] == [2]
    assert choose(warnings=(40, 41))[0] == baseline
    assert choose(frames[:40])[0] == baseline
    labels[40]["support"] = labels[41]["support"] = "single"
    assert choose()[1]["moment_outside"] == [41]
    assert choose()[0] == baseline
    labels[40]["support"] = labels[41]["support"] = "sequence"
    periods[0] = 0
    assert choose()[1]["moment_removed"] == [2]
    for f in frames:
        f["scene_id"] = f["id"]
    assert choose()[0] == baseline


def test_wedding_target_routes_to_explicit_review_only():
    q = studio_shortlist.command("Cull to 781 photos with wedding moments")
    assert q["wedding"] and q["story"] and q["exact"] and q["count"] == 781
    assert "wedding" not in studio_shortlist.command("Cull to 781 photos that tell the story")


def test_context_suppresses_head_table_and_aisle_mixups():
    labels = ["Ceremony", "Toast", "Toast", "Hands and rings", "Send off",
              "Processional", "Processional", "Ceremony", "Hands and rings"]
    signals = {i: dict(moment=k) for i, k in enumerate(labels)}
    wm.contextualize(signals, dict(enumerate([0, 6, 12, 60, 100, 90, 101, 800, 830])))
    assert signals[0]["moment"] is None and signals[4]["moment"] is None
    assert signals[7]["moment"] == "Ceremony"


def test_middle_view_requires_retained_neighbors_visibility_and_face_coverage():
    frames = [dict(id=i, scene_id=i, filename=str(i), cull_score=i,
                   features_json=[.4, .2, .3, .7], captured_at=f"2026-01-01T12:00:{i:02d}")
              for i in range(41)]
    signals = {i: dict(moment="Group" if i < 3 else ("Signing" if i==40 else None),
                       support="sequence", faces=1, soft=False, texture=False) for i in range(41)}
    def run():
        return wm.select(frames, frames, [], list(range(40)), set(), dict.fromkeys(signals, 1), signals)[1]
    assert run()["moment_removed"] == [1]
    signals[1]["faces"] = 2
    assert not run()["moment_removed"]
    signals[1]["faces"] = 1
    frames[-1]["features_json"] = [.03, 0, .02, .1]
    assert run()["moment_outside"] == [40]
    frames[-1]["features_json"] = [.3, .1, .2, .65]
    frames[2]["captured_at"] = "2026-01-01T12:00:20"
    assert not run()["moment_removed"]


def test_rare_missing_roles_get_a_turn_before_repeated_roles():
    frames = [dict(id=i, scene_id=i//2, filename=str(i), cull_score=i,
                   features_json=[.4, .2, .3, .7], captured_at=f"2026-01-01T12:00:{i:02d}")
              for i in range(42)]
    signals = {i: dict(moment="Group", support="sequence", faces=1,
                       soft=False, texture=False) for i in range(42)}
    signals[0]["moment"] = signals[41]["moment"] = "Toast"
    signals[40]["moment"] = "Signing"
    frames[0]["captured_at"] = "2026-01-01T11:45:00"
    _, plan = wm.select(frames, frames, [], list(range(40)), set(), dict.fromkeys(signals, 1), signals)
    assert plan["moment_added"] == [40]
    assert plan["moment_outside"] == [41]
