"""Run the folder and culling workflows against disposable public RAWs only."""
import argparse
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from benchmark import ENGINE_DIR, REPO, SAMPLE_SHOOT, free_port, http_call, stop_engine, wait_healthy, wait_job


def browser_specs(specs, browser):
    """Keep screenshots separate when Playwright clears its output on startup."""
    options = [*specs, f"--project={browser}"]
    for i, arg in enumerate(specs):
        if arg.startswith("--output="):
            options[i] = "--output=" + str(Path(arg.split("=", 1)[1]) / browser)
            break
        if arg == "--output" and i + 1 < len(specs):
            options[i+1] = str(Path(specs[i+1]) / browser)
            break
    else:
        options.append(f"--output=test-results/studio/{browser}")
    return options


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, help="Test the compiled UI and sidecar from a local Mac app bundle")
    parser.add_argument("--profile-fixtures", action="store_true", help="Create disposable catalog and rename samples")
    parser.add_argument("--welcome", action="store_true", help="Isolate first launch and critique checks")
    parser.add_argument("--library", action="store_true", help="Seed one edited shoot for library, search and adjustment tests")
    parser.add_argument("specs", nargs="*", help="Optional Playwright spec filters")
    args = parser.parse_args()
    # Profile tests intentionally train a model, save favorites and rename files.
    # Each browser needs the original catalog and its own engine, as on CI.
    if (args.profile_fixtures or args.welcome) and not any(arg.split("=", 1)[0] == "--project" for arg in args.specs):
        for browser in ("chromium", "webkit"):
            run(args, browser_specs(args.specs, browser))
    else:
        run(args, args.specs)


def run(args, specs):
    with tempfile.TemporaryDirectory(prefix="aos-studio-") as tmp:
        root = Path(tmp)
        samples = root / "samples"
        shutil.copytree(SAMPLE_SHOOT, samples)
        port = free_port()
        env = {**os.environ, "PYTHONPATH": str(ENGINE_DIR), "AOS_DATA_DIR": str(root / "data"),
               "AOS_ENGINE_TOKEN": secrets.token_urlsafe(32), "AOS_ENGINE_PORT": str(port),
               "AOS_FIXTURE_DIR": str(samples), "AOS_ENGINE_ORIGIN": f"http://127.0.0.1:{port}",
               "AOS_STUDIO_TEST": "1", "OMP_NUM_THREADS": "1", "AOS_PRINT_TOKEN": "0"}
        env.pop("AOS_STUDIO_UI", None)
        env.pop("AOS_RENAME_TEST_DIR", None)
        env.pop("AOS_TRAINING_TEST_CATALOG", None)
        env.pop("AOS_FAVORITE_TEST_DIR", None)
        if args.profile_fixtures:
            sys.path[:0] = [str(ENGINE_DIR), str(ENGINE_DIR / "tests")]
            from test_catalog_style import make_catalog
            env["AOS_TRAINING_TEST_CATALOG"] = str(make_catalog(root, sorted(samples.glob("*.ARW"))[0]))
            shutil.copytree(samples, root/"rename")
            env["AOS_RENAME_TEST_DIR"] = str(root/"rename")
            favorites = root/"favorites"
            favorites.mkdir()
            paths = sorted(samples.glob("*.ARW"))
            for index in range(8):
                copy = favorites/f"training-{index}.ARW"
                shutil.copyfile(paths[index % len(paths)], copy)
                with copy.open("ab") as handle:
                    handle.write(bytes(index+1))
            env["AOS_FAVORITE_TEST_DIR"] = str(favorites)
        cmd, cwd, engine_env = [sys.executable, "-m", "aos_engine"], ENGINE_DIR, env
        if args.app:
            resources = args.app.resolve(strict=True) / "Contents/Resources"
            executable = resources / "engine/aos-engine"
            if not executable.is_file() or not (resources / "ui/index.html").is_file():
                parser.error("Expected a Studio—Y Photo app with a packaged engine and UI.")
            env["AOS_STUDIO_UI"] = str(resources / "ui")
            cmd, cwd = [executable], root
            engine_env = {**env, "HOME": str(root), "PATH": f"{resources}/exiftool:/usr/bin:/bin"}
            engine_env.pop("PYTHONPATH", None)
        engine = subprocess.Popen(cmd, cwd=cwd, env=engine_env, start_new_session=True,
                                  stdout=subprocess.DEVNULL)
        try:
            wait_healthy(port, engine, 90)
            # Keep the normal import tests on an empty catalog.
            env.pop("AOS_STUDIO_LIBRARY", None)
            env["AOS_STUDIO_WELCOME"] = "1" if args.welcome else "0"
            if args.library:
                token = env["AOS_ENGINE_TOKEN"]
                status, result = http_call(port, "POST", "/shoots", token, {
                    "name": "Sample gallery", "path": str(samples), "workflow": "edit",
                })
                if not isinstance(result, dict) or not result.get("job_id"):
                    raise SystemExit(f"Could not create the sample gallery (HTTP {status})")
                wait_job(port, token, result["job_id"], 180)
                env["AOS_STUDIO_LIBRARY"] = "1"
            env["AOS_UI_PORT"] = str(free_port())
            subprocess.run([REPO / "node_modules/.bin/playwright", "test",
                            "--config=playwright.studio.config.ts", *specs], cwd=REPO, env=env, check=True)
        finally:
            stop_engine(engine)


if __name__ == "__main__":
    main()
