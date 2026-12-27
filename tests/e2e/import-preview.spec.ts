import { expect, test } from "@playwright/test"

test.beforeEach(() => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Use an isolated library")
})

test("changing folders cancels stale scans and retry checks the same path", async ({page}) => {
  const t = (id:string) => page.getByTestId(id)
  let checks = 0
  await page.route("**/import/inspect?**", async route => {
    const path = new URL(route.request().url()).searchParams.get("path")
    if (path === "/slow") await new Promise(resolve => setTimeout(resolve, 1400))
    if (path === "/new" && ++checks === 1) return route.fulfill({status:400,json:{detail:"Unavailable"}})
    return route.fulfill({json:{
      count:path === "/slow" ? 11 : 3, formats:{ARW:2, NEF:1}, suffix:"ARW", cameras:[],
      excluded:5, excluded_jpegs:4, previews:[],
    }})
  })
  await page.goto("/import")
  const pending = page.waitForRequest(request => request.url().includes("/import/inspect?"))
  await t("import-path").fill("/slow")
  await pending
  await t("import-path").fill("/new")
  await expect(t("start-import")).toBeDisabled()
  await t("retry-folder").click()
  await expect(t("folder-feedback")).toContainText("2 ARW · 1 NEF")
  await expect(t("folder-feedback")).toContainText("4 JPEGs excluded")
  await expect(t("start-import")).toBeEnabled()
  await t("import-path").fill("")
  await expect(t("folder-feedback")).toBeEmpty()
  await expect(t("start-import")).toBeDisabled()
})

test("preview, import and reconnect without creating a second shoot", async ({page}) => {
  const t = (id:string) => page.getByTestId(id)
  let attempts = 0, starts = 0
  page.on("request", request => {
    if (request.method() === "POST" && request.url().endsWith("/engine/shoots")) starts++
  })
  await page.route("**/engine/jobs/*", route => ++attempts <= 2 ?
    route.fulfill({status:503,json:{detail:"Offline"}}) : route.continue())
  await page.goto("/import?sample=1")
  await expect(t("import-contact").locator("img")).toHaveCount(3)
  await expect.poll(() => t("import-contact").locator("img").evaluateAll(images =>
    images.every(image => (image as HTMLImageElement).naturalWidth > 0))).toBe(true)
  for (const [width,height] of [[320,568],[390,844],[740,390],[1024,768],[1440,900]]) {
    await page.setViewportSize({width,height})
    await expect(t("start-import")).toBeInViewport({ratio:1})
    expect(await page.locator(".studio-import").evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  }
  await page.getByLabel("Shoot name").fill("Reconnect test")
  await t("start-import").click()
  await expect(page.getByText("Reconnecting to your import…")).toBeVisible()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:90000})
  expect(starts).toBe(1)
})

test("paired JPEG choice changes totals, stays local to one folder and reaches import",async({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  await page.route("**/import/inspect?**",route=>route.fulfill({json:{
    count:3,formats:{ARW:2,JPEG:1},cameras:[],excluded:2,excluded_jpegs:1,
    pair_examples:["Ceremony/001.jpg"],previews:[],
  }}))
  await page.route("**/engine/shoots",r=>r.request().method()==="POST" ?
    r.fulfill({json:{job_id:"mixed-test"}}):r.continue())
  await page.route("**/engine/jobs/mixed-test",r=>r.fulfill({json:{
    status:"done",result:{shoot_id:"demo",imported:3,skipped:["notes.txt","empty.jpg"],
      skip_reasons:{"notes.txt":"Other file","empty.jpg":"Empty file"}},
  }}))
  await page.goto("/import")
  // Confirm the text entry itself before waiting on a result that exists
  // only after the debounced folder scan finishes.
  const path=t("import-path")
  await path.click()
  await expect(path).toBeFocused()
  await path.fill("/one")
  await expect(path).toHaveValue("/one")
  const include=page.getByRole("checkbox",{name:"Include 1 paired JPEG"})
  await include.check()
  await expect(t("folder-feedback")).toContainText("4 photos found")
  await expect(t("folder-feedback")).toContainText("2 ARW · 2 JPEG")
  await path.fill("/two")
  await expect(path).toHaveValue("/two")
  await expect(include).not.toBeChecked()
  await expect(t("folder-feedback")).toContainText("3 photos found")
  await include.check()
  const started=page.waitForRequest(r=>r.method()==="POST"&&r.url().endsWith("/engine/shoots"))
  await t("start-import").click()
  expect((await started).postDataJSON().include_pairs).toBe(true)
  await page.getByText("2 files skipped").click()
  await page.getByLabel("Find skipped files").fill("empty file")
  await expect(page.locator(".import-skipped li")).toHaveCount(1)
  await expect(page.locator(".import-skipped li")).toContainText("empty.jpg")
})
