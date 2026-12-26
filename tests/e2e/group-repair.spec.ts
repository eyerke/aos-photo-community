import {expect,test} from "@playwright/test"

test("group repair uses measured eyes, preserves decisions and can be undone",async({page})=>{
  const path=process.env.AOS_PUBLIC_BLINK_FIXTURE
  test.skip(!path || process.env.AOS_STUDIO_TEST!=="1","Requires a disposable public blink pair on Mac")
  const t=(id:string)=>page.getByTestId(id)
  const started=await (await page.request.post("/engine/shoots",{data:{path,workflow:"edit"}})).json()
  const job=async()=>await (await page.request.get("/engine/jobs/"+started.job_id)).json()
  await expect.poll(async()=>(await job()).status,{timeout:90000}).toBe("done")
  const shoot="/shoots/"+(await job()).result.shoot_id
  const list=async()=> (await (await page.request.get("/engine"+shoot+"/frames?review=true")).json()).frames
  const frames=await list()
  const base=frames.find((f:{filename:string})=>f.filename==="base.jpg")
  await page.goto(shoot+"/loupe/"+base.id)
  await t("fix-blink").click()
  const dialog=page.getByRole("dialog")
  await expect(dialog).toContainText("donor.jpg")
  await expect(dialog.getByRole("button",{name:/repair/i})).toBeEnabled()
  await page.screenshot({animations:"disabled",path:test.info().outputPath("pair.png")})
  await dialog.getByRole("button",{name:/repair/i}).click()
  await expect(t("undo-blink")).toBeVisible({timeout:30000})
  await page.reload()
  await t("undo-blink").click()
  await expect(t("fix-blink")).toBeVisible()
  const decisions=(rows:typeof frames)=>rows.map((f:{id:string;pick:number;rating:number})=>[f.id,f.pick,f.rating])
  expect(decisions(await list())).toEqual(decisions(frames))
})
