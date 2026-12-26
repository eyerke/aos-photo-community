"""Run the production PhotoKit writer against a disposable simulator only."""
import argparse
import plistlib
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "app.aos.phototest."


def run(*args, timeout=60):
    result = subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE, timeout=timeout)
    return result.stdout.strip()


def build(folder, sources):
    source = (ROOT / "src-tauri/src/photos.m").read_text()
    (folder / "save.inc").write_text(source[source.index("int aos_photos_save("):])
    run("xcrun", "--sdk", "iphonesimulator", "clang", "-arch", "arm64",
        "-mios-simulator-version-min=17.0", "-fobjc-arc", "-fblocks",
        "-framework", "Photos", "-framework", "UIKit", "-framework", "Foundation",
        "-I", folder, ROOT / "scripts/photos-probe.m", "-o", folder / "Probe")
    for role in ("write", "read"):
        app = folder / (role + ".app")
        app.mkdir()
        shutil.copy(folder / "Probe", app)
        info = dict(CFBundleIdentifier=PREFIX + role, CFBundleName="Test",
                    CFBundleExecutable="Probe", CFBundleVersion="1", CFBundlePackageType="APPL",
                    CFBundleShortVersionString="1.0", MinimumOSVersion="17.0", UILaunchScreen={})
        info["UIApplicationSceneManifest"] = {"UISceneConfigurations": {
            "UIWindowSceneSessionRoleApplication": [
                {"UISceneConfigurationName": "Default", "UISceneDelegateClassName": "Delegate"}]}}
        if role == "write":
            permission = "NSPhotoLibraryAddUsageDescription"
            for name, path in sources.items():
                shutil.copyfile(path, app / name)
        else:
            permission = "NSPhotoLibraryUsageDescription"
        info[permission] = "Test public fixtures in a disposable simulator."
        (app / "Info.plist").write_bytes(plistlib.dumps(info))
        run("codesign", "--force", "--sign", "-", app)


def exercise(folder, sources, device):
    def sim(command, *args):
        return run("xcrun", "simctl", command, device, *args, timeout=180)

    def launch(role, arg):
        return run("xcrun", "simctl", "launch", "--console", device, PREFIX + role, arg)

    def audit(expected):
        report = launch("read", "read")
        names = re.findall(r"^matched (\S+) ", report, re.M)
        if sorted(names) != sorted(expected) or f"verified {len(expected)} library " not in report:
            raise RuntimeError(report)
        print(f"Verified {len(names)} test assets", flush=True)

    sim("boot")
    sim("bootstatus", "-b")
    for role in ("write", "read"):
        sim("install", folder / (role + ".app"))
    sim("privacy", "grant", "photos", PREFIX + "read")
    saved = []
    for name in sources:
        stem = Path(name).stem
        for command, expected in [("revoke", "access 2"), ("grant", f"save {stem} 1")]:
            sim("privacy", command, "photos-add", PREFIX + "write")
            result = launch("write", stem)
            if expected not in result.splitlines():
                raise RuntimeError(result)
            if command == "grant":
                saved.append(name)
            audit(saved)
    container = Path(sim("get_app_container", PREFIX + "read", "data"))
    for name, source in sources.items():
        with Image.open(source) as a, Image.open(container / name) as b:
            if (a.mode != b.mode or a.size != b.size or a.tobytes() != b.tobytes()
                    or a.info["icc_profile"] != b.info.get("icc_profile")):
                raise RuntimeError(f"Pixel or ICC mismatch for {name}")
            print(name, a.size, "pixels and ICC match")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jpeg", nargs=2, type=Path, help="Public JPEG export with ICC profile")
    parser.add_argument("--device", default="com.apple.CoreSimulator.SimDeviceType.iPhone-17")
    parser.add_argument("--runtime", default="com.apple.CoreSimulator.SimRuntime.iOS-27-0")
    args = parser.parse_args()
    sources = {f"Apple-Proof-{i:04}.jpg": p for i, p in enumerate(args.jpeg, 1)}
    for path in sources.values():
        with Image.open(path) as image:
            if image.format != "JPEG" or not image.info.get("icc_profile"):
                parser.error("Use JPEGs with embedded ICC profiles")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        build(folder, sources)
        device = str(uuid.UUID(run("xcrun", "simctl", "create", "AOS Photo disposable",
                                   args.device, args.runtime))).upper()
        try:
            exercise(folder, sources, device)
        finally:
            try:
                run("xcrun", "simctl", "shutdown", device)
            finally:
                run("xcrun", "simctl", "delete", device)


if __name__ == "__main__":
    main()
