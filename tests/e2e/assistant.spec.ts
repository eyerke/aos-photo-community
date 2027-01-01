import { expect, test } from "@playwright/test"

test("Studio chat keeps the same photo, restores the recipe, and refuses stale agent access", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1).id
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + fid)).json()).prediction.sliders
  const before = await recipe()
  await page.goto("/shoots/" + sid + "/edit/" + fid)
  const url = page.url()
  const launch = page.getByRole("button", { name: "Ask Studio", exact: true })
  await launch.click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const button = (name: string) => chat.getByRole("button", { name, exact: true })
  const ask = async (question: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(question)
    await input.press("Enter")
  }
  await ask("How many photos per camera?")
  await button("Lenses").click()
  await button("Minimize chat").click()
  await launch.click()
  await expect(button("Lenses")).toHaveAttribute("aria-pressed", "true")
  await ask("Show me the histogram")
  await expect(chat.getByRole("img", { name: /RGB histogram/ })).toBeVisible()
  await expect(chat.getByLabel("Message Studio")).toHaveValue("")
  await ask("What does that mean?")
  await expect(chat.getByRole("note")).toBeVisible()
  await ask("How do I finish in Lightroom?")
  await expect(chat.getByText(/Read Metadata from File/)).toBeVisible()
  await ask("Brighten this photo by 0.2 EV")
  await expect(button("Apply to 1 photo")).toBeVisible({ timeout: 15000 })
  expect(await recipe()).toEqual(before)
  await button("A little less").click()
  await chat.getByText("Previous preview", { exact: true }).click()
  await expect(chat.getByRole("slider")).toHaveCount(2)
  await button("Apply to 1 photo").click()
  await button("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await recipe()).toEqual(before)
  await button("Chat options").click()
  await button("External agents").click()
  await page.getByRole("button", { name: "Allow access to this shoot" }).click()
  // A click can finish before the engine has even received the POST.
  // Require both the disconnect acknowledgement and the UI transition.
  const disconnected = page.waitForResponse((response) => {
    const request = response.request()
    return response.url().endsWith("/studio/agents") && request.method() === "POST" &&
      request.postDataJSON().action === "disconnect"
  })
  await page.getByRole("button", { name: "Disconnect" }).click()
  expect((await (await disconnected).json()).active).toBe(false)
  await expect(page.getByRole("button", { name: "Allow access to this shoot" })).toBeEnabled()
  const state = await (await page.request.get("/engine/studio/agents")).json()
  expect(state.active).toBe(false)
  const denied = await page.request.post("/engine/studio-agent", {
    headers: { "X-Studio-Session": "invalid" },
    data: { name: "shoot_summary", arguments: {} },
  })
  expect(denied.status()).toBe(403)
  expect(url).toContain(fid)
})

test("Story explanations follow the attached frame into review", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const story = async () => (await page.request.get("/engine/studio/" + sid + "/story")).json()
  await page.goto("/shoots/" + sid + "/cull")
  const launch = page.getByRole("button", { name: "Ask Studio", exact: true })
  await launch.click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const ask = async (q: string) => {
    await input.fill(q)
    await input.press("Enter")
  }
  await ask("Build a 4-photo story")
  await chat.getByRole("button", { name: "Build story", exact: true }).click()
  await expect(chat.getByText(/Open any frame to look closer/)).toBeVisible({ timeout: 20000 })
  const current = await story()
  const target = current.frames.at(-1)
  expect(current.frames.length).toBeGreaterThan(1)
  await chat.getByRole("button", { name: "Attach from shoot" }).click()
  await chat.getByLabel("Find a photo").fill(target.filename)
  await chat.locator(".sy-browser").getByRole("button", { name: target.filename, exact: true }).click()
  await ask("Why is this in my story?")
  await expect(chat.getByText(/The draft chose it/)).toBeVisible()
  await chat.getByRole("button", { name: "Review story", exact: true }).last().click()
  await expect(page.getByRole("heading", { name: target.filename, exact: true })).toBeVisible()
  expect((await story()).version).toBe(current.version)
})

test("Expanded Studio refines ordinary language, remembers only by choice and restores a reviewed set", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs disposable edited photos")
  test.setTimeout(78000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const read = async () => (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const frames = (await read()).frames.filter(
    (f: { pick: number; edited: number; misfire: boolean }) => f.pick !== -1 && f.edited && !f.misfire,
  )
  const fid = frames[0].id
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + fid)).json()).prediction.sliders
  const original = await recipe()
  const refreshed: string[][] = []
  await page.exposeFunction("recordRefresh", (ids: string[]) => refreshed.push(ids))
  await page.addInitScript(() => {
    window.addEventListener("studio:adjusted", (event) => {
      const { frames } = (event as CustomEvent<{ frames: string[] }>).detail
      void (window as unknown as { recordRefresh: (ids: string[]) => Promise<number> }).recordRefresh(frames)
    })
  })
  await page.goto("/shoots/" + sid + "/edit/" + fid + "?studio=full")
  const stage = page.getByRole("region", { name: "Studio workspace" })
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const button = (name: string) => chat.getByRole("button", { name, exact: true })
  const ask = async (text: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(text)
    await input.press("Enter")
  }
  await expect(stage.getByLabel("Brightness", { exact: true })).toBeVisible()
  await stage.getByLabel("Brightness", { exact: true }).press("ArrowRight")
  await expect(stage.getByRole("button", { name: "Apply to 1 photo" })).toBeEnabled({ timeout: 12000 })
  await expect(button("Compact view")).toBeDisabled()
  await stage.getByLabel("Reset adjustments").click()
  await ask("Make it brighter and warmer")
  await expect(button("Apply to 1 photo")).toBeVisible({ timeout: 15000 })
  await ask("And softer too")
  await expect(chat.getByText("Softer edges", { exact: false }).last()).toBeAttached({ timeout: 10000 })
  expect(await recipe()).toEqual(original)
  await stage.getByLabel("Compare on canvas").click()
  await expect(stage.getByLabel("Move comparison")).toBeVisible()
  await button("Apply to 1 photo").click()
  await expect(button("Remember a change")).toBeVisible()
  const taste = async () =>
    (await page.request.post("/engine/studio/" + sid + "/taste", { data: { action: "read" } })).json()
  expect((await taste()).items).toEqual({})
  await button("Remember a change").click()
  await chat.getByLabel("Preference to save").selectOption("Temperature")
  await button("Save for later").click()
  await expect(chat.getByText("Saved for future previews.")).toBeVisible()
  expect(Object.keys((await taste()).items)).toEqual(["Temperature"])
  await button("Restore previous style").click()
  await expect(chat.getByText("Previous choices restored.")).toBeVisible()
  await button("Undo").click()
  await expect(chat.getByText("Restored 1 photo.", { exact: false })).toBeVisible()
  expect(await recipe()).toEqual(original)
  await button("New conversation").click()
  await ask("Make it a little warmer")
  await button("Apply to 1 photo").click()
  await expect(button("Preview across the set")).toBeVisible()
  const remaining = frames.slice(1)
  const captureOthers = async () =>
    Promise.all(
      remaining.map(
        async (f: { id: string }) =>
          (await (await page.request.get("/engine/frames/" + f.id)).json()).prediction.sliders,
      ),
    )
  const others = await captureOthers()
  const justOne = await recipe()
  await ask("Apply the same style to the rest of my photos")
  const applyRest = chat.getByRole("button", { name: /^Apply to [0-9]+ photos?$/ })
  await expect(applyRest).toBeVisible()
  expect(await captureOthers()).toEqual(others)
  await applyRest.click()
  await expect(button("Undo")).toBeVisible()
  expect(await recipe()).toEqual(justOne)
  expect(await captureOthers()).not.toEqual(others)
  await button("Undo").click()
  await expect(chat.getByText(/Restored .*photo/).last()).toBeVisible()
  expect(await captureOthers()).toEqual(others)
  await stage.getByRole("button", { name: "Undo 1 photo", exact: true }).click()
  await expect.poll(recipe).toEqual(original)
  await button("New conversation").click()
  await stage.getByRole("button", { name: "View frame " + frames[0].filename, exact: true }).click()
  await ask("Add film grain")
  await expect(button("Apply to 1 photo")).toBeVisible({ timeout: 12000 })
  await button("Dismiss").click()
  await button("New conversation").click()
  await ask("Hey edit alll reception photos like this image")
  const group = chat.getByRole("region", { name: "Review matching photos" })
  await expect(group).toBeVisible({ timeout: 25000 })
  await expect(group.getByRole("button", { name: frames[0].filename })).toHaveCount(0)
  await expect(group.getByRole("button", { name: /Review first edits|Preview the look/ })).toBeVisible()
  expect(await recipe()).toEqual(original)
  await button("New conversation").click()
  await ask("Erase this")
  await expect(page.getByTestId("erase-canvas")).toBeVisible({ timeout: 18000 })
  await expect(page.getByRole("button", { name: "Eraser brush" })).toHaveAttribute("aria-pressed", "true")
  await page.getByRole("button", { name: "Cancel", exact: true }).click()
  await button("New conversation").click()
  await ask("Swap this face")
  await expect(page.getByRole("dialog", { name: "Choose an expression" })).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(page.getByRole("dialog", { name: "Choose an expression" })).toHaveCount(0)
  await ask("She blinked")
  await expect(page.getByRole("dialog", { name: "Repair eyes" })).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(page.getByRole("dialog", { name: "Repair eyes" })).toHaveCount(0)
  await stage.getByLabel("MCP agents").click()
  await expect(stage.getByText("Small previews")).toBeVisible()
  expect(refreshed).toHaveLength(0)
  await button("Compact view").click()
  await expect.poll(() => refreshed.length).toBe(1)
  expect(refreshed[0]).toContain(fid)
  expect(refreshed[0].length).toBeGreaterThan(1)
  expect(new Set(refreshed[0]).size).toBe(refreshed[0].length)
  expect(await recipe()).toEqual(original)
})

test("Studio saves a look separately, reopens its version and previews with undo", async ({
  page,
  browserName,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1).id
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + fid)).json()).prediction.sliders
  const original = await recipe()
  const name = "Soft light " + browserName
  await page.goto("/shoots/" + sid + "/edit/" + fid)
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (text: string) => chat.getByRole("button", { name: text, exact: true })
  const ask = async (text: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(text)
    await input.press("Enter")
  }
  const launch = page.getByRole("button", { name: "Ask Studio", exact: true })
  await launch.click()
  await ask("Make this a little brighter and warmer")
  await expect(btn("Save as profile")).toBeVisible({ timeout: 15000 })
  await ask("Make this a profile called " + name)
  await expect(chat.getByLabel("Profile name")).toHaveValue(name)
  await btn("Save profile").click()
  await expect(chat.getByText("Saved " + name + " on this Mac")).toBeVisible()
  expect(await recipe()).toEqual(original)
  await page.reload()
  await launch.click()
  await ask("Try my " + name + " profile")
  await expect(chat.getByRole("combobox", { name: "Profile", exact: true })).toContainText(name + " · v1")
  await chat.getByRole("slider", { name: "Strength" }).press("ArrowLeft")
  await btn("Preview profile").click()
  await expect(btn("Apply to 1 photo")).toBeVisible({ timeout: 15000 })
  await expect(chat.getByText(/v1 · 95%/)).toBeVisible()
  expect(await recipe()).toEqual(original)
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeVisible()
  const profileState = await recipe()
  expect(profileState).not.toEqual(original)
  await page.reload()
  await launch.click()
  await ask("What changed on this photo?")
  const timeline = chat.getByRole("region", { name: "Photo history" })
  await expect(timeline).toContainText(name + " · v1 · 95%")
  await timeline.getByRole("button", { name: "Compare before this edit" }).first().click()
  await expect(btn("Restore this version")).toBeVisible({ timeout: 15000 })
  expect(await recipe()).toEqual(profileState)
  await btn("Restore this version").click()
  await expect(btn("Undo")).toBeVisible()
  expect(await recipe()).toEqual(original)
  await btn("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await recipe()).toEqual(profileState)
  const previous = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const undone = await page.request.post("/engine/studio/" + sid + "/adjust", {
    data: { action: "undo", token: previous.undo.token, confirm: true },
  })
  expect(undone.ok()).toBeTruthy()
  expect(await recipe()).toEqual(original)
})

test("Studio reviews local finishing tools and a sized masonry layout", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  test.setTimeout(130000)
  page.setDefaultTimeout(13000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const frames = data.frames.filter(
    (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  await page.goto("/shoots/" + sid + "/edit/" + frames[0].id)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  async function ask(text: string) {
    const input = chat.getByLabel("Message Studio")
    await input.fill(text)
    await input.press("Enter")
  }
  await ask("Create a 1080 x 1350 masonry layout with a 24 px white border")
  const sheet = page.getByRole("dialog", { name: "Photo layout" })
  await expect(sheet).toBeVisible()
  await expect(sheet.getByLabel("Width", { exact: true })).toHaveValue("1080")
  await expect(sheet.getByLabel("Height", { exact: true })).toHaveValue("1350")
  await expect(sheet.getByLabel("Border (px)")).toHaveValue("24")
  await expect(sheet.getByRole("button", { name: "Masonry" })).toHaveAttribute("aria-pressed", "true")
  await sheet.getByRole("button", { name: frames[1].filename, exact: true }).click()
  await sheet.getByRole("button", { name: "Move photo 2 earlier" }).click()
  await sheet.getByRole("combobox", { name: "Aspect ratio" }).selectOption("1:1")
  await expect(sheet.getByLabel("Height", { exact: true })).toHaveValue("1080")
  await sheet.getByRole("combobox", { name: "Save as" }).selectOption("psd")
  await expect(sheet.getByRole("img", { name: "Layout preview" })).toBeVisible()
  await expect(sheet.getByRole("button", { name: "Save PSD" })).toBeEnabled()
  await sheet.getByRole("button", { name: "Cancel" }).click()
  await ask("Noise reduction")
  const tone = page.getByRole("dialog", { name: "Reduce noise" })
  await expect(tone.getByLabel("Noise reduction")).toHaveValue("55", { timeout: 30000 })
  await tone.getByRole("combobox", { name: "Filter", exact: true }).selectOption("matte")
  await tone.getByLabel("Layered Photoshop file").check()
  await tone.getByRole("button", { name: "Preview changes" }).click()
  await expect(tone.getByRole("button", { name: "Save PSD" })).toBeEnabled({ timeout: 40000 })
  await tone.getByRole("button", { name: "Compare original" }).click()
  await expect(tone.getByRole("button", { name: "Save PSD" })).toBeDisabled()
  await tone.getByRole("button", { name: "Cancel" }).click()
  await ask("Remove sensor dust")
  const dust = page.getByRole("dialog", { name: "Review dust spots" })
  await expect(dust.getByRole("checkbox", { name: /Dust spots/ })).toBeChecked({ timeout: 30000 })
  await dust.getByRole("button", { name: "Cancel" }).click()
  await ask("Skin touch ups")
  const skin = page.getByRole("dialog", { name: "Touch up skin" })
  await expect(skin.getByLabel("Skin softening")).toHaveValue("35", { timeout: 30000 })
  await skin.getByRole("button", { name: "Cancel" }).click()
})

test("Studio carries the reviewed edit into a numbered delivery and shows the actual saved photo", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1).id
  await page.goto("/shoots/" + sid + "/edit/" + fid)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  await input.fill("Make this a little brighter and warmer then export as JPEG named Sunset-007 at 900px")
  await input.press("Enter")
  await expect(btn("Apply to 1 photo")).toBeVisible({ timeout: 15000 })
  await expect(btn("Review export")).toHaveCount(0)
  await btn("Apply to 1 photo").click()
  await btn("Review export").click({ timeout: 10000 })
  await expect(page.locator(".sy-chat")).toHaveAttribute("data-overlay", "true")
  const proof = page.getByTestId("studio-delivery")
  await expect(page.getByTestId("export-filename-preview")).toContainText("Sunset-007.jpg")
  await expect(proof).toContainText("900 px long edge")
  await expect(proof).toContainText("Reviewed group")
  const submitted = page.waitForRequest((r) => r.url().endsWith("/export/delivery") && r.method() === "POST")
  await page.getByTestId("export-confirm").click()
  const body = (await submitted).postDataJSON()
  expect(body.frame_ids).toEqual([fid])
  expect(body.resize.long_edge).toBe(900)
  expect(body.sequence_start).toBe(7)
  expect(body.include_source_metadata).toBe(false)
  await expect(page.getByTestId("export-summary")).toBeVisible({ timeout: 30000 })
  const receipt = page.getByTestId("export-dialog")
  await expect(receipt).toContainText("Sunset-007.jpg")
  await receipt.getByRole("button", { name: "Preview Sunset-007.jpg" }).click({ timeout: 8000 })
  await expect(page.getByTestId("saved-image")).toBeVisible()
  await page.keyboard.press("Escape")
  await page.keyboard.press("Escape")
  await btn("Undo").click({ timeout: 8000 })
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  await input.fill("What did I export?")
  // Undo can finish before the refreshed catalog is ready. An early Return
  // intentionally keeps the draft, which is covered by its own test.
  await expect(btn("Send message")).toBeEnabled()
  await input.press("Enter")
  await btn("View Sunset-007.jpg").click({ timeout: 8000 })
  await expect(chat.getByRole("img", { name: "Saved copy Sunset-007.jpg" })).toBeVisible()
})

test("Profile story review retains one-frame instructions, exclusions and export settings", async ({
  page,
  browserName,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const api = "/engine/studio/" + sid
  const summary = await (await page.request.get(api + "/summary")).json()
  // The public burst includes an automatic rejection. Explicitly keep the
  // alternate in this disposable shoot before building a three-frame story.
  for (const frame of summary.frames) {
    if (frame.pick === -1 && !frame.misfire) {
      expect(
        (await page.request.post("/engine/frames/" + frame.id + "/flag", { data: { pick: 1 } })).ok(),
      ).toBeTruthy()
    }
  }
  const first = summary.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const recipe = async (id: string) =>
    (await (await page.request.get("/engine/frames/" + id)).json()).prediction.sliders
  const name = "Window " + browserName
  await page.goto("/shoots/" + sid + "/edit/" + first.id)
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const button = (name: string) => chat.getByRole("button", { name, exact: true })
  const ask = async (q: string) => {
    await chat.getByLabel("Message Studio").fill(q)
    await chat.getByLabel("Message Studio").press("Enter")
  }
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  await ask("Exposure +⅓ EV, highlights -15")
  await expect(button("Save as profile")).toBeVisible()
  await ask("Make this a profile called " + name)
  await button("Save profile").click()
  await expect(chat.getByText("Saved " + name + " on this Mac")).toBeVisible()
  await ask("Build a 5-photo story")
  await button("Build story").click()
  await expect(chat.getByText(/Open any frame to look closer/)).toBeVisible()
  const story = await (await page.request.get(api + "/story")).json()
  const members: { id: string; filename: string }[] = story.frames
  expect(members.length).toBeGreaterThanOrEqual(3)
  const before = await Promise.all(members.map((f) => recipe(f.id)))
  await button("Expand chat").click()
  await ask(
    "Try my " + name + " profile on the story at 50% then export them as JPEGs named Evening-005 at 1200px",
  )
  await expect(chat.getByRole("combobox", { name: "Photos", exact: true })).toHaveValue("story")
  await button("Review photos").click()
  const group = chat.getByRole("region", { name: "Review matching photos" })
  await expect(group.getByRole("button", { pressed: true })).toHaveCount(members.length)
  await group.getByRole("button", { name: members[0].filename, exact: true }).click()
  await group.getByRole("button", { name: "Preview the look" }).click()
  const strip = page.getByRole("group", { name: "Reviewed photos", exact: true })
  await expect(strip.getByRole("button")).toHaveCount(members.length - 1)
  await expect(strip.getByRole("button", { name: "View frame " + members[0].filename })).toHaveCount(0)
  const samples = chat.getByRole("group", { name: "Compare edits across photos" })
  const old = await samples.locator("button[aria-pressed=true]").getAttribute("aria-label")
  await ask("Show me another")
  await expect(samples.locator("button[aria-pressed=true]")).not.toHaveAttribute("aria-label", old!)
  const current = await samples.locator("button[aria-pressed=true]").getAttribute("aria-label")
  let reads = 0
  page.on("request", req => {
    if (req.method() === "POST" && req.url().endsWith(api + "/adjust") &&
        req.postDataJSON().action === "histogram") reads++
  })
  await ask("Show me the histogram")
  const meter = chat.getByRole("region", { name: "Proposed histogram" })
  await expect(meter).toBeVisible()
  await ask("What does that mean?")
  await expect(meter.getByRole("note")).toContainText("Before the edit")
  await ask("Are my highlights blown out?")
  await expect(meter.getByRole("note")).toContainText("white")
  await expect(meter.getByRole("button", { name: "RGB" })).toHaveAttribute("aria-pressed", "true")
  await meter.getByRole("button", { name: "Light", exact: true }).click()
  await expect(meter.getByRole("img", { name: /Light histogram/ })).toBeVisible()
  expect(reads).toBe(1)
  await ask("Is the red channel clipping?")
  await expect(meter.getByRole("button", { name: "Red", exact: true })).toHaveAttribute(
    "aria-pressed",
    "true",
  )
  await expect(meter.getByText(/how much detail the RAW can recover/)).toBeVisible()
  await expect(meter.getByRole("img", { name: /Red histogram/ })).toBeVisible()
  expect(reads).toBe(1)
  await ask("Check this edit")
  const critique = page.getByTestId("studio-critique")
  await expect(critique.getByText("Checking 1 of " + (members.length - 1) + " photos")).toBeVisible()
  await expect(critique.getByText(current!.replace("Preview on ", ""), { exact: true })).toBeVisible()
  await expect(critique.getByRole("button", { name: "Gentler" })).toHaveCount(0)
  await critique.getByRole("button", { name: "Back to preview" }).click()
  await expect(meter.getByRole("img", { name: /Red histogram/ })).toBeVisible()
  await ask("It's too blue")
  const confirm = button("Apply to " + (members.length - 1) + " photos")
  await expect(confirm).toBeDisabled()
  await button("Just this one").click()
  await expect(chat.getByText(/Fine-tuned separately/)).toBeVisible()
  await expect(meter.getByRole("img", { name: /Red histogram/ })).toBeVisible()
  await expect(meter).toContainText(current!.replace("Preview on ", ""))
  await button("Hide histogram").click()
  await expect(meter).toHaveCount(0)
  expect(await Promise.all(members.map((f) => recipe(f.id)))).toEqual(before)
  await confirm.click()
  await expect(button("Review export")).toBeVisible()
  const after = await Promise.all(members.map((f) => recipe(f.id)))
  expect(after[0]).toEqual(before[0])
  const wb = (values: { name: string; value: number }[]) =>
    values.find((v) => v.name === "Temperature")!.value
  for (let i = 1; i < members.length; i++) {
    expect(after[i]).not.toEqual(before[i])
    const correction = current === "Preview on " + members[i].filename ? 280 : 0
    expect(Math.abs(wb(after[i]) - wb(before[i]) - correction)).toBeLessThanOrEqual(0.51)
  }
  await button("Review export").click()
  const delivery = page.getByTestId("export-dialog")
  await expect(delivery.getByTestId("export-filename-preview")).toContainText("Evening-005.jpg")
  await expect(delivery.locator(".export-summary")).toContainText("1200 px long edge")
  await expect(delivery.locator(".export-summary")).not.toContainText("Full-Res")
  await page.keyboard.press("Escape")
  await button("Undo").click()
  await expect(chat.getByText(/Restored \d+ photos/)).toBeVisible()
  expect(await Promise.all(members.map((f) => recipe(f.id)))).toEqual(before)
})

test("Detail check keeps the same photo and proposed edit through keyboard selection and undo", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1).id
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + fid)).json()).prediction.sliders
  const before = await recipe()
  await page.goto("/shoots/" + sid + "/edit/" + fid)
  const url = page.url()
  let release!: () => void
  const waitForMeter = new Promise<void>((resolve) => {
    release = resolve
  })
  let delayed = false
  await page.route(
    "**/engine/studio/" + sid + "/summary",
    async (route) => {
      delayed = true
      await waitForMeter
      await route.continue()
    },
    { times: 1 },
  )
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const ask = async (q: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(q)
    await input.press("Enter")
  }
  const check = page.getByTestId("studio-detail")
  const press = (name: string) => check.getByRole("button", { name, exact: true })
  const button = (name: string) => chat.getByRole("button", { name, exact: true })
  try {
    await expect.poll(() => delayed).toBe(true)
    await ask("Is his suit too dark?")
    await expect(press("Shadows")).toHaveAttribute("aria-pressed", "true")
    await expect(
      check.getByRole("img", { name: data.frames.find((r: { id: string }) => r.id === fid).filename }),
    ).toBeVisible()
  } finally {
    release()
  }
  const region = press("Select area on photo")
  await region.press("Enter")
  await region.press("ArrowRight")
  await region.press("=")
  await expect(check.getByRole("img", { name: "Measured area" })).toBeVisible()
  await press("Compare lighter shadows").click()
  await press("+15").click()
  await press("Compare exposure instead").click()
  await press("+0.33 EV").click()
  expect(await recipe()).toEqual(before)
  await press("Review edit").click()
  await expect(button("Apply to 1 photo")).toBeVisible()
  await ask("Did we blow out her dress?")
  await expect(press("Highlights")).toHaveAttribute("aria-pressed", "true")
  await press("Start in the center").click()
  await expect(press("Save to chat")).toBeVisible()
  await expect(press("Compare softer highlights")).toHaveCount(0)
  await press("Save to chat").click()
  await expect(chat.getByText(/Proposed edit · In the marked area/)).toBeVisible()
  await expect(page).toHaveURL(url)
  expect(await recipe()).toEqual(before)
  await button("Apply to 1 photo").click()
  await expect(button("Undo")).toBeVisible()
  const changed = (await recipe()).filter((r: { value: number }, i: number) => r.value !== before[i].value)
  expect(changed.map((r: { name: string }) => r.name)).toEqual(["Exposure2012"])
  await button("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await recipe()).toEqual(before)
  await ask("Show me the histogram")
  await button("Check an area").click()
  await press("Start in the center").click()
  await press("Close").click()
  await expect(check).toHaveCount(0)
  expect(await recipe()).toEqual(before)
})

test("A late visual suggestion cannot move a manual selection, and a fresh question can choose a numbered face", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((r: { edited: number; pick: number }) => r.edited && r.pick !== -1).id
  await page.goto("/shoots/" + sid + "/edit/" + fid)
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const check = page.getByTestId("studio-detail")
  const ask = async (text: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(text)
    await input.press("Enter")
  }
  let release!: () => void
  const ready = new Promise<void>((resolve) => {
    release = resolve
  })
  const measured: number[] = []
  // Inject positions only. Read each rectangle with the real sample preview and engine.
  await page.route("**/engine/studio/" + sid + "/detail", async (route) => {
    const body = route.request().postDataJSON()
    if (body.action === "measure") measured.push(body.area.left)
    if (body.action !== "locate") return route.continue()
    await ready
    const image =
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
    await route.fulfill({
      json: {
        unavailable: [],
        areas: [0.1, 0.68].map((left, i) => ({
          kind: "face",
          label: "Face " + (i + 1),
          area: { left, top: 0.1, right: left + 0.15, bottom: 0.35 },
          image,
          current: {
            medianLight: 90,
            pixels: 900,
            meter: { RGB: [0, 0], Red: [0, 0], Green: [0, 0], Blue: [0, 0], Light: [0, 0] },
          },
        })),
      },
    })
  })
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  try {
    await ask("Check face 2")
    await check.getByRole("button", { name: "Start in the center" }).click()
    await expect(check.getByRole("img", { name: "Measured area" })).toBeVisible()
  } finally {
    release()
  }
  const second = check.getByRole("button", { name: "Face 2", exact: true })
  await expect(second).toHaveAttribute("aria-pressed", "false")
  await expect(check.getByRole("button", { name: "Save to chat" })).toBeEnabled()
  expect(measured).toEqual([0.425])
  await check.getByRole("button", { name: "Close", exact: true }).click()
  await ask("Check the face on the right")
  await expect(second).toHaveAttribute("aria-pressed", "true")
  await expect(check.getByRole("img", { name: "Measured area" })).toBeVisible()
  expect(measured.at(-1)).toBe(0.68)
  await check.getByRole("button", { name: "Face 1", exact: true }).click()
  await expect(check.getByRole("img", { name: "Measured area" })).toBeVisible()
  expect(measured.at(-1)).toBe(0.1)
})

test("Lighting check respects scope changes and keeps an unapproved edit intact", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1).id
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + fid)).json()).prediction.sliders
  const before = await recipe()
  const scopes: string[] = []
  page.on("request", (r) => {
    if (r.url().endsWith("/lighting") && r.postDataJSON()?.action === "scan")
      scopes.push(r.postDataJSON().scope)
  })
  await page.goto("/shoots/" + sid + "/edit/" + fid)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const check = page.getByTestId("studio-lighting")
  const input = chat.getByLabel("Message Studio")
  const ask = async (text: string) => {
    await input.fill(text)
    await input.press("Enter")
  }
  await ask("Brighten this photo by 0.2 EV")
  const apply = chat.getByRole("button", { name: "Apply to 1 photo", exact: true })
  await expect(apply).toBeVisible({ timeout: 15000 })
  await ask("Check the lighting across my edited photos")
  await expect(check.getByLabel("Photos to check")).toHaveValue("edited")
  await expect(check.getByText(/checked ·/)).toBeVisible()
  await check.getByLabel("Photos to check").selectOption("stars")
  await expect(check.getByText(/checked ·/)).toBeVisible()
  await expect(check.getByRole("button", { name: "Review edit" })).toHaveCount(0)
  await check.getByRole("button", { name: "Close", exact: true }).click()
  await expect(apply).toBeEnabled()
  expect(await recipe()).toEqual(before)
  expect(scopes).toContain("edited")
  expect(scopes.at(-1)).toBe("stars")
  expect(scopes).not.toContain("shoot")
})

test("Face light scopes the shoot, separates modes and keeps a pending edit", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1).id
  const calls: string[] = []
  page.on("request", (r) => {
    if (r.url().endsWith("/lighting")) {
      const b = r.postDataJSON()
      if (b.action === "scan") calls.push([b.scope, b.faces ?? "nearby"].join("/"))
    }
  })
  await page.goto("/shoots/" + sid + "/edit/" + fid)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const ask = async (text: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(text)
    await input.press("Enter")
  }
  await ask("Brighten this photo by 0.2 EV")
  const apply = chat.getByRole("button", { name: "Apply to 1 photo", exact: true })
  await expect(apply).toBeVisible({ timeout: 15000 })
  await ask("Find backlit portraits in my edited photos")
  const dialog = page.getByTestId("studio-lighting")
  await expect(dialog.getByLabel("Photos to check")).toHaveValue("edited")
  await expect(dialog.getByLabel("Light on faces")).toHaveValue("shade")
  await expect(dialog.getByText(/with faces measured/)).toBeVisible()
  await dialog.getByLabel("Light on faces").selectOption("bright")
  await expect(dialog.getByText(/with faces measured/)).toBeVisible()
  await expect(dialog.getByRole("button", { name: "Review edit" })).toHaveCount(0)
  await dialog.getByRole("button", { name: "Nearby photos" }).click()
  await expect(dialog.getByText(/with close matches/)).toBeVisible()
  await dialog.getByRole("button", { name: "Faces", exact: true }).click()
  await expect(dialog.getByLabel("Light on faces")).toHaveValue("all")
  await expect(dialog.getByText(/with faces measured/)).toBeVisible()
  await dialog.getByRole("button", { name: "Close", exact: true }).click()
  await expect(apply).toBeEnabled()
  expect(calls).toEqual(["edited/shade", "edited/bright", "edited/nearby", "edited/all"])
})

test("Opening Studio keeps the visible draft on immediate Enter and ignores composition", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1).id
  await page.goto("/shoots/" + sid + "/edit/" + fid)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  await input.fill("An unfinished thought")
  await input.dispatchEvent("keydown", { key: "Enter", isComposing: true })
  await expect(chat.getByRole("log")).not.toContainText("An unfinished thought")
  await input.press("Shift+Enter")
  await expect(input).toHaveValue("An unfinished thought\n")
  // Simulate the text system committing the visible value immediately before
  // the key event, while the framework still knows the previous draft.
  const question = "Make this a little brighter and warmer"
  await input.evaluate((node, value) => {
    const field = node as HTMLTextAreaElement
    field.value = value
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }))
  }, question)
  await expect(chat.getByRole("log")).toContainText(question, { timeout: 3500 })
  await expect(input).toHaveValue("")
  await expect(chat.getByRole("button", { name: "Save as profile", exact: true })).toBeVisible()
})

test("Unfinished asks for a scoped count without starting the Lightroom handoff", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const frames = data.frames.filter((f: { pick: number; misfire: boolean }) => f.pick === 1 && !f.misfire)
  const waiting = frames.filter((f: { edited: number }) => !f.edited)
  const writes: string[] = []
  page.on("request", (r) => {
    if (r.method() === "POST" && /\/(?:write|adjust|action|delivery|finish)(\/|$)/.test(r.url()))
      writes.push(r.url())
  })
  await page.goto("/shoots/" + sid + "/cull")
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  await input.fill("How many photos are unfinished in my shortlist?")
  await input.press("Enter")
  await expect(chat.getByRole("log")).toContainText(
    "Shortlist · " + waiting.length + " of " + frames.length + " photo",
  )
  await input.fill("Is my shortlist ready for Lightroom?")
  await input.press("Enter")
  await expect(chat.getByRole("log")).toContainText("ready for Lightroom.")
  await expect(chat.getByRole("log")).toContainText("No files written.")
  await expect(input).toHaveValue("")
  expect(writes).toEqual([])
})

test("Keep this light advances, respects exact contact sheet choices and lets me revisit the originals", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
  // Deterministic lighting decisions on both browser engines, even without the
  // native detector. The Python tests exercise the real catalog and receipt checks.
  const kept = new Map<number, string>()
  const mutations: number[][] = []
  let scans = 0
  const photo = (i: number) => ({
    index: i,
    id: "photo" + i,
    name: "Frame " + i,
    kept: kept.get(i) ?? null,
    image: pixel,
    crop: pixel,
  })
  await page.route("**/engine/jobs/faceReview", (r) =>
    r.fulfill({
      json: {
        status: "done",
        result: {
          total: 3,
          read: 3,
          measured: 3,
          checks: [0, 1, 2].map((i) => ({
            ...photo(i),
            similar: [0, 1, 2].filter((j) => j !== i),
            source: "edit",
            editable: true,
            kind: "shade",
            reason: "backlight",
            reading: { upper: 60 },
            surround: 200,
            position: 0,
            faces: 1,
          })),
        },
      },
    }),
  )
  await page.route("**/engine/studio/" + sid + "/lighting", async (r) => {
    const b = r.request().postDataJSON()
    if (b.action === "scan") {
      expect(b.scope).toBe("shortlist")
      expect(b.faces).toBe("all")
      scans++
      return r.fulfill({ json: { job_id: "faceReview" } })
    }
    expect(b.job).toBe("faceReview")
    if (b.action === "open") return r.fulfill({ json: photo(b.index) })
    if (b.action === "similar") return r.fulfill({ json: { photos: [0, 1, 2].map(photo) } })
    expect(["keep", "restore"]).toContain(b.action)
    expect(b.confirm).toBe(true)
    expect(b.indices[0]).toBe(b.index)
    mutations.push(b.indices)
    const receipt = b.action === "keep" ? "decision" + mutations.length : null
    for (const i of b.indices) {
      if (receipt) kept.set(i, receipt)
      else {
        expect(kept.get(i)).toBe(b.receipt)
        kept.delete(i)
      }
    }
    return r.fulfill({ json: { receipt, indices: b.indices } })
  })
  await page.goto("/shoots/" + sid + "/cull")
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const input = page.getByLabel("Message Studio")
  await input.fill("Check face lighting in my shortlist")
  await input.press("Enter")
  const dialog = page.getByTestId("studio-lighting")
  const sheet = page.getByTestId("studio-similar-light")
  const btn = (name: string) => dialog.getByRole("button", { name, exact: true })
  const frame = (i: number) => dialog.getByRole("img", { name: "Frame " + i, exact: true })
  await expect(frame(0)).toBeVisible()
  await btn("See 2 similar photos").click()
  await expect(sheet.getByRole("button", { name: "Frame 1" })).toHaveAttribute("aria-pressed", "false")
  await sheet.getByRole("button", { name: "Frame 2" }).click()
  await sheet.getByRole("button", { name: "Keep light on 2 photos" }).click()
  await expect(frame(1)).toBeVisible()
  await expect(dialog.getByText("1 of 1")).toBeVisible()
  expect(mutations).toEqual([[0, 2]])
  await btn("Undo").click()
  await expect(frame(0)).toBeVisible()
  await expect(btn("Kept · 2")).toHaveCount(0)
  await dialog.press("k")
  await expect(frame(1)).toBeVisible()
  await btn("Keep this light").click()
  await expect(frame(2)).toBeVisible()
  await btn("Keep this light").click()
  await expect(dialog.getByText(/reviewed every flagged photo/)).toBeVisible()
  await btn("Close").click()
  await input.fill("Show me the lighting I kept in my shortlist")
  await input.press("Enter")
  await expect(frame(0)).toBeVisible()
  await expect(btn("Try more light")).toHaveCount(0)
  await btn("Next difference").click()
  await expect(frame(1)).toBeVisible()
  await btn("Return to review").click()
  await expect(frame(1)).toBeVisible()
  await expect(btn("Try more light")).toBeEnabled()
  expect(scans).toBe(2)
  expect(mutations).toEqual([[0, 2], [0, 2], [0], [1], [2], [1]])
})

test("A photo context response cannot erase text that is being committed in Studio", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const frame = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  await page.goto("/shoots/" + sid + "/edit/" + frame.id)
  let release!: () => void
  const ready = new Promise<void>((r) => {
    release = r
  })
  await page.route("**/engine/studio/" + sid + "/summary", async (route) => {
    await ready
    await route.continue()
  })
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const text = "Brighten this photo by 0.2 EV"
  try {
    await input.focus()
    // The native text system has written the value but the input event has
    // not yet reached React. A newly populated attachment re-renders the form.
    await input.evaluate((el, value) => {
      ;(el as HTMLTextAreaElement).value = value
    }, text)
  } finally {
    release()
  }
  await expect(chat.getByRole("button", { name: frame.filename, exact: true })).toBeVisible()
  await expect(input).toHaveValue(text, { timeout: 1200 })
  await input.press("Enter")
  await expect(chat.getByRole("button", { name: "Apply to 1 photo", exact: true })).toBeVisible()
  await expect(input).toHaveValue("")
  await input.press("ArrowUp")
  await expect(input).toHaveValue(text)
  await expect(chat.getByRole("button", { name: "Send message" })).toBeEnabled()
})

test("Intentional silhouette stays on the attached photo without storing a decision or replacing a preview", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const frame = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  await page.goto("/shoots/" + sid + "/edit/" + frame.id)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const check = page.getByTestId("studio-lighting")
  const calls: { action: string }[] = []
  page.on("request", (r) => {
    if (r.url().endsWith("/lighting")) calls.push(r.postDataJSON())
  })
  await input.fill("That silhouette was intentional.")
  await input.press("Enter")
  await expect(check.getByText("This photo only")).toBeVisible()
  await expect(check.getByText(/of 1 checked/)).toBeVisible()
  await expect(check.getByRole("button", { name: "Try more light" })).toHaveCount(0)
  await expect(check.getByLabel("Photos to check")).toHaveCount(0)
  await check.getByRole("button", { name: "Close", exact: true }).click()
  await input.fill("Brighten this photo by 0.2 EV")
  await input.press("Enter")
  const apply = chat.getByRole("button", { name: "Apply to 1 photo", exact: true })
  await expect(apply).toBeEnabled()
  await input.fill("Keep this light")
  await input.press("Enter")
  await expect(chat.getByText(/pending proposal before keeping/)).toBeVisible()
  await expect(apply).toBeEnabled()
  expect(calls.filter((c) => c.action !== "open")).toEqual([
    { action: "scan", scope: "photo", frame: frame.id, faces: "shade" },
  ])
})

test("Lighting contact sheet reviews only explicit choices across pages, skips kept light and undoes the set", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
  const root = "**/engine/studio/" + sid + "/"
  const changes: string[] = []
  const checked: number[] = []
  const frame = (i: number) => ({
    id: "frame" + i,
    name: "Photo " + i,
    index: i,
    source: "edit",
    editable: i !== 2,
    kept: i === 1 ? "intentional" : null,
    reason: "backlight",
    kind: "shade",
    reading: { median: 40 },
  })
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  await page.route(root + "summary", async (r) => {
    await r.fulfill({
      json: { ...data, undo: changes.length === 1 ? { count: 2, token: "lighting" } : null },
    })
  })
  await page.route("**/engine/jobs/lightSet", (r) =>
    r.fulfill({
      json: {
        status: "done",
        result: { total: 6, read: 6, measured: 6, checks: [0, 1, 2, 3, 4, 5].map(frame) },
      },
    }),
  )
  await page.route(root + "lighting", async (r) => {
    const b = r.request().postDataJSON()
    if (b.action === "scan") {
      expect(b).toEqual({ scope: "edited", action: "scan", faces: "shade" })
      return r.fulfill({ json: { job_id: "lightSet" } })
    }
    expect(b.job).toBe("lightSet")
    if (b.action === "lightOption") {
      checked.push(b.index)
      return r.fulfill({
        json: {
          ...frame(b.index),
          ticket: b.index === 3 ? undefined : "key" + b.index + (b.face ?? ""),
          face: b.index === 0 ? (b.face ?? "a") : undefined,
          areas:
            b.index === 0
              ? [
                  { key: "a", crop: pixel, preview: pixel, before: 40, after: 47 },
                  { key: "b", crop: pixel, preview: pixel, before: 50, after: 55 },
                ]
              : [],
          crop: pixel,
          current: pixel,
          trial: {
            control: "Shadows2012",
            effective: 10,
            image: pixel,
            crop: pixel,
            after: { median: 47 },
            remaining: b.index === 0 ? "backlight" : null,
            preferred: b.index !== 3,
            caution: b.index === 3 ? "faces" : null,
          },
        },
      })
    }
    expect(b).toEqual({
      job: "lightSet",
      action: "applyLights",
      confirm: true,
      selected: [
        { index: 0, ticket: "key0b", face: "b" },
        { index: 5, ticket: "key5" },
      ],
    })
    changes.push("apply")
    return r.fulfill({ json: { frames: ["frame0", "frame5"], count: 2, token: "lighting" } })
  })
  await page.route(root + "adjust", (r) => {
    expect(r.request().postDataJSON()).toEqual({ action: "undo", confirm: true, token: "lighting" })
    changes.push("undo")
    return r.fulfill({ json: { frames: ["frame0", "frame5"], count: 2, undo: null } })
  })
  await page.goto("/shoots/" + sid + "/cull")
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const input = page.getByLabel("Message Studio")
  await input.fill("Fix dark faces except the bride")
  await input.press("Enter")
  await expect(page.getByText(/I can’t safely match that request/)).toBeVisible()
  await expect(page.getByTestId("studio-light-set")).toHaveCount(0)
  await input.fill("Fix dark faces in my edited photos")
  await input.press("Enter")
  const grid = page.getByTestId("studio-light-set")
  const btn = (name: string) => grid.getByRole("button", { name, exact: true })
  await expect(btn("Include Photo 4")).toBeVisible()
  await expect(btn("Review selection")).toBeDisabled()
  await expect(btn("Include Photo 3")).toHaveCount(0)
  await btn("Check faces in Photo 0").click()
  await expect(grid.getByText(/face is still in shadow/)).toBeVisible()
  await expect(btn("Check face 2").locator("img")).toHaveCount(2)
  await expect(btn("Check face 2")).toContainText("+5")
  await expect(btn("Check face 2")).toHaveAccessibleDescription("Brightness 50 → 55")
  await btn("Include Photo 0").click()
  await btn("Check face 2").click()
  await expect(btn("Check face 2")).toHaveAttribute("aria-pressed", "true")
  await expect(btn("Include Photo 0")).toHaveAttribute("aria-pressed", "false")
  await expect(grid.getByText(/40 to 47/)).toBeVisible()
  await btn("Include Photo 0").click()
  await btn("Grid").click()
  await btn("Next photos").click()
  await btn("Include Photo 5").click()
  await btn("Cancel").click()
  await btn("Keep reviewing").click()
  await btn("Review 2 photos").click()
  await expect(btn("Include Photo 4")).toHaveCount(0)
  expect(checked).toEqual([0, 3, 4, 0, 5])
  expect(changes).toEqual([])
  await btn("Apply to 2 photos").click()
  await expect(grid).toHaveCount(0)
  await page.getByRole("button", { name: "Undo", exact: true }).last().click()
  await expect(page.getByText("Restored the previous lighting on 2 photos.")).toBeVisible()
  expect(changes).toEqual(["apply", "undo"])
})

test("Similar photos keeps example votes temporary, reviews exact choices and blocks a stale match", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const root = "/engine/studio/" + sid + "/"
  const { frames } = await (await page.request.get(root + "summary")).json()
  const anchor = frames.find((f: { edited: boolean; pick: number }) => f.edited && f.pick !== -1)
  const [one, two] = frames.filter((f: { id: string }) => f.id !== anchor.id)
  const actions: string[] = []
  let edited = true
  await page.route("**" + root + "related", async (r) => {
    const b = r.request().postDataJSON()
    expect(b.frame).toBe(anchor.id)
    actions.push(b.action)
    if (b.action === "check") {
      expect(b).toEqual({
        action: "check",
        frame: anchor.id,
        mode: "similar",
        scope: "shortlist",
        other: false,
        like: [],
        avoid: [],
        selected: [one.id],
        revision: "first",
      })
      return r.fulfill({ status: 409, json: { detail: "The selection changed. Try again." } })
    }
    if (b.mode === "moment") expect(b.other).toBe(true)
    else expect(b.scope).toBe("shortlist")
    return r.fulfill({
      json: {
        ...b,
        revision: "first",
        total: 2,
        edited,
        compared: 2,
        matches: 2,
        items: [one, two].map((f, i) => ({
          id: f.id,
          edited: true,
          seconds: i,
          otherCamera: b.other,
          protected: i === 1,
        })),
      },
    })
  })
  for (const action of ["action", "adjust"])
    await page.route("**" + root + action, (r) => {
      actions.push(action)
      return r.abort()
    })
  await page.goto("/shoots/" + sid + "/edit/" + anchor.id)
  // Force the first message to arrive before its shoot context. A fast
  // response previously hid the race in most local runs.
  let release!: () => void
  const gate = new Promise<void>((resolve) => { release = resolve })
  await page.route("**" + root + "summary", async (route) => {
    await gate
    await route.continue()
  }, { times: 1 })
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const input = page.getByLabel("Message Studio")
  const ask = async (q: string) => {
    await input.fill(q)
    await input.press("Enter")
  }
  try {
    await ask("Find similar photos in my shortlist")
    await expect(page.getByText("Opening the shoot…", { exact: true })).toBeVisible()
    expect(actions).toEqual([])
  } finally {
    release()
  }
  const grid = page.getByTestId("studio-moments")
  const btn = (name: string) => grid.getByRole("button", { name, exact: true })
  const include = btn("Include " + one.filename)
  await expect(btn("Review choices")).toBeDisabled()
  await expect(btn("Include " + two.filename)).toHaveCount(0)
  await btn("Compare " + one.filename).click()
  const originals = btn("Originals")
  await expect(grid.locator('img[src*="which=after"]')).toHaveCount(2)
  await originals.click()
  await expect(grid.locator('img[src*="tier=original"]')).toHaveCount(2)
  await page.keyboard.press("ArrowRight")
  await expect(originals).toHaveAttribute("aria-pressed", "true")
  await expect(grid.getByText(two.filename, { exact: true })).toBeVisible()
  await btn("Grid").click()
  await btn("More like " + one.filename).click()
  await expect(btn("More like " + one.filename)).toHaveAttribute("aria-pressed", "true")
  await btn("Reset examples").click()
  await include.click()
  await btn("Other camera").click()
  await btn("Keep choices").click()
  await expect(include).toHaveAttribute("aria-pressed", "true")
  await btn("Review 1 photo").click()
  await expect(btn("Compare " + two.filename)).toHaveCount(0)
  await btn("Preview look").click()
  await expect(grid.getByRole("alert")).toContainText("selection changed")
  await btn("Check again").click()
  await btn("Clear choices").click()
  await expect(include).toHaveAttribute("aria-pressed", "false")
  await btn("Close").click()
  await expect(grid).toHaveCount(0)
  edited = false
  await ask("What did my second shooter get?")
  await btn("Compare " + one.filename).click()
  await include.click()
  await btn("Grid").click()
  await btn("Review 1 photo").click()
  await expect(btn("Match look")).toHaveCount(0)
  await expect(btn("Preview edit")).toBeDisabled()
  await grid.getByLabel("Edit chosen photos").fill("a little warmer")
  await expect(btn("Preview edit")).toBeEnabled()
  await btn("Keep choosing").click()
  await include.click()
  await btn("Compare " + one.filename).click()
  await btn("Use in chat").click()
  await expect(grid).toHaveCount(0)
  await expect(
    page.getByRole("dialog", { name: "Studio chat" }).getByText(one.filename, { exact: false }).first(),
  ).toBeVisible()
  expect(actions).toEqual(["search", "search", "search", "check", "search", "search"])
})

test("A real batch proof compares the exact frames, changes one, and restores it in one undo", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  test.setTimeout(60000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const candidates = frames.filter(
    (f: { pick: number; edited: number; misfire: boolean }) => f.pick !== -1 && f.edited && !f.misfire,
  )
  const one = candidates[0]
  const snapshots = () =>
    Promise.all(
      candidates.map(
        async (f: { id: string }) =>
          (await (await page.request.get("/engine/frames/" + f.id)).json()).prediction.sliders,
      ),
    )
  const initial = await snapshots()
  await page.goto("/shoots/" + sid + "/edit/" + one.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const ask = async (q: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(q)
    await input.press("Enter")
  }
  await expect(
    page.getByRole("region", { name: "Studio workspace" }).getByLabel("Brightness", { exact: true }),
  ).toBeVisible()
  await ask("Exposure +0.15 EV on the whole shoot")
  await expect(chat.getByRole("button", { name: /Review [0-9]+ previews/ })).toBeVisible({ timeout: 15000 })
  await ask("Which ones might lose detail?")
  const grid = page.getByTestId("studio-proofs")
  const btn = (name: string) => grid.getByRole("button", { name, exact: true })
  await expect(
    grid.getByText(new RegExp(candidates.length + " of " + candidates.length + " previews checked")),
  ).toBeVisible({ timeout: 20000 })
  await btn("Before").click()
  await expect(btn("Before")).toHaveAttribute("aria-pressed", "true")
  await btn("After").click()
  await expect(btn("Review selection")).toBeDisabled()
  await btn("Include " + one.filename).click()
  await btn("Compare " + one.filename).click()
  const input = grid.getByLabel("Adjust just this photo")
  await input.fill("warmer and export")
  await btn("Preview").click()
  await expect(grid.getByText(/Describe the change for just these/)).toBeVisible()
  await input.fill("Exposure -0.05 EV")
  await btn("Preview").click()
  await expect(grid.getByText(/Preview updated/)).toBeVisible({ timeout: 12000 })
  await expect(btn("Include " + one.filename)).toHaveAttribute("aria-pressed", "false")
  await btn("Include " + one.filename).click()
  await btn("Grid").click()
  await btn("Close").click()
  await btn("Keep reviewing").click()
  await btn("Review 1 photo").click()
  expect(await snapshots()).toEqual(initial)
  await btn("Apply to 1 photo").click()
  await expect(grid).toHaveCount(0)
  const after = await snapshots()
  const value = (recipe: { name: string; value: number }[]) =>
    recipe.find((f) => f.name === "Exposure2012")!.value
  expect(value(after[0]) - value(initial[0])).toBeCloseTo(0.1)
  expect(after.slice(1)).toEqual(initial.slice(1))
  await ask("Undo")
  await expect(chat.getByText("Restored the previous edits on 1 photo.")).toBeVisible()
  expect(await snapshots()).toEqual(initial)
})

test("Batch proof respects manual omissions, paused pages, missing previews and a fresh correction", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const root = "/engine/studio/" + sid + "/"
  const summary = await (await page.request.get(root + "summary")).json()
  const first = summary.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const frames = Array.from({ length: 13 }, (_, i) => ({
    ...first,
    id: i ? "review" + i : first.id,
    filename: "Photo " + i,
  }))
  const ids = frames.map((f) => f.id)
  await page.route("**" + root + "summary", (r) => r.fulfill({ json: { ...summary, frames } }))
  const calls: string[] = []
  const edges = { RGB: [0, 0], Red: [0, 0], Green: [0, 0], Blue: [0, 0] }
  let render = "",
    retry = false,
    release!: () => void
  const gate = new Promise<void>((ok) => {
    release = ok
  })
  await page.route("**" + root + "adjust", async (r) => {
    const b = r.request().postDataJSON()
    if (b.action === "preview") {
      const response = await r.fetch()
      const proof = await response.json()
      render = proof.proof
      return r.fulfill({ json: { ...proof, frames: ids, total: 13, count: 13, samples: ids.slice(0, 3) } })
    }
    if (b.action === "proofDetail") {
      expect(b.batch).toBe(false)
      expect(b.ticket).toBe("checked1")
      const overlay = await page.evaluate(async (photo) => {
        const image = new Image()
        image.src = "data:image/jpeg;base64," + photo
        await image.decode()
        const canvas = document.createElement("canvas")
        canvas.width = image.naturalWidth
        canvas.height = image.naturalHeight
        return canvas.toDataURL().split(",")[1]
      }, render)
      return r.fulfill({ json: { frame: b.frame, ticket: b.ticket, batch: false, left: render, right: render, overlay } })
    }
    expect(b.action).toBe("checkProof")
    calls.push(b.frame)
    if (b.frame === ids[6]) await gate
    if (b.frame === ids[8] && !retry) {
      retry = true
      return r.fulfill({ status: 409, json: { detail: "Reconnect the original." } })
    }
    if (b.gentler) expect(b.gentler).toBe("checked1")
    const clipped = b.frame === ids[0] && !b.instruction && !b.gentler
    return r.fulfill({
      json: {
        ticket: "checked" + calls.length,
        frame: b.frame,
        current: render,
        proposed: render,
        before: edges,
        after: clipped ? { ...edges, RGB: [0, 4] } : edges,
        reasons: clipped ? ["highlights"] : [],
        changes: { Exposure2012: b.instruction || b.gentler ? 0.1 : 0.2 },
        strength: b.gentler ? 0.5 : undefined,
      },
    })
  })
  await page.goto("/shoots/" + sid + "/edit/" + first.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const ask = async (q: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(q)
    await input.press("Enter")
  }
  await expect(
    page.getByRole("region", { name: "Studio workspace" }).getByLabel("Brightness", { exact: true }),
  ).toBeVisible()
  await ask("Exposure +0.2 EV on the whole shoot")
  await expect(chat.getByRole("button", { name: "Review 13 previews" })).toBeVisible({ timeout: 15000 })
  await ask("Check every photo")
  const grid = page.getByTestId("studio-proofs")
  const btn = (name: string) => grid.getByRole("button", { name, exact: true })
  await expect.poll(() => calls.length).toBe(7)
  await btn("Pause").click()
  release()
  await expect(grid.getByText("7 of 13 previews checked")).toBeVisible()
  await expect(btn("Include unflagged (6)")).toBeEnabled()
  await btn("Include unflagged (6)").click()
  await btn("Include Photo 1").click()
  await btn("Include Photo 0").click()
  await btn("Compare Photo 0").click()
  await btn("Show affected areas").click()
  await expect(grid.locator(".wb-edge-map")).toBeVisible()
  await btn("Zoom all previews · After Photo 0").press("Enter")
  const fit = btn("Fit all previews · After Photo 0")
  await fit.press("ArrowLeft")
  const transform = await fit.locator("img").evaluate((img) => (img as HTMLImageElement).style.transform)
  expect(transform).toContain("scale(3)")
  expect(await fit.locator(".wb-edge-map").evaluate((layer) => (layer as HTMLElement).style.transform)).toBe(transform)
  await fit.press("Enter")
  await btn("Try a gentler edit").click()
  await expect(grid.getByText(/Light check cleared/)).toBeVisible()
  await expect(grid.locator(".wb-edge-map")).toHaveCount(0)
  await expect(grid.getByText("50% slider strength")).toBeVisible()
  await expect(grid.getByText(/Compared with the batch edit · Bright areas · 4% → 0%/)).toBeVisible()
  await expect(btn("Include Photo 0")).toHaveAttribute("aria-pressed", "false")
  await btn("Grid").click()
  await btn("Next previews").click()
  await btn("Check this page").click()
  await expect(grid.getByText(/11 of 13 previews checked.*1 unavailable/)).toBeVisible()
  expect(calls).not.toContain(ids[12])
  await btn("Unavailable 1").click()
  await btn("Retry").click()
  await expect(grid.getByText("12 of 13 previews checked")).toBeVisible()
  await expect(btn("Include unflagged (5)")).toBeEnabled()
  await btn("Include unflagged (5)").click()
  await btn("Review 10 photos").click()
  await expect(grid.getByText(/3 left out/)).toBeVisible()
  await expect(btn("Compare Photo 0")).toHaveCount(0)
  await expect(btn("Compare Photo 1")).toHaveCount(0)
  await expect(btn("Compare Photo 2")).toBeVisible()
  await btn("Back").click()
  await btn("Close").click()
  await btn("Discard review").click()
  await expect(grid).toHaveCount(0)
  expect(calls).not.toContain(ids[12])
})

test("White balance opens on the visible catalog frame, measures an upright spot and cancels safely", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const one = frames.find((f: { pick: number; edited: number }) => f.pick !== -1 && f.edited)
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + one.id)).json()).prediction.sliders
  const initial = await recipe()
  const calls: { action: string; frame: string; points?: { x: number; y: number }[] }[] = []
  page.on("request", (r) => {
    if (r.url().endsWith("/balance")) calls.push(r.postDataJSON())
  })
  await page.goto("/shoots/" + sid + "/edit/" + one.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  await expect(
    page.getByRole("region", { name: "Studio workspace" }).getByLabel("Brightness", { exact: true }),
  ).toBeVisible()
  const input = chat.getByLabel("Message Studio")
  await input.fill("Why does this look so yellow?")
  await input.press("Enter")
  const dlg = page.getByTestId("studio-balance")
  const button = (name: string) => dlg.getByRole("button", { name, exact: true })
  const pic = button("Sample a neutral spot")
  await expect(pic).toBeEnabled({ timeout: 16000 })
  await expect(dlg.getByText(one.filename, { exact: true })).toBeVisible()
  const loupe = dlg.locator("canvas")
  await pic.hover({ position: { x: 35, y: 45 } })
  await expect(loupe).toBeVisible()
  await expect(loupe).toHaveAttribute("data-side", "right")
  await dlg.getByRole("heading", { name: "Find a neutral color" }).hover()
  await expect(loupe).toBeHidden()
  await pic.focus()
  await page.keyboard.press("ArrowRight")
  await page.keyboard.press("Shift+ArrowDown")
  await expect(loupe).toHaveAttribute("data-side", "left")
  expect(calls.filter((x) => x.action !== "open")).toEqual([])
  await page.keyboard.press("Enter")
  await expect.poll(() => calls.filter((x) => x.action === "compare").length).toBeGreaterThan(0)
  expect(calls.at(-1)?.points).toEqual([{ x: 0.51, y: 0.55 }])
  await expect(dlg.getByText("Checking the light…")).toHaveCount(0, { timeout: 20000 })
  await button("Keep current edit").click()
  await expect(dlg).toHaveCount(0)
  expect(calls.every((x) => x.frame === one.id && x.action !== "apply")).toBe(true)
  expect(await recipe()).toEqual(initial)
})

test("Mixed-light review withdraws the old option and sends only the chosen ticket", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const one = frames.find((f: { pick: number; edited: number }) => f.pick !== -1 && f.edited)
  let image = "",
    version = "",
    count = 0
  const applied: unknown[] = []
  await page.route("**/engine/studio/" + sid + "/balance", async (r) => {
    const data = r.request().postDataJSON()
    expect(data.frame).toBe(one.id)
    if (data.action === "open") {
      const response = await r.fetch()
      const obj = await response.json()
      image = obj.image
      version = obj.version
      return r.fulfill({ response })
    }
    if (data.action === "apply") {
      applied.push(data)
      return r.fulfill({ status: 409, json: { detail: "This photo changed." } })
    }
    expect(data.version).toBe(version)
    count++
    if (data.points.length === 2)
      return r.fulfill({
        json: {
          status: "mixed",
          samples: [
            [170, 150, 121],
            [123, 150, 174],
          ],
          options: [],
        },
      })
    return r.fulfill({
      json: {
        status: "preview",
        samples: [[170, 150, 121]],
        options: [
          {
            name: "balanced",
            ticket: "balanced" + count,
            changes: { Temperature: -400 },
            samples: [[150, 150, 150]],
            image,
          },
          {
            name: "subtle",
            ticket: "gentle" + count,
            changes: { Temperature: -200 },
            samples: [[161, 150, 134]],
            image,
          },
        ],
      },
    })
  })
  await page.goto("/shoots/" + sid + "/edit/" + one.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  await chat.getByRole("button", { name: "Check white balance" }).click()
  const dlg = page.getByTestId("studio-balance")
  const button = (name: string) => dlg.getByRole("button", { name, exact: true })
  const pic = button("Sample a neutral spot")
  await pic.click()
  await button("Before").click()
  await expect(button("Apply to 1 photo")).toHaveCount(0)
  await button("Gentle").click()
  await expect(dlg.getByText("Less warm")).toBeVisible()
  await button("Side by side").click()
  await expect(dlg.getByRole("figure")).toHaveCount(2)
  await expect(dlg.getByRole("img", { name: "Gentle" })).toBeVisible()
  await expect(pic).toBeHidden()
  expect(applied).toEqual([])
  await button("Back to samples").click()
  await expect(button("Gentle")).toHaveAttribute("aria-pressed", "true")
  await button("Check a second spot").click()
  await pic.click({ position: { x: 42, y: 56 } })
  await expect(dlg.getByText(/different light/)).toBeVisible()
  await expect(button("Apply to 1 photo")).toHaveCount(0)
  await button("Remove spot 2").click()
  await button("Gentle").click()
  await button("Apply to 1 photo").click()
  await expect(dlg.getByRole("alert")).toContainText("This photo changed")
  await expect(button("Apply to 1 photo")).toHaveCount(0)
  expect(applied).toEqual([{ frame: one.id, action: "apply", ticket: "gentle3", version, confirm: true }])
})

test("Critique reads the exact pending preview and closes without changing the catalog", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const api = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(api + "/summary")).json()
  const frame = frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + frame.id)).json()).prediction.sliders
  const before = await recipe()
  const actions: { action: string; frame: string; token: string }[] = []
  page.on("request", (r) => {
    if (r.url().endsWith(api + "/adjust")) actions.push(r.postDataJSON())
  })
  await page.goto("/shoots/" + sid + "/edit/" + frame.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const send = async (q: string) => {
    await input.fill(q)
    await input.press("Enter")
  }
  await send("Brighten this photo by 0.2 EV")
  const check = chat.getByRole("button", { name: "Check this edit", exact: true })
  await expect(check).toBeEnabled()
  const dlg = page.getByTestId("studio-critique")
  await send("Did I go too far?")
  await expect(dlg.getByRole("img", { name: "Current edit" })).toBeVisible()
  await expect(dlg.getByRole("img", { name: "Proposed edit" })).toBeVisible()
  await expect(dlg.getByText(frame.filename, { exact: true })).toBeVisible()
  await dlg.getByText("Measurements", { exact: true }).click()
  await expect(dlg.getByText(/Median brightness/)).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(dlg).toHaveCount(0)
  await check.click()
  await expect(dlg.getByRole("img", { name: "Proposed edit" })).toBeVisible()
  await dlg.getByRole("button", { name: "Back to preview" }).click()
  const reads = actions.filter((a) => a.action === "critique")
  expect(reads.length).toBeGreaterThanOrEqual(2)
  expect(reads.every((r) => r.frame === frame.id && r.token === reads[0].token && r.token)).toBe(true)
  expect(actions.some((a) => a.action === "apply" || a.action === "applyChecked")).toBe(false)
  expect(await recipe()).toEqual(before)
  await expect(chat.getByRole("button", { name: "Apply to 1 photo" })).toBeEnabled()
})

test("Critique keeps a gentle version separate and blocks a second save after a stale review", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const api = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(api + "/summary")).json()
  const frame = frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const writes: unknown[] = []
  let active = ""
  await page.route("**" + api + "/adjust", async (route) => {
    const b = route.request().postDataJSON()
    if (b.action === "applyChecked") {
      writes.push(b)
      return route.fulfill({ status: 409, json: { detail: "This preview expired." } })
    }
    if (b.action !== "critique") return route.continue()
    const response = await route.fetch()
    const report = await response.json()
    if (!response.ok()) return route.fulfill({ response })
    active = b.token
    const proposed = {
      before: 202,
      after: 235,
      colorShift: 1,
      edges: [],
      compressed: true,
      spreadBefore: 43,
      spreadAfter: 14,
    }
    const gentle = { ...proposed, compressed: false, after: 220, spreadAfter: 32 }
    const area = { top: 0.2, left: 0.2, bottom: 0.4, right: 0.4 }
    return route.fulfill({
      json: {
        ...report,
        areas: [
          { ...report.areas[0], gentle },
          { kind: "face", label: "Face", area, proposed, gentle },
        ],
        attention: 1,
        alternative: {
          strength: 0.5,
          image: report.proposed,
          ticket: "gentle-only",
          changes: { Exposure2012: 0.1 },
        },
      },
    })
  })
  await page.goto("/shoots/" + sid + "/edit/" + frame.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  await input.fill("Brighten this photo by 0.2 EV")
  await input.press("Enter")
  await chat.getByRole("button", { name: "Check this edit", exact: true }).click()
  const dlg = page.getByTestId("studio-critique")
  const btn = (name: string) => dlg.getByRole("button", { name, exact: true })
  await expect(btn("Face")).toHaveAttribute("aria-pressed", "true")
  await expect(dlg.getByRole("status")).toContainText("closer together")
  await btn("Zoom in").click()
  await expect(btn("Full photo")).toBeVisible()
  const apply = btn("Apply gentler edit to 1 photo")
  await expect(apply).toHaveCount(0)
  await btn("Gentler").click()
  await expect(dlg.getByRole("status")).toContainText("separates")
  await expect(btn("Point to an area")).toHaveCount(0)
  await btn("Proposed").click()
  await expect(apply).toHaveCount(0)
  await btn("Gentler").click()
  expect(writes).toHaveLength(0)
  await apply.click()
  await expect(dlg.getByRole("alert")).toContainText("expired")
  await expect(apply).toHaveCount(0)
  expect(writes).toEqual([
    {
      action: "applyChecked",
      token: active,
      confirm: true,
      selected: [{ frame: frame.id, ticket: "gentle-only" }],
    },
  ])
})

test("Critique asks which person, keeps the cheek with its face and never saves a choice", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library")
  await page.setViewportSize({ width: 1100, height: 720 })
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const api = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(api + "/summary")).json()
  const frame = frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const actions: string[] = []
  await page.route("**" + api + "/adjust", async (route) => {
    const { action } = route.request().postDataJSON()
    actions.push(action)
    if (action !== "critique") return route.continue()
    const response = await route.fetch()
    if (!response.ok()) return route.fulfill({ response })
    // Keep the real render and preview token. Simulate two detections, the first without a usable cheek.
    const report = await response.json()
    const proposed = report.areas[0].proposed
    return route.fulfill({
      json: {
        ...report,
        attention: 4,
        review: { people: [{ face: 1, cheek: null }, { face: 2, cheek: 3 }], detailRisks: [4] },
        areas: [
          report.areas[0],
          { kind: "face", label: "Face 1", area: { top: 0.2, left: 0.12, right: 0.32, bottom: 0.45 }, proposed },
          { kind: "face", label: "Face 2", area: { top: 0.2, left: 0.6, right: 0.8, bottom: 0.45 }, proposed },
          { kind: "cheek", label: "Cheek 2", area: { top: 0.32, left: 0.65, right: 0.68, bottom: 0.35 }, proposed },
          {
            kind: "light", label: "Light fabric",
            area: { top: 0.56, left: 0.6, right: 0.68, bottom: 0.64 },
            proposed: { ...proposed, compressed: true, edges: [] },
          },
        ],
      },
    })
  })
  await page.goto("/shoots/" + sid + "/edit/" + frame.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  await input.fill("Brighten this photo by 0.2 EV")
  await input.press("Enter")
  await expect(chat.getByRole("button", { name: "Check this edit", exact: true })).toBeEnabled()
  await input.fill("What did that do to her skin?")
  await input.press("Enter")
  const review = page.getByTestId("studio-critique")
  const button = (name: string) => review.getByRole("button", { name, exact: true })
  const people = review.getByRole("group", { name: "People from left to right" })
  await expect(review.getByText("Whose skin should I check?")).toBeVisible()
  await expect(people.locator("canvas")).toHaveCount(2)
  await expect(people.locator('[aria-pressed="true"]')).toHaveCount(0)
  await expect(review.getByText("Measurements")).toHaveCount(0)
  await expect(button("Gentler")).toHaveCount(0)
  await expect(button("Zoom in")).toHaveCount(0)
  await button("Face 1").click()
  await expect(review.getByText(/No clear cheek sample/)).toBeVisible()
  await expect(button("Full photo")).toBeVisible()
  await button("Face 1").press("ArrowRight")
  await expect(button("Face 2")).toBeFocused()
  await expect(button("Cheek")).toHaveAttribute("aria-pressed", "true")
  await expect(review.locator(".sc-pair svg rect")).toHaveCount(4)
  await button("Face").click()
  await expect(review.locator(".sc-pair svg rect")).toHaveCount(0)
  await button("Face 2").press("Home")
  await expect(button("Face 1")).toBeFocused()
  await page.keyboard.press("End")
  await expect(button("Face 2")).toHaveAttribute("aria-pressed", "true")
  await expect(button("Face")).toHaveAttribute("aria-pressed", "true")
  await button("Check light fabric").click()
  await expect(review.getByRole("heading", { name: "Light fabric" })).toBeFocused()
  await expect(review.getByText(/Confirm the outline/)).toBeVisible()
  await expect(button("Check light fabric")).toHaveCount(0)
  await expect(button("Zoom in")).toBeVisible()
  await button("Whole photo").click()
  await expect(button("Check light fabric")).toHaveCount(0)
  await expect(button("Full photo")).toHaveCount(0)
  expect(await review.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  await button("Back to preview").click()
  await expect(review).toHaveCount(0)
  await input.fill("How does her dress look after this edit?")
  await input.press("Enter")
  await expect(button("Light fabric")).toHaveAttribute("aria-pressed", "true")
  await button("Point to an area").click()
  const meter = page.getByTestId("studio-detail")
  await expect(review).toHaveCount(0)
  await expect(meter.getByRole("button", { name: "Highlights", exact: true })).toHaveAttribute("aria-pressed", "true")
  await meter.getByRole("button", { name: "Start in the center" }).click()
  await meter.getByRole("button", { name: "Save to chat" }).click()
  await expect(chat.getByText(/Proposed edit · In the marked area/)).toBeVisible()
  await input.fill("Did that clip the sky?")
  await input.press("Enter")
  await expect(review.getByText("I couldn’t isolate the sky reliably.")).toBeVisible()
  await expect(review.getByText("Measurements")).toHaveCount(0)
  await button("Whole photo").click()
  await expect(review.getByText("Measurements")).toBeVisible()
  await button("Back to preview").click()
  expect(actions.filter((a) => a === "critique")).toHaveLength(3)
  expect(actions.some((a) => a.startsWith("apply"))).toBe(false)
})

test("Gallery review keeps its selection through a chat follow-up and leaves catalog edits alone", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const root = "/engine/studio/" + sid
  const catalog = async () => (await page.request.get(root + "/summary")).json()
  const before = await catalog()
  const scans: string[] = []
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().endsWith(root + "/gallery")) scans.push(req.postDataJSON().scope)
  })
  await page.goto("/shoots/" + sid + "/cull")
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const review = page.getByTestId("studio-gallery")
  await input.fill("What needs attention in my edited photos?")
  await input.press("Enter")
  await expect(review.getByLabel("Review scope")).toHaveValue("edited")
  await review.getByRole("button", { name: "Send summary to chat" }).click()
  await expect(chat.getByText(/Lighting only. No edits applied/)).toBeVisible()
  await input.fill("Show me just the backlit ones")
  await input.press("Enter")
  await expect(review.getByText(/Snapshot ·/)).toBeVisible()
  await expect(review.getByLabel("Review scope")).toHaveValue("edited")
  await expect(review.getByLabel("Filter by lighting issue")).toHaveValue("backlight")
  expect(scans).toEqual(["edited"])
  await review.getByLabel("Review scope").selectOption("stars")
  await expect(review.getByRole("button", { name: "Send summary to chat" })).toBeVisible()
  await review.getByRole("button", { name: "Close", exact: true }).click()
  expect(scans).toEqual(["edited", "stars"])
  const after = await catalog()
  expect(after.frames).toEqual(before.frames)
  expect(after.undo).toEqual(before.undo)
})

test("A gallery finding shows a compact example, a readable count and only the requested photos", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const root = "**/engine/studio/" + sid + "/gallery"
  const checks = Array.from({ length: 41 }, (_, i) => ({
    id: "test" + i, reason: i < 40 ? "backlight" : "black", reading: { dark: 9 }, source: "edit",
  }))
  const result = {
    scope: "shoot", read: 41, total: 41, eligible: 41, unmatched: 41,
    versions: Object.fromEntries(checks.map(c => [c.id, "photo"])),
    rows: checks.map((c, face) => ({ id: c.id, face })),
    faces: { checks, measured: 41 }, nearby: { checks: [], compared: 0 },
    incomplete: [], unedited: [],
  }
  const pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
  await page.route(root, r => r.fulfill({ json: { job_id: "galleryDemo" } }))
  await page.route("**/engine/jobs/galleryDemo", r => r.fulfill({ json: { status: "done", result } }))
  await page.route(root + "/galleryDemo", r => r.fulfill({ json: result }))
  await page.route(root + "/galleryDemo/*", r => r.fulfill({ contentType: "image/png", body: Buffer.from(pixel, "base64") }))
  await page.goto("/shoots/" + sid + "/cull")
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  await chat.getByLabel("Message Studio").fill("Gallery review")
  await chat.getByLabel("Message Studio").press("Enter")
  const panel = page.getByTestId("studio-gallery")
  await panel.getByRole("button", { name: "Send summary to chat" }).click()
  const card = chat.getByRole("button", { name: /Backlit faces/ })
  await expect(card.locator("img")).toHaveCSS("width", "48px")
  await expect(card.locator("b")).toHaveCSS("white-space", "nowrap")
  await expect(card.locator("b")).toHaveText("40")
  await card.click()
  const list = panel.getByRole("group", { name: "Photos to inspect" })
  await expect(list.getByRole("button")).toHaveCount(40)
  await page.keyboard.press("ArrowDown")
  await expect(list.getByRole("button").nth(1)).toHaveAttribute("aria-pressed", "true")
  await panel.getByLabel("Filter by lighting issue").selectOption("black")
  await expect(list.getByRole("button")).toHaveCount(1)
  await expect(panel.getByText(/9% of this face area/)).toBeVisible()
})

test("Gallery follow-ups project a single issue, protect highlights and refuse a stale substitution", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const root = "**/engine/studio/" + sid + "/"
  const checks = ["backlight","white","backlight","backlight","backlight"].map((reason,index)=>({
    id:"photo"+index,reason,source:"edit",editable:index!==3,kept:index===4?"receipt":null,
    reading:{median:34},kind:reason==="white"?"bright":"shade",
  }))
  const result={scope:"shortlist",read:5,total:5,eligible:5,unmatched:5,
    versions:Object.fromEntries(checks.map(c=>[c.id,"v"])),rows:checks.map((c,face)=>({id:c.id,face})),
    faces:{checks,measured:5},nearby:{checks:[],compared:0},incomplete:[],unedited:[]}
  const previewed:string[]=[]
  const requests:string[]=[]
  const pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
  await page.route(root+"gallery",r=>r.fulfill({json:{job_id:"audit"}}))
  await page.route("**/engine/jobs/audit",r=>r.fulfill({json:{status:"done",result}}))
  await page.route(root+"gallery/audit",r=>r.fulfill({json:result}))
  await page.route(root+"gallery/audit/photo*",r=>r.fulfill({contentType:"image/png",body:Buffer.from(pixel,"base64")}))
  await page.route(root+"gallery/audit/fixes",r=>{
    const request=r.request().postDataJSON()
    expect(request.topic).toBe("backlight")
    requests.push(request.care)
    return r.fulfill({json:{job:"projection"}})
  })
  await page.route("**/engine/jobs/projection",r=>r.fulfill({json:{
    status:"done",kind:"studio-gallery-fixes",shoot_id:sid,
    result:{topic:"backlight",care:requests.at(-1),scope:"shortlist",protected:1,held:1,
      checks:requests.length<=2?[checks[0],checks[2]]:[checks[2],checks[0]]},
  }}))
  await page.route(root+"lighting",r=>{
    const b=r.request().postDataJSON()
    expect(b.action).toBe("lightOption")
    expect(b.job).toBe("projection")
    const c=checks[b.index*2]
    previewed.push(c.id)
    return r.fulfill({json:{...c,name:c.id,index:b.index,crop:pixel,current:pixel,ticket:b.index?undefined:"review",
      moreLight:requests.at(-1)==="face"&&!b.index?{ticket:"extra",trial:{
        control:"faceFill",mask:pixel,effective:.88,spill:0,image:pixel,crop:pixel,after:{median:50},
        preferred:true,remaining:"backlight"}}:undefined,
      trial:{...(requests.at(-1)==="face"?{control:"faceFill",mask:pixel,effective:0.5,spill:0}:{control:"Shadows2012",effective:10}),image:pixel,crop:pixel,after:{median:43},
        protection:{held:b.index===1,newWhite:0.1},preferred:!b.index,caution:b.index?"highlights":null}}})
  })
  await page.goto("/shoots/"+sid+"/cull")
  await page.getByRole("button",{name:"Ask Studio",exact:true}).click()
  const input=page.getByLabel("Message Studio")
  const ask=async(text:string)=>{ await input.fill(text);await input.press("Enter") }
  await ask("Review my shortlist before delivery")
  const gallery=page.getByTestId("studio-gallery")
  await gallery.getByRole("button",{name:"Send summary to chat"}).click()
  await ask("Fix those")
  await expect(page.getByText(/Choose one group of faces below/)).toBeVisible()
  await ask("Show me the backlit ones")
  await expect(gallery.getByRole("button",{name:"Preview fixes for 2 photos"})).toBeVisible()
  await gallery.getByRole("button",{name:"Close",exact:true}).click()
  await ask("Brighten those")
  const sheet=page.getByTestId("studio-light-set")
  await expect(sheet.getByText(/Protect highlights/)).toBeVisible()
  await expect(sheet.getByText("Highlights may lose detail")).toBeVisible()
  await expect(sheet.getByRole("button",{name:"Include photo2"})).toHaveCount(0)
  await expect(sheet.getByRole("button",{name:"Include photo0"})).toHaveAttribute("aria-pressed","false")
  await sheet.getByRole("button",{name:"Back to chat"}).click()
  await ask("Show me the backlit ones")
  await gallery.getByLabel("Where to adjust light").selectOption("face")
  await expect(gallery.getByLabel("Protect highlights")).toBeChecked()
  await expect(gallery.getByLabel("Protect highlights")).toBeDisabled()
  await gallery.getByRole("button",{name:"Close",exact:true}).click()
  await ask("Brighten those without touching the background")
  await expect(sheet.getByText("Face brush +0.5 EV")).toBeVisible()
  await expect(sheet.getByText("Highlights may lose detail")).toBeVisible()
  await sheet.getByRole("button",{name:"Compare photo0"}).click()
  await sheet.getByRole("button",{name:"Show brush"}).click()
  await expect(sheet.getByAltText("Face brush coverage")).toBeVisible()
  await sheet.getByRole("button",{name:"Hide brush"}).click()
  await expect(sheet.getByAltText("Face brush coverage")).toHaveCount(0)
  const include=sheet.getByRole("button",{name:"Include photo0"})
  await include.click()
  await expect(include).toHaveAttribute("aria-pressed","true")
  await sheet.getByRole("button",{name:"More light", exact:true}).click()
  await expect(include).toHaveAttribute("aria-pressed","false")
  await expect(sheet.getByText(/Preview · Face brush \+0.88 EV/)).toBeVisible()
  await sheet.getByRole("button",{name:"Grid",exact:true}).click()
  await expect(sheet.getByText(/^Face brush \+0\.88 EV\s*Backlit in preview$/)).toBeVisible()
  await expect(sheet.getByRole("button",{name:"Review selection"})).toBeDisabled()
  await sheet.getByRole("button",{name:"Back to chat"}).click()
  await ask("Fix just the backlit ones")
  await expect(page.getByText(/This group changed/)).toBeVisible()
  expect(requests).toEqual(["highlights","face","face"])
  expect(previewed).toEqual(["photo0","photo2","photo0","photo2"])
})

test("A singular face request keeps the attached frame and waits for a person in a group", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const frame = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const pixel="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
  const cue={id:frame.id,reason:"backlight",kind:"shade",source:"edit",editable:true,reading:{median:35},faces:2}
  const scans:unknown[]=[], applies:unknown[]=[], comparisons:unknown[]=[], matches:unknown[]=[]
  await page.route("**/engine/jobs/solo",r=>r.fulfill({json:{status:"done",result:{
    total:1,care:"face",measured:1,read:1,checks:[cue],scope:"photo",
  }}}))
  await page.route("**/engine/studio/"+sid+"/lighting",r=>{
    const b=r.request().postDataJSON()
    if (b.action==="scan"){
      scans.push(b)
      return r.fulfill({json:{job_id:"solo"}})
    }
    if (b.action==="applyLights"){
      applies.push(b)
      return r.fulfill({json:{count:1,frames:[frame.id],token:"one"}})
    }
    if (b.action==="cameraRaw") {
      if (b.match) {
        matches.push(b)
        if (matches.length===1) return r.fulfill({status:409,json:{detail:"The base rendering changed."}})
        if (matches.length===2) return r.fulfill({json:{ticket:b.ticket,baseline:"same",unavailable:"No closer setting."}})
        return r.fulfill({json:{ticket:b.ticket,baseline:"same",matchedTicket:"verified-xmp",xmpEV:0.39,
          current:pixel,preview:pixel,crop:pixel,afterCrop:pixel,before:60,after:77,studioGain:16,gain:17,
          newClips:0,otherShift:0,spill:0}})
      }
      comparisons.push(b)
      if (comparisons.length===1) return r.fulfill({status:409,json:{detail:"Open Photoshop with no documents."}})
      return r.fulfill({json:{ticket:b.ticket,baseline:comparisons.length===3?"changed":"same",current:b.ticket==="second"?pixel+" ":pixel,preview:pixel,crop:pixel,afterCrop:pixel,
        before:60,spill:0,otherShift:0,...(b.ticket==="second"
          ? {after:79,studioGain:8,gain:19,newClips:1.235}
          : {after:102,studioGain:16,gain:42,newClips:0,matchKey:"proof-key"})}})
    }
    expect(b.action).toBe("lightOption")
    return r.fulfill({json:{...cue,face:b.face??"a",current:pixel,name:frame.filename,index:0,crop:pixel,
      canProof:true,moreLight:{canProof:true,ticket:b.face==="b"?"strong-second":"strong-first",
        areas:["a","b"].map(key=>({key,crop:pixel,preview:pixel,before:35,after:key===(b.face??"a")?51:35})),
        trial:{control:"faceFill",mask:pixel,effective:1.12,spill:0,image:pixel,crop:pixel,
          after:{median:51},otherShift:0,preferred:true,remaining:null}},
      areas:["a","b"].map(key=>({key,crop:pixel,preview:pixel,before:35,after:43})),
      trial:{control:"faceFill",mask:pixel,effective:.5,spill:0,current:pixel,image:pixel,crop:pixel,
        after:{median:43},otherShift:0,preferred:true},ticket:b.face==="b"?"second":"first"}})
  })
  await page.goto("/shoots/"+sid+"/edit/"+frame.id)
  await page.getByRole("button",{name:"Ask Studio",exact:true}).click()
  const input=page.getByLabel("Message Studio")
  await input.fill("Brighten her face without touching the background")
  await input.press("Enter")
  const sheet=page.getByTestId("studio-light-set")
  const target=sheet.getByRole("button",{name:"Check face 2"})
  await expect(target).toBeVisible()
  expect(scans).toEqual([{scope:"photo",frame:frame.id,action:"scan",faces:"shade",care:"face"}])
  const apply=sheet.getByRole("button",{name:"Apply to this photo"})
  await expect(apply).toBeDisabled()
  const check=sheet.getByRole("button",{name:"Check in Camera Raw"})
  await expect(check).toBeHidden()
  const stronger=sheet.getByRole("button",{name:"More light",exact:true})
  await stronger.click()
  await expect(apply).toBeDisabled()
  await target.click()
  await expect(target).toHaveAttribute("aria-pressed","true")
  await expect(apply).toBeEnabled()
  await expect(stronger).toHaveAttribute("aria-pressed","false")
  await stronger.click()
  await expect(sheet.getByText("The shadow warning cleared in this preview.")).toBeVisible()
  await expect(sheet.getByText(/This face moves from 35 to 51/)).toBeHidden()
  await sheet.getByText("Measurements", { exact: true }).click()
  await expect(sheet.getByText(/This face moves from 35 to 51/)).toBeVisible()
  await expect(target).toHaveText(/\+16/)
  await sheet.getByRole("button",{name:"Gentle",exact:true}).click()
  await expect(target).toHaveText(/\+8/)
  await expect(sheet.getByText(/This face moves from 35 to 43/)).toBeVisible()
  await stronger.click()
  await check.click()
  const proof=page.getByTestId("studio-camera-raw")
  const back=proof.getByRole("button",{name:"Back to lighting"})
  await expect(proof.getByText("See how Adobe renders this brush.")).toBeVisible()
  await back.click()
  expect(comparisons).toEqual([])
  await check.click()
  await proof.getByRole("button",{name:"Compare in Photoshop"}).click()
  await expect(proof.getByRole("alert")).toContainText("Open Photoshop")
  await proof.getByRole("button",{name:"Try again"}).click()
  await expect(proof.getByText("Camera Raw lifts this face more.")).toBeVisible()
  await expect(proof.getByText(/Camera Raw starts 25 levels brighter than Studio and finishes 51 levels brighter/)).toBeVisible()
  await expect(proof.getByRole("img",{name:"Camera Raw with face light"})).toBeVisible()
  await proof.getByRole("button",{name:"Studio",exact:true}).click()
  await expect(proof.getByRole("img",{name:"Studio with face light"})).toBeVisible()
  await proof.getByRole("button",{name:"Camera Raw",exact:true}).click()
  await expect(proof.getByText("60 → 102")).toBeVisible()
  expect(comparisons).toEqual(Array(2).fill({action:"cameraRaw",job:"solo",index:0,face:"b",ticket:"strong-second",confirm:true}))
  await proof.getByRole("button",{name:"Check Gentle in Photoshop"}).click()
  await expect(proof.getByRole("alert")).toContainText("previews don’t match")
  await expect(proof.getByText("60 → 102")).toBeVisible()
  await proof.getByRole("button",{name:"Check Gentle in Photoshop"}).click()
  await expect(proof.getByText(/nears its limit in 1.2%/)).toBeVisible()
  await expect(proof.getByText("More light in Camera Raw reached 102.")).toBeVisible()
  await proof.getByRole("button",{name:"View More light"}).click()
  await expect(proof.getByText("Gentle in Camera Raw reached 79.")).toBeVisible()
  await proof.getByRole("button",{name:"View Gentle"}).click()
  expect(comparisons).toHaveLength(4)
  expect(comparisons[3]).toEqual({action:"cameraRaw",job:"solo",index:0,face:"b",ticket:"second",confirm:true})
  await proof.getByRole("button",{name:"Preview Gentle in Studio"}).click()
  await expect(sheet.getByText(/Camera Raw · Check bright colors/)).toBeVisible()
  await expect(stronger).toHaveAttribute("aria-pressed","false")
  await stronger.click()
  await expect(sheet.getByText("Camera Raw · Face brightness 60 → 102")).toBeVisible()
  await expect(sheet.getByText(/Camera Raw · Check bright colors/)).toBeHidden()
  expect(matches).toEqual([])
  const matchButton=proof.getByRole("button",{name:"Match Studio lift"})
  const matchedChoice=proof.getByRole("button",{name:"Choose matched brush"})
  await check.click()
  await proof.getByRole("button",{name:"Compare in Photoshop"}).click()
  await matchButton.click()
  await expect(proof.getByRole("alert")).toContainText("base rendering changed")
  await expect(matchedChoice).toBeHidden()
  await matchButton.click()
  await expect(proof.getByText("No closer match for More light.")).toBeVisible()
  await expect(matchButton).toHaveCount(0)
  await expect(matchedChoice).toHaveCount(0)
  await proof.getByRole("button",{name:"Check Gentle in Photoshop"}).click()
  await proof.getByRole("button",{name:"View More light"}).click()
  await expect(matchButton).toHaveCount(0)
  await back.click()
  await check.click()
  await proof.getByRole("button",{name:"Compare in Photoshop"}).click()
  await matchButton.click()
  await expect(proof.getByText("60 → 77")).toBeVisible()
  await expect(proof.getByText(/Only the XMP brush changes/)).toBeVisible()
  await proof.getByRole("button",{name:"Camera Raw",exact:true}).click()
  await expect(matchedChoice).toBeHidden()
  await proof.getByRole("button",{name:"Matched",exact:true}).click()
  await matchedChoice.click()
  const badge=sheet.getByText(/Matched XMP \+0.39 EV/)
  await expect(badge).toBeVisible()
  await sheet.getByRole("button",{name:"Reset XMP"}).click()
  await expect(badge).toBeHidden()
  for(const reset of [true,false]){
    await check.click()
    await proof.getByRole("button",{name:"Compare in Photoshop"}).click()
    await matchButton.click()
    await matchedChoice.click()
    await expect(badge).toBeVisible()
    if(reset){
      await sheet.getByRole("button",{name:"Gentle",exact:true}).click()
      await stronger.click()
      await expect(badge).toBeHidden()
    }
  }
  expect(matches).toEqual(Array(5).fill({action:"cameraRaw",job:"solo",index:0,face:"b",
    ticket:"strong-second",confirm:true,match:"proof-key"}))
  expect(applies).toEqual([])
  await apply.click()
  await expect(sheet).toHaveCount(0)
  expect(applies).toEqual([{job:"solo",action:"applyLights",confirm:true,selected:[{ticket:"verified-xmp",index:0,face:"b"}]}])
  await page.route("**/engine/studio/"+sid+"/inspect/"+frame.id,r=>r.fulfill({json:{
    faceBrush:{enabled:true,matched:true,studioEV:1.12,xmpEV:0.39,atApproval:{studioGain:17,firstGain:42,matchedGain:17}},
  }}))
  await input.fill("Will this look the same in Lightroom?")
  await input.press("Enter")
  await expect(page.getByText(/softer face brush, \+0.39 EV/)).toBeVisible()
  await expect(page.getByText(/lifted it by 42/)).toBeVisible()
  await expect(input).toHaveValue("")
  await page.route("**/engine/studio/"+sid+"/lightroom-readiness?scope=shoot&selection=true",r=>r.fulfill({json:{
    total:4, eligible:3, protected:1, colorReview:1, faceBrushes:{original:1,matched:2,invalid:0,disabled:0},checkFirst:[frame.id],
  }}))
  await input.fill("Which faces should I check in Lightroom?")
  await input.press("Enter")
  await expect(page.getByText(/3 of 4 photos ready for Lightroom/)).toBeVisible()
  await expect(page.getByText(/Check these faces first/)).toBeVisible()
  await expect(page.getByText(/2 use matched Camera Raw settings/)).toBeVisible()
  await expect(page.getByText(/1 photo may look warmer in Lightroom/)).toBeVisible()
  // Incomplete responses must never offer to open the entire shoot.
  await expect(page.getByRole("button",{name:"Review the files"})).toHaveCount(0)
  expect(matches).toHaveLength(5)
  expect(applies).toHaveLength(1)
})

test("Lightroom color needs a separate comparison and a fresh, visible As Shot option", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const one = frames.find((f: { pick: number; edited: number }) => f.pick !== -1 && f.edited)
  const calls: string[] = []
  let image = "", version = "", callsToRender = 0
  await page.route("**/engine/studio/" + sid + "/balance", async r => {
    const data = r.request().postDataJSON()
    calls.push(data.action)
    expect(data.frame).toBe(one.id)
    if (data.action === "open") {
      const obj = await (await r.fetch()).json()
      image = obj.image
      version = obj.version
      return r.fulfill({ json: { ...obj, lightroomColor: "available" } })
    }
    expect(data.version).toBe(version)
    expect(data.confirm).toBe(true)
    if (data.action === "compareColor") {
      if (++callsToRender === 1) return r.fulfill({ status: 409, json: { detail: "Open Photoshop with no documents." } })
      const common = { current: image, camera: image, currentGap: 24, cameraGap: 6.5, faces: 2, coverage: 72 }
      if (callsToRender === 2) return r.fulfill({ json: {
        ...common, reason: "clipping", clipping: true,
        risks: [{ channel:"RGB", end:"shadows", before:0.01, after:0.34 }],
      } })
      return r.fulfill({ json: { ...common, reason: "closer", ticket: "one-use", refineKey:"local",
        currentLight:{gap:8.6,shift:4,faces:[2,0]}, cameraLight:{gap:12.9,shift:-7,faces:[-7,0]} } })
    }
    if (data.action === "refineColor") {
      expect(data.key).toBe("local")
      return r.fulfill({json:{frame:one.id,camera:image,reason:"closer",ticket:"tuned",currentGap:24,cameraGap:3.4,tint:-4,temperature:4076,cameraLightKey:"local-light",cameraLight:{gap:21,shift:-20,faces:[2,-4]}}})
    }
    if (data.action === "matchLight") {
      expect(data).toEqual({action:"matchLight",key:"local-light",version,frame:one.id,confirm:true})
      return r.fulfill({json:{frame:one.id,camera:image,ticket:"curve",before:{gap:21,shift:-20,faces:[2,-4]},after:{gap:10,shift:-7,faces:[1,-4]},colorBefore:3.4,colorAfter:3.7,hueBefore:16,hueAfter:10,coverage:68,mix:["Blue",10,18],curve:[0,1,3,8,10,8,6,2,0]}})
    }
    if (data.action === "useBalancedLight") {
      expect(data.ticket).toBe("curve")
      return r.fulfill({json:{frames:[one.id],count:1,token:"history",lightroomColor:"balanced"}})
    }
    expect(data.action).toBe("useCameraColor")
    expect(data.ticket).toBe("one-use")
    return r.fulfill({ status: 409, json: { detail: "The photo changed. Compare again." } })
  })
  await page.goto("/shoots/" + sid + "/edit/" + one.id + "?studio=full")
  await expect(page.getByRole("region", { name: "Studio workspace" }).getByLabel("Brightness", { exact: true })).toBeVisible()
  const input = page.getByRole("dialog", { name: "Studio chat" }).getByLabel("Message Studio")
  const dlg = page.getByTestId("studio-color-proof")
  const button = (name: string) => dlg.getByRole("button", { name, exact: true })
  const ask = async (question: string) => {
    await input.fill(question)
    await input.press("Enter")
    await expect(button("Compare in Photoshop")).toBeVisible({ timeout: 14000 })
  }
  await ask("Why does this look orange in Lightroom?")
  expect(calls).toEqual(["open"])
  await button("Compare in Photoshop").click()
  await expect(dlg.getByRole("alert")).toContainText("Open Photoshop")
  await button("Try again").click()
  await button("As Shot").click()
  await expect(dlg.getByText(/shadows could lose/)).toBeVisible()
  await dlg.getByText("Color readings").click()
  await expect(dlg.getByText(/0.01% to 0.34%/)).toBeVisible()
  const save = button("Use As Shot for XMP")
  await expect(save).toHaveCount(0)
  await button("Keep current settings").click()
  await ask("Compare Lightroom color")
  await button("Compare in Photoshop").click()
  await expect(save).toBeEnabled()
  await expect(dlg.getByText(/a face differs more in brightness/)).toBeVisible()
  await expect(dlg.getByText("8.6 → 12.9")).toBeVisible()
  await button("Current XMP").click()
  await expect(dlg.getByText(/a face differs more in brightness/)).toHaveCount(0)
  await expect(save).toHaveCount(0)
  await button("As Shot").click()
  await save.click()
  await expect(dlg.getByRole("alert")).toContainText("changed")
  await expect(save).toHaveCount(0)
  expect(calls).toEqual(["open", "compareColor", "compareColor", "open", "compareColor", "useCameraColor"])
  await button("Keep current settings").click()
  await ask("Make this photo look the same in Lightroom")
  await button("Compare in Photoshop").click()
  await button("Refine in Photoshop").click()
  await expect(dlg.getByText("4076 K · Tint -4")).toBeVisible()
  await button("Current XMP").click()
  await expect(button("Use Refined for XMP")).toHaveCount(0)
  await button("Refined").click()
  await expect(button("Use Refined for XMP")).toBeVisible()
  await expect(dlg.getByText(/overall photo looks darker/)).toBeVisible()
  await button("Match light in Photoshop").click()
  await expect(dlg.getByText(/overall color gap increased/)).toBeVisible()
  await expect(dlg.getByText(/16 → 10/)).toBeVisible()
  await button("Current XMP").click()
  await expect(button("Use Balanced for XMP")).toHaveCount(0)
  await button("Balanced").click()
  await button("Use Balanced for XMP").click()
  await expect(dlg).toHaveCount(0)
  expect(calls.slice(-5)).toEqual(["open","compareColor","refineColor","matchLight","useBalancedLight"])
})

test("Lightroom sample pauses between photos, retries without replay and saves only the reviewed frame", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const [one, two] = frames.filter((f: { pick: number; edited: number }) => f.pick !== -1 && f.edited)
  const proof = await page.request.post("/engine/studio/" + sid + "/balance", { data: {action:"open",frame:one.id} })
  const { image } = await proof.json()
  expect(image).toBeTruthy()
  const calls: string[] = []
  let resume!: () => void
  const first = new Promise<void>(done => { resume = done })
  let interrupted = false
  await page.route("**/engine/studio/" + sid + "/color-check", async r => {
    const body = r.request().postDataJSON()
    calls.push(body.frame || body.action)
    if (body.action === "plan") {
      expect(body).toEqual({ action:"plan", size:6, scope:"shortlist" })
      return r.fulfill({json:{ key:"sample", total:12, ready:5, available:2, items:[one,two] }})
    }
    expect(body.key).toBe("sample")
    if (body.action === "close") return r.fulfill({json:{closed:true}})
    expect(body.confirm).toBe(true)
    if (body.action === "save") {
      expect(body.choices).toEqual({ [one.id]:"approved" })
      return r.fulfill({json:{count:1,frames:[one.id],token:"approved-one"}})
    }
    if (body.action==="matchLight") {
      expect(body).toEqual({action:"matchLight",key:"sample",frame:one.id,lightKey:"batch-light",confirm:true})
      return r.fulfill({json:{frame:one.id,unavailable:"Highlights at risk."}})
    }
    if (body.action==="refine") {
      expect(body).toEqual({action:"refine",key:"sample",frame:one.id,confirm:true})
      return r.fulfill({json:{frame:one.id,camera:image,reason:"closer",ticket:"different",cameraLightKey:"batch-light",temperature:3920,tint:4,currentGap:31,cameraGap:7}})
    }
    expect(body.action).toBe("compare")
    expect(body.review).toBeUndefined()
    if (body.frame === one.id) await first
    else if (!interrupted) {
      interrupted = true
      return r.fulfill({status:409,json:{detail:"Photoshop took too long."}})
    }
    return r.fulfill({json:{frame:body.frame,studio:image,current:image,camera:image, ...(
      body.frame === one.id ? { reason:"closer",ticket:"approved",canRefine:true,currentGap:31,cameraGap:21,cameraCast:"orange" } : { reason:"face" }
    )}})
  })
  await page.goto("/shoots/" + sid + "/edit/" + one.id + "?studio=full")
  const chat = page.getByRole("dialog", {name:"Studio chat"})
  await expect(page.getByRole("region",{name:"Studio workspace"}).getByLabel("Brightness",{exact:true})).toBeVisible()
  const field=chat.getByLabel("Message Studio")
  await field.fill("Check Lightroom color on my shortlist")
  await field.press("Enter")
  const dlg=page.getByTestId("studio-color-set")
  const button=(name:string)=>dlg.getByRole("button",{name,exact:true})
  await expect(button("Compare in Photoshop")).toBeEnabled()
  expect(calls).toEqual(["plan"])
  await button("Compare in Photoshop").click()
  await button("Pause").click()
  resume()
  await expect(button("Continue checking")).toBeVisible()
  expect(calls).toEqual(["plan",one.id])
  await button("Continue checking").click()
  await expect(dlg.getByRole("alert")).toContainText("too long")
  const ask = dlg.getByLabel("Ask about checked photos")
  await ask.fill("Which photos need my attention?")
  await ask.press("Enter")
  await expect(dlg.getByText(/Planned XMPs vs Studio · 1 of 2 checked/)).toBeVisible()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(1)
  await expect(button("Continue checking")).toHaveCount(0)
  await page.keyboard.press("Escape")
  await button("Continue checking").click()
  await dlg.getByText("Check faces",{exact:true}).click()
  await expect(dlg.getByText(/a face moved/)).toBeVisible()
  await button("As Shot").click()
  await expect(button("Include As Shot")).toHaveCount(0)
  await page.keyboard.press("ArrowLeft")
  await button("Current XMP").click()
  await expect(button("Include As Shot")).toHaveCount(0)
  await button("As Shot").click()
  await button("Include As Shot").click()
  await dlg.getByText("Included",{exact:true}).click()
  await expect(dlg.getByText(/looks more orange/)).toBeVisible()
  await button("Refine in Photoshop").click()
  await expect(dlg.getByText("3920 K · Tint +4")).toBeVisible()
  await button("Match light in Photoshop").click()
  await expect(dlg.getByText(/Highlights at risk/)).toBeVisible()
  await expect(button("Include Balanced")).toHaveCount(0)
  await button("Switch to Refined").click()
  await expect(button("Save XMP choices for 1 photo")).toBeVisible()
  await dlg.getByText("Refined",{exact:true}).click()
  await button("As Shot").click()
  await button("Switch to As Shot").click()
  await button("Use As Shot for 1 photo").click()
  await expect(chat.getByText(/As Shot is selected for 1 photo/)).toBeVisible()
  expect(calls.slice(0,7)).toEqual(["plan",one.id,two.id,two.id,one.id,one.id,"save"])
})

test("Review each face against its own edit and approve the exact Lightroom option", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sid=shoots.find((s:{name:string})=>s.name==="Sample gallery").id
  const {frames}=await (await page.request.get("/engine/studio/"+sid+"/summary")).json()
  const frame=frames.find((f:{edited:number;pick:number})=>f.edited&&f.pick!==-1).id
  let version="", image=""
  const calls:string[]=[]
  await page.route("**/engine/studio/"+sid+"/balance",async route=>{
    const data=route.request().postDataJSON()
    expect(data.frame).toBe(frame)
    calls.push(data.action)
    if(data.action==="open"){
      const snap=await (await route.fetch()).json()
      image=snap.image
      version=snap.version
      return route.fulfill({json:{...snap,lightroomColor:"available"}})
    }
    expect(data.version).toBe(version)
    expect(data.confirm).toBe(true)
    const before={gap:12,shift:-6,faces:[-16,10,1]}
    if(data.action==="compareColor")return route.fulfill({json:{
      frame,current:image,camera:image,reason:"similar",currentGap:4,cameraGap:5,faces:3,
      currentFaceKey:"individual",currentLight:before,coverage:68,
    }})
    if(data.action==="matchFaces"){
      if(data.key==="remove-second"){
        return route.fulfill({json:{frame,before,after:{...before,faces:[-1,10,1]},colorBefore:4,colorAfter:4,
          camera:image,crops:Array(3).fill([image,image,image]),faceKeys:[null,"restore",null],amounts:[29,0,0],spill:0,ticket:"updated-only"}})
      }
      expect(data).toEqual({action:"matchFaces",key:"individual",frame,confirm:true,version})
      return route.fulfill({json:{frame,before,after:{...before,faces:[-1,2,1]},colorBefore:4,colorAfter:4.1,
        camera:image,crops:Array(3).fill([image,image,image]),faceKeys:["remove-first","remove-second",null],amounts:[29,-14,0],spill:0.02,ticket:"faces-only"}})
    }
    expect(data).toEqual({action:"useMatchedFaces",frame,confirm:true,version,ticket:"updated-only"})
    return route.fulfill({json:{frames:[frame],count:1,token:"receipt",lightroomColor:"faces"}})
  })
  await page.goto("/shoots/"+sid+"/edit/"+frame+"?studio=full")
  const input=page.getByRole("dialog",{name:"Studio chat"}).getByLabel("Message Studio")
  const dlg=page.getByTestId("studio-color-proof")
  const button=(name:string)=>dlg.getByRole("button",{name,exact:true})
  await input.fill("Why are their faces so dark in LR?")
  await input.press("Enter")
  await button("Compare in Photoshop").click()
  await button("Match faces in Photoshop").click()
  await expect(dlg.getByText(/2 of 3 measured faces are closer/)).toBeVisible()
  await button("Inspect face 2").click()
  await expect(dlg.getByText("10 levels brighter")).toBeVisible()
  await expect(dlg.getByText("2 levels brighter")).toBeVisible()
  await button("Preview without this face").click()
  await expect(button("Preview with this face")).toBeVisible()
  await expect(dlg.getByText("10 levels brighter")).toHaveCount(2)
  await button("Inspect face 3, unchanged").click()
  await expect(dlg.getByText(/No brush added/)).toBeVisible()
  await button("Whole photo").click()
  await button("Current XMP").click()
  await expect(button("Save face adjustments")).toHaveCount(0)
  await button("Faces").click()
  await button("Save face adjustments").click()
  await expect(dlg).toHaveCount(0)
  expect(calls).toEqual(["open","compareColor","matchFaces","matchFaces","useMatchedFaces"])
})

test("A revised group in the Lightroom sample needs fresh inclusion", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sid=shoots.find((s:{name:string})=>s.name==="Sample gallery").id
  const root="/engine/studio/"+sid
  const {frames}=await (await page.request.get(root+"/summary")).json()
  const item=frames.find((f:{edited:number;pick:number})=>f.edited&&f.pick!==-1)
  const {image}=await (await page.request.post(root+"/balance",{data:{action:"open",frame:item.id}})).json()
  let saved=false
  await page.route("**"+root+"/color-check",async r=>{
    const b=r.request().postDataJSON()
    if(b.action==="plan")return r.fulfill({json:{key:"sample",total:2,ready:1,available:1,items:[item]}})
    if(b.action==="close")return r.fulfill({json:{closed:true}})
    expect(b.key).toBe("sample")
    expect(b.confirm).toBe(true)
    if(b.action==="save"){
      expect(b.choices).toEqual({[item.id]:"one-brush"})
      saved=true
      return r.fulfill({json:{count:1,matched:1,frames:[item.id],token:"one"}})
    }
    expect(b.frame).toBe(item.id)
    const before={gap:14,shift:-4,faces:[-14,-15]}
    if(b.action==="compare")return r.fulfill({json:{
      frame:item.id,studio:image,current:image,camera:image,currentLight:before,
      reason:"similar",currentGap:4,cameraGap:4,faces:2,currentFaceKey:"try",coverage:77,
    }})
    expect(b.action).toBe("matchFaces")
    const remove=b.faceKey==="take-one-out"
    expect(b.faceKey).toBe(remove?"take-one-out":"try")
    return r.fulfill({json:{
      frame:item.id,camera:image,before,after:{...before,faces:[remove?-14:-1,-2]},
      crops:Array(2).fill([image,image,image]),amounts:[remove?0:20,23],spill:0,
      faceKeys:remove?["restore",null]:["take-one-out","exclude-second"],
      ticket:remove?"one-brush":"two-brushes",colorBefore:4,colorAfter:4,
    }})
  })
  await page.goto("/shoots/"+sid+"/edit/"+item.id+"?studio=full")
  const field=page.getByRole("dialog",{name:"Studio chat"}).getByLabel("Message Studio")
  await field.fill("Check Lightroom color on my shortlist")
  await field.press("Enter")
  const dlg=page.getByTestId("studio-color-set")
  const button=(name:string)=>dlg.getByRole("button",{name,exact:true})
  const open=()=>dlg.getByText(item.filename,{exact:true}).click()
  await button("Compare in Photoshop").click()
  await expect(button("Continue checking")).toHaveCount(0)
  await open()
  await button("Match faces in Photoshop").click()
  await button("Include Faces").click()
  const save=button("Save XMP choices for 1 photo")
  await expect(save).toBeVisible()
  await open()
  await button("Inspect face 1").click()
  await button("Preview without this face").click()
  await expect(button("Preview with this face")).toBeVisible()
  await button("All examples").click()
  await expect(save).toHaveCount(0)
  await open()
  await button("Include Faces").click()
  await save.click()
  await expect(dlg).toHaveCount(0)
  expect(saved).toBe(true)
})

test("Lightroom readiness hands off only the exact reported photos", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s:{name:string})=>s.name==="Sample gallery").id
  const {items} = await (await page.request.post("/engine/shoots/"+sid+"/write-plan")).json()
  expect(items.length).toBeGreaterThan(1)
  await page.route("**/engine/studio/"+sid+"/lightroom-readiness?scope=shoot&selection=true",
    r=>r.fulfill({json:{total:items.length, eligible:1, selection:[items[1].id], colorReview:1, checkFirst:[]}}))
  await page.goto("/shoots/"+sid+"/edit/"+items[0].id+"?studio=full")
  const chat = page.getByRole("dialog",{name:"Studio chat"})
  await chat.getByLabel("Message Studio").fill("Which faces should I check in Lightroom?")
  await chat.getByLabel("Message Studio").press("Enter")
  await chat.getByRole("button",{name:"Review the files"}).click()
  await expect(page.getByTestId("write-xmp")).toHaveText("Write 1 XMP file")
  await expect(page.getByTestId("xmp-files").getByLabel(items[1].filename)).toBeChecked()
  await expect(page.getByTestId("xmp-files").getByLabel(items[0].filename)).not.toBeChecked()
})

test("A cold Lightroom request cannot substitute a different frame or outlive a closed chat", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: {name:string}) => s.name === "Sample gallery").id
  const base = "/engine/studio/" + sid
  const data = await (await page.request.get(base + "/summary")).json()
  const one = data.frames.find((f:{pick:number;edited:number;misfire?:boolean},i:number) =>
    i > 0 && f.edited && f.pick !== -1 && !f.misfire)
  const calls:string[] = []
  await page.route("**" + base + "/balance", async route => {
    calls.push(route.request().postDataJSON().frame)
    return route.abort()
  })
  const chat = page.getByRole("dialog", {name:"Studio chat"})
  const input = chat.getByLabel("Message Studio")
  for (const close of [false, true]) {
    let release!:()=>void
    const gate = new Promise<void>(resolve=>{release=resolve})
    await page.route("**" + base + "/summary", async route => {
      await gate
      return route.fulfill({json: close ? data : {...data,frames:data.frames.filter((f:{id:string})=>f.id!==one.id)}})
    }, {times:1})
    await page.goto("/shoots/" + sid + "/edit/" + one.id + "?studio=full")
    const loaded = page.waitForResponse(res => res.url().endsWith(base + "/summary"))
    try {
      await input.fill("Compare Lightroom color")
      await input.press("Enter")
      await expect(chat.getByText("Opening the shoot…", {exact:true})).toBeVisible()
      if (close) await chat.getByRole("button",{name:"Minimize chat"}).click()
      expect(calls).toEqual([])
    } finally {
      release()
    }
    await loaded
    if (close) {
      await page.getByRole("button", {name:"Ask Studio",exact:true}).click()
      await expect(page.getByRole("region",{name:"Studio workspace"}).getByText(one.filename,{exact:true})).toBeVisible()
      await expect(chat.getByText("Opening the shoot…",{exact:true})).toHaveCount(0)
    } else {
      await expect(chat.getByText("Attach the photo you want to check first.")).toBeVisible()
    }
    await expect(page.getByTestId("studio-color-proof")).toHaveCount(0)
    expect(calls).toEqual([])
  }
})

test("Joint Lightroom refinement discloses the curve and binds approval to that exact preview", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const one = frames.find((f: { pick: number; edited: number; misfire?:boolean }, i:number) => i > 0 && f.pick !== -1 && f.edited && !f.misfire)
  const saves: string[] = []
  let release!:()=>void
  const gate = new Promise<void>(resolve=>{release=resolve})
  await page.route("**/engine/studio/" + sid + "/summary", async route => {
    await gate
    return route.continue()
  }, {times:1})
  let version = "", image = "", trial = 0
  await page.route("**/engine/studio/" + sid + "/balance", async route => {
    const data = route.request().postDataJSON()
    if (data.action === "open") {
      expect(data.frame).toBe(one.id)
      const proof = await (await route.fetch()).json()
      image = proof.image
      version = proof.version
      return route.fulfill({ json: { ...proof, lightroomColor: "available" } })
    }
    const scope = { version, frame: one.id, confirm: true }
    if (data.action === "compareColor") {
      return route.fulfill({json: {current: image, camera: image, currentGap: 27, cameraGap: 28,
        reason:"similar", refineKey:"local", canRefineLight:true}})
    }
    if (data.action === "refineColor") {
      expect(data).toEqual({ ...scope, action:"refineColor", key:"local", allowCurve:true })
      return route.fulfill({ json: {
        frame: one.id, camera: image, reason: "closer", currentGap: 27, cameraGap: 7,
        temperature: 3100, tint: 2, ticket: "joint-" + (++trial), coverage: 73, faces: 0,
        curve: [0,0,1,2,4,3,2,0,0], currentLight:{gap:18,shift:-13,faces:[]},
        cameraLight:{gap:trial===1 ? 21 : 10,shift:-6,faces:[]},
      } })
    }
    expect(data).toEqual({ ...scope, action:"useBalancedLight", ticket:"joint-2" })
    saves.push(data.ticket)
    return route.fulfill({json:{frames:[one.id],count:1,token:"history",lightroomColor:"balanced"}})
  })
  await page.goto("/shoots/" + sid + "/edit/" + one.id + "?studio=full")
  const input = page.getByRole("dialog",{name:"Studio chat"}).getByLabel("Message Studio")
  const dialog = page.getByTestId("studio-color-proof")
  const button = (name:string) => dialog.getByRole("button",{name,exact:true})
  try {
    await input.fill("Compare Lightroom color")
    await input.press("Enter")
    await expect(page.getByText("Opening the shoot…", {exact:true})).toBeVisible()
    expect(image).toBe("")
  } finally {
    release()
  }
  await button("Compare in Photoshop").click()
  await expect(dialog.getByText(/Up to five comparisons/)).toBeVisible()
  await button("Refine in Photoshop").click()
  await expect(dialog.getByRole("alert")).toContainText("changed")
  await expect(button("Use Refined for XMP")).toHaveCount(0)
  await button("Keep current settings").click()
  await input.fill("Make this photo look the same in Lightroom")
  await input.press("Enter")
  await button("Compare in Photoshop").click()
  await button("Refine in Photoshop").click()
  await expect(dialog.getByText(/3100 K · Tint \+2 · Editable point curve/)).toBeVisible()
  await expect(dialog.getByText(/No faces verified/)).toBeVisible()
  const zoom = button("Zoom all previews · Studio edit")
  await zoom.press("Enter")
  await expect(dialog.locator(".wb-inspect[data-zoom]")).toHaveCount(2)
  await button("Fit all previews · Camera Raw · Refined").press("ArrowRight")
  // Switching to a shorter caption can increase the viewport height.
  // Assert the same normalized subject, independent of fitted size.
  const linked = () => dialog.locator(".wb-inspect img").evaluateAll(imgs => imgs.map(el => {
    const img = el as HTMLImageElement
    const matrix = new DOMMatrix(getComputedStyle(img).transform)
    const width = Math.min(img.clientWidth, img.clientHeight * img.naturalWidth / img.naturalHeight)
    return [matrix.a, Math.round(100 * (0.5 - matrix.e / (matrix.a * width)))]
  }))
  await expect.poll(linked).toEqual([[3, 55], [3, 55]])
  await button("Current XMP").click()
  await expect.poll(linked).toEqual([[3, 55], [3, 55]])
  await page.keyboard.press("Escape")
  await expect(zoom).toBeVisible()
  await expect.poll(linked).toEqual([[1, 50], [1, 50]])
  await expect(button("Use Refined for XMP")).toHaveCount(0)
  expect(saves).toEqual([])
  await button("Refined").click()
  await button("Use Refined for XMP").click()
  await expect(dialog).toHaveCount(0)
  expect(saves).toEqual(["joint-2"])
})

test("Lightroom light checks keep the exact starting previews, resume unfinished photos and leave approvals separate", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: {name:string}) => s.name === "Sample gallery").id
  const {frames} = await (await page.request.get("/engine/studio/"+sid+"/summary")).json()
  const first = frames.find((f:{edited:number;pick:number}) => f.edited && f.pick !== -1)
  const {image} = await (await page.request.post("/engine/studio/"+sid+"/balance", {data:{action:"open",frame:first.id}})).json()
  const other = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFgAI/ScL3TQAAAABJRU5ErkJggg=="
  const items = Array.from({length:6},(_,i) => ({id:"proof-"+i,filename:"View-"+i+".ARW"}))
  const calls:number[] = [], saves:unknown[] = []
  let resume!:()=>void
  const hold = new Promise<void>(resolve=>{resume=resolve})
  let interrupt=true
  await page.route("**/engine/studio/"+sid+"/color-check",async route=>{
    const body=route.request().postDataJSON()
    if(body.action==="plan"){
      expect(body).toEqual({action:"plan",size:6,scope:"shortlist"})
      return route.fulfill({json:{key:"sheet",items,available:6,total:12,ready:8}})
    }
    if(body.action==="close")return route.fulfill({json:{closed:true}})
    const i=items.findIndex((f:{id:string})=>f.id===body.frame)
    const currentLight={gap:10,shift:-8,faces:[-2]}
    const cameraLight={gap:14,shift:-14,faces:[i===2?-8:-3]}
    const start=i===1?"current":"camera"
    const lightCheck={start,gap:i===1?10:14,attention:i===1?"difference":i===2?"face":"brightness"}
    if(body.action==="compare")
      return route.fulfill({json:{
        frame:body.frame,studio:image,current:image,camera:other,currentLight,cameraLight,
        reason:i===1?"similar":"closer",ticket:i===1?undefined:"as-"+i,
        currentGap:10,cameraGap:i===1?11:4,canRefine:false,currentLightKey:"original-"+i,cameraLightKey:"camera-"+i,
        lightCheck:i===5?null:lightCheck,
      }})
    if(body.action==="save"){
      saves.push(body.choices)
      expect(body.choices).toEqual({[items[0].id]:"as-0",[items[2].id]:"balanced-2"})
      return route.fulfill({json:{count:2,matched:1,frames:[items[0].id,items[2].id],token:"saved"}})
    }
    expect(body).toEqual({action:"matchLight",frame:items[i].id,key:"sheet",confirm:true,recommended:true,
      lightKey:(i===1?"original-":"camera-")+i})
    calls.push(i)
    if(i===2)await hold
    if(i===3 && interrupt){
      interrupt=false
      return route.fulfill({status:409,json:{detail:"Photoshop was interrupted."}})
    }
    if(i===3)return route.fulfill({json:{frame:body.frame,unavailable:"Could lose shadow detail."}})
    return route.fulfill({json:{frame:body.frame,ticket:"balanced-"+i,camera:image,
      before:i===1?currentLight:cameraLight,after:{gap:5,shift:-4,faces:[-1]},
      colorBefore:i===1?10:4,colorAfter:4,coverage:77,curve:[0,1,2,3,4,3,2,1,0]}})
  })
  await page.goto("/shoots/"+sid+"/edit/"+first.id+"?studio=full")
  const input=page.getByRole("dialog",{name:"Studio chat"}).getByLabel("Message Studio")
  await input.fill("Which photos from my shortlist might look too bright in Lightroom?")
  await input.press("Enter")
  const dlg=page.getByTestId("studio-color-set")
  const button=(name:string)=>dlg.getByRole("button",{name,exact:true})
  const row=(i:number)=>dlg.locator(".cs-grid button").filter({hasText:"View-"+i+".ARW"})
  await button("Compare in Photoshop").click()
  const firstQuestion=dlg.getByLabel("Ask about checked photos")
  const desktop=page.viewportSize()!
  await page.setViewportSize({width:1024,height:768})
  await firstQuestion.fill("What should I review first?")
  await firstQuestion.press("Enter")
  await expect(dlg.getByText(/6 left to review/)).toBeVisible()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(3)
  await expect(row(0)).toBeFocused()
  await expect(dlg.locator(".cs-grid")).toHaveAttribute("data-strip","true")
  await expect(button("See all 6")).toBeInViewport({ratio:1})
  await expect(dlg.locator(".cs-info")).toBeInViewport({ratio:1})
  expect(await dlg.locator(".cs-panel").evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
  await page.keyboard.press("Enter")
  await expect(dlg.getByRole("group",{name:"Compare View-0.ARW"})).toBeFocused()
  await expect(button("Current XMP")).toHaveAttribute("aria-pressed","true")
  await button("As Shot").click()
  await expect(button("Mark reviewed")).toHaveCount(0)
  await button("Current XMP").click()
  await button("Mark reviewed").click()
  await expect(row(0)).toHaveCount(0)
  await expect(row(1)).toBeFocused()
  await page.setViewportSize(desktop)
  await expect(row(3)).toBeVisible()
  await button("See all 5").click()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(5)
  await button("Reviewed 1").click()
  await row(0).click()
  await button("Return to review").click()
  await button("Review first 3").click()
  await row(0).click()
  await button("Mark reviewed").click()
  await button("Reviewed 1").click()
  await row(0).click()
  await button("As Shot").click()
  await button("Include As Shot").click()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(0)
  await button("Review first 3").click()
  await expect(row(0)).toContainText("As Shot")
  await expect(button("Use As Shot for 1 photo")).toHaveCount(0)
  await button("Review all before saving").click()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(6)
  expect(saves).toEqual([])
  await row(0).click()
  await button("Remove from changes").click()
  await row(0).click()
  await button("Include As Shot").click()
  await button("Match light…").click()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(4)
  await expect(row(0)).toHaveCount(0)
  await expect(row(5)).toHaveCount(0)
  await expect(row(2)).toContainText("Face brightness")
  await expect(row(2).locator("img")).toHaveAttribute("src","data:image/jpeg;base64,"+other)
  await expect(row(1)).toContainText("Current XMP")
  await row(4).click()
  expect(calls).toEqual([])
  await button("Match light for 3 photos in Photoshop").click()
  await expect.poll(()=>calls).toEqual([2])
  await button("Pause").click()
  resume()
  await button("Resume 2 photos in Photoshop").click()
  await expect(dlg.getByRole("alert")).toContainText("interrupted")
  await expect(row(2)).toHaveCount(0)
  await expect(row(4)).toHaveAttribute("aria-pressed","false")
  await button("Resume 2 photos in Photoshop").click()
  await expect(row(3)).toContainText("Light held")
  expect(calls).toEqual([2,3,3,1])
  expect(saves).toEqual([])
  await row(3).click()
  await expect(dlg.getByText(/Could lose shadow detail/)).toBeVisible()
  await button("All examples").click()
  await row(2).click()
  await expect(dlg.locator(".wb-pair figure:visible")).toHaveCount(3)
  await expect(dlg.getByAltText("Camera Raw · As Shot")).toHaveAttribute("src","data:image/jpeg;base64,"+other)
  await expect(dlg.getByText("As Shot → Balanced")).toBeVisible()
  await button("Include Balanced").click()
  expect(saves).toEqual([])
  const question=dlg.getByLabel("Ask about checked photos")
  const ask=async(text:string)=>{await question.fill(text);await question.press("Enter")}
  await ask("Which faces still look darker?")
  // The darker camera preview for #2 was superseded by a verified curve.
  await expect(dlg.getByText("No matches in these comparisons")).toBeVisible()
  await expect(button("Save XMP choices for 2 photos")).toHaveCount(0)
  await expect(button("Match light…")).toHaveCount(0)
  await ask("What was held back?")
  await expect(row(3)).toContainText("Light trial held")
  await expect(row(3).locator("img")).toHaveAttribute("src","data:image/jpeg;base64,"+image)
  await row(3).click()
  await expect(button("Current XMP")).toHaveAttribute("aria-pressed","true")
  await expect(button("Next photo")).toHaveCount(0)
  await page.keyboard.press("ArrowRight")
  await button("Back to results").click()
  await expect(row(3)).toBeFocused()
  await ask("Save these changes")
  await expect(dlg.getByText(/This only searches/)).toBeVisible()
  await ask("include the darker photos")
  await expect(dlg.getByText(/No choices changed/)).toBeVisible()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(1)
  await button("My choices 2").click()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(2)
  await expect(row(0)).toContainText("As Shot")
  await row(0).click()
  await page.keyboard.press("ArrowRight")
  await expect(button("Balanced")).toHaveAttribute("aria-pressed","true")
  await page.keyboard.press("ArrowRight")
  await expect(button("As Shot")).toHaveAttribute("aria-pressed","true")
  await button("Back to results").click()
  await button("Review all before saving").click()
  expect(calls).toEqual([2,3,3,1])
  expect(saves).toEqual([])
  await button("Save XMP choices for 2 photos").click()
  await expect(dlg).toHaveCount(0)
  expect(saves).toHaveLength(1)
})

test("Lightroom can keep the curve while matching faces, and saves only the exact version included", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const root = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(root + "/summary")).json()
  const item = frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const { image } = await (await page.request.post(root + "/balance", { data: { action: "open", frame: item.id } })).json()
  const balanced = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFgAI/ScL3TQAAAABJRU5ErkJggg=="
  const shots: string[] = []
  let written = 0
  await page.route("**" + root + "/color-check", async route => {
    const data = route.request().postDataJSON()
    if (data.action === "plan") return route.fulfill({ json: { key: "sample", total: 3, ready: 1, available: 1, items: [item] } })
    if (data.action === "close") return route.fulfill({ json: { closed: true } })
    expect(data.key).toBe("sample")
    expect(data.confirm).toBe(true)
    if (data.action === "save") {
      expect(data.choices).toEqual({ [item.id]: "paired" })
      written++
      return route.fulfill({ json: { count: 1, matched: 1, frames: [item.id], token: "receipt" } })
    }
    const frame = item.id
    const start = { gap: 18, shift: -14, faces: [-20, -18] }
    const before = { gap: 8, shift: -4, faces: [-12, -9] }
    if (data.action === "compare") return route.fulfill({ json: {
      frame, studio: image, current: image, camera: image, currentLight: start,
      currentFaceKey: "wrong-start", cameraFaceKey: "also-wrong", currentLightKey: "curve",
      faceTargets: [{id:"a",image},{id:"b",image}],
      reason: "similar", currentGap: 4, cameraGap: 4, faces: 2, coverage: 77,
    } })
    if (data.action === "matchLight") {
      expect(data.lightKey).toBe("curve")
      return route.fulfill({ json: {
        frame, ticket: "light-only", camera: balanced, cameraFaceKey: "exact-curve",
        before: start, after: before, colorBefore: 4, colorAfter: 4, coverage: 77,
        curve: [0,1,2,3,4,3,2,1,0],
      } })
    }
    expect(data).toEqual({ action: "matchFaces", frame, key: "sample", faceKey: "exact-curve", confirm: true, targets:["a"] })
    shots.push(data.faceKey)
    return route.fulfill({ json: {
      frame, ticket: "paired", curveSource: "balanced", camera: image,
      before, after: { ...before, faces: [-1, -9] }, colorBefore: 4, colorAfter: 4, spill: 0,
      crops: Array(2).fill([image, balanced, image]), amounts: [18,0], faceKeys: [null, null],
    } })
  })
  await page.goto("/shoots/" + sid + "/edit/" + item.id + "?studio=full")
  const field = page.getByRole("dialog", {name: "Studio chat"}).getByLabel("Message Studio")
  await field.fill("Which photos might look darker in Lightroom?")
  await field.press("Enter")
  const dlg = page.getByTestId("studio-color-set")
  const button = (name: string) => dlg.getByRole("button", {name, exact: true})
  const open = () => dlg.getByText(item.filename, {exact: true}).click()
  await button("Compare in Photoshop").click()
  await open()
  await button("Match light in Photoshop").click()
  await button("Include Balanced").click()
  await open()
  expect(shots).toEqual([])
  await expect(button("Match faces in Photoshop")).toBeDisabled()
  await dlg.getByRole("group", {name:"Choose faces to adjust"}).getByRole("button",{name:"Select all"}).click()
  await expect(button("Match 2 faces in Photoshop")).toBeEnabled()
  const wide=page.viewportSize()!
  await page.setViewportSize({width:1024,height:768})
  await dlg.getByText("Check detected faces").click()
  await expect(button("Ignore detection 2")).toBeInViewport({ratio:1})
  await expect(button("Ignore detection 2")).toHaveAccessibleDescription("9 levels darker")
  await expect(button("Current XMP")).toBeInViewport({ratio:1})
  expect(await dlg.locator(".cs-detail").evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true)
  await page.setViewportSize(wide)
  await button("Ignore detection 2").click()
  await expect(button("Face 2, 9 levels darker")).toHaveCount(0)
  await expect(button("Match faces in Photoshop")).toBeDisabled()
  await button("Ignore detection 1").click()
  await expect(dlg.getByText(/Restore an ignored face/)).toBeVisible()
  await expect(dlg.getByText(/Choose who to adjust|Select a face to preview/)).toHaveCount(0)
  await button("Restore detection 1").click()
  await button("Face 1, 12 levels darker").click()
  await button("Match 1 face in Photoshop").click()
  await expect(button("Switch to Light + faces")).toBeVisible()
  await expect(button("Protected detection 1")).toBeDisabled()
  await button("Restore detection 2").click()
  await expect(dlg.getByAltText("Balanced · Whole photo")).toHaveAttribute("src", "data:image/jpeg;base64," + balanced)
  await button("Inspect face 1").click()
  await expect(dlg.getByText("12 levels darker")).toBeVisible()
  await expect(dlg.getByText("1 level darker")).toBeVisible()
  await button("Inspect face 2, unchanged").click()
  await expect(button("Preview with this face")).toHaveCount(0)
  await button("All examples").click()
  await open()
  await expect(button("Balanced")).toHaveAttribute("aria-pressed", "true")
  await button("Light + faces").click()
  await button("Switch to Light + faces").click()
  expect(written).toBe(0)
  const ask = dlg.getByLabel("Ask about checked photos")
  await ask.fill("Show me faces that are still too dark")
  await ask.press("Enter")
  await expect(dlg.locator(".cs-grid button")).toContainText("Face 2 · 9 levels darker")
  await expect(dlg.getByAltText("Studio face 2 · 9 levels darker in Adobe")).toBeVisible()
  await expect(dlg.getByAltText(/Studio face 1/)).toHaveCount(0)
  await expect(dlg.locator(".cs-grid button")).toContainText("Light + faces")
  await open()
  await expect(button("Light + faces")).toHaveAttribute("aria-pressed","true")
  await button("Remove from changes").click()
  await expect(dlg.locator(".cs-grid button")).toContainText("2 darker faces")
  await expect(dlg.locator(".cs-grid button")).toContainText("Current XMP")
  await open()
  await button("Light + faces").click()
  await button("Include Light + faces").click()
  await button("Review all before saving").click()
  await button("Save XMP choices for 1 photo").click()
  await expect(dlg).toHaveCount(0)
  expect(shots).toEqual(["exact-curve"])
  expect(written).toBe(1)
})

test("Preview versions keep the same frame, compare, blend, apply exactly once and undo", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs an isolated edited gallery")
  test.setTimeout(90000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const api = "/engine/studio/" + sid
  const data = await (await page.request.get(api + "/summary")).json()
  const fid = data.frames.find(
    (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  ).id
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + fid)).json()).prediction.sliders
  const before = await recipe()
  await page.goto("/shoots/" + sid + "/edit/" + fid + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const ask = async (text: string) => {
    await input.fill(text)
    await input.press("Enter")
  }
  const stage = page.getByRole("region", { name: "Studio workspace" })
  const capture = async (run: () => Promise<void>) => {
    const response = page.waitForResponse(
      (r) =>
        r.url().endsWith(api + "/adjust") &&
        r.request().method() === "POST" &&
        ["preview", "revise"].includes(r.request().postDataJSON()?.action),
      { timeout: 17000 },
    )
    await run()
    const result = await response
    expect(result.ok(), await result.text().then((t) => t.slice(0, 95))).toBeTruthy()
    const proof = await result.json()
    await expect(btn("Apply to 1 photo")).toBeEnabled({ timeout: 12000 })
    await expect(stage.getByRole("img", { name: /Current preview of/ })).toHaveAttribute(
      "src",
      "data:image/jpeg;base64," + proof.proof,
    )
    return proof
  }
  const one = await capture(() => ask("Make it brighter and warmer"))
  await expect(stage.getByText("Unsaved preview", { exact: true })).toBeVisible()
  expect(one.takes[0].Temperature).toBeGreaterThan(0)
  const two = await capture(() => ask("Keep the brightness, halve the warmth"))
  expect(two.proposed.Exposure2012).toBe(one.proposed.Exposure2012)
  expect(two.takes[1].Temperature).toBe(Math.round(one.takes[0].Temperature / 2))
  await expect(btn("Show version 2")).toHaveAttribute("aria-pressed", "true")
  await ask("Compare with version 1")
  await expect(stage.getByLabel("Move comparison")).toBeVisible()
  await expect(stage.getByRole("img", { name: "Version 1", exact: true })).toHaveAttribute(
    "src",
    "data:image/jpeg;base64," + one.proof,
  )
  await ask("Show version 9")
  await expect(chat.getByText(/Choose a preview from 1 to 2/)).toBeVisible()
  const three = await capture(() => ask("Split the difference"))
  expect(three.takes[2].Temperature).toBeGreaterThan(two.takes[1].Temperature)
  expect(three.takes[2].Temperature).toBeLessThan(one.takes[0].Temperature)
  expect((await capture(() => ask("undo the last tweak"))).take).toBe(2)
  expect((await capture(() => btn("Show version 1").click())).proof).toEqual(one.proof)
  await expect(chat.getByRole("group", { name: "Preview versions" }).getByRole("button")).toHaveCount(3)
  await chat.getByText("Fine-tune", { exact: true }).click()
  const four = await capture(() => btn("Reset warmth adjustment").click())
  expect(four.takes[four.take - 1]).toEqual({ Exposure2012: one.takes[0].Exposure2012 })
  const eased = await capture(() => ask("Less than that"))
  expect(eased.proposed.Exposure2012).toBe(four.proposed.Exposure2012)
  expect(eased.proposed.Temperature).toBe(two.proposed.Temperature)
  expect((await capture(() => ask("Undo the last tweak"))).proof).toEqual(four.proof)
  await ask("Show me the histogram")
  await expect(chat.getByRole("region", { name: "Proposed histogram" })).toBeVisible()
  await btn("Hide histogram").click()
  await ask("Use version 1 and export them")
  await expect(chat.getByText(/finish the preview first/)).toBeVisible()
  expect(await recipe()).toEqual(before)
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeVisible()
  await expect(stage.getByText("Unsaved preview", { exact: true })).toHaveCount(0)
  const after = await recipe()
  expect(after.find((r: { name: string }) => r.name === "Exposure2012").value).toBe(
    four.proposed.Exposure2012,
  )
  expect(after.find((r: { name: string }) => r.name === "Temperature")).toEqual(
    before.find((r: { name: string }) => r.name === "Temperature"),
  )
  await btn("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await recipe()).toEqual(before)
})

test("Conversations remember projects, local assistants and photos without restoring approvals", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Uses the isolated sample catalog")
  test.setTimeout(90000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/conversations"
  const list = async () =>
    (await (await page.request.post(route, { data: { action: "list", shoot: sid } })).json()).items
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const frames = data.frames.filter(
    (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const fid = frames[0].id
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + fid)).json()).prediction.sliders
  const before = await recipe()
  await page.goto("/shoots/" + sid + "/edit/" + fid + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const shelf = page.getByTestId("studio-conversations")
  const action = (name: string) => shelf.getByRole("button", { name, exact: true })
  const input = chat.getByLabel("Message Studio")
  const ask = async (text: string) => {
    await input.fill(text)
    await input.press("Enter")
  }
  const open = async () => {
    await btn("Conversation history").click()
    await expect(action("Chats")).toBeVisible()
  }
  const suffix = Date.now().toString().slice(-7)
  const a = "Portraits " + suffix,
    p = "After sunset " + suffix,
    title = "Warm portraits " + suffix
  await open()
  await action("Assistants").click()
  await action("New assistant").click()
  await shelf.getByLabel("Name", { exact: true }).fill(a)
  await shelf.getByLabel("Instructions").fill("Warm and bright. Protect highlights. Show histogram.")
  await shelf.getByLabel("Editing help").selectOption("quiet")
  await action("Create & start chat").click()
  await expect(btn("Preview look")).toBeEnabled()
  await open()
  await action("Projects").click()
  await action("New project").click()
  await shelf.getByLabel("Name", { exact: true }).fill(p)
  await shelf.getByLabel("Assistant", { exact: true }).selectOption({ label: a })
  await shelf.getByLabel("Instructions").fill("Lift shadows. Soft skin.")
  await action("Choose " + frames[1].filename).click()
  await action("Create & start chat").click()
  await expect(btn("Match example 1")).toBeEnabled()
  await btn("Chat settings").click()
  await shelf.getByLabel("Name", { exact: true }).fill(title)
  await action("Save changes").click()
  await expect(btn("Preview look")).toBeEnabled()
  await ask("Preview my look")
  await expect(input).toHaveValue("")
  await expect(chat.getByRole("region", { name: "Proposed histogram" })).toBeVisible({ timeout: 15000 })
  await expect(btn("Apply to 1 photo")).toBeEnabled({ timeout: 20000 })
  await btn("New conversation").click()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  const item = (await list()).find((e: { title: string }) => e.title === title)
  expect(item.count).toBeGreaterThanOrEqual(2)
  const saved = await (
    await page.request.post(route, { data: { action: "open", shoot: sid, id: item.id } })
  ).json()
  expect(saved.events.at(-1).changes).toMatchObject({
    Highlights2012: -15,
    Shadows2012: 16,
    Temperature: 180,
  })
  expect(JSON.stringify(saved.events)).not.toContain("token")
  await page.reload()
  await open()
  await shelf.getByLabel("Search history").fill("Preview my look")
  await shelf
    .getByRole("button", { name: new RegExp("^" + title) })
    .first()
    .click()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await expect(btn("Match example 1")).toBeEnabled()
  await ask("Half the warmth")
  await expect(btn("Apply to 1 photo")).toBeEnabled({ timeout: 20000 })
  await expect(input).toHaveValue("")
  expect(await recipe()).toEqual(before)
  await open()
  const revised = await (
    await page.request.post(route, { data: { action: "open", shoot: sid, id: item.id } })
  ).json()
  expect(revised.events.at(-1).changes).toMatchObject({
    Highlights2012: -15,
    Shadows2012: 16,
    Temperature: 90,
  })
  await action("Pin " + title).click()
  await expect(action("Unpin " + title)).toBeEnabled()
  await action("Archive " + title).click()
  await expect(shelf).toHaveCount(0)
  await open()
  await action("Archived").click()
  await action("Restore " + title).click()
  await expect(action("Restore " + title)).toHaveCount(0)
  const count = (await list()).length
  await action("Temporary chat").click()
  await expect(btn("Chat settings")).toBeDisabled()
  await expect(shelf).toHaveCount(0)
  await ask("Lift the shadows but protect highlights")
  await expect(btn("Apply to 1 photo")).toBeEnabled({ timeout: 20000 })
  await btn("New conversation").click()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  expect((await list()).length).toBe(count)
  expect(await recipe()).toEqual(before)
})

test("A long conversation branches at the chosen reply and preserves both versions after a conflict", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Uses disposable history")
  test.setTimeout(60000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const path = "/engine/studio/conversations"
  const request = async (action: string, data: object = {}) => {
    const r = await page.request.post(path, { data: { action, shoot: sid, ...data } })
    expect(r.ok()).toBeTruthy()
    return r.json()
  }
  const id = crypto.randomUUID().replaceAll("-", "")
  const title = "Long test " + id.slice(0, 6)
  const setup = { agent: "", profile: "", project: "", level: "", instructions: "", examples: [] }
  const events = Array.from({ length: 30 }, (_, i) => [
    { role: "user", text: "Remember scene " + i },
    { role: "studio", text: "Scene response " + i },
  ]).flat()
  await request("save", { id, version: 0, title, kind: "chat", setup, events })
  const fid = (await (await page.request.get("/engine/studio/" + sid + "/summary")).json()).frames[0].id
  await page.goto("/shoots/" + sid + "/edit/" + fid + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const input = chat.getByLabel("Message Studio")
  const ask = async (text: string) => {
    await input.fill(text)
    await input.press("Enter")
  }
  await btn("Conversation history").click()
  const shelf = page.getByTestId("studio-conversations")
  await shelf.getByRole("button", { name: new RegExp("^" + title) }).click()
  await btn("Show earlier messages").click()
  await expect(chat.getByText("Remember scene 0", { exact: true })).toBeVisible()
  await btn("Start a new chat from here").nth(2).click()
  await expect(btn("Chat settings")).toContainText("Branch · " + title)
  await expect(chat.getByText("Scene response 2", { exact: true })).toBeVisible()
  await expect(chat.getByText("Remember scene 3", { exact: true })).toHaveCount(0)
  const branch = (await request("list")).items.find((r: { title: string }) => r.title === "Branch · " + title)
  expect(branch.count).toEqual(6)
  await request("pin", { id: branch.id, version: 1, value: true })
  await ask("Where were we?")
  await expect(chat.getByRole("alert")).toContainText("Chat not saved")
  await btn("Save a copy").click()
  await expect(btn("Chat settings")).toContainText("(copy)")
  await expect
    .poll(
      async () =>
        (await request("list")).items.find((r: { title: string }) => r.title === branch.title + " (copy)")
          ?.count,
    )
    .toBe(8)
  expect((await request("open", { id: branch.id })).events).toEqual(events.slice(0, 6))
  expect((await request("open", { id })).events).toEqual(events)
})

test("Selective looks keep the brief through light, color and a reviewed subset", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  test.setTimeout(90000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(route + "/summary")).json()
  const candidates = frames.filter(
    (f: { edited: boolean; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const [first, reference] = candidates
  const title = "Late afternoon " + Date.now()
  const setup = {
    project: "",
    agent: "",
    profile: "",
    level: "",
    instructions: "Keep my white balance. Warm and punchy. Rich colors. Lift shadows.",
    examples: [{ kind: "frame", id: reference.id }],
  }
  const saved = await page.request.post("/engine/studio/conversations", {
    data: {
      action: "save",
      shoot: sid,
      kind: "chat",
      version: 0,
      id: crypto.randomUUID().replaceAll("-", ""),
      title,
      events: [],
      setup,
    },
  })
  expect(saved.ok()).toBeTruthy()
  const read = async (id: string) =>
    (await (await page.request.get("/engine/frames/" + id)).json()).prediction.sliders
  const all = () => Promise.all(candidates.map((r: { id: string }) => read(r.id)))
  const before = await all()
  await page.goto("/shoots/" + sid + "/edit/" + first.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const ask = async (text: string) => {
    const box = chat.getByLabel("Message Studio")
    await box.fill(text)
    await box.press("Enter")
  }
  const preview = async (run: () => Promise<void>) => {
    const response = page.waitForResponse(
      (r) => r.url().endsWith(route + "/adjust") && r.request().postDataJSON().action === "preview",
      { timeout: 20000 },
    )
    await run()
    const res = await response
    expect(res.ok(), (await res.text()).slice(0, 200)).toBeTruthy()
    return res.json()
  }
  await btn("Conversation history").click()
  const shelf = page.getByTestId("studio-conversations")
  await shelf
    .getByRole("button", { name: new RegExp("^" + title) })
    .first()
    .click()
  await expect(btn("Match example 1")).toBeEnabled()
  await expect(chat.getByRole("region", { name: "Start with an example" })).toBeVisible()
  await btn("Match only the light").click()
  await expect(btn("Match only the light")).toHaveAttribute("aria-pressed", "true")
  const light = await preview(() => btn("Match example 1").click())
  expect(light.proposed).toHaveProperty("Shadows2012")
  expect(
    Object.keys(light.proposed).every((k) =>
      ["Shadows2012", "Exposure2012", "Contrast2012", "Highlights2012"].includes(k),
    ),
  ).toBeTruthy()
  await expect(btn("Match only the light")).toHaveAttribute("aria-pressed", "true")
  const color = await preview(() => btn("Match only the color").click())
  expect(color.token).not.toBe(light.token)
  expect(color.proposed).toHaveProperty("Vibrance")
  expect(Object.keys(color.proposed).every((k) => ["Vibrance", "Saturation"].includes(k))).toBeTruthy()
  await expect(btn("Match only the color")).toHaveAttribute("aria-pressed", "true")
  expect(await all()).toEqual(before)
  await btn("Compact view").click()
  const comparison = chat.getByRole("slider", { name: "Compare previous and proposed edits", exact: true })
  await expect(comparison).toBeVisible()
  await expect
    .poll(async () =>
      chat
        .locator(".sy-wipe")
        .last()
        .evaluate((w) => {
          const area = w.closest(".sy-thread")!.getBoundingClientRect()
          const image = w.getBoundingClientRect()
          return area.top <= image.top + 1 && image.bottom <= area.bottom + 1
        }),
    )
    .toBeTruthy()
  await btn("Expand chat").click()
  await ask("Match example 1 on every photo except the flowers")
  await expect(chat.getByText(/Which settings should stay unchanged/)).toBeVisible()
  await ask("Match only the color from example 1 across the whole shoot")
  const review = chat.getByRole("region", { name: "Review matching photos" })
  await expect(review).toBeVisible()
  await expect(review.getByRole("button", { name: reference.filename })).toHaveCount(0)
  await expect(btn("Show whole shoot")).toHaveCount(0)
  await ask("Use the look from the Beach chat on this photo")
  await expect(chat.getByRole("alert").filter({ hasText: /You’re reviewing a set/ })).toBeVisible()
  await expect(page.getByTestId("studio-borrow")).toHaveCount(0)
  await expect(review).toBeVisible()
  await chat.getByLabel("Message Studio").fill("")
  for (const f of candidates.slice(2)) await review.getByRole("button", { name: f.filename }).click()
  const selection = await preview(() => btn("Preview the look").click())
  expect(selection.frames).toEqual([first.id])
  expect(selection.preserve).toEqual(
    expect.arrayContaining(["Temperature", "Tint", "Exposure2012", "Texture"]),
  )
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeVisible()
  const after = await all()
  expect(after[0]).not.toEqual(before[0])
  expect(after.slice(1)).toEqual(before.slice(1))
  await btn("Undo").click()
  await expect.poll(all).toEqual(before)
  // The sample catalog has no reception evidence. Never default to the shoot.
  await ask("Edit the reception photos like example 1, light only")
  await expect(chat.getByText(/couldn’t confidently identify/)).toBeVisible({ timeout: 15000 })
  await expect(btn("Preview the look")).toBeDisabled()
  await expect(btn("Choose visible")).toHaveCount(0)
  await expect(review.getByRole("button", { name: reference.filename })).toHaveCount(0)
  await review.getByRole("button", { name: first.filename }).click()
  const manual = await preview(() => btn("Preview the look").click())
  expect(manual.frames).toEqual([first.id])
  expect(manual.preserve).toContain("Vibrance")
  expect(await all()).toEqual(before)
})

test("Chat can draft an assistant or project locally and a changed brief retires the old preview", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Uses a disposable local shoot")
  test.setTimeout(90000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const shoot = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + shoot + "/summary")).json()
  const frame = frames.find(
    (f: { edited: boolean; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const stored = async () =>
    (
      await (
        await page.request.post("/engine/studio/conversations", { data: { action: "list", shoot } })
      ).json()
    ).items
  const original = async () =>
    (await (await page.request.get("/engine/frames/" + frame.id)).json()).prediction.sliders
  const before = await original()
  const count = (await stored()).length
  await page.goto("/shoots/" + shoot + "/edit/" + frame.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const shelf = page.getByTestId("studio-conversations")
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const action = (name: string) => shelf.getByRole("button", { name, exact: true })
  const input = chat.getByLabel("Message Studio")
  const type = async (s: string) => {
    await input.fill(s)
    await input.press("Enter")
    await expect(shelf.getByLabel("Instructions")).toBeVisible()
  }
  const name = "Evening portraits " + Date.now()
  const make = "Create an assistant called " + name + ". Keep white balance. Lift shadows."
  await type(make)
  await expect(shelf.getByLabel("Name", { exact: true })).toHaveValue(name)
  await expect(shelf.getByLabel("Instructions")).toHaveValue("Keep white balance. Lift shadows.")
  await action("Cancel").click()
  await expect(shelf).toHaveCount(0)
  await expect(input).toHaveValue(make)
  expect((await stored()).length).toBe(count)
  await type(make)
  await action("Create & start chat").click()
  await expect(btn("Preview look")).toBeEnabled()
  await expect(input).toHaveValue("")
  const assistant = (await stored()).find((row: { title: string }) => row.title === name)
  expect(assistant.setup.examples).toEqual([])
  await btn("Preview look").click()
  await expect(btn("Apply to 1 photo")).toBeEnabled()
  await type("For this chat, keep the shadows. Punchy.")
  await expect(shelf.getByLabel("Instructions")).toHaveValue("keep the shadows. Punchy.")
  await action("Save changes").click()
  await expect(shelf).toHaveCount(0)
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  const pending = page.waitForResponse(
    (r) => r.url().endsWith("/adjust") && r.request().postDataJSON().action === "preview",
  )
  await btn("Preview look").click()
  const proposed = await (await pending).json()
  expect(Object.keys(proposed.proposed)).toEqual(["Contrast2012"])
  await expect(btn("Apply to 1 photo")).toBeEnabled()
  await type("New project called After sunset. Soft skin.")
  await expect(shelf.getByLabel("Name", { exact: true })).toHaveValue("After sunset")
  await expect(shelf.getByLabel("Instructions")).toHaveValue("Soft skin.")
  await action("Create & start chat").click()
  await expect(shelf).toHaveCount(0)
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await expect(btn("Preview look")).toBeEnabled()
  const saved = await stored()
  expect(saved.find((row: { id: string }) => row.id === assistant.id).setup).toEqual(assistant.setup)
  expect(saved.find((row: { title: string }) => row.title === "After sunset").kind).toBe("project")
  expect(await original()).toEqual(before)
})

test("Reception review keeps uncertain frames out until chosen and can stop a search", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  test.setTimeout(60000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(route + "/summary")).json()
  const eligible = frames.filter(
    (f: { edited: boolean; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const [cake, guest] = eligible
  const title = "Evening tables " + Date.now()
  const saved = await page.request.post("/engine/studio/conversations", {
    data: {
      action: "save",
      shoot: sid,
      kind: "chat",
      version: 0,
      id: crypto.randomUUID().replaceAll("-", ""),
      title,
      events: [],
      setup: {
        project: "",
        agent: "",
        profile: "",
        level: "",
        instructions: "Keep white balance. Lift shadows. Rich colors.",
        examples: [],
      },
    },
  })
  expect(saved.ok()).toBeTruthy()
  let stopped = false
  let count = 0
  const look = "Use my look on the reception photos"
  await page.route("**/studio/" + sid + "/find", (r) =>
    r.fulfill({ json: { job_id: "test-scene-" + ++count } }),
  )
  await page.route("**/jobs/test-scene-1", (r) =>
    r.fulfill({ json: { status: "running", message: "Finding matches" } }),
  )
  await page.route("**/job/test-scene-1", (r) => {
    stopped = r.request().postDataJSON().action === "cancel"
    return r.fulfill({ json: { status: "cancelled" } })
  })
  await page.route("**/jobs/test-scene-2", (r) =>
    r.fulfill({
      json: {
        status: "done",
        result: {
          missing: 0,
          seen: 3,
          total: 4,
          matches: [
            { id: cake.id, role: "Wedding cake", cue: "cake", review: false },
            { id: guest.id, role: "Nearby", cue: "nearby", review: true },
            { id: "unavailable", role: "Wedding cake", cue: "cake", review: false },
            { id: "outside", role: "Wedding cake", cue: "cake", review: false },
          ],
        },
      },
    }),
  )
  await page.goto("/shoots/" + sid + "/edit/" + cake.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const ask = async (text: string) => {
    const box = chat.getByLabel("Message Studio")
    await box.fill(text)
    await box.press("Enter")
  }
  await btn("Conversation history").click()
  await page
    .getByTestId("studio-conversations")
    .getByRole("button", { name: new RegExp("^" + title) })
    .first()
    .click()
  await expect(btn("Chat settings")).toContainText(title)
  await ask(look)
  await btn("Stop search").click()
  await expect.poll(() => stopped).toBe(true)
  const review = chat.getByRole("region", { name: "Review matching photos" })
  await expect(review).toHaveCount(0)
  await ask(look)
  await expect(review).toBeVisible()
  const tile = (name: string) => review.getByRole("button", { name, exact: true })
  await expect(review.locator(".sy-scene-grid button")).toHaveCount(2)
  const checkFit = async () => {
    await expect.poll(() => review.evaluate(node => {
      const thread = node.closest(".sy-thread")!.getBoundingClientRect()
      const footer = node.querySelector(".sy-scene-footer")!.getBoundingClientRect()
      const label = node.querySelector(".sy-scene-head strong")!
      return footer.bottom <= thread.bottom + 1 && footer.top >= thread.top && label.getClientRects().length === 1
    })).toBeTruthy()
  }
  await page.setViewportSize({width:1024,height:700})
  await checkFit()
  await btn("Compact view").click()
  await checkFit()
  await btn("Expand chat").click()
  await checkFit()
  // Reproduce the pressure of many rows with the two real sample images.
  const cap = await page.addStyleTag({ content: ".sy-scene-grid {max-height: 60px !important}" })
  expect(
    await review.locator(".sy-scene-grid").evaluate((grid) => {
      const tile = grid.querySelector("button")!.getBoundingClientRect()
      const caption = grid.querySelector("button small")!.getBoundingClientRect()
      return grid.scrollHeight > grid.clientHeight && tile.height > 90 && caption.bottom <= tile.bottom + 1
    }),
  ).toBeTruthy()
  await cap.evaluate((node) => node.remove())
  await expect(tile(cake.filename)).toHaveAttribute("aria-pressed", "true")
  await expect(tile(guest.filename)).toHaveAttribute("aria-pressed", "false")
  await ask("Show uncertain photos")
  await expect(tile(cake.filename)).toHaveCount(0)
  await tile(guest.filename).focus()
  await page.keyboard.press("Space")
  const detail = page.getByTestId("studio-inspect-scene")
  await expect(detail).toBeVisible()
  await expect(detail.getByRole("img")).toHaveAttribute("alt", guest.filename)
  await detail.getByRole("button", { name: "Choose", exact: true }).click()
  await page.keyboard.press("Escape")
  await expect(detail).toHaveCount(0)
  await expect(review).toContainText("2 photos chosen")
  await btn("Browse available photos").click()
  await expect(review.locator(".sy-scene-grid button")).toHaveCount(eligible.length)
  await review.getByLabel("Search available photos").fill(guest.filename)
  await expect(tile(cake.filename)).toHaveCount(0)
  await ask("Only the cake")
  await expect(review).toContainText("1 photo chosen")
  await expect(tile(guest.filename)).toHaveCount(0)
  await btn("Undo selection change").click()
  await expect(tile(guest.filename)).toHaveAttribute("aria-pressed", "true")
  await btn("Clear").click()
  await expect(btn("Preview the look")).toBeDisabled()
  await btn("Restore suggested matches").click()
  const preview = page.waitForResponse(
    (r) => r.url().endsWith(route + "/adjust") && r.request().postDataJSON().action === "preview",
  )
  await btn("Preview the look").click()
  expect((await (await preview).json()).frames).toEqual([cake.id])
  expect(count).toBe(2)
  await expect(btn("Apply to 1 photo")).toBeEnabled()
  await btn("New conversation").click()
  await page.reload()
  await btn("Conversation history").click()
  const history = page.getByTestId("studio-conversations")
  await history.getByLabel("Search history").fill("Only the cake")
  await history
    .getByRole("button", { name: new RegExp("^" + title) })
    .first()
    .click()
  await expect(chat.getByText("Only the cake", { exact: true })).toBeVisible()
  await expect(review).toHaveCount(0)
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
})

test("Saved photo sets resume only the exact checked photos with a fresh preview", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  test.setTimeout(75000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(route + "/summary")).json()
  const [a, b, ...other] = frames.filter(
    (f: { edited: boolean; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const recipe = async (id: string) =>
    (await (await page.request.get("/engine/frames/" + id)).json()).prediction.sliders
  const before = [await recipe(a.id), await recipe(b.id)]
  const title = "Saved daylight " + Date.now()
  const id = crypto.randomUUID().replaceAll("-", "")
  const setup = {
    project: "",
    agent: "",
    profile: "",
    level: "",
    instructions: "Keep highlights. Lift shadows.",
    examples: [{ kind: "frame", id: a.id }],
  }
  const post = async (action: string, data: object = {}) => {
    const response = await page.request.post("/engine/studio/conversations", {
      data: { id, shoot: sid, action, ...data },
    })
    expect(response.ok()).toBeTruthy()
    return response.json()
  }
  await post("save", { kind: "chat", version: 0, title, events: [], setup })
  await page.goto("/shoots/" + sid + "/edit/" + b.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const open = async () => {
    await btn("Conversation history").click()
    const shelf = page.getByTestId("studio-conversations")
    await shelf.getByLabel("Search history").fill(title)
    await shelf
      .getByRole("button", { name: new RegExp("^" + title) })
      .first()
      .click()
    await expect(btn("Chat settings")).toContainText(title)
  }
  const ask = async (text: string) => {
    const box = chat.getByLabel("Message Studio")
    await box.fill(text)
    await expect(btn("Send message")).toBeEnabled()
    await box.press("Enter")
  }
  const requests: string[] = []
  page.on("request", (r) => {
    if (r.url().endsWith(route + "/adjust")) requests.push(r.postDataJSON().action)
  })
  await open()
  await ask("Use my look on the entire shoot, light only")
  const first = chat.getByRole("region", { name: "Review matching photos" })
  await expect(first).toBeVisible()
  for (const f of other) await first.getByRole("button", { name: f.filename }).click()
  await first.getByRole("button", { name: b.filename }).click()
  await expect(first).toContainText("1 photo chosen")
  await btn("New conversation").click()
  const turns = (await post("open")).events
  expect(turns.at(-1).selection).toEqual({ count: 1, ids: [a.id], part: "light", held: ["Highlights2012"] })
  expect(JSON.stringify(turns)).not.toMatch(/token|approval|profileId|data:image/)
  await page.reload()
  await open()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  // Simulate a slow catalog. The user presses Return before the review opens.
  let resumeRead!: () => void
  const pause = new Promise<void>((resolve) => { resumeRead = resolve })
  const read = page.waitForRequest((r) => r.url().endsWith(route + "/summary"))
  await page.route("**" + route + "/summary", async (r) => {
    await pause
    await r.continue()
  }, { times: 1 })
  const input = chat.getByLabel("Message Studio")
  try {
    await btn("Review saved selection of 1 photo").click()
    await read
    await input.fill("Make these warmer")
    await input.press("Enter")
    await expect(chat.getByText("Message not sent. Studio is still busy.")).toBeVisible()
  } finally {
    resumeRead()
  }
  const review = chat.getByRole("region", { name: "Review saved selection" })
  await expect(chat.getByText("Draft ready. Press Return to send.")).toBeVisible()
  await expect(input).toHaveValue("Make these warmer")
  await expect(review.getByRole("alert")).toHaveCount(0)
  await input.fill("")
  await expect(chat.getByText("Draft ready. Press Return to send.")).toHaveCount(0)
  await expect(review).toBeVisible()
  await expect(review.getByRole("button", { name: b.filename })).toHaveCount(0)
  await expect(btn("Preview 1 photo")).toBeDisabled()
  await btn("Choose a reference from this shoot").click()
  await chat.getByLabel("Find a reference photo").fill(a.filename)
  await chat.locator(".sy-browser").getByRole("button", { name: a.filename }).click()
  await expect(btn("Choose another example")).toBeDisabled()
  await btn("Remove this reference").click()
  const image = await page.request.get("/engine/frames/" + b.id + "/render?which=after&rev=0")
  expect(image.ok()).toBeTruthy()
  const upload = chat.locator('input[type=file][aria-label="Choose reference photo"]')
  await upload.setInputFiles({
    name: "private-wedding.jpg",
    mimeType: "image/jpeg",
    buffer: await image.body(),
  })
  await expect(btn("Remove this reference")).toBeVisible()
  await expect(btn("Preview 1 photo")).toBeEnabled()
  await btn("New conversation").click()
  const saved = await post("open")
  expect(saved.events.at(-1).selection.ids).toEqual([a.id])
  expect(JSON.stringify(saved.events)).not.toMatch(/data:image|private-wedding|referenceFrame|base64/)
  expect(JSON.stringify(saved.events).length).toBeLessThan(5000)
  await open()
  await btn("Review saved selection of 1 photo").click()
  await expect(btn("Remove this reference")).toHaveCount(0)
  await expect(btn("Preview 1 photo")).toBeDisabled()
  await ask("Use example 1")
  await expect(btn("Choose another example")).toBeDisabled()
  await ask("Use my profile")
  await expect(review.getByRole("alert")).toContainText("set a look")
  await ask("Make these warmer")
  await expect(review.getByRole("alert")).toContainText(/protected/)
  await expect(chat.getByText("Make these warmer", { exact: true })).toBeVisible()
  await ask("make the entire shoot brighter")
  await expect(review).toContainText("Nothing changed")
  await ask("Make these a little brighter")
  await expect(btn("Preview 1 photo")).toBeEnabled()
  expect(requests).toEqual([])
  const response = page.waitForResponse((r) => r.url().endsWith(route + "/adjust"))
  await btn("Preview 1 photo").click()
  const proof = await (await response).json()
  expect(proof.frames).toEqual([a.id])
  expect(proof.preserve).toEqual(
    expect.arrayContaining(["Highlights2012", "Temperature", "Vibrance", "Clarity2012"]),
  )
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeVisible()
  expect(await recipe(a.id)).not.toEqual(before[0])
  expect(await recipe(b.id)).toEqual(before[1])
  await btn("Undo").click()
  // The recipe can commit before the chat has finished refreshing its summary.
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  await expect.poll(() => recipe(a.id)).toEqual(before[0])
  await ask("Resume my selection")
  await expect(review).toBeVisible()
  const flag = async (pick: number) =>
    expect(
      (await page.request.post("/engine/frames/" + a.id + "/flag", { data: { pick } })).ok(),
    ).toBeTruthy()
  try {
    const count = requests.length
    await ask("make these brighter")
    await flag(-1)
    await btn("Preview 1 photo").click()
    await expect(review.getByRole("alert")).toContainText("no longer available")
    expect(requests).toHaveLength(count)
  } finally {
    await flag(a.pick)
  }
  await btn("New conversation").click()
  await open()
  await btn("Review saved selection of 1 photo").click()
  await expect(review).toBeVisible()
  const write = page.waitForResponse(
    (r) =>
      r.url().endsWith("/studio/conversations") &&
      r.request().postDataJSON().action === "record" &&
      r.request().postDataJSON().events.at(-2)?.text === "Use my look",
  )
  await ask("Use my look")
  await expect(btn("Preview 1 photo")).toBeEnabled()
  const latest = await (await write).json()
  await post("save", {
    version: latest.version,
    kind: "chat",
    title,
    setup: { ...setup, instructions: "Protect brightness." },
    events: [],
  })
  const checks = requests.length
  await btn("Preview 1 photo").click()
  await expect(review.getByRole("alert")).toContainText("instructions changed")
  expect(requests).toHaveLength(checks)
  expect(await recipe(b.id)).toEqual(before[1])
})

test("Borrow a saved look without changing chats, restoring approvals or widening a selection", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Requires a disposable library")
  test.setTimeout(90000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(route + "/summary")).json()
  const [a, b] = frames.filter(
    (f: { edited: boolean; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const recipe = async (id: string) =>
    (await (await page.request.get("/engine/frames/" + id)).json()).prediction.sliders
  const before = [await recipe(a.id), await recipe(b.id)]
  const post = async (id: string, action: string, payload: object = {}) => {
    const r = await page.request.post("/engine/studio/conversations", {
      data: { action, id, shoot: sid, ...payload },
    })
    expect(r.ok(), (await r.text()).slice(0, 125)).toBeTruthy()
    return r.json()
  }
  const uid = () => crypto.randomUUID().replaceAll("-", "")
  const base = { profile: "", agent: "", project: "", examples: [], instructions: "", level: "" }
  const create = (kind: string, title: string, setup: object, events: object[] = []) =>
    post(uid(), "save", { kind, title, version: 0, setup: { ...base, ...setup }, events })
  const agent = await create("agent", "Film editor", { instructions: "Soft skin. Keep highlights." })
  const project = await create("project", "Amber room", {
    agent: agent.id,
    instructions: "Lift shadows. Warm.",
    examples: [{ kind: "frame", id: b.id }],
  })
  const source = await create(
    "chat",
    "Golden toast",
    { project: project.id, instructions: "Brighter. More contrast." },
    [
      { role: "user", text: "Private note must stay in the source" },
      { role: "studio", frame: b.id, text: "Preview", changes: { Exposure2012: 0.13, Temperature: 220 } },
    ],
  )
  const title = "Receiving chat " + Date.now()
  const receiver = await create("chat", title, { instructions: "Keep white balance." }, [
    { role: "user", text: "Light only", frame: a.id },
    {
      role: "studio",
      text: "Check the selection",
      frame: a.id,
      selection: { ids: [a.id, b.id], held: ["Contrast2012"], part: "light", count: 2 },
    },
  ])
  const changes: string[] = []
  page.on("request", (r) => {
    if (r.url().endsWith(route + "/adjust")) changes.push(r.postDataJSON().action)
  })
  await page.goto("/shoots/" + sid + "/edit/" + a.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const modal = page.getByTestId("studio-borrow")
  const action = (name: string) => modal.getByRole("button", { name, exact: true })
  async function ask(text: string) {
    const input = chat.getByLabel("Message Studio")
    await input.fill(text)
    await expect(btn("Send message")).toBeEnabled()
    await input.press("Enter")
  }
  async function preview(id: string, inOriginal = true) {
    const call = page.waitForResponse(
      (r) => r.url().endsWith(route + "/adjust") && r.request().postDataJSON().action === "preview",
      { timeout: 15000 },
    )
    await action("Preview 1 photo").click()
    const r = await call
    expect(r.ok(), (await r.text()).slice(0, 125)).toBeTruthy()
    const proof = await r.json()
    expect(proof.frames).toEqual([id])
    await expect(modal).not.toBeVisible()
    await expect(btn("Apply to 1 photo")).toBeEnabled()
    if (inOriginal) await expect(btn("Chat settings")).toContainText(title)
    return { proof, body: r.request().postDataJSON() }
  }
  await btn("Conversation history").click()
  const list = page.getByTestId("studio-conversations")
  await list.getByLabel("Search history").fill(title)
  await list
    .getByRole("button", { name: new RegExp("^" + title) })
    .first()
    .click()
  await expect(btn("Chat settings")).toContainText(title)
  await btn("Review saved selection of 2 photos").click()
  await expect(chat.getByRole("region", { name: "Review saved selection" })).toBeVisible()
  await ask("Use the look from Golden toast on this photo")
  await expect(chat.getByText(/You’re reviewing a set/)).toBeVisible()
  await expect(modal).toHaveCount(0)
  await ask("Use example 1 from the Golden toast chat")
  await expect(modal.getByRole("heading", { name: "Golden toast" })).toBeVisible()
  await expect(action("Match example 1")).toHaveAttribute("aria-pressed", "true")
  await expect(modal).toContainText("The example stays unchanged")
  await expect(action("Match only the color")).toHaveCount(0)
  await expect(modal).not.toContainText("Private note")
  expect(changes).toEqual([])
  const { proof, body } = await preview(a.id)
  expect(body.referenceFrame).toBe(b.id)
  expect(proof.preserve).toEqual(
    expect.arrayContaining(["Temperature", "Tint", "Contrast2012", "Highlights2012", "Texture"]),
  )
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeVisible()
  const edited = await recipe(a.id)
  expect(edited).not.toEqual(before[0])
  for (const key of proof.preserve) {
    const value = (rows: { name: string; value: number }[]) => rows.find((x) => x.name === key)?.value
    expect(value(before[0])).toBeDefined()
    expect(value(edited)).toBe(value(before[0]))
  }
  expect(await recipe(b.id)).toEqual(before[1])
  await post(project.id, "pin", { value: true, version: project.version })
  await btn("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await recipe(a.id)).toEqual(before[0])
  await ask("Use the last preview from the Golden toast chat")
  await expect(modal.getByRole("button", { name: /Last slider preview/ })).toHaveAttribute(
    "aria-pressed",
    "true",
  )
  const next = await preview(a.id)
  expect(next.body.changes.Exposure2012).toBe(0.13)
  expect(next.proof.preserve).toEqual(expect.arrayContaining(["Temperature", "Tint", "Highlights2012"]))
  const count = changes.length
  await post(agent.id, "archive", { version: agent.version, value: true })
  await btn("Apply to 1 photo").click()
  await expect(chat.getByText(/saved look changed/)).toBeVisible()
  expect(changes).toHaveLength(count)
  expect(await recipe(a.id)).toEqual(before[0])
  await btn("Use a saved look").click()
  await modal.getByRole("searchbox").fill("Golden toast")
  await expect(modal).toContainText("unavailable")
  await expect(action("Preview 1 photo")).toBeDisabled()
  await action("Close saved looks").click()
  await expect(modal).toHaveCount(0)
  await create("chat", "Blue hour", { instructions: "Brighter. Warm." })
  await create("chat", "Blue hour", { instructions: "Lift shadows. Warm." })
  const duplicateQuestion = "Use the look from the Blue hour chat"
  await ask(duplicateQuestion)
  await expect(modal.getByText("Choose a source")).toBeVisible()
  const choices = modal.getByRole("button", { name: /^Blue hour/ })
  await expect(choices).toHaveCount(2)
  await expect(action("Preview 1 photo")).toHaveCount(0)
  const search = modal.getByRole("searchbox")
  await search.press("ArrowDown")
  await expect(choices.first()).toHaveAttribute("aria-pressed", "true")
  await search.press("Enter")
  await expect(choices.first()).toBeFocused()
  await choices.first().press("ArrowDown")
  await expect(choices.last()).toBeFocused()
  await expect(choices.last()).toHaveAttribute("aria-pressed", "true")
  await expect(modal.getByRole("button", { name: /Editing instructions/ })).not.toContainText(/warm/i)
  await choices.last().press("Escape")
  await expect(modal).toHaveCount(0)
  await expect(btn("Chat settings")).toContainText(title)
  await expect(chat.getByLabel("Message Studio")).toHaveValue(duplicateQuestion)
  expect(changes).toHaveLength(count)
  await btn("New conversation").click()
  const original = await post(source.id, "open")
  const destination = await post(receiver.id, "open")
  expect(original.version).toBe(source.version)
  expect(destination.setup).toEqual(receiver.setup)
  expect(JSON.stringify(destination.events)).not.toMatch(
    /Private note|referenceFrame|data:image|token|profileId/,
  )
  const groups = destination.events.filter((x: { selection?: object }) => x.selection)
  expect(groups.at(-1).selection.ids).toEqual([a.id])
  // Two versions, one pinned assistant. The assistant also owns a copy of
  // an example, so testing it never grants a link back to the source shoot.
  const profile = async (frame: string, version: number) => {
    const call = async (data: object) => {
      const r = await page.request.post(route + "/profiles", { data })
      expect(r.ok(), (await r.text()).slice(0, 110)).toBeTruthy()
      return r.json()
    }
    const draft = await call({ action: "draft", source: "photo", frame })
    return call({ action: "save", name: "Winter room", token: draft.token, version, confirm: true })
  }
  const v1 = await profile(b.id, 0)
  const photo = await page.request.get("/engine/frames/" + b.id + "/render?which=after&rev=0")
  expect(photo.ok()).toBeTruthy()
  const winter = await create("agent", "Winter editor", {
    profile: v1.id,
    instructions: "Brighter. Keep shadows.",
    examples: [{ upload: (await photo.body()).toString("base64") }],
  })
  const v2 = await profile(a.id, 1)
  await page.reload()
  await ask("Use the look from my Winter editor assistant on these photos")
  await expect(chat.getByText(/Review a selection first/)).toBeVisible()
  await expect(modal).toHaveCount(0)
  await btn("New conversation").click()
  await ask("Use the look from my Winter editor assistant")
  await expect(modal.getByText("Winter room · v1")).toBeVisible()
  const pinned = await preview(a.id, false)
  expect(pinned.body.profileId).toBe(v1.id)
  expect(pinned.body.profileId).not.toBe(v2.id)
  expect(pinned.proof.preserve).toContain("Shadows2012")
  await btn("Dismiss").click()
  await ask("Use example 1 from my Winter editor assistant")
  const photoPreview = await preview(a.id, false)
  expect(photoPreview.body.image.length).toBeGreaterThan(500)
  expect(photoPreview.body.profileId).toBeUndefined()
  expect(photoPreview.body.referenceFrame).toBeUndefined()
  expect(photoPreview.proof.preserve).toContain("Shadows2012")
  await btn("Dismiss").click()
  await btn("New conversation").click()
  expect((await post(winter.id, "open")).version).toBe(winter.version)
  expect(await recipe(a.id)).toEqual(before[0])
  expect(await recipe(b.id)).toEqual(before[1])
  expect(changes.slice(count)).toEqual(["preview", "preview"])
})

test("An interrupted assistant save keeps the draft and only pending writes guard against reload", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Uses the isolated sample catalog")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  await page.goto("/shoots/" + sid + "/edit/" + frames[0].id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const shelf = page.getByTestId("studio-conversations")
  const button = (name: string) => shelf.getByRole("button", { name, exact: true })
  const guarded = () =>
    page.evaluate(() => !window.dispatchEvent(new Event("beforeunload", { cancelable: true })))
  await chat.getByRole("button", { name: "Conversation history" }).click()
  await button("Assistants").click()
  await button("New assistant").click()
  await shelf.getByLabel("Name", { exact: true }).fill("Morning editor")
  const input = shelf.getByLabel("Instructions")
  await input.fill("Soft skin. Keep white balance.")
  expect(await guarded()).toBe(false)
  // Stall the response explicitly so the test never relies on upload speed.
  let attempts = 0
  let finish: () => void = () => {}
  await page.route("**/engine/studio/conversations", async (r) => {
    const data = r.request().postDataJSON()
    if (data.action !== "save" || data.title !== "Morning editor") return r.continue()
    attempts++
    await new Promise<void>((resolve) => {
      finish = resolve
    })
    if (attempts === 1) await r.fulfill({ status: 409, json: { detail: "Save interrupted" } })
    else await r.continue()
  })
  for (const attempt of [1, 2]) {
    await button("Create & start chat").click()
    await expect.poll(() => attempts).toBe(attempt)
    try {
      expect(await guarded()).toBe(true)
      await expect(button("Cancel")).toBeDisabled()
      await page.keyboard.press("Escape")
      await expect(shelf).toBeVisible()
    } finally {
      finish()
    }
    if (attempt === 1) {
      await expect(input).toBeEnabled()
      await expect(input).toHaveValue("Soft skin. Keep white balance.")
      await expect(shelf.getByRole("alert")).toBeVisible()
    } else await expect(shelf).toHaveCount(0)
    await expect.poll(guarded).toBe(false)
  }
  await page.reload()
  await chat.getByRole("button", { name: "Conversation history" }).click()
  await button("Assistants").click()
  await button("Edit Morning editor").click()
  await expect(input).toHaveValue("Soft skin. Keep white balance.")
  expect(attempts).toBe(2)
})

test("Capture a Studio assistant from a revised edit, preserve approvals and reopen only chosen changes", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Uses an isolated edited gallery")
  test.setTimeout(90000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const api = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(api + "/summary")).json()
  const [a, b] = frames.filter(
    (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const recipe = async (id: string) =>
    (await (await page.request.get("/engine/frames/" + id)).json()).prediction.sliders
  const before = await Promise.all([recipe(a.id), recipe(b.id)])
  const title = "Light study"
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const ask = async (text: string) => {
    await input.fill(text)
    await expect(btn("Send message")).toBeEnabled()
    await input.press("Enter")
  }
  const modal = page.getByTestId("studio-capture")
  const action = (name: string) => modal.getByRole("button", { name, exact: true })
  const read = async (op: string, fn: () => Promise<void>) => {
    const call = page.waitForResponse(
      (r) => r.url().endsWith(api + "/adjust") && r.request().postDataJSON().action === op,
      { timeout: 14000 },
    )
    await fn()
    const res = await call
    expect(res.ok()).toBeTruthy()
    return res.json()
  }
  await page.goto("/shoots/" + sid + "/edit/" + a.id + "?studio=full")
  await read("preview", () => ask("Make it brighter and warmer"))
  await expect(btn("Apply to 1 photo")).toBeEnabled()
  const proof = await read("revise", () => ask("Keep the brightness, halve the warmth"))
  await expect(btn("Show version 2")).toHaveAttribute("aria-pressed", "true")
  const instruction = "Make this my assistant called " + title
  await ask(instruction)
  await expect(modal.getByRole("textbox")).toHaveValue(title)
  await action("Cancel").click()
  await expect(input).toHaveValue(instruction)
  await input.fill("")
  await btn("Create assistant from edit").click()
  await modal.getByRole("textbox").fill(title)
  await expect(action("Preview")).toBeEnabled()
  await action("Before").click()
  await expect(action("Before")).toHaveAttribute("aria-pressed", "true")
  const warmer = modal.locator("label").filter({ hasText: "Warmer" })
  const brighter = modal.locator("label").filter({ hasText: "Brighter" })
  await warmer.click()
  await brighter.click()
  await expect(action("Save assistant")).toBeDisabled()
  await expect(action("Preview")).toBeDisabled()
  // Hold the warmer-only render until the brighter-only proof has been shown.
  let release!: () => void
  const delay = new Promise<void>((done) => {
    release = done
  })
  let waiting = false,
    returned = false
  await page.route("**" + api + "/adjust", async (route) => {
    const data = route.request().postDataJSON()
    if (data.action !== "tryAssistant" || !data.seed.changes.Temperature || data.seed.changes.Exposure2012)
      return route.continue()
    const response = await route.fetch()
    waiting = true
    await delay
    await route.fulfill({ response })
    returned = true
  })
  try {
    await warmer.click()
    await expect.poll(() => waiting).toBeTruthy()
    await warmer.click()
    const trial = await read("tryAssistant", () => brighter.click())
    expect(trial.frame).not.toBe(a.id)
    expect(trial.token).toBeUndefined()
    await expect(action("Preview")).toBeEnabled()
    release()
    await expect.poll(() => returned).toBeTruthy()
    await expect(modal.locator(".sca-canvas img")).toHaveAttribute(
      "src",
      "data:image/jpeg;base64," + trial.proof,
    )
  } finally {
    release()
  }
  // Simulate losing the reply after commit. Retrying cannot duplicate the assistant.
  let writes = 0
  await page.route("**/engine/studio/conversations", async (route) => {
    const data = route.request().postDataJSON()
    if (data.action !== "save" || data.kind !== "agent" || data.version !== 0 || data.title !== title)
      return route.continue()
    writes++
    expect(data.events).toEqual([])
    const res = await route.fetch()
    expect(res.ok()).toBeTruthy()
    await route.fulfill({ status: 409, json: { detail: "Confirmation lost" } })
  })
  await action("Save assistant").click()
  await expect(modal.getByRole("alert")).toBeVisible()
  await action("Save assistant").click()
  await expect(modal.getByText("Assistant saved", { exact: true })).toBeVisible()
  expect(writes).toBe(1)
  const shelf = page.getByTestId("studio-conversations")
  const manage = (name: string) => shelf.getByRole("button", { name, exact: true })
  await action("Add instructions, a profile or photos").click()
  await expect(shelf.getByLabel("Editing profile")).toHaveValue("")
  await expect(manage("Add from Mac")).toBeEnabled()
  await shelf.getByLabel("Instructions", { exact: true }).fill("Show the histogram.")
  await manage("Save changes").click()
  await expect(shelf).toHaveCount(0)
  expect(await recipe(a.id)).toEqual(before[0])
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeEnabled()
  expect(await recipe(a.id)).not.toEqual(before[0])
  await ask(instruction)
  await expect(modal.getByText("From the applied edit")).toBeVisible()
  await action("Save assistant").click()
  await expect(modal.getByRole("alert")).toContainText("already has this name")
  await modal.getByRole("textbox").fill("Applied light")
  await action("Save assistant").click()
  await action("Done").click()
  await btn("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await recipe(a.id)).toEqual(before[0])
  const { items } = await (
    await page.request.post("/engine/studio/conversations", { data: { action: "list", shoot: sid } })
  ).json()
  const rows = items.filter((r: { title: string; kind: string }) => r.title === title && r.kind === "agent")
  expect(rows).toHaveLength(1)
  const agent = rows[0]
  const applied = items.find((r: { title: string }) => r.title === "Applied light")
  expect(applied.setup.seed.origin).toBe("applied")
  expect(applied.setup.seed.changes).toEqual(proof.takes[1])
  expect(agent.setup.instructions).toBe("Show the histogram.")
  expect(agent.count).toBe(0)
  const changes = { Exposure2012: proof.takes[1].Exposure2012 }
  expect(agent.setup.seed).toEqual({ v: 1, origin: "preview", changes, held: [] })
  expect(agent.setup.examples).toEqual([])
  expect(agent.setup.profile).toBe("")
  expect(JSON.stringify(agent)).not.toContain(a.id)
  await page.goto("/shoots/" + sid + "/edit/" + b.id + "?studio=full")
  await btn("Conversation history").click()
  await manage("Assistants").click()
  await manage("Edit " + title).click()
  await shelf.getByText("Adjustments from a preview").click()
  await manage("Remove saved adjustments").click()
  await manage("Restore saved adjustments").click()
  await manage("Save changes").click()
  await expect(manage("Edit " + title)).toBeVisible()
  await manage("Close conversations").click()
  await expect(shelf).toHaveCount(0)
  await btn("New conversation").click()
  await ask("Use my Light study assistant on this photo")
  const preview = await read("preview", () =>
    page.getByTestId("studio-borrow").getByRole("button", { name: "Preview 1 photo" }).click(),
  )
  expect(preview.frames).toEqual([b.id])
  expect(preview.takes[0]).toEqual(changes)
  await btn("Dismiss").click()
  expect(await recipe(b.id)).toEqual(before[1])
})

test("Capture a Studio look into a project and continue the right chat with protected white balance", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Uses an isolated edited gallery")
  test.setTimeout(90000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const api = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(api + "/summary")).json()
  const [a, b] = frames.filter(
    (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const recipe = async (id: string) =>
    (await (await page.request.get("/engine/frames/" + id)).json()).prediction.sliders
  const before = await Promise.all([recipe(a.id), recipe(b.id)])
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const shelf = page.getByTestId("studio-conversations")
  const action = (name: string) => shelf.getByRole("button", { name, exact: true })
  const ask = async (text: string) => {
    await input.fill(text)
    await expect(btn("Send message")).toBeEnabled()
    await input.press("Enter")
  }
  const modal = page.getByTestId("studio-capture")
  const preview = async (text: string, exposure: number) => {
    const result = page.waitForResponse(
      (r) => r.url().endsWith(api + "/adjust") && r.request().postDataJSON().action === "preview",
    )
    await ask(text)
    const proof = await (await result).json()
    expect(proof.frames).toEqual([a.id])
    expect(proof.takes[0]).toEqual({ Exposure2012: exposure, Shadows2012: 16 })
    expect(proof.preserve.sort()).toEqual(["Temperature", "Tint"])
    await expect(btn("Apply to 1 photo")).toBeEnabled()
  }
  const title = "Garden editor"
  await page.goto("/shoots/" + sid + "/edit/" + a.id + "?studio=full")
  await ask("Make it brighter and warmer")
  await expect(btn("Create assistant from edit")).toBeEnabled()
  await ask("Keep the brightness, halve the warmth")
  await expect(btn("Show version 2")).toHaveAttribute("aria-pressed", "true")
  await ask("Make this my assistant called " + title)
  await modal.getByRole("button", { name: "Save assistant" }).click()
  await modal.getByRole("button", { name: "Start a chat" }).click()
  await expect(btn("Preview look")).toBeEnabled()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await btn("Conversation history").click()
  await action("Projects").click()
  await action("New project").click()
  await shelf.getByLabel("Name", { exact: true }).fill("Project supper")
  await shelf.getByLabel("Assistant", { exact: true }).selectOption({ label: title })
  await shelf.getByLabel("Instructions").fill("Keep white balance. Lift shadows.")
  await action("Choose " + b.filename).click()
  await action("Create & start chat").click()
  const nameChat = async (name: string) => {
    await expect(btn("Match example 1")).toBeVisible()
    await btn("Chat settings").click()
    await shelf.getByLabel("Name", { exact: true }).fill(name)
    await action("Save changes").click()
    await expect(shelf).toHaveCount(0)
  }
  await nameChat("Dinner light")
  await preview("Preview my look", 0.22)
  await btn("New conversation").click()
  await nameChat("Cake details")
  await ask("Show me the histogram")
  await expect(chat.getByRole("img", { name: /RGB histogram/ })).toBeVisible()
  // Opening the shelf waits for the last message to finish writing.
  await btn("Conversation history").click()
  await expect(action("Chats")).toBeVisible()
  await page.reload()
  await btn("Conversation history").click()
  await action("Projects").click()
  await shelf
    .getByRole("button", { name: /^Project supper/ })
    .first()
    .click()
  await expect(shelf.getByRole("button", { name: /^Cake details/ }).first()).toBeVisible()
  await shelf
    .getByRole("button", { name: /^Dinner light/ })
    .first()
    .click()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await expect(btn("Match example 1")).toBeVisible()
  await preview("Half the brightness", 0.11)
  await btn("Dismiss").click()
  expect(await Promise.all([recipe(a.id), recipe(b.id)])).toEqual(before)
})

test("Saved versions reopen as live comparisons, branch only the earlier edits and protect a newer edit", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs an isolated edited gallery")
  test.setTimeout(95000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const api = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(api + "/summary")).json()
  const [a, b] = frames.filter(
    (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const recipe = async (id: string) =>
    (await (await page.request.get("/engine/frames/" + id)).json()).prediction.sliders
  const before = await Promise.all([recipe(a.id), recipe(b.id)])
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const stage = page.getByRole("region", { name: "Studio workspace" })
  const input = chat.getByLabel("Message Studio")
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const shelf = page.getByTestId("studio-conversations")
  const action = (name: string) => shelf.getByRole("button", { name, exact: true })
  const ask = async (text: string) => {
    await input.fill(text)
    await expect(btn("Send message")).toBeEnabled()
    await input.press("Enter")
  }
  const title = "Saved versions study"
  const get = async (op: string, run: () => Promise<void>) => {
    const call = page.waitForResponse(
      (r) => r.url().endsWith(api + "/adjust") && r.request().postDataJSON().action === op,
    )
    await run()
    const response = await call
    expect(response.ok(), (await response.text()).slice(0, 70)).toBe(true)
    await expect(btn("Apply to 1 photo")).toBeEnabled()
    return response.json()
  }
  const open = async () => {
    await btn("Conversation history").click()
    await shelf
      .getByRole("button", { name: new RegExp("^" + title) })
      .first()
      .click()
    await expect(shelf).toHaveCount(0)
  }
  await page.goto("/shoots/" + sid + "/edit/" + a.id + "?studio=full")
  await btn("Chat settings").click()
  await shelf.getByLabel("Name", { exact: true }).fill(title)
  await action("Save changes").click()
  const first = await get("preview", () => ask("Make it brighter and warmer"))
  const second = await get("revise", () => ask("Keep the brightness, halve the warmth"))
  const third = await get("revise", () => ask("Also add contrast"))
  await ask("Compare versions 1 and 3")
  await expect(stage.getByLabel("Move comparison")).toBeVisible()
  await btn("New conversation").click()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await page.reload()
  await open()
  const card = chat.getByRole("region", { name: "Saved comparison for " + a.filename })
  const compare = btn("Compare 3 versions of " + a.filename)
  await expect(card).toHaveCount(1)
  await expect(card.getByText("Also add contrast", { exact: true })).toBeVisible()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await card.getByRole("button", { name: "Start a new chat from here" }).nth(1).click()
  await expect(btn("Chat settings")).toContainText("Branch · " + title)
  await expect(card.getByText("Also add contrast", { exact: true })).toHaveCount(0)
  await expect(btn("Compare 2 versions of " + a.filename)).toBeVisible()
  await ask("Compare versions 1 and 3")
  await expect(chat.getByRole("alert")).toContainText("Choose versions from 1 to 2")
  await chat.getByRole("alert").getByRole("button", { name: "Dismiss" }).click()
  await input.fill("")
  const part = await get("reopenVersions", () => ask("Compare versions 2 and 1"))
  expect(part.take).toBe(1)
  expect(part.takes).toHaveLength(2)
  expect(part.proof).toBe(first.proof)
  expect(part.comparisons["2"]).toBe(second.proof)
  await btn("Dismiss").click()
  await open()
  // Clicking an existing comparison is a read, not a new question in my voice.
  const records: string[] = []
  page.on("request", (r) => {
    if (r.method() !== "POST" || !r.url().endsWith("/studio/conversations")) return
    const body = r.postDataJSON()
    if (body.action === "record") records.push(body.id)
  })
  const all = await get("reopenVersions", () => compare.click())
  await expect(chat.getByText(/Compare saved versions ·/)).toHaveCount(0)
  expect(all.token).not.toBe(third.token)
  expect(all.proof).toBe(third.proof)
  expect(all.frames).toEqual([a.id])
  await expect(stage.getByRole("img", { name: "Version 1", exact: true })).toHaveAttribute(
    "src",
    "data:image/jpeg;base64," + first.proof,
  )
  await expect(chat.getByLabel("Compare with")).toHaveValue("1")
  await page.setViewportSize({ width: 1024, height: 700 })
  await expect(btn("Apply to 1 photo")).toBeInViewport()
  await expect
    .poll(async () => {
      const box = await btn("Apply to 1 photo").boundingBox()
      const capture = await btn("Create assistant from edit").boundingBox()
      return !!box && !!capture && Math.abs(box.y - capture.y) < 12
    })
    .toBeTruthy()
  expect(records).toHaveLength(0)
  const mixed = await get("revise", () => ask("Split the difference"))
  expect(mixed.take).toBe(4)
  expect(mixed.takes[3].Temperature).toBe((first.takes[0].Temperature + third.takes[2].Temperature) / 2)
  expect(await recipe(a.id)).toEqual(before[0])
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeEnabled()
  expect(await recipe(a.id)).not.toEqual(before[0])
  const failed = page.waitForResponse(
    (r) => r.url().endsWith(api + "/adjust") && r.request().postDataJSON().action === "reopenVersions",
  )
  await compare.click()
  expect((await failed).status()).toBe(409)
  await expect(chat.getByRole("alert")).toContainText("photo changed")
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await btn("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await Promise.all([recipe(a.id), recipe(b.id)])).toEqual(before)
})

test("A project chat restores its assistant, versioned profile, examples and guidance together", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited gallery")
  test.setTimeout(90000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const summary = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const [photo, ...others] = summary.frames.filter(
    (f: { edited: boolean; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const examples = others.slice(0, 2)
  expect(examples.length).toBeGreaterThan(0)
  const recipe = async () =>
    (await (await page.request.get("/engine/frames/" + photo.id)).json()).prediction.sliders
  const before = await recipe()
  await page.goto("/shoots/" + sid + "/edit/" + photo.id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const shelf = page.getByTestId("studio-conversations")
  const action = (name: string) => shelf.getByRole("button", { name, exact: true })
  const input = chat.getByLabel("Message Studio")
  const ask = async (text: string) => {
    await input.fill(text)
    await expect(btn("Send message")).toBeEnabled()
    await input.press("Enter")
  }
  const name = shelf.getByLabel("Name", { exact: true })
  const profile = "Afternoon glow",
    agent = "Daylight portraits",
    project = "Garden ceremony",
    title = "Family portraits"
  await ask("Make this a little brighter and warmer")
  await expect(btn("Save as profile")).toBeVisible()
  await ask("Make this a profile called " + profile)
  await btn("Save profile").click()
  await expect(chat.getByText("Saved " + profile + " on this Mac")).toBeVisible()
  await page.reload()
  await ask("Create an assistant called " + agent + ". Protect highlights. Soft skin.")
  await expect(name).toHaveValue(agent)
  await shelf.getByLabel("Editing profile").selectOption({ label: profile + " · v1" })
  await shelf.getByLabel("Editing help").selectOption("quiet")
  await action("Create & start chat").click()
  await expect(btn("Preview look")).toBeEnabled()
  await btn("Conversation history").click()
  await action("Projects").click()
  await action("New project").click()
  await name.fill(project)
  await shelf.getByLabel("Assistant", { exact: true }).selectOption({ label: agent })
  await shelf.getByLabel("Instructions").fill("Lift shadows. Show the histogram.")
  for (const f of examples) await action("Choose " + f.filename).click()
  await action("Create & start chat").click()
  await expect(btn("Match example 1")).toBeEnabled()
  await btn("Chat settings").click()
  await name.fill(title)
  await action("Save changes").click()
  const preview = async () => {
    await ask("Preview my look")
    await expect(btn("Apply to 1 photo")).toBeEnabled({ timeout: 20000 })
    await expect(chat.getByRole("region", { name: "Proposed histogram" })).toBeVisible()
    await expect(chat.getByText(profile + " · v1 · 100%").last()).toBeVisible()
    expect(await recipe()).toEqual(before)
  }
  await preview()
  await btn("New conversation").click()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await page.reload()
  await btn("Conversation history").click()
  await shelf.getByLabel("Search history").fill(title)
  await shelf
    .getByRole("button", { name: new RegExp("^" + title) })
    .first()
    .click()
  await expect(shelf).toHaveCount(0)
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await expect(btn("Edit chat setup")).toContainText(agent)
  await expect(btn("Edit chat setup")).toContainText(profile + " · v1")
  for (const i of examples.keys()) await expect(btn("Match example " + (i + 1))).toBeEnabled()
  await btn("Chat settings").click()
  await expect(shelf.getByLabel("Project", { exact: true }).locator("option:checked")).toHaveText(project)
  await expect(shelf.getByLabel("Editing profile").locator("option:checked")).toContainText(profile + " · v1")
  await action("Cancel").click()
  await preview()
})

test("Try a saved version on a different selection without writing the source or approving a stale render", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs an isolated edited library")
  test.setTimeout(100000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(route + "/summary")).json()
  const [a, b] = frames.filter(
    (f: { edited: boolean; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const settings = async () =>
    Promise.all(
      [a, b].map(
        async (f) => (await (await page.request.get("/engine/frames/" + f.id)).json()).prediction.sliders,
      ),
    )
  const before = await settings()
  const post = async (action: string, data: object) => {
    const r = await page.request.post("/engine/studio/conversations", {
      data: { shoot: sid, action, ...data },
    })
    expect(r.ok(), (await r.text()).slice(0, 130)).toBeTruthy()
    return r.json()
  }
  const title = "Late garden",
    dest = "Garden family"
  const selection = { ids: [a.id, b.id], count: 2, part: "all", held: ["Shadows2012"] }
  const recipe = [
    { Exposure2012: 0.1, Temperature: 180 },
    { Exposure2012: 0.28, Temperature: 120 },
    { Temperature: 250 },
  ]
  const first = {
    role: "studio",
    frame: a.id,
    changes: recipe[1],
    text: "Preview",
    versions: {
      take: 2,
      takes: recipe,
      held: ["Texture"],
      base: "c".repeat(64),
      prints: ["a", "b", "c"].map((x) => x.repeat(64)),
    },
  }
  const chosen = { role: "studio", text: "Chosen photos", frame: b.id, selection }
  const create = (title: string, instructions: string, events: object[]) =>
    post("save", {
      id: crypto.randomUUID().replaceAll("-", ""),
      kind: "chat",
      title,
      version: 0,
      events,
      setup: { level: "", instructions, examples: [], profile: "", project: "", agent: "" },
    })
  const source = await create(title, "Keep highlights.", [{ role: "user", text: "Private comment" }, first])
  const receiver = await create(dest, "Keep contrast.", [chosen])
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const modal = page.getByTestId("studio-borrow")
  const action = (name: string) => modal.getByRole("button", { name, exact: true })
  const ask = async (text: string) => {
    const composer = chat.getByLabel("Message Studio")
    await composer.fill(text)
    await expect(btn("Send message")).toBeEnabled()
    await composer.press("Enter")
  }
  const enter = async (title: string) => {
    await page.goto("/shoots/" + sid + "/edit/" + b.id + "?studio=full")
    await btn("Conversation history").click()
    await page
      .getByTestId("studio-conversations")
      .getByRole("button", { name: new RegExp("^" + title) })
      .first()
      .click()
    await btn("Review saved selection of 2 photos").click()
    await expect(chat.getByRole("region", { name: "Review saved selection" })).toBeVisible()
  }
  await enter(dest)
  // The covered editor's filmstrip must not request a queue of RAW renders.
  const lazy = page.getByTestId("filmstrip-frame").locator('img[loading="lazy"]').first()
  await expect(lazy).toHaveCSS("display", "none")
  const actions: string[] = []
  let release!: () => void, started!: () => void, delivered!: () => void
  const held = new Promise<void>((resolve) => (release = resolve))
  const pending = new Promise<void>((resolve) => (started = resolve))
  const late = new Promise<void>((resolve) => (delivered = resolve))
  let intercept = true
  let busyOnce = true
  await page.route("**" + route + "/adjust", async (r) => {
    const body = r.request().postDataJSON()
    actions.push(body.action)
    if (body.action === "tryAssistant" && intercept) {
      intercept = false
      const response = await r.fetch()
      started()
      await held
      await r.fulfill({ response }).catch(() => {})
      delivered()
    } else if (body.action === "tryAssistant" && busyOnce) {
      busyOnce = false
      await r.fulfill({ status: 409, json: { detail: "Preview busy. Try again in a moment." } })
    } else await r.continue()
  })
  await ask("Try version 2 from the Late garden chat on my selection")
  await expect(action("Try version 2")).toHaveAttribute("aria-pressed", "true")
  await pending
  await expect(action("Preview 1 photo")).toBeDisabled()
  await expect(modal).toContainText("The source photo stays unchanged")
  await expect(modal).not.toContainText("Private comment")
  await action("Match only the light").click()
  release()
  await late
  await expect(action("Preview 1 photo")).toBeEnabled()
  expect(busyOnce).toBe(false)
  await expect(modal.getByRole("img", { name: "Version 2 on " + b.filename })).toBeVisible()
  await modal.getByLabel("Compare with").selectOption("1")
  const slider = modal.getByRole("slider", { name: "Move comparison" })
  await slider.press("ArrowLeft")
  await expect(slider).toHaveValue("49")
  await action("Try version 1").click()
  await expect(modal.getByLabel("Compare with")).toHaveValue("2")
  await action("Match only the light").click()
  await action("Try version 3").click()
  await expect(modal.getByRole("alert")).toContainText("protected")
  await expect(action("Preview 1 photo")).toBeDisabled()
  await action("Try version 2").click()
  await expect(modal.getByLabel("Compare with")).toHaveValue("-1")
  await expect(action("Preview 1 photo")).toBeEnabled()
  const visible = await modal.getByRole("img", { name: "Version 2 on " + b.filename }).getAttribute("src")
  expect(actions.every((a) => a === "tryAssistant")).toBeTruthy()
  const ready = page.waitForResponse(
    (r) => r.url().endsWith(route + "/adjust") && r.request().postDataJSON().action === "preview",
  )
  await action("Preview 1 photo").click()
  const response = await ready,
    proof = await response.json(),
    request = response.request().postDataJSON()
  expect(request.group).toEqual([b.id])
  expect(request.frame).toBe(b.id)
  expect(request.changes).toEqual({ Exposure2012: 0.28 })
  expect(request.preserve).toEqual(
    expect.arrayContaining(["Temperature", "Texture", "Contrast2012", "Shadows2012", "Highlights2012"]),
  )
  expect(proof.sample).toBe(b.id)
  expect(visible).toBe("data:image/jpeg;base64," + proof.proof)
  await expect(btn("Apply to 1 photo")).toBeEnabled()
  await expect(btn("Chat settings")).toContainText(dest)
  expect(await settings()).toEqual(before)
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeEnabled()
  const after = await settings()
  expect(after[0]).toEqual(before[0])
  expect(after[1]).not.toEqual(before[1])
  await btn("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await settings()).toEqual(before)
  await btn("New conversation").click()
  const opened = await post("open", { id: receiver.id })
  expect(JSON.stringify(opened.events)).not.toMatch(/Private comment|data:image|token|base64/)
  expect(opened.events.filter((e: { selection?: object }) => e.selection).at(-1).selection.ids).toEqual([
    b.id,
  ])
  expect((await post("open", { id: source.id })).version).toBe(source.version)
  await ask("Compare versions one and two from the Late garden chat on this photo")
  await expect(modal.getByLabel("Compare with")).toHaveValue("1")
  await expect(action("Try version 2")).toHaveAttribute("aria-pressed", "true")
  await expect(modal.getByRole("slider", { name: "Move comparison" })).toBeVisible()
  await action("Close saved looks").click()
  await expect(btn("Apply to 1 photo")).toHaveCount(0)
  await ask("Use version 8 from the Late garden chat on this photo")
  await expect(modal.getByRole("alert")).toContainText("from 1 to 3")
  await expect(action("Preview 1 photo")).toBeDisabled()
  await action("Try version 1").click()
  await expect(action("Preview 1 photo")).toBeEnabled()
  await post("record", { id: source.id, version: source.version, events: [first, chosen] })
  await action("Preview 1 photo").click()
  await expect(modal.getByRole("alert")).toContainText("changed")
  await action("Close saved looks").click()
  await enter(title)
  await ask("Compare versions 1 and 2 on these photos")
  await expect(modal.getByLabel("Compare with")).toHaveValue("1")
  await expect(modal.getByRole("slider", { name: "Move comparison" })).toBeVisible()
  await expect(action("Try version 2")).toHaveAttribute("aria-pressed", "true")
  await action("Preview 1 photo").click()
  await expect(btn("Apply to 1 photo")).toBeEnabled()
  await btn("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeEnabled()
  await btn("Undo").click()
  await expect(chat.getByText(/Restored 1 photo/)).toBeVisible()
  expect(await settings()).toEqual(before)
  await btn("Minimize chat").click()
  await expect(lazy).toBeVisible()
  await expect.poll(() => lazy.evaluate((img) => (img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0)
})

test("Choose a version per photo rechecks the saved chat, skips safely and undoes the exact mix", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  test.setTimeout(100000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(route + "/summary")).json()
  // The disposable public fixture marks the second burst frame as a reject.
  // Temporarily include it so there is one source and two distinct destinations.
  const [a, b, c] = frames.filter((f: { edited: number; misfire: boolean }) => f.edited && !f.misfire)
  const flags = [a, b, c].filter((f) => f.pick === -1)
  const flag = async (pick: number) => {
    for (const f of flags)
      expect(
        (await page.request.post("/engine/frames/" + f.id + "/flag", { data: { pick } })).ok(),
      ).toBeTruthy()
  }
  try {
    await flag(1)
    const settings = () =>
      Promise.all(
        [a, b, c].map(
          async (f) => (await (await page.request.get("/engine/frames/" + f.id)).json()).prediction.sliders,
        ),
      )
    const before = await settings()
    const post = async (action: string, data: object) => {
      const r = await page.request.post("/engine/studio/conversations", {
        data: { shoot: sid, action, ...data },
      })
      expect(r.ok(), (await r.text()).slice(0, 130)).toBeTruthy()
      return r.json()
    }
    const create = (title: string, events: object[]) =>
      post("save", {
        id: crypto.randomUUID().replaceAll("-", ""),
        kind: "chat",
        title,
        version: 0,
        events,
        setup: {
          level: "",
          instructions: "Keep contrast.",
          examples: [],
          profile: "",
          project: "",
          agent: "",
        },
      })
    const moves = [{ Exposure2012: 0.1 }, { Contrast2012: 5 }, { Exposure2012: 0.25 }]
    const turn = {
      role: "studio",
      frame: a.id,
      changes: moves[0],
      text: "Preview",
      versions: {
        take: 1,
        takes: moves,
        held: ["Temperature"],
        base: "a".repeat(64),
        prints: ["b", "c", "d"].map((x) => x.repeat(64)),
      },
    }
    const source = await create("Evening study", [turn])
    const chat = page.getByRole("dialog", { name: "Studio chat" })
    const btn = (name: string) => chat.getByRole("button", { name, exact: true })
    const dialog = page.getByTestId("studio-borrow")
    const sheet = page.getByTestId("studio-proofs")
    const act = (name: string) => sheet.getByRole("button", { name, exact: true })
    const commits: string[] = []
    page.on("request", (r) => {
      if (r.url().endsWith(route + "/adjust") && r.postDataJSON().action.startsWith("apply"))
        commits.push(r.postDataJSON().action)
    })
    const ask = async (q: string) => {
      const input = chat.getByLabel("Message Studio")
      await input.fill(q)
      await expect(btn("Send message")).toBeEnabled()
      await input.press("Enter")
    }
    const open = async (title: string, byPhoto: boolean) => {
      await create(title, [
        {
          role: "studio",
          text: "Selection",
          frame: b.id,
          selection: { ids: [a.id, b.id, c.id], count: 3, part: "all", held: [] },
        },
      ])
      await page.goto("/shoots/" + sid + "/edit/" + b.id + "?studio=full")
      await btn("Conversation history").click()
      await page
        .getByTestId("studio-conversations")
        .getByRole("button", { name: new RegExp("^" + title) })
        .first()
        .click()
      await btn("Review saved selection of 3 photos").click()
      await expect(chat.getByRole("region", { name: "Review saved selection" })).toBeVisible()
      await ask("Try version one from the Evening study chat on my selection")
      await dialog
        .getByRole("button", { name: byPhoto ? "Choose a version per photo" : "Preview 2 photos" })
        .click()
      if (!byPhoto) {
        await expect(btn("Apply to 2 photos")).toBeEnabled()
        await ask("Let me choose a version for each photo")
      }
      await expect(sheet.getByText(/2 of 2 previews checked/)).toBeVisible({ timeout: 18000 })
      await expect(act("Compare " + a.filename)).toHaveCount(0)
    }
    await open("Photo choices", true)
    await act("Compare " + b.filename).click()
    await expect(act("Preview version 2")).toHaveCount(0)
    await act("Skip photo").click()
    await act("Grid").click()
    await act("Skipped 1").click()
    await expect(act("Compare " + c.filename)).toHaveCount(0)
    await act("Include " + b.filename).click()
    await act("Compare " + b.filename).click()
    await page.keyboard.press("3")
    await expect(act("Preview version 3")).toHaveAttribute("aria-pressed", "true")
    await expect(act("Include " + b.filename)).toHaveAttribute("aria-pressed", "false")
    await expect(sheet.getByRole("img", { name: "Batch edit " + b.filename })).toBeVisible()
    // Hold the first comparison. A late failure must not replace the
    // newly loaded Before pair, change the chosen recipe or move the loupe.
    let signal!: () => void, release!: () => void
    const held = new Promise<void>((ok) => {
      signal = ok
    })
    const ready = new Promise<void>((ok) => {
      release = ok
    })
    await page.route("**" + route + "/adjust", async (r) => {
      const data = r.request().postDataJSON()
      if (data.action === "proofDetail" && data.batch) {
        signal()
        await ready
        await r.fulfill({ status: 409, json: { detail: "This comparison changed." } })
      } else await r.continue()
    })
    const pair = sheet.locator(".sp-pair")
    await act("Zoom all previews · After " + b.filename).press("Enter")
    await held
    await act("Before").click()
    await expect(sheet.getByRole("img", { name: "Before " + b.filename })).toBeVisible()
    await expect(pair).toHaveAttribute("data-detail", "large")
    release()
    const fit = act("Fit all previews · After " + b.filename)
    await fit.press("ArrowRight")
    await expect(pair.locator('[data-zoom="3"]')).toHaveCount(2)
    const transforms = await pair
      .locator("img")
      .evaluateAll((images) => images.map((img) => (img as HTMLImageElement).style.transform))
    expect(transforms[0]).toContain("scale(3)")
    expect(transforms[1]).toEqual(transforms[0])
    await fit.press("Enter")
    await expect(pair.locator("[data-zoom]")).toHaveCount(0)
    await expect(act("Preview version 3")).toHaveAttribute("aria-pressed", "true")
    await page.unroute("**" + route + "/adjust")
    const box = sheet.getByLabel("Adjust just this photo")
    await box.fill("Contrast +5")
    await box.press("Enter")
    await expect(sheet.getByText(/adjustment is protected/)).toBeVisible()
    await box.fill("Version three and exposure +0.05")
    await box.press("Enter")
    await expect(sheet.getByText("Version 3 · Fine-tuned")).toBeVisible()
    await act("Include " + b.filename).click()
    await act("Grid").click()
    await act("Compare " + c.filename).click()
    await act("Skip photo").click()
    await expect(act("Save for later")).toBeEnabled()
    await page.keyboard.press("Meta+s")
    await act("Keep reviewing").click()
    await expect(act("Include " + b.filename)).toHaveAttribute("aria-pressed", "true")
    await act("Close").click()
    await page.route("**" + route + "/adjust", (r) =>
      r.fulfill({ status: 409, json: { detail: "Saving interrupted. Try again." } }), { times: 1 })
    await act("Save and close").click()
    await expect(sheet.getByRole("alert")).toContainText("Saving interrupted")
    await expect(act("Save and close")).toBeEnabled()
    await act("Save and close").click()
    await expect(btn("Resume review")).toBeEnabled()
    await expect(btn("Apply to 2 photos")).toHaveCount(0)
    expect(commits).toEqual([])
    await page.reload()
    await btn("Conversation history").click()
    const shelf = page.getByTestId("studio-conversations")
    await shelf.getByRole("button", { name: /^Photo choices.*Review saved/ }).first().click()
    await expect(btn("Resume review")).toBeEnabled()
    await btn("Clear saved review").click()
    await btn("Cancel").click()
    await ask("Please resume my review")
    await expect(act("Include saved (1)")).toBeEnabled({ timeout: 18000 })
    await act("Close").click()
    await btn("New conversation").click()
    await expect(btn("Resume review")).toHaveCount(0)
    await ask("Pick up where I left off")
    await shelf.getByRole("button", { name: "Resume review in Photo choices" }).click()
    await expect(act("Include saved (1)")).toBeEnabled({ timeout: 18000 })
    await expect(act("Review selection")).toBeDisabled()
    await expect(act("Include " + b.filename)).toHaveAttribute("aria-pressed", "false")
    await expect(act("Skipped 1")).toBeVisible()
    await act("Compare " + b.filename).click()
    await expect(act("Preview version 3")).toHaveAttribute("aria-pressed", "true")
    await expect(sheet.getByRole("img", { name: "Batch edit " + b.filename })).toBeVisible()
    await act("Grid").click()
    await act("Include saved (1)").click()
    await expect(act("Include unflagged (0)")).toBeDisabled()
    await expect(act("Include " + c.filename)).toHaveAttribute("aria-pressed", "false")
    await act("Include " + c.filename).click()
    await act("Review 2 photos").click()
    await expect(sheet.getByText("Version 1 × 1 · Version 3 × 1")).toBeVisible()
    expect(await settings()).toEqual(before)
    await act("Apply to 2 photos").click()
    await expect(btn("Undo")).toBeEnabled()
    await expect(btn("Resume review")).toHaveCount(0)
    const after = await settings()
    await btn("Undo").click()
    await expect(chat.getByText(/Restored.*2 photos/)).toBeVisible()
    expect(await settings()).toEqual(before)
    expect(after[0]).toEqual(before[0])
    for (const i of [1, 2]) {
      const exposure = (row: { name: string }) => row.name === "Exposure2012"
      const rest = (row: { name: string }) => !exposure(row)
      expect(after[i].filter(rest)).toEqual(before[i].filter(rest))
      expect(after[i].find(exposure).value - before[i].find(exposure).value).toBeCloseTo(
        i === 1 ? 0.3 : 0.1,
        1,
      )
    }
    await open("Another evening", false)
    await act("Include " + b.filename).click()
    await act("Compare " + b.filename).click()
    await page.route(
      "**" + route + "/adjust",
      async (r) => {
        const response = await r.fetch()
        const data = await response.json()
        await r.fulfill({ response, json: { ...data, proposed: "not-an-image" } })
      },
      { times: 1 },
    )
    await act("Preview version 3").click()
    await expect(sheet.getByText(/This photo was left out/)).toBeVisible()
    await expect(act("Review selection")).toBeDisabled()
    await act("Retry").click()
    await expect(act("Include " + b.filename)).toHaveAttribute("aria-pressed", "false")
    await act("Include " + c.filename).click()
    await act("Review 1 photo").click()
    await post("record", {
      id: source.id,
      version: source.version,
      events: [turn, { role: "user", text: "Changed source" }],
    })
    await act("Apply to 1 photo").click()
    await expect(sheet.getByRole("alert")).toContainText("No edits were applied")
    expect(commits).toEqual(["applyChecked"])
    expect(await settings()).toEqual(before)
  } finally {
    await flag(-1)
  }
})

test("Brightness conditions review the ranked photos locally and only change the included frame", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  test.setTimeout(75000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(route + "/summary")).json()
  const available = frames.filter(
    (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const settings = () =>
    Promise.all(
      frames.map(
        async (f: { id: string }) =>
          (await (await page.request.get("/engine/frames/" + f.id)).json()).prediction?.sliders,
      ),
    )
  const before = await settings()
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const sheet = page.getByTestId("studio-proofs")
  const btn = (name: string) => chat.getByRole("button", { name, exact: true })
  const act = (name: string) => sheet.getByRole("button", { name, exact: true })
  const asks: string[] = []
  const writes: string[] = []
  page.on("request", (r) => {
    if (r.method() !== "POST") return
    if (r.url().endsWith(route + "/tone")) asks.push(r.postDataJSON().prompt)
    if (r.url().endsWith(route + "/adjust")) writes.push(r.postDataJSON().action)
    if (r.url().endsWith("/studio/plan")) expect(r.postDataJSON().consent).toBeUndefined()
  })
  await page.goto("/shoots/" + sid + "/edit/" + available[0].id + "?studio=full")
  const input = chat.getByLabel("Message Studio")
  async function ask(query: string) {
    await input.fill(query)
    await expect(btn("Send message")).toBeEnabled()
    await input.press("Enter")
  }
  await ask("Brighten the dark photos except the ceremony")
  await expect(chat.getByText(/Which photos and what change/)).toBeVisible()
  await ask("Lift shadows on the darkest 2 photos in my selection")
  await expect(chat.getByText(/Choose the photos to check first/)).toBeVisible()
  expect(asks).toEqual([])
  expect(writes).toEqual([])
  const prompt = "Brighten the 2 darkest photos in my shoot by +0.22 EV"
  await ask(prompt)
  await expect(sheet).toBeVisible({ timeout: 20000 })
  const delta = sheet.locator("figcaption small")
  await expect(delta).toHaveCount(2, { timeout: 20000 })
  for (const value of await delta.allTextContents())
    expect(Math.abs(parseFloat(value) - 0.22)).toBeLessThan(0.006)
  expect(asks).toEqual([prompt])
  await sheet.getByText("Why these photos?").click()
  await expect(sheet.getByText(/Ranked by average brightness/)).toBeVisible()
  await act("Before").click()
  const levels = await sheet.getByText(/average brightness$/).allTextContents()
  expect(levels).toHaveLength(2)
  expect(parseFloat(levels[0])).toBeLessThanOrEqual(parseFloat(levels[1]))
  await act("After").click()
  expect(writes).toEqual(["checkProof", "checkProof"])
  await expect(act("Review selection")).toBeDisabled()
  expect(await settings()).toEqual(before)
  await act("Close").click()
  const reopen = btn("Compare 2 photos")
  await expect(reopen.locator("img")).toBeVisible()
  await reopen.click()
  await expect(delta).toHaveCount(2, { timeout: 15000 })
  await act("Close").click()
  await btn("Half as much").click()
  await expect(delta).toHaveCount(2, { timeout: 15000 })
  const reduced = await delta.allTextContents()
  for (const value of reduced) expect(Math.abs(parseFloat(value) - 0.11)).toBeLessThan(0.006)
  await act("Close").click()
  await expect(chat.getByText(/Same 2 photos, half the adjustment/)).toBeVisible()
  await ask("Just the darkest one")
  await expect(delta).toHaveCount(1, { timeout: 15000 })
  expect(asks).toEqual([prompt])
  const name = await sheet.locator("figure strong").first().textContent()
  const target = available.find((f: { filename: string }) => f.filename === name)
  const amount = parseFloat(await delta.first().innerText())
  await act("Include " + target.filename).click()
  await act("Review 1 photo").click()
  await expect(sheet.locator("figure")).toHaveCount(1)
  await act("Apply to 1 photo").click()
  await expect(btn("Undo")).toBeEnabled()
  const updated = await settings()
  frames.forEach((f: { id: string }, i: number) => {
    if (f.id === target.id) {
      const ev = (rows: { name: string; value: number }[]) =>
        rows.find((s) => s.name === "Exposure2012")!.value
      expect(ev(updated[i]) - ev(before[i])).toBeCloseTo(amount, 3)
    } else expect(updated[i]).toEqual(before[i])
  })
  await btn("Undo").click()
  await expect.poll(settings).toEqual(before)
  expect(writes).toEqual([...Array(7).fill("checkProof"), "applyChecked", "undo"])
})

test("Face brushes follow the previous measured set, never default a person or switch to sliders", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  test.setTimeout(70000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const { frames } = await (await page.request.get(route + "/summary")).json()
  const available = frames.filter(
    (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
  )
  const pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
  const scans: Record<string, unknown>[] = [],
    applies: unknown[] = []
  let group: string[] = []
  let bad = false
  const checks = () =>
    group.map((id) => ({
      id,
      kind: "shade",
      reason: "backlight",
      faces: 2,
      editable: true,
      source: "edit",
      reading: { median: 32 },
    }))
  await page.route("**/engine/jobs/people-test", (r) =>
    r.fulfill({
      json: {
        status: "done",
        result: {
          scope: "group",
          mode: "shade",
          care: bad ? undefined : "face",
          checks: checks(),
          total: group.length,
          read: group.length,
          measured: group.length,
        },
      },
    }),
  )
  await page.route("**" + route + "/lighting", (r) => {
    const b = r.request().postDataJSON()
    if (b.action === "scan") {
      scans.push(b)
      return r.fulfill({ json: { job_id: "people-test" } })
    }
    if (b.action === "applyLights") {
      applies.push(b)
      return r.fulfill({ status: 409, json: { detail: "The light changed. Review again." } })
    }
    expect(b.action).toBe("lightOption")
    const face = b.face ?? "left"
    return r.fulfill({
      json: {
        ...checks()[b.index],
        index: b.index,
        face,
        name: "Photo " + b.index,
        current: pixel,
        crop: pixel,
        areas: ["left", "right"].map((key) => ({
          key,
          crop: pixel,
          preview: pixel,
          before: 32,
          after: key === face ? 42 : 32,
        })),
        ticket: "preview-" + b.index + "-" + face,
        trial: {
          control: "faceFill",
          mask: pixel,
          effective: 0.5,
          spill: 0,
          image: pixel,
          crop: pixel,
          after: { median: 42 },
          otherShift: 0,
          preferred: true,
        },
      },
    })
  })
  const network: string[] = []
  page.on("request", (r) => {
    if (r.url().endsWith("/studio/plan") && r.postDataJSON().consent) network.push("online")
    if (r.url().endsWith(route + "/adjust")) network.push(r.postDataJSON().action)
  })
  await page.goto("/shoots/" + sid + "/edit/" + available[0].id + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const ask = async (q: string) => {
    const input = chat.getByLabel("Message Studio")
    await input.fill(q)
    await expect(chat.getByRole("button", { name: "Send message" })).toBeEnabled()
    await input.press("Enter")
  }
  await ask("Brighten just the faces in these photos")
  await expect(chat.getByText(/Choose the photos to check first/)).toBeVisible()
  await ask("Fix both faces in this photo")
  await expect(chat.getByText(/one shadowed face per photo/)).toBeVisible()
  expect(scans).toHaveLength(0)
  await ask("Brighten the 2 darkest photos in my shoot by +0.22 EV")
  const sheet = page.getByTestId("studio-proofs")
  await expect(sheet.locator("figure strong")).toHaveCount(2, { timeout: 18000 })
  group = (await sheet.locator("figure strong").allTextContents()).map(
    (n) => available.find((f: { filename: string }) => f.filename === n).id,
  )
  await sheet.getByRole("button", { name: "Close", exact: true }).click()
  await ask("Just lift the faces in those, leave the sky alone")
  const grid = page.getByTestId("studio-light-set")
  const ctl = (name: string) => grid.getByRole("button", { name, exact: true })
  await expect(ctl("Choose face in Photo 1")).toBeVisible()
  const expected = { action: "scan", scope: "group", group, care: "face", faces: "shade" }
  expect(scans).toEqual([expected])
  await ctl("Brush").click()
  await expect(grid.getByAltText(/^Brush on Photo/)).toHaveCount(2)
  await ctl("Current").click()
  await expect(grid.getByAltText(/^Brush on Photo/)).toHaveCount(0)
  await ctl("Chat").click()
  bad = true
  const reopen = chat.getByRole("button", { name: "Check faces again" })
  await reopen.click()
  await expect(page.getByText("These photos changed. Ask for a fresh face check.")).toBeVisible()
  await page.getByRole("dialog", { name: "Light on faces" }).getByRole("button", { name: "Close" }).click()
  bad = false
  await reopen.click()
  await expect(ctl("Choose face in Photo 0")).toBeVisible()
  expect(scans).toEqual([expected, expected, expected])
  await page.keyboard.press("1")
  await expect(ctl("Include Photo 0")).toBeDisabled()
  await ctl("Check face 1").click()
  await expect(ctl("Include Photo 0")).toBeEnabled()
  await ctl("Include Photo 0").click()
  await ctl("Check face 2").click()
  await expect(ctl("Include Photo 0")).toHaveAttribute("aria-pressed", "false")
  await ctl("Include Photo 0").click()
  await ctl("Grid").click()
  await ctl("Choose face in Photo 1").click()
  await expect(ctl("Include Photo 1")).toBeDisabled()
  await ctl("Grid").click()
  await ctl("Review 1 photo").click()
  await expect(ctl("Compare Photo 1")).toBeHidden()
  expect(applies).toHaveLength(0)
  await ctl("Apply to 1 photo").click()
  await expect(grid.getByText(/The light changed/)).toBeVisible()
  expect(applies).toEqual([
    {
      action: "applyLights",
      job: "people-test",
      selected: [{ index: 0, ticket: "preview-0-right", face: "right" }],
      confirm: true,
    },
  ])
  await expect(ctl("Apply to 1 photo")).toHaveCount(0)
  expect(network.filter(action => action !== "checkProof")).toEqual([])
})

test("Gentler face light follows the last brush, forgets replaced strengths and stops on conflicts", async ({
  page,
}) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  test.setTimeout(70000)
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const route = "/engine/studio/" + sid
  const data = await (await page.request.get(route + "/summary")).json()
  const frames = data.frames
    .filter(
      (f: { edited: number; pick: number; misfire: boolean }) => f.edited && f.pick !== -1 && !f.misfire,
    )
    .slice(0, 2)
  expect(frames).toHaveLength(2)
  const ids = frames.map((f: { id: string }) => f.id)
  const pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
  let undo = { token: "prior", count: 2, brushFrames: ids }
  const applies: unknown[] = [],
    network: string[] = []
  let wrong = true,
    broken = true
  await page.route("**" + route + "/summary", (r) => r.fulfill({ json: { ...data, undo } }))
  await page.route("**" + route + "/lighting", (r) => {
    const b = r.request().postDataJSON()
    if (b.action === "brushPreview") {
      const frame = wrong ? ids[1] : b.frame
      const detail = !wrong && broken ? "broken" : pixel
      if (!wrong) broken = false
      wrong = false
      return r.fulfill({
        json: {
          frame,
          amount: b.amount,
          old: 0.5,
          new: b.amount === "half" ? 0.18 : 0.32,
          current: pixel,
          preview: pixel,
          detail,
          afterDetail: pixel,
          mask: pixel,
          ticket: b.amount + "-" + frame,
        },
      })
    }
    applies.push(b)
    if (applies.length > 1) return r.fulfill({ status: 409, json: { error: "That brush has changed." } })
    undo = { token: "revision", count: 1, brushFrames: [ids[0]] }
    return r.fulfill({ json: { token: undo.token, count: 1, frames: undo.brushFrames } })
  })
  page.on("request", (r) => {
    if (r.url().endsWith(route + "/adjust")) network.push(r.postDataJSON().action)
    if (r.url().endsWith("/studio/plan")) network.push("plan")
  })
  await page.goto("/shoots/" + sid + "/edit/" + ids[0] + "?studio=full")
  const chat = page.getByRole("dialog", { name: "Studio chat" })
  const input = chat.getByLabel("Message Studio")
  const ask = async (text: string) => {
    await input.fill(text)
    await expect(chat.getByRole("button", { name: "Send message", exact: true })).toBeEnabled()
    await input.press("Enter")
  }
  const panel = page.getByTestId("studio-brush-review")
  const ctl = (name: string) => panel.getByRole("button", { name, exact: true })
  await ask("Soften the last face brush")
  await expect(panel.getByText(/face preview changed/)).toBeVisible()
  await expect(ctl("Include")).toBeDisabled()
  await ctl("Check again").click()
  await expect(panel.getByText(/comparison didn’t load/)).toBeVisible()
  await expect(ctl("Include")).toBeDisabled()
  await ctl("Check again").click()
  await ctl("Brush").click()
  await expect(panel.getByAltText("Original brush footprint")).toHaveCount(2)
  const peek = ctl("Hold to see the current edit")
  await peek.focus()
  await page.keyboard.down("Space")
  await expect(peek).toHaveAttribute("aria-pressed", "true")
  await expect(panel.getByAltText("Current edit")).toHaveCount(2)
  await page.keyboard.up("Space")
  await expect(panel.getByAltText("Gentler preview")).toHaveCount(1)
  await ctl("Include").click()
  await expect(ctl("One step back")).toHaveAttribute("aria-pressed", "true")
  await ctl("About half").click()
  await expect(ctl("Review selection")).toBeDisabled()
  await expect(panel.getByText("+0.18 EV")).toBeVisible()
  await ctl("Include").click()
  await panel.press("ArrowRight")
  await expect(ctl("Next photo")).toBeDisabled()
  await ctl("Include").click()
  await ctl("Review 2 photos").click()
  await ctl("Remove " + frames[1].filename).click()
  await ctl("Back").click()
  await ctl("Cancel").click()
  await ctl("Keep reviewing").click()
  await ctl("Review 1 photo").click()
  expect(applies).toEqual([])
  await ctl("Apply to 1 photo").click()
  await expect(chat.getByText(/Reduced face light on 1 photo/)).toBeVisible()
  expect(applies).toEqual([
    {
      action: "applyBrushReview",
      token: "prior",
      selected: [{ frame: ids[0], ticket: "half-" + ids[0] }],
      confirm: true,
    },
  ])
  await expect(chat.getByRole("button", { name: "Less light", exact: true })).toBeVisible()
  await ask("Can you make it a little softer?")
  await expect(ctl("Include")).toHaveCount(0)
  await ctl("Apply to 1 photo").click()
  await expect(panel.getByRole("alert")).toContainText("Check the edit history")
  await expect(ctl("Apply to 1 photo")).toHaveCount(0)
  expect(applies[1]).toEqual({
    action: "applyBrushReview",
    token: "revision",
    selected: [{ frame: ids[0], ticket: "less-" + ids[0] }],
    confirm: true,
  })
  expect(network.filter((a) => a !== "checkProof")).toEqual([])
})

test("Tone down a face keeps one attached edit, refuses opposite light and confirms a person", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const root = "/engine/studio/" + sid + "/"
  const { frames } = await (await page.request.get(root + "summary")).json()
  const frame = frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+rI9sAAAAASUVORK5CYII="
  const cue = { id: frame.id, reason: "manual", kind: "bright", source: "edit", editable: true,
    reading: { median: 179 }, faces: 2 }
  const writes: unknown[] = []
  let attempt = 0
  await page.route("**/engine/jobs/softFace", r => r.fulfill({ json: { status: "done", result: {
    total: 1, care: "faceDim", mode: "bright", measured: 1, read: 1, checks: [cue], scope: "photo",
  } } }))
  await page.route("**" + root + "lighting", r => {
    const b = r.request().postDataJSON()
    if (b.action === "scan") {
      expect(b).toEqual({ action: "scan", frame: frame.id, scope: "photo", faces: "bright", care: "faceDim" })
      return r.fulfill({ json: { job_id: "softFace" } })
    }
    if (b.action === "applyLights") {
      writes.push(b)
      return r.fulfill({ json: { count: 1, frames: [frame.id], softened: true, token: "one" } })
    }
    expect(b.action).toBe("lightOption")
    const effective = ++attempt === 1 ? 0.18 : -0.14
    return r.fulfill({ json: { ...cue, index: 0, current: pixel, crop: pixel, name: "A", face: b.face ?? "first",
      ticket: "ready-" + (b.face ?? "first"), areas: ["first", "second"].map(key => ({ key, crop: pixel, preview: pixel })),
      trial: { control: "faceFill", preferred: true, mask: pixel, image: pixel, crop: attempt === 2 ? "broken" : pixel, effective, spill: 0,
        otherShift: 0, after: { median: 172 } } } })
  })
  await page.goto("/shoots/" + sid + "/edit/" + frame.id)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const input = page.getByLabel("Message Studio")
  const ask = async () => { await input.fill("Make her face a little less bright, keep the warmth"); await input.press("Enter") }
  await ask()
  const sheet = page.getByTestId("studio-light-set")
  const button = (name: string) => sheet.getByRole("button", { name, exact: true })
  await expect(sheet.getByText(/The photo changed. Check again/)).toBeVisible()
  await expect(button("Apply to this photo")).toBeDisabled()
  await button("Cancel").click()
  await ask()
  await expect(sheet.getByText(/This comparison didn’t load/)).toBeVisible()
  await expect(button("Apply to this photo")).toBeDisabled()
  await button("Retry").click()
  await expect(sheet.getByText(/Preview · Face brush -0.14 EV/)).toBeVisible()
  await expect(button("Apply to this photo")).toBeDisabled()
  await button("Check face 2").click()
  await expect(sheet.getByText(/Less light on this face/)).toBeVisible()
  await button("Face detail").click()
  await expect(sheet.getByAltText("Preview detail")).toBeVisible()
  await expect(button("Show brush")).toHaveCount(0)
  await button("Full photo").click()
  await expect(sheet.getByAltText("Lighting preview")).toBeVisible()
  const hold = button("Hold to see the current edit")
  await hold.focus()
  await page.keyboard.down("Space")
  await expect(sheet.getByText("Current · Release to preview")).toBeVisible()
  await page.keyboard.up("Space")
  await expect(hold).toHaveAttribute("aria-pressed", "false")
  await hold.hover()
  await page.mouse.down()
  await expect(hold).toHaveAttribute("aria-pressed", "true")
  await page.mouse.move(10, 10)
  await page.mouse.up()
  await expect(hold).toHaveAttribute("aria-pressed", "false")
  await button("Show brush").click()
  await expect(sheet.getByAltText("Face brush coverage")).toBeVisible()
  await button("Face detail").click()
  await expect(sheet.getByAltText("Face brush coverage")).toHaveCount(0)
  await button("Full photo").click()
  await expect(button("Show brush")).toBeVisible()
  expect(writes).toEqual([])
  await button("Apply to this photo").click()
  await expect(page.getByText(/Toned down face brightness on 1 photo/)).toBeVisible()
  expect(writes).toEqual([{ action: "applyLights", job: "softFace", confirm: true,
    selected: [{ index: 0, ticket: "ready-second", face: "second" }] }])
})

test("Tone down bright faces scans edited photos through the offline planner without writing", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const root = "/engine/studio/" + sid + "/"
  const { frames } = await (await page.request.get(root + "summary")).json()
  const frame = frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const calls: unknown[] = []
  page.on("request", r => {
    if (r.url().endsWith("/studio/plan") && r.postDataJSON().consent) calls.push("online")
    if (r.url().endsWith(root + "lighting") || r.url().endsWith(root + "adjust")) calls.push(r.postDataJSON())
  })
  await page.goto("/shoots/" + sid + "/edit/" + frame.id)
  await page.getByRole("button", { name: "Ask Studio", exact: true }).click()
  const input = page.getByLabel("Message Studio")
  await input.fill("Tone down bright faces in my edited photos")
  await input.press("Enter")
  const panel = page.getByRole("dialog", { name: "Light on faces" })
  await expect(panel.getByText("No photos changed.")).toBeVisible()
  await expect(panel.getByText(/with faces measured/)).toBeVisible()
  await expect(panel.getByRole("alert")).toHaveCount(0)
  await panel.getByRole("button", { name: "Close", exact: true }).click()
  expect(calls).toEqual([{ action: "scan", scope: "edited", faces: "bright", care: "faceDim" }])
})

test("Planned XMP needs an explicit render and keeps the attached edit and face controls local", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated edited sample")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const one = frames.find((f: { pick: number; edited: number }) => f.pick !== -1 && f.edited)
  const calls: string[] = []
  let image = "", version = "", tries = 0
  await page.route("**/engine/studio/" + sid + "/balance", async r => {
    const data = r.request().postDataJSON()
    calls.push(data.action)
    expect(data.frame).toBe(one.id)
    if (data.action === "openXmp") {
      expect(Object.keys(data).sort()).toEqual(["action","frame"])
      const obj = await (await r.fetch({ method: "POST", postData: { frame: one.id, action: "open" } })).json()
      image = obj.image
      version = obj.version
      return r.fulfill({ json: { plan: "planned", image, version } })
    }
    if(data.action==="matchXmpLight"){
      expect(data).toEqual({action:"matchXmpLight",version,frame:one.id,key:"compare-light",confirm:true})
      return r.fulfill({json:{
        adobe:image,frame:one.id,light:{gap:4.6,shift:0,detected:2,trimmed:false,faces:[-3,1]},
        areas:[{studio:image,adobe:image,before:178,after:175},{studio:image,adobe:image,before:148,after:149}],
        ticket:"previewed",curve:[0,2,3,8,10,9,5,2,0],colorBefore:5,colorAfter:5.2,
      }})
    }
    expect(data).toEqual({action:"compareXmp",version,frame:one.id,plan:"planned",confirm:true})
    tries++
    if (tries === 1) return r.fulfill({json:{adobe:"broken",areas:[]}})
    if (tries === 3) return r.fulfill({json:{adobe:image,areas:[]}})
    if (tries === 4) return r.fulfill({json:{
      adobe:image, lightKey:"unexpected", light:{gap:35,shift:-33,detected:1,trimmed:false,faces:[-21],measurementOnly:true},
      areas:[{studio:image,adobe:image,before:170,after:149}],
    }})
    return r.fulfill({json:{
      adobe:image, lightKey:"compare-light", light:{gap:17.1, shift:-0.5,detected:2,trimmed:false,faces:[-27,6]},
      areas:[{studio:image,adobe:image,before:178,after:151},{studio:image,adobe:image,before:148,after:154}],
    }})
  })
  await page.goto("/shoots/" + sid + "/edit/" + one.id + "?studio=full")
  await expect(page.getByRole("region", { name: "Studio workspace" }).getByLabel("Brightness", { exact: true })).toBeVisible()
  const input = page.getByRole("dialog", { name: "Studio chat" }).getByLabel("Message Studio")
  const dlg = page.getByTestId("studio-xmp-proof")
  const button = (name: string) => dlg.getByRole("button", { name, exact: true })
  const ask = async (question: string) => {
    await input.fill(question)
    await input.press("Enter")
    await expect(button("Compare in Photoshop")).toBeVisible({ timeout: 14000 })
  }
  await ask("How will this look in Lightroom?")
  expect(calls).toEqual(["openXmp"])
  await expect(dlg.getByRole("checkbox")).toHaveCount(0)
  await button("Close").click()
  await ask("Preview this XMP")
  await button("Compare in Photoshop").click()
  await expect(dlg.getByRole("alert")).toContainText("didn’t load")
  await expect(button("Done")).toHaveCount(0)
  await button("Try again").click()
  await expect(dlg.getByText("0.5 levels darker")).toBeVisible()
  await button("Face 1").click()
  await expect(dlg.getByText("27 levels darker")).toBeVisible()
  await button("Face 2").click()
  await expect(dlg.getByText("6 levels brighter")).toBeVisible()
  const zoom = button("Zoom all previews · Studio edit")
  await zoom.click()
  await expect(dlg.locator('[data-zoom="3"]')).toHaveCount(2)
  await page.keyboard.press("ArrowRight")
  await button("Fit all previews · Planned XMP in Camera Raw").click()
  await expect(dlg.locator('[data-zoom="3"]')).toHaveCount(0)
  const peek = button("Hold to see the current edit")
  await peek.focus()
  await page.keyboard.down("Space")
  await expect(peek).toHaveAttribute("aria-pressed","true")
  await page.keyboard.up("Space")
  await expect(peek).toHaveAttribute("aria-pressed","false")
  await button("Whole photo").click()
  await expect(dlg.getByText("0.5 levels darker")).toBeVisible()
  await page.setViewportSize({width:835,height:554})
  expect(await dlg.evaluate(e=>e.scrollWidth <= e.clientWidth)).toBe(true)
  await button("Try matching light in Photoshop").click()
  await expect(button("Use for Lightroom")).toBeVisible()
  await expect(dlg.getByText(/Median difference 17.1 → 4.6/)).toBeVisible()
  await expect(dlg.getByText(/Midtone color moved/)).toBeVisible()
  await button("Face 1").click()
  await expect(dlg.getByText(/3 levels darker/)).toBeVisible()
  await button("Current XMP").click()
  await expect(dlg.getByText(/27 levels darker/)).toBeVisible()
  await expect(button("Use for Lightroom")).toHaveCount(0)
  await button("Closer match").click()
  await button("Keep current").click()
  await ask("Show me the Lightroom preview")
  await button("Compare in Photoshop").click()
  await expect(dlg.getByText("Check the framing")).toBeVisible()
  await expect(button("Face 1")).toHaveCount(0)
  await button("Done").click()
  await ask("Preview this XMP")
  await button("Compare in Photoshop").click()
  await expect(dlg.getByText(/Approximate alignment/)).toBeVisible()
  await expect(button("Try matching light in Photoshop")).toHaveCount(0)
  await button("Face 1").click()
  await expect(dlg.getByText("Face 1 · Camera Raw looks darker")).toBeVisible()
  await expect(dlg.getByText(/21 levels darker/)).toBeHidden()
  await expect(dlg.getByText(/Approximate alignment/)).toBeVisible()
  await dlg.getByText("How to read this comparison").click()
  await expect(dlg.getByText(/Use these readings as estimates/)).toBeVisible()
  await expect(dlg.getByText(/21 levels darker/)).toBeVisible()
  await expect(button("Use for Lightroom")).toHaveCount(0)
  expect(await dlg.evaluate(e=>e.scrollWidth <= e.clientWidth)).toBe(true)
  await button("Done").click()
  expect(calls).toEqual(["openXmp","openXmp","compareXmp","compareXmp","matchXmpLight","openXmp","compareXmp","openXmp","compareXmp"])
})

test("Face lift keeps the open photo while full-screen chat is still loading", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Isolated library only")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const path = "/engine/studio/" + sid
  const data = await (await page.request.get(path + "/summary")).json()
  const frame = data.frames.slice(1).find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1)
  const scans: unknown[] = []
  let release!: () => void
  const gate = new Promise<void>(done => { release = done })
  await page.route("**" + path + "/summary", async route => {
    await gate
    await route.fulfill({ json: data })
  })
  await page.route("**" + path + "/lighting", route => {
    scans.push(route.request().postDataJSON())
    return route.fulfill({ json: { job_id: "guarded" } })
  })
  await page.route("**/engine/jobs/guarded", route => route.fulfill({ json: {
    status: "done", result: { scope: "photo", total: 1, care: "face", mode: "shade", checks: [], measured: 1 },
  } }))
  try {
    await page.goto("/shoots/" + sid + "/edit/" + frame.id + "?studio=full")
    const input = page.getByRole("dialog", { name: "Studio chat" }).getByLabel("Message Studio")
    await input.fill("Bring their face out of the shadows without blowing out the sky")
    await input.press("Enter")
    await expect(page.getByText(/Adding light could hide bright detail/)).toBeVisible()
    expect(scans).toEqual([{ action: "scan", scope: "photo", frame: frame.id, care: "face", faces: "shade" }])
  } finally {
    release()
  }
})

async function studioBridge() {
  const { execFileSync } = await import("node:child_process")
  const { realpathSync } = await import("node:fs")
  const args = process.env.AOS_TEST_BUNDLED === "1" ? ["--mcp"] : ["-I", realpathSync("engine/aos_engine/studio_mcp.py")]
  return (name: string, input: object = {}) => {
    const messages = [
      { id: 1, method: "initialize", params: { protocolVersion: "2025-11-25" } },
      { method: "notifications/initialized" },
      { id: 2, method: "tools/call", params: { name, arguments: input } },
    ]
    const raw = execFileSync(process.env.AOS_TEST_ENGINE_COMMAND!, args, {
      timeout: 15000, env: { AOS_DATA_DIR: realpathSync(process.env.AOS_DATA_DIR!) }, encoding: "utf8",
      input: messages.map(m => JSON.stringify({ jsonrpc: "2.0", ...m }) + "\n").join(""),
    })
    return JSON.parse(raw.trim().split("\n").at(-1)!).result
  }
}

test("Local MCP revisions stay in one queue slot, follow the selected photos and undo", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1" || process.env.AOS_STUDIO_TEST !== "1", "Disposable edited catalog only")
  test.setTimeout(90000)
  const tool = await studioBridge()
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: {name:string}) => s.name === "Sample gallery").id
  const {frames} = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const edits = frames.filter((f: {edited:number;pick:number;misfire:boolean}) => f.edited && f.pick !== -1 && !f.misfire)
  const read = async () => Promise.all(edits.map(async (f:{id:string}) =>
    (await (await page.request.get("/engine/frames/"+f.id)).json()).prediction.sliders))
  const before = await read()
  await page.goto("/shoots/"+sid+"/edit/"+edits[0].id+"?studio=full")
  const button = (name: string) => page.getByRole("button", { name, exact: true })
  await button("MCP agents").click()
  await page.getByText("Photo details",{exact:true}).click()
  await button("Allow access to this shoot").click()
  await expect(button("Disconnect")).toBeVisible()
  try {
    const photos = tool("list_photos",{selection:"edited",offset:0,limit:40}).structuredContent.photos
      .filter((r:{pick:number;misfire:boolean})=>r.pick!==-1&&!r.misfire).slice(0,2).reverse().map((p:{photo:string})=>p.photo)
    expect(photos).toHaveLength(2)
    expect(tool("propose_selection_edit",{photos,request:"warmer and softer"}).structuredContent.applied).toBe(false)
    const first = tool("pending_edits").structuredContent.edits[0]
    const change = {revision:first.revision,changes:{Temperature:110,Clarity2012:-8}}
    expect(tool("revise_pending_edit",change).structuredContent).toMatchObject({queued:true,applied:false,count:2})
    expect(tool("revise_pending_edit",change).isError).toBe(true)
    expect(tool("pending_edits").structuredContent.edits).toHaveLength(1)
    const panel=page.getByRole("region",{name:"External agents"})
    await expect(panel.getByText("Revised · 2 photos")).toBeVisible({timeout:11000})
    await expect.poll(() => panel.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
    await button("Review").click()
    expect(tool("pending_edits").structuredContent.edits).toHaveLength(0)
    await button("Preview the look").click()
    await expect(button("Apply to 2 photos")).toBeEnabled({timeout:15000})
    const current=page.getByRole("group",{name:"Reviewed photos"}).locator('[aria-current="true"]')
    const target=await current.getAttribute("title")
    const input=page.getByLabel("Message Studio")
    await input.fill("Less than that")
    const reply=page.waitForResponse(r=>r.url().endsWith("/adjust")&&r.request().postDataJSON()?.action==="revise")
    await input.press("Enter")
    const proof=await (await reply).json()
    expect(proof.takes[proof.take-1]).toEqual({Temperature:55,Clarity2012:-4})
    await expect(current).toHaveAttribute("title",target!)
    expect(await read()).toEqual(before)
    await button("Apply to 2 photos").click()
    await expect(button("Undo")).toBeVisible()
    expect((await read()).filter((s,i)=>JSON.stringify(s)!==JSON.stringify(before[i]))).toHaveLength(2)
    await button("Undo").click()
    await expect(page.getByText(/Restored 2 photos/)).toBeVisible()
    expect(await read()).toEqual(before)

    const plan = tool("prepare_shoot", {scope:"shoot"}).structuredContent
    const batch = plan.batches.find((b:{stage:string}) => b.stage === "edited")
    expect(batch.count).toBeGreaterThan(1)
    const profile = "Coastal " + Date.now()
    await button("MCP agents").click()
    expect(tool("propose_create_profile", {photo:batch.samples[0],profile}).structuredContent.applied).toBe(false)
    await panel.getByRole("button",{name:"Review",exact:true}).click({timeout:12000})
    await expect(panel).toBeHidden()
    await button("Save profile").click()
    await expect(page.getByText("Saved "+profile+" on this Mac")).toBeVisible()
    const request = {batch:batch.batch,profile,strength:65}
    expect(tool("propose_batch_profile",request).structuredContent.count).toBe(batch.count)
    const receipt = () => tool("batch_status", {batch:batch.batch}).structuredContent
    expect(receipt()).toMatchObject({state:"waiting", count:batch.count, changed:0, missing:0})
    expect(tool("propose_batch_profile",request).isError).toBe(true)
    await button("MCP agents").click()
    await panel.getByRole("button",{name:"Review",exact:true}).click({timeout:12000})
    await expect(panel).toBeHidden()
    await button("Review photos").click()
    expect(receipt()).toMatchObject({state:"opened", completion:"unverified", changed:0})
    await expect(button("Preview the look")).toBeEnabled()
    expect(await read()).toEqual(before)
  } finally {
    await page.request.post("/engine/studio/agents",{data:{action:"disconnect"}})
  }
  expect(tool("pending_edits").isError).toBe(true)
})

test("A request for dress detail checks one area and never commits a suggestion", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the disposable sample library")
  const { shoots } = await (await page.request.get("/engine/shoots")).json()
  const sid = shoots.find((s: { name: string }) => s.name === "Sample gallery").id
  const data = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  const fid = data.frames.find((f: { edited: number; pick: number }) => f.edited && f.pick !== -1).id
  const read = async () => (await (await page.request.get("/engine/frames/" + fid)).json()).prediction.sliders
  const before = await read()
  await page.goto("/shoots/" + sid + "/edit/" + fid + "?studio=full")
  const input = page.getByLabel("Message Studio")
  await input.fill("Can you bring back detail in her white dress?")
  await input.press("Enter")
  const modal = page.getByTestId("studio-detail")
  const button = (name: string) => modal.getByRole("button", { name, exact: true })
  const area = button("Select area on photo")
  await area.press("Enter")
  const reply = page.waitForResponse(
    (r) => r.ok() && r.url().endsWith("/detail") && r.request().postDataJSON()?.action === "recover",
  )
  await button("Find more detail").click()
  const report = await (await reply).json()
  expect(report.applied).toBe(false)
  if (report.suggestion) {
    await expect(button("Review edit")).toBeVisible()
    await button("Current").click()
    await expect(button("Review edit")).toHaveCount(0)
  } else {
    expect(report.hold).toBeTruthy()
    await expect(button("Review edit")).toHaveCount(0)
  }
  await area.press("ArrowRight")
  await expect(button("Find more detail")).toBeEnabled()
  await expect(button("Review edit")).toHaveCount(0)
  await button("Find more detail").click()
  await expect(button("Save to chat").or(button("Review edit"))).toBeEnabled()
  if (await button("Current").count()) await button("Current").click()
  await button("Save to chat").click()
  await expect(modal).toHaveCount(0)
  await expect(
    page
      .getByText(
        /widened the tonal range|larger, brighter patch|Too little variation|Face checks are unavailable|No clear improvement|Previews were unavailable/,
      )
      .last(),
  ).toBeVisible()
  expect(await read()).toEqual(before)
})

test("MCP starter receipt confirms the photos actually saved", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1" || process.env.AOS_STUDIO_TEST !== "1", "Disposable gallery only")
  const { copyFileSync, mkdtempSync } = await import("node:fs")
  const { join } = await import("node:path")
  const samples = process.env.AOS_FIXTURE_DIR!
  const path = mkdtempSync(join(samples, "../receipt-"))
  for (const name of ["a7iii-dsc0009.ARW", "a7rii-12bit-compressed.ARW"])
    copyFileSync(join(samples, name), join(path, name))
  const imported = await (await page.request.post("/engine/shoots", { data: { path, name: "First edits" } })).json()
  const job = async () => (await page.request.get("/engine/jobs/" + imported.job_id)).json()
  await expect.poll(async () => (await job()).status).toBe("done")
  const sid = (await job()).result.shoot_id
  const { frames } = await (await page.request.get("/engine/studio/" + sid + "/summary")).json()
  await page.goto("/shoots/" + sid + "/edit/" + frames[0].id + "?studio=full")
  const button = (name: string) => page.getByRole("button", { name, exact: true })
  await button("MCP agents").click()
  await page.getByText("Photo details", { exact: true }).click()
  await button("Allow access to this shoot").click()
  await expect(button("Disconnect")).toBeVisible()
  try {
    const tool = await studioBridge()
    const [batch] = tool("prepare_shoot", { scope: "shoot" }).structuredContent.batches
    expect(batch).toMatchObject({ stage: "first", count: 2 })
    const ticket = { batch: batch.batch }
    expect(tool("propose_batch_first", ticket).structuredContent.applied).toBe(false)
    await page.getByRole("region", { name: "External agents" }).getByRole("button", { name: "Review", exact: true }).click()
    await expect(page.getByRole("region", {name: "External agents"})).toBeHidden()
    await expect(button("Review first edits")).toBeEnabled()
    await button("Review first edits").click()
    expect(tool("batch_status", ticket).structuredContent.completion).toBe("unverified")
    await expect(button("Apply first edits to 2 photos")).toBeEnabled()
    await button("Apply first edits to 2 photos").click()
    await expect(page.getByText("First edits saved for 2 photos. Ready to review.")).toBeVisible()
    expect(tool("batch_status", ticket).structuredContent).toMatchObject({completion: "saved", saved: 2})
    await page.screenshot({path: test.info().outputPath("first-edits.png")})
  } finally {
    await page.request.post("/engine/studio/agents", {data:{action:"disconnect"}})
  }
})

test("minimizing chat revokes a one-photo sharing grant before the same photo reopens", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY !== "1", "Needs the isolated edited sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sid=shoots.find((s:{name:string})=>s.name==="Sample gallery").id
  const data=await (await page.request.get("/engine/studio/"+sid+"/summary")).json()
  const fid=data.frames.find((f:{edited:number;pick:number})=>f.edited&&f.pick!==-1).id
  const sends:string[]=[]
  await page.route("**/engine/studio/planner-mode",route=>route.fulfill({json:{cloud:true}}))
  await page.route(/\/engine\/(studio\/(director|plan|vision)|frames\/[^/]+\/critique)$/,route=>{
    if(route.request().method()==="GET")return route.continue()
    sends.push(route.request().url())
    return route.abort()
  })
  await page.goto("/shoots/"+sid+"/edit/"+fid)
  await page.getByLabel("More edit actions").click()
  await page.getByTestId("open-critique").click()
  await page.getByLabel("OpenAI API key").fill("local-fake-credential")
  const button=(name:string)=>page.getByRole("button",{name,exact:true})
  await button("Use for session").click()
  await button("Cancel").click()
  await button("Ask Studio").click()
  await button("Assistant options").click()
  await button("Include this photo once").click()
  await expect(button("Send with small preview to OpenAI")).toBeVisible()
  await button("Minimize chat").click()
  await button("Ask Studio").click()
  await expect(button("Send text to OpenAI")).toBeVisible()
  await expect(button("Send with small preview to OpenAI")).toHaveCount(0)
  expect(sends).toEqual([])
})
