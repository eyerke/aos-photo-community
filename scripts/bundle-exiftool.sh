#!/usr/bin/env bash
# Download ExifTool 13.59 and stage a PATH entry the sidecar can exec.
# The engine calls `exiftool` with no path. The wrapper passes an absolute
# script path so the Perl library is found when the GUI app's cwd is the
# data directory. macOS provides /usr/bin/perl.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# -ne 1 ]]; then
  echo "usage: scripts/bundle-exiftool.sh DEST_DIR" >&2
  exit 2
fi
DEST=$1
VERSION=13.59
SHA256=87d3317882fdae9cb4dcfe57a96a378d0132ffc02c731315bf128b19ddcf7aac
URL="https://github.com/exiftool/exiftool/archive/refs/tags/${VERSION}.tar.gz"
CACHE="$ROOT/src-tauri/.cache/Image-ExifTool-${VERSION}.tar.gz"

mkdir -p "$(dirname "$CACHE")"
if [[ ! -f "$CACHE" ]] || ! printf '%s  %s\n' "$SHA256" "$CACHE" | sha256sum -c - >/dev/null 2>&1; then
  echo "Downloading ExifTool ${VERSION}"
  curl -fL --retry 3 -o "$CACHE.partial" "$URL"
  mv "$CACHE.partial" "$CACHE"
fi
printf '%s  %s\n' "$SHA256" "$CACHE" | sha256sum -c -

WORK="$(mktemp -d)"
cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT
tar -xzf "$CACHE" -C "$WORK"
TOP="$(find "$WORK" -mindepth 1 -maxdepth 1 -type d | head -1)"
if [[ ! -f "$TOP/exiftool" || ! -d "$TOP/lib" ]]; then
  echo "ExifTool archive is missing exiftool or lib/." >&2
  exit 1
fi

rm -rf "$DEST"
mkdir -p "$DEST"
cp "$TOP/exiftool" "$DEST/exiftool.pl"
cp -R "$TOP/lib" "$DEST/lib"
cat > "$DEST/exiftool" <<'EOF'
#!/bin/sh
ROOT=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
if [ -x /usr/bin/perl ]; then
  PERL=/usr/bin/perl
else
  PERL=$(command -v perl) || {
    echo "exiftool needs perl" >&2
    exit 127
  }
fi
export PERL5LIB="$ROOT/lib${PERL5LIB:+:$PERL5LIB}"
exec "$PERL" "$ROOT/exiftool.pl" "$@"
EOF
chmod +x "$DEST/exiftool" "$DEST/exiftool.pl"

# Prove the wrapper does not depend on the current directory.
VERSION_OUT="$(cd /tmp && "$DEST/exiftool" -ver)"
if [[ "$VERSION_OUT" != "$VERSION" ]]; then
  echo "Bundled exiftool reported '$VERSION_OUT', expected $VERSION" >&2
  exit 1
fi
echo "Bundled ExifTool $VERSION_OUT at $DEST/exiftool"
