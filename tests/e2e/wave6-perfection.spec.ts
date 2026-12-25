import { expect, test, type Page, type Response } from "@playwright/test"
import { execFileSync } from "node:child_process"
import { mkdirSync, writeFileSync } from "node:fs"
import { join } from "node:path"

const ART = "/opt/cursor/artifacts/wave6"
const SHOOT_DIR = "/tmp/wave6-shoot"
const VIEWPORTS = [
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
] as const

type Measure = {
  surface: string
  viewport: string
  aspect: string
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
        (img.closest("[data-photo-slot], [data-photo-stage], [data-photo-thumb], [data-testid='cull-tile'], [data-testid='filmstrip-slot'], [data-testid='filmstrip-frame']") as HTMLElement | null) ||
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
          aspect: `${paint.nw}x${paint.nh}`,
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

async function assertButtonsOnScreen(page: Page) {
  const clipped = await page.evaluate(() => {
    const hits: string[] = []
    for (const node of document.querySelectorAll<HTMLElement>("button, a, [role='button']")) {
      const rect = node.getBoundingClientRect()
      if (rect.width < 2 || rect.height < 2) continue
      const style = getComputedStyle(node)
      if (style.visibility === "hidden" || style.display === "none") continue
      if (rect.bottom < 0 || rect.top > window.innerHeight) continue
      if (rect.right < 0 || rect.left > window.innerWidth) continue
      if (rect.right > window.innerWidth + 1 || rect.left < -1) {
        hits.push(`${node.textContent?.trim() || node.getAttribute("data-testid") || "button"} clipped`)
      }
    }
    return hits
  })
  expect(clipped, clipped.join("; ")).toEqual([])
}

async function importShoot(page: Page): Promise<string> {
  execFileSync("./engine/.venv/bin/python", ["tests/e2e/wave6_dng.py", SHOOT_DIR], { cwd: process.cwd() })
  const created = await page.request.post("/engine/shoots", {
    data: { path: SHOOT_DIR, name: "wave6-aspects", preset: "ey" },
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

test("wave6 mixed-orientation perfection pass", async ({ page }) => {
  mkdirSync(ART, { recursive: true })
  const seen = watch(page)
  const shootId = await importShoot(page)
  await runJob(page, `/engine/shoots/${shootId}/cull`)
  await runJob(page, `/engine/shoots/${shootId}/edit`)

  const frames = await page.request.get(`/engine/shoots/${shootId}/frames`)
  const payload = await frames.json()
  expect(payload.frames.length).toBe(9)
  const byName = Object.fromEntries(payload.frames.map((frame: { filename: string; id: string; width: number; height: number }) => [frame.filename, frame]))
  expect(byName["vertical-9x16.dng"].height).toBeGreaterThan(byName["vertical-9x16.dng"].width)
  expect(byName["pano-21x9.dng"].width).toBeGreaterThan(byName["pano-21x9.dng"].height)
  expect(byName["exif6-landscape-pixels.dng"].height).toBeGreaterThan(byName["exif6-landscape-pixels.dng"].width)
  expect(byName["exif8-landscape-pixels.dng"].height).toBeGreaterThan(byName["exif8-landscape-pixels.dng"].width)
  expect(byName["tiny-120x80.dng"].width).toBe(120)

  const all: Measure[] = []

  await page.goto("/shoots")
  await expect(page.getByRole("heading", { name: "Shoots" })).toBeVisible()
  await page.screenshot({ path: join(ART, "01-shoots.png") })

  await page.goto("/import")
  await expect(page.getByTestId("use-sample")).toBeVisible()
  await expect(page.getByTestId("import-preset-ey")).toBeVisible()
  await page.screenshot({ path: join(ART, "02-import.png") })

  for (const viewport of VIEWPORTS) {
    await page.setViewportSize(viewport)
    const tag = `${viewport.width}x${viewport.height}`

    await page.goto(`/shoots/${shootId}/cull`)
    await expect(page.getByTestId("cull-tile").first()).toBeVisible({ timeout: 30_000 })
    await waitImages(page)
    all.push(...(await measureSurface(page, "grid", tag)))
    await assertNoPageOverflow(page)
    await assertButtonsOnScreen(page)
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "03-cull-grid.png") })

    const tall = byName["vertical-9x16.dng"].id as string
    const wide = byName["pano-21x9.dng"].id as string
    await page.goto(`/shoots/${shootId}/loupe/${tall}`)
    await expect(page.getByTestId("loupe-image")).toBeVisible()
    await waitImages(page)
    all.push(...(await measureSurface(page, "loupe", tag)))
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "04-cull-loupe.png") })

    await page.keyboard.press("f")
    await page.keyboard.press("z")
    await page.waitForTimeout(200)
    all.push(...(await measureSurface(page, "loupe-zoom", tag)))
    await page.keyboard.press("z")

    await page.goto(`/shoots/${shootId}/cull`)
    await expect(page.getByTestId("cull-tile").first()).toBeVisible()
    await waitImages(page)
    await page.getByTestId("cull-tile").filter({ hasText: "vertical-9x16" }).click({ modifiers: ["Meta"] })
    await page.getByTestId("cull-tile").filter({ hasText: "pano-21x9" }).click({ modifiers: ["Meta"] })
    await page.keyboard.press("c")
    await expect(page.getByTestId("compare-view")).toBeVisible()
    await waitImages(page)
    all.push(...(await measureSurface(page, "compare", tag)))
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "05-compare.png") })

    await page.goto(`/shoots/${shootId}/edit/${tall}`)
    await expect(page.getByTestId("after-image")).toBeVisible({ timeout: 30_000 })
    await waitImages(page)
    all.push(...(await measureSurface(page, "edit", tag)))
    await expect(page.getByTestId("histogram")).toBeVisible()
    await expect(page.getByTestId("local-adjust")).toBeVisible()
    await expect(page.getByTestId("style-intensity")).toBeVisible()
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "06-edit-local-histogram.png") })

    await page.getByTestId("view-split").click()
    await expect(page.getByTestId("split-divider")).toBeVisible()
    await page.waitForTimeout(200)
    const split = await page.evaluate(() => {
      const divider = document.querySelector("[data-testid='split-divider']")!.getBoundingClientRect()
      const photo = document.querySelector("[data-testid='after-image']")!.getBoundingClientRect()
      const before = document.querySelector(".fit-photo-img")!.getBoundingClientRect()
      return {
        dividerTop: divider.top,
        dividerBottom: divider.bottom,
        photoTop: Math.min(photo.top, before.top),
        photoBottom: Math.max(photo.bottom, before.bottom),
        photoLeft: before.left,
        photoRight: before.right,
        dividerLeft: divider.left,
      }
    })
    expect(split.dividerTop).toBeGreaterThanOrEqual(split.photoTop - 1.5)
    expect(split.dividerBottom).toBeLessThanOrEqual(split.photoBottom + 1.5)
    expect(split.dividerLeft).toBeGreaterThanOrEqual(split.photoLeft - 1.5)
    expect(split.dividerLeft).toBeLessThanOrEqual(split.photoRight + 1.5)
    all.push(...(await measureSurface(page, "split", tag)))
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "07-before-after-split.png") })

    await page.goto(`/shoots/${shootId}/edit/${wide}`)
    await expect(page.getByTestId("after-image")).toBeVisible()
    await page.getByTestId("view-split").click()
    await expect(page.getByTestId("split-divider")).toBeVisible()
    all.push(...(await measureSurface(page, "split-pano", tag)))

    await page.getByTestId("open-export").click()
    await expect(page.getByTestId("export-dialog")).toBeVisible()
    await expect(page.getByTestId("export-confirm")).toBeVisible()
    const exportBox = await page.getByTestId("export-confirm").boundingBox()
    expect(exportBox).toBeTruthy()
    expect(exportBox!.y + exportBox!.height).toBeLessThanOrEqual(viewport.height + 1)
    if (viewport.width === 1280) await page.screenshot({ path: join(ART, "08-export.png") })
    await page.keyboard.press("Escape")

    await page.keyboard.press("?")
    await expect(page.getByTestId("shortcut-sheet")).toBeVisible()
    const sheet = await page.getByTestId("shortcut-sheet").boundingBox()
    expect(sheet).toBeTruthy()
    expect(sheet!.y).toBeGreaterThanOrEqual(0)
    expect(sheet!.y + sheet!.height).toBeLessThanOrEqual(viewport.height + 1)
    if (viewport.width === 1280) await page.screenshot({ path: join(ART, "09-shortcuts.png") })
    await page.keyboard.press("Escape")

    await page.keyboard.press("Shift+Tab")
    await expect(page.locator("[data-cinema='true']")).toBeVisible()
    if (viewport.width === 1440) await page.screenshot({ path: join(ART, "10-cinema.png") })
    await page.keyboard.press("Shift+Tab")
  }

  const failures = all.filter((row) => row.aspectError > 0.005 || (!row.contained && row.surface !== "loupe-zoom"))
  writeFileSync(join(ART, "wave6-audit.json"), JSON.stringify({ samples: all.length, failures }, null, 2))
  expect(all.length).toBeGreaterThan(80)
  expect(failures, JSON.stringify(failures.slice(0, 16), null, 2)).toEqual([])

  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`/shoots/${shootId}/cull`)
  await expect(page.getByTestId("cull-tile").first()).toBeVisible()
  for (let i = 0; i < 15; i += 1) await page.keyboard.press("ArrowRight")
  for (const key of ["p", "x", "1", "2", "3", "4", "5", "p", "x"]) await page.keyboard.press(key)
  await page.keyboard.press("e")
  await page.keyboard.press("d")
  await page.keyboard.press("g")
  await page.keyboard.press("c")
  await page.keyboard.press("g")
  await page.goto(`/shoots/${shootId}/edit/${byName["square-1x1.dng"].id}`)
  await expect(page.getByTestId("after-image")).toBeVisible()
  await page.getByTestId("style-intensity").evaluate((node) => {
    const input = node as HTMLInputElement
    input.value = "70"
    input.dispatchEvent(new Event("input", { bubbles: true }))
    input.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }))
  })
  await page.keyboard.press("Meta+z")
  await page.keyboard.press("Meta+Shift+z")
  for (let i = 0; i < 8; i += 1) await page.keyboard.press("ArrowRight")
  await page.waitForTimeout(600)
  const selected = await page.evaluate(() => {
    const stage = document.querySelector("[data-frame-id]")
    const img = document.querySelector("[data-testid='after-image']") as HTMLImageElement | null
    return { frame: stage?.getAttribute("data-frame-id"), src: img?.getAttribute("src") || "" }
  })
  expect(selected.src).toContain(selected.frame || "missing")

  await page.route("**/engine/frames/*/preview**", async (route) => {
    await route.fulfill({
      status: 404,
      contentType: "application/json",
      body: JSON.stringify({ detail: { code: "T-THM-01", message: "Preview isn't available." } }),
    })
  })
  await page.goto(`/shoots/${shootId}/cull`)
  await expect(page.getByText("No preview").first()).toBeVisible({ timeout: 15_000 })
  await expect(page.locator("body")).not.toContainText("{")
  await page.unroute("**/engine/frames/*/preview**")

  const unexpectedApi = seen.apiErrors.filter((row) => !row.includes("/preview") && !row.includes(" 404 "))
  expect(seen.pageErrors, seen.pageErrors.join("\n")).toEqual([])
  expect(seen.consoleErrors.filter((text) => !text.includes("404") && !text.includes("Preview")), seen.consoleErrors.join("\n")).toEqual([])
  expect(unexpectedApi, unexpectedApi.join("\n")).toEqual([])
})
