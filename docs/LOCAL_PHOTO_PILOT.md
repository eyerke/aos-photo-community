# Studio Y Photo · Local photographer evaluation

Use this with the [participant guide](PHOTOGRAPHER_PILOT.md) and the [research plan](PHOTOGRAPHER_RESEARCH.md). This is an engine test using actual RAWs and editable XMP predictions. It measures differences from Lightroom settings. It cannot measure whether a person likes the result or whether two renderers match.

## Before a run

1. Confirm permission covers this test. A cold-start run needs evaluation permission. Personal calibration also needs permission to train that individual's temporary profile. Keep one photographer per run. Never train on an evaluation-only submission.
2. Work on separate local copies outside the repository and synced folders. Keep the RAW, final XMP and any companion together. Use one stem per RAW within a folder. Use complete, separate jobs for training and testing. Identify shared subjects, second shooters, bursts, edited DNGs and re-encoded duplicates manually. Byte comparison catches exact copies and renames only.
3. Choose the test job and cases before viewing results. Record a private run identifier, code revision, detector availability and local renderer versions. Do not supply a previously tested shoot as fresh evidence. For the strongest test, reserve a contributor who has never informed development.
4. Allow temporary storage for a copy of the test RAWs, the app's internal previews and cache. Use a new, private, local output path each time. Keep training and testing inputs immutable during the run.

## Two separate steps

Run from the engine directory using its installed local environment. Here the working directory under the home folder is an example. Create it outside cloud storage.

```sh
cd engine
work="$HOME/PrivatePhotoPilot/run-01"
.venv/bin/python -m aos_engine.pilot predict \
  --training "$work/train" --held "$work/test" --output "$work/result"
```

Omit the training argument for the default-only run. The command rejects repeated originals and overlap between the two sets. It imports **only the test RAW bytes** into an isolated temporary library. It runs the shipped editor first, then trains a temporary personal model from the separate training folder if supplied. At least eight distinct eligible training files are required. The active app library and profile are never selected. Keep any held-out labels separate until prediction finishes if stronger blinding is required.

Save the printed receipt separately before scoring. Each output arm contains XMP packets named by the original's SHA-256 hash. The receipt covers the prediction manifest and packet hashes. It detects changes relative to a saved receipt. Anyone able to replace the receipt can generate a new one. Keep the receipt, manifest and sidecars private.

```sh
.venv/bin/python -m aos_engine.pilot score \
  --held "$work/test" --output "$work/result" --receipt "$receipt"
```

Set the shell variable `receipt` to the saved digest first. Scoring verifies the same RAW inventory and every predicted XMP before opening any reference sidecar. Only this step needs final reference XMPs beside the test RAWs. Score reports include counts, mean absolute error, median absolute error and the 90th percentile by slider. Missing labels are excluded. Predicted missing angles mean no rotation on the clean original. A reference rotation of at least 0.5° counts as tilted. Improvement requires smaller angle error than leaving it alone. For references within 0.1° of level, a predicted rotation of at least 0.3° is a false turn. An aesthetic tilt and a physically tilted camera can disagree.

## Collect blind preferences

Run this step before opening the target edits or the numeric score. Both arms are required.

```sh
.venv/bin/python -m aos_engine.pilot blind \
  --held "$work/test" --output "$work/result" --receipt "$receipt"
```

Keep the printed order receipt and `private-order.json` away from the reviewer. Only use the contents of `review` for review. Each RAW has an independently randomized A and B assignment. The copies have neutral Studio Y identifiers to prevent accidentally learning from them. They retain Adobe settings. Pair with copies of the corresponding RAW named using the same hash stem in separate disposable catalogs. Do not replace a photographer's own XMP.

Enter a preference of A, B, tie or neither for each row of `review/choices.csv`. Mark each delivery column yes or no for whether that version can go straight to a client without changes. Record separate time and failure notes privately. After locking votes, set `order_receipt` to the order receipt and run

```sh
.venv/bin/python -m aos_engine.pilot tally \
  --output "$work/result" --receipt "$order_receipt"
```

The command checks the order receipt and requires one completed response per image. It counts votes and deliverable results separately. Protect the working copies against modification during review. The ballot assumes a trusted local operator.

## How to interpret a run

- Compare both arms on the same reference set. Record every unusable target and missing prediction. A smaller average can hide worse failures in difficult light.
- Exact XMP control values depend on Adobe profiles, process versions, masks, lens correction and camera defaults. The engine learns selected global controls. It never interprets proprietary companion payloads as global adjustments. A skin-tone claim requires visual evaluation under matched rendering.
- For acceptance, use separate disposable Lightroom catalogs, match process versions and installed profiles, randomize left and right per pair and conceal arm names. Collect the photographer's preferred result, meaningful corrections and timed review. Report results per photographer and per camera, including failures. See the research plan for release criteria.
- The temporary library and trained profile are removed on normal exit. Remove private working copies, output and receipts according to the participant's agreed retention period. Never put names, hashes, files, model data or intake links in source control.
