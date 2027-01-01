import { expect, test, type Page } from "@playwright/test"
import { mkdirSync, writeFileSync } from "node:fs"
import { join } from "node:path"

const VIEWPORTS = [
  { width: 1280, height: 800 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
] as const

const ASPECTS = [
  { id: "p23", name: "portrait-2x3", w: 800, h: 1200, fill: "#c45c4a" },
  { id: "p45", name: "portrait-4x5", w: 960, h: 1200, fill: "#c4a24a" },
  { id: "sq", name: "square-1x1", w: 1000, h: 1000, fill: "#4a8fc4" },
  { id: "l32", name: "landscape-3x2", w: 1200, h: 800, fill: "#4aaa6a" },
  { id: "pano", name: "pano-21x9", w: 1680, h: 720, fill: "#8a4ac4" },
] as const

const SHOOT = "wave3-shoot"

type Measure = {
  surface: string
  viewport: string
  aspect: string
  naturalAspect: number
  paintedAspect: number
  aspectError: number
  contained: boolean
}

function svgFor(frame: (typeof ASPECTS)[number]) {
  return `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="${frame.w}" height="${frame.h}" viewBox="0 0 ${frame.w} ${frame.h}">
  <rect width="100%" height="100%" fill="${frame.fill}"/>
  <rect x="8" y="8" width="${frame.w - 16}" height="${frame.h - 16}" fill="none" stroke="#f2f0ec" stroke-width="8"/>
  <text x="50%" y="50%" fill="#0b0b0c" font-size="${Math.round(Math.min(frame.w, frame.h) / 8)}" text-anchor="middle" dominant-baseline="middle">${frame.w}×${frame.h}</text>
</svg>`
}

function framePayload(aspect: (typeof ASPECTS)[number], index: number) {
  return {
    id: aspect.id,
    filename: `${aspect.name}.jpg`,
    path: `/tmp/${aspect.name}.jpg`,
    camera: "ILCE-7M4",
    lens: "FE 35mm F1.4",
    iso: 400,
    shutter: "1/200",
    aperture: 2.8,
    focal: 35,
    captured_at: "2026-12-22T12:00:00Z",
    width: aspect.w,
    height: aspect.h,
    bit_depth: 14,
    compressed: 0,
    preview_only: 0,
    group_id: "g1",
    scene_id: "s1",
    eyes: "open",
    blink_faces: [{ face_idx: 0, bbox: [0.35, 0.18, 0.28, 0.32] }],
    focus: 0.92,
    blur: 0,
    exposure_badge: null,
    misfire: 0,
    cull_score: 0.9 - index * 0.05,
    rating: 0,
    pick: index === 0 ? 1 : 0,
    label: null,
    reasons: ["Sharpest eyes"],
    locked_manual: 0,
    as_shot_temp: 5200,
  }
}

function prediction(frameId: string) {
  const names = [
    ["Exposure2012", 0.2, -1, 1],
    ["Contrast2012", 12, -50, 50],
    ["Highlights2012", -8, -100, 100],
    ["Shadows2012", 10, -100, 100],
    ["Whites2012", 4, -100, 100],
    ["Blacks2012", -6, -100, 100],
    ["Temperature", 5200, 2000, 9000],
    ["Tint", 8, -150, 150],
    ["Vibrance", 10, -100, 100],
    ["Saturation", 4, -100, 100],
    ["Texture", 6, -100, 100],
    ["Clarity2012", 8, -100, 100],
    ["Dehaze", 0, -100, 100],
  ] as const
  return {
    frame_id: frameId,
    prediction_id: `pred-${frameId}`,
    preset: "ey",
    model_version: "lgbm-personal-catalog-1.227.0",
    sliders: names.map(([name, value, lo, hi]) => ({
      name,
      predicted: value,
      anchor: value,
      band_lo: lo,
      band_hi: hi,
      clamped: false,
      override: null,
      value,
      source: "ai",
      locked: false,
    })),
    guardrails: [],
    before_path: null,
    after_path: null,
    crop: { aspect: "original", portrait: false, angle: 0, rotation: 0, flip_h: false, flip_v: false, crop: null, spots: [] },
  }
}

async function mockEngine(page: Page) {
  const frames = ASPECTS.map((aspect, index) => framePayload(aspect, index))
  await page.route("**/engine/**", async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.replace(/^\/engine/, "")
    const method = route.request().method()

    const preview = path.match(/^\/frames\/([^/]+)\/preview/)
    const render = path.match(/^\/frames\/([^/]+)\/render/)
    const layer = path.match(/^\/photos\/([^/]+)\/retouch\/layers\//)
    if (preview || render || layer) {
      const id = (preview || render || layer)![1]
      const aspect = ASPECTS.find((item) => item.id === id) || ASPECTS[0]
      await route.fulfill({ status: 200, contentType: "image/svg+xml", body: svgFor(aspect) })
      return
    }

    if (path === "/shoots" && method === "GET") {
      await route.fulfill({
        json: {
          shoots: [
            {
              id: SHOOT,
              name: "wave3-aspects",
              path: "/tmp/wave3",
              status: "culled",
              preset_id: "ey",
              preset_version: "1.0.0",
              frame_count: frames.length,
              consistency_score: 97,
              last_ingest_at: "2026-12-22T12:00:00Z",
              shot_at: "2026-12-22T12:00:00Z",
              created_at: "2026-12-22T12:00:00Z",
            },
          ],
        },
      })
      return
    }
    if (path === `/shoots/${SHOOT}` && method === "GET") {
      await route.fulfill({ json: { id: SHOOT, name: "wave3-aspects", last_ingest_at: "2026-12-22T12:00:00Z", preset_id: "ey", preset_version: "1.0.0" } })
      return
    }
    if (path === `/shoots/${SHOOT}/frames` && method === "GET") {
      await route.fulfill({ json: { frames } })
      return
    }
    const frameGet = path.match(/^\/frames\/([^/]+)$/)
    if (frameGet && method === "GET") {
      const frame = frames.find((item) => item.id === frameGet[1]) || frames[0]
      await route.fulfill({ json: { ...frame, prediction: prediction(frame.id) } })
      return
    }
    if (path === "/settings") {
      await route.fulfill({ json: { blinkfix_enabled: false } })
      return
    }
    if (path === "/presets/ey") {
      await route.fulfill({ json: { display_name: "Starter Profile", version: "1.0.0" } })
      return
    }
    if (path === "/status") {
      await route.fulfill({ json: { model: "local" } })
      return
    }
    if (path.endsWith("/flag") && method === "POST") {
      const id = path.split("/")[2]
      const frame = frames.find((item) => item.id === id) || frames[0]
      await route.fulfill({ json: frame })
      return
    }
    if (path.includes("/overrides") && method === "POST") {
      await route.fulfill({ json: prediction(frames[0].id) })
      return
    }
    if (path.includes("/geometry") && method === "POST") {
      await route.fulfill({ json: prediction(frames[0].id) })
      return
    }
    if (path.match(/\/photos\/[^/]+\/retouch\/prepare/) && method === "POST") {
      await route.fulfill({ json: { faces: [{ index: 0, bbox: [0.35, 0.18, 0.28, 0.32] }] } })
      return
    }
    if (path === "/presets" && method === "GET") {
      await route.fulfill({
        json: {
          presets: [
            { id: "ey", name: "Starter Profile", display_name: "Starter Profile", version: "1.0.0", status: "active" },
            { id: "clean-editorial", name: "Clean Editorial", display_name: "Clean Editorial", version: "1.0.0", status: "active", starter: true },
          ],
        },
      })
      return
    }
    if (path.includes("/intensity") || path.includes("/auto-straighten") || path.includes("/smart-crop") || path.includes("/match-look") || path.includes("/local-adjust")) {
      await route.fulfill({ json: { intensity: 1, frames: [], count: 0, apply: false, angle: 0, crop: null, recipe: null, local: { subject: 0, background: 0, skin: 0 } } })
      return
    }
    await route.fulfill({ status: 200, json: {} })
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
      const images = [...document.querySelectorAll<HTMLImageElement>("img[data-photo-img]")].filter((img) => {
        const rect = img.getBoundingClientRect()
        return rect.width > 2 && rect.height > 2 && img.naturalWidth > 0
      })
      for (const img of images) {
        const paint = painted(img)
        const slot = slotFor(img)
        const box = (slot || img).getBoundingClientRect()
        const naturalAspect = paint.nw / paint.nh
        const paintedAspect = paint.width / Math.max(paint.height, 0.0001)
        const aspectError = Math.abs(paintedAspect - naturalAspect) / naturalAspect
        const contained =
          paint.left >= box.left - 0.5 &&
          paint.right <= box.right + 0.5 &&
          paint.top >= box.top - 0.5 &&
          paint.bottom <= box.bottom + 0.5
        rows.push({
          surface,
          viewport,
          aspect: `${paint.nw}x${paint.nh}`,
          naturalAspect,
          paintedAspect,
          aspectError,
          contained,
        })
      }
      return rows
    },
    { surface, viewport },
  )
}

async function assertNoPageOverflow(page: Page) {
  const overflow = await page.evaluate(() => {
    const root = document.documentElement
    return { scrollWidth: root.scrollWidth, clientWidth: root.clientWidth, bodyScroll: document.body.scrollWidth, bodyClient: document.body.clientWidth }
  })
  expect(overflow.scrollWidth, "documentElement horizontal overflow").toBeLessThanOrEqual(overflow.clientWidth)
  expect(overflow.bodyScroll, "body horizontal overflow").toBeLessThanOrEqual(overflow.bodyClient + 1)
}

async function assertNoOverlap(page: Page, selector: string) {
  const overlaps = await page.evaluate((sel) => {
    const nodes = [...document.querySelectorAll<HTMLElement>(sel)].filter((node) => {
      const rect = node.getBoundingClientRect()
      return rect.width > 2 && rect.height > 2
    })
    const hits: string[] = []
    for (let i = 0; i < nodes.length; i += 1) {
      const a = nodes[i].getBoundingClientRect()
      for (let j = i + 1; j < nodes.length; j += 1) {
        const b = nodes[j].getBoundingClientRect()
        const overlap = !(a.right <= b.left + 0.5 || b.right <= a.left + 0.5 || a.bottom <= b.top + 0.5 || b.bottom <= a.top + 0.5)
        if (overlap) hits.push(`${sel} ${i} overlaps ${j}`)
      }
    }
    return hits
  }, selector)
  expect(overlaps, overlaps.join("; ")).toEqual([])
}

test.describe.configure({ mode: "serial" })

test("pixel-perfect photographs across aspects and viewports", async ({ page }) => {
  const ART = process.env.CURSOR_AGENT_STORE
    ? join(process.env.CURSOR_AGENT_STORE, "artifacts", "wave3-ui")
    : test.info().outputPath("wave3-ui")
  mkdirSync(ART, { recursive: true })
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  page.on("console", (msg) => {
    if (msg.type() === "error") consoleErrors.push(msg.text())
  })
  page.on("pageerror", (err) => pageErrors.push(err.message))

  await mockEngine(page)
  const all: Measure[] = []

  for (const viewport of VIEWPORTS) {
    await page.setViewportSize(viewport)
    const tag = `${viewport.width}x${viewport.height}`

    await page.goto(`/shoots/${SHOOT}/cull`)
    await expect(page.getByTestId("cull-tile").first()).toBeVisible({ timeout: 20_000 })
    await expect(page.locator("img[data-photo-img]").first()).toBeVisible()
    await page.waitForTimeout(250)
    all.push(...(await measureSurface(page, "grid", tag)))
    await assertNoPageOverflow(page)
    await assertNoOverlap(page, "[data-testid='cull-tile']")
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "01-cull-grid-mixed-aspects.png"), fullPage: false })
    }

    await page.getByTestId("cull-tile").first().click()
    await expect(page.getByTestId("loupe-image")).toBeVisible()
    await expect(page.getByTestId("filmstrip")).toBeVisible()
    await page.waitForTimeout(250)
    all.push(...(await measureSurface(page, "loupe", tag)))
    all.push(...(await measureSurface(page, "filmstrip", tag)))
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "02-loupe-filmstrip.png"), fullPage: false })
    }

    await page.keyboard.press("c")
    await expect(page.getByTestId("compare-view")).toBeVisible()
    await page.waitForTimeout(250)
    all.push(...(await measureSurface(page, "compare", tag)))
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "04-compare-view.png"), fullPage: false })
    }

    await page.goto(`/shoots/${SHOOT}/edit/${ASPECTS[0].id}`)
    await expect(page.getByTestId("after-image")).toBeVisible({ timeout: 20_000 })
    await expect(page.getByTestId("filmstrip-frame").first()).toBeVisible()
    await page.waitForTimeout(250)
    all.push(...(await measureSurface(page, "edit", tag)))
    await assertNoPageOverflow(page)
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "03-edit-darkroom.png"), fullPage: false })
    }

    await page.getByTestId("view-split").click()
    await expect(page.getByTestId("compare")).toBeVisible()
    await page.waitForTimeout(200)
    all.push(...(await measureSurface(page, "split-wipe", tag)))

    await page.getByTestId("crop-tool").click()
    await expect(page.getByTestId("crop-panel")).toBeVisible()
    await page.waitForTimeout(200)
    all.push(...(await measureSurface(page, "crop", tag)))

    await page.getByTestId("touchup-tool").click()
    await expect(page.getByTestId("touchup-stage")).toBeVisible()
    await page.waitForTimeout(300)
    all.push(...(await measureSurface(page, "touchup", tag)))
    await assertNoPageOverflow(page)

    await page.keyboard.press("?")
    await expect(page.getByTestId("shortcut-sheet")).toBeVisible()
    if (viewport.width === 1440) {
      await page.screenshot({ path: join(ART, "05-shortcuts-hud.png"), fullPage: false })
    }
    await page.keyboard.press("Escape")
  }

  const failures = all.filter((row) => row.aspectError > 0.005 || !row.contained)
  const byAspect = new Map<string, number>()
  for (const row of all) {
    byAspect.set(row.aspect, Math.max(byAspect.get(row.aspect) || 0, row.aspectError))
  }
  const report = {
    samples: all.length,
    maxAspectError: all.reduce((max, row) => Math.max(max, row.aspectError), 0),
    byAspect: Object.fromEntries(byAspect),
    failures,
    consoleErrors,
    pageErrors,
  }
  writeFileSync(join(ART, "pixel-audit.json"), JSON.stringify(report, null, 2))

  expect(pageErrors, pageErrors.join("\n")).toEqual([])
  expect(consoleErrors.filter((text) => !text.includes("404")), consoleErrors.join("\n")).toEqual([])
  expect(all.length, "expected photographs on every surface").toBeGreaterThan(40)
  expect(failures, JSON.stringify(failures.slice(0, 12), null, 2)).toEqual([])
})
