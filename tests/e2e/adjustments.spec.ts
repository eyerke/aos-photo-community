import { expect, test } from "@playwright/test"

test("precision edits, recovery and navigation isolate each photo", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.reverse().find((s: {frame_count:number,status:string}) => s.frame_count >= 3 && s.status === "edited")
  const path = "/shoots/" + sample.id
  const {frames} = await (await page.request.get("/engine" + path + "/frames")).json()
  const detail = async (index:number) => (await (await page.request.get("/engine/frames/" + frames[index].id)).json()).prediction
  const t = (id:string) => page.getByTestId(id)
  const input = page.getByLabel("Exposure value", {exact:true})
  const enter = async (value:string) => {
    await input.click()
    await input.fill(value)
    await input.press("Enter")
  }
  const exposure = async (i:number) => (await detail(i)).sliders.find((row:{name:string}) => row.name === "Exposure2012")
  const second = await exposure(1)
  await page.goto(path + "/edit/" + frames[0].id)
  await t("reset-Exposure2012").click()
  await expect(t("open-export")).toBeEnabled()
  const baseline = await input.inputValue()
  await enter("99")
  await expect(input).toHaveAttribute("aria-invalid", "true")
  await input.press("Escape")
  await expect(input).toHaveValue(baseline)
  let otherRenders = 0
  page.on("request", r => {
    if (r.url().includes("/frames/" + frames[1].id + "/render?")) otherRenders++
  })
  await enter("+0.37 EV")
  const undo = page.getByLabel("Undo adjustment")
  await expect(undo).toBeEnabled()
  await expect(input).toHaveValue("+0.37 EV")
  await input.click()
  await input.press("Shift+ArrowUp")
  await expect(input).toHaveValue("0.47")
  await input.press("Escape")
  await undo.click()
  await expect(input).toHaveValue(baseline)
  await page.getByLabel("Redo adjustment").click()
  await expect(input).toHaveValue("+0.37 EV")
  const slider = t("exposure-slider").getByRole("slider")
  await slider.press("ArrowUp")
  await expect.poll(async () => (await exposure(0)).value).toBe(0.38)
  await undo.click()
  await expect(input).toHaveValue("+0.37 EV")
  expect(otherRenders).toBe(0)
  await page.getByRole("button",{name:/^Changed/}).click()
  await expect(page.getByLabel("Contrast value")).toHaveCount(0)
  const tone = page.locator(".adjustment-section").filter({hasText:"Tone"})
  await tone.click()
  await expect(input).toBeHidden()
  await tone.click()
  await page.getByRole("button",{name:/^Changed/}).click()
  await page.route("**/shoots/*/overrides", route => route.fulfill({status:500,json:{detail:"Save failed"}}), {times:1})
  await enter("0.62")
  await expect(t("edit-error")).toBeVisible()
  await expect(input).toHaveValue("+0.37 EV")

  let calls = 0
  let release!: () => void
  const hold = new Promise<void>(resolve => {release = resolve})
  await page.route("**/shoots/*/overrides", async route => {
    calls++
    const response = await route.fetch()
    await hold
    await route.fulfill({response})
  })
  await enter("0.42")
  await expect(t("open-export")).toBeDisabled()
  await enter("0.63")
  await page.keyboard.press("ArrowRight")
  await expect(t("review-filename")).toHaveText(frames[1].filename)
  await expect(input).toBeVisible()
  const nextValue = await input.inputValue()
  release()
  await expect(t("open-export")).toBeEnabled()
  expect(calls).toBe(2)
  expect((await exposure(0)).value).toBe(0.63)
  expect(await exposure(1)).toEqual(second)
  await expect(input).toHaveValue(nextValue)
  await expect(undo).toBeDisabled()

  await page.keyboard.press("ArrowLeft")
  await expect(input).toHaveValue("+0.63 EV")
  await expect(undo).toHaveAttribute("title", /Exposure.*0.42/)
  await page.getByLabel("Recent adjustments", {exact:true}).click()
  const steps = page.getByRole("region", {name:"Recent slider changes"})
  await expect(steps.getByRole("button").first()).toContainText("+0.42 EV → +0.63 EV")
  await steps.getByRole("button", {name:"Restore Exposure to +0.37 EV on this photo"}).first().click()
  await expect(input).toHaveValue("+0.37 EV")
  await undo.click()
  await expect(input).toHaveValue("+0.63 EV")
  await page.keyboard.press("ArrowRight")
  await expect(input).toHaveValue(nextValue)
  await expect(undo).toBeDisabled()
  await expect(steps.getByRole("button")).toHaveCount(0)
  await page.keyboard.press("ArrowLeft")
  await page.getByLabel("Redo adjustment").click()
  await expect(input).toHaveValue("+0.37 EV")
  await page.keyboard.press("ArrowRight")
  await expect(input).toHaveValue(nextValue)

  const flip = async (i:number) => Boolean((await detail(i)).crop?.flip_h)
  const before = await Promise.all([flip(0),flip(1)])
  await t("crop-tool").click()
  const angle = t("straighten-angle")
  await angle.press("ArrowRight")
  const intended = Number(await angle.inputValue())
  await t("flip-h").click()
  await page.keyboard.press("ArrowLeft")
  await expect(t("review-filename")).toHaveText(frames[0].filename)
  await t("flip-h").click()
  await expect(t("open-export")).toBeEnabled()
  expect((await detail(1)).crop.angle).toBeCloseTo(intended)
  expect(await Promise.all([flip(0),flip(1)])).toEqual(before.map(v => !v))
})

test("changing the Mac appearance leaves the rendered photo and its matte identical", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s:{status:string;frame_count:number}) => s.status === "edited" && s.frame_count >= 3)
  await page.emulateMedia({colorScheme:"light", reducedMotion:"reduce"})
  await page.goto("/shoots/" + sample.id + "/edit")
  const stage = page.getByTestId("edit-stage")
  const photo = page.getByTestId("after-image")
  await expect(photo).toBeVisible()
  await photo.evaluate((img:HTMLImageElement) => img.decode())
  await expect(page.locator("html")).toHaveAttribute("data-theme","light")
  const studio=(await page.getByRole("button",{name:"Ask Studio",exact:true}).boundingBox())!
  const more=(await page.getByRole("button",{name:"More tools",exact:true}).boundingBox())!
  expect(studio.x+studio.width).toBeLessThan(more.x)
  expect(studio.y+studio.height).toBeLessThan((await stage.boundingBox())!.y)
  const light = await stage.screenshot({animations:"disabled"})
  await page.emulateMedia({colorScheme:"dark"})
  await expect(page.locator("html")).toHaveAttribute("data-theme","dark")
  const dark=await stage.screenshot({animations:"disabled"})
  if (!dark.equals(light)) {
    await test.info().attach("light-stage",{body:light,contentType:"image/png"})
    await test.info().attach("dark-stage",{body:dark,contentType:"image/png"})
  }
  expect(dark.equals(light)).toBe(true)
})

test("Option-click focuses one sidebar section and restores every adjustment", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s:{status:string})=>s.status==="edited")
  const path = "/shoots/" + sample.id
  const {frames} = await (await page.request.get("/engine" + path + "/frames")).json()
  await page.goto(path + "/edit/" + frames[0].id)
  const groups = page.locator(".adjustment-section")
  const exposure = page.getByLabel("Exposure value", {exact:true})
  await expect(exposure).toBeVisible()
  const before = await exposure.inputValue()
  const whiteBalance = groups.filter({hasText:"White balance"})
  await whiteBalance.click({modifiers:["Alt"]})
  await expect(whiteBalance).toHaveAttribute("aria-expanded","true")
  await expect(page.locator(".adjustment-section[aria-expanded=true]")).toHaveCount(1)
  await expect(exposure).toBeHidden()
  await whiteBalance.click({modifiers:["Alt"]})
  await expect(page.locator(".adjustment-section[aria-expanded=false]")).toHaveCount(0)
  await expect(exposure).toBeVisible()
  await expect(exposure).toHaveValue(before)
})

test("Quick controls and inspector width persist independently of photo edits",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string})=>s.status==="edited")
  await page.goto("/shoots/"+sample.id+"/edit")
  const panel=page.getByTestId("edit-panel")
  const exposure=panel.getByLabel("Exposure value",{exact:true})
  await expect(exposure).toBeVisible()
  const value=await exposure.inputValue()
  const writes:string[]=[]
  page.on("request",r=>{if(r.url().endsWith("/overrides"))writes.push(r.method())})
  const divider=page.getByRole("separator",{name:"Editing panel width"})
  const oldWidth=Number(await divider.getAttribute("aria-valuenow"))
  await divider.press("ArrowLeft")
  await expect(divider).toHaveAttribute("aria-valuenow",String(oldWidth+8))
  const button=(name:string)=>panel.getByRole("button",{name,exact:true})
  await button("Quick").click()
  const customize=button("Customize quick adjustments")
  await customize.click()
  const picker=page.getByTestId("choose-sliders")
  const choose=(name:string)=>picker.getByRole("button",{name,exact:true})
  await choose("Exposure").click()
  await choose("Cancel").click()
  await expect(exposure).toHaveValue(value)
  await customize.click()
  await choose("Contrast").click()
  await choose("Tint").click()
  await choose("Done").click()
  await button("Histogram").click()
  await page.reload()
  await expect(button("Quick")).toHaveAttribute("aria-pressed","true")
  await expect(button("Histogram")).toHaveAttribute("aria-pressed","false")
  await expect(panel.getByLabel("Tint value")).toBeVisible()
  await expect(panel.getByLabel("Contrast value")).toHaveCount(0)
  await expect(divider).toHaveAttribute("aria-valuenow",String(oldWidth+8))
  await expect(exposure).toHaveValue(value)
  await button("All").click()
  await expect(panel.getByLabel("Contrast value")).toBeVisible()
  expect(writes).toEqual([])
})

test("the Quick exposure track previews a real frame while dragging and saves once",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string})=>s.status==="edited")
  await page.goto("/shoots/"+sample.id+"/edit")
  await page.getByRole("button",{name:"Quick",exact:true}).click()
  await page.getByTestId("view-side").click()
  const after=page.getByTestId("after-image")
  await after.evaluate((image:HTMLImageElement)=>image.decode())
  const track=page.getByTestId("exposure-slider")
  await track.scrollIntoViewIfNeeded()
  const box=(await track.boundingBox())!
  expect(box.width).toBeGreaterThan(220)
  const thumb=(await track.getByRole("slider").boundingBox())!
  const meter=page.getByTestId("histogram")
  const graph=()=>meter.locator("canvas").evaluate((c:HTMLCanvasElement)=>c.toDataURL())
  await expect(meter.getByRole("img")).toHaveAccessibleName(/RGB and luminance/)
  const resting=await graph()
  const renders:string[]=[]
  page.on("request",r=>{if(r.url().includes("/render?which=after")) renders.push(r.url())})
  const before=await after.screenshot()
  const writes:string[]=[]
  const provenance:boolean[]=[]
  page.on("request",r=>{
    if(r.url().endsWith("/overrides")){
      writes.push(r.postDataJSON().slider)
      provenance.push(r.postDataJSON().individual)
    }
  })
  const start=thumb.x+thumb.width/2
  await page.mouse.move(start,thumb.y+thumb.height/2)
  await page.mouse.down()
  await page.mouse.move(box.x+box.width*(start<box.x+box.width/2 ? .88 : .12),thumb.y+thumb.height/2,{steps:8})
  await expect.poll(async()=>!(await after.screenshot()).equals(before)).toBe(true)
  const readout=page.locator(".adjustment-readout")
  await expect(readout).toBeVisible()
  await expect(readout).toContainText(/Exposure.*EV.*from AI/)
  await expect(page.getByTestId("delta-Exposure2012")).toBeHidden()
  await expect(meter).toContainText("Live estimate")
  expect(await graph()).not.toBe(resting)
  expect(renders).toEqual([])
  expect(writes).toEqual([])
  await page.mouse.up()
  await expect(readout).toHaveCount(0)
  await expect.poll(()=>writes.length).toBe(1)
  await expect(after).toHaveCSS("filter","none")
  await expect(meter).toContainText("Clipping")
  await expect(meter.getByRole("img")).toHaveAccessibleName(/RGB and luminance/)
  expect(provenance).toEqual([true])
  expect(writes).toEqual(["Exposure2012"])
})

test("clipping maps only black and saturated pixels on the edited photo",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires the sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string})=>s.status==="edited")
  const t=(id:string)=>page.getByTestId(id)
  const png=await page.evaluate(()=>{
    const c=document.createElement("canvas")
    c.width=192;c.height=96
    const ctx=c.getContext("2d")!
    const colors=["#000000","#010101","#696969","#fefefe","#ffffff","#03ff42"]
    colors.forEach((color,i)=>{ctx.fillStyle=color;ctx.fillRect(i*32,0,32,96)})
    return c.toDataURL().split(",")[1]
  })
  const writes:string[]=[]
  page.on("request",r=>{if(r.method()==="POST")writes.push(r.url())})
  await page.route("**/frames/*/render?which=after*",route=>route.fulfill({
    contentType:"image/png",body:Buffer.from(png,"base64")
  }))
  await page.goto("/shoots/"+sample.id+"/edit")
  await t("view-side").click()
  const photo=t("after-image")
  const original=t("before-image")
  await original.evaluate((img:HTMLImageElement)=>img.decode())
  const dark=page.getByRole("button",{name:/Black shadows, 16.7%/})
  const bright=page.getByRole("button",{name:/Clipped highlights, 33.3%/})
  await expect(dark).toBeVisible()
  await expect(bright).toBeVisible()
  const read=async()=>{
    const data=(await photo.screenshot()).toString("base64")
    return page.evaluate(async png=>{
      const image=new Image()
      image.src="data:image/png;base64,"+png
      await image.decode()
      const c=document.createElement("canvas")
      c.width=image.width;c.height=image.height
      const ctx=c.getContext("2d")!
      ctx.drawImage(image,0,0)
      return Array.from({length:6},(_,i)=>Array.from(ctx.getImageData((i+.5)*c.width/6,c.height/2,1,1).data).slice(0,3))
    },data)
  }
  const clean=await read(),before=await original.screenshot()
  const graph=()=>t("histogram").locator("canvas").evaluate((c:HTMLCanvasElement)=>c.toDataURL())
  const unmarked=await graph()
  await page.keyboard.press("k")
  await expect(dark).toHaveAttribute("aria-pressed","true")
  const marked=await read()
  expect(marked[0][2]).toBeGreaterThan(230)
  expect(marked[0][0]).toBeLessThan(80)
  expect(marked.slice(1,4)).toEqual(clean.slice(1,4))
  for(const pixel of marked.slice(4)){
    expect(pixel[0]).toBeGreaterThan(230)
    expect(pixel[1]).toBeLessThan(80)
  }
  expect(await original.screenshot()).toEqual(before)
  expect(await graph()).toBe(unmarked)
  await dark.click()
  expect(await read()).toEqual([clean[0],...marked.slice(1)])
  await bright.click()
  expect(await read()).toEqual(clean)
  await dark.click()
  expect(await read()).toEqual([marked[0],...clean.slice(1)])
  await t("view-before").click()
  await expect(page.getByRole("button",{name:"Hide clipping warnings"})).toHaveCount(0)
  await t("view-after").click()
  await expect(dark).toHaveAttribute("aria-pressed","true")
  await page.getByRole("button",{name:"Hide clipping warnings"}).click()
  await expect(dark).toHaveAttribute("aria-pressed","false")
  expect(writes).toEqual([])
})

test("a one stop RAW preview stays closer to the saved photo than a brightness multiplier",async({page})=>{
  await page.route("**/adjustment-proof?**",route=>route.fulfill({status:204}))
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires the sample RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const frame=frames.find((f:{filename:string})=>f.filename==="a7iii-dsc0010.ARW")
  await page.goto(path+"/edit/"+frame.id)
  const t=(id:string)=>page.getByTestId(id)
  const image=t("after-image")
  const input=page.getByLabel("Exposure value",{exact:true})
  await image.evaluate((i:HTMLImageElement)=>i.decode())
  await expect(t("histogram").getByRole("img")).toHaveAccessibleName(/RGB and luminance/)
  const src=await image.getAttribute("src")
  // A locator screenshot includes the floating value readout over the photo.
  // Keep the exact same photo pixels for all three measurements.
  const shot=async()=>(await image.screenshot({animations:"disabled",
    style:".adjustment-readout {visibility:hidden!important}"})).toString("base64")
  const base=await shot()
  await input.click()
  const ev=Number(await input.inputValue())
  await input.fill((ev+1).toFixed(2))
  await expect(t("histogram")).toContainText("Live estimate")
  const preview=await shot()
  await input.press("Enter")
  await expect(image).not.toHaveAttribute("src",src!)
  await expect(image).toHaveCSS("filter","none")
  const saved=await shot()
  const error=await page.evaluate(async screenshots=>{
    const [original,live,final]=await Promise.all(screenshots.map(async encoded=>{
      const photo=new Image()
      photo.src="data:image/png;base64,"+encoded
      await photo.decode()
      const c=document.createElement("canvas")
      c.width=photo.width;c.height=photo.height
      const ctx=c.getContext("2d")!
      ctx.drawImage(photo,0,0)
      return ctx.getImageData(0,0,c.width,c.height).data
    }))
    if(original.length!==final.length || live.length!==final.length) throw Error("Photo moved during exposure change")
    let prior=0,current=0
    for(let i=0;i<final.length;i++){
      if(i%4===3) continue
      prior+=Math.abs(Math.min(255,original[i]*2**(1/2.2))-final[i])
      current+=Math.abs(live[i]-final[i])
    }
    const n=final.length*.75
    return {prior:prior/n,current:current/n}
  },[base,preview,saved])
  const edited=await image.getAttribute("src")
  await page.getByLabel("Undo adjustment").click()
  await expect(image).not.toHaveAttribute("src",edited!)
  await expect(image).toHaveCSS("filter","none")
  expect(error.current,JSON.stringify(error)).toBeLessThan(error.prior*.65)
})

test("paused adjustments match the saved RAW preview, including during a slow replacement",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires the sample RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const id=frames[0].id
  const t=(name:string)=>page.getByTestId(name)
  const image=t("after-image"), refined=t("refined-after"), meter=t("histogram")
  const input=page.getByLabel("Exposure value",{exact:true})
  const writes:string[]=[]
  const proofs:string[]=[]
  page.on("request",req=>{
    if(req.url().includes("/adjustment-proof?")) proofs.push(req.url())
    if(req.url().endsWith("/overrides")) writes.push(req.postDataJSON().slider)
  })
  await page.goto(path+"/edit/"+id)
  await image.evaluate((i:HTMLImageElement)=>i.decode())
  await expect(meter.getByRole("img")).toHaveAccessibleName(/RGB and luminance/)
  const original=await image.getAttribute("src")
  const temp=page.locator('[data-slider="Temperature"]')
  const kelvin=temp.getByRole("textbox")
  const slider=temp.getByRole("slider")
  const savedTemp=await slider.getAttribute("aria-valuetext")
  const oldDelta=await t("delta-Temperature").textContent()
  await kelvin.click()
  await kelvin.fill("19,987 K")
  await expect(slider).toHaveAttribute("aria-valuetext","19,987 K")
  await expect(slider).toHaveAttribute("aria-valuenow","19987")
  await expect(t("delta-Temperature")).not.toHaveText(oldDelta!)
  await expect(refined).toBeVisible()
  await kelvin.press("Escape")
  await expect(refined).toHaveCount(0)
  await expect(slider).toHaveAttribute("aria-valuetext",savedTemp!)
  await expect(t("delta-Temperature")).toHaveText(oldDelta!)
  await input.click()
  const target=(Number(await input.inputValue())+.72).toFixed(2)
  await input.fill(target)
  await expect(refined).toBeVisible()
  await expect(meter).toContainText("Preview")
  await input.press("Escape")
  await expect(refined).toHaveCount(0)
  await expect(image).toHaveAttribute("src",original!)
  await expect(image).toHaveCSS("filter","none")
  await input.click()
  await input.fill(target)
  await expect(refined).toBeVisible()
  const digest=(el:typeof image)=>el.evaluate(async (i:HTMLImageElement)=>{
    const response=await fetch(i.src)
    return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",await response.arrayBuffer())))
  })
  const held=await digest(refined)
  expect(writes).toEqual([])
  let release!:()=>void
  const gate=new Promise<void>(done=>{release=done})
  await page.route("**/frames/"+id+"/render?**",async route=>{await gate;await route.continue()})
  try {
    const requested=page.waitForRequest(req=>req.url().includes("/frames/"+id+"/render?") && req.url().includes("which=after"))
    await input.press("Enter")
    await requested
    await expect(refined).toBeVisible()
    expect(await digest(refined)).toEqual(held)
  } finally {release()}
  await expect(image).not.toHaveAttribute("src",original!)
  await expect(refined).toHaveCount(0)
  await expect(meter).toContainText("Clipping")
  expect(await digest(image)).toEqual(held)
  expect(writes).toEqual(["Exposure2012"])
  expect(proofs).toHaveLength(3)
  const edited=await image.getAttribute("src")
  await page.getByLabel("Undo adjustment").click()
  await expect(image).not.toHaveAttribute("src",edited!)
})

test("late and unavailable paused previews cannot replace the current edit",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires the sample RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  await page.goto("/shoots/"+sample.id+"/edit")
  const t=(name:string)=>page.getByTestId(name)
  const input=page.getByLabel("Exposure value",{exact:true})
  await t("after-image").evaluate((i:HTMLImageElement)=>i.decode())
  let release!:()=>void
  const gate=new Promise<void>(done=>{release=done})
  let count=0
  await page.route("**/adjustment-proof?**",async route=>{
    if(++count>1) return route.fulfill({status:204})
    const reply=await route.fetch()
    await gate
    await route.fulfill({response:reply})
  })
  await input.click()
  await input.fill("1.12")
  await expect.poll(()=>count).toBe(1)
  await input.fill("-1.12")
  await expect.poll(()=>count).toBe(2)
  release()
  await page.unrouteAll({behavior:"wait"})
  await expect(t("histogram")).toContainText("Live estimate")
  await expect(t("refined-after")).toHaveCount(0)
  await input.press("Escape")
  await expect(t("after-image")).toHaveCSS("filter","none")
  await expect(t("refined-after")).toHaveCount(0)
})

test("spot check follows saved exposure changes, respects undo and leaves other photos untouched", async ({page}, info) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated edited sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number,status:string})=>s.frame_count>=3 && s.status==="edited")
  const path="/shoots/"+sample.id
  const url="/engine"+path+"/frames?review=true"
  const {frames}=await (await page.request.get(url)).json()
  expect(frames[0]).not.toHaveProperty("body_key")
  expect(frames[0].camera_group).toEqual(expect.any(Number))
  // Make the interval deterministic while using the real engine for all edits.
  const burst=frames.slice(0,3).map((f:object,i:number)=>({...f,captured_at:"2026-05-01T10:00:0"+i,camera_group:1}))
  await page.route("**"+url, r=>r.fulfill({json:{frames:burst}}))
  const exposure=async (i:number)=>{
    const response=await page.request.get("/engine/frames/"+frames[i].id)
    return (await response.json()).prediction.sliders.find((s:{name:string})=>s.name==="Exposure2012").value
  }
  const second=await exposure(1)
  await page.goto(path+"/edit/"+frames[0].id)
  const input=page.getByLabel("Exposure value",{exact:true})
  const bar=page.getByRole("group",{name:"Exposure check"})
  const next=bar.getByRole("button",{name:"Checked",exact:true})
  const start=async ()=>{
    await page.getByRole("button",{name:"More edit actions"}).click()
    await page.getByRole("button",{name:/^Spot check exposure/}).click()
    await expect(next).toBeEnabled()
    await expect(bar).toContainText("0 of 3 checked")
    await expect(page.getByTestId("auto-sync")).toBeDisabled()
  }
  const stop=()=>bar.getByRole("button",{name:"End exposure check"}).click()
  await expect(input).toBeVisible()
  const baseline=await input.inputValue()
  const value=baseline==="+0.37 EV"?"+0.56 EV":"+0.37 EV"
  const change=async ()=>{
    await input.click()
    await input.fill(value)
    await input.press("Enter")
    await expect(input).toHaveValue(value)
    await expect(next).toBeEnabled()
  }
  await start()
  await change()
  await page.getByLabel("Undo adjustment").click()
  await expect(input).toHaveValue(baseline)
  await next.click()
  await expect(bar).toContainText("Sample complete")
  await stop()
  await start()
  await change()
  await next.click()
  await expect(page).toHaveURL(new RegExp("/edit/"+frames[1].id+"$"))
  await expect(bar).toContainText("Nearby photo")
  await expect(bar).toContainText("1 of 3 checked")
  await expect(next).toBeEnabled()
  expect(await exposure(1)).toBe(second)
  await page.screenshot({path:info.outputPath("spot-check.png")})
  await page.keyboard.press("n")
  await expect(bar).toContainText("Sample complete")
  await bar.getByRole("button",{name:"Check remaining"}).click()
  await expect(page).toHaveURL(new RegExp("/edit/"+frames[2].id+"$"))
  await next.click()
  await expect(bar).toContainText("3 of 3 checked")
  await expect(bar).toContainText("Review complete")
  await stop()
  await expect(bar).toHaveCount(0)
})

test("portrait quick set keeps the photographer’s order without applying adjustments",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Use a disposable catalog")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  await page.goto("/shoots/"+shoots.find((s:{status:string})=>s.status==="edited").id+"/edit")
  const panel=page.getByTestId("edit-panel")
  const changed:string[]=[]
  page.on("request",r=>{if(r.method()==="POST" && r.url().includes("/overrides"))changed.push(r.url())})
  await panel.getByRole("button",{name:"Quick",exact:true}).click()
  await panel.getByLabel("Customize quick adjustments").click()
  const dialog=page.getByTestId("choose-sliders")
  await dialog.getByRole("button",{name:"Portrait",exact:true}).click()
  await dialog.getByRole("button",{name:"Done",exact:true}).click()
  await page.reload()
  await expect(panel.getByLabel("Clarity value")).toBeVisible()
  expect(await panel.locator(".quick-panel input").evaluateAll(nodes=>nodes.map(n=>n.getAttribute("aria-label"))))
    .toEqual(["Exposure","Temp","Tint","Highlights","Texture","Clarity"].map(n=>n+" value"))
  expect(changed).toEqual([])
})

test("proof ranges stay visible, undo together and release the original on blur", async ({page}) => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Use a disposable edited shoot")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.reverse().find((s:{frame_count:number,status:string})=>s.frame_count===3 && s.status==="edited")
  const path = "/shoots/" + sample.id + "/edit"
  await page.setViewportSize({width:1300, height:820})
  await page.goto(path)
  const range = page.locator('.studio-inspector [data-slider="Exposure2012"]>span:nth-child(2)').first()
  await expect.poll(()=>range.evaluate(el=>el.clientWidth)).toBeGreaterThan(200)
  await page.goto(path+"?review=1")
  const grid = page.getByTestId("proof-sheet")
  const boxes = grid.getByRole("checkbox")
  const selected = grid.getByRole("checkbox",{checked:true})
  await expect(boxes).toHaveCount(3)
  const image = grid.locator(".proof-develop img").first()
  await expect(image).toHaveAttribute("src",/which=after/)
  await page.keyboard.down("\\")
  await expect(image).toHaveAttribute("src",/which=before/)
  await page.evaluate(()=>window.dispatchEvent(new Event("blur")))
  await expect(image).toHaveAttribute("src",/which=after/)
  await page.keyboard.up("\\")
  const prints=grid.getByRole("button",{name:/^Develop /})
  await page.keyboard.press("ArrowRight")
  await expect(prints.first()).toBeFocused()
  await page.keyboard.press("Space")
  await expect(page.getByTestId("proof-viewer")).toContainText("1 / 3")
  await page.keyboard.press("ArrowRight")
  await expect(page.getByTestId("proof-viewer")).toContainText("2 / 3")
  await page.keyboard.press("Escape")
  await expect(prints.nth(1)).toBeFocused()
  const was=await boxes.nth(1).isChecked()
  await page.keyboard.press("i")
  await expect(boxes.nth(1)).toBeChecked({checked:!was})
  await page.keyboard.press("i")
  await expect(boxes.nth(1)).toBeChecked({checked:was})
  const bigger = grid.getByRole("button",{name:"Larger proof photos"})
  const width = await image.evaluate(el=>el.clientWidth)
  await bigger.click()
  await expect.poll(()=>image.evaluate(el=>el.clientWidth)).toBeGreaterThan(width)
  await bigger.click()
  const deselect=grid.getByRole("button",{name:"Deselect visible"})
  if(!await deselect.isVisible())await grid.getByRole("button",{name:"Select visible",exact:true}).click()
  await deselect.click()
  await expect(selected).toHaveCount(0)
  await boxes.first().click()
  await boxes.last().click({modifiers:["Shift"]})
  await expect(selected).toHaveCount(3)
  await grid.getByRole("button",{name:"Undo proof selection"}).click()
  await expect(selected).toHaveCount(1)
  await expect(boxes.first()).toBeChecked()
  const field = grid.getByLabel("Find a file")
  await field.fill("no matches")
  await field.press("\\")
  await expect(field).toHaveValue("no matches\\")
  await field.clear()
  await boxes.last().click({modifiers:["Shift"]})
  await expect(selected).toHaveCount(2)
  await expect(boxes.nth(1)).not.toBeChecked()
  await page.setViewportSize({width:320,height:568})
  await expect(grid.getByTestId("proof-sidecars")).toBeInViewport({ratio:1})
  expect(await grid.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
})

test("mixed proofs keep their proportions and exclude unavailable files from a range", async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1","Use a disposable edited shoot")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.reverse().find((s:{frame_count:number,status:string})=>s.frame_count===3 && s.status==="edited")
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const {frames:proofs}=await (await page.request.get("/engine"+path+"/proof")).json()
  const photos=frames.map((frame:{id:string},i:number)=>({
    ...frame,filename:"Reception-".repeat(12)+i+".ARW",width:i===1 ? 600 : 400,height:i===1 ? 400 : 600,
  }))
  await page.route("**/engine"+path+"/frames?review=true",r=>r.fulfill({json:{frames:photos}}))
  await page.route("**/engine"+path+"/proof",r=>r.fulfill({json:{frames:photos.map((photo:{id:string;filename:string},i:number)=>({
    ...proofs.find((p:{id:string})=>p.id===photo.id),filename:photo.filename,pick:0,blocked:i===1?"Original unavailable":null,
  }))}}))
  await page.setViewportSize({width:1300,height:820})
  await page.goto(path+"/edit?review=1")
  const sheet=page.getByTestId("proof-sheet")
  const boxes=sheet.getByRole("checkbox")
  await expect(boxes.nth(1)).toBeDisabled()
  await expect(sheet.getByText("Original unavailable")).toBeVisible()
  const layout=()=>sheet.locator(".proof-develop img").evaluateAll(imgs=>imgs.map(img=>{
    // Compare the used layout sizes, independent of the modal's opening transform.
    const {width,height,objectFit}=getComputedStyle(img)
    return [parseFloat(width),parseFloat(height),objectFit]
  }))
  const before=await layout()
  expect(before).toHaveLength(3)
  expect(before[0][0]).toBeLessThan(Number(before[0][1]))
  expect(before[1][0]).toBeGreaterThan(Number(before[1][1]))
  expect(Math.abs(Number(before[0][1])-Number(before[1][1]))).toBeLessThan(2)
  expect(before.every(r=>r[2]==="contain")).toBe(true)
  await boxes.first().click()
  await boxes.last().click({modifiers:["Shift"]})
  await expect(sheet.getByRole("checkbox",{checked:true})).toHaveCount(2)
  await expect(boxes.nth(1)).not.toBeChecked()
  await sheet.getByRole("button",{name:"Show originals"}).click()
  expect(await layout()).toEqual(before)
  await sheet.getByRole("button",{name:"Undo proof selection"}).click()
  await expect(sheet.getByRole("checkbox",{checked:true})).toHaveCount(1)
  for(const width of [960,390,320]){
    await page.setViewportSize({width,height:720})
    expect(await sheet.locator(".proof-photos").evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
  }
})

test("incomplete history stays inside the panel and retry only reads the active photo",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable shoot")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number;status:string})=>s.status==="edited" && s.frame_count===3)
  const {frames}=await (await page.request.get("/engine/shoots/"+sample.id+"/frames")).json()
  const path="/engine/frames/"+frames[0].id+"/snapshots"
  const requests:string[]=[]
  await page.route("**"+path,route=>{
    requests.push(route.request().method())
    return requests.length===1 ? route.fulfill({json:{}}) : route.continue()
  })
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/shoots/"+sample.id+"/edit/"+frames[0].id)
  await expect(t("after-image")).toBeVisible()
  await t("history-toggle").click()
  await expect(t("snapshots-error")).toContainText("Couldn’t load")
  await expect(t("snapshot-save")).toBeDisabled()
  await t("snapshots-error").getByRole("button",{name:"Retry"}).click()
  await expect(t("snapshot-save")).toBeEnabled()
  await expect(t("snapshots-error")).toHaveCount(0)
  await expect(t("after-image")).toBeVisible()
  expect(requests).toEqual(["GET","GET"])
})

test("find an adjustment, audition without writing and pin it in Quick",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires an isolated edited library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number;status:string})=>s.status==="edited" && s.frame_count===3)
  const writes:string[]=[]
  page.on("request",req=>{if(req.method()==="POST" && req.url().includes("/engine/")) writes.push(req.url())})
  await page.goto("/shoots/"+sample.id+"/edit")
  const panel=page.getByTestId("edit-panel")
  const find=panel.getByRole("searchbox",{name:"Find adjustment"})
  const quick=panel.getByRole("button",{name:"Quick",exact:true})
  await quick.click()
  await page.keyboard.press("ControlOrMeta+f")
  await expect(find).toBeFocused()
  await find.fill("skin")
  await expect(panel.locator(".studio-slider")).toHaveCount(2)
  await expect(page.getByTestId("run-edit")).toHaveCount(0)
  await expect(panel.getByText("Sync & apply edits")).toHaveCount(0)
  await panel.getByRole("button",{name:"Clarity in Quick"}).click()
  await expect(panel.getByRole("button",{name:"Clarity in Quick"})).toHaveAttribute("aria-pressed","true")
  await find.fill("nonsense")
  await expect(panel.getByText("No matching adjustments")).toBeVisible()
  await panel.getByRole("button",{name:"Clear search"}).click()
  await expect(find).toBeFocused()
  await find.fill("kelvin")
  await expect(panel.locator(".studio-slider")).toHaveCount(1)
  await find.press("Enter")
  const temp=panel.getByLabel("Temp value",{exact:true})
  await expect(temp).toBeFocused()
  await temp.fill("6420")
  const readout=page.locator(".adjustment-readout")
  await expect(readout).toContainText("6,420 K")
  await temp.press("Escape")
  await expect(readout).toHaveCount(0)
  await find.press("Escape")
  await expect(quick).toHaveAttribute("aria-pressed","true")
  await expect(panel.getByRole("button",{name:"Find adjustment"})).toBeFocused()
  await page.reload()
  await expect(panel.getByLabel("Clarity value")).toBeVisible()
  await expect(quick).toHaveAttribute("aria-pressed","true")
  expect(writes).toEqual([])
})

test("editor search and tools fit the minimum inspector width without moving the photo",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable shoot")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string})=>s.status==="edited")
  await page.goto("/shoots/"+sample.id+"/edit")
  const panel=page.getByTestId("edit-panel")
  const stage=page.locator(".editing-workspace .photo-stage").first()
  const grip=page.getByRole("separator",{name:"Editing panel width"})
  await expect(panel.getByLabel("Exposure value")).toBeVisible()
  for(const [width,height] of [[1440,900],[1120,680],[1024,710]]) {
    await page.setViewportSize({width,height})
    await grip.press("Home")
    const before=await stage.boundingBox()
    await panel.getByRole("button",{name:"Find adjustment"}).click()
    const search=panel.getByRole("searchbox",{name:"Find adjustment"})
    await search.fill("wb")
    await expect(panel.getByLabel("Tint value")).toBeVisible()
    expect(await panel.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
    expect(await stage.boundingBox()).toEqual(before)
    await search.press("Escape")
    await grip.press("End")
    expect(await panel.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
  }
})

test("Export never takes the place of Proof sheet under the pointer as a RAW edit arrives",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable edited RAW")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const photo=frames.find((item:{has_edit:boolean})=>item.has_edit)
  let release!:()=>void
  const gate=new Promise<void>(resolve=>{release=resolve})
  const detail="**/engine/frames/"+photo.id
  await page.route(detail,async route=>{await gate;await route.continue()})
  const proof=page.getByTestId("open-proof"), delivery=page.getByTestId("open-export")
  await page.setViewportSize({width:1280,height:760})
  const pending=page.waitForRequest(detail)
  await page.goto(path+"/edit/"+photo.id)
  try {
    await pending
    await expect(page.getByTestId("review-filename")).toHaveText(photo.filename)
    await expect(delivery).toBeHidden()
    await expect(proof).toBeEnabled()
    await proof.hover()
    const before=await proof.boundingBox()
    await page.mouse.down()
    release()
    await expect(delivery).toBeEnabled()
    await expect(delivery).toBeVisible()
    await page.mouse.up()
    expect(await proof.boundingBox()).toEqual(before)
    await expect(page.getByTestId("proof-sheet")).toBeVisible()
    await expect(page.getByTestId("proof-sheet").getByRole("checkbox")).toHaveCount(frames.length)
  } finally {
    release()
    await page.unrouteAll({behavior:"wait"})
  }
})

test("Lightroom keys follow the same slider and rotate only the current edited photo",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires disposable RAW copies")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const path="/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count===3).id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const prediction=async(i:number)=>(await (await page.request.get("/engine/frames/"+frames[i].id)).json()).prediction
  const rotation=async(i:number)=>(await prediction(i)).crop?.rotation??0
  const exposure=async(i:number)=>(await prediction(i)).sliders.find((r:{name:string})=>r.name==="Exposure2012").value
  const slider=page.getByTestId("exposure-slider").getByRole("slider")
  const press=(key:string)=>page.keyboard.press(key)
  const first=await exposure(0), second=await exposure(1), angle=await rotation(1)
  await page.goto(path+"/edit/"+frames[0].id)
  await slider.focus()
  await press(".")
  await expect(slider).not.toBeFocused()
  await press(",")
  await expect(slider).toBeFocused()
  await press("Shift+ArrowUp")
  await expect.poll(()=>exposure(0)).toBeCloseTo(first+.1)
  await expect(page.getByLabel("Undo adjustment",{exact:true})).toBeEnabled()
  await press("Meta+z")
  await expect.poll(()=>exposure(0)).toBeCloseTo(first)
  await expect(page.getByLabel("Redo adjustment",{exact:true})).toBeEnabled()
  let release!:()=>void
  const delayed=new Promise<void>(resolve=>{release=resolve})
  await page.route("**/shoots/*/overrides",async route=>{
    await delayed
    await route.continue()
  },{times:1})
  try {
    await press("Meta+Shift+z")
    await expect.poll(async()=>Number(await slider.getAttribute("aria-valuenow")),{timeout:3000}).toBeCloseTo(first+.1)
    await press("Shift+ArrowDown")
    await press("=")
  } finally {release()}
  await expect.poll(()=>exposure(0)).toBeCloseTo(first+.01)
  await press("-")
  await press("ArrowRight")
  await expect(page.getByTestId("review-filename")).toHaveText(frames[1].filename)
  await expect(slider).toBeFocused()
  await expect.poll(()=>exposure(0)).toBeCloseTo(first)
  await press("Meta+]")
  await expect.poll(()=>rotation(1)).toBe((angle+270)%360)
  await press("Meta+[")
  await expect.poll(()=>rotation(1)).toBe(angle)
  const field=page.getByLabel("Exposure value",{exact:true})
  await field.focus()
  await press("ArrowLeft")
  await press(",")
  await expect(field).toBeFocused()
  await expect(page.getByTestId("review-filename")).toHaveText(frames[1].filename)
  await press("Escape")
  await slider.press("ArrowLeft")
  await expect(page.getByTestId("review-filename")).toHaveText(frames[0].filename)
  await expect(slider).toBeFocused()
  expect(await exposure(1)).toBe(second)
  if(process.env.AOS_KEYBOARD_PROOF) await page.screenshot({path:test.info().outputPath("adjustment.png")})
  await press("Escape")
  await expect(slider).not.toBeFocused()
  await press(".")
  await expect(page.locator('.studio-slider [role="slider"]:focus')).toHaveCount(1)
  await press("?")
  await expect(page.getByTestId("shortcut-sheet")).toContainText("Rotate left or right")
})

test("rapid navigation keeps the focused adjustment across a slow skipped photo",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable shoot")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const path="/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count===3).id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const slider=page.getByTestId("exposure-slider").getByRole("slider")
  await page.goto(path+"/edit/"+frames[0].id)
  await slider.focus()
  const writes:string[]=[]
  page.on("request",r=>{if(r.url().endsWith("/overrides")) writes.push(r.postDataJSON().frame_id)})
  let release!:()=>void
  const gate=new Promise<void>(resolve=>{release=resolve})
  const detail="/engine/frames/"+frames[1].id
  await page.route("**"+detail,async route=>{await gate;await route.continue()},{times:1})
  const waiting=page.waitForRequest(r=>r.url().endsWith(detail))
  try {
    await page.keyboard.press("ArrowRight")
    await waiting
    await expect(slider).toHaveCount(0)
    await page.keyboard.press("ArrowRight")
    await expect(page.getByTestId("review-filename")).toHaveText(frames[2].filename)
    await expect(slider).toBeFocused({timeout:3000})
  } finally {release()}
  await page.keyboard.press("ArrowUp")
  await expect.poll(()=>writes).toEqual([frames[2].id])
  await expect(page.getByTestId("open-export")).toBeEnabled()
  const strip=page.getByTestId("filmstrip")
  const rating=strip.locator(".strip-badges > span").first()
  if (await page.evaluate(()=>matchMedia("(hover:hover)").matches)) {
    await expect(rating).toBeAttached()
    await expect(rating).toBeHidden()
    const box=await strip.boundingBox()
    await strip.hover()
    await expect(rating).toBeVisible()
    expect(await strip.boundingBox()).toEqual(box)
    await strip.locator("button").first().focus()
    await page.mouse.move(0,0)
    await expect(rating).toBeVisible()
  }
})

test("desktop edit tools share the window row without blocking navigation or gallery actions",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable shoot")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const shoot=shoots.find((s:{frame_count:number})=>s.frame_count===3)
  await page.goto("/shoots/"+shoot.id+"/edit")
  const t=(id:string)=>page.getByTestId(id)
  await expect(t("open-export")).toBeVisible()
  await expect(page.locator(".sy-fab")).toBeVisible()
  await page.keyboard.press("Control+a")
  await expect(t("open-export")).toHaveAttribute("title","Export 3 photos")
  for(const mac of [true,false]){
    await page.locator(".studio-head").evaluate((node,value)=>node.setAttribute("data-mac-window",String(value)),mac)
    for(const width of [1024,1099,1100,1199,1200,1240,1280,1440]){
      await page.setViewportSize({width,height:760})
      const report=await page.evaluate(()=>{
        const box=(selector:string)=>document.querySelector(selector)!.getBoundingClientRect()
        // Also stress the width of a five-digit selection without exporting.
        const count=document.querySelector<HTMLElement>(".studio-editbar .export-size")!
        const original=count.textContent
        count.textContent="12345"
        const nav=box('.studio-head nav')
        const bar=box('.studio-editbar')
        const blocked=Array.from(document.querySelectorAll<HTMLElement>(
          ".studio-head a,.studio-head button,.studio-editbar button,.sy-fab"
        )).filter(el=>{
          const r=el.getBoundingClientRect()
          return r.width>0 && !el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
        }).map(el=>el.title||el.textContent)
        const result={blocked,first:box('.studio-views').left,
          left:nav.left-box('.edit-view-controls').right,
          right:box('.studio-editbar .studio-actions').left-nav.right,
          end:box('.sy-fab').left-box('[data-testid=open-export]').right,
          top:bar.top,stage:box('[data-testid=edit-stage]').top,header:box('.studio-head').bottom}
        count.textContent=original
        return result
      })
      expect(report.blocked).toEqual([])
      expect(report.first).toBeGreaterThan(mac?76:0)
      expect(Math.min(report.left,report.right,report.end)).toBeGreaterThan(3)
      expect(report.top).toBe(0)
      expect(report.stage).toBeLessThan(report.header+25)
    }
  }
  await page.getByLabel("More edit actions").click()
  await expect(t("photo-actions")).toBeVisible()
  await page.keyboard.press("Escape")
  await page.getByLabel("More tools",{exact:true}).click()
  await expect(t("open-shortcuts")).toBeVisible()
})

test("Quick keeps the working sliders first and reveals secondary tools without editing",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable shoot")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const shoot=shoots.find((s:{frame_count:number})=>s.frame_count===3)
  await page.setViewportSize({width:1280,height:760})
  await page.goto("/shoots/"+shoot.id+"/edit")
  const panel=page.getByTestId("edit-panel")
  const button=(name:string)=>panel.getByRole("button",{name,exact:true})
  const writes:string[]=[]
  page.on("request",req=>{if(req.url().endsWith("/overrides"))writes.push(req.method())})
  await expect(panel.getByLabel("Exposure value",{exact:true})).toBeVisible()
  await page.getByRole("separator",{name:"Editing panel width"}).press("ArrowRight")
  const all=button("All")
  const start=await all.boundingBox()
  await button("Quick").click()
  await expect(panel.getByLabel("Vibrance value",{exact:true})).toBeInViewport()
  expect(await all.boundingBox()).toMatchObject({y:start!.y})
  const controls=await panel.evaluate(node=>{
    const bounds=(sel:string)=>node.querySelector(sel)!.getBoundingClientRect()
    const picker=bounds(".adjustment-picker")
    const sliders=bounds(".quick-panel")
    return {gap:sliders.top-picker.bottom,below:bounds(".adjustment-toolbar").top>=sliders.bottom,
      blocked:Array.from(node.querySelectorAll(".adjustment-picker button")).some(el=>{
        const r=el.getBoundingClientRect()
        return r.right>picker.right+1||el.scrollWidth>el.clientWidth+1||
          !el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
      })}
  })
  expect(controls.blocked).toBe(false)
  expect(controls.below).toBe(true)
  expect(controls.gap).toBeLessThan(12)
  await page.getByTestId("after-image").evaluate((img:HTMLImageElement)=>img.decode())
  await expect(page.getByTestId("run-edit")).toBeHidden()
  await button("Preview looks").click()
  await expect(page.getByTestId("look-picker")).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(page.getByTestId("look-picker")).toBeHidden()
  await expect(page.getByTestId("run-edit")).toBeHidden()
  await page.setViewportSize({width:1024,height:680})
  await button("Recent adjustments").click()
  await expect(panel.locator("#recent-adjustments header")).toBeInViewport()
  await button("Recent adjustments").click()
  await button("AI edit settings").click()
  await expect(page.getByTestId("edit-origin")).toBeInViewport()
  await expect(page.getByTestId("run-edit")).toBeVisible()
  await button("AI edit settings").click()
  await expect(page.getByTestId("run-edit")).toBeHidden()
  await all.click()
  await expect(panel.getByLabel("Blacks value",{exact:true})).toBeVisible()
  expect(writes).toEqual([])
})

test("rapid slider history survives a rejected final key and displays the last commit",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Disposable edited catalog only")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const path="/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count===3).id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const id=frames[0].id
  const exposure=async()=>{
    const {prediction}=await (await page.request.get("/engine/frames/"+id)).json()
    return prediction.sliders.find((r:{name:string})=>r.name==="Exposure2012").value
  }
  const first=await exposure()
  const slider=page.getByTestId("exposure-slider").getByRole("slider")
  await page.goto(path+"/edit/"+id)
  const image=page.getByTestId("after-image")
  await image.evaluate((img:HTMLImageElement)=>img.decode())
  const rev=await image.evaluate((img:HTMLImageElement)=>Number(new URL(img.src).searchParams.get("rev")))
  const writes:{frame_id:string;defer_preview?:boolean}[]=[]
  let release!:()=>void
  const wait=new Promise<void>(resolve=>{release=resolve})
  await page.route("**/shoots/*/overrides",async route=>{
    writes.push(route.request().postDataJSON())
    if(writes.length===1)await wait
    if(writes.length===4)return route.fulfill({status:409,json:{detail:"Last change unavailable"}})
    return route.continue()
  })
  try{
    await slider.focus()
    for(let i=0;i<4;i++)await page.keyboard.press("Shift+ArrowUp")
    await expect.poll(()=>writes.length).toBe(1)
  }finally{release()}
  await expect.poll(()=>writes.length).toBe(4)
  expect(writes.map(w=>!!w.defer_preview)).toEqual([false,true,true,false])
  expect(writes.every(w=>w.frame_id===id)).toBe(true)
  await expect.poll(exposure).toBeCloseTo(first+.3)
  await expect.poll(()=>image.evaluate((img:HTMLImageElement)=>img.complete && img.naturalWidth>0 &&
    Number(new URL(img.src).searchParams.get("rev")))).toBe(rev+3)
  await expect.poll(async()=>Number(await slider.getAttribute("aria-valuenow"))).toBeCloseTo(first+.3)
  for(const delta of [.2,.1,0]){
    await page.getByRole("button",{name:"Undo adjustment",exact:true}).click()
    await expect.poll(exposure).toBeCloseTo(first+delta)
    await expect(page.getByTestId("open-export")).toBeEnabled()
  }
})
