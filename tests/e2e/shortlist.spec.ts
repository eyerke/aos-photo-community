import { test, expect } from "@playwright/test"

test("preview a shortlist and expand it without locking AI choices", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated sample library")
  const t = (id: string) => page.getByTestId(id)
  await page.setViewportSize({width: 1280, height: 800})
  await page.goto("/import")
  await t("use-sample").click()
  await expect(t("import-path")).not.toHaveValue("")
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3, { timeout: 60000 })
  if (!await t("select-top-n").isVisible()) await t("run-cull").click()
  await t("select-top-n").click()
  await t("exact-keep").fill("1")
  await expect(t("cull-target-result")).toContainText("→ 1 pick")
  await page.screenshot({path: test.info().outputPath("shortlist.png")})
  await t("apply-exact").click()
  await expect(t("cull-tile")).toHaveCount(1)
  await t("select-top-n").click()
  await page.getByRole("button", {name: /Exact count/}).click()
  await page.getByLabel("Target unit").selectOption("percent")
  await t("exact-keep").fill("67")
  await expect(t("cull-target-result")).toContainText("1 → 2 picks")
  await t("apply-exact").click()
  await expect(t("cull-tile")).toHaveCount(2)
  await t("top-n-note").getByText("Show all").click()
  await expect(t("cull-tile")).toHaveCount(3)
})

test("review photos, override one pick, reload and undo the shortlist",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1","Requires an isolated sample library")
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/import?sample=1")
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const flags=async()=>{
    const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
    return frames.map((f:{pick:number;locked_manual:number;rating:number;filename:string})=>
      ({pick:f.pick,locked:f.locked_manual,rating:f.rating,name:f.filename}))
  }
  const before=await flags()
  await t("select-top-n").click()
  const sheet=t("cull-targets-sheet")
  await sheet.getByRole("button",{name:/Exact count/}).click()
  await t("exact-keep").fill("1")
  const cards=t("shortlist-photos").getByRole("button")
  await expect(cards).toHaveCount(1)
  const first=await cards.first().innerText()
  await cards.first().click()
  const preview=sheet.getByTestId("shortlist-preview")
  await expect(preview).toBeVisible()
  const originalName=await preview.getAttribute("alt")
  await preview.dblclick()
  const overview=sheet.getByTestId("preview-map")
  await expect(overview).toBeVisible()
  await overview.press("ArrowRight")
  await expect(preview).toHaveAttribute("alt",originalName!)
  const offset=()=>preview.evaluate(img=>img.getBoundingClientRect().left)
  const shifted=await offset()
  await overview.press("Enter")
  await expect.poll(offset).toBeGreaterThan(shifted)
  await page.keyboard.press("Escape")
  await expect(overview).toHaveCount(0)
  await expect(preview).toBeVisible()
  expect(await flags()).toEqual(before)
  await sheet.getByText("Leave out",{exact:true}).click()
  await expect(cards).toHaveCount(1)
  await expect(cards.first()).not.toHaveText(first)
  const replacement=await cards.first().innerText()
  await cards.first().click()
  await sheet.getByText("Pin to shortlist",{exact:true}).click()
  await expect(cards.first()).toContainText("Pinned")
  await sheet.getByLabel("Skip closed or partial eye warnings").check()
  await expect(cards.first()).toContainText(replacement)
  for(const width of [320,390,740,1100]){
    await page.setViewportSize({width,height:720})
    expect(await sheet.evaluate(el=>Array.from(el.children).every(node=>node.scrollWidth<=node.clientWidth+1))).toBe(true)
  }
  expect(await flags()).toEqual(before)
  await t("apply-exact").click()
  await expect(t("top-n-note")).toBeVisible()
  const after=await flags()
  expect(after.filter((f:{pick:number})=>f.pick===1).map((f:{name:string})=>f.name)).toEqual([replacement])
  await page.reload()
  await t("select-top-n").click()
  await sheet.getByText("Undo last shortlist").click()
  await expect(sheet).toHaveCount(0)
  expect(await flags()).toEqual(before)
})

test("shortlist separates uncertain eyes from blink warnings and no-face photos",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires a disposable library")
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/import?sample=1")
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const eyes=["cant_tell","open","no_faces"]
  const group=[
    {bbox:[.12,.2,.14,.18],eye_open_score:.92},
    {bbox:[.42,.25,.13,.17],eye_open_score:.4},
    {bbox:[.86,.35,.16,.18],eye_open_score:.1},
  ]
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({
    json:{frames:frames.map((f:{id:string},i:number)=>({...f,eyes:eyes[i],faces:i===1?group:[],blink_faces:[]}))}
  }))
  await page.route("**/engine"+path+"/select-top",route=>{
    const {avoid_blinks,preview}=route.request().postDataJSON()
    expect(preview).toBe(true)
    const ids=frames.map((f:{id:string})=>f.id)
    const selected=avoid_blinks?[ids[0],ids[2]]:ids
    return route.fulfill({json:{
      selected:selected.length,scenes:1,missing_scenes:0,added:0,removed:0,locked:0,
      available_ids:ids,selected_ids:selected,added_ids:[],removed_ids:[],
      warning_ids:avoid_blinks?[]:[ids[1]],locked_ids:[],revision:String(avoid_blinks),
    }})
  })
  await page.reload()
  await t("select-top-n").click()
  const sheet=t("cull-targets-sheet")
  await sheet.getByRole("button",{name:"Check eyes 1"}).click()
  const card=sheet.getByRole("button",{name:/Group eye warning/})
  await card.click()
  const state=t("shortlist-face-state")
  await page.keyboard.press("f")
  await expect(state).toHaveText("Face 1 / 3 · Closed")
  await expect.poll(()=>t("shortlist-preview").evaluate(img=>img.clientWidth>img.parentElement!.clientWidth)).toBe(true)
  // The warning face extends beyond the right edge of the original.
  // Verify that its visible center is actually on screen after the zoom.
  await expect.poll(()=>t("shortlist-preview").evaluate(img=>{
    const photo=img.getBoundingClientRect(), stage=img.parentElement!.getBoundingClientRect()
    const x=photo.x+.93*photo.width, y=photo.y+.44*photo.height
    const mark=img.parentElement!.querySelector('[data-testid="active-face"]')?.getBoundingClientRect()
    return !!mark && mark.left>=stage.left && mark.right<=stage.right &&
      x>=mark.left && x<=mark.right && y>=mark.top && y<=mark.bottom
  })).toBe(true)
  await page.keyboard.press("Shift+f")
  await expect(state).toHaveText("Face 3 / 3 · Open")
  await sheet.getByRole("button",{name:"Previous face"}).click()
  await expect(state).toHaveText("Face 2 / 3 · Partial")
  await page.keyboard.press("Escape")
  await expect(sheet.getByTestId("active-face")).toHaveCount(0)
  await sheet.getByRole("button",{name:"Inspect 3 faces"}).click()
  await expect(state).toHaveText("Face 1 / 3 · Closed")
  await page.setViewportSize({width:320,height:720})
  expect(await state.evaluate(el=>el.parentElement!.clientWidth<=el.parentElement!.parentElement!.clientWidth)).toBe(true)
  await sheet.getByRole("button",{name:"Fit",exact:true}).click()
  await page.keyboard.press("Escape")
  await expect(card).toBeFocused()
  const filter=sheet.getByRole("button",{name:"Uncertain eyes 1"})
  await filter.click()
  const photos=t("shortlist-photos").getByRole("button")
  await expect(photos).toHaveCount(1)
  await expect(photos).toHaveAccessibleName(/Eye state uncertain/)
  await photos.click()
  await expect(sheet.getByText(/Eye state uncertain/)).toBeVisible()
  await sheet.getByLabel("Skip closed or partial eye warnings").check()
  await expect(sheet.getByRole("button",{name:"Check eyes 0"})).toBeVisible()
  await filter.click()
  await expect(photos).toHaveCount(1)
  await expect(photos).toContainText(frames[0].filename)
})
