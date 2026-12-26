import importlib.util
from pathlib import Path


def test_benchmark_never_links_source_files(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[2] / "scripts" / "benchmark.py"
    spec = importlib.util.spec_from_file_location("aos_benchmark", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sources = [tmp_path / f"raw{i}.ARW" for i in range(3)]
    for source in sources:
        source.write_bytes(source.name.encode())
    monkeypatch.setattr(module, "sample_raws", lambda: sources)
    stamps = [source.stat().st_ctime_ns for source in sources]
    copies = module.working_set(7, tmp_path / "copies")
    assert [p.read_bytes() for p in copies] == [sources[i % 3].read_bytes() for i in range(7)]
    assert not any(copy.samefile(source) for copy in copies for source in sources)
    assert stamps == [source.stat().st_ctime_ns for source in sources]
