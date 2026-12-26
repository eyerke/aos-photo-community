import { expect, test } from "@playwright/test"

// Run only against an isolated engine. Never undo an existing shoot by name.
const examples = ["wedding", "portrait", "shoot", "family"]
const names = examples.map(label => "sample_"+label+"_"+Date.now())
const ids: string[] = []
test.describe.configure({ mode: "serial" })
test.skip(process.env.AOS_STUDIO_TEST !== "1", "Requires an isolated sample library")

test("four staged shoots are in the library", async ({ page }) => {
  for (const name of names) {
    await page.goto("/import?sample=1")
    await expect(page.getByTestId("import-contact").locator("img")).toHaveCount(3)
    await page.getByLabel("Shoot name").fill(name)
    await page.getByTestId("start-import").click()
    await expect(page.getByTestId("v2-filter-all")).toBeVisible({timeout:120000})
    ids.push(new URL(page.url()).pathname.split("/")[2])
  }
  expect(new Set(ids).size).toBe(4)
  await page.goto("/shoots")
  for (const name of names) {
    await expect(page.getByRole("link",{name:"Open "+name,exact:true})).toBeVisible()
  }
  await page.screenshot({path:test.info().outputPath("shoots-four.png"),fullPage:true})
})

for (const [index, label] of examples.entries()) {
  test(`sample_${label} cull review shows the summary and a real filename`, async ({page})=>{
    const t=(id:string)=>page.getByTestId(id)
    await page.goto("/shoots")
    const path = "/shoots/"+ids[index]+"/cull"
    const link = page.getByRole("link",{name:"Open "+names[index],exact:true})
    await expect(link).toHaveAttribute("href",path)
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url().endsWith("/engine/shoots/"+ids[index]+"/frames?review=true")
        && r.request().method()==="GET", {timeout:60000}),
      link.click(),
    ])
    await expect(page).toHaveURL(path)
    expect(response.status()).toBe(200)
    await expect(t("v2-filter-all")).toContainText("3")
    await expect(t("cull-tile")).toHaveCount(3)
    await t("cull-more").click()
    await expect(t("cull-statusbar")).toContainText("3 photos")
    await page.keyboard.press("Escape")
    const tile=t("cull-tile").filter({hasText:"a7iii-dsc0009.ARW"})
    await expect(tile).toBeVisible()
    await page.screenshot({path:test.info().outputPath("cull.png")})
    await tile.dblclick()
    await expect(t("loupe-filename")).toHaveText("a7iii-dsc0009.ARW")
    await expect(t("loupe-reason")).not.toHaveText("")
    await expect(t("loupe-camera")).toHaveText("Sony A7 III")
    await page.screenshot({path:test.info().outputPath("loupe.png")})
  })
}

test("undo reports a busy shoot and retries only after confirmation", async ({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  const base="/shoots/"+ids[3]
  await page.goto(base+"/cull")
  await expect(t("cull-tile")).toHaveCount(3)
  await t("cull-more").click()
  await t("undo-cull").click()
  await expect(page.getByRole("heading",{name:"Undo automatic culling?"})).toBeVisible()
  await expect(t("confirm-undo")).toHaveClass(/bg-\[#C4473C\]/)
  await page.route("**"+base+"/undo-cull",route=>route.fulfill({
    status:409,json:{detail:{code:"E-CUL-BUSY",message:"Wait for the current shoot task to finish."}}
  }),{times:1})
  await t("confirm-undo").click()
  await expect(page.getByRole("dialog").getByRole("alert")).toBeVisible()
  await expect(t("cull-toast")).toBeHidden()
  await t("confirm-undo").click()
  await expect(t("cull-toast")).toHaveText("Cull changes undone.")
  await expect(t("cull-empty")).toBeVisible()
  await page.reload()
  await expect(t("cull-empty")).toBeVisible()
})

test("disabled undo explains why before a cull", async ({page})=>{
  await page.goto("/import?sample=1")
  await page.getByText("Organize only",{exact:true}).click()
  await expect(page.getByTestId("workflow-import")).toBeChecked()
  await page.getByTestId("start-import").click()
  await expect(page.getByTestId("cull-empty")).toContainText("This shoot hasn’t been culled yet.", {timeout:120000})
  await page.getByTestId("cull-more").click()
  await expect(page.getByTestId("undo-cull")).toBeDisabled()
  await expect(page.getByTestId("undo-tooltip")).toHaveText("Nothing to undo since your last import.")
})

test("undo cull preserves real RAW edits, rendered previews and manual ratings", async ({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/import?sample=1")
  await page.getByText("Review AI edits",{exact:true}).click()
  await expect(t("workflow-edit")).toBeChecked()
  await t("start-import").click()
  await expect(t("open-export")).toBeVisible({timeout:120000})
  const id=new URL(page.url()).pathname.split("/")[2]
  const base="/engine/shoots/"+id
  const {frames}=await (await page.request.get(base+"/frames")).json()
  expect(frames).toHaveLength(3)
  const first=frames[0].id
  const endpoint="/engine/frames/"+first
  const flag=await page.request.post(endpoint+"/flag",{data:{rating:4,pick:1,label:"Blue"}})
  expect(flag.ok()).toBe(true)
  const edit=await page.request.post(base+"/overrides",{data:{frame_id:first,slider:"Exposure2012",value:0.45}})
  expect(edit.ok()).toBe(true)
  async function inspect(){
    return Promise.all(frames.map(async (frame:{id:string})=>{
      const path="/engine/frames/"+frame.id
      const {prediction}=await (await page.request.get(path)).json()
      expect(prediction?.prediction_id).toBeTruthy()
      const preview=await page.request.get(path+"/render?which=after")
      expect(preview.ok()).toBe(true)
      return {prediction,bytes:await preview.body()}
    }))
  }
  const before=await inspect()
  await page.goto("/shoots/"+id+"/cull")
  await t("cull-more").click()
  await t("undo-cull").click()
  await t("confirm-undo").click()
  await expect(t("cull-empty")).toBeVisible()
  const saved=await (await page.request.get(endpoint)).json()
  expect(saved).toMatchObject({rating:4,pick:1,label:"Blue",locked_manual:1,cull_score:null})
  expect((await (await page.request.get(base)).json()).status).toBe("edited")
  const after=await inspect()
  for(const [index,frame] of after.entries()){
    expect(frame.prediction).toEqual(before[index].prediction)
    expect(frame.bytes.equals(before[index].bytes)).toBe(true)
  }
})
