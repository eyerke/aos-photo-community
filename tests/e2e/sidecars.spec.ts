import { test, expect } from "@playwright/test"

test("review selection, stage sidecars, retry only failed photos and recheck destination",async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires isolated edited samples")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s:{status:string;frame_count:number})=>s.status==="edited"&&s.frame_count>=3)
  const base="/shoots/"+sample.id
  const {items}=await (await page.request.post("/engine"+base+"/write-plan")).json()
  const t=(id:string)=>page.getByTestId(id)
  await page.goto(base+"/edit/"+items[0].id)
  await page.getByLabel("More edit actions").click()
  await t("lightroom-review").click()
  await expect(t("write-xmp")).toHaveText("Write 1 XMP file")
  await page.getByText("Select all",{exact:true}).click()
  await t("reveal-backups").click()
  await expect(t("backup-path")).not.toHaveText("")
  await t("reveal-backups").click()
  for(const [width,height] of [[320,568],[390,844],[740,390],[1280,820]]){
    await page.setViewportSize({width,height})
    expect(await t("write-page").evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
  }
  await page.getByLabel("Find photo").fill(items[1].filename)
  await expect(t("xmp-files").locator("label")).toHaveCount(1)
  await page.getByLabel("Find photo").clear()
  const calls:string[][]=[]
  await page.route("**/shoots/*/write-xmp",async route=>{
    const body=route.request().postDataJSON()
    expect(body.beside).toBe(false)
    calls.push(body.frame_ids)
    if(calls.length!==1) return route.continue()
    const response=await route.fetch({data:{...body,frame_ids:body.frame_ids.slice(1)}})
    const result=await response.json()
    result.failures=[{frame_id:items[0].id,error:"Temporarily unavailable"}]
    await route.fulfill({json:result})
  })
  await t("write-xmp").dblclick()
  await expect(t("write-result")).toContainText("1 failed")
  await expect(t("xmp-files").locator("label")).toHaveCount(1)
  await t("retry-failed").click()
  await expect(t("write-result")).toContainText(items.length+" of "+items.length+" written")
  expect(calls).toEqual([items.map((i:{id:string})=>i.id),[items[0].id]])
  await page.getByText("New write plan").click()
  await page.getByText("Beside originals").click()
  await page.route("**/shoots/*/write-plan",route=>route.fulfill({json:{items:[]}}))
  await t("write-xmp").click()
  await expect(t("write-error")).toContainText("destination changed")
  expect(calls).toHaveLength(2)
})

test("proof sheet passes its selected photos to Lightroom",async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires isolated edited samples")
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const shoot=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited"&&s.frame_count>=3)
  await page.goto("/shoots/"+shoot.id+"/edit?review=1")
  const proof=page.getByTestId("proof-sheet")
  await expect(proof.getByRole("checkbox").first()).toBeVisible()
  const available=proof.locator('input[type="checkbox"]:enabled')
  await available.first().check()
  const amount=await available.evaluateAll(items=>items.filter(el=>(el as HTMLInputElement).checked).length)
  await page.getByTestId("proof-sidecars").click()
  await expect(page.getByTestId("xmp-files").locator("input:checked")).toHaveCount(amount)
})

test("catalog inspection stays separate from local training",async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires isolated engine")
  let starts=0
  await page.route("**/personal-style/train",route=>{
    starts++
    return route.fulfill({json:{job_id:"profile-check"}})
  })
  await page.route("**/jobs/profile-check",route=>route.fulfill({json:{status:"error",error:"Too few edited pairs"}}))
  await page.goto("/onboarding")
  await page.getByTestId("catalog-path").fill("/tmp/aos-missing-catalog.lrcat")
  await page.getByRole("button",{name:"Check catalog"}).click()
  await expect(page.getByTestId("onboard-error")).toBeVisible()
  expect(starts).toBe(0)
  await page.getByLabel("Training folder").fill("sample")
  await page.getByTestId("train-personal-profile").click()
  await expect(page.getByText("Too few edited pairs")).toBeVisible()
  expect(starts).toBe(1)
  await expect(page.getByTestId("preset-page-message")).toHaveCount(0)
})
