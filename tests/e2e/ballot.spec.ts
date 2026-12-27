import {expect,test} from "@playwright/test"
import {readFileSync, writeFileSync, mkdirSync} from "node:fs"
import {pathToFileURL} from "node:url"

// Synthetic frames only. Never add test votes to a real photographer session.
test("independent review preserves partial votes and isolates shoots",async({page},info)=>{
  const dir=info.outputPath("ballot")
  mkdirSync(dir,{recursive:true})
  const html=readFileSync("scripts/label-culling.html","utf8")
    .replace("__SESSION__","synthetic").replace("__EXT__","svg").replace("__NAV__","[[1,1],[1,2],[1,2],[2,3]]")
  writeFileSync(dir+"/index.html",html)
  for(let n=1;n<=4;n++){
    const image='<svg xmlns="http://www.w3.org/2000/svg" width="2400" height="1600"><text x="20" y="40">'+n+'</text></svg>'
    writeFileSync(dir+"/"+n+".svg",image)
    writeFileSync(dir+"/"+n+"-thumb.jpg",image)
  }
  const at=async(n:number)=>{
    await expect(page.locator("#title")).toHaveText("Photo "+n)
    await expect(page.locator("#zoom")).toBeEnabled()
  }
  const press=(key:string)=>page.keyboard.press(key)
  const save=async()=>{
    const download=page.waitForEvent("download")
    await page.locator("#save").click()
    return JSON.parse(readFileSync((await (await download).path())!,"utf8"))
  }
  const resume=(data:unknown)=>page.locator("#file").setInputFiles({
    name:"answers.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(data))
  })
  await page.goto(pathToFileURL(dir+"/index.html").href)
  await at(1)
  await page.locator("#moment").fill("Ceremony")
  await press("Enter")
  await press("o")
  const partial=await save()
  expect(partial.labels).toEqual({"1":{moment:"Ceremony",eyes:"clear"}})
  await press("1")
  await at(2)
  await press("c")
  await at(2)
  await expect(page.locator("#other img")).toHaveAttribute("alt","Photo 3")
  await press("z")
  await expect(page.locator("img.full")).toHaveCount(2)
  await press("Escape")
  await page.locator("#swap").click()
  await at(3)
  await press("u")
  await press("3")
  await at(4)
  await expect(page.locator("#compare")).toBeDisabled()
  await expect(page.locator("#rail button")).toHaveCount(1)
  await press("Control+z")
  await at(3)
  await expect(page.locator("#label [aria-pressed=true]")).toHaveCount(0)
  await resume({...partial,session:"wrong"})
  await expect(page.locator("#note")).toContainText("unchanged")
  await resume({...partial,labels:{"1":{label:"invalid"}}})
  await expect(page.locator("#progress")).toHaveText("1 of 4 done")
  page.once("dialog",d=>d.accept())
  await resume(partial)
  await at(1)
  await expect(page.locator("#moment")).toHaveValue("Ceremony")
  await press("1")
  await at(2)
  await page.locator("#reuse").click()
  await expect(page.locator("#moment")).toHaveValue("Ceremony")
  for(const [n,keys] of [[2,"b3"],[3,"o2"],[4,"u1"]] as const){
    await at(n)
    for(const key of keys)await press(key)
  }
  await expect(page.locator("#progress")).toHaveText("4 of 4 done")
  const result=await save()
  expect(result.labels["2"]).toEqual({label:"reject",eyes:"blink",moment:"Ceremony"})
  expect(result.labels["4"]).toEqual({label:"must",eyes:"unknown"})
  // A usable frame from another shoot cannot cover this required moment.
  await page.locator("#moment").fill("Ceremony")
  await press("Enter")
  await press("3")
  await expect(page.locator("#note")).toContainText("Every photo")
  await page.locator("#missing").click()
  await at(4)
  await press("1")
  await expect(page.locator("#note")).toContainText("All photos reviewed")
  await page.setViewportSize({width:320,height:844})
  expect(await page.evaluate(()=>document.body.scrollWidth)).toBeLessThanOrEqual(320)
})
