# Benchmarks

AOS Photo runs on the machine in front of you. These numbers come from `scripts/benchmark.py` on the public CC0 sample shoot in `tests/fixtures/raws/sample-shoot`. They are wall-clock measurements, not marketing estimates.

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
# AOS Photo benchmark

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

## Why AOS Photo vs. cloud AI editors

| | AOS Photo | Typical cloud per-photo editor |
| --- | --- | --- |
| Price | **$0.00 / photo**, unlimited, local | About **$0.05 / photo** (example hosted rate) |
| Upload | **0**. Files stay on disk | Upload every RAW, then wait |
| Privacy | **100% offline RAW**. No catalog leaves the machine | RAWs sit on someone else's servers |
| Network | Works with the radio off | Needs a connection for every batch |
| Hardware | Uses the CPU you already own. Apple Silicon can use Core Image when the Mac extra is installed | Bound to the vendor's queue |

A 2,000-frame wedding at $0.05 / photo is $100 before revisions. The same shoot in AOS Photo is $0.00 and never uploaded.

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

Run `python scripts/verify-export-restart.py "/path/to/AOS Photo.app/Contents/Resources"` with the repository's three public RAW fixtures. This starts a separate packaged engine in a temporary library and stops only its own children. On Mac build 0190bf2 the first stop followed one JPEG and the second followed two. Resuming twice produced all six expected print and web filenames. The six decoded, the Share list matched, and each duplicate resume request returned HTTP 409. Previously saved outputs retained their file identity, modification time and SHA-256 digest. Original hashes matched.

For a synthetic event, use `python scripts/event-drill.py --interrupt`. A quick run with `--frames 24 --picks 12` preserved six ratings, rolled back an interrupted ten-target transfer, verified ten synced XMP sidecars after retry and preserved six previously published JPEGs. The process exits inside the write transaction for sync and immediately after atomic publication for delivery. The regular drill still uses two separate exports.

The full interrupted run on December 25 used 3,000 generated JPEGs and 400 picks. Seven processes exercised three abrupt exits. After review, all 200 committed ratings were present. After the second exit, all ten targets matched their pre-sync records with no spurious undo entry. Retry produced ten expected XMP files and an undo record. After the third exit, delivery resumed at 200 of 400. The original 200 JPEGs retained their hashes, inodes and modification times. All 400 expected numbered JPEGs decoded with ICC profiles and the original 3,000 hashes matched. The camera labels and photos were synthetic. These results measure integrity only.

The app checks device, inode, size and modification time before reuse. The test scripts additionally compare hashes. Recovery currently targets POSIX process termination and the latest export for a matching selection. A stop during staging can leave hidden temporary files. These checks do not test power loss, external-drive failure or independent edit quality.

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

Use matching filenames and dimensions. Keep full JPEG metadata private. These tools conceal labels in the review interface only. A person inspecting files or the answer key can infer their origin.

```sh
python scripts/blind-review.py candidate-jpegs reference-jpegs new-output
python scripts/score-review.py new-output/key.json votes.json
```

Open `new-output/Review/index.html` locally. Keep the key separate. Choose A, B, Tie or Neither usable. A, B, T and N are keyboard shortcuts. Left and right revisit pairs. Toggle Compare detail for linked zoom. Save votes downloads a JSON ballot. File-page storage varies by browser, so save before closing. Confirm the session matches when scoring. The report keeps missing and unusable votes visible. Its Wilson interval describes decisive votes under independent sampling. Repeated people and related frames require shoot-level analysis before drawing competitive conclusions.

### Moving a shoot between volumes

Run `python scripts/verify-mac-relink.py` on macOS with the public RAW samples. The script creates two 320 MiB sparse images, mounts each in a temporary folder and ejects its own images. The three originals are copies of the repository fixtures. The drill paused at the start of copy and before verification of each destination, then verified all six copies. Detaching the exFAT destination after the folder check blocked catalog changes. After remount, all six copies were reused and the same shoot reconnected to exFAT with its rating, IDs and original hashes intact. The checksum inventory excludes macOS AppleDouble metadata. Both images used one physical SSD.

### Public JPEG interaction timings

Apple M5 Pro, internal SSD, frozen engine, production UI in local WebKit. Each run used the same 48 previously evaluated public photographs. At 1440 × 900, navigation through the first animation frame with 24 loaded thumbnails, including a change to a denser grid, took 2,527 ms before the change, 569 ms after, and 435 ms on a fresh import after the change. The default grid mounts fewer than 24 thumbnails. Results include the layout change. The edited grid now reads the existing editor JPEG where available.

After four warm-up transitions, p95 over 20 left/right steps between two photos fell from 107 ms to 51 and 47 ms. The fresh import measured 63 ms. At 2560 × 1600, 20 exposure steps after one warm-up measured p95 12 ms to a changed slider value and 179 ms to the first animation frame after a replacement image loaded. Animation-frame callbacks approximate readiness. They do not measure display scanout, uncached RAW development or sustained navigation through a full wedding.

### Evaluation safeguards

Pass `--cohort expected.json --faces faces.json` to [blind-review.py](../scripts/blind-review.py) to include a frozen JSON array of unique JPEG names and optional source coordinates. The face file maps each filename to an object with a faces array. Each main face uses a normalized bbox array in x, y, width, height order. Press F to center the same region on both photos, cycle through people and return to the scene. Only coordinates enter the review page. The private key tracks unreadable, missing and dimension-mismatched pairs. Review these failures alongside the ballot. The 48 public pairs in this pass had no failed renders. WebKit completed a mock ballot. No human preference is inferred.

Use `python scripts/score-culling.py labels.json candidate.json reference.json` after a photographer labels the complete set without seeing the system picks. Both selection files are JSON lists of unique photo IDs with the same count. The labels file is a JSON array of rows containing id and label (must, acceptable or reject). Add a moment name to each possible frame of an essential moment. A rejected frame cannot satisfy that moment. The report lists false keeps, missed must-keep IDs and uncovered moments. The historical 64 versus 14 selections are ineligible for this comparison.

### ColorSync and keyboard checks

Run `python scripts/verify-mac-color.py` on a Mac with the system Display P3 and sRGB profiles. The script sends a 17 × 17 × 17 RGB cube through the AOS input conversion and tagged 16-bit sRGB TIFF writer, then compares it with a separate macOS ColorSync conversion using sips. Across 4,913 swatches the largest channel difference in 8-bit levels was zero at the median, one at p95 and one at maximum. This is a P3 input to sRGB output check. The source passes through an 8-bit display conversion. It does not establish a 16-bit wide-gamut working space, soft proof accuracy or print fidelity on paper.

The [keyboard journey](../tests/e2e/keyboard.spec.ts) at 1100 × 720 uses keyboard navigation and activation from sample import through a five-star rating, AI edit, exposure adjustment, export and Escape. It checks return focus to the export button. Chromium used Tab and WebKit used Option-Tab for controls. The [reconnection test](../tests/e2e/reconnect.spec.ts) also checks focus after closing the dialog. These are browser tests. Native dialogs, system keyboard preferences and spoken VoiceOver output need their own pass.
