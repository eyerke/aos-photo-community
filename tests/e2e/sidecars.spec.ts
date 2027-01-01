import { test, expect } from "@playwright/test"

test.skip(process.env.AOS_STUDIO_TEST!=="1","Requires an isolated sample library")
let sampleId:string
test.beforeAll(async ({request})=>{
  const {path,exists}=await (await request.get("/engine/fixtures/sample-shoot")).json()
  expect(exists).toBe(true)
  const job=await (await request.post("/engine/shoots",{data:{path,workflow:"edit",name:"Sidecar QA "+Date.now()}})).json()
  expect(job.job_id).toBeTruthy()
  await expect.poll(async ()=>{
    const info=await (await request.get("/engine/jobs/"+job.job_id)).json()
    sampleId=info.result?.shoot_id
    return info.status
  },{timeout:120000}).toBe("done")
  expect(sampleId).toBeTruthy()
})

test("review selection, stage sidecars, retry only failed photos and recheck destination",async ({page})=>{
  const base="/shoots/"+sampleId
  const {items}=await (await page.request.post("/engine"+base+"/write-plan")).json()
  const t=(id:string)=>page.getByTestId(id)
  // The toolbar changes width when the review list and current edit arrive.
  // Don't offer a moving target while the selection is unresolved.
  let release!:()=>void
  const gate=new Promise<void>(resolve=>{release=resolve})
  await page.route("**/engine"+base+"/frames?review=true",async route=>{
    await gate
    await route.continue()
  },{times:1})
  try {
    await page.goto(base+"/edit/"+items[0].id)
    await expect(page.getByLabel("More edit actions")).toBeDisabled()
  } finally { release() }
  await page.getByLabel("More edit actions").click()
  await t("lightroom-review").click()
  await expect(t("write-xmp")).toHaveText("Write 1 XMP file")
  await page.getByText("Select all",{exact:true}).click()
  await t("reveal-backups").click()
  await expect(t("backup-path")).not.toHaveText("")
  await t("reveal-backups").click()
  await page.getByText("IPTC metadata").click()
  await page.getByLabel("Creator",{exact:true}).fill("Draft")
  await page.getByRole("button",{name:"Clear fields"}).click()
  await expect(page.getByLabel("Creator",{exact:true})).toHaveValue("")
  await page.getByLabel("Caption",{exact:true}).fill("Boda & Niños")
  await page.getByLabel("Keywords",{exact:true}).fill("Family, Group")
  for(const [width,height] of [[320,568],[390,844],[740,390],[1280,820]]){
    await page.setViewportSize({width,height})
    expect(await t("write-page").evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
  }
  await page.getByText("IPTC metadata").click()
  await page.getByLabel("Find photo").fill(items[1].filename)
  await expect(t("xmp-files").locator("label")).toHaveCount(1)
  await page.getByLabel("Find photo").clear()
  const calls:string[][]=[]
  await page.route("**/shoots/*/write-xmp",async route=>{
    const body=route.request().postDataJSON()
    expect(body.beside).toBe(false)
    expect(body.metadata).toEqual({caption:"Boda & Niños",keywords:"Family, Group"})
    calls.push(body.frame_ids)
    if(calls.length!==1) return route.continue()
    const frame_ids=body.frame_ids.slice(1)
    expect(Object.keys(body.revisions)).toEqual(body.frame_ids)
    const revisions=Object.fromEntries(frame_ids.map((id:string)=>[id,body.revisions[id]]))
    expect(Object.keys(body.edit_revisions)).toEqual(body.frame_ids)
    const edit_revisions=Object.fromEntries(frame_ids.map((id:string)=>[id,body.edit_revisions[id]]))
    const response=await route.fetch({data:{...body,frame_ids,revisions,edit_revisions}})
    const result=await response.json()
    result.failures=[{frame_id:items[0].id,error:"Temporarily unavailable"}]
    await route.fulfill({json:result})
  })
  await t("write-xmp").dblclick()
  await expect(t("write-result")).toContainText("1 failed")
  await expect(t("xmp-files").locator("label")).toHaveCount(1)
  await t("retry-failed").click()
  await expect(t("write-result")).toContainText("IPTC · ")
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
  await page.goto("/shoots/"+sampleId+"/edit?review=1")
  const proof=page.getByTestId("proof-sheet")
  await expect(proof.getByRole("checkbox").first()).toBeVisible()
  const available=proof.locator('input[type="checkbox"]:enabled')
  await available.first().check()
  const amount=await available.evaluateAll(items=>items.filter(el=>(el as HTMLInputElement).checked).length)
  await page.getByTestId("proof-sidecars").click()
  await expect(page.getByTestId("xmp-files").locator("input:checked")).toHaveCount(amount)
})

test("catalog inspection stays separate from local training",async ({page})=>{
  let starts=0
  await page.route("**/personal-style/train",route=>{
    starts++
    return route.fulfill({json:{job_id:"profile-check"}})
  })
  await page.route("**/jobs/profile-check",route=>route.fulfill({json:{status:"error",error:"Too few edited pairs"}}))
  await page.goto("/onboarding")
  for(const width of [390,1100,1440]){
    await page.setViewportSize({width,height:width===1100?720:850})
    await expect(page.getByTestId("personal-profile-status")).toContainText("Studio—Y default")
    expect(await page.getByTestId("onboarding").evaluate(node=>node.scrollWidth<=node.clientWidth+1)).toBe(true)
    await page.screenshot({path:test.info().outputPath("profile-"+width+".png")})
  }
  await page.getByText("My edits are only in Lightroom Classic").click()
  await expect(page.getByText(/Save Metadata to File/)).toBeVisible()
  await page.screenshot({path:test.info().outputPath("style.png")})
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

test("IPTC only reviews the current selection before staging metadata",async ({page})=>{
  const calls:string[]=[]
  page.on("request",r=>{
    if(r.url().endsWith("/write-xmp")) calls.push("full")
    if(r.url().endsWith("/write-iptc")) calls.push(r.postDataJSON().action)
  })
  await page.goto("/shoots/"+sampleId+"/write")
  await page.getByRole("button",{name:"IPTC only"}).click()
  const button=page.getByTestId("write-xmp")
  await expect(button).toBeDisabled()
  await page.getByLabel("Caption",{exact:true}).fill("Public sample")
  await button.click()
  await expect(button).toHaveText(/Apply to/)
  await page.getByLabel("City",{exact:true}).fill("Montréal")
  await expect(button).toHaveText("Preview changes")
  await button.click()
  await expect(button).toHaveText(/Apply to/)
  await page.getByTestId("xmp-files").locator("input").first().uncheck()
  await expect(button).toHaveText("Preview changes")
  await button.click()
  await expect(button).toHaveText(/Apply to/)
  for(const width of [320,390,1100]){
    await page.setViewportSize({width,height:840})
    expect(await page.getByTestId("write-page").evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
  }
  const confirm=page.getByTestId("catalog-newer").locator("input")
  if(await confirm.isVisible()) await confirm.click()
  await button.click()
  await expect(page.getByTestId("write-result")).toContainText("IPTC only")
  expect(calls).toEqual(["preview","preview","preview","apply"])
})

test("IPTC conflict rechecks only failed photos and requires a fresh approval",async ({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  const calls:string[]=[]
  let failed=""
  await page.route("**/shoots/*/write-iptc",async route=>{
    const body=route.request().postDataJSON()
    calls.push(body.action)
    if(calls.length===2){
      failed=body.frame_ids[0]
      body.tokens[failed]="outdated"
      return route.continue({postData:JSON.stringify(body)})
    }
    if(calls.length>2){
      expect(body.frame_ids).toEqual([failed])
      expect(body.metadata).toEqual({city:"Lyon"})
      if(body.action==="preview") expect(body.tokens).toBeUndefined()
      else expect(Object.keys(body.tokens)).toEqual([failed])
    }
    await route.continue()
  })
  await page.goto("/shoots/"+sampleId+"/write")
  await page.getByRole("button",{name:"IPTC only"}).click()
  await page.getByLabel("City",{exact:true}).fill("Lyon")
  await t("write-xmp").click()
  await expect(t("write-xmp")).toHaveText(/Apply to/)
  const confirm=page.getByTestId("catalog-newer").locator("input")
  if(await confirm.isVisible()) await confirm.click()
  await t("write-xmp").click()
  await expect(t("write-result")).toContainText("1 failed")
  await t("recheck-iptc").click()
  await expect(t("write-xmp")).toHaveText("Apply to 1 photo")
  await expect(page.getByLabel("City",{exact:true})).toHaveValue("Lyon")
  expect(calls).toEqual(["preview","apply","preview"])
  if(await confirm.isVisible()){
    await expect(t("write-xmp")).toBeDisabled()
    await confirm.click()
  }
  await t("write-xmp").click()
  await expect(t("write-result")).toContainText("1 of 1 written")
  expect(calls).toEqual(["preview","apply","preview","apply"])
})

test("staged replacement needs fresh approval while retaining scope and IPTC",async ({page})=>{
  const base="/shoots/"+sampleId
  const t=(id:string)=>page.getByTestId(id)
  const {items}=await (await page.request.post("/engine"+base+"/write-plan")).json()
  const target=items[0]
  await page.goto(base+"/edit/"+target.id)
  await page.getByLabel("More edit actions").click()
  await t("lightroom-review").click()
  await expect(t("write-xmp")).toHaveText("Write 1 XMP file")
  await page.getByText("IPTC metadata").click()
  await page.getByLabel("Caption",{exact:true}).fill("Keep this draft")
  const approval=t("catalog-newer").locator("input")
  if(target.staged_existing) await approval.check()
  const result=await (await page.request.post("/engine"+base+"/write-xmp",{data:{
    frame_ids:[target.id],beside:false,metadata:{city:"Lisbon"},
    revisions:{[target.id]:target.staged_revision},
  }})).json()
  expect(result.files_updated).toBe(1)
  const submitted:string[][]=[]
  page.on("request",r=>{if(r.url().endsWith("/write-xmp")) submitted.push(r.postDataJSON().frame_ids)})
  await t("write-xmp").click()
  await expect(t("write-error")).toContainText("destination changed")
  await expect(t("xmp-files").getByText("Changed since review")).toHaveCount(1)
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(1)
  await expect(page.getByRole("textbox",{name:"Caption",exact:true})).toHaveValue("Keep this draft")
  await expect(approval).not.toBeChecked()
  await expect(t("write-xmp")).toBeDisabled()
  expect(submitted).toEqual([])
  await approval.check()
  await t("write-xmp").click()
  await expect(t("write-result")).toContainText("1 of 1 written")
  expect(submitted).toEqual([[target.id]])
})

test("skip existing respects the selected subset on narrow screens",async ({page})=>{
  const base="/shoots/"+sampleId
  const t=(id:string)=>page.getByTestId(id)
  await page.route("**/shoots/*/write-plan",async route=>{
    const plan=await (await route.fetch()).json()
    plan.items.forEach((item:{staged_existing:boolean},i:number)=>{item.staged_existing=i===0})
    await route.fulfill({json:plan})
  })
  await page.setViewportSize({width:320,height:640})
  await page.goto(base+"/write")
  const boxes=t("xmp-files").locator("input")
  await boxes.nth(2).uncheck()
  await expect(t("write-xmp")).toBeDisabled()
  expect(await t("write-page").evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
  await page.getByRole("button",{name:"Skip existing (1)"}).click()
  await expect(boxes.nth(0)).not.toBeChecked()
  await expect(boxes.nth(1)).toBeChecked()
  await expect(boxes.nth(2)).not.toBeChecked()
  await expect(t("write-xmp")).toBeEnabled()
  await expect(t("write-xmp")).toHaveText("Write 1 XMP file")
})

test("Lightroom check flags differing files and rechecks a changed catalog without widening the selection", async ({page})=>{
  const base="/shoots/"+sampleId
  const t=(id:string)=>page.getByTestId(id)
  const checks:string[][]=[]
  let written:string[]=[]
  let generation=0
  await page.route("**/shoots/*/write-plan",async route=>{
    const plan=await (await route.fetch()).json()
    plan.items.forEach((item:{existing:boolean;revision:string})=>{
      item.existing=true
      item.revision="xmp-"+generation
    })
    await route.fulfill({json:plan})
  })
  await page.route("**/shoots/*/check-catalog",async route=>{
    const body=route.request().postDataJSON()
    expect(body.path).toBe("/tmp/Mock catalog.lrcat")
    const ids=Object.keys(body.revisions)
    expect(Object.values(body.revisions)).toEqual(ids.map(()=>"xmp-"+generation))
    checks.push(ids)
    await route.fulfill({json:{revision:"review-"+checks.length,
      comparisons:{[ids[1]]:{Rating:[5,4],Exposure:[1,0.5],Pick:[1,0],"Crop Left":[.125,.075],Angle:[-.2,0],"Curve shadows":[-14,0],"Midtone split":[53,50],"Shadow hue":[214,0],"Grain amount":[13,0],"Vignette amount":[-18,0]}},issues:Object.fromEntries(
      ids.map((id,i)=>[id,i===1?["Rating","Exposure","Pick","Crop Left","Angle","Curve shadows","Midtone split","Shadow hue","Grain amount","Vignette amount","Camera profile","Local edits need review"]:[]]))}})
  })
  await page.route("**/shoots/*/write-xmp",async route=>{
    const body=route.request().postDataJSON()
    expect(body.catalog_check).toEqual({path:"/tmp/Mock catalog.lrcat",revision:"review-1"})
    written=body.frame_ids
    await route.fulfill({status:409,json:{detail:"The catalog changed. Check it again before writing."}})
  })
  await page.goto(base+"/write")
  await page.getByText("Beside originals").click()
  await page.getByText("Lightroom catalog",{exact:false}).click()
  await page.getByLabel("Catalog path").fill("/tmp/Mock catalog.lrcat")
  await expect(t("write-xmp")).toBeDisabled()
  await page.getByRole("button",{name:"Check selected photos"}).click()
  await expect(t("xmp-files")).toContainText("12 catalog differences · Camera profile · Local edits need review")
  await expect(t("write-xmp")).toBeDisabled()
  const comparison=page.getByRole("table",{name:"Differences before writing"})
  await expect(comparison.getByRole("columnheader")).toHaveText(["Field","Lightroom","XMP"])
  await expect(comparison.getByRole("cell")).toHaveCount(8)
  const expand=page.getByRole("button",{name:"Show all 10 fields"})
  await expand.click()
  await expect(comparison.getByRole("cell")).toHaveText(["5","4","1","0.5","Flagged","Unflagged","12.5%","7.5%","-0.2°","0°","-14","0","53%","50%","214°","0°","13","0","-18","0"])
  await comparison.getByText("214°").click()
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(3)
  for(const width of [320,740,1280]){
    await page.setViewportSize({width,height:800})
    expect(await comparison.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
  }
  await page.getByRole("button",{name:"Show fewer fields"}).click()
  await expect(expand).toHaveAttribute("aria-expanded","false")
  await expect(page.getByText(/Masks or retouching detected/)).toBeVisible()
  await page.getByRole("button",{name:"Review differences (1)"}).click()
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(1)
  await expect(page.getByRole("button",{name:"Clear all"})).toHaveCount(0)
  await expect(t("write-xmp")).toBeDisabled()
  await page.getByRole("button",{name:"Show all photos"}).click()
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(3)
  await page.getByRole("button",{name:"Review differences (1)"}).click()
  await page.getByRole("button",{name:"Keep checked matches only"}).click()
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(2)
  await t("catalog-newer").locator("input").check()
  await t("write-xmp").click()
  await expect(t("write-error")).toContainText("catalog changed")
  expect(written).toEqual([checks[0][0],checks[0][2]])
  generation++
  await expect(t("write-xmp")).toBeDisabled()
  await page.getByRole("button",{name:"Check selected photos"}).click()
  await expect(t("xmp-files")).toContainText("12 catalog differences · Camera profile · Local edits need review")
  expect(checks[1]).toEqual(written)
  await page.getByText("Staging folder",{exact:true}).click()
  await expect(page.getByLabel("Catalog path")).toHaveCount(0)
})

test("direct training reserves one folder and lets the photographer activate a profile",async({page})=>{
  const path=process.env.AOS_TRAINING_TEST_CATALOG
  test.skip(!path || process.env.AOS_STUDIO_TEST!=="1","Disposable local catalog required")
  const t=(id:string)=>page.getByTestId(id)
  await page.goto("/onboarding")
  await t("catalog-path").fill(path!)
  await page.getByText("Review training photos",{exact:true}).click()
  await page.getByLabel("Validation folder").selectOption({index:2})
  await expect(page.getByText(/9 training candidates/)).toBeVisible()
  await page.getByRole("checkbox",{name:/Use these photos/}).check()
  await page.getByRole("button",{name:"Train from catalog"}).click()
  await expect(page.getByText("Personal profile · 8 training photos")).toBeVisible({timeout:45000})
  await page.getByText("Personal profile · 8 training photos").click()
  await expect(page.getByText(/Mean absolute error on 1 held-out/)).toBeVisible()
  await page.screenshot({path:test.info().outputPath("trained.png")})
  await t("use-personal-profile").click()
  await expect(t("personal-profile-status")).toContainText("Personal")
  await page.reload()
  await expect(t("personal-profile-status")).toContainText("Personal")
  await t("catalog-path").fill(path!)
  await page.getByText("Review training photos",{exact:true}).click()
  await page.getByRole("checkbox",{name:/Train a new version/}).check()
  await page.getByRole("button",{name:"Train from catalog"}).click()
  await expect(t("personal-profile-status")).toContainText("Previous personal",{timeout:45000})
  await t("use-personal-profile").click()
  await expect(t("personal-profile-status")).toContainText("Latest personal")
  await page.getByText("Previous · 8 training photos").click()
  await page.screenshot({path:test.info().outputPath("versions.png")})
  await t("use-previous-profile").click()
  await page.reload()
  await expect(t("personal-profile-status")).toContainText("Previous personal")
  await t("use-shipped-profile").click()
  await expect(t("personal-profile-status")).toContainText("Studio—Y default")
  const profile=await (await page.request.get("/engine/personal-style")).json()
  await page.goto("/import?sample=1")
  await expect(t("import-contact").locator("img")).toHaveCount(3)
  await t("start-import").click()
  await expect(t("cull-tile")).toHaveCount(3,{timeout:60000})
  const shoot=new URL(page.url()).pathname.split("/cull")[0]
  const {frames}=await (await page.request.get("/engine"+shoot+"/frames")).json()
  const detail=async(id:string)=>(await page.request.get("/engine/frames/"+id)).json()
  const untouched=(await detail(frames[1].id)).prediction
  await page.goto(shoot+"/edit/"+frames[0].id)
  await page.getByLabel("Editing profile").selectOption(profile.previous.version)
  await expect(page.getByLabel("AI edit scope")).toHaveValue("photo")
  await t("run-edit").click()
  await expect.poll(async()=>(await detail(frames[0].id)).prediction?.model_version,{timeout:30000}).toBe(profile.previous.version)
  expect((await detail(frames[1].id)).prediction).toEqual(untouched)
  expect((await (await page.request.get("/engine/personal-style")).json()).active).toBe("shipped")
  await expect(t("run-edit")).toBeEnabled()
  await expect(page.locator('.filmstrip-slot [data-thumb-status="ready"]')).toHaveCount(3)
  await page.getByTitle("Go to AI look and batch settings").click()
  await page.getByLabel("AI edit scope").selectOption("unedited")
  await expect(t("run-edit")).toHaveText("Edit 2 photos")
  await page.screenshot({path:test.info().outputPath("trial.png")})
  const saved=(await detail(frames[0].id)).prediction.prediction_id
  await t("run-edit").click()
  await expect(t("run-edit")).toHaveText("No photos to edit",{timeout:30000})
  expect((await detail(frames[0].id)).prediction.prediction_id).toBe(saved)
  expect((await detail(frames[2].id)).prediction.model_version).toBe(profile.previous.version)
})

test("rename review updates an isolated folder and restores the names",async({page})=>{
  const path=process.env.AOS_RENAME_TEST_DIR
  test.skip(!path || process.env.AOS_STUDIO_TEST!=="1","Disposable rename folder required")
  const job=await(await page.request.post("/engine/shoots",{data:{path,workflow:"import"}})).json()
  let sid=""
  await expect.poll(async()=>{
    const info=await(await page.request.get("/engine/jobs/"+job.job_id)).json()
    sid=info.shoot_id
    return info.status
  },{timeout:60000}).toBe("done")
  const t=(id:string)=>page.getByTestId(id)
  const frames=async()=> (await(await page.request.get("/engine/shoots/"+sid+"/frames")).json()).frames.map(f=>f.filename)
  const before=await frames()
  await page.goto("/shoots/"+sid+"/cull")
  async function open(){
    await t("cull-more").click()
    await page.getByRole("button",{name:"Rename originals…"}).click()
  }
  await open()
  const dialog=t("rename-originals")
  await dialog.getByLabel("Name",{exact:true}).fill("Ceremony")
  await dialog.getByText("Preview names").click()
  await expect(dialog.getByRole("checkbox")).toBeVisible({timeout:5000})
  await dialog.getByRole("checkbox").check()
  await page.screenshot({path:test.info().outputPath("rename.png")})
  await dialog.getByRole("button",{name:"Rename originals",exact:true}).click()
  await expect(dialog).toBeHidden()
  expect(await frames()).toEqual(["Ceremony-0001.ARW","Ceremony-0002.ARW","Ceremony-0003.ARW"])
  await page.reload()
  await open()
  await dialog.getByRole("checkbox").check()
  await dialog.getByText("Undo rename").click()
  await expect(dialog).toBeHidden()
  expect(await frames()).toEqual(before)
})

test("favorite edits save local examples without changing delivery choices",async({page})=>{
  const path=process.env.AOS_FAVORITE_TEST_DIR
  test.skip(!path || process.env.AOS_STUDIO_TEST!=="1","Disposable public samples required")
  const t=(id:string)=>page.getByTestId(id)
  const job=await (await page.request.post("/engine/shoots",{data:{path,workflow:"edit"}})).json()
  let sid=""
  await expect.poll(async()=>{
    const info=await (await page.request.get("/engine/jobs/"+job.job_id)).json()
    sid=info.shoot_id
    return info.status
  },{timeout:70000}).toBe("done")
  const {frames}=await (await page.request.get("/engine/shoots/"+sid+"/frames")).json()
  expect(frames.length).toBe(8)
  const first=frames[0]
  await page.setViewportSize({width:1100,height:720})
  await page.goto("/shoots/"+sid+"/edit/"+first.id)
  const heart=t("favorite-edit")
  await heart.click()
  await expect(heart).toHaveAttribute("aria-pressed","true")
  await page.reload()
  await expect(heart).toHaveAttribute("aria-pressed","true")
  await page.keyboard.press("h")
  await expect(heart).toHaveAttribute("aria-pressed","false")
  await heart.click()
  await expect(heart).toHaveAttribute("aria-pressed","true")
  await page.screenshot({path:test.info().outputPath("heart.png")})
  const detail=async(id:string)=>(await (await page.request.get("/engine/frames/"+id)).json())
  expect(await detail(first.id)).toMatchObject({pick:first.pick,rating:first.rating})
  for(const frame of frames.slice(1)){
    const {prediction}=await detail(frame.id)
    const values=Object.fromEntries(prediction.sliders.map(row=>[row.name,row.value]))
    const saved=await page.request.post("/engine/frames/"+frame.id+"/favorite",{data:{
      favorite:true,prediction_id:prediction.prediction_id,values
    }})
    expect(saved.ok()).toBeTruthy()
  }
  const profile=async()=>await (await page.request.get("/engine/personal-style")).json()
  const before=await profile()
  await page.goto("/onboarding")
  await expect(t("favorite-count")).toHaveText("8")
  await page.getByText("Review saved photos").click()
  await expect(page.locator(".favorite-grid a")).toHaveCount(8)
  await expect(page.locator(".favorite-grid [data-thumb-status=ready]")).toHaveCount(8)
  await expect(page.locator(".favorite-grid a").last()).toHaveAttribute("href","/shoots/"+sid+"/edit/"+first.id)
  await page.screenshot({path:test.info().outputPath("favorites.png")})
  await page.getByRole("region",{name:"Favorite edits"}).getByRole("button").click()
  await expect.poll(async()=>(await profile()).personal_version).not.toBe(before.personal_version)
  expect((await profile()).trained_rows).toBe(8)
  expect((await profile()).active).toBe("shipped")
})

test("finished JPEG training and automatic learning stay under local control",async({page})=>{
  const t=(id:string)=>page.getByTestId(id)
  const profile={active:"personal",personal_ready:true,personal_version:"personal-test",min_frames:8,
    trained_rows:16,finished_pairs:15,training_source:"personal-finished",skipped:1,
    learning:{enabled:false,examples:4,minimum:3}}
  await page.route("**/engine/personal-style",r=>r.fulfill({json:profile}))
  await page.route("**/personal-style/learning",r=>{
    const {enabled,reset}=r.request().postDataJSON()
    profile.learning.enabled=enabled
    if(reset)profile.learning.examples=0
    return r.fulfill({json:profile})
  })
  await page.route("**/personal-style/train",r=>r.fulfill({json:{job_id:"finished-check"}}))
  await page.route("**/jobs/finished-check",r=>r.fulfill({json:{status:"done"}}))
  await page.goto("/onboarding")
  const toggle=page.getByRole("switch",{name:"Learn from my exports"})
  await expect(toggle).not.toBeChecked()
  await toggle.click()
  await expect(toggle).toBeChecked()
  await page.reload()
  await expect(toggle).toBeChecked()
  await page.getByText("Personal profile · 16 training photos").click()
  await expect(page.getByText(/15 color matches/)).toBeVisible()
  for(const width of [390,1100]){
    await page.setViewportSize({width,height:820})
    expect(await t("onboarding").evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
  }
  await page.screenshot({path:test.info().outputPath("automatic.png")})
  await page.getByRole("button",{name:"Reset learning"}).click()
  await page.getByRole("button",{name:"Cancel",exact:true}).click()
  await expect(page.getByText(/4 corrected photos/)).toBeVisible()
  await page.getByRole("button",{name:"Reset learning"}).click()
  await page.getByRole("button",{name:"Clear all"}).click()
  await expect(page.getByText(/0 corrected photos/)).toBeVisible()
  await page.getByRole("button",{name:"RAW + final JPEG"}).click()
  await page.getByLabel("Training folder").fill("local shoot")
  await expect(t("train-personal-profile")).toBeDisabled()
  await page.getByRole("checkbox",{name:/Train a new version/}).check()
  const request=page.waitForRequest("**/personal-style/train")
  await t("train-personal-profile").click()
  expect((await request).postDataJSON()).toEqual({path:"local shoot",source:"finished"})
  await expect(t("preset-page-message")).toHaveText("Personal profile trained on this Mac.")
})

test("Color review follows the selection, waits for approval and preserves the sidecar draft on undo", async ({page})=>{
  const base="/shoots/"+sampleId
  const plan=await (await page.request.post("/engine"+base+"/write-plan")).json()
  const [one,two]=plan.items
  const key="a".repeat(64)
  const actions:string[]=[]
  let saved=false, writes=0
  await page.route("**/engine"+base+"/write-plan",r=>r.fulfill({json:{...plan,items:[
    {...one,color_review:{priority:1.2,token:"b".repeat(64)}},
    {...two,color_review:saved?undefined:{priority:1.9,token:key}},
  ]}}))
  await page.route("**/engine"+base+"/write-xmp",r=>{ writes++; return r.abort() })
  await page.route("**/engine/studio/"+sampleId+"/color-check",r=>{
    const data=r.request().postDataJSON()
    actions.push(data.action)
    if(data.action==="review"){
      expect(data).toEqual({action:"review",targets:{[two.id]:key}})
      return r.fulfill({json:{key:"only-two",total:1,ready:1,available:1,items:[two]}})
    }
    if(data.action==="close")return r.fulfill({json:{closed:true}})
    expect(data.confirm).toBe(true)
    expect(data.key).toBe("only-two")
    if(data.action==="compare"){
      expect(data.frame).toBe(two.id)
      const image="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFgAI/ScL3TQAAAABJRU5ErkJggg=="
      return r.fulfill({json:{frame:two.id,current:image,studio:image,camera:image,reason:"closer",ticket:"measured",currentGap:26,cameraGap:7}})
    }
    expect(data).toEqual({action:"save",confirm:true,key:"only-two",choices:{[two.id]:"measured"}})
    saved=true
    return r.fulfill({json:{token:"one-step",frames:[two.id],count:1}})
  })
  await page.route("**/engine/studio/"+sampleId+"/adjust",r=>{
    expect(r.request().postDataJSON()).toEqual({action:"undo",token:"one-step",confirm:true})
    saved=false
    return r.fulfill({json:{frames:[two.id],count:1}})
  })
  await page.goto(base+"/write")
  const check=page.getByRole("button",{name:/Check color/})
  const dlg=page.getByTestId("studio-color-set")
  await expect(check).toContainText("2 photos")
  await expect(check).toContainText("Possible warm cast. Compare with As Shot.")
  await page.getByRole("button",{name:"IPTC only"}).click()
  await expect(check).toHaveCount(0)
  await page.getByRole("button",{name:"Edits + ratings"}).click()
  await page.getByTestId("xmp-files").getByLabel(one.filename).uncheck()
  await page.getByText("Beside originals",{exact:true}).click()
  await page.getByText("IPTC metadata",{exact:false}).first().click()
  const field=page.getByLabel("Creator",{exact:true})
  await field.fill("Keep draft")
  await expect(check).toContainText("1 photo")
  await check.click()
  const compare=dlg.getByRole("button",{name:"Compare in Photoshop"})
  await expect(compare).toBeVisible()
  expect(actions).toEqual(["review"])
  await compare.click()
  await dlg.getByRole("button",{name:/Compare$/}).click()
  await expect(dlg.locator(".wb-pair figure:visible")).toHaveCount(3)
  await page.setViewportSize({width:1490,height:980})
  const photos=dlg.locator(".wb-pair img:visible")
  await expect.poll(()=>photos.first().evaluate(img=>img.clientWidth)).toBeGreaterThan(420)
  await expect(photos.last()).toBeInViewport({ratio:1})
  await page.setViewportSize({width:880,height:730})
  await expect(dlg.locator(".wb-pair figure:visible")).toHaveCount(2)
  await expect(photos.last()).toBeInViewport({ratio:1})
  await dlg.getByRole("button",{name:"Include As Shot"}).click()
  expect(saved).toBeFalsy()
  await dlg.getByRole("button",{name:"Use As Shot for 1 photo"}).click()
  const undo=page.getByRole("button",{name:"Undo color changes"})
  await expect(undo).toBeEnabled()
  await expect(check).toHaveCount(0)
  expect(saved).toBeTruthy()
  await undo.click()
  await expect(check).toBeEnabled()
  expect(saved).toBeFalsy()
  await expect(field).toHaveValue("Keep draft")
  await expect(page.getByRole("radio",{name:/Beside originals/})).toBeChecked()
  await expect(page.getByTestId("xmp-files").getByLabel(one.filename)).not.toBeChecked()
  await expect(page.getByTestId("write-xmp")).toHaveText("Write 1 XMP file")
  expect(writes).toBe(0)
})

test("Color review pages never widen a manual or stale selection", async ({page})=>{
  const base="/shoots/"+sampleId
  const plan=await (await page.request.post("/engine"+base+"/write-plan")).json()
  const items=Array.from({length:13},(_,i)=>({...plan.items[0], id:"sample-"+i, filename:"sample-"+i+".ARW",
    color_review:{token:String(i).padStart(64,"0"),priority:15-i}}))
  let stale=false, comparisons=0
  await page.route("**/engine"+base+"/write-plan",r=>r.fulfill({json:{...plan,items:stale?items.slice(0,12):items}}))
  await page.route("**/engine/studio/"+sampleId+"/color-check",r=>{
    const request=r.request().postDataJSON()
    if(request.action==="close") return r.fulfill({json:{closed:true}})
    if(request.action==="compare") comparisons++
    expect(request).toEqual({action:"review",targets:{"sample-12":items[12].color_review.token}})
    if(stale)return r.fulfill({status:409,json:{detail:"The selected edits changed."}})
    return r.fulfill({json:{key:"manual",manual:true,total:1,ready:1,available:0,items:[items[12]]}})
  })
  await page.goto(base+"/write")
  const button=page.getByRole("button",{name:/Check color/})
  const dialog=page.getByTestId("studio-color-set")
  await expect(button).toContainText("1–12 of 13")
  await page.getByLabel("Next color checks").click()
  await expect(button).toContainText("13 of 13")
  await button.click()
  await expect(dialog.getByText("sample-12.ARW")).toBeVisible()
  await expect(dialog.getByRole("button",{name:"Compare in Photoshop"})).toHaveCount(0)
  await dialog.getByRole("button",{name:"Close",exact:true}).click()
  stale=true
  await button.click()
  await expect(dialog.getByRole("alert")).toContainText("selected edits changed")
  await dialog.getByRole("button",{name:"Refresh selection"}).click()
  await expect(button).toContainText("12 photos")
  await expect(page.getByTestId("write-xmp")).toHaveText("Write 12 XMP files")
  expect(comparisons).toBe(0)
})

test("Refine difficult photos without approving a batch or replaying interrupted work", async ({page})=>{
  const base="/shoots/"+sampleId
  const plan=await (await page.request.post("/engine"+base+"/write-plan")).json()
  const items=Array.from({length:6},(_,i)=>({...plan.items[0],id:"color-"+i,filename:"Raw-"+i+".ARW",
    color_review:{token:String(i).padStart(64,"0"),priority:10-i}}))
  let resolveFirst!:()=>void
  const gate=new Promise<void>(resolve=>{resolveFirst=resolve})
  const trials:string[]=[]
  const saves:unknown[]=[]
  let interrupted=false
  const image="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFgAI/ScL3TQAAAABJRU5ErkJggg=="
  await page.route("**/engine"+base+"/write-plan",r=>r.fulfill({json:{...plan,items}}))
  await page.route("**/engine/studio/"+sampleId+"/color-check",async r=>{
    const args=r.request().postDataJSON()
    if(args.action==="review")return r.fulfill({json:{key:"six",total:6,ready:6,available:6,items}})
    if(args.action==="close")return r.fulfill({json:{closed:true}})
    expect(args.key).toBe("six")
    expect(args.confirm).toBe(true)
    if(args.action==="compare"){
      const t={frame:args.frame,current:image,camera:image,studio:image,currentGap:31,canRefine:true,
        canRefineLight:args.frame==="color-1",canRefineShadows:args.frame==="color-1"}
      return r.fulfill({json:{...t,...(
        args.frame==="color-0" || args.frame==="color-4"
          ? {reason:"closer",ticket:"asShot-"+args.frame,cameraGap:args.frame==="color-4"?5:17}
          : args.frame==="color-5" ? {reason:"detail",canRefine:false}
          : {reason:"clipping",clipping:true,cameraGap:10}
      )}})
    }
    if(args.action==="refine"){
      if (args.frame==="color-1") expect(args).toEqual({action:"refine",key:"six",confirm:true,frame:"color-1",allowCurve:true,allowShadow:true})
      else expect(Object.keys(args).sort()).toEqual(["action","confirm","frame","key"])
      trials.push(args.frame)
      if(args.frame==="color-1")await gate
      if(args.frame==="color-3" && !interrupted){
        interrupted=true
        return r.fulfill({status:409,json:{detail:"Photoshop was interrupted."}})
      }
      if(args.frame==="color-3")return r.fulfill({json:{frame:args.frame,unavailable:"Highlights at risk."}})
      return r.fulfill({json:{frame:args.frame,camera:image,temperature:3100,tint:8,ticket:"verified-"+args.frame,
        currentGap:31,cameraGap:5,reason:"closer",coverage:65,curve:[0,2,4,6,8,6,4,2,0],shadowChannel:"Blue",
        currentLight:{gap:21,shift:-18,faces:[-12,-14]},cameraLight:{gap:10,shift:-6,faces:[-3,-4]}}})
    }
    expect(args.action).toBe("save")
    saves.push(args.choices)
    return r.fulfill({json:{frames:["color-0","color-1"],token:"saved",matched:1,count:2}})
  })
  await page.goto(base+"/write")
  const dlg=page.getByTestId("studio-color-set")
  const button=(name:string)=>dlg.getByRole("button",{name,exact:true})
  const row=(i:number)=>dlg.locator(".cs-grid button").filter({hasText:"Raw-"+i+".ARW"})
  await page.getByRole("button",{name:/Check color/}).click()
  await button("Compare in Photoshop").click()
  await row(0).click()
  await button("Include As Shot").click()
  await button("Refine color…").click()
  await expect(dlg.getByText(/Up to six comparisons/)).toBeVisible()
  await expect(dlg.locator(".cs-grid button")).toHaveCount(3)
  for(const i of [0,4,5])await expect(row(i)).toHaveCount(0)
  await row(2).click()
  await expect(row(2)).toHaveAttribute("aria-pressed","false")
  expect(trials).toEqual([])
  await button("Refine 2 photos in Photoshop").click()
  await expect.poll(()=>trials).toEqual(["color-1"])
  await button("Pause").click()
  resolveFirst()
  await expect(button("Resume 1 photo in Photoshop")).toBeEnabled()
  await expect(dlg.getByText(/Up to four comparisons/)).toBeVisible()
  await expect(row(1)).toHaveCount(0)
  await expect(row(2)).toHaveAttribute("aria-pressed","false")
  await button("Resume 1 photo in Photoshop").click()
  await expect(dlg.getByRole("alert")).toContainText("interrupted")
  await button("Resume 1 photo in Photoshop").click()
  await expect(row(1)).toContainText("Refined")
  expect(trials).toEqual(["color-1","color-3","color-3"])
  expect(saves).toEqual([])
  await expect(button("Use As Shot for 1 photo")).toBeEnabled()
  await row(3).click()
  await expect(dlg.getByText("Highlights at risk.",{exact:false})).toBeVisible()
  await button("Back to review").click()
  await row(1).click()
  await expect(dlg.getByText(/3100 K · Tint \+8 · Editable point curve/)).toBeVisible()
  await expect(dlg.getByText("White balance + curves")).toBeVisible()
  await expect(dlg.getByText(/protects shadow detail in the blue channel/)).toBeVisible()
  await expect(dlg.getByText("21 → 10")).toBeVisible()
  const studio=dlg.locator(".wb-inspect").first()
  await studio.click()
  await expect(dlg.locator(".wb-inspect[data-zoom]")).toHaveCount(3)
  await studio.press("ArrowRight")
  await expect(dlg.getByText("Raw-1.ARW",{exact:true})).toBeVisible()
  const box=(await studio.boundingBox())!
  const x=box.x+box.width/2, y=box.y+box.height/2
  await page.mouse.move(x,y)
  await page.mouse.down()
  await page.mouse.move(x+24,y+20,{steps:4})
  await page.mouse.up()
  await expect(dlg.locator(".wb-inspect[data-zoom]")).toHaveCount(3)
  await expect(studio.locator("img")).toHaveCSS("transform", /matrix\(3,/)
  await studio.click()
  await expect(dlg.locator(".wb-inspect[data-zoom]")).toHaveCount(0)
  expect(saves).toEqual([])
  await dlg.getByText("What changes in Lightroom").click()
  await expect(dlg.getByText(/Face brightness vs Studio/)).toContainText("#2 -14 → -4")
  await expect(dlg.getByText(/Only the XMP white balance changes/)).toHaveCount(0)
  await button("Include Refined").click()
  expect(saves).toEqual([])
  await button("Save XMP choices for 2 photos").click()
  await expect(dlg).toHaveCount(0)
  expect(saves).toEqual([{"color-0":"asShot-color-0","color-1":"verified-color-1"}])
})

test("a changed Studio edit comes first for review before any file is sent",async ({page})=>{
  const base="/shoots/"+sampleId
  const t=(id:string)=>page.getByTestId(id)
  const {items}=await (await page.request.post("/engine"+base+"/write-plan")).json()
  const target=items.at(-1)
  await page.goto(base+"/write")
  const rows=t("xmp-files").locator("label")
  await expect(rows.last()).toContainText(target.filename)
  const originalPreview=await rows.last().locator("img").getAttribute("src")
  const approval=t("catalog-newer").locator("input")
  if(await approval.isVisible()) await approval.check()
  let sent=0
  await page.route("**/shoots/*/write-xmp",route=>{sent++;return route.abort()})
  const result=await page.request.post("/engine"+base+"/overrides",{data:{
    frame_id:target.id,slider:"Exposure2012",individual:true,value:0.73,defer_preview:true,
  }})
  expect(result.ok()).toBeTruthy()
  await t("write-xmp").click()
  await expect(t("write-error")).toContainText("One edit changed")
  await expect(rows.first()).toContainText(target.filename)
  await expect(rows.first()).toContainText("Changed since review")
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(items.length)
  expect(sent).toBe(0)
  const thumb=rows.first().locator("img")
  await expect(thumb).not.toHaveAttribute("src",originalPreview!)
  await expect.poll(()=>thumb.evaluate(img=>(img as HTMLImageElement).naturalWidth)).toBeGreaterThan(0)
  const studio=page.getByRole("button",{name:"Ask Studio",exact:true})
  const launcher=await studio.boundingBox()
  const write=await t("write-xmp").boundingBox()
  expect(launcher!.y+launcher!.height).toBeLessThan(write!.y)
  const back=await page.locator(".workspace-back").boundingBox()
  const gap=back!.x-launcher!.x-launcher!.width
  expect(gap).toBeGreaterThanOrEqual(4)
  expect(gap).toBeLessThan(36)
  await studio.click({trial:true})
  await page.screenshot({path:test.info().outputPath("review-change.png")})
})
