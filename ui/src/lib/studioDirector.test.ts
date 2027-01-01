import assert from "node:assert/strict"
import test from "node:test"
import { localFollowUp, proposedSet, recentRequests } from "./studioDirector.ts"
import { balanceQuestion } from "./studioBalance.ts"

test("follow-up scope and natural white balance from the desktop transcript",()=>{
  assert.equal(localFollowUp("now do the full set",[])?.intent,"help")
  assert.deepEqual(localFollowUp("now do the full set",[{role:"user",text:"edit this one"}]),{intent:"starter",scope:"shoot"})
  for (const q of ["make this photo be natural white balance","i want natural white balance on this photo"]) assert.ok(balanceQuestion(q))
  assert.equal(balanceQuestion("make every photo natural white balance"),false)
  const q="Edit entire set to look light and airy"
  const plan=localFollowUp(q,[])!
  assert.equal(plan.scope,"shoot")
  assert.ok(plan.changes!.Exposure2012>0)
  assert.equal(plan.referenceFrame,undefined)
  const rows=[{id:"a",pick:1,rating:5},{id:"b",pick:0,rating:1},{id:"c",pick:-1,rating:5},{id:"d",pick:1,misfire:true,rating:5}]
  assert.deepEqual(proposedSet(plan,q,rows)?.group,["a","b"])
  assert.deepEqual(proposedSet({...plan,scope:"stars"},q,rows)?.group,["a"])
  assert.equal(proposedSet({...plan,scope:"frame"},q,rows),undefined)
  assert.equal(localFollowUp("don't make all photos light and airy",[]),undefined)
})
test("cloud history is bounded and leaves out filenames, paths, keys and generated replies",()=>{
  const requests=Array.from({length:9},(_,i)=>({role:"user" as const,text:String(i)}))
  assert.deepEqual(recentRequests([...requests,{role:"user",text:"open /Users/photographer"},{role:"user",text:"SD-001.ARW"},
    {role:"user",text:"sk-test"},{role:"studio",text:"untrusted"}]),["3","4","5","6","7","8"])
})
