import { expect, test } from "@playwright/test"

// Exercise the UI state machine without any private profiles, RAWs or delivery votes.
test("review decisions, undo, filters, stale saves and profile rollback", async ({page}) => {
  await page.setViewportSize({width:1100,height:720})
  const photos = Array.from({length:4}, (_,i) => ({
    name:"Test"+i+".ARW", raw:"raw"+i, vote:"", exposure:0, temperature:5600, reasons:[],
    priority:i < 2 ? "First" : "Routine",
  }))
  let revision = 1, current = "Portrait 204", previous = "Portrait 203"
  const score = () => {
    const count = (value:string) => photos.filter(p => p.vote === value).length
    const kept=count("keep"), adjusted=count("adjust"), skipped=count("skip")
    return {reviewed:kept+adjusted+skipped, kept, adjusted, skipped, untouched_fraction:kept+adjusted ? kept/(kept+adjusted) : null}
  }
  const batch = {name:"Trial", id:"sample", total:photos.length, profile:current, cover:photos[0].raw}
  let exported = false
  await page.route(/\/engine\/portraits(\/|$)/, async route => {
    const url = new URL(route.request().url()).pathname.split("/portraits")[1]
    if (url === "/available") return route.fulfill({json:{available:true}})
    if (!url) return route.fulfill({json:{
      profiles:[current,previous].map(name => ({name,...score()})), current,previous, batches:[{...batch,...score()}],unavailable:[],
    }})
    if (url.includes("/photo/")) return route.fulfill({contentType:"image/svg+xml",
      body:'<svg xmlns="http://www.w3.org/2000/svg" width="400" height="600"><rect width="400" height="600" fill="#123"/></svg>'})
    if (url === "/sample") return route.fulfill({json:{...batch,...score(),revision:String(revision),records:photos,linked:true}})
    const data = route.request().postDataJSON()
    if (url === "/select") {
      previous=current
      current=data.name
      return route.fulfill({json:{current,previous}})
    }
    if (data.revision !== String(revision)) return route.fulfill({status:409,json:{detail:"Review changed"}})
    if (url === "/sample/approved") {
      exported=true
      return route.fulfill({json:{count:score().kept,opened:true}})
    }
    if (url !== "/sample/decision") return route.abort()
    photos.find(r => r.raw === data.raw)!.vote=data.vote
    return route.fulfill({json:{revision:String(++revision),...score()}})
  })
  const button=(name:string)=>page.getByRole("button",{name,exact:true})
  const meter=page.locator(".pr-score strong")
  const ready=async()=>expect(button("Approve")).toBeEnabled()
  const key=(key:string)=>page.keyboard.press(key)
  await page.goto("/review")
  await page.locator(".pr-versions button").filter({hasText:"203"}).first().click()
  await expect(button("Return to Portrait 204")).toBeVisible()
  await page.locator(".pr-batch").click()
  await ready()
  await expect(page.locator(".pr-identity")).toContainText("Portrait 204")
  await expect(meter).toHaveText("—")
  await key("s")
  await expect(page.locator(".pr-progress")).toContainText("1 of 4")
  await expect(meter).toHaveText("—")
  await ready()
  await key("a")
  await expect(meter).toHaveText("100%")
  await ready()
  await key("n")
  await expect(meter).toHaveText("50%")
  await key("Meta+z")
  await expect(meter).toHaveText("100%")
  await ready()
  await key("c")
  await expect(page.locator(".pr-before img")).toBeVisible()
  await button("RAW").click()
  await expect(button("Approve")).toBeDisabled()
  await button("Edited").click()
  await key("j")
  await page.keyboard.type("test2")
  await key("Enter")
  await ready()
  await expect(page.locator(".pr-info h3")).toHaveText("Test2.ARW")
  await key("a")
  await expect(page.locator(".pr-score")).toContainText("2 of 2 rated")
  await page.reload()
  await expect(page.locator(".pr-info h3")).toHaveText("Test3.ARW")
  await ready()
  await key("n")
  await expect(page.getByText("Review complete")).toBeVisible()
  await expect(meter).toHaveText("66.7%")
  await page.locator(".pr-filter button").filter({hasText:"Approved"}).click()
  await ready()
  await button("Save 2 approved XMPs").click()
  await expect(page.getByText("Opened in Finder")).toBeVisible()
  expect(exported).toBe(true)
  await button("Clear decision").click()
  await expect(meter).toHaveText("50%")
  await ready()
  revision++
  await button("Needs work").click()
  await expect(page.getByRole("alert")).toContainText("Review changed")
  await expect(meter).toHaveText("50%")
  await button("Reload").click()
  await ready()
  await page.getByRole("link",{name:"Back to Review"}).click()
  await button("Return to Portrait 204").click()
  await expect(button("Return to Portrait 203")).toBeVisible()
  expect(current).toBe("Portrait 204")
})

test("Finish in Lightroom exports the entire batch with no approvals and restores after reload", async ({page}) => {
  await page.setViewportSize({width: 1060,height:680})
  let receipt:Record<string,unknown> | null=null
  let changes=0, asks=0, progress=0
  const photos=Array.from({length:3},(_,i)=>({
    name:"Frame"+i+".ARW",raw:"photo"+i,priority:"Routine",vote:i===1?"skip":"",
    reasons:[],exposure:0,temperature:5500,time:null,
  }))
  const b=(name:string)=>page.getByRole("button",{name,exact:true})
  await page.route("**/engine/portraits/**",route=>{
    const url=new URL(route.request().url()).pathname
    if(url.endsWith("/available"))return route.fulfill({json:{available:true}})
    if(url.includes("/photo/"))return route.fulfill({contentType:"image/svg+xml",
      body:'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="430"/>'})
    if(url.endsWith("/lightroom")){
      const body=route.request().postDataJSON()
      expect(body.revision).toBe("v1")
      expect(Object.keys(body).every(k=>["revision","confirm","restore"].includes(k))).toBeTruthy()
      asks++
      return route.fulfill({json:{job_id:body.restore?"restore":body.confirm?"confirmed":"all"}})
    }
    if(url.endsWith("/decision"))changes++
    return route.fulfill({json:{name:"Sample batch",profile:"Portrait 204",reviewed:1,kept:0,adjusted:0,
      skipped:1,untouched_fraction:null,revision:"v1",records:photos,linked:true,lightroom:receipt}})
  })
  await page.route(/\/engine\/jobs\/(all|restore|confirmed)$/,route=>{
    const id=route.request().url().split("/").pop()
    if(progress++===0)return route.fulfill({json:{status:"running",progress:.4,message:"Checking RAW 2 of 3"}})
    if(id==="all" && asks>2)return route.fulfill({json:{status:"done",result:{state:"confirm",conflicts:1,token:"verified",total:3}}})
    receipt=id==="restore"?null:{id:"signed",state:"ready",total:3,backed:2,unchanged:0}
    return route.fulfill({json:{status:"done",result:receipt??{state:"restored"}}})
  })
  await page.goto("/review/sample")
  await b("Skipped 1").click()
  const start=b("Finish in Lightroom")
  await expect(start).toBeInViewport()
  await expect(page.getByText("All 3 photos · XMPs beside RAWs")).toBeVisible()
  await start.click()
  await expect(page.getByText("Checking RAW 2 of 3")).toBeVisible()
  await expect(page.getByText("3 ready for Lightroom")).toBeVisible()
  expect(asks).toBe(1)
  await page.reload()
  await expect(b("View backup")).toBeVisible()
  await page.getByText("Already imported?").click()
  await expect(page.getByText(/Read Metadata from File/)).toBeVisible()
  await b("Restore…").click()
  await b("Cancel").click()
  expect(asks).toBe(1)
  await b("Restore…").click()
  await b("Restore previous XMPs").click()
  await expect(start).toBeVisible()
  await start.click()
  await expect(page.getByText("1 photo has existing edits")).toBeVisible()
  await b("Back up and replace").click()
  await expect(b("Show RAWs in Finder")).toBeVisible()
  expect(changes).toBe(0)
  expect(asks).toBe(4)
  await expect(page.locator(".pr-score strong")).toHaveText("—")
})

test("scene review protects votes, saves only the previewed subset and compares returns",async({page})=>{
  await page.setViewportSize({width:1100,height:720})
  const records=["a","b","c"].map((raw,i)=>({raw,name:raw+".ARW",vote:i===2?"keep":"",
    camera:"Sony",scene:"ambient",priority:"Routine",time:"2026-07-07T14:12:00",
    exposure:0,temperature:5200,reasons:[]}))
  const edits={a:{Exposure2012:.05},b:{Exposure2012:.04}}
  let saved:unknown, votes=0
  const offer={field:"Exposure2012",camera:"Sony",scene:"ambient",change:.15,trained:6,held:2,improved:2,input:"XMP",before:.3,after:.15}
  const btn=(name:string)=>page.getByRole("button",{name,exact:true})
  await page.route("**/engine/jobs/return",r=>r.fulfill({json:{status:"done",result:{
    total:3,skipped:0,changed:[{raw:"a",values:{Exposure2012:.3}}],offers:[offer],input:"XMP"}}}))
  await page.route("**/engine/portraits/**",route=>{
    const url=new URL(route.request().url()).pathname
    const ok=(json:unknown)=>route.fulfill({json})
    if(url.endsWith("/available"))return ok({available:true})
    if(url.includes("/photo/")||url.endsWith("/tile"))return route.fulfill({contentType:"image/svg+xml",
      body:'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="430"/>'})
    if(url.endsWith("/measure"))return ok({boxes:[]})
    if(url.endsWith("/scenes"))return ok({groups:[["a","b","c"]],revision:"rev",lessons:[],exported:true})
    if(url.endsWith("/render"))return ok({image:"UklGRiIAAABXRUJQVlA4IBYAAAAwAQCdASoBAAEADsD+JaQAA3AAAAAA"})
    if(url.endsWith("/match"))return ok({token:"proposed",edits})
    if(url.endsWith("/feedback"))return ok({job_id:"return"})
    if(url.endsWith("/trial"))return ok({...offer,id:"trial"})
    if(url.endsWith("/save")){saved=route.request().postDataJSON();return ok({key:"copy",changed:1})}
    if(url.endsWith("/decision"))votes++
    return ok({profile:"Portrait 204",name:"Test",linked:true,kept:1,adjusted:0,skipped:0,
      reviewed:1,untouched_fraction:1,revision:"rev",records,parent:url.endsWith("/copy")?"sample":undefined})
  })
  await page.goto("/review/sample")
  await btn("Scenes").click()
  await btn("Lightroom").click()
  await btn("Compare edits").click()
  await expect(page.getByText(/1 changed · 2 with no detected change/)).toBeVisible()
  await btn("Save to try in Edit one").click()
  await expect(btn("Available in Edit one")).toBeVisible()
  await btn("Edit one").click()
  const trial=btn("Try Exposure +0.15 EV")
  await expect(trial).toBeHidden()
  await page.getByText("From your Lightroom edits").click()
  await expect(page.getByText("XMP · Closer in 2 of 2 scenes")).toBeVisible()
  const exposure=page.getByRole("slider",{name:"Exposure",exact:true})
  expect((await exposure.boundingBox())!.width).toBeGreaterThan(150)
  await trial.click()
  await expect(exposure).toHaveValue("0.15")
  await btn("Undo Exposure +0.15 EV").click()
  await expect(exposure).toHaveValue("0")
  await expect(btn("Preview matches")).toBeDisabled()
  await page.keyboard.press("a")
  await page.keyboard.press("c")
  await expect(btn("Compare")).toHaveAttribute("aria-pressed","true")
  await page.keyboard.press("c")
  await page.getByRole("slider",{name:"Exposure",exact:true}).press("ArrowRight")
  await expect(btn("Preview matches")).toBeEnabled()
  await btn("Preview matches").click()
  await expect(page.locator(".sc-choices button").last()).toBeDisabled()
  await btn("Only this photo").click()
  // The floating assistant must leave the whole button clickable, including at minimum Mac width.
  const save=btn("Save 1 change")
  await expect(save).toBeEnabled()
  const rect=(await save.boundingBox())!
  const launcher=(await btn("Ask Studio").boundingBox())!
  expect(launcher.y+launcher.height).toBeLessThan(rect.y)
  await save.click({timeout:5000})
  await expect(page).toHaveURL(/review\/copy/)
  expect(saved).toEqual({token:"proposed",selected:["a"],revision:"rev"})
  await page.getByRole("link",{name:"Previous version"}).click()
  await expect(page).toHaveURL(/review\/sample/)
  expect(votes).toEqual(0)
})
