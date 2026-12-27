#!/usr/bin/env bash
# Copy the built Apple Silicon disk image to a stable release name and write
# SHA-256 checksums. Does not talk to GitHub.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/dist-release}"
DMG_NAME="Studio-Y-Photo-macOS-arm64.dmg"

mkdir -p "$OUT"

dmg="${CARGO_TARGET_DIR:-$ROOT/src-tauri/target}/aarch64-apple-darwin/release/bundle/dmg/$DMG_NAME"
if [[ -z "$dmg" || ! -f "$dmg" ]]; then
  echo "No .dmg found under src-tauri/target. Run scripts/build-macos.sh first." >&2
  exit 1
fi

cp "$dmg" "$OUT/$DMG_NAME"
(
  cd "$OUT"
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$DMG_NAME" > SHA256SUMS.txt
  else
    sha256sum "$DMG_NAME" > SHA256SUMS.txt
  fi
)

echo "ASSET $OUT/$DMG_NAME"
echo "SUMS  $OUT/SHA256SUMS.txt"
cat "$OUT/SHA256SUMS.txt"
