# macOS

The product is a Mac app on Apple Silicon. Packaging, signing, and the GitHub Release build are in [BUILD-macOS.md](BUILD-macOS.md).

Download [Studio—Y Photo for Mac](https://studioy.co/photo) and choose the notarized installer. Quit AOS Photo before opening the new app. That app bundles the engine. Python and Node are not required.

## Preview a folder from Finder

In the **1.3.27 Mac preview**, select one folder in Finder and press **Command–C**. Open **Shoots**, click outside the search field and press **Command–V**. On the Import screen you can paste into **Photo folder**. Paste in **Shoot name** still inserts text. The app reads the copied folder only when you paste.

Check the folder name, thumbnails, camera models and photo count. Click the folder trail to see or edit the full path. Pasting the same folder again preserves your shoot name and paired JPEG choice. If a replacement fails, select another folder or choose **Keep current folder** to re-enable Import. **Cancel** returns to the library. Previewing never starts a shoot.

You can also use **Option–Command–C** in Finder to copy a local path and paste it into **Photo folder**. On the public release, use **Import → Browse** to choose a folder directly.

## Undo a series of review decisions

In the culling grid, press **Command–Z** repeatedly to step back through up to 50 flag, star and color decisions in the current review session. Each step restores the earlier manual lock as well as the rating, flag and color. Another review session starts a separate history. If a photo has changed since the decision, AOS keeps the newer settings. Automatic culling and shortlist changes have their own undo controls.

## Preview adjustments while dragging

**Check a face while you edit.** In Mac preview 1.3.32, press **F** in Adjust on a photo with detected faces. Choose **Face** for a close look or **Portrait** to see more of the light around the person. Use the thumbnails or arrows to switch people. The left pane shows the original. Drag a slider and watch the right pane, then pause for the local preview. The histogram describes the full edited photo, even while zoomed in.

**Face Light** moves below the pair. On a group photo, **Light all faces** adjusts the detected faces together. Selecting another person changes only the view. Press **K** to check clipped highlights and shadows. Press **Esc** to return to the previous zoom and comparison. In Mac preview 1.3.33, you can crop, straighten, rotate or flip a photo and still compare people.

### Check drive separation before copying

In **Backup**, select both folders and choose **Review backup**. Confirm the volume names and complete paths. **Change** replaces a folder and refreshes the space estimate. The same review is available when rebuilding a lost copy.

If both destinations share storage, move one to a different physical drive. If only the source shares a backup drive, the review identifies which copy is on that drive. A disk image, network mount or unavailable inventory can leave separation unconfirmed. Check the actual hardware in those cases. macOS may report separate devices behind a single storage enclosure. Keep an independent off-site copy as well.

### Compare faces after reframing

1. Finish the crop, then return to **Adjust** and press **F**. Both panes show the new framing. Before uses the original capture, including the original expression. After includes the photo adjustments and any eye repair.
2. Select a person from the strip. Faces whose centers fall outside the crop are omitted from the picker. If all centers fall outside the crop, widen the crop first. The underlying detections and repairs stay with the photo.
3. Change **Style Intensity** and release the slider. Look for **Saved** beside the percentage. Press **Esc** to return to the previous view.
4. In **Proof sheet**, open a repaired photo and choose **Check repair**. The comparison follows the crop and shows the name of the donor photo when available.

In **Edit → Adjust**, drag Exposure or another adjustment to watch the edited photo change. Use Split or Side by side to keep a reference visible. Starting an adjustment in Before returns to the edited photo. You can also enter a number and press Escape to discard the draft.

In Mac preview 1.3.20, the photo responds as soon as you move. Above the histogram, **Live estimate** means the app is estimating the change from the image on screen. Keep holding the slider still or pause while typing. When the label changes to **Preview**, the photo and graph show a temporary render made with your current settings. You can judge highlights, color and skin edges before deciding. Move again to keep adjusting.

- Release the slider or press Return to save the adjustment. Press Escape in the number field to restore the saved photo, slider position and difference from the AI edit. The number field accepts values beyond the normal drag range.
- This works for one adjustment at a time in Adjust, including Style Intensity, Face Light, Subject Lift, Background Darken and Skin Warmth. If the local editor is busy or the working image is missing, the live estimate stays available. Pausing never downloads an original or records an edit.
- **Clipping** returns when the saved preview is displayed. Only saved adjustments go into exports. Check fine detail in the finished file.

### Check highlights and shadows

The histogram follows your slider as you drag. Exposure uses the camera response for RAW files and a separate curve for JPEGs. The moving estimate cannot recover every detail hidden by the previous edit.

- Press **K** over the edited photo or click **Clipping** above the graph. Press K again or click the × on the photo to clear the warnings. J and Shift-J still jump to a photo or a reference.
- Click the blue percentage to check shadows or the red percentage to check highlights independently. Blue marks pure black. Red marks any display channel at 255, including saturated colors. The percentages estimate the share of sampled pixels in the whole preview, even when you zoom in. Tiny clipped areas may be missed.
- Use **Side by side** to compare. Warnings apply only to the edited view and never enter an export. Before and a pinned reference stay clean. In preview 1.3.32, warnings also work on After in face comparison. They pause during crop, healing and portrait retouching.
- To see more sliders, hide the graph with the histogram button in Adjust. K still works. The display warnings describe the preview. Confirm important detail in the rendered delivery, especially for wide-gamut and print work.

## Train from finished Lightroom JPEGs

Open **Presets → Create a style → RAW + final JPEG**. Choose a folder containing at least eight unique RAWs and their finished Lightroom JPEGs. Separate subfolders are fine. Keep the same filename stem and export with all metadata. AOS checks the original filename, camera, capture time and ten Camera Raw controls. Ambiguous pairs and missing settings are skipped. This mode uses the finished export even if an older XMP is nearby.

Choose **Train on this Mac**. Expand the profile to check how many photos trained the sliders and how many aligned for color. A camera needs eight aligned examples for color calibration. Try the profile on other photos before making it the default. The model learns global tone and color. It does not copy masks, crops or retouching.

### Learn from my exports

Turn on **Learn from my exports** in the same panel. Use your personal profile at 100% on a RAW, adjust an individual slider and complete a new JPEG or TIFF delivery. After three distinct corrections to that slider on the same camera model, future AI edits get a small adjustment. Re-exporting the same RAW updates its example. Batch changes, imported edits, locked controls, interrupted or resumed deliveries and XMP-only exports do not teach the profile.

Corrections stay in the local catalog. Each profile version uses up to its 500 most recent examples. Turning the switch off pauses both collection and application. **Reset learning** clears export corrections across versions and keeps the trained profiles. Neither action rewrites saved photos.

## Train from favorite edits

In **Edit**, finish the sliders on a photograph, then press **H** or click the heart. A filled heart means this photo has a saved example. It does not change a pick, a rating, a color label or the delivery list. You can still reject a frame whose edit you like.

The heart saves the current exposure, white balance, contrast, highlights, shadows, whites, blacks, vibrance and saturation with local image features in the catalog. It does not copy the source photo. Crops, retouching, local masks and culling preferences are outside this model. Later edits do not change the saved example. Remove the heart and add it again to update those sliders.

Open **Presets → Create a style → Review saved photos** to revisit examples across shoots. The thumbnails identify each photo using its original preview. Open one to see the current edit or remove its heart. Repeated imports with the same file hash contribute one example, using the most recently saved version.

At eight distinct examples, choose **Train from favorites** or **Train new version**. Include different lighting and skin tones. Eight is the technical minimum. Try the new profile on other photos before making it active. Removing a heart affects future training. It does not erase a previously trained model.

## Try a personal profile on one photo

1. In **Presets**, open style setup. Train from a closed Lightroom Classic catalog with accessible originals, or a local folder of RAWs with matching XMP files.
2. Expand the profile rows to inspect training counts and any validation results. Retraining keeps the active personal style available as **Previous**. Only two personal versions are offered. Training again can replace the inactive version.
3. In **Edit → AI look**, choose a profile. This sets the scope to **This photo**. Running AI edit changes that photo. The active default for other shoots stays the same.
4. To finish the rest, select **Unedited**. Check the count before starting. This includes photos without saved AOS edits in the current review list. An imported Lightroom edit alone does not count as a saved AOS prediction.
5. To change the default for future edits, return to style setup and choose **Use latest**, **Use previous** or **Use AOS default**. Changing the default leaves saved edits in place.

## Local development

A checkout can still run the engine and the browser UI:

```bash
./setup.sh && ./start.sh
```

The engine binds `127.0.0.1` only. The bearer token is `AOS_ENGINE_TOKEN`, or `engine.token` in the data directory. Do not log the token.

On macOS the default data directory is `~/Library/Application Support/AOS Photo/` unless `AOS_DATA_DIR` is set.

The Mac shell installs the standard menu bar: Quit, Copy, Paste, Undo, Redo, Select All, Minimize, and Full Screen. Closing the window or quitting the app stops the bundled engine.

## Install the notarized app

Choose the [notarized Mac download](../README.md#download) for Apple Silicon with macOS 14 or later. Drag Studio—Y Photo to Applications, eject the image and launch from Applications. The publisher is Agency OS LLC. If macOS blocks the app, [verify your download](TROUBLESHOOTING.md) before proceeding.

## Native integrations

The Apple Silicon package builds the Objective-C bridge in `src-tauri/packaging/FaceLandmarks.m` with the engine. In a checkout without that library, manual keywords remain available. The engine exposes capabilities at `GET /native/features`.

- **Vision.** The existing face landmarks bridge also supports [image classification](https://developer.apple.com/documentation/vision/vnclassifyimagerequest) and [text recognition](https://developer.apple.com/documentation/vision/vnrecognizetextrequest). Analysis runs on demand on one preview capped at 2,048 pixels per side. An edited preview may omit cropped content. One request runs at a time. Closing the dialog discards suggestions, although a running native request may finish. Only keywords the user applies enter the local catalog.
- **Folder selection.** Import, Backup and personal style training use [NSOpenPanel](https://developer.apple.com/documentation/appkit/nsopenpanel) in the Mac app. Only backup destinations offer New Folder. Cancel preserves the prior path. These transient selections create no bookmarks. Browser sessions keep the engine chooser.
- **Startup.** A failed launch shows a native alert and exits. A port conflict leaves the other process running. An existing healthy engine with a matching token can still be reused.
- **Finder.** Loupe resolves the original from the catalog and requests selection using the system open command. Export retains its separate completed-folder action. An offline original can still have a usable preview.
- **Power.** Each synchronous job owns a [Foundation activity](https://developer.apple.com/documentation/foundation/processinfo/beginactivity(options:reason:)) in the engine process. The [idle sleep flag](https://developer.apple.com/documentation/foundation/processinfo/activityoptions/idlesystemsleepdisabled) lets the display sleep. Release happens on return, cancellation or exception. The legacy shell watcher is not required for these jobs. Verify with `pmset -g assertions` during overlapping jobs and again when idle.

### Share delivered photos

Select **Share** on a completed export receipt to open the [macOS share picker](https://developer.apple.com/documentation/appkit/nssharingservicepicker). The app loads the job from the local engine and checks paths, sizes, device IDs, inodes and modification times before opening the picker. Only the JPEG and TIFF files listed on that receipt are eligible. Metadata can still be present. Cancel with Escape. The app never picks a recipient. A changed or older receipt may require a new export.

### Compare camera tone

In **Edit → Curves**, select **Compare camera tone** on an edited RAW. The app compares the current global edit with the JPEG embedded in the original file. It works locally. No saved setting changes while you compare.

- Compare **Current** and **Camera tone**. Both show the uncropped frame before masks and color grading. Check the brightest details and faces. The camera's look may differ from your intended delivery.
- **Apply camera tone** replaces the luma curve. The individual red, green and blue curves stay intact. **Cancel** leaves the edit alone. A warning to reload means another change took precedence.
- **Undo curve change** restores the preceding set of points while the editor is open. **Reset all curves** clears all four channels. Use the Linear preset to clear just the selected channel.
- Drag a point on the graph or choose **Add point**, select a point and adjust the Input and Output sliders with the arrow keys. The first and last input positions are fixed. Interior points stay between their neighbors. Select **Remove** to delete an interior point.

The app can decline to suggest a curve if there is no usable embedded preview, if framing or contrast differs too much or if the proposed change fails the comparison. The photo remains editable. [See measured exports and limits](BENCHMARKS.md#camera-tone-and-curve-editing).

### Fujifilm RAW exposure

New RAF imports with a sensor bias of −1.72 EV or +0.28 EV receive a one-stop lift or reduction respectively. The correction happens before the Exposure slider. It leaves the camera's exposure compensation alone. Existing library entries retain their earlier rendering. Importing a fresh copy of the same file can therefore look different.

The embedded preview includes the camera's film simulation and tone settings. Check the developed preview before batch export. [See the three-camera comparison](BENCHMARKS.md#cross-camera-print-and-upgrade-checks).

### Display P3 print delivery

In Export, select **Wide-gamut print** for a 16-bit Display P3 TIFF. Clear the default print JPEG if you only want the TIFF. Select **Archival 16-bit TIFF** as well to save an sRGB version. **Save as a preset** retains the color profile, including when adding an XMP sidecar. Settings also offers a profile selector for custom TIFF presets.

Use P3 when your lab accepts it and your viewing software honors embedded profiles. The preset appears on Macs with the system Display P3 profile. The engine uses the installed ICC data and does not redistribute it in the app. Standard JPEGs and archival TIFFs remain sRGB.

For deliveries over 12 files, search by filename or preset folder. The receipt displays up to 50 results per page. Search only changes the view. **Share** and **Add to Photos** still use all eligible images from this export.

Select **Preview** beside a JPEG or TIFF. The local engine checks that file against the receipt and reads the saved image, including crop, sharpening and watermark. Use the left and right arrows or **Previous** and **Next** to move through matching images across pages. These controls skip sidecars. **Escape** returns to the current file and keeps the search. If another file went missing, you can still inspect intact images. Share and Photos require the complete image set.

On Mac, choose **Open in Preview** to inspect the full saved JPEG or TIFF in Apple Preview, or **Reveal in Finder** to select that specific file. Both actions recheck the selected file, even after filtering or paging. The separate **Open in Finder** action opens the entire delivery folder. Editing and saving in another app may invalidate the receipt.

If a saved file changes during export, check the destination before starting a new export. AOS keeps existing files and uses available names for new copies. File verification compares the device, inode, modification time and size. A change made in place that preserves every one of those values can go undetected.

The scaled 8-bit PNG keeps the file's color profile and excludes EXIF. Previewing a receipt never rewrites the file. The preview cannot show full 16-bit detail or simulate paper, ink and printer behavior. Inspect the full TIFF in a color-managed viewer before committing a print order.

The editor preview is sRGB. For RAW files the P3 preset applies edits in the same color space as the archival version, then preserves additional color where a channel would fall below the sRGB boundary. It uses LibRaw and a camera color matrix even when experimental Core Image decoding is enabled. A missing matrix or unreadable embedded JPEG profile can prevent delivery. Review skipped files. A pre-existing blink repair uses its stored linear sRGB image and cannot restore colors lost in that image. Untagged JPEGs are treated as sRGB.

### Check backups after removing a card

Open **Backup**. If you see the folder form, choose **Latest backup**. Use **History** to open a previous receipt. Each entry shows the shoot, time and both destinations. Receipts are local to this library. A timestamp records when a check succeeded. It cannot guarantee the current contents of a disconnected disk.

**Use primary copy** checks the folder before filling in Import. You can leave the card and second drive offline. The app compares supported filenames, file identities, sizes and timestamps with the last successful check. This is a quick check at handoff. It does not read every byte or lock the folder during import. For a full SHA-256 check, follow the steps below. Older receipts and remounted drives may require this even when the bytes match. If a drive is missing, reconnect it. If a copy is lost, use **Rebuild a copy** from the surviving folder.

1. Choose **Check without card** on a verified backup or an earlier receipt. For a previous card-free check, choose **Check again**.
2. If a location changed, select each parent folder containing the shoot. For example, for `Archive/Wedding`, select `Archive`. Keep the shoot folder name and relative file paths intact.
3. Choose **Verify both copies**. The engine reads each listed photo and XMP on both destinations and compares its size and SHA-256 digest with the saved receipt. It also checks for extra supported media. It only writes status and receipts to the local library.
4. After success, **Use primary copy** opens the checked shoot for import. If verification pauses, check the paths and mismatches before retrying. The original receipt remains in History. An XMP edited since backup will fail the comparison even if the photo still matches. Keep both versions until you understand the change.

The check never repairs a missing copy. With the original card available, use **Check with card** on the original backup or start **New backup** to copy missing files. AOS leaves conflicting files in place. Two folders on the same physical device remain vulnerable to one device failure, even on different volumes.

### Rebuild a lost backup without the card

1. In **Backup → History**, open the receipt for the shoot. Choose **Rebuild a copy**. If you have two complete copies, use **Check without card** instead.
2. Pick **Primary** or **Second** for the copy you still have. Browse to its new parent folder if the drive moved. For `Archive/Wedding`, choose `Archive`. This copy stays read-only.
3. Choose a replacement parent on a separate physical drive. **Review rebuild** shows the destination, bytes to copy and space available. Keep the original shoot folder name.
4. Choose **Rebuild and verify**. The app matches existing files against the original receipt before copying missing photos and sidecars. A conflicting file stops the job. Preserve the conflicting version and choose an empty replacement folder. If the survivor itself has changed, find a copy that matches the receipt.
5. After a pause or restart, use **Review and resume** to check the folders again. A successful rebuild creates a separate receipt after checking both locations. **Use primary copy** opens the survivor, even if you selected the old second copy.

### Storage limits

On volumes that reject exclusive rename, including the tested exFAT image, Backup creates the destination exclusively and copies from the verified temporary file. This needs additional free space for one file and may expose a partially written filename until copying finishes. The app reads the destination again before reporting verification. Wait for the verified receipt before removing media. After a hard disconnect, compare any conflicting file with the original and move the incomplete copy aside before retrying. Never delete the only copy.

### Next integrations to evaluate

| Priority | Workflow | Acceptance test |
| --- | --- | --- |
| 1 | Offer optional bookmark refresh for previously selected external folders. | Cancel, reconnect and rename an external folder. Confirm correct resolution, writable destination access and no duplicate access scopes. |
| 2 | Validate the [add-only Photos transfer](#add-finished-jpegs-to-photos) in a disposable Mac user account. | Request permission only on use. Test denial, limited access, duplicate detection and partial completion before release. |
| 3 | Expose a small set of [Shortcuts actions](https://developer.apple.com/documentation/appintents) for starting an import and checking progress. | Confirm a shortcut cannot silently overwrite files or expand export scope. |

Keep catalog text, filenames and detected words out of system-wide indexes by default.

### Reconnect a moved shoot

Use **Reconnect originals** on the library card or list row. Choose the new root folder in the native picker and select **Check folder**. AOS matches relative paths and compares the entire contents of each original using SHA-256. Select **Reconnect folder** to update the catalog in one transaction. Picks, ratings, edits and photo IDs stay in place. An adjacent XMP is left untouched. Reconnecting does not import external edits.

New imports record full checksums, which adds a sequential read of each original. For an older catalog, connect the original drive first. Check its current folder and choose **Save verification** before moving the files. An older partial fingerprint cannot establish the identity of an offline file. Preserve the folder structure and filenames. A changed file, unavailable original, symbolic link or incomplete match stops the move. Check again if a photo or sidecar changes after review.

### Collect client favorites offline

1. In the 1.3.31 Mac preview, choose one JPEG preset without sidecars. Turn on **Offline gallery**. Use any batch name and export. Send the entire output folder, including **Gallery.html** and every JPEG. If zipped, extract the folder before opening the gallery in a browser. Keep the JPEG filenames unchanged.
2. The client can click the heart on a thumbnail or open a photo and press **F**. Left and right arrows or swipes move between photos. **Favorites** filters the gallery. Search narrows the view. **Share favorites** always includes the full selection.
3. Ask the client to use **Copy list** or **Save text file** and send you the result, including the first line. Sharing is manual. No email, photos or selections are sent by the gallery. The browser tries to remember hearts locally. Save a copy before moving the folder, clearing browser data or leaving a private window.
4. Return to the exporting library on the Mac. In the same shoot, choose **Edit → Proof sheet → Client favorites**. Open Favorites.txt or paste the full list and choose **Preview matches**. Review the original filenames, delivered names and thumbnails. **Select photos** replaces the proof selection. Use **Undo proof selection** to restore the prior set. Check the selected photos before exporting or preparing sidecars.

Matching uses the local receipt from that delivery. It works even when the gallery folder has moved. It requires a gallery exported with this feature, plus the original library and receipt. For missing names, duplicates or a wrong gallery code, request the complete list. If the current view excludes a favorite, reopen the whole shoot. Resolve blocked originals before selecting. Client choices stay separate from culling decisions, ratings and personal training favorites.

### Credit a delivery

In the Mac preview, open **Export → Metadata**. Enter just the fields you want clients to see. Each JPEG and TIFF in this delivery gets the same optional creator, copyright, title, city, caption and comma-separated keywords. Use a separate export for photos that need different captions. A new creator or copyright replaces the corresponding camera credit in the copy.

- Leave **Include camera, date and original credit** on to keep selected camera and exposure details, capture time and any original EXIF credit.
- Turn it off to leave those details out. The color profile, orientation, export software and any fields you type stay in the file. Check names, visible watermarks, city and captions before sharing. The image itself may identify people or places.
- The app excludes GPS coordinates, review ratings and private tags from these images. Separate Lightroom sidecars can carry sensitive information. Remove sidecar presets to use the source omission option.
- **Clear fields** removes the new text. Closing the dialog or choosing **New export** clears the credit form. A resumed job keeps its original choices. Reusable export presets do not store these fields.

The app writes the new fields as IPTC in embedded XMP. Existing Lightroom sidecar text stays separate. To fill blank fields beside originals, see [Write IPTC metadata](#write-iptc-metadata).

### Export matching JPEG or TIFF sidecars

Select one image preset. Open **Save as a preset**, choose **Include a matching XMP for each photo**, give it a new name and save. The new preset replaces the current selection and preserves the image format, aspect, quality, size, upscaling and sharpening. Watermark, gallery and naming choices remain specific to the current export.

If either name is taken, the pair moves to the next available stem. Once the image is saved, AOS never renames its companion separately. An occupied XMP path or a change to the expected edits can stop that item. Resolve the filename conflict before retrying. If the edits changed, start a new paired export. Prior files remain in place.

### Working storage

AOS limits new intermediate working files to 2 GiB per local library and retains 8 GiB of free space before adding one. Existing files are left in place. JPEG working files store the original 8-bit display pixels after color conversion and preview sizing, before expansion to linear floats. RAW working files retain float precision. Thumbnails, rendered previews, backups and exports have separate storage needs.

Under **Local storage**, clear working files to reclaim the older cache. Reconnect originals to regenerate these files. Existing preview images remain available unless you also clear previews.

### Write IPTC metadata

In **Write to Lightroom**, select edited photos. Save pending Lightroom changes to XMP first. Keep a separate backup. Use the optional catalog check below to review differences before writing beside originals.

- **Edits + ratings** writes the AOS recipe and culling decisions. Ratings and labels can change. Optional IPTC fields fill gaps in adjacent XMP or, if absent, a previous staged sidecar. This mode does not check embedded IPTC.
- **IPTC only** checks the original and adjacent XMP for existing descriptive fields. A translated title, caption or rights notice counts as existing text even when there is no default translation. Blank camera placeholders containing only spaces can be filled. Review the preview for fields preserved because of a TIFF alias or additional language entries. No AOS recipe, label or rating is applied. Enter a creator, copyright, title, city, caption or comma-separated keywords, then choose **Preview changes**. Review each photo for preserved text and new keyword counts. Private library tags remain separate.

In **Edits + ratings**, check the rows marked **Update** before confirming replacement. In a mixed selection, **Skip existing** keeps only selected photos with new destinations. Switching destinations or changing the selection clears approval. If an adjacent sidecar exists, its settings form the basis for the staged copy. Review any separate changes you made to the staging copy before replacing it.

When a destination changes during review, the app refreshes the list and marks changed rows. It keeps your draft, destination and the photos still available from the attempted selection. Confirm replacements again before continuing. If a file changes while saving, review the receipt and retry only the failed photos. Choosing **New write plan** starts over.

If the preview fails, **Recheck selection** repeats the read-only check. If only part of a batch was written, **Preview failed photos** keeps the destination and field values and selects only the failed photos. Review the new counts and confirm any replacements again. The next receipt covers the retry selection.

**Staging folder** keeps the results separate. Metadata-only staging rebuilds a snapshot in the `metadata-only` subfolder from the original and adjacent XMP each time. It backs up any staged file it replaces. Move staged sidecars only after comparing them against the latest adjacent files. **Beside originals** changes the adjacent sidecars directly. Neither mode modifies the photo.

**Apply** checks for changes since preview, skips unchanged photos and reports failures individually. If another program changed a file, review a fresh plan before trying again. A new plan clears the form. Save any text you need to reuse.

### Compare a closed Lightroom catalog

1. In **Write to Lightroom**, choose **Edits + ratings** and **Beside originals**. Select the photos you plan to update.
2. Quit Lightroom Classic. Expand **Lightroom catalog**. On Mac, choose **Browse** and select your local `.lrcat` file, or paste its path. Cancel keeps the current path. Choose **Check selected photos** to start the comparison. Keep Lightroom closed until the write finishes. If a lock or journal remains, let Lightroom finish saving. Never delete those files to bypass the check.
3. Choose **Review flagged** to focus on differences without changing your selection. **Show all photos** restores the list. For mismatched values, **Lightroom** shows the catalog value and **XMP** shows the existing sidecar value. Neither column previews the proposed edit. Crop edges show percentages of the image and angles show degrees. Unknown values need manual review. **Keep checked matches only** removes unresolved photos from the selection. You can also switch to staging. To reconcile a difference, decide which version to keep in Lightroom, save the chosen metadata to disk, close Lightroom and choose **Check again**. This refreshes the on-disk files while keeping your selection and draft. The check never changes a catalog or imports its adjustments.
4. Confirm any existing sidecars that you want AOS to replace. Once you provide a catalog path, selected files must pass the check before the adjacent write. Adding an unchecked photo requires a new check. The engine compares the selected records again and checks for a changed or reopened catalog before replacing each file.

The check matches original paths and ignores virtual copies when the catalog identifies them. It compares ratings and picks, plus available numeric settings for exposure, temperature, tint, contrast, highlights, shadows, whites, blacks, vibrance and saturation. It also checks texture, clarity, dehaze and hue, saturation and luminance for eight color bands. It compares crop edges and angle, plus ordered composite, red, green and blue PV2012 point curves. Missing matches, ambiguous masters, missing sidecars and unsupported develop records require review. A difference does not identify the newer version. Recognized masks and retouching trigger review even when the global settings match. Stage those edits in a separate folder or remove them from the selection. AOS cannot compare the appearance of local edits. The comparison covers the four parametric tone amounts and three split positions. The table shows the Lightroom and XMP values, with percentages for splits. A missing amount counts as zero. Missing splits use 25%, 50% and 75%. Invalid ranges and conflicting values require review.

The comparison also covers shadow, midtone, highlight and global color grading, balance, blending, calibration shadow tint and RGB primaries, post-crop vignette amount, midpoint, roundness and feather, and grain amount, size and roughness. With grain enabled, a missing or different seed on one side requires a pattern review. The table omits seed numbers. For a long list, choose **Show all fields**. Clicking a value leaves the selection intact. Wheel hues use degrees. Color mixer hue adjustments use slider units.

When a grading, calibration or effect setting is absent, the comparison uses the AOS neutral value. Blending, vignette midpoint, vignette feather and grain roughness default to 50. Grain size defaults to 25. The other new controls default to zero. An invalid numeric value appears as **Unknown** and blocks a guarded write. Even with matching settings, different applications may render a photograph differently.

The guard checks explicit camera profile names and their 32-digit hexadecimal digests. It treats an omitted catalog name and an AOS default Adobe Standard sidecar as compatible. The app keeps names and digests out of the report. A named creative look can change rendering independently of the base camera profile, so review it manually. Inspect labels, custom profile rendering and other settings outside this list in Lightroom.

This optional comparison reads the selected closed catalog in place. The separate **Check a catalog** inventory in Styles makes a local copy for reporting. It counts a develop record as paired only when that record's original is available. A record with saved settings does not prove a person edited it.

### Add finished JPEGs to Photos

In the Mac app, finish an export and review its file list. Choose **Add to Photos…** to see a native confirmation with the JPEG count. **Cancel** returns to the receipt before any permission request. Confirm to request [add-only access](https://developer.apple.com/documentation/photos/phaccesslevel/addonly). If access was denied, review **System Settings → Privacy & Security → Photos**.

- All finished JPEG versions in this export are eligible, including any embedded metadata. TIFFs, sidecars and gallery pages stay on disk. Choose only the desired presets and photos before exporting. If iCloud Photos is enabled, Apple may sync the added images.
- Each JPEG is checked against the saved file identity and size, then read into memory and checked again. The 128 MiB per-file limit bounds memory use. A missing or changed image can prevent the transfer. Check the original export in Finder.
- **Stop** takes effect between JPEGs. Files already added remain in Photos. After a partial failure, use **Add to Photos…** again on the receipt. The app skips identical bytes previously added by this local AOS library, even if the filename changed.
- The app stores a SHA-256 record in its local `photos-receipts` directory. It cannot detect imports from other apps, deletions in Photos, or a change of system photo library. If the app exits between reserving an image and recording success, it stops on the uncertain entry. Check Photos before manually adding any missing images. Never assume the remaining images were added.

The [Mac verification notes](BENCHMARKS.md#apple-photos-handoff) identify what still needs a disposable system photo library.

### Finish a copy

In Edit, open **More edit actions → Finish a copy** on an edited photo. The working image includes the grade, crop, local edits and any saved blink repair. Work stays on this Mac.

- **Remove background** uses the foreground subjects found by Apple Vision. Inspect hair, fabric and openings between people against the checkerboard. Select **Hide** to remove remaining background, or **Restore** to bring back missing detail. These corrections apply in stroke order after segmentation.
- **Eraser brush** fills small distractions from nearby pixels before segmentation. Select a brush size and draw directly on the image. **Undo stroke** reverses one stroke and **Clear** resets all strokes. The brush supports 64 strokes totaling 16,384 points, with cleanup limited to 12% of the image. Large objects and patterned backgrounds can leave visible smears.
- **Fit**, **2×** and **4×** below the image zoom the preview. Scroll to inspect an edge. **Enlarge 2×** in the controls changes the file dimensions. It uses Lanczos interpolation and accepts edited frames up to 26 megapixels. A doubled 24 MP photo can produce a 150 MiB PNG.
- Choose **Preview changes**, compare with the current edit and return to **Show result**. Choose **Save PNG** and **Show in Finder**. A changed base image requires reopening the tools. Closing the dialog discards unsaved strokes.

Copies are 8-bit sRGB PNGs in `exports/Finished` under the app data folder. Each save has its own name. No source EXIF is copied. RGB is cleared where the final alpha is zero. Partially transparent edges still contain color information. Inspect the result before publishing sensitive photos.

The native cutout needs the macOS 14+ package. For an isolated check, run `engine/.venv/bin/python scripts/verify-mac-finish.py "/path/to/Studio—Y Photo.app" "/path/to/public-portrait.jpg"` with a small public portrait. The test creates and removes its own library.

### Copy adjustments or save a preset

In Edit open **More edit actions → Copy adjustments** (⇧⌘C), select the groups to transfer, then move to another edited frame and use **Paste adjustments** (⇧⌘V). For multiple destinations use **Sync adjustments**. The copy stays linked to the source photo in this shoot.

For a reusable starting point across shoots, choose **More edit actions → Save as preset…**. Name the look and save it. Find it in Presets and in the look picker when editing. This saves supported develop slider values. It excludes local masks, healing, crop and blink repairs. AI can still adjust the base look for the next photo.

### Inspect a group in Edit

Press **F** when face comparison is available. Choose a thumbnail to see the same person before and after editing. The strip shows up to five people around the current face and stays hidden on narrow canvases. Use the previous and next buttons or the arrow keys to cycle through everyone. Press **F** again to return to the photo.

### Check progress from Shortcuts

For a local status check without a shell action, launch this build once and use these Shortcuts actions.

1. Add **Get File from Folder**. In the folder picker press **⇧⌘G** and enter `~/Library/Application Support/AOS Photo/Automation`. If you set `AOS_DATA_DIR`, use its Automation folder. Only select that subfolder.
2. Set the relative path to `Status.json`. Add **Get Text from Input**. End here for the installed command-line comparison below.
3. For an interactive shortcut, add **Get Dictionary from Input** and read **status** first. A fresh library reports **no_jobs**. Otherwise check **task**, **percent** and **updated_at** (Unix seconds). The app replaces the file on startup, job transitions and periodic progress updates.

The file is a snapshot. If the app stops or cannot write to disk, the last record may remain. Confirm the timestamp and job in Studio—Y Photo before delivery. This method avoids the Run Shell Script permission and timeout. The installed workflow requires a separate live check.

[shortcut-status.sh](../scripts/shortcut-status.sh) is an optional helper for the **Run Shell Script** action. Paste its contents into the action using /bin/sh. No input is needed. Connect **Get Dictionary from Input** to the result and read the status, task, percent or age_seconds fields. The helper can also run from Terminal.

The helper reports the latest recorded import, cull, edit, export or folder check. A saved running status may be stale after a crash. Check the age and open Studio—Y Photo to confirm. Open Studio—Y Photo to resume an interrupted or unfinished export. For an incomplete export, check the skipped files and available disk space. A cancelled job reports cancelled. Empty or duplicate filenames, malformed lists and inconsistent file counts report unknown. If the receipt includes sizes or file identities, both lists must be complete. Older receipts may omit both. Repeated device and inode pairs return unknown. If work counters are present, both must be valid integers. Fewer completed tasks than planned returns unfinished. Task counts and file counts can differ when a preset also produces an XMP. A gallery creation error reports incomplete even if the JPEGs were saved. The helper checks the recorded result only. Confirm the files in Studio—Y Photo before sharing. Check status before relying on the percentage, since an incomplete job can reach 100%. With no catalog or no matching jobs the helper returns no_library or no_jobs. A database access failure returns unavailable.

This action only queries the catalog. SQLite may create shared locking files for an existing WAL database. It does not launch an import, write photos, return paths, return error messages or read API keys. No shortcut is installed automatically.

### Match edits across a shoot

1. Open a photo in **Edit**. Press **⇧J** or click **Reference**. This appears when another edited photo is available in the shoot. You can use a photo outside the current filter. Type part of a filename, preview matches with the arrow keys and press Return to pin one. **J** alone jumps to a photo for editing.
2. The pinned edit stays on the left as you adjust the right photo or move through the filmstrip. Use **Zoom both** to check detail and drag to pan together. **Fit both** brings the full frames back. **Swap** exchanges roles when the reference is in the current filmstrip.
3. Choose **Copy settings…** to check the source and destination. The starting selection copies Presence, Tone Curve and HSL. Exposure, white balance, masks, crop and healing stay with the destination unless you select those groups. Confirm **Paste to 1 photo** to apply to the active photo only, even with a larger selection. **Cancel** leaves both edits alone.
4. **Before**, split views and individual retouching tools temporarily hide the pair. Choose **Resume comparison** to return. If you open the pinned photo itself, choose another frame to see both again. Click **Remove reference** to finish.

Auto-sync pauses while a photo is pinned. Removing the reference restores the previous Auto-sync choice. Explicit batch actions and export still use their own selections. The pin lasts for this editing session.

### Preview photos without leaving the library

- In **Library → Photos**, focus a result with Tab and press **Space**, or click its expand icon. **Preview** above the results opens the last visited match or the first visible one. The preview is also available from **More from this shoot**.
- Press **←** or **→** to browse. Choose **Compare** to hold the current photo on the left and move through the remaining photos on the right. Narrow windows stack the pair. Comparison stays within the current page or album strip, including results from different shoots. The originals, picks, ratings and batch selection stay unchanged.
- Click **Open** for the active photo in Loupe. When you came from a search, use **Back to photo results** to return to the same filters and photo. **Escape** closes the preview without leaving the library.
- Choose **Presets** to see base looks on the active photo. Switch examples with the thumbnail row or use the full **Preview on** menu. AI adjustments are applied separately in Edit.
- In **Export**, the file count and selected presets stay in the footer while you scroll through naming, size and watermark controls. More than one file can be produced per image.

### Review and compare in the Mac preview

- In **Cull → Grid**, turn on **Photos only** to hide filenames and ratings. Eye warnings stay visible. Hover over a photo to check its pick flag. Use the size slider to fit more photos or see more detail. The app remembers both preferences.
- Use the arrows in the bottom bar to move the outline. Rate, pick, reject, clear a flag or set a color for the outlined photo. **Auto-advance** moves on after the decision saves. Click the undo arrow to restore the last decision and return to that photo. The single-photo bar steps aside during multiselect and on closed burst stacks.
- In **Loupe**, use **Photo details** to show or hide face crops and review information. Drag the edge of the panel to resize it. Turn off **Filmstrip** for a larger image. Edit remembers its own filmstrip setting.
- In **Edit → Adjust**, open **Looks**. Pick a thumbnail and drag the divider to compare its base rendering with the original. Arrow keys move the divider and double-click centers it. **Cancel** keeps your last choice. **Choose look** sets the starting point for AI edit. **Browse** shows larger thumbnails and selects a look in one click. Check the photo scope before running AI edit.

### Set up your workspace in the Mac preview

- Drag the inner edge of **Library**, **Photo details** or **Edit** to change the panel width. Double-click the divider to restore the default. With keyboard focus on the divider, use the left and right arrow keys, hold Shift for larger steps or press Return to reset. Each width is saved separately. A smaller window temporarily limits their size.
- Use **Picks** or **5 stars** in Library to display matching photos across shoots. Choosing a shortcut replaces the current filters. Click it again to show all photos. Flagging and rating are independent.
- Hover over a recent shoot to pin it. Hover over a pinned shoot to unpin it. Continue shows the position of the last photo you viewed in that shoot.
- In **Edit → Adjust**, choose **Quick → Customize**. Select your sliders and click **Done**. **All** restores the full list. **Changed** temporarily filters to values that differ from the AI edit. Click **Changed** again to return to your previous view.
- The histogram button in **Adjust** makes more room for sliders. It remembers your preference for Adjust.

### Find a photo in the library preview

- Press **⌘K** and type a shoot name or filename. Move through the results with **↑ ↓** and press **Return** to open one. **Escape** returns to your work.
- Pin a shoot from its cover to keep it in the sidebar. When there are no pins, the sidebar shows recent shoots. Click **Workflow** to fold away the stage filters. Choose **Continue** to reopen your last photo.
- Choose **Photos → Photos only** for an uncropped contact sheet. Click the same button to bring back filenames, flags and ratings.
- In **Edit**, Option-click **Tone**, **White balance** or **Presence** to focus on that group. Option-click it again to show every group. The sliders keep their values.
- Open a preset and choose **Compare**. Drag the divider, or focus it and use the arrow keys. Double-click to center it.

### Cull with the keyboard

Press **Tab** to enter the photo grid once. Use **← →** for adjacent photos, **↑ ↓** for rows and **Page Up / Page Down** for a screenful. **Home / End** move to either end of the row. Hold **⌘** with Home or End to jump to the first or last photo in the grid.

- **Enter** opens a photo or expands a burst. **Escape** collapses an expanded burst. A decision shortcut on a closed burst reveals its photos first. Choose a frame and press the shortcut again to apply it.
- Use **P**, **X** or **U** to pick, reject or remove a flag. **1–5** set a rating and **0** clears it.
- Press **F2** (or **fn–F2**) on a photo to reach its visible controls. Use **← →** to move between them, **Enter** to apply a decision or **Escape** to return to the photo. On narrow tiles use the number keys for stars.
- Press **Tab** again to leave the grid. In Edit, focus **Style Intensity** and use arrows for small changes or **Home / End** for 0% and 150%.

### Prepare previews for offline review

While the drive is connected, open **Cull → Select**, choose photos and click **Previews**. This includes only selections visible under the current filters. To prepare the whole filtered view, choose **Cull options → Prepare previews…**. Clear filters first for the entire shoot. Check the count before choosing **Prepare**. Cloud originals may download.

- Studio—Y saves review JPEGs on this Mac at the 2,048-pixel detail setting. Cropping and source size can reduce the final dimensions. The summary counts reused files separately from newly added bytes.
- **Stop** finishes the current photo and keeps completed previews. Reconnect missing originals and choose **Try again**. Preparation pauses before a new render if free space is below 8 GiB plus 32 MiB of headroom. Photos with blink repairs and preview-only records are excluded.
- Once ready, use **Open Loupe** or **Compare**. Keep your originals for full-resolution inspection and export. These files live in the preview cache. Edits and cache cleanup can invalidate them. Import any external XMP curves into the catalog first. Prepare again before traveling if you changed the shoot.

### Browse a burst and check focus

In Mac preview 1.3.24, open Loupe, Compare or Shortlist. Use the arrows to move quickly. The screen preview appears first. Pause on a photo for the detailed rendering. Press **Z** in Loupe or Compare to inspect at 100% as soon as the image is ready. Press **Z** again to fit. If the detailed request fails but the screen image loads, **Screen preview** appears. Reopen the photo before making a critical focus decision.

### Align the same detail in two photos

In Mac preview 1.3.28, double-click a detail in Loupe, Compare or Shortlist to enlarge it. Double-click again to fit. In Loupe and Compare, **Z** zooms toward the pointer. The percentages refer to decoded preview pixels. For critical sharpness checks, confirm the final full-resolution output.

1. In Compare, drag one enlarged photo. Both panes follow the same relative position even if one frame is vertical. Each pane stops at its own image edges.
2. If the people moved, hold **Option** and drag one photo to align it independently. Release Option and drag normally to move the pair together. **Fit** resets the alignment. This only changes the view.
3. Use the small overview on the active photo to jump to another part of the frame. Tab to the overview and use the arrows for small steps, Shift and arrows for larger steps or Enter to center. With the overview focused, Option and arrows move one photo independently. Tab away to resume keyboard photo navigation.
4. Use **F** for detected faces. That mode follows a unique face match in a burst. Relative zoom alone cannot tell whether the same person is in both photos.

### Straighten without black corners

New automatic corrections and new angle changes on photos without a custom crop or healing spots now trim the empty corners. Studio—Y keeps the center and the original aspect ratio before applying any aspect preset. This removes a small amount of the outer image. Inspect people near the edges before delivering a group photo.

An upgrade leaves existing framing intact. For a previously straightened photo with empty corners, note the angle, reset it to zero and reapply it. For a custom crop or healed photo, inspect and adjust the crop manually to protect the composition and spot positions. The original file is unchanged.

### Pin a photo in Compare

Press **C** in Grid or Loupe to compare two frames. To choose the pair yourself, select two with Command-click first.

Starting with Mac preview 1.3.34, Compare looks for a visible open-eye alternative first when one is eligible. Otherwise it chooses the closest visible frame in the same burst, even if a second camera interrupted the sequence. On a tie it looks forward. Without a burst partner it uses the next photo, or the previous one at the end. Your filters still apply.

With three or more visible photos, you can hold one in place.

1. Click the pin on either photo or press **R** to pin the active photo. Look for **Reference** and a pin on its thumbnail. It stays on its original side, even when you go back to an earlier frame.
2. Press **← →** or use the chevrons to replace the other photo. The arrows skip the reference and stop at the ends of the review. With a pin, **Option-←** and **Option-→** skip the remaining photos in the candidate’s burst. Ungrouped frames advance individually. You can also click a thumbnail or press **J** to search by filename or photo number. **#50** selects the fiftieth photo in this review.
3. Press **F** to check faces. A unique burst match follows the same person. **No match · Fit** shows the whole frame when the person is missing or uncertain. Use Escape to fit both photos.
4. The outlined photo and the filename in the review bar tell you which photo will receive a rating, flag or color. Click a photo to make it active. Pinning holds its position and leaves its rating editable. With Auto-advance enabled, a rating moves to the next candidate. **⌘Z** undoes the decision without bringing a displaced candidate back into a pinned pair.
5. Click the other pin to change your reference. Click the filled pin to unpin. Press **C** to leave Compare. The last pair remains selected. The pin ends when you leave Compare.

When comparing three or four selected photos, or when only two photos are available in the review, the arrows move between the visible photos. The pin appears only when there is another candidate to browse.

### Face Light in the Mac preview

New JPEG edits with **Starter Profile** or **True-to-Life Wedding** use an updated Face Light treatment when a main face is detected. It restores some color in muted highlights and limits the effect on white fabric, deep shadows and saturated lighting. When several main faces are present, it uses a gentler highlight adjustment to preserve the lighting differences between people.

Use **Face Light** in Edit to change the strength. Setting it to zero removes the treatment. Inspect **Before** and **After** for clipped highlights or unusual stage lighting. Auto adjustments cannot reconstruct missing detail.

Opening a saved edit, exporting it again or moving a local slider keeps its previous processing version. Running a new automatic edit can update an existing automatic treatment. Manual settings remain in place. The new automatic treatment is specific to JPEGs. RAW rendering and personal profile training are unchanged.

When a main face spans 40 pixels or less on its shorter side, newly rendered Before and After previews use print-quality JPEG sampling to keep fine color detail. This can increase preview storage. Existing cached previews stay in place until regenerated. A reduced preview still cannot show every detail of a full-resolution export.

### Review a group portrait

Press **F** on a photo in Grid to open Loupe at a detected face. Use **F** and **Shift F** in Loupe or Compare to move forward and back. The controls over the photo also work with a pointer. **Escape** fits the image. Selecting a crop in Photo details focuses that face. The inspector scrolls to the selected face as you move through the group.

Review starts with closed eyes, then partial, uncertain and open eyes. Faces with the same warning appear from left to right. **Uncertain** means the detector could not assess the eyes. A side profile or a small background face can produce this result. A frame can contain both a warning and an uncertain face.

In the 1.3.16 preview, press **C** from Loupe to compare the same person across frames. Each close-up shows its own eye check. Click a photo or press the left or right arrow to choose which frame to rate. When the person is matched, both close-ups stay in place through rating, auto-advance and undo. In Grid, Compare temporarily replaces the filter bar with rating controls. Return to Grid to see your filters again.

**Burst match** means the app could follow one face within this burst. New culls use motion and face size in both directions. The app does not identify people by name or connect separate bursts. Existing culls keep their saved tracks. Always check the match visually before using a different frame for eye repair, especially when people cross.

**No match · Fit** shows the whole photo when a match is missing or ambiguous. Return to the previous photo to continue with your chosen person. To switch to someone in the active photo, choose **Review faces** or press **F** when faces are available.

Choose **Refine photos → Uncertain eyes** to include unassessed people, even when the main subjects have open eyes. The same filter in Shortlist counts proposed picks only. Neither filter changes decisions.

#### Repair closed eyes

In Cull or Loupe choose the frame with the pose you want. **Swap with open eyes** switches the whole selection. **Repair eyes…** keeps this photo and opens a side-by-side review. This second choice also works when an all-open alternate exists.

In the 1.3.13 preview, press **C** in Grid or Loupe with one photo active. Compare prefers the visible open-eye alternative for that photo. An explicit selection of two to four photos takes priority. If the alternative is outside your current view, Compare keeps the adjacent photo behavior. Press **F** to follow the same face across the pair. Check that the match is correct, especially when two people cross. **Shift S** exchanges flags and ratings, even if the open-eye photo is already the pick.

1. Compare **Original** with **Use eyes**. Choose a face thumbnail or use **←** and **→**. **Home** and **End** reach the first and last source. Check that the identity and expression match. Tracking follows position within the burst and can be wrong. **Next person** moves through the remaining faces. **Back** retains your choices. A missing preview must load before you can proceed. Try **Retry** or choose another photo.
2. Choose **Repair eyes**, or **Enable Fix Blink and repair** on first use. This enables the local setting until you turn it off in Settings. AOS checks the eyes again after blending. If any required repair fails, the group stays unchanged.
3. Inspect the saved proof in Loupe. In preview build 1.3.14, **Repaired** shows the same photo in Loupe and Key faces. **Original** restores the capture and its eye checks. The culling record stays intact. Export an edited JPEG or TIFF to deliver the repair. An XMP alone cannot contain these replacement pixels.

4. In preview build 1.3.15, go to **Edit**. **After** uses the repaired photo with your adjustments. **Before** keeps the capture. Press **F** to compare faces, starting with matched repairs. Use the arrows to check the next person.
5. Open **Proof sheet** and expand a photo marked **Review eye repair**. Choose **Check repair** or press **F** to check the repaired faces against the original. Arrows step through repairs. Press **Esc** to return to the full photo. Choose **Include in export** or press **I** to change the delivery selection. The close-up is available when the repair has saved face positions and the photo has its original framing. For a crop, rotation, flip or older repair without positions, inspect the full proof at **100%** or **200%**.
6. If **Repair unavailable** appears, restore the repair file or undo it in Cull. If you changed repairs while an export was paused, start a new export and review the previous output folder separately.

The source must be in the same tracked burst, within 1.5 seconds, with a compatible pose and measured open eyes. Missing timestamps, ambiguous tracks, blur or manual rejects can prevent a match. Closed eyes take priority. A frame flagged only for partial blinks can also be reviewed. The tool cannot replace an entire face or borrow from an unrelated photo.

For a quick comparison in Loupe, move focus off the buttons and hold **Space** while viewing the repair. Release to return. Press **M** or choose **Outline repairs** to see which regions changed. Inspect both eyelids and surrounding skin before delivery.

**Eyes from** identifies the source file when the recorded face position matches. Earlier repairs may lack that information. **Preview** alone makes no claim about the source or eye state. If the proof fails to load, use **Retry preview** or switch to **Original**. **Undo fix** removes the active repair and leaves any previously written TIFF on disk. Trying again creates a separate file.

### Sync across changing light

In Edit, select a source and the other photos, then open **Sync settings**. Choose **Look only** to copy Presence, Tone Curve and HSL. Each destination keeps its basic exposure, tone and white balance settings, along with its crop, masks and healing. A curve can still change the apparent brightness. Check the highlights and skin before delivery.

Use **Limit to source scene** when the selection crosses scene boundaries. This keeps only checked destinations that share the source’s scene ID. With a larger selection, search by filename and choose **Keep only checked matches** to exclude everything outside the results. Searching alone leaves hidden selections intact. Verify the destination count before applying. A failed request preserves the choices for retry.

### Review a shortlist

In **Cull**, open **Shortlist** after the first cull. **Variety** spreads picks across scenes and can stop below the requested number. **Exact count** ranks eligible photos and requires enough candidates. Both work across the shoot, including photos hidden by grid filters.

- Compare **Picks**, **Added** and **Set aside** before applying. **Uncovered** shows photos in scenes with no proposed pick. Its count is photos. The summary counts scenes.
- **Check eyes** includes warnings on smaller faces, even when the main subject’s eyes look open. A squint can trigger a warning. Inspect the photo before deciding. **Skip closed or partial eye warnings** excludes these from automatic selection. Uncertain and unmeasured eyes remain eligible.
- Open a photo and choose **Inspect faces** or press **F**. Step through the group with **F** and **Shift F** or the on-screen arrows. White corners mark the person whose eye status is shown. The viewer starts with likely blinks and keeps faces that cross the frame edge. **Escape** first fits a zoomed photo, then returns to the same thumbnail. Left and right arrow keys change photos.
- **Uncertain eyes** counts proposed picks with any unassessed eyes, including smaller faces. These remain eligible even when you skip warnings. Open the filter and inspect the photos before applying the shortlist. Photos without a detected face are separate and do not appear in this filter.
- In Grid or Loupe, hover over **Swap with open eyes** to see the alternate filename. Click or press **Shift+S** to exchange flags and ratings. The alternate must cover the main subjects with open eyes. If either decision has changed, review both photos again before retrying. Holding the shortcut down cannot toggle the swap repeatedly. A single person's usable eyes may still be available for an optional repair when a whole-frame swap is unavailable.
- Open a preview, then use the left and right arrows. **Pin to shortlist** reserves one slot, including for a flagged photo. **Leave out** excludes the photo from this proposal. **All** includes eligible photos that were outside both selections. Search by filename in groups larger than 12.
- Pins and exclusions apply to this shortlist only. Locked decisions and existing unscored picks stay protected. **Keep** updates pick flags, leaving ratings, originals and edits unchanged. Refresh if the shoot changes while the sheet is open.
- **Undo shortlist** restores the latest changed flags, including after reopening the app through **Shortlist → Undo last shortlist**. Later manual decisions are skipped. Another shortlist that changes flags replaces this undo record. A new cull or resetting to ingest clears it.

## Undo automatic culling

**Update before using Undo cull on an edited shoot.** Older builds could discard saved edits when clearing cull results. Use a build containing both the [engine fix](https://github.com/eyerke/aos-photo-community/commit/2caafe5) and the [updated confirmation](https://github.com/eyerke/aos-photo-community/commit/2456412). Updating cannot reconstruct edits already lost.

Wait for the shoot's current task to finish. Undo cull clears automatic scores, groups, reasons and suggested decisions. It also clears the undo history for review, bursts and shortlists on that shoot. Locked manual decisions, Develop settings, crops and previous exports stay in place. A shoot that has only been culled returns to ingested. Edited, written and delivered shoots retain their stage.

If the app reports a failure, check the shoot before retrying. The updated interface uses a dedicated action so it cannot accidentally trigger the older engine's destructive reset.

## Verify Apple integrations

Use a disposable catalog with public photos. Keep the Mac Photos library separate from simulator tests.

1. Export three web JPEGs. In the receipt, preview the second file and choose **Reveal in Finder**. Confirm that exactly one item is selected. Press Space and compare the Quick Look filename with the receipt. A successful launch alone does not establish selection. This check avoids a separate Finder AppleScript request that can time out.
2. With VoiceOver enabled in a test session, activate **Export**. Check that the heading is announced before the presets. Verify checkbox states, file count and completion. Preview a saved image. Escape should return to its row, then to Export. Confirm the spoken count and sync warning in **Add to Photos…** and cancel. Verify the zero-added result. Keyboard and accessibility-tree checks cannot verify speech.
3. To test PhotoKit on Apple Silicon with Xcode, an installed iOS simulator runtime and the engine Python environment, run the following with two public JPEGs containing ICC profiles. Override the device type and runtime identifiers using `--device` and `--runtime` as needed.

```sh
engine/.venv/bin/python scripts/verify-photos-simulator.py first.jpg second.jpg
```

The script creates a new simulator and deletes that device on exit. It compiles the production save function into a writer with add-only permission. A separate reader verifies names, counts, pixels and ICC profiles after denial, grant, revocation and restoration. Photos can rewrite metadata. The test permits those byte changes. Check the Mac permission dialog, duplicate suppression and partial retries separately in an isolated Mac account.

To build a local status shortcut, review the [shell action](../scripts/shortcut-status.sh) first. The command invokes Apple’s shortcut signing service. It does not install the shortcut.

```sh
engine/.venv/bin/python scripts/build-status-shortcut.py "AOS Photo Status.shortcut"
```

Import the file in an authorized account and inspect the single Run Shell Script action. Import can sync through iCloud. The action needs permission to run scripts. Run the action once in Shortcuts and respond to any permission prompt before scheduling it.

For an unattended status read on macOS, use the local command below. It waits up to three seconds for the read-only helper and works without installing a Shortcut. The Python file and `shortcut-status.sh` must stay together.

```bash
python3 scripts/photo-status.py
```

To test an installed action, find its identifier with `shortcuts list --show-identifiers`. Verify the action and the local command point to the same library. A variable set in Terminal does not redirect the installed action. Use only the UUID of the trusted status workflow. The following check runs that workflow once and then reads the current local result.

```bash
python3 scripts/photo-status.py --check-installed "$STATUS_SHORTCUT_UUID" --timeout 5
```

Standard output always contains the local JSON. Diagnostics go to standard error. Exit 0 means the local query succeeded and any requested comparison matched. Check the JSON status separately for job completion. Exit 1 means local status is unavailable. Exit 2 means the installed check timed out, failed, returned invalid data or disagreed with the local record. The default five-second limit applies to the native command only. Stop a pending run in Shortcuts before retrying. A job that changed between reads may require another check after it settles.

For acceptance, verify a completed export, an interruption and the recovered export. Compare the task, status, percentage and age. Reject extra fields, including paths. A local result alone cannot pass the installed Shortcut check.
