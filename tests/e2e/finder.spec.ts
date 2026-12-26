import {expect, test} from "@playwright/test"

test.beforeEach(()=>test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires a disposable library"))

test("photo search opens the exact frame and restores saved filters",async({page})=>{
  const {items}=await (await page.request.post("/engine/library/photos",{data:{}})).json()
  const photo=items[0]
  await page.goto("/shoots")
  await page.getByRole("button",{name:"Photos",exact:true}).click()
  const finder=page.getByTestId("photo-finder")
  const search=finder.getByRole("searchbox")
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
  const search=finder.getByRole("searchbox")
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
  const search=finder.getByRole("searchbox")
  await expect(finder.getByRole("link")).toContainText("previous.jpg")
  try {
    await search.pressSequentially("DSC_0023.ARW",{delay:35})
    await expect(finder.locator(".finder-grid[inert]")).toContainText("previous.jpg")
    await finder.locator(".finder-grid a").evaluate(el=>el.focus())
    await expect(search).toBeFocused()
    await search.press("Enter")
    await expect(page).toHaveURL(/shoots\?view=photos/)
    await expect.poll(()=>queries).toEqual(["DSC_0023.ARW"])
  } finally {release()}
  await expect(finder.getByRole("link")).toContainText("DSC_0023.ARW")
})
