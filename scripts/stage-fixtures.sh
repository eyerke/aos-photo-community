#!/usr/bin/env bash
# Copy the public CC0 sample shoot into DEST/sample-shoot.
# Refuses symlinks, subdirectories, and any extension other than ARW or md.
# Private raws are not in this folder and must not be added to the bundle.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# -lt 1 || $# -gt 2 ]]; then
  echo "usage: scripts/stage-fixtures.sh DEST [SRC]" >&2
  exit 2
fi
DEST=$1
SRC=${2:-"$ROOT/tests/fixtures/raws/sample-shoot"}

if [[ ! -d "$SRC" ]]; then
  echo "sample shoot not found: $SRC" >&2
  exit 1
fi
if find "$SRC" -mindepth 1 -type d | grep -q .; then
  echo "sample shoot must be a flat directory: $SRC" >&2
  exit 1
fi

shopt -s nullglob
files=("$SRC"/*)
if [[ ${#files[@]} -eq 0 ]]; then
  echo "sample shoot is empty: $SRC" >&2
  exit 1
fi

for file in "${files[@]}"; do
  base="$(basename "$file")"
  if [[ -L "$file" ]]; then
    echo "refusing symlink in sample shoot: $base" >&2
    exit 1
  fi
  case "$base" in
    *.ARW|*.arw|*.md|*.MD) ;;
    *)
      echo "unexpected file in sample shoot: $base" >&2
      exit 1
      ;;
  esac
done

rm -rf "$DEST/sample-shoot"
mkdir -p "$DEST/sample-shoot"
for file in "${files[@]}"; do
  cp "$file" "$DEST/sample-shoot/"
done
count="$(find "$DEST/sample-shoot" -type f | wc -l | tr -d ' ')"
echo "Staged $count fixture files into $DEST/sample-shoot"
