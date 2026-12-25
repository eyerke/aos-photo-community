#!/usr/bin/env python3
"""Start a frozen or module engine and check health, auth, and the bind address.

Does not print the bearer token. Exits non-zero when the sidecar is wrong.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--binary", type=Path)
    group.add_argument("--python", type=Path)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--timeout", type=float, default=90.0)
    return parser.parse_args()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def start(args: argparse.Namespace, data: Path, port: int, token: str, log_path: Path) -> subprocess.Popen:
    env = os.environ.copy()
    env["AOS_ENGINE_TOKEN"] = token
    env["AOS_ENGINE_PORT"] = str(port)
    env["AOS_DATA_DIR"] = str(data)
    env.pop("AOS_PRINT_TOKEN", None)
    fixtures = args.repo / "tests" / "fixtures" / "raws" / "sample-shoot"
    if fixtures.is_dir():
        env["AOS_FIXTURE_DIR"] = str(fixtures)
    log = log_path.open("w", encoding="utf-8")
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


def request(port: int, path: str, token: str | None = None) -> tuple[int, str]:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}")
    if token is not None:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def wait_healthy(port: int, proc: subprocess.Popen, timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"engine exited early with status {proc.returncode}")
        try:
            status, body = request(port, "/health")
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(0.2)
            continue
        compact = body.replace(" ", "")
        if status == 200 and '"ok":true' in compact:
            return
        time.sleep(0.2)
    raise SystemExit(f"GET /health did not succeed within {timeout:.0f}s")


def assert_loopback(port: int) -> None:
    if sys.platform == "darwin":
        listeners = subprocess.check_output(
            ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fn"], text=True
        )
        addresses = {s[1:] for s in listeners.splitlines() if s.startswith("n")}
        if addresses != {f"127.0.0.1:{port}"}:
            raise SystemExit(f"Unexpected listening addresses: {addresses}")
        return
    try:
        out = subprocess.run(
            ["ss", "-H", "-ltn", f"sport = :{port}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        print("ss is not installed; skipped the bind-address check")
        return
    # ss -Hltn reports State, Recv-Q, Send-Q, Local, Peer. A wildcard
    # peer is normal for a listening socket, even on a loopback-only bind.
    rows = [line.split() for line in out.stdout.splitlines() if line.strip()]
    if out.returncode or not rows or any(
        len(row) < 5 or row[0] != "LISTEN" or row[3] != f"127.0.0.1:{port}"
        for row in rows
    ):
        raise SystemExit(f"Unexpected listener for port {port}: {out.stdout}{out.stderr}")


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


def main() -> None:
    args = parse_args()
    token = "smoke-token-not-printed"
    port = free_port()
    with tempfile.TemporaryDirectory(prefix="aos-smoke-") as tmp:
        data = Path(tmp)
        log_path = data / "sidecar.log"
        proc = start(args, data, port, token, log_path)
        try:
            started = time.perf_counter()
            wait_healthy(port, proc, args.timeout)
            elapsed = time.perf_counter() - started
            status, body = request(port, "/health")
            payload = json.loads(body)
            if status != 200 or payload.get("ok") is not True:
                raise SystemExit(f"/health failed: {status} {body[:200]}")
            if payload.get("platform") != "mac-apple-silicon":
                raise SystemExit(f"unexpected platform: {payload.get('platform')}")
            denied, _ = request(port, "/status")
            if denied != 401:
                raise SystemExit(f"/status without a token returned {denied}, expected 401")
            allowed, _ = request(port, "/status", token)
            if allowed != 200:
                raise SystemExit(f"/status with the token returned {allowed}, expected 200")
            assert_loopback(port)
            log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
            if token in log_text:
                raise SystemExit("sidecar log contains the bearer token")
            print(f"smoke ok in {elapsed:.2f}s on 127.0.0.1:{port}")
        finally:
            stop(proc)
        if proc.poll() is None:
            raise SystemExit("engine process was still running after shutdown")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
