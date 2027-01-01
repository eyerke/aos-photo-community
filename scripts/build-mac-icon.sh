#!/usr/bin/env bash
# The native bundle and the smaller fallback PNGs must use the same drawing.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
icons="$ROOT/src-tauri/icons"
tauri="${1:-$ROOT/src-tauri/.tooling/node_modules/.bin/tauri}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
"$tauri" icon "$icons/studio-y.svg" --output "$work"
iconutil --convert iconset "$work/icon.icns" --output "$work/Studio.iconset"
for size in 16 32 128 256 512; do
  for scale in 1 2; do
    file="icon_${size}x${size}"
    if [ "$scale" = 2 ]; then file="${file}@2x"; fi
    expected=$((size * scale))
    dims="$(sips -g pixelWidth -g pixelHeight "$work/Studio.iconset/$file.png" | awk '/pixelWidth:|pixelHeight:/{print $NF}')"
    if [[ "$dims" != "$(printf '%d\n%d' "$expected" "$expected")" ]]; then
      echo "Incorrect ICNS representation: $file" >&2
      exit 1
    fi
  done
done
cp "$work/Studio.iconset/icon_512x512@2x.png" "$icons/icon.png"
for name in 32x32.png 128x128.png 128x128@2x.png icon.icns; do
  cp "$work/$name" "$icons/$name"
done
