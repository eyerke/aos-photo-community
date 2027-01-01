#!/usr/bin/env python3
"""Static checks for the macOS packaging files. No network and no build."""

from __future__ import annotations

import json
import plistlib
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def main() -> None:
    config_path = ROOT / "src-tauri" / "tauri.conf.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("identifier") != "app.aos.photo":
        fail("identifier must stay app.aos.photo")
    if config.get("productName") != "Studio—Y Photo":
        fail("productName must stay Studio—Y Photo")
    if config.get("version") != "1.5.8":
        fail("version must stay 1.5.8")
    targets = config.get("bundle", {}).get("targets")
    if targets != ["app", "dmg"]:
        fail(f"bundle targets must be app and dmg, got {targets}")
    build = config.get("build", {})
    if build.get("frontendDist") != "frontend-stub":
        fail("frontendDist must be frontend-stub so cargo test does not need ui/dist")
    stub = ROOT / "src-tauri" / "frontend-stub" / "index.html"
    if not stub.is_file():
        fail("frontend-stub/index.html is missing")
    if build.get("beforeBuildCommand") != "npm run build --prefix ui":
        fail("beforeBuildCommand must build the Vite UI from the project root")
    if build.get("beforeDevCommand") != "npm run dev --prefix ui":
        fail("beforeDevCommand must start the Vite UI from the project root")
    if build.get("devUrl") != "http://127.0.0.1:43123":
        fail("devUrl must be the Vite harness on 127.0.0.1:43123")
    macos = config.get("bundle", {}).get("macOS", {})
    if macos.get("minimumSystemVersion") != "14.0":
        fail("minimumSystemVersion must be 14.0")
    if macos.get("entitlements") != "entitlements.plist":
        fail("macOS entitlements file must be entitlements.plist")
    if config.get("bundle", {}).get("resources"):
        fail("keep bundle resources in tauri.resources.json so cargo test does not need ui/dist")
    overlay_path = ROOT / "src-tauri" / "tauri.resources.json"
    overlay = json.loads(overlay_path.read_text(encoding="utf-8"))
    resources = overlay.get("bundle", {}).get("resources", {})
    for key in ("resources/engine/", "resources/exiftool/", "resources/fixtures/sample-shoot/", "../ui/dist/"):
        if key not in resources:
            fail(f"tauri.resources.json missing {key}")
    icons = config.get("bundle", {}).get("icon", [])
    if "icons/icon.png" not in icons or "icons/icon.icns" in icons:
        fail("tauri.conf.json icons must include icon.png and omit icon.icns")
    drawing = ROOT / "src-tauri" / "icons" / "studio-y.svg"
    if drawing.read_bytes() != (ROOT / "ui" / "public" / "favicon.svg").read_bytes():
        fail("The Dock and About artwork differ. Update both SVGs together.")
    overlay_icons = overlay.get("bundle", {}).get("icon", [])
    for name in ("icons/icon.icns", "icons/128x128@2x.png", "icons/icon.png"):
        if name not in overlay_icons:
            fail(f"tauri.resources.json icons missing {name}")

    capabilities = json.loads((ROOT / "src-tauri" / "capabilities" / "default.json").read_text(encoding="utf-8"))
    if capabilities.get("windows") != ["main"]:
        fail("capability window must be main")
    if "core:default" not in capabilities.get("permissions", []):
        fail("capability must keep core:default")

    if "allow-photos-delivery" not in capabilities.get("permissions", []):
        fail("main window needs the confirmed Photos delivery capability")
    info = plistlib.loads((ROOT / "src-tauri" / "Info.plist").read_bytes())
    if "Photoshop" not in info.get("NSAppleEventsUsageDescription", ""):
        fail("Explain the optional Photoshop proof before requesting Automation")
    purpose = info.get("NSPhotoLibraryAddUsageDescription")
    if not isinstance(purpose, str) or not purpose.strip():
        fail("Photos add-only purpose string is missing")
    if "NSPhotoLibraryUsageDescription" in info:
        fail("Photos delivery must not request library read access")

    entitlements = ROOT / "src-tauri" / "entitlements.plist"
    with entitlements.open("rb") as stream:
        grants = plistlib.load(stream)
        if grants.get("com.apple.security.automation.apple-events") is not True:
            fail("Hardened runtime must allow a user-requested Photoshop proof")
        if grants.get("com.apple.security.personal-information.photos-library") is not True:
            fail("Hardened runtime must allow the PhotoKit add-only request")
    tree = ET.parse(entitlements)
    if tree.getroot().tag != "plist":
        fail("entitlements.plist is not a plist")

    required = [
        ROOT / "src-tauri" / "src" / "main.rs",
        ROOT / "src-tauri" / "packaging" / "engine_entry.py",
        ROOT / "src-tauri" / "packaging" / "aos-engine.spec",
        ROOT / "scripts" / "build-macos.sh",
        ROOT / "scripts" / "freeze-engine.sh",
        ROOT / "scripts" / "bundle-exiftool.sh",
        ROOT / "scripts" / "stage-fixtures.sh",
        ROOT / "scripts" / "check-packaging.sh",
        ROOT / "scripts" / "smoke-engine.py",
        ROOT / "scripts" / "measure-engine.py",
        ROOT / "scripts" / "package-release-assets.sh",
        ROOT / "scripts" / "prepare-public-release.sh",
        ROOT / "scripts" / "import-apple-cert.sh",
        ROOT / "src-tauri" / "tauri.resources.json",
        ROOT / "docs" / "BUILD-macOS.md",
        ROOT / ".github" / "workflows" / "macos-desktop.yml",
        ROOT / ".github" / "workflows" / "release.yml",
    ]
    for path in required:
        if not path.is_file():
            fail(f"missing {path.relative_to(ROOT)}")

    build_script = (ROOT / "scripts" / "build-macos.sh").read_text(encoding="utf-8")
    for name in ("APPLE_SIGNING_IDENTITY", "APPLE_ID", "APPLE_TEAM_ID", "APPLE_PASSWORD"):
        if name not in build_script:
            fail(f"build-macos.sh does not mention {name}")
    if "aarch64-apple-darwin" not in build_script:
        fail("build-macos.sh must target aarch64-apple-darwin")
    if 'BUNDLE_ID="app.aos.photo"' not in build_script:
        fail("build-macos.sh must expect CFBundleIdentifier app.aos.photo")
    spec = (ROOT / "src-tauri" / "packaging" / "aos-engine.spec").read_text(encoding="utf-8")
    if 'os.path.join(root, "engine", "models")' not in spec or '(models, "models")' not in spec:
        fail("aos-engine.spec must bundle engine/models next to the package")
    if "basecurves" not in spec:
        fail("aos-engine.spec must bundle the Sony base curves")
    freeze = (ROOT / "scripts" / "freeze-engine.sh").read_text(encoding="utf-8")
    if "--exclude models" in freeze:
        fail("freeze-engine.sh must not drop engine/models")
    if "dinov2_vits14.onnx" not in freeze or "lgbm-personal-catalog-1.227.0" not in freeze:
        fail("freeze-engine.sh must require the 1.227.0 head and DINOv2")
    if "face_detection_yunet_2023mar.onnx" not in freeze:
        fail("freeze-engine.sh must require the YuNet face detector")
    if "build-mac-icon.sh" not in build_script or "CFBundleIconFile" not in build_script:
        fail("The Mac build must generate and verify the Dock icon")
    if 'APPLE_SIGNING_IDENTITY="-"' not in build_script:
        fail("build-macos.sh must ad-hoc sign when no identity is set")
    if 'tauri.resources.json' not in build_script or "--config" not in build_script:
        fail("build-macos.sh must pass --config src-tauri/tauri.resources.json")

    workflow = (ROOT / ".github" / "workflows" / "macos-desktop.yml").read_text(encoding="utf-8")
    if "macos-15" not in workflow:
        fail("workflow must use macos-15")
    if "macos-14" in workflow:
        fail("workflow must not use the retired macos-14 runner")
    mac_job = workflow.partition("  unsigned-dmg:")[2].partition("  linux-packaging-check:")[0]
    probe = mac_job.find("run: bash scripts/check-imageio.sh")
    if probe < 0 or probe >= mac_job.find("run: bash scripts/build-macos.sh"):
        fail("Run ImageIO readback on the packaging runner before building")
    if "upload-artifact" not in workflow:
        fail("workflow must upload the dmg")
    if "APPLE_PASSWORD:" in workflow or "APPLE_ID:" in workflow:
        fail("unsigned desktop workflow must not set Apple credentials")

    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    for needle in ("v*", "workflow_dispatch", "SHA256SUMS.txt", "Studio-Y-Photo-macOS-arm64.dmg", "gh release"):
        if needle not in release:
            fail(f"release.yml missing {needle}")
    for job, publish in ((mac_job, "actions/upload-artifact"), (release, "gh release create")):
        gates = ["bash scripts/check-imageio.sh", "bash scripts/build-macos.sh",
                 "bash scripts/package-release-assets.sh", "bash scripts/build-xmp-check.sh",
                 "bash scripts/verify-release-dmg.sh", '--exercise "$RUNNER_TEMP/xmp-check"', publish]
        positions = [job.find(gate) for gate in gates]
        if -1 in positions or positions != sorted(positions):
            fail("Exercise the mounted disk image before uploading or publishing")
    cask = (ROOT / "packaging/homebrew/aos-photo.rb").read_text(encoding="utf-8")
    digests = re.findall(r'^  sha256 "([0-9a-f]{64})"$', cask, re.MULTILINE)
    if 'depends_on macos: :sonoma' not in cask or len(digests) != 1 or digests[0] == "0" * 64:
        fail("Pin a release checksum and the supported macOS version in the cask")
    if any(path in cask for path in ("~/Library/Application Support/", "~/.aos-photo")):
        fail("Keep application data out of Homebrew zap")
    if "macos-15" not in release:
        fail("release.yml must use macos-15")
    if "macos-14" in release:
        fail("release.yml must not use the retired macos-14 runner")
    if "secrets.APPLE_CERTIFICATE" not in release:
        fail("release.yml must read optional Apple signing secrets")
    if "APPLE_PASSWORD: app-specific" in release or "BEGIN PRIVATE KEY" in release:
        fail("release.yml must not hardcode Apple credentials")

    exif = (ROOT / "scripts" / "bundle-exiftool.sh").read_text(encoding="utf-8")
    if "13.59" not in exif:
        fail("bundle-exiftool.sh must pin ExifTool 13.59")
    digest = "87d3317882fdae9cb4dcfe57a96a378d0132ffc02c731315bf128b19ddcf7aac"
    if digest not in exif:
        fail("bundle-exiftool.sh sha256 does not match the pinned tarball")

    doc = (ROOT / "docs" / "BUILD-macOS.md").read_text(encoding="utf-8")
    measure = (ROOT / "scripts" / "measure-engine.py").read_text(encoding="utf-8")
    for needle in ("COLD_START_BUDGET_S = 5.0", "CULL_PER_FRAME_BUDGET_S = 0.08", "EDIT_PER_FRAME_BUDGET_S = 2.0"):
        if needle not in measure:
            fail(f"measure-engine.py missing {needle}")
    for needle in ("5.0 s", "0.080 s", "2.0 s", "--require-notarized", "Gatekeeper"):
        if needle not in doc:
            fail(f"BUILD-macOS.md missing {needle!r}")

    secret_needles = ("BEGIN PRIVATE KEY", "BEGIN RSA PRIVATE KEY", "AKIA")
    for path in required:
        text = path.read_text(encoding="utf-8", errors="replace")
        for needle in secret_needles:
            if needle in text:
                fail(f"{path.name} contains {needle}")

    print("macos packaging config ok")


if __name__ == "__main__":
    main()
