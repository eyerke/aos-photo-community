import {expect, test} from "@playwright/test"

test.beforeEach(()=>test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires a disposable library"))

test("photo search opens the exact frame and restores saved filters",async({page})=>{
  const {items}=await (await page.request.post("/engine/library/photos",{data:{}})).json()
  const photo=items[0]
  await page.goto("/shoots")
  await page.getByRole("button",{name:"Photos",exact:true}).click()
  const finder=page.getByTestId("photo-finder")
  const search=page.getByRole("searchbox",{name:"Search photos"})
  await search.fill(photo.filename)
  const card=finder.getByRole("link").first()
  await expect(card).toHaveAttribute("href","/shoots/"+photo.shoot_id+"/loupe/"+photo.id)
  await finder.getByRole("button",{name:"Save search"}).click()
  await page.reload()
  await finder.getByRole("group",{name:"Saved searches"}).getByRole("button").click()
  await expect(search).toHaveValue(photo.filename)
  await card.click()
  await expect(page).toHaveURL(new RegExp("/loupe/"+photo.id+"$"))
  await page.getByRole("button",{name:"Back to photo results"}).click()
  await expect(search).toHaveValue(photo.filename)
  await expect(card).toBeFocused()
  await finder.getByRole("button",{name:"Unsave"}).click()
  await expect(finder.getByRole("group",{name:"Saved searches"})).toHaveCount(0)
  await search.fill("no_photo_1234567890")
  await expect(finder.getByText("No matching photos")).toBeVisible()
  await search.press("Escape")
  await expect(card).toBeVisible()
})

test("pages stay bounded and delayed responses cannot replace the latest matches",async({page})=>{
  const first=(await (await page.request.post("/engine/library/photos",{data:{}})).json()).items[0]
  await page.route("**/engine/library/photos",async route=>{
    const {text,offset,flag,stars,label}=route.request().postDataJSON()
    if(text==="old")await new Promise(resolve=>setTimeout(resolve,650))
    const total=flag==="picked" && stars===4 && label==="Blue"?1:49
    const items=Array.from({length:Math.min(total-offset,48)},(_,i)=>({...first,
      filename:text+"frame"+(offset+i)+".ARW",id:"mock-"+(offset+i),shoot:"A".repeat(200)}))
    await route.fulfill({json:{total,offset,items}})
  })
  await page.route("**/engine/frames/mock-*/preview*",route=>route.abort())
  await page.goto("/shoots?view=photos")
  const finder=page.getByTestId("photo-finder")
  const cards=finder.getByRole("link")
  await expect(cards).toHaveCount(48)
  await finder.getByLabel("Next photos").click()
  await expect(cards).toHaveCount(1)
  await expect(cards.first()).toContainText("frame48")
  const search=page.getByRole("searchbox",{name:"Search photos"})
  await search.fill("old")
  await page.waitForRequest(req=>req.url().endsWith("/library/photos")&&req.postDataJSON().text==="old")
  await search.fill("new")
  await finder.getByLabel("Flag",{exact:true}).selectOption("picked")
  await finder.getByLabel("Minimum stars").selectOption("4")
  await finder.getByLabel("Color label").selectOption("Blue")
  await expect(cards).toHaveCount(1)
  await page.waitForTimeout(700)
  await expect(cards.first()).toContainText("newframe0")
  for(const width of [320,390,768,1280]){
    await page.setViewportSize({width,height:700})
    // The media query changes the sidebar on the next render. Measure the
    // requested layout, including the transition back to desktop width.
    await expect(page.locator(".library-sidebar")).toHaveCount(width >= 1000 ? 1 : 0)
    expect(await finder.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1)
  }
})

test("a stale photo link never opens or rates another frame",async({page})=>{
  const {items}=await (await page.request.post("/engine/library/photos",{data:{}})).json()
  let decisions=0
  await page.route("**/review-decision",route=>{decisions++;return route.abort()})
  await page.goto("/shoots/"+items[0].shoot_id+"/loupe/no-longer-present")
  await expect(page.getByText("This photo is no longer available.")).toBeVisible()
  await page.keyboard.press("5")
  await page.keyboard.press("p")
  await page.getByRole("button",{name:"Back to grid"}).click()
  await expect(page).toHaveURL(/\/cull/)
  expect(decisions).toBe(0)
})

test("typing keeps previous thumbnails inert until the filename resolves",async({page})=>{
  const start=new Date()
  await page.clock.install({time:start})
  const first=(await (await page.request.post("/engine/library/photos",{data:{}})).json()).items[0]
  const queries:string[]=[]
  let release!:()=>void
  const wait=new Promise<void>(resolve=>{release=resolve})
  await page.route("**/engine/library/photos",async route=>{
    const {text}=route.request().postDataJSON()
    if(text){queries.push(text);await wait}
    await route.fulfill({json:{items:[{...first,filename:text||"previous.jpg"}],total:1,offset:0}})
  })
  await page.goto("/shoots?view=photos")
  const finder=page.getByTestId("photo-finder")
  const search=page.getByRole("searchbox",{name:"Search photos"})
  await expect(finder.getByRole("link")).toContainText("previous.jpg")
  try {
    // Drive the 35 ms key intervals on the browser clock. A busy test host
    // must not insert a real 150 ms pause and trigger a legitimate query.
    await page.clock.pauseAt(new Date(start.getTime()+60000))
    for (const character of "DSC_0023.ARW") {
      await search.pressSequentially(character)
      await page.clock.runFor(35)
    }
    await page.clock.resume()
    await expect(finder.locator(".finder-grid[inert]")).toContainText("previous.jpg")
    await finder.locator(".finder-grid a").evaluate(el=>el.focus())
    await expect(search).toBeFocused()
    await search.press("Enter")
    await expect(page).toHaveURL(/shoots\?view=photos/)
    await expect.poll(()=>queries).toEqual(["DSC_0023.ARW"])
  } finally {release()}
  await expect(finder.getByRole("link")).toContainText("DSC_0023.ARW")
})

test("Space previews the focused result, compares other photos and returns to the same search",async({page})=>{
  const {items}=await (await page.request.post("/engine/library/photos",{data:{}})).json()
  const writes:string[]=[]
  page.on("request",request=>{
    if(request.method()==="POST" && /\/(review-decision|edit|cull)$/.test(request.url()))writes.push(request.url())
  })
  await page.goto("/shoots?view=photos")
  const cards=page.locator(".finder-grid a")
  await cards.first().press("Space")
  const preview=page.getByTestId("library-preview")
  const images=preview.locator("figure img")
  await expect(images).toHaveAttribute("alt",items[0].filename)
  await preview.getByRole("button",{name:"Compare photos"}).click()
  await expect(images).toHaveCount(2)
  await page.keyboard.press("ArrowRight")
  await expect(images.first()).toHaveAttribute("alt",items[0].filename)
  await expect(images.last()).toHaveAttribute("alt",items[2].filename)
  await expect(preview.getByRole("button",{name:"Next preview"})).toBeDisabled()
  await page.keyboard.press("ArrowLeft")
  await expect(images.last()).toHaveAttribute("alt",items[1].filename)
  await page.keyboard.press("ArrowLeft")
  await expect(images.last()).toHaveAttribute("alt",items[1].filename)
  for(const width of [1440,1100,768,390,320]){
    await page.setViewportSize({width,height:720})
    expect(await preview.locator("header").evaluate(n=>n.scrollWidth-n.clientWidth)).toBeLessThanOrEqual(1)
    await expect(images.first()).toBeInViewport()
    await expect(images.last()).toBeInViewport()
  }
  await page.keyboard.press("Escape")
  await expect(preview).toHaveCount(0)
  await expect(cards.first()).toBeFocused()
  await page.setViewportSize({width:1100,height:720})
  await page.getByRole("button",{name:"Preview",exact:true}).click()
  await preview.getByRole("button",{name:"Next preview"}).click()
  await preview.getByRole("link",{name:"Open",exact:true}).click()
  await expect(page.getByTestId("loupe-filename")).toHaveText(items[1].filename)
  await page.getByRole("button",{name:"Back to photo results"}).click()
  await expect(cards.nth(1)).toBeFocused()
  expect(writes).toEqual([])
})

test("previewing a preset uses the selected search result, even when it is not the shoot cover",async({page})=>{
  const {items}=await (await page.request.post("/engine/library/photos",{data:{}})).json()
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const index=items.findIndex((item:{id:string})=>!shoots.some((s:{cover_id:string})=>s.cover_id===item.id))
  expect(index).toBeGreaterThanOrEqual(0)
  await page.goto("/shoots?view=photos")
  const tile=page.locator(".result-tile").nth(index)
  await tile.hover()
  await tile.getByRole("button").click()
  const preview=page.getByTestId("library-preview")
  await preview.getByRole("link",{name:"Preview presets"}).click()
  const img=page.getByTestId("style-card").first().locator("img")
  await expect(img).toHaveAttribute("src",new RegExp("/"+items[index].id+"/looks/"))
  await img.evaluate((node:HTMLImageElement)=>node.decode())
  const example=page.getByRole("group",{name:"Preview photos"}).getByRole("button",{pressed:false}).first()
  await example.click()
  await expect(img).not.toHaveAttribute("src",new RegExp("/"+items[index].id+"/looks/"))
})

test("a unique search result keeps preview navigation bounded",async({page})=>{
  const {items}=await (await page.request.post("/engine/library/photos",{data:{}})).json()
  await page.goto("/shoots?view=photos")
  const search=page.getByRole("searchbox",{name:"Search photos"})
  await search.fill(items[1].filename)
  const cards=page.locator(".finder-grid a")
  await expect(cards).toHaveCount(1)
  await cards.first().press("Space")
  const preview=page.getByTestId("library-preview")
  await expect(preview.getByRole("button",{name:"Compare photos"})).toHaveCount(0)
  await expect(preview.getByRole("button",{name:"Previous preview"})).toBeDisabled()
  await expect(preview.getByRole("button",{name:"Next preview"})).toBeDisabled()
  await preview.getByRole("button",{name:"Close preview"}).click()
  await expect(search).toHaveValue(items[1].filename)
})
