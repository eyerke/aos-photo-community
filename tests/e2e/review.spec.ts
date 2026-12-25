import { expect, test } from "@playwright/test"

test("filtered review keeps its place, keyboard navigation and density", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Use an isolated sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {frame_count:number})=>s.frame_count > 2)
  const path = "/shoots/"+sample.id
  const {frames} = await (await page.request.get("/engine"+path+"/frames")).json()
  const t = (id:string)=>page.getByTestId(id)
  await page.goto(path+"/cull")
  const find = page.getByRole("searchbox",{name:"Find a photo"})
  await find.fill("no-such-file.abc")
  await expect(t("cull-tile")).toHaveCount(0)
  await page.getByText("Show all photos",{exact:true}).click()
  await page.getByLabel("Thumbnail size").press("ArrowLeft")
  const size = await page.getByLabel("Thumbnail size").inputValue()
  await find.fill(frames[1].filename)
  await t("cull-tile").first().click()
  await expect(t("loupe-filename")).toHaveText(frames[1].filename)
  await expect(page.getByLabel("Next photo")).toBeDisabled()
  await page.getByLabel("Back to grid").click()
  await expect(find).toHaveValue(frames[1].filename)
  await expect(page.getByLabel("Thumbnail size")).toHaveValue(size)
  await find.press("Escape")
  await t("cull-tile").nth(1).click()
  await expect(t("loupe-image")).toBeVisible()
  await page.getByRole("button", {name:"200%",exact:true}).click()
  await expect.poll(()=>t("loupe-image").evaluate(node=>{
    const image=node as HTMLImageElement
    return image.naturalWidth > 0 && Math.abs(image.clientWidth - 2 * image.naturalWidth) < 2
  })).toBe(true)
  await page.getByRole("button", {name:"Fit",exact:true}).click()
  let reloads=0
  page.on("request",req=>{if(req.url().endsWith(path+"/frames"))reloads++})
  await page.keyboard.press("ArrowRight")
  await expect(t("loupe-filename")).toHaveText(frames[2].filename)
  expect(reloads).toEqual(0)
  for (const width of [320,390,768,1024,1440]) {
    await page.setViewportSize({width,height:800})
    for (const id of ["pick","reject"]) await expect(t(id)).toBeInViewport({ratio:1})
  }
  await page.keyboard.press("Escape")
  await expect(t("cull-tile").nth(2)).toHaveAttribute("data-focused","true")
})

test("large filmstrips mount a window and let reviewers reach the last photo", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Use an isolated sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const path = "/shoots/"+shoots[0].id
  const {frames} = await (await page.request.get("/engine"+path+"/frames")).json()
  const many = Array.from({length:2000},(_,i)=>({...frames[0],id:"sample-"+i,filename:i+".jpg"}))
  await page.route("**/engine"+path+"/frames",route=>route.fulfill({json:{frames:many}}))
  await page.route("**/engine/frames/sample-*/**",route=>route.continue({url:route.request().url().replace(/sample-\d+/,frames[0].id)}))
  await page.goto(path+"/loupe/sample-1500")
  const strip = page.getByTestId("filmstrip")
  await expect(strip.getByLabel("1500.jpg")).toBeInViewport()
  expect(await page.getByTestId("filmstrip-slot").count()).toBeLessThan(80)
  await strip.evaluate(e=>{e.scrollLeft=e.scrollWidth})
  await strip.getByLabel("1999.jpg").click()
  await expect(page.getByTestId("loupe-filename")).toHaveText("1999.jpg")
  await expect(page.getByLabel("Next photo")).toBeDisabled()
})
