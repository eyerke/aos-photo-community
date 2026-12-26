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
