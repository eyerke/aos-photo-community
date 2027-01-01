import {test,expect,type Page,type Locator} from "@playwright/test"

async function openSample(page:Page, index=0, upright=false) {
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const shoot=shoots.reverse().find((s:{status:string;frame_count:number})=>s.frame_count===3 && s.status==="edited")
  const path="/shoots/"+shoot.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  if(upright){
    // The disposable library is shared with crop and flip tests. Establish
    // real, untransformed geometry so subsequent saves keep the same recipe.
    const reset=await page.request.post("/engine/frames/"+frames[index].id+"/geometry",{
      data:{aspect:"original",crop:null,angle:0,rotation:0,flip_h:false,flip_v:false},
    })
    expect(reset.ok()).toBe(true)
  }
  await page.goto(path+"/edit/"+frames[index].id)
  await expect(page.getByTestId("after-image")).toBeVisible()
}

const pixels=(image:Locator)=>image.evaluate(el=>{
  const img=el as HTMLImageElement
  return img.naturalWidth ? img.clientWidth/img.naturalWidth : 0
})

// WebKit may resample a rotated layer when the neighboring proof gets its
// own compositor surface. Check the decoded pixels and the actual framing
// independently, including the clipping box and any filters on ancestors.
async function portraitOriginal(figure: Locator) {
  const original = figure.getByTestId("before-image")
  await expect(original).toBeVisible()
  await expect(figure.locator("img")).toHaveCount(1)
  return original.evaluate(async (img: HTMLImageElement) => {
    await img.decode()
    const canvas = document.createElement("canvas")
    canvas.width = img.naturalWidth
    canvas.height = img.naturalHeight
    const ctx = canvas.getContext("2d")!
    ctx.drawImage(img, 0, 0)
    const rgba = ctx.getImageData(0, 0, canvas.width, canvas.height)
    const digest = await crypto.subtle.digest("SHA-256", rgba.data.buffer)
    const layers = []
    for (let node: HTMLElement | null = img; node; node = node.parentElement) {
      const css = getComputedStyle(node)
      const {x, y, width, height} = node.getBoundingClientRect()
      layers.push({x, y, width, height, transform: css.transform, origin: css.transformOrigin,
        filter: css.filter, opacity: css.opacity, clip: css.clipPath, overflow: css.overflow})
      if (node.tagName === "FIGURE") break
    }
    return {width: canvas.width, height: canvas.height, pixels: [...new Uint8Array(digest)], layers}
  })
}

const focus=(image:Locator)=>image.evaluate(el=>{
  const box=el.getBoundingClientRect()
  const host=el.closest(".inspection-pane")!.getBoundingClientRect()
  return (host.left+host.width/2-box.left)/box.width
})

test.beforeEach(()=>test.skip(process.env.AOS_STUDIO_TEST!=="1","Use the disposable sample library"))

test("pixel inspection follows a detail, links both panes and resets on navigation",async({page})=>{
  await openSample(page)
  const t=(id:string)=>page.getByTestId(id)
  const after=t("after-image"),before=t("before-image")
  await expect.poll(()=>pixels(after)).toBeGreaterThan(0)
  // The decoded image fills the pane until FitPhoto measures the aspect ratio.
  // Calculate the click on the photograph, never the temporary full-width box.
  await expect.poll(()=>after.evaluate(el=>el.style.width)).toMatch(/px$/)
  const box=(await after.boundingBox())!
  await after.dblclick({position:{x:box.width*.58,y:box.height/2}})
  await expect.poll(()=>pixels(after)).toBe(1)
  await expect.poll(()=>focus(after)).toBeCloseTo(.58,2)
  await t("zoom-preview-2").click()
  await expect.poll(()=>pixels(after)).toBe(2)
  await t("view-side").click()
  await expect.poll(()=>pixels(before)).toBe(2)
  const pane=(await page.locator(".inspection-pane").first().boundingBox())!
  const x=pane.x+pane.width/2,y=pane.y+pane.height/2
  await page.mouse.move(x,y)
  await page.mouse.down()
  await page.mouse.move(x-90,y+35,{steps:5})
  await page.mouse.up()
  await expect.poll(()=>focus(before)).toBeGreaterThan(.585)
  await expect.poll(()=>focus(after)).toBeCloseTo(await focus(before),2)
  await page.getByRole("button",{name:"Editing panel",exact:true}).click()
  await expect.poll(()=>pixels(after)).toBe(2)
  await page.keyboard.press("z")
  await expect(t("view-mode")).toHaveAttribute("data-scale","0")
  await page.keyboard.press("z")
  await expect.poll(()=>pixels(after)).toBe(1)
  const previous=await page.url()
  await page.keyboard.press("ArrowRight")
  await expect(page).not.toHaveURL(previous)
  await expect(t("view-mode")).toHaveAttribute("data-scale","0")
})

test("divider drag, keys, peek and compact zoom preserve the displayed photo",async({page})=>{
  await openSample(page)
  const t=(id:string)=>page.getByTestId(id)
  const url=page.url()
  await t("view-split").click()
  const line=t("split-divider")
  const area=(await t("compare").boundingBox())!
  await page.mouse.move(area.x+area.width/2,area.y+area.height/2)
  await page.mouse.down()
  await page.mouse.move(area.x+area.width*.72,area.y+area.height/2,{steps:5})
  await page.mouse.up()
  await expect(line).toHaveAttribute("aria-valuenow","72")
  await line.press("Shift+ArrowLeft")
  await expect(line).toHaveAttribute("aria-valuenow","62")
  await line.press("Home")
  await expect(line).toHaveAttribute("aria-valuenow","0")
  await line.press("Enter")
  await expect(line).toHaveAttribute("aria-valuenow","50")
  await expect(page).toHaveURL(url)
  await line.blur()
  await page.keyboard.down("\\")
  await expect(t("view-mode")).toHaveAttribute("data-view","before")
  await page.evaluate(()=>window.dispatchEvent(new Event("blur")))
  await expect(t("view-mode")).toHaveAttribute("data-view","split")
  await page.keyboard.up("\\")
  for(const width of [320,390,740]){
    await page.setViewportSize({width,height:820})
    await page.getByLabel("Preview scale").selectOption("2")
    await expect.poll(()=>pixels(t("after-image"))).toBe(2)
    await expect(line).toBeInViewport({ratio:.98})
    await expect(t("open-export")).toBeInViewport({ratio:1})
  }
  await t("crop-tool").click()
  await expect(t("view-mode")).toHaveAttribute("data-view","after")
  await expect(t("view-mode")).toHaveAttribute("data-scale","0")
})

test("the navigator moves the visible area without changing photos",async({page})=>{
  await openSample(page)
  const t=(id:string)=>page.getByTestId(id)
  const map=t("preview-map")
  const url=page.url()
  await expect(map).toHaveCount(0)
  await t("zoom-preview-2").click()
  await expect(map).toBeVisible()
  const bounds=(await map.boundingBox())!
  await map.click({position:{x:bounds.width*.7,y:bounds.height*.5}})
  await expect.poll(()=>focus(t("after-image"))).toBeCloseTo(.7,1)
  await map.press("ArrowLeft")
  await expect.poll(()=>focus(t("after-image"))).toBeLessThan(.69)
  await map.press("Enter")
  await expect.poll(()=>focus(t("after-image"))).toBeCloseTo(.5,2)
  await expect(page).toHaveURL(url)
  await t("zoom-preview-0").click()
  await expect(map).toHaveCount(0)
})

test("a failed edited preview retries in place without writing edits",async({page})=>{
  let writes=0
  page.on("request",req=>{if(req.method()==="POST") writes++})
  const pattern="**/frames/*/render?which=after*"
  await page.route(pattern,route=>route.abort())
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string})=>s.status==="edited")
  await page.goto("/shoots/"+sample.id+"/edit")
  const retry=page.getByRole("button",{name:"Retry edited preview"})
  await expect(retry).toBeVisible()
  const retryGraph=page.getByRole("button",{name:"Retry histogram"})
  await expect(retryGraph).toBeVisible()
  await page.unroute(pattern)
  await retry.click()
  await expect.poll(()=>pixels(page.getByTestId("after-image"))).toBeGreaterThan(0)
  await expect(retry).toHaveCount(0)
  await expect(retryGraph).toHaveCount(0)
  await expect(page.getByRole("img",{name:/RGB and luminance histogram/})).toBeVisible()
  expect(writes).toBe(0)
})

test("Compare follows the active cursor and never replays a previous zoom",async({page})=>{
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.reverse().find((s:{status:string;frame_count:number})=>s.status==="edited"&&s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const image=page.getByTestId("loupe-image")
  await page.goto(path+"/loupe/"+frames[0].id)
  await page.getByRole("button",{name:"Compare",exact:true}).click()
  await expect.poll(()=>pixels(image)).toBeGreaterThan(0)
  const bounds=(await image.boundingBox())!
  const x=bounds.x+bounds.width*.32
  await page.mouse.move(x,bounds.y+bounds.height/2)
  await page.keyboard.press("z")
  await expect.poll(()=>pixels(image)).toBe(1)
  const enlarged=(await image.boundingBox())!
  expect((x-enlarged.x)/enlarged.width).toBeCloseTo(.32,2)
  await page.getByRole("button",{name:"Fit",exact:true}).click()
  await page.getByRole("button",{name:"Loupe",exact:true}).click()
  await expect.poll(()=>pixels(image)).toBeLessThan(1)
  await page.getByRole("button",{name:"Compare",exact:true}).click()
  await expect.poll(()=>pixels(image)).toBeCloseTo(bounds.width/enlarged.width,2)
})

test("face navigation stays on the photo and returns to the previous zoom",async({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  await page.route(/\/engine\/frames\/[^/?]+$/,async route=>{
    const response=await route.fetch()
    const detail=await response.json()
    detail.faces=[.2,.4,.6].map(x=>({main:true,bbox:[x,.35,.1,.2]}))
    // Pair simulated sensor-space boxes with an untransformed geometry fixture.
    detail.prediction.crop=null
    await route.fulfill({response,json:detail})
  })
  await openSample(page,2)
  const url=page.url()
  await t("view-split").click()
  await t("zoom-preview-2").click()
  await t("face-jump").click()
  await expect(t("face-compare")).toContainText("Face 1 of 3")
  await page.keyboard.press("ArrowLeft")
  await expect(t("face-compare")).toContainText("Face 3 of 3")
  await page.keyboard.press("ArrowRight")
  await expect(t("face-compare")).toContainText("Face 1 of 3")
  await page.keyboard.press("f")
  await expect(t("face-compare")).toHaveCount(0)
  await page.keyboard.press("f")
  await expect(t("face-compare")).toHaveCount(1)
  await page.keyboard.press("Escape")
  await expect(t("face-compare")).toHaveCount(0)
  await expect(t("view-mode")).toHaveAttribute("data-view","split")
  await expect.poll(()=>pixels(t("after-image"))).toBe(2)
  await expect(page).toHaveURL(url)
})

test("filmstrip preview stays on the requested photo while settings load and recover",async({page})=>{
  await openSample(page)
  const t=(id:string)=>page.getByTestId(id)
  const images=t("filmstrip").locator('[data-thumb-status="ready"] img')
  await expect(images).toHaveCount(3)
  const urls=await images.evaluateAll(rows=>rows.map(row=>row.getAttribute("src")!))
  const details=urls.map(url=>new URL(url,page.url()).pathname.replace(/\/render$/,""))
  expect(new Set(details).size).toBe(3)
  await expect(t("after-image")).toHaveAttribute("src",urls[0])
  let release!:()=>void
  const waiting=new Promise<void>(resolve=>{release=resolve})
  await page.route(details[1],async route=>{
    await waiting
    await route.fulfill({status:503,json:{detail:"Delayed response"}})
  })
  try {
    const pending=page.waitForRequest(req=>new URL(req.url()).pathname===details[1])
    await page.keyboard.press("ArrowRight")
    await pending
    await expect(t("after-image")).toHaveAttribute("src",urls[1])
    await expect(t("edit-panel")).toHaveAttribute("inert","")
    await expect(t("exposure-slider")).toHaveCount(0)
    await expect(t("edit-empty")).toHaveCount(0)
    await expect.poll(()=>pixels(t("after-image"))).toBeGreaterThan(0)
    await page.keyboard.press("ArrowLeft")
    await expect(t("after-image")).toHaveAttribute("src",urls[0])
    await expect(t("exposure-slider")).toBeVisible()
  } finally { release() }
  await page.keyboard.press("ArrowRight")
  const retry=page.getByRole("button",{name:"Retry settings"})
  await expect(retry).toBeVisible()
  await expect(t("after-image")).toHaveAttribute("src",urls[1])
  await page.unroute(details[1])
  await retry.click()
  await expect(t("exposure-slider")).toBeVisible()
  await expect(t("edit-panel")).not.toHaveAttribute("inert","")
  await expect(t("after-image")).toHaveAttribute("src",urls[1])
  await expect(retry).toHaveCount(0)
})

test("histogram draws fractional luminance in the correct bin",async({page})=>{
  // Solid red gives 54.213, in bin 13 of 64. RGB peaks are at the two edges.
  const png=await page.evaluate(()=>{
    const canvas=document.createElement("canvas")
    canvas.width=canvas.height=32
    const ctx=canvas.getContext("2d")!
    ctx.fillStyle="#f00"
    ctx.fillRect(0,0,32,32)
    return canvas.toDataURL().split(",")[1]
  })
  await page.route("**/frames/*/render?which=after*",route=>route.fulfill({
    contentType:"image/png",body:Buffer.from(png,"base64")
  }))
  await openSample(page)
  const graph=page.getByTestId("histogram").locator("canvas")
  await expect.poll(()=>graph.evaluate(node=>{
    const canvas=node as HTMLCanvasElement
    const {width,height}=canvas
    const light=getComputedStyle(canvas).getPropertyValue("--meter-theme").trim()==="light"
    const data=canvas.getContext("2d")!.getImageData(0,0,width,height).data
    for(let y=0;y<height/4;y++){
      for(let x=Math.round(width*13/63)-3;x<=Math.round(width*13/63)+3;x++){
        const i=4*(y*width+x)
        const stroke=light ? Math.max(data[i],data[i+1],data[i+2])<80 : Math.min(data[i],data[i+1],data[i+2])>200
        if(stroke && data[i+3]>60) return true
      }
    }
    return false
  }),{timeout:3000}).toBe(true)
  await expect(graph).toHaveAccessibleName(/Below 64, 100%/)
})

test("face comparison keeps the selected person and original fixed during a live edit",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires the sample RAW library")
  const t=(id:string)=>page.getByTestId(id)
  // Simulate the two face locations only. Use real preview pixels and writes.
  await page.route(/\/engine\/frames\/[^/?]+$/,async route=>{
    const response=await route.fetch()
    const detail=await response.json()
    detail.faces=[.18,.54].map(x=>({main:true,bbox:[x,.35,.12,.22]}))
    await route.fulfill({response,json:detail})
  })
  await openSample(page,2,true)
  const writes:string[]=[], proofs:string[]=[]
  page.on("request",req=>{
    if(req.url().endsWith("/overrides")) writes.push(req.postDataJSON().slider)
    if(req.url().endsWith("/local-adjust")) writes.push("face_light")
    if(req.url().includes("/adjustment-proof?")) proofs.push(req.url())
  })
  await t("view-split").click()
  await t("face-jump").click()
  const pair=t("face-compare")
  const panes=pair.locator(".face-pair figure")
  const before=panes.first(),after=panes.last()
  await pair.getByLabel("Next face").click()
  await expect(pair).toContainText("Face 2 of 2")
  await t("before-image").evaluate((img:HTMLImageElement)=>img.decode())
  const close=await pixels(t("before-image"))
  expect(close).toBeGreaterThan(0)
  const wide=pair.getByRole("button",{name:"Portrait",exact:true})
  await wide.click()
  await expect.poll(()=>pixels(t("before-image"))).toBeLessThan(close)
  const revision=await t("after-image").getAttribute("src")
  const track=t("exposure-slider")
  await track.scrollIntoViewIfNeeded()
  const left=await portraitOriginal(before),right=await after.screenshot()
  const bar=(await track.boundingBox())!,thumb=(await track.getByRole("slider").boundingBox())!
  const start=thumb.x+thumb.width/2, y=thumb.y+thumb.height/2
  await page.mouse.move(start,y)
  await page.mouse.down()
  await page.mouse.move(bar.x+bar.width*(start<bar.x+bar.width/2 ? .85 : .15),y,{steps:5})
  await expect(t("after-image")).not.toHaveCSS("filter","none")
  expect((await after.screenshot()).equals(right)).toBe(false)
  await expect(t("refined-after")).toBeVisible()
  expect(await portraitOriginal(before)).toEqual(left)
  expect(writes).toEqual([])
  expect(proofs).toHaveLength(1)
  await page.mouse.up()
  await expect(t("after-image")).not.toHaveAttribute("src",revision!)
  await expect(t("refined-after")).toHaveCount(0)
  await expect(wide).toHaveAttribute("aria-pressed","true")
  await expect(pair).toContainText("Face 2 of 2")
  expect(await portraitOriginal(before)).toEqual(left)
  await page.getByLabel("Undo adjustment").click()
  await expect(page.getByLabel("Redo adjustment")).toBeEnabled()
  await expect(pair).toContainText("Face 2 of 2")
  const light=t("local-face-light")
  const controls=(await light.boundingBox())!
  const level=Number(await light.inputValue())
  await page.mouse.move(controls.x+controls.width*(level<50 ? .9 : .1),controls.y+controls.height/2)
  await page.mouse.down()
  await expect(t("local-proof")).toBeVisible()
  expect(await portraitOriginal(before)).toEqual(left)
  expect(writes.filter(w=>w==="face_light")).toHaveLength(0)
  await page.mouse.up()
  await expect.poll(()=>writes.filter(w=>w==="face_light")).toHaveLength(1)
  await expect(t("local-proof")).toHaveCount(0)
  await expect(pair).toContainText("Face 2 of 2")
  await page.keyboard.press("Escape")
  await expect(t("view-mode")).toHaveAttribute("data-view","split")
})

test("a cropped portrait keeps its original aligned and confirmations off the photograph",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires the sample RAW library")
  const t=(id:string)=>page.getByTestId(id)
  await page.route(/\/engine\/frames\/[^/?]+$/,async route=>{
    const response=await route.fetch()
    const detail=await response.json()
    detail.faces=[.16,.74].map(x=>({main:true,bbox:[x,.36,.1,.15]}))
    await route.fulfill({response,json:detail})
  })
  await openSample(page,2,true)
  const url=page.url()
  const id=url.split("/").at(-1)
  const geometry="/engine/frames/"+id+"/geometry"
  // After mirroring the source, the second person is on the left.
  const result=await page.request.post(geometry,{data:{aspect:"free",angle:3,flip_h:true,
    crop:{left:0,top:.03,right:.53,bottom:.97}}})
  expect(result.ok()).toBe(true)
  await page.reload()
  await expect(t("face-jump")).toHaveText("1")
  await t("face-jump").click()
  const pair=t("face-compare"),left=pair.locator("figure").first()
  await expect(t("before-image")).not.toHaveCSS("transform","none")
  await expect(t("after-image")).toBeVisible()
  await t("after-image").evaluate((image:HTMLImageElement)=>image.decode())
  await pair.getByRole("button",{name:"Portrait",exact:true}).click()
  const slider=t("style-intensity")
  await slider.scrollIntoViewIfNeeded()
  const prior=await portraitOriginal(left)
  const thumb=(await slider.boundingBox())!
  await page.mouse.move(thumb.x+thumb.width*(Number(await slider.inputValue())>75 ? .32 : .81),thumb.y+thumb.height/2)
  await page.mouse.down()
  await expect(t("refined-after")).toBeVisible()
  await page.mouse.up()
  await expect(page.locator(".intensity-saved")).toBeVisible()
  await expect(t("refined-after")).toHaveCount(0)
  expect(await portraitOriginal(left)).toEqual(prior)
  await expect(pair.getByRole("button",{name:"Portrait",exact:true})).toHaveAttribute("aria-pressed","true")
  await expect(page.locator(".edit-feedback")).toHaveCount(0)
  await page.keyboard.press("Escape")
  await expect(t("view-mode")).toBeVisible()
  const empty=await page.request.post(geometry,{data:{aspect:"free",angle:0,flip_h:false,
    crop:{left:.4,top:.1,right:.6,bottom:.9}}})
  expect(empty.ok()).toBe(true)
  await page.reload()
  await expect(t("after-image")).toBeVisible()
  await expect(t("exposure-slider")).toBeVisible()
  await expect(t("face-jump")).toHaveCount(0)
  await page.keyboard.press("f")
  await expect(pair).toHaveCount(0)
  expect(page.url()).toBe(url)
  await page.request.post(geometry,{data:{aspect:"original",crop:null}})
})

test("Loupe and Edit preserve the inspected detail, rail and inspector across resolutions", async ({page})=>{
  await openSample(page,0,true)
  const t=(id:string)=>page.getByTestId(id)
  const edit=t("after-image"),loupe=t("loupe-image")
  const sample=async(image:Locator)=>{
    await expect(image).toBeVisible()
    await expect.poll(()=>image.evaluate(el=>el.style.width)).toMatch(/px$/)
    const photo=(await image.boundingBox())!
    const tile=(await t("filmstrip").locator(".filmstrip-slot").first().boundingBox())!
    return {x:photo.x+.58*photo.width,y:photo.y+.45*photo.height,width:photo.width,strip:tile.x,base:tile.y}
  }
  const close=async(image:Locator,expected:Awaited<ReturnType<typeof sample>>)=>{
    await expect.poll(async()=>{
      const shot=await sample(image)
      return Math.max(...(Object.keys(shot) as (keyof typeof shot)[]).map(k=>Math.abs(expected[k]-shot[k])))
    }).toBeLessThanOrEqual(2)
  }
  await page.getByRole("separator",{name:"Editing panel width"}).press("ArrowLeft")
  const fit=await sample(edit)
  await page.keyboard.press("e")
  await close(loupe,fit)
  await page.getByRole("button",{name:"100%",exact:true}).click()
  await expect.poll(()=>pixels(loupe)).toBe(1)
  const pane=(await page.locator(".review-stage .photo-stage").boundingBox())!
  await page.mouse.move(pane.x+pane.width/2,pane.y+pane.height/2)
  await page.mouse.down()
  await page.mouse.move(pane.x+pane.width/2-120,pane.y+pane.height/2+70,{steps:6})
  await page.mouse.up()
  const zoomed=await sample(loupe)
  expect(zoomed.width).toBeGreaterThan(fit.width)
  await page.keyboard.press("d")
  await close(edit,zoomed)
  await page.keyboard.down("\\")
  await close(t("before-image"),zoomed)
  await page.keyboard.up("\\")
  await close(edit,zoomed)
  await page.keyboard.press("e")
  await close(loupe,zoomed)
  await page.locator(".review-edit").click()
  await close(edit,zoomed)
  await t("zoom-preview-1").click()
  await expect.poll(()=>pixels(edit)).toBe(1)
  const native=await sample(edit)
  await page.keyboard.press("e")
  await close(loupe,native)
  await page.keyboard.press("ArrowRight")
  await expect(page.getByTestId("loupe-filename")).toHaveText(/0010/)
  await expect.poll(async()=>(await sample(loupe)).width).toBeLessThan(native.width)
})

test("the same photo stays on screen during a cold Loupe to Edit switch",async({page})=>{
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const id=frames[0].id
  await page.goto(path+"/loupe/"+id)
  await expect(page.getByTestId("loupe-image")).toBeVisible()
  const bridge=page.locator(".photo-bridge")
  let release!:()=>void
  const hold=new Promise<void>(resolve=>{release=resolve})
  await page.route("**/engine/frames/"+id,async route=>{await hold;await route.continue()})
  try {
    await page.keyboard.press("d")
    await expect(bridge).toBeVisible({timeout:1500})
    expect(await bridge.evaluate((c:HTMLCanvasElement)=>c.getContext("2d")!.getImageData(c.width/2,c.height/2,1,1).data[3])).toBe(255)
  }finally{release()}
  await expect(page.getByTestId("after-image")).toBeVisible()
  await expect(bridge).toBeHidden()
  await page.keyboard.press("ArrowRight")
  await expect(page).toHaveURL(new RegExp(frames[1].id+"$"))
  await expect(bridge).toBeHidden()
})

test("a collapsed inspector stays out of the way in both photo workspaces",async({page})=>{
  await openSample(page,0)
  const panel=page.getByRole("button",{name:"Editing panel",exact:true})
  await panel.click()
  await expect(page.getByTestId("edit-panel")).toBeHidden()
  await page.keyboard.press("e")
  const details=page.getByRole("button",{name:"Photo details",exact:true})
  await expect(details).toHaveAttribute("aria-expanded","false")
  await details.click()
  await expect(details).toHaveAttribute("aria-expanded","true")
  await page.keyboard.press("d")
  await expect(page.getByTestId("edit-panel")).toBeVisible()
})

test("the filmstrip resizes without moving the selected photo or covering its marks",async({page})=>{
  await openSample(page,1)
  const strip=page.getByTestId("filmstrip")
  const grip=page.getByRole("separator",{name:"Filmstrip height"})
  const active=strip.locator("[aria-current=true]")
  const name=await active.getAttribute("aria-label")
  const url=page.url()
  await expect(strip).toHaveCSS("height","88px")
  const box=(await grip.boundingBox())!
  const x=box.x+box.width/2,y=box.y+box.height/2
  await page.mouse.move(x,y)
  await page.mouse.down()
  await page.mouse.move(x,y-30,{steps:6})
  await expect(strip).toHaveCSS("height","118px")
  await page.mouse.up()
  await grip.press("ArrowUp")
  await expect(strip).toHaveCSS("height","126px")
  expect(page.url()).toBe(url)
  await expect(active.locator('[data-thumb-status=ready]')).toBeVisible()
  const rect=(await active.locator("img").boundingBox())!
  const marks=(await active.locator(".strip-badges").boundingBox())!
  expect(rect.y+rect.height).toBeLessThan(marks.y)
  const offset=await active.evaluate(el=>el.getBoundingClientRect().left)
  await page.keyboard.press("e")
  await expect(page.getByTestId("loupe-image")).toBeVisible()
  await expect(strip).toHaveCSS("height","126px")
  await expect(active).toHaveAttribute("aria-label",name!)
  expect(Math.abs(await active.evaluate(el=>el.getBoundingClientRect().left)-offset)).toBeLessThan(2)
  await page.reload()
  await expect(grip).toHaveAttribute("aria-valuenow","126")
  await grip.press("Home")
  await expect(strip).toHaveCSS("height","66px")
  await grip.dblclick()
  await expect(strip).toHaveCSS("height","88px")
})

test("scrub a label with fine control, cancel or save once and undo",async({page})=>{
  await openSample(page)
  const writes:string[]=[]
  // Undo returns a previously unmodified prediction to AI via reset-slider.
  // A pre-existing override is restored via overrides instead.
  page.on("request",req=>{
    if(/\/(overrides|reset-slider)$/.test(req.url()))writes.push(req.postDataJSON().slider)
  })
  const row=page.locator('[data-slider="Exposure2012"]')
  const label=row.locator(".scrub-label")
  const slider=row.getByRole("slider")
  const value=async()=>Number(await slider.getAttribute("aria-valuenow"))
  const original=await value()
  for(const name of ["Exposure","Contrast","Highlights","Shadows","Whites","Blacks","Tint"]){
    const control=page.getByRole("slider",{name,exact:true})
    const min=Number(await control.getAttribute("aria-valuemin"))
    const max=Number(await control.getAttribute("aria-valuemax"))
    expect(max).toBeGreaterThan(0)
    expect(min).toEqual(-max)
  }
  const box=(await label.boundingBox())!
  const x=box.x+12,y=box.y+box.height/2
  const sign=original>0?-1:1
  for(const cancel of [true,false]){
    await page.mouse.move(x,y)
    await page.mouse.down()
    await page.mouse.move(x+24*sign,y,{steps:4})
    await expect.poll(value).toBeCloseTo(original+.24*sign)
    await page.keyboard.down("Shift")
    await page.mouse.move(x+40*sign,y,{steps:4})
    await page.keyboard.up("Shift")
    await expect.poll(value).toBeCloseTo(original+.28*sign)
    await expect(page.getByTestId("histogram")).toContainText("Live estimate")
    expect(writes).toEqual([])
    if(cancel)await page.keyboard.press("Escape")
    await page.mouse.up()
    if(cancel){
      await expect.poll(value).toBeCloseTo(original)
      await expect(page.getByTestId("histogram")).toContainText("Clipping")
      expect(writes).toEqual([])
    }
  }
  await expect.poll(()=>writes).toEqual(["Exposure2012"])
  await page.getByRole("button",{name:"Undo adjustment"}).click()
  await expect.poll(value).toBeCloseTo(original)
  await expect.poll(()=>writes).toEqual(["Exposure2012","Exposure2012"])
})

test("Cinema in Quick Open preserves the photo and returns to the same edit",async({page})=>{
  await openSample(page,1)
  const url=page.url()
  const field=page.getByRole("combobox",{name:"Search shoots and photos"})
  for(const label of ["Cinema mode","Exit cinema"]){
    await page.keyboard.press("Meta+k")
    await field.fill("> cinema")
    await expect(page.getByRole("option",{selected:true})).toContainText(label)
    await field.press("Enter")
    await expect(field).toBeHidden()
    await expect(page.locator("[data-cinema]")).toHaveAttribute("data-cinema",String(label==="Cinema mode"))
    await expect(page.getByTestId("after-image")).toBeVisible()
    await expect(page).toHaveURL(url)
  }
  await page.keyboard.press("Meta+k")
  await field.fill("> keys")
  await field.press("Enter")
  await expect(page.getByTestId("shortcut-sheet")).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(page).toHaveURL(url)
})
