from pathlib import Path
import json
import runpy

from PIL import Image
import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
cull = runpy.run_path(str(SCRIPTS / "score-culling.py"))["score"]
build = runpy.run_path(str(SCRIPTS / "blind-review.py"))["build"]
edit = runpy.run_path(str(SCRIPTS / "score-review.py"))["score"]
LABELS = [{"id":"a", "label":"must"}, {"id":"b", "label":"acceptable", "moment":"rings"},
          {"id":"c", "label":"reject", "moment":"rings"}]


def test_unusable_frame_does_not_cover_a_required_moment():
    result = cull(LABELS, ["a","b"], ["a","c"])
    assert result["candidate"]["must_recall"] == 1
    assert not result["candidate"]["missed_moments"]
    assert result["reference"]["false_keeps"] == 1
    assert result["reference"]["missed_moments"] == ["rings"]


@pytest.mark.parametrize("selection", [["a"], ["a","a"], ["b","missing"], []])
def test_no_silent_changes_to_selection(selection):
    with pytest.raises(ValueError):
        cull(LABELS, ["a","b"], selection)


def test_masked_failures_and_partial_face(tmp_path):
    a, b, out = (tmp_path / n for n in "abc")
    a.mkdir()
    b.mkdir()
    for folder in (a, b):
        Image.new("RGB", (20, 20)).save(folder / "ok.jpg")
    Image.new("RGB", (20, 20)).save(a / "bad.jpg")
    (b / "bad.jpg").write_bytes(b"incomplete")
    build(a, b, out, ["ok.jpg", "bad.jpg", "missing.jpg"],
          {"ok.jpg":{"faces":[{"main":True, "bbox":[.75, 0, .5, .5]}]}})
    key = json.loads((out / "key.json").read_text())
    html = (out / "Review/index.html").read_text()
    assert "ok.jpg" not in html and "[0.75, 0, 0.25, 0.5]" in html
    report = edit(key, {"session":key["session"], "votes":{}, "total":1})
    assert report["expected"] == 3 and report["totals"]["missing"] == 1
    assert report["render_failures"] == [
        {"file":"bad.jpg", "failed":["reference"]},
        {"file":"missing.jpg", "failed":["candidate", "reference"]},
    ]
    assert "wilson_95" not in report


def test_review_masks_metadata_and_keeps_face_votes_separate(tmp_path):
    a, b, out = (tmp_path / n for n in "abc")
    for folder in (a, b):
        folder.mkdir()
        tags = Image.Exif()
        tags[305] = "Identifying software " + folder.name
        tags[274] = 6
        Image.new("RGB", (30, 20), "green").save(folder / "frame.jpg", exif=tags)
    face = dict(main=True, bbox=[.25, .1, .2, .3])
    build(a, b, out, ["frame.jpg"], {"frame.jpg": {"faces": [face, face], "lighting": "mixed"}})
    key = json.loads((out / "key.json").read_text())
    assert (out / "Review/1-A.png").read_bytes() == (out / "Review/1-B.png").read_bytes()
    with Image.open(out / "Review/1-A.png") as photo:
        assert photo.size == (20, 30) and not photo.getexif() and photo.info["icc_profile"]
    side = key["pairs"][0]["candidate"]
    ballot = dict(session=key["session"], total=1, votes={"1":"Tie"}, faceVotes={"1:2":side})
    report = edit(key, ballot)
    assert report["decisive"] == 0 and report["totals"]["tie"] == 1
    assert report["faces"]["totals"]["candidate"] == report["faces"]["totals"]["missing"] == 1
    assert "wilson_95" not in report["faces"]
    assert report["strata"]["lighting"]["mixed"]["faces"]["candidate_share"] == 1
    assert report["strata"]["visible_faces"]["2"]["scenes"]["expected"] == 1
    with pytest.raises(ValueError):
        edit(key, {**ballot, "faceVotes":{"1:3":"B"}})
    with pytest.raises(ValueError):
        edit({**key, "expected":2, "failures":[{"file":"frame.jpg"}]}, ballot)


def test_label_kit_integrity_and_blind_decisions(tmp_path):
    import hashlib
    from PIL import ImageCms
    kit = runpy.run_path(str(SCRIPTS / "label-culling.py"))
    source = tmp_path / "unpublished-name.jpg"
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    Image.new("L", (50, 60), 80).save(source, icc_profile=profile)
    output = tmp_path / "new-kit"
    with pytest.raises(ValueError, match="Source changed"):
        kit["build"](tmp_path, {source.name: {"sha256":"incorrect"}}, output)
    assert not output.exists()
    manifest = {source.name: {"sha256": hashlib.sha256(source.read_bytes()).hexdigest()}}
    kit["build"](tmp_path, manifest, output)
    key = json.loads((output / "key.json").read_text())
    assert source.name not in (output / "Review/index.html").read_text()
    with Image.open(output / "Review/1.png") as image:
        assert image.mode == "RGB" and image.size == (50, 60)
    vote = {"session":key["session"], "labels":{"1":{"eyes":"blink","label":"reject"}}}
    assert kit["decode"](key, vote) == [{"id":source.name,"eyes":"blink","label":"reject"}]
    for invalid in ({"labels":{}}, {"session":"unrelated"}, {"labels":{"1":{"label":"must"}}}):
        with pytest.raises(ValueError):
            kit["decode"](key, {**vote, **invalid})


def test_eye_measurement_excludes_unjudged():
    eyes = runpy.run_path(str(SCRIPTS / "score-culling.py"))["eye_score"]
    rows = [dict(id=str(i), eyes=label) for i, label in enumerate(["blink","clear","unknown","blink"])]
    result = eyes(rows, ["0","1","2"])
    assert result["precision"] == result["recall"] == .5
    assert result["false_warnings"] == ["1"] and result["missed_blinks"] == ["3"]
    assert result["unknown"] == result["unjudged_warnings"] == 1
    assert eyes(rows, [])["precision"] is None
    with pytest.raises(ValueError):
        eyes(rows, ["4"])


def test_face_highlight_diagnostics(tmp_path):
    import hashlib

    check = runpy.run_path(str(SCRIPTS / "check-face-highlights.py"))["check"]
    output = tmp_path / "delivery"
    output.mkdir()
    name = "example.jpeg"
    Image.new("RGB", (80, 80), "gray").save(tmp_path / name)
    Image.new("RGB", (80, 80), "white").save(output / "example.jpg")
    digest = hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
    frame = dict(filename=name, file_hash="sha256:" + digest,
                 faces=[dict(main=True, bbox=[0, 0, size, size]) for size in (1, .01)])
    result = check([frame], tmp_path, output)
    assert result["small_skipped"] == len(result["flags"]) == 1
    assert result["output_mean_pct"] == 100 and result["source_mean_pct"] == 0
    assert name not in json.dumps(result)
    with pytest.raises(ValueError, match="Duplicate"):
        check([frame, frame], tmp_path, output)
    Image.new("RGB", (40, 40)).save(output / "example.jpg")
    with pytest.raises(ValueError, match="Geometry"):
        check([frame], tmp_path, output)
    with pytest.raises(ValueError, match="Source changed"):
        check([dict(frame, file_hash="")], tmp_path, output)


def test_burst_votes_do_not_outweigh_other_shoots(tmp_path):
    a, b, out = (tmp_path / n for n in "abc")
    a.mkdir()
    b.mkdir()
    shoots = {f"{i}.jpg": "private-burst" if i < 6 else f"single-{i}" for i in range(8)}
    for name in shoots:
        for folder in (a, b):
            Image.new("RGB", (20, 20)).save(folder / name)
    with pytest.raises(ValueError, match="shoot ID"):
        build(a, b, out, list(shoots), shoots={"0.jpg": "only"})
    build(a, b, out, list(shoots), shoots=shoots)
    assert "private-burst" not in (out / "Review/index.html").read_text()
    key = json.loads((out / "key.json").read_text())
    votes = {}
    for row in key["pairs"]:
        side = row["candidate"]
        votes[str(row["pair"])] = side if shoots[row["file"]] == "private-burst" else {"A":"B", "B":"A"}[side]
    ballot = dict(session=key["session"], total=8, votes=votes)
    result = edit(key, ballot)
    assert result["candidate_share"] == .75 and "wilson_95" not in result
    assert result["by_shoot"]["candidate_share"] == 1 / 3
    assert "wilson_95" in result["by_shoot"]
    votes.pop("1")
    partial = edit(key, ballot)["by_shoot"]
    assert not partial["complete"] and partial["totals"]["missing"] == 1
    assert "wilson_95" not in partial
    with pytest.raises(ValueError, match="shoot ID"):
        edit(dict(key, shoots={}), ballot)


def test_shoots_include_ties_unusable_and_failed_renders():
    key = dict(session="test", pairs=[
        dict(pair=i, file=str(i), candidate="A") for i in range(1, 5)
    ], failures=[dict(file="5", failed=["candidate"])], expected=5,
        shoots={"1":"first", "2":"first", "3":"second", "4":"third", "5":"third"})
    report = edit(key, dict(session="test", total=4, votes={
        "1":"A", "2":"B", "3":"Neither usable", "4":"A"
    }))["by_shoot"]
    assert report["expected"] == 3 and report["decisive"] == 0
    assert report["totals"] == dict(tie=1, unusable=1, missing=1, candidate=0, reference=0)
    assert report["results"][-1]["render_failure"]


def test_moments_and_budgets_do_not_cross_weddings():
    labels = [dict(id=f"{s}-{i}", shoot=s, label=value, moment="rings" if i == 0 else None)
              for s in ("one", "two") for i, value in enumerate(("must", "reject"))]
    picks = ["one-0", "two-1"]
    result = cull(labels, picks, ["one-0", "two-0"])
    assert result["required_moments"] == 2
    assert result["candidate"]["missed_moments"] == [{"shoot":"two", "moment":"rings"}]
    assert result["by_shoot"]["two"]["candidate"]["false_keeps"] == 1
    assert result["by_shoot"]["one"]["candidate"]["must_recall"] == 1
    with pytest.raises(ValueError, match="every shoot"):
        cull(labels, picks, ["one-0", "one-1"])
    del labels[0]["shoot"]
    with pytest.raises(ValueError, match="shoot ID"):
        cull(labels, picks, picks)


def test_shoot_id_comes_from_private_key(tmp_path):
    import hashlib
    kit = runpy.run_path(str(SCRIPTS / "label-culling.py"))
    source = tmp_path / "public.jpg"
    Image.new("RGB", (30, 20)).save(source)
    out = tmp_path / "kit"
    manifest = {source.name: dict(sha256=hashlib.sha256(source.read_bytes()).hexdigest(), shoot="private-ID")}
    kit["build"](tmp_path, manifest, out)
    key = json.loads((out / "key.json").read_text())
    assert "private-ID" not in (out / "Review/index.html").read_text()
    ballot = dict(session=key["session"], labels={"1":dict(shoot="different", label="must", eyes="clear")})
    assert kit["decode"](key, ballot)[0]["shoot"] == "private-ID"


def test_group_faces_and_failed_renders_keep_their_own_buckets(tmp_path):
    a, b, out = (tmp_path / n for n in "abc")
    for folder in (a, b):
        folder.mkdir()
        Image.new("RGB", (30, 20), "gray").save(folder / "group.jpg")
    left = dict(main=True, bbox=[0, 0, .2, .3], skin_tone="tone-one")
    right = dict(main=True, bbox=[.7, 0, .2, .3], skin_tone="tone-two")
    offscreen = dict(main=True, bbox=[1.1, 0, .2, .3], skin_tone="excluded")
    annotations = {
        "group.jpg": dict(faces=[offscreen, left, right], lighting="mixed", group_size="two", skin_tone="varied"),
        "failed.jpg": dict(faces=[right], lighting="mixed", group_size="one"),
    }
    build(a, b, out, list(annotations), annotations)
    key = json.loads((out / "key.json").read_text())
    html = (out / "Review/index.html").read_text()
    assert all(label not in html for label in ("tone-one", "tone-two", "varied", "failed.jpg"))
    side = key["pairs"][0]["candidate"]
    ballot = dict(session=key["session"], total=1, votes={"1":"Tie"}, faceVotes={"1:1":side, "1:2":"Neither usable"})
    report = edit(key, ballot)
    tones = report["by_face_tone"]
    assert set(tones) == {"tone-one", "tone-two"}
    assert tones["tone-one"]["totals"]["candidate"] == 1
    assert tones["tone-two"]["totals"]["unusable"] == 1
    assert tones["tone-two"]["expected"] == 2 and tones["tone-two"]["render_failures"] == 1
    assert report["faces"]["expected"] == 3
    assert report["strata"]["lighting"]["mixed"]["scenes"]["expected"] == 2
    failed = report["strata"]["group_size"]["one"]
    assert failed["scenes"]["render_failures"] == failed["faces"]["render_failures"] == 1
    assert "candidate_share" not in failed["scenes"]
    assert "wilson_95" not in tones["tone-one"]
    key["pairs"][0]["face_tones"].pop()
    with pytest.raises(ValueError, match="tone label"):
        edit(key, ballot)


def test_review_rejects_one_sided_or_swapped_files_and_cleans_up(tmp_path, monkeypatch):
    import hashlib

    a, b, out = (tmp_path / n for n in "abc")
    for folder in (a, b):
        folder.mkdir()
        Image.new("RGB", (20, 20)).save(folder / "photo.jpg")
    extra = b / "extra.jpg"
    extra.write_bytes((b / "photo.jpg").read_bytes())
    with pytest.raises(ValueError, match="extra.jpg"):
        build(a, b, out)
    extra.unlink()
    (b / "link.jpg").write_bytes((b / "photo.jpg").read_bytes())
    (a / "link.jpg").symlink_to(b / "photo.jpg")
    with pytest.raises(ValueError, match="link.jpg"):
        build(a, b, out)
    (a / "link.jpg").unlink()
    (b / "link.jpg").unlink()

    original = build.__globals__["render_bytes"]
    calls = 0

    def replace_during_masking(path):
        nonlocal calls
        calls += 1
        if calls == 4:
            Image.new("RGB", (20, 20), "blue").save(path)
        return original(path)

    monkeypatch.setitem(build.__globals__, "render_bytes", replace_during_masking)
    with pytest.raises(ValueError, match="Render changed"):
        build(a, b, out)
    assert set(tmp_path.iterdir()) == {a, b}
    build(a, b, out)
    key = json.loads((out / "key.json").read_text())
    assert key["pairs"][0]["render_sha256"] == {
        label: hashlib.sha256((folder / "photo.jpg").read_bytes()).hexdigest()
        for label, folder in (("candidate", a), ("reference", b))
    }


def test_holdout_rejects_prior_shoot_source_and_metadata_only_copies(tmp_path):
    import hashlib

    make = runpy.run_path(str(SCRIPTS / "label-culling.py"))["build"]

    def sample(name, color, shoot, url, tag):
        path = tmp_path / name
        exif = Image.Exif()
        exif[305] = tag
        Image.new("RGB", (25, 25), color).save(path, exif=exif)
        return {name: dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), shoot=shoot, url=url)}

    first = sample("train.jpg", "red", "train", "https://example.com/a", "a")
    make(tmp_path, first, tmp_path / "train")
    key = json.loads((tmp_path / "train/key.json").read_text())
    output = tmp_path / "holdout"
    cases = [
        ("red", "test", "b", "a", "Duplicate source"),
        ("red", "test", "b", "b", "Duplicate displayed pixels"),
        ("blue", "test", "a", "b", "Duplicate source"),
        ("blue", "train", "b", "b", "prior shoot"),
    ]
    for color, shoot, suffix, tag, reason in cases:
        other = sample("test.jpg", color, shoot, "https://example.com/" + suffix, tag)
        with pytest.raises(ValueError, match=reason):
            make(tmp_path, other, output, [key])
        assert not output.exists()
    other = sample("test.jpg", "red", "test", "https://example.com/b", "b")
    with pytest.raises(ValueError, match="Duplicate displayed pixels"):
        make(tmp_path, {**first, **other}, output)
    other = sample("test.jpg", "blue", "test", "https://example.com/b", "b")
    with pytest.raises(ValueError, match="Rebuild prior key"):
        make(tmp_path, other, output, [{"frames": [{"sha256": "bad"}]}])
    make(tmp_path, other, output, [key])
    assert "example.com" not in (output / "Review/index.html").read_text()


def test_matched_tones_and_group_changes(tmp_path):
    import hashlib

    check = runpy.run_path(str(SCRIPTS / "check-face-highlights.py"))["check"]
    output = tmp_path / "print"
    output.mkdir()
    name = "private.jpg"
    original = Image.new("RGB", (240, 120), (212, 210, 211))
    original.paste((32, 32, 32), (120, 0, 240, 120))
    original.save(tmp_path / name, quality=100)
    current = Image.new("RGB", original.size, "white")
    current.paste((0, 0, 0), (120, 0, 240, 120))
    current.save(output / name, quality=100)
    digest = hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
    frame = dict(filename=name, file_hash="sha256:" + digest,
                 faces=[dict(main=True, bbox=[x, 0, .5, 1]) for x in (0, .5)])
    report = check([frame], tmp_path, output, tmp_path)
    assert name not in json.dumps(report)
    comparisons = report["comparison"]
    for key in ("shadow", "bright_neutral", "face_peak", "group_lightness_spread"):
        assert len(comparisons[key]["review"]) == 1
    assert len(comparisons["lightness"]["review"]) == 2
    assert comparisons["group_lightness_spread"]["maximum"] > 20
    assert not comparisons["chroma_plane"]["review"]
    paired = check([frame], tmp_path, output, tmp_path, output)
    assert paired["reference_trend"]["delta_e76"]["closer"] == 1
    group = paired["group_reference"]
    assert group["groups"] == 1 and group["faces"] == 2
    assert group["baseline"] > 20 and group["candidate"] == 0
    assert not group["review"] and name not in json.dumps(paired)
    assert paired["reference_by_face"]["group"]["lightness"]["faces"] == 2
    for bucket in ("dark", "bright"):
        result = paired["reference_by_face"][bucket]["delta_e76"]
        assert result["faces"] == 1 and result["baseline"] > 5 and result["candidate"] == 0
    # Single face and identical render. No group or change can be inferred.
    frame["faces"].pop()
    same = check([frame], tmp_path, output, output)["comparison"]
    assert same["group_lightness_spread"]["mean"] is None
    assert all(not c["review"] for c in same.values())
    assert same["face_peak"]["maximum"] == 0
    Image.new("RGB", original.size, "orange").save(output / name)
    assert check([frame], tmp_path, output, tmp_path)["comparison"]["chroma_plane"]["review"]
    Image.new("RGB", (20, 20)).save(output / name)
    with pytest.raises(ValueError, match="Baseline geometry"):
        check([frame], tmp_path, tmp_path, output)


def test_group_reference_tracks_signed_face_errors_without_counting_singletons():
    trend = runpy.run_path(str(SCRIPTS / "check-face-highlights.py"))["group_reference_trend"]
    assert trend({1: [(1, 10)]}) == dict(groups=0, faces=0, baseline=None, candidate=None, review=[])
    groups = {
        1: [(1, -4), (1, 4)],  # equal absolute errors, opposite shifts
        2: [(1, 10), (2, 11), (3, 12)],  # only global exposure changed
        3: [(5, 0)],  # second face too small to measure
        4: [(0, 1), (0, 4)],  # increased by more than 2
    }
    result = trend(groups)
    assert result["groups"] == 3 and result["faces"] == 7
    assert result["baseline"] == pytest.approx(2/3)
    assert result["candidate"] == pytest.approx(13/3)
    assert [r["frame"] for r in result["review"]] == [1, 4]


def test_reference_comparison_weights_photos_equally():
    funcs = runpy.run_path(str(SCRIPTS / "check-face-highlights.py"))
    with pytest.raises(ValueError, match="requires a baseline"):
        funcs["check"]([], None, None, reference=Path("."))
    rows = [dict(frame=1, face=i, baseline=10, candidate=5) for i in range(4)]
    rows.extend([dict(frame=2, face=1, baseline=0, candidate=4),
                 dict(frame=3, face=1, baseline=2, candidate=2.05)])
    result = funcs["distance_trend"](rows)
    assert result["photos"] == 3 and result["faces"] == 6
    assert result["baseline"] == 4 and result["candidate"] == pytest.approx(11.05/3)
    assert result["closer"] == result["similar"] == result["farther"] == 1
    assert result["review"] == [rows[4]]


def test_review_panel_reconciles_reordered_sides_and_preserves_disagreement(tmp_path):
    panel = runpy.run_path(str(SCRIPTS / "score-review.py"))["score_panel"]
    a, b, out = (tmp_path / name for name in "abc")
    names = ["first.jpg", "second.jpg", "third.jpg", "fourth.jpg"]
    for folder, offset in [(a, 60), (b, 180)]:
        folder.mkdir()
        for i, name in enumerate(names):
            Image.new("RGB", (40, 40), (offset, i * 45, 0)).save(folder / name)
    shoots = {name: str(i // 2) for i, name in enumerate(names)}
    faces = {names[0]: {"faces": [dict(main=True, bbox=[0, .1, .3, .5], skin_tone="sample")]}}
    with pytest.raises(ValueError):
        build(a, b, out, names, faces, reviewers=3)
    build(a, b, out, names, faces, shoots, reviewers=3)
    key = json.loads((out / "key.json").read_text())
    ballots = []
    for reviewer, entry in enumerate(key["panel"], 1):
        folder = out / f"Review-{reviewer:02d}"
        html = (folder / "index.html").read_text()
        assert entry["session"] in html and all(name not in html for name in names)
        ballot = dict(session=entry["session"], total=4, votes={}, faceVotes={})
        for n, (pos, side) in enumerate(zip(entry["order"], entry["sides"]), 1):
            pair = key["pairs"][pos-1]
            idx = names.index(pair["file"])
            other = "B" if side == "A" else "A"
            with Image.open(folder / f"{n}-{side}.png") as photo:
                red, green, _ = photo.getpixel((0, 0))
                assert abs(red - 60) < 4 and abs(green - idx * 45) < 4
            ballot["votes"][str(n)] = [side, [side, other, "Tie"][reviewer-1], other, "Neither usable"][idx]
            if idx == 0:
                ballot["faceVotes"][f"{n}:1"] = other if reviewer == 1 else side
        ballots.append(ballot)
    report = panel(key, ballots[::-1])
    assert report["panel"]["complete"] and report["panel"]["splits"] == 1
    assert len(report["panel"]["disagreements"]) == 2
    assert report["by_shoot"]["expected"] == report["by_shoot"]["decisive"] == 2
    assert report["by_shoot"]["candidate_share"] == .5 and "wilson_95" in report["by_shoot"]
    assert report["by_face_tone"]["sample"]["totals"]["candidate"] == 1
    assert report["totals"] == dict(candidate=1, reference=1, tie=1, unusable=1, missing=0)
    with pytest.raises(ValueError):
        panel(key, [ballots[0], ballots[0], ballots[2]])
    with pytest.raises(ValueError):
        edit(key, ballots[0])
    ballots[0]["faceVotes"].clear()
    incomplete = panel(key, ballots)
    assert not incomplete["panel"]["complete"] and "wilson_95" not in incomplete["by_shoot"]
    assert incomplete["faces"]["totals"]["missing"] == 1


def test_panel_does_not_hide_failed_renders(tmp_path):
    panel = runpy.run_path(str(SCRIPTS / "score-review.py"))["score_panel"]
    a, b, out = (tmp_path / name for name in "abc")
    for folder in (a, b):
        folder.mkdir()
        Image.new("RGB", (20, 20)).save(folder / "ok.jpg")
    shoots = {"ok.jpg": "event1", "missing.jpg": "event2"}
    build(a, b, out, list(shoots), {}, shoots, reviewers=2)
    key = json.loads((out / "key.json").read_text())
    ballots = [dict(session=r["session"], total=1, votes={"1": r["sides"][0]}) for r in key["panel"]]
    report = panel(key, ballots)
    assert report["expected"] == 2 and len(report["render_failures"]) == 1
    assert not report["panel"]["complete"] and "wilson_95" not in report["by_shoot"]


@pytest.mark.parametrize("grouped", [False, True])
def test_pending_face_vote_withholds_interval(grouped):
    key = dict(session="s", pairs=[dict(pair=1, file="p", candidate="A", face_count=1)])
    if grouped:
        key["shoots"] = {"p": "event"}
    report = edit(key, dict(session="s", total=1, votes={"1": "A"}))
    assert not report["complete"] and "wilson_95" not in report.get("by_shoot", report)
    if grouped:
        assert set(report["shoot_thresholds"].values()) == {None}


@pytest.mark.parametrize("wins,share,lower", [(59, False, False), (60, True, True), (100, True, True)])
def test_shoot_thresholds_are_separate_from_ballot_completion(wins, share, lower):
    key = dict(session="s", pairs=[dict(pair=n, file=str(n), candidate="A") for n in range(1, 101)],
               shoots={str(n): str(n) for n in range(1, 101)})
    ballot = dict(session="s", total=100, votes={str(n): "A" if n <= wins else "B" for n in range(1, 101)})
    result = edit(key, ballot)
    assert result["complete"]
    assert result["shoot_thresholds"] == dict(share_at_least_60_percent=share, lower_95_above_half=lower)
    ballot["votes"] = dict.fromkeys(ballot["votes"], "Tie")
    assert set(edit(key, ballot)["shoot_thresholds"].values()) == {None}


def test_per_event_thresholds_expose_hidden_misses_and_unmeasured_moments():
    labels = [dict(id=str(n), label="must", shoot="large") for n in range(99)]
    labels += [dict(id="x", label="must", shoot="small", moment="rings"),
               dict(id="y", label="reject", shoot="small")]
    common = [str(n) for n in range(99)]
    result = cull(labels, common + ["y"], common + ["x"])
    assert result["candidate"]["recall_at_least_99_percent"]
    assert result["false_keep_delta"] == 1
    assert result["by_shoot"]["large"]["candidate"]["zero_missed_moments"] is None
    small = result["by_shoot"]["small"]
    assert not small["candidate"]["recall_at_least_99_percent"]
    assert not small["candidate"]["zero_missed_moments"]
    assert small["reference"]["zero_missed_moments"]


def test_preview_comparison_matches_normalized_faces_and_rejects_wrong_geometry(tmp_path):
    import hashlib

    check = runpy.run_path(str(SCRIPTS / "check-face-highlights.py"))["check"]
    folder = tmp_path / "previews"
    folder.mkdir()
    name = "photo.jpg"
    Image.new("RGB", (400, 200), "#705444").save(tmp_path / name, quality=100)
    digest = hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
    frame = dict(filename=name, file_hash="sha256:" + digest, faces=[
        dict(main=True, bbox=[0, 0, .5, 1]), dict(main=True, bbox=[.8, .8, .06, .06])])

    def measure(w, h, color):
        Image.new("RGB", (w, h), color).save(folder / name, quality=100)
        return check([frame], tmp_path, tmp_path, previews=folder)["preview"]

    same = measure(101, 50, "#705444")
    assert same["photos"] == same["faces"] == same["small_skipped"] == 1
    assert same["delta_e76"]["maximum"] < .1
    assert not same["lightness"]["review"]
    changed = measure(100, 50, "#d08060")
    assert changed["delta_e76"]["review"][0]["face"] == 1
    assert changed["lightness"]["maximum"] > 10
    assert name not in json.dumps(changed)
    with pytest.raises(ValueError, match="Preview geometry"):
        measure(60, 100, "#705444")


def test_motion_check_counts_wrong_and_out_of_window_sources_separately(monkeypatch):
    evaluate = runpy.run_path(str(SCRIPTS / "benchmark-tracks.py"))["score_sources"]

    def run(size, labels):
        frames = [dict(filename=str(i), faces=[dict(bbox=[.25,.25,.2,.3])]) for i in range(size)]
        return evaluate(frames, labels)

    assert run(2, [[1], [1]])["correct"] == 1
    assert run(2, [[1], [2]]) == dict(targets=1, possible=0, correct=0, wrong=1, expired=0, unavailable=0)
    assert run(1, [[1]])["unavailable"] == 1

    def force_distant(frames):
        for row in frames:
            row["blink_faces"] = []
        frames[0]["blink_faces"] = [dict(face_idx=0, person_key=frames[0]["faces"][0]["person_key"],
                                         donor_frame_id="9")]

    monkeypatch.setitem(evaluate.__globals__, "assign_open_eye_alternates", force_distant)
    assert run(10, [[1]]*10)["expired"] == 1


def test_motion_offsets_partition_frame_numbers_including_partial_burst():
    from io import BytesIO
    from zipfile import ZipFile
    bench = runpy.run_path(str(SCRIPTS / "benchmark-tracks.py"))
    bench["LENGTH"][1] = 13
    with ZipFile(BytesIO(), mode="w") as archive:
        archive.writestr("HT21Labels/train/HT21-01/gt/gt.txt", "".join(
            f"{i},{100+i},40,12,120,90,1,1\n" for i in range(1, 14)))
        measured = []
        for offset in range(5):
            frames, labels = bench["sequence"](archive, 1, offset)
            indices = [int(frame["filename"].split(".")[0]) for frame in frames]
            assert indices == list(range(1+offset, 14, 5))
            assert labels == [[100+i] for i in indices]
            measured.extend(indices)
        assert sorted(measured) == list(range(1, 14))
        with pytest.raises(ValueError, match="Offset"):
            bench["sequence"](archive, 1, 5)


def test_compact_review_keeps_orientation_and_display_without_ratings(tmp_path):
    import hashlib
    import shutil

    if not shutil.which("exiftool"):
        pytest.skip("Compact JPEG review requires ExifTool")
    kit = runpy.run_path(str(SCRIPTS / "label-culling.py"))
    source = tmp_path / "untouched-private.jpg"
    exif = Image.Exif()
    exif[274], exif[315], exif[18246] = 6, "Secret Author", 5
    Image.new("RGB", (640, 360), "blue").save(source, exif=exif, comment=b"Private pick")
    original = source.read_bytes()
    manifest = {source.name: dict(sha256=hashlib.sha256(original).hexdigest(),
                                  group="private-group", shoot="private-shoot")}
    out = tmp_path / "test"
    kit["build"](tmp_path, manifest, out, compact=True)
    assert source.read_bytes() == original
    review = out / "Review"
    assert "private" not in (review / "index.html").read_text()
    for name in ("1.jpg", "1-thumb.jpg"):
        assert b"Secret Author" not in (review / name).read_bytes()
        with Image.open(review / name) as image:
            assert 18246 not in image.getexif() and not image.info.get("comment")
            if name == "1.jpg":
                assert image.getexif()[274] == 6
            else:
                assert image.width < image.height <= 192


def test_invalid_saved_review_cannot_be_scored():
    decode = runpy.run_path(str(SCRIPTS / "label-culling.py"))["decode"]
    key = dict(session="same", frames=[dict(id="1")])
    for row in (None, [], "unknown", dict(eyes="clear", label="must", moment=4),
                dict(eyes="clear", label="must", moment="x" * 101)):
        with pytest.raises(ValueError):
            decode(key, dict(session="same", labels={"1": row}))
    with pytest.raises(ValueError):
        decode(key, {})
