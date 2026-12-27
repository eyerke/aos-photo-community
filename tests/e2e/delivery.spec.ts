import { pathToFileURL } from "node:url"
import { readFile } from "node:fs/promises"
import { expect, test } from "@playwright/test"

test.beforeAll(async ({request})=>{
  if(process.env.AOS_STUDIO_TEST!=="1") return
  const {path,exists}=await (await request.get("/engine/fixtures/sample-shoot")).json()
  expect(exists).toBe(true)
  const job=await (await request.post("/engine/shoots",{data:{path,workflow:"edit",name:"Delivery QA "+Date.now()}})).json()
  expect(job.job_id).toBeTruthy()
  await expect.poll(async ()=>{
    const info=await (await request.get("/engine/jobs/"+job.job_id)).json()
    return info.status
  },{timeout:120000}).toBe("done")
})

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
  await expect(t("export-dialog").getByRole("heading",{name:"Export",exact:true})).toBeFocused()
  await page.keyboard.press("Escape")
  await expect(t("open-export")).toBeFocused()
  await t("open-export").click()
  const summary=t("export-progress").getByRole("status")
  await expect(summary.locator("strong")).toHaveText("1 file")
  await t("export-preset-archive").click()
  await expect(summary.locator("strong")).toHaveText("2 files")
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
        if (command === "add_to_photos") {
          if (!document.body.dataset.waited) {
            document.body.dataset.waited="yes"
            return {status:"timeout",added:0,skipped:0}
          }
          const retry=!!document.body.dataset.photos
          document.body.dataset.photos=JSON.stringify(args)
          return retry ? {status:"done",added:0,skipped:1} : {status:"denied",added:0,skipped:0}
        }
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
  await expect(page.getByText("Apple Photos · 1 JPEG")).toBeVisible()
  await expect(page.locator("body")).not.toHaveAttribute("data-photos",/.+/)
  await t("export-photos").click()
  await expect(t("export-dialog").getByRole("alert")).toContainText("Photos permission timed out")
  await expect(t("export-share")).toBeEnabled()
  await t("export-photos").click()
  await expect(t("export-dialog").getByRole("alert")).toContainText("Photos access is off")
  await expect(page.getByRole("region",{name:"Apple Photos"})).toHaveCount(1)
  await expect(page.locator("body")).toHaveAttribute("data-photos",JSON.stringify({job:"job_share",count:1}))
  await t("export-photos").click()
  await expect(t("export-dialog")).toContainText("1 previously added")
  await expect(t("export-photos")).toHaveCount(0)
  await t("export-share").focus()
  await page.keyboard.press("Enter")
  await expect(t("export-dialog").getByRole("alert")).toContainText("Couldn’t open Share")
  expect(await page.locator("body").getAttribute("data-share")).toBe(JSON.stringify({job:"job_share", count:2}))
  await expect(t("export-share")).toBeEnabled()
  await expect(t("export-share")).toBeFocused()
  await expect(t("export-reveal")).toBeEnabled()
})

test("interrupted exports require matching photos and an explicit resume", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {frame_count:number; status:string}) => s.status==="edited" && s.frame_count > 2)
  const {frames} = await (await page.request.get("/engine/shoots/" + sample.id + "/proof")).json()
  const t = (id: string) => page.getByTestId(id)
  let matching = false
  const posts: unknown[] = []
  await page.route("**/export/unfinished", route => route.fulfill({json: {
    job_id: "saved", remaining: 1, saved: 1, interrupted: true, presets: ["Print", "Web"],
    frame_ids: [frames[matching ? 0 : 1].id], output_folder: "/exports/" + "Wedding".repeat(20)
  }}))
  await page.route("**/export/delivery", route => {
    posts.push(route.request().postDataJSON())
    return route.fulfill({status: 409, json: {detail:{message:"A newer export exists."}}})
  })
  await page.goto("/shoots/" + sample.id + "/edit/" + frames[0].id)
  await t("open-export").click()
  await expect(t("export-confirm")).toBeEnabled()
  await expect(t("export-restore")).toHaveCount(0)
  await page.keyboard.press("Escape")
  matching = true
  await t("open-export").click()
  await expect(t("delivery-recovery")).toContainText("1 file saved · 1 remaining")
  await expect(t("export-confirm")).toHaveCount(0)
  await page.getByText("Destination folder", {exact:true}).click()
  for (const [width,height] of [[320,568],[1440,900]]) {
    await page.setViewportSize({width,height})
    await expect(t("export-restore")).toBeInViewport({ratio:1})
    expect(await t("export-dialog").evaluate(el => Array.from(el.children).every(c => c.scrollWidth <= c.clientWidth + 1))).toBe(true)
  }
  await page.getByText("Start a new export").click()
  await expect(t("export-confirm")).toBeEnabled()
  await page.keyboard.press("Escape")
  await t("open-export").click()
  expect(posts).toEqual([])
  await t("export-restore").click()
  await expect.poll(() => posts).toEqual([{resume_job:"saved"}])
})

test("save a paired TIFF preset without changing format or duplicating the delivery", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires isolated edited samples")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s:{frame_count:number;status:string})=>s.status==="edited"&&s.frame_count>2)
  const t = (id:string)=>page.getByTestId(id)
  await page.goto("/shoots/"+sample.id+"/edit")
  await t("open-export").click()
  await t("export-preset-archive").click()
  await page.getByText("Save as a preset",{exact:true}).click()
  await expect(t("export-custom-save")).toHaveCount(0)
  await t("export-preset-print").click()
  const name = "Paired TIFF "+Date.now()
  await page.getByLabel("Include a matching XMP").check()
  await t("export-custom-name").fill(name)
  const response = page.waitForResponse(r=>r.url().endsWith("/export/delivery/presets")&&r.request().method()==="POST")
  await t("export-custom-save").click()
  const saved = await (await response).json()
  expect(saved).toMatchObject({format:"tiff",quality:null,xmp:true,sharpen:"off"})
  await expect(page.getByRole("checkbox",{name,exact:true})).toBeChecked()
  await expect(t("delivery-count")).toHaveText("1 photo · 2 files")
  await expect(t("export-filename-preview")).toContainText(".tif + XMP")
  await t("export-custom-name").fill(name)
  await t("export-custom-save").click()
  await expect(page.getByText(/already uses this name/)).toBeVisible()
  await t("export-confirm").click()
  await expect(t("export-summary")).toContainText("2 files",{timeout:90000})
  await page.request.delete("/engine/export/delivery/presets/"+saved.id)
})

test("wide-gamut print retains Display P3 when saved with a sidecar", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires isolated edited samples")
  const {builtin}=await (await page.request.get("/engine/export/delivery/presets")).json()
  test.skip(!builtin.some((row:{id:string})=>row.id==="display-p3"),"Requires the Mac Display P3 profile")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number;status:string})=>s.status==="edited"&&s.frame_count>2)
  const t=(id:string)=>page.getByTestId(id)
  await page.setViewportSize({width:1100,height:720})
  await page.goto("/shoots/"+sample.id+"/edit")
  await t("open-export").click()
  await expect(t("export-preset-archive")).toContainText("16-bit TIFF, sRGB")
  await t("export-preset-display-p3").click()
  await t("export-preset-print").click()
  await expect(t("export-preset-display-p3")).toContainText("16-bit TIFF, Display P3")
  await expect(page.getByText(/Confirm your lab accepts P3/)).toBeVisible()
  await page.getByText("Save as a preset",{exact:true}).click()
  await page.getByLabel("Include a matching XMP").check()
  const name="Wide print "+Date.now()
  await t("export-custom-name").fill(name)
  const response=page.waitForResponse(r=>r.url().endsWith("/export/delivery/presets")&&r.request().method()==="POST")
  await t("export-custom-save").click()
  const saved=await (await response).json()
  try {
    expect(saved).toMatchObject({format:"tiff",icc:"display-p3",quality:null,xmp:true})
    await expect(page.getByRole("checkbox",{name,exact:true})).toBeChecked()
    await expect(t("delivery-count")).toHaveText("1 photo · 2 files")
    await expect(t("export-filename-preview")).toContainText(".tif + XMP")
    await t("export-confirm").click()
    await expect(t("export-summary")).toContainText("2 files",{timeout:90000})
    const preview=page.getByRole("button",{name:/^Preview .*\.tif$/i})
    await expect(preview).toHaveCount(1)
    await preview.click()
    await expect.poll(()=>t("saved-image").evaluate((el:HTMLImageElement)=>Math.max(el.naturalWidth,el.naturalHeight)),
      {timeout:30000}).toBe(1600)
    await page.getByRole("button",{name:"Back to files"}).click()
    await expect(preview).toBeVisible()
  } finally {
    if(saved.id)await page.request.delete("/engine/export/delivery/presets/"+saved.id)
  }
})

test("inspect group faces by warning and follow a unique burst match",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires a disposable sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number;status:string})=>s.frame_count===3 && s.status==="edited")
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  for (const f of frames) { f.group_id="burst"; f.blink_faces=[] }
  frames[0].eyes="open"
  frames[1].eyes="open"
  frames[2].eyes="no_faces"
  frames[2].faces=[]
  frames[0].faces=[
    {bbox:[.2,.4,.1,.1],person_key:"a",eye_open_score:.8},
    {bbox:[.65,.4,.1,.1],person_key:"b",eye_open_score:.5,eyes_unmeasured:true}
  ]
  frames[1].faces=[{bbox:[.45,.4,.1,.1],person_key:"b",eye_open_score:.9}]
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
  await page.goto(path+"/loupe/"+frames[0].id)
  const bar=page.getByRole("group",{name:"Face review"})
  await expect(bar).toContainText("Review 2 faces")
  await expect(page.getByTestId("eye-badge")).toHaveText("Eyes uncertain")
  await page.keyboard.press("f")
  await expect(bar).toContainText("Face 1 of 2 · Uncertain")
  await page.keyboard.press("Shift+f")
  await expect(bar).toContainText("Face 2 of 2 · Open")
  await page.keyboard.press("Escape")
  await expect(bar).toContainText("Review 2 faces")
  await page.getByRole("button",{name:"Compare",exact:true}).click()
  await bar.getByRole("button",{name:"Review 2 faces"}).click()
  await expect(page.getByText("Burst match",{exact:true})).toBeVisible()
  // The preview can be replaced as full resolution loads. Query and measure in one browser task.
  const centers=()=>page.evaluate(()=>Array.from(document.querySelectorAll(".compare-tile .loupe-photo"),img=>{
    const r=img.getBoundingClientRect(), p=img.parentElement!.getBoundingClientRect()
    return Math.round(100*(p.left+p.width/2-r.left)/r.width)
  }))
  await expect.poll(centers).toEqual([70,50])
  const names=page.locator(".compare-name")
  const detail=page.getByTestId("active-face")
  await expect(page.locator(".compare-eyes strong")).toHaveText(["Eyes uncertain","Eyes open"])
  await names.last().click()
  await expect(names.last()).toHaveAttribute("aria-pressed","true")
  await expect(detail).toHaveCount(2)
  await expect.poll(centers).toEqual([70,50])
  await page.keyboard.press("ArrowLeft")
  await expect(names.first()).toHaveAttribute("aria-pressed","true")
  await expect.poll(centers).toEqual([70,50])
  await bar.getByLabel("Next face").click()
  await expect(page.getByText("No match · Fit")).toBeVisible()
  await expect.poll(centers).toEqual([25,50])
  // The second photo has a face, but the selected person is absent.
  await page.keyboard.press("ArrowRight")
  await expect(names.last()).toHaveAttribute("aria-pressed","true")
  await expect(bar).toContainText("No matching face")
  await expect(detail).toHaveCount(1)
  await expect.poll(centers).toEqual([25,50])
  await names.first().click()
  await expect(bar).toContainText("Face 2 of 2")
  await expect.poll(centers).toEqual([25,50])
  await bar.getByLabel("End face review").click()
  await expect.poll(centers).toEqual([50,50])
  await page.goto(path+"/cull")
  await page.getByLabel("Refine photos").click()
  await page.getByRole("button",{name:"Uncertain eyes",exact:true}).click()
  await expect(page.locator(".filter-total output")).toHaveText("1 of 3")
})

test("blink repair locks while pending and supports retry after an undo failure",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires disposable previews")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number;status:string})=>s.frame_count===3 && s.status==="edited")
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const f=frames[0]
  Object.assign(f,{eyes:"closed",patchable:true,blink_patch:null,open_eye_alternate_id:null})
  let reads=0, posts=0, deletes=0
  let finish!:()=>void
  const pending=new Promise<void>(resolve=>{finish=resolve})
  await page.route("**/engine/settings",route=>route.fulfill({json:{blinkfix_enabled:true}}))
  await page.route("**/engine"+path+"/frames?review=true",route=>{
    reads++
    return route.fulfill({json:{frames}})
  })
  await page.route("**/engine"+path+"/frames/"+f.id+"/blinkfix",route=>{
    posts++
    return route.fulfill({json:{job_id:"test-repair"}})
  })
  await page.route("**/engine/jobs/test-repair",async route=>{
    await pending
    await route.fulfill({json:{status:"done",result:{ok:true,patch_id:"repair",proof:"/frames/"+f.id+"/preview"}}})
  })
  await page.route("**/engine/frames/"+f.id,route=>route.fulfill({status:503,json:{detail:"Unavailable"}}))
  await page.route("**/engine/blink-patches/repair",route=>++deletes===1
    ? route.fulfill({status:409,json:{detail:"Cannot undo yet"}})
    : route.fulfill({json:{undone_at:"done"}}))
  await page.goto(path+"/loupe/"+f.id)
  const fix=page.getByTestId("fix-blink"), undo=page.getByTestId("undo-blink")
  await expect(fix).toHaveAttribute("title","Fix blink from the burst donor")
  const initial=reads
  await fix.click()
  await expect(fix).toBeDisabled()
  await expect(fix).toHaveText("Checking eyes…")
  finish()
  await expect(undo).toBeVisible()
  await expect(fix).toHaveCount(0)
  await undo.click()
  await expect(page.getByTestId("blink-note")).toHaveText("Cannot undo yet")
  await expect(undo).toBeEnabled()
  await undo.click()
  await expect(fix).toBeEnabled()
  await expect(undo).toHaveCount(0)
  expect([posts,deletes,reads]).toEqual([1,2,initial])
})

test("curve keyboard editing, rollback, conflict and camera preview", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count>=3)
  const {frames} = await (await page.request.get("/engine/shoots/"+sample.id+"/frames")).json()
  const frame = frames[0]
  const route = "/engine/frames/" + frame.id + "/tone-curve"
  const read = async () => (await (await page.request.get(route)).json()).curves
  const initial = await read()
  const button = (name:string) => page.getByRole("button",{name,exact:true})
  const change = async (action:()=>Promise<void>,status=200) => {
    const response = page.waitForResponse(r=>r.url().endsWith(route) && r.request().method()==="PUT")
    await action()
    expect((await response).status()).toBe(status)
    await expect(page.getByTestId("tone-curve-editor")).toHaveAttribute("aria-busy","false")
  }
  try {
    await page.goto("/shoots/"+sample.id+"/edit/"+frame.id+"?panel=curves")
    await change(()=>button("Reset all curves").click())
    await change(()=>button("Add point").click())
    await expect(page.getByLabel("Curve output")).toHaveValue("128")
    await change(()=>page.getByLabel("Curve output").press("ArrowUp"))
    expect((await read()).ToneCurvePV2012[1]).toEqual([128,129])
    await change(()=>button("Undo curve change").click())
    expect((await read()).ToneCurvePV2012[1]).toEqual([128,128])
    await page.request.put(route,{data:{preset:"matte-film",channel:"red"}})
    const other = await read()
    await change(()=>button("Reset all curves").click(),409)
    expect(await read()).toEqual(other)
    await button("Reload curves").click()
    await button("Compare camera tone").click()
    await expect(page.getByTestId("tone-curve-editor")).toHaveAttribute("aria-busy","false")
    expect(await read()).toEqual(other)
    if (await button("Cancel").isVisible()) await button("Cancel").click()
    else await expect(page.getByText(/No reliable improvement/)).toBeVisible()
  } finally {
    expect((await page.request.put(route,{data:{curves:initial}})).ok()).toBe(true)
  }
})

test("histogram recovers from one failed WebKit decode and bounds persistent failures",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string})=>s.status==="edited")
  await page.addInitScript(()=>{
    const decode=HTMLImageElement.prototype.decode
    HTMLImageElement.prototype.decode=function(){
      if(!this.isConnected && this.src.includes("/render?")){
        const root=document.documentElement
        const count=Number(root.dataset.decodeChecks ?? "0")+1
        root.dataset.decodeChecks=String(count)
        if(count===1 || location.search.includes("persist=1")){
          return Promise.reject(new Error("Simulated decode failure"))
        }
      }
      return decode.call(this)
    }
  })
  const url="/shoots/"+sample.id+"/edit"
  const retry=page.getByRole("button",{name:"Retry histogram"})
  await page.goto(url)
  await expect(page.getByRole("img",{name:/RGB and luminance histogram/})).toBeVisible()
  await expect(page.locator("html")).toHaveAttribute("data-decode-checks","2")
  await expect(retry).toHaveCount(0)
  await page.goto(url+"?persist=1")
  await expect(retry).toBeVisible()
  await expect(page.locator("html")).toHaveAttribute("data-decode-checks","3")
})

test("large receipt search, paging and saved preview keep original indices and focus", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires an isolated edited sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited"&&s.frame_count>2)
  const t=(id:string)=>page.getByTestId(id)
  const files=Array.from({length:3000},(_,i)=>"/output/"+(i%3===2?"Print":"Web")+"/Photo-"+i+(i%3===2?".tif":i%3===1?".xmp":".jpg"))
  await page.route("**/export/delivery",route=>route.fulfill({json:{job_id:"job_many"}}))
  await page.route("**/export/delivery/jobs/job_many",route=>route.fulfill({json:{
    job_id:"job_many",finder:true,status:"done",file_count:files.length,output_folder:"/output",
    total:3000,completed:3000,result:{files,identities:files.map((_,i)=>[1,i,123])},
  }}))
  const handoffs:string[]=[]
  await page.route("**/jobs/job_many/image/**",route=>{
    const request=route.request()
    handoffs.push([request.method(),request.url().split("/image/")[1],request.postData()??""].join(" "))
    return handoffs.length===1 ? route.fulfill({status:409,json:{detail:"Export files changed."}}) :
      route.fulfill({json:{ok:true}})
  })
  await page.route("**/jobs/job_many/preview/*",route=>route.fulfill({contentType:"image/svg+xml",body:'<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"/>'}))
  await page.goto("/shoots/"+sample.id+"/edit")
  await t("open-export").click()
  await t("export-confirm").click()
  const sheet=t("export-dialog")
  const list=sheet.getByRole("list",{name:"Exported files"})
  await expect(list.getByRole("listitem")).toHaveCount(50)
  await sheet.getByLabel("Next files").click()
  await expect(list).toContainText("Photo-50.tif")
  await sheet.getByLabel("Previous files").click()
  await sheet.getByLabel("Preview Web/Photo-48.jpg").click()
  await page.keyboard.press("ArrowRight")
  await expect(t("saved-image")).toHaveAttribute("src",/preview\/50$/)
  await page.keyboard.press("Escape")
  await expect(sheet.getByLabel("Preview Print/Photo-50.tif")).toBeFocused()
  const search=sheet.getByRole("searchbox")
  await search.fill("no-such-file")
  await sheet.getByText("Clear search").click()
  await search.fill("PRINT/")
  for(const width of [320,740,1280]){
    await page.setViewportSize({width,height:720})
    expect(await sheet.evaluate(el=>Array.from(el.children).every(node=>node.scrollWidth<=node.clientWidth+1))).toBe(true)
  }
  await sheet.getByLabel("Preview Print/Photo-2.tif").click()
  await page.keyboard.press("ArrowRight")
  const actions=sheet.getByRole("group",{name:"Selected image"})
  await expect(t("saved-image")).toHaveAttribute("src",/preview\/5$/)
  expect(handoffs).toEqual([])
  await actions.getByRole("button",{name:"Open in Preview"}).click()
  await expect(actions.getByRole("alert")).toContainText("Export files changed")
  await page.keyboard.press("ArrowRight")
  await expect(t("saved-image")).toHaveAttribute("src",/preview\/8$/)
  await expect(actions.getByRole("alert")).toHaveCount(0)
  await actions.getByRole("button",{name:"Reveal in Finder"}).click()
  await expect.poll(()=>handoffs).toEqual(["POST 5/preview ","POST 8/finder "])
  await page.keyboard.press("ArrowLeft")
  await sheet.getByRole("button",{name:"Back to files"}).click()
  await expect(search).toHaveValue("PRINT/")
  await expect(sheet.getByLabel("Preview Print/Photo-5.tif")).toBeFocused()
})

test("compact batch delivery previews the sequence and writes three JPEGs",async({page,browserName})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires an isolated edited sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number;status:string})=>s.status==="edited" && s.frame_count===3)
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/shoots/"+sample.id+"/edit")
  await expect(t("open-export")).toBeEnabled()
  await page.keyboard.press("Control+a")
  await expect(t("selection-count")).toHaveText("3 selected")
  await t("open-export").click()
  await t("compact-delivery").click()
  await expect(t("export-preset-web")).toContainText("1600 px")
  await page.getByLabel("Naming pattern").selectOption("custom-numbered")
  await page.getByPlaceholder("Name before the number").fill(browserName)
  await page.getByLabel("Start number").fill("27")
  await page.getByLabel("Max MB per JPEG").fill("0.01")
  await expect(t("export-confirm")).toBeDisabled()
  await page.getByLabel("Max MB per JPEG").fill("0.75")
  await page.getByText("Preview names · 3 photos").click()
  await expect(t("export-filename-preview")).toContainText(browserName+"-0029_web.jpg")
  await page.screenshot({path:test.info().outputPath("compact.png")})
  const request=page.waitForRequest(r=>r.url().endsWith("/export/delivery") && r.method()==="POST")
  await t("export-confirm").click()
  expect((await request).postDataJSON()).toMatchObject({sequence_start:27,jpeg_max_bytes:750000,preset_ids:["web"],resize:{long_edge:1600,allow_upscale:false}})
  await expect(t("export-summary")).toContainText("3 files",{timeout:90000})
  await expect(page.getByText(browserName+"-0029_web.jpg",{exact:true}).first()).toBeVisible()
})

test("adjustments change edited pixels during a drag and save once on release",async({page})=>{
  // Exercise the immediate estimate without depending on the render being slow.
  await page.route("**/adjustment-proof?**",route=>route.fulfill({status:204}))
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires a disposable edited sample")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number;status:string})=>s.status==="edited"&&s.frame_count>2)
  await page.goto("/shoots/"+sample.id+"/edit")
  const t=(id:string)=>page.getByTestId(id)
  await t("view-side").click()
  const after=t("after-image")
  const before=t("before-image")
  const ready=async()=>after.evaluate((img:HTMLImageElement)=>img.decode())
  await expect(after).toBeVisible()
  await ready()
  await before.evaluate((img:HTMLImageElement)=>img.decode())
  const writes:string[]=[]
  let resume!:()=>void
  const gate=new Promise<void>(resolve=>{resume=resolve})
  await page.route("**/overrides",async route=>{
    writes.push(route.request().postDataJSON().slider)
    await gate
    await route.continue()
  })
  const meter=t("histogram")
  const graph=()=>meter.locator("canvas").evaluate((c:HTMLCanvasElement)=>c.toDataURL())
  await expect(meter.getByRole("img")).toHaveAccessibleName(/RGB and luminance/)
  const drag=async(name:string)=>{
    const priorBins=await graph()
    const control=page.locator('[data-slider="'+name+'"]')
    const slider=control.getByRole("slider")
    await control.evaluate(el=>el.scrollIntoView({block:"center",behavior:"instant"}))
    const thumb=(await slider.boundingBox())!
    const track=(await control.boundingBox())!
    const start=thumb.x+thumb.width/2
    const end=track.x+track.width*(start < track.x+track.width/2 ? .94 : .06)
    await page.mouse.move(start,thumb.y+thumb.height/2)
    await page.mouse.down()
    await page.mouse.move(end,thumb.y+thumb.height/2,{steps:8})
    await expect.poll(()=>after.evaluate(el=>getComputedStyle(el).filter),{message:name,timeout:3500}).not.toBe("none")
    await expect(meter).toContainText("Live estimate")
    await expect(meter).toBeInViewport({ratio:.95})
    await expect.poll(graph,{message:name}).not.toBe(priorBins)
  }
  const original=await before.screenshot()
  const previous=await after.screenshot()
  const src=await after.getAttribute("src")
  await drag("Exposure2012")
  expect(writes).toEqual([])
  await expect.poll(async()=>!(await after.screenshot()).equals(previous)).toBe(true)
  expect((await before.screenshot()).equals(original)).toBe(true)
  await page.mouse.up()
  await expect.poll(()=>writes.length).toBe(1)
  expect(writes).toEqual(["Exposure2012"])
  // Keep the camera response active until the saved image is ready.
  expect(await after.evaluate(el=>getComputedStyle(el).filter)).toContain("url(")
  await expect(meter).toContainText("Live estimate")
  resume()
  await expect(after).not.toHaveAttribute("src",src!)
  await ready()
  await expect(after).toHaveCSS("filter","none")
  const saved=await after.screenshot()
  await drag("Contrast2012")
  await expect.poll(async()=>!(await after.screenshot()).equals(saved)).toBe(true)
  expect(writes).toEqual(["Exposure2012"])
  await page.mouse.up()
  await expect.poll(()=>writes.length).toBe(2)
  await expect(after).toHaveCSS("filter","none")
  expect(writes).toEqual(["Exposure2012","Contrast2012"])

  // Keep later adjustments independent. Reject each save and make sure
  // the temporary filter disappears without overwriting the earlier edit.
  const committedSrc=await after.getAttribute("src")
  let rejected=0
  await page.route("**/overrides",route=>{
    rejected++
    return route.fulfill({status:503,json:{detail:"Save unavailable."}})
  })
  for(const title of ["White balance","Presence"]){
    const toggle=page.locator(".adjustment-section").filter({hasText:title})
    if(await toggle.getAttribute("aria-expanded")==="false") await toggle.click()
  }
  for(const name of ["Highlights2012","Shadows2012","Whites2012","Blacks2012","Temperature","Tint","Texture","Clarity2012","Vibrance","Saturation"]){
    const priorBins=await graph()
    const count=rejected
    const committed=await after.screenshot()
    await drag(name)
    expect(rejected).toBe(count)
    await expect.poll(async()=>!(await after.screenshot()).equals(committed),{message:name,timeout:3500}).toBe(true)
    await page.mouse.up()
    await expect.poll(()=>rejected).toBe(count+1)
    await expect(after).toHaveCSS("filter","none")
    await expect(meter).toContainText("Clipping")
    await expect.poll(graph,{message:name}).toBe(priorBins)
    await expect(after).toHaveAttribute("src",committedSrc!)
  }
  const moveRange=async(id:string)=>{
    const range=t(id)
    await range.scrollIntoViewIfNeeded()
    const box=(await range.boundingBox())!
    await page.mouse.move(box.x+box.width*.9,box.y+box.height/2)
    await page.mouse.down()
    await page.mouse.move(box.x+box.width*.7,box.y+box.height/2,{steps:4})
  }
  await moveRange("style-intensity")
  await expect.poll(()=>after.evaluate(el=>getComputedStyle(el).filter),{timeout:3500}).not.toBe("none")
  await page.mouse.up()
  await expect(after).toHaveCSS("filter","none")
  await page.getByText("Smart tools & local adjustments").click()
  const localWrites:Record<string,number>[]=[]
  page.on("request",req=>{
    if(req.method()==="POST" && req.url().endsWith("/local-adjust")) localWrites.push(req.postDataJSON())
  })
  const expected:Record<string,number>={}
  for(const key of ["subject","background","skin"]){
    const id="local-"+key
    const prior=await after.getAttribute("src")
    await moveRange(id)
    await expect(meter).toContainText("Live estimate")
    await expect(meter).toBeInViewport({ratio:.95})
    await expect(t("local-proof")).toBeVisible()
    expect(localWrites).toHaveLength(Object.keys(expected).length)
    expected[key]=Number(await t(id).inputValue())/100
    await page.mouse.up()
    await expect(t("local-proof"),key+" preview should clear after save").toHaveCount(0)
    expect(localWrites).toHaveLength(Object.keys(expected).length)
    expect(localWrites.at(-1)).toMatchObject(expected)
    await expect(after).not.toHaveAttribute("src",prior!)
  }
  await page.reload()
  await page.getByText("Smart tools & local adjustments").click()
  for(const [key,value] of Object.entries(expected))
    await expect(t("local-"+key)).toHaveValue(String(Math.round(value*100)))
})

test("Compare finds the open-eye group even when another photo comes next", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires a disposable sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const path = "/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count===3).id
  const {frames} = await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [base, adjacent, best] = frames
  // The nearest burst neighbor must compete with the more distant open-eye
  // match. Otherwise the same distant photo wins even without eye matching.
  Object.assign(base,{eyes:"partial", group_id:"burst", open_eye_alternate_id:best.id, blink_patch:null})
  Object.assign(adjacent,{eyes:"partial", group_id:"burst", open_eye_alternate_id:null})
  Object.assign(best,{eyes:"open", group_id:"burst", locked_manual:0, misfire:0, blur:0, duplicate_of:null})
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
  const clear = ()=>page.evaluate(id=>sessionStorage.removeItem("aos-select:"+id),base.shoot_id)
  for(const url of ["/loupe/"+base.id, "/cull?focus="+base.id]) {
    if(page.url()!=="about:blank") await clear()
    await page.goto(path+url)
    await expect(page.getByTestId("swap-open-eye")).toBeVisible()
    await page.getByRole("button",{name:"Compare",exact:true}).click()
    await expect(page.locator(".compare-name span")).toHaveText([base.filename,best.filename])
    const decisions=page.getByTestId("review-dock")
    await expect(decisions).toHaveAccessibleName("Review "+base.filename)
    await page.locator(".compare-name").last().click()
    await expect(decisions).toHaveAccessibleName("Review "+best.filename)
    await expect(page.getByLabel("Refine photos")).toHaveCount(0)
    await page.keyboard.press("c")
    if(url.includes("/cull")) await expect(page.getByLabel("Refine photos")).toBeVisible()
  }
  best.locked_manual=1
  best.pick=-1
  await page.goto(path+"/loupe/"+base.id)
  await expect(page.getByTestId("loupe-filename")).toHaveText(base.filename)
  await expect(page.getByTestId("swap-open-eye")).toHaveCount(0)
  // The previous comparison is still selected. Keep it until explicitly cleared.
  await page.keyboard.press("c")
  await expect(page.locator(".compare-name span")).toHaveText([base.filename,best.filename])
  await clear()
  await page.reload()
  await expect(page.getByTestId("loupe-filename")).toHaveText(base.filename)
  await page.keyboard.press("c")
  await expect(page.locator(".compare-name span")).toHaveText([base.filename,adjacent.filename])
})

test("repair reviews each person and recovers from missing previews without losing choices",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires a disposable sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const path = "/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count===3).id
  const {frames} = await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const base = frames[0]
  const box = [.15,.2,.3,.5]
  Object.assign(base,{eyes:"closed",blink_faces:[{person_key:"left"},{person_key:"right"}],blink_patch:null})
  const choices = Array.from({length:120},(_,i)=>({id:"source-"+i,filename:"Photo "+(i+1)+".jpg",box}))
  const people = [{key:"left",box,choices},{key:"right",box:[.55,.2,.3,.5],choices}]
  await page.route("**/engine/settings",route=>route.fulfill({json:{blinkfix_enabled:true}}))
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
  let online=false
  const plans:unknown[]=[]
  await page.route("**/engine"+path+"/frames/"+base.id+"/blinkfix",route=>{
    if(route.request().method()==="GET") return !online
      ? route.fulfill({status:503,json:{detail:"Try later"}})
      : route.fulfill({json:{people}})
    plans.push(route.request().postDataJSON())
    return route.fulfill({json:{job_id:"test-match"}})
  })
  await page.route("**/engine/jobs/test-match",route=>route.fulfill({json:{status:"done",result:{ok:false,message:"Review again"}}}))
  const source=await (await page.request.get("/engine/frames/"+frames[1].id+"/preview")).body()
  await page.route("**/engine/frames/source-*/preview*",route=>{
    if(route.request().url().endsWith("source-119/preview"))return route.fulfill({status:503,body:"failed"})
    return route.fulfill({body:source,contentType:"image/jpeg"})
  })
  await page.goto(path+"/loupe/"+base.id)
  const dialog=page.getByTestId("repair-sheet")
  const next=dialog.getByRole("button",{name:"Next person"})
  const repair=dialog.getByRole("button",{name:"Repair eyes"})
  await page.getByTestId("fix-blink").click()
  await expect(dialog.getByText("Try again")).toBeVisible()
  online=true
  await dialog.getByText("Try again").click()
  await expect(next).toBeEnabled()
  await expect(dialog.getByRole("radio")).toHaveCount(5)
  await page.keyboard.press("End")
  await expect(dialog.getByRole("radio",{checked:true})).toHaveAccessibleName("Photo 120.jpg")
  await expect(dialog.getByText("Retry")).toBeVisible()
  await expect(next).toBeDisabled()
  await dialog.getByText("Retry").click()
  await expect(next).toBeEnabled()
  await next.click()
  await expect(dialog).toContainText("Person 2 of 2")
  await expect(repair).toBeEnabled()
  await page.keyboard.press("ArrowRight")
  await expect(dialog.getByRole("radio",{checked:true})).toHaveAccessibleName("Photo 2.jpg")
  await dialog.getByRole("button",{name:"Back"}).click()
  await expect(dialog.getByRole("radio",{checked:true})).toHaveAccessibleName("Photo 120.jpg")
  await next.click()
  await expect(dialog.getByRole("radio",{checked:true})).toHaveAccessibleName("Photo 2.jpg")
  await page.setViewportSize({width:390,height:680})
  await expect(dialog.getByRole("radio")).toHaveCount(5)
  expect(await dialog.evaluate(el=>Array.from(el.querySelectorAll(".repair-pager,.repair-actions")).every(
    row=>row.scrollWidth<=row.clientWidth+1))).toBeTruthy()
  await repair.click()
  await expect.poll(()=>plans).toEqual([{left:"source-119",right:"source-1"}])
})

test("delivery credits stay with one export and private source details can be omitted", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {status:string}) => s.status === "edited")
  const t = (id: string) => page.getByTestId(id)
  await page.goto("/shoots/" + sample.id + "/edit")
  await t("open-export").click()
  const panel = t("delivery-metadata")
  await panel.locator("summary").click()
  const camera = panel.getByRole("checkbox")
  await expect(camera).toBeChecked()
  await camera.uncheck()
  await panel.getByLabel("Creator").fill("Studio Y")
  await panel.getByLabel("Keywords").fill(", ,")
  await expect(t("export-confirm")).toBeDisabled()
  await panel.getByRole("button", {name:"Clear fields"}).click()
  await expect(panel.getByLabel("Creator")).toHaveValue("")
  await t("export-preset-xmp").click()
  await expect(t("export-confirm")).toBeDisabled()
  await expect(page.getByText(/Remove XMP sidecars/)).toBeVisible()
  await t("export-preset-xmp").click()
  await page.setViewportSize({width:320,height:568})
  await panel.getByLabel("Caption").fill("Café & garden")
  expect(await panel.evaluate(node => node.scrollWidth <= node.clientWidth + 1)).toBe(true)
  await expect(t("export-confirm")).toBeInViewport({ratio:1})
  const sent = page.waitForRequest(req => req.url().endsWith("/export/delivery") && req.method() === "POST")
  await t("export-confirm").click()
  expect((await sent).postDataJSON()).toMatchObject({
    include_source_metadata:false, iptc:{caption:"Café & garden"},
  })
  await expect(t("export-summary")).toBeVisible({timeout:90000})
  await page.setViewportSize({width:1280,height:800})
  await page.getByRole("button",{name:"New export"}).click()
  await panel.locator("summary").click()
  await expect(camera).toBeChecked()
  await expect(panel.getByLabel("Caption")).toHaveValue("")
  await panel.getByLabel("Creator").fill("First client")
  await page.keyboard.press("Escape")
  await t("open-export").click()
  await panel.locator("summary").click()
  await expect(panel.getByLabel("Creator")).toHaveValue("")
})

test("offline gallery returns renamed favorites to the proof sheet without changing ratings", async ({page,browser}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires a disposable sample gallery")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s: {status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const base = "/engine/shoots/"+sample.id
  const frames = async () => (await (await page.request.get(base+"/frames")).json()).frames as
    {id:string;filename:string;pick:number;rating:number}[]
  const before=await frames()
  const job=await (await page.request.post(base+"/export/delivery", {data:{
    gallery:true,template:"Client-{seq:04d}",preset_ids:["web"],frame_ids:before.map(f=>f.id),
  }})).json()
  const receipt = async () => (await (await page.request.get("/engine/export/delivery/jobs/"+job.job_id)).json())
  await expect.poll(async ()=>(await receipt()).status,{timeout:90000}).toBe("done")
  const {gallery}= (await receipt()).result
  const html=await readFile(gallery,"utf8")
  expect(html).not.toContain(before[0].id)
  expect(html).not.toContain(before[0].filename)
  const client=await browser.newPage({offline:true,viewport:{width:375,height:812},colorScheme:"dark"})
  const requests:string[]=[]
  client.on("request",req=>{if(/^https?:/.test(req.url()))requests.push(req.url())})
  let text=""
  try {
    await client.addInitScript(()=>{
      Object.defineProperty(window, "localStorage", {get(){throw new Error("Storage unavailable")}})
      Object.defineProperty(navigator, "clipboard", {value:undefined})
    })
    await client.goto(pathToFileURL(gallery).href)
    const cards=client.locator("article:visible")
    await expect(cards).toHaveCount(3)
    await cards.first().locator(".heart").click()
    await cards.last().locator(".view").click()
    await client.keyboard.press("f")
    await client.keyboard.press("ArrowRight")
    await expect(client.locator("#caption")).toHaveText("Client-0001.jpg")
    await client.keyboard.press("Escape")
    await client.getByRole("button",{name:"Favorites 2"}).click()
    await expect(cards).toHaveCount(2)
    const search=client.getByRole("searchbox")
    await search.fill("0002")
    await expect(client.getByText("No matching photos")).toBeVisible()
    await search.fill("0001")
    await expect(cards).toHaveCount(1)
    await client.getByRole("button",{name:"Share favorites"}).click()
    text=await client.getByLabel("Favorites list").inputValue()
    expect(text.split("\n").slice(1)).toEqual(["Client-0001.jpg","Client-0003.jpg"])
    await client.getByRole("button",{name:"Copy list"}).click()
    await expect(client.getByText(/Use Copy on the selected text/)).toBeVisible()
    expect(await client.locator("textarea").evaluate(el=>el.selectionStart===0 && el.selectionEnd===el.value.length)).toBe(true)
    const download=client.waitForEvent("download")
    await client.getByRole("button",{name:"Save text file"}).click()
    expect(await readFile(await (await download).path(),"utf8")).toBe(text)
    expect(requests).toEqual([])
    expect(await client.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
  } finally { await client.close() }

  await page.goto("/shoots/"+sample.id+"/edit")
  const t=(id:string)=>page.getByTestId(id)
  await t("open-proof").click()
  const sheet=t("proof-sheet")
  await expect(sheet.getByRole("checkbox")).toHaveCount(3)
  const selectAll=sheet.getByRole("button",{name:"Select visible",exact:true})
  if (await selectAll.isVisible()) await selectAll.click()
  await expect(t("proof-export")).toHaveText("Export 3…")
  await sheet.getByRole("button",{name:"Client favorites"}).click()
  const preview=t("client-favorites")
  await preview.getByRole("textbox").fill(text.replace("Client-0003","Client-0999"))
  await preview.getByRole("button",{name:"Preview matches"}).click()
  await expect(preview.getByRole("alert")).toBeVisible()
  await expect(t("proof-export")).toHaveText("Export 3…")
  await preview.locator('input[type=file]').setInputFiles({name:"Favorites.txt",mimeType:"text/plain",buffer:Buffer.from(text)})
  await expect(preview.getByRole("listitem")).toHaveCount(2)
  for (const frame of [before[0],before[2]]) await expect(preview).toContainText(frame.filename)
  await preview.getByRole("button",{name:"Select 2 photos"}).click()
  await expect(t("proof-export")).toHaveText("Export 2…")
  await expect(sheet.getByRole("checkbox")).toHaveCount(2)
  await sheet.getByRole("button",{name:"Undo proof selection"}).click()
  await expect(t("proof-export")).toHaveText("Export 3…")
  const decisions=(rows:typeof before)=>rows.map(({id,pick,rating})=>({id,pick,rating}))
  expect(decisions(await frames())).toEqual(decisions(before))
})
