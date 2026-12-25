import { expect, test, type Page, type Response } from "@playwright/test"

test.describe.configure({ mode: "serial" })

function watch(page: Page) {
  const apiErrors: string[] = []
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  page.on("response", (response: Response) => {
    const url = response.url()
    if (!url.includes("/engine/")) return
    const status = response.status()
    if (status >= 400) apiErrors.push(`${status} ${response.request().method()} ${url}`)
  })
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text())
  })
  page.on("pageerror", (err) => pageErrors.push(err.message))
  return { apiErrors, consoleErrors, pageErrors }
}

async function setRange(page: Page, testId: string, value: string) {
  const slider = page.getByTestId(testId)
  await slider.evaluate((node, next) => {
    const input = node as HTMLInputElement
    input.value = next
    input.dispatchEvent(new Event("input", { bubbles: true }))
    input.dispatchEvent(new Event("change", { bubbles: true }))
    input.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }))
  }, value)
}

test("live Import → Cull → Edit → engine tools → Export", async ({ page }) => {
  const seen = watch(page)

  await page.goto("/")
  await expect(page.getByRole("heading", { name: "Shoots" })).toBeVisible({ timeout: 20_000 })
  await page.getByTestId("import-button").click()
  await page.getByTestId("use-sample").click()
  await expect(page.getByTestId("import-path")).not.toHaveValue("")
  await expect(page.getByTestId("import-preset-clean-editorial")).toBeAttached({ timeout: 20_000 })
  await page.getByRole("combobox").selectOption("clean-editorial")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-empty").or(page.getByTestId("cull-tile").first())).toBeVisible({ timeout: 300_000 })

  const cull = page.getByTestId("run-cull")
  if (await cull.isVisible()) {
    await cull.click()
  }
  await expect(page.getByTestId("cull-tile").first()).toBeVisible({ timeout: 60_000 })

  await page.getByRole("link", { name: "Edit" }).click()
  const runEdit = page.getByTestId("run-edit")
  await expect(runEdit).toBeVisible({ timeout: 20_000 })
  if (await page.getByTestId("edit-empty").isVisible()) {
    await runEdit.click()
  } else if (!(await page.getByTestId("after-image").isVisible())) {
    await runEdit.click()
  }
  await expect(page.getByTestId("after-image")).toBeVisible({ timeout: 600_000 })
  await expect(page.getByTestId("style-intensity")).toBeVisible()
  await page.getByText("Smart tools & local adjustments").click()
  await expect(page.getByTestId("local-adjust")).toBeVisible()

  const intensityCall = page.waitForResponse((response) => response.url().includes("/intensity") && response.request().method() === "POST")
  await setRange(page, "style-intensity", "80")
  expect((await intensityCall).status()).toBe(200)

  const straightenCall = page.waitForResponse((response) => response.url().includes("/auto-straighten") && response.request().method() === "POST")
  await page.getByTestId("auto-straighten").click()
  expect((await straightenCall).status()).toBe(200)

  const cropCall = page.waitForResponse((response) => response.url().includes("/smart-crop") && response.request().method() === "POST")
  await page.getByTestId("smart-crop").click()
  expect((await cropCall).status()).toBe(200)

  const matchCall = page.waitForResponse((response) => response.url().includes("/match-look") && response.request().method() === "POST")
  await page.getByTestId("match-look").click()
  expect((await matchCall).status()).toBe(200)

  const localCall = page.waitForResponse((response) => response.url().includes("/local-adjust") && response.request().method() === "POST")
  await setRange(page, "local-subject", "24")
  expect((await localCall).status()).toBe(200)

  await page.getByLabel("More edit actions").click()
  await page.getByTestId("export-xmp").click()
  await expect(page.getByTestId("export-result")).toContainText(/\.xmp/, { timeout: 60_000 })

  expect(seen.apiErrors, seen.apiErrors.join("\n")).toEqual([])
  expect(seen.pageErrors, seen.pageErrors.join("\n")).toEqual([])
  expect(seen.consoleErrors, seen.consoleErrors.join("\n")).toEqual([])
})
