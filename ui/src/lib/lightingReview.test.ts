import assert from "node:assert/strict"
import test from "node:test"
import {lightingChecks,lightingReport,type LightingPhoto} from "./lightingReview.ts"

const photo=(id:string, exposure=0, temperature=4900, tint=7)=>({id,exposure,temperature,tint})
const burst=(id:string,...frames:LightingPhoto[])=>({id,kind:"burst",frames,count:frames.length})

test("a blink can disqualify a reference without implying a style mismatch",()=>{
  const group=burst("one",photo("blink"),photo("clear"),photo("bright",1))
  const checks=lightingChecks([group],new Set(),new Set(["blink"]))
  assert.deepEqual(checks.map(c=>[c.frame,c.reference]),[["bright","clear"]])
})

test("different lighting between sequences never puts either sequence in review",()=>{
  const groups=[
    burst("outdoor",photo("a"),photo("b",.49,5549,18)),
    burst("indoor",photo("c",2,3200),photo("d",2,3200)),
    burst("ungrouped",photo("e"),photo("f",3)),
    burst("solo",photo("g",4),{id:"unprocessed"}),
  ]
  assert.deepEqual(lightingChecks(groups,new Set()),[])
})

test("one check per exception, strongest setting first, with the median photo for reference",()=>{
  const group=burst("one",photo("a",2.2),photo("b",.1),photo("c",.2),photo("d",.2,5550,19),photo("e",.2))
  const checks=lightingChecks([group],new Set())
  assert.deepEqual(checks.map(c=>[c.frame,c.reference]),[["a","c"],["d","c"]])
  assert.equal(checks[0].reason,"Exposure is 2 EV higher than the reference.")
  assert.equal(checks[1].reason,"Temperature is 650 K higher than the reference.")
})

test("a pair can be different without claiming either person is underexposed",()=>{
  const checks=lightingChecks([burst("two",photo("a"),photo("b",-.5))],new Set())
  assert.equal(checks[0].reason,"Exposure is 0.5 EV lower than the reference.")
  assert.equal(checks[0].frame,"b")
})

test("avoid a flagged reference, tolerate missing data and leave the frame order alone",()=>{
  const group=burst("three",photo("first"),{id:"absent"},photo("last"))
  const copy=structuredClone(group)
  const checks=lightingChecks([group],new Set(["first"]))
  assert.equal(checks.length,1)
  assert.equal(checks[0].reference,"last")
  assert.equal(checks[0].frame,"first")
  assert.match(checks[0].reason,/style range/)
  assert.deepEqual(group,copy)
})

test("a clean report requires two related photos with a shared setting",()=>{
  const groups = [
    burst("ungrouped",photo("a"),photo("b")),
    burst("solo",photo("c")),
    burst("partial",{id:"d",tint:1},{id:"e",temperature:6100}),
  ]
  assert.deepEqual(lightingReport(groups,new Set()),{checks:[],compared:0,total:5})
  groups.push(burst("pair",photo("f"),photo("g"),photo("h"),{id:"waiting"}))
  assert.deepEqual(lightingReport(groups,new Set()),{checks:[],compared:3,total:9})
})
