import { expect, test, type Page } from "@playwright/test"

async function openSample(page: Page) {
  await page.goto("/shoots")
  const row = page.getByTestId("shoot-row").filter({ hasText: "sample-shoot" })
  await expect(row.first()).toBeVisible({ timeout: 20_000 })
  const cover = row.first()
  if ((await cover.getAttribute("href"))?.includes("/edit")) {
    await cover.click()
    await expect(page.getByTestId("proof-sheet")).toBeVisible()
    await page.keyboard.press("Escape")
    await page.getByRole("link",{name:"Cull",exact:true}).click()
  } else await cover.click()
}

test("preset detail lists versions and base sliders", async ({ page }) => {
  await page.goto("/styles/ey")
  await expect(page.getByTestId("preset-detail")).toBeVisible()
  await expect(page.getByRole("heading", { name: "Starter Profile" })).toBeVisible()
  await expect(page.getByTestId("version-list")).toContainText("1.0.0")
  await expect(page.getByTestId("base-sliders")).toContainText("Exposure")
  await page.getByTestId("duplicate-style").click()
  await expect(page.getByRole("dialog")).toContainText("Duplicate…")
  await page.getByRole("button", { name: "Cancel" }).click()
  await page.screenshot({ path: "/opt/cursor/artifacts/design/12-preset-detail.png" })
})

test("onboarding reports a missing catalog", async ({ page }) => {
  await page.goto("/onboarding")
  await expect(page.getByRole("heading", { name: "Set up your style" })).toBeVisible()
  await expect(page.getByRole("heading",{name:"Lightroom Classic"})).toBeVisible()
  await page.getByTestId("catalog-path").fill("/tmp/aos-missing-catalog.lrcat")
  await page.getByRole("button", { name: "Check catalog" }).click()
  await expect(page.getByTestId("onboard-error")).toContainText(/catalog|path|permissions/i)
})

test("loupe key faces, write recovery, retouch, sources, and v2", async ({ page }) => {
  await openSample(page)
  const empty = page.getByTestId("cull-empty")
  const tile = page.getByTestId("cull-tile").first()
  await expect(empty.or(tile)).toBeVisible({ timeout: 20_000 })
  if (await empty.isVisible()) {
    await page.getByTestId("run-cull").first().click()
    await expect(tile).toBeVisible({ timeout: 60_000 })
  }
  await tile.click()
  await expect(page.getByTestId("key-faces")).toBeVisible()
  await expect(page.getByRole("heading", { name: "Key faces" })).toBeVisible()
  await page.screenshot({ path: "/opt/cursor/artifacts/design/07a-key-faces.png" })

  const shoot = page.url().match(/shoots\/([^/]+)/)?.[1]
  expect(shoot).toBeTruthy()
  await page.goto(`/shoots/${shoot}/write`)
  await expect(page.getByRole("heading", { name: "Write to Lightroom" })).toBeVisible()
  await expect(page.getByTestId("reveal-backups")).toBeVisible()
  await expect(page.getByTestId("retry-failed")).toHaveCount(0)
  await page.getByTestId("reveal-backups").click()
  await expect(page.getByTestId("backup-path")).not.toHaveText("")

  await page.goto(`/shoots/${shoot}/retouch`)
  await expect(page.getByRole("heading", { name: "Retouch" })).toBeVisible()
  await expect(page.getByRole("button", { name: "TIFF companion" })).toBeVisible()
  await page.getByTestId("run-retouch").click()
  await expect(page.getByTestId("retouch-error").or(page.getByTestId("retouch-result"))).toBeVisible()

  await page.goto("/sources")
  await expect(page.getByRole("heading", { name: "Sources", exact: true })).toBeVisible()
  await expect(page.getByText("Capture One")).toBeVisible()
  await expect(page.getByText("Not connected")).toBeVisible()

  await page.goto(`/shoots/${shoot}/v2`)
  await expect(page.getByTestId("v2")).toContainText("Tone curve")
  await expect(page.getByTestId("v2")).toContainText("HSL")

  await page.goto(`/shoots/${shoot}/kickstart`)
  const seeds = page.getByTestId("kickstart")
  await expect(seeds.locator(".seed-photo").first()).toBeVisible()
  await expect(seeds).toContainText(`of ${await seeds.locator(".seed-photo").count()} edited`)
  await expect(seeds.locator(".seed-photo").first()).toHaveAttribute("href",new RegExp(`/shoots/${shoot}/edit/.`))
  await page.goto(`/shoots/${shoot}/before`)
  await expect(page.getByTestId("before-ai")).toContainText("Base adjustments")
  await expect(page.getByTestId("before-ai")).toContainText("Manual lock")
})
