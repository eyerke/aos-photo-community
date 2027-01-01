"""Local detail studies must preserve the source and separate proof sizes."""

import numpy as np
import pytest
from PIL import Image

from aos_engine import portrait_brush, studio_fabric
from scripts import verify_highlight_detail as audit

AREA = {"left": 0.25, "right": 0.75, "top": 0.25, "bottom": 0.75}


@pytest.mark.parametrize("shape", [(321, 181, 3), (937, 1351, 3)])
@pytest.mark.parametrize("stops", studio_fabric._STOPS)
def test_single_gain_plane_matches_rgb(shape, stops):
    src = np.random.default_rng(100).random(shape, dtype=np.float32)
    src.setflags(write=False)
    points = [(0.33, 0.45), (0.38, 0.54), (0.41, 0.60)]
    position = {"points": points, "radius": 0.12}
    old = portrait_brush.apply(
        np.full_like(src, 0.5), [("Clothing", points, 0.12, stops)]
    )
    expected = src * np.power(old * 2, 2.2)
    tested = studio_fabric._linear_brush(src, position, stops)
    assert np.array_equal(tested, expected)
    assert not np.shares_memory(tested, src)


def test_exact_outside_and_size_check():
    before = Image.new("RGB", (160, 120), "white")
    after = before.copy()
    after.putpixel((45, 42), (243, 230, 255))
    assert audit.outside((before, after), AREA) == {"max": 0, "over3": 0}
    after.putpixel((39, 40), (250, 240, 240))
    after.putpixel((120, 40), (255, 255, 253))
    metrics = audit.measure(
        (before, after),
        AREA,
        [{"left": 0.1, "right": 0.4, "top": 0.2, "bottom": 0.4}],
        (80, 60),
    )
    assert metrics["outside"] == {"max": 15, "over3": 1}
    assert metrics["atPixels"]["faceMax"] == 25
    assert metrics["atPreview"]["faceMax"] < 25
    with pytest.raises(ValueError, match="geometry"):
        audit.measure((before, after), AREA, [], (60, 80))


def test_only_disposable_raws_and_no_adjacent_edits(tmp_path):
    raw = tmp_path / "private.ARW"
    raw.write_bytes(b"copy only")
    sidecar = raw.with_suffix(".xmp")
    sidecar.write_text("protected")
    directory = tmp_path / "copies"
    directory.mkdir()
    entry = {"raw": str(raw), "area": AREA}
    assert audit.prepare([entry], directory) == {"01.ARW": (1, AREA)}
    copy = directory / "01.ARW"
    assert list(directory.iterdir()) == [copy]
    assert not copy.samefile(raw)
    copy.write_bytes(b"scratch")
    with pytest.raises(FileExistsError):
        audit.prepare([entry], directory)
    assert copy.read_bytes() == b"scratch"
    assert raw.read_bytes() == b"copy only" and sidecar.read_text() == "protected"
    link = tmp_path / "alias.ARW"
    link.symlink_to(raw)
    with pytest.raises(ValueError, match="local RAW"):
        audit.prepare([{**entry, "raw": str(link)}], directory)


def test_measure_shared_pixels_separately():
    # A different result at the original size never counts as a difference in
    # identical JPEGs delivered to a client.
    crop = Image.new("RGB", (120, 64), "white")
    encoded = studio_fabric.detail.photo(crop, 448)
    report = studio_fabric._shared_evidence([encoded, encoded])
    assert report["size"] == [120, 64]
    assert report["hold"] == "weak"
    assert report["before"] == report["after"]
    tiny = studio_fabric.detail.photo(crop, 24)
    assert studio_fabric._shared_evidence([tiny, tiny])["hold"] == "tooSmall"


@pytest.mark.parametrize("orientation", range(1, 9))
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_inset_grid_stays_inside_oriented_crop(orientation, rotation):
    frame = {"width": 900, "height": 600, "orientation": orientation}
    recipe = {
        "rotation": rotation,
        "flip_h": True,
        "flip_v": orientation % 2 == 0,
        "angle": 2.7,
        "constrain": True,
        "crop": {"left": 0.1, "top": 0.17, "right": 0.88, "bottom": 0.95},
    }
    area = {"left": 0.13, "top": 0.46, "right": 0.42, "bottom": 0.67}
    gray = np.full((600, 900, 3), 0.5, np.float32)

    def show(image):
        mapped = studio_fabric.geometry.apply_geometry(image, recipe)
        return Image.fromarray(np.rint(mapped * 255).astype(np.uint8))

    before = show(gray)
    grid = audit.inset(frame, recipe, before.size, area)
    assert 3 < len(grid["points"]) <= 2500
    packet = '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description/></rdf:RDF>'
    xml = portrait_brush.write(
        packet, [("Clothing", grid["points"], grid["radius"], -0.33)], orientation
    )
    decoded = portrait_brush.read(xml, orientation)
    assert len(decoded) == 1
    np.testing.assert_allclose(decoded[0][1], grid["points"], rtol=0, atol=1e-8)
    after = show(portrait_brush.apply(gray, decoded))
    assert audit.outside((before, after), area)["max"] == 0
    assert np.min(np.asarray(after)) < 120


def test_paired_rejects_moving_adobe_baseline(monkeypatch):
    before = Image.new("RGB", (800, 600), "white")
    after = before.copy()
    after.putpixel((20, 80), (254, 255, 255))
    responses = iter([(before, after), (after, after)])
    monkeypatch.setattr(audit, "adobe", lambda *args: next(responses))
    with pytest.raises(ValueError, match="baseline"):
        audit.paired(
            None,
            "",
            {"width": 800, "height": 600, "orientation": 1},
            {},
            before.size,
            AREA,
            [],
            {},
            -0.33,
        )


def test_context_records_preserve_ordinals(tmp_path):
    raw = tmp_path / "private.ARW"
    raw.write_bytes(b"fake")
    context = {"raw": str(raw), "contextOnly": True}
    records = audit.prepare([context, {"raw": str(raw), "area": AREA}], tmp_path)
    assert records == {"01.ARW": (1, None), "02.ARW": (2, AREA)}
    with pytest.raises(ValueError, match="Context"):
        audit.prepare([{**context, "area": AREA}], tmp_path)


@pytest.mark.parametrize("size", [(80, 90), (185, 172), (300, 512)])
def test_patch_rejected_even_with_stronger_existing_edges(size):
    w, h = size
    x = np.tile(np.arange(w), (h, 1))
    src = (232 + 6 * np.sin(x / 3)).astype(np.uint8)
    adjusted = src.copy()
    inside = np.s_[h // 8 : -h // 8, w // 8 : -w // 8]
    adjusted[inside] = (220 + 11 * np.sin(x[inside] / 3)).astype(np.uint8)
    a, b = (Image.fromarray(im).convert("RGB") for im in (src, adjusted))
    assert studio_fabric._box_step(b, b) == 0
    assert studio_fabric._box_step(b, a) == 0

    def framed(im):
        frame = Image.new("RGB", (4 * w, 4 * h))
        frame.paste(im, (w, h))
        return frame

    area = {"left": 0.25, "top": 0.25, "right": 0.5, "bottom": 0.5}
    reading = studio_fabric._assess(framed(a), framed(b), area, [])
    assert reading["alignedGain"] >= 1.08
    assert reading["hold"] == "visibleBoundary"
    assert reading["boxStep"] >= 5
    photos = [studio_fabric.detail.photo(im, 448) for im in [a, b]]
    assert studio_fabric._shared_evidence(photos)["hold"] == "visibleBoundary"
    bar = src.copy()
    bar[:, w // 4 : w // 2] -= 16
    assert studio_fabric._box_step(a, Image.fromarray(bar).convert("RGB")) == 0
