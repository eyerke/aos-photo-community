# Studio—Y Photo v1.4.0 launch checklist

Copy-paste runbook for the public MIT release. Do these steps in order.

## 1. Privacy and license dry run

```bash
bash scripts/prepare-public-release.sh
```

This writes nothing. It checks MIT `LICENSE`, version `1.4.0`, required docs, no tracked secrets, no personal names outside the copyright line, and no private machine paths.

## 2. Keep community history separate

The [community repository](https://github.com/eyerke/aos-photo-community) is already public. Make release commits in its clean history. Run the dry run again on the exact commit, check the diff for private paths and media and confirm that both hosted workflows pass. Keep all original private Git history outside this repository.

## 3. Prepare the next tag

The [published v1.0.0 assets](https://github.com/eyerke/aos-photo-community/releases/tag/v1.0.0) are immutable for this workflow. That release predates the Photos integration. Its disk image passes the original checksum and signature checks and lacks the add-only Photos purpose now required for newer builds.

For an approved new version, update app and package versions, static packaging checks and the expected disk image version together. Tag the reviewed community commit with `v` plus its exact app version. Pushing the tag triggers [GitHub Release](../.github/workflows/release.yml). A manual run also requires an existing matching tag. Both workflows test the mounted image on `macos-15`. For signed releases, upload the stapled installer and final checksum to a draft for the reviewed commit. Publish only after verification. Confirm the release contains `Studio-Y-Photo-macOS-arm64-notarized.dmg` and `SHA256SUMS-notarized.txt`.

## 4. Publish the site separately

The Pages workflow uses manual dispatch. Check the download links under `site/` and confirm that GitHub’s latest release matches the site version before publishing. Verify the [live page](https://eyerke.github.io/aos-photo-community/) and follow its Download link after deployment.

## 5. Verify the Homebrew cask

The [cask](../packaging/homebrew/aos-photo.rb) tracks the published binary. It targets Apple Silicon and macOS 14 or later. After each approved release, download both assets into a fresh folder and verify them together.

```bash
gh release download v1.4.0 --repo eyerke/aos-photo-community --pattern 'Studio-Y-Photo-macOS-arm64-notarized.dmg' --pattern SHA256SUMS-notarized.txt
shasum -a 256 -c SHA256SUMS-notarized.txt
```

Use the new tag when updating. Compare the checksum with GitHub's asset digest. Set the cask version and hash from the verified release. Check `brew info --cask --json=v2` for the resolved URL, checksum, architecture and OS requirement in a test tap. Keep the catalog and original folders out of the cleanup list. The cask in this repository is a recipe for a tap. Publishing the tap is a separate operation.

## 6. Optional Apple Silicon verification

For the official installer, require both notarization tickets, Gatekeeper approval and the Agency OS LLC team ID on an Apple Silicon Mac.

```bash
bash scripts/verify-release-dmg.sh Studio-Y-Photo-macOS-arm64-notarized.dmg --checksums SHA256SUMS-notarized.txt --require-notarized 2S67DD4AW8
```

The verifier requires exactly one matching filename in the supplied checksum file. It mounts the image read-only, checks the app version and bundle identifier, requires an arm64 host and engine, and checks for the desktop UI, ExifTool, DINOv2 and YuNet. A failed deep code signature check stops verification. Without `--require-notarized`, Gatekeeper is advisory for local builds. Use the strict command above before distributing the signed installer.

For trusted local builds, [build the Adobe test client](BENCHMARKS.md#adobe-xmpcore-round-trip) first. The following command runs the bundled engine from the read-only image, using disposable libraries and public fixtures. It requires the Python environment created by the Mac packaging script.

```bash
bash scripts/verify-release-dmg.sh dist-release/Studio-Y-Photo-macOS-arm64.dmg --checksums dist-release/SHA256SUMS.txt --exercise "$work/xmp-check"
```

Metadata recovery, RAW delivery, backup rebuilding and export restart must pass. The verifier reads the disk image checksum again before unmounting. The regular static check never executes the bundled engine.

On Linux, run the syntax and checksum self-test only.

```bash
bash scripts/verify-release-dmg.sh --self-test
```

## 7. Test the upgrade before replacing an installation

Mount the previous release and stage the new app separately. Use the engine development environment to run the upgrade test with both app paths.

```bash
python scripts/verify-mac-upgrade.py "$previous_app" "$staged_app"
```

The test copies three public RAWs into a temporary workspace, applies decisions and a manual exposure edit in the previous app, then opens the same catalog twice with the staged app. It checks the edit settings and decisions, saves and removes a favorite and compares the original file hashes. Repeat with the installed app as the previous version if it differs from the public release. Preserve the old app and a consistent catalog backup before replacing either.

For Mac builds that support group repair, also test an active repair. Use the same public fixture as the browser test. The folder must contain a controlled blink in `base.jpg` and a nearby open-eye source in `donor.jpg`.

```bash
python scripts/verify-mac-upgrade.py "$previous_app" "$staged_app" --blink-pair "$AOS_PUBLIC_BLINK_FIXTURE"
```

The second catalog starts with a saved repair in the previous build. The first proof read in the new build must show an updated After image while Before stays unchanged. Reproduce the repaired print pixels, undo the repair and verify both previews and print pixels after restarting. When face positions are available the test also reports mean absolute RGB differences between the edited preview and the resized print for each repaired face. That number measures preview fidelity on the fixture only. A pixel difference requires review before signing off on compatibility.
