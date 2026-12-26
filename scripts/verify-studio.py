"""Run the folder and culling workflows against disposable public RAWs only."""
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from benchmark import ENGINE_DIR, REPO, SAMPLE_SHOOT, free_port, stop_engine, wait_healthy


def main():
    with tempfile.TemporaryDirectory(prefix="aos-studio-") as tmp:
        root = Path(tmp)
        samples = root / "samples"
        shutil.copytree(SAMPLE_SHOOT, samples)
        port = free_port()
        env = {**os.environ, "PYTHONPATH": str(ENGINE_DIR), "AOS_DATA_DIR": str(root / "data"),
               "AOS_ENGINE_TOKEN": secrets.token_urlsafe(32), "AOS_ENGINE_PORT": str(port),
               "AOS_FIXTURE_DIR": str(samples), "AOS_ENGINE_ORIGIN": f"http://127.0.0.1:{port}",
               "AOS_STUDIO_TEST": "1", "OMP_NUM_THREADS": "1", "AOS_PRINT_TOKEN": "0"}
        engine = subprocess.Popen([sys.executable, "-m", "aos_engine"], cwd=ENGINE_DIR,
                                  env=env, start_new_session=True, stdout=subprocess.DEVNULL)
        try:
            wait_healthy(port, engine, 90)
            env["AOS_UI_PORT"] = str(free_port())
            subprocess.run([REPO / "node_modules/.bin/playwright", "test",
                            "--config=playwright.studio.config.ts"], cwd=REPO, env=env, check=True)
        finally:
            stop_engine(engine)


if __name__ == "__main__":
    main()
