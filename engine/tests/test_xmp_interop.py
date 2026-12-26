"""Independent metadata checks on synthetic XMP. Never access a user's library."""
import subprocess
from pathlib import Path
from xml.etree import ElementTree as ET

from aos_engine.xmp import NAMESPACES, apply_develop, fill_iptc, read_lightroom_sidecar


def inspect(path):
    keys = ["Rating", "Exposure2012", "Creator", "Title", "Description", "Rights",
            "City", "Subject", "HierarchicalSubject"]
    out = subprocess.check_output(["exiftool", "-a", "-s", "-G1", *["-" + k for k in keys], path], text=True)
    values = {}
    for line in out.splitlines():
        left, value = line.split(":", 1)
        name = left.split()[-1]
        assert name not in values, out
        values[name] = value.strip()
    return values


def test_exiftool_multidescription_round_trip(tmp_path):
    path = tmp_path / "public.xmp"
    subprocess.run(["exiftool", "-o", path, "-XMP-dc:Creator=AOS Public Fixture",
                    "-XMP-dc:Description=Boda & Niños", "-XMP-dc:Rights=Test & Rights",
                    "-XMP-dc:Subject=Family", "-XMP-lr:HierarchicalSubject=Wedding|Family",
                    "-XMP-xmp:Rating=5", "-XMP-xmp:Label=Blue", "-XMP-crs:Exposure2012=0.33",
                    "-XMP-photoshop:City=São Paulo"], check=True)
    before = read_lightroom_sidecar(path)
    assert (before["rating"], before["label"], before["sliders"]["Exposure2012"]) == (5, "Blue", .33)
    text = apply_develop(path.read_text(), {"Exposure2012": .6}, {"rating": 4, "keywords": ["hero"]})
    template = dict(title="Portrait", creator="Other", caption="Other", rights="Other",
                    city="Other", keywords="Family, Group, Group")
    text, fields, words = fill_iptc(text, template)
    assert (fields, words) == (1, 1)
    text, fields, words = fill_iptc(text, template)
    assert (fields, words) == (0, 0)
    path.write_text(text)
    assert inspect(path) == dict(Rating="4", Exposure2012="+0.60", Creator="AOS Public Fixture",
                                 Title="Portrait", Description="Boda & Niños", Rights="Test & Rights",
                                 City="São Paulo", Subject="Family, hero, Group",
                                 HierarchicalSubject="Wedding|Family, hero")


def test_other_assets_history_and_qualified_keywords(tmp_path):
    path = tmp_path / "sample.xmp"
    path.write_text("""<r:RDF xmlns:r='{rdf}' xmlns:a='{xmp}' xmlns:d='{dc}' xmlns:c='{crs}' xmlns:ns9='urn:custom'>
      <r:Description r:about='elsewhere' a:Rating='1'/>
      <r:Description><ns9:history><r:Description a:Rating='2' c:Contrast2012='19'/></ns9:history>
        <d:subject><r:Bag><r:li ns9:note='retain'>original</r:li></r:Bag></d:subject>
        <d:description><r:Alt><r:li xml:lang='fr'>été</r:li></r:Alt></d:description>
      </r:Description>
      <r:Description r:about='' a:Rating='5'><c:Exposure2012>NaN</c:Exposure2012></r:Description>
    </r:RDF>""".format(**NAMESPACES))
    parsed = read_lightroom_sidecar(path)
    assert parsed["rating"] == 5 and not parsed["sliders"]
    text = apply_develop(path.read_text(), {}, {"rating": 3, "keywords": ["new"]})
    text, fields, _ = fill_iptc(text, {"caption": "replacement"})
    assert not fields and "été" in text
    root = ET.fromstring(apply_develop(text, {}))
    assert [n.get("{%s}Rating" % NAMESPACES["xmp"]) for n in root.iter() if n.tag.endswith("}Description")] == ["1", None, "2", "3"]
    assert root.find(".//rdf:li", NAMESPACES).get("{urn:custom}note") == "retain"


def test_template_validation_staging_and_recovery(client, tmp_path, monkeypatch):
    engine = client.app.state.engine
    raw = tmp_path / "fixture.ARW"
    raw.write_bytes(b"original")
    monkeypatch.setattr(engine, "list_frames", lambda _: [{"id": "one", "filename": raw.name, "path": str(raw)}])
    monkeypatch.setattr(engine, "predictions_for", lambda _: {"one": {"prediction_id": "p", "sliders": []}})
    monkeypatch.setattr(engine, "get_shoot", lambda _: {"preset_id": "ey", "preset_version": "1"})
    monkeypatch.setattr(engine, "_advance", lambda *_: None)

    def write(template, **extra):
        return client.post("/shoots/sample/write-xmp", headers={"Authorization": "Bearer test-token"},
                           json={"metadata": template, "frame_ids": ["one"], **extra})

    for invalid in ([], {"other": "1"}, {"city": 1}, {"creator": "x"*257}, {"caption": "bad\x00"}):
        assert write(invalid).status_code == 400
    template = dict(creator="Test", rights="© Test", city="Montréal", caption="A & B", keywords="a,b")
    result = write(template).json()
    assert (result["files_updated"], result["fields_added"], result["keywords_added"]) == (1, 4, 2)
    staged = Path(result["files"][0])
    assert inspect(staged) == dict(Creator="Test", Rights="© Test", City="Montréal", Description="A & B", Subject="a, b")
    assert write(template).json()["fields_added"] == 0
    staged.write_text("damaged")
    assert write(template).json()["files_updated"] == 0
    assert staged.read_text() == "damaged" and raw.read_bytes() == b"original"


def test_iptc_only_reviews_embedded_fields_and_keeps_camera_raw_edits(client, tmp_path, monkeypatch):
    from PIL import Image
    engine = client.app.state.engine
    raw = tmp_path / "Álbum.jpg"
    Image.new("RGB", (64, 64)).save(raw)
    subprocess.run(["exiftool", "-overwrite_original", "-IPTC:By-line=Existing author",
                    "-XMP-dc:Rights=Existing rights", "-IPTC:Keywords=Family",
                    "-XMP-dc:Subject=Smith, Jane", "-XMP-xmp:Rating=5", raw], check=True)
    original = raw.read_bytes()
    side = raw.with_suffix(".xmp")
    subprocess.run(["exiftool", "-o", side, "-XMP-xmp:Rating=4", "-XMP-xmp:Label=Blue",
                    "-XMP-crs:Exposure2012=0.73", "-XMP-dc:Title=Prior title"], check=True)
    first = side.read_bytes()
    monkeypatch.setattr(engine, "list_frames", lambda _: [{"id": "one", "path": str(raw)}])
    url = "/shoots/sample/write-iptc"
    headers = {"Authorization": "Bearer test-token"}
    body = dict(frame_ids=["one"], metadata=dict(creator="Other", title="Other", rights="Other",
                caption="Boda & Niños", keywords="Family, Group"), beside=True)
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, json={**body,"action":"apply"}, headers=headers).status_code == 400

    def request(action="preview", **params):
        response = client.post(url, json={**body, "action": action, **params}, headers=headers)
        assert response.status_code == 200
        return response.json()

    def apply(preview, **params):
        return request("apply", tokens={"one":preview["items"][0]["token"]}, **params)

    preview = request()
    assert not preview["failures"], preview
    info = preview["items"][0]
    assert (info["fields"], info["keywords"]) == (1, 1)
    assert set(info["kept"]) == {"creator", "title", "rights"}
    assert side.read_bytes() == first
    assert apply(preview, metadata=dict(city="Changed"))["failures"]
    assert apply(preview, beside=False)["failures"]
    assert not apply(preview)["failures"]
    assert raw.read_bytes() == original
    assert (engine.root / "backups/xmp/sample" / side.name).read_bytes() == first
    result = inspect(side)
    assert result == dict(Rating="4", Exposure2012="0.73", Title="Prior title",
                          Description="Boda & Niños", Subject="Smith, Jane, Family, Group")
    assert read_lightroom_sidecar(side)["label"] == "Blue"
    assert "PredictionId" not in side.read_text()
    assert apply(preview)["failures"]
    stamp = side.stat().st_mtime_ns
    assert not apply(request())["items"][0]["changed"]
    assert side.stat().st_mtime_ns == stamp
    assert raw.read_bytes() == original


def test_iptc_staging_never_adds_a_recipe_or_replaces_changed_metadata(client, tmp_path, monkeypatch):
    from PIL import Image
    engine = client.app.state.engine
    raw = tmp_path / "photo.jpg"
    Image.new("RGB", (32, 32)).save(raw)
    monkeypatch.setattr(engine, "list_frames", lambda _: [{"id":"one", "path":str(raw)}])
    folder = engine.root / "sidecars/sample"
    folder.mkdir(parents=True)
    full = folder / "photo.xmp"
    full.write_text("unrelated recipe")
    def request(token=None):
        response = client.post("/shoots/sample/write-iptc", headers={"Authorization":"Bearer test-token"},
                               json=dict(frame_ids=["one"], metadata=dict(city="Montréal"),
                                         action="apply" if token else "preview", tokens={"one":token}))
        assert response.status_code == 200
        return response.json()
    planned = request()["items"][0]
    staged = Path(planned["path"])
    assert not staged.exists()
    assert request(planned["token"])["items"][0]["changed"]
    assert inspect(staged) == {"City":"Montréal"}
    assert not raw.with_suffix(".xmp").exists() and full.read_text() == "unrelated recipe"
    planned = request()["items"][0]
    staged.write_text("changed externally")
    assert request(planned["token"])["failures"]
    assert staged.read_text() == "changed externally"
    raw.with_suffix(".xmp").write_text("broken")
    assert request()["failures"]


def test_iptc_respects_embedded_translations_without_default_text(client, tmp_path, monkeypatch):
    from PIL import Image
    engine = client.app.state.engine
    raw = tmp_path / "Wedding.jpg"
    Image.new("RGB", (64, 64)).save(raw)
    subprocess.run(["exiftool", "-overwrite_original", "-XMP-dc:Title-fr=Les mariés",
                    "-XMP-dc:Description-es-MX=Familia", "-XMP-dc:Rights-de=Urheber", raw], check=True)
    original = raw.read_bytes()
    monkeypatch.setattr(engine, "list_frames", lambda _: [{"id":"one", "path":str(raw)}])

    def send(action, tokens=None):
        result = client.post("/shoots/sample/write-iptc", headers={"Authorization":"Bearer test-token"},
                             json=dict(frame_ids=["one"], beside=True, action=action, tokens=tokens,
                                       metadata=dict(title="New", rights="New", caption="New", city="Lyon")))
        assert result.status_code == 200
        assert not result.json()["failures"]
        return result.json()["items"][0]

    preview = send("preview")
    assert set(preview["kept"]) == {"title", "caption", "rights"}
    assert preview["fields"] == 1
    assert send("apply", {"one":preview["token"]})["changed"]
    side = raw.with_suffix(".xmp")
    assert "Lyon" in side.read_text() and "New" not in side.read_text()
    assert raw.read_bytes() == original


def test_adobe_nested_blank_alias_and_camera_padding():
    from aos_engine.iptc import _merge
    packet = """<r:RDF xmlns:r="{rdf}" xmlns:d="{dc}" xmlns:t="{tiff}">
    <r:Description t:Artist="    "><d:description><r:Alt><r:li xml:lang="x-default">
    <r:Alt><r:li xml:lang="x-default">      </r:li></r:Alt></r:li></r:Alt></d:description>
    </r:Description></r:RDF>""".format(**NAMESPACES)
    values = {"creator": "Auteur", "caption": "Café"}
    text, fields, words, kept = _merge(packet, {}, values)
    assert (fields, words, kept) == (2, 0, [])
    assert [x.text for x in ET.fromstring(text).iterfind(".//rdf:li", NAMESPACES)] == list(values.values())
    assert _merge(text, {}, values)[1:] == (0, 0, list(values))


def test_existing_aliases_and_qualified_or_translated_blanks_survive():
    from aos_engine.iptc import _merge
    for content in ['<t:ImageDescription>Existing</t:ImageDescription>',
                    '<d:description r:resource="urn:test"/>',
                    '<d:description><r:Alt><r:li xml:lang="fr"> </r:li></r:Alt></d:description>',
                    '<d:description><r:Alt><r:li xml:lang="x-default" t:note="keep"/></r:Alt></d:description>']:
        packet = ("""<r:RDF xmlns:r="{rdf}" xmlns:d="{dc}" xmlns:t="{tiff}">
        <r:Description>""" + content + "</r:Description></r:RDF>").format(**NAMESPACES)
        assert _merge(packet, {}, {"caption": "New"})[1:] == (0, 0, ["caption"])
        assert fill_iptc(packet, {"caption": "New"})[1:] == (0, 0)
    assert _merge(None, {"XMP-tiff:ImageDescription": "Existing"}, {"caption": "New"})[1:] == (0, 0, ["caption"])
