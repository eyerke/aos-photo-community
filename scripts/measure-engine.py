#!/usr/bin/env python3
"""Measure engine cold start, cull, and edit.

Cold start is process spawn until GET /health returns ok on a fresh data
directory. Cull and edit are wall time of the finished job divided by the
imported frame count, after POST /train has loaded the fixture brain.
The token is not printed. Over-budget samples still exit 0; a failed run exits 1.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

COLD_START_BUDGET_S = 5.0
CULL_PER_FRAME_BUDGET_S = 0.08
EDIT_PER_FRAME_BUDGET_S = 2.0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--binary", type=Path)
    group.add_argument("--python", type=Path)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--cold-runs", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--out", type=Path)
    return parser.parse_args()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def start(args: argparse.Namespace, data: Path, port: int, token: str) -> subprocess.Popen:
    env = os.environ.copy()
    env["AOS_ENGINE_TOKEN"] = token
    env["AOS_ENGINE_PORT"] = str(port)
    env["AOS_DATA_DIR"] = str(data)
    env.pop("AOS_PRINT_TOKEN", None)
    fixtures = args.repo / "tests" / "fixtures" / "raws" / "sample-shoot"
    env["AOS_FIXTURE_DIR"] = str(fixtures)
    log = (data / "sidecar.log").open("w", encoding="utf-8")
    if args.binary:
        command = [str(args.binary)]
    else:
        env["PYTHONPATH"] = str(args.repo / "engine")
        command = [str(args.python), "-m", "aos_engine"]
    return subprocess.Popen(
        command,
        env=env,
        cwd=data,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def stop(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and proc.poll() is None:
        time.sleep(0.05)
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=3)


def call(port: int, method: str, path: str, token: str | None = None, body: dict | None = None) -> tuple[int, dict | str]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if token is not None:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=300) as response:
            raw = response.read().decode("utf-8", "replace")
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        status = exc.code
    if not raw:
        return status, ""
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw


def wait_healthy(port: int, proc: subprocess.Popen, timeout: float) -> float:
    started = time.perf_counter()
    deadline = started + timeout
    while time.perf_counter() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"engine exited early with status {proc.returncode}")
        try:
            status, payload = call(port, "GET", "/health")
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(0.05)
            continue
        if status == 200 and isinstance(payload, dict) and payload.get("ok") is True:
            return time.perf_counter() - started
        time.sleep(0.05)
    raise SystemExit(f"cold start exceeded {timeout:.0f}s")


def wait_job(port: int, token: str, job_id: str, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, payload = call(port, "GET", f"/jobs/{job_id}", token)
        if status != 200 or not isinstance(payload, dict):
            raise SystemExit(f"job poll failed: {status} {payload}")
        state = payload.get("status")
        if state == "done":
            return payload
        if state in {"error", "cancelled"}:
            raise SystemExit(f"job {job_id} {state}: {payload.get('error')}")
        time.sleep(0.1)
    raise SystemExit(f"job {job_id} timed out")


def median(values: list[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def cold_starts(args: argparse.Namespace, token: str) -> list[float]:
    samples = []
    for _ in range(args.cold_runs):
        port = free_port()
        with tempfile.TemporaryDirectory(prefix="aos-cold-") as tmp:
            data = Path(tmp)
            proc = start(args, data, port, token)
            try:
                samples.append(wait_healthy(port, proc, args.timeout))
            finally:
                stop(proc)
    return samples


def pipeline(args: argparse.Namespace, token: str) -> dict:
    fixtures = args.repo / "tests" / "fixtures" / "raws" / "sample-shoot"
    if not fixtures.is_dir():
        raise SystemExit(f"sample shoot missing: {fixtures}")
    port = free_port()
    with tempfile.TemporaryDirectory(prefix="aos-pipeline-") as tmp:
        data = Path(tmp)
        proc = start(args, data, port, token)
        try:
            wait_healthy(port, proc, args.timeout)
            started = time.perf_counter()
            status, payload = call(port, "POST", "/train", token, {"action": "start"})
            train_s = time.perf_counter() - started
            if status != 200:
                raise SystemExit(f"/train failed: {status} {payload}")
            started = time.perf_counter()
            status, payload = call(port, "POST", "/shoots", token, {"path": str(fixtures), "name": "sample"})
            if status != 200 or not isinstance(payload, dict):
                raise SystemExit(f"import failed: {status} {payload}")
            job = wait_job(port, token, payload["job_id"], args.timeout)
            import_s = time.perf_counter() - started
            result = job.get("result") or {}
            frames = int(result.get("imported") or 0)
            shoot_id = result.get("shoot_id")
            if frames < 1 or not shoot_id:
                raise SystemExit(f"import produced no frames: {result}")
            started = time.perf_counter()
            status, payload = call(port, "POST", "/predict_cull", token, {"shoot_id": shoot_id})
            if status != 200 or not isinstance(payload, dict):
                raise SystemExit(f"cull failed: {status} {payload}")
            wait_job(port, token, payload["job_id"], args.timeout)
            cull_s = time.perf_counter() - started
            started = time.perf_counter()
            status, payload = call(port, "POST", "/predict_sliders", token, {"shoot_id": shoot_id})
            if status != 200 or not isinstance(payload, dict):
                raise SystemExit(f"edit failed: {status} {payload}")
            wait_job(port, token, payload["job_id"], args.timeout)
            edit_s = time.perf_counter() - started
        finally:
            stop(proc)
    return {
        "frames": frames,
        "train_s": train_s,
        "import_s": import_s,
        "import_s_per_frame": import_s / frames,
        "cull_s": cull_s,
        "cull_s_per_frame": cull_s / frames,
        "edit_s": edit_s,
        "edit_s_per_frame": edit_s / frames,
    }


def main() -> None:
    args = parse_args()
    token = "measure-token-not-printed"
    mode = "frozen" if args.binary else "module"
    cold = cold_starts(args, token)
    work = pipeline(args, token)
    cold_median = median(cold)
    report = {
        "mode": mode,
        "host": {
            "system": platform.system(),
            "machine": platform.machine(),
            "release": platform.release(),
        },
        "cold_start_s": cold,
        "cold_start_median_s": cold_median,
        **work,
        "budgets_s": {
            "cold_start": COLD_START_BUDGET_S,
            "cull_per_frame": CULL_PER_FRAME_BUDGET_S,
            "edit_per_frame": EDIT_PER_FRAME_BUDGET_S,
        },
        "within_budget": {
            "cold_start": cold_median <= COLD_START_BUDGET_S,
            "cull_per_frame": work["cull_s_per_frame"] <= CULL_PER_FRAME_BUDGET_S,
            "edit_per_frame": work["edit_s_per_frame"] <= EDIT_PER_FRAME_BUDGET_S,
        },
        "note": "Linux or the machine that ran this script. Not an Apple Silicon measurement unless host.system is Darwin and host.machine is arm64.",
    }
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    for name, ok in report["within_budget"].items():
        if not ok:
            print(f"OVER BUDGET {name}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
