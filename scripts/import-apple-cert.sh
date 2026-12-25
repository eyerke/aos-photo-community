#!/usr/bin/env bash
# Import a Developer ID Application certificate into a temporary keychain.
# Used by GitHub Actions when APPLE_CERTIFICATE is set. Does nothing when the
# certificate secret is empty, so an unsigned open-source build can continue.
set -euo pipefail

if [[ -z "${APPLE_CERTIFICATE:-}" ]]; then
  echo "APPLE_CERTIFICATE is unset. Skipping certificate import."
  exit 0
fi

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Certificate import runs on macOS only." >&2
  exit 1
fi

if [[ -z "${APPLE_CERTIFICATE_PASSWORD:-}" ]]; then
  echo "APPLE_CERTIFICATE_PASSWORD is required when APPLE_CERTIFICATE is set." >&2
  exit 1
fi

KEYCHAIN="${RUNNER_TEMP:-/tmp}/aos-photo-signing.keychain-db"
KEYCHAIN_PASSWORD="${KEYCHAIN_PASSWORD:-$(openssl rand -hex 16)}"
CERT_PATH="${RUNNER_TEMP:-/tmp}/aos-photo-cert.p12"

echo "$APPLE_CERTIFICATE" | base64 --decode > "$CERT_PATH"
security create-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
security set-keychain-settings -lut 21600 "$KEYCHAIN"
security unlock-keychain -p "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
security import "$CERT_PATH" -P "$APPLE_CERTIFICATE_PASSWORD" -A -t cert -f pkcs12 -k "$KEYCHAIN"
security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$KEYCHAIN_PASSWORD" "$KEYCHAIN"
security list-keychain -d user -s "$KEYCHAIN" login.keychain
rm -f "$CERT_PATH"
echo "Imported the Developer ID certificate into a temporary keychain."
