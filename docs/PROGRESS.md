# AOS Photo · Progress and release plan

**Updated December 25, 2026** · [Source](https://github.com/eyerke/aos-photo-community) · [Live build checks](https://github.com/eyerke/aos-photo-community/actions) · [Published releases](https://github.com/eyerke/aos-photo-community/releases)

**Current state** — Public MIT source and a locally tested Apple Silicon build. A photographer can preview a folder, verify two backups, cull, edit and deliver a selection. The latest build is ad hoc signed for local use. All ten larger workstreams still have open acceptance criteria below. Broad distribution and competitive claims still need independent validation.

**Goal** — Reduce photographer time per approved portrait or wedding gallery while preserving essential moments, originals and edit decisions. Track hands-on time and total elapsed time separately.

## What works today

Each row describes implemented behavior. The last column keeps its remaining limits visible.

| Workflow | Available now | Remaining validation or work |
| --- | --- | --- |
| Ingest | Folder picker, Finder drop preview, sample shoot, RAW and JPEG inventory, optional paired JPEGs, early manual review | Physical card and Finder tests, incremental multi-card import, safe renaming |
| Backup | Two destinations, verification, receipts, interrupted-copy recovery, same-volume warning | Pull a drive mid-copy, fill a destination and remount under a different name |
| Library | Pinned shoots, saved searches, cross-shoot filters, private keywords, batch undo, resume last photo | Offline relinking, IPTC round-trip, indexing during import |
| Cull | Grid, Loupe, burst review, linked Survey zoom, face inspection, eye warnings, ratings and flags | Measure missed moments, false warnings and manual corrections at a fixed keeper count |
| Develop | Before/after wipe, linked detail, crop, lighting reference, preset comparison, personal profile training, scoped paste and sync with recovery | Stress-test skin, highlights and mixed light. Measure slider latency and restart recovery |
| Delivery | Review selection, social framing, JPEG, 16-bit TIFF, XMP, low-space pause, interrupted export recovery on Mac, Finder reveal | Verify print color management and independent Lightroom round-trips on a large event |
| Mac | Native folder panels, Share picker, Finder reveal, local Vision subject and text suggestions, idle-sleep protection, startup error alerts | Physical Finder gesture, external volume reconnection, Photos and Shortcuts |
| Open source | Public community repository, offline core, optional BYOK critique with explicit preview confirmation | Fresh-machine build, privacy regression checks, release artifact verification |

## Next work in order

### P0 · Protect the shoot

- [x] **Simulate failed backups.** Inject full storage during a write, a read error during verification and a missing second drive at final publication. Require paused status, no false receipt, no partial files on accessible volumes and a verified retry that reuses the first copy.

- [x] **Test macOS exFAT publication.** Filling a disposable 96 MiB exFAT disk image exposed an unsupported exclusive rename. The fallback creates each file exclusively and verifies its bytes again. After retry, eight copies verified and all eight were reused after remount. An interrupted fallback may leave an incomplete file requiring manual review. See [Mac storage limits](MACOS.md).
- [ ] **Prove recovery on two physical drives.** Interrupt both copy and verification. Retry with a full disk, a conflicting filename and a disconnected destination. Compare every source and destination digest. No partial copy may appear verified.
- [x] **Synthetic event drill.** [Run the drill](../scripts/event-drill.py) with 3,000 generated 320 × 216 JPEGs carrying two camera labels. Five engine processes preserved 400 picks, ten synced edits with undo history and 400 decodable ICC-tagged JPEG exports. Source hashes and first-half exports matched after restart. The drill uses orderly process boundaries and explicit selections.
- [x] **Recover an interrupted Mac export.** [Run the packaged test](../scripts/verify-export-restart.py) on three public RAW files. Force-stop the engine after the first and second files of one print and web delivery. Verify exactly six decodable outputs, unchanged completed files, matching Share list, duplicate retry rejection and unchanged sources. [Recovery tests](../engine/tests/test_delivery_recovery.py) also cover the gap between an image and its XMP.
- [x] **Force three exits during a synthetic event.** [Seven-process drill](BENCHMARKS.md#forced-restart-checks) on 3,000 generated JPEGs. Recovered 200 committed ratings, verified rollback and retry for ten edits, and resumed a 400-file delivery after file 200. All 400 JPEGs decoded with ICC profiles. All source hashes and the first 200 output hashes matched.
- [ ] **Run the complete event test.** Use 3,000 real public frames from two cameras and a 400-photo brief. Restart during review, sync and delivery. Reconcile decisions, sidecars and outputs against a manifest. Require zero modified originals, lost decisions and unexplained omissions.
- [x] **Read-only media.** Three public JPEGs imported and developed from a mounted read-only image. Their hashes matched after processing. Four corrupt dummy images were skipped on a separate read-only exFAT image.
- [ ] **Validate the Mac release.** Drag a folder from Finder, cancel each picker and reconnect an external drive. Check clean installation and upgrade on another Apple Silicon Mac. Record the exact build and [CI results](https://github.com/eyerke/aos-photo-community/actions). Public notarization remains deferred by choice.

### P1 · Earn the culling and editing claims

- [x] **Repeat public regression checks.** Scored 80 culling inputs and compared 48 actual AOS renders with saved Adobe renders of Imagen edits. Added safeguards for unrecognized group members, blinks and invalid face boxes. [Measurements and scope](BENCHMARKS.md#portrait-and-wedding-regressions).
- [x] **Prepare masked voting.** A local viewer randomized 48 pairs, balanced the two sides and passed a WebKit test with mock ballots. Real votes remain outstanding.
- [ ] **Cull quality.** Freeze an independent public wedding set with bursts, groups, closed eyes and essential moments. Obtain photographer labels before scoring. Target at least 99% must-keep recall and zero missed designated moments. Compare false keeps at equal delivery counts.
- [ ] **Edit quality.** Compare actual native AOS and Imagen renders on unseen public portraits and weddings. Randomize left and right, allow ties and unusable votes, include failed renders and score whole scenes alongside face crops. Report results by lighting, skin tone and group size. Target 60% of decisive votes with the lower 95% confidence bound above 50%.
- [ ] **Check regressions.** Track bright faces, white dresses, deep shadows, difficult casts, group consistency and eye-warning precision. Keep tuning samples separate from the final comparison.
- [x] **Batch metadata reads.** The median for 24 JPEGs fell from 1.105 s to 0.062 s. Changed files get a fresh read. This measures metadata alone.
- [x] **Measure the synthetic catalog.** WebKit loaded 24 thumbnails in 291 ms at six columns. Exposure slider p95 was 14 ms to the first changed control value and 48 ms to the replacement render. The generated files were only 320 × 216. See [test conditions](BENCHMARKS.md#import-and-interactive-search).
- [ ] **Measure responsiveness.** On a recorded Mac and SSD, target 24 useful previews within 2 seconds, warm next-photo p95 under 80 ms, slider response p95 under 50 ms and settled previews under 400 ms. Measure through screen paint.

### P2 · Finish the connected workflow

- [ ] **Library and metadata.** In the 100,000-row search during import, WebKit filename p95 improved from 316 ms to 309 ms and 223 ms in two runs. Require repeatable results below 300 ms across realistic previews and queries. Review metadata conflicts before writing. Verify relinking without duplicate catalog entries.
- [x] **Mac Share.** Verified opening, Escape and retry with two full-resolution sample JPEGs. No files sent. Receipts exclude XMP and reject missing, replaced or incomplete images.
- [ ] **Mac delivery.** Evaluate opt-in Photos export and Shortcuts. Test cancellation, denied permission and duplicate delivery. See the [Mac integration notes](MACOS.md).
- [x] **Verify the current color path.** A tagged Display P3 sample converted to a 16-bit sRGB TIFF within two 8-bit code values of the reference. Export progress has an accessible name. The Share action works by keyboard.
- [ ] **Print and accessibility.** Verify wide-gamut output against a color-managed reference. Complete a keyboard-only and VoiceOver pass through import, cull, develop and export at minimum window size.

## Evidence and limits

| Check | Result | What it establishes |
| --- | --- | --- |
| [Mac build 0190bf2](https://github.com/eyerke/aos-photo-community/commit/0190bf2) | 69 engine tests, 11 UI tests, lint, typecheck and build passed. 19 browser checks passed, then six delivery and studio checks passed again after layout and timeout changes. RAW and JPEG delivery each verified four files. | Local Apple Silicon build with the unchanged native host from 9c16d9c. WebKit layout inspection used a simulated recovery response. Process termination tests used real files. |
| [Mac build 9c16d9c](https://github.com/eyerke/aos-photo-community/commit/9c16d9c) | 134 selected engine tests plus one Mac color test, 21 Rust tests, 11 UI tests and 33 browser checks passed. RAW and JPEG delivery verified four files each. | Local Apple Silicon testing and ad hoc signature verification. See CI for hosted runs. |
| [Library benchmark](BENCHMARKS.md#cross-shoot-photo-search) | 100,000 synthetic rows, slowest reported query p95 115 ms | Warm local API only. Screen paint and concurrent imports are excluded. |
| [Portrait replay](BENCHMARKS.md#portrait-and-wedding-jpeg-replay) | 12 unique public scenes plus 3 duplicates. Both grouped them into 12 sets. AOS flagged all seven wedding scenes for eye review. | Nine settings replayed in one renderer. No blind preference result or proof of superiority. |
| [Backup recovery tests](../engine/tests/test_verified_backup.py) | 14 passed, including 3 injected failures. Retry verified 8 copies of 4 source files in each scenario. | Local temporary folders. Drive failure was simulated. |
| Mac integration baseline | 109 selected Python tests, 21 Rust tests and 11 UI tests passed across the integration passes | Local checks at different revisions. See live CI for current branch status. |
| Finder drop build · 1f49751 | 17 focused browser tests, UI lint, typecheck, unit tests and build passed. Packaged RAW and JPEG checks each verified 4 outputs from 3 frames. | Native listeners registered in the Mac app. Automated drops used simulated events. Physical drag remains open. |

## Change log

| Date | Community revision | Change |
| --- | --- | --- |
| Dec 25, 2026 | [0190bf2](https://github.com/eyerke/aos-photo-community/commit/0190bf2) | Record each output before publication. Recover unfinished work on Mac and offer resume for the same selection. Verify saved files before reuse. |
| Dec 25, 2026 | [0033653](https://github.com/eyerke/aos-photo-community/commit/0033653) | Confirm backup retry and receipt integrity under three simulated storage failures. |
| Dec 25, 2026 | [9c16d9c](https://github.com/eyerke/aos-photo-community/commit/9c16d9c) | exFAT recovery, group expressions, faster metadata and search, native Share, event drill and print checks. |
| Dec 25, 2026 | [1f49751](https://github.com/eyerke/aos-photo-community/commit/1f49751) | Preview a dropped folder before import. Preserve the previous selection after invalid drops. |
| Dec 25, 2026 | [debd3cb](https://github.com/eyerke/aos-photo-community/commit/debd3cb) | Native folder panels and graceful recovery from an occupied engine port. |
| Dec 25, 2026 | [7c1cfe8](https://github.com/eyerke/aos-photo-community/commit/7c1cfe8) | On-device Vision suggestions, Finder reveal and idle-sleep protection. |
| Earlier | [63c2e84](https://github.com/eyerke/aos-photo-community/commit/63c2e84) · [173b0f8](https://github.com/eyerke/aos-photo-community/commit/173b0f8) | Reversible keywords and cross-shoot search. |
| Earlier | [2905a5f](https://github.com/eyerke/aos-photo-community/commit/2905a5f) · [22b6f00](https://github.com/eyerke/aos-photo-community/commit/22b6f00) | Verified backup recovery and restore after batch edits. |

## How to maintain this page

With each substantial change, update the date, add a revision and describe the user-visible result. Record the test scope and the remaining gap. Mark a checklist item complete only when its acceptance test has evidence. Keep client names, local paths, tokens and private photographs out of this public document.
