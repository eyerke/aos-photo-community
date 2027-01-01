import { execFileSync } from "node:child_process"
import { realpathSync } from "node:fs"

import { test, expect, type Locator } from "@playwright/test"

async function showOptions(sheet: Locator) {
  const toggle=sheet.getByRole("button",{name:"Options",exact:true})
  if(await toggle.getAttribute("aria-expanded")==="false")await toggle.click()
}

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
  await expect(t("cull-target-result")).toContainText("→ 1 flagged photo")
  await page.screenshot({path: test.info().outputPath("shortlist.png")})
  await t("apply-exact").click()
  await expect(t("cull-tile")).toHaveCount(1)
  await t("select-top-n").click()
  await showOptions(t("cull-targets-sheet"))
  await page.getByRole("button", {name: /Exact count/}).click()
  await page.getByLabel("Target unit").selectOption("percent")
  await t("exact-keep").fill("67")
  await expect(t("cull-target-result")).toContainText("1 → 2 flagged photos")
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
  await showOptions(sheet)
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
  await showOptions(sheet)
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
  // The blink filter in this fixture reduces three photos to two. Only
  // Variety may accept that shortfall. Exact must block it.
  await showOptions(sheet)
  await sheet.getByRole("button",{name:"Variety",exact:true}).click()
  await t("exact-keep").fill("3")
  const filters=sheet.getByLabel("More filters")
  await expect(filters.locator("option[value='Check eyes']")).toHaveText("Check eyes 1")
  await filters.selectOption("Check eyes")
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
  await expect(filters.locator("option[value='Uncertain eyes']")).toHaveText("Uncertain eyes 1")
  await filters.selectOption("Uncertain eyes")
  const photos=t("shortlist-photos").getByRole("button")
  await expect(photos).toHaveCount(1)
  await expect(photos).toHaveAccessibleName(/Eye state uncertain/)
  await photos.click()
  await expect(sheet.getByText(/Eye state uncertain/)).toBeVisible()
  await sheet.getByLabel("Skip closed or partial eye warnings").check()
  await expect(filters.locator("option[value='Check eyes']")).toHaveText("Check eyes 0")
  await filters.selectOption("Uncertain eyes")
  await expect(photos).toHaveCount(1)
  await expect(photos).toContainText(frames[0].filename)
  await sheet.getByRole("button",{name:"Exact count",exact:true}).click()
  await expect(t("apply-exact")).toBeDisabled()
  await expect(t("cull-target-result")).toContainText("The proposed photos changed")
})

test("Cancel never moves onto Keep as the shortlist arrives",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Disposable catalog only")
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/import?sample=1")
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:60000})
  if(!await t("select-top-n").isVisible())await t("run-cull").click()
  const sheet=t("cull-targets-sheet")
  const cancel=sheet.getByRole("button",{name:"Cancel",exact:true})
  let commits=0
  let release=()=>{}
  let pending=false
  await page.route("**/select-top",async route=>{
    if(!route.request().postDataJSON().preview){commits++;return route.abort()}
    await new Promise<void>(resolve=>{release=resolve;pending=true})
    pending=false
    await route.continue()
  })
  for(const width of [1280,390,320]){
    await page.setViewportSize({width:1280,height:800})
    await t("select-top-n").click()
    await page.setViewportSize({width,height:800})
    await expect.poll(()=>pending).toBe(true)
    await expect(t("apply-exact")).toBeDisabled()
    await cancel.focus()
    const box=(await cancel.boundingBox())!
    const x=box.x+box.width-6, y=box.y+box.height/2
    await page.mouse.move(x,y)
    release()
    await expect(t("apply-exact")).toBeEnabled()
    await expect(cancel).toBeFocused()
    const target=await page.evaluate(({x,y})=>document.elementFromPoint(x,y)?.closest("button")?.textContent,{x,y})
    expect(target).toBe("Cancel")
    expect(await cancel.boundingBox()).toEqual(box)
    await page.mouse.click(x,y)
    await expect(sheet).toHaveCount(0)
    expect(commits).toBe(0)
  }
})

test("Studio previews a numbered shortlist without rebuilding a story and undoes only its flags", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Uses a disposable scored gallery")
  test.setTimeout(75000)
  // A separate shoot matters here. The assistant library deliberately keeps
  // manual locks from earlier reviews, which must take priority over the count.
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3,{timeout:60000})
  const sid=new URL(page.url()).pathname.split("/").at(-2)!
  const base="/engine/shoots/"+sid
  const frames=async()=>(await (await page.request.get(base+"/frames?review=true")).json()).frames
  const before=await frames()
  const calls:string[]=[]
  const writes:unknown[]=[]
  page.on("request",r=>{
    if(r.method()!=="POST")return
    if(r.url().endsWith(base+"/select-top") && !r.postDataJSON().preview)writes.push(r.postDataJSON())
    if(r.url().endsWith("/studio/plan")&&r.postDataJSON().consent)calls.push("online")
    if(r.url().endsWith("/story")||r.url().endsWith("/action"))calls.push("different workflow")
  })
  await page.goto("/shoots/"+sid+"/cull?studio=full")
  const chat=page.getByRole("dialog",{name:"Studio chat"})
  const input=chat.getByLabel("Message Studio")
  const ask=async(text:string)=>{
    await input.fill(text)
    await expect(chat.getByRole("button",{name:"Send message",exact:true})).toBeEnabled()
    await input.press("Enter")
  }
  const sheet=page.getByTestId("cull-targets-sheet")
  const count=sheet.getByTestId("exact-keep")
  const apply=sheet.getByTestId("apply-exact")
  await ask("Give me 723")
  await expect(count).toHaveValue("723")
  await expect(apply).toBeDisabled()
  await sheet.getByRole("button",{name:"Cancel",exact:true}).click()
  await ask("How many photos should I keep?")
  const guide=(await (await page.request.get(base+"/frames?review=true")).json()).shortlist_target
  await expect(count).toHaveValue(guide.suggested?String(guide.suggested):"")
  if(guide.suggested){
    await expect(apply).toBeEnabled()
    await sheet.getByText("Why?",{exact:true}).click()
    await expect(sheet.getByText(/This estimates size only/)).toBeVisible()
    await count.fill("99")
    await expect(apply).toBeDisabled()
    await sheet.getByRole("button",{name:/Suggested ·/}).click()
    await expect(count).toHaveValue(String(guide.suggested))
  }
  await sheet.getByRole("button",{name:"Cancel",exact:true}).click()
  await ask("Select the top 150")
  await expect(count).toHaveValue("150")
  await expect(apply).toBeDisabled()
  await sheet.getByRole("button",{name:"Cancel",exact:true}).click()
  await ask("Shortlist the best 40 from the reception")
  await expect(chat.getByText(/I can preview a shortlist for the whole shoot/)).toBeVisible()
  await expect(sheet).toHaveCount(0)
  await ask("Keep up to 50% with variety")
  await expect(sheet.getByLabel("Target unit")).toHaveValue("percent")
  await expect(count).toHaveValue("50")
  await showOptions(sheet)
  await expect(sheet.getByRole("button",{name:"Variety"})).toHaveAttribute("aria-pressed","true")
  await sheet.getByRole("button",{name:"Cancel",exact:true}).click()
  await ask("Shortlist 1 photo across the day")
  await showOptions(sheet)
  await expect(sheet.getByRole("button",{name:"Timeline"})).toHaveAttribute("aria-pressed","true")
  const endpoint = "**"+base+"/select-top"
  await page.route(endpoint, async route => {
    const response = await route.fetch()
    const body = await response.json()
    await route.fulfill({response, json:{...body, previous_ids:["incorrect-flag"]}})
  })
  await sheet.getByRole("button",{name:"Exact count"}).click()
  await expect(sheet.getByTestId("cull-target-result")).toContainText("flags changed")
  await expect(apply).toBeDisabled()
  await page.unroute(endpoint)
  await sheet.getByRole("button",{name:"Refresh shortlist"}).click()
  await expect(apply).toBeEnabled()
  await expect(apply).toHaveText("Keep 1 photo")
  expect(writes).toHaveLength(0)
  expect(await frames()).toEqual(before)
  await apply.click()
  await expect(chat.getByRole("button",{name:"Undo shortlist",exact:true})).toBeVisible()
  expect(writes).toHaveLength(1)
  expect(writes[0]).toMatchObject({n:1,exact:true,spread:false})
  expect((await frames()).filter((f:{pick:number})=>f.pick===1)).toHaveLength(1)
  await ask("Undo")
  await expect(chat.getByText(/Restored flags on/)).toBeVisible()
  expect(await frames()).toEqual(before)
  expect(calls).toEqual([])
})

test("Chat compares whole originals, groups pending replacements and requires a fresh preview after a conflict", async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Disposable catalog only")
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [a,b,c]=frames.map((f:{id:string})=>f.id)
  const match=[[.23,.35,.2,.3],[.22,.33,.2,.3]]
  const calls:string[]=[]
  const writes:{action:string;revision:string;swaps:string[][]}[]=[]
  let pass=0
  await page.route("**/engine"+path+"/shortlist/alternatives",async route=>{
    const body=route.request().postDataJSON()
    calls.push(body.action)
    if(body.action!=="preview"){
      writes.push(body)
      return route.fulfill({status:409,json:{detail:"The shoot changed. Refresh the shortlist before applying it."}})
    }
    return route.fulfill({json:{flagged:1,revision:"preview"+(++pass),
      photos:Object.fromEntries(frames.map((f:{id:string;filename:string})=>[f.id,{id:f.id,filename:f.filename,eyes:f.id===a?"warning":"open",time:null,faces:[match[0]]}])),
      pairs:[{id:a,options:[{id:b,match,reason:"eyes"},{id:c,match:[],reason:"burst"}]}]}})
  })
  await page.goto(path+"/cull?studio=full")
  const chat=page.getByRole("dialog",{name:"Studio chat"})
  const ask=async(q:string)=>{
    const input=chat.getByLabel("Message Studio")
    await input.fill(q)
    await expect(chat.getByRole("button",{name:"Send message",exact:true})).toBeEnabled()
    await input.press("Enter")
  }
  await ask("Show me better expressions from the reception")
  await expect(chat.getByText(/Compare alternatives for this photo/)).toBeVisible()
  expect(calls).toEqual([])
  await ask("Compare burst alternatives")
  const sheet=page.getByTestId("shortlist-alternatives")
  const button=(name:string)=>sheet.getByRole("button",{name,exact:true})
  await expect(button("Use alternative")).toBeEnabled()
  await expect(sheet.locator(".alt-pair img").first()).toHaveAttribute("src",/tier=original/)
  await page.keyboard.press("f")
  await expect(button("Fit")).toBeVisible()
  await page.keyboard.press("Escape")
  await button("Brighten").click()
  await expect(sheet.getByText(/Brightened for review only/)).toBeVisible()
  await button("Compare "+frames[2].filename).click()
  await expect(button("Use alternative")).toBeEnabled()
  for(const width of [320,700,1280]){
    await page.setViewportSize({width,height:820})
    expect(await sheet.evaluate(e=>e.scrollWidth<=e.clientWidth)).toBe(true)
    expect(await sheet.locator(".alt-compare").evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true)
  }
  await page.keyboard.press("2")
  await button("Review changes (1)").click()
  await expect(button("Remove change to "+frames[2].filename)).toBeVisible()
  expect(writes).toEqual([])
  await button("Switch 1 photo").click()
  await expect(sheet.getByRole("alert")).toContainText("shoot changed")
  expect(writes).toEqual([{action:"apply",revision:"preview1",swaps:[[a,c]]}])
  await button("Clear and refresh").click()
  await expect(button("Use alternative")).toBeEnabled()
  await expect(button("Review changes")).toBeDisabled()
  await button("Close").click()
  await ask("Review long bursts")
  await expect(sheet.getByText(/No flagged photo has four/)).toBeVisible()
  await expect(button("Use alternative")).toHaveCount(0)
  await button("Close").click()
  expect(calls).toEqual(["preview","apply","preview","preview"])
})

test("Check for split bursts stays read only across failures, keyboard navigation and a second check", async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Disposable catalog only")
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [a,b,c]=frames.map((f:{id:string})=>f.id)
  const requests:unknown[]=[]
  await page.route("**/engine"+path+"/clocks",async route=>{
    requests.push(route.request().postDataJSON())
    if(requests.length===1)return route.fulfill({status:409,json:{detail:"Shoot unavailable."}})
    if(requests.length===3)return route.fulfill({json:{issues:[],photos:{}}})
    return route.fulfill({json:{
      issues:[{camera:"Camera A",identified:false,seconds:680,pairs:[{a,b,delta:-679}]},
              {camera:"Camera B",identified:true,seconds:60,pairs:[{a:b,b:c,delta:60}]}],
      photos:Object.fromEntries(frames.map((f:{id:string;filename:string})=>[f.id,{filename:f.filename,captured_at:"2026-06-01T14:33:00"}]))}})
  })
  await page.goto(path+"/cull?studio=full")
  const chat=page.getByRole("dialog",{name:"Studio chat"})
  const ask=async(q:string)=>{
    const input=chat.getByLabel("Message Studio")
    await input.fill(q)
    await expect(chat.getByRole("button",{name:"Send message"})).toBeEnabled()
    await input.press("Enter")
  }
  await ask("Check for split bursts")
  const sheet=page.getByTestId("capture-time-check")
  await sheet.getByRole("button",{name:"Try again"}).click()
  await expect(sheet.getByText(/11 min 19 s earlier/)).toBeVisible()
  await expect(sheet.getByText(/No camera serial/)).toBeVisible()
  await expect(sheet.locator("img").first()).toHaveAttribute("src",/tier=original/)
  await page.keyboard.press("ArrowRight")
  await expect(sheet.getByText("Camera B")).toBeVisible()
  await expect(sheet.getByRole("button",{name:"Next pair"})).toBeDisabled()
  await expect(sheet.getByText(/No camera serial/)).toHaveCount(0)
  await page.setViewportSize({width:320,height:720})
  expect(await sheet.evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true)
  await page.keyboard.press("ArrowLeft")
  await expect(sheet.getByText("Camera A")).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(sheet).toHaveCount(0)
  await page.setViewportSize({width:1280,height:820})
  await ask("Are my camera clocks off?")
  await expect(sheet.getByText("No repeating jumps found")).toBeVisible()
  await sheet.getByRole("button",{name:"Close"}).click()
  expect(requests).toEqual(Array(3).fill({action:"check-series"}))
})

test("Named flags and extra expressions need exact review, deliberate approval and a current revision", async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Disposable catalog only")
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [a,b,c]=frames.map((f:{id:string})=>f.id)
  const ids:string[]=[a,b,c]
  const names=["IMG_0024.ARW","IMG_0025.ARW","IMG_0026.ARW"]
  const photos=Object.fromEntries(ids.map((id,i)=>[id,{id,filename:names[i],eyes:"open",time:null,faces:[]}]))
  const requests:Record<string,unknown>[]=[]
  let resume!:()=>void
  const pause=new Promise<void>(resolve=>{resume=resolve})
  await page.route("**/engine"+path+"/shortlist/alternatives",async route=>{
    const body=route.request().postDataJSON()
    requests.push(body)
    if(body.action==="apply")return route.fulfill({status:409,json:{detail:"The shoot changed. Refresh the shortlist before applying it."}})
    const options=(body.named?[b]:[b,c]).map(id=>({id,reason:"burst",match:[]}))
    return route.fulfill({json:{revision:"rev",flagged:9,photos,pairs:[{id:a,options}]}})
  })
  await page.route("**/engine/frames/*/preview?*v=rev",async route=>{await pause;return route.continue()})
  await page.goto(path+"/cull?studio=full")
  const chat=page.getByRole("dialog",{name:"Studio chat"})
  const ask=async(q:string)=>{
    const input=chat.getByLabel("Message Studio")
    await input.fill(q)
    await expect(chat.getByRole("button",{name:"Send message"})).toBeEnabled()
    await input.press("Enter")
  }
  const sheet=page.getByTestId("shortlist-alternatives")
  const button=(name:string)=>sheet.getByRole("button",{name,exact:true})
  const named={intent:"both",names:["IMG_0024","IMG_0025"]}
  await ask("Keep both IMG_0024 and IMG_0025 and export")
  await expect(chat.getByText(/Give me two filenames/)).toBeVisible()
  expect(requests).toEqual([])
  await ask("Keep both IMG_0024 and IMG_0025")
  const primary=sheet.getByTestId("apply-named-pair")
  await expect(primary).toBeVisible()
  await expect(primary).toBeDisabled()
  await expect(sheet.locator(".alt-pair img")).toHaveCount(2)
  expect(requests).toEqual([{action:"preview",named}])
  resume()
  await expect(primary).toBeEnabled()
  await expect(sheet).toContainText("9 → 10 flagged")
  await page.keyboard.press("2")
  await primary.click()
  await expect(sheet.getByRole("alert")).toContainText("shoot changed")
  expect(requests[1]).toEqual({action:"apply",revision:"rev",named,swaps:[],additions:[[a,b]],flagged_after:10})
  await expect(primary).toHaveCount(0)
  await button("Cancel").click()
  await ask("Show me bursts where I can keep more than one")
  await expect(button("Keep both")).toBeEnabled()
  await page.keyboard.press("3")
  await page.keyboard.press("]")
  await expect(button("Also keep")).toBeEnabled()
  await button("Also keep").click()
  await expect(sheet).toContainText("9 → 11 flagged")
  await page.setViewportSize({width:320,height:740})
  const fits=async()=>{
    expect(await sheet.evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true)
    expect(await sheet.locator(".alt-compare").evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true)
  }
  await fits()
  await button("Review changes (2)").click()
  await fits()
  await expect(sheet.locator(".burst-group")).toHaveCount(1)
  await expect(sheet.locator(".burst-tile")).toHaveCount(3)
  await expect(button("Add 2 photos")).toBeVisible()
  await button("Remove change to "+names[1]).click()
  await expect(button("Add 1 photo")).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(button("Remove extra")).toBeVisible()
  await page.keyboard.press("[")
  await expect(button("Use alternative")).toBeEnabled()
  await page.keyboard.press("2")
  await button("Review changes (2)").click()
  await expect(sheet).toContainText("9 → 10 flagged")
  await fits()
  expect(requests).toHaveLength(3)
  const save=sheet.getByTestId("apply-switches")
  await save.dispatchEvent("click",{detail:2})
  expect(requests).toHaveLength(3)
  await save.click()
  await expect(sheet.getByRole("alert")).toContainText("shoot changed")
  expect(requests[3]).toEqual({action:"apply",revision:"rev",swaps:[[a,b]],additions:[[a,c]],flagged_after:10})
  await button("Clear and refresh").click()
  await expect(button("Review changes")).toBeDisabled()
  await button("Close").click()
})

test("A real MCP client can hand a cull and a numbered shortlist to Studio without an automatic write", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Disposable catalog only")
  const command = process.env.AOS_TEST_ENGINE_COMMAND!
  const dataRoot = realpathSync(process.env.AOS_DATA_DIR!)
  const args = process.env.AOS_TEST_BUNDLED === "1"
    ? ["--mcp"] : ["-I", realpathSync("engine/aos_engine/studio_mcp.py")]
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3, { timeout: 60000 })
  const shoot = new URL(page.url()).pathname.split("/").at(-2)!
  const admin = "/engine/studio/agents"
  const manage = async (action: string) => {
    const reply = await page.request.post(admin, { data: { action, shoot, confirm: true } })
    expect(reply.ok()).toBeTruthy()
    return reply.json()
  }
  // Use only the harness executable, script and data directory. No provider keys
  // or engine credentials reach the client. Each call opens a new stdio client.
  const tool = (name: string, input: object = {}) => {
    const messages = [
      { id: 1, method: "initialize", params: { protocolVersion: "2025-11-25" } },
      { method: "notifications/initialized" },
      { id: 2, method: "tools/call", params: { name, arguments: input } },
    ]
    const response = execFileSync(command, args, {
      timeout: 15000, env: { AOS_DATA_DIR: dataRoot }, encoding: "utf8",
      input: messages.map(m => JSON.stringify({ jsonrpc: "2.0", ...m }) + "\n").join(""),
    })
    return JSON.parse(response.trim().split("\n").at(-1)!).result
  }
  const state = await manage("connect")
  try {
    const config = state.config.mcpServers["studio-y-photo"]
    expect(realpathSync(config.command)).toBe(realpathSync(command))
    expect(config.args).toEqual(args)
    expect(config.env).toEqual({ AOS_DATA_DIR: dataRoot })
    const flags = async () => {
      const reply = await page.request.get("/engine/shoots/" + shoot + "/frames?review=true")
      return (await reply.json()).frames.map((f: { id: string; pick: number }) => [f.id, f.pick])
    }
    const before = await flags()
    const percentage = tool("preview_shortlist_percent", {percent:50, method:"score", eyes:"include"}).structuredContent
    expect(percentage).toMatchObject({count:2,percent:50,selected:2,applied:false})
    expect(await flags()).toEqual(before)
    const preview = tool("preview_shortlist", { count: 1, method: "score", eyes: "include" }).structuredContent
    expect(preview.selected).toBe(1)
    expect(tool("shortlist_page", { review: preview.review, selection: "proposed", offset: 0, limit: 1 }).isError).toBe(true)
    expect(tool("propose_shortlist", { review: preview.review }).structuredContent).toEqual({ queued: true, applied: false })
    const writes: string[] = []
    page.on("request", r => {
      if (r.method() !== "POST") return
      if (r.url().endsWith("/action") && r.postDataJSON().action === "run") writes.push("run")
      if (r.url().endsWith("/select-top") && !r.postDataJSON().preview) writes.push("flags")
      if (r.url().endsWith("/studio/plan") && r.postDataJSON().consent) writes.push("online")
    })
    await page.goto("/shoots/" + shoot + "/cull?studio=full")
    const chat = page.getByRole("dialog", { name: "Studio chat" })
    const review = chat.getByRole("button", { name: "Review proposal" })
    await review.click()
    const sheet = page.getByTestId("cull-targets-sheet")
    await expect(sheet.getByTestId("apply-exact")).toBeEnabled()
    await expect(sheet).toContainText("Agent request")
    await sheet.getByRole("button", { name: "Cancel" }).click()
    const ask = async (text: string) => {
      const input = chat.getByLabel("Message Studio")
      await input.fill(text)
      await expect(chat.getByRole("button", { name: "Send message", exact: true })).toBeEnabled()
      await input.press("Enter")
    }
    await ask("What model did you use to cull this shoot?")
    await expect(chat).toContainText(/3 of 3 scored/)
    await ask("Cull the reception")
    await expect(chat).toContainText("Culling runs on the whole shoot")
    expect(tool("propose_cull").structuredContent.applied).toBe(false)
    await review.click()
    await expect(chat.getByRole("button", { name: "Cull 3 photos" })).toBeVisible()
    await expect(chat).toContainText("clears shortlist undo")
    await chat.getByRole("button", { name: "Dismiss", exact: true }).click()
    expect(await flags()).toEqual(before)
    expect(writes).toEqual([])
  } finally {
    await manage("disconnect")
  }
  expect(tool("cull_status").isError).toBe(true)
})

test("Group comparisons follow one face across both frames and fit the missing side", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Disposable catalog only")
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [a,b,c]=frames.map((f:{id:string})=>f.id)
  const match=[[.22,.24,.12,.16],[.48,.28,.15,.19]]
  const partner=[.6,.32,.12,.14]
  const calls:string[]=[]
  await page.route("**/engine"+path+"/shortlist/alternatives",async route=>{
    calls.push(route.request().postDataJSON().action)
    await route.fulfill({json:{flagged:1,revision:"groups",
      photos:Object.fromEntries(frames.map((f:{id:string;filename:string})=>[f.id,{id:f.id,filename:f.filename,eyes:f.id===a?"warning":"open",time:null,faces:f.id===c?[match[1],partner]:[match[0]]}])),
      pairs:[{id:a,options:[{id:b,match,reason:"eyes",comparison:{status:"complete",current:1,alternative:1,matched:1}},
        {id:c,match,reason:"check",comparison:{status:"unmatched",current:1,alternative:2,matched:1},
          tracks:[{boxes:match,eyes:["partial","open"]},{boxes:[null,partner],eyes:[null,"unknown"]}]}]}]}})
  })
  await page.goto(path+"/cull?studio=full")
  const chat=page.getByRole("dialog",{name:"Studio chat"})
  const input=chat.getByLabel("Message Studio")
  await input.fill("Check group shots for blinks")
  await chat.getByRole("button",{name:"Send message",exact:true}).click()
  const sheet=page.getByTestId("shortlist-alternatives")
  const button=(name:string)=>sheet.getByRole("button",{name,exact:true})
  await expect(button("Use alternative")).toBeEnabled()
  await expect(button("Groups 1")).toHaveAttribute("aria-pressed","true")
  await expect(sheet.getByText("1 of 2 main faces matched")).toBeVisible()
  await expect(sheet.getByText(frames[2].filename,{exact:true})).toBeVisible()
  const dims=()=>sheet.locator(".alt-pair img").evaluateAll(els=>els.map(e=>Math.round(e.getBoundingClientRect().width)))
  const fit=await dims()
  await page.keyboard.press("f")
  await expect(sheet.locator(".survey-face")).toHaveText(["Check eyes","No warning"])
  await expect.poll(async()=>(await dims()).every((w,i)=>w>fit[i])).toBe(true)
  await page.keyboard.press("ArrowDown")
  await expect(sheet.locator(".survey-face")).toHaveText(["No match · Fit","Unmatched · Unclear"])
  await expect.poll(async()=>(await dims())[0]).toBe(fit[0])
  await button("Previous face").click()
  await expect(sheet.getByText("Face 1 of 2")).toBeVisible()
  for(const width of [940,390,320]){
    await page.setViewportSize({width,height:750})
    expect(await sheet.locator(".alt-compare").evaluate(e=>e.scrollWidth<=e.clientWidth+1)).toBe(true)
  }
  await button("Eye changes 1").click()
  await expect(sheet.getByText(frames[1].filename,{exact:true})).toBeVisible()
  await expect(sheet.locator(".survey-face")).toHaveCount(0)
  await button("Close").click()
  expect(calls).toEqual(["preview"])
})

test("Set a percentage before the first cull, then review without applying it", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Disposable catalog only")
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/import?sample=1")
  await t("workflow-import").locator("..").click()
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:60000})
  const posts:string[]=[]
  page.on("request",r=>{
    if(r.method()!=="POST")return
    if(r.url().endsWith("/cull"))posts.push("score")
    if(r.url().endsWith("/select-top"))posts.push(r.postDataJSON().preview?"preview":"apply")
  })
  const plan=t("first-cull-target")
  const start=plan.getByRole("button",{name:"Run cull and review"})
  await t("cull-more").click()
  await t("cull-targets").click()
  await expect(start).toBeEnabled()
  await plan.getByLabel("Target unit").selectOption("percent")
  await plan.getByTestId("exact-keep").fill("101")
  await expect(start).toBeDisabled()
  await plan.getByTestId("exact-keep").fill("50")
  await expect(plan.getByText("2 photos of 3")).toBeVisible()
  expect(posts).toEqual([])
  await start.click()
  const sheet=t("cull-targets-sheet")
  await expect(sheet).toBeVisible({timeout:60000})
  await expect(sheet.getByLabel("Target unit")).toHaveValue("percent")
  await expect(sheet.getByTestId("exact-keep")).toHaveValue("50")
  await expect(t("apply-exact")).toBeEnabled()
  await expect(t("apply-exact")).toHaveText("Keep 2 photos")
  await sheet.getByRole("button",{name:"Cancel"}).click()
  expect(posts).toEqual(["score","preview"])
})

test("Review only different photos, never apply the other method implicitly", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Isolated shoot only")
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/import?sample=1")
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [a,b,c]=frames.map((f:{id:string})=>f.id)
  const writes:string[]=[]
  let malformed=false
  await page.route("**/engine"+path+"/select-top",async route=>{
    const req=route.request().postDataJSON()
    if(!req.preview) writes.push(req.revision)
    const pinned=req.pinned.includes(c)
    const selected=req.spread||pinned?[a,c]:[a,b]
    const covered=req.spread||pinned?2:1
    await route.fulfill({json:{
      revision:JSON.stringify(req),selected:2,selected_ids:selected,available_ids:[a,b,c],
      added:1,removed:1,locked:0,locked_ids:[],added_ids:[a],removed_ids:[],warning_ids:selected.includes(b)?[b]:[],
      scenes:covered,missing_scenes:2-covered,spread:req.spread,
      timeline:{periods:2,covered,untimed:0,slots:[true,covered===2],gaps:[]},
      same_count:{method:req.spread?"score":"timeline",replaced:pinned?0:1,eyeWarnings:0,selected:2,scenes:2,covered:2},
      differences:{score_only:pinned?[]:[b],timeline_only:pinned?[]:[malformed?b:c],warning_ids:pinned?[]:[b],uncertain_ids:pinned?[]:[c]}
    }})
  })
  await t("select-top-n").click()
  await t("exact-keep").fill("2")
  const sheet=t("cull-targets-sheet"),apply=t("apply-exact")
  const button=(name:string)=>sheet.getByRole("button",{name,exact:true})
  await expect(apply).toBeEnabled()
  await showOptions(sheet)
  await t("size-compare").locator("summary").click()
  await button("See differences").click()
  await expect(apply).toBeDisabled()
  await expect(t("shortlist-photos").getByRole("button")).toHaveCount(1)
  await expect(t("shortlist-photos")).toContainText(frames[1].filename)
  await button("Uncertain eyes 1").click()
  await expect(t("shortlist-photos")).toContainText(frames[2].filename)
  await button("Timeline only 1").click()
  await expect(t("shortlist-photos")).toContainText(frames[2].filename)
  await t("shortlist-photos").getByRole("button").click()
  await button("Pin to shortlist").click()
  await expect(sheet.getByText(/1 pinned/)).toBeVisible()
  await expect(sheet.getByText(/chooses the same photos/)).toBeVisible()
  await expect(apply).toBeEnabled()
  malformed=true
  await button("Clear changes").click()
  await expect(apply).toBeDisabled()
  await expect(sheet.getByText(/The comparison changed/)).toBeVisible()
  await button("Cancel").click()
  expect(writes).toEqual([])
})

test("Protect a named capture, inspect displacement, and refuse missing names and an older engine", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1","Disposable sample catalog")
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const photos=async()=>(await (await page.request.get("/engine"+path+"/frames?review=true")).json()).frames
  const initial=await photos()
  const score=await (await page.request.post("/engine"+path+"/select-top",{data:{n:1,exact:true,preview:true}})).json()
  const required=initial.find((f:{id:string})=>!score.selected_ids.includes(f.id))
  await page.goto(path+"/cull?studio=full")
  const chat=page.getByRole("dialog",{name:"Studio chat"})
  const ask=async(q:string)=>{
    await chat.getByLabel("Message Studio").fill(q)
    await chat.getByRole("button",{name:"Send message",exact:true}).click()
  }
  const sheet=page.getByTestId("cull-targets-sheet")
  const apply=sheet.getByTestId("apply-exact")
  await ask("Cull to 1 and keep missing.ARW")
  await expect(sheet).toContainText("Each filename must match")
  await expect(apply).toBeDisabled()
  await sheet.getByRole("button",{name:"Cancel"}).click()
  await ask("Give me 1 photo and keep "+required.filename)
  await expect(apply).toBeEnabled()
  await expect(sheet.getByRole("button",{name:"Options",exact:true})).toHaveAttribute("aria-expanded","false")
  await expect(sheet.getByLabel("Always include")).toBeHidden()
  await sheet.getByRole("button",{name:"Review impact"}).click()
  await expect(sheet.getByRole("button",{name:"Back to shortlist"})).toHaveCount(1)
  await expect(sheet.getByTestId("exact-keep")).toBeHidden()
  await expect(sheet.getByRole("button",{name:"Options",exact:true})).toHaveCount(0)
  await expect(apply).toBeHidden()
  await expect(sheet.getByRole("searchbox")).toHaveCount(0)
  await sheet.getByRole("button",{name:"Search photos"}).click()
  await sheet.getByRole("searchbox").fill("not-a-match")
  await expect(sheet.getByText("No matching filename.")).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(sheet.getByRole("button",{name:"Search photos"})).toBeFocused()
  const gallery=sheet.getByTestId("shortlist-photos")
  expect(await gallery.evaluate(el=>el.clientWidth/el.closest("fieldset")!.clientWidth)).toBeGreaterThan(.9)
  await expect(apply).toBeDisabled()
  await expect(sheet.getByTestId("shortlist-photos")).toContainText(required.filename)
  await sheet.getByRole("button",{name:/Displaced 1/}).click()
  await expect(sheet.getByTestId("shortlist-photos")).not.toContainText(required.filename)
  await page.keyboard.press("Escape")
  await expect(apply).toBeEnabled()
  await expect(sheet.getByLabel("Always include")).toHaveValue("files")
  await expect.poll(photos).toEqual(initial)
  await apply.click()
  await expect(chat.getByRole("button",{name:"Undo shortlist",exact:true})).toBeVisible()
  const selected=(await photos()).filter((f:{pick:number})=>f.pick===1)
  expect(selected.map((f:{id:string})=>f.id)).toEqual([required.id])
  await chat.getByRole("button",{name:"Undo shortlist",exact:true}).click()
  await expect.poll(photos).toEqual(initial)
  await page.route("**/engine"+path+"/select-top",async route=>{
    expect(route.request().postDataJSON().preview).toBe(true)
    return route.fulfill({json:score})
  })
  await ask("Cull to 1 and keep my five stars")
  await expect(sheet).toContainText("Couldn’t verify")
  await expect(apply).toBeDisabled()
})

test("Culling assistant reviews additions separately, survives a conflict and rejects double clicks",async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Disposable library only")
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const {frames}=await(await page.request.get("/engine"+path+"/frames?review=true")).json()
  const ids=frames.map((f:{id:string})=>f.id)
  const summary={total:3,flagged:1,fiveStarOutside:1,missingBursts:1,gapPeriods:1,flaggedEyeWarnings:0,
    candidates:2,stars:1,time:1,bursts:1,flaggedEyesUncertain:0,flaggedSoft:0,untimed:0,ungrouped:0,unscored:0}
  const changes:object[]=[]
  const items=[{id:ids[1],reasons:["stars","time"]},{id:ids[2],reasons:["bursts"]}]
  await page.route("**/engine/studio/*/cull-audit",route=>{
    if(route.request().method()==="GET")return route.fulfill({json:{revision:"original",items,summary}})
    const body=route.request().postDataJSON()
    changes.push(body)
    if(body.action==="preview")return route.fulfill({json:{ids:body.ids,approval:"latest",before:1,after:2}})
    return route.fulfill({status:409,json:{detail:"The cull changed. Check again."}})
  })
  await page.goto(path+"/cull?studio=full")
  const chat=page.getByRole("dialog",{name:"Studio chat"})
  await expect(chat.getByRole("button",{name:"Suggest a shortlist size",exact:true})).toBeVisible()
  await expect(chat.locator(".sy-start")).not.toContainText("0")
  await chat.getByLabel("Message Studio").fill("What did I miss in my cull?")
  await chat.getByRole("button",{name:"Send message",exact:true}).click()
  const card=chat.getByRole("region",{name:"Culling check"})
  await expect(card.getByRole("checkbox")).toHaveCount(1)
  await card.getByRole("checkbox").check()
  await card.getByRole("button",{name:"Inspect "+frames[1].filename}).click()
  await chat.getByRole("button",{name:"Chat",exact:true}).click()
  await expect(card.getByRole("checkbox")).toBeChecked()
  await card.getByRole("button",{name:/Bursts 1/}).click()
  await expect(card.getByRole("checkbox")).not.toBeChecked()
  await card.getByRole("button",{name:"Review 1 selected"}).click()
  const add=card.getByRole("button",{name:"Add 1 flag"})
  await expect(add).toBeEnabled()
  await expect(card).toContainText(frames[1].filename)
  await add.dispatchEvent("click",{detail:2})
  expect(changes).toEqual([{action:"preview",ids:[ids[1]],revision:"original"}])
  await add.click()
  await expect(card.getByRole("alert")).toContainText("The cull changed")
  await expect(add).toHaveCount(0)
  expect(changes[1]).toEqual({action:"apply",ids:[ids[1]],revision:"original",approval:"latest"})
  await card.getByRole("button",{name:"Check again"}).click()
  await expect(card.getByRole("checkbox")).not.toBeChecked()
  await page.setViewportSize({width:360,height:720})
  expect(await card.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
})

test("Studio binds spoken swaps to visible suggestions and removes approval when the photographer vetoes a flag", async ({ page }) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Disposable catalog only")
  await page.goto("/import?sample=1")
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-tile")).toHaveCount(3, {timeout:60000})
  const path = new URL(page.url()).pathname.replace(/\/cull$/, "")
  const {frames} = await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [first,second,third] = frames
  const changes:object[]=[]
  const summary={total:3,flagged:2,fiveStarOutside:1,missingBursts:1,gapPeriods:1,flaggedEyeWarnings:0,
    candidates:1,stars:1,time:1,bursts:1,flaggedEyesUncertain:0,flaggedSoft:0,untimed:0,ungrouped:0,unscored:0}
  await page.route("**/engine/studio/*/cull-audit", route => {
    if(route.request().method()==="GET")return route.fulfill({json:{
      revision:"check", items:[{id:first.id,reasons:["time","stars","bursts"]}],summary
    }})
    const body=route.request().postDataJSON()
    changes.push(body)
    if(body.action==="previewExchange" && !body.preserve)
      return route.fulfill({json:{ids:[first.id],leaving:[second.id],retained:[third.id],
        before:2,after:2,approval:"reviewed",undo:null}})
    return route.fulfill({status:409,json:{detail:"I couldn’t make enough room. Check again."}})
  })
  await page.goto(path+"/cull?studio=full")
  const chat=page.getByRole("dialog",{name:"Studio chat"})
  const ask=async(text:string)=>{
    const input=chat.getByLabel("Message Studio")
    await input.fill(text)
    await input.press("Enter")
  }
  const card=chat.getByRole("region",{name:"Culling check"})
  await ask("Check my cull")
  await expect(card.getByRole("checkbox")).toHaveCount(1)
  await ask("Bring back 1, keep me at 150")
  await expect(chat).toContainText("current shortlist has 2")
  await ask("Bring back the first one but keep the count the same")
  const stage=page.getByRole("region",{name:"Compare flags"})
  await expect(stage).toBeVisible()
  await expect(stage.locator("figure small")).toHaveText([first.filename,second.filename,third.filename])
  await expect(page.getByRole("button",{name:"Edit flagged",exact:true})).not.toBeVisible()
  const swap=card.getByRole("button",{name:"Swap 1 flag"})
  await expect(swap).toBeEnabled()
  await swap.dispatchEvent("click",{detail:2})
  const args={action:"previewExchange",revision:"check",ids:[first.id]}
  expect(changes).toEqual([args])
  await ask("Keep the middle one")
  await expect(card.getByRole("alert")).toContainText("make enough room")
  await expect(swap).toHaveCount(0)
  await expect(stage).toHaveCount(0)
  expect(changes).toEqual([args,{...args,preserve:[second.id]}])
})

test("wedding coverage keeps suggestions separate and searchable",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1","Requires isolated sample library")
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/import?sample=1")
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const ids=frames.map((f:{id:string})=>f.id)
  await page.route("**/story-cull*",route=>route.fulfill({json:{status:"ready",measured:3,total:3}}))
  await page.route("**/engine"+path+"/select-top",route=>{
    const {n,preview,story,wedding,spread,personal}=route.request().postDataJSON()
    expect(preview).toBe(true)
    return route.fulfill({json:{selected:n,selected_ids:ids.slice(0,n),available_ids:ids,
      added_ids:[],removed_ids:[],warning_ids:[],locked_ids:[],scenes:1,missing_scenes:0,
      added:0,removed:0,locked:0,revision:"review",
      story:story?{chapters:{Moments:3},uncertain:0,unavailable:0,measured:3}:undefined,
      spread,personal_available:spread,timeline:spread?{periods:1,covered:1,slots:[true]}:undefined,
      personal:personal?{version:"trial",measured:3,shoots:2,changed:0}:undefined,
      wedding:wedding?{labels:{[ids[2]]:"Signing"},moment_added:[],moment_removed:[],moment_outside:[ids[2]],
        summary:{coverage:{Ceremony:{shoot:1,shortlist:0},Unclear:{shoot:2,shortlist:2}},moments:{},unclassified:n,restored:0,uncovered:1,measured:3}}:undefined}})
  })
  await t("select-top-n").click()
  const sheet=t("cull-targets-sheet")
  await showOptions(sheet)
  await t("exact-keep").fill("2")
  await sheet.getByRole("button",{name:"Timeline",exact:true}).click()
  await sheet.getByRole("checkbox",{name:/Personal timeline/}).check()
  await expect(sheet.getByText(/3 of 3 photos analyzed/)).toBeVisible()
  await sheet.getByRole("button",{name:"Story",exact:true}).click()
  await sheet.getByRole("checkbox",{name:/Wedding moments/}).check()
  await sheet.locator("summary").filter({hasText:"Wedding moments"}).click()
  await expect(sheet.getByRole("row",{name:"Ceremony 1 0"})).toBeVisible()
  await sheet.getByRole("button",{name:"Consider 1"}).click()
  await sheet.getByRole("button",{name:"Search photos"}).click()
  await sheet.getByPlaceholder("Filename or moment").fill("signing")
  await expect(sheet.getByRole("button",{name:/Possible Signing/})).toBeVisible()
})

test("cull learning needs local approval and keeps manual decisions intact", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1","Requires isolated sample library")
  const t=(id:string)=>page.getByTestId(id)
  await page.setViewportSize({width:1200,height:760})
  await page.goto("/import?sample=1")
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:60000})
  const path=new URL(page.url()).pathname.replace(/\/cull$/,"")
  const getFrames=async()=> (await (await page.request.get("/engine"+path+"/frames?review=true")).json()).frames
  const frames=await getFrames()
  for(const [n,pick] of [1,-1].entries())
    expect((await page.request.post("/engine/frames/"+frames[n].id+"/flag",{data:{pick}})).ok()).toBeTruthy()
  const before=await getFrames()
  const open=async()=>{
    await t("cull-more").click()
    await page.getByRole("button",{name:/Learn from this cull/}).click()
  }
  await open()
  const dialog=page.getByRole("dialog",{name:"Learn from this cull"})
  await expect(dialog).toContainText("1 flagged · 1 rejected")
  await dialog.getByPlaceholder("Photographer name").fill("Studio A")
  await dialog.locator("select").last().selectOption("motion")
  await page.screenshot({path:test.info().outputPath("learn.png")})
  await dialog.getByText("Preview learning").click()
  await expect(dialog).toContainText("Baseline ranking stays")
  await dialog.getByText("Back",{exact:true}).click()
  await dialog.getByText("Done").click()
  await open()
  await expect(dialog.getByPlaceholder("Photographer name")).toHaveValue("")
  await dialog.getByPlaceholder("Photographer name").fill("Studio A")
  await dialog.getByText("Preview learning").click()
  await dialog.getByText("Save on this Mac").click()
  await expect(dialog).toContainText("Version 1")
  await dialog.getByText("Reset",{exact:true}).click()
  await dialog.getByText("Remove profile",{exact:true}).click()
  await expect(dialog).toContainText("Profile removed")
  expect(await getFrames()).toEqual(before)
})
