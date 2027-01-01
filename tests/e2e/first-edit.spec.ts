import { test,expect } from "@playwright/test"
import {copyFile, mkdir, readFile, readdir} from "node:fs/promises"
import {createHash} from "node:crypto"
import {join} from "node:path"

test.skip(process.env.AOS_STUDIO_TEST!=="1","Isolated catalog only")
test.skip(process.env.AOS_EXPERIMENTAL_FIRST_EDIT!=="1","Requires --experimental-first-edit")

test("compare, opt in, review, restore and hand off editable settings",async({page},info)=>{
  const original="tests/fixtures/raws/sample-shoot"
  const folder=info.outputPath("working")
  await mkdir(folder,{recursive:true})
  const names=(await readdir(original)).filter(n=>n.endsWith(".ARW"))
  const hash=async(path:string)=>createHash("sha256").update(await readFile(path)).digest("hex")
  for(const name of names) await copyFile(join(original,name),join(folder,name))
  const t=(id:string)=>page.getByTestId(id)
  const button=(name:string)=>page.getByRole("button",{name,exact:true})
  const dialog=t("starter-compare")
  const failures:string[]=[]
  page.on("pageerror",e=>failures.push(e.message))
  page.on("response",async res=>{
    if(res.url().includes("/first-edit/") && !res.ok())console.log(res.status(),(await res.text()).slice(0,300))
  })
  await page.goto("/import")
  await page.locator("#path").fill(folder)
  await t("workflow-preview").locator("..").click()
  await t("start-import").click()
  await expect(button("Choose Natural")).toBeEnabled({timeout:60000})
  const base="/engine/shoots/"+page.url().split("/shoots/")[1].split("/")[0]
  const state=async()=>await (await page.request.get(base+"/first-edit")).json()
  const before=await state()
  expect(before.batch).toBeNull()
  // The second browser may intentionally share the disposable catalog.
  const version=before.preferences.versions.length+1
  const switches:string[]=[]
  page.on("request",req=>{
    if(req.url().endsWith("/first-edit/preview"))switches.push(req.postDataJSON().style)
  })
  await dialog.getByLabel("Right look").selectOption("warm-film")
  await expect(button("Choose Warm Film")).toBeEnabled()
  expect(switches).toEqual(["warm-film"])
  await expect(dialog.locator(".starter-mat img")).toHaveCount(2)
  await page.screenshot({path:info.outputPath("looks.png")})
  await button("Neither").click()
  await expect(dialog).toHaveCount(0)
  expect((await state()).preferences).toEqual(before.preferences)
  await t("compare-starters").click()
  await button("Choose Natural").click()
  await dialog.getByRole("button",{name:"Contrast",exact:true}).click()
  await button("More").click()
  await button("Preview change").click()
  await expect(dialog.getByRole("alert")).toContainText("two different groups")
  await dialog.getByRole("button",{name:/Example 2/}).click()
  await button("More").click()
  await button("Preview change").click()
  await expect(button("Approve & save on this Mac")).toBeEnabled()
  expect((await state()).preferences).toEqual(before.preferences)
  await button("Approve & save on this Mac").click()
  await expect(dialog).toContainText("Version "+version+" saved")
  await expect(t("apply-starter")).toBeEnabled()
  await expect(dialog).toContainText("Contrast +6")
  for(const [width,height] of [[320,568],[390,844],[760,420],[1280,800]]){
    await page.setViewportSize({width,height})
    await expect(t("apply-starter")).toBeInViewport({ratio:1})
    expect(await dialog.evaluate(el=>[el,...el.querySelectorAll(".starter-body")].every(e=>e.scrollWidth<=e.clientWidth+1))).toBe(true)
  }
  await t("apply-starter").click()
  await expect(t("starter-batch")).toContainText("3 photos",{timeout:60000})
  await page.reload()
  await button("Undo batch…").click()
  await button("Undo batch").click()
  await expect(t("starter-batch")).toHaveCount(0)
  expect((await state()).batch).toBeNull()
  await page.getByText("Saved preference · v"+version+" · Reset…").click()
  await button("Reset preference").click()
  await expect.poll(async()=> (await state()).preferences.active).toBeNull()
  await t("compare-starters").click()
  await dialog.getByLabel("Preview saved preference").selectOption(String(version))
  await button("Restore version "+version).click()
  await expect(dialog).toContainText("Version "+version+" saved")
  await t("apply-starter").click()
  await expect(t("starter-batch")).toContainText("3 photos",{timeout:60000})
  const exposure=page.getByLabel("Exposure value",{exact:true})
  await exposure.fill("+0.37 EV")
  await exposure.press("Enter")
  await expect(exposure).toHaveValue("+0.37 EV")
  await expect(button("Undo batch…")).toBeEnabled()
  await button("Undo batch…").click()
  await button("Undo batch").click()
  await expect(page.getByText(/Later edits are protected/)).toBeVisible()
  await expect(exposure).toHaveValue("+0.37 EV")
  await button("Finish in Lightroom…").click()
  await expect(t("write-xmp")).toHaveText("Write 3 XMP files")
  if(await t("catalog-newer").isVisible())await t("catalog-newer").locator("input").check()
  await t("write-xmp").click()
  await expect(t("write-result")).toBeVisible()
  let manual=0
  for(const name of names){
    expect(await hash(join(folder,name))).toBe(await hash(join(original,name)))
    const xmp=await readFile(join(folder,name.replace(".ARW",".xmp")),"utf8")
    expect(xmp).toContain("crs:Exposure2012")
    if(xmp.includes('crs:Exposure2012="+0.37"'))manual++
    expect(xmp).toContain('aos:StylePreset="natural@1.0.0"')
    expect(xmp).toMatch(/crs:Contrast2012="[+]?6"/)
    expect(xmp).not.toContain("starter-preferences")
  }
  expect(manual).toEqual(1)
  expect(failures).toEqual([])
})
