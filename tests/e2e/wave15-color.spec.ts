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

async function assertPanelFits(page: Page, viewport: { width: number; height: number }) {
  const panel = page.getByTestId("color-grading-panel")
  await expect(panel).toBeVisible()
  const box = await panel.boundingBox()
  expect(box).toBeTruthy()
  expect(box!.x).toBeGreaterThanOrEqual(-1)
  expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width + 1)

  const clipped = await page.evaluate(() => {
    const root = document.querySelector("[data-testid='color-grading-panel']")
    if (!root) return ["missing panel"]
    const hits: string[] = []
    const bounds = root.getBoundingClientRect()
    if (bounds.width < 8) hits.push("panel collapsed")
    for (const node of root.querySelectorAll<HTMLElement>("button, input, .cg-wheel")) {
      const rect = node.getBoundingClientRect()
      if (rect.width < 2 || rect.height < 2) continue
      const style = getComputedStyle(node)
      if (style.visibility === "hidden" || style.display === "none") continue
      if (rect.right > window.innerWidth + 1 || rect.left < -1) {
        hits.push(`${node.getAttribute("data-testid") || node.textContent?.trim() || "control"} clipped horizontally`)
      }
      if (rect.right > bounds.right + 2 || rect.left < bounds.left - 2) {
        hits.push(`${node.getAttribute("data-testid") || "control"} overflows panel`)
      }
    }
    const wheels = [...root.querySelectorAll<HTMLElement>(".cg-wheel")]
    for (let i = 0; i < wheels.length; i += 1) {
      for (let j = i + 1; j < wheels.length; j += 1) {
        const a = wheels[i].getBoundingClientRect()
        const b = wheels[j].getBoundingClientRect()
        const overlap = !(a.right <= b.left + 1 || b.right <= a.left + 1 || a.bottom <= b.top + 1 || b.bottom <= a.top + 1)
        if (overlap) hits.push("color wheels overlap")
      }
    }
    const photo = document.querySelector<HTMLImageElement>("[data-testid='after-image']")
    if (photo && photo.naturalWidth > 0 && photo.naturalHeight > 0) {
      const drawn = photo.getBoundingClientRect()
      const natural = photo.naturalWidth / photo.naturalHeight
      const shown = drawn.width / Math.max(drawn.height, 1)
      if (Math.abs(natural - shown) > 0.08) hits.push("preview stretched")
    }
    return hits
  })
  expect(clipped, clipped.join("; ")).toEqual([])
}

async function importShoot(page: Page): Promise<string> {
  const SHOOT_DIR = test.info().outputPath("mixed-dng")
  execFileSync("./engine/.venv/bin/python", ["tests/e2e/wave6_dng.py", SHOOT_DIR], { cwd: process.cwd() })
  const created = await page.request.post("/engine/shoots", {
    data: { path: SHOOT_DIR, name: "wave15-color", preset: "ey" },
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

async function setRange(page: Page, testId: string, value: string) {
  const slider = page.getByTestId(testId)
  await slider.evaluate((node, next) => {
    const input = node as HTMLInputElement
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set
    setter?.call(input, next)
    input.dispatchEvent(new Event("input", { bubbles: true }))
    input.dispatchEvent(new Event("change", { bubbles: true }))
  }, value)
  await expect(slider).toHaveValue(value)
}

test.describe.configure({ mode: "serial" })

test("wave15 color grading panel at 1440 and 1280", async ({ page }) => {
  const ART = test.info().outputPath("wave15")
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
    const previewReady = page.waitForResponse((response) => response.url().includes("/color-preview") && response.ok())
    await page.getByTestId("color-tool").click()
    await expect(page.getByTestId("color-grading-panel")).toBeVisible()
    await previewReady
    await expect(page.getByTestId("after-image")).toBeVisible()
    await expect(page.getByTestId("color-hsl")).toBeVisible()
    await page.getByTestId("hsl-tab-hue").click()
    await expect(page.getByTestId("hsl-Red-hue")).toBeVisible()
    await setRange(page, "hsl-Red-hue", "28")
    await page.getByTestId("hsl-tab-sat").click()
    await setRange(page, "hsl-Orange-sat", "22")
    await page.getByTestId("hsl-tab-lum").click()
    await setRange(page, "hsl-Blue-lum", "-16")
    await page.getByTestId("hsl-tab-all").click()
    await expect(page.getByTestId("hsl-Green-hue")).toBeVisible()
    await expect(page.getByTestId("hsl-Red-hue")).toHaveValue("28")
    await expect(page.getByTestId("after-image")).toBeVisible()
    await page.waitForTimeout(250)
    await assertPanelFits(page, viewport)
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "01-color-hsl.png") })
    }

    await page.getByTestId("color-section-wheels").click()
    await expect(page.getByTestId("color-wheels")).toBeVisible()
    await expect(page.getByTestId("color-wheel-shadows")).toBeVisible()
    await expect(page.getByTestId("color-wheel-midtones")).toBeVisible()
    await expect(page.getByTestId("color-wheel-highlights")).toBeVisible()
    const shadows = page.getByTestId("color-wheel-shadows")
    const wheelBox = await shadows.boundingBox()
    expect(wheelBox).toBeTruthy()
    await shadows.click({ position: { x: wheelBox!.width * 0.72, y: wheelBox!.height * 0.38 } })
    await expect(page.getByTestId("wheel-readout")).toBeVisible()
    await page.getByTestId("wheel-zone-midtones").click()
    await page.getByTestId("wheel-lum").fill("12")
    await setRange(page, "grading-balance", "-18")
    await setRange(page, "grading-blending", "64")
    await expect(page.getByTestId("after-image")).toBeVisible()
    await page.getByTestId("grading-blending").scrollIntoViewIfNeeded()
    await page.waitForTimeout(250)
    await assertPanelFits(page, viewport)
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "02-color-wheels.png") })
    }

    await page.getByTestId("color-section-effects").click()
    await expect(page.getByTestId("color-effects")).toBeVisible()
    await setRange(page, "vignette-amount", "36")
    await setRange(page, "vignette-midpoint", "42")
    await setRange(page, "vignette-feather", "58")
    await setRange(page, "vignette-roundness", "12")
    await setRange(page, "grain-amount", "24")
    await setRange(page, "grain-size", "30")
    await setRange(page, "grain-roughness", "48")
    await expect(page.getByTestId("after-image")).toBeVisible()
    await page.getByTestId("grain-roughness").scrollIntoViewIfNeeded()
    await page.waitForTimeout(250)
    await assertPanelFits(page, viewport)
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "03-vignette-grain.png") })
    }
  }

  const unexpectedApi = seen.apiErrors.filter((row) => !row.includes("/preview") && !row.includes(" 404 "))
  expect(seen.pageErrors, seen.pageErrors.join("\n")).toEqual([])
  expect(seen.consoleErrors.filter((text) => !text.includes("404") && !text.includes("Preview")), seen.consoleErrors.join("\n")).toEqual([])
  expect(unexpectedApi, unexpectedApi.join("\n")).toEqual([])
})
