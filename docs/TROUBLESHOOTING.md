# Troubleshooting

Practical fixes for the Mac app and a local checkout. Photographs stay on disk. Do not attach client raws to a GitHub issue. Use the CC0 sample shoot in `tests/fixtures/raws/sample-shoot` when you can.

Also see [README.md](../README.md), [BUILD-macOS.md](BUILD-macOS.md), and [BENCHMARKS.md](BENCHMARKS.md).

## macOS Gatekeeper (unsigned builds)

Open-source GitHub builds are ad-hoc signed when Apple signing secrets are not set. Gatekeeper treats a downloaded `.dmg` as unsigned.

1. Open `AOS-Photo-macOS-arm64.dmg`.
2. Drag **AOS Photo** to Applications.
3. Eject the disk image.
4. In Finder, open Applications.
5. Control-click (or right-click) **AOS Photo** and choose **Open**.
6. Click **Open** in the dialog.
7. If macOS still blocks it: **System Settings → Privacy & Security → Open Anyway**.

If the download stays quarantined:

```bash
xattr -dr com.apple.quarantine "/Applications/AOS Photo.app"
```

Then Control-click the app and choose **Open** again.

Signed and notarized builds skip that step. Confirm a download with `SHA256SUMS.txt` from the same GitHub Release:

```bash
shasum -a 256 -c SHA256SUMS.txt
```

The Mac app is Apple Silicon, macOS 12 or newer. It bundles the engine. You do not install Python to run the `.app`.

## Lightroom Classic: Read Metadata from File

AOS Photo writes Lightroom-compatible XMP. Lightroom Classic does not see those sidecars until you ask it to read them.

1. In AOS Photo, finish the edit.
2. Write XMP **beside the raw**. The default write goes to the app staging folder, which Lightroom will not pick up.
3. Confirm each RAW has a sibling with the same stem, for example `DSC0009.ARW` next to `DSC0009.xmp`.
4. In Lightroom Classic, stay in the Library module and select those photographs.
5. Choose **Metadata → Read Metadata from File**.
6. Develop sliders, crop, rating, and labels update from the sidecar. The RAW pixels stay untouched.

To bring a Lightroom edit back into AOS Photo, keep the `.xmp` next to the RAW and use the app's XMP read / sync. AOS Photo keeps tags it does not own, including unknown namespaces, local masks, and history.

If Lightroom shows the old look:

- The sidecar is not beside the RAW, or the stem does not match.
- Lightroom is looking at a catalog copy that was imported before the sidecar existed. Read metadata again after the write.
- You wrote XMP into the staging folder only. Write beside the file, or copy the staged `.xmp` next to the RAW.

JPEG / TIFF export from AOS Photo is a local develop render. It is not Adobe's pixels. Use XMP when Lightroom remains the finishing catalog.

## Supported RAW cameras

Import opens these suffixes (case does not matter):

| Format | Typical bodies |
| --- | --- |
| ARW, SR2 | Sony |
| CR2, CR3 | Canon |
| NEF, NRW | Nikon |
| RAF | Fujifilm |
| DNG | Adobe DNG, and cameras that write DNG |
| RW2 | Panasonic |
| ORF | Olympus / OM System |
| PEF | Pentax |
| SRW | Samsung |
| RWL | Leica |
| 3FR, FFF | Hasselblad |
| IIQ | Phase One |

Decode goes through LibRaw (`rawpy`). A file LibRaw cannot unpack is skipped and listed with the import. Hidden files and macOS `._` AppleDouble sidecars are ignored.

The public fixtures and the fitted base curves are Sony: ILCE-7M3 (A7 III compressed ARW) and ILCE-7RM2 (A7R II 12-bit compressed ARW). Other bodies still import when LibRaw can read them. They use the LibRaw path without those Sony curves.

On a Mac, Core Image RAW is preferred when Quartz imports. Linux checkouts use LibRaw.

If a card will not import:

- Mount the disk first.
- Allow the app under **System Settings → Privacy & Security → Files and Folders**. A disk outside the home folder often also needs Full Disk Access for **AOS Photo** or Terminal.
- Quit the app and open it again after granting access.
- Point Import at the folder of RAWs, not at a Lightroom catalog.

## Reset the local library and cache

Quit AOS Photo first. Confirm the sidecar is gone:

```bash
pgrep -lf aos-engine || echo "engine stopped"
```

### Clear previews only

The library, picks, and edits stay. Cached JPEGs and linear renders are rebuilt on the next open.

From a checkout, with the engine running and the bearer token from the data directory:

```bash
curl -s -X POST "http://127.0.0.1:18921/cache/clear" \
  -H "Authorization: Bearer $(cat "$HOME/Library/Application Support/AOS Photo/engine.token")"
```

That call deletes files under `previews`, `renders`, and `linear`. It refuses while a job is running. It does not delete `app.db` or your RAW files.

You can also quit the app and remove those three folders inside the data directory. Leave `app.db` in place if you want to keep the library.

### Reset the library

This drops shoots, predictions, jobs, and the local token. Original RAW files on disk are not deleted.

macOS app or Mac checkout:

```bash
# Quit AOS Photo first.
mv "$HOME/Library/Application Support/AOS Photo" \
   "$HOME/Library/Application Support/AOS Photo.backup-$(date +%Y%m%d)"
```

Linux checkout:

```bash
mv "$HOME/.local/share/aos-photo" \
   "$HOME/.local/share/aos-photo.backup-$(date +%Y%m%d)"
```

If you set `AOS_DATA_DIR`, reset that directory instead. A checkout that used `./data` should move `./data`.

Open the app again. It creates a fresh data directory and a new `engine.token`. Re-import the folders you still want.

Do not delete the RAW folders as part of a library reset. Do not commit `app.db`, caches, or personal brains.

## Run the benchmark on Apple Silicon

The published table in [BENCHMARKS.md](BENCHMARKS.md) is from a CPU Linux VM. Numbers for M1, M2, M3, or M4 come from the same script on that Mac.

From a checkout, after setup:

```bash
./setup.sh
./engine/.venv/bin/python scripts/benchmark.py --markdown | tee benchmarks-apple-silicon.md
```

JSON:

```bash
./engine/.venv/bin/python scripts/benchmark.py --json
```

Scale the three CC0 sample ARWs with hard links:

```bash
./engine/.venv/bin/python scripts/benchmark.py --json --synthetic-batch 12
```

The script starts a throwaway engine, times cold start, RAW decode and thumbnails, AI cull, AI edit plus preview, full-res JPEG plus XMP, and records peak RSS. Quote the host line from the Markdown output. Do not paste Linux VM numbers as Apple Silicon results.

The Mac app itself does not need this script. Use it when you want a reproducible measurement from a checkout.

## Other common failures

**`./start.sh` says it is already running.** Open [http://127.0.0.1:43123](http://127.0.0.1:43123). Ctrl+C in the terminal that started it stops the engine and the UI together.

**Port already in use.** Stop the other process, or set `AOS_ENGINE_PORT` and `AOS_UI_PORT`. Defaults are engine `18921` and UI `43123`.

**The Mac app opens and the library stays empty.** Import a folder, or use the bundled CC0 sample shoot. Grant Files and Folders access if the path is on an external disk.

**Portrait frames look sideways.** The renderer applies EXIF orientations 1–8. If a file still looks wrong, note the camera, format, and orientation in a bug report. Do not upload the private RAW.

**Engine 401.** The page never sees the token. A 401 from a manual `curl` means the `Authorization` header is missing or stale. After a library reset, read the new `engine.token`.
