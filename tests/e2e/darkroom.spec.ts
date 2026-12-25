import {test,expect,type Page} from "@playwright/test"

async function sample(page:Page){
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const shoot = shoots.reverse().find((s:{frame_count:number;status:string})=>s.frame_count===3 && s.status==="edited")
  const path = "/shoots/"+shoot.id
  const {frames} = await (await page.request.get("/engine"+path+"/frames")).json()
  return {path,frames}
}

test.beforeEach(()=>test.skip(process.env.AOS_STUDIO_TEST!=="1","Needs disposable sample photos"))

test("filtered review stays scoped across Edit, keyboard navigation and return",async({page})=>{
  const {path,frames} = await sample(page)
  const t=(id:string)=>page.getByTestId(id)
  await page.goto(path+"/cull")
  const search=page.getByRole("searchbox",{name:"Find a photo"})
  await search.fill(frames[1].filename)
  await expect(t("cull-tile")).toHaveCount(1)
  await page.getByRole("link",{name:"Edit",exact:true}).click()
  await expect(t("filmstrip-frame")).toHaveCount(1)
  await expect(t("selection-count")).toHaveText(frames[1].filename)
  await expect(page.getByLabel("AI edit scope")).toHaveValue("review")
  await expect(t("run-edit")).toHaveText("AI edit 1")
  await page.keyboard.press("ArrowRight")
  await expect(page.getByLabel("Next photo")).toBeDisabled()
  await page.keyboard.press("g")
  await expect(search).toHaveValue(frames[1].filename)
  await t("cull-tile").click()
  await expect(t("loupe-filename")).toHaveText(frames[1].filename)
  await page.keyboard.press("d")
  await expect(t("filmstrip-frame")).toHaveCount(1)
  await page.reload()
  await expect(t("filmstrip-frame")).toHaveCount(1)
  await page.getByLabel("Show entire shoot").click()
  await expect(t("filmstrip-frame")).toHaveCount(3)
  await expect(page.getByLabel("AI edit scope")).toHaveValue("photo")
  for(const width of [320,390,768,1280]){
    await page.setViewportSize({width,height:820})
    await expect(page.getByLabel("Exposure value",{exact:true})).toBeInViewport({ratio:1})
    await expect(t("open-export")).toBeInViewport({ratio:1})
  }
})

test("paste copies the source into the chosen destination only",async({page})=>{
  const {path,frames:[a,b,c]}=await sample(page)
  const t=(id:string)=>page.getByTestId(id)
  const sliders=async(id:string)=>(await(await page.request.get("/engine/frames/"+id)).json()).prediction.sliders
  const before=await sliders(c.id)
  await page.goto(path+"/edit/"+a.id)
  await expect(t("open-export")).toBeEnabled()
  await page.getByLabel("More edit actions").click()
  await t("open-copy").click()
  await expect(t("selective-heal")).not.toBeChecked()
  await t("selective-check-none").click()
  await t("selective-exposure_tone").check()
  await t("selective-confirm").click()
  await expect(t("quick-paste")).toBeDisabled()
  await t("filmstrip-frame").nth(1).click()
  const response=page.waitForResponse(r=>r.url().endsWith("/selective-sync") && r.request().method()==="POST")
  await t("quick-paste").click()
  const result=await response
  expect(result.request().postDataJSON()).toMatchObject({source_id:a.id,frame_ids:[b.id]})
  expect((await result.json()).applied).toEqual([b.id])
  await expect(t("edit-notice")).toContainText("1 of 1")
  expect(await sliders(c.id)).toEqual(before)
  await page.getByLabel("Clear copied settings").click()
  await expect(t("quick-paste")).toHaveCount(0)
})
