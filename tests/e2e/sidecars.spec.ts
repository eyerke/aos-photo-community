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
  await page.goto(base+"/edit/"+items[0].id)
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
    const response=await route.fetch({data:{...body,frame_ids,revisions}})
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
  await expect(comparison.getByRole("cell")).toHaveText(["5","4","1","0.5","Pick","Unflagged","12.5%","7.5%","-0.2°","0°","-14","0","53%","50%","214°","0°","13","0","-18","0"])
  await comparison.getByText("214°").click()
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(3)
  for(const width of [320,740,1280]){
    await page.setViewportSize({width,height:800})
    expect(await comparison.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
  }
  await page.getByRole("button",{name:"Show fewer fields"}).click()
  await expect(expand).toHaveAttribute("aria-expanded","false")
  await expect(page.getByText(/Masks or retouching detected/)).toBeVisible()
  await page.getByRole("button",{name:"Review flagged (1)"}).click()
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(1)
  await expect(page.getByRole("button",{name:"Clear all"})).toHaveCount(0)
  await expect(t("write-xmp")).toBeDisabled()
  await page.getByRole("button",{name:"Show all photos"}).click()
  await expect(t("xmp-files").locator("input:checked")).toHaveCount(3)
  await page.getByRole("button",{name:"Review flagged (1)"}).click()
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
  await expect(t("run-edit")).toHaveText("AI edit 2")
  await page.screenshot({path:test.info().outputPath("trial.png")})
  const saved=(await detail(frames[0].id)).prediction.prediction_id
  await t("run-edit").click()
  await expect(t("run-edit")).toHaveText("AI edit 0",{timeout:30000})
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
