// Use only a disposable library. Navigation updates the last viewed frame.
const {webkit}=require("@playwright/test")
const assert=require("node:assert/strict")

async function benchmark(page,shoot) {
  const base="/shoots/"+shoot
  const {frames}=await (await page.request.get("/engine"+base+"/frames?review=true")).json()
  assert(frames.length>=53,"Use at least 53 edited frames")
  const ids=frames.slice(0,53).map(row=>row.id)
  assert.equal(new Set(ids).size,53)
  if(process.argv[3]==="--paint-and-edit") return capture(page,base,ids)
  const image=page.getByTestId("after-image")
  const slider=page.getByTestId("exposure-slider")
  await page.goto(base+"/edit/"+ids[0])
  await image.waitFor()
  await slider.waitFor()
  const samples=[]
  for(const id of ids.slice(1)){
    await page.evaluate(id=>{
      window.sample=null
      window.addEventListener("keydown",()=>{
        const start=performance.now()
        let blank=0
        function frame(){
          const img=document.querySelector("[data-testid=after-image]")
          if(!img || !img.naturalWidth) blank++
          if(img && img.complete && img.naturalWidth && img.src.includes("/"+id+"/") && img.getBoundingClientRect().width>150)
            requestAnimationFrame(()=>window.sample={time:performance.now()-start,blank})
          else if(performance.now()-start<4000) requestAnimationFrame(frame)
        }
        requestAnimationFrame(frame)
      },{capture:true,once:true})
    },id)
    await page.keyboard.press("ArrowRight")
    await page.waitForFunction(()=>window.sample!==null,null,{timeout:4500})
    samples.push(await page.evaluate(()=>window.sample))
    await slider.waitFor()
  }
  const measured=samples.slice(4)
  const ms=measured.map(s=>s.time).sort((a,b)=>a-b)
  console.log({steps:measured.length,median:ms[23],p95:ms[45],max:ms[47],
    transitionsWithoutImage:measured.filter(s=>s.blank).length,emptyFrames:measured.reduce((n,s)=>n+s.blank,0)})

  // Compare actual WebKit pixels separately so screenshots don't inflate the timings.
  const snapshots=new Set()
  for(const id of ids.slice(44,52).reverse()){
    const path="/engine/frames/"+id
    let release
    const gate=new Promise(resolve=>{release=resolve})
    await page.route(path,async route=>{await gate;await route.continue()},{times:1})
    let pending
    try{
      const request=page.waitForRequest(r=>new URL(r.url()).pathname===path)
      await page.keyboard.press("ArrowLeft")
      await request
      await page.waitForFunction(id=>{
        const img=document.querySelector("[data-testid=after-image]")
        return img?.complete && img.naturalWidth && img.src.includes("/"+id+"/")
      },id)
      assert.equal(await slider.count(),0)
      pending=await image.screenshot()
    }finally{release()}
    await slider.waitFor()
    assert(pending.equals(await image.screenshot()),"Visible preview changed after loading settings")
    snapshots.add(require("node:crypto").createHash("sha256").update(pending).digest("hex"))
  }
  assert.equal(snapshots.size,8,"Use distinct photographs")
  console.log("Eight distinct pending previews matched the settled screenshots.")
}

// This mode commits real exposure changes in the disposable library.
// Measure to screenshot return, including Playwright and PNG encoding.
async function capture(p,base,ids){
  const start=performance.now()
  await p.goto(base+'/cull')
  await p.getByLabel("Thumbnail size",{exact:true}).evaluate(input=>{
   Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,4)
   input.dispatchEvent(new Event("input",{bubbles:true}))
  })
  await p.waitForFunction(()=>[...document.querySelectorAll('[data-testid=cull-tile] [data-thumb-status=ready] img')].filter(img=>{
   const r=img.getBoundingClientRect()
   return r.width>=80&&r.top>=0&&r.bottom<=innerHeight&&img.complete&&img.naturalWidth&&document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('[data-testid=cull-tile]')===img.closest('[data-testid=cull-tile]')
  }).length>=24)
  await p.screenshot()
  console.log("grid",Math.round(performance.now()-start))
  await p.goto(base+'/edit/'+ids[0])
  const photo=p.getByTestId('after-image')
  const slider=p.getByTestId('exposure-slider').getByRole('slider')
  await slider.waitFor()
  await photo.waitFor()
  const region=async(node,w,h)=>{
   const r=await node.boundingBox()
   return {x:Math.round(r.x+r.width/2-w/2),y:Math.round(r.y+r.height/2-h/2),width:w,height:h}
  }
  const shot=clip=>p.screenshot({clip})
  await photo.evaluate(img=>img.decode())
  const center=await region(photo,128,128)
  const times=[]
  let transitions=0
  let last=await shot(center)
  for(let i=1;i<=28;i++){
   const t=performance.now()
   await p.keyboard.press("ArrowRight")
   let snap
   do {snap=await shot(center)}while(last.equals(snap)&&performance.now()-t<1000)
   let elapsed=performance.now()-t
   assert(!last.equals(snap))
   await slider.waitFor()
   assert((await photo.getAttribute('src')).includes(ids[i]))
   const settled=await shot(center)
   if(!snap.equals(settled)){
     transitions++
     elapsed=performance.now()-t
     assert(!settled.equals(last) && settled.equals(await shot(center)))
     snap=settled
   }
   if(i>4)times.push(elapsed)
   last=snap
  }
  const show=arr=>console.log(arr.sort((a,b)=>a-b).map(Math.round),'p95',Math.round(arr[Math.ceil(arr.length*.95)-1]))
  console.log("Navigation, including",transitions,"intermediate captures")
  show(times)
  await slider.focus()
  const control=await region(p.getByTestId('exposure-slider'),260,32)
  const baseline=[]
  const still=await shot(control)
  for(let i=0;i<20;i++){
    const t=performance.now()
    const next=await shot(control)
    baseline.push(performance.now()-t)
    assert(next.equals(still),"Control changed during capture calibration")
  }
  console.log("Unchanged control capture")
  show(baseline)
  const thumb=[],renders=[]
  for(let i=0;i<21;i++){
   const prev=await shot(control)
   const src=await photo.getAttribute("src")
   assert(await slider.evaluate(el=>el===document.activeElement))
   const t=performance.now()
   await p.keyboard.press(i%2?'ArrowLeft':'ArrowRight')
   let snap
   do{snap=await shot(control)}while(prev.equals(snap)&&performance.now()-t<1000)
   const elapsed=performance.now()-t
   assert(!prev.equals(snap))
   await p.waitForFunction(src=>{const img=document.querySelector('[data-testid=after-image]');return img&&img.getAttribute('src')!==src&&img.complete&&img.naturalWidth},src)
   const rendered=await shot(center)
   const end=performance.now()-t
   assert(!rendered.equals(last))
   assert(rendered.equals(await shot(center)))
   if(i){thumb.push(elapsed);renders.push(end)}
   last=rendered
  }
  console.log("Exposure control")
  show(thumb)
  console.log("Settled preview")
  show(renders)
}

async function main(){
  const baseURL=process.env.AOS_PW_BASE
  assert(process.env.AOS_STUDIO_TEST==="1" && /^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL),
    "Set AOS_STUDIO_TEST=1 and AOS_PW_BASE to an isolated loopback UI")
  assert(/^sht_[a-zA-Z0-9_-]+$/.test(process.argv[2]),"Supply a shoot ID")
  const browser=await webkit.launch()
  try{
    const page=await browser.newPage({baseURL,viewport:{width:1440,height:900}})
    page.setDefaultTimeout(6000)
    await benchmark(page,process.argv[2])
  }finally{await browser.close()}
}
main().catch(error=>{console.error(error);process.exitCode=1})
