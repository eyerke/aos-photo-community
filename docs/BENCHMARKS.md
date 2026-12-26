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
