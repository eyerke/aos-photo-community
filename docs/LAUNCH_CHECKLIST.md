# AOS Photo v1.0.0 launch checklist

Copy-paste runbook for the public MIT release. Do these steps in order.

## 1. Privacy and license dry run

```bash
bash scripts/prepare-public-release.sh
```

This writes nothing. It checks MIT `LICENSE`, version `1.0.0`, required docs, no tracked secrets, no personal names outside the copyright line, and no private machine paths.

## 2. Export a single-commit public tree

```bash
bash scripts/prepare-public-release.sh --export /tmp/aos-photo-public
```

`/tmp/aos-photo-public` must not already exist. The export is a new git repository whose only commit is the tracked `HEAD` files. Older private history is not copied.

## 3. Push the public repo and tag `v1.0.0`

```bash
cd /tmp/aos-photo-public
git remote add origin https://github.com/eyerke/aos-photo-community.git
git push -u origin main
git tag v1.0.0
git push origin v1.0.0
```

The `v1.0.0` tag starts [`.github/workflows/release.yml`](../.github/workflows/release.yml). On a free public repository that workflow uses `macos-14` and publishes:

- `AOS-Photo-macOS-arm64.dmg`
- `SHA256SUMS.txt`

Confirm the assets on [GitHub Releases](https://github.com/eyerke/aos-photo-community/releases/tag/v1.0.0).

## 4. Enable GitHub Pages for `site/`

In the public repository: **Settings → Pages → Build and deployment → Source: GitHub Actions**.

The Pages workflow deploys `site/` on pushes to `main` and on `workflow_dispatch`.

## 5. Update the Homebrew cask and publish the tap

Download the release checksums and copy the `AOS-Photo-macOS-arm64.dmg` hash into [`packaging/homebrew/aos-photo.rb`](../packaging/homebrew/aos-photo.rb):

```bash
curl -fsSL -o /tmp/SHA256SUMS.txt \
  https://github.com/eyerke/aos-photo-community/releases/download/v1.0.0/SHA256SUMS.txt
grep AOS-Photo-macOS-arm64.dmg /tmp/SHA256SUMS.txt
```

Replace the 64-zero `sha256` placeholder in the cask with that hash. Then copy the cask into the tap repository and push:

```bash
# in the tap checkout
mkdir -p Casks
cp packaging/homebrew/aos-photo.rb Casks/aos-photo.rb
git add Casks/aos-photo.rb
git commit -m "Add AOS Photo 1.0.0"
git push
```

Install with `brew install --cask aos-photo` from that tap. The cask downloads:

`https://github.com/eyerke/aos-photo-community/releases/download/v#{version}/AOS-Photo-macOS-arm64.dmg`

## 6. Optional Apple Silicon verification

On an Apple Silicon Mac, after downloading the release assets:

```bash
bash scripts/verify-release-dmg.sh AOS-Photo-macOS-arm64.dmg --checksums SHA256SUMS.txt
```

The verifier requires exactly one matching filename in the supplied checksum file. It mounts the image read-only, checks the app version and bundle identifier, requires an arm64 host and engine, and checks for the desktop UI, ExifTool, DINOv2 and YuNet. A failed deep code signature check stops verification. Gatekeeper assessment is reported separately. An ad hoc signature can pass integrity checks while Gatekeeper rejects the app. Review the assessment before distributing a build.

On Linux, run the syntax and checksum self-test only.

```bash
bash scripts/verify-release-dmg.sh --self-test
```
