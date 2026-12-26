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
  page.on("request",req=>{if(new URL(req.url()).pathname.endsWith(path+"/frames"))reloads++})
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
  const path = "/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count>0).id
  const {frames} = await (await page.request.get("/engine"+path+"/frames")).json()
  const many = Array.from({length:2000},(_,i)=>({...frames[0],id:"sample-"+i,filename:i+".jpg"}))
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames:many}}))
  await page.route("**/engine/frames/sample-*/**",route=>route.continue({url:route.request().url().replace(/sample-\d+/,frames[0].id)}))
  await page.goto(path+"/loupe/sample-1500")
  const strip = page.getByTestId("filmstrip")
  await expect(strip.getByLabel("1500.jpg")).toBeInViewport()
  expect(await page.getByTestId("filmstrip-slot").count()).toBeLessThan(80)
  const left=await strip.evaluate(e=>e.scrollLeft)
  await strip.hover()
  await page.mouse.wheel(0,340)
  await expect.poll(()=>strip.evaluate(e=>e.scrollLeft)).toBeGreaterThan(left)
  await strip.evaluate(e=>{e.scrollLeft=e.scrollWidth})
  await strip.getByLabel("1999.jpg").click()
  await expect(page.getByTestId("loupe-filename")).toHaveText("1999.jpg")
  await expect(page.getByLabel("Next photo")).toBeDisabled()
})

test("jump searches a large Loupe queue without moving the active photo on cancel",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Use an isolated sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const path="/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count>0).id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const many=Array.from({length:5000},(_,i)=>({...frames[0],id:"jump-"+i,filename:"Beach_"+i+".jpg",rating:i===4444?5:2}))
  await page.route("**/engine"+path+"/frames?review=true",r=>r.fulfill({json:{frames:many}}))
  await page.route("**/engine/frames/jump-*/**",r=>r.continue({url:r.request().url().replace(/jump-\d+/,frames[0].id)}))
  const t=(id:string)=>page.getByTestId(id)
  await page.goto(path+"/loupe/jump-2450")
  await expect(t("loupe-filename")).toHaveText("Beach_2450.jpg")
  await page.keyboard.press("j")
  const picker=t("photo-jump")
  const input=picker.getByRole("combobox")
  await expect(input).toBeFocused()
  await expect(picker.getByRole("option",{selected:true})).toBeInViewport()
  expect(await picker.getByRole("option").count()).toBeLessThan(20)
  await input.fill("#5000")
  await expect(picker.getByRole("option")).toContainText("Beach_4999.jpg")
  await input.press("Escape")
  await expect(picker).toBeHidden()
  await expect(t("loupe-filename")).toHaveText("Beach_2450.jpg")
  await t("jump-trigger").click()
  await picker.getByText("4★ & up").click()
  await expect(picker.getByRole("option")).toHaveCount(1)
  await input.press("Enter")
  await expect(t("loupe-filename")).toHaveText("Beach_4444.jpg")
  await expect(t("filmstrip").getByLabel("Beach_4444.jpg")).toBeInViewport()
})

test("eye swaps guard both ratings and recover from a stale decision", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Use an isolated sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const path="/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count>=3).id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const [hero,alt]=frames
  Object.assign(hero,{group_id:"pair",eyes:"closed",open_eye_alternate_id:alt.id,locked_manual:0,pick:1,rating:5})
  Object.assign(alt,{group_id:"pair",eyes:"closed",locked_manual:0,pick:-1,rating:2,blur:0,misfire:0,duplicate_of:null})
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
  const button=page.getByTestId("swap-open-eye")
  const note=page.getByTestId("blink-note")
  const calls:unknown[]=[]
  let release!:()=>void
  const hold=new Promise<void>(resolve=>{release=resolve})
  await page.route("**/swap-alternate",async route=>{
    calls.push(route.request().postDataJSON())
    if(calls.length===1){
      await hold
      await route.fulfill({status:400,json:{detail:{message:"A decision changed."}}})
    }else{
      await route.fulfill({json:{frame:{...hero,pick:-1,rating:2,locked_manual:1},
        alternate:{...alt,pick:1,rating:5,locked_manual:1}}})
    }
  })
  await page.goto(path+"/loupe/"+hero.id)
  await expect(page.getByTestId("loupe-filename")).toHaveText(hero.filename)
  await expect(button).toHaveCount(0)
  await page.keyboard.press("Shift+s")
  expect(calls).toHaveLength(0)
  alt.eyes="open"
  await page.reload()
  await expect(button).toBeVisible()
  await page.keyboard.press("Shift+s")
  await expect(button).toBeDisabled()
  await page.keyboard.press("Shift+s")
  release()
  await expect(note).toHaveText("A decision changed.")
  expect(calls).toEqual([{[hero.id]:[1,5,0],[alt.id]:[-1,2,0]}])
  await button.click()
  await expect(note).toContainText(alt.filename)
  expect(calls).toHaveLength(2)
})
