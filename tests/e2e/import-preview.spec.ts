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
  await expect(t("start-import")).toHaveAccessibleDescription("4 photos for review")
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

test("preview and keyboard choices describe the real batch before starting", async ({page}) => {
  const t = (id:string) => page.getByTestId(id)
  let starts = 0
  page.on("request", request => {
    if (request.method() === "POST" && request.url().endsWith("/engine/shoots")) starts++
  })
  await page.setViewportSize({width:1100,height:720})
  await page.goto("/import?sample=1")
  const contact = t("import-contact")
  await expect(contact.locator("img")).toHaveCount(3)
  await expect.poll(() => contact.locator("img").first().evaluate(el => el.clientWidth)).toBeGreaterThan(260)
  await expect(t("workflow-cull")).toBeChecked()
  await expect(t("start-import")).toHaveAccessibleDescription("3 photos for review")
  await expect(page.getByRole("combobox",{name:/Preset for later/})).toBeVisible()
  const experiment = process.env.AOS_EXPERIMENTAL_FIRST_EDIT==="1"
  if (!experiment) await expect(t("workflow-preview")).toHaveCount(0)
  const actions = [
    ...(experiment ? [["preview","3 photos to preview","Import & compare"]] : []),
    ["edit","3 photos will be edited","Import, cull & edit"],
    ["edit_only","3 photos will be edited","Import & edit all"],
    ["import","3 photos to import","Import"],
    ["cull","3 photos for review","Import & cull"],
  ]
  await t("workflow-cull").focus()
  for (const [id,scope,title] of actions) {
    await page.keyboard.press("ArrowDown")
    await expect(t("workflow-"+id)).toBeChecked()
    await expect(t("start-import")).toHaveAccessibleDescription(scope)
    await expect(t("start-import")).toHaveText(title)
    await expect(page.getByRole("combobox",{name:id.startsWith("edit") ? /Editing preset/ : /Preset for later/})).toBeVisible()
    await expect(t("workflow-"+id).locator("..")).toBeInViewport({ratio:1})
  }
  await page.keyboard.press("ArrowUp")
  await expect(t("workflow-import")).toBeFocused()
  await expect(t("workflow-import")).toBeChecked()
  await page.keyboard.press("Home")
  await expect(t("workflow-cull")).toBeChecked()
  await page.keyboard.press("End")
  await expect(t("workflow-import")).toBeChecked()
  await page.keyboard.press("ArrowRight")
  await expect(t("workflow-cull")).toBeFocused()
  await expect(t("workflow-cull")).toBeChecked()
  for (const [width,height] of [[320,568],[390,844],[740,390],[830,740],[1100,720],[1440,900]]) {
    await page.setViewportSize({width,height})
    await expect(t("import-scope")).toBeInViewport({ratio:1})
    await expect(t("start-import")).toBeInViewport({ratio:1})
    expect(await contact.evaluate(el=>Array.from(el.querySelectorAll("img")).every(img=>
      img.clientWidth>0 && img.clientHeight>0 && getComputedStyle(img).objectFit==="contain" &&
      img.getBoundingClientRect().right<=el.getBoundingClientRect().right+1))).toBe(true)
  }
  expect(starts).toBe(0)
})

test("inspect folder previews with arrows and return to the launcher without importing",async({page})=>{
  const t = (id:string)=>page.getByTestId(id)
  const writes:string[]=[]
  page.on("request",r=>{if(r.method()==="POST" && r.url().endsWith("/engine/shoots"))writes.push(r.url())})
  await page.setViewportSize({width:1100,height:720})
  await page.goto("/import?sample=1")
  const images=t("import-contact").getByRole("button")
  await expect(images).toHaveCount(3)
  await expect.poll(()=>images.first().evaluate(el=>el.clientHeight)).toBeGreaterThan(140)
  const names=await images.locator("img").evaluateAll(imgs=>imgs.map(img=>img.getAttribute("alt")!))
  await images.first().press("Enter")
  const dialog=t("folder-viewer")
  await expect(dialog.getByRole("heading")).toHaveText(names[0])
  await page.keyboard.press("ArrowLeft")
  await expect(dialog.getByRole("heading")).toHaveText(names[2])
  await page.keyboard.press("ArrowRight")
  await expect(dialog.getByRole("heading")).toHaveText(names[0])
  await page.keyboard.press("Escape")
  await expect(images.first()).toBeFocused()
  await images.last().click()
  await page.setViewportSize({width:320,height:568})
  await expect(dialog.getByRole("button",{name:"Done"})).toBeInViewport({ratio:1})
  expect(await dialog.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
  await dialog.getByRole("button",{name:"Done"}).click()
  await expect(dialog).toBeHidden()
  expect(writes).toEqual([])
})

test("standard editor previews the current photo without changing the preset or starting a job",async({page})=>{
  test.skip(process.env.AOS_EXPERIMENTAL_FIRST_EDIT==="1","Standard mode only")
  const t=(id:string)=>page.getByTestId(id)
  await page.setViewportSize({width:1300,height:820})
  await page.goto("/import?sample=1")
  await t("workflow-import").locator("..").click()
  await t("start-import").click()
  await page.waitForURL(/\/shoots\/[^/]+\//,{timeout:60000})
  const path="/shoots/"+new URL(page.url()).pathname.split("/")[2]
  const writes:string[]=[]
  page.on("request",r=>{if(r.method()==="POST" && r.url().includes(path+"/"))writes.push(r.url())})
  await page.goto(path+"/edit?starter=1")
  const samples=page.getByRole("group",{name:"Compare base looks on this photo"})
  await expect(samples.getByRole("button")).toHaveCount(3)
  await expect.poll(()=>samples.locator("img").evaluateAll(imgs=>imgs.filter(img=>(img as HTMLImageElement).naturalWidth>0).length)).toBe(3)
  await expect(t("compare-starters")).toHaveCount(0)
  await expect(t("starter-compare")).toHaveCount(0)
  await expect(t("run-edit")).toBeEnabled()
  const preset=await t("starter-preset").innerText()
  const original=await t("edit-preview").getAttribute("src")
  const mono=samples.getByRole("button",{name:"Compare Crisp Monochrome"})
  await mono.hover()
  await expect(t("refined-after")).toHaveAttribute("src",/looks\/crisp-monochrome/)
  await expect(t("edit-preview")).toHaveAttribute("src",original!)
  await page.evaluate(()=>window.dispatchEvent(new Event("blur")))
  await expect(t("refined-after")).toHaveCount(0)
  await samples.getByRole("button",{name:"Compare Warm Film"}).hover()
  await expect(t("refined-after")).toHaveAttribute("src",/looks\/warm-film/)
  await t("edit-preview").hover()
  await expect(t("refined-after")).toHaveCount(0)
  await mono.click()
  const picker=t("look-picker")
  await expect(picker.getByRole("img",{name:"Crisp Monochrome"})).toBeVisible()
  await picker.getByRole("button",{name:"Crisp Monochrome",exact:true}).press("End")
  await expect(picker.getByRole("img",{name:"Warm Film"})).toBeVisible()
  await expect(picker.getByRole("button",{name:"Warm Film",exact:true})).toBeFocused()
  await picker.getByRole("button",{name:"Cancel"}).click()
  await expect(t("starter-preset")).toHaveText(preset)
  expect(writes).toEqual([])
})

test("project title follows the actual folder, inline rename never submits, and an existing shoot is an explicit decision",async({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  const path="/Volumes/Card/June in bloom/RAW"
  const previous={id:"shoot-existing",name:"Original session",frame_count:12,path,status:"edited",edited_count:12}
  const starts:Record<string,unknown>[]=[]
  await page.route("**/import/inspect?**",r=>r.fulfill({json:{count:500,cameras:["Sony"],formats:{ARW:500}}}))
  await page.route("**/engine/shoots",r=>{
    if (r.request().method()==="GET") return r.fulfill({json:{shoots:[previous]}})
    starts.push(r.request().postDataJSON())
    return r.fulfill({json:{job_id:"duplicate-test"}})
  })
  await page.route("**/engine/jobs/duplicate-test",r=>r.fulfill({json:{id:"duplicate-test",status:"running",step:"grouping",progress:.44,message:"Grouping bursts with DINOv2"}}))
  await page.goto("/import")
  const input=t("import-path")
  const name=page.getByLabel("Shoot name")
  for(const [folder,title] of [["/Volumes/Card/RAW","RAW"],["/Users/photographer/RAW","RAW"],["/Users/photographer/Desktop/RAW","RAW"],["/Volumes/Second/June in bloom/RAW","June in bloom"]]){
    await input.fill(folder)
    await expect(name).toHaveAttribute("placeholder",title)
    await expect(t("start-import")).toBeEnabled()
    await expect(t("same-folder")).toHaveCount(0)
  }
  await name.fill("Temporary")
  await name.press("Escape")
  await expect(name).toHaveValue("")
  await name.fill("Custom title")
  await name.press("Enter")
  await expect(page.getByRole("heading",{name:/Custom title/})).toBeVisible()
  await input.fill(path+"/")
  await expect(t("same-folder").getByRole("link")).toHaveAttribute("href","/shoots/shoot-existing/edit?review=1")
  await expect(name).toHaveValue("")
  await t("workflow-edit").locator("..").click()
  await expect(t("workflow-edit").locator("..")).toContainText("edit all 500 photos")
  await expect(t("start-import")).toHaveAccessibleDescription("500 photos will be edited")
  await t("start-import").click()
  const modal=page.getByRole("dialog",{name:"Import this folder again?"})
  await modal.getByRole("button",{name:"Cancel"}).click()
  expect(starts).toHaveLength(0)
  await t("start-import").click()
  await modal.getByRole("button",{name:"Create separate shoot"}).click()
  await expect(page.locator(".import-progress")).toContainText("Grouping similar frames")
  expect(starts).toEqual([expect.objectContaining({name:"June in bloom",path:path+"/",workflow:"edit"})])
})

test("the same running source stays protected until its job ends",async({page})=>{
  const path="/Volumes/Source/June/RAW"
  const shoot={id:"sht_running",name:"June",path,frame_count:3,status:"ingested"}
  let running=true
  await page.route("**/import/inspect?**",r=>r.fulfill({json:{count:3,cameras:[],suffix:"ARW"}}))
  await page.route("**/engine/shoots",r=>r.fulfill({json:{shoots:[shoot]}}))
  await page.route("**/engine/imports",r=>r.fulfill({json:{items:running ? [{id:"job-active",shoot_id:shoot.id,status:"running"}] : []}}))
  await page.goto("/import")
  await page.getByTestId("import-path").fill(path)
  const match=page.getByTestId("same-folder")
  await expect(match.getByRole("link",{name:"View progress"})).toHaveAttribute("href","/shoots")
  await expect(page.getByTestId("start-import")).toBeDisabled()
  running=false
  await expect(match.getByRole("link",{name:"Open existing"})).toHaveAttribute("href","/shoots/sht_running/cull")
  await expect(page.getByTestId("start-import")).toBeEnabled()
})

test("background RAW edits survive reload, return to the right proof and never resubmit",async({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  let starts=0
  const title="Background RAW "+Date.now()
  page.on("request",r=>{if(r.method()==="POST" && r.url().endsWith("/engine/shoots")) starts++})
  await page.goto("/import?sample=1")
  await page.getByLabel("Shoot name").fill(title)
  await t("workflow-edit_only").locator("..").click()
  await t("start-import").click()
  await t("background-import").click()
  await expect(page).toHaveURL(/\/shoots$/)
  await page.reload()
  const ready=t("background-ready").filter({hasText:title})
  await expect(ready).toContainText("3 photos ready",{timeout:90000})
  await expect(page).toHaveURL(/\/shoots$/)
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const shoot=shoots.find((row:{name:string})=>row.name===title)
  expect(shoot).toMatchObject({workflow:"edit_only",edited_count:3})
  await page.getByRole("button",{name:"Grid view",exact:true}).click()
  await expect(ready.getByRole("link",{name:"Review edits"})).toBeVisible()
  await page.getByRole("button",{name:"Workflow view",exact:true}).click()
  await expect(t("shoot-workflow").getByTestId("background-ready")).toHaveCount(1)
  await expect(ready).toHaveCount(1)
  await expect(ready.locator('[aria-current="step"]')).toHaveText("Review")
  const review=ready.getByRole("link",{name:"Review edits"})
  await expect(review).toHaveAttribute("href","/shoots/"+shoot.id+"/edit?review=1")
  await review.click()
  await expect(t("proof-sheet").getByRole("checkbox",{checked:true})).toHaveCount(3)
  await page.goto("/shoots")
  await expect(t("shoot-row").first()).toBeVisible()
  await expect(t("background-ready")).toHaveCount(0)
  expect(starts).toBe(1)
})

test("a skipped-file notice can recover its report and search across pages without writing",async({page})=>{
  const files=Array.from({length:105},(_,i)=>"Session/IMG_"+i+".ARW")
  const item={name:"Garden",id:"job_skips",status:"done",shoot_id:"sht_skips",progress:1,skipped:files.length}
  let requests=0
  const writes:string[]=[]
  page.on("request",r=>{if (r.method()!=="GET" && r.url().includes("/engine/")) writes.push(r.url())})
  await page.route("**/engine/imports",r=>r.fulfill({json:{items:[item]}}))
  await page.route("**/engine/jobs/job_skips",r=>++requests===1 ? r.fulfill({status:503}) :
    r.fulfill({json:{...item,result:{shoot_id:item.shoot_id,skipped:files,skip_reasons:{[files[104]]:"Empty file"}}}}))
  await page.goto("/shoots")
  const report=page.getByRole("dialog",{name:"Skipped files"})
  const details=page.getByRole("button",{name:"View files"})
  await details.focus()
  await details.press("Enter")
  await report.getByRole("button",{name:"Retry"}).click()
  await expect(report.getByRole("listitem")).toHaveCount(100)
  await report.getByRole("button",{name:"Next"}).click()
  await expect(report.getByRole("listitem")).toHaveCount(5)
  await report.getByLabel("Find skipped files").fill("empty file")
  await expect(report.getByRole("listitem")).toHaveText(["Session/IMG_104.ARW Empty file"])
  await page.keyboard.press("Escape")
  await expect(details).toBeFocused()
  expect(writes).toEqual([])
})

test("older editors skip unavailable batch status and supported editors keep read-only recovery with comparison off",async({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/import?sample=1")
  await t("workflow-import").locator("..").click()
  await t("start-import").click()
  await page.waitForURL(/\/shoots\/[^/]+\//,{timeout:60000})
  const edit="/shoots/"+new URL(page.url()).pathname.split("/")[2]+"/edit?starter=1"
  const {presets}=await (await page.request.get("/engine/presets")).json()
  let supportsRecovery=false
  const requests:string[]=[]
  await page.route("**/engine/presets",r=>r.fulfill({json:supportsRecovery?{presets,experimental_first_edit:false}:{presets}}))
  await page.route("**/engine/shoots/*/first-edit**",r=>{
    requests.push(r.request().method())
    return r.fulfill({json:{preferences:{revision:1,active:1,versions:[]},batch:null}})
  })
  await page.goto(edit)
  await expect(t("run-edit")).toBeEnabled()
  await expect(t("starter-preset")).toBeVisible()
  await expect(t("compare-starters")).toHaveCount(0)
  expect(requests).toEqual([])
  supportsRecovery=true
  await page.goto(edit)
  await expect(page.getByRole("button",{name:/Saved preference.*Reset/})).toBeVisible()
  await expect(t("compare-starters")).toHaveCount(0)
  await expect(t("starter-compare")).toHaveCount(0)
  expect(requests).toEqual(["GET"])
})
