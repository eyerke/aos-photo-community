"""Production culling and mixed-light editing regressions."""
import numpy as np
import pytest
from PIL import Image

from aos_engine.cull import assign_dino_clusters, mark_duplicates, pick_groups, select_top_n
from aos_engine.pipeline import apply_develop, protect_highlights, scene_consistency


def test_blink_alternative_survives_duplicate_filter(tmp_path):
    path = tmp_path / "burst.jpg"
    Image.new("RGB", (64, 64), "white").save(path)
    shared = dict(group_id="b", preview_path=str(path), faces=[{"main": True, "person_key": "a"}])
    closed = dict(shared, id="a", filename="a.jpg", eyes="closed", open_eye_alternate_id="b",
                  rank_score=1.1, focus=130)
    opened = dict(shared, id="b", filename="b.jpg", eyes="open", rank_score=1.0, focus=125)
    mark_duplicates([closed, opened])
    pick_groups([closed, opened], 1)
    assert opened["pick"] == 1 and not opened["duplicate_of"]
    assert closed["label"] == "Yellow"
    assert any("open-eye" in note for note in closed["reasons"])


def test_locked_keep_counts_and_locked_reject_cannot_displace_a_keeper(tmp_path):
    path = tmp_path / "burst.jpg"
    Image.new("RGB", (64, 64), "gray").save(path)
    locked = dict(id="a", filename="a", locked_manual=True, pick=-1, focus=100, preview_path=str(path))
    frame = dict(id="b", filename="b", focus=50, preview_path=str(path))
    mark_duplicates([locked, frame])
    pick_groups([locked, frame], 1)
    assert frame["pick"] == 1 and locked["pick"] == -1
    locked["pick"] = 1
    pick_groups([locked, frame], 1)
    assert frame["pick"] == -1 and locked["pick"] == 1


def test_top_n_avoids_misfires_and_preserves_locked_selections():
    frames = [dict(id="a", misfire=True, cull_score=9), dict(id="b", cull_score=1),
              dict(id="c", pick=1, locked_manual=True, cull_score=-1)]
    assert select_top_n(frames, [[], [], []], n=3) == ["c", "b"]


def test_cluster_crosses_block_boundary_without_absorbing_brackets():
    frames = [{"mean_luma": 0.2, "focus": i} for i in range(258)]
    vectors = np.eye(258, dtype=np.float32)
    vectors[256:] = vectors[0]
    frames[-1]["mean_luma"] = 0.6
    assign_dino_clusters(frames, vectors)
    assert frames[0]["dup_cluster_size"] == 2 and frames[0]["dup_loser"]
    assert frames[-1]["dup_cluster_size"] == 1 and frames[-1]["dino_nn"] == 1


def test_indoor_and_daylight_keep_distinct_white_balance():
    temps = [3200, 3250, 6400, 6450]
    frames = [dict(scene_id="same", as_shot_temp=t) for t in temps]
    predictions = [{"raw": {"Temperature": t, "Tint": 0, "Exposure2012": 0.5}} for t in temps]
    output = scene_consistency(frames, predictions, {})
    assert [r["anchored"]["Temperature"] for r in output] == pytest.approx(temps, abs=20)
    assert [r["anchor_values"]["Temperature"] for r in output] == [3225, 3225, 6425, 6425]


def test_highlight_guard_only_reduces_recoverable_lift():
    image = np.broadcast_to(np.linspace(0, .25, 240, dtype=np.float32)[None, :, None], (160, 240, 3)).copy()
    style = dict(Exposure2012=1., Contrast2012=52, Whites2012=12, Highlights2012=-25)
    reduction = protect_highlights(image, style, {})
    assert 0 < reduction <= 0.6
    before = apply_develop(image, style)
    after = apply_develop(image, dict(style, Exposure2012=1-reduction))
    assert (after.min(axis=2) >= .975).mean() < (before.min(axis=2) >= .975).mean()
    assert protect_highlights(image * 0.01, style, {}) == 0
    assert protect_highlights(np.ones_like(image), style, {}) == 0


@pytest.mark.parametrize("change,joined", [({}, True), ({"eyes": "open"}, False),
                                             ({"locked_manual": True}, False),
                                             ({"captured_at": "2025-01-01T12:03:00"}, False)])
def test_static_retakes(tmp_path, change, joined):
    from aos_engine.cull import link_static_repeats
    path = tmp_path / "detail.png"
    Image.fromarray(np.arange(4096, dtype=np.uint8).reshape(64, 64)).save(path)
    frames = [dict(preview_path=str(path), eyes="no_faces", group_id=str(i), scene_id="s",
                   captured_at=f"2025-01-01T12:00:{i*35:02d}") for i in range(2)]
    frames[1].update(change)
    link_static_repeats(frames, 0.5)
    assert (frames[0]["group_id"] == frames[1]["group_id"]) == joined


def test_flash_changes_exposure_without_splitting_shared_wb():
    frames = [dict(scene_id="s", mean_luma=y, as_shot_temp=5000, as_shot_tint=0)
              for y in (.22, .24, .62, .66)]
    rows = [dict(raw=dict(Exposure2012=ev, Temperature=k, Tint=2))
            for ev, k in [(1, 5000), (.8, 5000), (-.6, 5200), (-.5, 5200)]]
    out = scene_consistency(frames, rows, {})
    assert [r["anchored"]["Exposure2012"] for r in out] == pytest.approx([.945, .855, -.5725, -.5275])
    assert all(r["anchor_values"]["Temperature"] == 5100 for r in out)


def test_green_and_magenta_light_share_kelvin_but_keep_tints():
    frames = [dict(scene_id="s", as_shot_temp=5000, as_shot_tint=t) for t in (-20, 20)]
    rows = [dict(raw=dict(Temperature=5000, Tint=t, Exposure2012=.1)) for t in (-20, 20)]
    assert [r["anchored"]["Tint"] for r in scene_consistency(frames, rows, {})] == [-20, 20]


def test_target_is_reversible_and_never_locks_automated_choices(tmp_path, monkeypatch):
    from aos_engine.service import Engine
    import aos_engine.service as service
    monkeypatch.setattr(service, "resolve_embedding", lambda *args, **kwargs: {})
    engine = Engine(tmp_path)
    engine.db.execute("INSERT INTO shoots(id,name,path,status,created_at) VALUES ('s','','','culled','')")
    engine.db.executemany("""INSERT INTO frames
        (id,shoot_id,filename,path,cull_score,pick,locked_manual,duplicate_of,misfire)
        VALUES (?,'s',?,'',?,?,?,?,?)""", [
        ("a","a",1,1,1,None,0), ("b","b",9,-1,1,None,0), ("c","c",7,1,0,None,0),
        ("d","d",6,1,0,None,0), ("e","e",10,-1,0,"c",0), ("f","f",8,-1,0,None,1)])
    def picks():
        return {f["id"] for f in engine.list_frames("s") if f["pick"] == 1}
    assert engine.select_top("s", 1, preview=True)["removed"] == 2
    assert picks() == {"a", "c", "d"}
    engine.select_top("s", 1)
    assert picks() == {"a"}
    engine.select_top("s", 2, exact=True)
    assert picks() == {"a", "c"}
    with pytest.raises(RuntimeError):
        engine.select_top("s", 4, exact=True)
    assert picks() == {"a", "c"}
    engine.select_top("s", 6)
    assert picks() == {"a", "c", "d"}
    assert engine.get_frame("d")["locked_manual"] == 0
    assert engine.get_frame("d")["user_pick"] is None


def test_unique_photos_fill_quota_unused_by_duplicates():
    frames = [dict(id=str(i), scene_id="a" if i < 3 else "b", cull_score=10-i) for i in range(6)]
    vectors = np.eye(6)
    vectors[1:3] = vectors[0]
    assert set(select_top_n(frames, vectors, n=4)) == {"0", "3", "4", "5"}


def test_soft_alternate_never_fills_spare_slot_or_outranks_sharp():
    sharp = dict(id="a", filename="clear.jpg", group_id="b", rank_score=0)
    soft = dict(id="b", filename="soft.jpg", group_id="b", rank_score=8, blur=True)
    for limit in (1, 2):
        pick_groups([soft, sharp], limit)
        assert (sharp["pick"], soft["pick"]) == (1, -1)
        assert "Alternate to clear.jpg" in soft["reasons"]
        assert select_top_n([soft, sharp], [[], []], n=limit) == ["a"]


def test_soft_shot_is_available_without_viable_alternative():
    soft = dict(id="a", filename="a", group_id="b", blur=True)
    other = dict(id="b", filename="b", group_id="b", locked_manual=True, pick=-1)
    pick_groups([soft, other], 1)
    assert soft["pick"] == 1
    assert select_top_n([soft, other], [[], []], n=2) == ["a"]
    soft.update(locked_manual=True, pick=1)
    other.update(locked_manual=False)
    pick_groups([soft, other], 1)
    assert soft["pick"] == 1
    assert select_top_n([soft, other], [[], []], n=1) == ["a"]
    soft.update(locked_manual=False, mean_luma=.1)
    other.update(mean_luma=.7)
    pick_groups([soft, other], 1)
    assert soft["pick"] == other["pick"] == 1
    assert len(select_top_n([soft, other], [[], []], n=2)) == 2


def test_dim_interior_recovers_texture_without_detectable_faces():
    from aos_engine.pipeline import portrait_light
    image = np.zeros((128, 256, 3), np.float32)
    image[:, 16:192] = np.linspace(.0012, .007, 176)[None, :, None]
    image[:, 192:] = .34
    sliders = {"Exposure2012": .15}
    fill = portrait_light(image, [], sliders)
    assert sliders == {"Exposure2012": .15}
    assert fill["Shadows2012"] > 0 > fill["Highlights2012"]
    before, after = [apply_develop(image, row, camera="JPEG") for row in (sliders, fill)]
    assert after[:, :16].max() == 0
    assert after[:, 32:170].std() > before[:, 32:170].std()
    assert after.max() < .99
    image[:, 16:192] = .003
    assert portrait_light(image, [], sliders) == sliders
    image[:] = .002
    assert portrait_light(image, [], sliders) == sliders


def test_soft_alternate_with_another_partner_remains_available():
    couple = [{"main": True, "person_key": key} for key in ("a", "b")]
    frames = [dict(id="a", group_id="g", faces=couple[:1]),
              dict(id="b", group_id="g", faces=couple, blur=True)]
    pick_groups(frames, 2)
    assert all(f["pick"] == 1 for f in frames)
    assert len(select_top_n(frames, [[], []], n=2)) == 2


def test_small_dark_suit_gets_fill_without_extra_global_exposure():
    from aos_engine.pipeline import portrait_light
    image = np.full((200, 400, 3), .9, np.float32)
    image[:, 100:200] = .35
    image[:, 200:224] = np.linspace(.0015, .006, 24)[None, :, None]
    face = dict(main=True, bbox=[.25, 0, .25, 1])
    original = {"Exposure2012": .1, "Highlights2012": -35}
    fill = portrait_light(image, [face], original)
    assert fill["Exposure2012"] == .1 and fill["Highlights2012"] == -35
    assert 0 < fill["Blacks2012"] <= 28 and 0 < fill["Shadows2012"] <= 44
    before, after = [apply_develop(image, row, camera="JPEG") for row in (original, fill)]
    assert after[:, 204:220].mean() > before[:, 204:220].mean()
    assert after[:, :80].mean() <= before[:, :80].mean() + .01


def test_wide_ceremony_requires_agreement_from_distant_faces():
    from aos_engine.pipeline import portrait_light
    image = np.full((200, 200, 3), .8, np.float32)
    image[40:60, 40:60] = .08
    image[40:60, 80:100] = .09
    left, right = [dict(main=True, bbox=[x, .2, .1, .1]) for x in (.2, .4)]
    assert portrait_light(image, [left], {}) == {}
    fill = portrait_light(image, [left, right], {})
    assert fill["Shadows2012"] > 0 > fill["Highlights2012"]
    assert "Exposure2012" not in fill
    image[40:60, 80:100] = .45
    assert portrait_light(image, [left, right], {}) == {}


@pytest.mark.parametrize("score,unmeasured", [(.54, False), (.85, True), (1.2, False), (float("nan"), False)])
def test_soft_open_portrait_survives_uncertain_sharp_frame(score, unmeasured):
    face = dict(main=True, person_key="a", eye_open_score=.8)
    sharp = dict(id="a", group_id="g", faces=[dict(face, eye_open_score=score, eyes_unmeasured=unmeasured)])
    soft = dict(id="b", group_id="g", faces=[face], blur=True)
    pick_groups([sharp, soft], 2)
    assert soft["pick"] == 1
    assert "b" in select_top_n([sharp, soft], [[], []], n=2)
    sharp["faces"] = [dict(face, eye_open_score=.55)]
    pick_groups([sharp, soft], 2)
    assert soft["pick"] != 1


def test_traded_partial_eyes_are_distinct_even_on_identical_thumbnails(tmp_path):
    path = tmp_path / "couple.jpg"
    Image.new("RGB", (64, 64), "white").save(path)
    frames = [dict(group_id="g", filename=name, preview_path=str(path), eyes="partial",
                   faces=[dict(main=True, person_key=key, eye_open_score=.45 if key == name else .85)
                          for key in ("a", "b")]) for name in ("a", "b")]
    mark_duplicates(frames)
    assert all(not f["duplicate_of"] for f in frames)
