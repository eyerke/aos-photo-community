import { expect, test, type Page } from "@playwright/test"
import { mkdirSync } from "node:fs"
import { join } from "node:path"

const VIEWPORTS = [
  { width: 1440, height: 900 },
  { width: 1280, height: 800 },
] as const

async function waitImages(page: Page) {
  await page.waitForFunction(() => {
    const images = [...document.querySelectorAll<HTMLImageElement>("img[data-photo-img]")]
    return images.length > 0 && images.every((img) => img.complete && (img.naturalWidth > 0 || img.closest("[data-thumb-status='error']")))
  })
}

async function assertNoStretchOrClip(page: Page) {
  const report = await page.evaluate(() => {
    const overflow = document.documentElement.scrollWidth - document.documentElement.clientWidth
    const issues: string[] = []
    if (overflow > 1) issues.push(`page overflow ${overflow}`)
    for (const img of document.querySelectorAll<HTMLImageElement>("img[data-photo-img]")) {
      const box = img.getBoundingClientRect()
      if (box.width < 2 || box.height < 2 || img.naturalWidth <= 0) continue
      const fit = getComputedStyle(img).objectFit
      const nw = img.naturalWidth
      const nh = img.naturalHeight
      let paintedW = box.width
      let paintedH = box.height
      if (fit === "contain" || fit === "scale-down" || fit === "none") {
        const scale = Math.min(box.width / nw, box.height / nh)
        paintedW = nw * scale
        paintedH = nh * scale
      }
      const aspectError = Math.abs(paintedW / Math.max(paintedH, 0.0001) - nw / nh) / (nw / nh)
      if (aspectError > 0.02) issues.push(`stretch ${img.getAttribute("data-testid") || img.alt} ${aspectError}`)
    }
    const controls = [...document.querySelectorAll<HTMLElement>("button, a, input, [data-testid]")]
    for (const node of controls) {
      const rect = node.getBoundingClientRect()
      if (rect.width < 1 || rect.height < 1) continue
      if (rect.bottom < 0 || rect.top > window.innerHeight || rect.right < 0 || rect.left > window.innerWidth) continue
      const style = getComputedStyle(node)
      if (style.overflow === "hidden" && node.scrollWidth - node.clientWidth > 2 && node.matches("button")) {
        issues.push(`clipped ${node.getAttribute("data-testid") || node.textContent}`)
      }
    }
    return issues
  })
  expect(report, report.join("; ")).toEqual([])
}

async function importSample(page: Page): Promise<string> {
  const fixture = await page.request.get("/engine/fixtures/sample-shoot")
  expect(fixture.ok()).toBeTruthy()
  const path = (await fixture.json()).path as string
  const created = await page.request.post("/engine/shoots", { data: { path, name: "wave13-pro", preset: "ey" } })
  expect(created.ok()).toBeTruthy()
  const jobId = (await created.json()).job_id as string
  for (let i = 0; i < 180; i += 1) {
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
    if (body.status === "done") return
    if (body.status === "error") throw new Error(body.error || "job failed")
    await page.waitForTimeout(400)
  }
  throw new Error(`${path} timed out`)
}

test.describe.configure({ mode: "serial" })

test("wave13 pro workflows stay sharp and unclipped", async ({ page }) => {
  const ART = test.info().outputPath("wave13")
  mkdirSync(ART, { recursive: true })
  const shootId = await importSample(page)
  await runJob(page, `/engine/shoots/${shootId}/cull`)
  await runJob(page, `/engine/shoots/${shootId}/edit`)
  const frames = await page.request.get(`/engine/shoots/${shootId}/frames`)
  const payload = await frames.json()
  const first = payload.frames[0].id as string
  const second = payload.frames[1].id as string

  for (const viewport of VIEWPORTS) {
    await page.setViewportSize(viewport)

    await page.goto(`/shoots/${shootId}/loupe/${first}`)
    await expect(page.getByTestId("eye-zoom-strip")).toBeVisible()
    await waitImages(page)
    const empty = page.getByTestId("eye-zoom-empty")
    if (await empty.count()) await expect(empty).toHaveText("No faces detected")
    else {
      await expect(page.getByTestId("eye-zoom-sharp").first()).toBeVisible()
      await expect(page.getByTestId("eye-zoom-eyes").first()).toBeVisible()
    }
    await assertNoStretchOrClip(page)
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "01-cull-eye-zoom.png"), fullPage: false })

    await page.keyboard.press("n")
    if (!(await page.getByTestId("burst-survey").count())) {
      await page.goto(`/shoots/${shootId}/cull`)
      await page.getByTestId("survey-toggle").click()
    }
    await expect(page.getByTestId("burst-survey")).toBeVisible()
    await page.getByTestId("survey-2up").click()
    await expect(page.getByTestId("burst-survey-tile").first()).toBeVisible()
    await page.getByTestId("survey-4up").click()
    await waitImages(page)
    await expect(page.getByTestId("pick-best-reject")).toBeVisible()
    await assertNoStretchOrClip(page)
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "02-burst-survey.png"), fullPage: false })
    await page.getByTestId("pick-best-reject").click()
    await expect(page.getByTestId("burst-survey-note")).toBeVisible()
    await page.getByTestId("pick-best-undo").click()

    await page.goto(`/shoots/${shootId}/edit/${first}`)
    await expect(page.getByTestId("after-image")).toBeVisible()
    await page.getByTestId("curves-tool").click()
    await expect(page.getByTestId("tone-curve-editor")).toBeVisible()
    await page.getByTestId("curve-preset-medium-contrast").click()
    await page.getByTestId("curve-channel-r").click()
    await page.getByTestId("curve-reset").click()
    await assertNoStretchOrClip(page)
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "03-edit-tone-curve.png"), fullPage: false })

    await page.goto(`/shoots/${shootId}/edit/${first}`)
    await expect(page.getByTestId("after-image")).toBeVisible()
    await expect(page.getByTestId("curves-tool")).toBeEnabled()
    await page.keyboard.down("Control")
    await page.keyboard.down("Shift")
    await page.keyboard.press("KeyC")
    await page.keyboard.up("Shift")
    await page.keyboard.up("Control")
    await expect(page.getByTestId("selective-sync-sheet")).toBeVisible()
    await expect(page.getByTestId("selective-exposure_tone")).toBeVisible()
    await expect(page.getByTestId("selective-tone_curve")).toBeVisible()
    await expect(page.getByTestId("selective-hsl")).toBeVisible()
    await expect(page.getByTestId("selective-heal")).toBeVisible()
    await page.getByTestId("selective-check-none").click()
    await page.getByTestId("selective-check-all").click()
    await assertNoStretchOrClip(page)
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "04-selective-sync.png"), fullPage: false })
    await page.getByTestId("selective-confirm").click()

    await page.goto(`/shoots/${shootId}/edit/${first}`)
    await expect(page.getByTestId("after-image")).toBeVisible()
    await page.keyboard.down("Control")
    await page.keyboard.press("KeyA")
    await page.keyboard.up("Control")
    await page.getByText("Sync & apply edits", { exact: true }).click()
    await expect(page.getByTestId("open-sync")).toBeEnabled()
    await page.getByTestId("open-sync").click()
    await expect(page.getByTestId("selective-sync-sheet")).toBeVisible()
    await page.getByTestId("selective-white_balance").uncheck()
    await page.getByTestId("selective-confirm").click()
    void second
  }
})
