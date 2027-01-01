import io
from types import SimpleNamespace

import pytest
from PIL import Image

from aos_engine import adobe_develop as ad
from aos_engine.service import Engine


def packet(temp=3651):
    return f'<x xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" crs:Temperature="{temp}" crs:Tint="+16" crs:Exposure2012="+1.27"/>'


@pytest.fixture
def setup(tmp_path, monkeypatch):
    raw = tmp_path / "photo.ARW"
    raw.write_bytes(b"A" * 8192)
    raw.with_suffix(".xmp").write_bytes(b"protected")
    f = dict(path=str(raw), shoot_id="shoot", file_size=8192, file_hash=ad.content_hash(raw), orientation=8)
    e = SimpleNamespace(root=tmp_path, get_frame=lambda _: f, prediction=lambda _: {"local": None},
                        write_xmp=lambda *a, **kw: {"text": packet()}, log=lambda _: None,
                        _preview_size=Engine._preview_size)
    calls = []
    def convert(binary, paths, out, cancelled, *, edge):
        stage, = paths
        assert stage != raw and stage.with_suffix(".xmp").read_text().startswith("<x ")
        assert stage.read_bytes() == raw.read_bytes() and edge is None
        calls.append(stage)
    buf = io.BytesIO()
    Image.new("RGB", (1330, 960), "green").save(buf, format="JPEG")
    monkeypatch.setattr(ad.proxy, "converter", lambda: "verified")
    monkeypatch.setattr(ad.proxy, "_convert", convert)
    monkeypatch.setattr(ad, "_extract", lambda *args, **kw: buf.getvalue())
    monkeypatch.setattr(ad.shutil, "disk_usage", lambda _: SimpleNamespace(free=2**38))
    return e, f, raw, calls


def test_current_display_uses_isolated_xmp_and_reuses_only_current_packet(setup):
    e, f, raw, calls = setup
    assert not ad.preview(e, "frm_test", cached_only=True)
    first = ad.preview(e, "frm_test")
    assert first and not calls[0].exists()
    with Image.open(first) as im:
        assert im.size == (960, 1330) and im.info["icc_profile"] and not im.getexif()
    assert ad.preview(e, "frm_test") == first and len(calls) == 1
    e.write_xmp = lambda *a, **kw: {"text": packet(4000)}
    assert not ad.preview(e, "frm_test", cached_only=True)
    assert ad.preview(e, "frm_test") != first and len(calls) == 2
    assert raw.with_suffix(".xmp").read_bytes() == b"protected"


@pytest.mark.parametrize("case", ["changed", "wrong_hash", "unavailable", "low_space", "bad_jpeg", "partial",
                                  "local", "blink_patch", "preview_only", "inbound_json"])
def test_native_fallback_without_stale_output(setup, monkeypatch, case):
    e, f, raw, calls = setup
    if case == "changed":
        def extract(*args, **kw):
            e.write_xmp = lambda *a, **kw: {"text": packet(4400)}
            return original(*args, **kw)
        original = ad._extract
        monkeypatch.setattr(ad, "_extract", extract)
    elif case == "wrong_hash":
        raw.write_bytes(b"B" * 8192)
    elif case == "unavailable":
        monkeypatch.setattr(ad.proxy, "converter", lambda: None)
    elif case == "low_space":
        monkeypatch.setattr(ad.shutil, "disk_usage", lambda _: SimpleNamespace(free=10))
    elif case in ("bad_jpeg", "partial"):
        monkeypatch.setattr(ad, "_extract", lambda *args, **kw: b"bad" if case == "bad_jpeg" else None)
    elif case == "local":
        e.prediction = lambda _: {"local":{"skin":.6}}
    else:
        f[case] = True
    assert ad.preview(e, "frm_test") is None
    assert not list(e.root.glob(".adobe-*")) and not list(e.root.rglob("*.jpg"))
    assert raw.with_suffix(".xmp").read_bytes() == b"protected"


def test_converter_ignoring_white_balance_is_rejected(tmp_path, monkeypatch):
    dng = tmp_path / "test.dng"
    dng.write_bytes(b"x" * 4096)
    monkeypatch.setattr(ad.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0, stdout=packet(5550).encode()))
    assert not ad._extract(dng, packet())


def test_transient_full_size_does_not_use_lossy_resize(setup, monkeypatch):
    e, frame, raw, calls = setup
    def convert(binary, sources, out, cancelled, *, edge):
        assert edge is None
        assert sources[0].with_suffix(".xmp").read_text() == packet()
        calls.append(sources[0])
    stream = io.BytesIO()
    Image.new("RGB", (3024, 2016), "blue").save(stream, "JPEG")
    monkeypatch.setattr(ad.proxy, "_convert", convert)
    monkeypatch.setattr(ad, "_extract", lambda dng, text, *, full: stream.getvalue() if full else None)
    pixels = ad.print_pixels(e, dict(frame, id="frm_test"))
    assert pixels.shape == (3024, 2016, 3) and pixels.dtype.name == "float32"
    assert pixels[0, 0, 2] > .98 and not calls[0].exists()
    assert not list(e.root.rglob("*.jpg"))


def test_draft_keeps_current_packet_and_sidecars_private(setup, monkeypatch):
    from threading import Lock
    e, frame, raw, calls = setup
    fid = "frm_test"
    frame["id"] = fid
    e._sidecar_lock = Lock()
    e.prediction = lambda _: {"frame_id":fid,"sliders":[{"name":"Temperature","value":3651}]}
    def draft(sid, beside, ids, *, delivery_frame, draft_prediction):
        assert not beside and ids is None and delivery_frame["id"] == fid
        row = draft_prediction["sliders"][0]
        assert row["override"] == row["value"] == 4100
        return {"text":packet(4100)}
    e._write_xmp = draft
    buf = io.BytesIO()
    Image.new("RGB", (1440, 960), "blue").save(buf, "JPEG")
    def extract(path, text, *, full):
        assert full and text == packet(4100)
        return buf.getvalue()
    monkeypatch.setattr(ad, "_extract", extract)
    assert ad.slider(e, fid, "Temperature", 4100).startswith(b"\xff\xd8")
    assert not ad.preview(e, fid, cached_only=True)
    assert not calls[0].exists() and raw.with_suffix(".xmp").read_bytes() == b"protected"


def test_invalid_draft_cannot_write(data_root):
    e = Engine(data_root)
    with pytest.raises(ValueError, match="matching frame"):
        e._write_xmp("a", True, None, delivery_frame=None, draft_prediction={"frame_id":"b"})
    assert not list(e.root.rglob("*.xmp"))


def test_full_timeout_cleans_private_work_and_releases_capacity(setup, monkeypatch):
    from threading import BoundedSemaphore
    e, frame, raw, calls = setup
    monkeypatch.setattr(ad, "_slots", BoundedSemaphore(1))

    def timeout(binary, sources, out, cancelled, *, edge):
        calls.extend(sources)
        raise TimeoutError("DNG preparation timed out")

    monkeypatch.setattr(ad.proxy, "_convert", timeout)
    with pytest.raises(TimeoutError):
        ad.print_pixels(e, dict(frame, id="frm_test"))
    assert calls and not calls[0].parent.exists()
    assert ad._slots.acquire(blocking=False)
    ad._slots.release()
    assert raw.with_suffix(".xmp").read_bytes() == b"protected"


@pytest.mark.parametrize("field", ["Temperature", "Tint", "Highlights2012", "Shadows2012",
                                   "Exposure2012", "Whites2012", "Blacks2012", "Clarity2012",
                                   "Texture", "Vibrance", "Saturation", "Contrast2012"])
@pytest.mark.parametrize("mismatch", ["ignored", "different"])
def test_reject_converted_dng_with_wrong_adjustment(tmp_path, monkeypatch, field, mismatch):
    from xml.etree import ElementTree as ET
    dng = tmp_path / "test.dng"
    dng.write_bytes(b"x" * 4096)
    tag = "{http://ns.adobe.com/camera-raw-settings/1.0/}" + field
    node = ET.fromstring(packet())
    node.set(tag, "5200" if field == "Temperature" else "-15")
    expected = ET.tostring(node)
    if mismatch == "ignored":
        del node.attrib[tag]
    else:
        node.set(tag, "4400" if field == "Temperature" else "5")
    result = SimpleNamespace(returncode=0, stdout=ET.tostring(node))
    monkeypatch.setattr(ad.subprocess, "run", lambda *a, **kw: result)
    assert ad._extract(dng, expected, full=True) is None


def test_constrained_disk_keeps_small_proof_but_never_upscales_print(setup, monkeypatch):
    e, frame, raw, calls = setup
    monkeypatch.setattr(ad.shutil, "disk_usage", lambda _: SimpleNamespace(free=8 * 1024**3 + 16384))
    monkeypatch.setattr(ad.proxy, "_convert", lambda *args, edge: calls.append(edge))
    assert ad.preview(e, "frm_test")
    assert ad.print_pixels(e, dict(frame, id="frm_test")) is None
    with pytest.raises(OSError, match="Free space"):
        ad.print_pixels(e, dict(frame, id="frm_test"), require_converter=True)
    assert calls == [2048]


@pytest.mark.parametrize("endian", ["<", ">"])
def test_read_embedded_xmp_without_helper(tmp_path, endian):
    import struct
    path = tmp_path / "test.dng"
    data = packet().encode()
    header = (b"II" if endian == "<" else b"MM") + struct.pack(endian + "HIH", 42, 8, 1)
    entry = struct.pack(endian + "HHIII", 700, 1, len(data), 26, 0)
    path.write_bytes(header + entry + data)
    assert ad._embedded_xmp(path) == data
    for broken in (header[:5], header + entry[:-6], header + entry + data[:-2],
                   header + struct.pack(endian + "HHIII", 700, 1, 2**28, 26, 0)):
        path.write_bytes(broken)
        assert ad._embedded_xmp(path) is None


def test_draft_reused_only_when_exact_packet_committed(setup):
    e, frame, raw, calls = setup
    fid = "frm_test"
    plan = ad._plan(e, fid)
    data = ad._transient(e, fid, plan, "verified", packet(4912), full=False)
    assert not ad.preview(e, fid, cached_only=True)
    e.write_xmp = lambda *a, **kw: {"text": packet(4912)}
    assert ad.Path(ad.preview(e, fid)).read_bytes() == data
    assert len(calls) == 1
    e.write_xmp = lambda *a, **kw: {"text": packet(4913)}
    assert ad.preview(e, fid) and len(calls) == 2
    raw.write_bytes(b"C" * 8192)
    assert not ad.preview(e, fid)


def test_duplicate_proofs_share_conversion_and_bound_memory(setup):
    from concurrent.futures import ThreadPoolExecutor
    e, _, _, calls = setup
    fid = "frm_test"
    plan = ad._plan(e, fid)

    def proof(temp):
        return ad._transient(e, fid, plan, "verified", packet(temp), full=False)

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(proof, [5000, 5000])
    assert a and a == b and len(calls) == 1
    for temp in range(5001, 5014):
        assert proof(temp)
    assert len(e._adobe_proofs) == 12
    assert proof(5000) and len(calls) == 15


def test_review_ahead_coalesces_navigation_and_stays_in_shoot(monkeypatch):
    from threading import Event
    started, release = Event(), Event()
    seen = []

    def render(engine, fid):
        seen.append(fid)
        if fid == "first":
            started.set()
            release.wait(3)

    def frame(fid):
        return dict(id=fid, filename="same.ARW", sort_index=2, shoot_id="other" if fid == "outside" else "a")

    def query(sql, args):
        assert args[:3] == ("a", 2, "same.ARW")
        return {"id": {"first": "second", "third": "fourth", "last": "outside"}[args[3]]}

    engine = SimpleNamespace(get_frame=frame, db=SimpleNamespace(query_one=query), log=seen.append)
    monkeypatch.setattr(ad.proxy, "converter", lambda: "ok")
    monkeypatch.setattr(ad, "preview", render)
    worker = ad.ReviewAhead(engine)
    try:
        worker.focus(frame("first"))
        assert started.wait(3)
        worker.focus(frame("second"))
        worker.focus(frame("third"))
        release.set()
        worker.pending.result(3)
        worker.focus(frame("last"))
        worker.pending.result(3)
    finally:
        release.set()
        worker.close()
    worker.focus(frame("after-close"))
    assert seen == ["first", "third", "fourth", "last"]


def test_review_ahead_skips_unavailable_converter(monkeypatch):
    monkeypatch.setattr(ad.proxy, "converter", lambda: None)
    calls = []
    worker = ad.ReviewAhead(SimpleNamespace(log=calls.append))
    try:
        worker.focus(dict(id="one", filename="1.ARW", sort_index=1, shoot_id="a"))
        worker.pending.result(3)
    finally:
        worker.close()
    assert not calls


def test_newest_slider_stops_obsolete_work_without_publishing_it(setup, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import BoundedSemaphore, Event, Lock

    e, frame, raw, calls = setup
    e._sidecar_lock = Lock()
    e.prediction = lambda _: {"sliders": [{"name": "Temperature", "value": 3651}]}
    e._write_xmp = lambda *a, draft_prediction, **kw: {
        "text": packet(draft_prediction["sliders"][0]["value"])}
    monkeypatch.setattr(ad, "_slots", BoundedSemaphore(1))
    started = Event()
    stopped = Event()
    original = ad.proxy._convert

    def convert(binary, paths, out, cancelled, *, edge):
        original(binary, paths, out, cancelled, edge=edge)
        if len(calls) == 1:
            started.set()
            for _ in range(500):
                if cancelled():
                    stopped.set()
                    return
                stopped.wait(.005)
            pytest.fail("obsolete converter was never stopped")
        assert not cancelled()

    monkeypatch.setattr(ad.proxy, "_convert", convert)
    with ThreadPoolExecutor(2) as pool:
        old = pool.submit(ad.slider, e, "frm_test", "Temperature", 4100)
        assert started.wait(3)
        current = ad.slider(e, "frm_test", "Temperature", 4200)
        with pytest.raises(RuntimeError):
            old.result(timeout=3)
    assert stopped.is_set() and current.startswith(b"\xff\xd8")
    assert not e._active_drafts and len(e._adobe_proofs) == 1
    with ad._slots:
        assert ad.slider(e, "frm_test", "Temperature", 4200) == current
        with pytest.raises(RuntimeError, match="busy"):
            ad.slider(e, "frm_test", "Temperature", 4100)
    assert len(calls) == 2 and all(not path.exists() for path in calls)
    assert raw.with_suffix(".xmp").read_bytes() == b"protected"


def test_draft_lifetime_is_scoped_to_engine_frame_and_adjustment():
    first, second = SimpleNamespace(), SimpleNamespace()
    with ad._latest(first, "a", "Tint", 1) as old, \
            ad._latest(first, "b", "Tint", 2) as other, \
            ad._latest(second, "a", "Tint", 3) as independent:
        with ad._latest(first, "a", "Tint", 1) as same:
            assert not old() and not same()
        with ad._latest(first, "a", "Shadows2012", 1) as latest:
            assert old() and not latest() and not other() and not independent()
        assert old()
    assert not first._active_drafts and not second._active_drafts


def test_review_ahead_follows_reverse_navigation_and_resets_between_shoots(monkeypatch):
    import sqlite3
    db = sqlite3.connect(":memory:", check_same_thread=False)
    db.execute("create table frames(shoot_id,sort_index,filename,id)")
    db.executemany("insert into frames values(?,?,?,?)",
                   [(s, 2, "tie", i) for s, i in zip("aaabb", "01234")])
    def frame(i):
        return dict(shoot_id="a" if i < "3" else "b", sort_index=2, filename="tie", id=i)
    def query(sql, args):
        row = db.execute(sql, args).fetchone()
        return {"id": row[0]} if row else None
    seen = []
    monkeypatch.setattr(ad.proxy, "converter", lambda: "verified")
    monkeypatch.setattr(ad, "preview", lambda e, fid: seen.append(fid))
    worker = ad.ReviewAhead(SimpleNamespace(db=SimpleNamespace(query_one=query),
                                           get_frame=frame, log=seen.append))
    try:
        for i in "2113":
            worker.focus(frame(i))
            worker.pending.result(3)
    finally:
        worker.close()
        db.close()
    assert seen == list("2101034")


def test_display_upgrades_reduced_cache_and_respects_orientation(setup, monkeypatch):
    e, f, raw, calls = setup
    budget = SimpleNamespace(free=8 * 1024**3 + 16384)
    monkeypatch.setattr(ad.shutil, "disk_usage", lambda _: budget)
    monkeypatch.setattr(ad.proxy, "_convert", lambda *args, edge: calls.append(edge))
    small = ad.preview(e, "frm_test")
    assert small and ad.preview(e, "frm_test", cached_only=True) == small
    budget.free = 2**38
    assert ad.preview(e, "frm_test", cached_only=True) is None
    full = ad.preview(e, "frm_test")
    assert full and full != small and calls == [2048, None]
    budget.free = 0
    assert ad.preview(e, "frm_test") == full
    f["orientation"] = 1
    assert not ad.preview(e, "frm_test", cached_only=True)


def test_disk_pressure_mid_request_cannot_publish_reduced_as_full(setup, monkeypatch):
    e, f, raw, calls = setup
    space = iter([2**38, 2**38, 8 * 1024**3 + 16384, 8 * 1024**3 + 16384])
    monkeypatch.setattr(ad.shutil, "disk_usage", lambda _: SimpleNamespace(free=next(space)))
    assert ad.preview(e, "frm_test") is None
    assert not calls and not ad._plan(e, "frm_test")[3].exists()


@pytest.mark.parametrize("size", [(6000, 4000), (4000, 6000), (5304, 7952), (4095, 3011), (500, 400)])
def test_display_bands_match_serial_pixels(size, monkeypatch):
    from aos_engine.raw_decode import _resize_display

    monkeypatch.setattr(ad.os, "cpu_count", lambda: 12)
    # Nonuniform detail exposes seams, pass-order differences and axis swaps.
    image = Image.effect_noise(size, 90).convert("RGB")
    expected = _resize_display(image, 2048)
    actual = ad._display_resize(image, 2048)
    assert expected.size == actual.size
    assert expected.tobytes() == actual.tobytes()


def test_only_global_adjustments_count():
    xml = """<x xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
                xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/">
      <rdf:RDF><rdf:Description crs:Vibrance="+8">
        <crs:Texture>-15</crs:Texture>
        <crs:Look><rdf:Description crs:Vibrance="0" crs:Texture="0"/></crs:Look>
      </rdf:Description></rdf:RDF></x>"""
    assert ad._recipe(xml) == {"Vibrance": 8, "Texture": -15}
    for value in ("nan", "inf", "-inf", "oops", "1"):
        with pytest.raises(ValueError):
            ad._recipe(xml.replace("<crs:Look>", f"<crs:Texture>{value}</crs:Texture><crs:Look>"))


def test_unverified_print_does_not_silently_switch_renderers(setup, monkeypatch):
    e, frame, raw, calls = setup
    monkeypatch.setattr(ad, "_extract", lambda *a, **kw: None)
    with pytest.raises(ValueError, match="verify"):
        ad.print_pixels(e, dict(frame, id="frm_test"))
    assert calls and not calls[0].parent.exists()


def test_first_handoff_attribute_order_does_not_discard_cached_proof(setup):
    e, _, raw, calls = setup
    first = ad.preview(e, "frm_test")
    xml = packet().replace('crs:Temperature="3651" crs:Tint="+16"', 'crs:Tint="+16" crs:Temperature="3651"')
    assert xml != packet()
    e.write_xmp = lambda *a, **kw: {"text": xml}
    assert first and ad.preview(e, "frm_test", cached_only=True) == first
    xml = xml.replace('/>', ' crs:CropTop="0.01"/>')
    assert not ad.preview(e, "frm_test", cached_only=True)
    assert len(calls) == 1 and raw.with_suffix(".xmp").read_bytes() == b"protected"


def test_personal_margins_only_match_same_prediction_and_exact_emitted_crop():
    from aos_engine.xmp import render_xmp, same_personal_crop

    margins = dict(CropTop=.01123456, CropBottom=.98876544, CropLeft=.02, CropRight=.98)
    xml = render_xmp(dict(margins, CropAngle=-1.04, HasCrop=True), {}, "test", "prd_one")
    assert same_personal_crop(xml, "prd_one", -1.04, margins)
    assert not same_personal_crop(xml, "prd_two", -1.04, margins)
    assert not same_personal_crop(xml, "prd_one", -1.03, margins)
    assert not same_personal_crop(xml, "prd_one", -1.04, {})
    assert not same_personal_crop(xml, "prd_one", -1.04, dict(margins, CropRight=.97))
    assert not same_personal_crop(xml.replace('HasCrop="True"', 'HasCrop="False"'), "prd_one", -1.04, margins)


def test_reopening_returned_sidecar_keeps_exact_full_prediction_margins(tmp_path):
    from aos_engine.xmp import render_xmp
    from xml.etree import ElementTree as ET

    margins = dict(CropTop=.01123456, CropBottom=.98876544, CropLeft=.02, CropRight=.98)
    ordinary = dict(CropTop=.019, CropBottom=.981, CropLeft=.014, CropRight=.986)
    sliders = dict(CropAngle=1.04, HasCrop=True, Exposure2012=.48)
    raw = tmp_path / "frame.ARW"
    original = render_xmp({**sliders, **margins}, {}, "test", "prd_one")
    path = raw.with_suffix(".xmp")
    path.write_text(original)
    result = Engine._sidecar_text(
        None, raw, {**sliders, **ordinary}, {}, "test", "prd_one",
        tmp_path / "stage", "frm_test", personal_crop=margins,
    )
    assert ET.canonicalize(result) == ET.canonicalize(original)
    assert path.read_text() == original


@pytest.mark.parametrize("mode", [None, "Custom", "Auto", ""])
def test_as_shot_requires_global_mode_even_with_resolved_gains(tmp_path, monkeypatch, mode):
    from xml.etree import ElementTree as ET

    ns = "{http://ns.adobe.com/camera-raw-settings/1.0/}"
    node = ET.fromstring(packet())
    for key in ("Temperature", "Tint"):
        del node.attrib[ns + key]
    node.set(ns + "WhiteBalance", "As Shot")
    expected = ET.tostring(node)
    converted = ET.fromstring(packet())
    if mode is not None:
        converted.set(ns + "WhiteBalance", mode)
    ET.SubElement(converted, ns + "Look").set(ns + "WhiteBalance", "As Shot")
    monkeypatch.setattr(ad, "_embedded_xmp", lambda _: ET.tostring(converted))
    dng = tmp_path / "test.dng"
    dng.write_bytes(b"x" * 4096)
    import rawpy

    monkeypatch.setattr(rawpy, "imread", lambda *_: pytest.fail("Unverified image decoded"))
    assert ad._extract(dng, expected, full=True) is None


def test_white_balance_mode_element_and_conflicting_attribute():
    from xml.etree import ElementTree as ET

    ns = "{http://ns.adobe.com/camera-raw-settings/1.0/}"
    node = ET.fromstring(packet())
    ET.SubElement(node, ns + "WhiteBalance").text = "As Shot"
    values = ad._recipe(ET.tostring(node))
    assert values["WhiteBalance"] == "As Shot" and values["Temperature"] == 3651
    node.set(ns + "WhiteBalance", "Custom")
    with pytest.raises(ValueError):
        ad._recipe(ET.tostring(node))


def test_handoff_reordering_during_conversion_preserves_display(setup, monkeypatch):
    engine, _, _, calls = setup
    extract = ad._extract

    def handoff(*args, **kwargs):
        reordered = packet().replace('crs:Tint="+16" crs:Exposure2012="+1.27"',
                                      'crs:Exposure2012="+1.27" crs:Tint="+16"')
        assert reordered != packet()
        engine.write_xmp = lambda *a, **kw: {"text": reordered}
        return extract(*args, **kwargs)

    monkeypatch.setattr(ad, "_extract", handoff)
    path = ad.preview(engine, "frm_test")
    assert path and ad.preview(engine, "frm_test", cached_only=True) == path
    assert len(calls) == 1


def test_duplicate_draft_after_metadata_merge_reuses_pixels_only_for_same_recipe(setup):
    engine, _, _, calls = setup
    fid = "frm_test"
    plan = ad._plan(engine, fid)
    data = ad._transient(engine, fid, plan, "verified", packet(), full=False)
    reordered = packet().replace('crs:Tint="+16" crs:Exposure2012="+1.27"',
                                  'crs:Exposure2012="+1.27" crs:Tint="+16"')
    engine.write_xmp = lambda *args, **kwargs: {"text": reordered}
    merged = ad._plan(engine, fid)
    assert merged[2] != plan[2] and merged[3] == plan[3]
    assert ad._transient(engine, fid, merged, "verified", reordered, full=False) == data
    assert len(calls) == 1
    # A mask or crop can change pixels even if every global slider is identical.
    crop = reordered.replace("/>", ' crs:CropTop="0.12"/>')
    assert ad._transient(engine, fid, merged, "verified", crop, full=False)
    assert len(calls) == 2


def test_unrelated_proof_does_not_block_cached_or_cold_request(setup, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    e, _, _, calls = setup
    fid = "frm_test"
    plan = ad._plan(e, fid)
    entered, release = Event(), Event()
    original = ad.proxy._convert
    # Reproduce the former fixed lock bucket collision deterministically.
    monkeypatch.setattr(ad, "hash", lambda _: 0, raising=False)

    def proof(temp):
        return ad._transient(e, fid, plan, "verified", packet(temp), full=False)

    cached = proof(5000)

    def slow(*args, **kwargs):
        if not entered.is_set():
            entered.set()
            assert release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(ad.proxy, "_convert", slow)
    with ThreadPoolExecutor(3) as pool:
        busy = pool.submit(proof, 5100)
        try:
            assert entered.wait(2)
            assert pool.submit(proof, 5000).result(timeout=1) == cached
            assert pool.submit(proof, 5200).result(timeout=1)
            assert not busy.done()
        finally:
            release.set()
        assert busy.result()
    assert len(calls) == 3


def test_waiting_preview_does_not_return_changed_edit(setup, monkeypatch):
    e, _, _, _ = setup
    original = ad._display_target
    checks = []

    def target(engine, plan):
        checks.append(plan)
        if len(checks) == 2:
            # An earlier renderer finished this packet while the caller
            # waited, but the photographer has since changed the edit.
            plan[3].parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (32, 32)).save(plan[3])
            e.write_xmp = lambda *args, **kwargs: {"text": packet(5050)}
        return original(engine, plan)

    monkeypatch.setattr(ad, "_display_target", target)
    assert ad.preview(e, "frm_test") is None
    assert len(checks) == 2


def test_render_locks_scoped_and_reclaimed_on_failure():
    import gc

    a, b = object(), object()
    key = ("photo", b"draft")
    with pytest.raises(RuntimeError):
        with ad._render_lock(a, "proof", key):
            assert ad._render_lock(a, "proof", key).locked()
            assert not ad._render_lock(b, "proof", key).locked()
            assert not ad._render_lock(a, "publish", key).locked()
            raise RuntimeError("conversion failed")
    gc.collect()
    assert (id(a), "proof", key) not in ad._active_locks


def test_saved_proofs_share_navigation_queue_without_prefetching_or_reversing(monkeypatch):
    from threading import Event
    started, release = Event(), Event()
    seen = []

    def render(engine, fid):
        seen.append(fid)
        if fid == "busy":
            started.set()
            release.wait(5)

    # No database on this stub. A neighbour lookup would fail and be logged.
    engine = SimpleNamespace(get_frame=lambda fid: {"shoot_id": "a"}, log=seen.append)
    monkeypatch.setattr(ad.proxy, "converter", lambda: "ok")
    monkeypatch.setattr(ad, "preview", render)
    worker = ad.ReviewAhead(engine)
    try:
        worker.backward = True
        worker.saved("a", "busy")
        assert started.wait(3)
        worker.focus(dict(id="skip", filename="1.ARW", sort_index=1, shoot_id="a"))
        pending = worker.pending
        worker.saved("a", "discard")
        assert pending.cancelled()
        position, direction = worker.position, worker.backward
        worker.saved("a", "latest")
        release.set()
        worker.pending.result(3)
        assert (worker.position, worker.backward) == (position, direction)
        worker.saved("other", "outside")
        worker.pending.result(3)
    finally:
        release.set()
        worker.close()
    worker.saved("a", "after-close")
    assert seen == ["busy", "latest"]


@pytest.mark.parametrize("changed", [False, True])
def test_foreground_joins_committed_proof_only_for_same_edit(setup, monkeypatch, changed):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    e, _, raw, calls = setup
    entered, release, waiting = Event(), Event(), Event()
    convert, lock = ad.proxy._convert, ad._render_lock

    def held(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return convert(*args, **kwargs)

    def track(engine, kind, key):
        result = lock(engine, kind, key)
        if kind == "publish" and result.locked():
            waiting.set()
        return result

    monkeypatch.setattr(ad.proxy, "_convert", held)
    monkeypatch.setattr(ad, "_render_lock", track)
    worker = ad.ReviewAhead(e)
    try:
        old = ad._plan(e, "frame")[3]
        worker.saved("shoot", "frame")
        assert entered.wait(3)
        if changed:
            e.write_xmp = lambda *a, **kw: {"text": packet(4700)}
        with ThreadPoolExecutor(max_workers=1) as pool:
            rendering = pool.submit(ad.preview, e, "frame")
            try:
                assert waiting.wait(3)
            finally:
                release.set()
            assert rendering.result(3) == str(ad._plan(e, "frame")[3])
        assert old.exists() == (not changed)
        assert len(calls) == (2 if changed else 1)
        assert raw.with_suffix(".xmp").read_bytes() == b"protected"
    finally:
        release.set()
        worker.close()


@pytest.mark.parametrize("change", ["new", "same", "other"])
def test_committed_display_interrupts_only_obsolete_conversion(setup, monkeypatch, change):
    from threading import Event
    from concurrent.futures import ThreadPoolExecutor

    engine, _, raw, calls = setup
    engine.review_ahead = worker = ad.ReviewAhead(engine)
    started, resume = Event(), Event()
    checks = []
    convert = ad.proxy._convert

    def pause(binary, sources, out, cancelled, *, edge):
        if not started.is_set():
            started.set()
            if not resume.wait(5):
                raise AssertionError("save did not arrive")
            checks.append(cancelled())
            if checks[-1]:
                assert cancelled()
                return
        return convert(binary, sources, out, cancelled, edge=edge)

    monkeypatch.setattr(ad.proxy, "_convert", pause)
    try:
        plan = ad._plan(engine, "frame")
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(ad.preview, engine, "frame")
            try:
                assert started.wait(3)
                if change == "new":
                    engine.write_xmp = lambda *a, **kw: {"text": packet(4800)}
                worker.saved("shoot", "other" if change == "other" else "frame")
            finally:
                resume.set()
            assert first.result(5) == (None if change == "new" else str(plan[3]))
        worker.pending.result(5)
        assert checks == [change == "new"]
        assert plan[3].exists() == (change != "new")
        assert ad.preview(engine, "frame", cached_only=True) == str(ad._plan(engine, "frame")[3])
        assert len(calls) == (2 if change == "other" else 1)
        assert raw.with_suffix(".xmp").read_bytes() == b"protected"
    finally:
        resume.set()
        worker.close()


def test_saved_display_waits_for_capacity_even_with_cancellation(setup, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import BoundedSemaphore, Event

    engine, _, _, calls = setup
    waiting = Event()
    slot = BoundedSemaphore(1)

    def acquire(timeout):
        waiting.set()
        assert timeout is None
        return slot.acquire(timeout=3)

    monkeypatch.setattr(ad, "_slots", SimpleNamespace(acquire=acquire, release=slot.release))
    with ThreadPoolExecutor(max_workers=1) as pool:
        with slot:
            first = pool.submit(ad.preview, engine, "frame")
            assert waiting.wait(2)
        assert first.result(4)
    assert len(calls) == 1
