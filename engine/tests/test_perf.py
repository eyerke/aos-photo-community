"""Performance helper: capability probes, worker sizing, and stage timing."""

from __future__ import annotations

import json
import os
import time

import pytest

from aos_photo.perf import (
    StageTimer,
    benchmark_summary,
    cpu_count,
    cuda_available,
    current_rss_mb,
    device_capabilities,
    dumps_summary,
    is_apple_silicon,
    opencv_threading,
    peak_rss_mb,
    physical_ram_gb,
    pytorch_status,
    recommended_workers,
    worker_plan,
)


def test_cpu_count_is_positive():
    assert cpu_count() >= 1
    assert cpu_count() == (os.cpu_count() or 1)


def test_physical_ram_gb_is_positive_or_unknown():
    ram = physical_ram_gb()
    assert ram is None or ram > 0.25


def test_apple_silicon_detects_darwin_arm_only():
    assert is_apple_silicon(system="Darwin", machine="arm64") is True
    assert is_apple_silicon(system="Darwin", machine="aarch64") is True
    assert is_apple_silicon(system="Darwin", machine="x86_64") is False
    assert is_apple_silicon(system="Linux", machine="arm64") is False
    assert is_apple_silicon(system="Linux", machine="x86_64") is False


def test_pytorch_status_is_structured_when_torch_is_absent_or_present():
    status = pytorch_status()
    assert set(status) >= {
        "installed",
        "version",
        "mps_available",
        "mps_built",
        "cuda_available",
        "cuda_device_count",
    }
    assert isinstance(status["installed"], bool)
    assert isinstance(status["mps_available"], bool)
    assert isinstance(status["cuda_available"], bool)
    assert status["cuda_device_count"] >= 0
    if not status["installed"]:
        assert status["mps_available"] is False
        assert status["cuda_available"] is False


def test_cuda_available_returns_bool():
    assert cuda_available() in {True, False}


def test_opencv_threading_is_read_only():
    before = opencv_threading()
    after = opencv_threading()
    assert before["installed"] is True
    assert isinstance(before["num_threads"], int)
    assert before["num_threads"] >= 1
    assert after["num_threads"] == before["num_threads"]
    import cv2

    assert cv2.getNumThreads() == before["num_threads"]


def test_recommended_workers_stay_within_bounds():
    decode = recommended_workers("raw_decode", cores=8, ram_gb=16)
    thumbs = recommended_workers("thumbnail", cores=8, ram_gb=16)
    export = recommended_workers("batch_export", cores=8, ram_gb=16)
    assert 1 <= decode <= 8
    assert 1 <= thumbs <= 8
    assert 1 <= export <= 4
    assert recommended_workers("raw_decode", cores=1, ram_gb=2) == 1
    assert recommended_workers("thumbnail", cores=32, ram_gb=64) == 16
    assert recommended_workers("batch_export", cores=32, ram_gb=8) == 2


def test_recommended_workers_rejects_unknown_kind():
    with pytest.raises(ValueError, match="unknown worker kind"):
        recommended_workers("sharpen")


def test_worker_plan_covers_pipeline_stages():
    plan = worker_plan(cores=4, ram_gb=16)
    assert set(plan) == {"raw_decode", "thumbnail", "batch_export"}
    assert all(value >= 1 for value in plan.values())


def test_device_capabilities_snapshot_keys():
    snap = device_capabilities()
    for key in (
        "platform",
        "cpu_count",
        "ram_gb",
        "apple_silicon",
        "pytorch",
        "mps_available",
        "cuda_available",
        "opencv",
        "onnxruntime_providers",
        "workers",
        "render_hint",
    ):
        assert key in snap
    assert snap["cpu_count"] >= 1
    assert snap["render_hint"] in {"ciraw", "rawpy"}
    json.dumps(snap)


def test_stage_timer_records_elapsed_and_rates():
    with StageTimer("decode", frames=4) as timer:
        time.sleep(0.02)
    record = timer.record
    assert record is not None
    assert record.name == "decode"
    assert record.frames == 4
    assert record.elapsed_s >= 0.015
    assert record.ms_per_frame is not None and record.ms_per_frame > 0
    assert record.frames_per_sec is not None and record.frames_per_sec > 0
    payload = record.as_dict()
    assert payload["name"] == "decode"
    assert payload["frames"] == 4


def test_stage_timer_stop_before_start_raises():
    timer = StageTimer("idle")
    with pytest.raises(RuntimeError, match="before start"):
        timer.stop()


def test_benchmark_summary_is_json_serializable():
    with StageTimer("cold_start") as cold:
        time.sleep(0.005)
    with StageTimer("thumbnails", frames=3) as thumbs:
        time.sleep(0.005)
    summary = benchmark_summary(
        [cold.record, thumbs.record],
        host={"system": "Linux", "machine": "x86_64"},
        peak_rss=123.456,
        notes=["CPU Linux VM"],
    )
    assert summary["peak_rss_mb"] == 123.46
    assert summary["total_s"] > 0
    assert len(summary["stages"]) == 2
    text = dumps_summary(summary)
    loaded = json.loads(text)
    assert loaded["notes"] == ["CPU Linux VM"]
    assert loaded["stages"][1]["frames"] == 3


def test_peak_rss_is_positive_and_at_least_current():
    peak = peak_rss_mb()
    current = current_rss_mb()
    assert peak > 1.0
    assert current > 1.0
    assert peak + 0.01 >= current


def test_importing_perf_does_not_change_opencv_threads():
    import cv2

    before = cv2.getNumThreads()
    import importlib

    import aos_photo.perf as perf

    importlib.reload(perf)
    perf.device_capabilities()
    assert cv2.getNumThreads() == before
