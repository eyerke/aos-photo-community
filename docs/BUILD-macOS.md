# Building Studio—Y Photo for Apple Silicon

The product is a Mac app on Apple Silicon. `scripts/build-macos.sh` produces `Studio—Y Photo.app` and a `.dmg`. The bundle identifier is `app.aos.photo`. Tauri writes that to `CFBundleIdentifier` in the generated Info.plist. Application Support stays `~/Library/Application Support/AOS Photo` (the product name). No keychain item is keyed on the bundle id. The app bundles the Vite UI and starts a frozen Python engine on `127.0.0.1`. The user does not install Python.

This file is the packaging procedure. `docs/MACOS.md` is the older dev note and still describes a shell that does not embed the engine.

## Finder installer

The build script packages the completed app using `scripts/build-installer.sh`. A temporary Python 3.12 environment installs pinned build dependencies. Swift draws the portfolio prints, wordmark and arrow into a PDF. Finder supplies the actual app icon, Applications shortcut and labels. Keep Finder metadata outside the signed app.

Open the final download in Finder. Verify that the arrow connects the two icons, that the instructions fit with the path and status bars visible, and that the shortcut points to `/Applications`. Eject the volume before testing another build. Only distribute the signed, stapled image after running the release checks.

## Release checks

Run the native tests in `src-tauri` with `cargo test --locked`. The macOS build checks the minimum OS recorded in the engine binaries. It includes a pinned LLVM OpenMP runtime and its license so the build machine’s Homebrew deployment target does not raise the app’s minimum OS.

Before sharing a candidate, verify its signature, launch it from a copy outside the checkout, and confirm that the running engine comes from `Contents/Resources/engine`. Check import, culling, batch edits, proof selection, JPEG, TIFF and XMP with an isolated library. Inspect the TIFF bit depth and the embedded color profiles. Quit and relaunch to check shutdown and library persistence.

An ad-hoc signature supports local testing. A public release still needs a Developer ID signature, notarization and a Gatekeeper check on another Mac.

With the engine dependencies installed, run the following against the built app or a mounted installer.

```sh
engine/.venv/bin/python scripts/verify-mac-delivery.py "/path/to/Studio—Y Photo.app" --frames 12
```

This checks the bundle signature and starts the bundled engine in a temporary library. It repeats the three packaged RAW fixtures, verifies edited previews and full-size JPEGs, and checks the RGB bit depth of a 16-bit TIFF. It does not establish notarization or image quality across different cameras.

### Delivery recovery

Launch the candidate with a disposable `AOS_DATA_DIR`. Set `AOS_PW_BASE` to the window URL printed in the shell log. From the repository root, run the delivery workflow against that server.

```sh
AOS_TEST_FINDER=1 ./node_modules/.bin/playwright test wave14 --output="$(mktemp -d)"
```

This opens Finder on the test delivery folder. Omit the flag for unattended runs. The test cancels a print and web export, reopens the dialog, resumes, and checks the file count, sizes and receipt at two window widths.

Recovery applies to the latest cancelled or partially successful delivery for a shoot when the same photos are selected. It reuses the preset settings and sequence order, reads the current edits for unfinished variants, and leaves finished files alone. Starting a fresh export supersedes that recovery option. Force quitting mid-export is outside this recovery path. The library volume must support hard links for collision-safe delivery.

## What to run on the Mac

On an Apple Silicon Mac, from a checkout of this branch:

```bash
xcode-select --install
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
# Node 22: https://nodejs.org/ or nvm. Confirm with: node -v
# Python 3.12, for the freeze step only. The installed app does not need it.
brew install libomp

git clone https://github.com/eyerke/aos-photo-community.git
cd aos-photo-community

bash scripts/build-macos.sh
```

The script prints `APP` and `DMG` paths. They are under `src-tauri/target/aarch64-apple-darwin/release/bundle/`.

Open the local disk image and drag Studio—Y Photo to Applications. See the signing section before distributing a build.

Quit the app and confirm the sidecar is gone:

```bash
pgrep -lf aos-engine || echo "engine stopped"
```

Optional timings on that Mac, using the frozen binary the script just wrote (this is not inside the `.app`; it is the same bits the `.app` bundles):

```bash
python3 scripts/measure-engine.py \
  --binary "src-tauri/resources/engine/aos-engine" \
  --out "$HOME/aos-photo-perf.json"
```

After a signed build, check the bundle (paths from the script output):

```bash
codesign --verify --deep --strict --verbose=2 "/path/to/Studio—Y Photo.app"
spctl --assess --type execute --verbose=4 "/path/to/Studio—Y Photo.app"
```

`bash scripts/check-packaging.sh` is the Linux check. On a Mac it also runs, but it does not build the `.dmg`. Use `scripts/build-macos.sh` for that.

## Prerequisites

- macOS 14 or newer on Apple Silicon (`uname -m` is `arm64`). The app's minimum system version is 14.0.
- Xcode command line tools (`xcode-select --install`).
- Rustup, stable, with the `aarch64-apple-darwin` target. The script adds the target.
- Node 22 (`node -v`).
- Python 3.12, including the venv module (`python3.12 -m venv`). Used only while freezing the engine.
- Network access to crates.io, npm, PyPI, and GitHub (ExifTool 13.59).
- Homebrew `libomp`, because the LightGBM wheel on macOS links it. The script runs `brew install libomp` when `brew` exists.

The packaged app does not need Python, Node, or the repo on the user's machine.

## One-command build

```bash
bash scripts/build-macos.sh
```

What it does, in order:

1. Refuses to run unless the machine is Darwin and `arm64`.
2. Resolves signing (next section).
3. Lints the Tauri config.
4. `npm ci` at the repo root and in `ui/`.
5. Freezes the engine with PyInstaller into `src-tauri/resources/engine/` (onedir, executable `aos-engine`). The spec copies `engine/models` to `_internal/models` (the shipped slider boosters, the 1.4.0 cull ranker, and `dinov2_vits14.onnx`) and the Sony base curves to `_internal/aos_engine/basecurves`. The Tauri overlay maps that whole `resources/engine/` directory into the app, so a fresh launch loads `lgbm-personal-catalog-1.227.0`. The freeze refuses to finish if those files or that version are missing.
6. Ad-hoc or Developer ID signs the Mach-O files inside that directory.
7. Downloads ExifTool 13.59 (sha256 `87d3317882fdae9cb4dcfe57a96a378d0132ffc02c731315bf128b19ddcf7aac`) into `src-tauri/resources/exiftool/`.
8. Copies `tests/fixtures/raws/sample-shoot/` into the bundle resources. That directory is the public CC0 shoot. The copy step rejects symlinks and any file that is not `.ARW` or `.md`.
9. Installs `@tauri-apps/cli` 2 under `src-tauri/.tooling/` and generates `icons/icon.icns` from `icons/icon.png`.
10. `tauri build --target aarch64-apple-darwin --bundles app,dmg --config src-tauri/tauri.resources.json`. The overlay is applied only at bundle time. It maps the frozen engine, ExifTool, the sample shoot, and `ui/dist` into the app resources, and it adds `icon.icns`. Those paths are not listed in `tauri.conf.json`. Tauri's build script refuses to compile when a configured path is missing, and `cargo test` on Linux does not have `ui/dist` or the generated icns. `frontendDist` is the small `src-tauri/frontend-stub/` page for that same reason. The window does not use the embedded stub. The release shell serves the copied Vite build from the app resources.

`src-tauri/resources/`, the freeze virtualenv, and `src-tauri/target/` are gitignored. Do not commit them. Do not point the freeze at private raws or catalogs.

## Local builds and Gatekeeper

With no signing credentials, the build script uses an ad hoc signature. Use this for local development. The unsigned GitHub Actions artifact is for testing. For installation on another Mac, choose the notarized download from [Releases](https://github.com/eyerke/aos-photo-community/releases/latest). If Gatekeeper rejects the notarized copy, stop and [check the download](TROUBLESHOOTING.md).

## Signing and notarization

Set all four variables. The password is an app-specific password from appleid.apple.com, not the Apple ID password. If any of `APPLE_ID`, `APPLE_TEAM_ID`, or `APPLE_PASSWORD` is set, the other two must be set too, and `APPLE_SIGNING_IDENTITY` must be a Developer ID Application certificate. The script exits if the set is partial.

```bash
export APPLE_SIGNING_IDENTITY="Developer ID Application: Your Name (TEAMID)"
export APPLE_ID="you@example.com"
export APPLE_TEAM_ID="TEAMID"
export APPLE_PASSWORD="app-specific-password"
bash scripts/build-macos.sh
```

These settings enable Tauri signing and notarization. Verify the finished disk image separately. `src-tauri/entitlements.plist` is the hardened-runtime set the PyInstaller sidecar needs (`allow-jit`, `allow-unsigned-executable-memory`, `disable-library-validation`). The app is not sandboxed.

Do not put these values in the repo. `.github/workflows/macos-desktop.yml` builds the unsigned artifact. `.github/workflows/release.yml` reads optional repository secrets (`APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_TEAM_ID`, `APPLE_PASSWORD`) and falls back to the same unsigned build when those secrets are empty.

### Check a direct download

For a release with offline verification, submit the signed app archive to Apple first. After acceptance, staple and validate the app, place it in a new disk image, then sign and submit the disk image. Staple and validate that image after acceptance. Generate the published SHA-256 **after** stapling. Keep the original assets intact if the version is already public.

Run the following check with the expected ten-character team ID from the publisher. The official Agency OS LLC team is `2S67DD4AW8`. Use the installer and matching checksum from the same release.

```bash
bash scripts/verify-release-dmg.sh Studio-Y-Photo-macOS-arm64-notarized.dmg \
  --checksums SHA256SUMS-notarized.txt --require-notarized 2S67DD4AW8
```

This mode requires macOS. It checks the Developer ID of the image, app and engine, validates both stapled tickets and requires Gatekeeper to accept the image and mounted app. Add `--exercise` with the [Adobe test client](LAUNCH_CHECKLIST.md#6-optional-apple-silicon-verification) to run the packaged workflows only after these checks pass.

### Forced desktop exit

Use a trusted local build with no user work open. This launches two instances in sequence using only the bundled public files, a temporary catalog and an unused port. Each instance is forcibly terminated after its work finishes. The second launch must reuse the port and recover the same photo and delivery identities.

```sh
engine/.venv/bin/python scripts/verify-mac-host.py "/path/to/Studio—Y Photo.app"
```

The desktop retains the write end of a pipe for every engine it starts. If the desktop dies, the engine sees end of input and requests normal shutdown. Standalone engines and engines that the desktop connects to separately do not watch that desktop's pipe.

## What the app does at launch

Release builds (`tauri build`):

1. Data directory is `~/Library/Application Support/AOS Photo`, unless `AOS_DATA_DIR` is set. That matches `engine/aos_engine/config.py`.
2. Token is `AOS_ENGINE_TOKEN` if set, otherwise `engine.token` in the data directory (mode `0600`, created on first launch with 32 random bytes). The shell does not log the token and removes `AOS_PRINT_TOKEN` from the sidecar environment.
3. Preferred port is `AOS_ENGINE_PORT` or `18921`.
   - Port free: spawn the sidecar and wait until `GET /health` is ok and `GET /status` accepts the token. Default wait is 60 seconds (`AOS_ENGINE_HEALTH_TIMEOUT_SECS`).
   - Port already serving this install's token: reuse that process. Quitting the app does not kill it.
   - Port taken by anything that fails the health or token check: do not spawn and do not attach. Launch stops and the shell log names the port. Free the port, or set `AOS_ENGINE_PORT`, and open the app again.
   - If the sidecar starts and then fails `GET /health` or the token check, launch stops and the spawned process group is signaled. The window does not open on a dead engine.
4. The sidecar is `Contents/Resources/engine/aos-engine` from the PyInstaller onedir build. A release build does not fall back to system Python. `AOS_ENGINE_BIN` overrides the path.
5. The engine binds `127.0.0.1` only. That host is hardcoded in `engine/aos_engine/__main__.py`. The shell only chooses the port.
6. A second localhost server serves `Contents/Resources/ui/` (the Vite build) and proxies `/engine/...` to the sidecar with `Authorization: Bearer <token>`. The page keeps calling `/engine`, the same path the Vite dev proxy uses, and never sees the token.
7. `AOS_FIXTURE_DIR` points at the bundled CC0 sample shoot when that folder is in the bundle, so **Use sample shoot** has a path.
8. `PATH` for the sidecar starts with the bundled ExifTool directory, then Homebrew and `/usr/bin`. `PERL5LIB` includes that directory's `lib/`.
9. On quit, if this launch spawned the sidecar, the shell signals the process group `TERM`, then `KILL` after two seconds. Stdout and stderr go to `logs/sidecar.log`. Shell decisions go to `logs/shell.log`. Neither file should contain the token.

Debug builds (`cargo tauri dev` from `src-tauri`, after `cargo install tauri-cli --version "^2"` or the npm CLI) use token `aos-dev-token` unless `AOS_ENGINE_TOKEN` is set, so it matches `ui/vite.config.ts`. They open `http://127.0.0.1:43123` and may launch `engine/.venv` or `src-tauri/.packaging-venv` when no frozen binary exists.

## Performance budgets

Budgets are the interactive limits for the packaged engine. Cull matches the harness budget of 8 seconds per 100 frames. Edit matches the harness export budget, because slider prediction on this engine also renders. Cold start is process start until `GET /health` returns `"ok": true` on a fresh data directory, before the brain is fit.

| Stage | Budget |
| --- | --- |
| Cold start to `GET /health` | 5.0 s |
| Cull, per frame, after `POST /train` | 0.080 s |
| Edit, per frame, including the approximate render | 2.0 s |

`POST /train` (fixture brain) and import are recorded by the same script and are not separate budgets. Per-frame cull on a 3-frame shoot includes fixed overhead, so a small shoot can miss 0.080 s/frame even when a 100-frame shoot would pass. The script still reports the 3-frame number.

Measure with:

```bash
python3 scripts/measure-engine.py --binary src-tauri/resources/engine/aos-engine
```

The Linux run from this workspace is below. Replace that section when you remeasure on an Apple Silicon Mac. Do not treat the Linux column as the product number.

### Linux x86_64 measurement

`bash scripts/check-packaging.sh` passed on Linux 6.12.120+ x86_64. The frozen binary was an ELF x86-64 executable, not a Mach-O. Smoke reached `GET /health` in 0.83 s, then checked loopback auth and shutdown. Apple Silicon is unverified.

| Measurement | Value | Budget |
| --- | --- | --- |
| Cold start, 3 fresh data dirs | 0.790 s, 0.822 s, 0.871 s | |
| Cold start median | 0.822 s | 5.0 s, within budget |
| `POST /train` | 0.264 s | recorded, not a budget |
| Import, 3 CC0 frames | 3.707 s (1.236 s/frame) | recorded, not a budget |
| Cull | 0.211 s (0.070 s/frame) | 0.080 s/frame, within budget |
| Edit, including the approximate render | 4.559 s (1.520 s/frame) | 2.0 s/frame, within budget |

PyInstaller warned that a few test submodules (`pytest`, `onnx_ir`) were not collected. The frozen engine still served `/health`, imported the sample shoot, culled, and edited.

## CI

`.github/workflows/macos-desktop.yml`:

- `macos-15` first runs `bash scripts/check-imageio.sh` with a five-minute timeout. The same runner then runs `bash scripts/build-macos.sh` with no Apple secrets and uploads the `.dmg` plus `SHA256SUMS.txt`.
- `ubuntu-24.04` runs `bash scripts/check-packaging.sh`.

`.github/workflows/release.yml` runs on a `v*` tag or `workflow_dispatch`. It repeats the Linux packaging check, builds the Apple Silicon `.dmg` on `macos-15`, writes SHA-256 checksums, and attaches `Studio-Y-Photo-macOS-arm64.dmg` to the GitHub Release. Signing and notarization run only when the Apple secrets above are set.

Before artifact upload or release publication, both workflows mount the actual image read-only. [The release checks](LAUNCH_CHECKLIST.md#6-optional-apple-silicon-verification) exercise Adobe and Apple metadata readers, Sony RAW delivery, APFS and exFAT recovery, and two interrupted exports. A checksum mismatch before or after the tests fails the job.

## Troubleshooting

- **Build script exits 2** on Linux. That is intentional. Use `scripts/check-packaging.sh` here and the build script on the Mac.
- **`libomp` missing** when the frozen engine starts on a Mac. `brew install libomp`, then run the build script again.
- **Port refused**. Read `~/Library/Application Support/AOS Photo/logs/shell.log`. It names the port and whether the token check failed. It does not contain the token.
- **Splash stays on "Starting engine…" then shows the failure copy.** The proxy is up and `/health` did not succeed. The same log, and `logs/sidecar.log`, are the next place to look.
- **Sample shoot path does not exist.** The bundle step copies only the public sample folder. Confirm `Contents/Resources/fixtures/sample-shoot` contains the three `.ARW` files.
