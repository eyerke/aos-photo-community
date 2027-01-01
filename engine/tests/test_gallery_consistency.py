"""Regression tests for full-selection, read-only consistency triage."""

from io import BytesIO

import numpy as np
from PIL import Image

from aos_engine import studio_mcp, studio_sequence as seq
from aos_photo.gallery_session import _summarize


def test_style_only_in_similar_edited_triplet(monkeypatch):
    rng = np.random.default_rng(3)
    tiles = rng.integers(35, 210, (9, 9), dtype=np.uint8)
    def render(luma, color):
        im = Image.fromarray(np.stack([luma + color, luma, luma - color], axis=2))
        buf = BytesIO()
        im.resize((360, 360)).save(buf, "PNG")
        return buf.getvalue()

    color, mono = render(tiles, 28), render(tiles, 0)
    rows = [dict(id=str(i), source="edit", time=i, pick=1, misfire=False,
                 camera="A", lens="35", focal=35, group_id="g", scene_id="s",
                 protected=False) for i in range(3)]
    files = [color, mono, color]
    monkeypatch.setattr(seq, "_rows", lambda *a: rows)
    monkeypatch.setattr(seq, "_sample", lambda e, f: (files[int(f["id"])], "v"))
    def scan():
        return seq.scan(None, "shoot", "edited")

    assert scan()["styleBreaks"] == [["1", "0", "2"]]
    assert not scan()["checks"]
    for field, value in (("time", 500), ("time", None), ("camera", "B"),
                         ("source", "camera"), ("pick", -1), ("misfire", True)):
        before = rows[1][field]
        rows[1][field] = value
        assert not scan()["styleBreaks"]
        rows[1][field] = before
    for other in (mono, render(tiles[::-1], 28), render(tiles, 2)):
        files[2] = other
        assert not scan()["styleBreaks"]


def test_full_selection_and_bounded_pages():
    handles = [f"{i:024x}" for i in range(2001)]
    assert studio_mcp.valid("audit_gallery", {"photos": handles[:-1]})
    assert not studio_mcp.valid("audit_gallery", {"photos": handles})
    assert not studio_mcp.valid("audit_lighting", {"photos": handles[:501]})
    for section in ["style", "consensus"]:
        assert studio_mcp.valid("gallery_status", dict(review=handles[0], section=section, offset=1980))


def test_no_kept_or_pair_in_consensus():
    handles = {k: str(i) for i, k in enumerate("abcd")}
    checks = [dict(axis="light", pair=i == 1, difference=-8, support=1 if i == 1 else 2,
                   neighbors=3, frames=[{"id": k}, {"id": "d"}]) for i, k in enumerate("abc")]
    report = dict(total=4, eligible=4, read=4, unmatched=0, incomplete=[], unedited=[],
                  faces=dict(measured=1, unavailable=0, checks=[dict(kept=True, reason="black",
                             faces=1, source="edit", editable=True)]),
                  nearby=dict(compared=4, checks=checks, styleBreaks=[["a","b","c"]]),
                  rows=[dict(id="a", nearby=0, face=0), dict(id="b", nearby=1),
                        dict(id="c", nearby=2)])
    summary, groups = _summarize(report, handles)
    assert not groups["style"]
    assert summary["counts"]["consensus"] == 1
    assert groups["consensus"][0]["photo"] == "2"
    assert groups["consensus"][0]["comparison"]["difference"] == -8


def test_region_requires_supported_geometry_time_and_evidence():
    from aos_engine.studio_gallery import _region_sample, _region_drift

    box = dict(left=.3, right=.7, top=.3, bottom=.7)
    def sample(v, time=1):
        return _region_sample({"time": time}, Image.new("RGB", (250,250), v), box)
    assert sample("white") is None
    assert sample("black") is None
    assert sample("gray", None) is None
    ref = sample((170,130,110))
    dark = sample((115,80,60))
    readings = dict(a=dark, b=ref, c=ref)
    links = {"a": [("b", None, .95), ("c", None, .96)]}
    result = _region_drift(readings, links)
    assert result["compared"] == 1
    assert result["checks"][0]["axis"] == "light"
    assert result["checks"][0]["difference"] < 0
    for other in (dark, sample((170,130,110), 50), (1,.1,*ref[2:])):
        assert not _region_drift(dict(readings, c=other), links)["checks"]
    assert not _region_drift(readings, {"a": links["a"][:1]})["checks"]


def test_mutual_opposition_is_one_open_pair():
    def vote(fid, delta):
        return fid, np.array([delta, 0, 0]), .94
    links = dict(a=[vote("b", 24), vote("c", 22)], b=[vote("a", -24), vote("d", -22)])
    items = [seq._issue(fid,v) for fid,v in links.items()]
    result = seq._resolve_conflicts(items, links)
    assert len(result) == 1 and result[0]["pair"] and result[0]["frames"] == ["a","b"]


def test_similar_scene_requires_two_matching_real_embeddings_and_stable_light():
    from aos_engine.studio_context import Context
    import json
    from types import SimpleNamespace

    def run(time=10, backend="onnx", ref=105, lens="35"):
        data = dict(dinov2_backend=backend, pixels_available=True, dinov2=[1.]*384)
        ctx = Context(SimpleNamespace(db=SimpleNamespace(
            query_one=lambda *_: dict(embedding_json=json.dumps(data)))))
        for i, v in enumerate([150,100,ref]):
            ctx.observe(dict(id=str(i), source="edit", camera="A", shoot_id="s",
                             lens="35" if i<2 else lens, time=i if i<2 else time),
                        dict(mono=False,lab=np.full((36,36,3),[v,125,129])))
        return ctx.report()
    assert run()["checks"][0]["frames"] == ["0","1","2"]
    assert not run(time=100)["checks"]
    assert not run(backend="fixture")["checks"]
    assert not run(lens="85")["checks"]
    assert not run(ref=130)["checks"]


def test_anchor_sets_require_consensus_and_direct_similarity():
    from types import SimpleNamespace
    from aos_engine.studio_context import reference_sets
    links = {i: {k: .85 for k in "abcdef" if k != i} for i in "abcdef"}
    stats = {i: np.full((3, 3), 100.) for i in links}
    ctx = SimpleNamespace(matches=links, stats=stats)
    stats["e"][:, 0] += 30
    stats["f"][2, 2] += 20  # no consistent change across quartiles
    votes = {"e": [(k, np.array([28., 0., 0.]), .95) for k in "ab"]}
    a, = reference_sets(ctx, votes)
    assert a["anchor"] in "abcd" and a["stable"] == 4
    assert a["checks"] == [dict(id="e", axis="light", difference=11.8)]
    for peers in ([], votes["e"][:1], [votes["e"][0], ("b", np.zeros(3), .95)],
                  [votes["e"][0], ("b", np.ones(3) * 30, .88)]):
        group, = reference_sets(ctx, {"e": peers})
        assert not group["checks"] and group["held"] == 1
    assert not reference_sets(ctx, votes, {"c", "d"})
    b, = reference_sets(ctx, votes, {"e"})
    assert not b["checks"] and "e" not in b["members"]
    links["d"].pop("c")
    links["c"].pop("d")
    assert not reference_sets(ctx, votes, {"a", "b", "e"})
    stats["a"][0, 0] = np.nan
    assert not reference_sets(ctx, votes)


def test_anchor_sets_disjoint_and_bounded():
    from types import SimpleNamespace
    from aos_engine.studio_context import reference_sets
    ids = [str(i) for i in range(40)]
    links = {i: {k: .85 for k in ids if k != i} for i in ids}
    stats = {i: np.full((3, 3), 100.) for i in ids}
    runs = reference_sets(SimpleNamespace(matches=links, stats=stats), {})
    members = [k for s in runs for k in s["members"]]
    assert len(members) == len(set(members)) == 40
    assert all(3 <= len(s["members"]) <= 16 for s in runs)
    assert studio_mcp.valid("gallery_status", dict(review="a"*24, section="anchors", offset=0))


def test_anchor_session_uses_only_handles_and_excludes_kept_groups():
    handles = {k: f"{i:024x}" for i, k in enumerate("abcdefgh")}
    report = dict(total=8, eligible=8, read=8, unmatched=0, incomplete=[], unedited=[],
                  faces=dict(measured=1, unavailable=0, checks=[dict(kept=True, reason="black",
                             faces=1, source="edit", editable=True)]),
                  nearby=dict(compared=0, checks=[]), rows=[dict(id="a", face=0)],
                  anchors=[dict(anchor=s[0], members=list(s), stable=3,
                                checks=[dict(id=s[3], axis="warmth", difference=-8)])
                           for s in ("abcd", "efgh")])
    summary, groups = _summarize(report, handles)
    assert summary["anchorCoverage"] == 4 and summary["anchorChecks"] == 1
    assert groups["anchors"] == [dict(photo=handles["e"], stable=3, held=0,
        members=[handles[k] for k in "efgh"],
        checks=[dict(photo=handles["h"], axis="warmth", difference=-8)])]
    del report["anchors"]
    assert not _summarize(report, handles)[1]["anchors"]


def test_renderer_comparison_is_signed_and_rejects_weak_evidence():
    from io import BytesIO
    from PIL import Image
    import numpy as np
    from aos_engine.studio_sequence import renderer_difference

    def picture(a):
        buf = BytesIO()
        Image.fromarray(a.astype("uint8")).save(buf, "PNG")
        return buf.getvalue()

    y, x = np.indices((400, 400))
    a = np.where((x-170)**2+(y-190)**2 < 135**2, 65, 205)
    a = a + 12 * np.sin(x / 22) + 5 * np.cos(y / 18)
    delta = renderer_difference(picture(a + 10), picture(a))
    assert delta["aligned"] and delta["overall"]["light"] > 2
    assert delta["shadows"]["light"] > 2 and delta["highlights"]["light"] > 2
    assert delta["overall"]["warmth"] == 0
    assert not renderer_difference(picture(a), picture(a[:180]))["aligned"]
    assert not renderer_difference(picture(a), picture(a * 0 + 110))["aligned"]
    dark = renderer_difference(picture(a * .5), picture(a * .5))
    assert dark["aligned"] and "highlights" not in dark
