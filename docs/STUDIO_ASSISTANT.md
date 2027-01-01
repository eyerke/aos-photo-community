# Studio assistant

Open the floating button or press Command-Shift-J. The current photo appears above the message field. Use + to attach a different frame from this shoot. Minimize to work on the photograph, expand to inspect a reply, or use the menu for Workflows, Look Library and External agents.

## Resuming an interrupted Studio delivery

Use the existing unfinished export in the shoot. Studio checks previously saved files and the reviewed selection before accepting Resume. A changed review now returns a conflict without hiding the original job. If settings change while the retry waits to start, the retry carries the original recovery point forward. Restore the intended settings before retrying, or start a separate reviewed delivery if those changes are deliberate.

During a reviewed Studio export each frame is checked again just before publication. Check skipped files before sending the gallery. A changed frame may be held back while other frames finish. These safeguards apply to reviewed Studio deliveries. They do not guarantee agreement with an external Lightroom render, inspect external RAW changes throughout a render, or give MCP permission to resume automatically.

## Which photo is first?

Use `list_photos` with `selection=shoot` and `offset=0` for the first photo in the shoot grid. The grid follows catalog order with filename as the tie breaker. This can differ from capture chronology on a multi-camera import. The shortlist, stars and edit filters preserve that relative order. Story requests follow the photographer’s saved story sequence. A temporary search or a different open view in the Mac window does not change the agent's scope. Ask which group the photographer means if it is unclear.

Connect one shoot at a time. Use External agents to renew temporary access or use `list_shoots` and `select_shoot` in library mode. Reload the client’s MCP connection if its configuration still points to an older bridge.

## Recovering a shoot after an interruption

Keep the original `batch` value **before** submitting a batch. If the response is lost, reconnect to the same shoot with photo details and call `batch_status` with that value. Never automatically repeat a proposal.

| State | What to do |
| --- | --- |
| unused | The ticket belongs to the active plan and has no receipt. Confirm the scope before submitting. |
| waiting | The proposal is in the current queue. Review or dismiss in Studio. |
| opened | Studio released the proposal for review. Check actual edits or exported files with the photographer before proceeding. |
| dismissed | The photographer dismissed this request. Do not retry without a new request. |
| interrupted | A queued receipt survived but the proposal is no longer in the session. Reconcile work, then prepare a new plan if requested. |
| unknown | No retained receipt in this shoot. Never infer that nothing happened. |

Up to 128 receipts per shoot persist in the local catalog, retaining pending tickets first. Removing the shoot removes its receipts. They retain catalog IDs and fingerprints, never image bytes, destinations or profile names. Only the original ticket and renewed details access permit a lookup across sessions. No prior session authorizations transfer.

`changed` counts targets whose catalog settings or flags differ from queue time. `missing` counts targets absent from the catalog, not disconnected drives. `sampleChanged` checks a sample independently. Before opening a batch, Studio checks membership, order and tracked settings again. If they differ, dismiss and prepare again. These checks do not detect external changes to RAW bytes or Lightroom files. For `propose_batch_first` reviewed through Studio 1.37's bridge, check `completion` separately from the proposal state. While the state stays `opened`, `saved` confirms the entire proposed batch committed and `partial` confirms a smaller reviewed subset. The numeric `saved` field reports how many photos that approval committed. It is historical, so later adjustments or removal of edits do not reverse the count. It says nothing about Lightroom output. A missing count or `unverified` is inconclusive, including for older receipts and other operations. Never infer completion from `changed`.

## Shoot-wide MCP review

MCP 1.33 adds the `finish_shoot` prompt and six tools. The app keeps final approval. This workflow starts in an authorized shoot and uses the existing editing engine.

1. Open the shoot and allow photo details. Call `prepare_shoot` for `shoot`, `shortlist`, `stars` or `story`. Check the four counts. Rejected or misfire frames are excluded first, then imported adjustments are protected, even with a prediction. Remaining frames are split into first edits and edited photos. Samples are the first, middle and last entries in each batch. These positions are not a lighting or quality assessment.
2. Process `propose_batch_first` from the highest offset down. Wait for the photographer to review and run the edits. Refresh the plan when complete. Replanning invalidates all earlier tickets.
3. Choose an edited sample by handle. Use `preview_match` on individual targets with preview permission. Use `propose_create_profile` with photo and profile to draft a versioned look on this Mac. The photographer saves it. This is a single-photo appearance estimate, not model training.
4. Use either `propose_batch_match` with reference and strength (the sample is excluded) or `propose_batch_profile` with the saved name and strength. Review the targets and preview changes. Check skipped frames separately.
5. Reconcile approvals before replanning. For numbered JPEG/TIFF copies use `propose_batch_delivery` with format, prefix, start and long_edge. Add the batch offset to the initial sequence number. For Lightroom, check `lightroom_readiness` separately and review `propose_lightroom` in Studio. Its scope is independent of batch exclusions.

Tickets hold up to 1,000 frames apiece and are spent on queueing. The queue holds eight proposals. A reconnect, timeout or refreshed plan requires new tickets. Check actual edits before retrying. Only first-edit batches have a persistent saved count. No automatic replay. External agents receive no write authority, folder paths or profile inventory from these tools.

## Reviewing agent edits

Use `pending_edits` to inspect the session’s waiting group recipes. Send the current revision and a complete replacement adjustment map to `revise_pending_edit`. The photos stay fixed. Review the new proposal in Studio before applying. “Less than that” softens the last preview adjustment.

## Work on the latest additions

Ask “Show my latest additions”, then “Brighten just those”. Or ask “Make the photos we just brought back warmer”. Studio reads the additions from the last saved shortlist change in the current shoot. A six-photo preview can represent a larger group. Open a thumbnail to browse it. Confirm the number in the adjustment preview before applying.

A full shortlist summary can include existing flags. Be specific about additions when that summary is on screen. A later shortlist change or missing flag can invalidate the preview. The latest undo record can identify up to 1,000 additions, including swaps. It cannot reconstruct a chain of older additions. Creating missing first edits is a separate approval. Undoing a later adjustment keeps those first edits. Undo shortlist changes flags separately.

## Conversations, projects and assistants

Open Studio and select the **history** icon beside its title, or type “Open my chats.” Search titles and message text. The project and assistant tabs also search their instructions. Pin frequent chats, rename them from the pencil, or archive and restore them. A second confirmation can delete an archived chat and its own example copies. This leaves photo edits and the original images alone.

- **New conversation** in the header starts a fresh conversation in the current project or with the current assistant. **New chat** in the main Chats list starts from Studio defaults. A chat is saved when you send a message or save its settings. Choose **Temporary chat** to leave the conversation out of history. Edits you deliberately apply still affect the catalog.
- **Projects** group conversations in this shoot. Open a project to see its chats or start another. Use the pencil to change its brief, guidance, examples and editing profile. Chats follow the current project settings. A project can use an assistant.
- **Assistants** are reusable across shoots on this Mac. Keep private client examples in the project. Reference copies added directly to an assistant and Look Library examples are available wherever that assistant is used. A reusable assistant cannot point directly at a shoot frame.
- **Chat settings** open from the chat title. Set a name, attach a project or assistant, or override the brief just here. Choose a version of a saved Studio profile in the Library or an open shoot. Changes to one preference take priority in the order chat, project, assistant. A newer profile version needs an explicit selection.

### Try an editing brief

Enter “Warm and bright. Keep skin soft. Protect highlights. Show the histogram.” The form shows the recognized changes before saving. Plain style phrases map to bounded slider moves. “Soft skin” lowers global texture and clarity. It does not detect or mask a face. Separate ideas with periods. Expand the summary to see phrases stored only as notes. **Editing help** controls whether replies guide a beginner or show precise values.

Add up to six examples to each chat, project or assistant. Use an edited frame from the shoot, a Look Library reference or **Add from Mac** for a JPEG, PNG or WebP. Local file imports produce metadata-stripped reference copies up to 1,280 pixels along the long edge. A linked shoot frame uses its current edit.

Say **“Edit this photo”** or choose **Preview look** to preview the chosen profile plus recognized adjustments. Without a profile Studio uses the recognized adjustments, falling back to the first example if there are none. Click an example or say **“Match example 2”** to use that reference plus the adjustments in place of the profile. The order is chat examples first, then project, then assistant. These actions target the current photo. Review the preview and choose Apply separately. Regular requests for a specific adjustment still use the normal editor.

### Make an assistant from an edit

Open a photo in a saved conversation. Try **“Make it brighter and warmer”** followed by **“Keep the brightness, halve the warmth.”** With the version you like on screen, say **“Make this my assistant called Daylight.”** You can also click **Create assistant from edit** alongside the preview or immediately after Apply while Undo is available.

1. Check the adjustments you want to reuse. **Brighter** shows the exact exposure change. Uncheck **Warmer** if the color was specific to this photo. The assistant makes relative changes to each photo's starting edit.
2. Choose a thumbnail to see the changes on another edited photo in this shoot. Switch between **Before** and **Preview**. Testing leaves both photos unchanged and preserves the original approval. You can still save when there is no second eligible photo.
3. Choose **Save assistant**. Only the name, chosen adjustments and protected controls carry over. No photos, messages, approvals, profile links or client project are copied. **Done** returns to the original chat. **Start a chat** opens a new conversation with the assistant. Switching conversations leaves the old preview behind.
4. **Add instructions, a profile or photos** opens the assistant's settings. These additions will be available across shoots on this Mac. Keep client examples in a shoot's project. A written preference such as “Darker” replaces the saved adjustment for that control. Protected settings take priority. Expand **Adjustments from a preview** or **Adjustments from an applied edit** to inspect the numbers or remove them.

In another chat, say **“Try my Daylight assistant on this photo.”** Check the source and preview before applying. Or choose the assistant in a project's settings to use it in new chats there. For instance, “Keep white balance. Lift shadows.” in the project keeps the original colors while adding the assistant's exposure change and the project's shadow adjustment.

This shortcut captures a supported one-photo light, color or detail edit. For a group, a mask, a crop, a profile match or an old chat, start a fresh single-photo slider preview first. Temporary conversations don't create reusable assistants. These saved preferences do not train the editing model.

### Try a look from another conversation

Open an edited photo or [review a saved selection](#return-to-a-selection), then click **Looks** beside the message field. You can also type “Show my saved looks.” Find a chat or project in this shoot or a reusable assistant on this Mac. Use the arrow keys to inspect results, Return to focus one and Escape to go back. If two results share the best matching name, select one. Canceling leaves the draft in place.

- “Use example 2 from the Candlelit reception chat.” Studio matches that example plus recognized adjustments. A linked example inside your selection stays out of the edit.
- “Match the lighting from my Wedding editor assistant.” Choose a pinned profile version and its instructions, or use the instructions alone if it has no profile. Check the light, color or full look options. A set saved as light only keeps that restriction.
- “Use the last preview from the First look chat.” This reuses the last supported single-photo slider proposal as relative changes. The proposal may never have been applied. Masks, geometry, group approvals and freeform messages cannot supply these values.

Check the count and protected settings, then choose **Preview**. The source, current chat and selection can each protect controls. A request for a single photo during a group review stops for clarification. A request for a selection from a single frame does the same. To start using these settings permanently, edit the chat setup separately.

Review the actual photos before **Apply**. A changed source or inherited brief requires another preview. **Undo** remains available immediately after Apply even if the source subsequently changes. Reopening history restores the conversation and selection without granting permission to write. Wait for **Saving…** to finish before closing the app. Browsers that honor unload warnings can ask before interrupting a save. A forced close may lose an unfinished save.

### Try a saved version on other photos

Start from an edited photo or a selection you have brought back for review. Finish or dismiss any pending preview. Open **Looks**, choose a chat from this shoot and choose **Compare versions**. Select the source comparison if the chat has several. You can also ask directly.

- “Compare versions 1 and 3 from the Open shade chat on my selection.”
- “Try version 2 from the Open shade chat on this photo, color only.”
- “Compare versions 1 and 2 on these photos” uses the current chat.

Numbers can be words too. “Try the second version from the Open shade chat on my selection” and “Try version two from the Open shade chat on my selection” refer to the same edit.

The chooser uses a saved single-photo comparison with two to eight versions. The numbers refer to that comparison, even after later replies. The destination keeps its starting edit. Studio tries the relative slider changes for the full look, light or color, subject to protections in both conversations and the selection. It leaves out the source photo. Masks, crops, prior approvals and conversation instructions do not transfer.

Choose a thumbnail for the proposed version. Use **Compare with** and drag the divider or move it with the arrow keys. The readout compares the two versions on the displayed photo. Switch example photos to check different lighting. If protected settings leave no changes, choose another version or another part of the look.

**Preview** checks the selection again. The sample is one photo. Check the photo count and the set before choosing **Apply**. **Undo** restores the set together. A changed sample or conversation requires a new preview.

### Set up an assistant in your own words

From a saved conversation, try one of these requests.

- “Create an assistant called Evening portraits. Keep white balance. Lift shadows.”
- “New project called After sunset. Soft skin. Punchy.”
- “For this chat, keep the shadows. Rich colors.”

Review the name, instructions, profile version and examples in the sheet. **Cancel** keeps your draft in the composer. Creating a project or assistant starts with empty links and examples, even inside a client chat. Choose which photos belong there. The third request appends to the current instructions for review. Saving a new brief in this chat retires the previous Apply button. Render a new preview to use it. Temporary chat keeps these setup commands out of storage.

### Match part of a look

Open an edited photo in a chat with examples. Choose **Look**, **Light** or **Color** and click an example or the profile button. **Light** can adjust exposure, shadows, highlights and contrast. **Color** can adjust temperature, tint, vibrance and saturation. Both leave texture and clarity alone. Choose **View reference** to inspect the source. Compare **Before**, adjust the strength and check **What changed** when available. You can also ask “Just the lighting”, “Color only” or “Full look” while a matching preview is open.

- “Keep white balance” leaves the temperature and tint sliders alone. “Keep colors” also holds vibrance and saturation. “Keep highlights” leaves that slider alone. “Protect highlights” asks for a reduction.
- Recognized exclusions in the assistant, project and chat all apply to a match. A setting protected by one layer stays protected even if another layer requests a change. **Look** still respects exclusions. A partly matched profile skips its separate finishing effects. An unsupported restriction can pause the preview until clarified.
- These are controls on the recipe. A brighter exposure can still change how the colors look. Use the mask tools for a particular area. A separate direct slider edit, a different tool or an external agent does not inherit a global lock from this chat.

**“Edit the reception photos like example 2, light only”** opens a review. You can also ask **“Use my look on the whole shoot”**, or specify a story, flagged photos or five-star photos. These matches operate on existing catalog edits. Rejected photos, misfires and the source frame of a linked example stay out. Visual matches are estimates. If Studio cannot identify a single candidate, select frames individually from the eligible photos. None start selected in this fallback. Check the number in the preview, then apply or dismiss. Undo restores the last applied recipe while it is still current. Lightroom handoff stays separate.

### Review reception photos

Ask **“Show me the reception”** to browse likely photos, or **“Edit the reception photos like example 1, light only”** to start a set review from an example in this chat. The same local search powers both. Search shows at most 100 matches. Set review uses all eligible matches, excludes the example and restricts a saved brief to edited photos.

- **Matches** includes direct clues such as a band or a wedding cake corroborated by another frame. **Unsure** groups weaker clues such as guests photographed around the same time. These start unchecked. Timestamps come from the cameras. A stage, a table or a clock can be misleading.
- Use **Inspect** to see a large photo. You can also focus a thumbnail and press Space. Use the arrow keys to move, **Choose** or **Chosen** to toggle one photo and **Done** or Escape to return. Removing a photo while inspecting keeps the sequence stable.
- Try “Show uncertain photos”, “Just the cake”, “Leave out dancing”, “Only after 6 pm” or “Between 17:30 and 18:15”. Scene and time filters only narrow your chosen set. Music and dancing share a category. Times use the displayed camera minute. Ranges include the endpoints, and before and after exclude the named minute. A range across dates needs individual review.
- To add a missed photo, use the magnifying glass to browse eligible photos by filename or time. Choose individual frames. **Undo selection change** reverses the last adjustment. **Restore suggested matches** returns to direct suggestions.
- Check **Chosen**, then preview. Applying an edit and exporting copies are separate decisions. **Stop search** abandons the read job. Saved chats keep typed refinements with the conversation. You can return to a checked set without repeating the search.

### Return to a selection

If you press Return while Studio is still opening photos or finishing an edit, the message stays in the composer. Check the selection once Studio is ready, then press Return again. Studio never sends that draft automatically.

1. In a saved chat, choose the photo stack below a reply, or say “Resume my selection.” The most recent saved set opens with current edits. Use the small photo count under an earlier reply to return to that point. In a reopened chat, “Where were we?” also offers the last saved set.
2. Check the photos. Missing, rejected, misfired or unedited photos are unavailable. No substitutes are added. Larger sets have **Available** and **Chosen** tabs and a search within this set. Up to three available photos appear directly. You can narrow by time or uncheck photos individually.
3. Choose the current chat look, choose a reference, or say “Make these a little brighter.” Use **+** to match another edited frame in this shoot. Drop, paste or choose a JPEG, PNG or WebP for a one-time reference. Its pixels stay out of saved messages. Add it in **Chat settings** to keep a reusable example. If a linked reference is in the set, it stays unchanged. A separate image file has no catalog ID and cannot exclude a matching original automatically. A light-only selection still protects color and detail. Additional protected settings in today's instructions also apply.
4. Choose **Preview** and check the count again. Only **Apply** updates the approved catalog edits. Use the **Back to chat** close button to leave them alone. If a photo or the chat settings changed in another window, reopen the chat and check the selection again.

This works with nonempty, explicitly reviewed groups of up to 1,000 photos for ordinary slider and look adjustments. Each typed refinement keeps the previous reply's set for branching. Changes to individual checkboxes update the current reply. Temporary chats do not keep history after closing. Older messages without saved membership cannot reconstruct it. Delivery, tools and automated workflows require their own review.

### Resume or branch

Reopen a conversation to see the saved messages and the last available photo. “Where were we?” recalls the last request. **Preview these changes** tries eligible relative slider moves on the current edit. “Half the warmth” can refine a saved proposal on the same frame. Earlier renders, batch approvals, active tools, undo tickets and export confirmations do not resume. A preview after other edits may look different. Compare it again before applying.

Use the branch icon under a saved reply to open a separate chat through that reply. For a live conversation use **Chat options → Start a new chat from here**. A branch has independent history and copies of chat-level imports. Links to the project and assistant stay shared. Both chats edit the same catalog photos. Branching a conversation does not duplicate or roll back a photo.

The local catalog holds saved chats, instructions and imported reference copies. Catalog backups may include these. Automatic history does not send transcripts or examples to a provider or modify a profile. An explicitly enabled online planner still handles eligible current requests. Avoid entering secrets. In a conflict, retry a failed write or save a separate transcript copy. A conflict copy omits private file imports owned by the other revision. Keep the window open until recovery succeeds.

## Try versions of one edit

Open an edited photo and ask Studio to “Make it brighter and warmer.” The comparison starts with the saved edit. Nothing is applied while you experiment.

1. Say “Keep the brightness, halve the warmth.” A second preview appears. Choose a numbered photo to revisit a version. **Fine-tune** changes the strength of one adjustment or resets it to the saved value.
2. Say “Also add contrast.” Then try “Compare with version 1.” Drag the divider between the two versions. The one on the right is the proposal. **Compare** lets you choose another version or the saved photo for the left side.
3. Try “Split the difference” for a midpoint between the compared settings, “Use the color from 1 and light from 3” for a combination, or “Undo the last tweak” to step back. Ask “What changed?” for the differences. “Show me the histogram” measures the current proposal.
4. Use **Apply** to save the chosen edit. Check the photo count first. **Dismiss** leaves the saved edit alone. **Undo** after applying restores the prior catalog settings.

These versions cover ordinary light, white balance, color and detail sliders. A set keeps its original members and exclusions. When you change examples, open an earlier version on that new frame before comparing it. Individual review decisions belong to one proposal and need fresh review after a revision.

Up to eight versions share the initial ten-minute preview window. Switching to a different preview or restarting the engine ends the active proposal. Saved photo history and saved profile versions are separate. Profile, reference, local mask, crop and external agent tools keep their own controls. Trying versions leaves training and Lightroom files untouched.

### Reopen a comparison

Return to a saved chat and click **Compare 3 versions** on the photograph. The number reflects how many versions you tried. Or select the original photo and say “Compare versions 1 and 3” to reopen its most recent comparison in this chat. Opening the card adds no new message. Typing a request keeps it in the conversation.

- Click a step to inspect its adjustments. Start a new chat from that step to explore another direction with only the versions available then. The two chats still share the catalog edit.
- Drag the divider to compare. Say “Split the difference” to try a midpoint. Check the proposal on the right and use **Apply to 1 photo** to save it or **Dismiss** to leave the catalog alone. **Undo** is available after applying in this session.
- Studio saves the slider moves, protected settings and fingerprints of the starting edit and previews. It recreates each preview locally and checks them all before offering a fresh Apply. The comparison stores no image bytes or approval. Finish or dismiss another open proposal first.
- If the source edit changed, a photo is missing, an instruction now protects a setting or a preview cannot be reproduced, Studio stops. To try the old slider moves on the current edit, expand a step and choose **Preview these changes**. Inspect the result again.

This works for newly saved comparisons of two to eight compatible light, color or detail previews on a single photo. Temporary chats, earlier transcripts without the checks, batch proposals, borrowed looks, profiles, masks, crops and external tool sessions do not restore a comparison.

## Check a gallery before delivery

Ask “What should I check before delivery?” or choose **Gallery review**. Try “Preflight my edited photos” or “Review my shortlist before Lightroom” to narrow the selection. You can also choose five stars. Finish or dismiss an open proposal first.

1. **Review** shows each flagged photo once. Photos with both face and nearby-frame evidence come first. **Pairs** shows differences where either frame could be intentional. Filtering by an issue can show evidence from both groups.
2. **Inspect face** checks the estimated area. Choose **Keep this light** to remember that version, or try a preview. Return a kept photo to review at any time. **Compare frames** opens the exact comparison. An edit still requires separate review and approval.
3. **Send summary to chat** returns counts and visual examples. While it is the latest reply, click a topic or ask “Show me just the backlit ones”, “What about temperature shifts?” or “Show me the pairs.” This revisits the same snapshot. If the selection or image changed, use **Check gallery again**.
4. Check coverage. An incomplete frame lacked a preview or one analysis failed. An unedited photo may still have a readable camera preview. Photos without a close match or reliable face measurement require visual judgment. A clean list does not certify a delivery.

An in-app check can rebuild missing edited previews from available local files using the saved recipe. Cloud-only originals and blink patches are excluded from this recovery. Agent scans use existing previews only. It does not train the profile, apply a change, approve a gallery or write XMPs. Saved story proofs have a separate lighting check.

### Brighten one face

With an edited photo attached, ask “Brighten her face without touching the background” or “Dodge this face.” Studio checks that photo for deep shadows or backlight, then tries three strengths of a soft exposure brush. If it finds more than one face, choose the person in the paired crops. Studio cannot tell who you meant by “her.”

1. Compare the face crops and the full photo. If the first preview still looks dark, Studio tests stronger versions and can offer **Gentle** and **More light**. Gentle stays selected until you switch. If a stronger version risks losing detail or offers too little improvement, Studio explains why it withheld the option.
2. Click **Show brush** to see the feathered area. Check the hairline, eyes, clothing and anyone nearby. The brush follows an estimated face area and can include some surroundings. A narrower brush can concentrate the light near the middle. Look for an uneven patch. Switch strengths to compare with the overlay off.
3. Expand **Measurements** for the change in face brightness and the surrounding scene. A warning that clears means the preview crossed a measurement threshold. Inspect bright colors and shadows yourself. Only some faces in a group may be measurable.
4. Choose **Apply to this photo** to save the chosen brush in the catalog. Use **Undo** to restore the earlier recipe. **Finish in Lightroom** is separate. Check the editable brush in Lightroom before delivery. Undo in Studio does not remove an exported sidecar.

For a group of photos, follow “Show me just the backlit ones” with “Brighten those without touching the background.” You can also choose **Face only** in the correction sheet. Open a photo to compare strengths, then choose **Include**. Changing the strength or the person removes that photo from the selection until you include it again. You can mix strengths in one review and undo them together. Highlight protection stays on. Studio allows one face brush per photo. It skips uncertain placement, protected edits and unsupported repairs. If it cannot offer a brush, switching to **Whole photo** is your choice.

### Check the brush in Adobe Camera Raw

For a downloaded camera RAW on a Mac with Photoshop installed, choose the person and strength, then **Check in Camera Raw**. Open Photoshop with no documents. Choose **Compare in Photoshop** and allow Automation if macOS asks. Studio gives Photoshop two temporary copies and their XMPs. The original, your sidecars and Lightroom catalog stay in place. Studio removes its working folder when the request ends. Photoshop can keep its own recent-file list or cache.

Switch between **Studio** and **Camera Raw** to see how the same adjustment renders. Check the face crop, nearby people and bright colors. If another strength is available, checking it in Photoshop renders another pair. Switching between completed results in that comparison is instant. Return to Studio to choose a strength. Closing a comparison does not apply a change. If you go back mid-render, Photoshop can finish in the background.

The check appears for eligible local face brushes. It skips DNGs, JPEGs, cloud placeholders, linked files, existing adjacent XMPs and files over 1 GiB. A color warning can come from part of the background inside a face box. The two brightness numbers describe the preview. They do not define an ideal skin tone. Lightroom Classic may render differently. **Finish in Lightroom** remains a separate choice.

### Match the change in face brightness

If Camera Raw adds at least three more levels of light than Studio, choose **Match Studio lift**. Studio tests up to two softer Lightroom brush settings on temporary copies. It measures the change in brightness within the selected area, from each renderer’s own starting point. No target complexion is assumed.

1. Compare **Studio**, **Camera Raw** and **Matched**. Read the increase in each row. The face may start brighter or darker in Adobe. Judge the photograph as well as the numbers. Check any remaining color warning.
2. **Choose matched brush** keeps the Studio strength for the preview and assigns the softer exposure to the editable XMP brush. **Reset XMP** returns to the original setting. Changing the person or strength also clears the choice.
3. Apply only after reviewing. Approval saves a local edit with undo. **Finish in Lightroom** writes separately. If Studio cannot verify a closer result, it withdraws the match action for that comparison. Try Gentle where available, leave the edit alone or work manually. A temporary connection error lets you retry.

Ask **“Will this look the same in Lightroom?”** with a catalog photo open. Studio reads the current recipe and explains any measurements from when you approved the brush. Changes to the rest of the edit can make those readings stale. The answer does not run Photoshop or check your Lightroom catalog.

Ask **“Is my shortlist ready for Lightroom?”** or **“Which faces should I check in Lightroom?”** for a read-only check. Without a named group, the check covers the shoot. It reports files to skip and can show the first six eligible photos using Studio’s original face-light strength. These are review suggestions in catalog order. A matched setting can still need attention. No handoff is queued.

### Try a correction on just one group

After a gallery check, ask “Show me just the backlit ones.” Close the results and ask “Lift those but protect the highlights.” Or choose **Preview fixes** directly. You can target one issue at a time, including deep shadows, bright highlights and strong reds. If “those” could mean several groups, choose one. For differences between neighboring photos, choose the reference in a comparison.

- **Protect highlights** starts on for shadow lifts. The extra check looks for areas turning near-white and color channels losing detail. It estimates risk at preview size. Already clipped areas may stay clipped.
- Each photo gets a separate trial. **Compare lighting** shows the current edit beside the proposed change. For a group portrait, check the paired crops. The number beside each pair is the change in median brightness in that estimated area on a 0–255 scale. It says nothing about a person's ideal skin brightness. **Whole photo** moves sliders across the frame. Changing which face to check clears that photo's selection.
- A brighter face can still be in shadow. Check any remaining warning and the full picture before choosing **Include**. Leave intentional lighting out. Studio skips kept decisions, incomplete checks and photos without editable previews. It never substitutes a different photo.
- Nothing starts selected. Review up to 60 choices, apply the ones you want and use **Undo** in chat to restore the previous recipes. If a preview expires or the underlying edit changes, check it again. **Finish in Lightroom** is a separate step for writing sidecars.

## Edit a set in plain language

Choose the amount of help during setup or in the chat menu. “I’m new” explains the next step, “I know the basics” keeps tips short and “I’m experienced” shows exact changes and waits for questions. Expand chat for a photo canvas, live adjustments, a filmstrip and the Import, Choose, Edit, Story and Lightroom views. Compact chat keeps a draggable comparison.

1. Select an edited frame or attach a finished example. Paste or drop a JPEG, PNG or WebP, choose a photo from Look Library, or use a saved story proof. For a file, type the request before attaching it or reuse the attached reference in a follow-up.
2. Try “Edit all reception photos like this image.” Studio suggests candidates from the available previews and capture times. Music, dancing and performances close together are useful clues. A quiet meal may be missed. A band earlier in the day can be a false match. Review the thumbnails, remove any mistakes, and use Show whole shoot to add omissions. You can clear the list and start by hand.
3. Choose up to 1,000 eligible photos. If they need first edits, Studio asks separately before starting the local recipes. Those first edits persist even if you later dismiss or undo the match. An existing photo edit can be a source without being included in the group.
4. Preview the look. Studio estimates changes to light and color for each eligible photo from preview statistics. Use Before or the comparison slider, adjust strength or ask for a change. The canvas shows one actual example. A protected or uncertain example may be skipped in favor of another selected frame. Review the count and skips. Weak matches are omitted from group edits. Match quality varies with scene, camera and available render.
5. Apply saves the reviewed adjustments locally. “Apply this style to the rest of your photos?” appears after an eligible edit. Saying yes starts another review. The follow-up excludes photos already changed. With a reference, Studio recomputes changes per photo. With a slider adjustment, it reuses relative changes. Check the final count on Apply.

A newer preview replaces the earlier approval. Previews expire after ten minutes. Studio checks scope and recipe revisions before writing. Undo works in reverse order across restarts if the current recipes still match. History holds the latest change and up to 11 prior adjustments within a 32 MiB history budget. Culling, backup, starting recipes and writing files are separate jobs outside this undo stack.

## Check this edit

While a proposed edit is visible, choose **Check this edit** or ask “Did I go too far?”, “How do the faces look?”, “What did that do to her skin?” or “What should I consider next?” The check is local. It compares the proposed render with the current catalog edit of that photo. In a set this checks only the frame on screen. Use **Review previews** for the rest of the set.

1. Look at the two photos. Choose an area below them. **Zoom in** uses the same position on both sides. An amber dot marks a proposed change worth checking for tonal detail.
2. Check the outline. Studio estimates locations once on the current edit. It may find faces, cheeks, sky, light or dark fabric, or a background patch. An area can contain unrelated objects. Face numbers run left to right within this photo. A cheek requires reliable landmarks. If a location is missing or wrong, choose **Point to an area** on the proposed version. Drag a box to measure that exact part of the proposal, then choose **Save to chat** to keep the reading with the pending edit. This shortcut is unavailable on the gentler version because the meter reads the original proposal.
3. **Measurements** shows brightness, color movement, the range of the middle 80% of brightness values and any increase near a black, white or color-channel limit. A bright patch can lose tonal separation even before it clips. Use these numbers to decide where to look. Intentional bright light, deep shadows and strong colors can be exactly right.
4. For a single editable slider proposal, **Gentler** appears only if a smaller render passes the same checks. Compare both strengths. **Back to preview** keeps the original proposal without writing. **Apply gentler edit to 1 photo** saves the displayed alternative to the local catalog. Use **Undo** in chat to restore the previous recipe. A delivery, if requested, still has its own review.
5. Crops, straightening and version restoration can change framing and are excluded. Multi-photo proposals, local tools and color effects do not get a new one-photo application button. An unavailable or changed preview must be reopened. Nothing here trains a profile or writes a sidecar.

**Reading a group photo.** Ask “What did that do to her skin?” If several faces are visible, Studio asks you to choose a thumbnail. Both versions zoom to the same face. Use the left and right arrow keys on the thumbnails to move through the group, or Home and End to jump to the first or last. Switch between **Face** and **Cheek** to compare the overall light with one small sample inside the face. **Full photo** keeps the current measurement in context. **Whole photo** changes the measurement.

On a Mac, a second pass can find smaller faces. A reflection or a distant guest can appear. If glasses, hair, a turned head or low detail get in the way, Studio may show just the face. Confirm the outline before judging color. A missing sample tells you nothing about the person’s skin. The thumbnails come from the local preview. These checks do not identify people, save landmarks or train your profile.

**Checking another detail.** Brightening a face may also push light fabric toward white. Follow **Check light fabric** to see the same patch in both versions. Studio suggests one unvisited warning at a time for the proposed edit. Opening another area changes only the comparison. For a direct comparison, try “How does her dress look after this edit?” or “What did that do to his suit?” The estimates cover light or dark fabric and cannot identify a garment. Check the outline. When a sample is unavailable, choose another area or use the movable spot meter. Questions such as “Did we blow out her dress?” still open that meter on the pending edit.

## Check color before writing XMPs

On **Write to Lightroom**, **Check color** appears when selected edits may look warmer in Adobe. The first version covers two Sony bodies with the built-in starter edit. The count changes with your selection. Review up to 12 at a time. Without Photoshop you can use the filenames to inspect these photos in Lightroom. A missing warning says nothing about other color or lighting problems.

Open Photoshop with no documents and choose **Compare in Photoshop**. On a wide display you can see Studio, the current XMP and an alternative together. At smaller widths use **Current XMP** and **As Shot** to switch. Include only the alternatives you prefer. Saving changes the planned Lightroom settings in Studio. **Undo** restores the last saved set before writing. Check the destination and write separately. Undoing a catalog choice does not rewrite an exported file.

When you ask whether a group is ready for Lightroom, **Review the files** opens only the eligible photos in that report. Changing a choice clears any earlier catalog check and replacement confirmation. Your destination, selection and draft IPTC text stay in place.

## Check Lightroom color across a shoot

Ask **“Which photos might look different in Lightroom?”** or **“Check Lightroom color on my shortlist.”** The chat menu also has **Lightroom color check**. The scope can be the whole shoot, shortlist, five-star photos or story.

1. Check the scope and eligible count. Pick six or twelve examples, or all available if fewer. Studio prioritizes possible warm shifts for up to half the requested sample, then looks for variety across camera models, scenes, lighting estimates, lenses and capture order. It does not assume that a camera or a particular temperature means something is wrong.
2. Open Photoshop on this Mac with no documents. Choose **Compare in Photoshop**. The check uses temporary copies and runs one photo at a time. Pause after a photo or resume after an interruption. Closing the sheet discards its unsaved work. A changed selection or recipe can require a fresh sample.
3. Open a photo. Studio stays on the left. Switch the right side between the planned XMP and the camera’s **As Shot** setting. When checking flagged photos from the Lightroom handoff on a wide screen, the middle view keeps the planned XMP visible alongside an alternative. Use the left and right arrows to move between checked photos. Click a detail to magnify every preview together. Drag to pan or use the arrow keys with a photo focused. Switch versions to check the same area. Click again or press Escape to fit. This enlarges the previews, so use the RAW to assess fine focus. A color difference can be intentional. Examine skin, neutrals and shadows before choosing.
4. For one photo, **Refine in Photoshop** tries temperature and tint on that RAW. For several photos, finish the initial comparisons and choose **Refine color…** when available. Studio lists eligible photos with substantial remaining color differences. It leaves your included choices alone. Click to skip any photo, then confirm the count. **Pause** finishes the current photo. **Resume** continues the remaining selection while the sheet is open.
5. Photoshop checks temporary copies. It runs up to four comparisons for white balance. On eligible photos, Studio can try one more comparison with an editable point curve if the color correction would change brightness too much. If only one channel risks losing shadow detail, a sixth comparison can check a small lift in that channel. Studio checks the Adobe render against both the original settings and the white balance trial. Check **Refined** for the actual Adobe preview, Kelvin and tint. **White balance + curve** puts both adjustments in the XMP. **White balance + curves** adds the named channel adjustment. If As Shot improves color but makes brightness appreciably worse, review the displayed gaps. Try **Match light in Photoshop** if available. Open **What changes in Lightroom** to see the measured differences. Check people, especially small faces, before saving. If a curve fails, the earlier verified choice stays available.
6. Include only the versions you prefer. Reopen any included photo to remove or switch its choice. Save the choices together or discard them. Approval tickets last ten minutes from each comparison and the sample expires after fifteen minutes. Start a fresh check if it expires. Saving changes Studio’s catalog. One **Undo** restores the previous catalog choices. Review and write sidecars separately in **Finish in Lightroom**. Catalog undo leaves files already written to disk in place.

### Ask about the planned XMPs

In **Lightroom color check**, pause after a photo or finish the comparisons. Use the search field above the previews. This is a local, read-only search of the checked examples in this window. It does not start another Adobe job, change a choice, send a chat message or share your question or face crops with an agent.

The usual grid offers alternatives. Search results instead show what you plan to send. Each photo starts with **Current XMP** until you include a specific alternative. Change or remove a choice to update the results. Use **My choices** to see just the included versions. These remain pending until you return to all previews and save.

- **“What should I check first?”** opens **Review first**. The first three photos rotate between uncertain readings, faces, whole-photo brightness and color. Each type uses its own scale. A photo appears once even if it has several differences. **See all** opens everything still waiting for review. A link to a darker or brighter group appears only if at least three examples and a majority of the measured photos point the same way.
- **“Which faces still look darker?”** checks each detected area against its own Studio edit. **Face brightness** shows both directions. Small Studio crops, when available, show which areas were measured. Check for faces in artwork, missed people and mixed lighting. **“No face reading”** finds photos without usable face readings. An empty result gives no assurance about unmeasured people.
- **“Which photos look brighter overall?”** uses the direction of the whole frame's median shift. **“Color differences”** checks the overall color gap. Differences can be intentional.
- **“What was held back?”** includes failed correction attempts and partially successful face trials. **“What still needs work?”** shows the remaining differences and incomplete readings for planned versions. An earlier hold alone does not put a photo in that queue.

Open a result and use the arrow keys to step through the matches. **Back to results** returns to the grid. **All previews** or **Review all before saving** shows the whole sample again, including choices outside the filter. Search supports one question at a time and cannot select, approve or write files. Unchecked photos remain outside the results.

**Check detected faces** opens the measured areas alongside the comparison. The numbers follow the visible tab. Ignore a painting or a bystander to remove that area from face findings and new manual brush selections for this check. Click it again to restore it. Other face numbers stay the same. Recheck your brush selection after changing detections. Existing brushes and pending individual retries stay protected. Original readings, safety checks and whole-photo differences still include the full scene.

**Mark reviewed** moves past the exact planned version. It leaves edits, delivery approvals and training untouched. **Reviewed** lets you return a photo to the queue. **“Show all differences”** includes differences you already reviewed. Switching a choice or changing the detections clears that photo’s mark. Rebuilding or closing the sample clears all marks and exclusions.

### Check brightness across several photos

Ask **“Which photos from my shortlist might look too bright in Lightroom?”** or **“Which photos might look darker in Lightroom?”** Check the scope and finish the initial Photoshop comparisons. This checks a sample in both directions. It can miss problem photos elsewhere in the shoot.

1. Choose **Match light…** when available. Studio lists each eligible starting preview, prioritizing changes to face brightness. The starting version can be **Current XMP**, **As Shot** or **Refined**. Previously included photos are left alone. Deselect anything you want to skip.
2. Confirm the count. Photoshop can run up to three comparisons per photo. Pause after the current photo or resume unfinished photos while the sheet and previews are still valid. If the source or starting version changes, compare again.
3. Open a result to compare **Balanced** with its starting version and Studio. Check faces, skin color and highlight detail even when the overall difference is smaller. **Light held** explains why a curve was withheld. You can still review the earlier versions. Only include a version you want to keep, then save and use **Finish in Lightroom** separately.

MCP clients can propose the sample. Sharing measurements is off by default. When enabled for that request, the same session can read the measured subset for that scope while the sample is open. Results include relative color differences and any new clipping risks. They exclude Adobe images and approval keys. Never infer the quality of the remaining gallery from this sample.

## Match faces in Lightroom

New centered straightens keep the Studio framing in the planned Adobe crop. Studio checks both Photoshop previews for differences in zoom before suggesting a face adjustment. Existing edits keep their original crop settings. If you change a crop in Lightroom, the new edges take precedence when you read the XMP back.

With a single edited RAW attached, ask **“Why are their faces so dark in LR?”** or **“Match faces in Lightroom.”** You can also open a measured example in a Lightroom color check. Use a local RAW and open Photoshop on this Mac with no documents.

1. **Compare in Photoshop** renders the planned XMP and As Shot. You can start from either eligible version, a verified **Refined** preview, or a **Balanced** preview that still differs on a face.
2. Check the thumbnails. A detector can find people in a painting, a poster or a reflection. When Studio detects several areas it starts with none selected. Choose only the people you want or **Select all**. A single detected face starts selected. Only differences of at least eight brightness levels qualify. Studio compares each person to their own appearance in the Studio edit.
3. Choose **Match 1 face in Photoshop** or the displayed count. Studio tests separate soft exposure brushes on temporary copies. The first check takes up to four render pairs, or five when it must reproduce a separate white balance beneath a curve. Other detected faces are checked for unintended changes. You can try another selection after a held group trial.
4. Open **Faces** or **Light + faces**. Choose **Whole photo** to check the surroundings. Click a thumbnail to compare Studio, the exact starting version and the proposed adjustment. A person you chose may still have no brush. Check each face, skin color and edges. To remove a brush, choose **Preview without this face**. To restore it, choose **Preview with this face**. Photoshop verifies the new combination. If the check fails, the last verified preview stays available. To remove the last brush, switch to the starting version.
5. Save or include only the version you prefer. **Light + faces** keeps the curve, its white balance and any associated color adjustment. **Balanced** or **Refined** remains available without the new brushes. Switching views is separate from changing the included version. Changing the brushes on an included version requires fresh approval. **Undo** and **Reset XMP color** affect the catalog choice. **Finish in Lightroom** separately handles sidecar writes. The Studio edit and personal profile stay unchanged.

The check can hold a face when it is too small, too close to another person, already near the target, or when a change could damage color or detail. It skips uncertain framing, unsupported geometry and existing masks. A held face can remain quite different. A trial can improve the people while the background still looks different.

MCP can request a Lightroom comparison. Only after separate permission can the proposing session read anonymous offsets, the indices that received brushes, background spill and the overall color comparison. The face trial adds no crops, brush coordinates, settings, approval keys or Adobe images to agent results. Existing preview access still lets the client see the Studio preview.

## Match the light in Lightroom

Ask **“Why does this look darker in Lightroom?”** on an edited RAW. You can also open an example from the shoot check. Start with **Compare in Photoshop**. The Studio edit stays on the left. Look at **Current XMP**, **As Shot** and, when available, **Refined** on the right.

- If the color is close enough and brightness still differs, choose **Match light in Photoshop** on the version you prefer. Studio repeats the chosen render and tests an editable point curve on temporary copies. It may also try a single color adjustment for a strong blue, aqua, green or purple difference. Up to three additional pairs of Camera Raw renders are needed.
- If **Balanced** appears, compare the face, clothing and background. Expand **What changes in Lightroom** to see the settings. A smaller brightness gap can come with a slightly larger color gap. A face reading covers only the detected area. No detected face means no face check.
- Choose **Use Balanced for XMP** for a single photo. In a sample, choose **Include Balanced** and save the reviewed choices together. Switch back to another version or close without saving to keep your current settings. **Undo** restores the earlier catalog choice. **Reset XMP color** also removes the curve and color mix. Run **Finish in Lightroom** separately to write files.

If the framing differs too much, the color is still far off, your adjustments are protected or a trial might cost detail, Studio can withhold the option. If the original file changes after approval, review it again. A new adjacent sidecar stays protected. Resetting an approval leaves any previously delivered XMP alone.

An agent can explain shared readings and suggest which example to inspect. Only the person in Studio can start the Adobe comparison and approve an adjustment. The measurements describe these previews on this Mac. Check the actual result in the destination catalog.

## Preview the planned XMP

Attach one edited local camera RAW and ask **“How will this look in Lightroom?”** or **“Preview this XMP.”** Studio opens the current edit first. On a Mac with Photoshop open and no documents, choose **Compare in Photoshop**. Studio makes a temporary copy with the planned settings, including supported delivery choices you already approved. It never asks Adobe to open your original. Camera Raw shows what Adobe rendered from that packet. A Lightroom catalog with different settings can still look different.

- Click either photo to zoom both. Drag or use the arrow keys to move together. Click to fit. **Hold to compare** puts Studio in the other pane while held. A face thumbnail switches both photos to the same area. Check people manually too. The detector can miss people and mistake other details for faces.
- **How to read this comparison** explains the measurements. The overall shift describes direction. The median absolute difference also counts regional shifts in opposite directions. A face reading is the median brightness within a detected area. A smaller gap to the Studio preview does not guarantee good skin color or more flattering light.
- If the light differs and the controls are eligible, **Try matching light in Photoshop** checks an editable point curve, sometimes with a small cool-color adjustment. It can take several renders. The trial is withheld when checks fail. You can switch between **Current XMP** and **Closer match** without losing the zoom or selected face. Check the color warning, residual differences and unmeasured people.
- **Keep current** closes the comparison. **Use for Lightroom** saves a reversible delivery choice for this photo only. Studio’s edit and profile stay unchanged. **Undo** in chat restores the previous choice. **Finish in Lightroom** still handles the actual file review and write.
- Reconnect an offline original or resolve existing sidecars through your normal Lightroom workflow. Never discard an existing sidecar just to run a preview. Protected or manually adjusted settings can prevent a trial. This comparison excludes DNGs, imported edits, rejected photos and face swaps. If Studio can’t verify the framing, it withholds measurements and matching.

## Compare Lightroom color on one photo

Open an edited camera RAW in the catalog. Ask **“Why is this orange in Lightroom?”**, **“Will my colors match in Lightroom?”** or **“Compare As Shot WB vs XMP.”** The same comparison is available from **White balance**. It requires a downloaded RAW, editable temperature and tint, and Photoshop with Camera Raw on this Mac. Leave Photoshop open with no documents. Studio skips DNGs, existing adjacent sidecars, protected edits and unsupported recipes.

1. Choose **Compare in Photoshop**. Studio uses two temporary copies. One gets the planned XMP. The other uses the white balance recorded at capture. The catalog’s estimated temperature is never treated as Adobe’s reading.
2. The left image stays on Studio. Switch the right image between **Current XMP** and **As Shot**. Check faces, intentional warmth and colored light. Expand **Color readings** for measured coverage and warnings. These are Camera Raw previews. A Lightroom catalog, display profile or later adjustments can change the result.
3. For a noticeable cast, **Refine in Photoshop** can test a third choice as described above. Choose **Use Refined for XMP** or **Use As Shot for XMP** only after viewing that version. Each save button appears only when the comparison supports that change. A held result still lets you inspect both photos, keep the current settings or return to the neutral sampler. No detected faces means no face check was possible.
4. This saves one local delivery choice. Your Studio preview, profile and originals stay the same. **Undo** in chat reverses the choice. Ask **“Reset XMP color”** to remove it later. A later change to the bound white balance or recipe can make it inactive. **Finish in Lightroom** separately reviews and writes sidecars. Reset and undo do not change previously written files.

**Working with an agent.** Only an in-app confirmation starts Photoshop. When reviewing an agent request, an optional unchecked box lets that session retrieve the measurements for up to ten minutes. Leave it off for a private comparison. Normal preview permission already lets the client see the Studio preview. The comparison never returns Adobe images, approval tokens or sidecar contents to the agent. An outside client can retain anything it received.

## Check white balance

Open one edited catalog photo and ask “Why does this look so yellow?” or choose **Check white balance** in chat. When reviewing a proposed look, “It’s too blue” still refines that proposal. Resolve the proposal before checking the saved edit.

1. Pick a spot you know should be white or gray under the light you want to correct. A neutral card works well. Fabric, reflected colors and intentional warm light can mislead. Never use skin as a gray reference.
2. Move the pointer over the image. The magnifier shows roughly what the engine will measure. Click inside an even area. From the keyboard, focus the photo, move with the arrow keys, hold Shift for larger steps and press Enter. A sample reads the current catalog edit even if an alternative is visible.
3. If there are two different light sources, choose **Check a second spot**. If the spots disagree, verify both objects and the lighting. Click a spot row to replace that sample, or remove it to test the other one alone. No whole-photo change is offered when the references conflict.
4. Compare **Before** with **Balanced** and, when there is a distinct weaker option, **Gentle**. Use **Side by side** to see both photos without pins. Check faces and the background. Open **RGB readings** for the measured medians and actual temperature and tint shifts. A lower cast at one spot can still look wrong elsewhere.
5. **Keep current edit** leaves the catalog alone. **Apply to 1 photo** updates just the approved catalog recipe. Use **Undo** in chat to restore it. Reopening or resampling replaces the earlier choices. An expired or changed preview needs a fresh check. This action writes no sidecars, modifies no originals and teaches no profile.

## Check a proposed set

Try “A little brighter on the whole shoot.” With a multi-photo adjustment, reference match or supported look in chat, choose **Review previews** or ask “Show me the contact sheet.” The sheet renders six pairs at a time on this Mac. Ask **“Which ones might lose detail?”** or “Check every photo” to start checking the entire proposal. The same check is available inside the sheet. You can pause after the current render, check the visible page, retry an unavailable photo or continue through the set. Use the arrow keys to move between pages or available comparisons. Local mask, geometry and standalone effects use their own preview controls.

1. Switch between **Before** and **After** or open one photo for a side-by-side view. Before is the current catalog edit. **Check light** filters to previews where the proposed change puts more pixels near black or white. A bright lamp or an intentional silhouette can be fine. These are whole-preview measurements. They cannot establish RAW clipping, identify a particular face or guarantee a Lightroom rendering.
2. On a flagged photo, **Try a gentler edit** tests half then quarter strength for the proposed slider changes. Any separate color grade stays fixed. Studio offers the first variant that clears the warnings, measurably reduces every flagged edge and avoids material increases beyond both the catalog and batch edit at other edges. If neither qualifies the current proposal stays available. You can also type “a touch warmer” or “highlights −15” for one photo. Each typed instruction starts from the chosen version or the batch proposal. **Reset** returns to that proposal.
3. Choose **Include** individually. A changed or reset preview needs a fresh decision. **Include unflagged** adds eligible, already checked photos across pages. It skips unavailable, unchecked, flagged, individually adjusted and explicitly removed frames. A warning never prevents a deliberate individual choice. Review the exact included set again, remove any exceptions, then apply. One Undo restores the applied subset. Nothing here retrains a profile or writes a Lightroom sidecar.
4. **Discard review** drops the selections and corrections in a new review. The original proposal in chat still refers to its whole set. For eligible slider edits, [save the review](#continue-a-saved-review) before you leave. The ten-minute deadline for that proposal stays fixed. Successful renders give checked selections ten minutes from the latest render, capped at thirty minutes from the original proposal. Failed checks do not extend the deadline. Replacing the proposal, quitting or letting it expire requires a fresh preview. If a save is interrupted, check the catalog and Undo before doing more work.

### Edit only the darker or brighter photos

In an edited shoot, ask **“Brighten the dark photos in my shortlist, leave the others alone.”** Studio measures the current catalog edits locally. Choose **Why these photos?** for the rule and exclusions. The bars show the measured photos from dark to bright. **Before** shows the average brightness under each image. **After** shows the effective slider change, including any rounding or limits. Neither view writes an edit.

- **“Brighten the dark photos”** uses a cutoff. There may be no matches. **“Brighten the five darkest photos”** ranks the available images and can include a photo that already looks right. The count belongs to the selection. Use **“by 0.2 EV”** to specify an exposure change.
- **“Warm up the dark photos”**, **“Lift shadows on the darkest five photos”** and **“Recover highlights in the bright photos”** change the named setting only. A dark background can be intentional. For faces, ask **“Fix dark faces in my edited photos”** to use the separate face review.
- Specify a shortlist, five-star photos, saved story or current selection. In a story the targets are the corresponding catalog edits. The saved story proof stays unchanged. An unqualified request uses the open selection or displayed search results when available, otherwise the shoot. A requested selection must exist.
- Open one photo for a closer comparison or a personal correction. To change the proposal as a whole, close the grid before making choices and say **“Half as much”** or **“Just the darkest three.”** These follow-ups use the last live proposal and keep the original ranking. An excluded, locked or unavailable photo never gets a replacement from outside that ranking.
- **Include** the photos you want. Check the final list and apply once. One **Undo** restores those catalog recipes. You can [save an unfinished review](#continue-a-saved-review) before leaving. Reopening requires new previews and approval. Lightroom output remains a separate explicit step.

The brightness check uses average weighted RGB on small, upright previews of today's edits. The dark cutoff is 34% and the bright cutoff is 68%. The default exposure step is 0.12–0.45 EV, increasing with distance past the cutoff. This is a whole-photo heuristic. It cannot tell a deliberate silhouette from a missed exposure. Studio skips frames with a saved **Keep this light** decision conservatively, even if that decision referred to an earlier face preview. Check those individually.

### Choose a version per photo

Start with an edited selection. Try “Compare versions one and three from the Open shade chat on my selection.” Replace Open shade with your conversation name. Choose **Choose a version per photo** in the comparison. If a group preview already has multiple slider versions, ask “Let me choose a version for each photo.” You can also open its review sheet. The source photo stays out of its own match.

1. Open a photo. Choose a number or press a number key from 1 to 8. The original version numbers stay in place even when a protected adjustment makes an option unavailable. A new version replaces the batch moves on that photo. Each starts with the same catalog edit.
2. Try “The third version and exposure +0.05” in the single-photo field. A new instruction replaces that correction. Choose **Before** to compare with the current catalog edit or **Batch** to compare with the starting proposal. Expand the plain-language differences for the measured slider changes. **Reset** restores the batch preview for that photo.
3. Use **Include** to accept that exact preview for final review. **Skip photo** leaves it out and advances where possible. A new version, correction or reset clears approval. **Changed** shows individual exceptions. **Skipped** shows explicit omissions. Neither is brought back by **Include unflagged**. An image that fails to decode needs a successful retry and a new decision.
4. Check the per-version totals and photo list on the final screen. Apply saves that mix in one catalog change. One Undo restores the previous recipes. The original proposal is retired when you save the review. Unsaved decisions are temporary. Starting a new group variation in the destination chat uses that chat’s own version numbers.

### Continue a saved review

1. In a regular chat, choose or skip a photo in a batch slider preview. You can also change the version or fine-tune a photo. In the grid, choose **Save for later** or press **⌘S**, then **Save and close**. Closing with unsaved choices offers the same option. The review stays in this chat on this Mac.
2. Choose **Resume** in the chat, or ask **“Pick up where I left off.”** From a new chat, choose a saved review in this shoot. Conversation history also marks chats with a saved review. A temporary chat keeps history off.
3. Studio checks the scope and instructions and opens the page you saved. It renders the visible page and rechecks your chosen previews against today's edits. Use **Saved** to inspect them. Skipped photos stay out. A changed preview needs a new decision. If a saved choice cannot be checked, retry it or include only the photos you can verify.
4. Choose **Include saved** to include all verified saved choices, including any you deliberately chose with light warnings. Or include individual photos. Check the exact list and version counts before applying. Applying clears the draft. Undo restores the prior catalog edits.
5. To keep the last saved version when closing an updated review, choose **Discard changes**. To remove the draft, use **Clear saved review** beside Resume and confirm. Deleting the chat deletes the draft as well. Neither action changes the photos.

There is one draft per chat. A new proposal cannot replace it. Save before leaving the app or letting the live preview expire. This is an explicit save, so an interruption before saving can lose new choices. Only multi-photo slider previews support drafts, including eligible borrowed versions. Reference matches, profiles with separate processing, masks, crops and effects need a fresh preview. If instructions, the source conversation or the underlying selection have changed, start a new preview.

### Inspect the same detail in two edits

Click a face, a dress or another detail on either side. Both previews zoom to the same point. Drag or focus the image and use the arrow keys to pan, holding Shift for larger steps. Click again or press Enter on the image to fit. Switching versions on one photo keeps the point. Moving to another photo resets it. The linked view starts with the smaller proofs while the Mac verifies a larger pair. The 3× display enlarges a preview. Use the RAW editor for a final check at full resolution.

On a light warning, choose **Show affected areas** to compare against Before. Blue marks new shadow risks, orange highlights and purple pixels affected at both ends in different channels. The overlay shows which pixels moved into the warned range, leaving pre-existing extremes alone. For an RGB warning, all three channels must reach the edge. For an individual-channel warning, only channels that triggered the check are used. The threshold is 3 or below at the dark end and 252 or above at the light end in the 8-bit preview. This is a visual aid only. The overlay never enters an edit, file or profile.

## Find photos by example

Open a photo in this shoot and ask **“Show me more like this.”** Studio searches local visual features from import. It can also start from a shortlist, five-star photos or edited photos. For example, ask “Find similar photos in my shortlist.” Use a photo from the catalog as the starting point. A finished file from outside the shoot can guide a look separately.

- **Similar photos** searches across time. A similar setting or outfit can rank highly even hours later.
- **Same moment** looks for similar scenes within 90 seconds on either side of the photo. Correct camera clocks first when they disagree. “What did my second shooter get?” turns on **Other camera**. Studio uses different camera identifiers or camera models. It cannot tell who operated a camera, and two identical models without distinct identifiers cannot pass this filter.
- Open a candidate and use the arrow keys to compare. **Originals** shows unedited previews when an edit is available. **Use in chat** attaches one candidate. Thumbs change the ranking for this search only. Choose up to three examples each way or reset them. They never train a profile, change a rating or mark a photo for editing.
- Choose up to 60 photos, then review exactly those frames. The reference stays out of the selection. **Match look** uses its existing edit. **Describe an edit** also works from an unedited reference. Try “a little brighter and warmer” or “Exposure +⅓ EV, highlights −15, temp +200 K.” Keep the request to whole-photo adjustments on the chosen set. Change membership with the selection controls.
- If catalog edits are missing, Studio first asks to create them. Compare the proposed adjustment and check the count before applying. **Undo** restores the settings immediately before that adjustment. Separately approved first edits remain. Use **Finish in Lightroom** separately when ready to write sidecars.

The grid shows up to 120 candidates. Unavailable local features, excluded photos, missing capture times and camera filters can limit coverage. No matches does not establish that the photographer missed the moment.

## Work on one photo

- Try “Make it brighter and warmer,” then “A little softer.” Ask “What should I do next?” for a check of the current render. Studio can decline to suggest a change.
- Try “Brighten the people,” “Soften skin,” “Make the background darker,” “Add some film grain” or “Bring out the reds.” Local masks are estimates. Inspect the overlay, especially around hair and groups. Local adjustments stay in Studio.
- “Crop this” and “Straighten this” preview a suggested composition. Check the edges and horizon before applying. Studio can decline to rotate an image.
- “Erase this” opens a brush for marking the distraction. “Remove the background” previews transparency. Inspect, hide or restore edges, then save a separate PNG if wanted. “Swap this face” opens blink repair for the same person in nearby frames. A suitable donor is required. These pixel repairs do not transfer to a Lightroom settings file.
- Remember a change lets you choose one adjustment from an applied edit. Check the value before saving to My style. The versioned preference records the adjustment, shoot, frame and time on this Mac. Restore the prior style or reset the active preferences. Conversation, feedback and imported corrections do not silently retrain a profile. Reset does not erase version history or change past edits.

## Save a look and check the result

- Try “Make this a little brighter and warmer.” After reviewing the preview, choose Save as profile or say “Make this a profile called Morning.” Check the source, name and recipe before saving. Applying the photo edit and saving a profile are separate decisions.
- Ask “My profiles” or “Try my Morning profile.” Choose a version and strength, review a rendered example and apply to the intended photos. A repeated name creates a new version. The local library stores relative adjustment recipes or a compact appearance signature. It does not store an image or train a portrait model.
- The offline paired-sidecar utility checks matching geometry, native finish and a consistent target color mix before calculating median differences for ten named controls. The fitting caller must supply the correct pairs. Keep the original packets separate. The saved recipe includes the shared finish, with a per-photo grain seed. Existing color work, protected manual edits, imports, rejected frames and uncertain matches can limit coverage.

### Review a look across a story

1. Save a profile, then try “Try my Morning profile on the story at 50% then export them as JPEGs named Wedding-007 at 1600px.” Choose the intended version and review membership. First edits for eligible unedited frames require their own approval. They remain after undoing the profile.
2. Choose Preview the look. Compare up to five examples or use the filmstrip to inspect any included frame. “Show me another” switches the preview. “Leave this one out” removes a frame from this operation and the accompanying delivery. The saved story stays intact.
3. Say “It’s too blue.” Choose Just this one or the reviewed group. Studio blocks Apply until you resolve that question. For a precise correction, try “Warm this by 250 K.” Check What changed. The local recipe is relative to each current edit. This does not update the profile.
4. Confirm the count, then Apply. Review export separately. Check the first filename, file count and long edge before writing. Canceling export leaves the local adjustment in place. Undo restores the previous recipes when the current versions still match.

### Read the edit

- “Show me the histogram” measures the attached preview or the exact pending proof. Switch among RGB, Light, R, G and B. Use “What does that mean?”, “Are my highlights blown out?” or “Is the red channel clipping?” Studio compares the current and proposed preview percentages when both renders are available. A proof measurement follows the displayed frame. It does not approve the change.
- RGB reports pixels where **all** channels fall in 0–3 or 252–255. Light uses display luma. A single channel can be at its limit while RGB stays inside. The graph groups 256 values into 64 bins, with square-root heights for readability. Percentages use every rendered pixel before display resizing. Preview size, JPEG compression and rendering can affect these numbers. They cannot prove sensor clipping, predict Lightroom recovery or isolate skin or clothing.
- “Exposure +⅓ EV, highlights −15, shadows +10” previews a combined edit. “Lift the shadows and pull the highlights” uses small relative steps. Use a signed offset for temperature. “WB 5000 K” is ambiguous as a change. Studio asks for clarification. Check the preview before approving anything.

### Check a specific area

Ask “Am I losing detail in her dress?” or “Is his suit too dark?” You can also open **Check an area** from the histogram. Studio suggests a patch when it has enough local evidence. Verify the box on the photo. Click another thumbnail, point or draw a rectangle to change it. A late suggestion cannot replace a manual selection.

1. To use the keyboard, focus the photo and press Return or choose **Start in the center**. Use arrows to move, Shift with arrows for larger steps and + or − to resize.
2. Compare the marked area with the whole preview. Toggle the warning overlay to see which pixels count. Expand **Pixel values** for the individual color channels. Use **Save to chat** to keep a reading in this conversation.
3. On an editable catalog photo, compare smaller and larger changes to highlights or shadows. Choose **Compare exposure instead** to test a tenth or a third of a stop in the same direction. Each starts from the same current edit and affects the **whole photo**. **Current** puts the original preview back. A small shift in the numbers alone does not show better detail.
4. Choose **Review edit** to stage the full photo in chat. **Apply to 1 photo** commits the reviewed change. **Undo** restores the earlier edit. Closing the comparison makes no edit.

Check the source label. A saved story proof and a proposed edit are measured as displayed, with no new trial layered on top. A camera preview or a protected frame can be checked without editing. Return to the editable catalog photo to try changes. If a preview has changed since you opened it, reopen and measure again.

### Let Studio suggest where to look

- Ask “What should I check first?” to look for an area near a tonal limit. Studio considers both ends of the histogram, giving individual color channels less weight than pixels near black or white in all three. A bright reflection or dark jacket may look exactly right. If the evidence is weak, point to a detail yourself.
- Try “Show me the faces”, “Check face 2” or “Is the face on the left too dark?” Studio numbers up to eight detected faces from left to right **within this preview**. The numbers can change in another version of the shot. If a person is ambiguous, choose the thumbnail. For a cheek, Studio needs a clear angle and reliable eye positions. It uses no target complexion or skin brightness.
- Check the cost of a change before applying it. While looking at fabric, sky or another detail, Studio also checks the same face locations in the two trial previews. It flags changes of eight or more levels in median brightness on a 0–255 display scale for faces centered outside your box. Inspect the comparison to decide if you like it. A zero warning count does not guarantee that everyone looks right.

These are estimated rectangles. A fabric suggestion can include an arm, a sky box can catch a roof and distant faces can be missed. They do not create masks. Detection runs locally and creates no identity or training record. Saving a reading to chat is a separate choice. The saved story, camera preview, catalog edit and pending proof may differ. Check the label and the exact area before comparing measurements.

## Check lighting across a shoot

Ask **“Do these photos look consistent?”** or choose **Chat options → Lighting check**. Try **“Find exposure outliers in my shortlist”** or **“Compare color in my saved story”** to narrow the scope. You can also check edited photos or five-star photos.

1. Read the coverage first. Studio looks for similar framing in nearby photos, skipping rejects and misfires. It compares camera previews with camera previews, catalog edits with edits and saved proofs with proofs. A missing preview stays missing. A photo without a match is still unchecked. Cancel an unfinished scan and start again whenever you need to.
2. Inspect the people and the light side by side. For a pair, use **Switch sides** to choose the photo to adjust. Either look could be intentional. Open **How I compared them** for the measured brightness, warmth or tint difference.
3. On an editable catalog photo, try a change. Studio tests up to three strengths of one control, checks the same overlapping areas again and looks for side effects in the rest of the picture. Use **Current** to compare. A closer match can still lose shadow detail. When the tradeoff looks poor, Studio recommends keeping the current edit.
4. Choose **Review edit** for a promising trial, then **Apply to 1 photo** to accept it. **Undo** restores the previous recipe. If the target or a reference changed, rerun the check. Existing proposals stay separate. A scan or trial never trains a profile, changes a saved story or writes a sidecar.

The difference is an estimate from rendered previews. Mixed lighting, moving people and changes in framing can mislead it. Inspect your final render before delivery.

### Check faces in different compositions

Ask **“Find backlit portraits in my edited photos”**, **“Check face lighting in my saved story”** or **“Check my shortlist for overexposed faces.”** Inside **Lighting check** choose **Faces**. Narrow the results to shadows or highlights. This also works on a single image without a nearby match.

1. Check the number of photos with measurable faces. Studio shows one concern at a time per photo. It looks at light within a face area and elsewhere in that photograph. No identification, comparisons between people or complexion targets are involved. Small, turned or obscured faces can be missed.
2. Use **Show area** to see where Studio looked. If it chose a guest or included hair, choose **Check a different area** from the current view. Choose a suggested detail or drag a box. **Back to lighting** returns to the same result. A box controls the measurement only.
3. On an eligible catalog edit, try more light or softer highlights. Click the **Current** and **Preview** crops to switch the full photograph. Compare the alternative control if available. A subject adjustment can affect multiple people and stays in Studio. Shadows, Highlights and Exposure apply to the entire photo and use Lightroom-compatible sliders.
4. A change can help one face while washing out another. Inspect the side effects before choosing **Review edit**. When Studio recommends keeping the current edit, that trial cannot be approved. Any supported trial still requires explicit approval in chat. No automatic batch edits or learning.

To check progress, ask **“Which photos still need edits?”** or **“How many photos are unfinished in my shortlist?”** Studio counts missing catalog edits in the requested group, excluding rejects and misfires. A saved proof can exist without a catalog edit.

### Keep intentional light

When the shadow or bright light is part of your picture, choose **Keep this light** in a face check or press **K** while viewing the current photo. The queue advances. **Undo** reverses that decision. Later, click **Kept** or ask **“Show me the lighting I kept in my edited photos.”** Use **Return to review** to bring back an individual suggestion. Use the same Shadows, Highlights or All lighting filter if the photo has more than one concern.

- **One photo.** With a catalog photo attached, say **“That silhouette was intentional”**, **“Those highlights are on purpose”** or **“Keep this light.”** Studio checks only the attached photo. Confirm on the image. If no matching face suggestion exists, nothing is stored. Finish a pending proposal first. For a saved proof, ask for the saved story face check.
- **A sequence.** Where available, **See similar photos** shows up to five nearby candidates with full compositions and the estimated face detail. Only the starting photo is selected. Click individual photos to include them. The button shows how many choices you’ll save. One undo returns the whole group. If any selected version, membership or receipt changed, check again. No partial group is saved.
- **What Studio remembers.** A local catalog entry ties this particular suggestion to the frame, current preview, source, edit settings, area and measurements. An unchanged version can appear in several lists. Changing its stars alone does not undo the decision. A new render, another cue or another version can require another look. Saved proofs stay separate. The bridge can read which authorized suggestions were kept. Only the app can save or undo the decision.
- **What it means.** Keeping the light dismisses this face-lighting suggestion. It grants no edit approval, training permission or universal exposure preference. Other checks, ordinary editing and delivery stay available. Nothing is written to a RAW, XMP or profile.

## Tone down a bright face

With one edited catalog photo attached, ask **“Make her face a little less bright, keep the warmth.”** This previews a soft exposure brush over one estimated face area. Whole-photo exposure, white balance and color sliders stay as they were. Brightness can affect how colors look. The brush can cover hair, nearby skin or a small part of the background. It cannot reconstruct missing highlight detail.

1. When Studio finds several faces, choose a thumbnail. Words like “her” never identify a person. If Studio misses the person, cancel. A face can be missing when two people overlap.
2. **Face detail** enlarges both views together. Press and hold the preview, or focus it and hold Space, to see the current edit in place. Return to **Full photo** and use **Show brush** to check the edges. Open **Measurements** for the numbers. Apply only when the intended person and the surroundings look right.
3. For a set, ask **“Tone down bright faces in my edited photos.”** Set review requires a strong warning for near-white areas or strong reds. A request on one attached photo can preview a small adjustment even without a warning. A warning never selects a photo for you. A missing warning does not guarantee good lighting.
4. Choose **Softer adjustment** after applying to move toward the original. **Undo** restores the prior edit. **Finish in Lightroom** is separate. If Photoshop is available, **Check in Camera Raw** lets you compare temporary copies locally before applying. Camera Raw reports how the face differs from Studio before and after the brush. If both versions already start far apart, check the underlying edit before changing the strength. Strength matching in Camera Raw is available only for adding light.

## Lift only the faces in shadow

Ask **“Lift only the people in shadow across the shoot”** or **“Brighten just the faces in my shortlist.”** Studio checks for deep shadow and backlight. If you just compared the darkest photos or found a group in chat, try **“Just lift the faces in those, leave the sky alone.”** A selection needs 1–60 distinct edited photos. Without an explicit scope, Studio uses the current set when available, otherwise the shoot’s edited photos. Confirm the label above the grid before choosing. Saved story previews stay read-only.

1. **Current** and **Preview** show the full photo. **Brush** shows where the light falls. The crops below each photo help you spot a missed face or a background detail. A suggestion can be wrong. There is no skin color target or identity matching.
2. Open the photo to compare. With multiple detected faces, choose **one** before including the photo. Switching faces or strength clears inclusion. **More light** appears only when a second brush passes the preview checks. Remaining shadow warnings stay visible.
3. Check **Measurements** when the background matters. Face brightness is the median of the sampled region on a 0–255 scale. The outside check looks for changes over three levels beyond the estimated face area in a reduced preview. Small shifts can go undetected. The soft brush may include hair or part of the scene. **Show brush** helps you check the edges.
4. Choose **Include**, review exactly those photos, then apply. No photo starts selected. One **Undo** restores the set. Returning to chat before applying lets you **Check faces again** with fresh previews. If an approval is interrupted, check history before retrying.
5. The original files and whole-photo sliders stay unchanged. **Finish in Lightroom** is a separate, protected XMP handoff. Check Camera Raw on important images when available. The Lightroom result may differ from Studio’s preview.

For one attached image, ask **“Brighten her face.”** For a whole-photo slider comparison, use the lighting review below.

## Soften the last face brush

After adding face light, ask **“Can you make it a little softer?”** or click **Less light**. To reopen the most recent eligible brush later, ask **“Soften the last face brush.”** For a single frame from that edit, open it and ask **“Less face light on this photo.”**

- **Face** compares the same area up close. **Photo** shows the whole composition. **Brush** shows the saved feathered area. Hold the preview or focus it and hold Space to check the difference in place.
- **One step back** moves toward the original. **About half** picks the closest smaller adjustment to half the current strength in stops. Both keep the same direction. Read the two values below the images. Both choices can land on the same setting, and the lowest setting cannot be reduced further.
- For a group, use the arrows to move between photos. Choose **Include** on each one you want. A different strength needs a new choice. **Review** shows only those pairs. Remove any you want to leave alone. The final button names the number of photos to change. A single frame has its own Apply button.
- **Undo** restores the prior strength. A second undo restores the edit before that brush. No image or XMP is exported. Check the current state before continuing after an interrupted save.

Studio reuses the exact brush on each photo. It won’t look for another face or infer which person you mean from a name. It needs the latest compatible edit in this shoot and access to unchanged originals. Earlier versions without a saved source check, protected edits and Camera Raw matches cannot use this shortcut. Reopen the comparison after a restart or if the preview expires. A fresh comparison still needs approval.

## Review lighting for a set

Ask **“Fix dark faces in my edited photos”**, **“Preview fixes for backlit portraits in my shortlist”**, or **“Balance face lighting across this shoot.”** You can also open **Lighting check → Faces → Preview fixes** when there are editable suggestions. Finish a pending proposal first.

1. Check the scope above the photos. Studio considers one primary concern per photo and shows coverage. The grid includes editable catalog suggestions only. Kept lighting, protected files and story proofs stay out. A person Studio cannot measure may still need attention.
2. Switch between **Current** and **Preview** to see the whole scene. The smaller pair shows the area that prompted the suggestion. Click a photo to compare at a larger size. Each photo gets its own test. Studio tries up to four changes using Shadows, Highlights or Exposure. The sliders affect the whole frame. For a local subject adjustment, use the individual face check instead.
3. In a group, choose **Check faces** and look at the highlighted thumbnail. Click the person whose light matters. A different person can change the recommendation or remove it entirely. Switching faces withdraws your selection for that photo. Faces are estimates. Studio does not know which person is the main subject.
4. **Include** only the changes you want. Nothing starts selected. Left and right arrows page through the grid. Keys **1**, **2** and **3** act on the visible cards. On a group they open the comparison first. A change that risks damaging other details or offers too little benefit cannot be included.
5. **Review** shows just your choices. Remove any photo, go back to keep choosing, or apply up to 60 together. Use **Undo** in the conversation or type “Undo” while this is your latest Studio adjustment. The normal catalog history and undo stack still apply.

Preview permissions expire after 20 minutes or on engine restart. If a photo, its settings, its face area, a lighting decision or the selected scope changes, Studio can stop the entire submission. Check again to get fresh previews. After an interrupted submission, check history before trying again. Changing the catalog does not export files, approve a training example or write a sidecar. **Finish in Lightroom** remains a separate action.

## Ask what happened

“What changed on this photo?” shows recent approved Studio recipe changes on the attached photo, including model and preset information when recorded, profile version and strength when applicable, time, batch count and exact setting differences. Open Settings on an entry to see the numbers. Compare before this edit renders the earlier recipe on one photo. Restore this version requires a second click and can itself be undone.

The local catalog keeps up to 32 events per photo, including reversals. A separate shoot-level undo stack retains the latest change and up to 11 earlier groups within a size limit. A new prediction, a changed source identity, a face repair or an intervening adjustment can break continuity. Entries across the break are read-only. Version history does not reconstruct edits made before recording began, or serve as a separate backup of external files, Photoshop layers or an entire Lightroom catalog.

“What did I export?” lists matching files from recent completed delivery receipts. Open a saved JPEG or TIFF to compare it with the current edit. Studio uses recorded frame associations and file identity checks. It does not infer matches from similar filenames. Moved or replaced copies can become unavailable. The lookup checks the 32 most recent completed export jobs for the shoot and shows up to 12 matching files. Separate finishing copies and layouts have their own save flows.

## Prepare a delivery in chat

- “Make this a little brighter and warmer then export as JPEG named Sunset-007 at 900px.” Review the edit, apply it and review the separate export. A single size describes the long edge. The output stage carries forward the actual changed photos.
- “Export the flagged photos as JPEGs named Ceremony-001 onward.” Review the count, exclusions, folder, filename pattern, start number and settings. Use Preview names for the source-to-copy mapping. Confirm Export to write. The app creates a fresh local folder. A resumed job checks the earlier receipt. Existing RAW names stay intact.
- “Export the reception photos as JPEGs.” Treat matching photos as suggestions. Inspect them before continuing. The assistant offers manual scope selection for ambiguous groups. A reviewed group cannot silently grow between review and the export worker. Changed selections, edits and folders can require another review.
- “Create a 1200 x 1600 masonry layout with a 24 px white border and 12 px gap.” Choose one to 16 photos. Reorder them, set a ratio or exact dimensions, and choose Fit for the entire image or Fill to crop. Save as JPEG, PNG or layered PSD. Each side must be 64 to 12,000 pixels with at most 50 megapixels total. Unedited photos can use lower-resolution camera previews.
- Use Finish in Lightroom for matching XMPs alongside RAWs. A numbered JPEG or TIFF is a separate deliverable.

## Retouch without changing the source

“Swap this face” opens same-person expression repair for a burst. Choose a donor, inspect the alignment and approve a preview. Missing evidence, excessive overlap, incompatible poses, changed sources or poor boundaries can block the repair. The user must verify identity. Undo removes the active repair. No synthetic identity is generated.

Try “Noise reduction,” “Dust removal,” “Skin touch ups,” “Brush over a blemish,” “Filters” or “Save a layered PSD.” Inspect at higher magnification. Skin softening uses estimated face masks with protected features. Check the eyes, lips and complexion. Dust candidates may include freckles, jewelry or real detail. These are copy operations. A PSD contains raster layers and a merged sRGB preview. Later opaque layers can cover earlier stages. These are not live Photoshop adjustment layers. Check the result in the receiving editor before delivery.

## Shortlist a whole shoot

Open **Cull options → Shortlist** before scoring or **Shortlist** on a scored shoot. Enter a photo count, choose **Percent**, or leave the first size blank for guidance. You can also say **“Give me 723 photos”**, **“Cull to 25 percent”** or **“How many photos should I keep?”**. Percent uses the entire shoot, including hidden photos. A half rounds up, with a minimum of one. The resolved count appears before approval.

**Suggested** counts every protected flag, then allows one place per additional burst with an eligible candidate without blur or eye warnings. Unknown eyes can still need review. This estimates size only. The chosen method can select different photos from those bursts. Studio withholds the suggestion when scoring or usable grouping is incomplete, or only protected flags remain. Review the downsides of the estimate in the [five-shoot checks](BENCHMARKS.md#shortlist-sizes-and-evidence-for-group-comparisons).

Open **Options** for the method, rating or story rules, eye checks, size guidance, coverage, comparison and the previous undo. For an exact target, expand **Compare with Timeline** or **Compare with Exact count**. Check the number of photos that would change, coverage and eye warnings at the same size. Previewing the other method keeps pins and exclusions and requests a new review. A missing comparison can mean there are fewer than two occupied time periods. The maximum includes protected flags and pins. Only **Variety** can return fewer photos than requested.

Try **“Select the top 150”** for the highest scores, **“Keep up to 20% with variety”** for scene variety or **“Shortlist 100 photos across the day”** for Timeline. These local requests open the same review as Choose → Shortlist. A photo story is a separate command. A request limited to the reception or a particular person needs a narrower selection workflow. Studio must never silently convert it to a whole-shoot action.

1. Check the shoot name and count, including hidden photos. If there are no scores, scoring is a separate approval that can change automatic ratings and flags. Cancelling the subsequent shortlist leaves the scoring results in place.
2. Compare methods at the same count. Timeline uses occupied ten-minute periods of the camera clock. Check camera synchronization first. Use **More → Time gaps** to inspect the photos from periods with no proposed frame. An interval can contain multiple events, or nothing important.
3. Pin a frame or leave one out and inspect the replacement. **More → Check eyes** shows detected warnings. **Uncertain eyes** means the app could not tell. Pins and protected flags take priority over automatic filtering.
4. **Cancel** discards the proposal. **Keep** updates eligible flags and marks the other eligible photos rejected. It leaves ratings, edits, RAW files and XMPs alone. Use **Undo shortlist** on the receipt or in Choose. Newer manual decisions are protected. The latest shortlist has one undo level.

### Keep specific photos within the target

Try **“Give me 723 and keep my five stars”**, **“Cull to 25% including my saved story”** or **“Shortlist 80 and keep DSC0001.ARW and DSC0002.ARW.”** Choose one source per request. Supply filenames with extensions. A repeated name across cards needs an individual pin. Five stars means the current catalog rating, including automatic ratings.

Open the group beside the search icon. **Required** shows the whole group. **Brought back** shows its members that otherwise missed this cut. **Displaced** shows photos that lost a place. **Also added** can appear if the method reshuffles other choices. These sets compare against the same settings without the group. The main screen’s Added and Set aside compare against saved flags. A protected flag only occupies one place even when it also belongs to the group.

Use **Back** to review the actual shortlist. Search stays local. Escape steps out of zoom, photo detail, search and comparison in turn. Hover or focus a thumbnail for its filename. A required photo can override an automatic warning. Review those warnings before committing. Conflicts with locked decisions, unscored photos, individual exclusions or the target size stop the proposal. Change the count or the rule yourself.

### Check a cull for omissions

Ask **“What did I miss in my cull?”** Studio checks the current flags locally. It starts with reviewable gaps in the capture clock, then five-star omissions or unrepresented bursts. A gap is an occupied ten-minute bin without a flag. A burst uses the existing grouping. Neither proves a moment or a person is missing. A bad clock can distort time coverage.

Click a thumbnail to inspect it. Select the number below a photo to include it. **How I checked** explains overlap and limitations. The numbers belong to the visible list. Check the thumbnails again after changing pages or switching groups.

- **Add photos.** Try “Bring back the first and last” or choose **Review selected**. Check the larger count before confirming. Other flags stay unchanged.
- **Stay at the current count.** Try “Bring back 2 and 4, keep me at 150” when you have 150 flags. You can also select photos and choose **Stay at 150**. A different total requires a separate shortlist. Use “Bring back my selection, keep the same count” for checked photos across pages.
- **Rank the entire shoot again.** Open **How I checked** and choose **Rebuild at**. This uses a fresh exact shortlist with your selected photos included. It can change unrelated flags.

### Compare a swap

In the expanded workspace, read the three photos from left to right. The first would return. The second would leave. The third would stay. That third photo shares the outgoing photo’s burst, scene and ten-minute interval. Check the actual expressions. A similar timestamp cannot guarantee the same moment. Use the arrows to move between proposed swaps. Open any original preview for a closer look.

Say **“Keep the middle one”** or choose **Keep this one** if the second photo matters. This asks for a different outgoing frame in that row. Other rows stay in place. The exception lasts for this preview only. If there is no alternative, Studio withdraws the proposal. An agent proposal is fixed. Cancel it to choose different photos yourself.

Studio avoids releasing five-star photos, manual decisions, saved story photos, the shoot cover, photos with recorded slider overrides and photos marked to keep their light. If it cannot make room, no flags change. Approve only after checking the proposal. This replaces the previous one-level shortlist undo. **Undo shortlist** restores the whole swap together. If a newer manual decision conflicts, it leaves the entire exchange alone. No changes are made to ratings, edits, sidecars or source files.

### Which photos would change?

Expand **Compare with Timeline** or **Compare with Exact count** and choose **See differences**. **Score only** and **Timeline only** show everything each method would leave behind when switching to the other. They are independent lists in the shoot order. Row positions have no matching meaning. **Check eyes** and **Uncertain eyes** cover those differences only. Both signals can apply to one group photo. A zero warning count cannot tell you whether all eyes were measured.

Open a photo and use **Pin to shortlist** to preserve it across methods for this proposal. The count stays fixed and Studio recalculates both sets. **Back** returns to the current method. The commit action is unavailable during comparison. Shortlist changes need separate approval.

## Compare expressions and check split bursts

Say **“Check group shots for blinks”** or choose **Groups** in the comparison sheet. This finds eligible pairs where either capture has multiple detected main faces. Press **F**, then **↑ / ↓** to inspect linked faces together. A missing match leaves that side at fit. Check the full frame when a face is missing or the track looks wrong. The eye reading applies to that detection only. **All** restores the unfiltered alternatives.

Ask **“Check my shortlist for better expressions”** after culling. In Choose, open Cull options and select **Compare shortlist alternatives**. To start with one frame, attach a flagged photo and ask **“Is there a better frame for this photo?”**

- **Eye changes** starts with possible blinks where a matched face has a clearer reading in another frame. Looking down, kissing and laughing can all fool this check. **Long bursts** starts with flags that have at least four alternatives. Try **“Review long bursts.”**
- **F** brings faces closer. **B** temporarily brightens both previews. **[** and **]** browse candidates. Use **1** to keep the current flag, **2** to switch, or **3** to add or remove an extra. The left and right arrows move between comparisons. Check the full frame before deciding.
- To work on one specific pair, try **“Keep both IMG_0024 and IMG_0025”** or **“Use IMG_0025 instead of IMG_0024.”** Use two filenames from one eligible burst. If a name is ambiguous, open Choose. Studio shows the actual pair and requires confirmation.
- Review the changes together. Each switch replaces one flag. Each extra increases the total by one. Ratings and edits stay with each photo. Closing without confirmation discards the draft. **Undo shortlist** protects later manual decisions by skipping the affected group together. A fresh cull resets shortlist undo.
- Try **“What model did you use to cull this shoot?”** Studio reads local counts, scoring gaps and the last recorded model. A stopped or failed job and the previous completed run can both appear. A missing record means the earlier job supplied no evidence.

Ask **“Check for split bursts”** if adjacent frames look out of order. Studio checks the shoot on this Mac and shows consecutive filenames, original previews and times. The same warning appears in **Sync camera clocks**. A single correction cannot repair jumps within one sequence. Cameras of the same model can be hard to distinguish without serials. No warning is possible when filenames, timestamps or visual features are missing throughout the shoot. This check never changes the timeline.

## Try a shoot

1. Ask “How many photos per camera?” Switch to Lenses to see the same shoot grouped differently. “Find five-star portraits on the 85mm” searches the shoot. Ratings and lens data come from the catalog. Subject and scene labels are estimates.
2. Ask “Build a 40-photo story.” Review the count and confirm. The local engine considers capture order, variety, repeated frames, flags and ratings. Apple Vision adds scene tags and face measurements when available. Inspect missing previews and the eligible count. Rebuilding replaces this story and its swap history.
3. Open a photo, choose Use in chat and ask “Why is this frame in my story?” The reply distinguishes a review swap from an automatic choice and offers nearby alternatives. Review story opens on that frame. Swaps have their own undo. They do not change flags or train a model.
4. Ask “Inspect this photo” for its histogram and capture data. Confirm the frame before adjusting.
5. Ask to finish in Lightroom. Review scope, exclusions and conflicts. The assistant offers only missing XMPs beside eligible originals. Back up newer Lightroom catalog edits first. Close Lightroom during writes, then use Metadata → Read Metadata from File on the intended photos. Check the result in Lightroom before delivery. Regular settings, local pixel work and saved proofs have different coverage.

### Saved proofs

Catalog edits and saved portrait proofs have different purposes. A local review importer can bind a complete set of rendered proofs by frame ID using `studio_story.bind_proofs`. The importer verifies the story revision and complete membership. Only the local importer may supply paths. The authenticated image route checks the shoot, frame, proof digest and file integrity. A new draft returns to catalog previews. Opening a catalog edit cannot modify the frozen proof. A regular import does not attach a private profile automatically.

## Personal references and cloud access

In onboarding or Look Library, enter a public HTTPS portfolio you control. Review the candidates and save only the images you want. You can also save a finished edit from the catalog. Remove, reset or undo changes in the library. The older library brightness command uses similar reference images to suggest an exposure delta up to 0.35 EV. Weak evidence limits a single photo to 0.12 EV and skips batch matching. A reference image cannot recover the original RAW recipe or demonstrate a trained color style.

Studio chat starts locally. Choose **Assistant options → Plan questions with OpenAI** after connecting a key. The Mac remembers text mode in the local catalog. A session key still clears when the app quits. Local editing, numeric commands, help and dedicated panels remain available. The separate tools page has its own text switch.

For conversational planning the model receives the latest question, up to six recent user requests from this chat and whether the active photo is edited. Keep identifying information out of prompts. The planner receives no full transcript, photo paths or automatic access to the library. OpenAI usage is billed to the connected account. A failed call returns an error without saving or retrying the edit.

- **Include this photo once** allows a small preview on the next visual planning request. A local shortcut can handle the request without uploading. It does not authorize future photos. The image is re-encoded without EXIF at a maximum edge of 640 pixels.
- **Compare two small previews with OpenAI** sends the current and proposed render for the example shown. A visual check can miss problems. Review other frames separately. The check cannot apply a change.
- For a first pass try “edit this one” and then “now do the full set”. Review missing first edits before running. “Edit entire set to look light and airy” offers a reviewable group with relative adjustments. First edits are a separate step and survive undoing a style. “I want natural white balance on this photo” opens the neutral sampler. Choose a neutral area and review the result.
- Connect a single shoot in **External agents**. In Studio chat type “MCP: summarize this shoot” or “MCP: propose a 0.2 EV lift on the current photo only”. Review the proposed tool and arguments, then choose **Run tool on this shoot**. This uses the same local MCP validator, permissions and review queue. Some tools require handles, previews or receipts from earlier calls. Results stay local. Reconnecting invalidates old tool cards. External approval is never inferred from a chat reply.

The current planner proposes a single tool per request. It cannot run a chain of tools without review, inspect previous tool outputs independently or infer a photographer’s preferences from these messages. Saving profiles and feedback remains explicit.

## Card workflows

Choose two independent backup destinations. Review the drives and copy plan. A saved template can stop at import, add culling, or include a starter edit and/or a story. When armed for a recognized removable card's DCIM directory, one run starts after removal and reconnection while Studio is open. Check the backup receipts after interruption, source drift or a destination conflict. Verify both copies before reusing a card. A template alone grants no permission to run.

## Local MCP bridge

In External agents, open Client setup. Use the generated stdio configuration on this Mac. It points to this catalog and contains no session ticket or provider key. Any local client with access to the bridge and session file can use the active grant.

- **Allow access to this shoot** lasts up to 30 minutes or 300 calls and ends on quit.
- **Keep library access on** allows clients to see shoot names and counts, switch shoots and reopen the installed Mac app when needed. This persists until you disconnect. Use the original app name in Applications. Choose **Disconnect** to revoke access.
- Call `list_shoots` and pass the chosen shoot handle to `select_shoot`. The active shoot is shared. Finish pending reviews and gallery audits first. After switching or restarting, request fresh photo handles. Check prior work before retrying an interrupted request. Pending approvals do not survive quit.
- After granting new permissions, restart the client bridge. An old client cannot inherit a replacement grant.

Choose the lowest permission that fits the task.

| Access | Shared during the session |
| --- | --- |
| Shoot summary | Counts, camera and lens coverage, story and workflow status, culling results, clock warnings and numeric Score or Timeline previews |
| Photo details | Also temporary photo handles, ratings, camera settings, edits, clipping, Variety previews, shortlist pages and burst alternatives |
| Small previews | Also up to 768 px of a frame or proposed edit. Even without metadata the subject can be identifiable. |

The local bridge offers 93 tools and six prompts. The client can inspect permitted details, preview changes with permission and propose work such as matching a group to a reference, a story swap, culling or a Lightroom handoff. Review proposals inside Studio. Approval to read or propose never authorizes applying edits or writing files through MCP. The external client may send any returned data to its provider. Do not allow visual access for private photos unless you accept that risk. Temporary sessions allow 300 calls. Both modes allow eight pending proposals. Disconnect invalidates the handles and pending queue.

### Culling through an agent

For omissions, call `audit_cull` first. With details enabled use `cull_audit_page` for the same review and page through `all`, `stars`, `bursts` or `time`. Reasons overlap. Inspect thumbnails only if shared. With permission to increase the count, `propose_flag_additions` hands off specific suggested handles for review. For an explicit request to exchange a few flags at the existing count, use `propose_flag_exchange`. Each requested handle has a corresponding `leaving` handle and a `retained` handle from that same burst. Multiple outgoing photos can share a retained photo. Do not imply an expression is interchangeable or that anyone approved the exchange. Wait for the decision in Studio. Refresh after any change.

To rank the whole shoot again with a fixed count, use `protect_shortlist` on a fresh size preview. Pass an empty photos list with source stars or story, or explicit session handles with source photos. Inspect the new review using `shortlist_page`. Propose that review only. Never substitute the old unprotected review if protection fails.


Use `cull_status.target.suggested` as an optional starting count when available. `preview_shortlist_percent` takes a whole percentage instead of a count. Both previews return a resolved count and an opaque review handle. `sameCount` is a summary only. To propose the other method, request its own fresh preview first. With detail permission, page the existing review using `shortlist_page` and `selection=score_only` or `timeline_only`. Check both warnings and uncertainty. For groups, call `list_bursts` with `filter=groups`. Check `comparison` on the exact alternative. A matched face alone says nothing about the other people.

Open Studio in the shoot and choose **MCP agents**. Start with **Shoot summary** and allow access. Under **Client setup**, copy the configuration into the local client, reload its tools and select the `cull_gallery` prompt if available. The client supplies its own language model. Studio supplies local culling and review. A provider key is unnecessary for the bridge itself. Connecting a remote model can send permitted data to its provider.

Try **“Check whether the whole shoot is scored. Compare 20 photos by score with 20 spread across the day. Tell me what each would leave out. Wait before proposing changes.”**

1. Read `session_status`, then `cull_status`. If a new cull is needed, note `lastCullRun` and call `propose_cull` once. In Studio choose **Review proposal** and check the count. Confirming **Cull** replaces automatic flags and ratings, preserves manual choices and clears prior shortlist undo. A dismissed proposal starts no job. A different run marker and `lastCullRequest: done` show a newer finished cull. Other actions in Studio can also start runs. Stop on failure, cancellation or disconnect.
2. Use `check_capture_times` before relying on time coverage. Ask for `preview_shortlist` using one count and the same eye policy. Score and Timeline are exact. Timeline needs multiple periods. Variety aims for up to the requested size and needs photo details. Report protected flags, missing scenes and eye warnings. Never widen a reception or other subset to the entire shoot.
3. With details enabled, inspect `shortlist_page` for proposed, added or removed photos. Call `propose_shortlist` with the chosen review. Studio rebuilds and checks it before opening. Only the photographer can apply or revise it.
4. For **current** flags, use `list_bursts` and `burst_alternatives`. With small previews enabled, `compare_burst` sends the current frame first and the alternative second. Eye readings are fallible. For the photographer's chosen pair, `propose_burst_choice` can request both frames or one replacement. Confirm in Studio after seeing the photos. No approval transfers to another pair.
5. Recheck status after the photographer acts. If a review is stale, refresh the shortlist or burst list. Changing permissions requires a new session. Disconnect clears pending requests and expires handles. Any proposal already opened in Studio still needs the photographer's decision.

### Working with the expanded bridge

**Check a bright area.** Ask “Can you bring back detail in her white dress?” Mark a bright patch containing a fold. Keep skin, jewelry and background out of the box. Choose **Find more detail**. The box controls where Studio measures, while the slider changes the entire photo. Switch between Current and the proposed adjustment. Check faces and the full frame before applying. Save to chat records a finding without an edit. Moving the box clears the comparison.

MCP example for an editable photo with previews enabled, using the handle returned for this session

```json
{"name":"preview_highlight_detail","arguments":{"photo":"<handle>","area":{"left":0.34,"top":0.82,"right":0.53,"bottom":0.92}}}
```

Coordinates are fractions of the oriented preview from the top left. The response contains measurements and attempted changes. A suggestion is optional and carries no approval. No image, path or edit token is returned. For area or flat holds choose a better patch. If face checks or renders are unavailable, retry later. For noGain, keep the current edit and inspect manually. A missing face measurement means unknown. Never report restored RAW detail from this test.

**Study a local adjustment.** If changing the full frame would affect other details, ask the photographer to confirm the bright area. With preview permission, call `study_local_highlights` with the same photo and area arguments. It uses an existing local RAW preview and the current develop settings. The simulation lowers light before tone mapping, then feathers the result inside the selected box. This is a rectangular study, with no automatic subject segmentation.

Use `selectedStops` for the chosen preview strength. It is null when none passed. The first entry in `attempts` can be a rejected test. A passing trial includes two JPEG crops in order, current then simulation. Studio reduces the whole image to at most 768 pixels on the long edge before cutting either crop. The main readings use the larger uncompressed preview. Check `evidence.sharedCrops.hold` before describing an improvement visible in the shared JPEGs. A weak or too-small result means the agent should explain the uncertainty. A visibleBoundary hold means the adjustment may leave a dark rectangular patch. Keep the existing edit. The boxStep field measures the change across opposing edges, not the brightness of any existing rectangle in the scene. The MCP request never tests full-resolution rendering or Adobe compatibility. Those remain explicitly untested even when both preview measurements pass. A hold includes no images. `alignedGain` compares the same existing light and dark edges. `faceMax` is the largest absolute channel shift on a detected face or null if none was measured. Do not infer safety from a missing face. A difference in these previews does not prove recoverable detail in the original. This tool offers no save, approval, Lightroom mask or export. Never convert its stops to a whole-photo exposure adjustment.

The local bridge reports version 1.39.1 with 93 tools. Refresh the client tool list after updating the engine. Use the names below with the schema returned by `tools/list`. The anonymous handles belong only to the current shoot and expire with its session. Read the permissions first. A queue receipt with `applied: false` means Studio still needs a decision.

| Task | MCP tools | Boundary |
| --- | --- | --- |
| Wedding coverage | `prepare_wedding_cull`, `preview_shortlist`, `shortlist_page` | [Local model setup](WEDDING_MOMENTS.md). Requires details and previews. Poll until ready. Preview method `wedding` and review `moment_added`, `moment_removed` and `moment_outside` before proposing. |
| Cull for story | `prepare_story_cull`, `preview_shortlist`, `shortlist_page`, `propose_shortlist` | Enable details and previews. After scoring, poll preparation every few seconds until ready. Compare measured against total. Preview method `story` with a count or use `preview_shortlist_percent`. Page proposed handles for estimated subjects. The host reviews before changing flags. This leaves the saved photo story untouched. |
| Review a gallery | `audit_gallery`, `gallery_status`, `cancel_gallery` | Enable photo details and previews. Start with 1–500 exact catalog handles. Poll with the returned `review`, `section: attention` and `offset: 0`. Use `nextOffset` for pages of 20. The other sections are `pairs`, `kept`, `incomplete`, `unedited` and the issue keys in `topics`. Topic counts overlap. The response contains session handles and measurements only. A new review replaces the previous result. Cancel, disconnect or let access expire to stop an active run. |
| Test a gallery correction | `measure_gallery_fix` | Use the latest completed `review`, one matching `photo`, `topic` and `care`. Returns a slider or brush trial, brightness before and after by face area, remaining cues and cautions. For brushes, `spill` is the percentage of sampled surrounding pixels moving over three brightness levels. Compare any `moreLight` measurements with the original trial. Mention edge risk on a `narrow` brush and explain `recoveryHeld` when present. No pixels, brush coordinates or approval ticket. An absent cue is inconclusive. |
| Check a different face | `measure_group_face` | Use the exact `review`, `photo`, `topic` and `region` from `measure_gallery_fix`. A region can be available for matching shadow or highlight areas in group photos. Confirm the requested position using `centerPct` measured from the top left. The numbers belong to this preview. They do not identify or track people. No edits, Photoshop access or approvals. |
| Offer a group review | `propose_gallery_fixes` | Use the same `review`, `topic` and `care`. For `backlight` or `black`, choose `face` for a local brush or `highlights` for protected whole-photo sliders. For `white` or `red`, choose `faceDim` for a local exposure reduction or `standard` for a whole-photo correction. The proposal covers all eligible photos in that topic of the original audit. No images start selected. Open it in Studio to choose faces and review. Replacing the audit withdraws pending group proposals. |
| Inspect a set | `audit_selection`, `inspect_photo` | Review counts for up to 1,000 distinct handles. Individual details include recent adjustment summaries and the planned Studio and XMP face brush strengths. With previews enabled, a matched brush includes the measured increases at approval. No profile names, filenames or paths. |
| Check tonal limits | `audit_tones` | With details enabled, measure up to 12 cached previews per call. Missing handles are reported separately. No images return. Use `photo_preview` only with permission to inspect or refresh a missing catalog render. |
| Critique one recipe | `critique_recipe` | With details and previews enabled, pass one edited `photo` handle plus relative sliders in `changes`. The response contains effective changes, matching regional measurements, a zero-based `attention` index, unavailable analyses and any tested alternative. In the same response, `review.people` pairs each `face` with its own `cheek` or null, in left-to-right order. Both reference zero-based positions in `areas`. Never carry indexes between frames. Ask which person the photographer means if several are present. `review.detailRisks` lists area indexes in inspection order for potential loss of detail in the proposal. Check these even when the requested face improved. An empty list cannot establish quality. A narrower brightness range is marked `compressed`. Edge percentages are measurements of rendered pixels. No images, approval tokens, file paths or write controls are returned. A separate proposal requires the photographer’s choice. |
| Sample across a shoot | `propose_lightroom_sample`, `lightroom_readiness` | Pass the same scope to both tools. Requires details and previews. After the photographer opts in, read `colorSample` once. Its `currentXmpReview` suggests up to three examples using the original XMPs, before local choices. It excludes review marks, ignored detections and approval decisions. Explain brightness and color separately. Treat missing measurements as unknown. Do not poll or generalize the findings. |
| Preview the planned XMP | `white_balance_source`, `propose_lightroom_proof` | Use one permitted handle and current version. The photographer alone can start Camera Raw, request a trial and choose whether to save. After opt-in, read `plannedXmp` once on the same source for initial brightness differences. No trial image, settings, or approval is shared. |
| Compare Lightroom color | `white_balance_source`, `propose_lightroom_color` | Use one permitted photo handle and its current version. If the photographer explicitly shares the result, reread the same source for `lightroomComparison`. Missing evidence means unknown. Only the person in Studio can compare or save. |
| Sample white balance | `white_balance_source`, `preview_white_balance`, `propose_white_balance` | With details and previews enabled, pass one edited `photo` to the source tool for a small upright image and a `version`. Use both fields and one or two photographer-confirmed `points` on the image. Each point has `x` and `y` from 0 to 1 measured from the top left, excluding margins. Preview returns sample medians and any tested options. On `resample`, use the guidance and ask for a better spot. On conflicting light or no reliable option, hold the edit. A proposal opens a fresh check in Studio. Only the user can approve it. |
| Test a proposed edit | `audit_recipe` | With details and previews enabled, pass 1–8 distinct edited handles in `photos` and relative sliders in `changes`. Returns actual rounded changes, before and after edge percentages and review cues. Check `unavailable` separately. The response contains no pixels, paths or approvals. Propose changes separately and let the photographer approve them. |
| Search by example | `find_related_photos` | With details and previews, pass `photo` as the reference and 1–1,000 distinct candidate handles in `photos`. Use `mode` of `similar` or `moment`, `camera` of `any` or `different`, and arrays `like` and `avoid` with zero to three distinct examples each from the eligible pool. Results include anonymous handles, elapsed seconds, edit flags and counts. No pixels, vectors, filenames or absolute capture times. |
| Open a comparison | `propose_related_review` | Pass the same fields. Studio reruns the search within that exact set. A person still chooses every target and approves any edits. |
| Describe a change for a set | `propose_selection_edit` | With photo details, pass 1–60 distinct edited handles in `photos` and one `request` of up to 240 characters. Studio translates supported relative adjustments locally and queues the settings for review. Requests cannot widen membership, mix in exports or supply approval. |
| Find face lighting concerns | `audit_face_light` | With details and previews, send 1–60 distinct handles, `view` of `catalog` or `story` and `mode` of `all`, `shade` or `bright`. Reports coverage, open cues, related handles in `similar` and a separate `kept` list. Related handles are limited to this request. Do not recommend changes for kept cues. No preview images are returned. Missing evidence is inconclusive. | For a catalog check, retry missing edited previews using only the returned `retryPhotos` handles, up to 12 per call, with `view` set to `catalogRefresh`. This can rebuild a local preview after undo. Offline originals stay offline.
| Try a face lighting change | `preview_face_light` | Supply one editable catalog handle in `photos`, the same `mode` and `method` of `auto` or `sliders`. The latter excludes Studio-only masks. Check both returned images and the current target area. Respect `preferred: false`. Kept cues decline a trial. No proposal or write. |
| Review different changes across a set | `propose_face_light_set` | After `audit_face_light`, check `otherAreas` for disagreements. Use only the requested editable catalog handles, 1–60 distinct photos with preview and detail access. Use `faceBrush` after a shade audit for a local lift, or `faceDim` after a bright audit for a local exposure reduction. Use `all`, `shade` or `bright` for whole-photo sliders. The photographer opens a new check on that exact group. An agent cannot select the subject, approve changes or retrieve approval tokens. |
| Check lighting | `audit_lighting` | With detail and preview access, pass 2–500 distinct photo handles and a view of `catalog` or `story`. Returns coverage, differences and reference handles without images. Never count unmatched photos as consistent. |
| Try a lighting change | `preview_lighting` | With the same permissions, pass the exact 2–3 edited catalog handles from a check, target first, and its axis of `light`, `warmth` or `tint`. Rechecks the match. Returns current, trial and reference previews. If `preferred` is false, keep the current edit. Neither tool queues a proposal or changes a photo. |
| Find details | `locate_details` | With detail and preview access, inspect 1–8 distinct handles in `catalog` or `story`. Returns whole readings, estimated rectangles and local readings without thumbnails. Missing previews appear in the outer `unavailable` list. Each available photo reports unavailable capabilities separately. An empty list of areas is inconclusive. |
| Compare across details | `compare_details` | With preview access, supply one editable catalog handle and two distinct bounded relative recipes `a` and `b`. Compare current, A and B previews and readings on identical rectangles. Prefer varying a single setting. A missing reading is unknown. No proposal or edit is made. |
| Measure a detail | `inspect_area` | Requires preview access. Choose a photo handle, a view of `catalog` or `story`, and an area. Story requires a selected saved proof. Missing proofs do not fall back to the catalog. |
| Compare a detail | `compare_area` | With previews enabled, use an editable catalog frame, an area and two different bounded recipes `a` and `b`. Review the same crop three ways plus whole-frame and regional measurements. No queue or edits. |
| Compare two edits | `compare_recipes` | With previews enabled, compare two distinct relative recipes on one edited frame. The current image, A and B appear in order alongside measured ranges and a list of differing controls. No selection or preference is recorded. |
| Compare real photos | `compare_photos`, `preview_recipe` | Explicit visual sharing is required. Up to four 448 px previews arrive in request order. A recipe returns current and proposed images. |
| Work on a precise list | `propose_first_edits`, `propose_recipe`, `propose_set_match` | Review the chosen thumbnails. The source look must be a different edited photo. First edits and targeted adjustments are distinct. |
| Use private styles | `propose_profile_set`, `propose_profile`, `propose_history`, `propose_request` | Use a known name on one photo or 1–1,000 distinct handles at 1–100% strength, ask for the local timeline or request a new profile. No library enumeration or remote restore. |
| Render copies | `propose_finish_copy`, `propose_layout` | Noise, skin, filter and intensity are percentages. Layout order and dimensions are explicit. Check the preview before saving. |
| Deliver | `propose_delivery`, `lightroom_readiness`, `propose_lightroom` | Named JPEG or TIFF delivery uses a reviewed list, capture order, prefix, starting number and maximum long edge. Lightroom has a separate read-only check. With details enabled, use the returned `checkFirst` handles with `inspect_photo` to explain original-strength face settings. No external path or write authorization. |

A practical sequence is to list photos, audit handles, request a comparison if allowed, preview a recipe on a representative frame, then propose that same bounded recipe for an explicit list. Recheck the result after approval before proposing a delivery. A disconnected session invalidates handles and unreviewed requests. Studio keeps explicit control of each write. See [editing sources and skill research](STUDIO_EDITING_SOURCES.md).

### Coordinates and measurements

For either area tool, pass `area` as an object with `left`, `top`, `right` and `bottom` between 0 and 1. Measure from the top left of the upright photo, excluding margins around it. Select at least eight pixels on each axis in the shared preview. Use the same view that supplied the coordinates. Do not carry a story rectangle to a differently framed catalog edit.

The bridge measures the rendered pixels before shrinking the preview. Returned crops are cut from the permitted preview capped at 768 px and sent at up to 448 px with metadata removed. The order is current, A, B for comparisons. Inspect `effective` for actual control movements, `meter` for the full image and `region` for the rectangle. `areaChange` compares each unscaled crop to the current one using the mean absolute channel difference and the percentage of pixels moving at least four 8-bit levels in any channel. Unequal crop sizes return null. JPEG noise and rendering differences can affect both. Neither measurement ranks a look or turns it into a preference.
