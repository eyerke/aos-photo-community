import assert from "node:assert/strict"
import test from "node:test"
import { adjustmentDelta } from "./format.ts"

test("Changed excludes rounding noise on untouched adjustments", () => {
  assert.equal(adjustmentDelta("Temperature", 6471.7, 6471.7018), 0)
  assert.equal(adjustmentDelta("Exposure2012", .48, .4757), 0)
  assert.equal(adjustmentDelta("Shadows2012", -.001, 0), 0)
})

test("Changed counts a visible step even across a rounding boundary", () => {
  assert.equal(adjustmentDelta("Temperature", 6472.5, 6472.49), 1)
  assert.equal(adjustmentDelta("Contrast2012", -1, -.49), -1)
  assert.equal(adjustmentDelta("Exposure2012", .59, .4757).toFixed(2), "0.11")
})
