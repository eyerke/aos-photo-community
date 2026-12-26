import { expect, test } from "@playwright/test"

const shot = (name: string) => `/opt/cursor/artifacts/design/${name}.png`

test("frame 04 shoots chrome", async ({ page }) => {
  await page.goto("/shoots")
  await expect(page.getByRole("heading", { name: "Shoots" })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText("Studio—Y Photo").first()).toBeVisible()
  await expect(page.getByRole("link", { name: "Presets" })).toBeVisible()
  await expect(page.getByRole("link", { name: "Cull" })).toBeVisible()
  await expect(page.getByRole("link", { name: "Edit" })).toBeVisible()
  await expect(page.getByRole("link", { name: "Consistency" })).toBeVisible()
  await expect(page.getByText("On this Mac by default")).toBeVisible()
  await expect(page.getByTestId("import-button")).toHaveText("Import a shoot")
  await expect(page.getByText("Running on CPU. Processing will be slower than usual.")).toBeVisible()
  await page.screenshot({ path: shot("04-shoots-chrome"), fullPage: false })
})

test("frame 05 import sheet", async ({ page }) => {
  await page.goto("/import")
  await expect(page.getByRole("heading", { name: "Import shoot" })).toBeVisible()
  await expect(page.getByText("Genre")).toBeVisible()
  await expect(page.getByRole("button", { name: "Wedding" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Natural (built-in)" })).toBeVisible()
  await expect(page.getByText("Starter Profile · v1.0.0").first()).toBeVisible()
  await expect(page.getByText("Detected")).toBeVisible()
  await expect(page.getByText("On this Mac by default").last()).toBeVisible()
  await page.getByTestId("use-sample").click()
  await expect(page.getByTestId("import-path")).not.toHaveValue("")
  await expect(page.getByText(/ARW/)).toBeVisible({ timeout: 20_000 })
  await expect(page.getByTestId("start-import")).toHaveText("Import & cull")
  await expect(page.getByTestId("status-bar")).toHaveText("Ready to import")
  await page.screenshot({ path: shot("05-import-sheet"), fullPage: false })
})
