import test from "node:test"
import assert from "node:assert/strict"
import {manualMoves, tryMove} from "./sceneTrials.ts"

const exposure={id:"one",camera:"A",scene:"ambient",field:"Exposure2012",change:.2,
  trained:9,held:3,before:.3,after:.1} as const

test("a second suggestion for the same control retains the original manual value",()=>{
  const first=tryMove({},{Exposure2012:-.1},exposure)
  const second={...exposure,id:"two",change:.3}
  const next=tryMove(first.trials,first.moves,second)
  assert.equal(next.moves.Exposure2012,.3)
  const restored=tryMove(next.trials,{...next.moves,Tint:4},second)
  assert.deepEqual(restored,{moves:{Exposure2012:-.1,Tint:4},trials:{}})
  assert.equal(first.moves.Exposure2012,.2)
})

test("undo restores an absent control and protects other changes",()=>{
  const first=tryMove({},{},exposure)
  const other=manualMoves(first.trials,{...first.moves,Temperature:250},"Temperature")
  assert.deepEqual(tryMove(other.trials,other.moves,exposure),{moves:{Temperature:250},trials:{}})
  assert.deepEqual(manualMoves(first.trials,{},undefined),{moves:{},trials:{}})
  assert.deepEqual(manualMoves(first.trials,{Exposure2012:.2},"Exposure2012").trials,{})
})

test("loading chat and Edit one together cannot merge their private layout selectors",async()=>{
  const {readFile}=await import("node:fs/promises")
  async function selectors(file:string){
    const css=await readFile("src/styles/"+file+".css","utf8")
    return new Set(css.match(/\.sc-[\w-]+/g))
  }
  const chat=await selectors("studio-stage")
  const editor=await selectors("scene-studio")
  assert.ok(chat.size && editor.size)
  assert.deepEqual([...editor].filter(name=>chat.has(name)),[])
})
