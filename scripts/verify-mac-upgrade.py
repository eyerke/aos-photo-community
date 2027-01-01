"""Exercise a real previous-to-current engine migration using disposable public sample copies."""
import argparse
import hashlib
import shutil
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from benchmark import SAMPLE_SHOOT
from mac_camera_check import engine


def hashes(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in folder.iterdir() if p.is_file()}


def snapshot(request, sid, *, legacy=False):
    rows = request(f"/shoots/{sid}/frames")["frames"]
    result = {}
    for row in rows:
        frame = request("/frames/" + row["id"])
        pred = frame["prediction"]
        result[row["id"]] = dict(filename=frame["filename"], pick=frame["pick"], rating=frame["rating"],
                                 label=frame["label"], locked=frame["locked_manual"],
                                 version=pred["model_version"], crop=pred["crop_json"],
                                 sliders=pred["sliders"], intensity=pred.get("intensity", 1.0) if legacy else pred["intensity"])
    return result


def verify(previous, current, root):
    samples = root / "Public"
    shutil.copytree(SAMPLE_SHOOT, samples)
    before = hashes(samples)
    with engine(previous, root) as request:
        job = request("/shoots", {"path": str(samples), "workflow": "edit"})
        # Early desktop builds only set the ID in the completed import result.
        legacy = not job.get("shoot_id")
        sid = job["result"]["shoot_id"] if legacy else job["shoot_id"]
        assert sid, "The previous app did not return a shoot ID"
        frames = request(f"/shoots/{sid}/frames")["frames"]
        assert len(frames) == 3
        if legacy:
            request(f"/shoots/{sid}/edit", {})
        fid = frames[0]["id"]
        # Use the flag API shared by the first public release and current builds.
        for change in ({"pick": 1}, {"label": "Blue"}, {"rating": 4}):
            request(f"/frames/{fid}/flag", change)
        request(f"/shoots/{sid}/overrides", {"frame_id": fid, "slider": "Exposure2012", "value": .37})
        expected = snapshot(request, sid, legacy=legacy)
        assert expected[fid]["pick"] == 1 and expected[fid]["rating"] == 4 and expected[fid]["label"] == "Blue"
        assert any(s["name"] == "Exposure2012" and s["value"] == .37 for s in expected[fid]["sliders"])
    with engine(current, root) as request:
        assert snapshot(request, sid) == expected
        compact = request(f"/shoots/{sid}/frames")["frames"]
        full = request(f"/shoots/{sid}/frames?include_embeddings=true")["frames"]
        assert compact == [{k: v for k, v in f.items() if k != "embedding_json"} for f in full]
        assert all(f["has_edit"] for f in compact)
        pred = request("/frames/" + fid)["prediction"]
        saved = request(f"/frames/{fid}/favorite", {"favorite": True, "prediction_id": pred["prediction_id"],
                        "values": {s["name"]: s["value"] for s in pred["sliders"]}})
        assert saved["count"] == 1
    with engine(current, root) as request:
        assert snapshot(request, sid) == expected
        assert request("/personal-style/favorites")["items"][0]["token"] == saved["token"]
        assert request("/frames/" + fid)["favorite_token"] == saved["token"]
        assert request(f"/frames/{fid}/favorite", {"favorite": False, "token": saved["token"]})["count"] == 0
        assert snapshot(request, sid) == expected
        assert hashes(samples) == before
        verify_handoff(request, samples, sid, expected, fid)
        final = snapshot(request, sid)
        delivered = hashes(samples)
    with engine(current, root) as request:
        assert snapshot(request, sid) == final
        items = request(f"/shoots/{sid}/write-plan", {})["items"]
        assert {Path(i["beside"]).name for i in items if i["existing"]} == delivered.keys() - before.keys()
    assert hashes(samples) == delivered
    print("Three edited RAWs survived upgrade and restart. Decisions, slider edits, favorite and hashes verified.")


def verify_handoff(request, samples, sid, expected, fid):
    """A plan reviewed after migration must not overwrite later work."""
    route = f"/shoots/{sid}"
    original = hashes(samples)
    plan = {i["id"]: i for i in request(route + "/write-plan", {})["items"]}
    assert plan.keys() == expected.keys()
    for key, item in plan.items():
        assert not item["existing"]
        assert Path(item["beside"]) == (samples / expected[key]["filename"]).with_suffix(".xmp")

    def write(key):
        item = plan[key]
        return request(route + "/write-xmp", dict(
            beside=True, frame_ids=[key], revisions={key: item["revision"]},
            edit_revisions={key: item["edit_revision"]}))

    external, changed = sorted(plan.keys() - {fid})
    side = Path(plan[external]["beside"])
    side.write_bytes(b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
                     b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                     b'<rdf:Description rdf:about="" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"'
                     b' crs:Exposure2012="-0.75"/></rdf:RDF></x:xmpmeta>')
    original[side.name] = hashlib.sha256(side.read_bytes()).digest()
    previous = next(s["value"] for s in expected[changed]["sliders"] if s["name"] == "Exposure2012")
    request(route + "/overrides", dict(frame_id=changed, slider="Exposure2012",
                                       value=.65 if previous <= 0 else -.65, individual=True))
    assert [k for k, v in snapshot(request, sid).items() if v != expected[k]] == [changed]
    for key in (external, changed):
        try:
            result = write(key)
        except RuntimeError as error:
            if not str(error).startswith(route + "/write-xmp returned 409"):
                raise
        else:
            assert result["failures"] and not result["files"]
        assert hashes(samples) == original

    result = write(fid)
    assert result["files"] == [plan[fid]["beside"]] and not result["failures"]
    output = Path(plan[fid]["beside"])
    field = "{http://ns.adobe.com/camera-raw-settings/1.0/}Exposure2012"
    values = [float(node.attrib[field]) for node in ElementTree.parse(output).iter() if field in node.attrib]
    assert values == [.37], values
    original[output.name] = hashlib.sha256(output.read_bytes()).digest()
    assert hashes(samples) == original
    print("Late sidecar and stale adjustment refused. Only the reviewed photo received an XMP.")


def verify_repair(previous, current, root, pair):
    """Reopen an active eye repair across an upgrade, undo and restart."""
    from PIL import Image, ImageChops, ImageStat

    samples = root / "Wedding"
    samples.mkdir()
    for name in ("base.jpg", "donor.jpg"):
        shutil.copyfile(pair / name, samples / name)
    before = hashes(samples)

    def preview_error(request, printed, build):
        # Descriptive only. One simulated blink cannot establish perceptual quality.
        frame = request("/frames/" + fid)
        sources = (frame.get("blink_patch") or {}).get("sources") or []
        if not sources:
            return
        with Image.open(frame["prediction"]["after_path"]) as preview:
            target = printed.convert("RGB").resize(preview.size, Image.Resampling.LANCZOS)
            delta = ImageChops.difference(target, preview.convert("RGB"))
            for source in sources:
                x, y, w, h = source["bbox"]
                box = (round(x * preview.width), round(y * preview.height),
                       round((x + w) * preview.width), round((y + h) * preview.height))
                error = sum(ImageStat.Stat(delta.crop(box)).mean) / 3
                print(f"{build} face preview vs resized print, mean absolute RGB error {error:.4f} / 255")

    def pixels(request, build=None):
        body = {"preset_ids": ["print"], "template": "{original}", "frame_ids": [fid]}
        delivery = request(shoot + "/export/delivery", body)["result"]
        assert not delivery["skipped"] and len(delivery["files"]) == 1
        with Image.open(delivery["files"][0]) as image:
            if build:
                preview_error(request, image, build)
            return image.size, hashlib.sha256(image.convert("RGB").tobytes()).digest()

    def previews(request):
        prediction = request("/frames/" + fid)["prediction"]
        def digest(view):
            with Image.open(prediction[view + "_path"]) as image:
                return hashlib.sha256(image.convert("RGB").tobytes()).digest()
        return digest("before"), digest("after")

    def decisions(request):
        rows = request(shoot + "/frames?review=true")["frames"]
        return {f["id"]: (f["pick"], f["rating"], f["label"], f["locked_manual"], f["eyes"]) for f in rows}

    with engine(previous, root) as request:
        job = request("/shoots", {"path": str(samples), "workflow": "edit"})
        shoot = "/shoots/" + job["result"]["shoot_id"]
        frames = request(shoot + "/frames?review=true")["frames"]
        photos = {row["filename"]: row["id"] for row in frames}
        fid, donor = photos["base.jpg"], photos["donor.jpg"]
        expected = decisions(request)
        original = pixels(request)
        before_edit, initial_edit = previews(request)
        request("/settings", {"blinkfix_enabled": True}, method="PUT")
        route = shoot + "/frames/" + fid + "/blinkfix"
        people = request(route)["people"]
        assert len(people) == 1 and people[0]["choices"][0]["id"] == donor
        result = request(route, {people[0]["key"]: donor})["result"]
        assert result["ok"], "The public sample must pass the repair gates"
        repaired = pixels(request, "Previous")
        assert original != repaired and decisions(request) == expected
    with engine(current, root) as request:
        patch = request("/frames/" + fid)["blink_patch"]
        assert patch["id"] == result["patch_id"] and patch["donor_frame_id"] == donor
        # The first proof read must repair a stale pre-1.3.15 preview by itself,
        # without requiring a slider change or a new export.
        proof = next(p for p in request(shoot + "/proof")["frames"] if p["id"] == fid)
        assert proof["rendered"] and not proof["blocked"] and "Review eye repair" in proof["issues"]
        capture, edited = previews(request)
        assert capture == before_edit and edited != initial_edit
        assert decisions(request) == expected and pixels(request, "Current") == repaired
        request("/blink-patches/" + patch["id"], method="DELETE")
        assert previews(request) == (before_edit, initial_edit)
        assert pixels(request) == original
    with engine(current, root) as request:
        assert request("/frames/" + fid)["blink_patch"] is None
        assert previews(request) == (before_edit, initial_edit)
        assert decisions(request) == expected and pixels(request) == original
    assert hashes(samples) == before
    print("Eye repair survived upgrade. Before, After, undo, restart, decoded print pixels, decisions and source hashes verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--blink-pair", type=Path, help="Optional public base.jpg and donor.jpg fixture directory")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aos-upgrade-") as folder:
        verify(args.previous, args.current, Path(folder))
    if args.blink_pair:
        with tempfile.TemporaryDirectory(prefix="aos-repair-upgrade-") as folder:
            verify_repair(args.previous, args.current, Path(folder), args.blink_pair)
