#!/usr/bin/env python3
"""Reproducible AOS Photo benchmark on the public CC0 sample RAWs.

Measures cold engine startup, RAW decode plus thumbnail generation, the AI
culling pipeline, AI edit inference plus a developed sRGB preview, full-res
JPEG export plus XMP write, and peak RSS. Prints JSON or Markdown.

The sample shoot is three CC0 ARW files. ``--synthetic-batch N`` repeats those
files (hard-linked within the temporary folder) so decode and pipeline timings can be scaled without
inventing private photographs.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ENGINE_DIR = REPO / "engine"
SAMPLE_SHOOT = REPO / "tests" / "fixtures" / "raws" / "sample-shoot"

if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

from aos_photo.perf import (  # noqa: E402
    StageTimer,
    benchmark_summary,
    current_rss_mb,
    device_capabilities,
    dumps_summary,
    peak_rss_mb,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="Print the benchmark document as JSON.")
    output.add_argument("--markdown", action="store_true", help="Print a Markdown report.")
    parser.add_argument("--cold-runs", type=int, default=3, help="Cold-start samples. Median is reported.")
    parser.add_argument(
        "--synthetic-batch",
        type=int,
        default=0,
        metavar="N",
        help="Repeat isolated copies of the sample RAWs until the working set has N frames.",
    )
    parser.add_argument("--timeout", type=float, default=300.0, help="Seconds to wait for health or a job.")
    parser.add_argument("--out", type=Path, help="Also write the JSON document to this path.")
    parser.add_argument("--python", type=Path, default=Path(sys.executable), help="Interpreter used to spawn the engine.")
    return parser.parse_args()


def sample_raws() -> list[Path]:
    files = sorted(path for path in SAMPLE_SHOOT.iterdir() if path.suffix.lower() == ".arw" and path.is_file())
    if not files:
        raise SystemExit(f"sample shoot missing: {SAMPLE_SHOOT}")
    return files


def working_set(batch: int, dest: Path) -> list[Path]:
    sources = sample_raws()
    if batch <= 0:
        return sources
    if batch < len(sources):
        raise SystemExit(f"--synthetic-batch must be 0 or at least {len(sources)}")
    dest.mkdir(parents=True, exist_ok=True)
    linked: list[Path] = []
    for index in range(batch):
        src = sources[index % len(sources)]
        target = dest / f"{index:04d}-{src.name}"
        # Linking a source changes ctime even with no byte changes. Other
        # readers correctly reject that change during import. Only reuse
        # inodes inside the disposable batch, never the shared fixtures.
        if index < len(sources):
            shutil.copyfile(src, target)
        else:
            first = linked[index % len(sources)]
            try:
                os.link(first, target)
            except OSError:
                shutil.copyfile(first, target)
        linked.append(target)
    return linked


def median(values: list[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if not ordered:
        raise ValueError("median of empty list")
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def engine_env(data: Path, port: int, token: str) -> dict[str, str]:
    env = os.environ.copy()
    env["AOS_ENGINE_TOKEN"] = token
    env["AOS_ENGINE_PORT"] = str(port)
    env["AOS_DATA_DIR"] = str(data)
    env["AOS_FIXTURE_DIR"] = str(SAMPLE_SHOOT)
    env["PYTHONPATH"] = str(ENGINE_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.pop("AOS_PRINT_TOKEN", None)
    return env


def start_engine(python: Path, data: Path, port: int, token: str) -> subprocess.Popen:
    log = (data / "sidecar.log").open("w", encoding="utf-8")
    return subprocess.Popen(
        [str(python), "-m", "aos_engine"],
        env=engine_env(data, port, token),
        cwd=data,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def stop_engine(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    # A packaged engine may be launched directly by a test without its own
    # session. In that case only signal our child, never the caller's group.
    def send(sig):
        try:
            if hasattr(os, "getpgid") and os.getpgid(proc.pid) == proc.pid:
                os.killpg(proc.pid, sig)
            else:
                proc.send_signal(sig)
        except ProcessLookupError:
            pass  # Already exiting. Still reap it below.

    send(signal.SIGTERM)
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        send(signal.SIGKILL)
        proc.wait(timeout=3)


def http_call(port: int, method: str, path: str, token: str | None = None, body: dict | None = None) -> tuple[int, dict | str]:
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
            status, payload = http_call(port, "GET", "/health")
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(0.02)
            continue
        if status == 200 and isinstance(payload, dict) and payload.get("ok") is True:
            return time.perf_counter() - started
        time.sleep(0.02)
    raise SystemExit(f"cold start exceeded {timeout:.0f}s")


def wait_job(port: int, token: str, job_id: str, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, payload = http_call(port, "GET", f"/jobs/{job_id}", token)
        if status != 200 or not isinstance(payload, dict):
            raise SystemExit(f"job poll failed: {status} {payload}")
        state = payload.get("status")
        if state == "done":
            return payload
        if state in {"error", "cancelled"}:
            raise SystemExit(f"job {job_id} {state}: {payload.get('error')}")
        time.sleep(0.05)
    raise SystemExit(f"job {job_id} timed out")


def measure_cold_start(python: Path, runs: int, timeout: float) -> tuple[list[float], float]:
    token = "benchmark-token-not-printed"
    samples: list[float] = []
    peak = 0.0
    for _ in range(max(1, runs)):
        port = free_port()
        with tempfile.TemporaryDirectory(prefix="aos-bench-cold-") as tmp:
            data = Path(tmp)
            proc = start_engine(python, data, port, token)
            try:
                samples.append(wait_healthy(port, proc, timeout))
                peak = max(peak, peak_rss_mb(proc.pid), current_rss_mb(proc.pid))
            finally:
                stop_engine(proc)
    return samples, peak


def measure_decode_thumbnails(raws: list[Path], work: Path) -> StageTimer:
    from aos_engine.raw_decode import decode_metadata, extract_preview, finalize_preview

    preview_dir = work / "thumbs"
    preview_dir.mkdir(parents=True, exist_ok=True)
    timer = StageTimer("raw_decode_thumbnail", frames=len(raws))
    with timer:
        for index, raw in enumerate(raws):
            info = decode_metadata(raw)
            dest = preview_dir / f"{index:04d}.jpg"
            if not extract_preview(raw, dest):
                raise SystemExit(f"thumbnail extract failed: {raw.name}")
            finalize_preview(dest, info.orientation, 1024)
            if dest.stat().st_size < 1000:
                raise SystemExit(f"thumbnail too small: {dest}")
    return timer


def _require_ok(status: int, payload: dict | str, what: str) -> dict:
    if status != 200 or not isinstance(payload, dict):
        raise SystemExit(f"{what} failed: {status} {payload}")
    return payload


def measure_pipeline(python: Path, shoot: Path, timeout: float) -> dict:
    token = "benchmark-token-not-printed"
    port = free_port()
    peak = 0.0
    with tempfile.TemporaryDirectory(prefix="aos-bench-pipe-") as tmp:
        data = Path(tmp)
        proc = start_engine(python, data, port, token)
        try:
            wait_healthy(port, proc, timeout)
            peak = max(peak, peak_rss_mb(proc.pid))

            imported = StageTimer("import_for_pipeline")
            with imported:
                status, payload = http_call(port, "POST", "/shoots", token, {"path": str(shoot), "name": "benchmark"})
                body = _require_ok(status, payload, "import")
                job = wait_job(port, token, body["job_id"], timeout)
            result = job.get("result") or {}
            frames = int(result.get("imported") or 0)
            shoot_id = result.get("shoot_id")
            if frames < 1 or not shoot_id:
                raise SystemExit(f"import produced no frames: {result}")
            peak = max(peak, peak_rss_mb(proc.pid))

            cull = StageTimer("ai_cull", frames=frames)
            with cull:
                status, payload = http_call(port, "POST", "/predict_cull", token, {"shoot_id": shoot_id})
                body = _require_ok(status, payload, "cull")
                wait_job(port, token, body["job_id"], timeout)
            peak = max(peak, peak_rss_mb(proc.pid))

            status, frame_payload = http_call(port, "GET", f"/shoots/{shoot_id}/frames", token)
            frame_body = _require_ok(status, frame_payload, "list frames")
            frame_rows = frame_body.get("frames") or frame_body.get("items") or frame_body
            if isinstance(frame_rows, dict):
                frame_rows = frame_rows.get("frames") or []
            frame_ids = [row["id"] for row in frame_rows if isinstance(row, dict) and row.get("id")]
            if len(frame_ids) != frames:
                # Some payloads wrap the list; fall back to whatever ids we got.
                if not frame_ids:
                    raise SystemExit(f"could not list frames: {frame_body}")

            edit = StageTimer("ai_edit_preview", frames=len(frame_ids) or frames)
            with edit:
                status, payload = http_call(port, "POST", "/predict_sliders", token, {"shoot_id": shoot_id})
                body = _require_ok(status, payload, "edit")
                wait_job(port, token, body["job_id"], timeout)
                for frame_id in frame_ids:
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/frames/{frame_id}/preview?tier=screen",
                        method="GET",
                    )
                    req.add_header("Authorization", f"Bearer {token}")
                    with urllib.request.urlopen(req, timeout=120) as response:
                        blob = response.read()
                    if len(blob) < 1000 or blob[:2] != b"\xff\xd8":
                        raise SystemExit(f"developed preview missing for {frame_id}")
            peak = max(peak, peak_rss_mb(proc.pid))

            export = StageTimer("fullres_jpeg_xmp", frames=len(frame_ids) or frames)
            with export:
                status, payload = http_call(
                    port,
                    "POST",
                    "/export",
                    token,
                    {"shoot_id": shoot_id, "format": "jpeg"},
                )
                export_body = _require_ok(status, payload, "jpeg export")
                status, payload = http_call(port, "POST", "/write_xmp", token, {"shoot_id": shoot_id})
                xmp_body = _require_ok(status, payload, "xmp write")
            peak = max(peak, peak_rss_mb(proc.pid), current_rss_mb(proc.pid))
        finally:
            stop_engine(proc)
    return {
        "frames": frames,
        "import": imported,
        "cull": cull,
        "edit": edit,
        "export": export,
        "export_result": export_body,
        "xmp_result": xmp_body,
        "peak_rss_mb": peak,
    }


def host_label(caps: dict) -> str:
    system = caps["platform"]["system"]
    machine = caps["platform"]["machine"]
    if system == "Linux":
        return f"CPU Linux VM ({machine}, {caps['cpu_count']} logical CPUs)"
    if caps.get("apple_silicon"):
        return f"Apple Silicon ({machine}, {caps['cpu_count']} logical CPUs)"
    return f"{system} {machine} ({caps['cpu_count']} logical CPUs)"


def markdown_report(summary: dict) -> str:
    host = summary["host"]
    caps = host.get("capabilities") or host
    label = host.get("label") or host_label(caps if "platform" in caps else device_capabilities())
    lines = [
        f"# AOS Photo benchmark",
        "",
        f"Host: **{label}**",
        f"Frames: **{summary.get('frames', 0)}**",
        f"Peak RSS: **{summary.get('peak_rss_mb')} MB**",
        "",
        "| Stage | Frames | Wall (ms) | ms/frame | frames/sec |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for stage in summary["stages"]:
        frames = stage.get("frames") or "—"
        ms = stage.get("elapsed_ms")
        per = stage.get("ms_per_frame", "—")
        fps = stage.get("frames_per_sec", "—")
        lines.append(f"| {stage['name']} | {frames} | {ms} | {per} | {fps} |")
    lines.extend(
        [
            "",
            "Cold start is process spawn until `GET /health` returns ok. Other stages run against a live localhost engine.",
            "These numbers are from the machine that ran the script. They are not Apple Silicon measurements unless the host line says so.",
            "",
        ]
    )
    notes = summary.get("notes") or []
    for note in notes:
        lines.append(f"- {note}")
    if notes:
        lines.append("")
    return "\n".join(lines)


def run(args: argparse.Namespace) -> dict:
    caps = device_capabilities()
    raws = sample_raws()
    with tempfile.TemporaryDirectory(prefix="aos-bench-work-") as tmp:
        work = Path(tmp)
        if args.synthetic_batch:
            shoot_dir = work / "batch"
            files = working_set(args.synthetic_batch, shoot_dir)
        else:
            shoot_dir = SAMPLE_SHOOT
            files = raws

        cold_samples, cold_peak = measure_cold_start(args.python, args.cold_runs, args.timeout)
        cold_median = median(cold_samples)
        decode = measure_decode_thumbnails(files, work)
        pipeline = measure_pipeline(args.python, shoot_dir, args.timeout)

        cold_record = {
            "name": "cold_start_health",
            "elapsed_s": round(cold_median, 6),
            "elapsed_ms": round(cold_median * 1000.0, 3),
            "frames": 0,
            "extra": {
                "samples_s": [round(value, 6) for value in cold_samples],
                "runs": len(cold_samples),
            },
        }
        stages = [
            cold_record,
            decode.record,
            pipeline["cull"].record,
            pipeline["edit"].record,
            pipeline["export"].record,
        ]
        peak = max(
            cold_peak,
            pipeline["peak_rss_mb"],
            peak_rss_mb(),
            current_rss_mb(),
        )
        notes = [
            "Measured on the machine that ran scripts/benchmark.py.",
            "Sample RAWs are the public CC0 files in tests/fixtures/raws/sample-shoot.",
            "Import is setup for cull/edit/export and is not listed as its own scored stage.",
        ]
        if args.synthetic_batch:
            notes.append(
                f"Synthetic batch of {args.synthetic_batch} frames, using isolated copies of the three CC0 sample RAWs."
            )
        if caps["platform"]["system"] == "Linux":
            notes.append("This host is a CPU Linux VM. Apple Silicon numbers need a Mac run of the same command.")
        summary = benchmark_summary(stages, host={"label": host_label(caps), "capabilities": caps}, peak_rss=peak, notes=notes)
        summary["frames"] = len(files)
        summary["cold_start_samples_s"] = [round(value, 6) for value in cold_samples]
        summary["cold_start_median_s"] = round(cold_median, 6)
        summary["command"] = "python scripts/benchmark.py --json"
        summary["apple_silicon_command"] = (
            "python3 scripts/benchmark.py --markdown | tee benchmarks-apple-silicon.md"
        )
        return summary


def main() -> None:
    args = parse_args()
    summary = run(args)
    if args.out:
        args.out.write_text(dumps_summary(summary), encoding="utf-8")
    if args.json:
        sys.stdout.write(dumps_summary(summary))
        return
    sys.stdout.write(markdown_report(summary))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
