import { expect, test } from "@playwright/test"

test("compare focus and survey decisions stay inside the visible set",async ({page})=>{
  test.skip(process.env.AOS_STUDIO_TEST !== "1","Requires an isolated sample library")
  const {shoots} = await (await page.request.get("/engine/shoots")).json()
  const sample = shoots.find((s:{frame_count:number;status:string})=>s.frame_count===3 && s.status==="edited")
  const path = "/shoots/"+sample.id
  const list = async()=> (await (await page.request.get("/engine"+path+"/frames")).json()).frames
  const original = await list()
  const [a,b,c] = original
  const t = (id:string)=>page.getByTestId(id)
  await page.goto(path+"/loupe/"+a.id)
  await page.getByRole("button",{name:"Compare",exact:true}).click()
  await page.locator(".compare-name").nth(1).click()
  await expect(t("loupe-filename")).toHaveText(b.filename)
  await page.keyboard.press("ArrowRight")
  await expect(t("loupe-filename")).toHaveText(b.filename)
  await page.getByRole("button",{name:"Survey",exact:true}).click()
  await expect(t("burst-survey-tile")).toHaveCount(2)
  await t("survey-winner").nth(1).click()
  await t("pick-best-reject").click()
  await expect(t("burst-survey-note")).toContainText(b.filename)
  const [first,second,third] = await list()
  expect(first.pick).toBe(-1)
  expect(second.pick).toBe(1)
  expect(third).toEqual(c)
  await t("pick-best-undo").click()
  await expect(t("burst-survey-note")).toContainText("Restored")
  const decisions = (frames:typeof original)=>frames.map(({id,pick,rating}:{id:string;pick:number;rating:number})=>({id,pick,rating}))
  expect(decisions(await list())).toEqual(decisions(original))
  await page.evaluate(({key,ids})=>sessionStorage.setItem(key,JSON.stringify(ids)),{key:"aos-select:"+sample.id,ids:[a.id,c.id]})
  const fail = "**/frames/"+c.id+"/preview?tier=full"
  await page.route(fail,route=>route.abort())
  await page.reload()
  await page.getByRole("button",{name:"Survey",exact:true}).click()
  await expect(t("survey-winner").nth(1)).toHaveAccessibleName("Keep "+c.filename)
  await expect(t("pick-best-reject")).toBeDisabled()
  await page.unroute(fail)
  await page.getByRole("button",{name:"Retry previews"}).click()
  await expect(t("pick-best-reject")).toBeEnabled()
  for(const width of [768,390,320]){
    await page.setViewportSize({width,height:844})
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }
})
