import { expect, test } from "@playwright/test"

test("preview multiple formats and reconnect to the same export after reload", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {frame_count:number; status:string}) => s.status==="edited" && s.frame_count > 2)
  const t = (id: string) => page.getByTestId(id)
  await page.goto("/shoots/" + sample.id + "/edit")
  await expect(t("open-export")).toBeEnabled()
  let starts = 0, lists = 0, attempts = 0
  page.on("request", request => {
    if (request.url().endsWith("/export/delivery") && request.method() === "POST") starts++
    if (new URL(request.url()).pathname.endsWith("/frames")) lists++
  })
  await page.route("**/export/delivery/jobs/*", route =>
    ++attempts <= 4 ? route.fulfill({status: 503, json: {detail: "Offline"}}) : route.continue())
  await t("open-export").click()
  await t("export-preset-archive").click()
  await expect(t("delivery-count")).toHaveText("1 photo · 2 files")
  await t("export-template").fill("{seq:999999999d}")
  await expect(t("export-confirm")).toBeDisabled()
  await page.getByLabel("Naming pattern").selectOption("{shoot}_{seq:04d}")
  await expect(t("export-filename-preview")).toContainText("_0001.tif")
  await expect(t("export-filename-preview")).toContainText("_0001.jpg")
  for (const [width, height] of [[320,568], [740,390], [1440,900]]) {
    await page.setViewportSize({width,height})
    await expect(t("export-confirm")).toBeInViewport({ratio: 1})
    expect(await t("export-dialog").evaluate(el => Array.from(el.children).every(child => child.scrollWidth <= child.clientWidth + 1))).toBe(true)
  }
  expect(lists).toBe(0)
  await t("export-confirm").click()
  await expect(page.getByText("Reconnecting to your export…")).toBeVisible()
  await expect(t("export-confirm")).toHaveCount(0)
  const check = page.getByRole("button", {name: "Check status"})
  await expect(check).toBeVisible()
  await page.reload()
  await t("open-export").click()
  await check.click()
  await expect(t("export-summary")).toContainText("2 files", {timeout: 90000})
  expect(starts).toBe(1)
  await page.getByRole("button", {name:"New export"}).click()
  await expect(t("export-confirm")).toBeEnabled()
})

test("a storage pause never shows success and resumes the original job", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {frame_count:number; status:string}) => s.status==="edited" && s.frame_count > 2)
  const t = (id: string) => page.getByTestId(id)
  const requests: unknown[] = []
  await page.route("**/export/delivery/presets", async route => {
    const response = await route.fetch()
    await route.fulfill({response, json: {...await response.json(), storage: {free_bytes: 500000000, reserve_bytes: 1024 ** 3}}})
  })
  await page.route("**/export/delivery", route => {
    requests.push(route.request().postDataJSON())
    return route.fulfill({json: {job_id: "storage-" + requests.length}})
  })
  await page.route("**/export/delivery/jobs/storage-*", route => {
    const paused = requests.length === 1
    const files = paused ? ["/output/web/photo.jpg"] : ["/output/web/photo.jpg", "/output/print/photo.jpg"]
    return route.fulfill({json: {
      status:"done", job_id:"storage-" + requests.length, file_count:files.length,
      completed:files.length, total:2, output_folder:"/output",
      result:{files, low_space:paused, remaining:paused ? [["photo", "print", null]] : []},
    }})
  })
  await page.setViewportSize({width:320,height:568})
  await page.goto("/shoots/" + sample.id + "/edit")
  await t("open-export").click()
  await expect(t("delivery-storage")).toContainText("GiB")
  await t("export-preset-web").click()
  await t("export-confirm").click()
  await expect(t("export-resume")).toBeInViewport({ratio:1})
  await expect(t("export-dialog")).toContainText("1 file saved")
  await expect(t("export-summary")).toHaveCount(0)
  await t("export-resume").click()
  await expect(t("export-summary")).toContainText("2 files")
  expect(requests).toHaveLength(2)
  expect(requests[1]).toEqual({resume_job:"storage-1"})
})

test("Mac Share sends the completed job and image count only, and recovers on failure", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {frame_count:number; status:string}) => s.status==="edited" && s.frame_count > 2)
  await page.addInitScript(() => {
    Object.assign(window, {
      isTauri: true,
      __TAURI_INTERNALS__: { async invoke(command: string, args: unknown) {
        if (command === "share_delivery") {
          document.body.dataset.share = JSON.stringify(args)
          throw new Error("Unavailable")
        }
      }},
    })
  })
  await page.route("**/export/delivery", route => route.fulfill({json:{job_id:"job_share"}}))
  await page.route("**/export/delivery/jobs/job_share", route => route.fulfill({json:{
    job_id:"job_share", finder:true, status:"done", file_count:3, output_folder:"/output",
    total:2, completed:2, result:{files:["A.jpg","B.tif","B.xmp"],identities:[[1],[2],[3]]},
  }}))
  await page.goto("/shoots/"+sample.id+"/edit")
  const t = (id: string) => page.getByTestId(id)
  await t("open-export").click()
  await t("export-confirm").click()
  await expect(t("export-share")).toHaveText("Share 2…")
  for (const width of [320, 1100, 1440]) {
    await page.setViewportSize({width, height: 720})
    await expect(t("export-share")).toBeInViewport({ratio:1})
    await expect(t("export-reveal")).toBeInViewport({ratio:1})
  }
  await t("export-share").focus()
  await page.keyboard.press("Enter")
  await expect(t("export-dialog").getByRole("alert")).toContainText("Couldn’t open Share")
  expect(await page.locator("body").getAttribute("data-share")).toBe(JSON.stringify({job:"job_share", count:2}))
  await expect(t("export-share")).toBeEnabled()
  await expect(t("export-reveal")).toBeEnabled()
})
