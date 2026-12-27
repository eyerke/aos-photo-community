#!/usr/bin/env bash
# Wrap the completed app without modifying its signed bundle. Does not drive Finder.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
app="${1:?Supply the path to Studio—Y Photo.app}"
out="${2:?Supply a destination .dmg}"
[[ -f "$app/Contents/Resources/ui/index.html" && -x "$app/Contents/Resources/engine/aos-engine" ]] ||
  { echo "Installer needs the complete app, including the UI and engine." >&2; exit 1; }
codesign --verify --deep --strict "$app"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
python3.12 -m venv "$tmp/venv"
python="$tmp/venv/bin/python"
"$python" -m pip install --disable-pip-version-check --only-binary=:all: --require-hashes \
  -r "$root/packaging/installer/requirements.txt"
"$python" "$root/packaging/installer/build.py" "$app" "$tmp/Studio-Y-Photo.dmg"
mkdir -p "$(dirname "$out")"
mv "$tmp/Studio-Y-Photo.dmg" "$out"
