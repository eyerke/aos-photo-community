import { expect, test } from "@playwright/test"

const ART = "/opt/cursor/artifacts/design"
const NAMES = ["sample_wedding", "sample_portrait", "sample_shoot", "sample_family"]

test.describe.configure({ mode: "serial" })

test("four staged shoots are in the library", async ({ page }) => {
  await page.goto("/shoots")
  for (const name of NAMES) {
    await expect(page.getByTestId("shoot-row").filter({ hasText: name })).toBeVisible()
  }
  await page.screenshot({ path: `${ART}/shoots-four.png`, fullPage: true })
})

for (const name of NAMES) {
  test(`${name} cull review shows the summary and a real filename`, async ({ page }) => {
    await page.goto("/shoots")
    await page.getByTestId("shoot-row").filter({ hasText: name }).click()
    const empty = page.getByTestId("cull-empty")
    const reason = page.getByTestId("cull-reason").first()
    // Undo leaves a shoot ingested. Wait until the page shows either state, then cull.
    await expect(empty.or(reason)).toBeVisible({ timeout: 20_000 })
    if (await empty.isVisible()) {
      await page.getByTestId("run-cull").first().click()
    }
    await expect(page.getByTestId("cull-summary")).toBeVisible()
    await expect(page.getByTestId("cull-summary")).toContainText("keepers")
    await expect(page.getByTestId("cull-statusbar")).toContainText("frames")
    await expect(reason).not.toHaveText("", { timeout: 180_000 })
    const tile = page.getByTestId("cull-tile").first()
    await expect(tile).toBeVisible()
    await page.screenshot({ path: `${ART}/${name}-cull.png`, fullPage: true })
    await tile.click()
    await expect(page.getByTestId("loupe-filename")).not.toHaveText("")
    const camera = page.getByTestId("loupe-camera")
    await expect(camera).toBeVisible()
    await expect(camera).toHaveText("Sony A7 III")
    await page.screenshot({ path: `${ART}/${name}-loupe.png`, fullPage: true })
  })
}

test("undo confirm uses the danger button and the toast", async ({ page }) => {
  await page.goto("/shoots")
  await page.getByTestId("shoot-row").filter({ hasText: "sample_family" }).click()
  await page.getByTestId("undo-cull").click()
  await expect(page.getByRole("heading", { name: "Undo all cull changes?" })).toBeVisible()
  await expect(page.getByTestId("confirm-undo")).toHaveText("Undo cull")
  await page.screenshot({ path: `${ART}/13-undo-confirm.png` })
  await page.getByTestId("confirm-undo").click()
  await expect(page.getByTestId("cull-toast")).toHaveText("Cull changes undone.")
  await page.screenshot({ path: `${ART}/13-undo-toast.png` })
})

test("disabled undo shows the tooltip before a cull", async ({ page }) => {
  await page.goto("/import")
  await page.getByTestId("use-sample").click()
  await expect(page.getByTestId("import-path")).not.toHaveValue("")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-empty")).toContainText("This shoot hasn’t been culled yet.", { timeout: 120_000 })
  await page.getByTestId("undo-cull").hover()
  await expect(page.getByTestId("undo-tooltip")).toBeVisible()
  await expect(page.getByTestId("undo-tooltip")).toHaveText("Nothing to undo since your last import.")
  await page.screenshot({ path: `${ART}/13-undo-tooltip.png` })
})
