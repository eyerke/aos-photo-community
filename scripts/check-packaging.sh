#!/usr/bin/env bash
# Linux-side checks for the macOS packaging. Does not produce a .app or .dmg.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

if ! pkg-config --exists webkit2gtk-4.1; then
  echo "webkit2gtk-4.1 is required for cargo test of the Tauri shell." >&2
  echo "Install libwebkit2gtk-4.1-dev and the GTK/soup packages from docs/BUILD-macOS.md." >&2
  exit 1
fi
if ! command -v exiftool >/dev/null 2>&1; then
  echo "exiftool is required for the cull/edit timing run." >&2
  exit 1
fi
if ! command -v python3.12 >/dev/null 2>&1; then
  echo "python3.12 is required." >&2
  exit 1
fi

python3 scripts/lint-macos-packaging.py
for script in scripts/*.sh; do
  bash -n "$script"
done

echo "signing decision"
(
  unset APPLE_SIGNING_IDENTITY APPLE_ID APPLE_TEAM_ID APPLE_PASSWORD
  # shellcheck disable=SC1091
  source "$ROOT/scripts/build-macos.sh"
  resolve_signing
  [[ "$AOS_NOTARIZE" == "0" ]]
  [[ "$APPLE_SIGNING_IDENTITY" == "-" ]]
)
(
  export APPLE_ID="dev@example.com"
  export APPLE_TEAM_ID="TEAMID1234"
  unset APPLE_PASSWORD APPLE_SIGNING_IDENTITY
  # shellcheck disable=SC1091
  source "$ROOT/scripts/build-macos.sh"
  if resolve_signing; then
    echo "partial notarization env should fail" >&2
    exit 1
  fi
)
(
  export APPLE_SIGNING_IDENTITY="Developer ID Application: Example (TEAMID1234)"
  export APPLE_ID="dev@example.com"
  export APPLE_TEAM_ID="TEAMID1234"
  export APPLE_PASSWORD="app-specific-password"
  # shellcheck disable=SC1091
  source "$ROOT/scripts/build-macos.sh"
  resolve_signing
  [[ "$AOS_NOTARIZE" == "1" ]]
)

echo "fixture staging"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
bash scripts/stage-fixtures.sh "$tmp/ok"
test -f "$tmp/ok/sample-shoot/a7iii-dsc0009.ARW"
mkdir -p "$tmp/bad"
echo x > "$tmp/bad/note.txt"
echo x > "$tmp/bad/frame.ARW"
if bash scripts/stage-fixtures.sh "$tmp/out" "$tmp/bad"; then
  echo "unexpected fixture extension was accepted" >&2
  exit 1
fi
mkdir -p "$tmp/linksrc"
echo x > "$tmp/linksrc/frame.ARW"
ln -s /etc/passwd "$tmp/linksrc/other.ARW"
if bash scripts/stage-fixtures.sh "$tmp/out" "$tmp/linksrc"; then
  echo "fixture symlink was accepted" >&2
  exit 1
fi

echo "exiftool bundle"
bash scripts/bundle-exiftool.sh "$ROOT/src-tauri/resources/exiftool"

echo "cargo test"
if [[ ! -f "$ROOT/src-tauri/Cargo.lock" ]]; then
  cargo generate-lockfile --manifest-path "$ROOT/src-tauri/Cargo.toml"
fi
cargo test --manifest-path "$ROOT/src-tauri/Cargo.toml" --locked

echo "freeze"
bash scripts/freeze-engine.sh
binary="$ROOT/src-tauri/resources/engine/aos-engine"
test -x "$binary"

echo "smoke"
python3 scripts/smoke-engine.py --binary "$binary" --repo "$ROOT"

echo "timings"
python3 scripts/measure-engine.py --binary "$binary" --repo "$ROOT" --out /tmp/aos-photo-perf.json

echo "packaging check passed"
echo "perf report: /tmp/aos-photo-perf.json"
