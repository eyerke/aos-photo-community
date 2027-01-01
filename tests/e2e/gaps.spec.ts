import { expect, test, type Page } from "@playwright/test"

const shot = (name: string) => test.info().outputPath(name+".png")

test.describe.configure({ mode: "serial" })

async function openSample(page: Page) {
  await page.goto("/shoots")
  await expect(page.getByRole("heading", { name: "Shoots" })).toBeVisible({ timeout: 20_000 })
  const row = page.getByTestId("shoot-row").filter({ hasText: "sample-shoot" })
  if ((await row.count()) === 0) {
    await page.getByTestId("import-button").click()
    await page.getByTestId("use-sample").click()
    await page.getByTestId("start-import").click()
  } else {
    const cover = row.first()
    if ((await cover.getAttribute("href"))?.includes("/edit")) {
      await cover.click()
      await expect(page.getByTestId("proof-sheet")).toBeVisible()
      await page.keyboard.press("Escape")
      await page.getByRole("link",{name:"Cull",exact:true}).click()
    } else await cover.click()
  }
  await expect(page.getByTestId("cull-grid")).toBeVisible({ timeout: 120_000 })
}

test("splash tagline and app menu", async ({ page }) => {
  await page.goto("/?stay=1")
  await expect(page.getByTestId("splash-tagline")).toHaveText("Private, on-device culling")
  await expect(page.getByText("Starting engine…").or(page.getByText("Engine is running."))).toBeVisible()
  await expect(page.getByText("Studio—Y Photo needs a Mac with Apple silicon.")).toHaveCount(0)
  await page.getByTestId("app-menu").click()
  await expect(page.getByTestId("app-menu-panel")).toContainText("Settings…")
  await expect(page.getByTestId("app-menu-panel")).toContainText("Check for Updates…")
  await expect(page.getByTestId("app-menu-panel")).toContainText("Quit Studio—Y Photo")
  await page.getByRole("button", { name: "Check for Updates…" }).click()
  await expect(page.getByText("No update is available.")).toBeVisible()
  await page.screenshot({ path: shot("00-splash"), fullPage: false })
})

test("cull targets sheet uses live counts", async ({ page }) => {
  await openSample(page)
  await page.getByTestId("cull-more").click()
  const options = page.getByTestId("cull-more-popover")
  await expect(options).toContainText("Photos to flag per burst")
  await expect(options.getByTestId("scoring-toggle")).toHaveText("Why this photo")
  await options.getByTestId("cull-targets").click()
  const sheet = page.getByTestId("cull-targets-sheet")
  await expect(sheet.getByRole("heading", { name: "Shortlist" })).toBeVisible()
  await expect(sheet.getByLabel("Target unit").locator("option")).toHaveText(["Photos","Percent"])
  await sheet.getByTestId("exact-keep").fill("1")
  await expect(sheet.getByTestId("cull-target-result")).toContainText("→ 1 flagged photo")
  await expect(sheet.getByTestId("apply-exact")).toBeEnabled()
  await page.screenshot({ path: shot("06a-cull-targets"), fullPage: false })
  await page.keyboard.press("Escape")
})

test("shortcut sheet lists unbound keys", async ({ page }) => {
  await openSample(page)
  await page.getByRole("button",{name:"More tools"}).click()
  await page.getByTestId("open-shortcuts").click()
  const sheet = page.getByTestId("shortcut-sheet")
  await expect(sheet.getByRole("heading", { name: "Shortcuts" })).toBeVisible()
  await expect(sheet).toContainText("Caps Lock")
  await expect(sheet).toContainText("Not bound")
  await expect(sheet).toContainText("Apply to selection")
  await page.keyboard.press("Escape")
})

test("apply sheet selects frames and leaves crop out", async ({ page }) => {
  await openSample(page)
  await page.getByRole("link", { name: "Edit" }).click()
  await expect(page.getByTestId("filmstrip-frame").first()).toBeVisible({ timeout: 20_000 })
  const frames = page.getByTestId("filmstrip-frame")
  const count = await frames.count()
  if (count > 1) {
    await frames.nth(1).click({ modifiers: ["Control"] })
  }
  await expect(page.getByTestId("selection-count")).toContainText("photos selected")
  await page.getByTestId("open-apply").click()
  const sheet = page.getByTestId("apply-sheet")
  await expect(sheet.getByRole("heading", { name: "Apply to selection" })).toBeVisible()
  await expect(sheet.getByTestId("apply-count")).toContainText("photos selected")
  await expect(sheet).toContainText("Tone (Exposure to Blacks)")
  await expect(sheet).toContainText("Included")
  await expect(sheet).toContainText("Crop and straighten")
  await expect(sheet).toContainText("Not included")
  await expect(sheet).toContainText("Mask references")
  await expect(sheet.getByRole("button", { name: "Absolute value" })).toBeVisible()
  await expect(sheet.getByRole("button", { name: "Change by amount" })).toBeVisible()
  await page.screenshot({ path: shot("08b-apply"), fullPage: false })
  await page.keyboard.press("Escape")
})

test("consistency charts use measure notes", async ({ page }) => {
  await openSample(page)
  await page.getByRole("link", { name: "Consistency" }).click()
  const waiting = page.getByTestId("consistency-empty")
  await expect(waiting.or(page.getByTestId("consistency"))).toBeVisible({ timeout: 20_000 })
  if (await waiting.isVisible()) {
    await expect(waiting).toHaveText("Edit this shoot to see consistency.")
    await page.getByRole("link", { name: "Edit" }).click()
    await page.getByTestId("run-edit").click()
    await expect(page.getByTestId("exposure-slider")).toBeVisible({ timeout: 180_000 })
    await page.getByRole("link", { name: "Consistency" }).click()
  }
  await page.getByText("Detailed measurements",{exact:true}).click()
  await expect(page.getByTestId("d01-score")).toContainText("D-01")
  await expect(page.getByTestId("chart-white-balance-spread")).toContainText("Based on slider settings.")
  await expect(page.getByTestId("chart-skin")).toContainText("Skin tone variation hasn’t been measured.")
  await expect(page.getByTestId("chart-brightness-spread")).toContainText("Brightness spread")
  await expect(page.getByTestId("chart-slider-spread")).toContainText("Slider spread")
  await expect(page.getByText("In range")).toBeVisible()
  await expect(page.getByText("Drift from style")).toBeVisible()
  await page.screenshot({ path: shot("09-consistency"), fullPage: false })
})
