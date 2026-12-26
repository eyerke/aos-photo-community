import assert from "node:assert/strict"
import test from "node:test"

import { inspectionBox, gridTarget, burstItems, clampColumns, containBox, containNormBox, faceZoom, firstFaceBox, linkedBox, reviewFaces, hasEyeWarning, eyeLabel, uncertainEyes, fitScale, placedImage, virtualRange, zoomToward } from "./geometry.ts"
import { cullCommand } from "./keys.ts"

test("columns stay between 2 and 12", () => {
  assert.equal(clampColumns(1), 2)
  assert.equal(clampColumns(4.4), 4)
  assert.equal(clampColumns(12.8), 12)
  assert.equal(clampColumns(Number.NaN), 4)
})

test("virtual window covers an 854-frame shoot without drawing every row", () => {
  const columns = 4
  const frames = 854
  const rows = Math.ceil(frames / columns)
  const rowHeight = 220
  const viewport = 800
  const range = virtualRange(0, viewport, rowHeight, rows, 3)
  assert.equal(range.start, 0)
  assert.ok(range.end < rows)
  assert.ok(range.end * columns < frames)
  const mid = virtualRange(rowHeight * 40, viewport, rowHeight, rows, 3)
  assert.ok(mid.start > 30)
  assert.ok(mid.end - mid.start < 15)
  assert.equal(range.total, rows * rowHeight)
})

test("zoom keeps the cursor point fixed", () => {
  const next = zoomToward(1, 0, 0, 100, 50, 2)
  assert.equal(next.scale, 2)
  assert.equal(next.panX, -100)
  assert.equal(next.panY, -50)
})

test("fit letterboxes a portrait frame inside the window", () => {
  const scale = fitScale(800, 600, 400, 800)
  assert.equal(scale, 0.75)
  const placed = placedImage("fit", 1, 0, 0, 800, 600, 400, 800)
  assert.equal(placed.width, 300)
  assert.equal(placed.height, 600)
  assert.ok(placed.panX > 0)
})

test("containBox never stretches a portrait or a landscape frame", () => {
  const portrait = containBox(400, 400, 800, 1200)
  assert.ok(Math.abs(portrait.width / portrait.height - 800 / 1200) < 1e-9)
  assert.ok(portrait.height <= 400)
  assert.ok(portrait.width < 400)
  const landscape = containBox(400, 400, 1200, 800)
  assert.ok(Math.abs(landscape.width / landscape.height - 1200 / 800) < 1e-9)
  assert.ok(landscape.width <= 400)
  assert.ok(landscape.height < 400)
})

test("thumb overlays follow the letterboxed photo, not the square cell", () => {
  const box = containNormBox(100, 100, 50, 100, [0, 0, 1, 1])
  assert.equal(box.width, 50)
  assert.equal(box.height, 100)
  assert.equal(box.left, 25)
  assert.equal(box.top, 0)
})

test("burst stacks collapse until expanded", () => {
  const frames = [
    { id: "a", group_id: "g1" },
    { id: "b", group_id: "g1" },
    { id: "c", group_id: null },
  ]
  const stacked = burstItems(frames, new Set(), true)
  assert.equal(stacked.length, 2)
  assert.equal(stacked[0].kind, "stack")
  const open = burstItems(frames, new Set(["g1"]), true)
  assert.equal(open.length, 3)
  assert.equal(open.every((item) => item.kind === "frame"), true)
})

test("face zoom centers a normalized box without stretching", () => {
  const next = faceZoom(800, 600, 1600, 1200, [0.42, 0.22, 0.08, 0.1])
  assert.ok(next.scale > 1)
  const cx = (0.42 + 0.04) * 1600
  const cy = (0.22 + 0.05) * 1200
  assert.ok(Math.abs(next.panX + cx * next.scale - 400) < 0.01)
  assert.ok(Math.abs(next.panY + cy * next.scale - 300) < 0.01)
  assert.equal(firstFaceBox({ blink_faces: [{ bbox: [0.1, 0.2, 0.3, 0.4] }] })?.[2], 0.3)
  assert.equal(firstFaceBox({ blink_faces: [] }), null)
})

test("cull keys match the Photo Mechanic map", () => {
  assert.deepEqual(cullCommand({ key: "p" }, "loupe"), { type: "pick" })
  assert.deepEqual(cullCommand({ key: "x" }, "grid"), { type: "reject" })
  assert.deepEqual(cullCommand({ key: "u" }, "loupe"), { type: "unflag" })
  assert.deepEqual(cullCommand({ key: "4" }, "grid"), { type: "rate", stars: 4 })
  assert.deepEqual(cullCommand({ key: "6" }, "loupe"), { type: "label", color: "Red" })
  assert.deepEqual(cullCommand({ key: "7" }, "loupe"), { type: "label", color: "Yellow" })
  assert.deepEqual(cullCommand({ key: "9" }, "loupe"), { type: "label", color: "Blue" })
  assert.deepEqual(cullCommand({ key: "ArrowRight", alt: true }, "loupe"), { type: "next-group" })
  assert.deepEqual(cullCommand({ key: "g" }, "loupe"), { type: "grid" })
  assert.deepEqual(cullCommand({ key: "Escape" }, "compare"), { type: "grid" })
  assert.deepEqual(cullCommand({ key: "z" }, "loupe"), { type: "zoom" })
  assert.deepEqual(cullCommand({ key: "c" }, "grid"), { type: "compare" })
  assert.deepEqual(cullCommand({ key: "f" }, "loupe"), { type: "face-focus" })
  assert.deepEqual(cullCommand({ key: "F" }, "grid"), { type: "face-focus" })
  assert.deepEqual(cullCommand({ key: "n" }, "grid"), { type: "survey" })
  assert.deepEqual(cullCommand({ key: "N" }, "loupe"), { type: "survey" })
  assert.deepEqual(cullCommand({ key: "i" }, "grid"), { type: "info" })
  assert.deepEqual(cullCommand({ key: "CapsLock" }, "grid"), { type: "auto-advance" })
  assert.deepEqual(cullCommand({ key: "=", meta: true, code: "Equal" }, "grid"), { type: "columns", delta: -1 })
  assert.deepEqual(cullCommand({ key: "-", meta: true, code: "Minus" }, "grid"), { type: "columns", delta: 1 })
  assert.deepEqual(cullCommand({ key: "=", meta: true, code: "Equal" }, "loupe"), { type: "zoom-by", factor: 1.25 })
  assert.equal(cullCommand({ key: "p", meta: true }, "grid"), null)
})

test("inspection respects preview pixels, letterboxing and pan bounds",()=>{
  assert.deepEqual(inspectionBox(800,600,1600,900,{scale:0,x:1,y:0}),containBox(800,600,1600,900))
  assert.deepEqual(inspectionBox(800,600,400,1000,{scale:1,x:0,y:1}),
    {left:200,top:-400,width:400,height:1000,scale:1})
  assert.deepEqual(inspectionBox(800,600,1600,900,{scale:2,x:2,y:-1}),
    {left:-2400,top:0,width:3200,height:1800,scale:2})
  const a=inspectionBox(640,480,1600,1200,{scale:1,x:.6,y:.7})
  const b=inspectionBox(480,320,1600,1200,{scale:2,x:.6,y:.7})
  assert.equal((320-a.left)/a.width,(240-b.left)/b.width)
  assert.equal((240-a.top)/a.height,(160-b.top)/b.height)
})

test("interleaved bursts keep first-seen order and independent expansion",()=>{
  const frames = ["a",null,"b","a","c","b"].map((group_id,i)=>({group_id,id:String(i)}))
  const result = burstItems(frames,new Set(["a"]),true)
  assert.deepEqual(result.map(item=>item.kind==="frame" ? item.frame.id : item.frames.map(f=>f.id)),["0","3","1",["2","5"],"4"])
  assert.equal(burstItems(frames,new Set(),false).length,frames.length)
})

test("keyboard grid positions respect incomplete rows, paging and boundaries",()=>{
  const target=(key:string,index:number,whole=false)=>gridTarget(key,index,854,4,3,whole)
  assert.equal(target("Home",851),848)
  assert.equal(target("End",852),853)
  assert.equal(target("Home",853,true),0)
  assert.equal(target("End",5,true),853)
  assert.equal(target("ArrowDown",851),853)
  assert.equal(target("ArrowDown",852),852)
  assert.equal(target("ArrowUp",2),2)
  assert.equal(target("ArrowUp",852),848)
  assert.equal(target("PageUp",83),71)
  assert.equal(target("PageDown",83),95)
  assert.equal(target("PageDown",849),853)
  assert.equal(target("Space",5),null)
  assert.equal(gridTarget("End",0,0,3,1),null)
})

test("face inspection prioritizes warnings and follows only unique tracks inside a burst",()=>{
  const a=[.65,.2,.15,.2], b=[.3,.2,.1,.1], c=[.1,.2,.1,.1]
  const source={group_id:"group",faces:[
    {bbox:c,eye_open_score:.8}, {bbox:b,eyes_unmeasured:true,eye_open_score:.5},
    {bbox:a,eye_open_score:.45,person_key:"p2"}, {bbox:[2,.1,.5,.5]}, {bbox:[0,0,NaN,.5]}
  ],blink_faces:[{bbox:a}]}
  assert.equal(eyeLabel({eyes:"open",faces:source.faces.slice(0,2)}),"Eyes uncertain")
  assert.equal(uncertainEyes({eyes:"no_faces",faces:[]}),false)
  assert.equal(eyeLabel({eyes:"open",faces:source.faces.slice(0,1)}),"Eyes open")
  assert.equal(eyeLabel({eyes:"open",...source}),"Check eyes")
  for(const score of [.1,.35,.549,.55,1,-1,NaN,Infinity]){
    const faces=[source.faces[0],{bbox:b,eye_open_score:score}]
    assert.equal(hasEyeWarning({eyes:"open",faces}),score>=0 && score<.55)
    assert.equal(hasEyeWarning({eyes:"open",faces:[{...faces[1],eyes_unmeasured:true}]}),false)
  }
  const next={group_id:"group",faces:[{bbox:b,person_key:"p2"}]}
  assert.deepEqual(reviewFaces(source).map(f=>f.box),[a,b,c])
  assert.deepEqual(linkedBox(source,a,next),b)
  assert.equal(linkedBox(source,b,next),null)
  assert.equal(linkedBox(source,a,{...next,group_id:"different"}),null)
  assert.equal(linkedBox(source,a,{...next,faces:[...next.faces,...next.faces]}),null)
  assert.deepEqual(cullCommand({key:"F",shift:true},"compare"),{type:"face-focus",reverse:true})
})

test("partially visible faces stay linked and zoom to the visible region",()=>{
  for(const [box,visible] of [
    [[-.125,.25,.25,.25],[0,.25,.125,.25]],
    [[.875,.25,.25,.25],[.875,.25,.125,.25]],
    [[.25,-.125,.25,.25],[.25,0,.25,.125]],
    [[.25,.875,.25,.25],[.25,.875,.25,.125]],
  ]){
    const faces=reviewFaces({faces:[{bbox:box}],blink_faces:[{bbox:box}]})
    assert.deepEqual(faces.map(f=>f.box),[box])
    assert.deepEqual(faceZoom(800,600,1600,1200,box),faceZoom(800,600,1600,1200,visible))
  }
  for(const bbox of [[-.3,0,.2,.2],[0,-.3,.2,.2],[1,0,.2,.2],[0,1,.2,.2],[0,0,0,.2]]){
    assert.equal(reviewFaces({faces:[{bbox}]}).length,0)
  }
})

import { previewQueue } from "./prefetch.ts"

test("scrubbing drops stale previews, retries errors and revisits evicted photos",()=>{
  const requests:HTMLImageElement[]=[]
  const warm=previewQueue(()=>{
    const image={} as HTMLImageElement
    requests.push(image)
    return image
  },2,2)
  const urls=()=>requests.map(image=>image.src)
  function finish(i:number,ok=true) {
    const image=requests[i]
    if(ok) image.onload!(new Event("load"))
    else image.onerror!(new Event("error"))
  }
  warm(["a","a","b","stale"])
  for(let i=0;i<1000;i++) warm(["a","b",String(i)])
  assert.deepEqual(urls(),["a","b"])
  finish(1,false)
  assert.deepEqual(urls(),["a","b","999"])
  finish(0)
  warm(["a","b","999"])
  finish(2)
  finish(3)
  warm(["a","b","999"])
  assert.deepEqual(urls(),["a","b","999","b","a"])
})
