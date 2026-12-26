import {test,expect,type Page,type Locator} from "@playwright/test"

async function openSample(page:Page, index=0) {
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const shoot=shoots.reverse().find((s:{status:string;frame_count:number})=>s.frame_count===3 && s.status==="edited")
  const path="/shoots/"+shoot.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  await page.goto(path+"/edit/"+frames[index].id)
  await expect(page.getByTestId("after-image")).toBeVisible()
}

const pixels=(image:Locator)=>image.evaluate(el=>{
  const img=el as HTMLImageElement
  return img.naturalWidth ? img.clientWidth/img.naturalWidth : 0
})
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
  await page.getByLabel("Editing panel").click()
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
    const data=canvas.getContext("2d")!.getImageData(0,0,width,height).data
    for(let y=0;y<height/4;y++){
      for(let x=Math.round(width*13/63)-3;x<=Math.round(width*13/63)+3;x++){
        const i=4*(y*width+x)
        if(data[i]>200 && data[i+1]>200 && data[i+2]>200 && data[i+3]>60) return true
      }
    }
    return false
  }),{timeout:3000}).toBe(true)
  await expect(graph).toHaveAccessibleName(/Below 64, 100%/)
})
