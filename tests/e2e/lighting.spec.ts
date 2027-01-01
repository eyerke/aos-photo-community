import { expect, test, type Page } from "@playwright/test"

test.beforeEach(() => {
  test.skip(process.env.AOS_STUDIO_TEST !== "1", "Use a disposable edited library with a burst")
})

async function fits(page:Page) {
  for (const width of [320,390,768,1024,1440]) {
    await page.setViewportSize({width,height:800})
    const over = await page.locator(".light-page,.prefs,[data-testid=presets-page],body").evaluateAll(nodes=>nodes.some(el=>el.scrollWidth>el.clientWidth+1))
    expect(over,"Page overflow at "+width).toBe(false)
  }
}

test("compare rendered frames, change the reference, match and undo", async ({page})=>{
  const t = (id:string)=>page.getByTestId(id)
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const shoot = shoots.find((s:{status:string})=>s.status==="edited")
  const base = "/shoots/"+shoot.id
  const report = await (await page.request.get("/engine"+base+"/consistency")).json()
  const group = report.groups.find((g:{count:number})=>g.count>1)
  const [a,b] = group.frames
  async function values(id:string) {
    const detail = await (await page.request.get("/engine/frames/"+id)).json()
    return detail.prediction.sliders.filter((s:{name:string})=>["Exposure2012","Tint","Temperature"].includes(s.name)).map((s:{value:number})=>s.value)
  }
  const original = await values(a.id)
  const reference = await values(b.id)
  await page.goto(base+"/consistency")
  const photos = t("lighting-thumb").locator("img")
  await expect(photos.first()).toHaveAttribute("src",/render\?which=after/)
  await expect(t("lighting-thumb").locator('[data-thumb-status="ready"]')).toHaveCount(2)
  await fits(page)
  const search = page.getByRole("searchbox")
  await search.fill("no-such-group")
  await page.getByText("Clear filters").click()
  // A previous test may have put this group into exception review. Open
  // the manual group tools explicitly to exercise the full-group command.
  await t("lighting-group").filter({hasText:group.id}).first().click()
  await page.getByRole("button",{name:"Before",exact:true}).click()
  await expect(photos.last()).toHaveAttribute("src",/render\?which=before/)
  await t("swap-reference").click()
  await expect(photos.first()).toHaveAttribute("src",new RegExp(b.id+"/render"))
  await t("match-lighting").click()
  await expect(t("consistency-notice")).toContainText("Matched",{timeout:40000})
  await expect(photos.first()).toHaveAttribute("src",/render\?which=after&rev=1/)
  expect(await values(a.id)).toEqual(reference)
  expect(await values(b.id)).toEqual(reference)
  await t("lighting-undo").click()
  await expect(t("consistency-notice")).toContainText("Restored",{timeout:40000})
  expect(await values(a.id)).toEqual(original)
  await t("exposure-smooth").press("Home")
  await t("wb-smooth").press("Home")
  await expect(t("apply-lighting")).toBeDisabled()
})

test("settings recover from read and save failures and require cache confirmation", async ({page})=>{
  let fail = true, clears = 0
  await page.route("**/engine/settings",route=>fail || route.request().method()==="PUT" ?
    route.fulfill({status:503,json:{detail:"Offline"}}) : route.continue())
  await page.route("**/engine/cache/clear*", route=>{
    clears++
    return route.fulfill({json:{removed:1,freed_bytes:1200}})
  })
  await page.goto("/settings")
  await expect(page.getByRole("alert")).toContainText("Couldn’t read")
  fail = false
  await page.getByText("Retry",{exact:true}).click()
  const toggle = page.getByTestId("blinkfix-enabled")
  await expect(toggle).toBeVisible()
  const initial = await toggle.isChecked()
  await toggle.click()
  await expect(page.getByRole("alert")).toContainText("Couldn’t save")
  expect(await toggle.isChecked()).toBe(initial)
  await page.getByRole("button",{name:/Local storage/}).click()
  await page.getByText("Clear preview cache",{exact:true}).click()
  await expect(page.getByText(/Recover up to/)).toBeVisible()
  await page.getByText("Cancel",{exact:true}).click()
  expect(clears).toBe(0)
  for (const name of ["Storage","Providers","Privacy","About","General"]) {
    await page.getByRole("navigation",{name:"Settings sections"}).getByText(name).click()
    await fits(page)
  }
})

test("preset comparison and training resume without duplicate jobs",async ({page})=>{
  let starts=0, status="running"
  await page.route("**/engine/personal-style/train",route=>{
    starts++
    return route.fulfill({json:{job_id:"training-test"}})
  })
  await page.route("**/engine/jobs/training-test",route=>route.fulfill({
    json:{status,progress:.35,message:"Reading training pairs"},
  }))
  await page.goto("/styles")
  await page.getByRole("button",{name:"Compare",exact:true}).click()
  const compare = page.getByRole("region",{name:"Compare presets"})
  await expect(compare.locator('[data-thumb-status="ready"]')).toHaveCount(2)
  const left = await page.getByLabel("Left preset").inputValue()
  await page.getByLabel("Swap presets").click()
  await expect(page.getByLabel("Right preset")).toHaveValue(left)
  await page.getByLabel("Preset comparison divider").press("ArrowRight")
  await expect(page.getByLabel("Preset comparison divider")).toHaveValue("51")
  await fits(page)
  await page.locator("summary").filter({hasText:"Personal AI profile"}).click()
  await page.getByTestId("personal-style-path").fill("fixture")
  await page.getByTestId("train-personal-profile").click()
  await expect(page.getByRole("progressbar")).toHaveAttribute("aria-valuenow","35")
  await page.reload()
  await expect(page.getByRole("progressbar")).toHaveAttribute("aria-valuenow","35")
  await expect(page.getByTestId("preset-page-message")).toHaveCount(0)
  status="done"
  await expect(page.getByTestId("preset-page-message")).toContainText("trained")
  expect(starts).toBe(1)
})

test("review explains the exception, preserves deliberate lighting and targets only one photo",async({page})=>{
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const shoot=shoots.find((s:{status:string;frame_count:number})=>s.status==="edited" && s.frame_count===3)
  const base="/shoots/"+shoot.id
  const {frames}=await (await page.request.get("/engine"+base+"/frames")).json()
  const report=await (await page.request.get("/engine"+base+"/consistency")).json()
  report.groups=[{id:"portrait",kind:"burst",count:3,frames:frames.map((f:{id:string;filename:string},i:number)=>({
    id:f.id,filename:f.filename,exposure:i===2?1.7:0,tint:5,temperature:4800,
  }))}]
  report.outliers=[]
  await page.route("**/engine"+base+"/consistency",route=>route.fulfill({json:report}))
  const requests:unknown[]=[]
  await page.route("**/engine"+base+"/lighting-groups/**",route=>{
    requests.push(route.request().postDataJSON())
    return route.fulfill({json:{count:1}})
  })
  await page.goto(base+"/consistency")
  await expect(page.getByText("1 to review",{exact:true})).toBeVisible()
  await expect(page.locator(".check-reason")).toContainText("Exposure is 1.7 EV higher")
  await expect(page.getByTestId("lighting-thumb").last()).toHaveAttribute("href",base+"/edit/"+frames[2].id)
  await fits(page)
  await page.getByText("Keep as shot",{exact:true}).click()
  await expect(page.getByText("Review complete",{exact:true})).toBeVisible()
  await expect(page.getByTestId("match-lighting")).toHaveCount(0)
  expect(requests).toEqual([])
  await page.getByText("Revisit kept",{exact:true}).click()
  await page.getByTestId("match-photo").click()
  await expect(page.getByTestId("consistency-notice")).toContainText("Matched 1 photo")
  expect(requests).toEqual([{reference_id:frames[0].id,target_id:frames[2].id}])
})

test("settings search finds controls by purpose and clears with Escape",async({page})=>{
  await page.goto("/settings")
  const search=page.getByRole("combobox",{name:"Search settings"})
  await search.fill("disk")
  await expect(page.getByRole("option",{name:/Preview cache/})).toBeVisible()
  await search.press("Enter")
  await expect(page.getByRole("region",{name:"Storage"})).toBeVisible()
  await search.fill("not a setting")
  await expect(page.getByText("No settings found")).toBeVisible()
  await search.press("Escape")
  await expect(search).toHaveValue("")
  await search.fill("key")
  await page.getByRole("option",{name:/API key/}).click()
  await expect(page.getByRole("region",{name:"Providers"})).toBeVisible()
  await fits(page)
})

test("ungrouped edits invite a manual comparison instead of giving a clean bill of health",async({page})=>{
  const {shoots}=await (await page.request.get("/engine/shoots")).json()
  const shoot=shoots.find((s:{status:string})=>s.status==="edited")
  const path="/shoots/"+shoot.id+"/consistency"
  const report=await (await page.request.get("/engine"+path)).json()
  report.groups=[{...report.groups.find((g:{count:number})=>g.count>1),id:"ungrouped"}]
  await page.route("**/engine"+path,r=>r.fulfill({json:report}))
  await page.goto(path)
  await expect(page.locator(".check-status")).toContainText("Compare manually")
  await expect(page.getByTestId("lighting-group")).toContainText("Ungrouped photos")
  await expect(page.getByTestId("d01-score")).not.toContainText("/100")
  await fits(page)
})
