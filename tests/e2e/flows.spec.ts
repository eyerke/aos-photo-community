import { expect, test, type Page } from "@playwright/test"

const shot = (name: string) => test.info().outputPath(name + ".png")

test.describe.configure({ mode: "serial" })

async function openSample(page: Page) {
  await page.goto("/shoots")
  const row = page.getByRole("link", {name:"Open sample-shoot"})
  await expect(row.first()).toBeVisible({ timeout: 20_000 })
  await row.first().click()
  await page.waitForURL("**/shoots/*/cull")
  await expect(page.getByTestId("run-cull")).toBeVisible()
}

test("import ARW shoot", async ({ page }) => {
  await page.goto("/")
  await expect(page.getByRole("heading", { name: "Shoots" })).toBeVisible({ timeout: 20_000 })
  const empty = page.getByTestId("shoots-empty")
  if (await empty.isVisible()) {
    await page.screenshot({ path: shot("01-shoots-empty") })
  }

  await page.getByTestId("import-button").click()
  await page.getByTestId("use-sample").click()
  await expect(page.getByTestId("import-path")).not.toHaveValue("")
  await page.screenshot({ path: shot("02-import") })
  await page.getByTestId("workflow-import").locator("..").click()
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-empty")).toBeVisible({ timeout: 300_000 })
  await page.screenshot({ path: shot("03-imported") })
})

test("cull and loupe", async ({ page }) => {
  await openSample(page)
  await page.getByTestId("run-cull").click()
  await expect(page.getByTestId("cull-tile").first()).toBeVisible({ timeout: 30_000 })
  await expect(page.getByTestId("cull-tile").first()).toHaveAccessibleName(/Frame .+, .+, .+/)
  await page.screenshot({ path: shot("04-cull") })
  await page.getByTestId("cull-tile").first().click()
  await expect(page.getByTestId("loupe-image")).toBeVisible()
  await page.getByTestId("reject").click()
  await expect(page.getByTestId("reject")).toBeVisible()
  await page.screenshot({ path: shot("05-loupe") })
})

test("AI edit, adjust, export", async ({ page }) => {
  await openSample(page)
  await page.getByRole("link", { name: "Edit" }).click()
  await expect(page.getByTestId("edit-empty")).toBeVisible()
  await page.getByTestId("run-edit").click()
  await expect(page.getByTestId("after-image")).toBeVisible({ timeout: 600_000 })

  await page.waitForFunction(() => {
    const image = document.querySelector("[data-testid='after-image']") as HTMLImageElement | null
    return Boolean(image && image.complete && image.naturalWidth > 0)
  })
  await page.screenshot({ path: shot("06-edit") })

  const slider = page.getByRole("slider", { name: "Exposure" })
  await slider.focus()
  await page.keyboard.press("ArrowRight")
  await page.keyboard.press("ArrowRight")
  await page.keyboard.press("ArrowRight")
  await page.screenshot({ path: shot("07-adjusted") })

  await page.getByLabel("More edit actions").click()
  await expect(page.getByTestId("model-version")).toContainText("lgbm-personal-catalog-1.227.0")
  await page.getByTestId("export-xmp").click()
  await expect(page.getByTestId("export-result")).toContainText(/\.xmp/, { timeout: 60_000 })
  await page.getByLabel("More edit actions").click()
  await page.getByTestId("export-jpeg").click()
  await expect(page.getByTestId("export-result")).toContainText(/\.jpe?g/i, { timeout: 180_000 })
  await page.screenshot({ path: shot("08-exported") })
})

test("styles, settings, consistency", async ({ page }) => {
  await page.goto("/styles")
  await expect(page.getByTestId("style-card").filter({hasText:"Starter Profile"})).toBeVisible()
  await page.screenshot({ path: shot("09-styles") })

  await page.goto("/settings")
  await page.getByRole("button", { name: "Privacy" }).click()
  await expect(page.getByTestId("privacy")).toContainText("Your photos stay on this Mac by default.")
  await page.screenshot({ path: shot("10-settings-privacy") })

  await openSample(page)
  await page.getByRole("link", { name: "Consistency" }).click()
  await page.getByText("Detailed measurements",{exact:true}).click()
  await expect(page.getByTestId("d01-score")).toContainText(/Score .*\/100|Groups \d+/)
  await page.screenshot({ path: shot("11-consistency") })
})
