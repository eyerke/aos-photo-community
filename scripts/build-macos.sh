#!/usr/bin/env bash
# Build the Apple Silicon .app and .dmg.
#
# Signing and notarization run only when the Apple environment variables are
# set. With none of them set, the .dmg is ad-hoc signed (Gatekeeper still
# treats a downloaded copy as unsigned). See docs/BUILD-macOS.md.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BUNDLE_ID="app.aos.photo"

resolve_signing() {
  local identity="${APPLE_SIGNING_IDENTITY:-}"
  local apple_id="${APPLE_ID:-}"
  local team="${APPLE_TEAM_ID:-}"
  local password="${APPLE_PASSWORD:-}"
  local any_notary=0
  if [[ -n "$apple_id" || -n "$team" || -n "$password" ]]; then
    any_notary=1
  fi
  if [[ "$any_notary" -eq 1 ]]; then
    if [[ -z "$apple_id" || -z "$team" || -z "$password" ]]; then
      echo "Notarization needs APPLE_ID, APPLE_TEAM_ID, and APPLE_PASSWORD set together." >&2
      return 1
    fi
    if [[ -z "$identity" || "$identity" == "-" ]]; then
      echo "Notarization needs APPLE_SIGNING_IDENTITY set to a Developer ID Application certificate." >&2
      return 1
    fi
    AOS_NOTARIZE=1
    export APPLE_ID="$apple_id"
    export APPLE_TEAM_ID="$team"
    export APPLE_PASSWORD="$password"
    export APPLE_SIGNING_IDENTITY="$identity"
    echo "Signing: Developer ID from APPLE_SIGNING_IDENTITY. Notarization: on."
  else
    AOS_NOTARIZE=0
    unset APPLE_ID APPLE_TEAM_ID APPLE_PASSWORD
    if [[ -z "$identity" ]]; then
      export APPLE_SIGNING_IDENTITY="-"
      echo "Signing: ad-hoc. APPLE_SIGNING_IDENTITY is unset. Notarization: off."
    else
      export APPLE_SIGNING_IDENTITY="$identity"
      echo "Signing: APPLE_SIGNING_IDENTITY is set. Notarization: off."
    fi
  fi
  export AOS_NOTARIZE
}

sign_macho_tree() {
  local root="$1"
  local identity="$2"
  local file
  while IFS= read -r -d '' file; do
    if file "$file" | grep -q 'Mach-O'; then
      if [[ "$identity" == "-" ]]; then
        codesign --force --sign - "$file"
      else
        codesign --force --options runtime --timestamp --sign "$identity" "$file"
      fi
    fi
  done < <(find "$root" -type f -print0)
}

main() {
  if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
    echo "scripts/build-macos.sh produces the .app and .dmg on an Apple Silicon Mac." >&2
    echo "This machine is $(uname -s) $(uname -m)." >&2
    echo "On Linux, run: bash scripts/check-packaging.sh" >&2
    exit 2
  fi

  resolve_signing

  local missing=0
  for tool in xcode-select rustup cargo node npm python3.12 curl; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      echo "Missing tool: $tool" >&2
      missing=1
    fi
  done
  if [[ "$missing" -ne 0 ]]; then
    echo "Install the prerequisites in docs/BUILD-macOS.md and run this again." >&2
    exit 1
  fi
  xcode-select -p >/dev/null
  local node_major
  node_major="$(node -p 'process.versions.node.split(".")[0]')"
  if [[ "$node_major" -lt 22 ]]; then
    echo "Node 22 or newer is required (found $(node -v))." >&2
    exit 1
  fi

  if command -v brew >/dev/null 2>&1; then
    brew list libomp >/dev/null 2>&1 || brew install libomp
  else
    echo "Homebrew was not found. If the frozen engine fails to load libomp, install Homebrew and libomp, then rebuild." >&2
  fi

  rustup target add aarch64-apple-darwin

  python3 "$ROOT/scripts/lint-macos-packaging.py"

  cd "$ROOT"
  npm ci
  npm ci --prefix ui

  bash "$ROOT/scripts/freeze-engine.sh"
  sign_macho_tree "$ROOT/src-tauri/resources/engine" "$APPLE_SIGNING_IDENTITY"
  bash "$ROOT/scripts/bundle-exiftool.sh" "$ROOT/src-tauri/resources/exiftool"
  bash "$ROOT/scripts/stage-fixtures.sh" "$ROOT/src-tauri/resources/fixtures"

  local tool_dir="$ROOT/src-tauri/.tooling"
  mkdir -p "$tool_dir"
  if [[ ! -f "$tool_dir/package.json" ]]; then
    printf '%s\n' '{"private":true}' > "$tool_dir/package.json"
  fi
  npm install --prefix "$tool_dir" @tauri-apps/cli@2
  local tauri="$tool_dir/node_modules/.bin/tauri"
  bash "$ROOT/scripts/build-mac-icon.sh" "$tauri"

  cd "$ROOT/src-tauri"
  "$tauri" build --target aarch64-apple-darwin --bundles app --config "$ROOT/src-tauri/tauri.resources.json"

  local app dmg
  local target_dir="${CARGO_TARGET_DIR:-$ROOT/src-tauri/target}"
  local bundle="$target_dir/aarch64-apple-darwin/release/bundle"
  app="$bundle/macos/Studio—Y Photo.app"
  dmg="$bundle/dmg/Studio-Y-Photo-macOS-arm64.dmg"
  local plist_id
  plist_id="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist")"
  if [[ "$plist_id" != "$BUNDLE_ID" ]]; then
    echo "CFBundleIdentifier is ${plist_id}, expected ${BUNDLE_ID}." >&2
    exit 1
  fi
  # Launch Services reads the bundle resource, independent of the web view.
  local app_icon
  app_icon="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIconFile' "$app/Contents/Info.plist")"
  if [[ "${app_icon%.icns}" != "icon" ]] || ! cmp -s "$ROOT/src-tauri/icons/icon.icns" "$app/Contents/Resources/icon.icns"; then
    echo "Bundled Dock icon is missing or stale." >&2
    exit 1
  fi
  bash "$ROOT/scripts/build-installer.sh" "$app" "$dmg"
  if [[ "$APPLE_SIGNING_IDENTITY" == "-" ]]; then
    codesign --sign - "$dmg"
  else
    codesign --timestamp --identifier "$BUNDLE_ID.dmg" --sign "$APPLE_SIGNING_IDENTITY" "$dmg"
  fi
  codesign --verify --strict "$dmg"
  if [[ "$AOS_NOTARIZE" == 1 ]]; then
    xcrun notarytool submit "$dmg" --apple-id "$APPLE_ID" --team-id "$APPLE_TEAM_ID" \
      --password "$APPLE_PASSWORD" --wait --timeout 25m
    xcrun stapler staple "$dmg"
    xcrun stapler validate "$dmg"
  fi
  echo "APP $app"
  echo "DMG $dmg"
  if [[ "${AOS_NOTARIZE}" != "1" ]]; then
    cat <<EOF

This .dmg is not notarized. Gatekeeper will block a copy that came from
another Mac or from GitHub until you open it by hand:

  1. Open the .dmg and drag Studio—Y Photo to Applications.
  2. Eject the disk image.
  3. In Finder, open Applications, then Control-click Studio—Y Photo and choose Open.
  4. Click Open in the dialog.
  5. If macOS still blocks it, go to System Settings, Privacy & Security, and click Open Anyway.

For a quarantined download, this clears the flag and then you Open again:

  xattr -dr com.apple.quarantine "/Applications/Studio—Y Photo.app"
EOF
  fi
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  main "$@"
fi
