# Changelog

All notable changes to AOS Photo are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The Mac app version is the Tauri / Cargo version. The engine reports its own version on `GET /health`.

## [1.5.8] - 2027-01-01

### Studio chat and library access

- Ask Studio to preview an edit in plain language, compare versions and review changes before applying them.
- Use a compatible MCP client with one shoot temporarily or enable library access until you disconnect. List shoots and switch between them without restarting your client.
- Review culling suggestions, then hand off editable XMP sidecars to Lightroom Classic. Culling remains in beta.

## [1.5.7] - 2026-12-29

### Added

- Refine one frame, preview the effect across its scene and undo a batch change. Optional Lightroom feedback stays on this Mac.
- Drag an adjustment name for a live preview. Hold Shift for finer steps or press Escape to cancel.
- Resize the filmstrip in Loupe and Edit. Hold the backslash key in Presets to compare the original in place.
- Pick a shoot cover, check expressions across a burst and return to a filtered selection.

### Changed

- Improved photo alignment when switching tools, face review, portrait previews and the visibility of ratings and color labels.
- Kept the Portrait 204 baseline unchanged.

## [1.5.6] - 2026-12-28

- **Finish in Lightroom** places the entire portrait batch’s XMPs beside their matching RAWs. No approvals are required. Review filters and ratings stay as they were.
- Preserve descriptive metadata, back up changed sidecars and confirm conflicting develop settings together. Restore previous XMPs from the review, with protection for newer edits and interrupted writes.
- Match Lightroom Classic’s framing for centered, straightened portrait batches. Review, before/after and thumbnails now respect an existing XMP display rotation when the saved prediction leaves orientation alone.

## [1.5.5] - 2026-12-28

- Review a batch of portrait edits on Macs with a verified local profile archive. Compare the saved look to a neutral preview, approve an edit, mark it for work or skip it. Resume, undo and collect approved XMPs in a separate folder.
- See how many rated edits you would deliver untouched. The score excludes skipped and unseen photos. Choosing another profile affects future batches only.
- Keep calibrated portrait face detection consistent between local runs and the packaged engine. Check the Mac portrait runtime during packaging. Personal profiles and review data stay on the photographer’s Mac.

## [1.5.4] - 2026-12-27

- Start with a sample or import a folder directly from the new welcome screen. Personalization and OpenAI critique are optional. An unavailable sample no longer completes setup.
- Show portrait RAWs upright when the Lightroom XMP repeats the camera orientation. Repair matching imported recipes while preserving custom crops and rotations.
- Personal RAW/XMP and Lightroom catalog profiles with 80 or more usable examples learn from scene brightness, color casts and capture metadata. Long bursts carry less weight. Missing slider labels are excluded where measured examples exist.

## [1.5.3] - 2026-12-27

- The Mac installer opens with a spread of Studio—Y prints and a single drag to Applications.
- Culling outlines follow each photograph. Only selected photos have a check. Color labels, pick flags and ratings sit with filenames in the standard grid.
- Photos Only hides everyday metadata. Selection mode keeps eye prompts out of the way while you choose a batch.

## [1.5.2] - 2026-12-27

- Switch Grid, Loupe, Compare and Survey from the window bar on larger screens. A single row keeps search, photo groups, filters and selection near the photos.
- Switch between flags and cull results from one menu. Select a group a second time to return to all matches.
- Open Cull options for eye zoom, photo info and re-culling. The Edit tab opens the review. A separate Edit count appears for smaller sets.

## [1.5.1] - 2026-12-27

- Use one search field for the active library view. Press ⌘K to search across the library.
- Return from detail views with one back arrow at the top right. Keep the same photo when returning from Settings and the same comparison image when returning to Presets.
- Open Settings from the app menu or with ⌘,. General groups appearance, blink repair, local storage and help.
- See the source folder and card name at a glance during import. Click the location to edit the full path.
- When a source and both backup destinations share a single volume, show the warning immediately and skip the physical disk lookup. A slow volume-name lookup can no longer invalidate that plan.

## [1.5.0] - 2026-12-27

- Learn the workflow with three bundled public RAWs and an interactive first edit.
- Choose a starting style for future imports. Replay the tour and give feedback from Settings.
- Test optional OpenAI access without sending an image. Keep the key for the session or save it in the Mac Keychain.

## [1.4.0] - 2026-12-27

Studio—Y Photo 1.4.0 brings the new Mac workspace, faster photo review and clearer backup checks to the public release.

- Follow the Mac’s appearance or choose Light or Dark. Search across shoots, jump to a frame and keep the keyboard shortcuts close.
- Pin a comparison, step through candidates and skip between bursts. Compare favors a visible open-eye alternative or another frame in the same burst.
- Adjust exposure and color with live previews. Inspect faces side by side after cropping, straightening or flipping a portrait.
- Review both backup folders before copying. Change a destination in place and see when the copies share a volume or physical drive. Uncertain drive layouts are flagged for manual confirmation.
- Check saved copies without the source card. Rebuild missing files from a verified copy, preserving existing files.

For Apple silicon Macs running macOS 14 or later. Quit the previous version before replacing it. The app keeps your existing library. Keep independent backups of original photos and edits.

## [1.3.0] - 2026-12-26

- AOS Photo is now Studio—Y Photo. The app, proof gallery and exported files use the new name.
- The app keeps its original identifier and data folder so your existing shoots, saved edits and personal profiles remain available. Quit the earlier app before opening this version.

## [1.2.0] - 2026-12-26

- Train a personal profile from RAWs and finished Lightroom JPEGs with matching names and all metadata. Learn global sliders and camera-specific color on your Mac.
- Turn on **Learn from my exports** to adapt future edits to repeated individual corrections after successful JPEG or TIFF deliveries. Pause or clear the corrections without losing the trained profile.
- Keep the original calibration on saved edits when switching profiles. Imported edits and batch changes stay out of automatic learning.
- Improve skin adjustment responsiveness and stop the bundled engine after an unexpected desktop exit.

## [1.1.1] - 2026-12-26

- Download the Agency OS LLC signed app and disk image with Apple notarization tickets. The original installer remains available separately.
- Preview exposure, tone, white balance, presence, style intensity and local light changes as you drag. In comparison views the original stays unchanged.
- Keep the preview visible while the saved edit renders. Failed saves revert the temporary effect.
- Apply Texture to fine detail in developed photos and exports.
- Exercise upgrade and restart from earlier Mac builds using disposable public RAWs.

## [1.1.0] - 2026-12-26

- Choose open eyes from matching burst frames, compare people side by side and undo the repair.
- Save a look in Edit, collect favorite edits for local training and sync selected settings across photos.
- Finish separate PNG copies with Apple Vision cutouts, edge adjustments, an eraser and optional 2× resizing.
- Restore paused backup checks after reopening the app, even when the first status request takes longer than the interface.
- Check local progress from a file in Shortcuts. See the [Mac guide](docs/MACOS.md) for setup and limitations.

Community builds for Apple Silicon require macOS 14 or later. This release uses ad hoc signing. Apple notarization remains deferred.

## [1.0.0] - 2026-12-22

First public Mac release of AOS Photo: a local cull, edit, and export app for Apple Silicon. Photographs stay on disk. There is no core language model and no per-photo cloud fee.

App version **1.0.0**. Engine version **1.227.0**. Shipped slider brain `lgbm-personal-catalog-1.227.0`. Cull ranker **1.4.0**.

### Added

#### Local AI culling

- LightGBM LambdaRank keep / reject, plus blur, closed-eye, and near-duplicate checks.
- Face and eye state from macOS Vision when it imports, then MediaPipe FaceLandmarker when that task file is present, then MIT OpenCV YuNet (`face_detection_yunet_2023mar.onnx`), then an OpenCV frontal cascade.
- Closed eyes are a review reason and a yellow label, not a hard reject on their own.
- Exposure-bracket protection: frames separated by luma or by shutter (same aperture and ISO, about 0.7 stop or more) stay out of the near-duplicate reject path. A bracket burst can keep the reason `Kept: exposure bracket`.
- Cull shortcuts follow a Lightroom / Capture One desk: `P` pick, `X` reject, `U` unflag, `1`–`5` stars, `6`–`9` color labels.

#### Local AI editing

- Per-slider LightGBM heads for the main develop controls, then a consistency pass. Manual values stay on top of the prediction.
- Style Intensity from **0% to 150%**. 100% is the predicted look. 0% is the neutral base (tone at 0, white balance at camera as-shot). Intensity rescales the look without running the model again. Temperature moves in mired.
- Four curated editorial starter presets, plus the built-in starter profile and Natural:
  - Clean Editorial
  - Warm Film
  - True-to-Life Wedding
  - Crisp Monochrome
- 1-click **Match Look**: pick a reference frame and push the other selected frames toward its luminance, highlight and shadow roll, white-balance bias, saturation, and contrast, written as bounded Lightroom-compatible sliders.
- **Auto-Straighten**: Canny edges and a probabilistic Hough vote for horizon and vertical architecture. Correction is Lightroom `CropAngle`, clamped to ±7°. Low-confidence or near-level frames stay at 0°.
- **Face-aware Smart Crop**: YuNet (or cascade) boxes, expanded for hair and chin, placed in a preset window (`rule-of-thirds`, `headshot`, `4:5`, `3:2`, `1:1`). No faces falls back to a centered aspect crop.
- Halo-free local **Subject / Background / Skin** masks. Masks start from face boxes, grow into a person region, and are refined with a guided filter so the edge follows luminance. Subject lift, background darken, and skin warmth / smooth stay inside those masks.
- Personal style training from the photographer's own Lightroom XMP sidecars (`./scripts/train-my-style.sh`). Personal weights stay under the data directory.

#### Darkroom UI

- Zero-stretch photo stage: contain-fit, original aspect, no cover crop on the review image.
- Bottom filmstrip on Cull and Edit.
- Lightroom / Capture One shortcuts for cull, loupe, compare, survey, crop (`R`), spot heal (`Q`), hold `\` for Before, copy / paste / sync adjustments, and lights-out (`Shift+Tab`). Press `?` for the map.
- Portrait Touch-Up runs locally when no API key is set. Optional bring-your-own-key cloud retouch stays off unless a key is provided. **Save Retouched Copy** writes a new file and leaves the original alone.

#### RAW render, color, and XMP

- Import accepts camera RAW suffixes LibRaw can open, including ARW, CR2, CR3, NEF, NRW, RAF, DNG, RW2, ORF, SR2, PEF, SRW, RWL, 3FR, FFF, and IIQ. Hidden names and macOS AppleDouble `._` files are skipped.
- Decode through rawpy / LibRaw. On a Mac, Core Image `CIRAWFilter` is preferred when Quartz imports.
- EXIF orientations **1–8** applied to the display raster. Portrait frames stay portrait.
- Embedded ICC profiles (Display P3, Adobe RGB, camera JPEG) convert to sRGB with Little CMS through Pillow `ImageCms`. Untagged files are treated as sRGB. Export JPEGs are tagged with an sRGB ICC profile.
- Fitted Sony base curves ship for ILCE-7M3 and ILCE-7RM2. Other bodies use the LibRaw decode path.
- Full Lightroom XMP round-trip: Camera Raw develop sliders, white balance, tone curve, HSL, crop, rating, label, and pick. A rewrite keeps tags the app does not own, including unknown namespaces, local masks, and history. Default write is the app staging folder. Writing beside the raw is opt-in.
- JPEG and TIFF export is a full-resolution develop render. It is an approximation of Lightroom, not Adobe's pixels. The review preview stays half-size.
- RAW files are never modified.

#### Mac app and packaging

- Frozen Python FastAPI engine inside **AOS Photo.app**. Python and Node are not required to run the Mac app.
- Apple Silicon `.dmg` (`AOS-Photo-macOS-arm64.dmg`) for macOS 12 or newer.
- Tauri shell serves the UI on `127.0.0.1`, proxies `/engine`, and attaches the bearer token the page never sees.
- Engine binds loopback only. Every route except `GET /health` needs the token.
- GitHub Actions builds an ad-hoc signed unsigned `.dmg` when Apple signing secrets are unset. Developer ID signing and notarization run when those secrets are set.
- The freeze requires the shipped brain, DINOv2 backbone, YuNet detector, and Sony base curves.
- The shell installs the native macOS menu, stops the frozen engine on quit, window close, and panic, and ships `scripts/prepare-public-release.sh` for a single-commit public export.

#### Benchmarks

- Reproducible harness: `scripts/benchmark.py` on the public CC0 sample shoot.
- Stages: cold start to `/health`, RAW decode and thumbnail, AI cull, AI edit plus preview, full-res JPEG plus XMP, and peak RSS.
- `--json` and `--markdown` output. `--synthetic-batch N` hard-links the three sample ARWs to scale the working set.
- Published table in [docs/BENCHMARKS.md](docs/BENCHMARKS.md) is a CPU Linux VM measurement. Quote Apple Silicon only after running the same command on that Mac.

### Privacy

- Engine data on macOS lives in `~/Library/Application Support/AOS Photo` unless `AOS_DATA_DIR` is set.
- Client photographs, catalogs, sidecars, and personal brains do not belong in git.
- The public sample shoot is three CC0 Sony ARW files from raw.pixls.us.

### Known limits

- JPEG / TIFF export is not a Lightroom pixel match.
- Open-source GitHub `.dmg` builds are not notarized unless signing secrets are configured. Gatekeeper needs Control-click → Open. See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).
- Core Image RAW on a Mac still needs a side-by-side check against the embedded JPEG and a Lightroom export.
