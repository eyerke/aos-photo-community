"""Device capability, worker-pool sizing, and stage timing.

Importing this module has no side effects: it does not change OpenCV thread
counts, environment variables, or process affinity. Optional libraries
(PyTorch, OpenCV, CUDA) are probed only when a caller asks for a snapshot.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

WORKER_KINDS = ("raw_decode", "thumbnail", "batch_export")


def cpu_count() -> int:
    """Logical CPU count. Always at least 1."""
    count = os.cpu_count()
    if count is None or count < 1:
        return 1
    return int(count)


def physical_ram_gb() -> float | None:
    """Installed RAM in GiB, or None when the OS does not expose it."""
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, OSError, ValueError):
        return None
    if pages <= 0 or page_size <= 0:
        return None
    return (pages * page_size) / (1024 ** 3)


def is_apple_silicon(
    *,
    system: str | None = None,
    machine: str | None = None,
) -> bool:
    """True on Darwin arm64 / aarch64. Arguments exist so tests can stub the host."""
    sys_name = platform.system() if system is None else system
    mach = platform.machine() if machine is None else machine
    return sys_name == "Darwin" and mach.lower() in {"arm64", "aarch64"}


def pytorch_status() -> dict[str, Any]:
    """PyTorch presence plus MPS and CUDA flags. Missing torch is not an error."""
    status: dict[str, Any] = {
        "installed": False,
        "version": None,
        "mps_available": False,
        "mps_built": False,
        "cuda_available": False,
        "cuda_device_count": 0,
    }
    try:
        import torch
    except Exception:
        return status
    status["installed"] = True
    status["version"] = getattr(torch, "__version__", None)
    mps = getattr(getattr(torch, "backends", None), "mps", None)
    if mps is not None:
        is_built = getattr(mps, "is_built", None)
        is_available = getattr(mps, "is_available", None)
        try:
            status["mps_built"] = bool(is_built()) if callable(is_built) else False
        except Exception:
            status["mps_built"] = False
        try:
            status["mps_available"] = bool(is_available()) if callable(is_available) else False
        except Exception:
            status["mps_available"] = False
    cuda = getattr(torch, "cuda", None)
    if cuda is not None:
        try:
            status["cuda_available"] = bool(cuda.is_available())
        except Exception:
            status["cuda_available"] = False
        try:
            status["cuda_device_count"] = int(cuda.device_count()) if status["cuda_available"] else 0
        except Exception:
            status["cuda_device_count"] = 0
    return status


def cuda_available() -> bool:
    """CUDA via PyTorch when present, otherwise OpenCV's device count."""
    torch_info = pytorch_status()
    if torch_info["cuda_available"]:
        return True
    try:
        import cv2
    except Exception:
        return False
    cuda = getattr(cv2, "cuda", None)
    if cuda is None:
        return False
    getter = getattr(cuda, "getCudaEnabledDeviceCount", None)
    if not callable(getter):
        return False
    try:
        return int(getter()) > 0
    except Exception:
        return False


def opencv_threading() -> dict[str, Any]:
    """Read OpenCV thread and OpenCL state. Does not call setNumThreads."""
    info: dict[str, Any] = {
        "installed": False,
        "version": None,
        "num_threads": None,
        "opencl_available": False,
        "opencl_enabled": False,
    }
    try:
        import cv2
    except Exception:
        return info
    info["installed"] = True
    info["version"] = getattr(cv2, "__version__", None)
    try:
        info["num_threads"] = int(cv2.getNumThreads())
    except Exception:
        info["num_threads"] = None
    ocl = getattr(cv2, "ocl", None)
    if ocl is not None:
        try:
            info["opencl_available"] = bool(ocl.haveOpenCL())
        except Exception:
            info["opencl_available"] = False
        try:
            info["opencl_enabled"] = bool(ocl.useOpenCL())
        except Exception:
            info["opencl_enabled"] = False
    return info


def onnxruntime_providers() -> list[str]:
    """Available ONNX Runtime execution providers, or an empty list."""
    try:
        import onnxruntime as ort
    except Exception:
        return []
    try:
        return [str(name) for name in ort.get_available_providers()]
    except Exception:
        return []


def recommended_workers(
    kind: str,
    *,
    cores: int | None = None,
    ram_gb: float | None = None,
) -> int:
    """Pool size for one pipeline stage.

    RAW decode and full-res export are memory-heavy, so the pool stays small.
    Thumbnail extraction is lighter and can use more of the CPU.
    """
    if kind not in WORKER_KINDS:
        raise ValueError(f"unknown worker kind: {kind}")
    n_cores = cpu_count() if cores is None else max(1, int(cores))
    memory = physical_ram_gb() if ram_gb is None else ram_gb
    if memory is None or memory <= 0:
        memory = 8.0
    if kind == "thumbnail":
        return max(1, min(n_cores, 16))
    if kind == "raw_decode":
        by_ram = max(1, int(memory // 3))
        return max(1, min(n_cores, by_ram, 8))
    by_ram = max(1, int(memory // 4))
    return max(1, min(n_cores, by_ram, 4))


def worker_plan(
    *,
    cores: int | None = None,
    ram_gb: float | None = None,
) -> dict[str, int]:
    return {kind: recommended_workers(kind, cores=cores, ram_gb=ram_gb) for kind in WORKER_KINDS}


def peak_rss_mb(pid: int | None = None) -> float:
    """Peak resident set size in MiB for this process or ``pid``."""
    target = os.getpid() if pid is None else int(pid)
    linux = _linux_rss_mb(target, peak=True)
    if linux is not None:
        return linux
    return _rusage_rss_mb(children=pid is not None and pid != os.getpid())


def current_rss_mb(pid: int | None = None) -> float:
    """Current resident set size in MiB."""
    target = os.getpid() if pid is None else int(pid)
    linux = _linux_rss_mb(target, peak=False)
    if linux is not None:
        return linux
    return peak_rss_mb(pid)


def _linux_rss_mb(pid: int, *, peak: bool) -> float | None:
    status = Path(f"/proc/{pid}/status")
    if not status.is_file():
        return None
    key = "VmHWM:" if peak else "VmRSS:"
    try:
        text = status.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith(key):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    kib = float(parts[1])
                except ValueError:
                    return None
                return kib / 1024.0
    return None


def _rusage_rss_mb(*, children: bool) -> float:
    import resource

    who = resource.RUSAGE_CHILDREN if children else resource.RUSAGE_SELF
    usage = resource.getrusage(who)
    rss = float(usage.ru_maxrss)
    # Linux reports KiB. macOS reports bytes.
    if sys.platform == "darwin":
        return rss / (1024.0 * 1024.0)
    return rss / 1024.0


def device_capabilities() -> dict[str, Any]:
    """Structured snapshot of CPU, accelerators, and recommended pools."""
    torch_info = pytorch_status()
    opencv = opencv_threading()
    ram = physical_ram_gb()
    cores = cpu_count()
    apple = is_apple_silicon()
    return {
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "processor": platform.processor() or platform.machine(),
        },
        "cpu_count": cores,
        "ram_gb": None if ram is None else round(ram, 2),
        "apple_silicon": apple,
        "pytorch": torch_info,
        "mps_available": bool(torch_info["mps_available"]),
        "cuda_available": cuda_available(),
        "opencv": opencv,
        "onnxruntime_providers": onnxruntime_providers(),
        "workers": worker_plan(cores=cores, ram_gb=ram),
        "render_hint": "ciraw" if apple else "rawpy",
    }


@dataclass
class StageRecord:
    name: str
    elapsed_s: float
    frames: int = 0
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def elapsed_ms(self) -> float:
        return self.elapsed_s * 1000.0

    @property
    def ms_per_frame(self) -> float | None:
        if self.frames <= 0:
            return None
        return self.elapsed_ms / self.frames

    @property
    def frames_per_sec(self) -> float | None:
        if self.frames <= 0 or self.elapsed_s <= 0:
            return None
        return self.frames / self.elapsed_s

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "elapsed_s": round(self.elapsed_s, 6),
            "elapsed_ms": round(self.elapsed_ms, 3),
            "frames": self.frames,
        }
        if self.ms_per_frame is not None:
            payload["ms_per_frame"] = round(self.ms_per_frame, 3)
        if self.frames_per_sec is not None:
            payload["frames_per_sec"] = round(self.frames_per_sec, 4)
        if self.extra:
            payload["extra"] = self.extra
        return payload


class StageTimer:
    """Wall-clock timer for one named stage.

    Use as a context manager::

        with StageTimer("decode", frames=3) as timer:
            ...
        record = timer.record
    """

    def __init__(self, name: str, *, frames: int = 0, extra: Mapping[str, Any] | None = None):
        self.name = name
        self.frames = int(frames)
        self.extra = dict(extra or {})
        self._started: float | None = None
        self._ended: float | None = None
        self.record: StageRecord | None = None

    def start(self) -> StageTimer:
        self._started = time.perf_counter()
        self._ended = None
        self.record = None
        return self

    def stop(self) -> StageRecord:
        if self._started is None:
            raise RuntimeError("StageTimer.stop() called before start()")
        self._ended = time.perf_counter()
        self.record = StageRecord(
            name=self.name,
            elapsed_s=self._ended - self._started,
            frames=self.frames,
            extra=self.extra,
        )
        return self.record

    @property
    def elapsed_s(self) -> float:
        if self.record is not None:
            return self.record.elapsed_s
        if self._started is None:
            return 0.0
        end = self._ended if self._ended is not None else time.perf_counter()
        return end - self._started

    def __enter__(self) -> StageTimer:
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._started is not None and self.record is None:
            self.stop()


def benchmark_summary(
    stages: Iterable[StageRecord | Mapping[str, Any]],
    *,
    host: Mapping[str, Any] | None = None,
    peak_rss: float | None = None,
    notes: Iterable[str] | None = None,
) -> dict[str, Any]:
    """JSON-serializable benchmark document."""
    rows: list[dict[str, Any]] = []
    total_s = 0.0
    for stage in stages:
        if isinstance(stage, StageRecord):
            row = stage.as_dict()
        else:
            row = dict(stage)
        rows.append(row)
        total_s += float(row.get("elapsed_s") or 0.0)
    payload: dict[str, Any] = {
        "host": dict(host) if host is not None else device_capabilities(),
        "stages": rows,
        "total_s": round(total_s, 6),
        "total_ms": round(total_s * 1000.0, 3),
        "peak_rss_mb": None if peak_rss is None else round(float(peak_rss), 2),
        "notes": list(notes or []),
    }
    return payload


def dumps_summary(summary: Mapping[str, Any], *, indent: int = 2) -> str:
    return json.dumps(summary, indent=indent, sort_keys=False) + "\n"
