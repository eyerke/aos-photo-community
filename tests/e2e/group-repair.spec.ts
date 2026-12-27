import {createHash} from "node:crypto"
import {expect,test,type Page} from "@playwright/test"

// Report warm input-to-preview readiness separately from the initial repair.
// Record measurements without making a busy CI machine a performance gate.
async function measureComparison(page:Page) {
  const latency = {original:[] as number[],proof:[] as number[]}
  await page.evaluate(()=>{
    for (const key of ["keydown","keyup"]) {
      window.addEventListener(key,event=>{
        if ((event as KeyboardEvent).code==="Space") performance.mark("compare-eyes")
      },true)
    }
  })
  for (let i=0;i<20;i++) {
    for (const view of ["original","proof"] as const) {
      if (view==="original") await page.keyboard.down("Space")
      else await page.keyboard.up("Space")
      latency[view].push(await page.evaluate(async target=>{
        const start = performance.getEntriesByName("compare-eyes").at(-1)!.startTime
        const proof = target==="proof"
        for (let tick=0;tick<120;tick++) {
          await new Promise(requestAnimationFrame)
          const panel=document.querySelector<HTMLElement>('[data-testid="eye-zoom-strip"]')
          const photo=document.querySelector<HTMLImageElement>('[data-testid="loupe-image"]')
          if (panel?.dataset.source!==target || !photo?.complete || !photo.naturalWidth ||
              photo.src.includes("/blink-patches/")!==proof) continue
          const tiles=Array.from(panel.querySelectorAll<HTMLCanvasElement|HTMLImageElement>(proof?"canvas":"img"))
          if (tiles.length!==4 || !tiles.every(tile=>tile instanceof HTMLImageElement
            ? tile.complete && tile.naturalWidth
            : tile.getContext("2d")!.getImageData(128,128,1,1).data[3]===255)) continue
          await photo.decode()
          return performance.now()-start
        }
        throw new Error("Incomplete comparison view: "+target)
      },view))
    }
  }
  for (const [view,values] of Object.entries(latency)) {
    values.sort((a,b)=>a-b)
    console.log("Eye comparison (ms)",view,{median:(values[9]+values[10])/2,p95:values[18],max:values[19]})
  }
}

test("group repair uses measured eyes, preserves decisions and can be undone",async({page})=>{
  const path=process.env.AOS_PUBLIC_BLINK_FIXTURE
  test.skip(!path || process.env.AOS_STUDIO_TEST!=="1","Requires a disposable public blink pair on Mac")
  const t=(id:string)=>page.getByTestId(id)
  const started=await (await page.request.post("/engine/shoots",{data:{path,workflow:"edit"}})).json()
  const job=async()=>await (await page.request.get("/engine/jobs/"+started.job_id)).json()
  await expect.poll(async()=>(await job()).status,{timeout:90000}).toBe("done")
  const shoot="/shoots/"+(await job()).result.shoot_id
  const list=async()=> (await (await page.request.get("/engine"+shoot+"/frames?review=true")).json()).frames
  const frames=await list()
  const base=frames.find((f:{filename:string})=>f.filename==="base.jpg")
  const digest=async(route:string)=>{
    const image=await page.request.get("/engine/frames/"+base.id+"/"+route)
    expect(image.ok()).toBeTruthy()
    return createHash("sha256").update(await image.body()).digest("hex")
  }
  const capture=await digest("preview?tier=original")
  const before=await digest("render?which=before")
  const after=await digest("render?which=after")
  await page.emulateMedia({colorScheme:test.info().project.name==="webkit" ? "dark" : "light"})
  // Use the exact measurements displayed in this session. A second Vision
  // pass after reopening can shift the eye window by a pixel.
  const measure = ()=>page.waitForResponse("**/frames/"+base.id+"/eye-zoom").then(response=>response.json())
  let measurement = measure()
  await page.goto(shoot+"/loupe/"+base.id)
  await expect(page.getByTestId("loupe-image")).toBeVisible()
  await t("fix-blink").click()
  const dialog=page.getByRole("dialog")
  await expect(dialog).toContainText("donor.jpg")
  await expect(dialog.getByRole("button",{name:/repair/i})).toBeEnabled()
  await page.screenshot({animations:"disabled",path:test.info().outputPath("pair.png")})
  await dialog.getByRole("button",{name:/repair/i}).click()
  await expect(t("undo-blink")).toBeVisible({timeout:30000})
  const strip = t("eye-zoom-strip")
  const detail = strip.locator("canvas")
  const original = page.getByRole("button",{name:"Original",exact:true})
  const repaired = page.getByRole("button",{name:"Repaired",exact:true})
  async function checkProof(){
    const zoom = await measurement
    const windows = zoom.crops.flatMap((c:{face_window:number[],eye_window:number[]})=>[c.face_window,c.eye_window])
    expect(windows).toHaveLength(4)
    await expect(repaired).toHaveAttribute("aria-pressed","true")
    await expect(t("loupe-image")).toHaveAttribute("src",/blink-patches.*proof/)
    await expect(strip).toContainText("Eyes from donor.jpg")
    await expect(strip).toContainText("Unchanged")
    await expect(t("eye-zoom-eyes")).toHaveCount(0)
    await expect(t("eye-badge")).toHaveCount(0)
    await expect(detail).toHaveCount(windows.length)
    // A canvas can be mounted but empty in WebKit. Compare its actual pixels
    // to the measured window in the image currently displayed by Loupe.
    const matches = await detail.evaluateAll((nodes,rects:number[][])=>{
      const photo = document.querySelector<HTMLImageElement>('[data-testid="loupe-image"]')!
      return nodes.map((node,i)=>{
        const [x,y,w,h] = rects[i]
        const ref = document.createElement("canvas")
        ref.width=ref.height=256
        const ctx=ref.getContext("2d")!
        ctx.imageSmoothingQuality="high"
        ctx.drawImage(photo,x*photo.naturalWidth,y*photo.naturalHeight,w*photo.naturalWidth,h*photo.naturalHeight,0,0,256,256)
        const expected = ctx.getImageData(0,0,256,256).data
        const actual = (node as HTMLCanvasElement).getContext("2d")!.getImageData(0,0,256,256).data
        // WebKit can round a few channels one level differently when
        // resampling on screen and off screen. Alpha must match exactly.
        let rounded=0
        for (let j=0;j<actual.length;j++) {
          if (actual[j]===expected[j]) continue
          if (j%4===3 || Math.abs(actual[j]-expected[j])>1) return false
          rounded++
        }
        return actual[(128*256+128)*4+3]===255 && rounded<actual.length/1000
      })
    },windows)
    expect(matches).toEqual([true,true,true,true])
  }
  async function checkOriginal(){
    await expect(original).toHaveAttribute("aria-pressed","true")
    await expect(t("loupe-image")).toHaveAttribute("src",/frames.*preview\?tier=original/)
    await expect(t("eye-zoom-eyes").first()).toHaveText("Partial")
    await expect(detail).toHaveCount(0)
  }
  await checkProof()
  if (process.env.AOS_MEASURE_EYE_REVIEW==="1") await measureComparison(page)
  const proofTop = (await t("eye-zoom-face").first().boundingBox())!.y
  await page.keyboard.down("Space")
  await checkOriginal()
  expect(Math.abs((await t("eye-zoom-face").first().boundingBox())!.y-proofTop)).toBeLessThan(2)
  await page.keyboard.up("Space")
  await checkProof()
  await page.keyboard.press("f")
  await page.keyboard.press("m")
  await expect(t("blink-box")).toHaveCount(1)
  const nav = page.getByRole("group",{name:"Face review"})
  await expect(nav).toContainText("Repair preview")
  await original.click()
  await checkOriginal()
  await expect(nav).toContainText("Partial")
  await repaired.click()
  await checkProof()
  await page.route("**/blink-patches/*/proof",r=>r.fulfill({status:503}),{times:1})
  measurement = measure()
  await page.reload()
  await expect(page.getByText("Preview unavailable",{exact:true})).toBeVisible()
  await expect(strip.locator("img,canvas")).toHaveCount(0)
  await page.getByRole("button",{name:"Retry preview"}).click()
  await checkProof()
  measurement = measure()
  await page.reload()
  await checkProof()
  await expect(t("blink-box")).toHaveCount(0)
  await page.keyboard.down("Space")
  await checkOriginal()
  await page.evaluate(()=>window.dispatchEvent(new Event("blur")))
  await checkProof()
  await page.keyboard.up("Space")
  expect(await digest("preview?tier=original")).toBe(capture)
  expect(await digest("render?which=before")).toBe(before)
  expect(await digest("render?which=after")).not.toBe(after)
  await page.goto(shoot+"/edit/"+base.id)
  await t("view-side").click()
  await expect(t("side-by-side")).toContainText("After · Eyes repaired")
  await t("face-jump").click()
  await expect(t("face-compare")).toContainText("Eyes from donor.jpg")
  await page.getByRole("button",{name:"Next face"}).click()
  await expect(t("face-compare")).not.toContainText("Eyes from")
  await t("face-jump").click()
  await t("open-proof").click()
  await expect(page.getByRole("dialog")).toContainText("Review eye repair")
  await page.getByRole("button",{name:"Inspect base.jpg"}).click()
  await expect(t("proof-viewer")).toContainText("Eyes repaired")
  const viewer=t("proof-viewer")
  await viewer.getByRole("button",{name:"Check repair"}).click()
  await expect(viewer.getByTestId("face-compare")).toContainText("Eyes from donor.jpg")
  await page.keyboard.press("Escape")
  await expect(viewer.getByTestId("face-compare")).toHaveCount(0)
  await expect(viewer).toBeVisible()
  await page.keyboard.press("f")
  await expect(viewer.getByTestId("face-compare")).toBeVisible()
  await viewer.getByRole("button",{name:"Next photo"}).click()
  await expect(viewer.getByTestId("face-compare")).toHaveCount(0)
  await expect(viewer).not.toContainText("Eyes repaired")
  // A mirror changes pixel positions, but the donor must stay associated
  // with the repaired person in both Edit and the delivery proof.
  const geometry="/engine/frames/"+base.id+"/geometry"
  expect((await page.request.post(geometry,{data:{flip_h:true}})).ok()).toBe(true)
  await page.goto(shoot+"/edit/"+base.id)
  await t("face-jump").click()
  await expect(t("face-compare")).toContainText("Eyes from donor.jpg")
  await expect(t("face-compare").getByTestId("before-image")).not.toHaveCSS("transform","none")
  await t("face-jump").click()
  await t("open-proof").click()
  await page.getByRole("button",{name:"Inspect base.jpg"}).click()
  await viewer.getByRole("button",{name:"Check repair"}).click()
  await expect(viewer.getByTestId("face-compare")).toContainText("Eyes from donor.jpg")
  await expect(viewer.getByTestId("before-image")).not.toHaveCSS("transform","none")
  expect((await page.request.post(geometry,{data:{flip_h:false}})).ok()).toBe(true)
  measurement = measure()
  await page.goto(shoot+"/loupe/"+base.id)
  await checkProof()
  await t("undo-blink").click()
  await expect(t("eye-zoom-eyes").first()).toHaveText("Partial")
  await expect(repaired).toHaveCount(0)
  await page.reload()
  await expect(t("eye-zoom-eyes").first()).toHaveText("Partial")
  await expect(t("fix-blink")).toBeVisible()
  expect(await digest("render?which=after")).toBe(after)
  const decisions=(rows:typeof frames)=>rows.map((f:{id:string;pick:number;rating:number})=>[f.id,f.pick,f.rating])
  expect(decisions(await list())).toEqual(decisions(frames))

  // Grid and Loupe share the decision bar. Check a real write and undo while
  // the photographer follows the same person, including automatic advance.
  await page.goto(shoot+"/cull?focus="+base.id)
  await t("compare-toggle").click()
  await page.keyboard.press("f")
  await expect(t("active-face")).toHaveCount(2)
  const dock=t("review-dock")
  await expect(dock).toHaveAccessibleName("Review base.jpg")
  const advance=dock.getByLabel("Auto-advance")
  if(await advance.getAttribute("aria-pressed")==="false") await advance.click()
  const stars=base.rating===4 ? 3 : 4
  await dock.getByLabel("Rate "+stars+" stars").click()
  await expect(dock).toHaveAccessibleName("Review donor.jpg")
  await expect(t("active-face")).toHaveCount(2)
  expect((await list()).find((f:{id:string})=>f.id===base.id).rating).toBe(stars)
  await dock.getByLabel("Undo review change").click()
  await expect(dock).toHaveAccessibleName("Review base.jpg")
  await expect(t("active-face")).toHaveCount(2)
  expect(decisions(await list())).toEqual(decisions(frames))
})

test("finish a copy previews eraser, transparent background and 2x before saving",async({page})=>{
  const path=process.env.AOS_PUBLIC_FINISH_FIXTURE
  test.skip(!path || process.env.AOS_STUDIO_TEST!=="1","Requires a public photo and packaged Mac Vision")
  const started=await (await page.request.post("/engine/shoots",{data:{path,workflow:"edit"}})).json()
  const job=async()=>await (await page.request.get("/engine/jobs/"+started.job_id)).json()
  await expect.poll(async()=>(await job()).status,{timeout:90000}).toBe("done")
  const shoot="/shoots/"+(await job()).result.shoot_id
  const {frames}=await (await page.request.get("/engine"+shoot+"/frames?review=true")).json()
  await page.goto(shoot+"/edit/"+frames[0].id)
  await page.getByLabel("More edit actions").click()
  await page.getByRole("button",{name:/Finish a copy/}).click()
  const dialog=page.getByRole("dialog")
  await dialog.getByLabel("Remove background").check()
  await dialog.getByLabel("Enlarge 2×").check()
  await dialog.getByText("Eraser brush").click()
  const canvas=dialog.getByTestId("erase-canvas")
  await canvas.click({position:{x:30,y:30}})
  await dialog.getByText("Undo stroke").click()
  await expect(dialog.getByText("Undo stroke")).toHaveCount(0)
  await canvas.click({position:{x:40,y:40}})
  await dialog.getByRole("button",{name:"Hide",exact:true}).click()
  await canvas.click({position:{x:25,y:35}})
  await dialog.getByRole("button",{name:"Restore",exact:true}).click()
  await canvas.click({position:{x:145,y:130}})
  await dialog.getByRole("button",{name:"4×"}).click()
  await dialog.getByRole("button",{name:"Fit",exact:true}).click()
  await dialog.getByText("Preview changes").click()
  await expect(dialog.getByAltText("Finished preview")).toBeVisible()
  await dialog.getByAltText("Finished preview").evaluate((el:HTMLImageElement)=>el.decode())
  await page.screenshot({animations:"disabled",path:test.info().outputPath("finished.png")})
  await dialog.getByText("Compare original").click()
  await expect(dialog.getByText("Save PNG")).toBeDisabled()
  await dialog.getByText("Show result").click()
  await dialog.getByText("Save PNG").click()
  await expect(dialog.getByText("Copy saved")).toBeVisible()
  await expect(dialog.getByText("Show in Finder")).toBeVisible()
})
