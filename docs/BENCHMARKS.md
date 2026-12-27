# Benchmarks

Studio—Y Photo runs on the machine in front of you. These numbers come from `scripts/benchmark.py` on the public CC0 sample shoot in `tests/fixtures/raws/sample-shoot`. They are wall-clock measurements, not marketing estimates.

## Backup recovery across an SSD and SD card

December 27, 2026 · Private Mac preview 1.3.34, extracted after ZIP checksum, signature, notarization ticket and Gatekeeper verification. The packaged engine used a temporary library and three public Sony RAWs. The primary folder was on the Mac’s internal APFS SSD and the second folder was on a removable 64 GB exFAT SD card. The test used an isolated 320 MiB exFAT image on the SSD for low space and destination loss.

| Interruption | Observed recovery |
| --- | --- |
| Bounded archive full after 1 MiB of a RAW | The job paused. No verified history entry, published file or partial remained. The physical disks retained free space. |
| Same name and size, different bytes | The conflicting file retained its digest. The job had no receipt. The test moved its conflict aside before retry. |
| Pause 2 MiB into the second RAW on the SSD and SD card | One matched pair remained. No unfinished job received a receipt. Retry reused two files, wrote four and verified all six. |
| Original folder offline, engine killed during primary verification | Restart reported the audit as interrupted and preserved the earlier verified receipt. Rechecking both copies succeeded. Independent SHA-256 reads matched the public sources and all six receipt rows. |
| Rebuild from SD to previously full SSD image | All three missing files were rebuilt from the removable copy. The verifier disconnected the replacement volume during a second audit. The failed audit had no receipt. History remained unchanged. |
| Replacement volume remounted at a new path | The audit passed and independent hashes matched all three originals, both physical copies and the rebuilt set. The original receipt remained intact. |

macOS declined the initial attempt to unmount the actual SD card. No forced ejection was attempted. The card stayed mounted. The first cleanup encountered a hidden AppleDouble companion that disappeared with its photo. Removed the remaining test files, corrected cleanup and confirmed the repeated run removed its test folder. The remaining hardware check is loss and return of a physical backup device during verification. Sudden power loss and cable removal remain untested.

To repeat with a spare writable device, run the following from the checkout. The command creates a temporary folder on the specified device and deletes that folder afterward. It never fills or unmounts the supplied physical volume. Confirm the two paths are on separate hardware before interpreting the results. Different volume IDs alone cannot establish hardware independence.

```sh
engine/.venv/bin/python scripts/verify-mac-rebuild.py "/path/to/Studio—Y Photo.app" --media "/Volumes/Spare"
```

The separate `--disconnect` regression also passed on the same package with three virtual volumes, three public RAWs and one XMP. All eight hashes matched after remount. The targeted backup, cleanup and delivery recovery suite passed 48 tests with one test-client deprecation warning.

## Card-free recovery on macOS

Run `engine/.venv/bin/python scripts/verify-mac-rebuild.py "/path/to/Studio—Y Photo.app"` on a Mac with space for three temporary 320 MiB sparse images. The script uses the packaged engine, a temporary library, the three public Sony RAWs and one test XMP. It terminates only its own test engine. All images are detached after use.

Two local runs passed on `b19d769` and a third passed on `8d73082` after the folder display update. With the source path offline and the original exFAT archive detached, the APFS survivor was remounted at a new path. A same-size XMP conflict stopped recovery before any RAW was written. Filling the new exFAT destination after review blocked confirmation. Terminating a running rebuild and reopening the library left the interrupted job paused and out of verified history. A fresh review restored three RAWs, preserved the existing XMP timestamp and left the original receipt unchanged. After another remount, an independent SHA-256 read matched all eight files against the initial inputs.

On build `fbab43a`, append `--disconnect` to the command above with [the extended script](../scripts/verify-mac-rebuild.py). Two runs filled the temporary exFAT volume after 1 MiB of the first RAW had been written. The worker paused without leaving a published file, partial file or verified receipt. After space was released the copy succeeded. The script also suspended its own engine after primary verification started, detached the idle second image without force, then resumed the worker. The audit paused, history stayed unchanged and the interrupted job had no receipt. A new audit after remount matched eight independent hashes. Import handoff checks passed for the original primary, survivor and rechecked primary. The timing probes fail if they miss the operation.

This covers an engine stop during a running job. It does not establish the exact interruption point, sudden power loss, USB disconnect behavior or independent physical disks.

## Run browser checks against a packaged Mac build

After installing the development dependencies and Playwright browsers, run the following from the checkout.

```bash
engine/.venv/bin/python scripts/verify-studio.py --app "/path/to/Studio—Y Photo.app" backup.spec.ts keyboard.spec.ts
```

For sidebar, search, appearance and adjustment tests, use a separate library with one edited shoot. This mode imports disposable copies of the public RAW samples and waits for editing to finish before starting the tests.

```bash
engine/.venv/bin/python scripts/verify-studio.py --app "/path/to/Studio—Y Photo.app" --library
```

The runner serves the compiled UI from the bundle over loopback and starts the bundled engine with a temporary home and library. Omit the spec names for the full studio suite. Omit `--app` and its path to use the source checkout. On `8d73082`, eight checks passed in 34.2 seconds across Chromium and WebKit. Both tested backup recovery, keyboard delivery, burst navigation and restoration of blind review votes. Running the same command with `shoots.spec.ts shortlist.spec.ts` instead gave another 22 passes in 1.1 minutes. These used four staged shoots from the same three RAWs. They confirm that manual ratings and renders survive Undo cull, shortlists persist and eye warnings stay distinct. Independent photographer labels are still required to assess selection quality. Finder, VoiceOver and native panels still need direct checks in the desktop shell.

The [GitHub Mac artifact for 487989d](https://github.com/eyerke/aos-photo-community/actions/runs/51937459932) passed the same eight browser checks in 40.6 seconds after download and read-only mounting on a separate Apple Silicon host. Its DMG SHA-256 was `18ba78babae82fefc6eb49f44913c8a5a3637b528f3434cb696ee798fb790e77`. The local `48e4a1e` build subsequently passed all 76 packaged checks in 3.3 minutes. Neither run proves clean installation or upgrade through Finder.

## Photographer panels

Freeze the cohort, group shots by their actual shoot, identify source face regions and set the number of reviewers before looking at results. Supply one independent reviewer per assigned folder. For a single reviewer the original command and output layout still work.

```bash
python scripts/blind-review.py candidate-jpegs reference-jpegs panel \
  --cohort cohort.json --shoots shoots.json --faces faces.json --reviewers 3
python scripts/score-review.py panel/key.json reviewer-1.json reviewer-2.json reviewer-3.json
```

Give each reviewer only their own `Review-01`, `Review-02` or `Review-03` folder. Keep `key.json` private. Each folder has an independent session, randomized order and balanced side assignment. Reviewers can save and reload progress. The scorer accepts ballots in any order and rejects duplicate sessions, missing sessions and votes from another panel. Session IDs cannot establish who voted or whether reviewers worked independently.

Each scene and each face gets one consensus outcome. A majority requires more than half of all assigned reviewers to agree. A fully voted split counts as a nondecisive tie. The panel report identifies splits separately, records vote counts for disagreements and shows totals per reviewer. A missing vote leaves that item incomplete even when the majority is known. Failed renders stay in the denominator. Missing scene or face votes and render failures suppress the panel's shoot interval. The reported interval counts decisive shoots once each. Its interpretation requires independent shoots. The face and lighting breakdowns are descriptive.

On December 26, three simulated reviewers used two WebKit sessions and one Chromium session on 80 existing public AOS and Imagen render pairs with 100 source face regions. The smoke test checked 480 PNG hashes, saved 240 scene votes and 300 face votes through the viewer, and recovered all four programmed scene outcomes 20 times each. It found all 100 programmed face disagreements. The 20 grouping IDs were artificial. This is interface and scoring evidence only. No photographer judgments or new competitive results were obtained.

## Profile and parametric curve protection

On `48e4a1e`, the packaged reader detected a creative profile, a changed camera profile, a shadow adjustment, the midtone split, texture, crop, a blue point curve and a local adjustment. The [Adobe SDK test](#adobe-xmpcore-round-trip) also generated an external edit with seven parametric values and a sample profile name and digest. Apple ImageIO and Adobe XMPCore recovered those fields and the nested mask after an IPTC retry.

Removing just the mask in a disposable Adobe packet allowed four isolated checks. Each change to the profile name, digest, shadow amount or midtone split returned HTTP 409 on an attempted guarded write. Catalog and sidecar bytes stayed unchanged. A matching record allowed one write. ExifTool confirmed the saved camera profile, digest and split. All three RAW hashes remained unchanged. These checks used generated catalog records and a sample profile identifier. They cannot verify Lightroom rendering, actual profile files or ratings displayed in Bridge.

## Reproduce

From a checkout, after `./setup.sh`:

```bash
./engine/.venv/bin/python scripts/benchmark.py --markdown
./engine/.venv/bin/python scripts/benchmark.py --json
```

Scale the same three CC0 files with hard links:

```bash
./engine/.venv/bin/python scripts/benchmark.py --json --synthetic-batch 12
```

Apple Silicon, one line, after setup:

```bash
./engine/.venv/bin/python scripts/benchmark.py --markdown | tee benchmarks-apple-silicon.md
```

That Mac run is the number to quote for M1, M2, M3, or M4. The table below is **not** an Apple Silicon measurement.

## Measured on this CPU Linux VM

Host: Linux x86_64, 4 logical CPUs, 15.63 GiB RAM, Python 3.12.3. Render backend: rawpy / LibRaw. PyTorch is not installed. CUDA is unavailable. OpenCV 4.14.0 reports 4 threads. ONNX Runtime providers on this host: AzureExecutionProvider, CPUExecutionProvider.

Command: `./engine/.venv/bin/python scripts/benchmark.py --markdown`

```
# Studio—Y Photo benchmark

Host: **CPU Linux VM (x86_64, 4 logical CPUs)**
Frames: **3**
Peak RSS: **5861.14 MB**

| Stage | Frames | Wall (ms) | ms/frame | frames/sec |
| --- | ---: | ---: | ---: | ---: |
| cold_start_health | — | 608.234 | — | — |
| raw_decode_thumbnail | 3 | 2051.468 | 683.823 | 1.4624 |
| ai_cull | 3 | 226.15 | 75.383 | 13.2656 |
| ai_edit_preview | 3 | 6946.225 | 2315.408 | 0.4319 |
| fullres_jpeg_xmp | 3 | 65534.383 | 21844.794 | 0.0458 |

Cold start is process spawn until `GET /health` returns ok. Other stages run against a live localhost engine.
These numbers are from the machine that ran the script. They are not Apple Silicon measurements unless the host line says so.

- Measured on the machine that ran scripts/benchmark.py.
- Sample RAWs are the public CC0 files in tests/fixtures/raws/sample-shoot.
- Import is setup for cull/edit/export and is not listed as its own scored stage.
- This host is a CPU Linux VM. Apple Silicon numbers need a Mac run of the same command.
```

| Stage | What it times |
| --- | --- |
| `cold_start_health` | Fresh engine process until `GET /health` returns ok. Median of 3 runs. |
| `raw_decode_thumbnail` | Metadata decode, embedded JPEG extract, orient, and 1024 px display thumbnail. |
| `ai_cull` | Cull ranker plus blur, eye, and duplicate checks on the imported shoot. |
| `ai_edit_preview` | Slider inference, then a developed sRGB screen preview for every frame. |
| `fullres_jpeg_xmp` | Full-resolution JPEG export and XMP sidecar write. |
| Peak RSS | Highest resident set of the engine process during the run, in MB. Full-res 42 MP decode is the memory peak. |

The three sample files are two Sony A7 III compressed ARWs and one A7R II 12-bit compressed ARW. Full-res export of the 42 MP body dominates wall time and memory on this 4-core VM.

## Why Studio—Y Photo vs. cloud AI editors

| | Studio—Y Photo | Typical cloud per-photo editor |
| --- | --- | --- |
| Price | **$0.00 / photo**, unlimited, local | About **$0.05 / photo** (example hosted rate) |
| Upload | **0**. Files stay on disk | Upload every RAW, then wait |
| Privacy | **100% offline RAW**. No catalog leaves the machine | RAWs sit on someone else's servers |
| Network | Works with the radio off | Needs a connection for every batch |
| Hardware | Uses the CPU you already own. Apple Silicon can use Core Image when the Mac extra is installed | Bound to the vendor's queue |

A 2,000-frame wedding at $0.05 / photo is $100 before revisions. The same shoot in Studio—Y Photo is $0.00 and never uploaded.

## Hardware helper

`engine/aos_photo/perf.py` reports CPU count, Apple Silicon, optional PyTorch MPS / CUDA, OpenCV thread count, ONNX Runtime providers, and recommended worker pools for RAW decode, thumbnails, and batch export. Importing it does not change thread counts or environment variables.

```bash
cd engine && .venv/bin/python -m pytest tests/test_perf.py -q
```

## Portrait and wedding JPEG replay

Use two flat directories containing public JPEGs with identical filenames. The second directory must contain copies with Imagen edits embedded in XMP. ExifTool checks matching JPEG image streams. The comparison runs locally in a temporary library and writes previews and metrics to a new output directory. Keep the Mac Vision bridge installed during replay to reproduce face detection.

```bash
engine/.venv/bin/python scripts/compare-portraits.py "$ORIGINALS" "$IMAGEN" "$NEW_OUTPUT"
engine/.venv/bin/python scripts/verify-mac-delivery.py "$APP" --jpeg-folder "$ORIGINALS" --frames 15
```

The December 24, 2026 tuning set contained seven public wedding scenes from Wikimedia Commons, five NASA portraits and three exact duplicates. Both apps formed the same 12 groups. AOS marked all seven unique wedding frames for eye review. This conservative behavior adds review work. No photographer supplied ground-truth ratings.

The replay uses AOS at 960 px for both the personal preset and Imagen True Tone Portrait JPEG. It applies exposure, contrast, highlights, shadows, whites, blacks, clarity, vibrance and saturation. It excludes white balance, curves, HSL, masks, geometry and profile differences. The following figures average the first file for each distinct JPEG stream with equal weight, before encoding previews.

| Measure | Source | AOS | Imagen settings |
| --- | ---: | ---: | ---: |
| Luma above 0.985 | 0.494% | 0.011% | 0.186% |
| Luma below 0.015 | 1.765% | 1.100% | 1.234% |
| Main face luma | 0.538 | 0.588 | 0.637 |

Luma uses encoded RGB weighted by 0.2126, 0.7152 and 0.0722. Face regions use the central 68% of each main face box detected on the source. Take the median within each region and then the median across main faces. Near-endpoint counts cannot establish recovered texture. Higher face luma alone cannot establish preferred exposure.

For a release comparison, use independent RAW shoots, include near-duplicate bursts and mixed lighting, and collect blinded photographer ratings of native renders and keeper decisions. Keep this tuning set separate.

## Review response benchmark

Run `engine/.venv/bin/python scripts/benchmark-review.py` from the repository root. This creates a temporary library, imports the three public sample RAWs and repeats their metadata with synthetic filenames, decisions and face records. Both routes use the same database. The harness checks order and every returned review field against the general route. It warms each endpoint once, then alternates the order for three measured requests per endpoint. The numbers include database reads and response serialization in the local test client. They exclude browser, disk image decode and network transfer.

One Apple M5 Pro run with 64 GiB of memory and OMP_NUM_THREADS=1 produced these medians. Other tests were running on the machine.

| Rows | General response | Review response | General bytes | Review bytes |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 10.6 ms | 3.2 ms | 179,361 | 97,939 |
| 3,000 | 253.4 ms | 47.7 ms | 5,400,852 | 2,952,962 |
| 10,000 | 871.3 ms | 169.5 ms | 18,035,011 | 9,872,789 |

The grid still requests an entire projected list. A separate local WebKit smoke test used the production UI, packaged engine and repeated thumbnails from the same three source images. At 1440 × 900, nine tiles intersected the initial viewport. On eight new pages per size the nine previews were ready after 270–424 ms for 100 rows, 222–3,188 ms for 3,000 rows and 288–606 ms for 10,000 rows. Two 3,000-row trials exceeded three seconds. Investigate startup variance before setting a latency guarantee. This does not measure a card of unique RAWs.

## Cross-shoot photo search

Run `python scripts/benchmark-finder.py` with the engine environment. The script creates an isolated temporary SQLite catalog with 100 shoots of 1,000 synthetic rows each. Half have two personal keywords. Each scenario has one warm-up and 20 timed requests through FastAPI TestClient. Timing includes authentication, the catalog query, response serialization and JSON parsing. The p95 uses the nearest rank. Results below are a local Apple Silicon run.

| Query | Matches | Median | p95 |
| --- | ---: | ---: | ---: |
| Opening page | 100,000 | 6.7 ms | 7.9 ms |
| Single filename | 1 | 78.3 ms | 93.5 ms |
| Keyword and lens, offset 96,000 | 100,000 | 100.2 ms | 110.7 ms |
| Personal keyword phrase | 50,000 | 94.7 ms | 115.0 ms |
| Absent term | 0 | 75.3 ms | 82.3 ms |
| Five-star picks | 16,666 | 7.6 ms | 9.2 ms |

This measures warm local API latency. The synthetic rows use short repeated fields. Real catalogs vary in keyword length and disk performance. Free-text substring matching scans indexed metadata. Index creation, typing delay, preview decoding, network transport, browser paint and concurrent imports are outside this measurement.

## December 25 release checks

### Event integrity

Run `python scripts/event-drill.py` from the repository with engine dependencies and ExifTool installed. The drill creates an isolated temporary catalog, generates 3,000 low-resolution JPEG files labeled as two cameras and selects 400 by deterministic index. Use `--frames 24 --picks 6` for a quick check. Each phase starts another Python process.

On Apple Silicon, all 3,000 imported, 400 manual five-star picks persisted, 400 were developed, ten received a settings transfer and ten staged XMP files contained the expected exposure. All 400 delivered JPEG files decoded with ICC profiles. The first 200 output hashes still matched after the second 200 exported. All source hashes matched. This measures normal restart integrity. It leaves abrupt interruption, RAW throughput, human selection quality and realistic sensor data untested.

### Forced restart checks

Run `python scripts/verify-export-restart.py "/path/to/Studio—Y Photo.app/Contents/Resources"` with the repository's three public RAW fixtures. This starts a separate packaged engine in a temporary library and stops only its own children. On Mac build 0190bf2 the first stop followed one JPEG and the second followed two. Resuming twice produced all six expected print and web filenames. The six decoded, the Share list matched, and each duplicate resume request returned HTTP 409. Previously saved outputs retained their file identity, modification time and SHA-256 digest. Original hashes matched.

For a synthetic event, use `python scripts/event-drill.py --interrupt`. A quick run with `--frames 24 --picks 12` preserved six ratings, rolled back an interrupted ten-target transfer, verified ten synced XMP sidecars after retry and preserved six previously published JPEGs. The process exits inside the write transaction for sync and immediately after atomic publication for delivery. The regular drill still uses two separate exports.

The earlier JPEG-only interrupted run on December 25 used 3,000 generated JPEGs and 400 picks. Seven processes exercised three abrupt exits. After review, all 200 committed ratings were present. After the second exit, all ten targets matched their pre-sync records with no spurious undo entry. Retry produced ten expected XMP files and an undo record. After the third exit, delivery resumed at 200 of 400. The original 200 JPEGs retained their hashes, inodes and modification times. All 400 expected numbered JPEGs decoded with ICC profiles and the original 3,000 hashes matched. The camera labels and photos were synthetic. These results measure integrity only.

The updated interrupted drill writes paired JPEG and XMP files. After three forced exits on 3,000 generated images the pre-crash 200 JPEGs and 199 sidecars retained their hashes, inodes and modification times. Resume filled the orphaned JPEG’s sidecar and completed all 400 pairs. The drill checked filenames, prediction IDs, five stars and picks on every XMP, exposure on the source and ten sync targets, every JPEG decode and ICC profile, and all original hashes. The 16-frame, 12-pick quick check also passed. No real event, photographer labels or physical drive failure were involved.

The app checks device, inode, size and modification time before reuse. The test scripts additionally compare hashes. Recovery currently targets POSIX process termination and the latest export for a matching selection. A stop during staging can leave hidden temporary files. These checks do not test power loss, external-drive failure or independent edit quality.

### Public two-camera event recovery

Use the M1 folder from N.H. Wanigasingha’s [VolliQ v2](https://www.kaggle.com/datasets/nhwanigasingha/volliq-multiangle-volleyball-dataset) for this local evaluation. The [dataset paper](https://pmc.ncbi.nlm.nih.gov/articles/PMC13832540/) describes synchronized angles. These are video-derived JPEGs from one volleyball match. The camera identity comes from the angle directory. The dataset metadata lists [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The repository includes no match media or rendered derivatives.

```sh
python scripts/event-drill.py --interrupt --volliq /path/to/volliq/M1 --receipt event.json
```

The brief uses 15 blocks of 100 consecutive frames per angle. [The script](../scripts/event-drill.py) pins the starting indices and checks the SHA-256 digest of the relative paths, individual file hashes and ordered selection before import. Each of the 1,500 filenames appears once in AN01 and once in AN02. Review alternates cameras at positions 0 and 7 in each group of 15 timestamps across the combined timeline, for 200 photos per camera. Export numbering follows catalog order. Run against an extracted dataset and choose an unused receipt filename outside the source. The script stages copies in a temporary directory and never opens the source for writing.

The receipt contains relative names, original and output hashes, review order, sync targets and prediction IDs. Replaying each source through the same development pipeline outside the delivery queue checks routing and pixel identity. It cannot establish visual quality. CI exercises a smaller generated version with `--interrupt --paired-names --frames 24 --picks 12` and needs no dataset.

On December 26, 2026 the local Mac ran seven engine processes on 3,000 distinct 1920 × 1080 JPEGs. The combined manifest digest was `180b8e3f26a94875ad350af87d719d619a68410d0f9f63d7c36d6af276856497`. Phase times below are rounded to whole seconds and include test overhead. Other local tests ran concurrently.

| Phase | Seconds | Result |
| --- | ---: | --- |
| Import and first forced exit | 461 | 3,000 imported, 200 ratings committed |
| Reopen review | 1 | 200 recovered, 400 total selections, 2,600 untouched |
| Develop | 106 | Predictions for exactly the 400 selected photos |
| Interrupt sync and retry | 1 + 3 | All ten prior settings records restored, no stray undo entry, ten sidecars at +0.35 EV after retry |
| Interrupt delivery | 79 | 200 JPEGs published, 199 companions saved |
| Recover and verify | 158 | All 399 files retained their hashes, inodes and modification times. All 400 pairs completed. |

The helper reported interruption at 50% and completion at 100%. All 400 numbered sidecars matched their prediction IDs, ratings and picks. All 400 JPEGs matched the individually replayed pixels. ExifTool independently confirmed sRGB profiles, dimensions, ratings, picks and the ten synced exposure values. Both the staged and source hashes matched for every frame. This verifies process recovery on one computer. It does not measure wedding shot selection, an external drive failure or power loss.

### Import and interactive search

Three timed runs over the same 24 generated JPEGs returned identical metadata. Median time for separate ExifTool calls was 1.105 seconds versus 0.062 seconds in one batch. This isolates metadata extraction. Model inference and image decoding still take time.

During a separate 3,000-JPEG import, a WebKit test entered 20 distinct precise filenames after one warm-up in a 100,000-row synthetic catalog. Each result used a shared small preview. Timing ran from dispatch of the input event through the next animation frame after the correct caption and ready thumbnail appeared. This approximates visible response. The test used a local preview server and included the input delay.

| Search build | Median | p95 |
| --- | ---: | ---: |
| Previous 150 ms delay | 282 ms | 316 ms |
| New 65 ms delay for longer terms | 231 ms | 309 ms |
| Repeat with the shorter delay | 199 ms | 223 ms |

**December 25 follow-up, f270025.** On this Apple Silicon Mac, 100,000 synthetic catalog entries referenced three public JPEGs reused in rotation. WebKit entered 20 queries per run after one warm-up. Timing ended on the animation frame after the expected first caption and a ready thumbnail appeared. A separate import of 3,000 generated 320 × 216 JPEGs was running at the end of each measured run below. Each query was entered in one input event. This measures a local preview server, including debounce and image fetching. It excludes keyboard typing time and full grid completion.

| Query during import | Median per run | p95 per run |
| --- | --- | --- |
| Complete filename, e.g. DSC_07919.ARW | 82, 82, 82 ms | 83, 84, 98 ms |
| Private keywords plus filename prefix, e.g. Family formals DSC_98 | 257, 250 ms | 281, 272 ms |
| Three characters, e.g. _98, before shortening the delay | 336 ms | 349 ms |
| Three characters after shortening the delay | 242 ms | 266 ms |

A second three-character run finished after import completed and measured 257 ms p95. Earlier tests used a different preview set and system load. These samples clear the 300 ms threshold for the revised cases. Repeat with distinct camera previews, very short text, continuous typing and cold storage before treating the threshold as a general guarantee.

The [authenticated API benchmark](../scripts/benchmark-finder.py) measured 44.1 ms p95 for a precise filename and 103.0 ms for a keyword plus lens at offset 96,000. SQLite now prefilters long digit sequences before invoking Unicode matching. Escaped JSON keywords still receive the full match check.

The packaged engine also reopened the generated 3,000-frame catalog. WebKit at 1440 × 900 took 291 ms from navigation to the first animation frame after 24 thumbnails were ready, including changing from three to six columns. The default three-column grid did not mount 24 thumbnails at once. This was a warm test with precomputed previews, including offscreen rows. At 2560 × 1600, after one warm-up, 20 alternating arrow-key exposure steps on one developed frame gave p95 of 14 ms to observe a changed slider value and 48 ms to the first animation frame after a replacement image loaded. These small JPEG timings do not establish RAW responsiveness.

### Portrait and wedding regressions

The culling check used 64 previously evaluated public photographs and 16 copy or blur variants. Both current AOS and saved Imagen groups agreed with the constructed pairing for all 3,160 pair comparisons. AOS picked one in 16 of 16 paired groups. The stored Imagen ratings indicated one in 14 of 16. Neither selected the blurred variant. Total selections were 64 and 14 respectively using AOS picks and nonzero Imagen ratings. Different selection counts and missing photographer labels prevent a quality ranking.

A separate comparison rendered 24 portraits and 24 wedding scenes in AOS and matched them with existing Adobe Camera Raw renders of Imagen edits. The reference files came from a previous public-sample run. No new cloud project ran. On 59 detected main faces, fixed cheek regions averaged per photograph gave a mean absolute lightness gap of 4.34 L* and mean a*b* distance of 3.26. The mean per-image share of sampled pixels with a channel at 254 or higher was 0.12% in AOS and 2.34% in the references. A lower peak share does not prove more texture or a preferred result. The wedding subset averaged 58.66 L* in AOS and 60.38 L* in the reference. Review darker faces and casts before changing defaults.

### Masked local review

Use matching JPEG filenames and display dimensions. The builder applies orientation, converts embedded profiles to sRGB and makes lossless PNG review copies with a common profile. Untagged inputs are assumed to be sRGB. Software names, filenames and other source metadata stay out of the review copies. Retain original renders separately for pixel analysis and keep the answer key away from reviewers. Recognizable edits or visible watermarks can still identify a system.

```sh
python scripts/blind-review.py candidate-jpegs reference-jpegs new-output
python scripts/score-review.py new-output/key.json votes.json
```

Open `new-output/Review/index.html` locally. Keep the key separate. Choose A, B, Tie or Neither usable. A, B, T and N are keyboard shortcuts. Left and right revisit pairs. Toggle Compare detail for linked zoom. Save votes downloads a JSON ballot. File-page storage varies by browser, so save before closing. Confirm the session matches when scoring. The report keeps missing and unusable votes visible. Its Wilson interval describes decisive votes under independent sampling. Repeated people and related frames require shoot-level analysis before drawing competitive conclusions.

### Moving a shoot between volumes

Run `python scripts/verify-mac-relink.py` on macOS with the public RAW samples. The script creates two 320 MiB sparse images, mounts each in a temporary folder and ejects its own images. The three originals are copies of the repository fixtures. The drill paused at the start of copy and before verification of each destination, then verified all six copies. Detaching the exFAT destination after the folder check blocked catalog changes. After remount, all six copies were reused and the same shoot reconnected to exFAT with its rating, IDs and original hashes intact. The checksum inventory excludes macOS AppleDouble metadata. Both images used one physical SSD.

### Checking saved backup receipts

December 25, 2026 · 3d4a94f. The [Mac volume drill](../scripts/verify-mac-relink.py) also saved a receipt, detached the exFAT image and mounted it at a new path. With the original source path absent, the engine verified three public RAW files on each volume against the earlier receipt. A separate local test replaced the first copy while publishing the second. Keeping the original verification stamp through the final check caught the replacement.

The [backup tests](../engine/tests/test_verified_backup.py) cover unrelated files, changed bytes with the same file size, missing files, symbolic links and a hard link masquerading as a second copy. The history test inserts another receipt between page requests and checks for missing or repeated results. The [browser test](../tests/e2e/backup.spec.ts) selects an older receipt, relocates the second folder, checks failure and recovery, and opens the primary only after both copies match.

In a separate restart test, the packaged Apple Silicon engine saved six records for three public RAWs, closed and reopened the same local library after both the source and second destination were moved. The original receipt remained in History. The audit read the two backup folders and marked all six records as existing. A separate SHA-256 comparison against the moved originals confirmed all six matches. A 96 MiB exFAT disk image also rejected a write when full. After releasing the test allocation, all eight copies of four generated files verified and a remount reused all eight.

These checks exercise local folders and mounted disk images. A cable pull, controller failure or power loss on independent physical devices can still behave differently.

### Public JPEG interaction timings

Apple M5 Pro, internal SSD, frozen engine, production UI in local WebKit. Each run used the same 48 previously evaluated public photographs. At 1440 × 900, navigation through the first animation frame with 24 loaded thumbnails, including a change to a denser grid, took 2,527 ms before the change, 569 ms after, and 435 ms on a fresh import after the change. The default grid mounts fewer than 24 thumbnails. Results include the layout change. The edited grid now reads the existing editor JPEG where available.

After four warm-up transitions, p95 over 20 left/right steps between two photos fell from 107 ms to 51 and 47 ms. The fresh import measured 63 ms. At 2560 × 1600, 20 exposure steps after one warm-up measured p95 12 ms to a changed slider value and 179 ms to the first animation frame after a replacement image loaded. Animation-frame callbacks approximate readiness. They do not measure display scanout, uncached RAW development or sustained navigation through a full wedding.

### Evaluation safeguards

Pass `--cohort expected.json --faces faces.json` to [blind-review.py](../scripts/blind-review.py) to include a frozen JSON array of unique JPEG names and optional source coordinates. The face file maps each filename to an object with a faces array. Each main face uses a normalized bbox array in x, y, width, height order. Press F to center the same region on both photos. Voting on a face advances to the next person and then returns to the scene. A face vote never replaces a scene vote. Finish unrated faces with **Next unrated**. Optional photographer-provided lighting, skin_tone and group_size strings on each source entry support descriptive breakdowns. No skin labels are inferred. The score reports scene and face results separately and computes no confidence interval from correlated faces. Only coordinates enter the review page. The private key tracks unreadable, missing and dimension-mismatched pairs. Review these failures alongside the ballot. The 48 public pairs in this pass had no failed renders. WebKit completed a mock ballot. No human preference is inferred.

Use `python scripts/score-culling.py labels.json candidate.json reference.json` after a photographer labels the complete set without seeing the system picks. Both selection files are JSON lists of unique photo IDs with the same count. The labels file is a JSON array of rows containing id and label (must, acceptable or reject). Add a moment name to each possible frame of an essential moment. A rejected frame cannot satisfy that moment. The report lists false keeps, missed must-keep IDs and uncovered moments. The historical 64 versus 14 selections are ineligible for this comparison.

### ColorSync and keyboard checks

Run `python scripts/verify-mac-color.py` on a Mac with the system Display P3 and sRGB profiles. The script sends a 17 × 17 × 17 RGB cube through the AOS input conversion and tagged 16-bit sRGB TIFF writer, then compares it with a separate macOS ColorSync conversion using sips. Across 4,913 swatches the largest channel difference in 8-bit levels was zero at the median, one at p95 and one at maximum. This is a P3 input to sRGB output check. The source passes through an 8-bit display conversion. It does not establish a 16-bit wide-gamut working space, soft proof accuracy or print fidelity on paper.

The [keyboard journey](../tests/e2e/keyboard.spec.ts) at 1100 × 720 uses keyboard navigation and activation from sample import through a five-star rating, AI edit, exposure adjustment, export and Escape. It checks return focus to the export button. Chromium used Tab and WebKit used Option-Tab for controls. The [reconnection test](../tests/e2e/reconnect.spec.ts) also checks focus after closing the dialog. These are browser tests. Native dialogs, system keyboard preferences and spoken VoiceOver output need their own pass.


### Public JPEG field test

The December 25 local field test used 230 JPEGs from Wikimedia Commons collections, 149 from wedding categories and 81 from portrait categories. A frozen manifest retained source URLs, attribution, image sizes and SHA-256 hashes outside the repository. The selection excluded source URLs from four previous sample lists and duplicate decoded images within this batch. Category membership does not establish subject matter or an independent wedding brief.

The first run imported every file and stopped in culling. There were 222 files without capture time, four local timestamps and four with explicit offsets. Culling now compares explicit offsets in UTC and keeps unknown clock offsets separate. It no longer guesses that malformed timestamps qualify for blink swaps. The rebuilt engine completed culling and edits in 103.21 seconds and finished 230 JPEG and XMP pairs in 175.16 seconds total. The verifier matched every source hash, output name, prediction ID, rating and pick, and decoded every tagged JPEG. This timing is from the first successful run on the local Mac.

The default burst rule kept every frame in this mostly unrelated set. That is weak evidence for actual selection quality. A fixed-size shortlist and photographer decisions are required to score it. Of the first 101 partial-eye alerts, 92 were cases with missing measurements, distant subjects or profiles. The detector previously gave those faces an intermediate score of 0.5. The revised run classified 92 as uncertain, retained nine partial and seven closed warnings, and preserved all 230 ratings. The other states were 99 open and 23 without detected faces. These are detector outputs. Eye-warning precision requires labels.

On build 23b4131, rerunning culling, editing and paired delivery on the imported set completed in 170.34 seconds with zero skips. This excludes initial ingest. All 230 source hashes, JPEGs, sidecars, IDs and decisions verified. A separate fixed-count selection after delivery returned exactly 100 photos. The shortlist included 63 open, 28 uncertain, four with no detected faces, three partial warnings and two closed-eye warnings. No photographer has scored this shortlist. The input pool lacks a unified event sequence.

AOS saved 867,966,079 bytes of JPEG intermediate files versus 3,471,775,996 before. Across the two frozen engine runs all 230 reconstructed float-array hashes and every decoded output JPEG matched. A separate Python-environment decode differed from the frozen engine by two channel samples on one photo. Comparing the old and new cache algorithms inside that same environment gave identical arrays for every file. Cache savings exclude photos, exports, thumbnails and rendered previews.

The portrait regression screen sampled two normalized cheek ellipses per main face, centered at 30.5% and 69.5% across and 61.5% down each face box, with radii 10.5% and 8.7% of box width and height. It required at least ten pixels. In 400 usable face samples from 207 photos including 73 groups, the average share with any channel at or above 254 went from 1.87% in source to 0.46% in output. Eight samples across five photos increased by more than two percentage points. Review those cases for lost color detail. This is a diagnostic threshold and cannot establish skin accuracy, preferred brightness or lost texture by itself.

### Compare multiple shoots

Freeze a unique filename for every photo before creating the review. For culling, include a private `shoot` string on every manifest entry. The decoder gets it from the key. The scorer requires equal, positive delivery counts **within each shoot**. Two weddings can each use the label “rings” without one covering the other. The report lists missed moments, recall and false keeps by shoot.

For editing, add `--shoots shoots.json` alongside `--cohort` when building the masked review. Map each filename, including failed renders, to a private shoot ID. This mapping stays in the key. The ordinary share still weights every decisive scene. The additional `by_shoot` result gives one vote to the side with more scene wins in each shoot. Equal win counts are ties unless every scene was unusable. Face votes stay separate. A missing scene vote or failed render marks that shoot incomplete and suppresses the overall interval. With complete grouped ballots the Wilson interval applies only to decisive shoots. Sampling must still justify treating those shoots as independent.

The culling report gives the candidate minus reference count in `false_keep_delta`. A positive value means more rejected deliveries. Check `recall_at_least_99_percent` and `zero_missed_moments` for each shoot as well as the total. Null means there were no must-keeps or no required moments to measure, respectively. A regression test with 99 must-keeps in one shoot and one in another reaches 99% overall while missing the entire smaller shoot.

The editing report withholds intervals until every expected scene and face has a vote and every render succeeded. Use top-level `complete` for all ballots. The nested `by_shoot.complete` describes scene coverage only. With shoot IDs, `shoot_thresholds` checks the 60% decisive shoot share and whether the lower Wilson bound exceeds 50%. Both fields are null without complete data or decisive shoots. These numerical checks cannot establish that the sample is independent, the voters are photographers or the two renderers are comparable.

In a synthetic regression case a six-photo burst favored one system and two separate shoots favored the other. The first system won six of eight photos and one of three shoots. This checks the scoring method only.

### Two-wedding review cohort

The frozen manifest SHA-256 is `1207b1a9a22e87f1960ccf6ac094a7268305a53a0747bb793eb43b05abc439b4`. Preserve the local manifest, source credits and private mapping separately from the reviewer directory. No system scores were used for sampling.

- [Tamale, OJjnr](https://commons.wikimedia.org/wiki/Category:Christian_Wedding_in_Tamale_in_2021) · CC BY-SA 4.0. Keep all 200 full-size frames with a 6,016-pixel long edge. Exclude 50 smaller versions sharing capture times.
- [Kathmandu, Sylvain Kalache](https://commons.wikimedia.org/wiki/Category:Sabin_%26_Ruchi_wedding,_Kathmandu) · CC BY 2.0. From 112 originals, include all eight frames with a neighbor within three seconds. For the rest of each of the three days, split the chronological list into eight equal intervals and take each midpoint rounded down, for another 24 frames.
- Sort each shoot by original camera time including subseconds and break ties with source SHA-1. Start a new sequence at every gap above three seconds. The 232 frames contain 109 singles and 47 sequences with 123 photos. Timing is a navigation proxy. It establishes neither shared content nor essential moments.
- With these timing groups supplied as burst IDs and no eye alternatives, the old comparison fallback stayed in the sequence on 72/115 and 4/8 eligible photos. The updated Mac helper stayed in it on 115/115 and 8/8. This isolates navigation logic. It does not test automatic grouping, blink detection or AI selection.
- Keep all photos unscored until a photographer finishes the independent review. Verify coverage of group shots, distracting blinks and required moments from actual labels. Report insufficient coverage separately. The source galleries were already curated, so a future trial also needs an unculled shoot. Use equal delivery counts per shoot and keep both entire shoots out of training.

### Label a culling set

Prepare a JSON object whose keys are JPEG filenames in review order and whose values contain a sha256 field with the source file digest. Keep burst alternatives adjacent. Use a new output folder. The tool rejects changed or missing originals and creates numbered, metadata-free review PNGs with small filmstrip thumbnails. Add `--compact` to strip source tags with ExifTool and retain the original JPEG image data, orientation and ICC profile. This mode checks the normalized RGB hash of each review copy before delivery. Use the PNG default when profiles themselves might identify the source. Provide a `shoot` ID on every row and an optional `group` ID for each run of adjacent alternatives. Only numeric ordinals enter the page. Provide the reviewer only the Review directory and a brief. Keep the key, system selections and credits separate during labeling.

```sh
python scripts/label-culling.py build public-jpegs manifest.json new-kit
python scripts/label-culling.py decode new-kit/key.json ballot.json > labels.json
python scripts/score-culling.py labels.json candidate.json reference.json --warnings warnings.json
```

Open Review/index.html locally. Choose eye status with O, B or U for clear, distracting blink or unsure. Press 1, 2 or 3 for must keep, usable or reject. C compares a neighbor from the same shoot, favoring the same consecutive group. The left photo receives the decisions. Click **Review this** to switch. Z toggles actual pixels and dragging pans both photos. Add the same optional moment name to interchangeable frames before completing the two questions. Use **Undo** or Command-Z to revisit a decision. **Save review** downloads complete or partial answers. **Resume** accepts files from the same session. Save before closing, especially on local pages where a browser may block storage. Decoding requires a matching session and both decisions for every photo. The optional warning list contains unique photo IDs. The scorer reports unjudged warnings separately and leaves precision or recall undefined when a denominator is zero.

A WebKit dry run decoded all 230 photos and exported synthetic labels. A separate masked review loaded 48 existing render pairs with 59 main faces. Each of the 96 PNGs carried only the common ICC profile. Mock votes verified navigation, recovery of unrated faces and separate tallies. Neither dry run supplies independent labels or a new Imagen result.

### Print JPEG color detail

December 25, 2026 · 038ee6b. Inspection of the five previously flagged public photos found hard light, high-contrast edges and several small faces. One sampled region had just 36 pixels, so even one near-white pixel could trigger a warning. Encoding the same developed pixels with different JPEG sampling showed that reducing color resolution could introduce near-clipping during compression. Print JPEGs at quality 95 or higher now use 4:4:4 sampling. Ordinary previews, Web and Social keep their compact sampling. Proofs with an active color grade use print quality to maintain preview consistency.

A frozen engine reran the full 230-photo public set at quality 95. Import, culling, editing and paired export took 180.94 seconds under concurrent local test load. All 460 files verified, including sidecar IDs, ratings, flags and JPEG profiles. Source hashes matched. The global slider settings matched the prior run for all 230 photos. The graded proof adjustment followed this run and does not change delivery encoding.

| Across the same 400 main faces | Prior print JPEG | Updated print JPEG |
| --- | ---: | ---: |
| Mean sampled area with a channel at least 254 | 0.462% | 0.069% |
| Increases over source above two percentage points | 8 | 0 |
| Mean sampled luma on the 0–255 scale | 139.172 | 139.168 |
| Total JPEG bytes for all 230 photos | 126,322,089 | 152,062,002 |

After matching by photograph and source region, 76 samples had fewer near-clipped pixels and 324 were unchanged. The largest increase relative to source was 0.61 percentage points. Storage increased 20.4% for this set. These are tuning data. No independent preference votes or skin color accuracy measurements were collected.

To reproduce the diagnostic, save the shoot frames response locally. Export full-size JPEGs with original stems and unchanged geometry. The script checks original hashes and dimensions. It cannot detect rotations or crops that preserve dimensions. Keep the frames file private because it includes local paths. The report uses one-based frame and face positions.

```sh
engine/.venv/bin/python scripts/check-face-highlights.py frames.json originals print-jpegs
```

### Continuous typing during import

December 25, 2026 · 038ee6b. A local WebKit session entered 20 filenames one character at a time with 90 ms between input events. A 100,000-row synthetic catalog referenced 230 public JPEGs in rotation. A separate import of the 230 JPEGs was still active at the end of each test. The clock started on the final input event and stopped on the animation frame after the correct first caption and ready thumbnail appeared. Counts include the opening request and aborted requests observed in the browser.

| Run | Browser requests | p50 | p95 | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Previous search | 221 | 112 ms | 4,259 ms | 4,979 ms |
| Adaptive delay, same filenames | 21 | 83 ms | 99 ms | 119 ms |
| Adaptive delay, 20 distinct previews outside opening grid | 21 | 93 ms | 159 ms | 175 ms |

The table uses nearest-rank percentiles. The last run used a fresh browser and catalog with no reuse of result thumbnails from the first page. The OS disk cache was uncontrolled. Concurrent tests varied. This measures one local typing pattern and first matching thumbnail, excluding time spent entering characters and physical display latency. Previously displayed photos remain visible and inert while waiting. Chromium and WebKit tests explicitly checked focus and Enter during a pending search.

### Wide-gamut TIFF delivery

#### Shared RAW rendering

December 26, 2026 · Build `8c1c484` keeps the camera curve, white balance, local masks and color adjustments in the same working space as the sRGB reference. The decoder retains signed camera components for wide output. The renderer also retains negative channel values produced by the adjustments. It uses the larger of the two relative contributions, scales by remaining color contrast and limits the extension to the Display P3 boundary. It fades the extension out across the first 8-bit level to respect raised blacks. A separate color layer follows crop, rotation and spot repair using the same donor coordinates as the image.

Two packaged engines processed independent copies of the same three public RAWs using the edit workflow, original names, archive and wide-gamut print presets. Each exported six TIFFs without skips. The hashes of all original files stayed unchanged. SHA-256 of the decoded sRGB TIFF pixels matched between builds on all three frames. Across 93,716,472 pixels, 24,213,077 exceeded the two-level tolerance on the previous build and zero did on the new one. All differences below are worst-channel magnitudes on a 0–255 scale.

| Public Sony frame | 16-bit maximum before (9218783) | 16-bit maximum after (8c1c484) | 8-bit ImageCms maximum before → after | P3 pixels outside sRGB after |
| --- | ---: | ---: | ---: | ---: |
| A7 III 0009 | 180.347 | 0.225 | 180 → 11 | 717 |
| A7 III 0010 | 124.467 | 0.169 | 125 → 9 | 717 |
| A7R II 12-bit | 91.159 | 0.852 | 91 → 3 | 17 |

For the separate 8-bit comparison, Pillow ImageCms converted the tagged wide image to the engine sRGB profile in RGB mode. The 95th percentile was one level for each frame. Two pixels exceeded ten levels on the first frame. The previous build's larger out-of-gamut counts included many pixels that were inside sRGB after camera conversion. In the first frame, only 279 of 17,387 previously out-of-gamut pixels had a negative camera-derived sRGB component. The test measures consistency between outputs, not agreement with a physical scene.

The packaged delivery test in a separate temporary library produced maxima of 0.2531, 0.2546 and 0.8833. All three P3 files contained colors outside sRGB (642, 646 and 26 pixels). The ColorSync swatch checks stayed within one level in both directions. Applying the new test to the prior build failed on the first pair. Seven additional unit cases exercise camera and edited colors, lifted blacks, gray output, healing, grades, geometry and white balance.

This is a rendering choice. The Sony camera curves were fitted to sRGB. Applying the same curve to different primaries independently produced different colors even when the original camera values were inside sRGB. A smaller out-of-gamut count alone cannot establish better or worse fidelity. Tagged JPEGs keep their existing direct conversion. Uncalibrated displays, other camera models, the experimental Core Image backend, resized delivery and physical prints need separate checks.

To reproduce the digital check, run `scripts/verify-mac-delivery.py` with the app path and the default three public RAWs. Its paired TIFF step calls `scripts/verify-mac-color.py --delivery FOLDER --raw-check`. The check reads 16-bit values, converts linear P3 through the inverse ICC primary matrix, clips to sRGB, then encodes and compares every channel with the archive. It fails if any pixel differs by more than two levels on a 0–255 scale or if any of the three P3 files has no color beyond sRGB by the 0.002 linear tolerance. This gate is specific to these Sony samples. The separate 8-bit ImageCms check includes intermediate quantization.

#### Earlier separate rendering

December 25, 2026 · e72a80f. The Mac engine converts camera RGB to linear Display P3 before clipping negative sRGB components. Tagged JPEGs go directly to the output space. Existing sRGB exports use their original pipeline. The mixed-delivery test checks a saturated JPEG against its decoded pixels in a P3 TIFF, an sRGB TIFF and a second P3 TIFF with a paired XMP. This catches profile swaps and inappropriate reuse of the first render.

The frozen engine exported six full-resolution TIFFs from three public Sony RAWs in 21.24 seconds after import and editing, with no skips. The three source hashes were unchanged. The output pairs had matching dimensions, 16-bit channels and the requested profiles. The P3 files contained 17,387 and 17,025 pixels outside sRGB among 24,240,576 each, and 5,448 among 45,235,320 in the larger frame. This checks actual output gamut, not aesthetic quality. The count uses a tolerance of 0.002 beyond either limit in linear sRGB.

Run the following on macOS after exporting both built-in TIFF presets with original names into new preset subfolders.

```sh
engine/.venv/bin/python scripts/verify-mac-color.py --delivery /path/to/export
```

The script also checks 4,913 swatches in each direction against ColorSync. The maximum channel error measured in 8-bit levels was 0.763 for sRGB to Display P3 and 1 for Display P3 to sRGB. Those checks cover conversion, separate from the effect of developing RAWs with different primaries.

On the three RAW pairs, converting the P3 output back to sRGB through Pillow ImageCms at 8-bit precision gave per-frame p95 absolute differences of 3, 3 and 4 levels in the worst channel versus the sRGB export. Maxima reached 180, 125 and 91 in isolated highlights. About 0.17% to 0.42% of pixels per frame differed by over ten levels. Use the saved-file preview and check print-critical colors separately. A measured paper proof and independent portrait review remain open.

### IPTC conflict recovery

December 25, 2026 · 14cbce0. Run `engine/.venv/bin/python scripts/verify-mac-iptc.py "/path/to/Studio—Y Photo.app/Contents/Resources"` from the repository. The test starts the packaged engine in a temporary library with the bundled ExifTool and three disposable public Sony RAW copies.

1. Previewing preserved the original sidecar bytes and created no files beside the other two photos.
2. ExifTool changed a rating from four to five after preview. Apply rejected that file, preserved the external revision and wrote the other two.
3. A new preview and apply updated one file and skipped two. ExifTool read back the existing title, five stars, +0.73 exposure, accented caption and two separate keywords. The two new XMP files contained no rating or exposure. All three RAW hashes matched.

The engine tests separately cover embedded JPEG credits, copyright, multilingual text, a keyword with a comma, malformed sidecars and a changed staging file. Chromium and WebKit verified that editing the template or selection requires another preview. The tests exercised widths of 320, 390 and 1100 CSS pixels. This verifies the on-disk and browser behavior. Catalog-only changes and Adobe application imports still require independent checks.

### Sequential Develop navigation and screenshot timing

December 25, 2026 · 0d6e4e3 · Apple M5 Pro, internal SSD, WebKit at 1440 × 900, production UI and packaged engine on loopback. The test imported 64 distinct, hash-checked public JPEGs from the existing Commons evaluation set. This measures interaction on an edited shoot with local previews.

The earlier editor removed the canvas while reading settings. After four warm-ups, 48 consecutive forward steps showed 56 animation frames with no ready edited image across 48 transitions. Median time to the animation frame after the requested image loaded was 60 ms, p95 73 ms. The updated editor reused matching filmstrip renders and deferred the controls. The same test measured zero empty samples, median 34 ms and p95 48 ms. For eight different photos, WebKit screenshots with the settings request held open matched the settled image byte for byte. Chromium and WebKit tests separately exercised a delayed failure, immediate reversal and retry.

The second test timed through screenshot return, including input dispatch, browser capture and PNG encoding. The grid changed to a denser layout and required 24 loaded thumbnails at least 80 CSS pixels wide with visible centers. Navigation compared a 128 × 128 central patch against the settled photo after each step. Exposure changes used the focused slider and checked a 260 × 32 control region, then the changed render URL and stable central pixels. Each run measured 24 forward steps after four warm-ups and 20 exposure adjustments after one warm-up.

| Run | Grid through screenshot | Next photo p95 | Exposure control p95 | Updated photo p95 |
| --- | ---: | ---: | ---: | ---: |
| 1 | 831 ms | 77 ms | 57 ms | 250 ms |
| 2 | 657 ms | 59 ms | 53 ms | 233 ms |
| 3 | 615 ms | 73 ms | 52 ms | 242 ms |

The third run also measured 32 ms p95 to capture the unchanged control. All times above include capture cost. The control missed the 50 ms target in all three runs. These results measure browser screenshots, with other local work in progress during some runs. Physical display latency, sustained RAW navigation and the default grid density remain unverified.

Use [benchmark-develop.cjs](../scripts/benchmark-develop.cjs) against an isolated library with at least 53 distinct edited JPEGs. The second command **changes saved exposure** on the 29th frame. Use disposable copies only.

```sh
export AOS_STUDIO_TEST=1 AOS_PW_BASE=http://127.0.0.1:43123
node scripts/benchmark-develop.cjs "$SHOOT_ID"
node scripts/benchmark-develop.cjs "$SHOOT_ID" --paint-and-edit
```

### Preview and undo a delivery shortlist

December 25, 2026 · 4cab3cc. Reimported 230 hash-checked public Commons JPEGs into a disposable library. The default cull produced 230 picks in 230 detected scenes. The same library was reopened with the final frozen engine. Each row below targeted 100 photos. Each apply matched the proposed IDs, and undo restored the preceding picks, ratings, user picks and locks. Every source SHA-256 matched after the four runs.

| Mode | Skip eye warnings | Picks | Picks with warnings | Replacements vs. unfiltered mode | Preview time |
| --- | --- | ---: | ---: | ---: | ---: |
| Exact count | Off | 100 | 5 | — | 17 ms |
| Exact count | On | 100 | 0 | 5 | 14 ms |
| Variety | Off | 100 | 9 | — | 72 ms |
| Variety | On | 100 | 0 | 17 | 68 ms |

Times are individual local HTTP calls, excluding UI debounce. Variety recalculates similarity against each previous pick, so removing a warning can change several later choices. In separate runs of both modes, an explicit pin retained a closed-eye warning despite the filter. An exclusion removed a different pick. Both runs kept 100 and restored 130 flags on undo. WebKit also exercised filename filtering, uncovered scenes, arrow navigation, focus restoration and layouts from 320 to 1100 CSS pixels.

In a copy of the same library, the packaged engine was forcibly terminated after applying 100 picks. On restart the IDs matched. A later four-star decision locked one set-aside frame. Undo restored 129 flags and skipped that photo. A second forced exit preserved the result and the engine refused reuse of the consumed undo token. See [selection tests](../engine/tests/test_shortlist.py) and [browser checks](../tests/e2e/shortlist.spec.ts).

The warnings come from the existing detector. This test measures selection behavior and recovery on a reused set. It cannot establish blink precision, essential-moment recall or a competitive win.

### Develop controls and luminance verification

December 26, 2026 · Mac17,8, M5 Pro, 64 GiB, internal Apple SSD AP1024Z. WebKit at 1440 × 900 with the production UI, packaged 4cab3cc engine on loopback and 64 hash-checked public JPEGs. The [same capture procedure](#sequential-develop-navigation-and-screenshot-timing) ran three times on each UI. Exposure reset to the prediction before every run. Each row includes 24 measured forward transitions and 20 measured slider steps. Times are milliseconds through screenshot return, including PNG encoding. Calibration measures a screenshot of the unchanged control and is not subtracted.

| UI | 24 thumbnails | Next photo p95 | Calibration p95 | Exposure p95 | Settled p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4cab3cc | 924 | 69 | 29 | 47 | 212 |
| 4cab3cc | 676 | 73 | 37 | 50 | 243 |
| 4cab3cc | 658 | 82 | 34 | 51 | 224 |
| c127265 | 794 | 63 | 27 | 45 | 209 |
| c127265 | 648 | 66 | 28 | 45 | 224 |
| c127265 | 824 | 68 | 28 | 49 | 239 |

The final Mac build 486c84e used the same UI with its rebuilt engine and the same test library. Three more runs produced the following results.

| Run | 24 thumbnails | Next photo p95 | Calibration p95 | Exposure p95 | Settled p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 641 | 70 | 30 | 45 | 208 |
| 2 | 639 | 59 | 29 | 46 | 207 |
| 3 | 634 | 67 | 27 | 46 | 209 |

The new controls skip unrelated renders when the save state changes. All six updated runs met the four targets, with zero intermediate navigation captures. The calibration varied too, so these runs do not isolate how much time the component change saved. This measures painted browser pixels in the denser grid. Physical scanout, default grid density and sustained RAW navigation remain separate questions.

The previous histogram used fractional indices for brightness. For a solid red preview, luminance 54.213 was absent from the plotted array. A [pixel test](../tests/e2e/inspection.spec.ts) failed before the fix and passed afterward in Chromium and WebKit. It checks the light line at bin 13 of 64 and the accessible low-range percentage. The chart samples a reduced preview. It cannot assess RAW clipping.

### Cold Mac catalog search

Run `python scripts/benchmark-finder.py --cold-mac` on macOS. The test takes a SQLite backup of a generated 100,000-row catalog and writes each trial to a new file with F_NOCACHE. It checks page residency with mincore before startup, immediately before search and after the response. No system cache purge is needed. It fails if any pages are initially resident, startup warms at least 5% of pages, or the response has the wrong total, offset or ordered 48 photo IDs.

On the same Mac, each of 40 trials started at zero resident pages. Opening the app loaded five of 2,080 pages. The response left 2,052 resident. Times cover the authenticated local API through JSON decoding. Startup is timed separately. The warm comparison used the default benchmark on another synthetic catalog of the same size.

| Query | Matches | Startup median | Cold median | Cold p95 | Warm p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Family formals | 50,000 | 32.9 ms | 253.2 ms | 260.0 ms | 83.3 ms |
| Portrait 85mm at offset 96,000 | 100,000 | 33.0 ms | 256.6 ms | 265.0 ms | 92.6 ms |

These are cold file-cache reads on the internal SSD. The controller cache, browser thumbnails and catalog changes during import are outside the measurement.

### Multilingual metadata on Mac

The previous packaged reader missed French title, Mexican Spanish description and German rights when the embedded XMP lacked default-language values. The fill preview proposed replacements. The revised reader checks language alternatives. The [packaged test](../scripts/verify-mac-iptc.py) requires ExifTool in the bundle and Xcode command line tools on the test Mac. On 486c84e, it kept all three fields, wrote only the missing city to the JPEG sidecar and verified the original hash. [Apple ImageIO](../scripts/verify-mac-metadata.swift) separately read the translations, the city and the title, accented caption and updated rating in a public RAW sidecar. Bridge and Lightroom round trips remain open.

## Camera tone and curve editing

December 26, 2026 · Packaged engine `28004b8`, histogram update `db7637e` with identical engine resources, verification `2670cd9`. [How to use the comparison](MACOS.md#compare-camera-tone).

The editor suggests an editable luma curve from brightness percentiles in the RAW's embedded JPEG. Black and white endpoints stay fixed. The fit limits each point to 44 levels of movement, preserves point order and keeps the three color curves. The check compares previews before local masks, grading and geometry. It rejects flat or poorly aligned scenes, requires median improvement greater than one ΔE76, checks the 90th percentile and both halves of the frame, and limits extra highlight clipping. An accepted suggestion requires a separate Apply action.

### Reproduce the delivery comparison

Save the linked [raw.pixls.us](https://raw.pixls.us/) CC0 files with the short filenames below. Each run verifies the SHA-256 digests, edits disposable copies together in a fresh library, requests a suggestion and checks that previewing did not change the saved curves. For each suggestion it delivers the existing edit, applies the proposed points, exports again, reads the staged XMP and restores the prior curve. A third export must match the first decoded RGB hash. Original hashes are checked after the run.

```sh
engine/.venv/bin/python scripts/verify-camera-tone.py "$APP" "$SAMPLES"
engine/.venv/bin/python scripts/verify-camera-tone.py "$APP" "$SAMPLES" --reserved
```

**Metric.** Reduce each full-resolution delivered JPEG and its embedded camera reference to a 64 × 44 grid using area averaging. Interpret RGB as sRGB and take the median ΔE76 across cells. Lower means closer to that reference. This score includes differences in framing, grading and film simulation. The embedded JPEG is also used in the fit, so this measures how well a camera look transfers into the delivery. It cannot establish a preference win, independent color accuracy or an advantage over Imagen.

**X-T3 diagnostic pair.** These are two captures of one scene. The starting files here include automatic edits. The neutral previews in the earlier upgrade check used a different starting point.

| File | Camera | Existing edit | Camera tone |
| --- | --- | ---: | ---: |
| [2783.RAF](https://raw.pixls.us/getfile.php/2783/nice/Fujifilm%20-%20X-T3%20-%2014bit%2014bit%20compressed%20%283:2%29.RAF) | X-T3 | 21.883 | 10.842 |
| [2784.RAF](https://raw.pixls.us/getfile.php/2784/nice/Fujifilm%20-%20X-T3%20-%2014bit%2014bit%20uncompressed%20%283:2%29.RAF) | X-T3 | 21.588 | 10.719 |

**Additional cameras.** We froze the matcher before downloading these twelve additional samples. Eleven received suggestions. All eleven improved on the delivered JPEG metric, with mean per-photo median error falling from 17.398 to 8.351. The X-E3 was left alone and excluded from those means. Across both runs all thirteen applied suggestions preserved exact XMP points and passed pixel-for-pixel undo. These samples cover camera formats. They are not a portrait or wedding panel.

| File | Camera | Existing edit | Camera tone |
| --- | --- | ---: | ---: |
| [1835.NEF](https://raw.pixls.us/getfile.php/1835/nice/Nikon%20-%20D850%20-%2012bit%2012bit%20compressed%20%28Lossless%29%20%283:2%29.NEF) | D850 | 37.198 | 18.301 |
| [1865.RAF](https://raw.pixls.us/getfile.php/1865/nice/Fujifilm%20-%20X-E3%20-%2014bit%2014bit%20compressed%20%283:2%29.RAF) | X-E3 | No suggestion | — |
| [2043.ARW](https://raw.pixls.us/getfile.php/2043/nice/Sony%20-%20ILCE-7RM3%20-%2012bit%2012bit%20compressed%20%283:2%29.ARW) | ILCE-7RM3 | 14.056 | 11.071 |
| [2115.RAF](https://raw.pixls.us/getfile.php/2115/nice/Fujifilm%20-%20X100S%20-%2014bit%2014bit%20uncompressed%20%283:2%29.RAF) | X100S | 27.083 | 10.183 |
| [2348.RW2](https://raw.pixls.us/getfile.php/2348/nice/Panasonic%20-%20DC-G9%20-%204:3.RW2) | DC-G9 | 15.839 | 6.358 |
| [2421.RAF](https://raw.pixls.us/getfile.php/2421/nice/Fujifilm%20-%20X-T1%20-%2014bit%2014bit%20uncompressed%20%283:2%29.RAF) | X-T1 | 11.59 | 7.521 |
| [3580.NEF](https://raw.pixls.us/getfile.php/3580/nice/Nikon%20-%20Z%206%20-%2014bit%2014bit%20uncompressed%20%283:2%29.NEF) | Z 6 | 13.137 | 7.421 |
| [6339.RW2](https://raw.pixls.us/getfile.php/6339/nice/Panasonic%20-%20DC-S5%20-%203:2.RW2) | DC-S5 | 13.255 | 5.568 |
| [6928.ARW](https://raw.pixls.us/getfile.php/6928/nice/Sony%20-%20ILCE-7M4%20-%2014bit%2014bit%20uncompressed%20%283:2%29.ARW) | ILCE-7M4 | 13.541 | 3.551 |
| [7748.RAF](https://raw.pixls.us/getfile.php/7748/nice/Fujifilm%20-%20X-M5%20-%2014bit%20compressed%20%283:2%29.RAF) | X-M5 | 19.035 | 7.453 |
| [799.CR2](https://raw.pixls.us/getfile.php/799/nice/Canon%20-%20EOS%206D%20-%20RAW.CR2) | EOS 6D | 14.948 | 8.428 |
| [980.CR2](https://raw.pixls.us/getfile.php/980/nice/Canon%20-%20EOS%205D%20Mark%20IV%20-%20RAW%20%283:2%29.CR2) | EOS 5D Mark IV | 11.696 | 6.011 |

**Mac check.** The native accessibility tree exposed named curve channels, the selected point, both range controls, current and proposed previews and Apply and Cancel. The X-T3 sample's reported shadow, midtone and highlight proportions moved from 21/31/48 to 31/30/39 and returned to 21/31/48 on undo. Initial WebKit readback once required a manual retry. The updated histogram automatically retries twice, ignores transparent samples and retains a manual fallback. Reopening the same sample in the updated Mac app showed 21/31/48 without manual intervention. Cancel preserved the histogram. VoiceOver narration remains unverified.

## Cross-camera print and upgrade checks

December 26, 2026 · Apple Silicon engine `49d2404` and checks `70f2bac`. Download the eight linked CC0 files from [raw.pixls.us](https://raw.pixls.us/) and save each under the short filename shown. The checks verify SHA-256 digests and use disposable copies. No camera files are distributed with the code.

```sh
engine/.venv/bin/python scripts/verify-mac-delivery.py "$APP" --camera-folder "$SAMPLES"
engine/.venv/bin/python scripts/verify-raf-upgrade.py "$PREVIOUS_APP" "$APP" "$SAMPLES"
```

### Print pairs

The packaged engine edited eight RAWs and exported eight JPEGs, one TIFF and sixteen paired archive and Display P3 TIFFs. Each pair matched LibRaw dimensions. Source hashes survived export and Undo cull. Across 157,293,889 pixels, no projected P3 channel differed from the sRGB archive by a full 8-bit level. The check uses the 16-bit files, inverts the linear primary conversion and clips to sRGB before measuring. The last column counts pixels outside the sRGB interval by more than 0.002 in linear light.

| Source | Camera | Pixels | Maximum error in 8-bit levels | Outside sRGB |
| --- | --- | ---: | ---: | ---: |
| [2545.RW2](https://raw.pixls.us/getfile.php/2545/nice/Panasonic%20-%20DMC-GX85%20-%204:3.RW2) | DMC-GX85 | 15,962,112 | 0.6042 | 23,242 |
| [2783.RAF](https://raw.pixls.us/getfile.php/2783/nice/Fujifilm%20-%20X-T3%20-%2014bit%2014bit%20compressed%20%283:2%29.RAF) | X-T3 | 26,045,820 | 0.7857 | 1,251,134 |
| [3069.RAF](https://raw.pixls.us/getfile.php/3069/nice/Fujifilm%20-%20X-T30%20-%2014bit%2014bit%20compressed%20%283:2%29.RAF) | X-T30 | 26,045,820 | 0.0502 | 261 |
| [4659.CR3](https://raw.pixls.us/getfile.php/4659/nice/Canon%20-%20EOS%20R6%20-%203:2.CR3) | EOS R6 | 7,737,297 | 0.0074 | 8,114 |
| [771.CR2](https://raw.pixls.us/getfile.php/771/nice/Canon%20-%20EOS%205D%20Mark%20III.CR2) | EOS 5D Mark III | 22,430,520 | 0.0171 | 56,529 |
| [772.CR2](https://raw.pixls.us/getfile.php/772/nice/Canon%20-%20EOS%205D%20Mark%20III%20-%20sRAW1%20%28mRAW%29.CR2) | EOS 5D Mark III mRAW | 10,454,400 | 0.0135 | 9,708 |
| [865.RAF](https://raw.pixls.us/getfile.php/865/nice/Fujifilm%20-%20X-T2%20-%2014bit%2014bit%20compressed%20%283:2%29.RAF) | X-T2 | 24,296,896 | 0.6692 | 622,482 |
| [898.NEF](https://raw.pixls.us/getfile.php/898/nice/Nikon%20-%20D750%20-%2014bit%2014bit%20compressed%20%28Lossless%29%20%283:2%29.NEF) | D750 | 24,321,024 | 0.0118 | 1,731,001 |

These are digital consistency measurements. A shared cast can survive both paths. Physical prints and a calibrated comparison under controlled lighting remain open.

### Existing edits and new imports

Build `a79f34c` edited three RAFs. We reopened its library with `49d2404` and re-exported all three. Each JPEG matched its own earlier decoded RGB hash. A fresh import changed only the two expected deliveries. The control retained its original pixels.

For each engine's neutral developed preview, we compared a 64 × 44 grid of area-averaged sRGB samples with the embedded camera JPEG. The table reports median ΔE76 across cells. Camera film simulation, tone settings and framing can differ. The camera JPEG is a diagnostic reference. Both corrected examples informed the change and cannot serve as independent validation.

| Camera | Numeric RAW bias | New correction | Previous | Fresh |
| --- | ---: | ---: | ---: | ---: |
| X-T2 | −1.72 | +1 EV | 15.842 | 4.597 |
| X-T30 | +0.28 | −1 EV | 19.149 | 2.634 |
| X-T3 | −0.72 | 0 EV | 15.211 | 15.211 |

The X-T3 discrepancy remains. Its embedded image uses Classic Chrome and custom highlight and shadow settings. Validate both sensor offsets on independent examples before expanding coverage. Exposure compensation and non-RAF metadata cannot trigger this correction.

## Burst tracking under motion

We used the public [Head Tracking 21](https://motchallenge.net/data/Head_Tracking_21/) training sequences for two checks. These are internal splits. They do not establish wedding accuracy, blink precision or repair quality. The two checks share sequences and their scores should stay separate.

### Association with known boxes

Download [HT21Labels.zip](https://motchallenge.net/data/HT21Labels.zip). Use the same script with each engine checkout, comparing 4a3482c with 36f0c88. Develop on sequence 01 and freeze the matcher before scoring 02 through 04.

```sh
engine/.venv/bin/python scripts/benchmark-tracks.py /path/HT21Labels.zip --split development
engine/.venv/bin/python scripts/benchmark-tracks.py /path/HT21Labels.zip --split evaluation
```

Sample every fifth frame in independent bursts of ten. Keep up to 32 of the largest marked class 1 heads in spatial order. The matcher never sees the identities. A possible link is a person present in both adjacent frames of a burst. A wrong link connects different people. A miss is a possible link without a correct match. One mistake can count in both columns.

| Sequence | Possible | Correct before → after | Wrong before → after | Missed before → after |
| --- | ---: | ---: | ---: | ---: |
| 01 development | 2,357 | 2,160 → 2,188 | 228 → 61 | 197 → 169 |
| 02 | 18,348 | 18,223 → 18,247 | 141 → 25 | 125 → 101 |
| 03 | 5,227 | 4,588 → 4,892 | 669 → 128 | 639 → 335 |
| 04 | 5,529 | 5,421 → 5,457 | 114 → 17 | 108 → 72 |
| Evaluation only | 29,104 | 28,232 → 28,596 | 924 → 170 | 872 → 508 |

On evaluation sequences, 159 of 5,250 tracks mixed identities, down from 614 of 4,860. The new matcher creates more separate tracks when uncertain.

### Packaged Mac cull

With ffmpeg installed, download the original [01](https://motchallenge.net/sequenceVideos/HT21-01-raw.mp4) and [04](https://motchallenge.net/sequenceVideos/HT21-04-raw.mp4) clips. Run once per clip and build. The script checks input hashes, creates temporary JPEGs at five frames per second and assigns capture times 200 ms apart.

```sh
engine/.venv/bin/python scripts/benchmark-mac-tracks.py "/path/Studio—Y Photo.app" /path/HT21Labels.zip /path/HT21-04-raw.mp4
```

Across 286 frames, 3,997 of 4,197 detections could be assigned to labeled heads. A face center must land inside exactly one marked head and be unique for that head. A link with an unmatched endpoint stays unscored. This geometric proxy can misidentify a person.

| Clip | Possible | Correct 931866f → a79f34c | Apparent wrong | Missed | Unscored |
| --- | ---: | ---: | ---: | ---: | ---: |
| 01 | 179 | 179 → 175 | 11 → 1 | 0 → 4 | 4 → 2 |
| 04 | 2,782 | 2,736 → 2,777 | 208 → 11 | 46 → 5 | 181 → 157 |
| Total | 2,961 | 2,915 → 2,952 | 219 → 12 | 46 → 9 | 185 → 159 |

Clip 01 lost four correct links. Inspect short tracks in moving groups manually. The people in these clips were too small to validate eye repairs.

## Group portrait inspection

December 26, 2026 · The previous Mac build `c15c2e2` displayed an open-eye badge on 29 unmeasured faces and two partial warnings in the 80-photo public set. Detector order changed on a second pass, so 25 crop indices differed from the saved face indices. The new engine in `877e522` uses the same thresholds as culling and restores saved indices for complete one-to-one box matches. A repeat cull on disposable copies checked every box and eye assessment in both builds 877e522 and 931866f. Source hashes were unchanged.

| Public JPEG set | Photos with multiple faces | Faces | Open | Uncertain | Partial | Closed | Box or eye-state mismatches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 80 photos | 19 | 103 | 70 | 29 | 3 | 1 | 0 |
| 230 photos | 76 | 418 | 186 | 211 | 13 | 8 | 0 |

On build `931866f`, WebKit and Chromium used the built UI with the packaged engine. Three photos with open main subjects had an unmeasured smaller face. Including all faces yielded 21 and 101 uncertain photos respectively. These counts overlap the closed and partial filters when different people in the same photo have different results. The 80-photo shortlist with all 80 selected also showed 21. No shortlist changes were applied.

Checked all 17 positions in one group and four people at window widths from 390 to 1440 pixels. With two copies of one public photo in the same burst, both Compare panes centered on all four corresponding faces. A separate browser fixture exercised an offset match and a missing track. This checks internal consistency, not independent eye labels, moving-subject tracking accuracy or superiority to another app. Both sets remain excluded from independent trials.

To repeat the packaged check on a folder of public JPEGs, specify its exact photo count. The check works on temporary copies, includes rejected photos and fails if the entire run has no detected faces.

```bash
engine/.venv/bin/python scripts/verify-mac-delivery.py "/path/Studio—Y Photo.app" --jpeg-folder "/path/public-jpegs" --frames 80 --eyes-only
```

## Independent eye warning check

On December 26, 2026, we reserved all 1,521 images in the [BioID Face Database v1.2](https://www.bioid.com/face-database/) for evaluation, using the BioID index lists in [Song et al.'s CEW materials](https://parnec.nuaa.edu.cn/_upload/tpl/02/db/731/template731/pages/xtan/ClosedEyeDatabases.html). These are grayscale faces from 23 people, with 66 closed and 1,455 open labels. We used no BioID labels for training or threshold selection. No photos or labels are bundled.

| Input on Apple Silicon | Closed alerts on 66 closed | Closed alerts on 1,455 open | Closed or partial hits | False warnings | Misses | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct PGM | 29 | 0 | 47 | 3 | 19 | 94.0% | 71.2% |
| Direct quality-95 JPEG | 30 | 0 | 44 | 7 | 22 | 86.3% | 66.7% |
| Packaged JPEG import and cull | 31 | 0 | 46 | 4 | 20 | 92.0% | 69.7% |

The final two columns count both warning types. The packaged app marked 15 closed examples as partial, 19 as open and one as uncertain. Four open examples were marked partial and five were uncertain. Its false warning rate was 4/1,455 (0.27%). Keep human review in the workflow. A photo without a warning can still contain a blink.

The direct JPEG row isolates the initial conversion. The packaged row includes preview creation, detection and saved review state for every imported photo, including rejected frames. The script checks all staged source hashes after culling. Compression and processing affect results. The original PGM counts were unchanged before and after the swap safeguards.

A separate diagnostic on 1,192 closed-eye CEW images produced 660 closed, 212 partial, 156 open, 162 uncertain and two without detected faces. That diagnostic lacks open controls and cannot estimate precision. Repeated subjects and controlled portraits limit generalization. Neither exercise measures group identity matching, wedding must-keep recall or preference against Imagen.

### Reproduce the eye check

Download the original BioID archive under its research terms and extract BioID_closedFaces.txt and BioID_openFaces.txt from the CEW BioID materials into a local directory. The script checks SHA-256 digests and label coverage. Use the same Mac and native detector for comparisons. After setup, run the following commands from the checkout with the paths adjusted.

```bash
archive="/path/BioID-FaceDatabase-V1.2.zip"
labels="/path/labels"
./engine/.venv/bin/python scripts/benchmark-eye-warnings.py "$archive" "$labels"
./engine/.venv/bin/python scripts/benchmark-eye-warnings.py "$archive" "$labels" --jpeg
./engine/.venv/bin/python scripts/benchmark-eye-warnings.py "$archive" "$labels" --app "/path/Studio—Y Photo.app"
```

## Offline favorites round trip

The December 27 preview delivered five public wedding JPEGs with the Garden prefix and four-digit numbers. In a browser opened directly on the exported file, choosing Garden-0001.jpg and Garden-0003.jpg returned Wedding-02.jpg and Wedding-11.jpg in the proof sheet. Confirming selected just these two photos. The mapping lives in the exporting library. Copying the folder to another device is sufficient to review and choose favorites there. The standalone gallery carries no catalog paths or frame IDs.

Run the [packaged browser test](../tests/e2e/delivery.spec.ts) with `delivery.spec.ts -- --grep "offline gallery returns"`. Chromium and WebKit exercised the file URL with network access disabled, used a heart and the F shortcut, checked filtered search, saved and read the actual text download, rejected an invalid name, opened the file in the app, reviewed both originals and undid the proof selection. The test reads back pick and rating values. The initial check read a loading count, so it now waits for the three sample checkboxes and starts with all three selected.

- **Delivery order.** The engine test makes the first source unavailable until a retry. Two different galleries reuse the same exported name for different originals. Both returned the correct frame, including after removing the test delivery folder. Same-shoot and cross-shoot validation refused an incorrect code, repeated, missing and unknown entries and a path in place of an exported filename.
- **Restart.** Stopping the signed preview engine after file two of ten and resuming produced a gallery with ten correct filename matches. The first two outputs kept their hashes. All ten files retained the requested credit and source omission setting.
- **Scale.** A local 1,000-entry layout test reused five public JPEGs under distinct names. With clipboard and browser storage unavailable, both engines selected entries 999, 1 and 1000, returned them in gallery order and selected all text for manual copying. There were zero network requests. The gallery fit widths of 320, 390, 720, 1,024 and 1,600 CSS pixels. A single six-change search and clear sequence measured 15–44 ms in Chromium and 16–58 ms in WebKit from input dispatch through two animation frames. This measures a synthetic layout on one Mac. It does not measure 1,000 distinct image decodes, real iPhone file handling or network storage.

## Published metadata in real images

On December 27 the 1.3.28 Mac preview wrote the edited public Sony RAW's title, creator, caption, city, rights and keywords to the working sidecar. Its JPEG contained none of those fields. Its EXIF description instead said Lightroom would render the final result. A JPEG reader could display this as the client's caption.

The 1.3.30 preview removes that automatic description. Run the [Adobe XMPCore check](#adobe-xmpcore-round-trip) with a freshly built test executable. The test now exports a JPEG and 16-bit TIFF from one public RAW with an existing sidecar, omits camera fields and supplies six new IPTC fields. The signed engine passed these independent checks.

- Apple ImageIO read the title, accented caption, copyright and city directly from both rendered files.
- Adobe XMPCore parsed the embedded packets, confirmed all six fields, checked both keywords and found no rating, label or exposure adjustment.
- Bundled ExifTool confirmed creator and keywords without source camera, artist, capture date, EXIF copyright, EXIF description, GPS, rating or label. The three RAW files and the working sidecar kept identical hashes.

Two further checks used disposable copies from a public wedding portfolio. A WebKit run saved five sequentially named JPEGs under 1.5 MB each. All five files decoded with ICC profiles and the six example fields. The files totaled 2,607,696 bytes. Both WebKit and Chromium opened all five full images in the offline gallery with networking disabled and no HTTP requests. The example city and caption were test inputs.

A separate test stopped the extracted preview engine after file two of ten, restarted it, and sent a conflicting creator and source option on resume. All ten files retained the first creator and the source omission policy. The first two files and all originals kept their hashes. No extra copy appeared.

The [packaged restart test](../scripts/verify-export-restart.py) also stops twice during a six-JPEG print and web export from three public RAWs. Both restarts reported an interruption through the helper. At completion all six JPEGs had the same creator and caption, with camera, capture time, GPS and review details absent. The share and Photos receipts matched all six files. This check never imports into Photos or runs a live Shortcut.

The separate engine tests cover conflicting original credits, JPEG retries under a byte cap, color profiles, interrupted delivery, invalid fields and an apparent successful write with missing metadata. Adobe library readback leaves the live Lightroom Classic and Bridge application checks open.

## Adobe XMPCore round trip

The metadata test uses the [public Adobe XMP Toolkit](https://github.com/adobe/XMP-Toolkit-SDK/tree/7093513bd3caaad29da01db0f275d88a39d6bcc2) and the system Expat library to build a separate Mac test executable. It never opens an Adobe catalog. Run it against a built app from the checkout root.

```bash
work=$(mktemp -d)
git clone --filter=blob:none --no-checkout https://github.com/adobe/XMP-Toolkit-SDK.git "$work/sdk"
bash scripts/build-xmp-check.sh "$work/sdk" "$work/xmp-check"
./engine/.venv/bin/python scripts/verify-mac-iptc.py "/path/Studio—Y Photo.app/Contents/Resources" --adobe "$work/xmp-check"
```

The script verifies an initial four-star rating after creating a sidecar from a public RAW. The camera's original rating could override the requested rating during extraction, so the test now sets and reads back four stars in a separate operation. After the AOS preview, Adobe XMPCore changes the rating to five and serializes the packet. AOS must isolate this conflict while updating the other two files. A second preview and retry should update only the conflicted file.

The test exposed an empty TIFF ImageDescription containing spaces. Adobe serialized that field as a nested default-language caption. The original fill operation counted it as existing text and left the spaces in place. The fix recognizes blank standard values and that nested form. Any populated translation, unknown qualifier or unfamiliar structure still prevents replacement. The test reads back the caption, original title, rating, exposure and two keywords. A second check reads French, Mexican Spanish and German text from a JPEG and the newly added city from its separate XMP packet. Apple ImageIO and ExifTool provide additional checks.

Reading the JPEG packet and sidecar separately does not establish which values an Adobe application displays when both exist. Verify import, display, external edits, save and a second import in isolated Bridge and Lightroom Classic sessions before closing the application compatibility check.

## Native folder handoff on Mac

On December 26, 2026, started the packaged Apple Silicon app with an isolated data directory and copies of the three public ARW fixtures in a path containing spaces.

- **e12bf46** opened native panels from Import, backup source, primary backup, second backup, personal profile training and Reconnect. Cancel or Escape returned to the original view at all six entry points. Reopening Import and canceling preserved the selected three-photo folder. Reconnect kept its original path. The temporary bookmark list remained empty.
- **Import and reveal** completed one organize-only import. Reconnect verified all three files and saved the verification. The Finder window selected the exact original displayed in Loupe. Each RAW still matched its source byte for byte.
- **3082247** reopened that catalog on the same Mac. From Shoots, pasting a local path and a percent-encoded file URL each opened Import and showed the three RAWs and both camera models. The import field also accepted the encoded URL. The first plain paste attempt produced no visible change. The repeat succeeded with the library focused. After cancellation the catalog still contained exactly one import job, one verification job, one shoot and three frames.
- **Automated checks** exercised the Tauri drag events in both Chromium and WebKit, including a stale scan, multiple paths, invalid folders and a modal. Clipboard checks covered accented names, spaces, encoded number signs, remote URLs, malformed escapes, traversal and multiple paths.

These observations cover the local panel, clipboard, catalog and Finder selection. A physical cross-window drag, reconnecting an external drive, VoiceOver narration and a clean install and upgrade on another Mac still require separate verification.

## Undo cull after editing

On December 26, 2026, the community build at `2456412` ran against disposable copies of the three public Sony RAWs. Chromium and WebKit each passed 12 folder and shoot checks. The Undo cull test compared all three rendered previews byte for byte and checked saved settings, a manual four-star rating, a pick and a blue label. Shoot names in these tests are workflow labels. These three photos provide no independent wedding quality or competitor evidence.

The packaged engine delivered three JPEGs and a TIFF per run, first from the RAWs and then from three derived JPEGs. Both runs checked original hashes and verified the edited settings, manual decision and stage after Undo cull. A separate restart drill stopped two exports and verified six completed files without duplicates. Reproduce the RAW check with `src-tauri/.packaging-venv/bin/python scripts/verify-mac-delivery.py "/path/to/Studio—Y Photo.app"`.

The SQLite tests in `engine/tests/test_shortlist.py` compare stored recipes, overrides, curves and crops, reject queued or running work and check stale histories. A trigger aborts the final shoot update after history and frame writes. The test inspects both shoots before retrying, then confirms only the requested shoot changed.

### Repeat the isolated browser checks

With the engine development environment installed, run these commands from the repository root on Mac. Linux CI installs the Playwright system dependencies as well.

```sh
npm ci
npm ci --prefix ui
npx playwright install chromium webkit
engine/.venv/bin/python scripts/verify-studio.py
```

The script copies the public sample shoot into a temporary directory, starts a fresh engine with a random local token and launches its own Vite instance. It runs folder, culling and sidecar tests in both browsers serially, then stops the engine and removes the temporary library. Failure screenshots go to `test-results/studio`. Keep the sample directory limited to the three bundled public RAWs.

### Keep tuning photos out of a review

Run the [label kit builder](../scripts/label-culling.py) on each prior source set first. For the new set, pass one `--exclude-key prior-kit/key.json` per previous set. Use the same private shoot IDs across sets. Older keys without decoded image hashes must be regenerated from their original manifest and source files.

```sh
python scripts/label-culling.py build prior-jpegs prior.json prior-kit
python scripts/label-culling.py build new-jpegs new.json new-kit --exclude-key prior-kit/key.json
```

The builder rejects duplicates by original file hash, identical displayed RGB pixels and dimensions, or a shared source URL when supplied. A prior shoot ID excludes that event even when the frames differ. Store URLs and shoot IDs only in private manifests and keys. Share only the Review folder with the reviewer. Manually check event overlap when IDs are missing. Recompression, crops or renamed source pages can hide a match.

On December 26, 2026, the builder processed 230 previously used public JPEGs, then checked another 80 earlier public renders' source photos against the first set. All 310 had distinct decoded images and original hashes. A deliberate repeat stopped before publishing a review. Neither set is eligible for a new independent test. Use their keys to exclude those sources in future.

### Report mixed groups and failed renders

For masked edits, a scene can have lighting, group_size and skin_tone labels. Optionally provide a separate skin_tone label on each main face in the source annotations. A group label describes the scene. It is never copied onto the people in the photo. Unlabeled faces stay in the unknown group. These are supplied labels, with no automatic skin-tone inference.

The score report lists individual face results under `by_face_tone` and scene breakdowns under `strata`. Each breakdown includes the expected number of photos or annotated faces, render failures and votes. The vote totals include missing votes on displayed pairs. A failed render has no ballot entry. Failed photos remain in matching breakdowns even if the entire subgroup failed. Old keys may lack these annotations. Rebuild from frozen source annotations before using subgroup counts. Face counts are descriptive and cannot establish independent wins.

The [builder](../scripts/blind-review.py) checks both input folders when no cohort is supplied. It stores render hashes in the private key and checks them again before masking. A changed input aborts publication of the entire review. With a frozen cohort, missing or invalid inputs appear in the failure list.

A local dry run used 80 pairs of existing AOS and Imagen renders from credited public sources. SHA-256 checks matched all 80 original files. All 160 review PNGs contained only the common ICC profile as image metadata. Chromium and WebKit each exported mock votes for all 80 scenes and 100 faces across 60 single-face, 16 two-face, two four-face and two unmarked photos. The test supplied no individual skin-tone labels. All 100 face results stayed in the unknown group. No human preferences or competitive result can be inferred from these votes.

### Apple sidecar compatibility across macOS versions

On December 26, 2026, the [macOS 15 diagnostic](https://github.com/eyerke/aos-photo-community/actions/runs/51915641323/job/160510812034) read the city from Apple's own XMP and a bare XMP document. ImageIO rejected the same city with an XML declaration or an XMP packet wrapper. All 16 wrapped variants failed there, including both attribute and element forms and padded packets. Local macOS 26.6.2 accepted all 16. This explains why local testing alone missed the issue.

Build `21fd965` writes bare XMP documents and still accepts older wrapped inputs. Existing files stay unchanged until an explicit write. Run `bash scripts/check-imageio.sh` on Mac to verify both the Apple control and a city-only packet from the engine. The packaged test separately requires Apple ImageIO to read the original JPEG, a city-only sidecar and a RAW sidecar containing accented text and a rating. Adobe XMPCore and ExifTool provide separate checks.


### Staged XMP conflict recovery

On December 26, 2026, the [engine tests](../engine/tests/test_sidecar_delivery.py) used temporary originals to test changes after planning, including a newly created staged copy, a modified staged copy and a new adjacent XMP. A separate case replaced the staged bytes as the engine flushed its temporary file. The writer detected the new contents, kept the external edit and removed its temporary output. A subsequent approved write retained a backup. The same test covers an offline original and a symbolic link in place of the staged file.

The [packaged check](../scripts/verify-mac-delivery.py) wrote one selected XMP, obtained a fresh plan, changed the staged file externally and attempted to use the old approval. The file stayed byte-identical to the external version. The check used copies of the three public Sony RAWs. This covers on-disk metadata only. Lightroom changes held in a catalog remain invisible until saved to disk.

### Closed catalog comparison

December 26, 2026 · Apple Silicon build `4de9dbb`. In an isolated library, **Presets → Create a style → Browse** opened the native single-file panel. Cancel preserved a draft path. Choosing a temporary SQLite file named `Picker Test.lrcat` returned its full path with the space intact and left **Check catalog** available. The file checksum stayed unchanged. No real catalog was tested. Browser tests mock native selection, reject an incorrect extension and verify zero automatic scans. The write review test checks column order, numeric ratings and exposures, and readable pick flags. The packaged engine check verifies the reported catalog and sidecar rating values.

December 26, 2026 · [Catalog checks](../engine/tests/test_catalog_review.py) used generated SQLite tables and disposable files only. They distinguished two files with the same name in separate folders, excluded a virtual copy, reported a missing master, ignored a nested look adjustment, and flagged a rating and exposure difference. A catalog change invalidated approval. Creating a Lightroom lock during the temporary write preserved the prior sidecar. A simulated full disk left the last successful inventory snapshot intact. One of two develop records had an available original, even though two records across the entire catalog were online. The measured pairing rate was 50%.

[Packaged delivery](../scripts/verify-mac-delivery.py) created a temporary catalog from a public RAW's actual generated XMP. The engine reported a match, then detected a rating change made only in the catalog. Both inputs retained their bytes during each check. Chromium and WebKit separately exercised the review interface with mocked comparison responses, including a stale approval and a narrower retry selection. These checks do not establish compatibility with every version of Lightroom Classic. A real Lightroom import, save, external change and reimport are outstanding.

### Lightroom crop and local edit protection

December 26, 2026 · Build `c15c2e2`. WebKit connected to the packaged engine using three disposable public Sony RAW copies, their actual exported XMP and a generated SQLite catalog. One matched, one had incomplete crop data and one had a 12.5% left edge versus 0%, −2° versus 0°, texture 18 versus −10, blue hue −15 versus unknown, a blue curve difference and local edits. Review flagged showed two photos. Keeping checked matches retained one. The differences table remained visible at widths of 1440, 1100, 740 and 390 pixels. A direct attempt to write the mixed batch returned HTTP 409. The database, three originals and three sidecars retained their hashes.

In [packaged metadata recovery](../scripts/verify-mac-iptc.py), Adobe XMPCore changed the rating, crop, blue hue, ordered blue curve and a nested local exposure between preview and save. AOS protected the edited packet, updated the other two photos and changed only the conflicted file after a fresh preview. Apple ImageIO and XMPCore independently read back the three curve points and local exposure of 0.25 alongside the global values. As negative controls, changing only the middle curve point from 134 to 135, the nested exposure from 0.25 to 0.26 or the left edge from 0.125 to 0.126 caused both readers to reject each altered copy and identify the affected field. With all tested global values matched, the packaged catalog check still flagged the Adobe local edit alone. The same test without the SDK covers a concurrent rating change.

This measures packet survival and comparison of supported fields. No real Lightroom catalog, interactive Bridge session or visual mask rendering was involved. An unrecognized format can still contain edits. Use staging to inspect those files separately.

### Apple Photos handoff

December 26, 2026 · Apple Silicon build `9218783`. An isolated AOS library imported, culled and edited three public Sony RAWs. The proof sheet selected two. Full-Resolution Print exported two JPEGs totaling 37,058,324 bytes. Both decoded with embedded sRGB profiles at 6024 × 4024 and 8130 × 5564. The native confirmation showed two JPEGs. Cancel returned zero added, left both JPEGs intact and created no Photos receipts. No system Photos library was read or modified in this check.

- [Rust tests](../src-tauri/src/photos.rs) inject authorization and save results. They exercise denial, cancellation, unavailable permission configuration, a failed second save, retry without re-adding the first, a repeat import, stopping after the current photo, changed files, symlinks and an unconfirmed receipt. They never grant a real permission.
- [Browser tests](../tests/e2e/delivery.spec.ts) simulate native commands. A mixed JPEG, TIFF and XMP export offers one JPEG to Photos and two images to Share. They exercise denied access, retry and duplicate reporting. This test exposed duplicate action panels after an error. Separate keys now preserve one Photos panel.
- [Packaged recovery](../scripts/verify-export-restart.py) verified six JPEG paths, sizes and filesystem identities after two forced stops. The disk image verifier requires an add-only purpose string and rejects a Photos read-purpose string.

Still required in a disposable macOS user account with sync off: grant and deny actual access, verify the resulting Photos assets and metadata, check restricted access, interrupt an active transfer, retry and compare library counts. The native confirmation test proves cancellation only.

## Keyboard review and delivery

December 26, 2026 · Community build `15fb6f3`. Run `engine/.venv/bin/python scripts/verify-studio.py` with both Playwright browsers installed. The clean run passed 29 checks per browser in 3.1 minutes total. UI type checking, lint, 12 unit tests and the production build also passed.

- At 1100 × 720, Tab and keyboard activation took three public Sony RAWs through import, review, editing and export. WebKit used Option–Tab. Home and End saved 0% and 150% intensity. An injected HTTP 503 on Page Down restored 150%. Left Arrow then saved 149% and cleared the error.
- The grid test reused one public frame to simulate 854 entries. Fewer than 80 tiles were mounted after the jump to the end. The test checked one Tab stop, row position, paging, rating focus, a three-frame burst and zero decision requests when holding Reject on its cover. This measures navigation behavior. It cannot establish decode speed or culling quality across 854 distinct photos.
- On macOS the rebuilt app reopened a disposable catalog and retained the second frame’s four stars. F2 reached the first star from window focus, Right moved to two stars and Escape returned to the photo. Native labels exposed each pick or reject once. A subsequent three-star change on the second frame was confirmed by reading back the catalog. Spoken VoiceOver output and picker behavior remain untested.
- The local package reused the unchanged native host and frozen engine. A separate delivery check recorded 1.59 s boot, 4.01 s from import to proof and 12.60 s for export and verification. Four files and six additional 16-bit TIFFs passed. ImageIO and Adobe XMPCore metadata checks passed. Two forced stops recovered six JPEGs without importing them into Photos. The disk image passed integrity and signature checks. Gatekeeper rejected the local ad hoc signature. Notarization is deferred.

## Matched print regressions and masked review

December 26, 2026 · Mac engine `15fb6f3`, diagnostic and review tools `3c48c87`. The two tuning sets contained 310 distinct public JPEGs. Their SHA-256 digests matched the frozen lists before and after processing. Each set ran in a separate temporary catalog through automatic import, culling, editing and quality-95 print JPEG export with XMP. The 230-photo run took 187.73 seconds and the 80-photo run 67.03 seconds. The jobs overlapped. All 620 files were delivered with no skips. Verification checked JPEG profiles, XMP prediction IDs, ratings and pick states.

**Culling.** The automatic pass kept all 310 photos. It made no selection between these unrelated scenes. All 230 eye states in the larger set matched the previous run by source hash, including seven closed and nine partial. The smaller set reported one closed and three partial. Matching previous output measures stability. Photographer judgments are still needed for precision, must-keep recall and event coverage.

**Rendering.** The 230-photo run used saved print deliveries from `23b4131` as its baseline. Across 400 measurable main faces and one tiny excluded sample, mean near-clipped cheek area fell by 0.393 percentage points to 0.069%. The maximum increase in white clipping over the 222 qualifying bright regions was 1.018 percentage points. The largest increase in crushed dark samples was 0.0032 points. Across 73 groups the maximum spread of face lightness changes was 0.248 L*. No qualifying cheek region across either set gained more than two percentage points of near-clipping over its original.

**Matched 80.** The set includes 40 portraits and 40 wedding photos. A fresh AOS ey@1.0.0 export and the archived AOS delivery from the earlier 80-photo study were measured against the same saved Adobe Camera Raw renders of Imagen True Tone Portrait JPEG edits. Both sides use mean CIELAB samples from the same fixed cheek ellipses here. The previous study used medians and a different aggregation order, so use only the paired values below for comparisons. No new Imagen run or cloud charge. Two frames without marked faces remain in the scene review. On the remaining 78, average the distances for all marked faces in each photo before averaging photos. An absolute difference of at most 0.1 counts as similar.

| Mean distance to the saved render | Earlier AOS | Current AOS | Closer / similar / farther |
| --- | ---: | ---: | ---: |
| L* | 4.302 | 3.864 | 43 / 11 / 24 |
| a*b* plane | 4.569 | 3.563 | 55 / 9 / 14 |
| ΔE76 | 6.675 | 5.722 | 52 / 10 / 16 |

The following overlapping diagnostics give every marked face equal weight. Bins use the mean CIELAB value of two fixed cheek regions in the source. Bright means L* ≥ 70, dark means L* < 40, and strong color means chroma above 35. These are pixel measurements. They do not identify complexion, determine whether lighting has a cast, or establish accurate color.

| Sample | Faces | Earlier ΔE76 | Current ΔE76 | Earlier L* gap | Current L* gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bright | 11 | 9.022 | 7.318 | 5.982 | 4.317 |
| Midrange | 69 | 6.371 | 5.579 | 4.040 | 3.815 |
| Dark | 20 | 5.498 | 5.451 | 3.270 | 3.353 |
| Strong color | 21 | 6.217 | 6.041 | 3.451 | 3.481 |
| Group | 40 | 5.972 | 5.969 | 3.526 | 3.604 |

Review the higher lightness gaps in dark, strong-color and group samples. Against the saved reference, 33 of 100 faces differed by more than 5 L*, 30 by more than 5 in the a*b* plane, and one of 18 groups had a range of signed lightness differences above 5 L*. Two individual faces moved more than two units farther away in the a*b* plane. A smaller distance can still represent a less desirable edit. There are no human preferences from this run.

**Reproduce.** Use full-size uncropped JPEGs with matching stems and orientation. Keep the same ordered source boxes in all runs. The optional reference measures both versions against a third fixed rendering. Omitting it still compares the two deliveries.

```sh
engine/.venv/bin/python scripts/check-face-highlights.py frames.json originals current \
  --baseline earlier --reference fixed-renders > measurements.json
```

The script applies display orientation and sRGB conversion. It checks original hashes and dimensions but cannot detect a misnamed output or a crop preserving dimensions. Verify render identities separately. For scene diagnostics it samples matching source coordinates on a grid up to 1,024 pixels per side. Bright near-neutral pixels have encoded luma from 180 to below 250 with RGB range ≤ 24. Dark pixels have luma from 8 to below 55. Require at least 100 samples, then measure output luma ≥ 253 or ≤ 3 respectively. Cheek near-clipping uses any channel ≥ 254 at full resolution. These thresholds flag areas for inspection. A bright near-neutral region may be fabric, a wall or sky.

**Masked review.** All 160 JPEG hashes matched the saved review key. The candidate appeared on each side 40 times. Both browsers completed mock ballots for 80 scenes and 100 faces. Use **Save votes** to keep a partial JSON file and **Load votes** to resume the same review. Unknown IDs, conflicting votes and other sessions are rejected before any merge. **Next unrated** cycles through missing scenes and then missing faces. Keep the key and measurements separate from the reviewer folder.

## Shortlist eye uncertainty

December 26, 2026 · Tested the packaged engine from `15fb6f3`. Both catalogs used the same target for all four preview variants. Each preview left decisions unchanged. Each application matched the preview exactly. Undo restored 130 flags on each large run and 40 on each small run with no skips. A database comparison after each undo verified picks, ratings, labels, manual locks, adjustment sliders, crop, local settings and intensity.

| Selected / input | Mode | Blink warnings before skipping | Warnings after skipping | Uncertain after skipping | No detected face after skipping |
| --- | --- | ---: | ---: | ---: | ---: |
| 100 / 230 | Exact count | 5 | 0 | 30 | 4 |
| 100 / 230 | Variety | 9 | 0 | 45 | 13 |
| 40 / 80 | Exact count | 0 | 0 | 5 | 0 |
| 40 / 80 | Variety | 2 | 0 | 10 | 1 |

The [shortlist](MACOS.md#review-a-shortlist) in `8921fe4` gives uncertain picks their own filter. The UI test supplied controlled eye states for a three-RAW library to distinguish unknown, partial and no-face classifications. The counts above are from actual classifications, without overrides or human judgments. Locked or explicitly pinned picks may still have warnings.

In a separate WebKit run the production UI connected to both public catalogs through the packaged engine. With Variety and warning exclusion enabled the filter listed exactly 45 and 10 uncertain picks, respectively. The larger list started with 24 cards. Expanding it and opening the last photo showed 45 of 45. The smaller list reached 10 of 10. Neither preview wrote new decisions.

A file-based recovery drill also loaded a partial mock ballot with all scenes and 99 of 100 faces. Both browsers resumed at the third face in a four-person photo. Importing the remaining vote and saving again produced data identical to the original complete ballot. The separate automated test covers conflicting votes, incorrect sessions, unknown face IDs and resuming a skipped scene.

Local verification for `8921fe4` included 66 Playwright checks in 3.5 minutes, 33 per browser. The app reused the byte-identical engine from `15fb6f3`. The new disk image passed checksum, mount and strict signature checks. The packaged three-RAW test recorded 1.71 seconds to boot, 4.66 seconds from import to proof and 13.05 seconds for export and verification. The data-store integration test remained skipped. The local signature remains unsuitable for public Gatekeeper distribution.

## Shortlist group inspection

December 26, 2026 · Reimported two disjoint, hash-checked public Commons sets with the frozen Apple Silicon engine. The source hashes still matched afterward. These are existing development sets. The engine and detector were identical across both runs.

| Input photos | Photos with faces | Groups | Detected faces | Photos with warnings | Exact target | Warnings in picks | With skip enabled |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 230 | 207 | 76 | 418 | 16 | 120 | 7 | 0 |
| 80 | 78 | 19 | 103 | 4 | 40 | 0 | 0 |

Each preview reached its target. All 20 warnings also appeared at frame level. No incremental detections were measured on this set. The secondary-only case uses controlled face scores in `engine/tests/test_shortlist.py` and `tests/e2e/shortlist.spec.ts`. Neither the scores nor the preview counts measure blink precision or photographer preference.

A WebKit pass on `9829ab6` stopped on a three-face wedding photo with only two faces accessible. Four boxes across the two sets extended outside the original image. Build `0179513` uses the visible portion for zoom while retaining the stored box for tracking. To repeat the check, open **Shortlist → All**, find each photo with detections by filename, decode its full preview, press **F** once per saved face, compare every displayed index and total with the stored list, then press **Escape** twice. WebKit reached all 521 positions on 285 photos, including 95 groups and a 17-face photo. This verifies navigation through recorded detections. It cannot count undetected people.

Build `59174c7` added corner marks. On another WebKit pass all 521 displayed statuses agreed with the expected score bands, and the visible center of each saved face fell inside the active marker. The four edge cases were included. This checks rendering and ordering against detector output, without assigning human labels.

Run `engine/.venv/bin/python scripts/verify-studio.py --app "/path/to/Studio—Y Photo.app" shortlist.spec.ts` for the isolated browser regression. It includes a face crossing the right edge, checks the visible center after zoom and verifies reverse cycling, focus restoration and a 320-pixel viewport.

## Large delivery receipts

December 26, 2026 · The saved preview now checks the requested image using a single receipt snapshot. Both native handoffs still check all images. The Shortcuts helper validates recorded lists without accessing the photos. It cannot establish whether a file has changed since export.

For an isolated filesystem timing, create 3,000 separate 300 × 240 sRGB JPEGs from the same generated color patch. Record each file’s device, inode, modification time in nanoseconds and size. Supply the same in-memory job to `_saved_preview` for indices 0, 1499, 2999, 10, 902, 2026 and 2200. Check for PNG bytes on every call. Median time on this Mac was 126.77 ms before and 0.42 ms after. This isolates filesystem work and a small decode. It excludes catalog reads, HTTP, browser rendering and full-size file decoding.

The browser regression in `tests/e2e/delivery.spec.ts` uses 3,000 simulated rows, three image and sidecar extensions, 320 to 1,280 pixel windows, a page boundary, a preset search and keyboard focus restoration. The paired RAW export test separately decodes an actual saved TIFF.

The replacement tests in `engine/tests/test_wave14_export.py` swap a JPEG for another file with the same byte count and modification time immediately after linking or during gallery creation. The previous build accepted both. The new build rejects both and preserves the replacement. The packaged restart drill additionally substitutes identical bytes on a different inode after export, then checks refusal of that preview and both native handoffs while another preview stays accessible.

**Packaged public run.** Build `5eb3bee` imported 54 hash-checked Commons JPEGs from the existing 80-photo set. During a web and print export, a test process replaced the first saved JPEG with a different inode of the same size and modification time. The job failed. Preview, Share and Photos receipt requests each returned HTTP 409. A new export wrote 108 new files and kept the replacement untouched. Both handoff lists contained 108 paths. All 54 source hashes matched. No files were sent to Photos.

WebKit reopened that job using a staged session recovery key and filtered the receipt to the print folder. All 54 previews decoded in the expected order. Escape returned focus to the final file on page two. Time from navigation to browser decode was 67 ms median and 84 ms at the 95th percentile on this run, including automation overhead. No new Imagen comparisons or independent quality scores were collected.

## Color grading and effects in closed catalogs

December 26, 2026 · Apple Silicon build `95a07e1` and a disposable Lightroom-shaped SQLite database. The original 25 regression cases all failed on the earlier reader. The expanded 81-test catalog suite passed, including malformed settings, duplicated keys, nested profile parameters, removal of existing color mixer adjustments, an actual AOS grade packet and changed grain patterns.

Run `engine/.venv/bin/python scripts/verify-mac-delivery.py "/path/to/Studio—Y Photo.app"` on a Mac with the Swift toolchain. The verifier edits copies of three public Sony RAWs, writes an adjacent XMP and uses the bundled ExifTool to set 28 color and effect fields. The packaged reader found all 28 differences. After updating the synthetic catalog to match, the warnings cleared. Both checks left the input files unchanged. A separate guarded write to a conflicting photo returned HTTP 409 with unchanged catalog and XMP bytes.

Apple ImageIO rejected the raw ExifTool XML in this session. Changing single quotes to double quotes on a test copy made that packet readable. The durable check instead stages an IPTC city update through AOS and asks ImageIO to read all 28 values from the resulting XMP. They matched. The original adjacent packet was preserved.

WebKit used the packaged UI and actual comparison response at widths 320, 390, 740, 784, 1100 and 1440. The table and list stayed within their containers. Clicking a hue value kept all three photos selected. The write button remained disabled. This does not verify application-level behavior in Bridge or Lightroom, or compatibility with different real catalog versions.

## Face Light preview and print comparison

December 27, 2026 · Mac previews 1.3.9 and 1.3.11, Starter Profile (ey@1.0.0). Both used the same verified public sources in separate disposable catalogs. The run imported, culled, edited and exported full-size print JPEGs. The 80-photo set has 40 portraits and 40 wedding scenes. The other 230 are a regression set. Both sets informed development and remain excluded from independent evaluations. The reference is the same archived Adobe Camera Raw rendering of Imagen True Tone Portrait edits used in [the earlier comparison](#matched-print-regressions-and-masked-review). No new Imagen submission or human votes.

**Comparison method.** Both versions use the same normalized cheek regions, converted from the display image to CIELAB. Average the errors over marked faces within each photograph, then weight photographs equally. Lower numbers mean closer to the archived render. They do not establish a better edit. An absolute change of at most 0.1 counts as similar. Two scenes with no marked faces remain outside the numerical comparison.

| Mean gap to archived render, 78 photos | 1.3.9 | 1.3.11 | Closer / similar / farther |
| --- | ---: | ---: | ---: |
| Lightness L* | 3.693 | 3.608 | 26 / 29 / 23 |
| a*b* distance | 3.421 | 3.145 | 44 / 8 / 26 |
| ΔE76 | 5.521 | 5.232 | 43 / 6 / 29 |

**Individual faces.** These overlapping buckets weight faces equally and use the earlier source lightness and chroma thresholds. They describe pixel values, not complexion or the physical cause of a cast.

| Source sample | Faces | 1.3.9 ΔE76 | 1.3.11 ΔE76 | 1.3.9 L* gap | 1.3.11 L* gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bright | 11 | 7.147 | 6.178 | 4.045 | 3.708 |
| Midrange | 69 | 5.489 | 5.364 | 3.802 | 3.747 |
| Dark | 20 | 4.871 | 4.528 | 2.683 | 2.709 |
| Strong color | 21 | 5.897 | 5.740 | 3.211 | 3.208 |
| Group | 40 | 5.805 | 5.614 | 3.473 | 3.460 |

Dark samples moved slightly farther away in lightness despite lower overall color distance. For further review, p541 moved more than two ΔE76 farther from the reference. Four faces from p541, p534 and w357 moved more than two units farther away in the a*b* plane. On the 18 groups, the mean within-photo range of signed lightness differences to the reference fell from 2.126 to 2.089 L*. A global offset cancels out in this measure. It catches opposing shifts on two faces even when they have identical absolute errors.

**Preview check.** Supply uncropped JPEG previews named to match the full-resolution delivery files. Keep original source orientation and framing consistent. The script checks aspect ratios within one pixel of resizing error, but it cannot detect a crop that retains the aspect ratio. It recomputes each cheek region at preview resolution and reports any with fewer than ten pixels separately. The optional reference still requires a baseline.

```sh
engine/.venv/bin/python scripts/check-face-highlights.py frames.json originals edited \
  --baseline previous --reference archived --previews previews
```

**Clipping and performance.** The 230 additional photos yielded 400 measurable faces across 207 images. One tiny region was excluded. Near-clipping in the sampled cheeks averaged 0.0459%, up 0.0029 percentage points, with a largest increase of 0.98 points. No bright-neutral clipping increase in 222 measured regions and no shadow clipping increase across 230 photos. The largest change in within-group lightness spread was 0.665 L* across 73 groups. Neither set produced a face above the two percentage point increase threshold relative to source.

In a local timing run on 12 photos at up to 1,024 pixels, six interleaved calls per version per photo, median face processing went from 21.0 to 27.3 ms and p95 from 61.9 to 83.2 ms. Exports were active during this check. These are timings for the face operation alone. Live slider latency and whole-shoot throughput require separate tests.

**Small faces.** Six cheek regions in three 1.3.11 previews exceeded a two ΔE76 gap to the matching print JPEG. To isolate compression, regenerated the same 18 measurable faces from saved settings in an isolated catalog. The standard quality 90, 4:2:0 previews reproduced the saved previews pixel for pixel. Switching only the sampling to 4:4:4 reduced the mean gap from 1.806 to 0.855 and left one flag. Matching the print encoder at quality 95 and 4:4:4 removed all six flags at a 48% file size cost on those three photos. Their previews and exports shared the same dimensions. Larger originals, crops and different encoders can still differ.

Preview 1.3.12 preserves full color sampling when a main face spans 40 pixels or less on its shorter side in the preview. This affected 23 of 310 newly edited photos. The total size of the 620 Before and After files rose by 7,239,333 bytes (3.95%). This measures new preview files only. It excludes other caches and the original images.

| After preview compared with print | Faces | Mean ΔE76 | 95th percentile | Maximum | Above 2 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 80 photos · 1.3.9 | 100 | 0.110 | 0.334 | 0.522 | 0 |
| 80 photos · 1.3.11 and 1.3.12 | 100 | 0.106 | 0.289 | 0.580 | 0 |
| 230 photos · 1.3.9 | 400 | 0.292 | 0.964 | 2.393 | 3 |
| 230 photos · 1.3.11 | 400 | 0.325 | 1.199 | 3.086 | 6 |
| 230 photos · 1.3.12 | 400 | 0.174 | 0.542 | 1.143 | 0 |

Reimported and exported all 310 sources with the signed 1.3.12 engine. Its engine and ExifTool directories matched the notarized archive byte for byte. All 310 print exports matched 1.3.11 in decoded pixels, dimensions and sRGB profile data apart from profile creation time. All 310 pick, star, eye and automatic face treatment activation records matched 1.3.9. A separate upgrade test re-exported the 80 earlier edits from a copy of the 1.3.9 catalog with the same pixel and profile checks. Stored sliders and local adjustments were unchanged.

## Eye repair sources in a moving group

December 27, 2026 · Private Mac previews 1.3.12 and 1.3.13. This checks source recommendations before repair. A frame suggested by an older build could subsequently fail the time or pose check. No wrong link in this test establishes that a repair was saved.

**Timing and head angle.** The earlier code reused the sharpest eyes for the whole burst. A controlled two-person burst reproduced an early target offered a source five seconds later, a turned head preferred over a compatible pose and a target incorrectly marked repairable. The new lookup checks each target separately. Automatic recommendations, manual choices and the final repair now use the same criteria.

**Picker performance.** Seeded a disposable SQLite catalog with one target and 119 compatible same-burst sources. Compared the two versions of the service in the same process. Measured 11 calls after a warm-up and checked equality of the complete result. The median lookup fell from 43.24 to 1.14 ms and the number of database reads fell from 361 to five. This excludes file reads, decoding and display. The separate four-person synthetic assignment benchmark took 0.053, 0.402 and 1.652 ms at 12, 120 and 500 frames with target-specific validation.

**Motion.** Reused the [Head Tracking 21](https://motchallenge.net/data/Head_Tracking_21/) geometry and development split from [burst tracking](#burst-tracking-under-motion). No images or eye labels enter this test. For each ten-frame burst at 5 fps, simulate a blink at every fourth position using frame and spatial indices. Assign deterministic sharpness values independently of the real track identities. An opportunity means the labeled person has a simulated open appearance within 1.5 seconds. For each proposed source, check time first, then whether the two boxes belong to the same labeled person. Incomplete bursts use only the available frames. An unavailable source includes both absent people and missed matches.

Run the current script with each engine version, using the same verified labels archive. The comparison used the engine at ef708a4 and the 1.3.13 candidate.

```sh
engine/.venv/bin/python scripts/benchmark-tracks.py /path/HT21Labels.zip --split development --sources
engine/.venv/bin/python scripts/benchmark-tracks.py /path/HT21Labels.zip --split evaluation --sources
```

| Split | Targets | Opportunities | Correct 1.3.12 → 1.3.13 | Outside 1.5 s | Wrong person in window | Unavailable |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 development | 688 | 684 | 608 → 631 | 23 → 0 | 24 → 24 | 33 → 33 |
| 02 | 5,304 | 5,244 | 4,904 → 5,167 | 263 → 0 | 11 → 11 | 126 → 126 |
| 03 | 1,600 | 1,542 | 1,337 → 1,399 | 62 → 0 | 53 → 53 | 148 → 148 |
| 04 | 1,600 | 1,584 | 1,484 → 1,551 | 67 → 0 | 6 → 6 | 43 → 43 |
| 02–04 total | 8,504 | 8,370 | 7,725 → 8,117 | 392 → 0 | 70 → 70 | 317 → 317 |

Seventy suggestions still cross identities. Choosing the closest source among candidates with at least 75% of the best simulated sharpness reduced wrong links from 24 to 19 on development but only from 70 to 69 on the other three sequences. Mean simulated sharpness fell from 86.53 to 82.53. Kept the existing sharpness order. Future work needs independently labeled wedding sequences, real expressions and a visual check of each repair.

**Rendered pair.** Replayed the [controlled wedding fixture](PROGRESS.md#december-26-acceptance-review) on both signed engines. A partial blink gained a whole-photo alternative. The base retained two stars and a reject, the open-eye frame five stars and a pick. Exported print JPEGs before repair, after manual repair and after undo. Both versions returned identical decoded pixels for corresponding outputs, undo restored the original export, and input hashes were unchanged. One simulated blink on two copies of a public photo cannot establish real-world repair quality.

## Inspecting a repaired portrait

December 27, 2026 · Apple Silicon, build 1.3.14. The [controlled wedding pair](PROGRESS.md#december-26--group-blink-repair-and-reusable-presets) has two photos of the same two people. One blink is simulated. Use a disposable copy of the fixture and an extracted, signed app.

```bash
AOS_MEASURE_EYE_REVIEW=1 AOS_PUBLIC_BLINK_FIXTURE="$pair" \
  engine/.venv/bin/python scripts/verify-studio.py --app "$app" group-repair.spec.ts \
  -- --grep 'group repair uses'
```

The test holds and releases Space 20 times per browser. Time starts at the keyboard event and ends when the expected Loupe image decodes and the correct four tiles are loaded or drawn. Separate assertions compare every canvas to its window in the active proof. This measures a warm preview within the packaged UI, excluding repair generation, initial load, native window overhead and display latency.

| Browser | Original median | Original p95 | Repaired median | Repaired p95 |
| --- | ---: | ---: | ---: | ---: |
| WebKit | 11 ms | 13 ms | 15.5 ms | 16 ms |
| Chromium | 15.2 ms | 16.2 ms | 31.8 ms | 32.4 ms |

An earlier WebKit run on the signed staging copy measured 13 ms and 16 ms medians and no new proof requests during the 20 comparisons. Another check compared decoded 1,280 × 1,740 print JPEGs on 1.3.13 and 1.3.14. Both changed 223,814 pixels after repair, yielded identical pixels between versions at each step and returned to the original after undo. See the [catalog upgrade check](LAUNCH_CHECKLIST.md#7-test-the-upgrade-before-replacing-an-installation) for reopening an active repair across versions.

## Following a moving group in both directions

December 27, 2026 · Mac previews 1.3.15 (b4c110f) and 1.3.16. The new tracker checks whether motion from later frames supports the estimate from earlier ones. It uses position and size within one burst. A missing detection or unresolved tie can break the track. It does not use face recognition.

### Labeled boxes and simulated blinks

Use the [motion protocol](#burst-tracking-under-motion) and [source scoring rules](#eye-repair-sources-in-a-moving-group) with the 1.3.16 scripts and each engine. Motion settings were selected on [Head Tracking 21](https://motchallenge.net/data/Head_Tracking_21/) sequence 01 and frozen before evaluation on 02, 03 and 04. These sequences have been used for earlier benchmarks. Offset zero is the primary sample. Offsets 1 through 4 select the other four sets of frames at the same stride. These are different frames of the same videos.

```sh
for offset in 0 1 2 3 4; do
  engine/.venv/bin/python scripts/benchmark-tracks.py /path/HT21Labels.zip --split evaluation --sources --offset "$offset"
done
```

| Measure | 1.3.15 | 1.3.16 |
| --- | ---: | ---: |
| Correct adjacent links of 29,104 possible | 28,596 | 28,810 |
| Wrong links | 170 | 67 |
| Missed links | 508 | 294 |
| Tracks containing multiple people | 159 / 5,250 | 65 / 5,139 |
| Correct suggestions for 8,504 simulated blinks | 8,117 | 8,178 |
| Wrong person suggested | 70 | 20 |
| No suggestion | 317 | 306 |
| Correct suggestions for 33,992 additional simulated blinks | 32,499 | 32,803 |
| Wrong person suggested on additional frames | 346 | 126 |
| No suggestion on additional frames | 1,147 | 1,063 |

The same person had an available simulated open-eyed frame for 8,370 primary and 33,502 additional targets. Neither version returned a source beyond the time limit. Reversing time and shuffling detection order preserved all 31,150 links in a separate 116-burst check. These tests isolate matching. They do not evaluate actual eye detection or repaired pixels.

### Packaged Mac cull

Run once per public clip from 01 through 04 with each signed app. For example, use [sequence 03](https://motchallenge.net/sequenceVideos/HT21-03-raw.mp4). The script verifies the inputs and assigns increasing timestamps across minute boundaries.

```sh
engine/.venv/bin/python scripts/benchmark-mac-tracks.py "/path/Studio—Y Photo.app" /path/HT21Labels.zip /path/HT21-03-raw.mp4
```

Counts show 1.3.15 → 1.3.16. Geometric overlap connects actual detections to labeled heads. Wrong links are apparent errors under this proxy. Unscored links have no reliable label at one or both ends.

| Sequence | Frames | Possible | Correct | Apparent wrong | Missed | Unscored |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 86 | 179 | 175 → 176 | 1 → 0 | 4 → 3 | 2 → 2 |
| 02 | 663 | 4 | 4 → 4 | 0 → 0 | 0 → 0 | 6 → 6 |
| 03 | 200 | 296 | 252 → 257 | 3 → 2 | 44 → 39 | 13 → 13 |
| 04 | 200 | 2,782 | 2,777 → 2,776 | 11 → 5 | 5 → 6 | 157 → 156 |
| Total | 1,149 | 3,261 | 3,208 → 3,213 | 15 → 7 | 53 → 48 | 178 → 177 |

Sequence 04 dominates the total and lost one correct link while avoiding six apparent errors. Sequence 02 contributed only four scorable opportunities despite its length. The signed and staged builds returned identical counts. These are pedestrian videos. A photographer still needs to verify identity, expression and repair quality on independent wedding bursts.

**Cost.** Over 121 interleaved trials on the first ten development frames, median association time in milliseconds rose from 0.014 to 0.026 for one face, 0.051 to 0.120 for up to four, 0.212 to 0.537 for up to twelve and 0.966 to 2.390 for up to 32. A 500-frame stress check with up to 32 faces rose from 50.1 to 92.6 ms. These local timings exclude detection and rendering and can vary with system load.

## Exposure preview versus the saved image

December 27, 2026 · Mac preview builds 1.3.17 and 1.3.18. The first internal build added a live meter and retained the old brightness multiplier. On the [controlled wedding image](PROGRESS.md#december-26--group-blink-repair-and-reusable-presets), raising exposure from +0.30 EV to +1.30 EV predicted 22% clipped highlights. The saved preview measured 2.5%. Build 1.3.18 uses the same camera response tables as the engine, estimates the scene brightness behind each displayed tone and reapplies exposure through the tone controls. JPEGs use a separate display response. This changes the temporary display only.

**Screen comparison.** Use a disposable catalog with the three public sample RAWs and the controlled wedding JPEG. Run the packaged interfaces in WebKit at 1,440 × 900 in dark mode. For each photo use its starting exposure rounded to hundredths and type offsets of ±0.25, ±0.50, ±1 and ±1.50 EV. Capture the edited image alone with warnings off while the number is uncommitted. Press Enter, wait for a new decoded image and the meter to settle, and capture the same area. Return to the starting value before each subsequent change. For each pair compute mean absolute RGB difference across the screenshot in 8-bit levels. Average the cases with equal weight.

| Source | Cases | Brightness multiplier | Camera response |
| --- | ---: | ---: | ---: |
| Wedding JPEG | 8 | 5.49 | 1.96 |
| Sony A7R II compressed RAW | 8 | 17.15 | 2.50 |
| Sony A7 III 0009 RAW | 8 | 15.50 | 3.09 |
| Sony A7 III 0010 RAW | 8 | 16.36 | 2.97 |
| All | 32 | 13.62 | 2.63 |

Error fell in every case. The 24 saved RAW screenshots matched pixel for pixel between builds. The first two independent imports of the JPEG produced different saved screenshots. The JPEG row uses a repeat with both interfaces connected sequentially to the same running engine and catalog. All eight saved JPEG responses and saved screenshots then matched exactly. The source of the across-run difference remains unconfirmed. At +1 EV on that photo, the new meter predicted 1.4% against 2.5% saved. At +1.5 EV both read 5.5%. Reduced error still leaves visible differences. These are tuning fixtures, not a measure of independent photographer preference.

**Run the regression checks.** The one-stop RAW check compares actual preview and saved image screenshots against the earlier numerical multiplier applied to the starting screenshot. It requires an error reduction of at least 35% on this fixture and undoes the adjustment. The six-patch check tests black, near-black, gray, near-white, white and a saturated green. It checks both overlay colors, independent switching and an untouched Before image.

```sh
engine/.venv/bin/python scripts/verify-studio.py --app "$app" --library adjustments.spec.ts -- --grep 'one stop RAW|clipping maps|Quick exposure'
engine/.venv/bin/python scripts/verify-studio.py --app "$app" delivery.spec.ts -- --grep 'adjustments change|histogram recovers'
```

**Response time.** With the wedding image warm at 1,440 × 900, move the Exposure thumb 48 times per condition. Record the interval between the pointer event and the first completed canvas stroke for the updated graph, allowing a redraw before each next move. Ignore the initial image load. All 192 moves produced a draw, with zero render requests and zero save requests during movement. Times measure the graph update, excluding display scanout, full image composition and the final save.

| Browser | Warnings | Median | p95 |
| --- | --- | ---: | ---: |
| WebKit | Off | 15 ms | 17 ms |
| WebKit | On | 15 ms | 17 ms |
| Chromium | Off | 17.3 ms | 19 ms |
| Chromium | On | 17.6 ms | 18.8 ms |

The meter samples up to 192 pixels on its long edge. Detail and local masks are estimates during movement. A synthetic 192 × 128 stress test with 100 face boxes reduced median meter computation from 5.50 ms to 0.40 ms by visiting each ellipse's bounds. The complete bin output matched the earlier implementation for 141 inputs at each of six workloads. This timing excludes the UI.

## Face comparison after reframing

December 27, 2026 · Mac preview 1.3.33. Run `engine/.venv/bin/python scripts/verify-face-framing.py` with the UI dependencies installed. This generates 800 coordinate grids and compares the TypeScript inspection transform with the Python renderer. Cases include quarter turns, mirrors, custom crops, six fixed ratios, portrait orientation, constrained straightening and older expanded rotations. The first run caught ten one-pixel size errors at half-pixel boundaries. Computing aspect dimensions in pixels before rounding resolved all ten. All 800 sizes matched. Maximum interior registration error was 0.1361 source pixels. The test excludes the two-pixel interpolation boundary and the empty area of expanded rotations.

**Public photo check.** Render a public wedding group in WebKit and Chromium at 1440 × 900. Inspect the second person in Portrait mode in the original frame, horizontal mirror, −8° straighten, square, custom crop, quarter turn, half turn with vertical mirror, combined rotation with straightening and mirror, and straightened 16:9. The custom crop retained one of the two people. For each pair, take separate pane screenshots, exclude the caption and rounded corners, convert to grayscale and measure translation with a Hann window and phase correlation. Across these 18 pairs the largest estimated shift was 0.73 display pixels. Two more public wedding photos, one in Face and one in Portrait, brought the total to 54 pairs with the same maximum. Eight Style Intensity saves and eight Face Light saves left Before unchanged. This measures relative alignment and cannot establish color quality or face detection recall.

**Regression checks.** The browser tests in `inspection.spec.ts` use deterministic face locations over a real RAW with a mirror, crop and straighten. They check a single retained face, an empty crop and an unchanged Before pane immediately after saving Style Intensity. The public blink fixture in `group-repair.spec.ts` checks the source label in both Edit and the proof sheet after a mirror. The test removes the mirror before undoing the repair.

## Live face comparison

December 27, 2026 · Mac preview 1.3.32. Three public wedding JPEGs, one with a single detected face and two with two detected faces. WebKit and Chromium used 1440 × 918, 1190 × 760 and 1360 × 850 windows across dark and light appearances. All six runs kept the selected face in view. Exposure and Face Light each changed the edited pane before pointer release, made one paused preview request and wrote once on release. Before screenshots matched exactly during the Exposure drag and after both saves. Undo of Exposure kept the same person selected. Checked the clipping toggle and return to the full frame.

**Render fidelity.** Tested 12 global adjustments, Style Intensity and four local adjustments in each browser on public group photos. All 34 paused previews matched the saved preview in decoded RGBA at the same settings. Measured the image data directly. In six separate screen captures covering Face Light, Exposure and Temperature, differences between paused and saved panes were confined to the rounded 12-pixel corners. A temporary Style Intensity confirmation can cover the bottom of both panes for five seconds. The comparison covers preview renders only. Moving estimates and print exports require separate checks.

**Repeatable check.** Run `scripts/verify-studio.py --app "/path/to/Studio—Y Photo.app" --library inspection.spec.ts`. The test uses an isolated public RAW with two simulated face boxes, resets its geometry before comparing and performs real saves. It checks selection, framing, pixel stability, delayed proof, undo, Face Light and return to Split. Separate wedding checks used real detections. These tests measure interaction and accuracy of the preview. They do not establish face detection recall or preference over other editors.

## Checking a paused adjustment

December 27, 2026 · Mac preview build 1.3.20. The immediate display estimate still runs on every move. After 350 ms at one value the editor requests a temporary JPEG from the local engine. Only one request can be processed at a time. It uses existing working pixels, saved geometry, tone curves, grading and local adjustments. It does not write a render, learn a preference or record an edit. No cached pixels or a busy editor means the estimate remains visible.

**Same photo, same session.** Repeat the 32 WebKit exposure cases above. Capture the moving estimate, pause for **Preview**, capture the same area with the number still uncommitted, then press Return and capture the saved result. Compare screenshots as decoded 8-bit RGB and separately compare response bytes for the two JPEGs. All 32 held images matched their saved previews pixel for pixel. All 32 pairs of response bodies matched byte for byte. These results compare against the editor’s display JPEG. Thumbnail sampling, full-resolution export quality and photographer preference are different tests.

| Source | Cases | Mean absolute RGB error while moving | After pausing |
| --- | ---: | ---: | ---: |
| Wedding JPEG | 8 | 1.96 | 0 |
| Sony A7R II compressed RAW | 8 | 2.50 | 0 |
| Sony A7 III 0010 RAW | 8 | 2.97 | 0 |
| Sony A7 III 0009 RAW | 8 | 3.09 | 0 |
| Overall | 32 | 2.63 | 0 |

**Responsiveness.** Repeated the graph timing procedure with warnings off and on. WebKit measured a 15 ms median and 17 ms p95 in both conditions. Chromium measured 17.4 ms median and 19.2 and 19.1 ms p95 respectively. All 192 moves drew a graph with zero render, temporary preview or save requests during movement. This measures the first graph stroke. The more expensive local render follows a pause. On twelve typed RAW values in WebKit, the time from input to insertion of the decoded preview ranged from 557 to 596 ms including the 350 ms pause. With multiple other test suites and imports running at once, the first preview took 2.53 seconds. That delay under load is a target for further work.

**Other controls.** In Split, typed and canceled each of twelve global controls on the architecture RAW with no saves. Held Style Intensity, Face Light, Subject Lift, Background Darken and Skin Warmth on the wedding fixture in both browsers. All ten previews matched the corresponding saved JPEG digest with zero writes before release and one write afterward. The engine test checks all seventeen controls and a further exposure change with active color grading, a tone curve, straightening and a horizontal flip. It also holds a preview open during a newer save, confirms the save can finish independently and verifies the late result leaves the new image intact.

**Across sessions.** Repeated the 1.3.18 wedding JPEG import eight times with five captures per session. Each of the five stages had identical decoded RGB across all eight saved files, even when the embedded color profile timestamp changed the bytes. In one session WebKit produced a different Fit screenshot at all five stages with the same dimensions and placement. The initial mean RGB difference was 2.61 levels and the largest mean was 2.99. The cause remains open. Preserve both source digests and screenshots when investigating.

```sh
(cd engine && .venv/bin/python -m pytest tests/test_adjustment_proof.py tests/test_blink_swap.py)
engine/.venv/bin/python scripts/verify-studio.py --app "$app" --library adjustments.spec.ts -- --grep 'paused|one stop'
```

## Changing candidates in Compare

December 27, 2026 · Mac previews 1.3.20 and 1.3.22. The goal was to compare more frames to a favorite without leaving Compare. This checks the mechanics of reviewing a shoot. It does not score the quality of the selections.

**Interaction count.** Use a disposable catalog with the two public wedding test images followed by the three Sony RAWs. In WebKit, open Loupe on the first wedding photo, then Compare. Keep frame 1 fixed and replace frame 2 with frames 3, 4, 5, 4, 3 and 2 in order. Verify both captions and decode both images after each change. Count a modified click as one action.

| Workflow | Actions for six changes | Compare exits | Writes while browsing |
| --- | ---: | ---: | ---: |
| 1.3.20 · Command-click to remove the current choice, Command-click to add its replacement, C to compare | 18 | 6 | 0 |
| 1.3.22 · R once, then six arrow presses | 7 | 0 | 0 |

The new workflow used 61% fewer actions for this path. A first full RAW load reached 2.25 seconds under concurrent test load. Do not infer the same percentage reduction in elapsed time.

**Preview availability.** Open the same five photos in another new sample catalog with a 1,280 × 760 WebKit viewport. After the initial JPEG pair decodes, pin the first and press Right three times. Poll once per animation frame. In that run a screen image with the right source, decoded dimensions and a visible rectangle was available after 6, 5 and 6 ms. The corresponding full preview decoded by the next sampled frame at 730, 746 and 948 ms. These are DOM and decoder observations, not display scanout timings. In a separate test, hold the full preview response, advance back to another photo at 100% zoom and release the old response. Confirm the visible photo, active rating target and reference placement.

**Repeated browsing.** Another run repeated the six moves seven times per browser. For every move check both the active caption and decision target, confirm that the same reference image element stayed connected with the same source, and wait for full preview decode plus two animation frames. No decisions were written across the 84 moves. WebKit ran first and Chromium reused the engine cache. Exclude the first six moves in each browser from the warm timings.

| Browser | Warm moves | Median | p95 |
| --- | ---: | ---: | ---: |
| WebKit | 36 | 32 ms | 96 ms |
| Chromium | 36 | 32 ms | 34 ms |

**Scale and safety.** The 5,000-record test reuses the three public RAW previews and exercises virtual scrolling, search and pinned comparison from both Grid and Loupe. The decision tests write and undo a real star rating in an isolated catalog. The linked-face test uses controlled track metadata. In a separate run with the packaged face detector, the public pair displayed a partial blink and open eyes. Stepping onto an unrelated RAW showed no match. Returning restored the correct person in light and dark modes. Recheck on independently labeled groups for tracking accuracy.

```sh
engine/.venv/bin/python scripts/verify-studio.py --app "$app" --library compare.spec.ts
AOS_PUBLIC_BLINK_FIXTURE="$pair" engine/.venv/bin/python scripts/verify-studio.py --app "$app" group-repair.spec.ts -- --grep 'group repair uses'
```

## Rapid RAW review and straightening

On December 27, 2026, tested the signed Mac previews with WebKit at 1280 × 760. Each run imported two controlled public wedding JPEGs and the three CC0 Sony RAWs into a fresh disposable catalog. After both opening images decoded, pin the first with **R**, then press **→** three times, waiting 40 ms between keys. Time starts at the final keydown. The screen time measures the first animation frame with a complete, nonzero screen image. Detail time includes decoding the final detailed JPEG and waiting for an animation frame. These are browser timings, not measured display latency. The Mac was also running release tests. The run order was old, new, new, old, old, new.

| Build | Screen median | Detail times in ms | Detail median | New RAW detail cache entries per run |
| --- | ---: | --- | ---: | ---: |
| 1.3.22 | 5 ms | 2467, 2369, 2398 | 2398 ms | 3 |
| 1.3.24 | 5 ms | 956, 904, 834 | 904 ms | 1 |

The median wait fell by 62%. Each run ended on the same A7R II file. Browser requests and on-disk detail entries agreed. In a separate run, the performance changes alone in 1.3.23 produced identical decoded RGB pixels on all three Sony previews. In 1.3.24, the two unrotated files remained identical. The third photo was intentionally reframed by the straightening fix below. These checks cover a small public fixture and do not measure culling accuracy or competing products.

**Backtracking.** The 42-step comparison loop kept the pinned frame mounted, the rating target aligned and the catalog unchanged in each browser. On the final 36 moves, WebKit measured 33 ms median and 35 ms p95. Chromium measured 33 ms and 34 ms. The 110 ms pause can cost time the first time a pane visits a photo that already has a cached detail file. With a fresh Chromium pane following the WebKit run, the first three moves took 166–174 ms versus 57–67 ms in 1.3.22. Recent visits and explicit zoom commands bypass the pause. A render already in progress can still finish.

**Export check.** Auto-straightening the A7R II facade by 1.77° previously produced an 8130 × 5564 expanded canvas with all four corners black in JPEG and 16-bit TIFF. The new centered crop produced 7618 × 5086 in both, with image detail at all four corners. It keeps the original aspect to pixel rounding. Previously saved recipes retain their old canvas. An explicit crop or existing heal coordinates can still require manual inspection. The release check samples the known facade only. Black corners may be intentional on other photos.

Run the deterministic navigation and print checks on a signed build with the following commands.

```sh
engine/.venv/bin/python scripts/verify-studio.py --app "$app" --library compare.spec.ts review.spec.ts inspection.spec.ts
engine/.venv/bin/python scripts/verify-mac-delivery.py "$app"
```

## Opening prepared RAW previews

Compared the packaged 1.3.24 and 1.3.25 Mac previews on the same Mac. Both started with five developed review JPEGs on disk, two controlled wedding images and three public Sony RAWs. Each run opened a fresh browser at 1280 × 760 with reduced motion, pinned the first image in Compare and stepped from the second through the three RAWs. The timer spanned keydown, candidate JPEG decode and two animation frames. Checked the active filename, rating target and pinned reference on each change. Neither version issued any POST requests during these walks.

| First visit with prepared detail | 1.3.24 median (range) | 1.3.25 median (range) |
| --- | --- | --- |
| WebKit | 168 ms (161–183) | 67 ms (58–201) |
| Chromium | 167 ms (165–175) | 66 ms (55–80) |

Three paired runs per browser alternated version order, nine observations per cell. A local cache hit bypasses the 110 ms pause for fast navigation. Other tests were running concurrently. The slowest new WebKit observation exceeded the old maximum. This small comparison measures the packaged interface with a local engine and does not establish a speedup on other hardware or against another product.

**Unprepared RAWs.** One separate WebKit walk took 582, 565 and 749 ms in 1.3.24 and 710, 580 and 818 ms in 1.3.25. Keep first render time open as a performance goal. In a separate rapid sequence at 40 ms intervals on 1.3.25, three cache misses led to one full render for the final candidate. The final screen preview took 9 ms and detail took 745 ms. In the longer walk, 36 return visits had a median of 32 ms in WebKit and 33 ms in Chromium.

**Disconnected review.** After moving the test originals away, the prepared RAWs opened at detail resolution in both browsers with zero POSTs. The Mac host test independently prepares three public RAWs, terminates the app, moves only disposable originals, relaunches and checks decoded RGB hashes against online results. It restores the originals and verifies the delivery files and source hashes. Run the recovery and interaction checks against an extracted Mac build with the engine environment active.

```sh
python scripts/verify-mac-host.py "$app"
python scripts/verify-studio.py --app "$app" --library review.spec.ts compare.spec.ts
```

## First visit to an unprepared RAW

On December 27, 2026 we compared the signed Mac previews 1.3.25 and 1.3.26 on the same Apple silicon Mac. Both used the [public Sony fixtures](../tests/fixtures/raws/SOURCES.md), the same development settings and a new library for each trial. No detail JPEG existed before the first visit. The OS could cache reads of the input files. This measures an empty app preview cache on local storage. Other cameras, removable media, network drives and cloud downloads need separate tests.

| Wait measured | 1.3.25 median (range) | 1.3.26 median (range) | Observations per build |
| --- | --- | --- | --- |
| Compare keydown through WebKit decode and two animation frames | 567 ms (550–748) | 423 ms (416–585) | 9 |
| Mac desktop request to prepare one detail JPEG after import | 401 ms (386–581) | 272 ms (254–409) | 6 |
| Mac desktop request after restart and exposure change | 390 ms (386–583) | 282 ms (265–434) | 6 |

**Compare.** The packaged WebKit test opened a five-photo shoot at 1280 × 760 with reduced motion, pinned a wedding reference and stepped from a second wedding JPEG to each RAW. It checked the active photo, rating target, pinned reference, three detail misses and zero POSTs while browsing. Timings include the normal 110 ms navigation pause. They exclude import and any later browser resampling. Two A7 III detail previews measured 2048 × 1368. Saved straightening trimmed the A7R II to 1958 × 1307. Requiring exactly 2048 for every file caught the crop during setup. The timed runs checked each photo's actual dimensions.

| Pair in run order | 1.3.25 visits in ms | 1.3.26 visits in ms |
| --- | --- | --- |
| Previous first | 567, 565, 748 | 419, 416, 585 |
| Current first | 567, 550, 748 | 433, 416, 566 |
| Previous first | 568, 551, 730 | 423, 416, 568 |

For each visit we fetched the rendered image, then set exposure to +0.37 EV and fetched the new image. All six decoded RGB hashes matched across the versions and runs. The exposure change affected every frame. Immediate screenshots can vary as WebKit finishes scaling. The settled screenshot of the same edited Compare pair matched byte for byte across versions.

**Mac desktop.** The separate [Mac benchmark](../scripts/benchmark-mac-review.py) uses the desktop proxy. It starts each version on a new copy of the three RAWs, times preparation, verifies decoded detail and terminates only its disposable app instance. It then reopens the same library, changes exposure and requires a cache miss for each frame. Every source digest stayed unchanged. Each image's dimensions and decoded pixels agreed across builds at both exposures. The timer excludes launch, import, changes to sliders and the subsequent verification GET. Version order reverses between pairs.

```sh
python scripts/benchmark-mac-review.py "$previous_app" "$current_app" --pairs 2
```

Review now reuses orientation by path and file identity, overlaps unknown orientation reads with unpacking, processes the camera matrix in independent bands and resizes float channels concurrently within a size limit. Adjustments without local filters can skip overlapping bands. Full-resolution camera conversion and wide-gamut negative components keep their existing path. These internal results do not establish competitive performance or visual preference.

**Full-resolution comparison.** We separately imported the three Sony files in each packaged engine and set exposure to +0.37 EV. For each file we delivered a print JPEG, 16-bit sRGB archive TIFF and 16-bit Display P3 TIFF. Every file had an embedded profile and a long edge above 5,000 pixels. We compared dimensions and SHA-256 of the decoded RGB data, reading TIFFs at their native 16-bit depth. All nine outputs matched between 1.3.25 and the extracted 1.3.26 build. The original file hashes stayed unchanged.

## Copy a folder from Finder

December 27, 2026 · Private Mac previews 1.3.26 and 1.3.27, one Apple silicon Mac, a disposable catalog and the [three public Sony RAWs](../tests/fixtures/raws/SOURCES.md). We checked the originals by SHA-256. The folder name contained spaces.

**Baseline.** Copying the path and pasting it into Shoots opened a preview on 1.3.26. Copying the folder itself in Finder and pasting into Shoots did nothing. The initial development build also failed because Finder supplied an opaque file reference. Foundation now resolves the reference when the user chooses Paste. The Mac tests exercise a renamed directory containing spaces, accented text and punctuation, a deleted reference and rejection of remote URLs.

**How to repeat.** Select the folder in Finder, press Command–C, switch to Shoots outside text fields and press Command–V. Confirm the two ILCE-7M3 files and one ILCE-7RM2 file before choosing an import action. Paste in Shoot name to check that it still accepts text. Copy several items, paste in Photo folder and confirm Import is disabled until the photographer explicitly keeps the original folder or selects a valid replacement. Cancel and verify zero shoots, frames and jobs in the empty test catalog.

**Observed on the extracted 1.3.27 ZIP.** Gatekeeper accepted the notarized build. Import was disabled during inspection. All three filenames and both camera models appeared, and Shoot name received the folder name as text. Pasting all three individual files into Photo folder kept the draft and disabled Import. Keep current folder restored the valid preview and re-enabled Import. We chose Cancel and quit. The catalog contained zero shoots, frames and jobs. All three source checksums matched.

**Limits.** A keyboard handoff and a drag between windows are separate checks. In two drag attempts against 1.3.26 the destination did not receive a folder. Browser drag events exercise the destination handling only. A physical drag into the signed Mac app remains open.

## Compare alignment across orientations

December 27, 2026 · Mac previews 1.3.27 and 1.3.28. On one Apple silicon Mac, we imported ten local copies of public portfolio JPEGs into a disposable catalog. In a 1440 × 900 window, we compared a portrait preview (1365 × 2048) with a landscape preview (2048 × 1366). The images show different compositions. This test measures geometric alignment, not face recognition.

From 100% preview zoom, drag the left photo 105 points left and 127 points down. For each axis divide the distance from the rendered image origin to the pane center by the displayed image size. WebKit and Chromium produced the same results, rounded to four decimal places.

| Preview | Portrait center (x, y) | Landscape center (x, y) | Horizontal gap | Vertical gap |
| --- | --- | --- | --- | --- |
| 1.3.27 | 0.5767, 0.4380 | 0.3844, 0.6567 | 19.23 percentage points | 21.87 percentage points |
| 1.3.28 | 0.5767, 0.4380 | 0.5768, 0.4380 | 0.01 percentage points | 0.00 percentage points |

The previous panes shared the same edge translation in pixels. They now share a normalized point and respect each photo’s own edges. If one pane reaches an edge or can show the entire photo along one axis, the visible centers can still differ. Holding Option while dragging can deliberately offset the centers. Clicking Fit clears the manual alignment. The original and the export crop are unchanged.

**Repeatable checks.** The [Compare tests](../tests/e2e/compare.spec.ts) include a synthetic pair with controlled preview dimensions, a real three-RAW sample for pinned navigation, and a 5,000-record queue that reuses those three photos. The queue jumps from the first pair to candidates 5,000, 2,501 and 2. The pinned image bounds stay fixed while the navigator follows the active candidate. Fewer than 80 filmstrip slots are mounted and no POST occurs. This does not time a 5,000-RAW import.
