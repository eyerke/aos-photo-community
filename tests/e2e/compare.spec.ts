import {expect,test} from "@playwright/test"

for (const origin of ["cull","loupe"]) {
  test("pin a comparison and step past the reference from "+origin,async({page})=>{
    test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
    const {shoots}=await (await page.request.get("/engine/shoots")).json()
    const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
    const path="/shoots/"+sample.id
    const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
    const [a,b,c]=frames
    // Track one face across two frames. An unrelated frame in the same
    // review must never receive a guessed face inspection.
    for(const item of frames) Object.assign(item,{
      group_id:item===c?"other":"burst",blink_faces:[],open_eye_alternate_id:null,
      faces:[{bbox:[.3,.3,.2,.2],person_key:"left",eye_open_score:.96,main:true}]
    })
    await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
    await page.addInitScript(({id,selection})=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(selection)),
      {id:sample.id,selection:[a.id,b.id,"outside-review"]})
    const t=(id:string)=>page.getByTestId(id)
    const captions=page.locator(".compare-name span")
    const pins=page.locator(".compare-pin")
    const writes:string[]=[]
    page.on("request",req=>{if(req.method()==="POST") writes.push(req.url())})
    await page.goto(path+(origin==="cull"?"/cull?focus="+a.id:"/loupe/"+a.id))
    await page.getByRole("button",{name:"Compare",exact:true}).click()
    await expect(captions).toHaveText([a.filename,b.filename])
    const wrongTarget:string[]=[]
    page.on("console",msg=>{if(msg.text().startsWith("stale target")) wrongTarget.push(msg.text())})
    await page.evaluate(()=>{
      const stage=document.querySelector('[data-testid="compare-view"]')!
      new MutationObserver(()=>{
        const name=stage.querySelector('.compare-name[aria-pressed=true] span')?.textContent
        if(stage.isConnected && (!name || document.querySelector('[data-testid="review-dock"]')?.getAttribute("aria-label")!=="Review "+name))
          console.log("stale target "+name)
      }).observe(stage,{childList:true,subtree:true,attributes:true,attributeFilter:["aria-pressed"]})
    })
    await pins.last().click()
    await expect(pins.last()).toHaveAttribute("aria-pressed","true")
    await expect(t("filmstrip").locator(".strip-reference")).toBeInViewport()
    await expect(t("review-dock")).toHaveAccessibleName("Review "+a.filename)
    await page.keyboard.press("f")
    await expect(page.locator(".compare-eyes").last()).toContainText("Burst match")
    await page.keyboard.press("ArrowRight")
    await expect(captions).toHaveText([c.filename,b.filename])
    await expect(t("review-dock")).toHaveAccessibleName("Review "+c.filename)
    await expect(page.locator(".compare-eyes").first()).toContainText("No match")
    await expect(page.getByLabel("Next candidate")).toBeDisabled()
    await page.getByLabel("Previous candidate").click()
    await expect(captions).toHaveText([a.filename,b.filename])
    await expect(page.locator(".compare-eyes").first()).toContainText("Eyes open")
    await page.keyboard.press("j")
    const query=page.getByLabel("Filename or photo number")
    await query.fill(c.filename)
    await query.press("Enter")
    await expect(t("photo-jump")).toHaveCount(0)
    await expect(captions).toHaveText([c.filename,b.filename])
    await page.keyboard.press("ArrowLeft")
    await expect(captions).toHaveText([a.filename,b.filename])
    await t("filmstrip").getByRole("button",{name:c.filename,exact:true}).click()
    await expect(captions).toHaveText([c.filename,b.filename])
    await page.keyboard.press("r")
    await expect(pins.first()).toHaveAttribute("aria-pressed","true")
    await page.keyboard.press("ArrowLeft")
    await expect(captions).toHaveText([c.filename,a.filename])
    await expect(t("review-dock")).toHaveAccessibleName("Review "+a.filename)
    await expect.poll(()=>page.evaluate(id=>JSON.parse(sessionStorage.getItem("aos-select:"+id)!),sample.id))
      .toEqual([c.id,a.id,"outside-review"])
    await page.setViewportSize({width:390,height:844})
    for(const button of await page.locator(".compare-caption button").all()) await expect(button).toBeInViewport({ratio:.99})
    await pins.first().click()
    await expect(captions).toHaveText([c.filename,a.filename])
    await expect(t("filmstrip").locator(".strip-reference")).toHaveCount(0)
    await page.keyboard.press("ArrowLeft")
    await expect(t("review-dock")).toHaveAccessibleName("Review "+c.filename)
    expect(wrongTarget).toEqual([])
    expect(writes).toEqual([])
  })
}

for (const origin of ["cull","loupe"]) {
  test("rating advances only the candidate and undo leaves both visible photos alone from "+origin,async({page})=>{
    test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
    const {shoots}=await (await page.request.get("/engine/shoots")).json()
    const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
    const path="/shoots/"+sample.id
    const read=async()=> (await (await page.request.get("/engine"+path+"/frames?review=true")).json()).frames
    const [a,b,c]=await read()
    await page.addInitScript(({id,selection})=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(selection)),
      {id:sample.id,selection:[a.id,b.id]})
    await page.goto(path+(origin==="cull"?"/cull?focus="+a.id:"/loupe/"+a.id))
    await page.getByRole("button",{name:"Compare",exact:true}).click()
    await page.locator(".compare-pin").first().click()
    await page.locator(".compare-name").last().click()
    const dock=page.getByTestId("review-dock")
    await expect(dock).toHaveAccessibleName("Review "+b.filename)
    const advance=dock.getByLabel("Auto-advance")
    if(await advance.getAttribute("aria-pressed")!=="true") await advance.click()
    async function change(key:string) {
      const sent=page.waitForResponse(r=>r.url().endsWith("/review-decision"))
      await page.keyboard.press(key)
      const response=await sent
      expect(response.ok()).toBe(true)
      const result=await response.json()
      expect(result.frame.id).toBe(b.id)
      return result.frame
    }
    const rating=b.rating===4 ? 3 : 4
    expect((await change(String(rating))).rating).toBe(rating)
    await expect(dock).toHaveAccessibleName("Review "+c.filename)
    await expect(dock.getByLabel("Undo review change")).toBeEnabled()
    expect((await change("Meta+z")).rating).toBe(b.rating)
    await expect(dock.getByLabel("Undo review change")).toBeDisabled()
    await expect(dock).toHaveAccessibleName("Review "+c.filename)
    await expect(page.locator(".compare-name span")).toHaveText([a.filename,c.filename])
    const decisions=(rows:typeof a[])=>rows.map(({id,pick,rating,label,locked_manual})=>({id,pick,rating,label,locked_manual}))
    expect(decisions(await read())).toEqual(decisions([a,b,c]))
  })
}

test("pinned Compare can jump to the end of 5000 records and back without rating or mounting the shoot",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires an isolated library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const many=Array.from({length:5000},(_,i)=>({...frames[i%3],id:"walk-"+i,filename:"Wedding_"+i+".ARW",
    group_id:null,blink_faces:[],faces:[],open_eye_alternate_id:null}))
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames:many}}))
  await page.route("**/engine/frames/walk-*/**",route=>route.continue({
    url:route.request().url().replace(/walk-(\d+)/,(_,i)=>frames[Number(i)%3].id)
  }))
  const writes:string[]=[]
  page.on("request",req=>{if(req.method()==="POST") writes.push(req.url())})
  await page.addInitScript(id=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(["walk-0","walk-1"])),sample.id)
  for(const url of ["/cull?focus=walk-0","/loupe/walk-0"]) {
    await page.goto(path+url)
    await page.getByRole("button",{name:"Compare",exact:true}).click()
    const captions=page.locator(".compare-name span")
    await expect(captions).toHaveText([many[0].filename,many[1].filename])
    await page.keyboard.press("r")
    await expect(page.locator(".compare-pin").first()).toHaveAttribute("aria-pressed","true")
    const pinned=page.locator(".compare-tile").first()
    const reference=await pinned.elementHandle()
    await page.keyboard.press("z")
    const navigator=pinned.getByTestId("preview-map")
    await expect(navigator).toBeVisible()
    const area=(await navigator.boundingBox())!
    await navigator.click({position:{x:area.width*.67,y:area.height*.35}})
    const framing=await pinned.locator("[data-photo-img]").boundingBox()
    for(const i of [4999,2500,1]) {
      await page.keyboard.press("j")
      const query=page.getByLabel("Filename or photo number")
      await query.fill("#"+(i+1))
      await expect(page.getByRole("option",{selected:true})).toContainText(many[i].filename)
      await query.press("Enter")
      await expect(captions).toHaveText([many[0].filename,many[i].filename])
      await expect(page.getByTestId("review-dock")).toHaveAccessibleName("Review "+many[i].filename)
      await expect(page.getByTestId("filmstrip").getByLabel(many[i].filename,{exact:true})).toBeInViewport()
      expect(await page.getByTestId("filmstrip-slot").count()).toBeLessThan(80)
      expect(await reference!.evaluate(node=>node.isConnected)).toBe(true)
      await expect(page.locator(".compare-tile").last().getByTestId("preview-map")).toBeVisible()
      expect(await pinned.locator("[data-photo-img]").boundingBox()).toEqual(framing)
    }
  }
  expect(writes).toEqual([])
})

test("a delayed full preview cannot move the reference or overtake a newer candidate",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [a,b,c]=frames
  await page.addInitScript(({id,selection})=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(selection)),
    {id:sample.id,selection:[a.id,b.id]})
  await page.goto(path+"/loupe/"+a.id)
  await page.getByRole("button",{name:"Compare",exact:true}).click()
  const tiles=page.locator(".compare-tile")
  const original=tiles.first().locator("img[data-photo-img]")
  const other=tiles.last().locator("img[data-photo-img]")
  await original.evaluate((img:HTMLImageElement)=>img.decode())
  await other.evaluate((img:HTMLImageElement)=>img.decode())
  await page.keyboard.press("r")
  await page.keyboard.press("z")
  const geometry=()=>original.evaluate(el=>el.getBoundingClientRect().toJSON())
  await expect.poll(async()=>Math.abs((await geometry()).width-await original.evaluate((img:HTMLImageElement)=>img.naturalWidth))).toBeLessThan(2)
  const before=await geometry()
  let resume!:()=>void
  const gate=new Promise<void>(done=>{resume=done})
  const pattern="**/engine/frames/"+c.id+"/preview?tier=full"
  await page.route(pattern,async route=>{await gate;await route.continue()})
  try {
    await page.keyboard.press("ArrowRight")
    const thumbnail=tiles.last().locator("img:not([data-photo-img])")
    await expect(thumbnail).toHaveAttribute("src","/engine/frames/"+c.id+"/preview")
    await thumbnail.evaluate((img:HTMLImageElement)=>img.decode())
    await expect(thumbnail).toBeVisible()
    await page.keyboard.press("ArrowLeft")
    await expect(other).toHaveAttribute("alt",b.filename)
    await other.evaluate((img:HTMLImageElement)=>img.decode())
  } finally {resume()}
  await page.unrouteAll({behavior:"wait"})
  await expect(other).toHaveAttribute("alt",b.filename)
  await expect(page.getByTestId("review-dock")).toHaveAccessibleName("Review "+b.filename)
  expect(await geometry()).toEqual(before)
})

test("three selected frames and a two-photo filtered queue keep ordinary Compare navigation",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  await page.addInitScript(({id,selection})=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(selection)),
    {id:sample.id,selection:frames.map((f:{id:string})=>f.id)})
  await page.goto(path+"/cull?focus="+frames[0].id)
  const compare=page.getByTestId("compare-toggle")
  const tiles=page.locator(".compare-tile")
  for(const size of [3,2]){
    if(size===2) {
      await page.getByLabel("Find a photo",{exact:true}).fill("a7iii")
      await expect(page.getByTestId("cull-tile")).toHaveCount(2)
    }
    await compare.click()
    await expect(tiles).toHaveCount(size)
    await page.keyboard.press("r")
    await expect(page.locator(".compare-pin")).toHaveCount(0)
    await page.keyboard.press("ArrowLeft")
    await page.keyboard.press("ArrowRight")
    await expect(tiles.nth(1)).toHaveAttribute("data-active","true")
    await compare.click()
  }
})

for(const origin of ["loupe", "pinned"]) {
  test("rapid "+origin+" navigation only develops the landing frame and honors a pending zoom",async({page})=>{
    test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires an isolated library")
    const {shoots}=await (await page.request.get("/engine/shoots")).json()
    const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
    const path="/shoots/"+sample.id
    const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
    const sequence=Array.from({length:5},(_,i)=>({...frames[i%3],id:"step-"+i,filename:"Step_"+i+".ARW",
      group_id:null,blink_faces:[],faces:[],open_eye_alternate_id:null}))
    await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames:sequence}}))
    const requests:string[]=[]
    let release!:()=>void
    const hold=new Promise<void>(resolve=>{release=resolve})
    await page.route("**/engine/frames/step-*/**",async route=>{
      const url=route.request().url()
      const id=url.match(/step-\d+/)![0]
      // Earlier tests may already have rendered these underlying fixtures.
      if(url.endsWith("/detail")) return route.fulfill({status:204})
      if(url.includes("tier=full")) {
        requests.push(id)
        if(id==="step-4") await hold
      }
      await route.continue({url:url.replace(id,frames[Number(id.slice(-1))%3].id)})
    })
    await page.addInitScript(id=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(["step-0","step-1"])),sample.id)
    const start=new Date("2026-01-01T12:00:00Z")
    await page.clock.install({time:start})
    await page.goto(path+"/loupe/step-0")
    await expect(page.getByTestId("loupe-image")).toBeVisible()
    if(origin==="pinned") {
      await page.getByRole("button",{name:"Compare",exact:true}).click()
      await page.keyboard.press("r")
      await expect(page.locator(".compare-pin").first()).toHaveAttribute("aria-pressed","true")
    }
    const image=page.locator(".photo-stage img.loupe-photo").last()
    await expect(image).toBeVisible()
    await page.clock.pauseAt(new Date(start.getTime()+60000))
    requests.length=0
    try {
      for(let i=origin==="pinned"?2:1;i<=4;i++) {
        await page.keyboard.press("ArrowRight")
        await page.clock.runFor(32)
        await expect(image).toHaveAttribute("alt",sequence[i].filename)
      }
      await expect(page.locator(".photo-stage img:not([data-photo-img])").last()).toHaveAttribute("src","/engine/frames/step-4/preview")
      expect(requests).toEqual([])
      await page.keyboard.press("z")
      await expect.poll(()=>requests).toEqual(["step-4"])
    } finally {release()}
    await page.clock.resume()
    await expect.poll(()=>image.evaluate((img:HTMLImageElement)=>img.naturalWidth>0 && Math.abs(img.clientWidth-img.naturalWidth)<2)).toBe(true)
    expect(requests).toEqual(["step-4"])
  })
}

test("a failed detail request keeps the screen preview and clears the notice on navigation",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires an isolated library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames:[a,b]}=await (await page.request.get("/engine"+path+"/frames")).json()
  await page.route("**/engine/frames/"+a.id+"/preview?tier=full",route=>route.abort())
  await page.goto(path+"/loupe/"+a.id)
  const image=page.getByTestId("loupe-image")
  await expect(page.getByText("Screen preview",{exact:true})).toBeVisible()
  await expect(image).toHaveAttribute("src","/engine/frames/"+a.id+"/preview")
  await expect(image).toBeVisible()
  await page.keyboard.press("ArrowRight")
  await expect(image).toHaveAttribute("src","/engine/frames/"+b.id+"/preview?tier=full")
  await expect(image).toBeVisible()
  await expect(page.getByText("Screen preview",{exact:true})).toHaveCount(0)
})

for(const origin of ["cull","loupe"]) {
  test("mixed orientations share a focal point and allow independent alignment from "+origin,async({page})=>{
    test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
    const {shoots}=await (await page.request.get("/engine/shoots")).json()
    const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
    const path="/shoots/"+sample.id
    const {frames:[a,b]}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
    await page.addInitScript(({id,ids})=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(ids)),
      {id:sample.id,ids:[a.id,b.id]})
    // Different decoded dimensions regardless of the orientation metadata.
    let loads=0,writes=0
    await page.route("**/preview?tier=full",route=>{
      loads++
      const portrait=route.request().url().includes(a.id)
      return route.fulfill({contentType:"image/svg+xml",body:
        `<svg xmlns="http://www.w3.org/2000/svg" width="${portrait?1400:2080}" height="${portrait?2100:1380}"><rect width="100%" height="100%" fill="#b18a6d"/></svg>`})
    })
    page.on("request",req=>{if (req.method()==="POST") writes++})
    await page.goto(path+(origin==="cull"?"/cull?focus="+a.id:"/loupe/"+a.id))
    await page.getByRole("button",{name:"Compare",exact:true}).click()
    const view=page.getByTestId("compare-view")
    const panes=view.locator(".photo-stage")
    const map=view.getByTestId("preview-map")
    const centers=()=>view.locator("[data-photo-img]").evaluateAll(images=>images.map(img=>{
      const p=img.parentElement!.getBoundingClientRect(),i=img.getBoundingClientRect()
      return [(p.left+p.width/2-i.left)/i.width,(p.top+p.height/2-i.top)/i.height]
    }))
    await expect(panes.first().locator("[data-photo-img]")).toBeVisible()
    await expect(panes.last().locator("[data-photo-img]")).toBeVisible()
    await expect(map).toHaveCount(0)
    const initial=loads
    const rect=(await panes.first().boundingBox())!
    const cx=rect.x+rect.width/2,cy=rect.y+rect.height/2
    await page.mouse.dblclick(cx,cy)
    await expect(map).toBeVisible()
    await expect(map.locator("canvas")).toBeVisible()
    await page.mouse.move(cx,cy)
    await page.mouse.down()
    await page.mouse.move(cx-90,cy+95,{steps:5})
    await page.mouse.up()
    const [left,right]=await centers()
    expect(left[0]).toBeCloseTo(.5+90/1400,2)
    expect(left[1]).toBeCloseTo(.5-95/2100,2)
    expect(right[0]).toBeCloseTo(left[0],3)
    expect(right[1]).toBeCloseTo(left[1],3)
    await page.keyboard.down("Alt")
    await page.mouse.move(cx,cy)
    await page.mouse.down()
    await page.mouse.move(cx+75,cy-70,{steps:4})
    await page.mouse.up()
    await page.keyboard.up("Alt")
    const [shifted,still]=await centers()
    expect(shifted[0]).toBeLessThan(left[0]-.04)
    expect(still).toEqual(right)
    await map.focus()
    await page.keyboard.press("ArrowRight")
    const [moved,peer]=await centers()
    expect(moved[0]).toBeGreaterThan(shifted[0])
    expect(moved[0]-shifted[0]).toBeCloseTo(peer[0]-still[0],3)
    await page.keyboard.press("Enter")
    await expect.poll(async()=> (await centers())[0][0]).toBeCloseTo(.5,2)
    await page.setViewportSize({width:1100,height:730})
    await expect(map).toBeInViewport({ratio:.99})
    await expect.poll(async()=> (await centers())[0][1]).toBeCloseTo(.5,2)
    await page.keyboard.press("z")
    await expect(map).toHaveCount(0)
    await page.keyboard.press("z")
    await expect(map).toBeVisible()
    const [reset,aligned]=await centers()
    expect(reset[0]).toBeCloseTo(aligned[0],2)
    expect(reset[1]).toBeCloseTo(aligned[1],2)
    expect(loads).toBe(initial)
    expect(writes).toBe(0)
  })
}

test("zoom is proportional to trackpad travel and a pinned crop survives a candidate change",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames:[a,b,c]}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  await page.addInitScript(({id,ids})=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(ids)),
    {id:sample.id,ids:[a.id,b.id]})
  await page.goto(path+"/loupe/"+a.id)
  const image=page.getByTestId("loupe-image")
  await expect(image).toBeVisible()
  const bounds=(await image.boundingBox())!
  const x=bounds.x+bounds.width/2, y=bounds.y+bounds.height/2
  const wheel=async(deltaY:number)=>{
    await image.dispatchEvent("wheel",{clientX:x,clientY:y,deltaY,bubbles:true,cancelable:true})
  }
  await wheel(-1)
  await expect.poll(async()=> (await image.boundingBox())!.width).toBeGreaterThan(bounds.width)
  expect((await image.boundingBox())!.width).toBeLessThan(bounds.width*1.004)
  await wheel(120)
  await expect.poll(async()=> (await image.boundingBox())!.width).toBeCloseTo(bounds.width,1)
  await expect(page.getByTestId("preview-map")).toHaveCount(0)
  await page.getByRole("button",{name:"Compare",exact:true}).click()
  await page.locator(".compare-pin").first().click()
  await page.getByRole("button",{name:"100%",exact:true}).click()
  const first=page.locator(".compare-tile").first()
  await first.locator(".compare-name").click()
  const map=first.getByTestId("preview-map")
  await expect(map).toBeVisible()
  const box=(await map.boundingBox())!
  await map.click({position:{x:box.width*.66,y:box.height*.4}})
  const reference=await image.boundingBox()
  await page.locator(".compare-name").last().click()
  const other=page.locator(".compare-tile").last().getByTestId("preview-map")
  const target=(await other.boundingBox())!
  await other.click({position:{x:target.width*.3,y:target.height*.55},modifiers:["Alt"]})
  expect(await image.boundingBox()).toEqual(reference)
  await page.keyboard.press("ArrowRight")
  await expect(page.locator(".compare-name span")).toHaveText([a.filename,c.filename])
  await expect(other).toBeVisible()
  expect(await image.boundingBox()).toEqual(reference)
  await expect(page.getByTestId("review-dock")).toHaveAccessibleName("Review "+c.filename)
  await expect(page.getByTestId("preview-map")).toHaveCount(1)
})

for (const origin of ["cull","loupe"]) {
  test("compare the end of a burst and jump with a pinned reference from "+origin,async({page})=>{
    test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
    const {shoots}=await (await page.request.get("/engine/shoots")).json()
    const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
    const path="/shoots/"+sample.id
    const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
    const [a,b,c]=frames
    for (const f of frames) Object.assign(f,{group_id:f===c?"other":"burst",open_eye_alternate_id:null})
    await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
    await page.addInitScript(id=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(["outside-review"])),sample.id)
    await page.goto(path+(origin==="cull"?"/cull?focus="+b.id:"/loupe/"+b.id))
    await page.getByRole("button",{name:"Compare",exact:true}).click()
    const captions=page.locator(".compare-name span")
    await expect(captions).toHaveText([a.filename,b.filename])
    await expect(page.getByTestId("review-dock")).toHaveAccessibleName("Review "+b.filename)
    await page.locator(".compare-pin").first().click()
    await page.keyboard.press("Alt+ArrowRight")
    await expect(captions).toHaveText([a.filename,c.filename])
    await expect(page.getByTestId("review-dock")).toHaveAccessibleName("Review "+c.filename)
    await page.keyboard.press("Alt+ArrowLeft")
    await expect(captions).toHaveText([a.filename,b.filename])
    await expect.poll(()=>page.evaluate(id=>JSON.parse(sessionStorage.getItem("aos-select:"+id)!),sample.id))
      .toContain("outside-review")
  })
}

test("compare and survey wait for the current shoot before accepting input",async({page})=>{
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{frame_count:number})=>s.frame_count===3)
  const path="/shoots/"+sample.id
  let release!:()=>void
  const held=new Promise<void>(resolve=>{release=resolve})
  await page.route("**/engine"+path+"/frames?review=true",async route=>{
    await held
    await route.continue()
  })
  await page.goto(path+"/cull")
  const compare=page.getByTestId("compare-toggle")
  const survey=page.getByTestId("survey-toggle")
  try {
    await expect(compare).toBeDisabled()
    await expect(survey).toBeDisabled()
    await page.keyboard.press("c")
    await page.keyboard.press("n")
    await expect(survey).toHaveAttribute("aria-pressed","false")
  } finally {release()}
  await expect(compare).toBeEnabled()
  await expect(survey).toBeEnabled()
  await expect(page.getByText(/Select 2 to 4 photos/)).toHaveCount(0)
  await compare.click()
  await expect(page.getByTestId("compare-view").locator("[data-photo-img]").first()).toBeVisible()
})

test("hold Space to look through the grid, release in place, tap for Loupe",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const writes:string[]=[]
  page.on("request",req=>{if(req.method()==="POST" && req.url().includes("/flag")) writes.push(req.url())})
  await page.goto(path+"/cull")
  const tiles=page.getByTestId("cull-tile")
  const peek=page.getByTestId("grid-peek")
  await expect(tiles).toHaveCount(3)
  const search=page.getByLabel("Find a photo",{exact:true})
  await search.focus()
  await page.keyboard.press("Space")
  await expect(search).toHaveValue(" ")
  await search.fill("")
  await tiles.first().focus()
  await page.keyboard.down("Space")
  await expect(peek).toBeVisible()
  await expect(peek).toContainText("1 / 3")
  const first=await peek.getByRole("status").innerText()
  await page.keyboard.press("ArrowRight")
  await expect(peek).toContainText("2 / 3")
  await expect(peek.getByRole("status")).not.toHaveText(first)
  await expect(peek.locator('[data-thumb-status=ready]')).toBeVisible()
  await page.keyboard.press("x")
  await page.keyboard.press("3")
  await page.keyboard.up("Space")
  await expect(peek).toHaveCount(0)
  await expect(tiles.nth(1)).toHaveAttribute("data-focused","true")
  await expect(tiles.nth(1)).toBeFocused()
  for (const cancel of ["Escape","blur"]) {
    await page.keyboard.down("Space")
    await expect(peek).toBeVisible()
    if(cancel==="Escape") await page.keyboard.press("Escape")
    else await page.evaluate(()=>window.dispatchEvent(new Event("blur")))
    await page.keyboard.up("Space")
    await expect(peek).toHaveCount(0)
    await expect(tiles.nth(1)).toBeFocused()
  }
  await page.keyboard.press("Space")
  await expect(page).toHaveURL(/\/loupe\//)
  expect(writes).toEqual([])
})

test("Space still checks a grid photo in batch mode and leaves the preview closed",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  await page.goto("/shoots/"+sample.id+"/cull")
  const tile=page.getByTestId("cull-tile").first()
  await page.getByTestId("select-photos").click()
  await expect(tile).toHaveAttribute("aria-pressed","false")
  await tile.focus()
  await page.keyboard.down("Space")
  await page.waitForTimeout(285)
  await expect(page.getByTestId("grid-peek")).toHaveCount(0)
  await page.keyboard.up("Space")
  await expect(tile).toHaveAttribute("aria-pressed","true")
  await expect(page.getByTestId("edit-selection")).toHaveText("Edit 1")
  await expect(page).toHaveURL(/\/cull/)
})

for(const origin of ["cull","loupe"]) {
  test("swapping sides moves the zoom stages, never the decision target, from "+origin,async({page})=>{
    test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
    const {shoots}=await (await page.request.get("/engine/shoots")).json()
    const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
    const path="/shoots/"+sample.id
    const {frames:[a,b,c]}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
    await page.addInitScript(({id,selection})=>sessionStorage.setItem("aos-select:"+id,JSON.stringify(selection)),
      {id:sample.id,selection:[a.id,b.id,"outside-review"]})
    const writes:string[]=[]
    page.on("request",r=>{if(r.method()==="POST")writes.push(r.url())})
    await page.goto(path+(origin==="cull"?"/cull?focus="+a.id:"/loupe/"+a.id))
    await page.getByRole("button",{name:"Compare",exact:true}).click()
    const captions=page.locator(".compare-name span")
    const tiles=page.locator(".compare-tile")
    const dock=page.getByTestId("review-dock")
    await expect(captions).toHaveText([a.filename,b.filename])
    await expect(tiles.locator(".compare-name b")).toHaveText(["A","B"])
    await tiles.first().locator(".compare-pin").click()
    const photo=await tiles.first().locator(".compare-photo").elementHandle()
    await page.getByRole("button",{name:"Swap sides",exact:true}).click()
    await expect(captions).toHaveText([b.filename,a.filename])
    expect(await tiles.last().locator(".compare-photo").evaluate((node,original)=>node===original,photo)).toBe(true)
    await expect(tiles.last().locator(".compare-pin")).toHaveAttribute("aria-pressed","true")
    await expect(dock).toHaveAccessibleName("Review "+a.filename)
    await page.keyboard.press("ArrowRight")
    await expect(captions).toHaveText([c.filename,a.filename])
    await expect(dock).toHaveAccessibleName("Review "+c.filename)
    await page.keyboard.press("s")
    await expect(captions).toHaveText([a.filename,c.filename])
    await expect(dock).toHaveAccessibleName("Review "+c.filename)
    await expect.poll(()=>page.evaluate(id=>JSON.parse(sessionStorage.getItem("aos-select:"+id)!),sample.id))
      .toEqual([a.id,c.id,"outside-review"])
    for(const width of [1440,900,390]){
      await page.setViewportSize({width,height:810})
      await expect.poll(()=>tiles.evaluateAll(nodes=>nodes.every(node=>{
        const image=node.querySelector(".compare-photo")!.getBoundingClientRect()
        const strip=node.querySelector(".compare-caption")!.getBoundingClientRect()
        return image.height>0 && image.bottom<=strip.top+1 && strip.bottom<=node.getBoundingClientRect().bottom+1
      }))).toBe(true)
    }
    expect(writes).toEqual([])
  })
}

test("Compare selected photos respects explicit selection and keeps batch tools still",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires a disposable RAW library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames:[a,b,c]}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  await page.goto(path+"/cull")
  const tiles=page.getByTestId("cull-tile")
  await page.getByTestId("select-photos").click()
  await tiles.first().click()
  const compare=page.getByRole("button",{name:"Compare selected photos",exact:true})
  await expect(compare).toBeDisabled()
  await page.keyboard.press("c")
  await expect(page.getByTestId("compare-note")).toContainText("2 to 4 visible photos")
  await expect(page.getByTestId("compare-view")).toHaveCount(0)
  const before=await compare.boundingBox()
  await tiles.last().click()
  await expect(compare).toBeEnabled()
  await expect(page.getByTestId("compare-note")).toHaveCount(0)
  expect(await compare.boundingBox()).toEqual(before)
  for(const width of [320,390,500,768,1024,1440]){
    await page.setViewportSize({width,height:800})
    await expect.poll(()=>page.getByTestId("selection-actions").evaluate(row=>row.scrollWidth<=row.clientWidth+1)).toBe(true)
    await expect(compare).toBeInViewport({ratio:.99})
  }
  await compare.click()
  await expect(page.locator(".compare-name span")).toHaveText([a.filename,c.filename])
  const zoom=page.getByRole("group",{name:"Comparison zoom"})
  await zoom.getByText("100%",{exact:true}).click()
  await expect(zoom.getByText("100%",{exact:true})).toHaveAttribute("aria-pressed","true")
  await zoom.getByText("Fit",{exact:true}).click()
  await page.getByRole("button",{name:"Grid",exact:true}).click()
  await expect(page.getByTestId("edit-selection")).toHaveText("Edit 2")
  await tiles.nth(1).click()
  await compare.click()
  await expect(page.locator(".compare-name span")).toHaveText([a.filename,b.filename,c.filename])
  const positions=await page.locator(".compare-tile").evaluateAll(nodes=>nodes.map(n=>n.getBoundingClientRect().top))
  expect(new Set(positions).size).toBe(1)
  await expect(page.getByRole("button",{name:"Swap sides"})).toHaveCount(0)
})
