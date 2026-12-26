"""Isolated packaged engine and perceptual grid for public camera checks."""
from contextlib import contextmanager
import secrets
import subprocess

import cv2
import numpy as np

from benchmark import free_port, http_call, stop_engine, wait_healthy, wait_job


@contextmanager
def engine(app, root, *, on_start=None):
    resources = app.resolve() / "Contents/Resources"
    port, token = free_port(), secrets.token_urlsafe(32)
    env = dict(AOS_DATA_DIR=str(root / "library"), AOS_ENGINE_TOKEN=token, AOS_ENGINE_PORT=str(port),
               HOME=str(root), OMP_NUM_THREADS="1", PATH=f"{resources}/exiftool:/usr/bin:/bin")

    def request(route, body=None, *, method=None):
        status, result = http_call(port, method or ("GET" if body is None else "POST"), route, token, body)
        if status != 200 or not isinstance(result, dict):
            detail = result.get("detail", "") if isinstance(result, dict) and status == 409 else ""
            raise RuntimeError(f"{route} returned {status} {detail}".strip())
        if "job_id" in result:
            return wait_job(port, token, result["job_id"], 600)
        return result

    with (root / "engine.log").open("a") as log:
        proc = subprocess.Popen([resources / "engine/aos-engine"], cwd=root, env=env,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        wait_healthy(port, proc, 90)
        if on_start:
            on_start(proc)
        yield request
    finally:
        stop_engine(proc)


def lab(image):
    rgb = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
    return cv2.cvtColor(cv2.resize(rgb, (64, 44), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2LAB)
