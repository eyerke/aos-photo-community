"""A crashed desktop must release its port without affecting standalone engines."""
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

import pytest


@pytest.mark.skipif(os.name != "posix", reason="Mac desktop and Linux CI")
@pytest.mark.parametrize("owned", [True, False])
def test_engine_lifetime_when_host_pipe_closes(tmp_path, owned):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, HOME=str(tmp_path), AOS_DATA_DIR=str(tmp_path / "data"),
               AOS_ENGINE_TOKEN=secrets.token_hex(32), AOS_ENGINE_PORT=str(port),
               PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    env.pop("AOS_HOST_PIPE", None)
    if owned:
        env["AOS_HOST_PIPE"] = "1"
    with subprocess.Popen([sys.executable, "-m", "aos_engine"], env=env, cwd=tmp_path,
                          stdin=subprocess.PIPE, start_new_session=True) as proc:
        try:
            url = f"http://127.0.0.1:{port}/health"
            deadline = time.monotonic() + 60
            while True:
                assert proc.poll() is None, "Engine exited before host closed"
                try:
                    with urlopen(url, timeout=1) as reply:
                        assert reply.status == 200
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise
                    time.sleep(.05)
            # An abrupt host exit closes its write end without sending a signal.
            proc.stdin.close()
            if owned:
                assert proc.wait(timeout=10) in (0, -signal.SIGTERM)
                with socket.socket() as probe:
                    assert probe.connect_ex(("127.0.0.1", port)) != 0
            else:
                with pytest.raises(subprocess.TimeoutExpired):
                    proc.wait(timeout=.5)
                with urlopen(url, timeout=2) as reply:
                    assert reply.status == 200
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
