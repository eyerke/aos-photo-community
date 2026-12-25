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

async function assertBoxFits(page: Page, testId: string, viewport: { width: number; height: number }) {
  const node = page.getByTestId(testId)
  await expect(node).toBeVisible()
  const box = await node.boundingBox()
  expect(box, `${testId} missing box`).toBeTruthy()
  expect(box!.x).toBeGreaterThanOrEqual(-1)
  expect(box!.y).toBeGreaterThanOrEqual(-1)
  expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width + 1)
  expect(box!.y + box!.height).toBeLessThanOrEqual(viewport.height + 1)
}

async function assertControlsVisible(page: Page, rootTestId: string) {
  const clipped = await page.evaluate((rootId) => {
    const root = document.querySelector(`[data-testid='${rootId}']`)
    if (!root) return ["missing root"]
    const hits: string[] = []
    const bounds = root.getBoundingClientRect()
    for (const node of root.querySelectorAll<HTMLElement>("button, input")) {
      const rect = node.getBoundingClientRect()
      if (rect.width < 2 || rect.height < 2) continue
      const style = getComputedStyle(node)
      if (style.visibility === "hidden" || style.display === "none") continue
      if (rect.right > window.innerWidth + 1 || rect.left < -1) {
        hits.push(`${node.getAttribute("data-testid") || node.textContent?.trim() || "control"} clipped horizontally`)
      }
      if (rect.bottom > bounds.bottom + 2 && getComputedStyle(root).overflowY === "hidden") {
        hits.push(`${node.getAttribute("data-testid") || "control"} clipped inside ${rootId}`)
      }
    }
    return hits
  }, rootTestId)
  expect(clipped, clipped.join("; ")).toEqual([])
}

async function importShoot(page: Page): Promise<string> {
  const SHOOT_DIR = test.info().outputPath("mixed-dng")
  execFileSync("./engine/.venv/bin/python", ["tests/e2e/wave6_dng.py", SHOOT_DIR], { cwd: process.cwd() })
  const created = await page.request.post("/engine/shoots", {
    data: { path: SHOOT_DIR, name: "wave16-snapshots", preset: "ey" },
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

test("wave16 snapshots, history, and shoot audit at 1440 and 1280", async ({ page }) => {
  const ART = test.info().outputPath("wave16")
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
    await page.getByTestId("history-toggle").click()
    const panel = page.getByTestId("snapshots-panel")
    await panel.scrollIntoViewIfNeeded()
    await expect(panel).toBeVisible()
    await expect(page.getByTestId("history-timeline")).toBeVisible()
    await assertBoxFits(page, "snapshots-panel", viewport)

    await page.getByTestId("snapshot-name").fill("Brighter Reception")
    await page.getByTestId("snapshot-save").click()
    await expect(page.getByTestId("snapshot-list")).toContainText("Brighter Reception")
    await expect(page.getByTestId("history-timeline")).toContainText("Saved Brighter Reception")

    await assertNoPageOverflow(page)
    await assertBoxFits(page, "snapshots-panel", viewport)
    await assertControlsVisible(page, "snapshots-panel")
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "01-snapshots-history.png") })
    }

    await page.getByTestId("open-shoot-audit").click()
    await expect(page.getByTestId("shoot-audit-modal")).toBeVisible()
    await expect(page.getByTestId("audit-cloud-savings")).toBeVisible()
    await expect(page.getByTestId("audit-cloud-note")).toContainText("$0.06/photo")
    await expect(page.getByTestId("audit-download-json")).toBeVisible()
    await expect(page.getByTestId("audit-download-csv")).toBeVisible()
    await assertBoxFits(page, "shoot-audit-modal", viewport)
    await assertControlsVisible(page, "shoot-audit-modal")
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "02-shoot-audit-modal.png") })
    }
    await page.getByTestId("shoot-audit-close").click()
    await expect(page.getByTestId("shoot-audit-modal")).toHaveCount(0)
  }

  const unexpectedApi = seen.apiErrors.filter((row) => !row.includes("/preview") && !row.includes(" 404 "))
  expect(seen.pageErrors, seen.pageErrors.join("\n")).toEqual([])
  expect(seen.consoleErrors.filter((text) => !text.includes("404") && !text.includes("Preview")), seen.consoleErrors.join("\n")).toEqual([])
  expect(unexpectedApi, unexpectedApi.join("\n")).toEqual([])
})
