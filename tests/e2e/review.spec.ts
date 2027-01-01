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
  const grip=page.getByRole("separator",{name:"Filmstrip height"})
  for(const key of ["End","Home","Enter"]){
    await grip.press(key)
    await expect(strip.getByLabel("1500.jpg")).toBeInViewport({ratio:.98})
    expect(await page.getByTestId("filmstrip-slot").count()).toBeLessThan(80)
  }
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

test("prepare only visible selections, reuse detail immediately and keep decisions untouched",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires an isolated library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const list=async()=>(await (await page.request.get("/engine"+path+"/frames?review=true")).json()).frames
  const frames=await list()
  const [a,b]=frames
  const writes:string[]=[]
  page.on("request",req=>{if(req.method()==="POST") writes.push(new URL(req.url()).pathname)})
  const start=new Date("2026-01-01T12:00:00Z")
  await page.clock.install({time:start})
  await page.goto(path+"/cull")
  await page.getByTestId("select-photos").click()
  await page.getByTestId("cull-tile").first().click()
  await page.getByRole("searchbox",{name:"Find a photo"}).fill(b.filename)
  await expect(page.getByTestId("selection-actions")).toContainText("1 hidden")
  const launch=page.getByLabel("Prepare previews",{exact:true})
  await expect(launch).toBeDisabled()
  await page.getByLabel("Select all visible photos").click()
  for(const width of [320,390,768,1024,1280]){
    await page.setViewportSize({width,height:800})
    const row=page.getByTestId("selection-actions")
    await expect.poll(()=>row.evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true)
    await expect(launch).toBeInViewport()
  }
  await launch.click()
  const sheet=page.getByTestId("prepare-previews")
  await expect(sheet).toContainText("1 photo · Visible selection")
  await page.keyboard.press("Escape")
  await expect(sheet).toHaveCount(0)
  expect(writes).toEqual([])
  await launch.click()
  await sheet.getByRole("button",{name:"Prepare",exact:true}).click()
  await expect(sheet).toContainText("1 preview ready")
  await sheet.getByRole("button",{name:"Open Loupe"}).click()
  await expect(page.getByTestId("loupe-filename")).toHaveText(b.filename)
  await expect(page.getByTestId("filmstrip-slot")).toHaveCount(1)
  expect(writes).toEqual(["/engine"+path+"/frames/"+b.id+"/prepare-detail"])
  const hint="/engine/frames/"+b.id+"/detail"
  expect((await page.request.head(hint)).status()).toBe(200)
  await page.goto(path+"/loupe/"+a.id)
  const image=page.getByTestId("loupe-image")
  await expect(image).toBeVisible()
  // A new pane has no memory of this frame. Even with the navigation
  // timer frozen, a prepared photo should load through the local check.
  await page.clock.pauseAt(new Date(start.getTime()+120000))
  const checked=page.waitForResponse(r=>r.url().endsWith(hint) && r.request().method()==="HEAD")
  await page.keyboard.press("ArrowRight")
  await page.clock.runFor(16)
  expect((await checked).status()).toBe(200)
  await expect(image).toHaveAttribute("src","/engine/frames/"+b.id+"/preview?tier=full")
  await page.clock.resume()
  await expect(image).toBeVisible()
  expect(await list()).toEqual(frames)
})

test("preparing a shoot stops after the current file, reuses work and identifies offline photos",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires an isolated library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames:[a,b,c]}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const calls:string[]=[]
  let resume!:()=>void
  const gate=new Promise<void>(resolve=>{resume=resolve})
  await page.route("**/prepare-detail",async route=>{
    calls.push(route.request().url().split("/").at(-2)!)
    if(calls.length===1) await gate
    const state=["built","cached","offline","low_space","cached","built","built"][calls.length-1]
    await route.fulfill({json:{state,bytes:4096}})
  })
  await page.goto(path+"/cull")
  await page.getByTestId("cull-more").click()
  await page.getByRole("button",{name:"Prepare previews…"}).click()
  const sheet=page.getByTestId("prepare-previews")
  await expect(sheet).toContainText("3 photos · Entire shoot")
  await sheet.getByRole("button",{name:"Prepare",exact:true}).click()
  try {
    await expect.poll(()=>calls).toEqual([a.id])
    await sheet.getByRole("button",{name:"Stop"}).click()
    await expect(sheet).toContainText("Stopping after this photo")
  } finally {resume()}
  await expect(sheet).toContainText("1 of 3 ready")
  expect(calls).toEqual([a.id])
  const retry=sheet.getByRole("button",{name:"Try again"})
  await retry.click()
  await expect(sheet.getByRole("alert")).toContainText("Free up space")
  await sheet.getByText("1 unavailable").click()
  await expect(sheet).toContainText(b.filename)
  await expect(sheet).toContainText("Reconnect original")
  await retry.click()
  await expect(sheet).toContainText("3 previews ready")
  await expect(sheet).toContainText("8 KB added · 1 reused")
  expect(calls).toEqual([a.id,a.id,b.id,c.id,a.id,b.id,c.id])
})

test("a face stays enlarged on the screen image while its detail response is pending",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires an isolated library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [a,b]=frames
  for(const item of [a,b]) Object.assign(item,{
    group_id:"burst",blink_faces:[],open_eye_alternate_id:null,
    faces:[{bbox:[.4,.38,.14,.2],person_key:"center",eye_open_score:.96,main:true}]
  })
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
  let release!:()=>void
  const gate=new Promise<void>(resolve=>{release=resolve})
  await page.route("**/engine/frames/"+b.id+"/preview?tier=full",async route=>{await gate;await route.continue()})
  await page.goto(path+"/loupe/"+a.id)
  const image=page.getByTestId("loupe-image")
  await expect(image).toBeVisible()
  await page.keyboard.press("f")
  await page.keyboard.press("ArrowRight")
  const screen=page.locator(".photo-stage img:not([data-photo-img])")
  try {
    await expect(screen).toHaveAttribute("src","/engine/frames/"+b.id+"/preview")
    await expect.poll(()=>screen.evaluate(el=>el.clientHeight/el.parentElement!.clientHeight)).toBeGreaterThan(1.8)
  } finally {release()}
  await expect(image).toHaveAttribute("alt",b.filename)
  await expect(image).toBeVisible()
  await expect(screen).toHaveCount(0)
  await expect.poll(()=>image.evaluate(el=>el.clientHeight/el.parentElement!.clientHeight)).toBeGreaterThan(1.8)
})

test("expressions follow a unique burst track, expose uncertain matches and never select a different frame",async({page})=>{
  test.skip(process.env.AOS_STUDIO_LIBRARY!=="1","Requires an isolated library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const sample=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const path="/shoots/"+sample.id
  const {frames}=await (await page.request.get("/engine"+path+"/frames?review=true")).json()
  const [a,b,c]=frames
  const face=(x:number,key:string)=>({bbox:[x,.38,.14,.2],person_key:key,eye_open_score:.96,main:true})
  for(const item of [a,b,c])Object.assign(item,{group_id:"burst",blink_faces:[],open_eye_alternate_id:null})
  a.faces=[face(.2,"left"),face(.6,"right")]
  b.faces=[face(.2,"right"),face(.6,"left")]
  c.faces=[face(.2,"left"),face(.6,"left")]
  frames.push({...a,id:"missing",filename:"missing.ARW",faces:[]},{...a,id:"other",filename:"other.ARW",group_id:"other"})
  const writes:string[]=[]
  page.on("request",req=>{if(req.method()!=="GET" && req.url().includes("/engine/frames/"))writes.push(req.url())})
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
  await page.goto(path+"/loupe/"+a.id)
  const image=page.getByTestId("loupe-image")
  const strip=page.getByTestId("expressions")
  await expect(image).toBeVisible()
  await page.keyboard.down("v")
  await expect(strip.locator("figure")).toHaveCount(4)
  await expect(strip.getByLabel("Correct match in "+b.filename)).toHaveValue("1")
  await expect(strip.getByLabel("Correct match in "+c.filename)).toHaveValue("-1")
  await expect(strip.getByText("No face",{exact:true})).toBeVisible()
  await expect.poll(()=>strip.locator("img").first().evaluate(el=>el.clientHeight/el.parentElement!.clientHeight)).toBeGreaterThan(1.5)
  await page.keyboard.up("v")
  await expect(strip).toHaveCount(0)
  const bounds=await image.boundingBox()
  await image.click({position:{x:bounds!.width*.27,y:bounds!.height*.45}})
  await expect(strip).toBeVisible()
  await strip.getByLabel("Correct match in "+c.filename).selectOption("0")
  await expect(strip.getByLabel("Correct match in "+c.filename)).toHaveValue("0")
  await strip.getByRole("button",{name:"Close expressions"}).click()
  await page.keyboard.press("f")
  await page.getByRole("button",{name:/Compare expressions/}).click()
  await expect(strip.getByLabel("Correct match in "+c.filename)).toHaveValue("0")
  await strip.getByLabel("Subject in "+a.filename).selectOption("1")
  await expect(strip.getByLabel("Subject in "+a.filename)).toHaveValue("1")
  await expect(strip.getByLabel("Correct match in "+b.filename)).toHaveValue("0")
  await expect(strip.getByLabel("Correct match in "+c.filename)).toHaveValue("-1")
  await strip.getByRole("button",{name:"Close expressions"}).click()
  await expect(strip).toHaveCount(0)
  await expect(image).toHaveAttribute("alt",a.filename)
  expect(writes).toEqual([])
})

test("a soft face stays distinct from overall focus and review stays off the canvas",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Use an isolated sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const path="/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count>0).id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const frame=frames[0], bbox=[.25,.3,.25,.25]
  Object.assign(frame,{faces:[{bbox,eye_open_score:.97,main:true}],blink_faces:[],blur:0,eyes:"open",shutter:"1/250"})
  await page.route("**/engine"+path+"/frames?review=true",route=>route.fulfill({json:{frames}}))
  const preview="/frames/"+frame.id+"/preview"
  await page.route("**/engine/frames/"+frame.id+"/eye-zoom",route=>route.fulfill({json:{
    frame_id:frame.id,faces:1,detected:true,crops:[{face_idx:0,bbox,face_url:preview,eye_url:preview,sharp:false,eyes_open:true}],
  }}))
  await page.goto(path+"/loupe/"+frame.id)
  const details=page.getByTestId("key-faces")
  await expect(details.getByTestId("eye-zoom-sharp")).toHaveText("Soft face")
  await expect(details).not.toContainText("In focus")
  await expect(details.getByTestId("eye-zoom-eyes")).toHaveText("Check eyes")
  await expect(details.getByText("Eyes open",{exact:true})).toHaveCount(0)
  await expect(details.getByRole("region",{name:"Photo information"})).toContainText("1/250")
  await details.getByRole("button",{name:"Review face"}).click()
  const face=page.getByRole("group",{name:"Face review"})
  await expect(face).toContainText("Face 1 of 1")
  await page.getByRole("button",{name:"Photo details"}).click()
  await expect(details).toBeHidden()
  await face.getByLabel("End face review").click()
  await expect(face).toContainText("Review face")
})

test("grid jump browses capture hours inside the current filter without changing decisions",async({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Use an isolated sample library")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const path="/shoots/"+shoots.find((s:{frame_count:number})=>s.frame_count>0).id
  const {frames}=await (await page.request.get("/engine"+path+"/frames")).json()
  const photos=Array.from({length:500},(_,i)=>({...frames[0],id:"hour-"+i,
    filename:(i<480?"Event_":"Other_")+i+".ARW",pick:i===460?-1:1,rating:i===455?5:3,
    captured_at:"2025-05-01T"+(10+Math.floor(i/50))+":"+String(i%50).padStart(2,"0")+":31-06:00"}))
  await page.route("**/engine"+path+"/frames?review=true",r=>r.fulfill({json:{frames:photos}}))
  await page.route("**/engine/frames/hour-*/**",r=>r.continue({url:r.request().url().replace(/hour-\d+/,frames[0].id)}))
  const t=(id:string)=>page.getByTestId(id)
  await page.goto(path+"/cull")
  const filter=page.getByRole("searchbox",{name:"Find a photo"})
  await filter.fill("Event_")
  await t("jump-trigger").click()
  const jump=t("photo-jump"), input=jump.getByRole("combobox")
  await jump.getByRole("button",{name:"7 PM · 30 photos"}).click()
  await expect(jump.getByRole("status")).toHaveText("30 of 480 photos")
  await jump.getByText("4★ & up").click()
  await expect(jump.getByRole("option")).toContainText("Event_455.ARW")
  await input.fill("10:14")
  await expect(jump.getByRole("option")).toHaveCount(0)
  await jump.getByText("Show all 480").click()
  await expect(jump.getByRole("status")).toHaveText("480 of 480 photos")
  await input.fill("7:10 pm")
  await expect(jump.getByRole("option")).toContainText("Rejected")
  await input.press("Escape")
  await expect(t("grid-review")).toContainText("Event_0.ARW")
  await page.keyboard.press("j")
  await input.fill("19:10")
  await input.press("Enter")
  await expect(jump).toBeHidden()
  await expect(filter).toHaveValue("Event_")
  const target=page.locator('[data-testid=cull-tile][data-focused=true]')
  await expect(target).toBeInViewport()
  await expect(target).toHaveAccessibleName(/Event_460.ARW.*Rejected/i)
  await expect(target).toBeFocused()
  await page.keyboard.press("ArrowRight")
  await expect(target).toHaveAccessibleName(/Event_461.ARW/)
  await page.keyboard.press("Space")
  await expect(t("loupe-filename")).toHaveText("Event_461.ARW")
  await expect(jump).toBeHidden()
})
