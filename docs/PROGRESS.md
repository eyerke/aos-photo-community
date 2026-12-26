# AOS Photo · Progress and release plan

**Updated December 25, 2026** · [Source](https://github.com/eyerke/aos-photo-community) · [Live build checks](https://github.com/eyerke/aos-photo-community/actions) · [Published releases](https://github.com/eyerke/aos-photo-community/releases)

**Current state** — Public MIT source and a locally tested Apple Silicon build. A photographer can preview a folder, verify two backups, cull, edit and deliver a selection. The latest build is ad hoc signed for local use. Broad distribution and competitive claims still need independent validation.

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
| Delivery | Review selection, social framing, JPEG, 16-bit TIFF, XMP, low-space pause and resume, Finder reveal | Verify print color management and independent Lightroom round-trips on a large event |
| Mac | Native folder panels, Finder reveal, local Vision subject and text suggestions, idle-sleep protection, startup error alerts | Physical Finder gesture, external volume reconnection, Share sheet, Photos and Shortcuts |
| Open source | Public community repository, offline core, optional BYOK critique with explicit preview confirmation | Fresh-machine build, privacy regression checks, release artifact verification |

## Next work in order

### P0 · Protect the shoot

- [x] **Simulate failed backups.** Inject full storage during a write, a read error during verification and a missing second drive at final publication. Require paused status, no false receipt, no partial files on accessible volumes and a verified retry that reuses the first copy.

- [ ] **Prove recovery on two physical drives.** Interrupt both copy and verification. Retry with a full disk, a conflicting filename and a disconnected destination. Compare every source and destination digest. No partial copy may appear verified.
- [ ] **Run the complete event test.** Use 3,000 frames from two cameras and a 400-photo brief. Restart during review, sync and delivery. Reconcile decisions, sidecars and outputs against a manifest. Require zero modified originals, lost decisions and unexplained omissions.
- [ ] **Validate the Mac release.** Drag a folder from Finder, cancel each picker, test a read-only source and reconnect an external drive. Check clean installation and upgrade on another Apple Silicon Mac. Record the exact build and [CI results](https://github.com/eyerke/aos-photo-community/actions). Public notarization remains deferred by choice.

### P1 · Earn the culling and editing claims

- [ ] **Cull quality.** Freeze an independent public wedding set with bursts, groups, closed eyes and essential moments. Obtain photographer labels before scoring. Target at least 99% must-keep recall and zero missed designated moments. Compare false keeps at equal delivery counts.
- [ ] **Edit quality.** Compare actual native AOS and Imagen renders on unseen public portraits and weddings. Randomize left and right, allow ties and unusable votes, include failed renders and score whole scenes alongside face crops. Report results by lighting, skin tone and group size. Target 60% of decisive votes with the lower 95% confidence bound above 50%.
- [ ] **Check regressions.** Track bright faces, white dresses, deep shadows, difficult casts, group consistency and eye-warning precision. Keep tuning samples separate from the final comparison.
- [ ] **Measure responsiveness.** On a recorded Mac and SSD, target 24 useful previews within 2 seconds, warm next-photo p95 under 80 ms, slider response p95 under 50 ms and settled previews under 400 ms. Measure through screen paint.

### P2 · Finish the connected workflow

- [ ] **Library and metadata.** Run a 100,000-photo search during ingest, with p95 under 300 ms through visible results. Review metadata conflicts before writing. Verify relinking without duplicate catalog entries.
- [ ] **Mac delivery.** Offer the system Share sheet for reviewed, successfully exported files. Then evaluate opt-in Photos export and Shortcuts. Test cancellation, denied permission and duplicate delivery. See the [Mac integration notes](MACOS.md).
- [ ] **Print and accessibility.** Verify wide-gamut output against a color-managed reference. Complete a keyboard-only and VoiceOver pass through import, cull, develop and export at minimum window size.

## Evidence and limits

| Check | Result | What it establishes |
| --- | --- | --- |
| [Library benchmark](BENCHMARKS.md#cross-shoot-photo-search) | 100,000 synthetic rows, slowest reported query p95 115 ms | Warm local API only. Screen paint and concurrent imports are excluded. |
| [Portrait replay](BENCHMARKS.md#portrait-and-wedding-jpeg-replay) | 12 unique public scenes plus 3 duplicates. Both grouped them into 12 sets. AOS flagged all seven wedding scenes for eye review. | Nine settings replayed in one renderer. No blind preference result or proof of superiority. |
| [Backup recovery tests](../engine/tests/test_verified_backup.py) | 14 passed, including 3 injected failures. Retry verified 8 copies of 4 source files in each scenario. | Local temporary folders. Drive failure was simulated. |
| Mac integration baseline | 109 selected Python tests, 21 Rust tests and 11 UI tests passed across the integration passes | Local checks at different revisions. See live CI for current branch status. |
| Finder drop build · 1f49751 | 17 focused browser tests, UI lint, typecheck, unit tests and build passed. Packaged RAW and JPEG checks each verified 4 outputs from 3 frames. | Native listeners registered in the Mac app. Automated drops used simulated events. Physical drag remains open. |

## Change log

| Date | Community revision | Change |
| --- | --- | --- |
| Dec 25, 2026 | [0033653](https://github.com/eyerke/aos-photo-community/commit/0033653) | Confirm backup retry and receipt integrity under three simulated storage failures. |
| Dec 25, 2026 | [1f49751](https://github.com/eyerke/aos-photo-community/commit/1f49751) | Preview a dropped folder before import. Preserve the previous selection after invalid drops. |
| Dec 25, 2026 | [debd3cb](https://github.com/eyerke/aos-photo-community/commit/debd3cb) | Native folder panels and graceful recovery from an occupied engine port. |
| Dec 25, 2026 | [7c1cfe8](https://github.com/eyerke/aos-photo-community/commit/7c1cfe8) | On-device Vision suggestions, Finder reveal and idle-sleep protection. |
| Earlier | [63c2e84](https://github.com/eyerke/aos-photo-community/commit/63c2e84) · [173b0f8](https://github.com/eyerke/aos-photo-community/commit/173b0f8) | Reversible keywords and cross-shoot search. |
| Earlier | [2905a5f](https://github.com/eyerke/aos-photo-community/commit/2905a5f) · [22b6f00](https://github.com/eyerke/aos-photo-community/commit/22b6f00) | Verified backup recovery and restore after batch edits. |

## How to maintain this page

With each substantial change, update the date, add a revision and describe the user-visible result. Record the test scope and the remaining gap. Mark a checklist item complete only when its acceptance test has evidence. Keep client names, local paths, tokens and private photographs out of this public document.
