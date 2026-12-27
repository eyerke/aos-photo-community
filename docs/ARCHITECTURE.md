# Architecture

Studio—Y Photo is a local desktop editor. The Mac app is a Tauri shell. The work happens in a frozen Python FastAPI engine on loopback. The browser UI in a checkout is the development harness. Photographs, catalogs, and trained weights stay on the machine.

Related notes: [API.md](API.md), [BUILD-macOS.md](BUILD-macOS.md), [BENCHMARKS.md](BENCHMARKS.md), [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Runtime

```mermaid
flowchart TB
  subgraph mac["Studio—Y Photo.app — Tauri shell"]
    UI["WKWebView UI"]
    Proxy["Localhost token proxy<br/>127.0.0.1"]
    UI -->|"same-origin /engine"| Proxy
  end

  Engine["Frozen Python FastAPI engine<br/>127.0.0.1 · bearer token"]
  Proxy -->|"Authorization: Bearer · token never enters the page"| Engine

  Engine --> SQLite["SQLite WAL · app.db"]
  Engine --> Rawpy["rawpy / LibRaw"]
  Engine --> CIRAW["Core Image CIRAWFilter<br/>Mac, when Quartz imports"]
  Engine --> LCMS["Little CMS · Pillow ImageCms<br/>ICC → sRGB"]
  Engine --> YuNet["OpenCV YuNet<br/>MIT face detector"]
  Engine --> LGBM["LightGBM<br/>cull ranker + slider heads"]
  Engine --> Exif["ExifTool"]
  Engine --> Cache["Preview / render / linear cache"]
  Engine --> XMP["Lightroom XMP sidecars"]
```

A checkout uses the same engine. `./start.sh` runs FastAPI on `127.0.0.1:18921` and the Vite UI on `127.0.0.1:43123`. The Vite proxy attaches the token the same way the Mac shell does.

| Piece | Role |
| --- | --- |
| Tauri shell | Window, folder picker, sidecar supervisor, UI proxy |
| Token proxy | Serves the built UI, forwards `/engine`, injects `Authorization` |
| FastAPI engine | Import, cull, edit, geometry, masks, XMP, JPEG / TIFF |
| SQLite `app.db` | Shoots, frames, predictions, jobs, settings |
| Little CMS | Honor an embedded ICC profile, then sRGB |
| rawpy / LibRaw | Bayer decode, as-shot white balance, camera matrix |
| OpenCV YuNet | MIT face boxes for cull, smart crop, and local masks |
| LightGBM | Cull LambdaRank and per-slider regressors |
| ExifTool | Camera metadata and orientation when the binary is present |

The engine listens on loopback only. `GET /health` is open. Every other route needs `AOS_ENGINE_TOKEN`, or `engine.token` in the data directory (mode `0600`). Debug checkouts may use the local-only token `aos-dev-token`. Do not log the token. Do not bind the engine off the machine.

## Data directory

| Install | Default data directory |
| --- | --- |
| Mac app | `~/Library/Application Support/AOS Photo` |
| Linux checkout | `~/.local/share/aos-photo` |
| Override | `AOS_DATA_DIR` |

The engine creates `previews`, `renders`, `linear`, `features`, `presets`, `backups/xmp`, `datasets`, `logs`, `sidecars`, and `exports` under that root. `app.db` is the library. Original RAW files stay where the photographer imported them. The importer stores paths. It does not copy a private shoot into git.

## Preview cache and XMP round-trip

```mermaid
flowchart LR
  RAW["RAW on disk<br/>never opened for write"]
  Meta["ExifTool / LibRaw metadata<br/>EXIF orientation 1–8"]
  Decode["Decode<br/>LibRaw or Core Image"]
  Orient["Orient + Little CMS sRGB"]
  Thumb["Display thumbnail / preview JPEG"]
  Cache["previews / renders / linear"]
  Cull["Cull ranker + YuNet eyes"]
  Edit["Slider heads + intensity<br/>straighten / crop / masks"]
  Recipe["SQLite prediction + recipe"]
  Sidecar["XMP sidecar<br/>staging folder, or beside the RAW"]
  LR["Lightroom Classic<br/>Read Metadata from File"]
  Export["Full-res JPEG or TIFF<br/>sRGB ICC"]

  RAW --> Meta --> Decode --> Orient --> Thumb --> Cache
  Cache --> Cull
  Cache --> Edit
  Edit --> Recipe
  Recipe --> Sidecar --> LR
  Recipe --> Export
  LR -->|"sibling .xmp read back"| Recipe
```

1. Import walks a folder, skips hidden names and AppleDouble `._` files, and records camera, lens, exposure, and orientation.
2. Decode writes oriented sRGB previews into the cache. `POST /cache/clear` deletes `previews`, `renders`, and `linear` and refuses while a job is running. The library rows stay.
3. Cull reads those previews plus the Bayer plane for clip and sharpness. YuNet (or the fallback detector) scores eyes. Exposure brackets are not treated as near-duplicates.
4. Edit writes a prediction and a non-destructive recipe: sliders, intensity, crop, straighten, local subject / background / skin. Review renders land in the cache. The RAW bytes do not change.
5. XMP write serializes Camera Raw fields Lightroom understands. Default destination is the app staging folder. `beside: true` writes `stem.xmp` next to the RAW. A rewrite keeps tags the app does not own.
6. XMP read loads a sibling sidecar (`crs` sliders, crop, rating, label, pick) back into the recipe.
7. JPEG / TIFF export develops the recipe at full resolution and tags sRGB.

`POST /shoots/{id}/xmp/sync` with `{action: read|write}` is the screen-level round-trip. See [API.md](API.md) for the rest of the route table.

## Models that ship in the tree

| File | License | Use |
| --- | --- | --- |
| `engine/models/brains/` | MIT, this repo | Cull ranker 1.4.0 and slider brain `lgbm-personal-catalog-1.227.0` |
| `engine/models/backbones/face_detection_yunet_2023mar.onnx` | MIT (OpenCV Zoo / YuNet) | Face detection |
| `engine/models/backbones/dinov2_vits14.onnx` | Apache-2.0 | Image embedding when the ONNX file is present |
| `engine/aos_engine/basecurves/` | MIT, this repo | Sony ILCE-7M3 and ILCE-7RM2 base curves |

The Mac freeze copies those models next to the frozen engine and refuses to finish if YuNet, DINOv2, the brain, or the base curves are missing.

Photo critique is optional. The UI holds an OpenAI key in memory and submits it to the loopback engine only with a confirmed preview. The engine makes one HTTPS request without redirects.

## Develop path

Pixel work is linear sRGB after camera white balance. The review slider math is an approximation of Lightroom, not Adobe's renderer. Style Intensity scales the predicted look from 0.0 to 1.5. Match Look measures a reference frame and writes bounded slider targets. Auto-Straighten writes `CropAngle`. Smart Crop writes a crop window that keeps heads and chins inside. Local masks apply subject lift, background darken, and skin warmth / smooth inside a guided-filter matte.

## What this tree does not do

- It does not upload RAWs.
- It does not write into the RAW file.
- It does not require a network after install, except optional BYOK photo critique.
- It does not replace Lightroom's export pixels. Use XMP when the catalog is the source of truth, and treat in-app JPEG / TIFF as a local develop render.
