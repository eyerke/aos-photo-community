# Studio—Y Photo

[![CI](https://github.com/eyerke/aos-photo-community/actions/workflows/ci.yml/badge.svg)](https://github.com/eyerke/aos-photo-community/actions/workflows/ci.yml)

**Free, open-source photo culling and editing for Apple Silicon.** Sort a shoot, learn a style from Lightroom edits and deliver JPEGs, TIFFs or XMP sidecars. The local workflow runs offline without an account, subscription, API key or per-photo charge.

> **Upgrading an existing library?** [Update before using Undo cull](docs/MACOS.md#undo-automatic-culling) on edited shoots. Older builds could discard saved edits.

[Take the app tour](https://studioy.co/photo) · [Progress and release plan](docs/PROGRESS.md) · [Benchmarks](docs/BENCHMARKS.md) · [Mac integrations](docs/MACOS.md)

On first launch, choose **Try a sample shoot** for an interactive edit with three included public RAWs. **Personalize setup** suggests a starting preset for new imports and walks you through optional critique and local style training. Use **Skip to Shoots** at any time. Existing libraries open directly. Find **Replay welcome tour** and **Give feedback** in Settings → General. The film streams from studioy.co only when opened.

On Mac, open **Import photos** and drop one folder from Finder to preview it. Confirm the workflow before starting. You can also browse or paste a folder path.

Select **Social 4:5** in Export to review framing before delivery. Smart leaves room around detected main faces and fits wide groups or existing crops on white when needed. With no faces detected it centers the crop. Check each preview, especially for partially hidden faces. Choose **Center** or **Fit on white** for one photo or the whole selection. Other presets keep their own dimensions.

## Optional photo critique · bring your own key

1. Open **Settings → Providers** and enter your own OpenAI API key. Use **Open OpenAI keys** to create one. Choose session use or Mac Keychain. **Test connection** reads model metadata from OpenAI without sending photos. A successful check does not guarantee billing or write permissions. You can also enter a key in the critique window.
2. In **Edit**, open **More edit actions → Photo critique**. Check the preview before sending it.
3. Choose **Send one preview to OpenAI** for feedback on light, color and composition. The suggestions leave your edits unchanged.

Each confirmed request uses your OpenAI API account and may cost money. The app sends one JPEG preview up to 1,024 pixels on the long edge with EXIF removed. The original file, name and catalog stay local. The app requests `store: false`. [OpenAI data controls and retention](https://developers.openai.com/api/docs/guides/your-data) still apply. Only send images you have permission to share.

**Forget key** clears the current session key or deletes the saved Keychain entry. Session keys clear on reload or quit. Revoke keys separately with the provider. If you entered a key in a previous build, rotate it because copies of the old database may retain it.

On a Mac with a verified local portrait archive, use **View → Review & Profiles** to [review a batch and collect approved XMPs](docs/PORTRAIT_PROFILES.md#review-in-the-mac-app). The installer includes public sample images. Personal profiles and review batches stay private.

Open **Ask Studio** to preview an edit in plain language. See the [assistant and MCP guide](docs/STUDIO_ASSISTANT.md#local-mcp-bridge) for sharing options, shoot switching and approvals.

## Download

**[Download Studio—Y Photo 1.5.8 for Mac](https://github.com/eyerke/aos-photo-community/releases/download/v1.5.8/Studio-Y-Photo-macOS-arm64-notarized.dmg)** · [SHA-256 checksum](https://github.com/eyerke/aos-photo-community/releases/download/v1.5.8/SHA256SUMS-notarized.txt)

1. Save the disk image and checksum linked above in the same folder.
2. To verify the download, run this command from that folder.

   ```bash
   shasum -a 256 -c SHA256SUMS-notarized.txt
   ```

3. Quit AOS Photo or Studio—Y Photo if it is running. Open the disk image, drag `Studio—Y Photo.app` to Applications, eject the image and open the app.

**Upgrading from AOS Photo?** Your library, profiles and edits stay in the same place. Leave the existing data folder in place and open only one version at a time.

Requires Apple Silicon and macOS 14 or newer. It bundles the engine. Python and Node are not required.

**Publisher verification.** Agency OS LLC signed the linked app and disk image. Apple notarized both. Choose the files with `-notarized` on [GitHub Releases](https://github.com/eyerke/aos-photo-community/releases/latest). Automated test builds use ad hoc signatures.

## Run from a checkout

Mac or Linux, with Python and Node:

```bash
git clone https://github.com/eyerke/aos-photo-community.git
cd aos-photo-community
./setup.sh && ./start.sh
```

`make setup` is `./setup.sh`. `make run` is `./start.sh`.

`./setup.sh` creates `engine/.venv`, installs the Python package and the UI packages, and imports the sample shoot when your library is empty. `./start.sh` starts the engine and the UI, waits until the engine answers `/health`, and opens [http://127.0.0.1:43123](http://127.0.0.1:43123). Ctrl+C stops both.

## Requirements

| | |
| --- | --- |
| Mac app | Apple Silicon, macOS 14 or newer |
| Local run | macOS 13 or newer, or Linux |
| Python | 3.11 or newer. This checkout is tested on 3.12. |
| Node | 20 or newer, for the browser dev UI. This checkout is tested on Node 22. |
| ExifTool | Optional for a checkout. The Mac app bundles ExifTool. Without it, previews fall back to LibRaw. |

## Sixty seconds

1. **Import a folder.** After `./start.sh`, open the library. If setup imported **Sample shoot**, open it. To bring in your own raws, open Import, paste a folder, and start the import. **Try sample shoot** fills the path of the sample shoot at `tests/fixtures/raws/sample-shoot` when you want that folder again.
2. **Cull.** `P` picks, `X` rejects, `U` clears the flag. `1`–`5` set stars. `6`–`9` set red, yellow, green, and blue. `Space` opens the loupe. `C` compares the selection. `N` surveys (`F` does the same). `D` opens Edit.
3. **Train your own style.** See [Train Your Own AI Editing Style](#train-your-own-ai-editing-style).
4. **Portrait Touch-Up.** On Edit, open **Touch Up**. The five controls are Acne Removal, Smooth Skin, Whiten Teeth, Eye Pop, and Hair Flyaways. Hold `\` or Space to compare. **Save Retouched Copy** writes a new file next to the original. The original is not overwritten. With no API key the touch-up runs locally.
5. **Export finals.** On Edit, write XMP sidecars for Lightroom, or export JPEG or TIFF.

### Mac tools

After a successful export, **Share** opens the system picker for the finished JPEGs and TIFFs. Confirm the count and destination. XMP sidecars and gallery pages stay out of the selection. Press Escape to cancel.

In Loupe, open **Keywords → Suggest keywords** for one photo. Apple Vision analyzes the preview on your Mac for subjects and visible text. Try it on a venue sign, invitation or race bib. Choose suggestions, correct any mistakes and click **Apply**. Suggestions stay temporary until applied. This workflow uses no provider key. **Photo details → Reveal in Finder** selects the original on disk.

The packaged engine asks macOS to prevent idle system sleep while importing, culling, developing, verifying backups and exporting. The display can sleep. Keep the lid open and drives connected. See [Mac integration notes](docs/MACOS.md).

### Organize with personal keywords

In **Cull**, choose **Select**, mark photos and click the tag icon. Hidden selections are excluded. In **Loupe**, the tag icon edits only the displayed photo. Enter comma-separated keywords like `Family formals, Reception`, then press Enter or **Apply**. A count such as **2 of 5** means that two selected photos have that keyword. Use **+** to add it to the others or **×** to mark it for removal. Other keywords stay intact.

Reopen **Keywords** with the same photos selected to undo or redo the latest keyword change in that shoot. A new change replaces that history. Personal keywords survive AI culling and appear in library search. They stay in the local catalog and are excluded from XMP and delivered photo metadata. Backing up the originals alone does not back up the catalog.

### Find a photo across shoots

Choose **Photos** beside **Shoots**. Press **/** to search by shoot name, filename, camera, lens, capture date or catalog keyword. Search terms can match different fields on the same photo. Try `portrait 85mm` or `2026-05`. Combine a flag, minimum star rating and color label. **Save search** keeps the filters on this device. Reopening a search checks the current library. Choose **Unsave** to remove it.

Open a result in Loupe or press **Enter** for a single match. Loupe navigation stays within that shoot. Use the grid button to return to your results. Search does not change your export selection. **Escape** resets filters while the search box has focus.

### Back up before importing

From **Import photos**, choose **Backup** and select a source and two existing destination folders. Use separate physical drives. On Mac, review the drive names and use **Change** beside either destination to pick another folder. Studio—Y checks for a shared volume or physical drive, including APFS volumes with a common backing disk. If it cannot confirm separation, verify the hardware before copying. A successful file check alone cannot establish physical independence.

**Review backup** shows the final folders and space required. **Copy and verify** preserves the source folder name and subfolders, including supported RAWs, paired and standalone JPEGs, and XMP sidecars. Hidden items, empty directories, videos and other formats are outside this backup. Keep your originals.

You can close the dialog while copying. Leave the app running and reopen **Backup** from Shoots or Import. After a pause or restart, choose **Review and resume**. AOS checks existing copies again and only writes missing files. Conflicts stop the run without replacing existing files. After verification, search **View receipt** by filename or choose **Use primary copy** to inspect that folder for import. A receipt records the last verification. Use **Recheck** if files may have changed.

### Importing multiple cameras

Choose a folder with RAW files, JPEGs or both. A JPEG from another folder stays in the shoot even if it has the same name as a RAW. For one RAW and one JPEG with a matching name in the same folder, select **Include paired JPEGs** to bring in both. Search the import receipt by filename or reason to check skipped items. Keep a separate backup of the originals.

### Sync cameras before culling

1. Import the cameras into one shoot. Open **Cull → Cull options → Sync camera clocks**. Leave the most reliable clock as **Reference** and choose the body to **Adjust**. If serial metadata is unavailable, verify that each model represents one camera. Two identical bodies without distinct identifiers cannot be separated here.
2. Review the suggested pairs. AOS compares local image features and needs at least three distinct moments for an automatic suggestion. Similar scenes alone can be minutes apart. If there is no suggestion, use two photos of the same instant and choose **Use pair**, or enter a known correction in seconds. A positive number moves the adjusted camera later.
3. Check the corrected time, confirm the camera and apply. Repeat for each additional body against the same reference. **Undo last sync** restores the previous catalog times and order. The app checks the timeline before applying or undoing. Sync changes catalog order and sequential delivery names. Original files and embedded EXIF times stay intact.

A constant correction can be up to one day. For shoots spanning at least two hours, AOS checks for gradual clock drift across the event. If the evidence supports a linear change, review the starting and ending corrections and check both ends of the shoot. Uncheck drift to use a single offset. A clock reset midway through an event requires separate review.

### Rename originals

Back up the files and close Lightroom first. In **Cull → Cull options → Rename originals**, check the visible photo count, choose a prefix and start number, then preview the old and new names. Matching XMP files follow their originals. Existing destinations, ambiguous companions, changed files and unsupported volumes can block a rename. AOS updates its own catalog. Other catalogs may need manual relinking. Use **Export** if you only need renamed delivery copies.

Reopen the same command to undo the last batch or keep the names and clear undo. If interrupted, reconnect the volume and choose **Restore names** before doing more work. If files changed externally, review them before trying again.

### Recover a paste or sync

In Edit, choose **More edit actions → Paste and sync history**. Check which photos will change and confirm the count. A photo with newer settings or missing data is marked **Protected** and skipped. Redo affects only the photos you restored.

Each shoot remembers one selective paste or sync across restarts. The next transfer that changes settings replaces that record. Individual slider undo steps reset for changed photos. Ratings and selections stay intact. The app refreshes previews and staged XMP. Previously delivered files and sidecars beside originals stay unchanged.

## Review and deliver from the current source

Open **Edit → Proof sheet** to check the selection. Use **Check eyes** to see only selected photos with an eye warning. **Review large** supports left and right arrows. Inclusion changes affect the export selection and leave your cull decisions intact.

In **Export**, choose **Patterns → Custom name + number**, enter a name and set the starting number. Expand **Preview names** to compare source and proposed delivery names. A preset suffix or subfolder separates output formats. If an output already exists, AOS adds a number to avoid replacing it. This renames export copies only.

For a smaller delivery, **Smaller JPEGs** limits the long edge to 1600 pixels. For a specific upload limit, set **Max MB per JPEG**. One MB is 1,000,000 bytes. AOS checks the encoded file including metadata and tries lower quality settings down to 70. If it cannot fit, check skipped items and reduce dimensions or raise the limit. Leave this field blank to use the preset quality.

For a portable contact sheet choose one JPEG preset without sidecars, enable **Offline gallery**, and export. Each run creates a separate folder. Open `Gallery.html` in a browser to search filenames and browse the JPEGs offline. Keep the folder together. Before sharing, check the shoot title, filenames and embedded photo metadata. The HTML includes the shoot name and links to exported JPEGs. It does not contain your ratings, notes or catalog paths.

In **Settings → Storage**, use **Clear working files** to recover space while keeping thumbnails and edited previews. The engine skips optional RAW cache writes when less than 8 GiB would remain. Exports and the catalog still need disk space.

## Train Your Own AI Editing Style

The app can fit slider models from **your** Lightroom edits. Nothing is uploaded.

Open **Presets → Create a style**. Choose how to teach Studio—Y Photo your editing preferences.

- **Lightroom Classic** — Close Lightroom, choose the .lrcat file and select **Review training photos**. Review the source folders and choose a validation folder if available. AOS reads local master edits and needs at least eight distinct usable RAWs outside the validation folder. The trainer skips offline originals and virtual copies. Check the photos yourself for consistent style. Catalog edits may include presets and third-party AI work.
- **RAW + final JPEG** — Pair at least eight original RAWs with finished Lightroom JPEGs. Use matching filename stems and include all metadata. Choose their common folder. The profile learns ten sliders and calibrates color for each camera model with eight aligned pairs.
- **Favorite edits** — Save eight or more individual edits with the heart in Edit, then choose **Train from favorites**.
- **RAW + XMP** — Choose a folder with at least eight RAWs and matching XMP sidecars containing exposure or temperature edits. Choose **Train on this Mac**.

Training fits the editing sliders and preserves the shipped culling model. Select **Use personal profile** to switch. Retraining keeps the active personal version available for comparison. To compare on unseen examples, reserve an entire shoot in its own folder. Expand the training summary to inspect mean absolute error against recorded exposure, temperature and tint settings when present. Slider error alone cannot establish visual quality. Check actual renders before delivery.

**[Learn from my exports](docs/MACOS.md#learn-from-my-exports)** is optional. After three distinct photos with individual corrections to the same slider, future edits adapt for that camera model. Use 100% Starter Profile with your personal profile active and complete a fresh JPEG or TIFF delivery. You can pause learning or clear the corrections without losing your trained profile.

To train from the command line instead, follow these steps.

1. Export or write Lightroom `.xmp` sidecars next to the raws you already edited.
2. From a checkout, with `./setup.sh` already done:

   ```bash
   ./scripts/train-my-style.sh /path/to/shoots
   ```

   Nested shoot folders are fine. You need at least 8 edited frames. Each sidecar should include Exposure or Temperature.

3. Restart with the directory the script prints:

   ```bash
   AOS_BRAIN_DIR="/path/it/printed" ./start.sh
   ```

The shipped brain in `engine/models/brains` stays in place. Your personal weights stay under your data directory. Do not commit catalogs, sidecars, feature tables, or personal weights. `.gitignore` already excludes `*.lrcat`, private fixture folders, and `personal-brain/`.

`AOS_BRAIN_SOURCE=fixture` trains the small synthetic brain into the data directory instead.

## Architecture

```
Studio—Y Photo.app  (Tauri shell)
  ├─ serves the Vite UI on 127.0.0.1
  ├─ proxies /engine and attaches the bearer token
  └─ starts the frozen Python sidecar on 127.0.0.1
        ├─ cull ranker (LightGBM) + blur / eyes / duplicates
        ├─ per-slider LightGBM heads
        ├─ RAW decode (LibRaw; Core Image on a Mac when available)
        └─ XMP / JPEG / TIFF export
```

A checkout uses the same engine over localhost. The browser UI is the development harness. The Mac app is the product.

- Engine binds `127.0.0.1` only.
- Every route except `GET /health` needs the bearer token.
- The page never sees the token. The Vite proxy and the Mac shell attach it.
- The only hosted feature in the UI is optional OpenAI photo critique. Portrait retouching runs locally.

Engine details: [docs/API.md](docs/API.md). Mac packaging: [docs/BUILD-macOS.md](docs/BUILD-macOS.md). Open-source notes: [docs/OPEN_SOURCE.md](docs/OPEN_SOURCE.md). Benchmarks: [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

## Benchmarks

Measured wall-clock numbers for cold start, RAW decode and thumbnails, AI cull, AI edit plus preview, full-res JPEG plus XMP, and peak memory are in [docs/BENCHMARKS.md](docs/BENCHMARKS.md). The published table is from a CPU Linux VM. Record your own machine with:

```bash
./engine/.venv/bin/python scripts/benchmark.py --markdown
```

JSON: `./engine/.venv/bin/python scripts/benchmark.py --json`. Apple Silicon: same Markdown command after `./setup.sh`.

## Build the Mac app

On an Apple Silicon Mac:

```bash
bash scripts/build-macos.sh
```

That writes an `.app` and a `.dmg`. Leave the `APPLE_*` variables unset for an ad-hoc signed open-source build. Set them together to Developer ID sign and notarize. GitHub Releases are built by `.github/workflows/release.yml` on a `v*` tag. See [docs/BUILD-macOS.md](docs/BUILD-macOS.md).

On Linux, `bash scripts/check-packaging.sh` freezes the engine, runs the shell tests, and checks health, auth, and shutdown. It does not produce a `.dmg`.

## Troubleshooting

**An external drive or another folder will not import on macOS.** Mount the disk first. If the app or Terminal still cannot read it, allow the app under System Settings → Privacy & Security → Files and Folders. A disk outside your home folder often also needs Full Disk Access for `Studio—Y Photo` or for Terminal. Grant access, quit the app, and open it again.

**Where is the sample shoot?** `tests/fixtures/raws/sample-shoot`. These are CC0 files, not private client photographs. `./setup.sh` imports them when the library has no shoots. Set `AOS_DATA_DIR` before setup if you want the library somewhere other than `./data`. On macOS the engine default is `~/Library/Application Support/AOS Photo`.

**`./start.sh` says it is already running.** Something is already serving the UI. Open [http://127.0.0.1:43123](http://127.0.0.1:43123). Ctrl+C in the terminal that started it shuts the engine and the UI down together.

**Port already in use.** Stop the other process, or start with `AOS_ENGINE_PORT` and `AOS_UI_PORT` set to free ports. The default pair is engine `18921` and UI `43123`.

## What the app does

Import a folder of raws, cull, edit the ten main sliders, and write XMP that Lightroom can read. JPEG and TIFF export is a full-resolution develop render. It is an approximation of Lightroom, not Adobe’s pixels. The review preview stays half-size.

Culling is a LightGBM ranker plus blur, closed-eye, and duplicate checks. Slider suggestions are per-slider LightGBM models. A personal train replaces those slider models for the directory you point `AOS_BRAIN_DIR` at, and leaves the shipped cull ranker in place when that file is in the tree.

## Tests

Pull requests and pushes to `main` run [`.github/workflows/ci.yml`](.github/workflows/ci.yml) on `ubuntu-latest`:

- Engine: `cd engine && python -m pytest -q`
- UI: `cd ui && npm run typecheck && npm run lint && npm test && npm run build`
- Mac shell: `cargo clippy --all-targets -- -D warnings` and `cargo test --locked` in `src-tauri`
- Packaging: `bash scripts/check-packaging.sh`, `bash scripts/verify-release-dmg.sh --self-test`, `bash scripts/prepare-public-release.sh`, and `ruby -c packaging/homebrew/aos-photo.rb`
- Launch site: `site/index.html`, `site/styles.css`, and `site/app.js` exist, with no broken local asset refs

The Apple Silicon `.dmg` builds on the standard `macos-15` runner in [`.github/workflows/macos-desktop.yml`](.github/workflows/macos-desktop.yml) and [`.github/workflows/release.yml`](.github/workflows/release.yml). An optional manual GitHub Pages workflow publishes `site/` from [`.github/workflows/pages.yml`](.github/workflows/pages.yml).

```bash
./engine/.venv/bin/pytest -q --tb=short
cd ui && npx tsc -b --pretty false
bash scripts/check-packaging.sh
```

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).

Slider weights trained on a private catalog are not required to open the app. Client photos, catalogs, and feature tables do not belong in git.

The welcome photograph and Studio—Y wordmark in `ui/public/welcome` are Studio—Y brand materials. The MIT license covers the source code. Replace these assets for your own distribution.
