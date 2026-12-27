import importlib.util
import os
import subprocess
import sys
from pathlib import Path


def benchmark_module():
    path = Path(__file__).resolve().parents[2] / "scripts" / "benchmark.py"
    spec = importlib.util.spec_from_file_location("aos_benchmark", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_never_links_source_files(tmp_path, monkeypatch):
    module = benchmark_module()
    sources = [tmp_path / f"raw{i}.ARW" for i in range(3)]
    for source in sources:
        source.write_bytes(source.name.encode())
    monkeypatch.setattr(module, "sample_raws", lambda: sources)
    stamps = [source.stat().st_ctime_ns for source in sources]
    copies = module.working_set(7, tmp_path / "copies")
    assert [p.read_bytes() for p in copies] == [sources[i % 3].read_bytes() for i in range(7)]
    assert not any(copy.samefile(source) for copy in copies for source in sources)
    assert stamps == [source.stat().st_ctime_ns for source in sources]


def test_cleanup_reaps_direct_and_isolated_engines(monkeypatch):
    module = benchmark_module()
    real_killpg = getattr(os, "killpg", None)
    signaled = []

    def guard(group, sig):
        assert group == child.pid and group != os.getpgrp()
        signaled.append(group)
        real_killpg(group, sig)

    if real_killpg:
        monkeypatch.setattr(os, "killpg", guard)
    for isolated in (False, True):
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            start_new_session=isolated,
        )
        try:
            module.stop_engine(child)
            assert child.returncode is not None
            module.stop_engine(child)
            if real_killpg:
                assert signaled == ([child.pid] if isolated else [])
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=3)
