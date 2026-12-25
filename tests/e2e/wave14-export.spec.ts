import { expect, test, type Page, type Response } from "@playwright/test"
import { execFileSync } from "node:child_process"
import { mkdirSync } from "node:fs"
import { join } from "node:path"

const VIEWPORTS = [
  { width: 1440, height: 900 },
  { width: 1280, height: 800 },
] as const

function watch(page: Page) {
  const apiErrors: string[] = []
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  page.on("response", (response: Response) => {
    const url = response.url()
    if (!url.includes("/engine/")) return
    if (response.status() >= 400) apiErrors.push(`${response.status()} ${response.request().method()} ${url}`)
  })
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text())
  })
  page.on("pageerror", (err) => pageErrors.push(err.message))
  return { apiErrors, consoleErrors, pageErrors }
}

async function assertNoPageOverflow(page: Page) {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }))
  expect(overflow.scrollWidth, "horizontal page overflow").toBeLessThanOrEqual(overflow.clientWidth)
}

async function assertExportFits(page: Page, viewport: { width: number; height: number }) {
  const dialog = page.getByTestId("export-dialog")
  await expect(dialog).toBeVisible()
  const box = await dialog.boundingBox()
  expect(box).toBeTruthy()
  expect(box!.x).toBeGreaterThanOrEqual(-1)
  expect(box!.y).toBeGreaterThanOrEqual(-1)
  expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width + 1)
  expect(box!.y + box!.height).toBeLessThanOrEqual(viewport.height + 1)

  const confirm = page.getByTestId("export-confirm").or(page.getByRole("button", { name: "Copy folder path" }))
  await expect(confirm).toBeVisible()
  const confirmBox = await confirm.boundingBox()
  expect(confirmBox).toBeTruthy()
  expect(confirmBox!.y + confirmBox!.height).toBeLessThanOrEqual(viewport.height + 1)
  expect(confirmBox!.x + confirmBox!.width).toBeLessThanOrEqual(viewport.width + 1)

  const clipped = await page.evaluate(() => {
    const root = document.querySelector("[data-testid='export-dialog']")
    if (!root) return ["missing dialog"]
    const hits: string[] = []
    const bounds = root.getBoundingClientRect()
    for (const node of root.querySelectorAll<HTMLElement>("button, input, select, label")) {
      const rect = node.getBoundingClientRect()
      if (rect.width < 2 || rect.height < 2) continue
      const style = getComputedStyle(node)
      if (style.visibility === "hidden" || style.display === "none") continue
      if (rect.bottom > window.innerHeight + 1 || rect.top < -1 || rect.right > window.innerWidth + 1 || rect.left < -1) {
        hits.push(`${node.getAttribute("data-testid") || node.textContent?.trim() || "control"} clipped`)
      }
      if (rect.bottom > bounds.bottom + 2 && getComputedStyle(root).overflow !== "visible") {
        // Footer controls must stay inside the dialog, not hang below the viewport.
        if (node.getAttribute("data-testid") === "export-confirm") hits.push("export confirm outside dialog")
      }
    }
    return hits
  })
  expect(clipped, clipped.join("; ")).toEqual([])
}

async function importShoot(page: Page): Promise<string> {
  const SHOOT_DIR = test.info().outputPath("mixed-dng")
  execFileSync("./engine/.venv/bin/python", ["tests/e2e/wave6_dng.py", SHOOT_DIR], { cwd: process.cwd() })
  const created = await page.request.post("/engine/shoots", {
    data: { path: SHOOT_DIR, name: "wave14-export", preset: "ey" },
  })
  expect(created.ok()).toBeTruthy()
  const jobId = (await created.json()).job_id as string
  for (let i = 0; i < 120; i += 1) {
    const job = await page.request.get(`/engine/jobs/${jobId}`)
    const body = await job.json()
    if (body.status === "done") return body.result.shoot_id as string
    if (body.status === "error") throw new Error(body.error || "import failed")
    await page.waitForTimeout(400)
  }
  throw new Error("import timed out")
}

async function runJob(page: Page, path: string) {
  const created = await page.request.post(path, { data: {} })
  expect(created.ok()).toBeTruthy()
  const jobId = (await created.json()).job_id as string
  for (let i = 0; i < 180; i += 1) {
    const job = await page.request.get(`/engine/jobs/${jobId}`)
    const body = await job.json()
    if (body.status === "done") return body
    if (body.status === "error") throw new Error(body.error || "job failed")
    await page.waitForTimeout(400)
  }
  throw new Error(`${path} timed out`)
}

test.describe.configure({ mode: "serial" })

test("wave14 export delivery UI at 1440 and 1280", async ({ page }) => {
  const ART = test.info().outputPath("wave14")
  mkdirSync(ART, { recursive: true })
  const seen = watch(page)
  const shootId = await importShoot(page)
  await runJob(page, `/engine/shoots/${shootId}/cull`)
  await runJob(page, `/engine/shoots/${shootId}/edit`)

  const frames = await page.request.get(`/engine/shoots/${shootId}/frames`)
  const payload = await frames.json()
  const first = payload.frames[0].id as string

  for (const viewport of VIEWPORTS) {
    await page.setViewportSize(viewport)
    await page.goto(`/shoots/${shootId}/edit/${first}`)
    await expect(page.getByTestId("after-image")).toBeVisible({ timeout: 30_000 })
    await page.getByTestId("open-export").click()
    await expect(page.getByTestId("export-dialog")).toBeVisible()
    await expect(page.getByTestId("export-preset-print")).toBeVisible()
    await expect(page.getByTestId("export-preset-web")).toBeVisible()
    await expect(page.getByTestId("export-preset-social")).toBeVisible()
    await expect(page.getByTestId("export-preset-archive")).toBeVisible()
    await expect(page.getByTestId("export-preset-xmp")).toBeVisible()
    await assertExportFits(page, viewport)
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "01-export-presets.png") })
    }

    await page.getByTestId("export-preset-web").click()
    await page.getByTestId("export-template").fill("{shoot}_{seq:04d}_{preset}")
    await expect(page.getByTestId("export-filename-preview")).toContainText("wave14-export")
    await page.getByText("Watermark", {exact:true}).click()
    await page.getByTestId("watermark-text").fill("PROOF")
    await page.getByTestId("watermark-anchor").selectOption("Bottom Right")
    await page.getByTestId("watermark-opacity").evaluate((node) => {
      const input = node as HTMLInputElement
      input.value = "28"
      input.dispatchEvent(new Event("input", { bubbles: true }))
      input.dispatchEvent(new Event("change", { bubbles: true }))
    })
    await assertExportFits(page, viewport)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "02-export-watermark-naming.png") })
      await page.getByText("Size & sharpening", { exact: true }).click()
      await page.getByTestId("export-resize-mode").selectOption("percent")
      await expect(page.getByTestId("export-resize-value")).toHaveValue("100")
      await page.getByTestId("export-resize-value").fill("-1")
      await expect(page.getByTestId("export-confirm")).toBeDisabled()
      await page.getByTestId("export-resize-mode").selectOption("none")
      await page.getByTestId("export-confirm").click()
      await page.getByTestId("export-cancel-job").click()
      await expect(page.getByTestId("export-resume")).toBeVisible({ timeout: 60000 })
      await page.keyboard.press("Escape")
      await page.getByTestId("open-export").click()
      await page.getByTestId("export-restore").click()
      await expect(page.getByTestId("export-summary")).toContainText("2 files", { timeout: 60000 })
      await expect(page.getByTestId("export-summary")).toContainText(/· [0-9.]+ (KB|MB|GB|B)/)
      await expect(page.getByTestId("export-dialog").getByRole("listitem")).toHaveCount(2)
      if (process.env.AOS_TEST_FINDER === "1") {
        const opened = page.waitForResponse(response => response.url().endsWith("/reveal"))
        await page.getByTestId("export-reveal").click()
        expect((await opened).ok()).toBeTruthy()
      }
      await page.screenshot({ path: join(ART, "04-resumed.png") })
    }

    if (viewport.width === 1280) {
      await page.getByTestId("export-preset-print").click()
      await page.getByTestId("export-confirm").click()
      await expect(page.getByTestId("export-progress")).toBeVisible()
      await expect(page.getByTestId("export-summary")).toBeVisible({ timeout: 180_000 })
      await expect(page.getByTestId("export-summary")).toContainText(/1 file ·/)
      await assertExportFits(page, viewport)
      await page.screenshot({ path: join(ART, "03-export-progress-complete.png") })
    }

    await page.keyboard.press("Escape")
  }

  const unexpectedApi = seen.apiErrors.filter((row) => !row.includes("/preview") && !row.includes(" 404 "))
  expect(seen.pageErrors, seen.pageErrors.join("\n")).toEqual([])
  expect(seen.consoleErrors.filter((text) => !text.includes("404") && !text.includes("Preview")), seen.consoleErrors.join("\n")).toEqual([])
  expect(unexpectedApi, unexpectedApi.join("\n")).toEqual([])
})
