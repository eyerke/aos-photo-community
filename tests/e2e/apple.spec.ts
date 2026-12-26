import {expect, test} from "@playwright/test"

test.beforeEach(()=>test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires a disposable library"))

test("Vision is opt-in, a suggestion stays a draft and Finder follows the displayed frame",async({page})=>{
  const {items}=await (await page.request.post("/engine/library/photos",{data:{}})).json()
  const photo=items[0]
  let scans=0, writes=0
  const revealed:string[]=[]
  await page.route("**/engine/native/features",r=>r.fulfill({json:{vision:true,finder:true}}))
  await page.route("**/engine/frames/*/apple-vision",route=>{
    scans++
    return scans===1?route.fulfill({status:422,json:{detail:"Unreadable preview"}}):
      route.fulfill({json:{labels:["garden"],text:["RIVER GARDEN"]}})
  })
  await page.route("**/engine/frames/*/reveal",route=>{
    revealed.push(route.request().url())
    return route.fulfill({json:{revealed:true}})
  })
  await page.route("**/engine/shoots/*/keywords",route=>{writes++;return route.abort()})
  await page.goto("/shoots/"+photo.shoot_id+"/loupe/"+photo.id)
  const button=(name:string)=>page.getByRole("button",{name,exact:true})
  await button("Reveal in Finder").click()
  await expect.poll(()=>revealed.length).toBe(1)
  expect(revealed[0]).toContain("/frames/"+photo.id+"/reveal")
  await button("Keywords").click()
  const dialog=page.getByTestId("keyword-dialog")
  await expect(button("Suggest keywords")).toBeVisible()
  expect(scans).toBe(0)
  await button("Suggest keywords").click()
  await expect(dialog.getByRole("alert")).toContainText("Unreadable preview")
  await button("Retry").click()
  await button("RIVER GARDEN").click()
  await expect(dialog.getByRole("textbox")).toHaveValue("RIVER GARDEN, ")
  await button("Cancel").click()
  await button("Keywords").click()
  await expect(dialog.getByRole("textbox")).toHaveValue("")
  await expect(button("Suggest keywords")).toBeVisible()
  expect(writes).toBe(0)
  expect(scans).toBe(2)
})

test("unavailable native services leave manual tagging usable",async({page})=>{
  const {items}=await (await page.request.post("/engine/library/photos",{data:{}})).json()
  const photo=items[0]
  await page.route("**/engine/native/features",r=>r.fulfill({json:{vision:false,finder:false}}))
  await page.goto("/shoots/"+photo.shoot_id+"/loupe/"+photo.id)
  await page.getByLabel("Keywords",{exact:true}).click()
  const dialog=page.getByTestId("keyword-dialog")
  await dialog.getByRole("textbox").fill("Family")
  await expect(dialog.getByText("Apple Vision")).toHaveCount(0)
  await expect(dialog.getByRole("textbox")).toHaveValue("Family")
})
