import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"
import { canIgnore, detectionCaption, faceDifferences, heldFaceIndices, reviewOrder, sampleCoverage, sampleQuestion, sampleReading, sampleTrend, type SampleProof } from "./studioSample.ts"

const original = { gap: 10, shift: -8, faces: [-20, 12] }
const balanced = { gap: 6, shift: 4, faces: [-9, 9] }
const sample: SampleProof = {
  current: "original", camera: "camera", reason: "closer", ticket: "camera", faces: 2,
  currentGap: 19, currentLight: original, cameraGap: 8,
  cameraLight: { gap: 7, shift: 7, faces: [3, 5] },
  faceTargets: [{id:"1", image:"left"}, {id:"2", image:"right"}],
  refined: {
    camera: "tint", ticket: "tint", temperature: 4000, tint: 4, reason: "closer",
    cameraLight: { gap: 6, shift: 1, faces: [-8, 7] }, cameraGap: 5,
  },
  balanced: {
    from: "Current XMP", ticket: "curve", camera: "curve", before: original,
    after: balanced, colorBefore: 19, colorAfter: 12, coverage: 90, curve: [],
  },
  portrait: {
    from: "Balanced", ticket: "brush", camera: "brush", curveSource: "balanced",
    before: balanced, after: { gap: 5, shift: 0, faces: [-1, 8] }, amounts: [18, 0],
    colorBefore: 12, colorAfter: 11, selected: [true, true], faceKeys: [null, null], spill: 1, crops: [],
  },
}

test("the face inspector follows the visible preview and never guesses on a missing or misaligned measurement", () => {
  assert.equal(detectionCaption(sample, "Current XMP", 0), "20 levels darker")
  assert.equal(detectionCaption(sample, "As Shot", 0), "Similar light")
  assert.equal(detectionCaption(sample, "Balanced", 1), "9 levels brighter")
  assert.equal(detectionCaption(sample, "Refined", 0), "8 levels darker")
  assert.equal(detectionCaption(sample, "Faces", 1), "8 levels brighter")
  assert.equal(detectionCaption({ ...sample, reason: "detector" }, "Current XMP", 0), "No reading")
  assert.equal(detectionCaption({ ...sample, faceTargets: [] }, "Current XMP", 0), "No reading")
  assert.equal(detectionCaption({ ...sample, balanced: undefined }, "Balanced", 1), "No reading")
  assert.equal(detectionCaption(sample, "Current XMP", 2), "No reading")
})

test("questions use Current XMP until the photographer includes an exact ticket", () => {
  const before = structuredClone(sample)
  const current = sampleReading(sample)
  assert.equal(current.view, "Current XMP")
  assert.ok(current.flags.dark && current.flags.faces && current.flags.color)
  assert.equal(current.flags.included, undefined)
  const asShot = sampleReading(sample, "camera")
  assert.ok(asShot.flags.bright)
  assert.equal(asShot.flags.faces, undefined)
  const tint = sampleReading(sample, "tint")
  assert.equal(tint.flags.darkFaces, "Face 1 · 8 levels darker")
  assert.equal(tint.flags.brightFaces, undefined)
  const curve = sampleReading(sample, "curve")
  assert.ok(curve.flags.color)
  assert.equal(curve.flags.faces, "Faces differ both ways")
  const brush = sampleReading(sample, "brush")
  assert.equal(brush.flags.included, "Light + faces")
  assert.equal(brush.flags.darkFaces, undefined)
  assert.equal(brush.flags.color, undefined)
  assert.equal(brush.flags.brightFaces, "Face 2 · 8 levels brighter")
  assert.deepEqual(sample, before)
})

test("a stale choice does not silently become Current XMP or another preview", () => {
  for (const ticket of ["", "stale"]) {
    const r = sampleReading(sample, ticket)
    assert.equal(r.view, undefined)
    assert.equal(r.flags.included, undefined)
    assert.ok(r.flags.unknown)
    assert.ok(!sampleCoverage(r, "darkFaces") && !sampleCoverage(r, "dark") && !sampleCoverage(r, "color"))
  }
})

test("a directed question shows only relevant crops, preserving their original order and number", () => {
  const {faces} = sampleReading(sample)
  assert.deepEqual(faceDifferences(faces, "darkFaces"), [{index: 0, offset: -20, image: "left"}])
  assert.deepEqual(faceDifferences(faces, "brightFaces"), [{index: 1, offset: 12, image: "right"}])
  assert.deepEqual(faceDifferences(faces, "faces"), faces)
  assert.deepEqual(faceDifferences(faces, "color"), [])
})

test("absent, invalid and reordered-length readings are unknown, never passed faces", () => {
  for (const patch of [
    {currentLight: undefined}, {faces: 3}, {faceTargets: []}, {reason: "detector" as const},
    {currentLight: {...original, faces: [NaN, -8]}},
  ]) {
    const r = sampleReading({...sample, ...patch})
    assert.equal(sampleCoverage(r, "faces"), false)
    assert.ok(r.flags.unknown && r.flags.missing)
    assert.deepEqual(r.faces, [])
  }
  const empty = sampleReading({
    current: "a", camera: "b", reason: "similar", currentGap: 3,
    currentLight: {gap: 6.9, shift: -6.9, faces: []}, faces: 0,
  })
  assert.ok(empty.flags.missing)
  assert.equal(empty.flags.review, undefined)
  assert.equal(sampleCoverage(empty, "darkFaces"), false)
  assert.equal(sampleCoverage(empty, "dark"), true)
})

test("a partial face trial counts as held only for a requested correction that failed", () => {
  const p = sample.portrait!
  assert.deepEqual(heldFaceIndices(p), [1])
  assert.deepEqual(heldFaceIndices({...p, selected: [true, false]}), [])
  assert.deepEqual(heldFaceIndices({...p, faceKeys: [null, "retry"]}), [])
  assert.equal(sampleReading(sample).flags.held, "Partial face match")
  assert.equal(sampleReading({...sample, portrait: undefined, heldLight: {Balanced: "detail"}}).flags.held, "Light trial held")
})

test("follow-ups accept ordinary questions and photographer terms within the checked sample", () => {
  for (const [text, key] of Object.entries({
    "Which photos should I review first?": "first",
    "Where should I start?": "first",
    "What's next?": "first",
    "Which ones have I already reviewed?": "reviewed",
    "Show all differences": "differences",
    "Which photos still need work?": "review",
    "What didn't match?": "review",
    "Show me the faces still too dark": "darkFaces",
    "are any faces overexposed in LR?": "brightFaces",
    "How’s the exposure?": "light",
    "darker overall": "dark",
    "too bright": "bright",
    "colour casts": "color",
    "What was held back?": "held",
    "Which ones did I choose?": "included",
    "no faces detected": "missing",
    "show me all photos": "all",
    "which ones are incomplete?": "unknown",
  })) assert.equal(sampleQuestion(text), key, text)
  for (const text of ["Save all", "not the dark faces", "brighter and color", "faces in the whole shoot",
    "make the faces lighter", "include the darker photos", "color of faces", "show my favourites", "delete held trials"]) {
    assert.equal(sampleQuestion(text), undefined, text)
  }
})

function proof(face: number, light: number, color: number): SampleProof {
  return {current: "raw", camera: "alt", reason: "similar", currentGap: color,
    currentLight: { gap: light, shift: 0, faces: [face] }}
}

test("Studio agrees with the MCP baseline and review marks leave the queue order stable", () => {
  const fixture = JSON.parse(readFileSync("../tests/fixtures/studio-sample-review.json","utf8"))
  const rows: (SampleProof & {photo:string})[] = fixture.rows
  const frames = rows.map(row=>({id:row.photo}))
  const data = Object.fromEntries(rows.map(row=>[row.photo,sampleReading(row)]))
  const list = Object.values(data)
  const {ordered,reasons} = reviewOrder(frames,data)
  assert.deepEqual({
    flagged: ordered.length,
    first: ordered.slice(0,3).map(({id})=>({photo:id,reason:reasons.get(id)})),
    lightMeasured: list.filter(r=>r.lightRead).length,
    darker: list.filter(r=>r.flags.dark).length,
    brighter: list.filter(r=>r.flags.bright).length,
    facePhotosMeasured: list.filter(r=>sampleCoverage(r,"faces")).length,
    incomplete: list.filter(r=>r.flags.unknown).length,
  }, fixture.expected)
  for (const row of rows) {
    const next = {...data,[row.photo]:sampleReading(row, undefined, {reviewed:null})}
    assert.deepEqual(reviewOrder(frames,next).ordered,ordered.filter(f=>f.id!==row.photo))
  }
})

test("a directional trend requires at least three readings in one direction and a measured majority", () => {
  const view = (shift:number)=>sampleReading({...proof(0,0,0),currentLight:{shift,gap:15,faces:[]}})
  const absent = sampleReading({...proof(0,0,0),currentLight:undefined})
  assert.equal(sampleTrend([view(-8),view(-9),absent]),undefined)
  const rows=[view(-8),view(-7),view(-11),view(7),view(8),absent]
  assert.deepEqual(sampleTrend(rows), {topic:"dark", count:3, measured:5})
  assert.equal(sampleTrend([...rows,view(-6)]),undefined)
  assert.deepEqual(sampleTrend([view(9),view(10),view(11)]), {topic:"bright", count:3, measured:3})
})

test("the first three offer different checks, then repeat by strength without duplicating frames", () => {
  const data = {
    tie: sampleReading(proof(12, 0, 0)),
    second: sampleReading(proof(12, 0, 0)),
    color: sampleReading(proof(0, 0, 40)),
    subject: sampleReading(proof(-20, 21, 60)),
    exposure: sampleReading(proof(0, 20, 16)),
    another: sampleReading(proof(0, 8, 15)),
    quiet: sampleReading(proof(7, 6.9, 11.9)),
  }
  const frames = Object.keys(data).map(id => ({id}))
  const snap = structuredClone(data)
  const { ordered, reasons } = reviewOrder(frames, data)
  assert.deepEqual(ordered.map(f=>f.id), ["subject","exposure","color","tie","another","second"])
  assert.deepEqual([...reasons.values()], ["faces","light","color","faces","light","faces"])
  assert.deepEqual(data, snap)
  assert.deepEqual(frames.map(f=>f.id), Object.keys(data))
})

test("unverified photos require a visual check, held attempts alone do not crowd out current differences", () => {
  const data = {
    history: sampleReading({...proof(0, 0, 0), heldLight: {"As Shot":"details"}}),
    held: sampleReading({...proof(9, 4, 4), unavailable:"try again"}),
    framing: sampleReading({ current:"a", camera:"b", reason:"framing" }),
    detector: sampleReading({ ...proof(30, 3, 9), reason:"detector" }),
    color: sampleReading(proof(6, 4, 13)),
  }
  assert.equal(data.history.flags.held, "Light trial held")
  const frames = Object.keys(data).map(id=>({id}))
  const { ordered } = reviewOrder([...frames,{id:"unfinished"}], data)
  assert.deepEqual(ordered.map(f=>f.id), ["framing","held","color","detector"])
})

test("a review mark does not include, approve, or carry forward to a different version", () => {
  const done = sampleReading(sample, undefined, {reviewed: null})
  assert.equal(done.flags.included, undefined)
  assert.equal(done.flags.review, undefined)
  assert.ok(done.flags.reviewed && done.flags.faces && done.flags.differences)
  assert.ok(sampleReading(sample, "brush", {reviewed: null}).flags.review)
  assert.equal(sampleReading(sample, "brush", {reviewed:"brush"}).flags.review, undefined)
  assert.ok(sampleReading(sample, "curve", {reviewed:"brush"}).flags.review)
})

test("ignoring artwork is bound to exact detection ids and preserves face numbering, brushes and unknowns", () => {
  const p = {...sample, portrait: undefined}
  const bride = sampleReading(p, undefined, {ignored:["1","stale"]})
  assert.equal(bride.flags.brightFaces, "Face 2 · 12 levels brighter")
  assert.equal(bride.flags.darkFaces, undefined)
  assert.equal(bride.faceGap, 12)
  assert.deepEqual(bride.ignored, ["1"])
  const none = sampleReading(p, undefined, {ignored:["2","1"]})
  assert.equal(sampleCoverage(none,"faces"), false)
  assert.equal(none.flags.missing,"All detections ignored")
  assert.ok(none.flags.light && none.flags.color && none.flags.review)
  assert.equal(canIgnore(sample,0), false)
  assert.equal(canIgnore({...sample, portrait: {...sample.portrait!,faceKeys:[null,"retry"]}},1), false)
  assert.equal(canIgnore({...p, faceTargets:[{id:"1",image:"a"},{id:"1",image:"b"}]},0), false)
  assert.deepEqual(sampleReading(sample, undefined, {ignored:["1"]}).ignored, [])
})
