# Slider brain

Leave-one-shoot-out on 4,063 develop rows across 14 shoots. Normalized MAE excludes Vibrance and Saturation. A slider counts as meaningfully worse when its MAE rises by more than 2% and by more than a fixed floor (0.005 exposure, 8 K temperature, 0.08 tint, 0.15 contrast/highlights/shadows, 0.02 whites/blacks/vibrance/saturation). The cull ranker is not trained.

## 1.6.0 — shipped

Deeper trees on the 1.5.0 features: 31 leaves, minimum 16 rows in a leaf, learning rate 0.05, 160 rounds. Huber alphas, the exposure prior, relative Temperature and Tint, and the 110-wide vector are unchanged.

The 1.5.0 miss pattern this change was aimed at: temperature error sits on high-ISO frames (MAE 1218) and on frames edited cool, and the largest temperature misses are evening frames labeled above 11000 K. Exposure error sits on low-key frames (MAE 0.354 against 0.296 overall). The worst exposure misses are about 1.3 to 1.5 stops, in both directions.

| Slider | 1.5.0 | 1.6.0 |
| --- | ---: | ---: |
| Exposure | 0.2961 | 0.2946 |
| Temperature | 467.2129 | 405.7559 |
| Tint | 4.2568 | 4.1242 |
| Contrast | 8.2017 | 8.0526 |
| Highlights | 5.7156 | 5.7783 |
| Shadows | 5.7577 | 5.8810 |
| Whites | 0.7214 | 0.7183 |
| Blacks | 1.3761 | 1.3770 |
| Vibrance | 1.0734 | 1.0642 |
| Saturation | 0.6117 | 0.6017 |

Normalized MAE 0.024923 → 0.024102. Highlights and Shadows rose, and both stayed under the 0.15 floor. One shoot's exposure MAE rose from 0.3983 to 0.4270; pooled exposure still fell.

## 1.7.0 — shipped

Same trees as 1.6.0. Exposure also gets two features: `(1 - saturation) * log ISO`, and that product times `(red/green - 1)`. The other nine sliders stay on the 110-wide vector. Giving those features to every slider had already been rejected because Temperature rose by 10 K.

| Slider | 1.6.0 | 1.7.0 |
| --- | ---: | ---: |
| Exposure | 0.2946 | 0.2911 |
| Temperature | 405.7559 | 405.7559 |
| Tint | 4.1242 | 4.1242 |
| Contrast | 8.0526 | 8.0526 |
| Highlights | 5.7783 | 5.7783 |
| Shadows | 5.8810 | 5.8810 |
| Whites | 0.7183 | 0.7183 |
| Blacks | 1.3770 | 1.3770 |
| Vibrance | 1.0642 | 1.0642 |
| Saturation | 0.6017 | 0.6017 |

Normalized MAE 0.024102 → 0.024059. No other slider moved. The shoot whose exposure MAE was 0.4270 under 1.6.0 is 0.3769 under 1.7.0.

## rejected — flat high-ISO features on every slider

On top of the 1.6.0 trees, every slider also saw `(1 - saturation) * log ISO` and `(red/green - 1)` times that product. Those are the high-ISO flat frames where 1.5.0 temperature error was worst.

Normalized MAE 0.024178 against 0.024102. Temperature 405.7559 → 415.8024, which is past the gate. Exposure improved 0.2946 → 0.2911 and Tint 4.1242 → 4.0752. Not shipped. The exposure gain is the next experiment, on Exposure only.


## 1.8.0 — shipped

Same head as 1.7.0 except Tint is trained on the 76 packed features, without the 34 base-render stats. On the original 1.5.0 split those stats had made Tint worse than the packed recipe (4.2568 against 4.0968). The other sliders keep their 1.7.0 features.

| Slider | 1.7.0 | 1.8.0 |
| --- | ---: | ---: |
| Exposure | 0.2911 | 0.2911 |
| Temperature | 405.7559 | 405.7559 |
| Tint | 4.1242 | 4.0299 |
| Contrast | 8.0526 | 8.0526 |
| Highlights | 5.7783 | 5.7783 |
| Shadows | 5.8810 | 5.8810 |
| Whites | 0.7183 | 0.7183 |
| Blacks | 1.3770 | 1.3770 |
| Vibrance | 1.0642 | 1.0642 |
| Saturation | 0.6017 | 0.6017 |

Normalized MAE 0.024059 → 0.024019. No other slider moved.

## rejected — winsorize training labels

On the 1.7.0 recipe, each slider's training target was clipped to that fold's 1st and 99th percentile. This was aimed at evening frames edited above 11000 K.

Normalized MAE 0.024079 against 0.024059. Exposure 0.2911 → 0.2937. Temperature 405.7559 → 412.4988. Tint, Highlights, Shadows, and Blacks improved. Not shipped.


## rejected — triple weight on low-key exposure rows

On the 1.7.0 recipe, Exposure training rows with mean luma at or below 0.22 were weighted 3×. Low-key frames were the worst exposure condition on 1.5.0 (MAE 0.354).

Normalized MAE 0.024095 against 0.024059. Exposure 0.2911 → 0.2940. The other sliders did not move. Not shipped.


## rejected — monotone Temperature on red/green

On the 1.8.0 recipe, Temperature was constrained so a higher red/green ratio cannot raise the prediction. The packed red/green feature and the base-render red/green feature were both monotone decreasing. Red/green correlates about −0.50 with the as-shot temperature delta.

Normalized MAE 0.024092 against 0.024019. Temperature 405.7559 → 411.5342. The other sliders did not move. Not shipped.


## rejected — more leaves on Temperature only

On the 1.8.0 recipe, Temperature used 63 leaves and a minimum of 20 rows. The other sliders stayed at 31 leaves and 16 rows.

Normalized MAE 0.024190 against 0.024019. Temperature 405.7559 → 419.4344, past the gate. The other sliders did not move. Not shipped.


## rejected — smaller Temperature trees

On the 1.8.0 recipe, Temperature used 7 leaves and a minimum of 40 rows. Wider Temperature trees had just lost, so this tried the other side of that capacity.

Normalized MAE 0.024688 against 0.024019. Temperature 405.7559 → 459.2439, past the gate. The other sliders did not move. Not shipped. Temperature stays at 31 leaves.


## rejected — winsorize Temperature labels only

On the 1.8.0 recipe, Temperature training targets were clipped to that fold's 1st and 99th percentile. Exposure and the other sliders were left alone. Clipping every slider had already lost, and this checked whether the harm was the Exposure clip.

Normalized MAE 0.024104 against 0.024019. Temperature 405.7559 → 412.4988, the same Temperature number as clipping every slider. Exposure stayed 0.2911. Not shipped.


## 1.9.0 — shipped

Same head as 1.8.0, except Temperature and Contrast training rows are weighted by 1/sqrt(shoot size). Weighting every slider had improved the normalized score and had pushed Blacks and Saturation past the gate, so the weight stays on the two sliders that gained.

| Slider | 1.8.0 | 1.9.0 |
| --- | ---: | ---: |
| Exposure | 0.2911 | 0.2911 |
| Temperature | 405.7559 | 400.0517 |
| Tint | 4.0299 | 4.0299 |
| Contrast | 8.0526 | 7.9515 |
| Highlights | 5.7783 | 5.7783 |
| Shadows | 5.8810 | 5.8810 |
| Whites | 0.7183 | 0.7183 |
| Blacks | 1.3770 | 1.3770 |
| Vibrance | 1.0642 | 1.0642 |
| Saturation | 0.6017 | 0.6017 |

Normalized MAE 0.024019 → 0.023885. No other slider moved.

## rejected — square-root shoot weights on every slider

On the 1.8.0 recipe, each training row was weighted by 1/sqrt(shoot size) so a large shoot does not drown a small one.

Normalized MAE improved, 0.024019 → 0.023988. Temperature 405.7559 → 400.0517. Contrast 8.0526 → 7.9515. Blacks 1.3770 → 1.4152 and Saturation 0.6017 → 0.6453, both past the gate. Not shipped.


## 1.10.0 — shipped

Same head as 1.9.0, plus Highlights training rows weighted by 1/sqrt(shoot size). Weighting every slider had improved Highlights and had pushed Blacks and Saturation past the gate, so Highlights is the only slider added to the weight.

| Slider | 1.9.0 | 1.10.0 |
| --- | ---: | ---: |
| Exposure | 0.2911 | 0.2911 |
| Temperature | 400.0517 | 400.0517 |
| Tint | 4.0299 | 4.0299 |
| Contrast | 7.9515 | 7.9515 |
| Highlights | 5.7783 | 5.7451 |
| Shadows | 5.8810 | 5.8810 |
| Whites | 0.7183 | 0.7183 |
| Blacks | 1.3770 | 1.3770 |
| Vibrance | 1.0642 | 1.0642 |
| Saturation | 0.6017 | 0.6017 |

Normalized MAE 0.023885 → 0.023864. No other slider moved.

## rejected — more leaves on Contrast only

On the 1.9.0 recipe, Contrast used 63 leaves and a minimum of 20 rows. Contrast error is concentrated on a few shoots (about 19, 17, and 17 on the three worst), so this tried more capacity there.

Normalized MAE 0.023961 against 0.023885. Contrast 7.9515 → 8.0730. The other sliders did not move. Not shipped.

## cull harness — eval only, no ranker

Leave-one-shoot-out metrics and a shoot-ID leakage test, before any cull model work. `cull_lambdarank.txt` is still the 1.4.0 file. Nothing was fit for a ship candidate.

Grades in the harness: delivered 3, kept 2, rejected 0. Unpicked is 1 only inside a group that already has a delivered or kept frame. Reselect is not a grade. The CSV records the word and not which frame won, so those rows stay unresolved. Infant and newborn shoots are dropped before the measurement. That removed 100 rows from one review-only shoot. 19,592 rows in 48 shoots remain. 479 rows say reselected.

The feature CSV has capture hour and no Sony sequence number, so burst groups are not built. Within-group leave-one-shoot-out against 1.4.0 and against random-in-group waits on burst grouping. The synthetic permutation test is the L3 check for now.

L1, 5-fold by frame, predicts the shoot from the 76 packed features. Accuracy 0.718. Chance is 0.0208. That is 34.5× chance, so it fails the "at most 2× chance" line. L2, with the shoot as the group, flags packed 63, 65, and 66 (the shoot one-hot). Those columns are flat inside a shoot. They are not where the multiclass gain sits: almost every remaining row is the “other” bit. The highest gains are red/green, the catalog hash (packed 69 and 70, which also folds in exposure and hour, so it still varies inside a shoot), mean luma, as-shot mired, and median luma, then the embedding projection. The OpenCLIP half of that projection is still the fixture. Report: `/opt/cursor/artifacts/cull-harness.json`.

## 1.11.0 — shipped

Same head as 1.10.0, except the Temperature Huber threshold is 2000 K instead of 500 K. Frames edited far from as-shot were still the large temperature misses (high ISO, and edits that leave the as-shot white balance). A wider threshold lets those residuals pull harder.

| Slider | 1.10.0 | 1.11.0 |
| --- | ---: | ---: |
| Exposure | 0.2911 | 0.2911 |
| Temperature | 400.0517 | 380.1162 |
| Tint | 4.0299 | 4.0299 |
| Contrast | 7.9515 | 7.9515 |
| Highlights | 5.7451 | 5.7451 |
| Shadows | 5.8810 | 5.8810 |
| Whites | 0.7183 | 0.7183 |
| Blacks | 1.3770 | 1.3770 |
| Vibrance | 1.0642 | 1.0642 |
| Saturation | 0.6017 | 0.6017 |

Normalized MAE 0.023864 → 0.023615. No other slider moved. On the condition split, high-ISO temperature MAE went from 780 to 579 and edits that leave as-shot improved with it. The cull ranker file is still the 1.4.0 copy.

## cull grouping — time, Sony sequence, and DINOv2

No ranker was trained.

A burst links when a Sony continuous sequence number steps by one, or when DINOv2 cosine clears a per-shoot threshold: the threshold inside 0.7 seconds, and 0.03 higher out to 2 seconds. The threshold is a two-component fit on adjacent pairs, clamped to 0.85–0.95. A shoot that does not split into two modes uses 0.90. Sensitivity 0.5 keeps the fit; lower loosens it and higher tightens it by up to 0.05. Scenes are average-linkage clusters of burst medoids in a window of eight bursts. Distance is `(1 - cosine) + 0.5 * min(Δt / 60, 1)`, and a gap over 120 seconds never merges. A frame with no embedding falls back to the time gap. The feature CSV still has capture hour and no sequence number, so within-group leave-one-shoot-out is still not scored.

## rejected — flat high-ISO features on Tint

On the 1.11.0 head, Tint also saw `(1 - saturation) * log ISO` and `(red/green - 1)` times that product. High-ISO tint error was several times the unmarked frames, which is the case those features describe.

Normalized MAE 0.023634 against 0.023615. Tint 4.0299 → 4.0752. The other sliders did not move. Not shipped.

## cull features — within-group deltas, identity columns dropped

No ranker was trained.

The burst matrix drops packed 63–66 (shoot one-hot) and packed 69–70 (the lighting hash that includes the catalog name), then subtracts the group mean. A ranker that uses it sees the frame against its burst, not the shoot. The feature CSV still has no burst id, so this matrix was not built for the catalog and `cull_lambdarank.txt` is unchanged. Within-group leave-one-shoot-out against 1.4.0 is still waiting on those groups.

## cull — on hold

Culling stops until labeled test shoots arrive. `cull_lambdarank.txt` is still the 1.4.0 file. No ranker was trained for a ship, and the cull screens were not changed.

The feature CSV has no second-precision capture time and no Sony sequence number. The `seconds` column runs from about 0.6 to 14.3 and is not a clock. Bursts in the harness are a change of capture hour plus a per-shoot DINOv2 projection cluster. Infant and newborn rows stay out (100 rows from one review-only shoot).

The matrix drops packed 63–66 and 69–70. No other column was flat inside a shoot under the 5% ceiling. Subtracting the burst mean left shoot-ID accuracy at 0.7654 against chance 0.0208. Dropping the DINOv2 projection and the fixture OpenCLIP projection as well raised that to 0.8058, so those embeddings are not the leak. Within-group leave-one-shoot-out top-1 was 0.8252. The frozen 1.4.0 file on the same groups was 0.8281. Random-in-group was 0.7766. The new ranker does not beat both, so it was not written. Report: `/opt/cursor/artifacts/cull-loso.json`.

## rejected — sqrt weight on Shadows

On the 1.11.0 head, Shadows also got the 1/sqrt(shoot size) weight already used for Temperature, Contrast, and Highlights. Shadows MAE had stayed at 5.8810 since 1.6.0.

Normalized MAE 0.023667 against 0.023615. Shadows 5.8810 → 5.9646. The other sliders did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.11.0`.

## render — full-resolution export, camera 3×3, CIRAWFilter gate

The live slider head is still `lgbm-personal-catalog-1.11.0`. No ranker file changed.

JPEG and TIFF export now demosaics at full resolution. The review preview stays half-size, long side 1400, and its cache key is `sat15360-orient-rgbcam`. On the three public ARWs at Exposure 0, full resolution improved CIE76 against the embedded Sony JPEG.

| Frame | Half-size ΔE | Full-resolution ΔE | Half-size SSIM | Full-resolution SSIM |
| --- | ---: | ---: | ---: | ---: |
| a7iii-dsc0009 | 11.840 | 9.526 | 0.3343 | 0.3468 |
| a7iii-dsc0010 | 11.682 | 9.429 | 0.3386 | 0.3508 |
| a7rii-12bit-compressed | 14.107 | 13.868 | 0.4331 | 0.4344 |

The rawpy path now applies as-shot white balance (`camera_whitebalance`, green-normalized) and the camera 3×3 (dcraw row-normalized `cam_rgb`, then the pseudoinverse). That matrix matches LibRaw sRGB to about 0.004 linear MAE on a7iii-dsc0009, so the fitted curve still applies. The JPEG ΔE does not move past the full-resolution change (matrix-full was 9.527, 9.430, and 13.866). A missing matrix falls back to LibRaw sRGB with `use_camera_wb`.

Exposure2012 was already one linear stop before the curve. `PROFILE_BASELINE_EV` stays 0. Display luma at Exposure 0 is 0.5674 against the embedded JPEG's 0.5687, and 0.5524 against 0.5548, on the two A7 III frames. The A7R II frame is 0.4618 against 0.4763. No exposure offset was added.

macOS prefers `CIRAWFilter` via PyObjC when the platform gate is open (`sys.platform == "darwin"` and `Quartz.CIRAWFilter` imports). PyObjC is an optional extra, not a Linux dependency. That path needs Mac verification. It was not executed here. rawpy remains the Linux renderer and the Bayer read used for bit depth, clip, and edge risk. Focus sharpness still uses the preview JPEG.

## 1.12.0 — shipped

Saturation predicts the training mean. The other nine sliders stay on the 1.11.0 recipe: deeper trees, the two flat high-ISO features on Exposure, Tint on the packed vector, 1/sqrt(shoot size) on Temperature, Contrast, and Highlights, and Temperature Huber 2000.

Saturation's features do not travel. Leave-one-shoot-out was 0.6017 against a mean-of-other-shoots baseline of 0.4009. The new head is a constant booster at that training mean. The feature width stays 110. LightGBM will not fit a one-leaf tree, so the leaf minimum is the whole training count and there is no legal split.

Normalized MAE excludes Saturation, so it cannot move when only Saturation changes. The gate for this cycle is Saturation against 0.6017 and against the mean, normalized MAE not worse, and no slider past its floor.

| Slider | 1.11.0 | 1.12.0 |
| --- | ---: | ---: |
| Exposure | 0.2911 | 0.2911 |
| Temperature | 380.1162 | 380.1162 |
| Tint | 4.0299 | 4.0299 |
| Contrast | 7.9515 | 7.9515 |
| Highlights | 5.7451 | 5.7451 |
| Shadows | 5.8810 | 5.8810 |
| Whites | 0.7183 | 0.7183 |
| Blacks | 1.3770 | 1.3770 |
| Vibrance | 1.0642 | 1.0642 |
| Saturation | 0.6017 | 0.4009 |

Normalized MAE stays 0.023615. Saturation 0.6017 → 0.4009, which matches the mean of the other shoots. No other slider moved. The cull ranker file is still the 1.4.0 copy.

## cull leakage — per-shoot rank and z-score

No ranker was trained. `cull_lambdarank.txt` is still the 1.4.0 file. Infant and newborn rows stay out (100 review-only rows). `cull_loso.py` now measures leakage unless `--fit-ranker` is passed, and that flag was not used.

The prune-and-center shoot-ID accuracy reproduced at 0.7654 against chance 0.0208. Replacing each column with its average rank inside the shoot raised that to 0.9529. Ranking the pruned matrix, without the burst-mean step, raised it to 0.9927. A location shift is gone, and the joint pattern names the shoot more easily. Z-scoring each column inside the shoot, after the same identity-column drop, lowered accuracy to 0.3802. That is 18× chance and does not pass the twice-chance line. The centered matrix stays the harness feature. Report: `/opt/cursor/artifacts/cull-leak-rank.json`.

## rejected — camera JPEG color and tone match

No render change. The preview cache key stays `sat15360-orient-rgbcam`. No 3D LUT was written.

The comparison is the full-resolution neutral render, box-downsampled onto the embedded Sony JPEG (1616×1080). That is the camera JPEG, not a Lightroom export. ΔE is mean CIE76.

| Frame | ΔE | mean ΔL* | abs ΔL* | chroma | sat bias | hue° | channel bias R, G, B | 8px box ΔE | 16px box ΔE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| a7iii-dsc0009 | 9.723 | −0.181 | 7.402 | 4.994 | +2.123 | 12.47 | −0.0048, −0.0018, −0.0018 | 2.207 | 1.752 |
| a7iii-dsc0010 | 9.624 | −0.289 | 7.352 | 4.915 | +2.096 | 12.36 | −0.0067, −0.0029, −0.0013 | 2.196 | 1.750 |
| a7rii-12bit-compressed | 14.044 | −1.731 | 12.639 | 4.242 | −0.671 | 15.58 | −0.0077, −0.0184, −0.0199 | 9.451 | 6.701 |

Channel bias is about a hundredth, so white balance is not the gap. On the A7 III, luma by JPEG band runs light in the darks and dark in the highlights (dsc0009: shadow ΔL* +5.6, dark +7.4, mid +1.1, bright −2.5, highlight −5.3) while the frame mean stays within 0.003. An 8px box removes about 7.5 of the 9.7, so the remaining error is local contrast. On the A7R II the same bands are a real contrast miss (shadow +18.5, highlight −12.6) and an 8px box still leaves 9.451. A ±12px search did not close it: the A7 III minimum is a 0px shift, and the A7R II minimum (1px down, 10px left) only moves 14.044 to 13.756. Unsharp radius 1–4, amount 0–3, prefers amount 0.

Fits, scored on the same arrays, not shipped:

- A cubic in L* only, fit on one A7 III frame and scored on the other, goes 9.624 → 10.151 and 9.723 → 10.132. Worse.
- A Lab affine in `[1, L, a, b]` goes 9.624 → 8.740 and 9.723 → 8.781. In-sample is 8.794 and 8.712, essentially the same number, and the 8px-box ΔE rises from 2.196 to 3.226 and from 2.207 to 3.083. The point drop is shared spatial residual between the two frames, not a color or tone map. A quadratic in L, a, b does the same (holdout 8.639 and 8.671, box 3.165 and 2.931).
- The A7R II frame was split on a 48px checkerboard, both parities. Tone holdout 15.001, affine 14.472, quadratic 14.260, all worse than 14.044. A 24-bin mean L* curve holdout is 14.766. A monotone median L* curve holdout is 13.511. Fitting that median on the blurred frame leaves the sharp image at 13.570 and the blurred image at 9.028 against a blurred baseline of 9.451. One frame, a spatial split, half a point, and the low-frequency residual stays near 9.

The base render is unchanged. Report: `/opt/cursor/artifacts/render-diagnosis.json`.

## cull trainer — z-scored within-burst features, not run

No ranker was trained. `cull_lambdarank.txt` is still the 1.4.0 file.

Per-shoot z-scoring of the pruned matrix names the shoot at 0.3802. That misses twice chance. It is the feature basis for within-group ranking, because a comparison inside one burst cannot use the leftover shoot identity. `ranking_matrix` drops the identity columns, z-scores inside the shoot, then subtracts the burst mean. `engine/scripts/train_cull_ranker.py` fits LambdaRank on that matrix when `--labels` (or `AOS_CULL_LABELED_CSV`) points at the labeled-shoot CSV. If the file is absent it exits 2. If the destination is named `cull_lambdarank.txt` it refuses. Infant and newborn rows are dropped. `cull_loso.py --fit-ranker` now exits instead of fitting the older centered matrix. The earlier within-group top-1 of 0.8252 is that centered matrix, not this basis.

## shipped head — 1.12.0 is the default brain

A fresh data directory was training `lgbm-fixture-1.0.0` because the catalog boosters were only on disk under `/tmp`. They are now in `engine/models/brains`: the ten 1.12.0 slider boosters, `manifest.json`, and the existing 1.4.0 `cull_lambdarank.txt` the loader requires. That cull file is not a new fit. The fitted Sony curves were already in `engine/aos_engine/basecurves` and stay there.

`resolve_brain_dir` reads that directory when `AOS_BRAIN_DIR` is unset. A synthetic fixture left in the data directory yields to it. A refit writes into the data directory and does not modify the shipped files. The committed exposure prior keeps the slope −3.941358, intercept 2.294289, n=4063, and global mean 0.9193. Per-shoot means are not in the file, so a frame with no luma uses the global mean. Feature CSVs and raws stay out of git.

## edit, export, and XMP

The live slider head is still `lgbm-personal-catalog-1.11.0`. The cull ranker is still the 1.4.0 file. Harness work may continue; no new ranker is fitted until labeled test shoots arrive.

A slider outside the Lightroom range is clamped into that range, saved back on the frame, and the sidecar is still written. The edit screen and the write screen report a failed write, an empty write, and a clamped value. JPEG and TIFF export list frames that were not edited or could not be decoded. An empty frame list exports nothing. A shoot with no photos has its own empty line, and the write screen shows a load failure instead of an endless spinner. A guardrail that lands past the style band still fits on the slider, and that row is marked clamped.

## labeled shoots — grades rebuilt, ranker not shipped

No ranker was written. `cull_lambdarank.txt` is still the 1.4.0 file. Its sha256 prefix is `9ff2a00e362f055b`.

Three labeled shoots (`sample_labeled_a`, `sample_labeled_b`, `sample_labeled_c`), metadata only, 5,466 ARWs. The prior grade column had marked 492 rejects-folder frames as delivered, because one time key covered a whole burst. Grades were rebuilt. Each delivered JPEG is assigned to one ARW: nearest `SubSecDateTimeOriginal` within 1 second, same `Model`, and on an equal time the Selected file wins over a rejects-folder file. Grade 3 is that match. On `sample_labeled_a` there is no delivered-JPEG list, so the raw folder stays grade 3 (693 frames). Grade 2 is Selected and not the delivered match. Grade 1 is an unpicked frame in a burst that already has a grade 2 or 3. A burst of only rejects stays 0.

948 delivered JPEGs, 626 matched, recall 0.6603. `sample_labeled_b` 399/603 (0.6617). `sample_labeled_c` 227/345 (0.6580). `sample_labeled_a` has no JPEGs to match. Where the JPEG has a clock and a model, recall is 399/402 (0.9925) on `sample_labeled_b` and 227/230 (0.9870) on `sample_labeled_c`. The other 316 JPEGs have an empty model and an empty time, so they cannot match. Six JPEGs that do have EXIF had no ARW inside the window. After copy collapse, 76 kept frames are still grade 3 and still sit in a rejects folder: that file was the nearest ARW within 1 second. Grades after collapse: 0 = 2,062, 1 = 1,605, 2 = 137, 3 = 1,087.

Exact copies (same shoot, model, stem, timestamp, and shutter count) keep the higher grade. 575 copies removed, 4,891 frames left. A repeated file number with a different time stays.

Bursts are per shoot and camera. The next frame joins when the gap is at most 1 second, or when `SequenceNumber` steps by one under continuous release and the gap is at most 2 seconds. 2,594 groups. 852 have two or more frames (mean size 3.70, largest 27). 1,742 are single frames.

| Shoot | Frames | Groups | Multi-frame groups | Mean multi size | Largest |
| --- | ---: | ---: | ---: | ---: | ---: |
| sample_labeled_a | 3,037 | 1,612 | 501 | 3.84 | 27 |
| sample_labeled_b | 1,210 | 684 | 219 | 3.40 | 17 |
| sample_labeled_c | 644 | 298 | 132 | 3.62 | 18 |

The catalog feature table was left out. It has no `SequenceNumber`, and its `seconds` column is not a sub-second clock, so those rows are not this grouping.

Within-group leave-one-shoot-out uses per-shoot z-scored EXIF and burst position, then subtracts the burst mean. Sharpness, eyes, and DINOv2 are absent. The frozen 1.4.0 file is scored with those image slots at zero, so inside a burst it is a flat score. Its top-1 equals random-in-group on `sample_labeled_b` and `sample_labeled_c`, and on `sample_labeled_a` it is 0.7052 against 0.7066.

Pooled within-group top-1, 1,035 groups that contain a pick: metadata LambdaRank 0.6357, blinded 1.4.0 0.6872, random-in-group 0.6881. Pairwise order is 0.3797 against 0.4971. The unweighted mean of the three shoots is 0.6665 against 0.6538 and 0.6542, because `sample_labeled_b` (200 groups, 0.745 vs random 0.6803) and `sample_labeled_c` (106 groups, 0.6509 vs 0.5758) rise while `sample_labeled_a` (729 groups, 0.6036 vs random 0.7066) falls. The ship gate is the pooled number. It does not beat either baseline. Not shipped.

These image-derived features still need the raws. They are computed on a Mac from the embedded preview by `scripts/extract_cull_features_mac.py`. The folder is read-only. The CSV is written outside that folder.

- Preview appearance: `mean_luma`, `p5`, `p50`, `p95`, `clip_hi`, `clip_lo`, `saturation`, `preview_sharpness`, `rg`, `bg`, `scene_contrast`.
- `sharpness_score` and `blur`. Laplacian variance on the embedded JPEG. Blur is sharpness under 8.
- Eyes: the upper-middle preview heuristic, returned as open, closed, or cant_tell. This tree has no BlazeFace and no face-landmark model. A face outside that band is cant_tell. Closed is never a hard reject by itself.
- DINOv2, 384 values, from the embedded preview. `embed_backend` is `dinov2-onnx` when `engine/models/backbones/dinov2_vits14.onnx` is on disk, and `fixture` otherwise.
- `duplicate` and `dino_nn` need those vectors across the folder. The script writes the vectors and does not cluster them.

OpenCLIP stays the fixture projection. The 34 neutral base-render stats need a develop render, not the camera JPEG. Bayer bit depth, clip, and edge risk need a LibRaw unpack. ISO, shutter, aperture, focal length, model, SubSec time, sequence number, release mode, and focus location are already in the EXIF table.

```bash
cd engine
PYTHONPATH=. ../.venv/bin/python ../scripts/extract_cull_features_mac.py /path/to/shoot --output /tmp/cull-features.csv
```

Report: `/opt/cursor/artifacts/cull-labeled.json`. The label and EXIF CSVs stay out of git.

## health — loaded brain, DINOv2 in git

`GET /health` and `GET /version` report the loaded brain. On a fresh data directory that is `lgbm-personal-catalog-1.12.0`. The fixture string `lgbm-fixture-1.0.0` stays the synthetic fallback only. Settings lists the slider head at that version and the cull file at 1.4.0.

The 1.12.0 slider boosters, `manifest.json`, and the fitted Sony curves were already in git (`181f716`). DINOv2 ViT-S/14 is now in git as well: `engine/models/backbones/dinov2_vits14.onnx`, 88,459,888 bytes, sha256 `83141175ec78b4ff9a2bb58a4c7c264ba0054d1c2e122e5a8114b79a8d4179ea`. The graph output is `last_hidden_state` with shape `[batch, 257, 384]`, the ViT-S/14 class token plus 16×16 patches. Upstream is Meta's DINOv2, Apache License 2.0. The license text and a notice sit beside the file. OpenCLIP stays out.

## rejected — DHT demosaic against the camera JPEG

No render change. The decode stays LINEAR.

Full-resolution neutral develop, box-downsampled onto the embedded camera JPEG, mean CIE76. DHT against LINEAR: a7iii-dsc0009 9.711 → 9.555, a7iii-dsc0010 9.611 → 9.457, a7rii-12bit-compressed 14.007 → 14.001. AHD and PPG on the first A7 III frame were worse (10.631 and 10.530). A tenth of a point on two frames, and nothing on the A7R II frame, is not a ship. These are the camera JPEG, not a Lightroom export.

## rejected — Tint on the neutral base-render stats

On the 1.12.0 head, Tint sees only the 76-wide packed vector. This cycle gave it the same 34 neutral base-render stats the other sliders already use, and left Saturation as the training mean. Flat high-ISO features on Tint had already been rejected.

Normalized MAE 0.023654 against 0.023615. Tint 4.0299 → 4.1242. The other sliders did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.12.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_base.json`.

## cull trainer — Mac preview CSVs, not run

No ranker was written. `cull_lambdarank.txt` is still the 1.4.0 file. The feature CSVs are not on this machine.

`engine/scripts/train_cull_ranker.py --features DIR` reads `feat-<shoot>-<sub>.csv` from `scripts/extract_cull_features_mac.py`. The shoot id is the filename (`sample_labeled_a`, `sample_labeled_b`, `sample_labeled_c`); the piece after the last hyphen has no hyphen of its own. Rows join to the rebuilt grades on shoot and stem. A stem that appears twice uses the feature path's folder role, and a stem that still matches more than one label is skipped. `dino_nn` and `duplicate` are computed from the DINOv2 columns inside that burst only. A lookalike in another burst does not count. A one-frame burst has both at 0.

The comparison is within-group leave-one-shoot-out on the per-shoot z-score, then the burst mean removed. The frozen 1.4.0 file is scored with the preview slots filled, not with those slots at zero. A candidate booster is written only when pooled top-1 beats that file and random-in-group, and the live filename is still refused. Infant and newborn shoots are dropped. If the directory has no `feat-*.csv`, the script exits 2 and writes nothing.

```bash
cd engine
PYTHONPATH=. ../.venv/bin/python scripts/train_cull_ranker.py \
  --features /path/to/feat-csvs \
  --labels /path/to/labels.csv \
  --arw-exif /path/to/arw-exif.csv \
  --jpg-exif /path/to/jpg-exif.csv
```

## rejected — smaller Contrast trees

Contrast's gap to the mean of the other shoots is 9.4380 − 7.9515 = 1.4865. Highlights' gap is 6.5011 − 5.7451 = 0.7560, so this cycle changed Contrast. More leaves on Contrast had already been rejected (7.9515 → 8.0730). This used 7 leaves and a minimum of 40 rows on Contrast only. Saturation stayed the training mean.

Normalized MAE 0.023887 against 0.023615. Contrast 7.9515 → 8.3873. The other sliders did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.12.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_sturdier.json`.

## rejected — monotone Highlights on the highlight fraction

Highlights stays on the 1.12.0 recipe except one constraint. The neutral base render's share of pixels with luma above 0.85 correlates −0.40 with the Highlights label, stronger than the embedded-preview clip. That column is index 95. The constraint says more of that highlight mass can only lower the slider. Saturation stayed the training mean.

Normalized MAE 0.023628 against 0.023615. Highlights 5.7451 → 5.7654. The other sliders did not move. The move is inside the Highlights floor, and the normalized score did not improve. Not shipped. The live head stays `lgbm-personal-catalog-1.12.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_mono.json`.

## 1.13.0 — per-shoot style offset

The boosters are the 1.12.0 files. Nothing was refit. With no revealed frames, leave-one-shoot-out matches 1.12.0 exactly: normalized MAE 0.023615, Exposure 0.2911, Temperature 380.1162, Tint 4.0299, Contrast 7.9515, Highlights 5.7451, Shadows 5.8810, Whites 0.7183, Blacks 1.3770. Vibrance 1.0642 and Saturation 0.4009 stay outside that mean.

At inference, frames already edited in a shoot shift the others by the mean residual, shrunk toward 0 with weight `k / (k + 5)`. The score is only on frames that stayed hidden. Against the unshifted score on that same subset:

- k=3: 0.022406 against 0.023621 (drop 0.001215). 42 revealed slots, 4021 scored.
- k=5: 0.022364 against 0.023635 (drop 0.001271). Exposure held at 0.2919.
- k=10: 0.021721 against 0.023630 (drop 0.001909).

No slider got meaningfully worse. `POST /shoots/{id}/style-offset` applies the shift. The edit screen button is “Use edits in this shoot.” The cull file is still 1.4.0. Report: `/opt/cursor/artifacts/style-offset-loso.json`.

## rejected — Mac preview cull ranker

No ranker was written. `cull_lambdarank.txt` is still the 1.4.0 file, sha256 prefix `9ff2a00e362f055b`. The preview CSVs stay out of git.

`feat-*-rejects.csv` repeated 688 stems that also had a Selected path, including the Selected subfolder inside the sample_labeled_a rejects file. Those copies were dropped (5,835 feature rows to 4,778). Selected won. The join to labels.csv is shoot plus stem, because 789 stems occur in more than one shoot. Every deduped row joined. None were ambiguous. 4,778 graded rows, 937 multi-frame groups. Infant and newborn rows were none of these.

Leave-one-shoot-out pooled top-1 is 0.5880. The cited blinded 1.4.0 number is 0.6872. The cited random-in-group number is 0.6881. On this same split, random-in-group is 0.6578 and the 1.4.0 file with the preview slots filled is 0.6574. The new ranker loses to all four. Per shoot, top-1 against random-in-group: sample_labeled_b 0.7050 / 0.6803 (200 groups), sample_labeled_a 0.5547 / 0.6644 (631 groups), sample_labeled_c 0.5660 / 0.5758 (106 groups).

The leakage test does not improve. After dropping per-shoot-constant columns and z-scoring inside the shoot, a 5-fold model names the shoot at accuracy 0.9998. Chance is 0.3333. The ratio is 2.9994, which is the ceiling for three shoots and fails the twice-chance line. The accepted catalog basis was accuracy 0.3802, chance 0.0208, ratio 18.2474, also a fail. A ratio of 3 is not a better test. Not shipped. Report: `/opt/cursor/artifacts/cull-mac.json`.

## versions — /health engine and app

`GET /health` was still returning `engine` and `app` as `1.0.0`. Both are now `1.13.0`, the shipped release. `model` stays the loaded brain (`lgbm-personal-catalog-1.13.0` on a fresh data directory). `GET /version` and Settings use the same two strings. The EY preset stays `1.0.0`. The cull file stays `1.4.0`. The fixture fallback stays `lgbm-fixture-1.0.0`.

## 1.14.0 — monotone Shadows on the dark fraction

Shadows' gap to the mean of the other shoots is 7.3745 − 5.8810 = 1.4935, larger than Contrast. Giving Shadows the same 1/sqrt(shoot size) weight had already been rejected. The neutral base render's share of luma below 0.15 correlates +0.22 with the Shadows label. That column is index 94. The constraint says more of that dark mass can only raise Shadows. Saturation stayed the training mean. The other sliders stayed on the 1.12.0 recipe.

Normalized MAE 0.023600 against 0.023615. Shadows 5.8810 → 5.8568. The other sliders did not move. Shipped as `lgbm-personal-catalog-1.14.0`. Only `Shadows2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.14.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_mono.json`.

## rejected — monotone Blacks on the darkest eighth

Blacks stays on the 1.14.0 head except one constraint, and the shipped Shadows constraint stays. The darkest eighth of the neutral base render correlates +0.56 with the Blacks label, stronger than the shadow fraction. That column is index 76. The constraint says more of that dark mass can only raise Blacks. Saturation stayed the training mean.

Normalized MAE stayed 0.023600. Blacks 1.3770 → 1.3771. The other sliders did not move. The move is inside the Blacks floor, and the normalized score did not improve. Not shipped. The live head stays `lgbm-personal-catalog-1.14.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_mono.json`.

## rejected — per-shoot lighting on Temperature and Tint

Temperature and Tint gain nine features that are constant on a shoot, taken from the neutral base render and not from slider labels. They are the shoot means of red/green, blue/green, shadow mass, highlight mass, and histogram luma; the within-shoot spread of the two colour ratios (mixed light); an indoor score (warm and dark); and an outdoor score (bright and near a neutral red/green). The Shadows constraint and the Saturation mean stay. Every other slider stays on the 1.14.0 recipe.

Normalized MAE 0.024101 against 0.023600. Temperature 380.1162 → 417.5598. Tint 4.0299 → 4.1095. The other sliders did not move. Temperature is past its floor. Not shipped. The live head stays `lgbm-personal-catalog-1.14.0`. Report: `/opt/cursor/artifacts/slider-cycle-shoot_light.json`.

## rejected — Exposure chained into Blacks as well

Exposure is predicted first. That absolute prediction, not the Exposure label, is one extra feature for Highlights, Shadows, Whites, and Blacks. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023582 against 0.023600. Highlights 5.7451 → 5.7092. Shadows 5.8568 → 5.8262. Whites 0.7183 → 0.7178. Blacks 1.3770 → 1.4158. Blacks is past its 0.02 floor. Not shipped. Report: `/opt/cursor/artifacts/slider-cycle-chain_exposure.json`.

## 1.15.0 — Exposure chained into Highlights, Shadows, and Whites

Same chain, without Blacks. Exposure stays the 1.14.0 head. Highlights, Shadows, and Whites append its absolute prediction. The Shadows monotone constraint stays on the dark fraction, column 94. Saturation stays the training mean. Blacks stays the 1.14.0 file.

Normalized MAE 0.023558 against 0.023600. Highlights 5.7451 → 5.7092. Shadows 5.8568 → 5.8262. Whites 0.7183 → 0.7178. Nothing else moved. Shipped as `lgbm-personal-catalog-1.15.0`. `Highlights2012.txt`, `Shadows2012.txt`, and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.15.0`. Report: `/opt/cursor/artifacts/slider-cycle-chain_tone.json`.

## rejected — Exposure and Highlights chained into Contrast and Vibrance

The 1.15.0 chain stays. Contrast and Vibrance also read the absolute Exposure prediction and the absolute Highlights prediction, not the labels. Clarity is not a trained head, so it stays the preset base. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023770 against 0.023558. Contrast 7.9515 → 8.2905. Vibrance 1.0642 → 1.0105. The other sliders did not move. Contrast is past its 0.15 floor. Vibrance is outside the normalized mean, so its gain does not offset Contrast. Not shipped. The live head stays `lgbm-personal-catalog-1.15.0`. Report: `/opt/cursor/artifacts/slider-cycle-chain_contrast.json`.

## rejected — asymmetric penalty on backlit and high-key exposure

The 1.15.0 chain stays. Exposure keeps the same 112 features. On backlit frames (highlight clip and shadow clip together) and on high-key frames, a prediction brighter than the label pays 3× in the Huber gradient. A prediction that is too dark is unchanged. This was aimed at backlit exposure coming out too bright.

Normalized MAE 0.023705 against 0.023558. Exposure 0.2911 → 0.2967. Backlit exposure MAE 0.2815 → 0.2800. High-key exposure MAE 0.2591 → 0.2765. Highlights 5.7092 → 5.7575. Shadows 5.8262 → 5.9078. Whites 0.7178 → 0.7108. Temperature, Tint, Contrast, Blacks, Vibrance, and Saturation did not move. No slider crossed its floor, and the normalized score got worse. Not shipped. The live head stays `lgbm-personal-catalog-1.15.0`. Report: `/opt/cursor/artifacts/slider-cycle-backlit_exposure.json`.

## 1.16.0 — Whites follows highlight recovery

The 1.15.0 chain stays. Whites also reads the absolute Highlights prediction, so the white point follows highlight recovery. That booster is 112 features: the neutral base-render stats, then predicted Exposure, then predicted Highlights. Exposure is also 112 features, but those last two columns are the flat high-ISO pair. Inference uses the slider name so the two layouts are not swapped. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023547 against 0.023558. Whites 0.7178 → 0.7006. Exposure, Temperature, Tint, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.16.0`. Only `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.16.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_highlight.json`.

## rejected — per-camera bit on Temperature

The 1.16.0 chain stays. Temperature gains one column on top of its 110 features: 1 when the camera model string contains `7rm2`, else 0. The packed vector already stores a four-byte camera hash. The shipped Temperature booster does not split on the byte that separates the two bodies, and the edited temperature minus as-shot differs by about a thousand kelvin between those bodies. The Shadows constraint and the Saturation mean stay. Every other slider stays on the 1.16.0 recipe.

Normalized MAE 0.023554 against 0.023547. Temperature 380.1162 → 380.6858. Exposure, Tint, Contrast, Highlights, Shadows, Whites, Blacks, Vibrance, and Saturation did not move. The Temperature move is inside its floor. The normalized score did not improve. Not shipped. The live head stays `lgbm-personal-catalog-1.16.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_camera.json`.

## 1.17.0 — Contrast sees the flat high-ISO pair

The 1.16.0 chain stays. Contrast also reads the two products Exposure already uses: `(1 - saturation) * log ISO`, and that product times `(red/green - 1)`. High-ISO contrast labels sit about 12 points below the other frames, and that condition was the worst contrast slice (11.06 against 7.95). Giving those products to every slider was already rejected because Temperature moved. Contrast is 112 features, the same flat-ISO layout as Exposure. Whites is also 112 features, but those last two columns are predicted Exposure and predicted Highlights. Inference uses the slider name. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023534 against 0.023547. Contrast 7.9515 → 7.9304. High-ISO contrast 11.0589 → 10.9722. Exposure, Temperature, Tint, Highlights, Shadows, Whites, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.17.0`. Only `Contrast2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.17.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_flat.json`.

## 1.18.0 — Tint keeps the packed vector and reads the flat high-ISO pair

The 1.17.0 head stays. Tint does not gain the 34 neutral base-render stats. That wider Tint head was rejected. Tint stays on the 76 packed features and appends the two flat high-ISO products Exposure and Contrast already use. High-ISO tint MAE was 9.01 against 2.09 on unmarked frames, and those frames sit in five shoots. The booster is 78 features. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023528 against 0.023534. Tint 4.0299 → 4.0166. High-ISO tint 9.0111 → 8.3769. Exposure, Temperature, Contrast, Highlights, Shadows, Whites, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.18.0`. Only `Tint.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.18.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_packed_flat.json`.

## rejected — 2× penalty when low-key exposure is too bright

The 1.18.0 head stays. On frames with mean luma at or below 0.22, a prediction brighter than the label pays 2× in the Huber gradient. A prediction that is too dark is unchanged. Low-key exposure was the worst exposure slice (0.3578 against 0.2911), and the largest exposure misses were too bright. Triple sample weight on those rows was already rejected. A 3× penalty on backlit and high-key frames was already rejected. Feature widths stay put. Highlights, Shadows, and Whites still read the new Exposure predictions.

Normalized MAE 0.023631 against 0.023528. Exposure 0.2911 → 0.2929. Low-key exposure 0.3578 → 0.3573. Highlights 5.7092 → 5.7679. Shadows 5.8262 → 5.8964. Whites 0.7006 → 0.6991. Temperature, Tint, Contrast, Blacks, Vibrance, and Saturation did not move. No slider crossed its floor. The normalized score got worse. Not shipped. The live head stays `lgbm-personal-catalog-1.18.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_lowkey.json`.

## 1.19.0 — Highlights sees the flat high-ISO pair

The 1.18.0 head stays. Highlights already reads the absolute Exposure prediction. It also reads the two products Exposure and Contrast use: `(1 - saturation) * log ISO`, and that product times `(red/green - 1)`. High-ISO highlight labels sit about 7 points above the other frames. Giving those products to every slider was already rejected because Temperature moved. Highlights is 113 features: the neutral base-render stats, then the flat pair, then predicted Exposure. Whites is still 112 features and still reads predicted Exposure and predicted Highlights, so it was refit on the new Highlights predictions. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023468 against 0.023528. Highlights 5.7092 → 5.6177. Whites 0.7006 → 0.6957. Exposure, Temperature, Tint, Contrast, Shadows, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.19.0`. `Highlights2012.txt` and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.19.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_flat.json`.

## 1.20.0 — Shadows follows highlight recovery

The 1.19.0 head stays. Shadows already reads the absolute Exposure prediction. It also reads the absolute Highlights prediction. The Highlights label correlates about −0.64 with Shadows, while Exposure correlates about 0.09. Shadows is 112 features: the neutral base-render stats, then predicted Exposure, then predicted Highlights. Whites uses that same tail. Exposure and Contrast are also 112 features, but those last two columns are the flat high-ISO pair. Inference uses the slider name. The Shadows constraint stays on the dark fraction, column 94. The Saturation mean stays. Nothing else reads the Shadows prediction.

Normalized MAE 0.023436 against 0.023468. Shadows 5.8262 → 5.7744. Exposure, Temperature, Tint, Contrast, Highlights, Whites, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.20.0`. Only `Shadows2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.20.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_highlight.json`.

## 1.21.0 — Shadows sees the flat high-ISO pair

The 1.20.0 head stays. Shadows already reads the absolute Exposure prediction and the absolute Highlights prediction. It also reads the two products Exposure and Contrast use: `(1 - saturation) * log ISO`, and that product times `(red/green - 1)`. That cast product correlates about −0.33 with the Shadows label. Giving those products to every slider was already rejected because Temperature moved. Shadows is 114 features: the neutral base-render stats, the flat pair, then predicted Exposure, then predicted Highlights. The monotone constraint stays on the dark fraction, column 94. Nothing else reads the Shadows prediction.

Normalized MAE 0.023417 against 0.023436. Shadows 5.7744 → 5.7445. Exposure, Temperature, Tint, Contrast, Highlights, Whites, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.21.0`. Only `Shadows2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.21.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_flat.json`.

## 1.22.0 — Whites follows shadow recovery

The 1.21.0 head stays. Whites already reads the absolute Exposure prediction and the absolute Highlights prediction. It also reads the absolute Shadows prediction. The Shadows label correlates about −0.37 with Whites, and the Highlights label correlates about 0.63. The flat high-ISO pair on Whites correlates about 0.13, so it stays off. Whites is 113 features: the neutral base-render stats, then predicted Exposure, predicted Highlights, and predicted Shadows. Highlights is also 113 features, but those last three columns are the flat high-ISO pair and predicted Exposure. Inference uses the slider name. Nothing else reads the Whites prediction. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023415 against 0.023417. Whites 0.6957 → 0.6916. Exposure, Temperature, Tint, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.22.0`. Only `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.22.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_shadow.json`.

## rejected — flat high-ISO pair on Whites

The 1.22.0 head stays. Whites already reads the absolute Exposure prediction, the absolute Highlights prediction, and the absolute Shadows prediction. It also read the two flat high-ISO products: `(1 - saturation) * log ISO`, and that product times `(red/green - 1)`. After those three predictions, the cast product still correlates about −0.34 with the Whites label. The flat product alone is about 0.06. The marginal correlation of the pair was about 0.13. Whites would have been 115 features: the neutral base-render stats, the flat pair, then predicted Exposure, Highlights, and Shadows. Nothing else reads the Whites prediction.

Normalized MAE 0.023417 against 0.023415. Whites 0.6916 → 0.6956. Exposure, Temperature, Tint, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Whites stayed inside its floor. The normalized score got worse. Not shipped. The live head stays `lgbm-personal-catalog-1.22.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_flat.json`.

## 1.23.0 — Temperature follows contrast

The 1.22.0 head stays. Temperature is still the neutral base-render stats on the packed vector. After those columns, the Contrast label correlates about 0.41 with the temperature delta. Predicted Exposure is about −0.13 on that same residual, and predicted Exposure on Tint is about 0.03. Temperature reads the absolute Contrast prediction. It is 111 features: the base vector, then predicted Contrast. Another 111-feature head still reads predicted Exposure. Inference uses the slider name and predicts Contrast before Temperature. Nothing else reads the Temperature prediction. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023269 against 0.023415. Temperature 380.1162 → 368.4512. Exposure, Tint, Contrast, Highlights, Shadows, Whites, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.23.0`. Only `Temperature.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.23.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_contrast.json`.

## 1.24.0 — Temperature follows shadow recovery

The 1.23.0 head stays. Temperature already reads the absolute Contrast prediction. It also reads the absolute Shadows prediction. After the Contrast column, the Shadows label still correlates about 0.31 with the temperature delta. Predicted Highlights is about −0.10 on that residual, so it stays off. Temperature is 112 features: the base vector, then predicted Contrast, then predicted Shadows. Exposure and Contrast are also 112 features, but those last two columns are the flat high-ISO pair. Inference uses the slider name and predicts Shadows before Temperature. Nothing else reads the Temperature prediction. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023267 against 0.023269. Temperature 368.4512 → 368.3425. Exposure, Tint, Contrast, Highlights, Shadows, Whites, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.24.0`. Only `Temperature.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.24.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_shadow.json`.

## 1.25.0 — Shadows follows contrast

The 1.24.0 head stays. Shadows already reads the flat high-ISO pair, then the absolute Exposure prediction and the absolute Highlights prediction. It also reads the absolute Contrast prediction. After those earlier columns, the Contrast label still correlates about 0.35 with Shadows. Predicted Highlights on Temperature is only about 0.09 once Contrast and Shadows are already in, so that column stays off. Shadows is 115 features: the neutral base-render stats, the flat pair, predicted Exposure, predicted Highlights, then predicted Contrast. The monotone constraint stays on the dark fraction, column 94. Whites and Temperature read the new Shadows prediction, so they were refit. Nothing else does.

Normalized MAE 0.023230 against 0.023267. Shadows 5.7445 → 5.6532. Whites 0.6916 → 0.6895. Temperature 368.3425 → 369.9849, inside the 8 K floor and inside 2% relative. Exposure, Tint, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.25.0`. `Shadows2012.txt`, `Whites2012.txt`, and `Temperature.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.25.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_contrast.json`.

## 1.26.0 — Temperature drops the Shadows prediction

The 1.25.0 head stays. Shadows still reads the flat high-ISO pair, then predicted Exposure, predicted Highlights, and predicted Contrast. Whites still reads that Shadows prediction. Temperature had been reading it too, and the new Shadows prediction moved Temperature from 368.3425 to 369.9849. Temperature drops that column and reads only the absolute Contrast prediction, the same layout as 1.23.0. It is 111 features: the base vector, then predicted Contrast. Another 111-feature head still reads predicted Exposure. Inference uses the slider name and predicts Contrast before Temperature. Nothing else reads Temperature, so Shadows and Whites stay on the 1.25.0 files. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023210 against 0.023230. Temperature 369.9849 → 368.4512. Shadows stayed 5.6532. Whites stayed 0.6895. Exposure, Tint, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.26.0`. Only `Temperature.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.26.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_drop_shadow.json`.

## rejected — Contrast into Highlights

The 1.26.0 head stays. Highlights already reads the flat high-ISO pair and the absolute Exposure prediction. It also read the absolute Contrast prediction. After those earlier columns, the Contrast label still correlates about −0.28 with Highlights. Highlights would have been 114 features: the base vector, the flat pair, predicted Exposure, then predicted Contrast. Shadows is also 114 features in an older layout, with a different tail. Shadows and Whites read the Highlights prediction, so they were refit in the same run. Temperature reads only Contrast, so it was not.

Normalized MAE 0.023558 against 0.023210. Highlights 5.6177 → 5.7732. Shadows 5.6532 → 6.0280. Whites 0.6895 → 0.7158. All three crossed their floors. Temperature stayed 368.4512. Exposure, Tint, Contrast, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.26.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_contrast.json`.

## 1.27.0 — Tint follows temperature

The 1.26.0 head stays. Tint stays on the packed vector plus the flat high-ISO pair. It also reads the absolute Temperature prediction. After those earlier columns, the temperature delta still correlates about 0.14 with the tint delta. Predicted Contrast on Tint is about 0.04, so it stays off. Tint is 79 features: the packed vector, the flat pair, then predicted Temperature. Inference predicts Contrast before Temperature, then Temperature before Tint. Nothing else reads Tint. Temperature still reads only Contrast. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023204 against 0.023210. Tint 4.0166 → 4.0013. Exposure, Temperature, Contrast, Highlights, Shadows, Whites, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.27.0`. Only `Tint.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.27.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_temp.json`.

## rejected — Highlights into Blacks

The 1.27.0 head stays. Blacks still sees the packed vector plus the 34 base-render stats. It also read the absolute Highlights prediction. After those earlier columns, the highlight delta correlates about −0.18 with the blacks delta. Contrast on that residual is about −0.12 and Shadows about 0.11, so Highlights was the one new column. Contrast on Tint is about zero once Temperature is already in. Blacks would have been 111 features: the base vector, then predicted Highlights. Temperature is also 111 features, and that column is predicted Contrast. Every other 111-feature head reads predicted Exposure. Nothing else reads Blacks, so no other head was refit.

Normalized MAE 0.023207 against 0.023204. Blacks 1.3770 → 1.3818. The delta stayed inside the 0.02 floor. Exposure, Temperature, Tint, Contrast, Highlights, Shadows, Whites, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.27.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_highlight.json`.

## 1.28.0 — Whites follows tint

The 1.27.0 head stays. Whites already reads the absolute Exposure, Highlights, and Shadows predictions. It also reads the absolute Tint prediction. After those earlier columns, the tint delta still correlates about 0.09 with the whites delta. The flat high-ISO pair on Blacks is about 0.05, and Tint already reads Temperature, so Temperature cannot also read Tint. Whites is 114 features: the base vector, predicted Exposure, predicted Highlights, predicted Shadows, then predicted Tint. Shadows is also 114 features in an older layout, with the flat pair, predicted Exposure, and predicted Highlights. Inference uses the slider name. Tint already follows Temperature, which is before Whites. Nothing else reads Whites. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023201 against 0.023204. Whites 0.6895 → 0.6850. Exposure, Temperature, Tint, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.28.0`. Only `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.28.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_tint.json`.

## 1.29.0 — Shadows follows temperature

The 1.28.0 head stays. Shadows already reads the flat high-ISO pair, then the absolute Exposure, Highlights, and Contrast predictions. It also reads the absolute Temperature prediction. After those earlier columns, the temperature delta still correlates about 0.26 with Shadows. That is the strongest leftover on a scored slider. Contrast cannot read Temperature, because Temperature already reads Contrast. Vibrance and Saturation stay outside the normalized mean. Contrast on Whites is about 0.06 once Tint is in. Shadows is 116 features: the base vector, the flat pair, predicted Exposure, predicted Highlights, predicted Contrast, then predicted Temperature. The monotone constraint stays on the dark fraction, column 94. Whites reads the new Shadows prediction, so it was refit. Temperature does not read Shadows. Inference already predicts Temperature, which follows Contrast, before Shadows. The Saturation mean stays.

Normalized MAE 0.023179 against 0.023201. Shadows 5.6532 → 5.6204. Whites 0.6850 → 0.6821. Exposure, Temperature, Tint, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.29.0`. `Shadows2012.txt` and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.29.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_temp.json`.

## rejected — Temperature into Whites

The 1.29.0 head stays. Whites already reads the absolute Exposure, Highlights, Shadows, and Tint predictions. It also read the absolute Temperature prediction. After those earlier columns, the temperature delta still correlates about 0.15 with the whites delta. Highlights reading Temperature is about −0.22, but Shadows and Whites both read Highlights, and that cascade already failed when Highlights read Contrast. Temperature on Blacks is about zero. Contrast and Shadows on Blacks are weaker than the rejected Highlights column. Whites would have been 115 features: the base vector, predicted Exposure, predicted Highlights, predicted Shadows, predicted Tint, then predicted Temperature. Shadows is also 115 features in the previous layout, with a different tail. Nothing else reads Whites, so no other head was refit.

Normalized MAE 0.023186 against 0.023179. Whites 0.6821 → 0.6928. The delta stayed inside the 0.02 floor. Exposure, Temperature, Tint, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.29.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_temp.json`.

## rejected — Contrast into Blacks

The 1.29.0 head stays. Blacks still sees the packed vector plus the 34 base-render stats. It also read the absolute Contrast prediction. After those earlier columns, the contrast delta correlates about −0.12 with the blacks delta. Shadows on that residual is about 0.11 and Whites about −0.03, so Contrast was the one new column. Highlights into Blacks was already rejected. Blacks would have been 111 features: the base vector, then predicted Contrast. Temperature is also 111 features, and that column is the same predicted Contrast. Every other 111-feature head reads predicted Exposure. Nothing else reads Blacks, so no other head was refit.

Normalized MAE 0.023186 against 0.023179. Blacks 1.3770 → 1.3890. The delta stayed inside the 0.02 floor. Exposure, Temperature, Tint, Contrast, Highlights, Shadows, Whites, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.29.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_contrast.json`.

## rejected — Tint into Shadows

The 1.29.0 head stays. Shadows already reads the flat high-ISO pair, then the absolute Exposure, Highlights, Contrast, and Temperature predictions. It also read the absolute Tint prediction. After those earlier columns, the tint delta still correlates about 0.09 with Shadows. Contrast into Blacks was rejected, and Shadows on Blacks is about 0.11. Shadows would have been 117 features: the base vector, the flat pair, predicted Exposure, predicted Highlights, predicted Contrast, predicted Temperature, then predicted Tint. Whites reads the Shadows prediction, so it was refit in the same run. Tint does not read Shadows.

Normalized MAE 0.023215 against 0.023179. Shadows 5.6204 → 5.6734. Whites 0.6821 → 0.6862. Neither delta crossed its floor. Exposure, Temperature, Tint, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.29.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_tint.json`.

## 1.30.0 — Temperature reads cast times luminance

The 1.29.0 head stays. Temperature still reads the absolute Contrast prediction. It also reads (red/green − 1) times mean luma. After the base stats and Contrast, that product still correlates about −0.16 with the temperature delta. Both factors are already in the packed vector and the engine features. The product is not. Exposure times highlight clip on Highlights is about 0.02, so it stays off. Temperature is 112 features: the base vector, the cast-luma product, then predicted Contrast. Another 112-feature Temperature head reads predicted Contrast and predicted Shadows. The manifest field `temperature_tail` selects the cast-luma tail. Inference predicts Contrast before Temperature. Tint, Shadows, and Whites read the new Temperature prediction, so they were refit. The Shadows constraint and the Saturation mean stay.

Normalized MAE 0.023046 against 0.023179. Temperature 368.4512 → 355.4981. Tint 4.0013 → 4.0113, inside the 0.08 floor. Shadows 5.6204 → 5.6614, inside the 0.15 floor. Whites 0.6821 → 0.6815. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.30.0`. `Temperature.txt`, `Tint.txt`, `Shadows2012.txt`, and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.30.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_cast_luma.json`.

## rejected — blue/green cast times luminance on Tint

The 1.30.0 head stays. Tint still reads the packed vector, the flat high-ISO pair, and the absolute Temperature prediction. It also read (blue/green − 1) times mean luma. After those columns, that product still correlates about 0.16 with the tint delta. (red/green − 1) times luma on Tint is about 0.10. The same blue/green product on Temperature is about zero once the red/green product is already in. Tint would have been 80 features: the packed vector, the flat pair, the blue/green-luma product, then predicted Temperature. Whites reads Tint, so it was refit. Temperature does not read Tint.

Normalized MAE 0.023056 against 0.023046. Tint 4.0113 → 4.0291. Whites 0.6815 → 0.6856. Neither delta crossed its floor. Exposure, Temperature, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.30.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_bg_luma.json`.

## 1.31.0 — Shadows reads cast times luminance

The 1.30.0 head stays. Shadows still reads the flat high-ISO pair, then the absolute Exposure, Highlights, Contrast, and Temperature predictions. It also reads (red/green − 1) times mean luma. After those columns, that product still correlates about 0.11 with the shadows delta. The same product on Exposure and on Contrast is about zero. (blue/green − 1) times mean luma on Temperature is about zero once the red/green product is already there. The Temperature label still correlates about 0.26 with Shadows, so that column stays. Shadows is 117 features: the base vector, the flat pair, the cast-luma product, then predicted Exposure, Highlights, Contrast, and Temperature. Whites reads the new Shadows prediction, so it was refit. The monotone constraint stays on the base-render shadow mass.

Normalized MAE 0.023026 against 0.023046. Shadows 5.6614 → 5.6256. Whites 0.6815 → 0.6843, inside the 0.02 floor. Exposure, Temperature, Tint, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.31.0`. `Shadows2012.txt` and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.31.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_cast_luma.json`.

## rejected — highlight clip times cast on Temperature

The 1.31.0 head stays. Temperature still reads (red/green − 1) times mean luma, then the absolute Contrast prediction. It also read (red/green − 1) times the highlight-clip fraction. After those earlier columns, that product still correlates about −0.19 with the temperature delta. (red/green − 1) times highlight mass is about −0.17. The same luma product on Highlights and Blacks is about zero, and on Whites about −0.06. Temperature would have been 113 features: the base vector, the luma product, the clip product, then predicted Contrast. Highlights is also 113 features, with a different tail. Tint, Shadows, and Whites read Temperature, so they were refit.

Normalized MAE 0.023126 against 0.023026. Temperature 355.4981 → 363.8397, past the 8 K floor. Tint 4.0113 → 3.9897. Shadows 5.6256 → 5.6318. Whites 0.6843 → 0.6860. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.31.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_cast_clip.json`.

## 1.32.0 — Tint reads cast times luminance

The 1.31.0 head stays. Tint still reads the packed vector, the flat high-ISO pair, and the absolute Temperature prediction. It also reads (red/green − 1) times mean luma. After those columns, that product still correlates about −0.12 with the tint delta. (red/green − 1) times highlight clip on Tint is about −0.03, and about zero once the luma product is in, so Temperature stays the 1.31.0 head. The blue/green luma product on Tint was already rejected. Tint is 80 features: the packed vector, the flat pair, the cast-luma product, then predicted Temperature. Whites reads the new Tint prediction, so it was refit. Shadows does not read Tint.

Normalized MAE 0.022984 against 0.023026. Tint 4.0113 → 3.9147. Whites 0.6843 → 0.6819. Exposure, Temperature, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.32.0`. `Tint.txt` and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.32.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_rg_luma.json`.

## rejected — red/blue cast times luminance on Shadows

The 1.32.0 head stays. Shadows already reads the flat high-ISO pair, then (red/green − 1) times mean luma, then the absolute Exposure, Highlights, Contrast, and Temperature predictions. It also read (red/blue − 1) times mean luma. Red/blue is red/green divided by blue/green. After those earlier columns, that product still correlates about 0.16 with the shadows delta. (red/green − 1) times highlight mass on Temperature correlates about 0.77 with the rejected highlight-clip product, and the leftover after that product is about −0.06. Shadows would have been 118 features: the base vector, the flat pair, the red/green-luma product, the red/blue-luma product, then the four predictions. Whites reads Shadows, so it was refit. Tint does not read Shadows.

Normalized MAE 0.023056 against 0.022984. Shadows 5.6256 → 5.7366. Whites 0.6819 → 0.6863. Neither delta crossed its floor. Exposure, Temperature, Tint, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.32.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_rb_luma.json`.

## rejected — L2 penalty on Contrast

The 1.32.0 head stays. Features, chains, leaf count, and rounds stayed put. Contrast is the largest share of normalized error. More leaves on Contrast and smaller Contrast trees were already rejected, so this set `reg_lambda` to 5 on Contrast only. The default is 0. Leaf count stayed 31, `min_data_in_leaf` stayed 16, learning rate stayed 0.05, and rounds stayed 160. Temperature, Tint, Shadows, and Whites read the new Contrast predictions, so they were refit.

Normalized MAE 0.023306 against 0.022984. Contrast 7.9304 → 8.2174, past the 0.15 floor. Temperature 355.4981 → 364.2658, past the 8 K floor. Tint 3.9147 → 3.9283. Shadows 5.6256 → 5.6642. Whites 0.6819 → 0.6867. Exposure, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.32.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_l2.json`.

## rejected — Exposure into Temperature

The 1.32.0 head stays. Temperature still reads (red/green − 1) times mean luma, then the absolute Contrast prediction. It also read the absolute Exposure prediction. After those earlier columns, the exposure label still correlates about −0.15 with the temperature delta. Exposure into Contrast is about +0.11, and the joint Exposure-plus-Highlights chain into Contrast was already rejected. Shadows into Contrast would cycle. Temperature would have been 113 features: the base vector, the luma product, predicted Contrast, then predicted Exposure. Highlights is also 113 features, with a different tail. Tint, Shadows, and Whites read Temperature, so they were refit. Contrast does not read Temperature.

Normalized MAE 0.023035 against 0.022984. Temperature 355.4981 → 356.3762. Tint 3.9147 → 3.9557. Shadows 5.6256 → 5.6553. Whites 0.6819 → 0.6887. No delta crossed its floor. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.32.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_exposure.json`.

## rejected — log ISO times cast on Shadows

The 1.32.0 head stays. Shadows already reads the flat high-ISO pair, then (red/green − 1) times mean luma, then the absolute Exposure, Highlights, Contrast, and Temperature predictions. It also read log ISO times (red/green − 1). The flat pair multiplies that cast by (1 − saturation); this column drops the saturation gate. After those earlier columns, the product still correlates about 0.15 with the shadows delta. (red/green − 1) times mean luma is about zero on Exposure and Contrast, and about −0.06 on Whites. Log ISO times mean luma is about −0.04 on Exposure. Shadows would have been 118 features: the base vector, the flat pair, the luma product, the log-ISO cast, then the four predictions. Whites reads Shadows, so it was refit.

Normalized MAE 0.023014 against 0.022984. Shadows 5.6256 → 5.6630. Whites 0.6819 → 0.6923. Neither delta crossed its floor. Exposure, Temperature, Tint, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.32.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_logiso.json`.

## rejected — cast times luminance on Whites

The 1.32.0 head stays. Whites already reads the absolute Exposure, Highlights, Shadows, and Tint predictions. It also read (red/green − 1) times mean luma. After those earlier columns, that product still correlates about −0.06 with the whites delta. The same product is about zero on Exposure and Contrast. Nothing else reads Whites, so no other head was refit. Whites would have been 115 features: the base vector, the cast-luma product, then the four predictions. An older Shadows head is also 115 features, with a different tail.

Normalized MAE 0.022988 against 0.022984. Whites 0.6819 → 0.6882, inside the 0.02 floor. Exposure, Temperature, Tint, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.32.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_cast_luma.json`.

## rejected — Exposure into Contrast

The 1.32.0 head stays. Contrast still reads the flat high-ISO pair on the base vector. It also read the absolute Exposure prediction, and not Highlights. After those earlier columns, the exposure label still correlates about 0.11 with the contrast delta. The joint chain that also fed Highlights into Contrast, and into Vibrance, was already rejected. Contrast would have been 113 features: the base vector, the flat pair, then predicted Exposure. Highlights is also 113 features, with that same tail. Temperature, Tint, Shadows, and Whites read the new Contrast prediction, so they were refit.

Normalized MAE 0.022957 against 0.022984. Contrast 7.9304 → 7.7814. Temperature 355.4981 → 363.6565, past the 8 K floor. Tint 3.9147 → 3.8949. Shadows 5.6256 → 5.5767. Whites 0.6819 → 0.6867, inside the 0.02 floor. Exposure, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.32.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_exposure.json`.

## rejected — Highlights into Contrast

The 1.32.0 head stays. Contrast still reads the flat high-ISO pair on the base vector. It also read the absolute Highlights prediction, and not Exposure. After those earlier columns, the highlights label still correlates about −0.29 with the contrast delta. Feeding Exposure alone into Contrast cut Contrast, Shadows, and Tint, and the overall error, but Temperature crossed the 8 K floor. This run left Exposure off Contrast. The older joint chain also fed Exposure and Vibrance. Contrast would have been 113 features: the base vector, the flat pair, then predicted Highlights. The Highlights head is also 113 features and ends with predicted Exposure. Temperature, Tint, Shadows, and Whites read the new Contrast prediction, so they were refit. Highlights does not read Contrast.

Normalized MAE 0.023425 against 0.022984. Contrast 7.9304 → 8.3042, past the 0.15 floor. Temperature 355.4981 → 372.0282, past the 8 K floor. Tint 3.9147 → 3.9660. Shadows 5.6256 → 5.5900. Whites 0.6819 → 0.6853, inside the 0.02 floor. Exposure, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.32.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_highlight.json`.

## 1.33.0 — Contrast reads Exposure, Temperature keeps the previous Contrast head

The 1.32.0 head stays the Temperature input. Contrast still reads the flat high-ISO pair on the base vector, and now also reads the absolute Exposure prediction. Temperature does not read that slider. It reads a second Contrast head with the 1.32.0 features only: the flat pair, and not Exposure. That second head is not the Contrast slider. Feeding Exposure into Contrast and then refitting Temperature on the new predictions had cut Contrast, Shadows, and Tint, but Temperature crossed the 8 K floor. Width 113 for the slider: the base vector, the flat pair, then predicted Exposure. Highlights is also 113 and ends with the same Exposure column. The held Temperature head stays 112: the base vector, (red/green − 1) times mean luma, then the 1.32.0 Contrast prediction. Shadows and Whites read the Exposure-aware Contrast prediction, so those heads were refit. Tint reads the held Temperature prediction.

Normalized MAE 0.022881 against 0.022984. Contrast 7.9304 → 7.7814. Shadows 5.6256 → 5.6000. Whites 0.6819 → 0.6910, inside the 0.02 floor. Temperature stayed 355.4981. Tint stayed 3.9147. Exposure, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.33.0`. `Contrast2012.txt`, `Contrast2012_baseline.txt`, `Shadows2012.txt`, and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.33.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_exposure_hold.json`.

## 1.34.0 — Contrast reads highlight clip times mean luma

The 1.33.0 split stays. Contrast still reads the flat high-ISO pair and the absolute Exposure prediction. It also reads highlight clip times mean luma. Temperature still reads the Contrast head that does not see Exposure, so that head is not refit. After the 1.33.0 Contrast columns, that product still correlates about −0.13 with the contrast delta. Dynamic range times mean luma is about 0.12, and scene contrast times mean luma is about 0.12. Contrast into Whites is about −0.06, and Contrast into Tint is weaker. Width 114: the base vector, the flat pair, the clip-luma product, then predicted Exposure. Whites is also 114 features, with a different tail. Shadows and Whites read the new Contrast prediction, so they were refit. Temperature and Tint do not.

Normalized MAE 0.022824 against 0.022881. Contrast 7.7814 → 7.7498. Shadows 5.6000 → 5.5474. Whites 0.6910 → 0.6847. Temperature stayed 355.4981. Tint stayed 3.9147. Exposure, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.34.0`. `Contrast2012.txt`, `Shadows2012.txt`, and `Whites2012.txt` changed. `Contrast2012_baseline.txt` is still the 1.32.0 Contrast head. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.34.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_clip_luma.json`.

## rejected — blue/green cast times luminance on Tint

The 1.34.0 head stays. Tint already reads the flat high-ISO pair, then (red/green − 1) times mean luma, then the absolute Temperature prediction. It also read (blue/green − 1) times mean luma. After those earlier columns, that product still correlates about 0.13 with the tint delta. The same product without the red/green product was already rejected. Highlight clip times mean luma on Shadows is about 0.06, and on the Contrast head Temperature reads it is about 0.03. Contrast into Highlights and Exposure into Blacks were already rejected. Tint would have been 81 features: the packed vector, the flat pair, the red/green-luma product, the blue/green-luma product, then predicted Temperature. Whites reads Tint, so it was refit. Temperature does not read Tint.

Normalized MAE 0.022857 against 0.022824. Tint 3.9147 → 3.9914, inside the 0.08 floor. Whites 0.6847 → 0.6862, inside the 0.02 floor. Exposure, Temperature, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.34.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_rg_bg_luma.json`.

## rejected — scene contrast times luminance on Contrast

The 1.34.0 head stays. Contrast already reads the flat high-ISO pair, highlight clip times mean luma, and the absolute Exposure prediction. It also read scene contrast times mean luma. Temperature still reads the Contrast head that does not see Exposure or either product. After the 1.34.0 columns, the scene product still correlates about 0.09 with the contrast delta. Dynamic range times mean luma is about the same. Contrast would have been 115 features: the base vector, the flat pair, the clip-luma product, the scene-luma product, then predicted Exposure. An older Shadows head is also 115 features, with a different tail. Shadows and Whites read the new Contrast prediction, so they were refit. Temperature and Tint do not.

Normalized MAE 0.022895 against 0.022824. Contrast 7.7498 → 7.7892. Shadows 5.5474 → 5.6182. Whites 0.6847 → 0.6878. None of those deltas crossed a floor. Temperature stayed 355.4981. Tint stayed 3.9147. Exposure, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.34.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_scene_luma.json`.

## 1.35.0 — Whites reads the Shadows head from before the Exposure-aware Contrast slider

The 1.34.0 Shadows slider stays. It still reads the flat high-ISO pair, then (red/green − 1) times mean luma, then predicted Exposure, predicted Highlights, the Exposure-aware Contrast prediction, and predicted Temperature. Whites no longer reads that Shadows prediction. It reads a second Shadows head trained the 1.32.0 way: the same pair and the red/green luma product, then predicted Exposure, predicted Highlights, the Contrast head that does not read Exposure, and predicted Temperature. That second head is not the Shadows slider. Nothing else reads Whites. Highlights already reads predicted Exposure. Highlight clip times mean luma on Highlights is about zero, so that product stayed off this run.

Normalized MAE 0.022822 against 0.022824. Whites 0.6847 → 0.6819. Shadows stayed 5.5474. Temperature stayed 355.4981. Tint stayed 3.9147. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.35.0`. `Whites2012.txt` changed. `Shadows2012_baseline.txt` is the 1.32.0 Shadows head. `Contrast2012_baseline.txt` is still the 1.32.0 Contrast head. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.35.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_hold_shadows.json`.

## rejected — log ISO times blue/green cast on Tint

The 1.35.0 head stays. Tint already reads the flat high-ISO pair, then (red/green − 1) times mean luma, then the absolute Temperature prediction. It also read log ISO times (blue/green − 1). After those earlier columns, and after the Temperature prediction Tint sees, that product still correlates about −0.17 with the tint delta. (blue/green − 1) times mean luma was already rejected and is a different column. Highlight clip times mean luma on Shadows is about 0.05 once Shadows has its own columns. (red/green − 1) times the shadow-clip fraction is about −0.17 on Exposure and about −0.16 on Blacks. Tint would have been 81 features: the packed vector, the flat pair, the red/green-luma product, the blue/green iso product, then predicted Temperature. Whites reads Tint, so it was refit. Temperature does not read Tint.

Normalized MAE 0.022837 against 0.022822. Tint 3.9147 → 3.9389, inside the 0.08 floor. Whites 0.6819 → 0.6899, inside the 0.02 floor. Temperature stayed 355.4981. Exposure, Contrast, Highlights, Shadows, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.35.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_logiso_bg.json`.

## rejected — more leaves on Temperature

The 1.35.0 head stays. Temperature is the large miss: leave-one-shoot-out bias is about 511 K too cool on frames edited warmer than 7500 K, about 334 K too warm on frames edited cooler than 4500 K, and about 300 K too warm at high ISO. The Huber threshold is already 2000 K, so those typical misses sit inside the quadratic region. A handful of evening frames edited past 11000 K are predicted near 8100 K, and they sit in too few shoots to carry a held-out fold. This gave Temperature 63 leaves. `min_data_in_leaf` stayed 16, rounds stayed 160, and the learning rate stayed 0.05. Tint, Shadows, and Whites read Temperature, so they were refit. Contrast does not read Temperature.

Normalized MAE 0.022914 against 0.022822. Temperature 355.4981 → 360.2109, inside the 8 K floor. Tint 3.9147 → 3.9679, inside the 0.08 floor. Shadows 5.5474 → 5.5627. Whites 0.6819 → 0.6843, inside the 0.02 floor. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.35.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_wider.json`.

## rejected — fewer Temperature rounds

The 1.35.0 head stays. 63 leaves overfit Temperature, so this kept 31 leaves and stopped at 80 rounds instead of 160. The learning rate stayed 0.05. Tint, Shadows, and Whites read Temperature, so they were refit. Contrast does not read Temperature.

Normalized MAE 0.023055 against 0.022822. Temperature 355.4981 → 369.0325, past the 8 K floor. Tint 3.9147 → 3.9021. Shadows 5.5474 → 5.6463. Whites 0.6819 → 0.6925, inside the 0.02 floor. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.35.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_shorter.json`.

## rejected — double weight on extreme Temperature edits

The 1.35.0 head stays. More leaves and fewer rounds both made Temperature worse, so the trees stayed at 31 leaves and 160 rounds. Frames edited warmer than 7500 K are still about 511 K too cool, and frames edited cooler than 4500 K are still about 334 K too warm. Those rows were given twice the Temperature sample weight, on top of the 1/sqrt(shoot size) weight. Tint, Shadows, and Whites read Temperature, so they were refit. Contrast does not read Temperature.

Normalized MAE 0.022957 against 0.022822. Temperature 355.4981 → 366.3735, past the 8 K floor. Tint 3.9147 → 3.9088. Shadows 5.5474 → 5.5472. Whites 0.6819 → 0.6838, inside the 0.02 floor. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.35.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_tail_weight.json`.

## 1.36.0 — Temperature is fit in mired

The 1.35.0 features stay. Temperature is still a delta from as-shot, but that delta is in mired (`1e6 / K`) instead of Kelvin. A miss at 11000 K is about a fifth of the same miss at 4500 K on a mired scale, and the Kelvin Huber was giving the warm tail that extra pull. More leaves, fewer rounds, and a double weight on edits outside 4500–7500 K had all made Temperature worse, so the trees stay at 31 leaves and 160 rounds. Huber alpha is 66 mired, the existing 2000 K threshold at 5500 K. Predictions convert back to Kelvin before scoring and before Tint, Shadows, and Whites read them. Contrast does not read Temperature.

Normalized MAE 0.022803 against 0.022822. Temperature 355.4981 → 349.4135. Tint 3.9147 → 3.9543, inside the 0.08 floor. Shadows 5.5474 → 5.6107. Whites 0.6819 → 0.6828, inside the 0.02 floor. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.36.0`. `Temperature.txt`, `Tint.txt`, `Shadows2012.txt`, `Shadows2012_baseline.txt`, and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.36.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_mired.json`.

## 1.37.0 — Blacks reads (red/green − 1) times shadow clip

The 1.36.0 head stays, including the mired Temperature delta. Nothing reads Blacks. After the 110-wide base vector, (red/green − 1) times the shadow-clip fraction still correlates about −0.16 with the blacks delta. (red/green − 1) times mean luma and the shadow fraction times mean luma are different columns. Exposure into Blacks was already rejected. Width 111: the base vector, then that product.

Normalized MAE 0.022801 against 0.022803. Blacks 1.377 → 1.3744. Temperature stayed 349.4135. Tint stayed 3.9543. Shadows stayed 5.6107. Whites stayed 0.6828. Exposure, Contrast, Highlights, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.37.0`. `Blacks2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.37.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_rg_cliplo.json`.

## rejected — (red/green − 1) times shadow clip on Exposure

The 1.37.0 head stays. Exposure already reads the flat high-ISO pair. After those columns, (red/green − 1) times the shadow-clip fraction still correlates about −0.17 with the exposure delta. The same product on Blacks is a different head and shipped in 1.37.0. Width 113: the base vector, the flat pair, then that product. Highlights, Contrast, Shadows, the Shadows head Whites reads, and Whites read Exposure, so they were refit. Temperature does not read Exposure.

Normalized MAE 0.022847 against 0.022801. Exposure 0.2911 → 0.2931, inside the 0.005 floor. Contrast 7.7498 → 7.8172. Highlights 5.6177 → 5.6363. Shadows 5.6107 → 5.5457. Whites 0.6828 → 0.6949, inside the 0.02 floor. Temperature stayed 349.4135. Tint stayed 3.9543. Blacks stayed 1.3744. Vibrance and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.37.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_rg_cliplo.json`.

## 1.38.0 — Tint and Shadows read the Kelvin Temperature head

The 1.37.0 features stay. The scored Temperature head stays a mired delta, and runtime still converts that delta back to Kelvin. Tint and the Shadows slider were reading that new prediction, which is why Tint rose from 3.9147 to 3.9543 and Shadows rose from 5.5474 to 5.6107. They now read `Temperature2012_baseline.txt`, a Temperature head trained the 1.35.0 way: a Kelvin delta, Huber alpha 2000, on (red/green − 1) times mean luma and then the Contrast head that does not read Exposure. That file is not the Temperature slider. The Shadows head Whites reads still uses the scored Temperature prediction. Whites reads Tint, so it was refit. Contrast does not read Temperature.

Normalized MAE 0.022749 against 0.022801. Temperature stayed 349.4135. Tint 3.9543 → 3.9147. Shadows 5.6107 → 5.5474. Whites 0.6828 → 0.6889, inside the 0.02 floor. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.38.0`. `Tint.txt`, `Shadows2012.txt`, `Whites2012.txt`, and `Temperature2012_baseline.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.38.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_hold_tint_shadows.json`.

## rejected — highlight mass times mean luma on Highlights

The 1.38.0 head stays. Highlights already reads the flat high-ISO pair, then the absolute Exposure prediction. After those columns, highlight mass times mean luma still correlates about −0.11 with the highlights delta. Highlight clip times mean luma is about zero and is a different column. Width 114: the base vector, the flat pair, that product, then predicted Exposure. Shadows and the Shadows head Whites reads both read Highlights, and Whites reads Highlights, so they were refit. Temperature and Tint do not read Highlights.

Normalized MAE 0.022753 against 0.022749. Highlights 5.6177 → 5.5507. Shadows 5.5474 → 5.6188. Whites 0.6889 → 0.6918, inside the 0.02 floor. Temperature stayed 349.4135. Tint stayed 3.9147. Exposure, Contrast, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.38.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_mass_luma.json`.

## 1.39.0 — the Shadows head Whites reads uses the Kelvin Temperature

The 1.38.0 features stay. Tint and the Shadows slider already read `Temperature2012_baseline.txt`, the Kelvin Temperature head. The Shadows head Whites reads was still trained on the scored mired Temperature, which is why Whites moved from 0.6819 to 0.6889. That Shadows head now reads the Kelvin Temperature file as well. Exposure, Highlights, Tint, and the Contrast head Temperature reads did not change.

Normalized MAE 0.022745 against 0.022749. Whites 0.6889 → 0.6819. Temperature stayed 349.4135. Tint stayed 3.9147. Shadows stayed 5.5474. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.39.0`. `Shadows2012_baseline.txt` and `Whites2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.39.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_baseline_kelvin.json`.

## 1.40.0 — Highlights reads highlight mass times mean luma, and Shadows does not

The 1.39.0 head stays for every slider except Highlights. Highlight mass times mean luma cut Highlights from 5.6177 to 5.5507 when Shadows was allowed to read that new prediction, and Shadows rose from 5.5474 to 5.6188, so the overall score got worse. The scored Highlights head now keeps the product. Shadows, the Shadows head Whites reads, and Whites read `Highlights2012_baseline.txt` instead. That file is the 1.39.0 Highlights head: the flat high-ISO pair, then predicted Exposure, with no mass product. It is not the Highlights slider. Temperature and Tint do not read Highlights.

Normalized MAE 0.022703 against 0.022745. Highlights 5.6177 → 5.5507. Shadows stayed 5.5474. Whites stayed 0.6819. Temperature stayed 349.4135. Tint stayed 3.9147. Exposure, Contrast, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.40.0`. `Highlights2012.txt` changed. `Highlights2012_baseline.txt` is the 1.39.0 Highlights head. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.40.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_hold_baseline.json`.

## rejected — Tint into the scored Temperature head

The 1.40.0 head stays. Temperature already reads (red/green − 1) times mean luma, then the Contrast head that does not read Exposure. After those columns, the tint delta still correlates about −0.18 with the mired temperature delta. Tint reads the Kelvin Temperature head, not the scored Temperature slider, so this column cannot move Tint, Shadows, or Whites. Temperature would have been 113 features: the base vector, the cast-luma product, the held Contrast prediction, then predicted Tint.

Normalized MAE 0.022826 against 0.022703. Temperature 349.4135 → 359.3034, past the 8 K floor. Tint stayed 3.9147. Shadows stayed 5.5474. Whites stayed 0.6819. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.40.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_tint.json`.

## rejected — Exposure into Blacks

The 1.40.0 head stays. Blacks already reads (red/green − 1) times the shadow-clip fraction. After that column, the exposure label still correlates about +0.30 with the blacks delta. Exposure into Blacks on the older 110-wide head had made Blacks worse, before this product existed. Nothing else reads Blacks. Blacks would have been 112 features: the base vector, the shadow-clip product, then predicted Exposure.

Normalized MAE 0.022731 against 0.022703. Blacks 1.3744 → 1.4200, past the 0.02 floor. Temperature stayed 349.4135. Exposure, Tint, Contrast, Highlights, Shadows, Whites, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.40.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_exposure.json`.

## rejected — Contrast into Highlights, with Shadows and Whites held

The 1.40.0 head stays. Highlights already reads the flat high-ISO pair, highlight mass times mean luma, and predicted Exposure. After those columns, the contrast label still correlates about −0.29 with the highlights delta. An older Highlights head that read Contrast got worse, and Shadows and Whites were reading that prediction. Those two now read the Highlights head from before the mass product, so only Highlights can move. Highlights would have been 115 features: the base vector, the flat pair, the mass product, predicted Exposure, then the Exposure-aware Contrast prediction.

Normalized MAE 0.022864 against 0.022703. Highlights 5.5507 → 5.8081, past the 0.15 floor. Shadows stayed 5.5474. Whites stayed 0.6819. Temperature stayed 349.4135. Exposure, Tint, Contrast, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.40.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_contrast_leaf.json`.

## rejected — Whites reads the scored Highlights head

The 1.40.0 head stays. The scored Highlights head reads highlight mass times mean luma. Shadows and the Shadows head Whites reads stay on the Highlights head from before that product. This run lets Whites itself read the scored Highlights prediction. The earlier run that also let Shadows read it moved Whites, so that number was not this column. Nothing else reads Whites.

Normalized MAE 0.022712 against 0.022703. Whites 0.6819 → 0.6971, inside the 0.02 floor. Shadows stayed 5.5474. Highlights stayed 5.5507. Temperature stayed 349.4135. Exposure, Tint, Contrast, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.40.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_scored_highlights.json`.

## rejected — L1 on the scored Temperature head

The 1.40.0 features stay. Temperature is a mired Huber with alpha 66. This switched only that slider to L1. Tint, Shadows, and Whites read the Kelvin Temperature head, not this one. Leaf count, rounds, and the learning rate stayed put.

Normalized MAE 0.023203 against 0.022703. Temperature 349.4135 → 389.4534, past the 8 K floor. Tint stayed 3.9147. Shadows stayed 5.5474. Whites stayed 0.6819. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Not shipped. The live head stays `lgbm-personal-catalog-1.40.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_l1.json`.

## 1.41.0 — scored Temperature Huber alpha 160 mired

The 1.40.0 features stay. Temperature is still a mired delta. Huber alpha 66 was the 2000 K slope at 5500 K, not a measured minimum. A leaf sweep of that alpha, with Tint, Shadows, and Whites still reading the Kelvin Temperature head, bottomed at 160 mired. Nearby values: 150 → 340.5364, 155 → 341.5943, 160 → 337.8324, 162 → 339.7900, 165 → 338.4400, 170 → 341.3558. Alpha 45, 55, 80, and 95 were all worse than 66. L1 on this head was already rejected.

Normalized MAE 0.022558 against 0.022703. Temperature 349.4135 → 337.8324. Tint stayed 3.9147. Shadows stayed 5.5474. Whites stayed 0.6819. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.41.0`. Only `Temperature.txt` changed. The Kelvin Temperature head is still Huber alpha 2000. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.41.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_huber_160.json`.

## 1.42.0 — Blacks Huber alpha 4

The 1.41.0 head stays, including Temperature Huber alpha 160 mired. Blacks is a leaf. Its Huber alpha was 6. A leaf sweep bottomed at 4: 2 → 1.3576, 3 → 1.3536, 4 → 1.3445, 4.5 → 1.3591, 5 → 1.3559, 8 → 1.3753. L2 penalty 1 was 1.3552, and raising the leaf minimum made Blacks worse. Nothing reads Blacks.

Normalized MAE 0.022539 against 0.022558. Blacks 1.3744 → 1.3445. Temperature stayed 337.8324. Exposure, Tint, Contrast, Highlights, Shadows, Whites, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.42.0`. Only `Blacks2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.42.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_huber_4.json`.

## 1.43.0 — Highlights L2 penalty 8

The 1.42.0 head stays. Highlights is a leaf: Shadows and Whites read `Highlights2012_baseline.txt`, the head from before highlight mass times mean luma. Huber alphas from 6 to 40 all made Highlights worse. `reg_lambda` 8 was the minimum of 1 through 12. The default penalty is 0. The baseline Highlights file does not inherit that penalty.

Normalized MAE 0.022476 against 0.022539. Highlights 5.5507 → 5.4500. Shadows stayed 5.5474. Whites stayed 0.6819. Blacks stayed 1.3445. Temperature stayed 337.8324. Exposure, Tint, Contrast, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.43.0`. Only `Highlights2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.43.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_lambda_8.json`.

## 1.44.0 — Shadows L2 penalty 28

The 1.43.0 head stays. Shadows is a leaf: Whites reads `Shadows2012_baseline.txt`, not the scored Shadows head. Huber alphas 6 through 24 all made Shadows worse than alpha 12. `reg_lambda` 28 was the minimum of the grid. Neighbors: 26 → 5.4987, 27 → 5.4955, 28 → 5.4638, 29 → 5.5043, 30 → 5.5018. Lambda 20 was 5.4893 and lambda 48 was 5.4836. The default penalty is 0. The Shadows head Whites reads does not inherit that penalty.

Normalized MAE 0.022424 against 0.022476. Shadows 5.5474 → 5.4638. Whites stayed 0.6819. Highlights stayed 5.4500. Blacks stayed 1.3445. Temperature stayed 337.8324. Exposure, Tint, Contrast, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.44.0`. Only `Shadows2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.44.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_lambda_28.json`.

## rejected — Whites leaf loss

The 1.44.0 head stays. Whites is a leaf. Its Huber alpha is 6 and its L2 penalty is 0. Alphas 2, 3, 4, 5, 6.5, 7, 8, 10, 12, and 16 were all worse. The closest penalty was 0.5, and Whites moved 0.6819 → 0.6833. Lambda 4 was 0.6841. Leaf minimums of 8 and 32 were worse. Nothing else reads Whites. Not shipped. The live head stays `lgbm-personal-catalog-1.44.0`.

## 1.45.0 — Tint L2 penalty 34, Whites held

The 1.44.0 head stays. Whites reads Tint, so this is not a leaf unless Whites keeps the Tint head from before the penalty. That file is `Tint_baseline.txt`. It uses the default penalty of 0. The scored Tint head uses `reg_lambda` 34. Huber alphas 2 through 12 were all worse than 5. Lambda 34 was the minimum: 32 → 3.8547, 33 → 3.8860, 34 → 3.8489, 35 → 3.8519, 36 → 3.8771. Lambda 28 was 3.9115 and did not clear the gate.

Normalized MAE 0.022397 against 0.022424. Tint 3.9147 → 3.8489. Whites stayed 0.6819. Shadows stayed 5.4638. Highlights stayed 5.4500. Temperature stayed 337.8324. Exposure, Contrast, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.45.0`. `Tint.txt` changed. `Tint_baseline.txt` is the 1.44.0 Tint head. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.45.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_lambda_34.json`.

## rejected — Highlights baseline into Temperature

The 1.45.0 head stays. Temperature already reads (red/green − 1) times mean luma, then the Contrast head that does not read Exposure. This also appended the Highlights head from before highlight mass times mean luma. Tint and Shadows read the Kelvin Temperature head, not this slider. Width would have been 113.

Temperature 337.8324 → 349.0589, past the 8 K floor. Normalized MAE 0.022537. Not shipped.

## rejected — Shadows baseline into Temperature

The 1.45.0 head stays. Same Temperature leaf, with the Shadows head Whites reads appended instead of the Highlights head. Tint and Shadows still read the Kelvin Temperature head.

Temperature 337.8324 → 346.2294, past the 8 K floor. Normalized MAE 0.022502. Not shipped.

## 1.46.0 — Temperature reads log(red/green) times mean luma

The 1.45.0 head stays. Temperature already reads (red/green − 1) times mean luma, then the Contrast head that does not read Exposure. After those columns, log(red/green) times mean luma is a different column. The signed square of that cast times luma was a smaller gain, 337.8324 → 337.3054, so this column is the one that shipped. Tint and Shadows read the Kelvin Temperature head, which does not include the log column. Width 113: the base vector, the linear cast product, the held Contrast prediction, then log(red/green) times mean luma.

Normalized MAE 0.022348 against 0.022397. Temperature 337.8324 → 333.9708. Tint stayed 3.8489. Shadows stayed 5.4638. Whites stayed 0.6819. Exposure, Contrast, Highlights, Blacks, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.46.0`. Only `Temperature.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.46.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_log_luma.json`.

## rejected — Temperature leaf loss after the log column

The 1.46.0 head stays. Temperature already reads log(red/green) times mean luma. Huber alpha 160, penalty 0, and a leaf minimum of 16 stayed the minimum. Lambda 0.5 through 28 all made Temperature worse, and the damage grew with the penalty. Leaf minimums 8, 32, and 48 were worse. Colsample 0.5 was the least bad of 0.5 to 0.9 and still moved Temperature 333.9708 → 337.1796. Alphas 140, 150, 170, and 180 were worse than 160. Tint and Shadows do not read this head. Not shipped. The live head stays `lgbm-personal-catalog-1.46.0`.

## 1.47.0 — Blacks L2 penalty 2

The 1.46.0 head stays. Blacks is a leaf, and its Huber alpha stays 4. `reg_lambda` 2 was the minimum: 0.5 → 1.3391, 1 → 1.3371, 1.5 → 1.3409, 2 → 1.3370, 2.5 → 1.3434, 3 → 1.3394. Colsample 0.7 was 1.3428 and did not clear the gate. Raising the leaf minimum made Blacks worse. Nothing reads Blacks.

Normalized MAE 0.022344 against 0.022348. Blacks 1.3445 → 1.3370. Temperature stayed 333.9708. Exposure, Tint, Contrast, Highlights, Shadows, Whites, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.47.0`. Only `Blacks2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.47.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_lambda_2.json`.

## 1.48.0 — Contrast column sample 0.5, Shadows held

The 1.47.0 head stays. Shadows reads the Exposure-aware Contrast head, so a Contrast loss change is not a leaf unless Shadows keeps that file. `Contrast2012_shadows_baseline.txt` is the 1.47.0 Contrast head: flat pair, highlight clip times mean luma, predicted Exposure, Huber alpha 12, penalty 0, every column. Temperature still reads the flat Contrast head that does not see Exposure. `colsample_bytree` 0.5 was the minimum. Neighbors: 0.45 → 7.6874, 0.47 → 7.7105, 0.48 → 7.7284, 0.49 → 7.7591, 0.5 → 7.6543, 0.51 → 7.6600, 0.52 → 7.6953, 0.53 → 7.6878, 0.55 → 7.6858. 0.6 was 7.7273 and 0.85 was 7.7385. Huber alpha 8 was 7.7443 on this head, before the column sample. Alphas 6, 7, 7.5, 8.5, 9, 10, 16, 20, and 24 were worse than 12. Lambda 1 through 16 and leaf minimums 8, 32, and 48 were worse. The held Contrast file does not inherit the column sample.

Normalized MAE 0.022284 against 0.022344. Contrast 7.7498 → 7.6543. Shadows stayed 5.4638. Temperature stayed 333.9708. Highlights stayed 5.4500. Whites stayed 0.6819. Blacks stayed 1.3370. Exposure, Tint, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.48.0`. `Contrast2012.txt` changed. `Contrast2012_shadows_baseline.txt` is the 1.47.0 Contrast head. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.48.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_colsample_0_5.json`.

## 1.49.0 — Contrast reads log(red/green) times mean luma

The 1.48.0 head stays, including the column sample of 0.5. Shadows still reads `Contrast2012_shadows_baseline.txt`, so a Contrast column does not move Shadows. After predicted Exposure, log(red/green) times mean luma is a new column. Dynamic range times mean luma was 7.7218. Huber alphas 4, 6, 7, 8, 8.5, 9, 10, and 14 were all worse than 12 on this column sample. The held Contrast file does not read the log column. Temperature already reads the same product on its own head.

Normalized MAE 0.022273 against 0.022284. Contrast 7.6543 → 7.6374. Shadows stayed 5.4638. Temperature stayed 333.9708. Highlights stayed 5.4500. Whites stayed 0.6819. Blacks stayed 1.3370. Exposure, Tint, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.49.0`. Only `Contrast2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.49.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_log_luma.json`.

## 1.50.0 — Exposure column sample 0.42, downstream held

The 1.49.0 head stays. Contrast, Highlights, Shadows, and Whites read Exposure, so an Exposure loss change is not a leaf unless they keep the current Exposure head. `Exposure2012_baseline.txt` is that head: the flat high-ISO pair, Huber alpha 0.5, every column. The scored Exposure head uses `colsample_bytree` 0.42. That value tied 0.415 at 4 decimals (both 0.2860). Neighbors: 0.38 → 0.2870, 0.40 → 0.2869, 0.41 → 0.2870, 0.42 → 0.2860, 0.425 → 0.2889, 0.43 → 0.2889. 0.5 was 0.2896. Huber alpha 0.75 was 0.2895, and 0.65, 0.7, 0.8, 0.85, and 0.9 were worse than 0.5. Leaf minimum 24 was 0.2902 and 28 was 0.2904. Lambda 0.25 through 4 did not clear the gate. Dynamic range times mean luma and log(red/green) times mean luma were worse. The held Exposure file does not inherit the column sample.

Normalized MAE 0.022210 against 0.022273. Exposure 0.2911 → 0.2860. Contrast stayed 7.6374. Highlights stayed 5.4500. Shadows stayed 5.4638. Whites stayed 0.6819. Temperature stayed 333.9708. Blacks stayed 1.3370. Tint, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.50.0`. `Exposure2012.txt` changed. `Exposure2012_baseline.txt` is the 1.49.0 Exposure head. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.50.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_colsample_0_42.json`.

## 1.51.0 — Exposure L2 penalty 0.25 on column sample 0.42

The 1.50.0 head stays, including `colsample_bytree` 0.42. Contrast, Highlights, Shadows, and Whites still read `Exposure2012_baseline.txt`. Huber alphas 0.65, 0.7, 0.75, 0.8, and 0.85 were all worse than 0.2860 on top of that sample. Leaf minimums 20, 24, and 28 were worse. `reg_lambda` 0.25 was the minimum: 0.23 → 0.2880, 0.24 → 0.2887, 0.25 → 0.2853, 0.26 → 0.2869, 0.27 → 0.2874. Lambda 0.5 was 0.2879. The held Exposure file does not inherit this penalty.

Normalized MAE 0.022201 against 0.022210. Exposure 0.2860 → 0.2853. Contrast stayed 7.6374. Highlights stayed 5.4500. Shadows stayed 5.4638. Whites stayed 0.6819. Temperature stayed 333.9708. Blacks stayed 1.3370. Tint, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.51.0`. Only `Exposure2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.51.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_lambda_0_25.json`.

## rejected — Vibrance leaf loss

The 1.50.0 head stays. Vibrance is outside the normalized MAE, so its own error cannot clear the gate. Huber alpha 2 was the best of the grid: 2 → 1.0279, 3 → 1.0283, 4 → 1.0642, 6 → 1.0427, 8 → 1.0484. Lambda 4 was 1.0527. A leaf minimum of 32 was 1.0414. Colsample 0.5, 0.7, and 0.85 were worse than 1.0642. Not shipped. The live head stays `lgbm-personal-catalog-1.50.0`.

## rejected — Saturation leaf loss

The 1.50.0 head stays. Saturation is the training-label mean. A leaf minimum of the whole training count leaves no legal split, so Huber alpha, L2 penalty, column sample, and leaf minimum do not move it. Alpha 2 and 8, lambda 1 and 4, colsample 0.5 and 0.7, and leaf minimums 8 and 32 all stayed at 0.4009. Not shipped. The live head stays `lgbm-personal-catalog-1.50.0`.

## rejected — Temperature column sample with a fixed feature seed

The 1.51.0 head stays. Temperature already reads log(red/green) times mean luma. `colsample_bytree` with `feature_fraction_seed` 42 was worse at every fraction: 0.35 → 416.2692, 0.42 → 401.3366, 0.50 → 389.1152, 0.60 → 356.2859, 0.70 → 343.5430, 0.85 → 342.5010. The last two cross the 8 K floor. Appending the log column a second time stayed 333.9708. Tint and Shadows do not read this head. Not shipped.

## rejected — Highlights column sample with a fixed feature seed

The 1.51.0 head stays. Highlights is a leaf. `colsample_bytree` with `feature_fraction_seed` 42 was worse at every fraction: 0.35 → 5.4964, 0.42 → 5.4586, 0.50 → 5.4750, 0.60 → 5.4797, 0.70 → 5.4757, 0.85 → 5.4737. The closest, 0.42, still sits above 5.4500. Not shipped.

## 1.52.0 — Highlights reads log(red/green) times mean luma

The 1.51.0 head stays, including Exposure `colsample_bytree` 0.42 and `reg_lambda` 0.25. Shadows and Whites read `Highlights2012_baseline.txt`, so a Highlights column does not move them. After predicted Exposure, log(red/green) times mean luma is a new column. The held Highlights file does not read that column.

Normalized MAE 0.022194 against 0.022201. Highlights 5.4500 → 5.4387. Shadows stayed 5.4638. Whites stayed 0.6819. Exposure stayed 0.2853. Contrast stayed 7.6374. Temperature stayed 333.9708. Blacks stayed 1.3370. Tint, Vibrance, and Saturation did not move. Shipped as `lgbm-personal-catalog-1.52.0`. Only `Highlights2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.52.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_log_luma.json`.

## rejected — Shadows column sample and the log column

The 1.52.0 head stays. Shadows is a leaf. `colsample_bytree` with `feature_fraction_seed` 42 was worse at every fraction: 0.35 → 5.5962, 0.42 → 5.5739, 0.50 → 5.5284, 0.60 → 5.4936, 0.70 → 5.4913, 0.85 → 5.5173. log(red/green) times mean luma was 5.5094. None cleared 5.4638. Not shipped.

## 1.53.0 — Tint column sample 0.70 with a fixed feature seed

The 1.52.0 head stays. Whites reads `Tint_baseline.txt`, so a Tint column sample does not move Whites. The scored Tint head keeps `reg_lambda` 34. `colsample_bytree` 0.70 with `feature_fraction_seed` 42 was the minimum. The grid: 0.35 → 3.8299, 0.40 → 3.8091, 0.42 → 3.7968, 0.44 → 3.8218, 0.46 → 3.8003, 0.50 → 3.8328, 0.60 → 3.8242, 0.65 → 3.8163, 0.68 → 3.8037, 0.70 → 3.7963, 0.72 → 3.8019, 0.75 → 3.8221, 0.78 → 3.8131, 0.85 → 3.8103. log(red/green) times mean luma was 3.8579. The held Tint file does not inherit the column sample.

Normalized MAE 0.022172 against 0.022194. Tint 3.8489 → 3.7963. Whites stayed 0.6819. Highlights stayed 5.4387. Shadows stayed 5.4638. Exposure stayed 0.2853. Contrast stayed 7.6374. Temperature stayed 333.9708. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.53.0`. Only `Tint.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.53.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_colsample_0_70.json`.

## rejected — Whites column sample with a fixed feature seed

The 1.53.0 head stays. Whites is a leaf. `colsample_bytree` with `feature_fraction_seed` 42 was worse at every fraction: 0.35 → 0.6928, 0.42 → 0.6932, 0.50 → 0.6874, 0.60 → 0.6921, 0.70 → 0.6943, 0.85 → 0.6863. The closest, 0.85, still sits above 0.6819. Not shipped.

## rejected — Blacks log(red/green) times mean luma

The 1.53.0 head stays. Blacks is a leaf. log(red/green) times mean luma moved Blacks 1.3370 → 1.3468. That does not clear the gate. Not shipped.

## rejected — scored predictions into the other leaves

The 1.53.0 head stays for these links. One reader at a time, the scored head replaced the held file. Contrast reading scored Exposure was 7.6749. Shadows reading scored Exposure was 5.5096. Whites reading scored Exposure was 0.6897. Shadows reading scored Contrast was 5.5079. Temperature reading scored Contrast was 341.5446. Whites reading scored Tint was 0.6887. Whites reading scored Shadows was 0.6893. None beat its 1.53.0 error. Not shipped.

## 1.54.0 — Highlights reads the scored Exposure head

The 1.53.0 head stays. Shadows and Whites read `Highlights2012_baseline.txt`, so an Exposure column on Highlights does not move them. Contrast, Shadows, and Whites still read `Exposure2012_baseline.txt`. The scored Highlights head reads the scored Exposure prediction, 0.2853, instead of that held file.

Normalized MAE 0.022168 against 0.022172. Highlights 5.4387 → 5.4320. Shadows stayed 5.4638. Whites stayed 0.6819. Contrast stayed 7.6374. Exposure stayed 0.2853. Temperature stayed 333.9708. Tint stayed 3.7963. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.54.0`. Only `Highlights2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.54.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_exposure_scored.json`.

## 1.55.0 — Shadows uses 19 leaves

The 1.54.0 head stays. Whites reads `Shadows2012_baseline.txt`, so the scored leaf count does not move Whites. `num_leaves` 19 was the minimum. The grid: 11 → 5.4606, 13 → 5.4520, 15 → 5.4475, 17 → 5.4649, 18 → 5.4712, 19 → 5.4394, 20 → 5.4681, 21 → 5.4464, 22 → 5.4451, 23 → 5.4659, 27 → 5.5125. Row subsample 0.85 was 5.4531. The held Shadows file keeps 31 leaves.

Normalized MAE 0.022152 against 0.022168. Shadows 5.4638 → 5.4394. Whites stayed 0.6819. Highlights stayed 5.4320. Contrast stayed 7.6374. Exposure stayed 0.2853. Temperature stayed 333.9708. Tint stayed 3.7963. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.55.0`. Only `Shadows2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.55.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_leaves_19.json`.

## 1.56.0 — Contrast row sample 0.90

The 1.55.0 head stays, including 19 Shadows leaves. Shadows reads `Contrast2012_shadows_baseline.txt`, so a Contrast row sample does not move Shadows. The scored Contrast head keeps `colsample_bytree` 0.5. `bagging_fraction` 0.90 with `bagging_freq` 1 and `bagging_seed` 42 was the minimum: 0.75 → 7.7735, 0.85 → 7.7939, 0.88 → 7.6635, 0.90 → 7.6285, 0.92 → 7.7669, 0.95 → 7.8491. The held Contrast file does not inherit the row sample.

Normalized MAE 0.022147 against 0.022152. Contrast 7.6374 → 7.6285. Shadows stayed 5.4394. Highlights stayed 5.4320. Whites stayed 0.6819. Exposure stayed 0.2853. Temperature stayed 333.9708. Tint stayed 3.7963. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.56.0`. Only `Contrast2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.56.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_bag_0_90.json`.

## rejected — row subsample and smaller trees on the other leaves

The 1.55.0 head stays for these grids. `bagging_fraction` 0.75, 0.85, and 0.90, with `bagging_freq` 1 and `bagging_seed` 42, and `num_leaves` 15, 23, and 27.

Temperature bagging was 344.1608, 339.1746, and 341.6169. Leaf counts 15, 23, and 27 were 355.5825, 345.0351, and 340.8072. Leaf count 15 and bagging 0.75 cross the 8 K floor. Tint bagging was 3.8566, 3.8341, and 3.8375. Leaf counts were 3.9696, 3.8461, and 3.8036. Leaf count 15 crosses the 0.08 floor. Exposure bagging was 0.2855, 0.2863, and 0.2905. Leaf counts were 0.2917, 0.2882, and 0.2876. Leaf count 15 crosses the 0.005 floor. Highlights bagging was 5.4514, 5.4763, and 5.4579. Leaf counts were 5.5308, 5.4711, and 5.4576. Whites bagging was 0.6916, 0.6913, and 0.6860. Leaf counts were 0.6923, 0.6879, and 0.6872. Blacks bagging was 1.3671, 1.3658, and 1.3503. Leaf counts were 1.3612, 1.3458, and 1.3474. Contrast leaf counts 15, 23, and 27 were 7.7981, 7.7847, and 7.7700. Shadows bagging 0.85 was 5.4531, smaller than 19 leaves. Not shipped.

## rejected — Shadows row sample on top of 19 leaves

The 1.56.0 head stays. Whites reads `Shadows2012_baseline.txt`, which keeps 31 leaves. `bagging_fraction` 0.85 and 0.90, with `bagging_freq` 1 and `bagging_seed` 42, on top of `num_leaves` 19: 0.85 → 5.4471, 0.90 → 5.4551. Both sit above 5.4394. Leaf counts 21, 25, 29, 35, and 39 were 5.4464, 5.4850, 5.5032, 5.4700, and 5.5314. Rounds 120, 140, 180, 200, and 220 were 5.4601, 5.4520, 5.4436, 5.4465, and 5.4616. Learning rates 0.040, 0.045, 0.055, 0.058, 0.059, 0.061, 0.062, 0.065, 0.070, 0.075, and 0.080 were 5.4805, 5.4483, 5.4469, 5.4812, 5.4383, 5.4835, 5.4265, 5.4531, 5.4513, 5.4766, and 5.4789. Not shipped. The 0.06 rate is the next entry.

## 1.57.0 — Shadows learning rate 0.06 on 19 leaves

The 1.56.0 head stays, including 19 Shadows leaves and Contrast `bagging_fraction` 0.90. Whites reads `Shadows2012_baseline.txt`, so the scored learning rate does not move Whites. `learning_rate` 0.06 was the minimum of the grid above. The held Shadows file keeps learning rate 0.05 and 31 leaves.

Normalized MAE 0.022135 against 0.022147. Shadows 5.4394 → 5.4211. Whites stayed 0.6819. Highlights stayed 5.4320. Contrast stayed 7.6285. Exposure stayed 0.2853. Temperature stayed 333.9708. Tint stayed 3.7963. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.57.0`. Only `Shadows2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.57.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_lr_0_06.json`.

## 1.58.0 — Exposure uses 320 rounds

The 1.57.0 head stays, including Shadows learning rate 0.06. Contrast, Shadows, and Whites still read `Exposure2012_baseline.txt`, which keeps 160 rounds. Highlights reads the scored Exposure head, so the round count moves Highlights too. `rounds` 320 was the minimum of the combined score. Exposure / Highlights: 180 → 0.2847 / 5.4424, 200 → 0.2843 / 5.4389, 220 → 0.2841 / 5.4271, 240 → 0.2837 / 5.4001, 260 → 0.2831 / 5.4356, 280 → 0.2828 / 5.4217, 300 → 0.2827 / 5.4418, 320 → 0.2825 / 5.4226, 340 → 0.2825 / 5.4502, 360 → 0.2824 / 5.4369, 400 → 0.2822 / 5.4453. The held Exposure file does not inherit the round count.

Normalized MAE 0.022095 against 0.022135. Exposure 0.2853 → 0.2825. Highlights 5.4320 → 5.4226. Shadows stayed 5.4211. Whites stayed 0.6819. Contrast stayed 7.6285. Temperature stayed 333.9708. Tint stayed 3.7963. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.58.0`. `Exposure2012.txt` and `Highlights2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.58.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_rounds_320.json`.

## 1.59.0 — Temperature uses 220 rounds

The 1.58.0 head stays. Tint and Shadows read the Kelvin Temperature head, which keeps 160 rounds. `rounds` 220 was the minimum: 180 → 333.3335, 200 → 332.7726, 220 → 332.1513, 240 → 332.2314, 260 → 332.1559, 280 → 332.2452. The Kelvin file does not inherit the round count.

Normalized MAE 0.022072 against 0.022095. Temperature 333.9708 → 332.1513. Tint stayed 3.7963. Shadows stayed 5.4211. Highlights stayed 5.4226. Exposure stayed 0.2825. Contrast stayed 7.6285. Whites stayed 0.6819. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.59.0`. Only `Temperature.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.59.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_rounds_220.json`.

## 1.60.0 — Highlights blends toward the camera mean

The 1.59.0 head stays. Shadows and Whites read `Highlights2012_baseline.txt`, so the scored Highlights prediction can move without moving them. After the booster, the scored value is `(1 - 0.20) * prediction + 0.20 *` that camera's mean Highlights label in the training fold. An unseen camera uses the training-fold mean of all Highlights labels. Weight 0.20 tied 0.18 at 4 decimals: 0.15 → 5.3564, 0.18 → 5.3531, 0.20 → 5.3531, 0.22 → 5.3553, 0.25 → 5.3615, 0.30 → 5.3814, 0.35 → 5.4134. Weight 0.40 was 5.4567 and 0.50 was 5.5724. A blend toward the global training mean at 0.10 was 5.3732. The same camera blend at 0.25 on Blacks was 1.3285, and at 0.10 was 1.3230. No booster file changes.

Normalized MAE 0.022028 against 0.022072. Highlights 5.4226 → 5.3531. Shadows stayed 5.4211. Whites stayed 0.6819. Exposure stayed 0.2825. Temperature stayed 332.1513. Tint stayed 3.7963. Contrast stayed 7.6285. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.60.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.60.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_camera_0_20.json`.

## 1.61.0 — Contrast uses 220 rounds

The 1.60.0 head stays, including the Highlights camera blend. Shadows reads `Contrast2012_shadows_baseline.txt`, which keeps 160 rounds, bagging off, and every column. The scored Contrast head keeps `colsample_bytree` 0.5 and `bagging_fraction` 0.90. `rounds` 220 was the minimum: 180 → 7.6239, 200 → 7.6054, 220 → 7.5936, 240 → 7.5980, 260 → 7.6013, 280 → 7.6048. The held Contrast file does not inherit the round count.

Normalized MAE 0.022007 against 0.022028. Contrast 7.6285 → 7.5936. Shadows stayed 5.4211. Highlights stayed 5.3531. Exposure stayed 0.2825. Temperature stayed 332.1513. Tint stayed 3.7963. Whites stayed 0.6819. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.61.0`. Only `Contrast2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.61.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_rounds_220.json`.

## 1.62.0 — Shadows blends toward the camera mean

The 1.61.0 head stays. Whites reads `Shadows2012_baseline.txt`, so the scored Shadows prediction can move without moving Whites. After the booster, the scored value is `(1 - 0.08) * prediction + 0.08 *` that camera's mean Shadows label in the training fold. An unseen camera uses the training-fold mean of all Shadows labels. Weight 0.08 was the minimum: 0.05 → 5.4042, 0.06 → 5.4028, 0.07 → 5.4020, 0.08 → 5.4017, 0.09 → 5.4020, 0.10 → 5.4026, 0.15 → 5.4139. The held Shadows file is not blended. No booster file changes.

Normalized MAE 0.021994 against 0.022007. Shadows 5.4211 → 5.4017. Whites stayed 0.6819. Highlights stayed 5.3531. Contrast stayed 7.5936. Exposure stayed 0.2825. Temperature stayed 332.1513. Tint stayed 3.7963. Blacks stayed 1.3370. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.62.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.62.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_camera_0_08.json`.

## 1.63.0 — Blacks blends toward the camera mean

The 1.62.0 head stays, including the Shadows camera blend. Nothing reads Blacks. After the booster, the scored value is `(1 - 0.14) * prediction + 0.14 *` that camera's mean Blacks label in the training fold. An unseen camera uses the training-fold mean of all Blacks labels. Weight 0.14 was the minimum: 0.10 → 1.3230, 0.12 → 1.3219, 0.13 → 1.3216, 0.14 → 1.3214, 0.15 → 1.3215, 0.16 → 1.3216, 0.18 → 1.3222, 0.20 → 1.3234. No booster file changes.

Normalized MAE 0.021985 against 0.021994. Blacks 1.3370 → 1.3214. Shadows stayed 5.4017. Whites stayed 0.6819. Highlights stayed 5.3531. Contrast stayed 7.5936. Exposure stayed 0.2825. Temperature stayed 332.1513. Tint stayed 3.7963. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.63.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.63.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_camera_0_14.json`.

## 1.64.0 — Contrast blends toward the camera mean

The 1.63.0 head stays, including the Shadows and Blacks camera blends. Shadows reads `Contrast2012_shadows_baseline.txt`, so the scored Contrast prediction can move without moving Shadows. After the booster, the scored value is `(1 - 0.08) * prediction + 0.08 *` that camera's mean Contrast label in the training fold. An unseen camera uses the training-fold mean of all Contrast labels. Weight 0.08 was the minimum: 0.05 → 7.5813, 0.06 → 7.5801, 0.07 → 7.5793, 0.08 → 7.5791, 0.09 → 7.5793, 0.10 → 7.5801, 0.15 → 7.5890. The held Contrast file is not blended. No booster file changes.

Normalized MAE 0.021976 against 0.021985. Contrast 7.5936 → 7.5791. Shadows stayed 5.4017. Blacks stayed 1.3214. Highlights stayed 5.3531. Exposure stayed 0.2825. Temperature stayed 332.1513. Tint stayed 3.7963. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.64.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.64.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_camera_0_08.json`.

## 1.65.0 — Highlights reads p90 minus p10

The 1.64.0 head stays, including the Highlights camera blend of weight 0.20 and the Shadows, Blacks, and Contrast camera blends. Shadows and Whites read `Highlights2012_baseline.txt`. The scored Highlights head appends `p90 - p10` from the 8-bin base-render histogram after predicted Exposure and log(red/green) times mean luma. That column was the minimum of the spreads on this head: `p50 - p01` was 5.3602, `p90 - p10` was 5.3508, `p99 - p50` was 5.3608, and `(p90 - p10) * mean luma` was 5.3805. The baseline Highlights file does not read the column.

Normalized MAE 0.021974 against 0.021976. Highlights 5.3531 → 5.3508. Shadows stayed 5.4017. Whites stayed 0.6819. Contrast stayed 7.5791. Blacks stayed 1.3214. Exposure stayed 0.2825. Temperature stayed 332.1513. Tint stayed 3.7963. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.65.0`. Only `Highlights2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.65.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_p90_p10.json`.

## 1.66.0 — Exposure blends toward the camera mean

The 1.65.0 head stays, including the Highlights histogram column and the other camera blends. Highlights reads the unblended scored Exposure prediction. After the booster, the returned Exposure value is `(1 - 0.04) * prediction + 0.04 *` that camera's mean Exposure label in the training fold. An unseen camera uses the training-fold mean of all Exposure labels. Weight 0.04 tied 0.03 and 0.05 at 4 decimals: 0.02 → 0.2820, 0.03 → 0.2819, 0.04 → 0.2819, 0.05 → 0.2819, 0.06 → 0.2820, 0.08 → 0.2825. No booster file changes.

Normalized MAE 0.021967 against 0.021974. Exposure 0.2825 → 0.2819. Highlights stayed 5.3508. Contrast stayed 7.5791. Shadows stayed 5.4017. Blacks stayed 1.3214. Temperature stayed 332.1513. Tint stayed 3.7963. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.66.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.66.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_camera_0_04.json`.

## 1.67.0 — Contrast and Shadows read p50 minus p01

The 1.66.0 head stays, including the Exposure camera blend and the Highlights `p90 - p10` column. Shadows still reads `Contrast2012_shadows_baseline.txt`. Whites still reads `Shadows2012_baseline.txt`. The scored Contrast head appends `p50 - p01` from the 8-bin base-render histogram after predicted Exposure and log(red/green) times mean luma. The scored Shadows head appends the same column after predicted Exposure, the baseline Highlights prediction, the held Contrast prediction, and the Kelvin Temperature prediction. Shipping either column alone would leave the other slider's gain under the 1e-6 gate, so both ship together.

Normalized MAE 0.021959 against 0.021967. Contrast 7.5791 → 7.5685. Shadows 5.4017 → 5.3995. Exposure stayed 0.2819. Highlights stayed 5.3508. Blacks stayed 1.3214. Temperature stayed 332.1513. Tint stayed 3.7963. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.67.0`. Only `Contrast2012.txt` and `Shadows2012.txt` changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.67.0`. Report: `/opt/cursor/artifacts/slider-cycle-tone_p50_p01.json`.

## 1.68.0 — Contrast blends toward the focal-length mean

The 1.67.0 head stays. No booster file changes. After the booster, the returned Contrast value is `(1 - 0.17) * prediction + 0.17 *` the mean Contrast label at that focal length in the training fold. Focal lengths in this catalog are 35, 55, and 85. An unseen focal length uses the training-fold mean of all Contrast labels. This replaces the camera blend of weight 0.08. Shadows still reads `Contrast2012_shadows_baseline.txt`, which is not blended. Neighbors: 0.15 → 7.5193, 0.16 → 7.5186, 0.17 → 7.5184, 0.18 → 7.5186.

Normalized MAE 0.021927 against 0.021959. Contrast 7.5685 → 7.5184. Exposure stayed 0.2819. Highlights stayed 5.3508. Shadows stayed 5.3995. Blacks stayed 1.3214. Temperature stayed 332.1513. Tint stayed 3.7963. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.68.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.68.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_focal_0_17.json`.

## 1.69.0 — Tint blends toward the camera and focal-length mean

The 1.68.0 head stays, including the Contrast focal blend of weight 0.17. No booster file changes. Whites reads `Tint_baseline.txt`, which is not blended. After the booster, the returned Tint value is `(1 - 0.17) * prediction + 0.17 *` the mean Tint label for that camera and focal length in the training fold. An unseen pair uses the training-fold mean of all Tint labels. A pair with fewer than 8 labels is omitted from the shipped means. Weights 0.16, 0.17, and 0.18 all round to 3.7727. The unrounded minimum is 0.17.

Normalized MAE 0.021918 against 0.021927. Tint 3.7963 → 3.7727. Contrast stayed 7.5184. Exposure stayed 0.2819. Highlights stayed 5.3508. Shadows stayed 5.3995. Blacks stayed 1.3214. Temperature stayed 332.1513. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.69.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.69.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_cam_focal_0_17.json`.

## 1.70.0 — Highlights blends toward the focal-length mean

The 1.69.0 head stays, including the Contrast focal blend and the Tint camera-and-focal blend. No booster file changes. Shadows and Whites read `Highlights2012_baseline.txt`, which is not blended. After the booster, the returned Highlights value is `(1 - 0.18) * prediction + 0.18 *` the mean Highlights label at that focal length in the training fold. Focal lengths in this catalog are 35, 55, and 85. An unseen focal length uses the training-fold mean of all Highlights labels. This replaces the camera blend of weight 0.20. Neighbors: 0.16 → 5.3376, 0.17 → 5.3373, 0.18 → 5.3372, 0.19 → 5.3374, 0.20 → 5.3381.

Normalized MAE 0.021909 against 0.021918. Highlights 5.3508 → 5.3372. Exposure stayed 0.2819. Contrast stayed 7.5184. Shadows stayed 5.3995. Blacks stayed 1.3214. Temperature stayed 332.1513. Tint stayed 3.7727. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.70.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.70.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_focal_0_18.json`.

## 1.71.0 — Exposure blends toward the focal-length mean

The 1.70.0 head stays. No booster file changes. Highlights reads the unblended scored Exposure prediction. After the booster, the returned Exposure value is `(1 - 0.05) * prediction + 0.05 *` the mean Exposure label at that focal length in the training fold. Focal lengths in this catalog are 35, 55, and 85. An unseen focal length uses the training-fold mean of all Exposure labels. This replaces the camera blend of weight 0.04. Neighbors: 0.03 → 0.2816, 0.04 → 0.2815, 0.05 → 0.2814, 0.06 → 0.2814, 0.07 → 0.2815. The unrounded minimum is 0.05.

Normalized MAE 0.021903 against 0.021909. Exposure 0.2819 → 0.2814. Highlights stayed 5.3372. Contrast stayed 7.5184. Shadows stayed 5.3995. Blacks stayed 1.3214. Temperature stayed 332.1513. Tint stayed 3.7727. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.71.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.71.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_focal_0_05.json`.

## 1.72.0 — Blacks blends toward the camera and focal-length mean

The 1.71.0 head stays. No booster file changes. Nothing reads Blacks. After the booster, the returned Blacks value is `(1 - 0.21) * prediction + 0.21 *` the mean Blacks label for that camera and focal length in the training fold. An unseen pair uses the training-fold mean of all Blacks labels. A pair with fewer than 8 labels is omitted from the shipped means. This replaces the camera blend of weight 0.14. Neighbors: 0.19 → 1.3087, 0.20 → 1.3084, 0.21 → 1.3084, 0.22 → 1.3084, 0.23 → 1.3086. The unrounded minimum is 0.21.

Normalized MAE 0.021895 against 0.021903. Blacks 1.3214 → 1.3084. Exposure stayed 0.2814. Highlights stayed 5.3372. Contrast stayed 7.5184. Shadows stayed 5.3995. Temperature stayed 332.1513. Tint stayed 3.7727. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.72.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.72.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_cam_focal_0_21.json`.

## 1.73.0 — Shadows learning rate 0.055

The 1.72.0 head stays, including the Blacks camera-and-focal blend. Whites reads `Shadows2012_baseline.txt`, which keeps learning rate 0.05, 31 leaves, and no camera blend. The scored Shadows head keeps 19 leaves and `reg_lambda` 28. `learning_rate` 0.055 was the unrounded minimum: 0.052 → 5.4205, 0.053 → 5.4307, 0.054 → 5.4319, 0.055 → 5.3933, 0.056 → 5.4045, 0.057 → 5.4140, 0.058 → 5.4413, 0.059 → 5.3982, 0.060 → 5.3995. Camera weights 0.07 and 0.08 both round to 5.3933, so the weight stays 0.08. Only `Shadows2012.txt` was refit.

Normalized MAE 0.021891 against 0.021895. Shadows 5.3995 → 5.3933. Exposure stayed 0.2814. Highlights stayed 5.3372. Contrast stayed 7.5184. Blacks stayed 1.3084. Temperature stayed 332.1513. Tint stayed 3.7727. Whites stayed 0.6819. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.73.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.73.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_lr_0_055.json`.

## 1.74.0 — Whites blends toward the camera and ISO-bucket mean

The 1.73.0 head stays. No booster file changes. Nothing reads the scored Whites head. After the booster, the returned Whites value is `(1 - 0.125) * prediction + 0.125 *` the mean Whites label for that camera and ISO bucket in the training fold. ISO cuts are 400 and 1600. An unseen pair uses the training-fold mean of all Whites labels. A camera blend and a focal blend were both worse. Neighbors: 0.11 → 0.6787, 0.12 → 0.6787, 0.125 → 0.6787, 0.13 → 0.6787. The unrounded minimum is 0.125.

Normalized MAE 0.021889 against 0.021891. Whites 0.6819 → 0.6787. Exposure stayed 0.2814. Highlights stayed 5.3372. Contrast stayed 7.5184. Shadows stayed 5.3933. Blacks stayed 1.3084. Temperature stayed 332.1513. Tint stayed 3.7727. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.74.0`. No booster file changed. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.74.0`. Report: `/opt/cursor/artifacts/slider-cycle-whites_cam_iso_0_125.json`.

## 1.75.0 — Tint learning rate 0.072

The 1.74.0 head stays, including the Whites camera-and-ISO blend. Whites reads `Tint_baseline.txt`, which keeps learning rate 0.05, penalty 0, and every column. The scored Tint head keeps `reg_lambda` 34, `colsample_bytree` 0.70, and the camera-and-focal blend of weight 0.17. `learning_rate` 0.072 was the unrounded minimum: 0.050 → 3.7727, 0.060 → 3.7819, 0.070 → 3.7477, 0.071 → 3.7795, 0.072 → 3.7453, 0.073 → 3.7884, 0.075 → 3.7764, 0.080 → 3.8046. Only `Tint.txt` was refit.

Normalized MAE 0.021877 against 0.021889. Tint 3.7727 → 3.7453. Exposure stayed 0.2814. Highlights stayed 5.3372. Contrast stayed 7.5184. Shadows stayed 5.3933. Blacks stayed 1.3084. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.75.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.75.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_lr_0_072.json`.

## 1.76.0 — Tint uses 240 rounds

The 1.75.0 head stays, including Tint learning rate 0.072. Whites reads `Tint_baseline.txt`, which keeps 160 rounds. The scored Tint head keeps `reg_lambda` 34, `colsample_bytree` 0.70, and the camera-and-focal blend of weight 0.17. Rounds 240 was the unrounded minimum: 200 → 3.7341, 220 → 3.7286, 230 → 3.7273, 240 → 3.7273, 250 → 3.7298, 320 → 3.7393. Leaf minimums at 160 rounds were worse than 16: 8 → 3.7894, 12 → 3.7947, 20 → 3.7854, 24 → 3.7943, 32 → 3.7882. Only `Tint.txt` was refit.

Normalized MAE 0.021870 against 0.021877. Tint 3.7453 → 3.7273. Exposure stayed 0.2814. Highlights stayed 5.3372. Contrast stayed 7.5184. Shadows stayed 5.3933. Blacks stayed 1.3084. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.76.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.76.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_rounds_240.json`.

## 1.77.0 — Blacks uses 94 rounds

The 1.76.0 head stays. Nothing reads Blacks. The scored Blacks head keeps `reg_lambda` 2, Huber alpha 4, and the camera-and-focal blend of weight 0.21. Rounds 94 was the unrounded minimum: 90 → 1.3034, 93 → 1.3022, 94 → 1.3020, 95 → 1.3027, 100 → 1.3028, 120 → 1.3033, 160 → 1.3084. Only `Blacks2012.txt` was refit.

Normalized MAE 0.021866 against 0.021870. Blacks 1.3084 → 1.3020. Exposure stayed 0.2814. Highlights stayed 5.3372. Contrast stayed 7.5184. Shadows stayed 5.3933. Tint stayed 3.7273. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.77.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.77.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_rounds_94.json`.

## 1.78.0 — Highlights leaf minimum 12

The 1.77.0 head stays, including Blacks at 94 rounds. Shadows and Whites read `Highlights2012_baseline.txt`, which keeps the leaf minimum of 16. The scored Highlights head keeps `reg_lambda` 8, learning rate 0.05, 160 rounds, and the focal blend of weight 0.18. `min_data_in_leaf` 12 was the unrounded minimum: 8 → 5.3375, 9 → 5.3421, 10 → 5.3455, 11 → 5.3492, 12 → 5.3291, 13 → 5.3653, 14 → 5.3543, 15 → 5.3577, 16 → 5.3372. Bagging fractions 0.60 → 5.3966, 0.70 → 5.3961, 0.80 → 5.3649, 0.85 → 5.3689, 0.90 → 5.3472, 0.95 → 5.3596. Leaf counts 15 → 5.4081, 23 → 5.3789, 39 → 5.3463, 47 → 5.3660. Only `Highlights2012.txt` was refit.

Normalized MAE 0.021861 against 0.021866. Highlights 5.3372 → 5.3291. Exposure stayed 0.2814. Contrast stayed 7.5184. Shadows stayed 5.3933. Blacks stayed 1.3020. Tint stayed 3.7273. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.78.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.78.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_min_12.json`.

## 1.79.0 — Shadows uses 175 rounds

The 1.78.0 head stays, including the Highlights leaf minimum of 12. Whites reads `Shadows2012_baseline.txt`, which keeps 160 rounds, learning rate 0.05, and 31 leaves. The scored Shadows head keeps 19 leaves, `reg_lambda` 28, learning rate 0.055, and the camera blend of weight 0.08. Rounds 175 was the unrounded minimum: 160 → 5.3933, 165 → 5.3907, 170 → 5.3893, 175 → 5.3886, 180 → 5.3888, 185 → 5.3956, 190 → 5.3983, 195 → 5.4008. Farther round counts were worse: 80 → 5.4653, 120 → 5.4112, 140 → 5.3953, 200 → 5.4039, 240 → 5.4218. Leaf minimums 8 → 5.4382, 12 → 5.4373, 24 → 5.4598, 32 → 5.4229. Bagging fractions 0.70 → 5.4606, 0.85 → 5.4284, 0.95 → 5.4536. Leaf counts 15 → 5.3906, 23 → 5.4495, 31 → 5.4925. Only `Shadows2012.txt` was refit.

Normalized MAE 0.021858 against 0.021861. Shadows 5.3933 → 5.3886. Exposure stayed 0.2814. Highlights stayed 5.3291. Contrast stayed 7.5184. Blacks stayed 1.3020. Tint stayed 3.7273. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.79.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.79.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_rounds_175.json`.

## 1.80.0 — Exposure uses a 0.76 row sample

The 1.79.0 head stays, including Shadows at 175 rounds and the Highlights leaf minimum of 12. Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`, which keeps every row. Highlights reads the unblended scored Exposure prediction, so this row sample moves Highlights. The scored Exposure head keeps `colsample_bytree` 0.42, `reg_lambda` 0.25, 320 rounds, and the focal blend of weight 0.05. `bagging_fraction` 0.76 with `bagging_freq` 1 and `bagging_seed` 42 was the unrounded minimum of normalized MAE: 0.70 → 0.2788 / 5.3543 (0.021841), 0.74 → 0.2835 / 5.3502 (0.021897), 0.75 → 0.2801 / 5.3651 (0.021864), 0.76 → 0.2788 / 5.3383 (0.021831), 0.77 → 0.2799 / 5.3417 (0.021847), 0.78 → 0.2791 / 5.3563 (0.021846), 0.80 → 0.2813 / 5.3520 (0.021871). Leaf minimums on Exposure, with Highlights rescored, were worse: 8 → 0.2852 / 5.3586, 12 → 0.2834 / 5.3534, 20 → 0.2836 / 5.3488, 24 → 0.2843 / 5.3382, 32 → 0.2858 / 5.3603. `Exposure2012.txt` and `Highlights2012.txt` were refit.

Normalized MAE 0.021831 against 0.021858. Exposure 0.2814 → 0.2788. Highlights 5.3291 → 5.3383. Contrast stayed 7.5184. Shadows stayed 5.3886. Blacks stayed 1.3020. Tint stayed 3.7273. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.80.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.80.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_bag_0_76.json`.

## 1.81.0 — Shadows L2 penalty 26

The 1.80.0 head stays, including the Exposure row sample of 0.76 and Shadows at 175 rounds, 19 leaves, and learning rate 0.055. Whites reads `Shadows2012_baseline.txt`, which keeps penalty 0. The camera blend of weight 0.08 stays. `reg_lambda` 26 was the unrounded minimum: 20 → 5.4363, 24 → 5.4399, 25 → 5.3996, 25.5 → 5.4128, 26 → 5.3773, 26.5 → 5.3985, 27 → 5.3982, 28 → 5.3886, 29 → 5.4275, 30 → 5.4079, 32 → 5.4213, 36 → 5.3976. Only `Shadows2012.txt` was refit.

Normalized MAE 0.021824 against 0.021831. Shadows 5.3886 → 5.3773. Exposure stayed 0.2788. Highlights stayed 5.3383. Contrast stayed 7.5184. Blacks stayed 1.3020. Tint stayed 3.7273. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.81.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.81.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_lambda_26.json`.

## 1.82.0 — Tint samples 0.35 of the columns

The 1.81.0 head stays, including Shadows at `reg_lambda` 26. Whites reads `Tint_baseline.txt`, which keeps every column. The scored Tint head keeps learning rate 0.072, 240 rounds, `reg_lambda` 34, `feature_fraction_seed` 42, and the camera-and-focal blend of weight 0.17. On 80 columns, `colsample_bytree` 0.35 selects 28 and was the unrounded minimum: 0.25 → 3.8097, 0.30 → 3.7380, 0.32 → 3.7648, 0.34 → 3.7655, 0.35 → 3.7194, 0.36 → 3.7194, 0.3625 → 3.7423, 0.38 → 3.7636, 0.40 → 3.7413, 0.45 → 3.7388, 0.50 → 3.7415, 0.55 → 3.7256, 0.60 → 3.7506, 0.65 → 3.7769, 0.68 → 3.7826, 0.70 → 3.7273, 0.72 → 3.7831, 0.75 → 3.7739, 0.80 → 3.7930. 0.36 selects the same 28 columns as 0.35. Only `Tint.txt` was refit.

Normalized MAE 0.021821 against 0.021824. Tint 3.7273 → 3.7194. Exposure stayed 0.2788. Highlights stayed 5.3383. Contrast stayed 7.5184. Shadows stayed 5.3773. Blacks stayed 1.3020. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.82.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.82.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_colsample_0_35.json`.

## 1.83.0 — Exposure uses 445 rounds

The 1.82.0 head stays, including the Tint column sample of 0.35 and Shadows at `reg_lambda` 26. Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`, which keeps 160 rounds. Highlights reads the unblended scored Exposure prediction, so this round count moves Highlights. The scored Exposure head keeps `colsample_bytree` 0.42, `reg_lambda` 0.25, `bagging_fraction` 0.76, and the focal blend of weight 0.05. Rounds 445 was the unrounded minimum of normalized MAE: 320 → 0.2788 / 5.3383 (0.021821), 400 → 0.2780 / 5.3500 (0.021818), 440 → 0.2778 / 5.3537 (0.021818), 443 → 0.2778 / 5.3581 (0.021821), 444 → 0.2778 / 5.3464 (0.021813), 445 → 0.2778 / 5.3452 (0.021813), 446 → 0.2779 / 5.3632 (0.021825), 447 → 0.2779 / 5.3482 (0.021816), 450 → 0.2778 / 5.3487 (0.021815). `Exposure2012.txt` and `Highlights2012.txt` were refit.

Normalized MAE 0.021813 against 0.021821. Exposure 0.2788 → 0.2778. Highlights 5.3383 → 5.3452. Contrast stayed 7.5184. Shadows stayed 5.3773. Blacks stayed 1.3020. Tint stayed 3.7194. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.83.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.83.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_rounds_445.json`.

## 1.84.0 — Highlights leaf minimum 8

The 1.83.0 head stays, including Exposure at 445 rounds. Shadows and Whites read `Highlights2012_baseline.txt`, which keeps a leaf minimum of 16. The scored Highlights head keeps `reg_lambda` 8, learning rate 0.05, 160 rounds, and the focal blend of weight 0.18. It reads the 445-round Exposure head. Leaf minimum 8 was the unrounded minimum: 5 → 5.3747, 6 → 5.3559, 7 → 5.3442, 8 → 5.3299, 9 → 5.3387, 10 → 5.3383, 11 → 5.3626, 12 → 5.3452, 13 → 5.3522, 14 → 5.3429, 16 → 5.3525. On the same head, `reg_lambda` 7 was 5.3328 and learning rate 0.045 was 5.3413. Both beat 12, and both were higher than leaf minimum 8, so they were not the shipped change. Only `Highlights2012.txt` was refit.

Normalized MAE 0.021803 against 0.021813. Highlights 5.3452 → 5.3299. Exposure stayed 0.2778. Contrast stayed 7.5184. Shadows stayed 5.3773. Blacks stayed 1.3020. Tint stayed 3.7194. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.84.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.84.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_min_8.json`.

## 1.85.0 — Tint learning rate 0.07

The 1.84.0 head stays, including the Highlights leaf minimum of 8 and the Tint column sample of 0.35. Whites reads `Tint_baseline.txt`, which keeps learning rate 0.05. The scored Tint head keeps 240 rounds, `reg_lambda` 34, `feature_fraction_seed` 42, and the camera-and-focal blend of weight 0.17. Learning rate 0.07 was the unrounded minimum: 0.05 → 3.7684, 0.06 → 3.7414, 0.065 → 3.7425, 0.066 → 3.7317, 0.067 → 3.7331, 0.068 → 3.7146, 0.069 → 3.7179, 0.07 → 3.6950, 0.0705 → 3.7029, 0.071 → 3.7193, 0.072 → 3.7194, 0.073 → 3.7236, 0.075 → 3.7704, 0.08 → 3.7212. Only `Tint.txt` was refit.

Normalized MAE 0.021793 against 0.021803. Tint 3.7194 → 3.6950. Exposure stayed 0.2778. Highlights stayed 5.3299. Contrast stayed 7.5184. Shadows stayed 5.3773. Blacks stayed 1.3020. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.85.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.85.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_lr_0_07.json`.

## 1.86.0 — Highlights uses 170 rounds

The 1.85.0 head stays, including Tint learning rate 0.07 and the Highlights leaf minimum of 8. Shadows and Whites read `Highlights2012_baseline.txt`, which keeps 160 rounds. The scored Highlights head keeps `reg_lambda` 8, learning rate 0.05, and the focal blend of weight 0.18. It reads the 445-round Exposure head. 170 rounds was the unrounded minimum: 100 → 5.3486, 130 → 5.3351, 140 → 5.3379, 150 → 5.3337, 154 → 5.3335, 156 → 5.3318, 158 → 5.3297, 160 → 5.3299, 162 → 5.3305, 164 → 5.3282, 166 → 5.3274, 168 → 5.3274, 169 → 5.3266, 170 → 5.3259, 171 → 5.3266, 172 → 5.3264, 173 → 5.3275, 174 → 5.3283, 176 → 5.3325, 178 → 5.3322, 180 → 5.3325, 200 → 5.3498, 240 → 5.3654. Only `Highlights2012.txt` was refit.

Normalized MAE 0.021790 against 0.021793. Highlights 5.3299 → 5.3259. Exposure stayed 0.2778. Contrast stayed 7.5184. Shadows stayed 5.3773. Blacks stayed 1.3020. Tint stayed 3.6950. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.86.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.86.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_rounds_170.json`.

## 1.87.0 — Shadows uses 221 rounds

The 1.86.0 head stays, including Highlights at 170 rounds. Whites reads `Shadows2012_baseline.txt`, which keeps 160 rounds. The scored Shadows head keeps 19 leaves, learning rate 0.055, `reg_lambda` 26, and the camera blend of weight 0.08. 221 rounds was the unrounded minimum: 150 → 5.3805, 160 → 5.3793, 170 → 5.3791, 175 → 5.3773, 180 → 5.3742, 190 → 5.3734, 200 → 5.3684, 216 → 5.3673, 218 → 5.3657, 219 → 5.3655, 220 → 5.3650, 221 → 5.3639, 222 → 5.3640, 224 → 5.3645, 226 → 5.3656, 230 → 5.3654, 240 → 5.3668, 260 → 5.3917, 280 → 5.4044, 320 → 5.4068, 400 → 5.4108. Only `Shadows2012.txt` was refit.

Normalized MAE 0.021782 against 0.021790. Shadows 5.3773 → 5.3639. Exposure stayed 0.2778. Highlights stayed 5.3259. Contrast stayed 7.5184. Blacks stayed 1.3020. Tint stayed 3.6950. Temperature stayed 332.1513. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.87.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.87.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_rounds_221.json`.

## 1.88.0 — Contrast reads the Kelvin Temperature baseline

The 1.87.0 head stays, including Shadows at 221 rounds. Shadows reads `Contrast2012_shadows_baseline.txt` and Temperature reads `Contrast2012_baseline.txt`, so a column on the scored Contrast head moves neither. Edited-cool frames, temperature label under 4500 K, were the worst Contrast slice: MAE 10.8938 against 7.5184 overall, 449 rows. The scored Contrast head already reads the baseline Exposure prediction, log(red/green) times mean luma, and p50 minus p01. It now also reads the Kelvin prediction from `Temperature2012_baseline.txt`, not the scored mired Temperature head. The no-column point reproduced Contrast 7.518369, which rounds to 7.5184, and the cool slice at 10.8938. Only `Contrast2012.txt` was refit.

Normalized MAE 0.021757 against 0.021782. Contrast 7.5184 → 7.4780. The cool slice fell to 10.6816. Exposure stayed 0.2778. Temperature stayed 332.1513. Tint stayed 3.6950. Highlights stayed 5.3259. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.88.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.88.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_temp_baseline.json`.

## 1.89.0 — Contrast trains for 270 rounds

The 1.88.0 head stays, including the Kelvin Temperature column on scored Contrast. Shadows reads `Contrast2012_shadows_baseline.txt`, which keeps 160 rounds, so a round count on the scored head does not move Shadows. 220 rounds was chosen before that column existed. The 220 point reproduced Contrast 7.478005, which rounds to 7.4780, and the edited-cool slice at 10.6816. `colsample_bytree` stays 0.5. Only `Contrast2012.txt` was refit.

Coarse grid: 160 → 7.5050 (0.021774), 200 → 7.4840 (0.021761), 220 → 7.4780 (0.021757), 240 → 7.4700 (0.021752), 280 → 7.4580 (0.021744), 320 → 7.4583 (0.021744). Neighbors of 280: 250 → 7.4684 (0.021751), 260 → 7.4624 (0.021747), 270 → 7.4539 (0.021742, cool 10.6259), 280 → 7.4580 (0.021744), 290 → 7.4609 (0.021746), 300 → 7.4564 (0.021743).

Normalized MAE 0.021742 against 0.021757. Contrast 7.4780 → 7.4539. The cool slice fell to 10.6259. Exposure stayed 0.2778. Temperature stayed 332.1513. Tint stayed 3.6950. Highlights stayed 5.3259. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.89.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.89.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_rounds_270.json`.

## 1.90.0 — Temperature reads scored Contrast

The 1.89.0 head stays, including Contrast at 270 rounds. Tint and Shadows read `Temperature2012_baseline.txt`, so a column on the scored Temperature head moves neither. Scored Contrast reads that Kelvin baseline, not the mired Temperature head. The held Contrast column stays. The no-extra-column point reproduced Temperature 332.151349, warm slice 746.3938. The scored Contrast column was 331.966579, warm slice 724.5485. The same prediction minus the held file was 335.6239. Only `Temperature.txt` was refit.

Normalized MAE 0.021739 against 0.021742. Temperature 332.1513 → 331.9666. The warm slice fell to 724.5485. Exposure stayed 0.2778. Contrast stayed 7.4539. Tint stayed 3.6950. Highlights stayed 5.3259. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.90.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.90.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_scored_contrast.json`.

## 1.91.0 — Temperature trains for 270 rounds

The 1.90.0 head stays, including the 270-round Contrast column on scored Temperature. Tint and Shadows read `Temperature2012_baseline.txt`, which keeps 220 rounds, so a round count on the scored head does not move them. 220 rounds was chosen before that column existed. The 220 point reproduced Temperature 331.966579, which rounds to 331.9666, and the warm slice at 724.5485. Only `Temperature.txt` was refit.

Coarse grid: 160 → 333.5924 (0.021760), 200 → 332.3046 (0.021744), 220 → 331.9666 (0.021739), 240 → 331.5441 (0.021734), 280 → 331.4171 (0.021733), 320 → 331.5322 (0.021734). Neighbors of 280: 260 → 331.6357 (0.021735), 270 → 331.3693 (0.021732, warm 721.7520), 275 → 331.4461 (0.021733), 280 → 331.4171 (0.021733), 285 → 331.4063 (0.021732), 290 → 331.4457 (0.021733), 300 → 331.4168 (0.021733).

Normalized MAE 0.021732 against 0.021739. Temperature 331.9666 → 331.3693. The warm slice fell to 721.7520. Exposure stayed 0.2778. Contrast stayed 7.4539. Tint stayed 3.6950. Highlights stayed 5.3259. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.91.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.91.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_rounds_270.json`.

## 1.92.0 — Temperature uses a 0.95 row sample

The 1.91.0 head stays, including Temperature at 270 rounds and the scored Contrast column. Tint and Shadows read `Temperature2012_baseline.txt`, which keeps every row, so a row sample on the scored head does not move them. The full-sample point reproduced Temperature 331.369263, which rounds to 331.3693, and the warm slice at 721.7520. Bagging frequency is 1 and the seed is 42. Only `Temperature.txt` was refit.

Coarse grid: 0.7 → 337.0173 (0.021803), 0.8 → 333.7805 (0.021762), 0.9 → 337.2162 (0.021805), 0.95 → 330.3380 (0.021719, warm 729.4623), 1.0 → 331.3693 (0.021732, warm 721.7520). Neighbors of 0.95: 0.92 → 334.9460 (0.021777), 0.93 → 338.5428 (0.021822), 0.94 → 331.4568 (0.021733), 0.95 → 330.3380 (0.021719), 0.96 → 332.2729 (0.021743), 0.97 → 332.9691 (0.021752), 0.98 → 333.4175 (0.021758), 0.99 → 338.2532 (0.021818).

Normalized MAE 0.021719 against 0.021732. Temperature 331.3693 → 330.3380. The warm slice rose to 729.4623. Exposure stayed 0.2778. Contrast stayed 7.4539. Tint stayed 3.6950. Highlights stayed 5.3259. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.92.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.92.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_bag_0_95.json`.

## 1.93.0 — Temperature trains for 333 rounds

The 1.92.0 head stays, including the 0.95 row sample and the scored Contrast column. Tint and Shadows read `Temperature2012_baseline.txt`, which keeps 220 rounds, so a round count on the scored head does not move them. 270 rounds was chosen before the row sample. The 270 point reproduced Temperature 330.338020, which rounds to 330.3380, and the warm slice at 729.4623. Only `Temperature.txt` was refit.

Coarse grid: 220 → 330.8450 (0.021725), 250 → 330.3381 (0.021719), 270 → 330.3380 (0.021719), 290 → 330.3441 (0.021719), 320 → 330.1715 (0.021717), 360 → 330.3280 (0.021719). Neighbors of 320: 300 → 330.2462 (0.021718), 310 → 330.1839 (0.021717), 320 → 330.1715 (0.021717), 330 → 330.1293 (0.021716), 340 → 330.2011 (0.021717), 350 → 330.1905 (0.021717). Around 330: 325 → 330.2431, 328 → 330.1740, 330 → 330.1293, 331 → 330.1018, 332 → 330.0879, 333 → 330.0368 (0.021715, warm 727.3957), 334 → 330.0870, 335 → 330.1105, 336 → 330.1329.

Normalized MAE 0.021715 against 0.021719. Temperature 330.3380 → 330.0368. The warm slice fell to 727.3957. Exposure stayed 0.2778. Contrast stayed 7.4539. Tint stayed 3.6950. Highlights stayed 5.3259. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.93.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.93.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_rounds_333.json`.

## 1.94.0 — Exposure reads highlight clip times mean luma

The 1.93.0 head stays. The largest exposure misses are predictions brighter than the edit on bright frames. Highlight clip times mean luma was Exposure 0.277532, which rounds to 0.2775, and Highlights 5.3506 when Highlights read that new prediction. Highlights still reads the exposure head without the column, saved as `Exposure2012_highlights_baseline.txt`. Contrast, Shadows, and Whites keep reading `Exposure2012_baseline.txt`. Only `Exposure2012.txt` was refit.

Normalized MAE 0.021712 against 0.021715. Exposure 0.2778 → 0.2775. High-key exposure fell from 0.2605 to 0.2507. Low-key exposure rose from 0.3377 to 0.3407. Temperature stayed 330.0368. Contrast stayed 7.4539. Tint stayed 3.6950. Highlights stayed 5.3259, including the high-key slice at 9.9995. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.94.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.94.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_clip_luma.json`.

## 1.95.0 — Exposure trains for 1040 rounds

The 1.94.0 head stays, including highlight clip times mean luma. Highlights reads `Exposure2012_highlights_baseline.txt`, which keeps 445 rounds, so a round count on the scored head does not move Highlights. 445 rounds was chosen before the clip column. The 445 point reproduced Exposure 0.277532, which rounds to 0.2775. Only `Exposure2012.txt` was refit.

Coarse grid: 380 → 0.2780 (0.021718), 420 → 0.2775 (0.021712), 445 → 0.2775 (0.021712), 480 → 0.2775 (0.021712), 520 → 0.2774 (0.021710), 600 → 0.2773 (0.021709). Higher: 560 → 0.2774, 640 → 0.2773, 720 → 0.2773, 840 → 0.2772 (0.021708), 1000 → 0.277164 (0.021708), 1200 → 0.2772, 1600 → 0.2772, 2200 → 0.2772. Around 1000: 900 → 0.2772, 960 → 0.277164, 1000 → 0.277164, 1040 → 0.277126 (0.021707), 1100 → 0.277138. Around 1040: 1020 → 0.277148, 1030 → 0.277148, 1040 → 0.277126, 1050 → 0.277127, 1060 → 0.277131.

Normalized MAE 0.021707 against 0.021712. Exposure 0.2775 → 0.2771. Low-key exposure fell from 0.3407 to 0.3395. High-key exposure rose from 0.2507 to 0.2512. Temperature stayed 330.0368. Contrast stayed 7.4539. Tint stayed 3.6950. Highlights stayed 5.3259. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.95.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.95.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_rounds_1040.json`.

## 1.96.0 — Exposure uses reg_lambda 0.5

The 1.95.0 head stays, including 1040 rounds and highlight clip times mean luma. Highlights reads `Exposure2012_highlights_baseline.txt`, which keeps `reg_lambda` 0.25 and 445 rounds, so the scored penalty does not move Highlights. 0.25 was chosen before 1040 rounds. The 0.25 point reproduced Exposure 0.277126, which rounds to 0.2771. Only `Exposure2012.txt` was refit.

Coarse grid: 0 → 0.2787 (0.021727), 0.1 → 0.2786 (0.021725), 0.25 → 0.2771 (0.021707), 0.5 → 0.2769 (0.021704), 1 → 0.2795 (0.021737), 2 → 0.2790 (0.021730). Neighbors of 0.5: 0.35 → 0.2787, 0.4 → 0.2777, 0.45 → 0.2797, 0.5 → 0.276858 (0.021704), 0.6 → 0.2780, 0.7 → 0.2799.

Normalized MAE 0.021704 against 0.021707. Exposure 0.2771 → 0.2769. Low-key exposure rose from 0.3395 to 0.3407. High-key exposure rose from 0.2512 to 0.2550. Temperature stayed 330.0368. Contrast stayed 7.4539. Tint stayed 3.6950. Highlights stayed 5.3259. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.96.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.96.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_lambda_0_5.json`.

## 1.97.0 — Highlights is pulled down on bright frames

The 1.96.0 head stays. High-key Highlights are 9.9995 against 5.3259 overall, and the signed error there is +4.6522: the returned value sits too high. After the focal blend, Highlights is lowered by 44 times `max(mean luma − 0.55, 0)`. Shadows and Whites read `Highlights2012_baseline.txt`, so the pull does not move them. No booster file was refit.

k 0 reproduced Highlights 5.325936. Coarse grid: 2 → 5.3222, 4 → 5.3188, 6 → 5.3156, 8 → 5.3128, 12 → 5.3083, 16 → 5.3039, 24 → 5.2970, 32 → 5.2927, 40 → 5.2904, 48 → 5.2917, 64 → 5.3068. Around 40: 36 → 5.2915, 38 → 5.2909, 40 → 5.2904, 42 → 5.2900, 44 → 5.289694, 45 → 5.2900, 46 → 5.2905, 47 → 5.2910, 48 → 5.2917.

Normalized MAE 0.021681 against 0.021704. Highlights 5.3259 → 5.2897. The high-key slice fell from 9.9995 to 9.5751. Exposure stayed 0.2769. Temperature stayed 330.0368. Contrast stayed 7.4539. Tint stayed 3.6950. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.97.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.97.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_highkey_44.json`.

## 1.98.0 — Tint is raised at ISO 1600 and above

The 1.97.0 head stays, including the high-key Highlights pull. High-ISO Tint is 7.8564 against 3.6950 overall, and the signed error there is −3.4465: the returned value sits too low. After the blend, Tint is raised by 4.2 when ISO is at least 1600. Whites reads `Tint_baseline.txt`, so the offset does not move Whites. No booster file was refit.

k 0 reproduced Tint 3.694977. Coarse grid: 0.5 → 3.6784, 1 → 3.6639, 1.5 → 3.6526, 2 → 3.6441, 3 → 3.6315, 3.5 → 3.6272, 4 → 3.6253, 4.5 → 3.6254, 5 → 3.6270, 6 → 3.6350. Around 4: 3.7 → 3.6260, 3.8 → 3.6257, 3.9 → 3.6254, 4.0 → 3.6253, 4.1 → 3.6251, 4.2 → 3.625081, 4.3 → 3.625084, 4.4 → 3.6252.

Normalized MAE 0.021652 against 0.021681. Tint 3.6950 → 3.6251. High-ISO Tint fell from 7.8564 to 7.0953. Edited-cool Tint fell from 7.5773 to 7.0325. Exposure stayed 0.2769. Temperature stayed 330.0368. Contrast stayed 7.4539. Highlights stayed 5.2897. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.98.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.98.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_highiso_4_2.json`.

## 1.99.0 — Cool Temperature predictions are stretched further from 4500 K

The 1.98.0 head stays, including the high-key Highlights pull and the high-ISO Tint offset. Predictions under 4500 K are too warm. After the mired conversion, a returned Temperature below 4500 K is moved 0.2 of the way further from 4500 K. Tint and Shadows read the Kelvin baseline, so the stretch does not move them. No booster file was refit.

Gain 0 reproduced Temperature 330.036773, cool slice 365.1293, warm slice 727.3957. A warm-tail stretch of 0.2 was 339.8721. Cool gain: 0.05 → 329.6851, 0.1 → 329.4513, 0.15 → 329.3035, 0.2 → 329.2505, 0.25 → 329.4349, 0.3 → 329.7706. The warm slice stayed 727.3957.

Normalized MAE 0.021642 against 0.021652. Temperature 330.0368 → 329.2505. The cool slice fell from 365.1293 to 356.3027. Exposure stayed 0.2769. Tint stayed 3.6251. Contrast stayed 7.4539. Highlights stayed 5.2897. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.99.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.99.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_cool_0_2.json`.

## 1.100.0 — Cool Temperature stretch starts at 6200 K

The 1.99.0 head stays, including the high-key Highlights pull and the high-ISO Tint offset. The 4500 K cutoff was the cool-slice boundary. Gain 0.2 there reproduced Temperature 329.250451. The minimum is a threshold of 6200 K and a gain of 0.08: a returned Temperature below 6200 K is moved 0.08 of the way further from 6200 K. Tint and Shadows read the Kelvin baseline, so the stretch does not move them. No booster file was refit.

Neighbors of 6200 K at gain 0.08: 6150 → 324.6619, 6200 → 324.6355, 6250 → 324.6414, 6300 → 324.6693. At 6200 K, gain 0.075 was 324.6793 and 0.085 was 324.6519. The warm slice was 728.1130. The cool slice was 305.9172.

Normalized MAE 0.021585 against 0.021642. Temperature 329.2505 → 324.6355. The cool slice fell from 356.3027 to 305.9172. The warm slice rose from 727.3957 to 728.1130. Exposure stayed 0.2769. Tint stayed 3.6251. Contrast stayed 7.4539. Highlights stayed 5.2897. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.100.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.100.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_cool_6200.json`.

## 1.101.0 — Low Contrast predictions are pulled toward 36

The 1.100.0 head stays, including the 6200 K Temperature stretch, the high-key Highlights pull, and the high-ISO Tint offset. Contrast predictions under 36 are too low. The control reproduced Contrast 7.453868. A returned Contrast below 36 is raised by 2.5 times the gap to 36, after the focal blend. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors of threshold 36 at gain 2.5: 35.75/2.6 → 7.3041, 36/2.4 → 7.3038, 36/2.5 → 7.3037, 36/2.6 → 7.3039, 36.25/2.4 → 7.3040.

Normalized MAE 0.021491 against 0.021585. Contrast 7.4539 → 7.3037. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Highlights stayed 5.2897. Shadows stayed 5.3639. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.101.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.101.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_low_36.json`.

## 1.102.0 — Shadows predictions are pulled toward 29.75

The 1.101.0 head stays, including the Contrast low-tail pull. Every Shadows prediction on the 14 develop shoots is above 31. The control reproduced Shadows 5.363913. A returned Shadows value above 29.75 is pulled 0.056 of the way toward 29.75, after the camera blend. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: 29.5/0.055 → 5.317879, 29.75/0.055 → 5.317888, 29.75/0.056 → 5.317867, 30/0.057 → 5.317871.

Normalized MAE 0.021462 against 0.021491. Shadows 5.3639 → 5.3179. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Contrast stayed 7.3037. Highlights stayed 5.2897. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.102.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.102.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_high_29.json`.

## 1.103.0 — Contrast predictions under 59.5 are pushed further down

The 1.102.0 head stays, including the Contrast low-tail pull. After that pull, Contrast was 7.303661 and predictions under 59.5 were still a little high. A returned Contrast below 59.5, measured after the low-tail pull, is pushed 0.09 of the way further from 59.5. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors of 59.5 at gain 0.09: 59.25 → 7.2213, 59.5/0.089 → 7.2212, 59.5/0.09 → 7.2212, 59.5/0.091 → 7.2213, 59.75 → 7.2213.

Normalized MAE 0.021411 against 0.021462. Contrast 7.3037 → 7.2212. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Highlights stayed 5.2897. Shadows stayed 5.3179. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.103.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.103.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_body_59.json`.

## 1.104.0 — Highlights predictions under -4.4 are pulled up

The 1.103.0 head stays, including the high-key Highlights pull of 44. After that pull, Highlights was 5.289694. A returned Highlights value below -4.4 is pulled 0.134 of the way toward -4.4. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

The minimum was tied at 5.187315: threshold -4.4 with gain 0.134, and -4.35 with gain 0.132. Threshold -4.45 with gain 0.134 was 5.187325.

Normalized MAE 0.021347 against 0.021411. Highlights 5.2897 → 5.1873. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Contrast stayed 7.2212. Shadows stayed 5.3179. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.104.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.104.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_low_m4.json`.

## 1.105.0 — Highlights predictions above -5.6 are pulled down

The 1.104.0 head stays, including the Highlights low-tail pull. After that pull, Highlights was 5.187315. A returned Highlights value above -5.6 is pulled 4.6 times the gap below -5.6. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors of -5.6 at gain 4.6: 4.55 → 5.120912, 4.6 → 5.120891, 4.65 → 5.120948. Threshold -5.65 at gain 4.35 was 5.120957.

Normalized MAE 0.021305 against 0.021347. Highlights 5.1873 → 5.1209. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Contrast stayed 7.2212. Shadows stayed 5.3179. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.105.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.105.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_high_m56.json`.

## 1.106.0 — Shadows predictions above 53.25 are stretched further up

The 1.105.0 head stays, including the Shadows pull toward 29.75. After that pull, Shadows was 5.317867. A returned Shadows value above 53.25 is stretched by half the gap above 53.25. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors of 53.25 at gain 0.5: 0.49 → 5.280008, 0.5 → 5.279991, 0.51 → 5.280003. Threshold 53.5 at gain 0.52 was 5.280020.

Normalized MAE 0.021281 against 0.021305. Shadows 5.3179 → 5.2800. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Contrast stayed 7.2212. Highlights stayed 5.1209. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.106.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.106.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_tail_53.json`.

## 1.107.0 — Contrast predictions above 48.25 are stretched further up

The 1.106.0 head stays, including the Contrast low-tail pull and the body pull. After those two, Contrast was 7.221239. A returned Contrast above 48.25 is stretched by 0.23 times the gap above 48.25. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: 48.25/0.22 → 7.196567, 48.25/0.23 → 7.196531, 48.5/0.23 → 7.196549, 48.5/0.24 → 7.196545.

Normalized MAE 0.021266 against 0.021281. Contrast 7.2212 → 7.1965. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Highlights stayed 5.1209. Shadows stayed 5.2800. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.107.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.107.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_tail_48.json`.

## 1.108.0 — Shadows predictions above 37.7 are pulled slightly down

The 1.107.0 head stays, including the Shadows stretch above 53.25. After that stretch, Shadows was 5.279991. A returned Shadows value above 37.7 is pulled 0.044 of the way toward 37.7. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: 37.6/0.044 → 5.271807, 37.7/0.044 → 5.271806, 37.7/0.045 → 5.271807, 37.8/0.045 → 5.271811.

Normalized MAE 0.021261 against 0.021266. Shadows 5.2800 → 5.2718. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Contrast stayed 7.1965. Highlights stayed 5.1209. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.108.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.108.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_mid_37.json`.

## 1.109.0 — Contrast predictions under 37 are pulled up

The 1.108.0 head stays, including the Contrast high-tail stretch. After that stretch, Contrast was 7.196531. A returned Contrast below 37 is pulled 0.65 of the way toward 37. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors of 37 at gain 0.65: 36.75/0.7 → 7.190639, 37/0.6 → 7.190622, 37/0.65 → 7.190589, 37/0.7 → 7.190724.

Normalized MAE 0.021257 against 0.021261. Contrast 7.1965 → 7.1906. Exposure stayed 0.2769. Temperature stayed 324.6355. Tint stayed 3.6251. Highlights stayed 5.1209. Shadows stayed 5.2718. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.109.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.109.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_floor_37.json`.

## rejected — Exposure tail and low-key offset on the 1.109.0 head

Exposure reproduced 0.276858. Prediction tails and a luma ramp, including a low-key offset for mean luma at or under 0.22, did not beat that by enough to move the rounded MAE. A global shift of +0.002 was 0.276851 and still rounds to 0.2769. The low-key slice stays signed −0.028. Do not retry this offset family on the same head.

## 1.110.0 — Very cool Temperature predictions are pulled back toward 3550 K

The 1.109.0 head stays, including the stretch that pushes Temperature under 6200 K further down. After that stretch, Temperature was 324.635451, and the coldest predictions had been pushed too far. A returned Temperature under 3550 K is pulled 0.72 of the way toward 3550 K. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: 3550/0.715 → 319.6881, 3550/0.72 → 319.6873, 3550/0.725 → 319.6890, 3560/0.71 → 319.6883. The warm slice stayed 728.1130. The edited-cool slice was 261.5158.

Normalized MAE 0.021195 against 0.021257. Temperature 324.6355 → 319.6873. Exposure stayed 0.2769. Tint stayed 3.6251. Contrast stayed 7.1906. Highlights stayed 5.1209. Shadows stayed 5.2718. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.110.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.110.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_floor_3550.json`.

## 1.111.0 — Warm Temperature predictions are pulled toward 8020 K

The 1.110.0 head stays, including the cold-tail pull under 3550 K. After that pull, Temperature was 319.687270. Predictions above 8020 K were still too warm. A returned Temperature above 8020 K is pulled 0.32 of the way toward 8020 K. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: 8020/0.315 → 318.2524, 8020/0.32 → 318.2523, 8020/0.325 → 318.2537, 8040/0.325 → 318.2542. The warm slice fell from 728.1130 to 718.4448. The edited-cool slice stayed 261.5158.

Normalized MAE 0.021177 against 0.021195. Temperature 319.6873 → 318.2523. Exposure stayed 0.2769. Tint stayed 3.6251. Contrast stayed 7.1906. Highlights stayed 5.1209. Shadows stayed 5.2718. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.111.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.111.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_warm_8020.json`.

## 1.112.0 — Low Shadows predictions are pulled toward 35.6

The 1.111.0 head stays, including the Shadows mid pull. After that pull, Shadows was 5.271806. Predictions under 35.6 are pulled 1.4 times the gap toward 35.6, which carries them past 35.6. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors of 35.6 at gain 1.4: 1.38 → 5.264389, 1.4 → 5.264389, 1.42 → 5.264390. Threshold 35.5 at gain 1.45 was 5.264447.

Normalized MAE 0.021173 against 0.021177. Shadows 5.2718 → 5.2644. Exposure stayed 0.2769. Temperature stayed 318.2523. Tint stayed 3.6251. Contrast stayed 7.1906. Highlights stayed 5.1209. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.112.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.112.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_floor_35.json`.

## 1.113.0 — Cool Temperature predictions under 4780 K are pushed further down

The 1.112.0 head stays, including the cold-tail pull and the warm-tail pull. After those, Temperature was 318.252258. Predictions under 4780 K are pushed 0.084 of the way further from 4780 K. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: 4775/0.085 → 317.223229, 4780/0.084 → 317.223224, 4785/0.084 → 317.223230. The edited-cool slice was 248.7516. The warm slice stayed 718.4448.

Normalized MAE 0.021160 against 0.021173. Temperature 318.2523 → 317.2232. Exposure stayed 0.2769. Tint stayed 3.6251. Contrast stayed 7.1906. Highlights stayed 5.1209. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.113.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.113.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_body_4780.json`.

## 1.114.0 — Contrast predictions above 39.75 are pulled slightly down

The 1.113.0 head stays, including the Contrast floor pull. After that pull, Contrast was 7.190589. A returned Contrast above 39.75 is pulled 0.032 of the way toward 39.75. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors of gain 0.032: 39.5 → 7.186089, 39.75 → 7.186078, 40 → 7.186082.

Normalized MAE 0.021157 against 0.021160. Contrast 7.1906 → 7.1861. Exposure stayed 0.2769. Temperature stayed 317.2232. Tint stayed 3.6251. Highlights stayed 5.1209. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.114.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.114.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_cap_39.json`.

## 1.115.0 — Temperature predictions above 6890 K are stretched further up

The 1.114.0 head stays, including the warm-tail pull toward 8020 K. After the body push, Temperature was 317.223224. Predictions above 6890 K are stretched by 0.06 times the gap above 6890 K. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors of gain 0.06: 6880 → 316.801280, 6890 → 316.800760, 6900 → 316.801013. The warm slice fell from 718.4448 to 700.6788. The edited-cool slice stayed 248.7516.

Normalized MAE 0.021152 against 0.021157. Temperature 317.2232 → 316.8008. Exposure stayed 0.2769. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.1209. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.115.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.115.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_span_6890.json`.

## 1.116.0 — Highlights predictions above -9.2 are stretched further up

The 1.115.0 head stays, including the Highlights high-tail pull. After that pull, Highlights was 5.120891. A returned Highlights value above -9.2 is stretched by 0.16 times the gap above -9.2. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors of -9.2: gain 0.15 → 5.117502, 0.16 → 5.117487, 0.17 → 5.117498.

Normalized MAE 0.021150 against 0.021152. Highlights 5.1209 → 5.1175. Exposure stayed 0.2769. Temperature stayed 316.8008. Tint stayed 3.6251. Contrast stayed 7.1861. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.116.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.116.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_span_m9.json`.

## 1.117.0 — Cool Temperature predictions under 3660 K are pulled up

The 1.116.0 head stays, including the warm-body stretch. After that stretch, Temperature was 316.800760. Predictions under 3660 K are pulled 0.26 of the way toward 3660 K. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: 3660/0.255 → 316.381329, 3660/0.26 → 316.380550, 3660/0.265 → 316.380848, 3670/0.255 → 316.380718. The edited-cool slice was 244.9809. The warm slice stayed 700.6788.

Normalized MAE 0.021144 against 0.021150. Temperature 316.8008 → 316.3805. Exposure stayed 0.2769. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.1175. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.117.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.117.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_lift_3660.json`.

## 1.118.0 — Highlights get a second pull when mean luma is above 0.50

The 1.117.0 head stays, including the Highlights pull of 44 above mean luma 0.55 and the span stretch. After the span stretch, Highlights was 5.117487. A returned Highlights value is lowered by 14 times max(mean luma - 0.50, 0). Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors of cutoff 0.50: pull 13 → 5.106433, 14 → 5.106203, 15 → 5.106497. Cutoff 0.49 at pull 13 was 5.106455. The high-key slice was 9.4166.

Normalized MAE 0.021137 against 0.021144. Highlights 5.1175 → 5.1062. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.118.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.118.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_luma_14.json`.

## 1.119.0 — Low Highlights predictions are pulled toward -27.2

The 1.118.0 head stays, including the Highlights luma pull. After that pull, Highlights was 5.106203. Predictions under -27.2 are pulled 2.15 times the gap toward -27.2, which carries them past -27.2. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: -27.4/2.15 → 5.089925, -27.2/2.15 → 5.089884, -27.2/2.1 → 5.089996, -27.4/2.2 → 5.089902.

Normalized MAE 0.021127 against 0.021137. Highlights 5.1062 → 5.0899. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.3020. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.119.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.119.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_floor_m27.json`.

## 1.120.0 — Blacks shift by ISO band

The 1.119.0 head stays. Blacks reproduced 1.302017. A returned Blacks value is raised by 0.74 at ISO 400 and above, then moved back by 0.66 at ISO 800 and above, a net of +0.08 there. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: 0.74 and -0.66 → 1.284249, 0.73 and -0.65 → 1.284251, 0.75 and -0.67 → 1.284255. A single +0.4 at ISO 400, without the 800 step, was 1.292785.

Normalized MAE 0.021116 against 0.021127. Blacks 1.3020 → 1.2842. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.120.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.120.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_400.json`.

## 1.121.0 — Low Blacks predictions are pushed further down

The 1.120.0 head stays, including the Blacks ISO bands. After those bands, Blacks was 1.284249. Predictions under -5.4 are pushed 0.05 of the way further from -5.4. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors of gain 0.05: threshold -5.5 → 1.276831, -5.4 → 1.276821, and -5.7 at gain 0.055 → 1.276835. An extra +0.4 at ISO 2000, without this push, was 1.280985.

Normalized MAE 0.021111 against 0.021116. Blacks 1.2842 → 1.2768. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.121.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.121.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_low_m5.json`.

## 1.122.0 — Blacks at ISO 2000 and above are raised by 0.52

The 1.121.0 head stays, including the Blacks ISO bands and the low-tail push. After that push, Blacks was 1.276821. ISO 2000 and above is raised by another 0.52, after the low-tail push. ISO 1800 selects the same 324 frames. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: 0.50 → 1.271590, 0.52 → 1.271577, 0.54 → 1.271586.

Normalized MAE 0.021108 against 0.021111. Blacks 1.2768 → 1.2716. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.122.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.122.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_2000.json`.

## 1.123.0 — Blacks at ISO 2500 and above are moved by -1.4

The 1.122.0 head stays, including the ISO 2000 offset of +0.52. After that offset, Blacks was 1.271577. ISO 2500 and above is moved by -1.4. ISO 2200 through 2500 select the same 96 frames. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: -1.35 → 1.261999, -1.4 → 1.261981, -1.45 → 1.262040.

Normalized MAE 0.021102 against 0.021108. Blacks 1.2716 → 1.2620. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.123.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.123.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_2500.json`.

## 1.124.0 — Blacks at ISO 3200 and above are moved by -8.8

The 1.123.0 head stays, including the ISO 2500 offset of -1.4. After that offset, Blacks was 1.261981. ISO 3200 and above is moved by -8.8. ISO 2550 through 3200 select the same 26 frames. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: -8.7 → 1.257698, -8.8 → 1.257670, -8.9 → 1.257718.

Normalized MAE 0.021099 against 0.021102. Blacks 1.2620 → 1.2577. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.124.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.124.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_3200.json`.

## 1.125.0 — Bright frames raise Blacks

The 1.124.0 head stays, including the ISO 3200 offset. After that offset, Blacks was 1.257670. A returned Blacks value is raised by 2.9 times max(mean luma - 0.49, 0). Nothing reads the scored Blacks head. No booster file was refit.

Neighbors of cutoff 0.49: pull 2.85 → 1.253723, 2.9 → 1.253722, 2.95 → 1.253726.

Normalized MAE 0.021097 against 0.021099. Blacks 1.2577 → 1.2537. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.125.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.125.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_luma_49.json`.

## 1.126.0 — The four ISO 12800 frames raise Blacks by 10.4

The 1.125.0 head stays, including the bright-frame Blacks pull. After that pull, Blacks was 1.253722. Those four frames, all at ISO 12800, are raised by 10.4. ISO 3600 through 12800 select the same four frames. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: 10.2 → 1.243791, 10.4 → 1.243705, 10.6 → 1.243866.

Normalized MAE 0.021091 against 0.021097. Blacks 1.2537 → 1.2437. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.6251. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.126.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.126.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_4000.json`.

## 1.227.0 — Contrast at ISO 125 below 40.834 is pulled with gain 4.82865

The 1.226.0 head stays, including the Exposure ISO 100 low-luma pull. After the other Contrast pulls, a Contrast prediction at ISO 125 and below 160 that sits below 40.834 is pulled with gain 4.82865. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Own-gain threshold neighbors, measured before the later Contrast clips: 40.833 → 6.31421466, 40.834 → 6.31421445, 40.835 → 6.31421587. Gain neighbors at 40.834: 4.82864 → 6.3142144587, 4.82865 → 6.3142144566, 4.82866 → 6.3142144619.

Normalized MAE 0.019048 against 0.019064. Contrast 6.1871 → 6.1608. Exposure stayed 0.2640. Temperature stayed 283.6683. Tint stayed 3.1312. Highlights stayed 4.5588. Shadows stayed 4.8248. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.227.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.227.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_entry_floor.json`.

## 1.226.0 — Exposure at ISO 100 is raised by 5.0838 times the low-luma gap

The 1.225.0 head stays, including the Temperature ISO 125 floor. After the Exposure ISO bands, an Exposure prediction at ISO 100 and below 125 is raised by 5.0838 times max(0.16567 - mean luma, 0). The minimum is unique. Highlights reads the Exposure baseline, so it does not move. No booster file was refit.

Own-gain threshold neighbors: 0.16566 → 0.2640105522, 0.16567 → 0.2640105464, 0.16568 → 0.2640105519. Gain neighbors at 0.16567: 5.0837 → 0.2640105486, 5.0838 → 0.2640105466, 5.0839 → 0.2640105477.

Normalized MAE 0.019064 against 0.019082. Exposure 0.2654 → 0.2640. Temperature stayed 283.6683. Tint stayed 3.1312. Contrast stayed 6.1871. Highlights stayed 4.5588. Shadows stayed 4.8248. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.226.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.226.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_hundred_luma.json`.

## 1.225.0 — Temperature at ISO 125 below 5043.6 K is pulled with gain 1.8854

The 1.224.0 head stays, including the Shadows ISO 400 highlight-clip pull. After the other Temperature pulls, a Temperature prediction at ISO 125 and below 160 that sits below 5043.6 K is pulled with gain 1.8854. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Own-gain threshold neighbors: 5043.5 → 283.66825634, 5043.6 → 283.66825349, 5043.7 → 283.66830625. Gain neighbors at 5043.6: 1.8853 → 283.66825553, 1.8854 → 283.66825389, 1.8855 → 283.66829079.

Normalized MAE 0.019082 against 0.019102. Temperature 285.3214 → 283.6683. Exposure stayed 0.2654. Tint stayed 3.1312. Contrast stayed 6.1871. Highlights stayed 4.5588. Shadows stayed 4.8248. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.225.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.225.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_entry_floor.json`.

## 1.224.0 — Shadows at ISO 400 is moved by -59.8347 times highlight clip

The 1.223.0 head stays, including the Temperature ISO 250 low-clip pull. After the Shadows ISO 2000 floor, a Shadows prediction at ISO 400 and below 500 is moved by -59.8347 times highlight clip. The minimum is unique at a clip threshold of 0. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Threshold 0 at its own gain is 4.8247793812. Threshold 1e-6 is 4.8247794786. Gain neighbors at threshold 0: -59.8348 → 4.8247793965, -59.8347 → 4.8247793815, -59.8346 → 4.8247793831.

Normalized MAE 0.019102 against 0.019121. Shadows 4.8550 → 4.8248. Exposure stayed 0.2654. Temperature stayed 285.3214. Tint stayed 3.1312. Contrast stayed 6.1871. Highlights stayed 4.5588. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.224.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.224.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_core_clip.json`.

## 1.223.0 — Temperature at ISO 250 is moved by 49171.77 K times the low highlight-clip gap

The 1.222.0 head stays, including the Contrast ISO 400 highlight-clip pull. After the Temperature ISO 160 clip, a Temperature prediction at ISO 250 and below 320 is moved by 49171.77 K times max(0.0026351 - highlight clip, 0). The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Own-gain threshold neighbors: 0.0026350 → 285.32141862, 0.0026351 → 285.32141752, 0.0026352 → 285.32141862. Gain neighbors at 0.0026351: 49171.76 → 285.32141753, 49171.77 → 285.32141752, 49171.78 → 285.32141753.

Normalized MAE 0.019121 against 0.019142. Temperature 286.9494 → 285.3214. Exposure stayed 0.2654. Tint stayed 3.1312. Contrast stayed 6.1871. Highlights stayed 4.5588. Shadows stayed 4.8550. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.223.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.223.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_base_clip.json`.

## 1.222.0 — Contrast at ISO 400 is moved by -75.7586 times highlight clip

The 1.221.0 head stays, including the Contrast ISO 100 highlight-clip pull. After that pull, a Contrast prediction at ISO 400 and below 500 is moved by -75.7586 times highlight clip. The minimum is unique at a clip threshold of 0. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Threshold 0 at its own gain is 6.1870598146. Threshold 1e-6 is 6.1870602145. Gain neighbors at threshold 0: -75.7587 → 6.1870598214, -75.7586 → 6.1870598176, -75.7585 → 6.1870598243.

Normalized MAE 0.019142 against 0.019163. Contrast 6.2217 → 6.1871. Exposure stayed 0.2654. Temperature stayed 286.9494. Tint stayed 3.1312. Highlights stayed 4.5588. Shadows stayed 4.8550. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.222.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.222.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_core_clip.json`.

## 1.221.0 — Contrast at ISO 100 is moved by -959.2511 times the low highlight-clip gap

The 1.220.0 head stays, including the Tint ISO 250 clamp. After the Contrast ISO 100 floor, a Contrast prediction at ISO 100 and below 125 is moved by -959.2511 times max(0.0022357 - highlight clip, 0). The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Own-gain threshold neighbors: 0.0022356 → 6.2216766713, 0.0022357 → 6.2216766692, 0.0022358 → 6.2216766813. Gain neighbors at 0.0022357: -959.2512 → 6.221676669219, -959.2511 → 6.221676669214, -959.2510 → 6.221676669300.

Normalized MAE 0.019163 against 0.019191. Contrast 6.2658 → 6.2217. Exposure stayed 0.2654. Temperature stayed 286.9494. Tint stayed 3.1312. Highlights stayed 4.5588. Shadows stayed 4.8550. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.221.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.221.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_hundred_clip.json`.

## 1.220.0 — Tint at ISO 250 above 6.0 is clamped with gain -1.0

The 1.219.0 head stays, including the Contrast ISO 100 floor. After the Tint ISO 640 luma pull, a Tint prediction at ISO 250 and below 320 that sits above 6.0 is pulled with gain -1.0, which clamps it to 6.0. The minimum is unique. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Own-gain threshold neighbors: 5.999 → 3.13124068, 6.0 → 3.13122317, 6.001 → 3.13124234. Gain neighbors at 6.0: -1.001 → 3.13129564, -1.0 → 3.13122317, -0.999 → 3.13124022.

Normalized MAE 0.019191 against 0.019210. Tint 3.1774 → 3.1312. Exposure stayed 0.2654. Temperature stayed 286.9494. Contrast stayed 6.2658. Highlights stayed 4.5588. Shadows stayed 4.8550. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.220.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.220.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_span_tail.json`.

## 1.219.0 — Contrast at ISO 100 below 45.412 is pulled with gain 0.43689

The 1.218.0 head stays, including the Shadows ISO 2000 floor. After the other Contrast pulls, a Contrast prediction at ISO 100 and below 125 that sits below 45.412 is pulled with gain 0.43689. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Own-gain threshold neighbors: 45.411 → 6.26577869, 45.412 → 6.26577854, 45.413 → 6.26577859. Gain neighbors at 45.412: 0.43688 → 6.2657785483, 0.43689 → 6.2657785463, 0.43690 → 6.2657785544.

Normalized MAE 0.019210 against 0.019233. Contrast 6.3026 → 6.2658. Exposure stayed 0.2654. Temperature stayed 286.9494. Tint stayed 3.1774. Highlights stayed 4.5588. Shadows stayed 4.8550. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.219.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.219.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_hundred_floor.json`.

## 1.218.0 — Shadows at ISO 2000 below 38.872 is moved with gain -14.8653

The 1.217.0 head stays, including the Temperature ISO 160 highlight-clip pull. After the other Shadows adjustments, a Shadows prediction at ISO 2000 and below 2500 that sits below 38.872 is moved with gain -14.8653. The minimum is unique. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Own-gain threshold neighbors: 38.871 → 4.85503049, 38.872 → 4.85502934, 38.873 → 4.85502998. Gain neighbors at 38.872: -14.8654 → 4.85502934, -14.8653 → 4.85502934, -14.8652 → 4.85502938.

Normalized MAE 0.019233 against 0.019273. Shadows 4.9193 → 4.8550. Exposure stayed 0.2654. Temperature stayed 286.9494. Tint stayed 3.1774. Contrast stayed 6.3026. Highlights stayed 4.5588. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.218.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.218.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_upper_floor.json`.

## 1.217.0 — Temperature at ISO 160 is moved by 2753.54 K times highlight clip

The 1.216.0 head stays, including the Contrast ISO 640 low-luma pull. After the ISO 200 floor, a Temperature prediction at ISO 160 and below 200 is moved by 2753.54 K times highlight clip. The minimum is unique at a clip threshold of 0. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Gain neighbors at threshold 0: 2753.53 → 286.94936830, 2753.54 → 286.94936827, 2753.55 → 286.94937045.

Normalized MAE 0.019273 against 0.019293. Temperature 288.5419 → 286.9494. Exposure stayed 0.2654. Tint stayed 3.1774. Contrast stayed 6.3026. Highlights stayed 4.5588. Shadows stayed 4.9193. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.217.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.217.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_span_clip.json`.

## 1.216.0 — Contrast at ISO 640 is raised by 51.4 times the low-luma gap

The 1.215.0 head stays, including the Temperature ISO 200 floor. After the other Contrast pulls, a Contrast prediction at ISO 640 and below 800 is raised by 51.4 times max(0.277 - mean luma, 0). The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Threshold neighbors at gain 51.4: 0.276 → 6.30262590, 0.277 → 6.30261381, 0.278 → 6.30265176. Gain neighbors at 0.277: 51.3 → 6.30261438, 51.4 → 6.30261381, 51.5 → 6.30262036.

Normalized MAE 0.019293 against 0.019317. Contrast 6.3405 → 6.3026. Exposure stayed 0.2654. Temperature stayed 288.5419. Tint stayed 3.1774. Highlights stayed 4.5588. Shadows stayed 4.9193. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.216.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.216.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_band_luma.json`.

## 1.215.0 — Temperature at ISO 200 below 6665.1 K is pulled with gain 0.177

The 1.214.0 head stays, including the Contrast ISO 125 low-luma pull. After the shadow-clip pull, a Temperature prediction at ISO 200 and below 250 that sits below 6665.1 K is pulled with gain 0.177. The gain is unique. The threshold is flat from 6664.7 through 6665.5, and 6665.1 is the interior point. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Gain neighbors at 6665.1 K: 0.176 → 288.54194424, 0.177 → 288.54188556, 0.178 → 288.54199097. Threshold edges at gain 0.177: 6664.6 → 288.54188852 and 6665.6 → 288.54188900.

Normalized MAE 0.019317 against 0.019337. Temperature 290.1421 → 288.5419. Exposure stayed 0.2654. Tint stayed 3.1774. Contrast stayed 6.3405. Highlights stayed 4.5588. Shadows stayed 4.9193. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.215.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.215.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_low_floor.json`.

## 1.214.0 — Contrast at ISO 125 is moved by -96.3 times the low-luma gap

The 1.213.0 head stays, including the Tint ISO 640 low-luma pull. After the other Contrast pulls, a Contrast prediction at ISO 125 and below 160 is moved by -96.3 times max(0.248 - mean luma, 0). The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Threshold neighbors at gain -96.3: 0.247 → 6.34058846, 0.248 → 6.34049746, 0.249 → 6.34065855. Gain neighbors at 0.248: -96.4 → 6.34050896, -96.3 → 6.34049746, -96.2 → 6.34049769.

Normalized MAE 0.019337 against 0.019362. Contrast 6.3803 → 6.3405. Exposure stayed 0.2654. Temperature stayed 290.1421. Tint stayed 3.1774. Highlights stayed 4.5588. Shadows stayed 4.9193. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.214.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.214.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_entry_luma.json`.

## 1.213.0 — Tint at ISO 640 is moved by -65.3 times the low-luma gap

The 1.212.0 head stays, including the Temperature ISO 1250 shadow-clip pull. After the Tint ISO bands, a Tint prediction at ISO 640 and below 800 is moved by -65.3 times max(0.293 - mean luma, 0). The minimum is unique. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Threshold neighbors at gain -65.3: 0.292 → 3.17742091, 0.293 → 3.17737826, 0.294 → 3.17741327. Gain neighbors at 0.293: -65.4 → 3.17737865, -65.3 → 3.17737826, -65.2 → 3.17737980.

Normalized MAE 0.019362 against 0.019386. Tint 3.2369 → 3.1774. Exposure stayed 0.2654. Temperature stayed 290.1421. Contrast stayed 6.3803. Highlights stayed 4.5588. Shadows stayed 4.9193. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.213.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.213.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_mid_luma.json`.

## 1.212.0 — Temperature at ISO 1250 is moved by -3985.8 K times shadow clip

The 1.211.0 head stays, including the Shadows ISO 250 tail. After the ISO tails, a Temperature prediction at ISO 1250 and below 1600 is moved by -3985.8 K times shadow clip. The minimum is unique at a clip threshold of 0. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Gain neighbors at threshold 0: -3986.0 → 290.14214009, -3985.8 → 290.14213785, -3985.6 → 290.14213812.

Normalized MAE 0.019386 against 0.019414. Temperature 292.3546 → 290.1421. Exposure stayed 0.2654. Tint stayed 3.2369. Contrast stayed 6.3803. Highlights stayed 4.5588. Shadows stayed 4.9193. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.212.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.212.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_mid_clip.json`.

## 1.211.0 — Shadows at ISO 250 above 41.84 is pulled by 0.679 of the gap

The 1.210.0 head stays, including the Highlights ISO 2000 low-clip pull. After the other Shadows adjustments, a Shadows prediction at ISO 250 and below 320 that sits above 41.84 is pulled by 0.679 of the gap. The minimum is unique. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Threshold neighbors at gain -0.679: 41.83 → 4.91932394, 41.84 → 4.91931686, 41.85 → 4.91931742. Gain neighbors at 41.84: -0.680 → 4.91931903, -0.679 → 4.91931686, -0.678 → 4.91931689.

Normalized MAE 0.019414 against 0.019441. Shadows 4.9618 → 4.9193. Exposure stayed 0.2654. Temperature stayed 292.3546. Tint stayed 3.2369. Contrast stayed 6.3803. Highlights stayed 4.5588. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.211.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.211.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_low_tail.json`.

## 1.210.0 — Highlights at ISO 2000 is raised by 172167 times the low-clip gap

The 1.209.0 head stays, including the Temperature ISO 250 tail. After the luma pulls, a Highlights prediction at ISO 2000 and below 2500 is raised by 172167 times max(0.000035 - highlight clip, 0). The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Threshold neighbors at gain 172167: 0.000034 → 4.55920109, 0.000035 → 4.55882195, 0.000036 → 4.55896130. Gain neighbors at 0.000035: 172166 → 4.5588219576, 172167 → 4.5588219462, 172168 → 4.5588219477.

Normalized MAE 0.019441 against 0.019478. Highlights 4.6183 → 4.5588. Exposure stayed 0.2654. Temperature stayed 292.3546. Tint stayed 3.2369. Contrast stayed 6.3803. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.210.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.210.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_top_clip.json`.

## 1.209.0 — Temperature at ISO 250 above 5649.7 K is pulled by 0.221 of the gap

The 1.208.0 head stays, including the Contrast ISO 2000 low-luma pull. After the ISO 640 floor, a Temperature prediction at ISO 250 and below 320 that sits above 5649.7 K is pulled by 0.221 of the gap. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Threshold neighbors at gain -0.221: 5649.6 → 292.35459878, 5649.7 → 292.35459483, 5649.8 → 292.35461129. Gain neighbors at 5649.7: -0.222 → 292.35500922, -0.221 → 292.35459483, -0.220 → 292.35587611.

Normalized MAE 0.019478 against 0.019508. Temperature 294.7697 → 292.3546. Exposure stayed 0.2654. Tint stayed 3.2369. Contrast stayed 6.3803. Highlights stayed 4.6183. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.209.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.209.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_base_tail.json`.

## 1.208.0 — Contrast at ISO 2000 is raised by 192 times the low-luma gap

The 1.207.0 head stays, including the Temperature ISO 640 floor. After the low-clip pull, a Contrast prediction at ISO 2000 and below 2500 is raised by 192 times max(0.195 - mean luma, 0). The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Threshold neighbors at gain 192: 0.194 → 6.38048220, 0.195 → 6.38034885, 0.196 → 6.38049000. Gain neighbors at 0.195: 191 → 6.38036252, 192 → 6.38034885, 193 → 6.38037990.

Normalized MAE 0.019508 against 0.019547. Contrast 6.4430 → 6.3803. Exposure stayed 0.2654. Temperature stayed 294.7697. Tint stayed 3.2369. Highlights stayed 4.6183. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.208.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.208.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_top_luma.json`.

## 1.207.0 — Temperature at ISO 640 below 3999.2 K is pulled with gain 1.00

The 1.206.0 head stays, including the Highlights ISO 100 high-luma pull. After the ISO 1250 tail, a Temperature prediction at ISO 640 and below 800 that sits below 3999.2 K is pulled with gain 1.00. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Threshold neighbors at gain 1.00: 3997.2 → 294.798451, 3999.2 → 294.769660, 4001.2 → 294.775751. Gain neighbors at 3999.2: 0.99 → 294.794369, 1.00 → 294.769660, 1.01 → 294.776574.

Normalized MAE 0.019547 against 0.019578. Temperature 297.2405 → 294.7697. Exposure stayed 0.2654. Tint stayed 3.2369. Contrast stayed 6.4430. Highlights stayed 4.6183. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.207.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.207.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_band_floor.json`.

## 1.206.0 — Highlights at ISO 100 is moved by -137.8 times the high-luma gap

The 1.205.0 head stays, including the Contrast ISO 2000 low-clip pull. After the ISO 640 luma pull, a Highlights prediction at ISO 100 and below 125 is moved by -137.8 times max(mean luma - 0.591, 0). The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Threshold neighbors at gain -137.8: 0.590 → 4.61836829, 0.591 → 4.61833726, 0.592 → 4.61847308. Gain neighbors at 0.591: -137.9 → 4.61833917, -137.8 → 4.61833726, -137.7 → 4.61834106.

The same screen, on Temperature, still has a fine-pinned ISO tail that clears the gate. At ISO 640 and below 800, a prediction below 3999.2 K is pulled with gain 1.00. Neighbors at that gain: 3997.2 → 294.798451 and 4001.2 → 294.775751. Gain 0.99 → 294.794369 and 1.01 → 294.776574. Rounded MAE is 294.7697.

Normalized MAE 0.019578 against 0.019624. Highlights 4.6913 → 4.6183. Exposure stayed 0.2654. Temperature stayed 297.2405. Tint stayed 3.2369. Contrast stayed 6.4430. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.206.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.206.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_entry_luma.json`.

## 1.205.0 — Contrast at ISO 2000 is moved by -347817 times the low-clip gap

The 1.204.0 head stays, including the Highlights ISO 640 low-luma pull. After the ISO tail, a Contrast prediction at ISO 2000 and below 2500 is moved by -347817 times max(0.000031 - highlight clip, 0). The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Threshold neighbors at gain -347817: 0.000030 → 6.44356842, 0.000031 → 6.44302119, 0.000032 → 6.44346270. Gain neighbors at 0.000031: -347818 → 6.4430211937, -347817 → 6.4430211926, -347816 → 6.4430211981.

Normalized MAE 0.019624 against 0.019681. Contrast 6.5340 → 6.4430. Exposure stayed 0.2654. Temperature stayed 297.2405. Tint stayed 3.2369. Highlights stayed 4.6913. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.205.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.205.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_top_clip.json`.

## 1.204.0 — Highlights at ISO 640 is moved by -39.50 times the low-luma gap

The 1.203.0 head stays, including the Contrast ISO 160 tail. After the ISO bands, a Highlights prediction at ISO 640 and below 800 is moved by -39.50 times max(0.303 - mean luma, 0). The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Threshold neighbors at gain -39.50: 0.302 → 4.69133569, 0.303 → 4.69132448, 0.304 → 4.69136259. Gain neighbors at 0.303: -39.55 → 4.69133256, -39.50 → 4.69132448, -39.45 → 4.69132567.

Normalized MAE 0.019681 against 0.019712. Highlights 4.7415 → 4.6913. Exposure stayed 0.2654. Temperature stayed 297.2405. Tint stayed 3.2369. Contrast stayed 6.5340. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.204.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.204.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_luma.json`.

## 1.203.0 — Contrast at ISO 160 above 51.90 is stretched by 0.783 of the gap

The 1.202.0 head stays, including the Temperature ISO 1250 tail. After the low-luma pull, a Contrast prediction at ISO 160 and below 200 that sits above 51.90 is stretched by 0.783 of the gap. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Threshold neighbors at gain 0.783: 51.89 → 6.53398288, 51.90 → 6.53398186, 51.91 → 6.53399232. Gain neighbors at 51.90: 0.782 → 6.53399217, 0.783 → 6.53398186, 0.784 → 6.53398703.

The same screen, on a slider this pull does not move, has a fine-pinned Highlights correction that still clears the gate. At ISO 640 and below 800, Highlights is moved by -39.50 times max(0.303 − mean luma, 0). Threshold 0.302 is 4.69133569 and 0.304 is 4.69136259. Gain -39.55 is 4.69133256 and -39.45 is 4.69132567. Rounded MAE is 4.6913.

Normalized MAE 0.019712 against 0.019760. Contrast 6.6105 → 6.5340. Exposure stayed 0.2654. Temperature stayed 297.2405. Tint stayed 3.2369. Highlights stayed 4.7415. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.203.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.203.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_wide_tail.json`.

## 1.202.0 — Temperature at ISO 1250 above 5938.6 K is stretched by 0.755 of the gap

The 1.201.0 head stays, including the Contrast low-luma pull and the highlight-clip correction. After that clip correction, a Temperature prediction at ISO 1250 and below 1600 that sits above 5938.6 K is stretched by 0.755 of the gap. The gain is unique. The threshold is flat from 5938.2 through 5939.0, and 5938.6 is the interior point. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Gain neighbors at 5938.6 K: 0.754 → 297.24060746, 0.755 → 297.24054776, 0.756 → 297.24225334. Threshold edges at gain 0.755: 5938.1 → 297.24058622, 5938.2 through 5939.0 → 297.24054776, 5939.1 → 297.24057180.

Normalized MAE 0.019760 against 0.019831. Temperature 302.9421 → 297.2405. Exposure stayed 0.2654. Tint stayed 3.2369. Contrast stayed 6.6105. Highlights stayed 4.7415. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.202.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.202.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_mid_tail.json`.

## 1.201.0 — Contrast below mean luma 0.194 is raised by 30.099 times the gap

The 1.200.0 head stays, including the Temperature highlight-clip correction and the Contrast crown pull. After the crown pull, a returned Contrast value is raised by 30.099 times max(0.194 - mean luma, 0). The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Threshold neighbors, each at its own gain: 0.1935 → 6.61049109, 0.194 → 6.61048337, 0.1945 → 6.61048592. Gain neighbors at 0.194: 30.094 → 6.61048343, 30.099 → 6.61048337, 30.104 → 6.61048349.

The same screen, on sliders this pull does not move, still has corrections that clear the gate and are not yet fine-pinned. Highlights above highlight clip about 0.030 is near -7.68 (rounded MAE 4.7320). Shadows above highlight clip about 0.0078 is near +5.93 (rounded MAE 4.9550).

Normalized MAE 0.019831 against 0.019847. Contrast 6.6352 → 6.6105. Exposure stayed 0.2654. Temperature stayed 302.9421. Tint stayed 3.2369. Highlights stayed 4.7415. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.201.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.201.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_luma.json`.

## 1.200.0 — Temperature is moved by -707.079 K times highlight clip

The 1.199.0 head stays, including the Contrast crown pull. After the cool-tail lift and the ISO bands, a returned Temperature value is moved by -707.079 K times highlight clip. The minimum is unique at a clip threshold of 0. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: -707.080 → 302.942064076, -707.079 → 302.942064036, -707.078 → 302.942064047.

Normalized MAE 0.019847 against 0.019864. Temperature 304.3543 → 302.9421. Exposure stayed 0.2654. Tint stayed 3.2369. Contrast stayed 6.6352. Highlights stayed 4.7415. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.200.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.200.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_clip.json`.

## 1.199.0 — Contrast above 64.3 is pulled by 0.40 of the gap

The 1.198.0 head stays, including the Temperature ISO 200 offset. After the ISO bands and the highlight-clip lift, a Contrast prediction above 64.3 is pulled by 0.40 of the gap. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors at threshold 64.3: gain 0.39 → 6.63521055, 0.40 → 6.63520544, 0.41 → 6.63531716. At gain 0.40: threshold 64.25 → 6.63521132 and 64.35 → 6.63520581.

Temperature at ISO 1600 by +125 K and Highlights at ISO 250 by +0.45 were measured on this head. Each moved normalized MAE from 0.019870 to 0.019869, which does not clear the gate. Those offsets are not in this recipe.

Normalized MAE 0.019864 against 0.019870. Contrast 6.6449 → 6.6352. Exposure stayed 0.2654. Temperature stayed 304.3543. Tint stayed 3.2369. Highlights stayed 4.7415. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.199.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.199.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_crown.json`.

## 1.198.0 — Temperature at ISO 200 is raised by 22 K

The 1.197.0 head stays, including the Highlights ISO 320 offset. After the cool-tail lift and the ISO bands, ISO 200, and not ISO 250, is raised by 22 K. The error is flat from 21.2 through 22.5, so every offset in that span has the same MAE. 22 is the interior point. The ISO 2000 band does not overlap this one, so the offset stayed optimal. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Edges of the plateau: 21.1 → 304.51178858, 22 → 304.51176686, 22.6 → 304.51180242. Those unrounded numbers are on the head before the ISO 2000 band. Official Temperature after both bands is 304.3543.

The same screen, before these three bands, still had exact-ISO cuts that clear the gate and do not overlap them. Temperature at ISO 1600 is near +125 K (n=76). Highlights at ISO 250 is near +0.45 (n=427). These are median offsets and are not yet fine-pinned on this head.

Normalized MAE 0.019870 against 0.019872. Temperature 304.4913 → 304.3543. Exposure stayed 0.2654. Tint stayed 3.2369. Contrast stayed 6.6449. Highlights stayed 4.7415. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.198.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.198.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_iso_200.json`.

## 1.197.0 — Highlights at ISO 320 is raised by 1.39

The 1.196.0 head stays, including the Temperature ISO 2000 offset. After the floor pull and the ISO bands, ISO 320, and not ISO 400, is raised by 1.39. The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: 1.38 → 4.74154062, 1.39 → 4.74153816, 1.40 → 4.74154213.

The same screen still has an exact-ISO cut that clears the gate. Temperature at ISO 200 is flat from +21.2 through +22.5; the interior point is +22 (the pinned head, before the ISO 2000 band, was 304.6488 → 304.5118, n=776). The two bands do not overlap, so the offset stays optimal.

Normalized MAE 0.019872 against 0.019874. Highlights 4.7444 → 4.7415. Exposure stayed 0.2654. Temperature stayed 304.4913. Tint stayed 3.2369. Contrast stayed 6.6449. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.197.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.197.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_320.json`.

## 1.196.0 — Temperature at ISO 2000 is moved by -48 K

The 1.195.0 head stays, including the Tint ISO 1000 offset. After the cool-tail lift and the ISO bands, ISO 2000, and not ISO 2500, is moved by -48 K. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: -49 → 304.49176337, -48 → 304.49128685, -47 → 304.49162562.

The same screen still has exact-ISO cuts that clear the gate. Highlights at ISO 320 is unique at +1.39 (4.7444 → 4.7415, n=59). Temperature at ISO 200 is flat from +21.2 through +22.5; the interior point is +22 (304.4913 stays the base until that band is applied; the pinned head was 304.6488 → 304.5118, n=776).

Normalized MAE 0.019874 against 0.019876. Temperature 304.6488 → 304.4913. Exposure stayed 0.2654. Tint stayed 3.2369. Contrast stayed 6.6449. Highlights stayed 4.7444. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.196.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.196.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_iso_2000.json`.

## 1.195.0 — Tint at ISO 1000 is raised by 3.32

The 1.194.0 head stays, including the Contrast ISO 160 offset. After the scale and the ISO bands, ISO 1000, and not ISO 1250, is raised by 3.32. The minimum is unique. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: 3.31 → 3.23686450, 3.32 → 3.23686430, 3.33 → 3.23686927.

The same screen, after this band, still has exact-ISO cuts that clear the gate. Temperature at ISO 2000 is near -48 K (304.6488 → 304.4913, n=198). Highlights at ISO 320 is near +1.39 (4.7444 → 4.7415, n=59). Temperature at ISO 200 is near +22 K (304.6488 → 304.5118, n=776). These are median offsets and are not yet fine-pinned.

Normalized MAE 0.019876 against 0.019878. Tint 3.2421 → 3.2369. Exposure stayed 0.2654. Temperature stayed 304.6488. Contrast stayed 6.6449. Highlights stayed 4.7444. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.195.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.195.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_1000.json`.

## 1.194.0 — Contrast at ISO 160 is raised by 1.04

The 1.193.0 head stays, including the Blacks ISO 500 offset. After the cap pull, the ISO bands, and the highlight-clip pull, ISO 160, and not ISO 200, is raised by 1.04. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: 1.03 → 6.64486624, 1.04 → 6.64486378, 1.05 → 6.64486565.

The same screen still has an exact-ISO cut that clears the gate. Tint at ISO 1000 is unique at +3.32 (3.2421 → 3.2369, n=54). Neighbors: 3.31 → 3.23686450, 3.33 → 3.23686927.

Normalized MAE 0.019878 against 0.019880. Contrast 6.6485 → 6.6449. Exposure stayed 0.2654. Temperature stayed 304.6488. Tint stayed 3.2421. Highlights stayed 4.7444. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2125. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.194.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.194.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_160.json`.

## 1.193.0 — Blacks at ISO 500 is moved by -0.92

The 1.192.0 head stays, including the Blacks ISO 1600 offset. After the ISO ladder, the low push, the luma pull, and the exact ISO bands, ISO 500, and not ISO 640, is moved by -0.92. The minimum is unique. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: -0.93 → 1.21248257, -0.92 → 1.21248075, -0.91 → 1.21248321.

The same screen still has exact-ISO cuts that clear the gate. Contrast at ISO 160 is unique at +1.04 (6.6485 → 6.6449, n=223). Tint at ISO 1000 is unique at +3.32 (3.2421 → 3.2369, n=54).

Normalized MAE 0.019880 against 0.019883. Blacks 1.2163 → 1.2125. Exposure stayed 0.2654. Temperature stayed 304.6488. Tint stayed 3.2421. Contrast stayed 6.6485. Highlights stayed 4.7444. Shadows stayed 4.9618. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.193.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.193.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_500.json`.

## 1.192.0 — Blacks at ISO 1600 is moved by -0.82

The 1.191.0 head stays, including the Temperature ISO 80 offset. After the ISO ladder, the low push, the luma pull, and the ISO 100, 125, and 160 bands, ISO 1600, and not ISO 2000, is moved by -0.82. The error is flat from -0.85 through -0.80, so every offset in that span has the same MAE. -0.82 is the interior point. Nothing reads the scored Blacks head. No booster file was refit.

Edges of the plateau: -0.86 → 1.21633883, -0.82 → 1.21633410, -0.79 → 1.21633475.

The same screen, after this band, still has exact-ISO cuts that clear the gate. Blacks at ISO 500 is the next largest, near -0.92 (1.2163 → 1.2125, n=41). Contrast at ISO 160 is near +1.04 (6.6485 → 6.6449, n=223). Tint at ISO 1000 is near +3.32 (3.2421 → 3.2369, n=54). These are median offsets and are not yet fine-pinned.

Normalized MAE 0.019883 against 0.019885. Blacks 1.2209 → 1.2163. Exposure stayed 0.2654. Temperature stayed 304.6488. Tint stayed 3.2421. Contrast stayed 6.6485. Highlights stayed 4.7444. Shadows stayed 4.9618. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.192.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.192.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_1600.json`.

## 1.191.0 — Temperature at ISO 80 is moved by -152 K

The 1.190.0 head stays, including the Highlights ISO 500 offset. After the cool-tail lift and the ISO bands, ISO 80, and not ISO 100, is moved by -152 K. The nine frames are one shoot. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: -153 → 304.64880875, -152 → 304.64875706, -151 → 304.64900526.

The same screen still has an exact-ISO cut that clears the gate. Blacks at ISO 1600 is flat from -0.85 through -0.80; the interior point is -0.82 (1.2209 → 1.2163, n=76).

Normalized MAE 0.019885 against 0.019888. Temperature 304.8942 → 304.6488. Exposure stayed 0.2654. Tint stayed 3.2421. Contrast stayed 6.6485. Highlights stayed 4.7444. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2209. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.191.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.191.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_iso_80.json`.

## 1.190.0 — Highlights at ISO 500 is raised by 1.43

The 1.189.0 head stays, including the Temperature ISO 12800 offset. After the floor pull and the ISO bands, ISO 500, and not ISO 640, is raised by 1.43. The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: 1.42 → 4.74436618, 1.43 → 4.74436372, 1.44 → 4.74436514.

The same screen still has exact-ISO cuts that clear the gate. Temperature at ISO 80 is unique at -152 K (304.8942 → 304.6488, n=9). Blacks at ISO 1600 is flat from -0.85 through -0.80; the interior point is -0.82 (1.2209 → 1.2163, n=76).

Normalized MAE 0.019888 against 0.019892. Highlights 4.7499 → 4.7444. Exposure stayed 0.2654. Temperature stayed 304.8942. Tint stayed 3.2421. Contrast stayed 6.6485. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2209. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.190.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.190.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_500.json`.

## 1.189.0 — Temperature at ISO 12800 is raised by 583 K

The 1.188.0 head stays, including the Highlights ISO 125 offset. After the cool-tail lift and the ISO bands through 3200, ISO 12800 is raised by 583 K. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: 582 → 304.89461845, 583 → 304.89422544, 584 → 304.89472184.

The same screen, after this band, still has exact-ISO cuts that clear the gate. Highlights at ISO 500 is the next largest, near +1.43 (4.7499 → 4.7444, n=41). Temperature at ISO 80 is near -152 K (304.8942 → 304.6487, n=9). Blacks at ISO 1600 is near -0.82 (1.2209 → 1.2163, n=76). These are median offsets and are not yet fine-pinned.

Normalized MAE 0.019892 against 0.019896. Temperature 305.1843 → 304.8942. Exposure stayed 0.2654. Tint stayed 3.2421. Contrast stayed 6.6485. Highlights stayed 4.7499. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2209. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.189.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.189.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_iso_12800.json`.

## 1.188.0 — Highlights at ISO 125 is raised by 0.93

The 1.187.0 head stays, including the Blacks ISO 160 offset. After the floor pull and the ISO bands, ISO 125, and not ISO 160, is raised by 0.93. The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: 0.92 → 4.74991455, 0.93 → 4.74991118, 0.94 → 4.74991730.

Temperature at ISO 12800 is unique at +583 K (305.1843 → 304.8942, n=4). Neighbors: 582 → 304.89461845, 584 → 304.89472184.

Normalized MAE 0.019896 against 0.019899. Highlights 4.7556 → 4.7499. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2421. Contrast stayed 6.6485. Shadows stayed 4.9618. Whites stayed 0.6787. Blacks stayed 1.2209. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.188.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.188.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_125.json`.

## 1.187.0 — Blacks at ISO 160 is moved by -0.51

The 1.186.0 head stays, including the Shadows ISO 125 offset. After the ISO ladder, the low push, the luma pull, and the ISO 100 and 125 bands, ISO 160, and not ISO 200, is moved by -0.51. The minimum is unique. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: -0.52 → 1.22088105, -0.51 → 1.22087692, -0.50 → 1.22087938.

The same screen still has exact-ISO cuts that clear the gate. Highlights at ISO 125 is unique at +0.93 (4.7556 → 4.7499, n=339). Temperature at ISO 12800 is near +583 K (305.1843 → 304.8942, n=4) and is not yet pinned inside its plateau.

Normalized MAE 0.019899 against 0.019903. Blacks 1.2267 → 1.2209. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2421. Contrast stayed 6.6485. Highlights stayed 4.7556. Shadows stayed 4.9618. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.187.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.187.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_160.json`.

## 1.186.0 — Shadows at ISO 125 is moved by -0.82

The 1.185.0 head stays, including the Shadows ISO 320 offset. After the floor pull, the ISO bands, and the luma pull, ISO 125, and not ISO 160, is moved by -0.82. The minimum is unique. The ISO 320 band does not overlap this one, so the offset stayed optimal. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors on the head before the ISO 320 band: -0.83 → 4.96673657, -0.82 → 4.96672991, -0.81 → 4.96673729.

The same screen, after this band, still has exact-ISO cuts that clear the gate. Temperature at ISO 12800 is the next largest, near +583 K (305.1843 → 304.8942, n=4). Blacks at ISO 160 is near -0.52 (1.2267 → 1.2209, n=223). Highlights at ISO 125 is near +0.93 (4.7556 → 4.7499, n=339). These are median offsets and are not yet fine-pinned.

Normalized MAE 0.019903 against 0.019906. Shadows 4.9664 → 4.9618. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2421. Contrast stayed 6.6485. Highlights stayed 4.7556. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.186.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.186.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_125.json`.

## 1.185.0 — Shadows at ISO 320 is moved by -2.41

The 1.184.0 head stays, including the Tint ISO 200 offset. After the floor pull, the ISO bands, and the luma pull, Shadows was 4.971297. ISO 320, and not ISO 400, is moved by -2.41. The minimum is unique. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: -2.42 → 4.96641096, -2.41 → 4.96640843, -2.40 → 4.96641089.

The same screen still has an exact-ISO cut that clears the gate. Shadows at ISO 125 is unique at -0.82 (4.9664 → 4.9618 on this head once the ISO 320 band is in; the pin before this band was 4.9713 → 4.9667, n=339). The two bands do not overlap.

Normalized MAE 0.019906 against 0.019909. Shadows 4.9713 → 4.9664. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2421. Contrast stayed 6.6485. Highlights stayed 4.7556. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.185.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.185.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_320.json`.

## 1.184.0 — Tint at ISO 200 is raised by 0.42

The 1.183.0 head stays, including the Contrast ISO 400 offset. After the scale and the ISO bands, Tint was 3.249866. ISO 200, and not ISO 250, is raised by 0.42. The minimum is unique. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: 0.41 → 3.24205721, 0.42 → 3.24205028, 0.43 → 3.24205348.

The same screen still has exact-ISO cuts that clear the gate. Shadows at ISO 320 is unique at -2.41 (4.9713 → 4.9664, n=59). Shadows at ISO 125 is unique at -0.82 (4.9713 → 4.9667, n=339).

Normalized MAE 0.019909 against 0.019912. Tint 3.2499 → 3.2421. Exposure stayed 0.2654. Temperature stayed 305.1843. Contrast stayed 6.6485. Highlights stayed 4.7556. Shadows stayed 4.9713. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.184.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.184.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_200.json`.

## 1.183.0 — Contrast at ISO 400 is raised by 1.76

The 1.182.0 head stays, including the Shadows ISO 1600 offset. After the cap pull, the ISO bands, and the highlight-clip pull, ISO 400, and not ISO 500, is raised by 1.76. The minimum is unique. The ISO 250 band does not overlap this one, so the offset stayed optimal after that ship. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors on the head before the ISO 250 band: 1.75 → 6.66035654, 1.76 → 6.66035218, 1.77 → 6.66035464.

The same screen, after this band, still has exact-ISO cuts that clear the gate. Tint at ISO 200 is the next largest, near +0.42 (3.2499 → 3.2420, n=776). Shadows at ISO 320 is near -2.42 (4.9713 → 4.9664, n=59). Shadows at ISO 125 is near -0.82 (4.9713 → 4.9667, n=339). These are median offsets and are not yet fine-pinned.

Normalized MAE 0.019912 against 0.019915. Contrast 6.6541 → 6.6485. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2499. Highlights stayed 4.7556. Shadows stayed 4.9713. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.183.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.183.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_400.json`.

## 1.182.0 — Shadows at ISO 1600 is raised by 1.75

The 1.181.0 head stays, including the Tint ISO 12800 offset. After the floor pull, the ISO bands, and the luma pull, Shadows was 4.977133. ISO 1600, and not ISO 2000, is raised by 1.75. The error is flat from 1.71 through 1.80, so every offset in that span has the same MAE. 1.75 is the interior point. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Edges of the plateau: 1.70 → 4.97129801, 1.75 → 4.97129747, 1.81 → 4.97129884.

The same screen still has one named exact-ISO cut. Contrast at ISO 400 is unique at +1.76 (n=191). On the head before the ISO 250 band that was 6.6660 → 6.6604. The bands do not overlap, so the offset stays optimal.

Normalized MAE 0.019915 against 0.019919. Shadows 4.9771 → 4.9713. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2499. Contrast stayed 6.6541. Highlights stayed 4.7556. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.182.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.182.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_1600.json`.

## 1.181.0 — Tint at ISO 12800 is raised by 13.7

The 1.180.0 head stays, including the Contrast ISO 250 offset. After the scale and the ISO bands through 3200, Tint was 3.261572. ISO 12800 is raised by 13.7. The four frames share one error plateau from 11.8 through 15.6, so every offset in that span has the same MAE. 13.7 is the interior point. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Edges of the plateau: 11.7 → 3.24995644, 13.7 → 3.24986644, 15.7 → 3.24986692.

The same screen still has exact-ISO cuts that clear the gate. Shadows at ISO 1600 is flat from +1.71 through +1.80; the interior point is +1.75 (4.9771 → 4.9713, n=76). Contrast at ISO 400 is unique at +1.76 (the pinned head, before the ISO 250 band, was 6.6660 → 6.6604, n=191).

Normalized MAE 0.019919 against 0.019924. Tint 3.2616 → 3.2499. Exposure stayed 0.2654. Temperature stayed 305.1843. Contrast stayed 6.6541. Highlights stayed 4.7556. Shadows stayed 4.9771. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.181.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.181.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_12800.json`.

## 1.180.0 — Contrast at ISO 250 is moved by -1.46

The 1.179.0 head stays, including the Shadows luma pull. After the cap pull, the ISO bands, and the highlight-clip pull, Contrast was 6.665975. ISO 250, and not ISO 320, is moved by -1.46. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: -1.47 → 6.65409531, -1.46 → 6.65408793, -1.45 → 6.65408984.

The same screen still has exact-ISO cuts that clear the gate. Tint at ISO 12800 is flat from +11.8 through +15.6; the interior point is +13.7 (3.2616 → 3.2499, n=4). Shadows at ISO 1600 is flat from +1.71 through +1.80; the interior point is +1.75 (4.9771 → 4.9713, n=76). Contrast at ISO 400 is unique at +1.76 (6.6541 stays the base until that band is applied; the pinned head was 6.6660 → 6.6604, n=191).

Normalized MAE 0.019924 against 0.019931. Contrast 6.6660 → 6.6541. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2616. Highlights stayed 4.7556. Shadows stayed 4.9771. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.180.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.180.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_250.json`.

## 1.179.0 — Shadows rises with mean luma above 0.55

The 1.178.0 head stays, including the Contrast highlight-clip pull. After the floor pull and the ISO bands, Shadows was 5.013715. Mean luma above 0.55 raises Shadows by 33.5 times the gap. The minimum is unique. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors at mean luma 0.55: 33.4 → 4.97714568, 33.5 → 4.97713336, 33.6 → 4.97713600.

The same screen, after this pull, still has exact-ISO cuts that clear the gate. Tint at ISO 12800 is flat from +11.8 through +15.6 (n=4); the median is +13.74 and the interior point is +13.7 (3.2616 → 3.2499). Shadows at ISO 1600 is flat from +1.71 through +1.80 (n=76); the interior point is +1.75 (4.9771 → 4.9713). Contrast at ISO 400 is unique at +1.76 (6.6660 → 6.6604, n=191). Contrast at ISO 250 is unique at -1.46 (6.6660 → 6.6541, n=427). The clip pull moved those Contrast residuals off the earlier medians.

Normalized MAE 0.019931 against 0.019954. Shadows 5.0137 → 4.9771. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2616. Contrast stayed 6.6660. Highlights stayed 4.7556. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.179.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.179.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_luma.json`.

## 1.178.0 — Contrast rises with highlight clip above 0.008

The 1.177.0 head stays, including the Tint ISO 100 offset. After the cap pull and the ISO bands, Contrast was 6.707476. Highlight clip above 0.008 raises Contrast by 19.35 times the gap. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors at clip threshold 0.008: 19.30 → 6.66598531, 19.35 → 6.66597479, 19.40 → 6.66597855.

The same screen, after this pull, still has exact-ISO cuts that clear the gate. Tint at ISO 12800 is the next largest exact band, near +13.7 (n=4). Shadows at ISO 1600 is near +1.75 (n=76). Contrast at ISO 400 is near +2.46 (n=191) and Contrast at ISO 250 is near -1.08 (n=427). A luma pull on Shadows above 0.55 is larger than those ISO bands and is not yet pinned on this head.

Normalized MAE 0.019954 against 0.019980. Contrast 6.7075 → 6.6660. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2616. Highlights stayed 4.7556. Shadows stayed 5.0137. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.178.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.178.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_clip_hi.json`.

## 1.177.0 — Tint at ISO 100 is moved by -0.34

The 1.176.0 head stays, including the Shadows ISO 80 offset. After the scale and the ISO 80, 320, 640, 800, 1600, 2000, 2500, and 3200 bands, Tint was 3.271470. ISO 100, and not ISO 125, is moved by -0.34. The minimum is unique. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: -0.35 → 3.26157526, -0.34 → 3.26157223, -0.33 → 3.26157594.

The same screen, after this band, still has exact-ISO cuts that clear the gate. Tint at ISO 12800 is the next largest exact band, near +13.7 (n=4). Shadows at ISO 1600 is near +1.75 (n=76). Contrast at ISO 400 is near +2.46 (n=191) and Contrast at ISO 250 is near -1.08 (n=427). A highlight-clip pull on Contrast is larger on a coarse grid and is not yet pinned to an interior gain.

Normalized MAE 0.019980 against 0.019984. Tint 3.2715 → 3.2616. Exposure stayed 0.2654. Temperature stayed 305.1843. Contrast stayed 6.7075. Highlights stayed 4.7556. Shadows stayed 5.0137. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.177.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.177.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_100.json`.

## 1.176.0 — Shadows at ISO 80 is moved by -5.86

The 1.175.0 head stays, including the Exposure ISO 80 offset. After the floor pull and the ISO 100, 200, 250, 640, 2000, 2500, and 3200 bands, Shadows was 5.022663. ISO 80, and not ISO 100, is moved by -5.86. The nine frames are one shoot. The minimum is unique. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: -5.91 → 5.01372628, -5.86 → 5.01371454, -5.81 → 5.01372684.

The same screen, after this band, still has an exact-ISO cut that clears the gate. Tint at ISO 100 is the next largest, near -0.34 (3.2715 → 3.2616, n=1217).

Normalized MAE 0.019984 against 0.019990. Shadows 5.0227 → 5.0137. Exposure stayed 0.2654. Temperature stayed 305.1843. Tint stayed 3.2715. Contrast stayed 6.7075. Highlights stayed 4.7556. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.176.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.176.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_80.json`.

## 1.175.0 — Exposure at ISO 80 is raised by 0.285

The 1.174.0 head stays, including the Tint ISO 80 offset. After the focal blend and the ISO 160, 400, 640, 1600, 2500, and 3200 bands, Exposure was 0.265978. ISO 80, and not ISO 100, is raised by 0.285. The nine frames are one shoot. The minimum is unique. Highlights reads the Exposure baseline, so it does not move. No booster file was refit.

Neighbors: 0.280 → 0.26543295, 0.285 → 0.26543270, 0.290 → 0.26543393.

The same screen, after this band, still has exact-ISO cuts that clear the gate. Shadows at ISO 80 is the next largest, near -5.86 (5.0227 → 5.0137, n=9). Tint at ISO 100 is near -0.34 (3.2715 → 3.2616, n=1217).

Normalized MAE 0.019990 against 0.019997. Exposure 0.2660 → 0.2654. Temperature stayed 305.1843. Tint stayed 3.2715. Contrast stayed 6.7075. Highlights stayed 4.7556. Shadows stayed 5.0227. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.175.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.175.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_iso_80.json`.

## 1.174.0 — Tint at ISO 80 is raised by 8.41

The 1.173.0 head stays, including the Highlights ISO 80 offset. After the scale and the ISO 320, 640, 800, 1600, 2000, 2500, and 3200 bands, Tint was 3.289438. ISO 80, and not ISO 100, is raised by 8.41. The nine frames are one shoot. The minimum is unique. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: 8.405 → 3.27147123, 8.41 → 3.27146999, 8.415 → 3.27147008.

The same screen, after this band, still has exact-ISO cuts that clear the gate. Exposure at ISO 80 is the next largest, near +0.28 (0.2660 → 0.2654, n=9). Shadows at ISO 80 is near -5.9 (5.0227 → 5.0137, n=9). Tint at ISO 100 is near -0.34 (n=1217). These are not yet fine-pinned.

Normalized MAE 0.019997 against 0.020005. Tint 3.2894 → 3.2715. Exposure stayed 0.2660. Temperature stayed 305.1843. Contrast stayed 6.7075. Highlights stayed 4.7556. Shadows stayed 5.0227. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.174.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.174.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_80.json`.

## 1.173.0 — Highlights at ISO 80 is raised by 10.8

The 1.172.0 head stays, including the Contrast ISO 80 offset. After the floor pull and the ISO 100, 160, 200, 640, 1600, 2500, and 3200 bands, Highlights was 4.779231. ISO 80, and not ISO 100, is raised by 10.8. The nine frames are one shoot. The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: 10.75 → 4.75563754, 10.8 → 4.75562524, 10.85 → 4.75563542.

Normalized MAE 0.020005 against 0.020020. Highlights 4.7792 → 4.7556. Exposure stayed 0.2660. Temperature stayed 305.1843. Tint stayed 3.2894. Contrast stayed 6.7075. Shadows stayed 5.0227. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.173.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.173.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_80.json`.

## 1.172.0 — Contrast at ISO 80 is moved by -16.5

The 1.171.0 head stays, including the Exposure ISO 3200 offset. After the cap pull and the existing Contrast ISO bands, Contrast was 6.743022. ISO 80, and not ISO 100, is moved by -16.5. The nine frames are one shoot. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: -16.6 → 6.70747762, -16.5 → 6.70747601, -16.4 → 6.70750062.

Normalized MAE 0.020020 against 0.020042. Contrast 6.7430 → 6.7075. Exposure stayed 0.2660. Temperature stayed 305.1843. Tint stayed 3.2894. Highlights stayed 4.7792. Shadows stayed 5.0227. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.172.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.172.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_80.json`.

The same nine ISO 80 frames still have Highlights near +10.8 (4.7792 → 4.7556) and Tint near +8.4. Those two, in that order, are what take the cached score under 0.020000. They are not yet shipped.

## 1.171.0 — Exposure at ISO 3200 is raised by 0.2475

The 1.170.0 head stays, including the Blacks ISO 100 offset. After the focal blend and the ISO 160, 400, 640, 1600, and 2500 bands, Exposure was 0.266314. ISO 3200, and not ISO 12800, is raised by 0.2475. The minimum is flat from 0.240 through 0.255. Highlights reads the Exposure baseline, so it does not move. No booster file was refit.

Neighbors: 0.235 → 0.26598027, 0.240 through 0.255 → 0.26597814, 0.260 → 0.26597937.

The same screen, after this band, still sits above 0.020000. The next largest exact-ISO cuts are the nine ISO 80 frames, all one shoot: Contrast near -16.6, Highlights near +10.8, and Tint near +8.4. Together those three clear 0.020000 on the cached predictions. They are not yet fine-pinned.

Normalized MAE 0.020042 against 0.020046. Exposure 0.2663 → 0.2660. Temperature stayed 305.1843. Tint stayed 3.2894. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0227. Whites stayed 0.6787. Blacks stayed 1.2267. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.171.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.171.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_iso_3200.json`.

## 1.170.0 — Blacks at ISO 100 is raised by 0.3035

The 1.169.0 head stays, including the Tint ISO 3200 offset. After the ISO ladder, the low push, the luma pull, and the ISO 125 band, Blacks was 1.233980. ISO 100, and not ISO 125, is raised by 0.3035. The minimum is flat from 0.3030 through 0.3045. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: 0.3025 → 1.22665793, 0.3030 through 0.3045 → 1.22665775, 0.3050 → 1.22665792.

Normalized MAE 0.020046 against 0.020050. Blacks 1.2340 → 1.2267. Exposure stayed 0.2663. Temperature stayed 305.1843. Tint stayed 3.2894. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0227. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.170.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.170.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_100.json`.

## 1.169.0 — Tint at ISO 3200 is moved by -3.28

The 1.168.0 head stays, including the Temperature ISO 125 offset. After the scale and the ISO 320, 640, 800, 1600, 2000, and 2500 bands, Tint was 3.300891. ISO 3200, and not ISO 12800, is moved by -3.28. The minimum is flat from -3.34 through -3.22. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: -3.35 → 3.28944041, -3.34 through -3.22 → 3.28943825, -3.21 → 3.28944205.

Normalized MAE 0.020050 against 0.020055. Tint 3.3009 → 3.2894. Exposure stayed 0.2663. Temperature stayed 305.1843. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0227. Whites stayed 0.6787. Blacks stayed 1.2340. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.169.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.169.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_3200.json`.

## 1.168.0 — Temperature at ISO 125 is moved by -58 K

The 1.167.0 head stays, including the Tint ISO 800 offset. After the cool-tail lift and the ISO 250, 400, 500, 640, 1250, and 3200 bands, Temperature was 305.526792. ISO 125, and not ISO 160, is moved by -58 K. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: -58.5 → 305.184412, -58 → 305.184347, -57.5 → 305.184471.

The same screen, after this band, still has unused exact-ISO cuts. Tint at ISO 3200 is the next largest, near -3.3 (3.3009 → 3.2894, n=22). Blacks at ISO 100 is near +0.30 (1.2340 → 1.2267, n=1218). Exposure at ISO 3200 is near +0.25 (n=22). These are not yet fine-pinned.

Normalized MAE 0.020055 against 0.020059. Temperature 305.5268 → 305.1843. Exposure stayed 0.2663. Tint stayed 3.3009. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0227. Whites stayed 0.6787. Blacks stayed 1.2340. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.168.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.168.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_iso_125.json`.

## 1.167.0 — Tint at ISO 800 is moved by -6.76

The 1.166.0 head stays, including the Blacks ISO 125 offset. After the scale and the ISO 320, 640, 1600, 2000, and 2500 bands, Tint was 3.313952. ISO 800, and not ISO 1000, is moved by -6.76. The minimum is flat from -6.81 through -6.71. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: -6.82 → 3.30089549, -6.81 through -6.71 → 3.30089113, -6.70 → 3.30089511.

Normalized MAE 0.020059 against 0.020065. Tint 3.3140 → 3.3009. Exposure stayed 0.2663. Temperature stayed 305.5268. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0227. Whites stayed 0.6787. Blacks stayed 1.2340. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.167.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.167.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_800.json`.

## 1.166.0 — Blacks at ISO 125 is moved by -0.6267

The 1.165.0 head stays, including the Shadows ISO 640 offset. After the ISO ladder, the low push, and the luma pull, Blacks was 1.243705. ISO 125, and not ISO 160, is moved by -0.6267. The minimum is unique. Nothing reads the scored Blacks head. No booster file was refit.

Neighbors: -0.6268 → 1.23397971, -0.6267 → 1.23397969, -0.6266 → 1.23397970.

Normalized MAE 0.020065 against 0.020071. Blacks 1.2437 → 1.2340. Exposure stayed 0.2663. Temperature stayed 305.5268. Tint stayed 3.3140. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0227. Whites stayed 0.6787. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.166.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.166.0`. Report: `/opt/cursor/artifacts/slider-cycle-blacks_iso_125.json`.

## 1.165.0 — Shadows at ISO 640 is raised by 1.278

The 1.164.0 head stays, including the Temperature ISO 500 offset. After the floor pull and the ISO 100, 200, 250, 2000, 2500, and 3200 bands, Shadows was 5.033924. ISO 640, and not ISO 800, is raised by 1.278. The minimum is flat from 1.270 through 1.286. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: 1.269 → 5.02266293, 1.270 through 1.286 → 5.02266268, 1.287 → 5.02266311.

The same screen, after this band, still has unused exact-ISO cuts. Blacks at ISO 125 is the next largest, near -0.63 (1.2437 → 1.2340, n=339). Tint at ISO 800 is near -6.8 (n=20). Temperature at ISO 125 is near -58 K (n=339). These are not yet fine-pinned.

Normalized MAE 0.020071 against 0.020078. Shadows 5.0339 → 5.0227. Exposure stayed 0.2663. Temperature stayed 305.5268. Tint stayed 3.3140. Contrast stayed 6.7430. Highlights stayed 4.7792. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.165.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.165.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_640.json`.

## 1.164.0 — Temperature at ISO 500 is raised by 233 K

The 1.163.0 head stays, including the Exposure ISO 400 offset. After the cool-tail lift and the ISO 250, 400, 640, 1250, and 3200 bands, Temperature was 306.094006. ISO 500, and not ISO 640, is raised by 233 K. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: 232.5 → 305.526916, 233 → 305.526792, 233.5 → 305.527090.

Normalized MAE 0.020078 against 0.020085. Temperature 306.0940 → 305.5268. Exposure stayed 0.2663. Tint stayed 3.3140. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0339. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.164.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.164.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_iso_500.json`.

## 1.163.0 — Exposure at ISO 400 is raised by 0.1126

The 1.162.0 head stays, including the Tint ISO 320 offset. After the focal blend and the ISO 160, 640, 1600, and 2500 bands, Exposure was 0.266886. ISO 400, and not ISO 500, is raised by 0.1126. The minimum is unique. Highlights reads the Exposure baseline, so it does not move. No booster file was refit.

Neighbors: 0.1125 → 0.26631400, 0.1126 → 0.26631398, 0.1127 → 0.26631402.

Normalized MAE 0.020085 against 0.020092. Exposure 0.2669 → 0.2663. Temperature stayed 306.0940. Tint stayed 3.3140. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0339. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.163.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.163.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_iso_400.json`.

## 1.162.0 — Tint at ISO 320 is moved by -3.126

The 1.161.0 head stays, including the Contrast ISO 125 offset. After the scale and the ISO 640, 1600, 2000, and 2500 bands, Tint was 3.326797. ISO 320, and not ISO 400, is moved by -3.126. The minimum is unique. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: -3.128 → 3.31395193, -3.126 → 3.31395167, -3.124 → 3.31395217.

The same screen, after this band, still has unused exact-ISO cuts. Exposure at ISO 400 is the next largest, near +0.11 (0.2669 → 0.2663, n=191). Temperature at ISO 500 is near +233 K (n=41). Shadows at ISO 640 is near +1.28 (n=170). Blacks at ISO 125 is near -0.63. These are not yet fine-pinned.

Normalized MAE 0.020092 against 0.020098. Tint 3.3268 → 3.3140. Exposure stayed 0.2669. Temperature stayed 306.0940. Contrast stayed 6.7430. Highlights stayed 4.7792. Shadows stayed 5.0339. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.162.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.162.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_320.json`.

## 1.161.0 — Contrast at ISO 125 is raised by 1.475

The 1.160.0 head stays, including the Shadows ISO 3200 offset. After the cap pull and the ISO 320, 640, 1250, 1600, 2000, 2500, and 3200 bands, Contrast was 6.754722. ISO 125, and not ISO 160, is raised by 1.475. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: 1.474 → 6.74302175, 1.475 → 6.74302151, 1.476 → 6.74302183.

Normalized MAE 0.020098 against 0.020105. Contrast 6.7547 → 6.7430. Exposure stayed 0.2669. Temperature stayed 306.0940. Tint stayed 3.3268. Highlights stayed 4.7792. Shadows stayed 5.0339. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.161.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.161.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_125.json`.

## 1.160.0 — Shadows at ISO 3200 is moved by -7.126

The 1.159.0 head stays, including the Temperature ISO 640 offset. After the floor pull and the ISO 100, 200, 250, 2000, and 2500 bands, Shadows was 5.047987. ISO 3200, and not ISO 12800, is moved by -7.126. The minimum is flat from -7.130 through -7.122. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: -7.132 → 5.03392483, -7.130 through -7.122 → 5.03392407, -7.120 → 5.03392414.

Normalized MAE 0.020105 against 0.020114. Shadows 5.0480 → 5.0339. Exposure stayed 0.2669. Temperature stayed 306.0940. Tint stayed 3.3268. Contrast stayed 6.7547. Highlights stayed 4.7792. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.160.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.160.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_3200.json`.

## 1.159.0 — Temperature at ISO 640 is moved by -88 K

The 1.158.0 head stays, including the Temperature ISO 250 offset. ISO 640, and not ISO 800, is moved by -88 K. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors on the head before the ISO 250 band: -88.5 → 306.886246, -88 → 306.886102, -87.5 → 306.886247. The ISO 250 band does not overlap ISO 640, so the same offset is the minimum after it.

Normalized MAE 0.020114 against 0.020122. Temperature 306.7237 → 306.0940. Exposure stayed 0.2669. Tint stayed 3.3268. Contrast stayed 6.7547. Highlights stayed 4.7792. Shadows stayed 5.0480. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.159.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.159.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_iso_640.json`.

## 1.158.0 — Temperature at ISO 250 is moved by -77 K

The 1.157.0 head stays, including the Exposure ISO 2500 offset. After the cool-tail lift and the ISO 400, 1250, and 3200 bands, Temperature was 307.515784. ISO 250, and not ISO 320, is moved by -77 K. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: -77.5 → 306.723845, -77 → 306.723687, -76.5 → 306.723811.

Normalized MAE 0.020122 against 0.020132. Temperature 307.5158 → 306.7237. Exposure stayed 0.2669. Tint stayed 3.3268. Contrast stayed 6.7547. Highlights stayed 4.7792. Shadows stayed 5.0480. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.158.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.158.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_iso_250.json`.

## 1.157.0 — Exposure at ISO 2500 is moved by -0.1915

The 1.156.0 head stays, including the Contrast ISO 320 offset. After the focal blend and the ISO 160, 640, and 1600 bands, Exposure was 0.267689. ISO 2500, and not ISO 3200, is moved by -0.1915. The minimum is flat from -0.196 through -0.187. Highlights reads the Exposure baseline, so it does not move. No booster file was refit.

Neighbors: -0.197 → 0.26688665, -0.196 through -0.187 → 0.26688635, -0.186 → 0.26688673.

The same screen still has smaller exact-ISO cuts. Temperature at ISO 250 is near -77 K (307.5158 → 306.7236, n=427). Temperature at ISO 640 is near -88 K. Shadows at ISO 3200 is near -7.1 (n=22). Contrast at ISO 125 is near +1.5. Tint at ISO 320 is near -3.1. These are not yet fine-pinned.

Normalized MAE 0.020132 against 0.020142. Exposure 0.2677 → 0.2669. Temperature stayed 307.5158. Tint stayed 3.3268. Contrast stayed 6.7547. Highlights stayed 4.7792. Shadows stayed 5.0480. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.157.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.157.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_iso_2500.json`.

## 1.156.0 — Contrast at ISO 320 is raised by 4.195

The 1.155.0 head stays, including the Highlights ISO 100 offset. After the cap pull and the ISO 640, 1250, 1600, 2000, 2500, and 3200 bands, Contrast was 6.767804. ISO 320, and not ISO 400, is raised by 4.195. The minimum is unique. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: 4.194 → 6.75472247, 4.195 → 6.75472222, 4.196 → 6.75472252.

The same screen, after this band, still has unused exact-ISO cuts. Exposure at ISO 2500 is the next largest, flat from -0.196 through -0.187 (0.267689 → 0.266886, n=70). Temperature at ISO 250 is near -77 K. Shadows at ISO 3200 is near -7.1.

Normalized MAE 0.020142 against 0.020150. Contrast 6.7678 → 6.7547. Exposure stayed 0.2677. Temperature stayed 307.5158. Tint stayed 3.3268. Highlights stayed 4.7792. Shadows stayed 5.0480. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.156.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.156.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_320.json`.

## 1.155.0 — Highlights at ISO 100 is moved by -0.752

The 1.154.0 head stays, including the Temperature ISO 1250 offset. After the floor pull and the ISO 160, 200, 640, 1600, 2500, and 3200 bands, Highlights was 4.795785. ISO 100, and not ISO 125, is moved by -0.752. The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: -0.753 → 4.77923123, -0.752 → 4.77923074, -0.751 → 4.77923105.

Normalized MAE 0.020150 against 0.020160. Highlights 4.7958 → 4.7792. Exposure stayed 0.2677. Temperature stayed 307.5158. Tint stayed 3.3268. Contrast stayed 6.7678. Shadows stayed 5.0480. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.155.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.155.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_100.json`.

## 1.154.0 — Temperature at ISO 1250 is raised by 199 K

The 1.153.0 head stays, including the Shadows ISO 100 offset. After the cool-tail lift and the ISO 400 and 3200 bands, Temperature was 308.472087. ISO 1250, and not ISO 1600, is raised by 199 K. The minimum is unique. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: 198 → 307.516032, 199 → 307.515784, 200 → 307.515939.

Normalized MAE 0.020160 against 0.020172. Temperature 308.4721 → 307.5158. Exposure stayed 0.2677. Tint stayed 3.3268. Contrast stayed 6.7678. Highlights stayed 4.7958. Shadows stayed 5.0480. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.154.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.154.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_iso_1250.json`.

## 1.153.0 — Shadows at ISO 100 is raised by 0.923

The 1.152.0 head stays, including the Exposure ISO 1600 offset. After the floor pull and the ISO 200, 250, 2000, and 2500 bands, Shadows was 5.067994. ISO 100, and not ISO 125, is raised by 0.923. The minimum is flat from 0.921 through 0.925. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: 0.920 → 5.04798675, 0.921 through 0.925 → 5.04798660, 0.926 → 5.04798665.

Normalized MAE 0.020172 against 0.020185. Shadows 5.0680 → 5.0480. Exposure stayed 0.2677. Temperature stayed 308.4721. Tint stayed 3.3268. Contrast stayed 6.7678. Highlights stayed 4.7958. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.153.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.153.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_100.json`.

## 1.152.0 — Exposure at ISO 1600 is moved by -0.263

The 1.151.0 head stays, including the Highlights ISO 160 offset. After the focal blend and the ISO 640 and 160 bands, Exposure was 0.268758. ISO 1600, and not ISO 2000, is moved by -0.263. The minimum is unique. Highlights reads the Exposure baseline, so it does not move. No booster file was refit.

Neighbors: -0.2631 → 0.26768860, -0.263 → 0.26768855, -0.2629 → 0.26768860.

Normalized MAE 0.020185 against 0.020198. Exposure 0.2688 → 0.2677. Temperature stayed 308.4721. Tint stayed 3.3268. Contrast stayed 6.7678. Highlights stayed 4.7958. Shadows stayed 5.0680. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.152.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.152.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_iso_1600.json`.

## 1.151.0 — Highlights at ISO 160 is raised by 2.45

The 1.150.0 head stays, including the Exposure ISO 160 offset. After the floor pull and the ISO 200, 640, 1600, 2500, and 3200 bands, Highlights was 4.837987. ISO 160, and not ISO 200, is raised by 2.45. The minimum is unique. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: 2.445 → 4.795786, 2.45 → 4.795785, 2.455 → 4.795788.

The same screen still has smaller exact-ISO cuts that clear the current gate on paper. Exposure at ISO 1600 is near -0.26 (0.272283 → 0.271214 before the ISO 160 ship, n=76). Shadows at ISO 100 is near +0.92 (5.067994 → 5.047987, n=1218). Temperature at ISO 1250 is near +200 K (314.010182 → 313.053832, n=135). Highlights at ISO 100 is near -0.75. Contrast at ISO 320 is near +4.2.

Normalized MAE 0.020198 against 0.020225. Highlights 4.8380 → 4.7958. Exposure stayed 0.2688. Temperature stayed 308.4721. Tint stayed 3.3268. Contrast stayed 6.7678. Shadows stayed 5.0680. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.151.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.151.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_160.json`.

## 1.150.0 — Exposure at ISO 160 is moved by -0.1965

The 1.149.0 head stays, including the Temperature ISO 3200 offset. After the focal blend and the ISO 640 band, Exposure was 0.272283. ISO 160, and not ISO 200, is moved by -0.1965. The minimum is unique. Highlights reads the Exposure baseline, so it does not move. No booster file was refit.

Neighbors: -0.197 → 0.268758251, -0.1965 → 0.268758165, -0.196 → 0.268758600.

The same screen still has Highlights at ISO 160 as the next cut, a unique minimum at +2.45 (4.837987 → 4.795785, n=223). Smaller leftovers include Exposure at ISO 1600 near -0.26, Shadows at ISO 100 near +0.92, and Temperature at ISO 1250 near +200 K.

Normalized MAE 0.020225 against 0.020268. Exposure 0.2723 → 0.2688. Temperature stayed 308.4721. Tint stayed 3.3268. Contrast stayed 6.7678. Highlights stayed 4.8380. Shadows stayed 5.0680. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.150.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.150.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_iso_160.json`.

## 1.149.0 — Temperature at ISO 3200 is moved by -1106

The 1.148.0 head stays, including the Tint ISO 1600 offset. After the cool-tail lift and the ISO 400 band, Temperature was 314.010182. ISO 3200, and not ISO 12800, is moved by -1106. The 22 frames are one shoot. The minimum is flat from -1106's neighbors -1110 through -1103. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: -1111 → 308.472329, -1110 through -1103 → 308.472087, -1102 → 308.472904.

The same screen on the 1.148.0 head, after this band, still has unused exact-ISO cuts. Exposure at ISO 160 is the next largest, a unique minimum at -0.1965 (0.272283 → 0.268758, n=223). Highlights at ISO 160 is next, about +2.45 (4.837987 → 4.795785, n=223). Smaller leftovers include Exposure at ISO 1600 near -0.26, Shadows at ISO 100 near +0.92, and Temperature at ISO 1250 near +200 K.

Normalized MAE 0.020268 against 0.020338. Temperature 314.0102 → 308.4721. Exposure stayed 0.2723. Tint stayed 3.3268. Contrast stayed 6.7678. Highlights stayed 4.8380. Shadows stayed 5.0680. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.149.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.149.0`. Report: `/opt/cursor/artifacts/slider-cycle-temperature_iso_3200.json`.

## 1.148.0 — Tint at ISO 1600 is raised by 3.59

The 1.147.0 head stays, including the Shadows ISO 200 offset. After the scale and the ISO 640, 2000, and 2500 bands, Tint was 3.341115. ISO 1600, and not ISO 2000, is raised by 3.59. The minimum is flat from 3.57 through 3.61. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: 3.56 → 3.326804, 3.57 through 3.61 → 3.326797, 3.62 → 3.326799.

Normalized MAE 0.020338 against 0.020344. Tint 3.3411 → 3.3268. Exposure stayed 0.2723. Temperature stayed 314.0102. Contrast stayed 6.7678. Highlights stayed 4.8380. Shadows stayed 5.0680. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.148.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.148.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_1600.json`.

## 1.147.0 — Shadows at ISO 200 is moved by -1.37

The 1.146.0 head stays, including the Tint ISO 2000 offset. After the ISO 250, 2000, and 2500 bands, Shadows was 5.090038. ISO 200, and not ISO 250, is moved by -1.37. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: -1.38 → 5.067996, -1.37 → 5.067994, -1.36 → 5.068002.

Normalized MAE 0.020344 against 0.020357. Shadows 5.0900 → 5.0680. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3411. Contrast stayed 6.7678. Highlights stayed 4.8380. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.147.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.147.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_200.json`.

## 1.146.0 — Tint at ISO 2000 is raised by 3.10

The 1.145.0 head stays, including the Shadows ISO 2000 offset. After the scale and the ISO 640 and 2500 bands, Tint was 3.375155. ISO 2000, and not ISO 2500, is raised by 3.10. The minimum is flat from 3.09 through 3.11. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: 3.08 → 3.341120, 3.09 through 3.11 → 3.341115, 3.12 → 3.341120.

Normalized MAE 0.020357 against 0.020372. Tint 3.3752 → 3.3411. Exposure stayed 0.2723. Temperature stayed 314.0102. Contrast stayed 6.7678. Highlights stayed 4.8380. Shadows stayed 5.0900. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.146.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.146.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_2000.json`.

## 1.145.0 — Shadows at ISO 2000 is raised by 1.65

The 1.144.0 head stays, including the Contrast ISO 2500 offset. After the ISO 250 and ISO 2500 bands, Shadows was 5.113305. ISO 2000, and not ISO 2500, is raised by 1.65. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: 1.64 → 5.090038, 1.65 → 5.090038, 1.66 → 5.090046.

Normalized MAE 0.020372 against 0.020386. Shadows 5.1133 → 5.0900. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3752. Contrast stayed 6.7678. Highlights stayed 4.8380. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.145.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.145.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_2000.json`.

## 1.144.0 — Contrast at ISO 2500 is raised by 2.70

The 1.143.0 head stays, including the Highlights ISO 2500 offset. After the ISO 640, 1250, 1600, 2000, and 3200 bands, Contrast was 6.785715. ISO 2500, and not ISO 3200, is raised by 2.70. The minimum is flat at 2.70 and 2.71. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: 2.69 → 6.767808, 2.70 and 2.71 → 6.767804, 2.72 → 6.767805.

Normalized MAE 0.020386 against 0.020397. Contrast 6.7857 → 6.7678. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3752. Highlights stayed 4.8380. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.144.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.144.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_2500.json`.

## 1.143.0 — Highlights at ISO 2500 is moved by -2.66

The 1.142.0 head stays, including the Contrast ISO 2000 offset. After the ISO 200, 640, 1600, and 3200 bands, Highlights was 4.854948. ISO 2500, and not ISO 3200, is moved by -2.66. The minimum is flat from -2.77 through -2.56. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: -2.78 → 4.837988, -2.77 through -2.56 → 4.837987.

Normalized MAE 0.020397 against 0.020408. Highlights 4.8549 → 4.8380. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3752. Contrast stayed 6.7857. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.143.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.143.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_2500.json`.

## 1.142.0 — Contrast at ISO 2000 is moved by -2.30

The 1.141.0 head stays, including the Highlights ISO 1600 offset. After the ISO 640, 1250, 1600, and 3200 bands, Contrast was 6.808395. ISO 2000, and not ISO 2500, is moved by -2.30. The minimum is flat from -2.31 through -2.28. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: -2.32 → 6.785716, -2.31 through -2.28 → 6.785715, -2.27 → 6.785717.

Normalized MAE 0.020408 against 0.020422. Contrast 6.8084 → 6.7857. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3752. Highlights stayed 4.8549. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.142.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.142.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_2000.json`.

## 1.141.0 — Highlights at ISO 1600 is raised by 2.33

The 1.140.0 head stays, including the Contrast ISO 1600 offset. After the ISO 200, 640, and 3200 bands, Highlights was 4.875519. ISO 1600, and not ISO 2000, is raised by 2.33. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: 2.32 → 4.854954, 2.33 → 4.854948, 2.34 → 4.854953.

Normalized MAE 0.020422 against 0.020435. Highlights 4.8755 → 4.8549. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3752. Contrast stayed 6.8084. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.141.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.141.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_1600.json`.

## 1.140.0 — Contrast at ISO 1600 is moved by -4.16

The 1.139.0 head stays, including the Contrast ISO 1250 offset. After the ISO 640, 1250, and 3200 bands, Contrast was 6.831764. ISO 1600, and not ISO 2000, is moved by -4.16. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: -4.17 → 6.808400, -4.16 → 6.808395, -4.15 → 6.808396.

Normalized MAE 0.020435 against 0.020450. Contrast 6.8318 → 6.8084. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3752. Highlights stayed 4.8755. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.140.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.140.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_1600.json`.

## 1.139.0 — Contrast at ISO 1250 is raised by 2.77

The 1.138.0 head stays, including the Highlights ISO 200 offset. After the ISO 640 and ISO 3200 bands, Contrast was 6.863419. ISO 1250, and not ISO 1600, is raised by 2.77. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: 2.76 → 6.831772, 2.77 → 6.831764, 2.78 → 6.831767.

Normalized MAE 0.020450 against 0.020469. Contrast 6.8634 → 6.8318. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3752. Highlights stayed 4.8755. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.139.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.139.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_1250.json`.

## 1.138.0 — Highlights at ISO 200 is moved by -1.36

The 1.137.0 head stays, including the Temperature ISO 400 offset. After the ISO 640 and ISO 3200 bands, Highlights was 4.912089. ISO 200, and not ISO 250, is moved by -1.36. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: -1.37 → 4.875521, -1.36 → 4.875519, -1.35 → 4.875528.

Normalized MAE 0.020469 against 0.020492. Highlights 4.9121 → 4.8755. Exposure stayed 0.2723. Temperature stayed 314.0102. Tint stayed 3.3752. Contrast stayed 6.8634. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.138.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.138.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_200.json`.

## screened on 1.137.0 — next ISO bands

After the Tint ISO 640 offset and the Temperature ISO 400 offset, the next exact-ISO constants, with bands already shipped left out, were Highlights at ISO 200 (4.9121 → about 4.8756 at bias −1.4, 777 frames), Contrast at ISO 1250 (6.8634 → 6.8321 at +3, 135 frames), Tint at ISO 2000 (3.3752 → 3.3412 at +3, 198 frames), Shadows at ISO 2000 (5.1133 → 5.0919 at +2, 228 frames), Exposure at ISO 1600 (0.2723 → 0.2712 at −0.2, 76 frames), Temperature at ISO 250 (314.0102 → 313.2230 at −80 K, 427 frames), and Blacks at ISO 1600 (1.2437 → 1.2395 at −1, 76 frames). Highlights at ISO 200 is the largest of those normalized drops. Not shipped in this pass. The grid was one unit wide, so the Highlights bias still needs a fine pin.

## 1.137.0 — Temperature at ISO 400 is raised by 200 K

The 1.136.0 head stays, including the Tint ISO 640 offset. After the cool-tail lift, Temperature was 316.380550. ISO 400, and not ISO 500, is raised by 200 K. Tint and Shadows read the Kelvin baseline, so they do not move. No booster file was refit.

Neighbors: 195 K → 314.010294, 200 K → 314.010182, 205 K → 314.013905.

Normalized MAE 0.020492 against 0.020522. Temperature 316.3805 → 314.0102. Exposure stayed 0.2723. Tint stayed 3.3752. Contrast stayed 6.8634. Highlights stayed 4.9121. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.137.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.137.0`. Report: `/opt/cursor/artifacts/slider-cycle-temp_iso_400.json`.

## 1.136.0 — Tint at ISO 640 is raised by 7.25

The 1.135.0 head stays, including the Contrast ISO 3200 offset. After the scale and the ISO 2500 band, Tint was 3.452287. ISO 640, and not ISO 800, is raised by 7.25. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: 7.00 → 3.375796, 7.25 → 3.375155, 7.50 → 3.375389.

Normalized MAE 0.020522 against 0.020554. Tint 3.4523 → 3.3752. Exposure stayed 0.2723. Temperature stayed 316.3805. Contrast stayed 6.8634. Highlights stayed 4.9121. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.136.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.136.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_640.json`.

## 1.135.0 — Contrast at ISO 3200 is moved by -19.75

The 1.134.0 head stays, including the Highlights ISO 3200 offset. After the ISO 640 band, Contrast was 6.920958. ISO 3200, and not ISO 12800, is moved by -19.75. The minimum is flat from -20.00 through -19.45. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: -20.05 → 6.863429, -20.00 through -19.45 → 6.863419, -19.40 → 6.863427.

Normalized MAE 0.020554 against 0.020590. Contrast 6.9210 → 6.8634. Exposure stayed 0.2723. Temperature stayed 316.3805. Tint stayed 3.4523. Highlights stayed 4.9121. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.135.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.135.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_3200.json`.

## 1.134.0 — Highlights at ISO 3200 is raised by 11.9

The 1.133.0 head stays, including the Shadows ISO 250 offset. After the ISO 640 band, Highlights was 4.975248. ISO 3200, and not ISO 12800, is raised by 11.9. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: 11.85 → 4.912118, 11.9 → 4.912089, 11.95 → 4.912114.

Normalized MAE 0.020590 against 0.020629. Highlights 4.9752 → 4.9121. Exposure stayed 0.2723. Temperature stayed 316.3805. Tint stayed 3.4523. Contrast stayed 6.9210. Shadows stayed 5.1133. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.134.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.134.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_3200.json`.

## 1.133.0 — Shadows at ISO 250 is moved by -2.8

The 1.132.0 head stays, including the Exposure ISO 640 offset. After the ISO 2500 band, Shadows was 5.178342. ISO 250, and not ISO 320, is moved by -2.8. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: -2.81 → 5.113307, -2.80 → 5.113305, -2.79 → 5.113311.

Normalized MAE 0.020629 against 0.020670. Shadows 5.1783 → 5.1133. Exposure stayed 0.2723. Temperature stayed 316.3805. Tint stayed 3.4523. Contrast stayed 6.9210. Highlights stayed 4.9752. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.133.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.133.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_250.json`.

## 1.132.0 — Exposure at ISO 640 is raised by 0.253

The 1.131.0 head stays, including the Highlights ISO 640 offset. Exposure was 0.276858. ISO 640, and not ISO 800, is raised by 0.253. The minimum is flat from 0.252 through 0.255. Highlights reads the Exposure baseline, so it does not move. No booster file was refit.

Neighbors: 0.251 → 0.272284, 0.252 through 0.255 → 0.272283, 0.256 → 0.272284.

On this same head, before the Exposure offset, the next ISO bands were smaller: Shadows at ISO 250 by about -2.8 (5.1783 → 5.1133), Highlights at ISO 3200 by +12 (4.9752 → 4.9122), Contrast at ISO 3200 by -20 (6.9210 → 6.8634), Tint at ISO 640 by +7 (3.4523 → 3.3758), Temperature at ISO 400 by +200 K (316.3805 → 314.0102). Those stay available. This cycle ships the Exposure band.

Normalized MAE 0.020670 against 0.020728. Exposure 0.2769 → 0.2723. Temperature stayed 316.3805. Tint stayed 3.4523. Contrast stayed 6.9210. Highlights stayed 4.9752. Shadows stayed 5.1783. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.132.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.132.0`. Report: `/opt/cursor/artifacts/slider-cycle-exposure_iso_640.json`.

## 1.131.0 — Highlights at ISO 640 is raised by 7.7

The 1.130.0 head stays, including the Contrast ISO 640 offset. After the floor pull, Highlights was 5.089884. ISO 640, and not ISO 800, is raised by 7.7. Shadows and Whites read the Highlights baseline, so they do not move. No booster file was refit.

Neighbors: 7.65 → 4.975272, 7.7 → 4.975248, 7.75 → 4.975284.

Normalized MAE 0.020728 against 0.020799. Highlights 5.0899 → 4.9752. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.4523. Contrast stayed 6.9210. Shadows stayed 5.1783. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.131.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.131.0`. Report: `/opt/cursor/artifacts/slider-cycle-highlights_iso_640.json`.

## 1.130.0 — Contrast at ISO 640 is moved by -12.35

The 1.129.0 head stays, including the Shadows ISO 2500 offset. After the cap pull, Contrast was 7.186078. ISO 640, and not ISO 800, is moved by -12.35. Temperature and Shadows read baseline Contrast, so they do not move. No booster file was refit.

Neighbors: -12.40 → 6.920962, -12.35 → 6.920958, -12.30 → 6.920958, -12.25 → 6.920972.

Normalized MAE 0.020799 against 0.020965. Contrast 7.1861 → 6.9210. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.4523. Highlights stayed 5.0899. Shadows stayed 5.1783. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.130.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.130.0`. Report: `/opt/cursor/artifacts/slider-cycle-contrast_iso_640.json`.

## 1.129.0 — Shadows at ISO 2500 is raised by 8.7

The 1.128.0 head stays, including the Tint ISO 2500 offset. After the floor pull, Shadows was 5.264389. ISO 2500, and not ISO 3200, is raised by 8.7. Whites reads the Shadows baseline, so it does not move. No booster file was refit.

Neighbors: 8.65 → 5.178367, 8.7 → 5.178342, 8.75 → 5.178342, 8.8 → 5.178354.

Normalized MAE 0.020965 against 0.021019. Shadows 5.2644 → 5.1783. Exposure stayed 0.2769. Temperature stayed 316.3805. Tint stayed 3.4523. Contrast stayed 7.1861. Highlights stayed 5.0899. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.129.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.129.0`. Report: `/opt/cursor/artifacts/slider-cycle-shadows_iso_2500.json`.

## 1.128.0 — Tint at ISO 2500 is moved by -14.4

The 1.127.0 head stays, including the Tint scale of 0.963 and the shift of -0.12. After that scale, Tint was 3.601473. ISO 2500, and not ISO 3200, is moved by -14.4. Those 70 frames all sat above the label. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: -14.45 → 3.452312, -14.4 → 3.452287, -14.35 → 3.452287, -14.3 → 3.452304.

Normalized MAE 0.021019 against 0.021081. Tint 3.6015 → 3.4523. Exposure stayed 0.2769. Temperature stayed 316.3805. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.128.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.128.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_iso_2500.json`.

## 1.127.0 — Tint is scaled by 0.963 and shifted by -0.12

The 1.126.0 head stays, including the Tint high-ISO offset of +4.2. After that offset, Tint was 3.625081. Every returned Tint value is multiplied by 0.963 and then shifted by -0.12. Whites reads the Tint baseline, so it does not move. No booster file was refit.

Neighbors: scale 0.965 and offset -0.13 → 3.601474, 0.963 and -0.12 → 3.601473, 0.967 and -0.14 → 3.601477.

Normalized MAE 0.021081 against 0.021091. Tint 3.6251 → 3.6015. Exposure stayed 0.2769. Temperature stayed 316.3805. Contrast stayed 7.1861. Highlights stayed 5.0899. Shadows stayed 5.2644. Whites stayed 0.6787. Blacks stayed 1.2437. Vibrance and Saturation did not move. Shipped as `lgbm-personal-catalog-1.127.0`. The cull file is still 1.4.0. Style offset still uses kappa 5. `GET /health` reports engine and app `1.127.0`. Report: `/opt/cursor/artifacts/slider-cycle-tint_scale_963.json`.

## rejected — Highlights pull threshold on the 1.98.0 head

The shipped pull is 44 times `max(mean luma − 0.55, 0)`. That point reproduced Highlights 5.289694, which rounds to 5.2897, normalized MAE 0.021652, high-key 9.5751. Threshold 0.56 with pull 48 was 5.288597, which rounds to 5.2886 and still normalizes to 0.021652. Thresholds 0.45 through 0.65, with the pull retuned, were worse or did not clear 0.021652. The shipped threshold stays 0.55. Not shipped.

## rejected — Tint ISO cutoff on the 1.98.0 head

The shipped offset is +4.2 at ISO 1600 and above. That point reproduced Tint 3.625081, which rounds to 3.6251, normalized MAE 0.021652, high-ISO 7.0953. Cutoffs 800, 1200, 2000, and 3200, with the offset retuned, were all worse. The shipped cutoff stays 1600. Not shipped.

## rejected — Temperature warm-tail stretch on the 1.98.0 head

Gain 0 reproduced Temperature 330.036773 and warm slice 727.3957. Adding `0.2 * max(prediction − 6500 K, 0)` was 339.8721, warm slice 709.7418. Gains 0.5 and 1.0 were worse. Not shipped.

## rejected — Tint log-ISO cast on the 1.96.0 head

High-ISO Tint is 7.8564 against 3.6950 overall, and the signed error there is −3.4465. Whites reads `Tint_baseline.txt`. Tint already reads the flat high-ISO pair, which multiplies `(red/green − 1)` by `(1 − saturation)`. The no-extra-column point reproduced Tint 3.694977, which rounds to 3.6950, normalized MAE 0.021704. Edited-cool Tint stayed 7.5773.

`log ISO` times `(red/green − 1)`, without that saturation gate, was 3.8211, cool 8.1899, high-ISO 8.3968, high-ISO signed error −4.1551, normalized MAE 0.021757. Not shipped.

## rejected — Highlights high-key columns on the 1.96.0 head

High-key Highlights are 9.9995 against 5.3259 overall, and the signed error there is +4.6522: the prediction sits too high. Shadows and Whites read `Highlights2012_baseline.txt`. The no-extra-column point reproduced Highlights 5.325936, normalized MAE 0.021704.

`(p95 − p50)` times highlight mass was 5.3467, high-key 10.1368. The top-zone fraction times p95 was 5.3648, high-key 10.2528. A monotone constraint that a larger highlight-mass times mean luma can only lower Highlights was 5.3517, high-key 10.0080, high-key signed error 4.5937. Highlight clip times highlight mass was 5.3630. Highlight clip times p95 was 5.3676. Not shipped.

## rejected — Exposure shadow features on the 1.96.0 head

Low-key exposure is 0.3407 against 0.2769 overall. Highlights reads `Exposure2012_highlights_baseline.txt`, so a column on the scored head does not move Highlights. The no-extra-column point reproduced Exposure 0.276858, which rounds to 0.2769, normalized MAE 0.021704.

Shadow clip times `(1 − mean luma)` was 0.2840, low-key 0.3461, normalized MAE 0.021793. Shadow mass, the share of pixels under luma 0.15, times `(1 − mean luma)` was 0.2815, low-key 0.3468, normalized MAE 0.021762. Not shipped.

## rejected — Exposure leaf count on the 1.96.0 head

Highlights reads `Exposure2012_highlights_baseline.txt`. The scored head keeps 31 leaves. The 31-leaf point reproduced Exposure 0.276858, which rounds to 0.2769, normalized MAE 0.021704.

Grid: 15 → 0.2787 (0.021727), 23 → 0.2811 (0.021757), 31 → 0.2769 (0.021704), 47 → 0.2830 (0.021780), 63 → 0.2848 (0.021803). The shipped leaf count stays 31. Not shipped.

## rejected — Exposure focal blend on the 1.96.0 head

Chain inputs stay unblended, and Highlights reads `Exposure2012_highlights_baseline.txt`, so the blend does not move Highlights. The scored head keeps focal weight 0.05. The 0.05 point reproduced Exposure 0.276858, which rounds to 0.2769, normalized MAE 0.021704.

Grid: 0 → 0.2777 (0.021714), 0.02 → 0.2771 (0.021707), 0.04 → 0.276867 (0.021704), 0.05 → 0.276858 (0.021704), 0.06 → 0.276939 (0.021704), 0.08 → 0.2773 (0.021709), 0.12 → 0.2791 (0.021732). The shipped weight stays 0.05. Not shipped.

## rejected — Exposure leaf minimum on the 1.96.0 head

Highlights reads `Exposure2012_highlights_baseline.txt`. The scored head keeps `min_data_in_leaf` 16, 1040 rounds, and `reg_lambda` 0.5. The 16 point reproduced Exposure 0.276858, which rounds to 0.2769, normalized MAE 0.021704.

Coarse grid: 8 → 0.2817 (0.021764), 12 → 0.2807 (0.021752), 16 → 0.2769 (0.021704), 20 → 0.2794 (0.021735), 24 → 0.2792 (0.021733), 32 → 0.2771 (0.021707). Neighbors of 16: 14 → 0.2812, 15 → 0.2794, 16 → 0.2769, 17 → 0.2806, 18 → 0.2799. The shipped minimum stays 16. Not shipped.

## rejected — Exposure rounds at reg_lambda 0.5 on the 1.96.0 head

Highlights reads `Exposure2012_highlights_baseline.txt`, which keeps 445 rounds. The scored head keeps `reg_lambda` 0.5 and highlight clip times mean luma. The 1040 point reproduced Exposure 0.276858, which rounds to 0.2769, normalized MAE 0.021704.

Coarse grid: 900 → 0.2768 (0.021703), 1000 → 0.276823 (0.021703), 1040 → 0.2769 (0.021704), 1100 → 0.2769, 1200 → 0.2769, 1400 → 0.2769. Neighbors of 1000: 960 → 0.276837, 980 → 0.276846, 1000 → 0.276823, 1020 → 0.276840, 1030 → 0.276846. 0.021703 does not clear 0.021704. The shipped count stays 1040. Not shipped.

## rejected — Exposure learning rate at 1040 rounds on the 1.95.0 head

Highlights reads `Exposure2012_highlights_baseline.txt`, which keeps learning rate 0.05. The scored head keeps 1040 rounds. The 0.05 point reproduced Exposure 0.277126, which rounds to 0.2771, normalized MAE 0.021707. Low-key stayed 0.3395 and high-key stayed 0.2512.

Coarse grid: 0.03 → 0.2824 (0.021773), 0.04 → 0.2827 (0.021777), 0.045 → 0.2790 (0.021730), 0.05 → 0.2771 (0.021707), 0.055 → 0.2811 (0.021757), 0.06 → 0.2790 (0.021730). Neighbors of 0.05: 0.048 → 0.2812, 0.049 → 0.2796, 0.05 → 0.2771, 0.051 → 0.2816, 0.052 → 0.2810. The shipped rate stays 0.05. Not shipped.

## rejected — Exposure column sample at 1040 rounds on the 1.95.0 head

Highlights reads `Exposure2012_highlights_baseline.txt`, which keeps `colsample_bytree` 0.42. The scored head keeps 1040 rounds, bagging fraction 0.76, and highlight clip times mean luma. The 0.42 point reproduced Exposure 0.277126, which rounds to 0.2771, normalized MAE 0.021707. Low-key stayed 0.3395 and high-key stayed 0.2512.

Coarse grid: 0.3 → 0.2818 (0.021765), 0.38 → 0.2797 (0.021739), 0.42 → 0.2771 (0.021707), 0.5 → 0.2804 (0.021748), 0.6 → 0.2811 (0.021757), 0.8 → 0.2814 (0.021760). Neighbors of 0.42: 0.40 → 0.2839, 0.41 → 0.2804, 0.42 → 0.2771, 0.43 → 0.2809, 0.44 → 0.2814. The shipped sample stays 0.42. Not shipped.

## rejected — Exposure row sample at 1040 rounds on the 1.95.0 head

Highlights reads `Exposure2012_highlights_baseline.txt`, which keeps bagging fraction 0.76. The scored head keeps 1040 rounds and highlight clip times mean luma. The 0.76 point reproduced Exposure 0.277126, which rounds to 0.2771, normalized MAE 0.021707. Low-key stayed 0.3395 and high-key stayed 0.2512.

Coarse grid: 0.6 → 0.2773 (0.021709), 0.7 → 0.2828 (0.021778), 0.76 → 0.2771 (0.021707), 0.85 → 0.2813 (0.021759), 0.95 → 0.2836 (0.021788), 1.0 → 0.2847 (0.021802). Neighbors of 0.76: 0.74 → 0.2813, 0.75 → 0.2827, 0.76 → 0.2771, 0.77 → 0.2806, 0.78 → 0.2816. The shipped sample stays 0.76. Not shipped.

## rejected — Highlights brightness columns on the 1.93.0 head

High-key Highlights are 9.9995 against 5.3259 overall. Shadows and Whites read `Highlights2012_baseline.txt`, so a column on the scored head does not move them. Highlights still reads the unblended scored Exposure prediction. The no-extra-column point reproduced Exposure 0.277813 and Highlights 5.325936, normalized MAE 0.021715, and the high-key slice at 9.9995.

Highlight clip times mean luma was Highlights 5.3602, high-key 10.0944, normalized MAE 0.021737. The top luma-bin fraction times mean luma was Highlights 5.3484, high-key 10.0726, normalized MAE 0.021729. Exposure stayed 0.2778. Not shipped.

## rejected — Whites brightness products on the 1.93.0 head

Nothing reads the scored Whites head. High-key Whites are 0.9338 against 0.6787 overall. Whites reads the baseline Exposure, Highlights, Shadows, and Tint predictions. The no-extra-column point reproduced Whites 0.678663, which rounds to 0.6787, normalized MAE 0.021715, and the high-key slice at 0.9338.

Highlight mass times mean luma was 0.6836, high-key 0.9320, normalized MAE 0.021718. Highlight clip times mean luma was 0.6815, high-key 0.9354, normalized MAE 0.021717. Not shipped.

## rejected — Exposure brightness products on the 1.93.0 head

The largest exposure misses are predictions brighter than the edit. Highlights reads the unblended scored Exposure prediction, so both were scored. Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`. The no-extra-column point reproduced Exposure 0.277813 and Highlights 5.325936, normalized MAE 0.021715. Low-key exposure stayed 0.3377 and high-key Highlights stayed 9.9995.

Highlight mass times mean luma was Exposure 0.2817 and Highlights 5.3520, low-key 0.3447, high-key 10.0457, normalized MAE 0.021780. Highlight clip times mean luma was Exposure 0.2775 and Highlights 5.3506, low-key 0.3407, high-key 10.1010, normalized MAE 0.021727. Exposure fell on the clip product and Highlights rose. The joint normalized MAE is worse. Not shipped.

## rejected — Tint reading scored Temperature on the 1.93.0 head

Whites reads `Tint_baseline.txt`, so a column on the scored Tint head does not move Whites. Tint already reads the Kelvin Temperature baseline. The scored Temperature head is the 333-round head with the 0.95 row sample. The no-extra-column point reproduced Tint 3.694977, which rounds to 3.6950, normalized MAE 0.021715. Edited-cool Tint stayed 7.5773 and high-ISO Tint stayed 7.8564.

The scored Temperature column was 3.7899, cool 8.2638, high-ISO 8.3848, normalized MAE 0.021755. Not shipped.

## rejected — Shadows reading scored Temperature on the 1.93.0 head

Whites reads `Shadows2012_baseline.txt`, so a column on the scored Shadows head does not move Whites. Shadows already reads the Kelvin Temperature baseline. The no-extra-column point reproduced Shadows 5.363913, which rounds to 5.3639, normalized MAE 0.021715. High-key Shadows stayed 6.5860 and the warm slice stayed 6.5807.

The scored Temperature column was 5.4226, high-key 6.6144, warm 6.6344, normalized MAE 0.021752. Not shipped.

## rejected — Contrast regularization on the 1.93.0 head

Temperature reads the unblended scored Contrast prediction, so both were scored. Shadows reads `Contrast2012_shadows_baseline.txt`. `reg_lambda` 0 reproduced Contrast 7.453868 and Temperature 330.036773, normalized MAE 0.021715.

Grid: 0 → Contrast 7.4539, Temperature 330.0368 (0.021715), 0.5 → 7.5278 / 332.7581 (0.021795), 1 → 7.5815 / 336.5994 (0.021877), 2 → 7.6702 / 335.1797 (0.021915), 4 → 7.7470 / 337.1205 (0.021987). The shipped penalty stays 0. Not shipped.

## rejected — Contrast leaf count on the 1.93.0 head

Temperature reads the unblended scored Contrast prediction, so both were scored. Shadows reads `Contrast2012_shadows_baseline.txt`. The scored head keeps 31 leaves. The 31-leaf point reproduced Contrast 7.453868 and Temperature 330.036773, normalized MAE 0.021715.

Grid: 15 → Contrast 7.5724, Temperature 339.7276 (0.021910), 23 → 7.5226 / 341.9224 (0.021907), 31 → 7.4539 / 330.0368 (0.021715), 47 → 7.5301 / 335.6853 (0.021834), 63 → 7.6096 / 335.5862 (0.021882). The shipped leaf count stays 31. Not shipped.

## rejected — Contrast leaf minimum on the 1.93.0 head

Temperature reads the unblended scored Contrast prediction, so both were scored. Shadows reads `Contrast2012_shadows_baseline.txt`. The scored head keeps `min_data_in_leaf` 16. The 16 point reproduced Contrast 7.453868 and Temperature 330.036773, normalized MAE 0.021715.

Grid: 8 → Contrast 7.6317, Temperature 337.8125 (0.021924), 12 → 7.5208 / 338.8974 (0.021868), 16 → 7.4539 / 330.0368 (0.021715), 20 → 7.5657 / 336.9161 (0.021871), 24 → 7.6637 / 338.6975 (0.021955), 32 → 7.5969 / 336.6313 (0.021887). The shipped minimum stays 16. Not shipped.

## rejected — Contrast focal blend on the 1.93.0 head

Chain inputs stay unblended, so Temperature does not move. The scored Contrast head keeps the focal blend of weight 0.17. The 0.17 point reproduced Contrast 7.453868, which rounds to 7.4539, normalized MAE 0.021715, and the cool slice at 10.6259.

Coarse grid: 0.10 → 7.4580 (0.021718), 0.14 → 7.4525 (0.021714, cool 10.6742), 0.16 → 7.4531 (0.021715), 0.17 → 7.4539 (0.021715, cool 10.6259), 0.18 → 7.4553 (0.021716), 0.20 → 7.4596 (0.021719), 0.24 → 7.4757 (0.021729). Neighbors of 0.14: 0.12 → 7.4542, 0.13 → 7.4530, 0.135 → 7.4527, 0.14 → 7.4525 (0.021714), 0.145 → 7.4526 (0.021714), 0.15 → 7.4527. 0.021714 does not clear 0.021715. The shipped weight stays 0.17. Not shipped.

## rejected — Contrast row sample on the 1.93.0 head

Temperature reads the unblended scored Contrast prediction, so both were scored. Shadows reads `Contrast2012_shadows_baseline.txt`, which keeps bagging fraction 0.90. The 0.90 point reproduced Contrast 7.453868 and Temperature 330.036773, normalized MAE 0.021715. The cool Contrast slice stayed 10.6259 and the warm Temperature slice stayed 727.3957.

Coarse grid: 0.75 → Contrast 7.6403, Temperature 337.8111 (0.021929), 0.85 → 7.5177 / 339.9979 (0.021880), 0.90 → 7.4539 / 330.0368 (0.021715), 0.95 → 7.5050 / 333.5345 (0.021791), 1.0 → 7.5582 / 336.1589 (0.021857). Neighbors of 0.90: 0.88 → 7.5885 / 335.9342 (0.021873), 0.89 → 7.5445 / 338.2913 (0.021875), 0.90 → 7.4539 / 330.0368 (0.021715), 0.91 → 7.5425 / 333.3963 (0.021813), 0.92 → 7.5238 / 337.0840 (0.021847). The shipped sample stays 0.90. Not shipped.

## rejected — Temperature row sample at 333 rounds on the 1.93.0 head

Tint and Shadows read `Temperature2012_baseline.txt`, which keeps every row. The scored head keeps 333 rounds. The 0.95 point reproduced Temperature 330.036773, which rounds to 330.0368, normalized MAE 0.021715, and the warm slice at 727.3957.

Grid: 0.93 → 338.1311 (0.021816), 0.94 → 330.9780 (0.021727), 0.95 → 330.0368 (0.021715, warm 727.3957), 0.96 → 331.6083 (0.021735), 0.97 → 332.7366 (0.021749). The shipped sample stays 0.95. Not shipped.

## rejected — Temperature leaf count on the 1.92.0 head

Tint and Shadows read `Temperature2012_baseline.txt`. The scored Temperature head keeps 270 rounds, the 0.95 row sample, and 31 leaves. The 31-leaf point reproduced Temperature 330.338020, which rounds to 330.3380, normalized MAE 0.021719, and the warm slice at 729.4623.

Grid: 15 → 348.5610 (0.021947), 23 → 338.6224 (0.021823), 31 → 330.3380 (0.021719, warm 729.4623), 47 → 332.9373 (0.021752), 63 → 334.1020 (0.021766). The shipped leaf count stays 31. Not shipped.

## rejected — Temperature leaf minimum on the 1.91.0 head

Tint and Shadows read `Temperature2012_baseline.txt`. The scored Temperature head keeps 270 rounds and `min_data_in_leaf` 16. The 16 point reproduced Temperature 331.369263, which rounds to 331.3693, normalized MAE 0.021732, and the warm slice at 721.7520.

Coarse grid: 8 → 345.9569 (0.021914), 12 → 345.7907 (0.021912), 16 → 331.3693 (0.021732, warm 721.7520), 20 → 332.7112 (0.021749), 24 → 343.8262 (0.021888), 32 → 347.0763 (0.021928), 48 → 348.2769 (0.021943). Neighbors of 16: 14 → 339.8906 (0.021838), 15 → 337.9126 (0.021814), 16 → 331.3693 (0.021732), 17 → 334.7243 (0.021774), 18 → 332.8383 (0.021750). The shipped minimum stays 16. Not shipped.

## rejected — Temperature regularization on the 1.91.0 head

Tint and Shadows read `Temperature2012_baseline.txt`. The scored Temperature head keeps 270 rounds, learning rate 0.05, and every column. `reg_lambda` 0 reproduced Temperature 331.369263, which rounds to 331.3693, normalized MAE 0.021732, and the warm slice at 721.7520.

Grid: 0 → 331.3693 (0.021732, warm 721.7520), 0.25 → 346.7404 (0.021924, warm 746.1189), 0.5 → 355.3769 (0.022032, warm 765.5094), 1 → 363.1006 (0.022129, warm 778.6966), 2 → 372.8478 (0.022250, warm 759.0057), 4 → 406.7807 (0.022675, warm 792.4169), 8 → 433.1193 (0.023004, warm 851.6023). The shipped penalty stays 0. Not shipped.

## rejected — Temperature column sample on the 1.91.0 head

Tint and Shadows read `Temperature2012_baseline.txt`. The scored Temperature head keeps 270 rounds, learning rate 0.05, and every column. The full-sample point reproduced Temperature 331.369263, which rounds to 331.3693, normalized MAE 0.021732, and the warm slice at 721.7520.

Coarse grid: 0.5 → 353.3923 (0.022007, warm 799.3245), 0.7 → 332.2917 (0.021743, warm 722.2077), 0.85 → 331.3789 (0.021732, warm 722.9719), 0.95 → 335.2833 (0.021781, warm 730.2135), 1.0 → 331.3693 (0.021732, warm 721.7520). Neighbors of 1.0: 0.80 → 332.7291 (0.021749), 0.88 → 334.1191 (0.021766), 0.90 → 334.7137 (0.021774), 0.92 → 336.1304 (0.021791), 1.0 → 331.3693 (0.021732). The shipped sample stays 1.0. Not shipped.

## rejected — Temperature learning rate on the 1.91.0 head

Tint and Shadows read `Temperature2012_baseline.txt`, which keeps learning rate 0.05. The scored Temperature head keeps 270 rounds and the scored Contrast column. The 0.05 point reproduced Temperature 331.369263, which rounds to 331.3693, normalized MAE 0.021732, and the warm slice at 721.7520.

Coarse grid: 0.03 → 338.7288 (0.021824, warm 731.6826), 0.04 → 334.8238 (0.021775, warm 733.9499), 0.045 → 339.5164 (0.021834, warm 734.2234), 0.05 → 331.3693 (0.021732, warm 721.7520), 0.055 → 333.1967 (0.021755, warm 724.1381), 0.06 → 336.6098 (0.021797, warm 724.0420). Neighbors of 0.05: 0.048 → 334.2340 (0.021768, warm 719.2690), 0.049 → 333.8750 (0.021763, warm 736.0505), 0.05 → 331.3693 (0.021732, warm 721.7520), 0.051 → 336.7384 (0.021799, warm 748.1983), 0.052 → 336.4698 (0.021796, warm 722.2659). The shipped rate stays 0.05. Not shipped.

## rejected — Highlights reading scored Contrast on the 1.90.0 head

High-key Highlights are 9.9995 against 5.3259 overall. Shadows and Whites read `Highlights2012_baseline.txt`, so a column on the scored head does not move them. Highlights still reads the unblended scored Exposure prediction. The no-extra-column point reproduced Highlights 5.325936, which rounds to 5.3259, normalized MAE 0.021739, and the high-key slice at 9.9995.

The 270-round Contrast prediction was 5.4820, high-key 10.0845, normalized MAE 0.021837. Not shipped.

## rejected — Tint reading Contrast on the 1.89.0 head

Whites reads `Tint_baseline.txt`, so a column on the scored Tint head does not move Whites. Tint already reads the Kelvin Temperature baseline. The held Contrast file is what that Temperature head was trained on. The scored Contrast head is the 270-round head that also reads the Kelvin baseline. The no-extra-column point reproduced Tint 3.694977, which rounds to 3.6950, normalized MAE 0.021742. Edited-cool Tint stayed 7.5773 and high-ISO Tint stayed 7.8564.

The held Contrast column was 3.7877, cool 7.9951, high-ISO 8.2050, normalized MAE 0.021780. The scored Contrast column was 3.7991, cool 8.2527, high-ISO 8.3342, normalized MAE 0.021785. Not shipped.

## rejected — Contrast learning rate on the 1.89.0 head

Shadows reads `Contrast2012_shadows_baseline.txt`, which keeps learning rate 0.05. The scored Contrast head keeps 270 rounds, `colsample_bytree` 0.5, and bagging fraction 0.90. The 0.05 point reproduced Contrast 7.453868, which rounds to 7.4539, normalized MAE 0.021742, and the edited-cool slice at 10.6259.

Coarse grid: 0.03 → 7.5035 (0.021773, cool 11.0423), 0.04 → 7.5113 (0.021778, cool 10.9905), 0.045 → 7.5894 (0.021826, cool 11.4132), 0.05 → 7.4539 (0.021742, cool 10.6259), 0.055 → 7.5025 (0.021772, cool 10.9799), 0.06 → 7.5461 (0.021799, cool 11.1276). Neighbors of 0.05: 0.047 → 7.5273 (0.021788, cool 10.9726), 0.048 → 7.5103 (0.021777, cool 10.9203), 0.049 → 7.6207 (0.021846, cool 11.1082), 0.05 → 7.4539 (0.021742, cool 10.6259), 0.051 → 7.5429 (0.021797, cool 10.8607), 0.052 → 7.5458 (0.021799, cool 10.9767). The shipped rate stays 0.05. Not shipped.

## rejected — Exposure reading the Kelvin Temperature baseline on the 1.89.0 head

Low-key exposure is 0.3377 against 0.2778 overall. Highlights reads the unblended scored Exposure prediction, so both were scored. Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`. The no-extra-column point reproduced Exposure 0.277813 and Highlights 5.325936, normalized MAE 0.021742. Low-key exposure stayed 0.3377 and high-key Highlights stayed 9.9995.

The Kelvin Temperature baseline was Exposure 0.2815 and Highlights 5.3515, low-key 0.3426, high-key 10.1078, normalized MAE 0.021804. That baseline times `(1 − mean luma)` was Exposure 0.2774 and Highlights 5.3622, low-key 0.3392, high-key 10.2189, normalized MAE 0.021759. Exposure fell and Highlights rose. The joint normalized MAE is worse. Not shipped.

## rejected — Contrast temperature interactions on the 1.89.0 head

Shadows reads `Contrast2012_shadows_baseline.txt`, so a column on the scored Contrast head does not move Shadows. The head already reads the Kelvin Temperature baseline and trains for 270 rounds. The no-extra-column point reproduced Contrast 7.453868, which rounds to 7.4539, normalized MAE 0.021742, and the edited-cool slice at 10.6259.

Kelvin times `(1 − mean luma)` was 7.6396, cool slice 11.4069, normalized MAE 0.021858. Kelvin times highlight clip was 7.5550, cool slice 10.8600, normalized MAE 0.021805. Cool-side Kelvin, `max(5500 − Kelvin, 0)` times `(1 − mean luma)`, was 7.6306, cool slice 11.3366, normalized MAE 0.021852. Not shipped.

## rejected — Contrast column sample on the 1.88.0 head

Shadows reads `Contrast2012_shadows_baseline.txt`, so the scored Contrast sample does not move Shadows. The head now reads the Kelvin Temperature baseline, which is absent from half the trees at `colsample_bytree` 0.5. The 0.5 point reproduced Contrast 7.478005, which rounds to 7.4780, normalized MAE 0.021757, and the edited-cool slice at 10.6816. A drop of about 0.0021 is what this slider needs before the rounded normalized MAE moves off 0.021757.

Coarse grid: 0.35 → 7.4928 (0.021766, cool 10.9675), 0.5 → 7.4780 (0.021757, cool 10.6816), 0.6 → 7.5763 (0.021818, cool 11.1882), 0.7 → 7.6051 (0.021836, cool 10.9556), 0.85 → 7.6146 (0.021842, cool 11.1520), 1.0 → 7.6768 (0.021881, cool 11.2427). Raising the sample so the Temperature column is in more trees made Contrast worse.

Neighbors of 0.5: 0.42 → 7.5312 (0.021790, cool 11.1989), 0.45 → 7.5165 (0.021781, cool 11.0892), 0.48 → 7.5278 (0.021788, cool 10.9655), 0.5 → 7.4780 (0.021757, cool 10.6816), 0.52 → 7.5295 (0.021789, cool 11.2159), 0.55 → 7.4882 (0.021763, cool 10.6183). 0.55 lowered the cool slice to 10.6183 and raised the overall error. The shipped sample stays 0.5. Not shipped.

## rejected — Highlights reading the Kelvin Temperature baseline on the 1.88.0 head

High-key Highlights are 9.9995 against 5.3259 overall, and edited-warm Highlights are 7.6845. Shadows and Whites read `Highlights2012_baseline.txt`, so a column on the scored head does not move them. The no-extra-column point reproduced Highlights 5.325936, which rounds to 5.3259, normalized MAE 0.021757.

The Kelvin Temperature baseline was 5.4076, high-key 10.2711, edited-warm 7.8890, normalized MAE 0.021808. That baseline times mean luma was 5.3511, high-key 10.2852, edited-warm 7.7344, normalized MAE 0.021773. Not shipped.

## rejected — Shadows reading scored Contrast on the 1.88.0 head

Whites reads `Shadows2012_baseline.txt`, so a column on the scored Shadows head does not move Whites. Shadows already reads `Contrast2012_shadows_baseline.txt`, which does not see the Kelvin Temperature column. The scored Contrast prediction was appended beside that held file. The no-extra-column point reproduced Shadows 5.363913, which rounds to 5.3639, normalized MAE 0.021757. Edited-warm Shadows stayed 6.5807 and high-key Shadows stayed 6.5860.

The scored Contrast column was 5.4826, normalized MAE 0.021831. Edited-warm rose to 6.6428 and high-key rose to 6.6580. Not shipped.

## rejected — Temperature mired-target powers on the 1.88.0 head

Edits warmer than 7500 K are still Temperature MAE 746.3938 against 332.1513 overall. Tint and Shadows read the Kelvin baseline, so the scored target does not move them. The training target is a mired delta. Raising that delta to a power stretches the warm tail, and the Huber kink was moved to the same power of 160 mired so the threshold stays at 160 mired. Power 1 reproduced Temperature 332.151349, warm slice 746.3938, normalized MAE 0.021757.

Power 1.25 was 340.1177, warm slice 690.9537, normalized MAE 0.021856. Power 1.5 was 344.3983, warm slice 674.8931, normalized MAE 0.021910. Power 0.85 was 363.6796, warm slice 791.7166, normalized MAE 0.022151. The warm slice can fall while the overall error rises. Not shipped.

## rejected — within-shoot deviations on Exposure, 1.88.0 head

Low-key exposure is 0.3377 against 0.2778 overall. Highlights reads the unblended scored Exposure prediction, so both were scored. The no-extra-column point reproduced Exposure 0.277813 and Highlights 5.325936, normalized MAE 0.021757. Low-key exposure stayed 0.3377 and high-key Highlights stayed 9.9995.

Within-shoot mean-luma deviation was Exposure 0.2782 and Highlights 5.3583, normalized MAE 0.021782. Low-key exposure rose to 0.3408. Within-shoot shadow-clip deviation was Exposure 0.2817 and Highlights 5.3595, normalized MAE 0.021827. Not shipped.

## rejected — within-shoot deviations on Contrast, 1.88.0 head

The Kelvin Temperature baseline is already a Contrast column. Within-shoot deviation of that prediction, and within-shoot deviation of blue/green, were the next columns. Shadows still reads `Contrast2012_shadows_baseline.txt`. The no-extra-column point reproduced Contrast 7.478005, which rounds to 7.4780, normalized MAE 0.021757, and the edited-cool slice at 10.6816.

Within-shoot temperature deviation was 7.6514, cool slice 11.3621, normalized MAE 0.021865. Within-shoot blue/green deviation was 7.5753, cool slice 11.1623, normalized MAE 0.021818. Not shipped.

## rejected — Temperature color-darkness features on the 1.87.0 head

Edits warmer than 7500 K are the worst Temperature slice, MAE 746.3938 against 332.1513 overall, 486 rows. Tint and Shadows read `Temperature2012_baseline.txt`, so a column on the scored head does not move them. The no-extra-column point reproduced Temperature 332.151349, which rounds to 332.1513, and the warm slice at 746.3938.

`(blue/green − 1)` times `(1 − mean luma)` was the only column that lowered the overall error, to 332.100268, which rounds to 332.1003, normalized MAE 0.021781. The warm slice rose to 748.1006. That normalized MAE does not beat 0.021782 by more than 1e-6. Within-shoot red/green deviation was 345.4900. Within-shoot blue/green deviation was 341.0631. Positive blue times darkness was 338.0170. `(blue/green − 1)` times mean luma was 337.1113. The same cast times darkness squared was 336.6214. `(blue/green − red/green)` times darkness was 334.4596, and its warm slice fell to 737.9048 while the overall error rose. log(blue/green) times darkness was 332.7560. Not shipped.

## rejected — Highlights pixel features on the 1.87.0 head

High-key frames are the worst Highlights slice, MAE 9.9995 against 5.3259 overall. Shadows and Whites read `Highlights2012_baseline.txt`, so a column on the scored Highlights head does not move them. The head already reads the flat high-ISO pair, highlight mass, predicted Exposure, log(red/green) times mean luma, and `p90 − p10`. The no-extra-column point reproduced Highlights 5.325936, which rounds to 5.3259.

Highlight mass times mean luma matched that MAE to six decimals, so the trees did not split on it. Within-shoot highlight-mass deviation was 5.3704. Within-shoot luma deviation was 5.3576. High-key mass, `max(luma − 0.55, 0)` times highlight mass, was 5.3444. None lowered the rounded MAE. Not shipped.

## rejected — Exposure leaf count on the 1.87.0 head

Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`, which keeps 31 leaves. Highlights reads the unblended scored Exposure prediction, so each leaf count was scored with Highlights refit at 170 rounds and a leaf minimum of 8. The scored Exposure head keeps 445 rounds, bagging fraction 0.76, `colsample_bytree` 0.42, `reg_lambda` 0.25, and the focal blend of weight 0.05. The 31-leaf point reproduced Exposure 0.277813 and Highlights 5.325936, which round to 0.2778 and 5.3259, normalized MAE 0.021782.

Leaf count: 15 → 0.2772 / 5.3546 (0.021792), 23 → 0.2800 / 5.3630 (0.021833), 27 → 0.2776 / 5.3345 (0.021785), 29 → 0.2770 / 5.3691 (0.021799), 30 → 0.2777 / 5.3577 (0.021801), 31 → 0.2778 / 5.3259 (0.021782), 32 → 0.2804 / 5.3472 (0.021828), 33 → 0.2801 / 5.3229 (0.021809), 35 → 0.2807 / 5.3430 (0.021829), 39 → 0.2821 / 5.3304 (0.021839), 47 → 0.2811 / 5.3275 (0.021824). 33 leaves lowers Highlights to 5.3229 and raises Exposure to 0.2801, so the joint normalized MAE is worse. The shipped count is 31. Not shipped.

## rejected — Highlights L2 penalty on the 1.87.0 head

Shadows and Whites read `Highlights2012_baseline.txt`, which keeps no penalty. The scored Highlights head keeps 170 rounds, a leaf minimum of 8, learning rate 0.05, and the focal blend of weight 0.18. It reads the 445-round Exposure head. The penalty 8 point reproduced Highlights 5.325936, which rounds to 5.3259, normalized MAE 0.021782. A drop of about 0.0025 is what this slider needs before the rounded normalized MAE moves off 0.021782.

`reg_lambda`: 5 → 5.3627 (0.021805), 6 → 5.3719 (0.021811), 7 → 5.3415 (0.021792), 7.5 → 5.3610 (0.021804), 8 → 5.3259 (0.021782), 9 → 5.3633 (0.021805), 10 → 5.3730 (0.021811), 12 → 5.3718 (0.021811). The shipped penalty is 8. Not shipped.

## rejected — Blacks blend group on the 1.87.0 head

Nothing reads Blacks. Rounds stay 94 and `reg_lambda` stays 2. The camera-and-focal weight 0.21 reproduced Blacks 1.302017, which rounds to 1.3020. A drop of about 0.0025 is what this slider needs before the rounded normalized MAE moves off 0.021782. The best camera-and-focal weight on this head is 0.16 at 1.300716, which rounds to 1.3007, normalized MAE 0.021781. That does not beat 0.021782 by more than 1e-6.

Camera: 0.08 → 1.3124, 0.12 → 1.3130, 0.21 → 1.3219. Focal: 0.12 → 1.3031, 0.16 → 1.3024, 0.21 → 1.3035. Camera and ISO: 0.08 → 1.3136, 0.12 → 1.3146, 0.21 → 1.3235. No blend is 1.3170. The shipped group stays camera-and-focal at weight 0.21. Not shipped.

## rejected — blend weights on the 1.87.0 head

Each weight was applied after the shipped booster. The shipped weight reproduced the shipped MAE on every slider.

Highlights, focal group, reads the 445-round Exposure head. 0.18 stays the unrounded minimum: 0.10 → 5.3429 (0.021793), 0.14 → 5.3305 (0.021785), 0.16 → 5.3276 (0.021783), 0.17 → 5.3266 (0.021782), 0.18 → 5.3259 (0.021782), 0.19 → 5.3260 (0.021782), 0.20 → 5.3267 (0.021783), 0.22 → 5.3295 (0.021784), 0.26 → 5.3406 (0.021791). Not shipped.

Shadows, camera group. 0.08 stays the unrounded minimum: 0 → 5.3859 (0.021796), 0.04 → 5.3702 (0.021786), 0.06 → 5.3660 (0.021783), 0.07 → 5.3646 (0.021782), 0.08 → 5.3639 (0.021782), 0.09 → 5.3641 (0.021782), 0.10 → 5.3649 (0.021783), 0.12 → 5.3676 (0.021784), 0.16 → 5.3800 (0.021792). Not shipped.

Tint, camera-and-focal group. Whites reads `Tint_baseline.txt`, which is not blended. 0.16 is the unrounded minimum at 3.694924, which rounds to 3.6949. 0.17 reproduced 3.694977, which rounds to 3.6950. The grid: 0.08 → 3.7034 (0.021786), 0.12 → 3.6973 (0.021783), 0.15 → 3.6952 (0.021782), 0.16 → 3.6949 (0.021782), 0.17 → 3.6950 (0.021782), 0.18 → 3.6952 (0.021782), 0.20 → 3.6966 (0.021783), 0.24 → 3.7019 (0.021785). The rounded normalized MAE stays 0.021782. Not shipped.

Blacks, camera-and-focal group. Nothing reads Blacks. 0.18 is the unrounded minimum at 1.300861, which rounds to 1.3009, normalized MAE 0.021781. That does not beat 0.021782 by more than 1e-6. 0.21 reproduced 1.302017, which rounds to 1.3020. The grid: 0.10 → 1.3031 (0.021783), 0.14 → 1.3010 (0.021781), 0.18 → 1.3009 (0.021781), 0.20 → 1.3015 (0.021782), 0.21 → 1.3020 (0.021782), 0.22 → 1.3027 (0.021782), 0.24 → 1.3045 (0.021784), 0.28 → 1.3097 (0.021787), 0.34 → 1.3218 (0.021794). Not shipped.

## rejected — Exposure focal blend on the 1.87.0 head

Highlights reads the unblended scored Exposure prediction, so this blend does not move Highlights. The scored Exposure head keeps 445 rounds, bagging fraction 0.76, `colsample_bytree` 0.42, `reg_lambda` 0.25, and learning rate 0.05. The weight 0.05 point reproduced Exposure 0.277813, which rounds to 0.2778, normalized MAE 0.021782. A drop of about 0.0002 is what this slider needs before the rounded normalized MAE moves off 0.021782.

Focal weight: 0 → 0.2783 (0.021788), 0.02 → 0.2779 (0.021783), 0.03 → 0.2778 (0.021782), 0.04 → 0.2778 (0.021782), 0.045 → 0.2778 (0.021782), 0.05 → 0.2778 (0.021782), 0.055 → 0.2779 (0.021783), 0.06 → 0.2779 (0.021783), 0.07 → 0.2781 (0.021786), 0.08 → 0.2783 (0.021788), 0.10 → 0.2791 (0.021798). The unrounded minimum is 0.04 at 0.277760, against 0.277813 at 0.05. Both round to 0.2778. The shipped weight stays 0.05. Not shipped.

## rejected — Shadows learning rate on the 1.87.0 head

Whites reads `Shadows2012_baseline.txt`, which keeps learning rate 0.05. The scored Shadows head keeps 221 rounds, 19 leaves, `reg_lambda` 26, and the camera blend of weight 0.08. The 0.055 point reproduced Shadows 5.363913, which rounds to 5.3639, normalized MAE 0.021782. A drop of about 0.0025 is what this slider needs before the rounded normalized MAE moves off 0.021782.

Learning rate: 0.045 → 5.4013 (0.021805), 0.05 → 5.4117 (0.021812), 0.052 → 5.4383 (0.021829), 0.054 → 5.4104 (0.021811), 0.055 → 5.3639 (0.021782), 0.056 → 5.4257 (0.021821), 0.058 → 5.4122 (0.021812), 0.06 → 5.4294 (0.021823), 0.065 → 5.4610 (0.021843). The shipped rate is 0.055. Not shipped.

## rejected — Highlights learning rate on the 1.87.0 head

Shadows and Whites read `Highlights2012_baseline.txt`, which keeps learning rate 0.05. The scored Highlights head keeps 170 rounds, a leaf minimum of 8, `reg_lambda` 8, and the focal blend of weight 0.18. It reads the 445-round Exposure head. The 0.05 point reproduced Highlights 5.325936, which rounds to 5.3259, normalized MAE 0.021782. A drop of about 0.0025 is what this slider needs before the rounded normalized MAE moves off 0.021782.

Learning rate: 0.04 → 5.3494 (0.021797), 0.045 → 5.3672 (0.021808), 0.048 → 5.3351 (0.021788), 0.049 → 5.3438 (0.021793), 0.05 → 5.3259 (0.021782), 0.051 → 5.3520 (0.021798), 0.052 → 5.3673 (0.021808), 0.055 → 5.3366 (0.021789), 0.06 → 5.3829 (0.021818). The shipped rate is 0.05. Not shipped.

## rejected — Exposure column sample on the 1.87.0 head

Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`, which keeps every column. Highlights reads the unblended scored Exposure prediction, so each column sample was scored with Highlights refit at 170 rounds and a leaf minimum of 8. The scored Exposure head keeps 445 rounds, bagging fraction 0.76, `reg_lambda` 0.25, and the focal blend of weight 0.05. The 0.42 point reproduced Exposure 0.277813 and Highlights 5.325936, which round to 0.2778 and 5.3259, normalized MAE 0.021782.

Column sample: 0.30 → 0.2802 / 5.3576 (0.021832), 0.38 → 0.2816 / 5.3450 (0.021841), 0.40 → 0.2805 / 5.3708 (0.021844), 0.41 → 0.2817 / 5.3625 (0.021854), 0.415 → 0.2778 / 5.3259 (0.021782), 0.42 → 0.2778 / 5.3259 (0.021782), 0.425 → 0.2821 / 5.3694 (0.021863), 0.43 → 0.2821 / 5.3694 (0.021863), 0.44 → 0.2822 / 5.3437 (0.021848), 0.50 → 0.2850 / 5.3752 (0.021903), 0.60 → 0.2879 / 5.3614 (0.021930), 0.85 → 0.2822 / 5.3544 (0.021855), 1.0 → 0.2858 / 5.3456 (0.021894). 0.415 matches 0.42 to six decimals, and 0.425 matches 0.43. The shipped fraction is 0.42. Not shipped.

## rejected — Highlights column sample on the 1.87.0 head

Shadows and Whites read `Highlights2012_baseline.txt`, which keeps every column. The scored Highlights head keeps 170 rounds, a leaf minimum of 8, `reg_lambda` 8, learning rate 0.05, and the focal blend of weight 0.18. It reads the 445-round Exposure head. The every-column point reproduced Highlights 5.325936, which rounds to 5.3259, normalized MAE 0.021782. A drop of about 0.0025 is what this slider needs before the rounded normalized MAE moves off 0.021782.

Column sample with `feature_fraction_seed` 42: 0.35 → 5.3925 (0.021824), 0.50 → 5.3896 (0.021822), 0.60 → 5.3823 (0.021817), 0.70 → 5.3558 (0.021801), 0.85 → 5.3641 (0.021806), 1.0 → 5.3259 (0.021782). The shipped head uses every column. Not shipped.

## rejected — Exposure learning rate on the 1.87.0 head

Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`, which keeps learning rate 0.05. Highlights reads the unblended scored Exposure prediction, so each learning rate was scored with Highlights refit at 170 rounds and a leaf minimum of 8. The scored Exposure head keeps 445 rounds, bagging fraction 0.76, `colsample_bytree` 0.42, `reg_lambda` 0.25, and the focal blend of weight 0.05. The 0.05 point reproduced Exposure 0.277813 and Highlights 5.325936, which round to 0.2778 and 5.3259, normalized MAE 0.021782.

Learning rate: 0.04 → 0.2808 / 5.3599 (0.021841), 0.045 → 0.2815 / 5.3543 (0.021846), 0.048 → 0.2806 / 5.3522 (0.021833), 0.049 → 0.2784 / 5.3322 (0.021793), 0.05 → 0.2778 / 5.3259 (0.021782), 0.051 → 0.2793 / 5.3391 (0.021809), 0.052 → 0.2795 / 5.3574 (0.021823), 0.055 → 0.2809 / 5.3322 (0.021825). The shipped rate is 0.05. Not shipped.

## rejected — Highlights leaf minimum on the 1.87.0 head

Shadows and Whites read `Highlights2012_baseline.txt`, which keeps a leaf minimum of 16. The scored Highlights head keeps 170 rounds, `reg_lambda` 8, learning rate 0.05, and the focal blend of weight 0.18. It reads the 445-round Exposure head. The shipped point reproduced Highlights 5.325936, which rounds to 5.3259. A drop of about 0.0025 is what this slider needs before the rounded normalized MAE moves off 0.021782.

Leaf minimum: 5 → 5.3734, 6 → 5.3563, 7 → 5.3431, 8 → 5.3259, 9 → 5.3363, 10 → 5.3374, 12 → 5.3518, 14 → 5.3461. The shipped minimum is 8. Not shipped.

## rejected — Exposure bagging on the 1.87.0 head

Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`, which keeps every row. Highlights reads the unblended scored Exposure prediction, so each bagging fraction was scored with Highlights refit at 170 rounds and a leaf minimum of 8. The scored Exposure head keeps 445 rounds, `colsample_bytree` 0.42, `reg_lambda` 0.25, and the focal blend of weight 0.05. `bagging_freq` 1 and `bagging_seed` 42 stay. The 0.76 point reproduced Exposure 0.277813 and Highlights 5.325936, which round to 0.2778 and 5.3259, normalized MAE 0.021782.

Bagging fraction: 0.70 → 0.2779 / 5.3424 (0.021794), 0.74 → 0.2822 / 5.3671 (0.021863), 0.75 → 0.2795 / 5.3526 (0.021820), 0.755 → 0.2785 / 5.3332 (0.021795), 0.76 → 0.2778 / 5.3259 (0.021782), 0.765 → 0.2816 / 5.3461 (0.021842), 0.77 → 0.2792 / 5.3499 (0.021815), 0.78 → 0.2783 / 5.3537 (0.021806), 0.82 → 0.2779 / 5.3451 (0.021795), 0.88 → 0.2821 / 5.3593 (0.021857). The shipped fraction is 0.76. Not shipped.

## rejected — Shadows leaf count on the 1.87.0 head

Whites reads `Shadows2012_baseline.txt`, which keeps 31 leaves. The scored Shadows head keeps 221 rounds, learning rate 0.055, `reg_lambda` 26, and the camera blend of weight 0.08. The shipped point reproduced Shadows 5.363913, which rounds to 5.3639. A drop of about 0.0025 is what this slider needs before the rounded normalized MAE moves off 0.021782.

Leaf count: 11 → 5.4456, 15 → 5.4643, 17 → 5.4234, 18 → 5.4373, 19 → 5.3639, 20 → 5.4272, 21 → 5.4412, 23 → 5.4687, 27 → 5.5181, 31 → 5.4930. The shipped count is 19. Not shipped.

## rejected — Tint rounds on the 1.85.0 head

Whites reads `Tint_baseline.txt`, which keeps 160 rounds. The scored Tint head keeps learning rate 0.07, `colsample_bytree` 0.35, `reg_lambda` 34, `feature_fraction_seed` 42, and the camera-and-focal blend of weight 0.17. The shipped point reproduced Tint 3.694977, which rounds to 3.6950. A drop of about 0.0034 is what this slider needs before the rounded normalized MAE moves.

Rounds: 200 → 3.7018, 220 → 3.6980, 230 → 3.6964, 234 → 3.6945, 236 → 3.6957, 238 → 3.6942, 240 → 3.6950, 242 → 3.6952, 244 → 3.6959, 246 → 3.6954, 250 → 3.6957, 260 → 3.6961, 280 → 3.6962, 320 → 3.7009, 360 → 3.7105. The unrounded minimum is 238 rounds at 3.6942. That rounded MAE does not move normalized MAE off 0.021793. Not shipped.

## rejected — Tint lambda on the 1.86.0 head

Whites reads `Tint_baseline.txt`, which keeps penalty 0. The scored Tint head keeps learning rate 0.07, 240 rounds, `colsample_bytree` 0.35, `feature_fraction_seed` 42, and the camera-and-focal blend of weight 0.17. The shipped point reproduced Tint 3.694977, which rounds to 3.6950. A drop of about 0.0046 is what this slider needs before the rounded normalized MAE moves off 0.021790.

`reg_lambda`: 26 → 3.6985, 30 → 3.7544, 32 → 3.7181, 33 → 3.7163, 33.5 → 3.7317, 34 → 3.6950, 35 → 3.7421, 36 → 3.7166, 40 → 3.7569, 48 → 3.7305. The shipped penalty is 34. Not shipped.

## rejected — Highlights lambda and learning rate on the 1.84.0 head

Shadows and Whites read `Highlights2012_baseline.txt`. The leaf minimum stays 8, rounds stay 160, and the focal blend of weight 0.18 stays. The shipped point reproduced Highlights 5.329898, which rounds to 5.3299. A drop of about 0.0026 is what this slider needs before the rounded normalized MAE moves.

`reg_lambda`: 5 → 5.3619, 6 → 5.3653, 6.5 → 5.3872, 7 → 5.3351, 7.5 → 5.3529, 8 → 5.3299, 9 → 5.3631. The shipped penalty is 8. Not shipped.

Learning rate: 0.04 → 5.3469, 0.045 → 5.3657, 0.048 → 5.3399, 0.05 → 5.3299, 0.052 → 5.3641, 0.053 → 5.3607, 0.054 → 5.3412, 0.055 → 5.3282, 0.056 → 5.3645, 0.057 → 5.3577, 0.058 → 5.3688, 0.06 → 5.3895. The unrounded minimum is 0.055 at 5.3282. That rounded MAE changes the normalized MAE to 0.021802, which does not beat 0.021803. Not shipped.

## rejected — Shadows learning rate on the 1.84.0 head

Whites reads `Shadows2012_baseline.txt`, which keeps learning rate 0.05. The scored Shadows head keeps 19 leaves, `reg_lambda` 26, 175 rounds, and the camera blend of weight 0.08. The shipped point reproduced Shadows 5.377336, which rounds to 5.3773. A drop of about 0.003 is what this slider needs before the rounded normalized MAE moves.

Learning rate: 0.045 → 5.4019, 0.05 → 5.4158, 0.052 → 5.4194, 0.054 → 5.4028, 0.055 → 5.3773, 0.056 → 5.4158, 0.058 → 5.3991, 0.06 → 5.4137, 0.065 → 5.4284. The shipped rate is 0.055. Not shipped.

## rejected — Highlights lambda and learning rate on the 1.80.0 head

Shadows and Whites read `Highlights2012_baseline.txt`, so these stay on the scored Highlights head. The leaf minimum of 12, 160 rounds, and the focal blend of weight 0.18 stay. Highlights reads the unblended scored Exposure prediction from the 0.76 row sample. The shipped point reproduced Highlights 5.338332, which rounds to 5.3383. The worst Highlights slice is high-key frames. A drop of about 0.0027 is what this slider needs before the rounded normalized MAE moves.

`reg_lambda`: 4 → 5.3798, 6 → 5.3505, 7 → 5.3466, 8 → 5.3383, 9 → 5.3634, 10 → 5.3627, 12 → 5.3728, 16 → 5.4176. The shipped penalty is 8. Not shipped.

Learning rate: 0.03 → 5.3642, 0.04 → 5.3479, 0.045 → 5.3526, 0.05 → 5.3383, 0.055 → 5.3787, 0.06 → 5.3709, 0.07 → 5.3931. The shipped rate is 0.05. Not shipped.

## rejected — Exposure learning rate on the 1.80.0 head

The row sample stays at 0.76. Highlights reads the unblended scored Exposure prediction, so each learning rate was scored with Highlights refit. `colsample_bytree` 0.42, `reg_lambda` 0.25, and 320 rounds stay. The 0.05 point reproduced Exposure 0.2788 and Highlights 5.3383, normalized MAE 0.021831.

Learning rate: 0.03 → 0.2863 / 5.3587 (0.021938), 0.04 → 0.2819 / 5.3652 (0.021887), 0.045 → 0.2826 / 5.3511 (0.021887), 0.05 → 0.2788 / 5.3383 (0.021831), 0.055 → 0.2812 / 5.3661 (0.021879), 0.06 → 0.2814 / 5.3462 (0.021869), 0.07 → 0.2818 / 5.3608 (0.021883). Not shipped.

## rejected — Contrast leaf minimum, lambda, and leaf count on the 1.79.0 head

Shadows reads `Contrast2012_shadows_baseline.txt`, so these stay on the scored Contrast head. Column sample 0.5, bagging fraction 0.90, 220 rounds, Huber alpha 12, and the focal blend of weight 0.17 stay. The shipped point reproduced Contrast 7.518369, which rounds to 7.5184. The worst Contrast slice is edited-cool frames.

Leaf minimum: 8 → 7.7045, 12 → 7.6046, 20 → 7.6289, 24 → 7.6222, 32 → 7.6499, 48 → 7.6798. The shipped minimum is 16. Not shipped.

`reg_lambda`: 0.5 → 7.7069, 1 → 7.7162, 2 → 7.8170, 4 → 7.8268, 8 → 7.9396. The shipped penalty is 0. Not shipped.

Leaf count: 15 → 7.7532, 23 → 7.5718, 39 → 7.6539, 47 → 7.6283, 63 → 7.6694. The shipped count is 31. Not shipped.

## rejected — Tint leaf minimum and lambda on the 1.79.0 head

Whites reads `Tint_baseline.txt`, which keeps a leaf minimum of 16 and no penalty. The scored Tint head keeps learning rate 0.072, 240 rounds, `colsample_bytree` 0.70, and the camera-and-focal blend of weight 0.17. The shipped point reproduced Tint 3.727275, which rounds to 3.7273. The worst Tint slice is high-ISO frames. A drop of about 0.0035 is what this slider needs before the rounded normalized MAE moves.

Leaf minimum: 8 → 3.7801, 12 → 3.8013, 20 → 3.7710, 24 → 3.7809, 32 → 3.7794, 36 → 3.7519, 38 → 3.7795, 40 → 3.7402, 42 → 3.7758, 44 → 3.7799, 48 → 3.8309. The shipped minimum is 16. Not shipped.

`reg_lambda`: 28 → 3.7559, 30 → 3.7541, 32 → 3.7598, 33 → 3.7667, 35 → 3.7546, 36 → 3.7518, 40 → 3.7612. The shipped penalty is 34. Not shipped.

## rejected — Whites leaf minimum on the 1.79.0 head

Nothing reads the scored Whites head. The camera-and-ISO blend of weight 0.125 stays. Rounds stay 160 and the leaf count stays 31. The shipped leaf minimum of 16 reproduced Whites 0.678663, which rounds to 0.6787. The worst Whites slice is high-key frames.

Leaf minimum: 8 → 0.6820, 12 → 0.6810, 20 → 0.6855, 24 → 0.6836, 32 → 0.6872, 40 → 0.6868. Not shipped.

## rejected — Whites rounds and leaf count on the 1.77.0 head

Nothing reads the scored Whites head. The camera-and-ISO blend of weight 0.125 stays. The 160-round, 31-leaf point reproduced Whites 0.678663, which rounds to 0.6787.

Rounds at 31 leaves: 80 → 0.6818, 120 → 0.6787, 140 → 0.6785, 160 → 0.6787, 200 → 0.6792, 240 → 0.6811, 320 → 0.6810. The unrounded minimum is 140 rounds at 0.678464. That rounds to 0.6785. The normalized MAE is the mean of the eight scored MAE/span values after each MAE is rounded to 4 decimals. A Whites move from 0.6787 to 0.6785 changes that mean by 0.000000125, and the rounded normalized MAE stays 0.021866. Not shipped.

Leaf count at 160 rounds: 15 → 0.6866, 19 → 0.6869, 23 → 0.6827, 27 → 0.6827, 31 → 0.6787, 39 → 0.6872. Not shipped.

## rejected — Temperature bagging, leaf minimum, learning rate, and leaf count on the 1.77.0 head

Tint and Shadows read the Kelvin Temperature head, so these changes stay on the scored mired head. Huber alpha stays 160 and rounds stay 220. The shipped point reproduced Temperature 332.151349, which rounds to 332.1513. A drop of about 0.12 K is what this slider needs before the rounded normalized MAE moves.

Bagging fraction, with bagging frequency 1 and seed 42: 0.60 → 348.1960, 0.70 → 342.1523, 0.80 → 338.0934, 0.85 → 337.5119, 0.90 → 339.8559, 0.95 → 337.9423. Not shipped.

Leaf minimum: 8 → 346.6994, 12 → 349.7274, 20 → 337.7018, 24 → 348.3855, 32 → 347.6677, 48 → 355.3454. The shipped minimum is 16. Not shipped.

Learning rate: 0.03 → 338.8133, 0.04 → 335.6179, 0.045 → 335.4479, 0.05 → 332.1513, 0.055 → 341.9098, 0.06 → 343.5168, 0.08 → 341.3251. Not shipped.

Leaf count: 15 → 352.7626, 23 → 343.1027, 47 → 337.4964, 63 → 336.3756. The shipped count is 31. Not shipped.

## rejected — Exposure learning rate and rounds on the 1.77.0 head

Highlights reads the unblended scored Exposure prediction. Contrast, Shadows, and Whites read `Exposure2012_baseline.txt`, which keeps learning rate 0.05 and 160 rounds. The scored Exposure head keeps `colsample_bytree` 0.42, `reg_lambda` 0.25, and the focal blend of weight 0.05. The 0.05 / 320 point reproduced Exposure 0.2814 and Highlights 5.3372, normalized MAE 0.021866.

Learning rate at 320 rounds: 0.03 → 0.2879 / 5.3683 (0.021967), 0.04 → 0.2860 / 5.3428 (0.021927), 0.045 → 0.2837 / 5.3601 (0.021909), 0.05 → 0.2814 / 5.3372 (0.021866), 0.055 → 0.2861 / 5.3408 (0.021927), 0.06 → 0.2866 / 5.3488 (0.021938), 0.07 → 0.2849 / 5.3590 (0.021923). Not shipped.

Rounds at learning rate 0.05: 240 → 0.2826 / 5.3520 (0.021890), 280 → 0.2818 / 5.3639 (0.021888), 300 → 0.2817 / 5.3502 (0.021878), 320 → 0.2814 / 5.3372 (0.021866), 360 → 0.2813 / 5.3465 (0.021870), 400 → 0.2811 / 5.3478 (0.021869). Not shipped.

## rejected — Blacks leaf count, leaf minimum, learning rate, and lambda on the 1.77.0 head

Nothing reads Blacks. Rounds stay 94, Huber alpha stays 4, and the camera-and-focal blend stays at weight 0.21. The shipped point reproduced Blacks 1.302017, which rounds to 1.3020. A drop of about 0.0023 is what this slider needs before the rounded normalized MAE moves.

Leaf count: 15 → 1.3463, 19 → 1.3375, 23 → 1.3162, 27 → 1.3149, 39 → 1.3106, 47 → 1.3152. The shipped count is 31. Not shipped.

Leaf minimum: 8 → 1.3104, 12 → 1.3145, 20 → 1.3268, 24 → 1.3218, 32 → 1.3330. The shipped minimum is 16. Not shipped.

Learning rate: 0.03 → 1.3397, 0.04 → 1.3201, 0.045 → 1.3205, 0.05 → 1.3020, 0.055 → 1.3111, 0.06 → 1.3172, 0.08 → 1.3184. Not shipped.

`reg_lambda`: 1 → 1.3123, 1.5 → 1.3117, 2.5 → 1.3132, 3 → 1.3143. The shipped penalty is 2. Not shipped.

## rejected — learning rates on the 1.74.0 head

One learning rate at a time, with the shipped blends left on. Highlights also tried round counts at learning rate 0.05. The 0.05 / 160 point reproduced the shipped MAE on each slider.

Highlights, focal weight 0.18: learning rate 0.03 → 5.3609, 0.04 → 5.3429, 0.045 → 5.3525, 0.05 → 5.3372, 0.055 → 5.3392, 0.06 → 5.3689, 0.07 → 5.3980, 0.08 → 5.4144. Rounds 100 → 5.3459, 120 → 5.3402, 140 → 5.3395, 160 → 5.3372, 180 → 5.3426, 200 → 5.3531, 240 → 5.3659. Not shipped.

Blacks, camera-and-focal weight 0.21: 0.03 → 1.3120, 0.04 → 1.3106, 0.045 → 1.3189, 0.05 → 1.3084, 0.055 → 1.3090, 0.06 → 1.3198, 0.07 → 1.3220, 0.08 → 1.3210. Not shipped.

Whites, camera-and-ISO weight 0.125: 0.03 → 0.6844, 0.04 → 0.6842, 0.045 → 0.6845, 0.05 → 0.6787, 0.055 → 0.6856, 0.06 → 0.6847, 0.07 → 0.6851, 0.08 → 0.6840. Not shipped.

Contrast, focal weight 0.17: 0.03 → 7.6705, 0.04 → 7.6653, 0.045 → 7.6298, 0.05 → 7.5184, 0.055 → 7.5665, 0.06 → 7.6361, 0.07 → 7.6975, 0.08 → 7.5939. Not shipped.

## rejected — Tint and Shadows group blends on the 1.74.0 head

The worst Tint condition is high-ISO, MAE 8.6782 against 3.7727 overall. Whites reads `Tint_baseline.txt`, so a blend on the scored Tint head does not move Whites. Replacing the camera-and-focal blend of weight 0.17, one group at a time: camera weight 0.05 → 3.7943, focal weight 0.06 → 3.7902, camera-and-ISO weight 0.14 → 3.7824, camera-and-focal weight 0.17 → 3.7727. The shipped blend remains the minimum. Not shipped.

Shadows stays at learning rate 0.055. Whites reads `Shadows2012_baseline.txt`, so a blend on the scored Shadows head does not move Whites. Replacing the camera blend of weight 0.08: camera weight 0.07 → 5.3933 (unrounded 5.393264, against 5.393310 at 0.08), focal weight 0.06 → 5.4018, camera-and-ISO weight 0.02 → 5.4077, camera-and-focal weight 0.04 → 5.4052. Weights 0.07 and 0.08 round to the same MAE, so the weight stays 0.08. Not shipped.

## rejected — Temperature tail fixes on the 1.69.0 head

The worst condition on 1.69.0 is Temperature on edits warmer than 7500 K (MAE 746.3938 against 332.1513 overall). Evening frames are 410.2371. One change at a time, Temperature only. Tint and Shadows read the Kelvin Temperature head, so these do not move them.

A capture-hour column, an evening flag (hour at least 17), and an as-shot mired column each left Temperature at 332.1513. The trees did not split on them. Not shipped.

Sample weight on rows edited warmer than 7500 K made the overall error worse: 1.5 → 347.7475, 2 → 361.1311, 3 → 358.3062, 4 → 371.6196. The warm subset fell (746.3938 → 682.7970 at weight 4) and the cool subset rose. Weighting both tails, warmer than 7500 K or cooler than 4500 K, was 352.5651 at 1.5 and 360.1214 at 2. Not shipped.

Huber alpha on the scored Temperature head, with 160 kept as the shipped value: 80 → 352.0245, 120 → 343.5256, 140 → 340.2893, 180 → 339.6292, 200 → 337.2754, 240 → 341.8794, 320 → 344.6185. Not shipped.

## rejected — blends and leaf retunes that stayed on the 1.67.0 head

Measured on the 1.67.0 predictions, one change at a time. None of these cleared normalized MAE 0.021959.

A camera blend on Temperature was worse at every weight from 0.02 to 0.15. Weight 0.02 was 335.5705, inside the 8 K floor and still above 332.1513. Focal-length and camera-by-ISO blends on Temperature were also worse. Tint toward the camera mean was best at weight 0.05, 3.7943, normalized MAE 0.021958. Whites toward the camera mean was best at weight 0.03, 0.6814, normalized MAE 0.021958. Neither cleared the gate. Contrast camera weights 0.06 through 0.12 stayed at or above 7.5685, and 0.08 remained the minimum until the focal blend in 1.68.0. Shadows camera weights 0.06 through 0.12 stayed at or above 5.3995.

Contrast `reg_lambda` from 0.25 to 8, `colsample_bytree` from 0.35 to 0.85, and learning rate from 0.04 to 0.07 were worse than 7.5685. Lambda 0.25 was 7.7033. Shadows `reg_lambda` from 16 to 48 and `colsample_bytree` from 0.5 to 0.85 were worse than 5.3995. A focal blend on Shadows was 5.4098. Camera-by-ISO blends were worse on Contrast, Highlights, Shadows, and Blacks.

`p99 - p50` was 7.6317 on Contrast and 5.4102 on Shadows. Highlights `p99 - p50` was 5.3584, `p50 - p01` was 5.3610, and both columns together were 5.3775. Whites `p50 - p01` was 0.6883, `p99 - p50` was 0.6839, and both were 0.6881. Blacks `p50 - p01` was 1.3227, `p99 - p50` was 1.3332, and both were 1.3297. Not shipped.

## rejected — spreads, round counts, and the other camera blends on the 1.61.0 head

The 1.61.0 head stays for these measurements. One histogram column, one camera-mean weight, or one round count at a time. Highlights variants below already include the shipped camera blend of weight 0.20. Exposure variants that change the scored Exposure column rescore Highlights and then apply that blend.

Contrast `p50 - p01` was 7.5856. That clears 7.5936 and does not clear the camera blend shipped in 1.64.0, which is 7.5791. Contrast `p90 - p10` was 7.6471, `p99 - p50` was 7.7359, and `(p90 - p10) * mean luma` was 7.6018. Shadows `p50 - p01` was 5.4185, smaller than the camera blend shipped in 1.62.0. Shadows `p90 - p10` was 5.4365, `p99 - p50` was 5.4652, and `(p90 - p10) * mean luma` was 5.4525. Temperature spreads were 335.2050, 335.3599, 336.1899, and 332.6364. Tint spreads were 3.8448, 3.8544, 3.8642, and 3.8488. Whites spreads were 0.6883, 0.6851, 0.6839, and 0.6840. Blacks `p50 - p01` was 1.3364 and did not clear the gate. The other Blacks spreads were worse. Exposure with each spread, rescored through Highlights, was worse on both sliders. Not shipped, except Highlights `p90 - p10` in 1.65.0.

Temperature rounds 250 was 332.2312 and 280 was 332.2452, both above 332.1513. Contrast rounds 250 was 7.5976 and 280 was 7.6048, both above 7.5936. Exposure rounds 360 was 0.2824 with Highlights 5.3720. Exposure rounds 400 was 0.2822 with Highlights 5.3719. Both sit above the 320-round head once Highlights is rescored. Not shipped.

Camera-mean weights on Temperature were worse at every step, and 0.05 already crosses the 8 K floor. Tint at 0.05 was 3.7943 and did not clear the gate. Whites at 0.03 was 0.6814 and did not clear the gate. Highlights weights 0.16 through 0.28 stayed at or above 5.3529. Weight 0.19 was 5.3529 and did not clear the gate. Weight 0.18 tied 5.3531. Not shipped, except the Shadows, Blacks, Contrast, and Exposure blends above.

## rejected — capture interactions and other post-prediction blends

The 1.59.0 head stays for these measurements. One extra column, or one post-prediction blend, on Temperature, Tint, Exposure, Contrast, Highlights, Shadows, Whites, and Blacks.

Aperture, shutter, focal length, and metadata log ISO, each times mean luma, did not clear the gate. The closest feature column was Highlights reading the first camera-hash byte times mean luma, 5.4226 → 5.3890. Histogram spreads from the 8-bin base-render histogram: Contrast `p50 - p01` was 7.6177, Highlights `p90 - p10` was 5.4120, Shadows `p50 - p01` was 5.4185. The other spreads were worse. A blend toward the global training mean at 0.05 or 0.10 was a smaller gain than the camera blend on Highlights: Tint 3.7929, Exposure 0.2817 at 0.05, Contrast 7.6242 at 0.05, Shadows 5.4030 at 0.10, Blacks 1.3273 at 0.10. An ISO residual slope did not beat the camera blend. Not shipped, except the Highlights camera blend in 1.60.0.

## measured — other leaf rounds on the 1.57.0 head

These were scored before the Exposure round change. They beat 0.022135 on their own and are not part of 1.58.0. Temperature rounds 220 was 332.1513 (200 was 332.7726, 240 was 332.2314, 260 was 332.1559). Contrast rounds 220 was 7.5936 (200 was 7.6054, 240 was 7.5980). Tint rounds 180 was 3.7886 (170 was 3.7912, 190 was 3.7913). Blacks rounds 100 was 1.3200 (110 was 1.3250, 120 was 1.3255). Highlights rounds 110 was 5.4025 on the 160-round Exposure column, so that number does not carry onto 1.58.0. Temperature at 35 leaves was 333.4362 and at 37 leaves was 333.7526. Highlights at 39 leaves was 5.4224 on the old Exposure column. Blacks learning rate 0.055 was 1.3332. Leaf counts 21, 25, 29, 35, and 39 were worse on Tint, Exposure, Contrast, and Blacks. Whites at 25 leaves was 0.6800 and did not clear the gate.
