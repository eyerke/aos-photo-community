import { expect, test, type Page, type Response } from "@playwright/test"
import { execFileSync } from "node:child_process"
import { mkdirSync } from "node:fs"
import { join } from "node:path"

const ART = "/opt/cursor/artifacts/wave9"
const SHOOT_DIR = "/tmp/wave9-shoot"
const VIEWPORTS = [
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
] as const

type Measure = {
  surface: string
  viewport: string
  aspectError: number
  contained: boolean
}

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

async function waitImages(page: Page) {
  await page.waitForFunction(() => {
    const images = [...document.querySelectorAll<HTMLImageElement>("img[data-photo-img]")]
    return images.length > 0 && images.every((img) => img.complete && (img.naturalWidth > 0 || img.closest("[data-thumb-status='error']")))
  })
}

async function measureSurface(page: Page, surface: string, viewport: string): Promise<Measure[]> {
  return page.evaluate(
    ({ surface, viewport }) => {
      const painted = (img: HTMLImageElement) => {
        const box = img.getBoundingClientRect()
        const nw = img.naturalWidth || 1
        const nh = img.naturalHeight || 1
        const fit = getComputedStyle(img).objectFit
        if (fit === "contain" || fit === "scale-down" || fit === "none") {
          const scale = Math.min(box.width / nw, box.height / nh)
          const w = nw * scale
          const h = nh * scale
          const left = box.left + (box.width - w) / 2
          const top = box.top + (box.height - h) / 2
          return { left, top, right: left + w, bottom: top + h, width: w, height: h, nw, nh }
        }
        return { left: box.left, top: box.top, right: box.right, bottom: box.bottom, width: box.width, height: box.height, nw, nh }
      }
      const slotFor = (img: HTMLImageElement) =>
        (img.closest("[data-photo-slot], [data-photo-stage], [data-photo-thumb], [data-testid='lighting-thumb']") as HTMLElement | null) ||
        img.parentElement
      const rows: Measure[] = []
      for (const img of document.querySelectorAll<HTMLImageElement>("img[data-photo-img]")) {
        const rect = img.getBoundingClientRect()
        if (rect.width < 2 || rect.height < 2 || img.naturalWidth <= 0) continue
        const paint = painted(img)
        const slot = slotFor(img)
        const box = (slot || img).getBoundingClientRect()
        const naturalAspect = paint.nw / paint.nh
        const paintedAspect = paint.width / Math.max(paint.height, 0.0001)
        rows.push({
          surface,
          viewport,
          aspectError: Math.abs(paintedAspect - naturalAspect) / naturalAspect,
          contained:
            paint.left >= box.left - 0.75 &&
            paint.right <= box.right + 0.75 &&
            paint.top >= box.top - 0.75 &&
            paint.bottom <= box.bottom + 0.75,
        })
      }
      return rows
    },
    { surface, viewport },
  )
}

async function assertNoPageOverflow(page: Page) {
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }))
  expect(overflow.scrollWidth, "horizontal page overflow").toBeLessThanOrEqual(overflow.clientWidth)
}

async function importShoot(page: Page): Promise<string> {
  execFileSync("./engine/.venv/bin/python", ["tests/e2e/wave6_dng.py", SHOOT_DIR], { cwd: process.cwd() })
  const created = await page.request.post("/engine/shoots", {
    data: { path: SHOOT_DIR, name: "wave9-aspects", preset: "ey" },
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

async function assertCropInsidePhoto(page: Page) {
  const boxes = await page.evaluate(() => {
    const photo = document.querySelector("[data-testid='after-image']")?.getBoundingClientRect()
    const frame = document.querySelector("[data-testid='crop-frame']")?.getBoundingClientRect()
    const overlay = document.querySelector("[data-testid='fitted-photo-box']")?.getBoundingClientRect()
    const handles = [...document.querySelectorAll("[data-testid^='crop-handle-']")].map((node) => node.getBoundingClientRect())
    return { photo, frame, overlay, handles }
  })
  expect(boxes.photo).toBeTruthy()
  expect(boxes.frame).toBeTruthy()
  expect(boxes.overlay).toBeTruthy()
  const photo = boxes.photo!
  const frame = boxes.frame!
  expect(frame.left).toBeGreaterThanOrEqual(photo.left - 1.5)
  expect(frame.top).toBeGreaterThanOrEqual(photo.top - 1.5)
  expect(frame.right).toBeLessThanOrEqual(photo.right + 1.5)
  expect(frame.bottom).toBeLessThanOrEqual(photo.bottom + 1.5)
  for (const handle of boxes.handles) {
    expect(handle.left).toBeGreaterThanOrEqual(photo.left - 1.5)
    expect(handle.top).toBeGreaterThanOrEqual(photo.top - 1.5)
    expect(handle.right).toBeLessThanOrEqual(photo.right + 1.5)
    expect(handle.bottom).toBeLessThanOrEqual(photo.bottom + 1.5)
  }
}

test.describe.configure({ mode: "serial" })

test("wave9 remaining pro tabs stay pixel-perfect", async ({ page }) => {
  mkdirSync(ART, { recursive: true })
  const seen = watch(page)
  const shootId = await importShoot(page)
  await runJob(page, `/engine/shoots/${shootId}/cull`)
  await runJob(page, `/engine/shoots/${shootId}/edit`)

  const frames = await page.request.get(`/engine/shoots/${shootId}/frames`)
  const payload = await frames.json()
  const byName = Object.fromEntries(payload.frames.map((frame: { filename: string; id: string }) => [frame.filename, frame]))
  const tall = byName["vertical-9x16.dng"].id as string
  const wide = byName["pano-21x9.dng"].id as string
  const portrait = byName["portrait-2x3.dng"].id as string
  const landscape = byName["landscape-3x2.dng"].id as string
  const all: Measure[] = []

  for (const viewport of VIEWPORTS) {
    await page.setViewportSize(viewport)
    const tag = `${viewport.width}x${viewport.height}`

    await page.goto(`/shoots/${shootId}/consistency`)
    await expect(page.getByTestId("consistency")).toBeVisible({ timeout: 30_000 })
    await expect(page.getByTestId("lighting-group").first()).toBeVisible()
    await waitImages(page)
    all.push(...(await measureSurface(page, "consistency", tag)))
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.getByTestId("lighting-groups").scrollIntoViewIfNeeded()
      await waitImages(page)
      await page.waitForFunction(() => [...document.querySelectorAll("[data-testid='lighting-thumb'] [data-thumb-status='ready']")].length > 0)
      await page.waitForTimeout(400)
      await page.screenshot({ path: join(ART, "01-consistency.png") })
    }

    await page.goto("/styles")
    await expect(page.getByTestId("presets-page")).toBeVisible()
    await expect(page.getByTestId("starter-presets")).toBeVisible()
    await expect(page.getByText("Clean Editorial")).toBeVisible()
    await expect(page.getByText("Warm Film")).toBeVisible()
    await expect(page.getByText("True-to-Life Wedding")).toBeVisible()
    await expect(page.getByText("Crisp Monochrome")).toBeVisible()
    await expect(page.getByTestId("personal-ai-profile")).toBeVisible()
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "02-presets.png") })

    for (const frameId of [tall, portrait, landscape, wide]) {
      await page.goto(`/shoots/${shootId}/edit/${frameId}`)
      await expect(page.getByTestId("after-image")).toBeVisible({ timeout: 30_000 })
      await page.getByTestId("crop-tool").click()
      await expect(page.getByTestId("crop-frame")).toBeVisible()
      await expect(page.getByTestId("crop-panel")).toBeVisible()
      await waitImages(page)
      await assertCropInsidePhoto(page)
      all.push(...(await measureSurface(page, "crop", tag)))
      await assertNoPageOverflow(page)
      if (viewport.width === 1440 && frameId === tall) {
        await page.screenshot({ path: join(ART, "03-edit-crop-portrait.png") })
      }

      await page.getByTestId("heal-tool").click()
      await expect(page.getByTestId("heal-overlay")).toBeVisible()
      await expect(page.getByTestId("heal-panel")).toBeVisible()
      await waitImages(page)
      all.push(...(await measureSurface(page, "heal", tag)))
      if (viewport.width === 1440 && frameId === tall) {
        await page.screenshot({ path: join(ART, "04-edit-heal.png") })
      }

      await page.getByTestId("touchup-tool").click()
      await expect(page.getByTestId("touchup-panel")).toBeVisible()
      await expect(page.getByTestId("touchup-stage")).toBeVisible()
      await expect(page.getByTestId("touchup-image")).toBeVisible()
      const touchBox = await page.getByTestId("touchup-stage").boundingBox()
      expect(touchBox?.width || 0).toBeGreaterThan(200)
      expect(touchBox?.height || 0).toBeGreaterThan(200)
      await expect(page.getByTestId("touchup-no-face")).toBeVisible({ timeout: 20_000 })
      await waitImages(page)
      all.push(...(await measureSurface(page, "touchup", tag)))
      await assertNoPageOverflow(page)
      if (viewport.width === 1280 && frameId === tall) {
        await page.screenshot({ path: join(ART, "05-edit-touchup.png") })
      }
    }
  }

  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`/shoots/${shootId}/edit/${tall}`)
  await page.getByTestId("crop-tool").click()
  await page.getByTestId("aspect-3-2").click()
  await page.getByTestId("aspect-free").click()
  await page.getByTestId("reset-crop").click()
  await page.getByTestId("heal-tool").click()
  const overlay = page.getByTestId("heal-overlay")
  const box = await overlay.boundingBox()
  expect(box).toBeTruthy()
  await overlay.click({ position: { x: Math.max(8, box!.width / 2), y: Math.max(8, box!.height / 2) } })
  await expect(page.getByTestId("heal-count")).toContainText("1")
  await page.getByTestId("heal-undo").click()
  await expect(page.getByTestId("heal-count")).toContainText("0")

  await page.goto(`/shoots/${shootId}/consistency`)
  const group = page.getByTestId("lighting-group").first()
  if (await page.getByTestId("apply-lighting").first().isEnabled()) {
    await page.getByTestId("apply-lighting").first().click()
    await expect(page.getByTestId("consistency-notice")).toBeVisible()
    await page.getByTestId("lighting-undo").click()
  } else {
    await expect(group).toBeVisible()
  }

  await page.goto("/styles")
  await page.locator("summary").filter({hasText:"Custom presets"}).click()
  await page.getByTestId("custom-look-name").fill("Wave9 Look")
  await page.getByTestId("save-custom-preset").click()
  await expect(page.getByTestId("custom-preset-row").filter({ hasText: "Wave9 Look" })).toBeVisible()
  const download = page.waitForEvent("download")
  await page.getByTestId("custom-preset-row").filter({ hasText: "Wave9 Look" }).getByTestId("export-preset-json").click()
  await download
  await page.getByTestId("custom-preset-row").filter({ hasText: "Wave9 Look" }).getByTestId("delete-custom-preset").click()
  await page.getByRole("button", {name:"Confirm delete"}).click()
  await expect(page.getByTestId("custom-preset-row").filter({ hasText: "Wave9 Look" })).toHaveCount(0)

  const failures = all.filter((row) => row.aspectError > 0.005 || !row.contained)
  expect(all.length).toBeGreaterThan(20)
  expect(failures, JSON.stringify(failures.slice(0, 12), null, 2)).toEqual([])

  expect(seen.pageErrors, seen.pageErrors.join("\n")).toEqual([])
  expect(seen.consoleErrors.filter((text) => !text.includes("404")), seen.consoleErrors.join("\n")).toEqual([])
  expect(seen.apiErrors, seen.apiErrors.join("\n")).toEqual([])
})
