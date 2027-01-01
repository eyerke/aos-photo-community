#!/usr/bin/env bash
# Verify a published Studio—Y Photo Apple Silicon disk image.
#
#   bash scripts/verify-release-dmg.sh path/to/Studio-Y-Photo-macOS-arm64.dmg
#   bash scripts/verify-release-dmg.sh path/to/Studio-Y-Photo-macOS-arm64.dmg --checksums SHA256SUMS.txt
#   bash scripts/verify-release-dmg.sh --self-test
#
# On macOS the image is mounted read-only, then detached on EXIT. On Linux,
# or with --self-test, the script checks its own syntax and SHA-256 matching
# against a temporary file so the release gate can run without hdiutil.
set -euo pipefail

SCRIPT_PATH="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
EXPECTED_VERSION="1.5.8"
EXPECTED_BUNDLE_ID="app.aos.photo"
APP_NAME="Studio—Y Photo.app"
DMG_NAME="Studio-Y-Photo-macOS-arm64.dmg"
ENGINE_REL="Contents/Resources/engine/aos-engine"
DINO_REL="Contents/Resources/engine/_internal/models/backbones/dinov2_vits14.onnx"
YUNET_REL="Contents/Resources/engine/_internal/models/backbones/face_detection_yunet_2023mar.onnx"

DMG_PATH=""
CHECKSUMS_PATH=""
SELF_TEST=0
EXERCISE=""
RELEASE_TEAM=""
MOUNT_POINT=""
WORKDIR=""

usage() {
  cat <<'EOF'
Usage: bash scripts/verify-release-dmg.sh DMG_PATH [--checksums FILE] [--require-notarized TEAM_ID]
       bash scripts/verify-release-dmg.sh --self-test
       bash scripts/verify-release-dmg.sh --help

Verify a Studio—Y Photo Apple Silicon disk image.

  DMG_PATH                 Path to Studio-Y-Photo-macOS-arm64.dmg
  --checksums FILE         SHA256SUMS.txt from the same GitHub Release
  --require-notarized ID   Require Developer ID signatures from this Apple team,
                           stapled tickets and Gatekeeper approval on macOS
  --exercise SDK_CLIENT    Run packaged workflows on a trusted local build with checksums
  --self-test              bash -n plus a SHA-256 match against a temp file
  --help                   Show this help

On macOS the script mounts the image read-only, checks Studio—Y Photo.app,
CFBundleShortVersionString 1.5.8, the frozen aos-engine sidecar, DINOv2
and YuNet. Requires arm64 binaries and a valid code signature. Reports spctl.
On Linux, or with --self-test, only the syntax and checksum self-test run.
EOF
}

fail() {
  echo "verify-release-dmg: $*" >&2
  exit 1
}

sha256_file() {
  local path="$1"
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$path" | awk '{print $1}'
  elif command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$path" | awk '{print $1}'
  else
    fail "need shasum or sha256sum"
  fi
}

expected_hash_from_sums() {
  local sums="$1"
  local dmg="$2"
  local base
  base="$(basename "$dmg")"
  python3 - "$sums" "$base" <<'PY'
import sys
from pathlib import Path

sums = Path(sys.argv[1])
wanted = sys.argv[2]
text = sums.read_text(encoding="utf-8")
matches = []
for raw in text.splitlines():
    line = raw.strip()
    if not line or line.startswith("#"):
        continue
    parts = line.split(maxsplit=1)
    if len(parts) < 2:
        continue
    digest = parts[0].lower()
    name = parts[-1].lstrip("*")
    name = Path(name).name
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        continue
    if name == wanted:
        matches.append(digest)
if len(matches) != 1:
    raise SystemExit(f"expected one SHA-256 line for {wanted} in {sums}")
print(matches[0])
PY
}

verify_checksum() {
  local dmg="$1"
  local sums="$2"
  [[ -f "$dmg" ]] || fail "disk image not found: $dmg"
  [[ -f "$sums" ]] || fail "checksum file not found: $sums"
  local actual expected
  actual="$(sha256_file "$dmg")"
  expected="$(expected_hash_from_sums "$sums" "$dmg")"
  if [[ "$actual" != "$expected" ]]; then
    fail "SHA-256 mismatch for $(basename "$dmg"): got $actual, expected $expected"
  fi
  echo "SHA-256 matches $sums ($actual)"
}

cleanup() {
  if [[ -n "${MOUNT_POINT}" ]]; then
    if command -v hdiutil >/dev/null 2>&1; then
      hdiutil detach "$MOUNT_POINT" -quiet >/dev/null 2>&1 || \
        hdiutil detach "$MOUNT_POINT" -force -quiet >/dev/null 2>&1 || true
    fi
    rmdir "$MOUNT_POINT" 2>/dev/null || fail "Check disk image mount at $MOUNT_POINT"
    MOUNT_POINT=""
  fi
  if [[ -n "${WORKDIR}" ]]; then
    rm -rf "$WORKDIR"
    WORKDIR=""
  fi
}

plist_value() {
  local plist="$1"
  local key="$2"
  /usr/libexec/PlistBuddy -c "Print :${key}" "$plist"
}

report_tool() {
  local label="$1"
  shift
  local output status
  set +e
  output="$("$@" 2>&1)"
  status=$?
  set -e
  if [[ "$status" -eq 0 ]]; then
    echo "${label}: PASS"
  else
    echo "${label}: FAIL (exit ${status})"
  fi
  if [[ -n "$output" ]]; then
    printf '%s\n' "$output"
  fi
  return "$status"
}

has_arm64() {
  # Older Xcode lipo treats every argument after -verify_arch as an architecture.
  local architectures
  architectures="$(lipo -archs "$1")" || return 1
  [[ " $architectures " == *" arm64 "* ]]
}

verify_publisher() {
  local target="$1" requirement
  requirement="anchor apple generic and certificate leaf[field.1.2.840.113635.100.6.1.13] exists and certificate leaf[subject.OU] = \"$RELEASE_TEAM\""
  codesign --verify --strict -R="$requirement" "$target" || fail "Expected Developer ID Application from $RELEASE_TEAM on $target"
}

verify_macos_dmg() {
  local dmg="$1"
  [[ "$(uname -s)" == "Darwin" ]] || fail "macOS disk image checks need Darwin"
  command -v hdiutil >/dev/null 2>&1 || fail "hdiutil is required on macOS"
  [[ -f "$dmg" ]] || fail "disk image not found: $dmg"
  if [[ -n "$RELEASE_TEAM" ]]; then
    verify_publisher "$dmg"
    xcrun stapler validate "$dmg" || fail "Invalid disk image ticket"
    spctl --assess --type open --context context:primary-signature --verbose=4 "$dmg" || fail "Gatekeeper rejected disk image"
  fi

  MOUNT_POINT="$(mktemp -d "${TMPDIR:-/tmp}/aos-photo-dmg.XXXXXX")"
  trap cleanup EXIT
  hdiutil attach -readonly -nobrowse -mountpoint "$MOUNT_POINT" "$dmg" >/dev/null

  [[ -s "$MOUNT_POINT/.background.pdf" && -s "$MOUNT_POINT/.DS_Store" &&
     -s "$MOUNT_POINT/.VolumeIcon.icns" ]] || fail "Missing Finder installer layout or artwork"
  [[ -L "$MOUNT_POINT/Applications" && "$(readlink "$MOUNT_POINT/Applications")" == /Applications ]] ||
    fail "Invalid Applications shortcut"
  local app="$MOUNT_POINT/$APP_NAME"
  [[ -s "$app/Contents/Resources/ui/index.html" ]] || fail "Missing packaged interface"
  [[ -d "$app" ]] || fail "$APP_NAME is missing from the disk image"

  local plist="$app/Contents/Info.plist"
  [[ -f "$plist" ]] || fail "Info.plist is missing from $APP_NAME"

  [[ -n "$(plist_value "$plist" NSPhotoLibraryAddUsageDescription)" ]] || fail "Photos add-only purpose missing"
  if plist_value "$plist" NSPhotoLibraryUsageDescription >/dev/null 2>&1; then
    fail "Unexpected Photos read access purpose"
  fi
  [[ "$(plist_value "$plist" LSMinimumSystemVersion)" == "14.0" ]] || fail "Expected macOS 14.0 as minimum"
  local version bundle_id
  version="$(plist_value "$plist" CFBundleShortVersionString)"
  bundle_id="$(plist_value "$plist" CFBundleIdentifier)"
  [[ "$version" == "$EXPECTED_VERSION" ]] || fail "CFBundleShortVersionString is ${version}, expected ${EXPECTED_VERSION}"
  [[ "$bundle_id" == "$EXPECTED_BUNDLE_ID" ]] || fail "CFBundleIdentifier is ${bundle_id}, expected ${EXPECTED_BUNDLE_ID}"
  echo "bundle: $APP_NAME $version ($bundle_id)"

  local engine dino yunet host
  engine="$app/$ENGINE_REL"
  [[ -f "$engine" ]] || fail "frozen engine sidecar is not a file: $engine"
  [[ -x "$engine" ]] || fail "frozen engine sidecar is not executable: $engine"
  host="$app/Contents/MacOS/$(plist_value "$plist" CFBundleExecutable)"
  [[ -f "$host" && -x "$host" ]] || fail "Mac executable missing"
  for binary in "$host" "$engine"; do
    has_arm64 "$binary" || fail "Missing arm64 architecture: $binary"
  done
  echo "arm64 host and engine verified"
  bash "$(dirname "$SCRIPT_PATH")/verify-mac-runtime.sh" "$app"

  dino="$app/$DINO_REL"
  yunet="$app/$YUNET_REL"
  [[ -f "$dino" ]] || fail "DINOv2 model is not a file: $dino"
  [[ -f "$yunet" ]] || fail "YuNet model is not a file: $yunet"
  [[ -s "$dino" && -s "$yunet" ]] || fail "Missing model content"
  [[ -s "$app/Contents/Resources/ui/index.html" ]] || fail "Missing desktop UI"
  [[ -x "$app/Contents/Resources/exiftool/exiftool" ]] || fail "Missing ExifTool"
  echo "models, UI and ExifTool present"

  report_tool "codesign --verify --deep --strict" codesign --verify --deep --strict --verbose=2 "$app" || fail "Bundle signature verification failed"
  if [[ -n "$RELEASE_TEAM" ]]; then
    verify_publisher "$app"
    verify_publisher "$engine"
    xcrun stapler validate "$app" || fail "Invalid application ticket"
    spctl --assess --type execute --verbose=4 "$app" || fail "Gatekeeper rejected application"
  else
    report_tool "spctl --assess" spctl --assess --type execute --verbose=4 "$app" || echo "Gatekeeper assessment is advisory for local ad hoc builds."
  fi

  if [[ -n "$EXERCISE" ]]; then
    local scripts python
    scripts="$(dirname "$SCRIPT_PATH")"
    python="$scripts/../src-tauri/.packaging-venv/bin/python"
    [[ -x "$python" ]] || fail "Build the packaging environment first"
    "$python" "$scripts/verify-mac-iptc.py" "$app/Contents/Resources" --adobe "$EXERCISE"
    "$python" "$scripts/verify-mac-delivery.py" "$app"
    "$python" "$scripts/verify-mac-rebuild.py" "$app"
    "$python" "$scripts/verify-export-restart.py" "$app/Contents/Resources"
    "$python" "$scripts/verify-mcp-restart.py" --resources "$app/Contents/Resources"
    "$python" "$scripts/verify-mcp-restart.py" --resources "$app/Contents/Resources" --slider
    verify_checksum "$dmg" "$CHECKSUMS_PATH"
  fi
  echo "macOS disk image checks finished"
}

run_self_test() {
  bash -n "$SCRIPT_PATH"
  bash -n "$(dirname "$SCRIPT_PATH")/verify-mac-runtime.sh"
  WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/aos-photo-verify.XXXXXX")"
  trap cleanup EXIT
  local payload="$WORKDIR/$DMG_NAME"
  local sums="$WORKDIR/SHA256SUMS.txt"
  printf 'aos-photo-release-self-test\n' > "$payload"
  local digest
  digest="$(sha256_file "$payload")"
  printf '%s  %s\n' "$digest" "$DMG_NAME" > "$sums"
  verify_checksum "$payload" "$sums"

  printf '%s  %s\n' "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff" "$DMG_NAME" > "$sums"
  if (verify_checksum "$payload" "$sums") >/dev/null 2>&1; then
    fail "self-test expected a SHA-256 mismatch to fail"
  fi
  printf '%s  other.dmg\n' "$digest" > "$sums"
  if (verify_checksum "$payload" "$sums") >/dev/null 2>&1; then
    fail "self-test accepted another filename"
  fi
  printf '%s  %s\n' "$digest" "$DMG_NAME" "$digest" "$DMG_NAME" > "$sums"
  if (verify_checksum "$payload" "$sums") >/dev/null 2>&1; then
    fail "self-test accepted duplicate entries"
  fi
  if report_tool "signature status test" false >/dev/null; then
    fail "self-test swallowed a failed verification"
  fi
  # A request for production verification must never fall back to a syntax test.
  local out
  if out="$(bash "$SCRIPT_PATH" --require-notarized BAD "$payload" 2>&1)" || [[ "$out" != *"ten-character Apple team ID"* ]]; then
    fail "invalid publisher was not rejected"
  fi
  if out="$(bash "$SCRIPT_PATH" --require-notarized AAAAAAAAAA "$payload" 2>&1)" || [[ "$out" != *"requires a Mac and --checksums"* ]]; then
    fail "production verification did not require a checksum file"
  fi
  if [[ "$(uname -s)" == "Darwin" ]]; then
    local arch runtime sample lib name
    runtime="$(dirname "$SCRIPT_PATH")/verify-mac-runtime.sh"
    sample="$WORKDIR/Sample Mac.app"
    lib="$sample/Contents/Resources/engine/_internal"
    mkdir -p "$lib"
    printf 'sample license' > "$lib/OpenMP-LICENSE.txt"
    for name in libAOSFaces.dylib libomp.dylib; do
      printf 'int aos_faces(void){return 0;}' | clang -arch arm64 -mmacosx-version-min=14.0 -x c -dynamiclib \
        -install_name "@rpath/$name" -o "$lib/$name" -
    done
    bash "$runtime" "$sample" || fail "rejected a complete native runtime"
    mv "$lib/libomp.dylib" "$WORKDIR/supported.dylib"
    printf 'int omp_test(void){return 0;}' | clang -arch arm64 -mmacosx-version-min=15.0 -x c -dynamiclib \
      -install_name @rpath/libomp.dylib -o "$lib/libomp.dylib" -
    if bash "$runtime" "$sample" >/dev/null 2>&1; then fail "accepted newer deployment target"; fi
    mv -f "$WORKDIR/supported.dylib" "$lib/libomp.dylib"
    rm "$lib/libAOSFaces.dylib"
    if bash "$runtime" "$sample" >/dev/null 2>&1; then fail "accepted missing Vision"; fi
    printf 'int other(void){return 0;}' | clang -arch arm64 -mmacosx-version-min=14.0 -x c -dynamiclib \
      -install_name @rpath/libAOSFaces.dylib -o "$lib/libAOSFaces.dylib" -
    if bash "$runtime" "$sample" >/dev/null 2>&1; then fail "accepted missing face entry point"; fi
    for arch in x86_64 arm64; do
      printf 'int test(void){return 0;}' | clang -arch "$arch" -x c -c -o "$WORKDIR/$arch sample.o" -
    done
    has_arm64 "$WORKDIR/arm64 sample.o" || fail "arm64 not detected"
    if has_arm64 "$WORKDIR/x86_64 sample.o"; then
      fail "accepted an Intel-only binary"
    fi
    lipo -create "$WORKDIR/arm64 sample.o" "$WORKDIR/x86_64 sample.o" -output "$WORKDIR/both.o"
    has_arm64 "$WORKDIR/both.o" || fail "arm64 missing in universal sample"
  fi
  echo "self-test passed"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --exercise)
      [[ $# -ge 2 && -n "$2" && -x "$2" && -f "$2" ]] || fail "--exercise needs an executable SDK client"
      EXERCISE="$2"
      shift 2
      ;;
    --require-notarized)
      [[ $# -ge 2 && "$2" =~ ^[A-Z0-9]{10}$ && -z "$RELEASE_TEAM" ]] || fail "Specify one ten-character Apple team ID"
      RELEASE_TEAM="$2"
      shift 2
      ;;
    --self-test)
      SELF_TEST=1
      shift
      ;;
    --checksums)
      [[ $# -ge 2 ]] || fail "--checksums needs a SHA256SUMS.txt path"
      CHECKSUMS_PATH="$2"
      shift 2
      ;;
    --)
      shift
      break
      ;;
    -*)
      fail "unknown argument: $1"
      ;;
    *)
      if [[ -n "$DMG_PATH" ]]; then
        fail "unexpected extra argument: $1"
      fi
      DMG_PATH="$1"
      shift
      ;;
  esac
done

if [[ -n "$RELEASE_TEAM" ]]; then
  [[ "$(uname -s)" == Darwin && "$SELF_TEST" -eq 0 && -n "$CHECKSUMS_PATH" ]] || fail "--require-notarized requires a Mac and --checksums"
fi

if [[ -n "$EXERCISE" ]]; then
  [[ "$(uname -s)" == Darwin && "$SELF_TEST" -eq 0 && -n "$CHECKSUMS_PATH" ]] || fail "--exercise requires a Mac and --checksums"
fi

if [[ "$SELF_TEST" -eq 1 || "$(uname -s)" != "Darwin" ]]; then
  run_self_test
  exit 0
fi

[[ -n "$DMG_PATH" ]] || {
  usage >&2
  exit 1
}

if [[ -n "$CHECKSUMS_PATH" ]]; then
  verify_checksum "$DMG_PATH" "$CHECKSUMS_PATH"
fi

verify_macos_dmg "$DMG_PATH"
