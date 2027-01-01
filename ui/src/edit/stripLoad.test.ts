import assert from "node:assert/strict"
import test from "node:test"
import {orderForReview} from "./stripLoad.ts"

test("filmstrip follows travel on ties, even at a virtual window offset",()=>{
  for(const [dir,order] of [[1,[91,92,89,88]],[-1,[89,88,91,92]]] as const){
    assert.deepEqual(orderForReview([88,89,91,92],90,dir),order)
  }
  assert.deepEqual(orderForReview([7,5,6],-1,1),[5,6,7])
})
