import assert from "node:assert/strict"
import test from "node:test"
import {beginCheck,checkPhoto,checkRest,currentCheck} from "./spotCheck.ts"

const frame=(i:number,camera_group=0,captured_at:string|null=new Date(1700000000000+i*1000).toISOString())=>
  ({id:String(i),camera:"same model",camera_group,captured_at})

test("a correction brings a burst forward without disturbing the original order",()=>{
  const frames=Array.from({length:21},(_,i)=>frame(i))
  let plan=beginCheck([...frames,frames[1]])
  assert.deepEqual(plan.samples,["0","10","20"])
  plan=checkPhoto(plan,false)
  plan=checkPhoto(plan,true)
  assert.deepEqual(plan.nearby,["11","9"])
  assert.equal(currentCheck(checkPhoto(plan,false)),"9")
  assert.equal(currentCheck(checkPhoto(plan,true)),"12")
  assert.deepEqual(plan.order,frames.map(f=>f.id))
})

test("two bodies, midnight, missing timestamps and a gap over a minute stay separate",()=>{
  const frames=[frame(0,0,"2026:05:31 23:58:58"),frame(1,1,"2026-05-31T23:59:00"),
    frame(2,0,"2026-05-31T23:59:58"),frame(3,0,"2026-06-01T00:00:00"),
    frame(4,0,"2026-06-01T00:01:01"),frame(5,0,null),frame(6,0,"2026-06-01")]
  const plan=beginCheck(frames)
  assert.deepEqual(plan.samples,["0","1","3","5"])
  assert.deepEqual(plan.neighbors.get("0"),["2"])
  assert.deepEqual(plan.neighbors.get("2"),["0"])
  for(const id of ["1","3","4","5","6"]) assert.deepEqual(plan.neighbors.get(id),[])
})

test("completing the sample never marks skipped photos checked",()=>{
  let plan=beginCheck(Array.from({length:52},(_,i)=>frame(i)))
  while(currentCheck(plan)) plan=checkPhoto(plan,false)
  assert.equal(plan.checked.size,6)
  assert.equal(currentCheck(plan),undefined)
  plan=checkRest(plan)
  assert.equal(plan.samples.length,46)
  assert.equal(currentCheck(plan),"1")
})

test("chains passing later anchors never revisit a checked photo",()=>{
  let plan=beginCheck(Array.from({length:300},(_,i)=>frame(i)))
  for(let i=0;i<300;i++){
    assert.equal(currentCheck(plan),String(i))
    plan=checkPhoto(plan,true)
  }
  assert.equal(currentCheck(plan),undefined)
  assert.equal(checkRest(plan).samples.length,0)
  assert.equal(beginCheck(Array.from({length:10000},(_,i)=>frame(i))).order.length,10000)
})
