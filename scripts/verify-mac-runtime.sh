#!/usr/bin/env bash
# Check native dependencies before exercise or distribution. A working model
# fallback can otherwise hide missing Apple Vision landmarks in a signed build.
set -euo pipefail
internal="${1:?Pass the Mac app bundle}/Contents/Resources/engine/_internal"
fail_runtime() {
  echo "Mac runtime check failed. $*" >&2
  exit 1
}
for name in libAOSFaces.dylib libomp.dylib OpenMP-LICENSE.txt; do
  file="$internal/$name"
  [[ -f "$file" && -s "$file" && ! -L "$file" ]] || fail_runtime "Missing bundled $name"
done
for name in libAOSFaces.dylib libomp.dylib; do
  file="$internal/$name"
  architectures="$(lipo -archs "$file")" || fail_runtime "Unreadable $name"
  [[ " $architectures " == *" arm64 "* ]] || fail_runtime "$name needs arm64"
  otool -arch arm64 -D "$file" | grep -Fx "@rpath/$name" >/dev/null || fail_runtime "Non-relocatable $name"
  # Require a deployment target compatible with the oldest supported Mac.
  otool -arch arm64 -l "$file" | awk '
    $1 == "minos" {seen=1; split($2, v, "."); if (v[1]+0 > 14 || (v[1]+0 == 14 && (v[2]+0 || v[3]+0))) bad=1}
    END {exit !seen || bad}
  ' || fail_runtime "$name does not target macOS 14.0 or earlier"
done
nm -arch arm64 -gU "$internal/libAOSFaces.dylib" | grep -E '[[:space:]]T[[:space:]]+_aos_faces$' >/dev/null ||
  fail_runtime "Vision entry point is missing"
echo "Apple Vision and OpenMP runtime checks passed"
