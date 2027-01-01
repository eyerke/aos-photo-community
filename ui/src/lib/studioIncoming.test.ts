import test from "node:test"
import assert from "node:assert/strict"
import { addedPhotos, incomingRequest, incomingPlan } from "./studioIncoming.ts"

test("Only additions can resolve those. Ambiguous, negative and mixed scopes cannot become edits", () => {
  assert.equal(incomingRequest("Brighten those"), undefined)
  assert.equal(incomingRequest("Brighten those", "shortlist")?.type, "clarify")
  for (const text of [
    "Brighten just those",
    "Brighten them",
    "Make these brighter",
    "Make just the photos we brought back brighter",
    "Brighten the newly flagged photos",
    "Brighten my latest additions",
  ]) {
    assert.deepEqual(incomingRequest(text, "incoming"), {
      type: "adjust",
      changes: { Exposure2012: 0.18 },
      preserve: [],
    })
  }
  assert.equal(incomingRequest("Make the ones you swapped in warmer")?.type, "adjust")
  assert.equal(incomingRequest("Show me the photos we just added")?.type, "inspect")
  for (const text of [
    "Do not brighten the newly added images",
    "Brighten just those and the rest",
    "Make the first two of those warmer",
    "Make the ones we brought back warmer except 3",
    "Apply my look to those",
  ])
    assert.equal(incomingRequest(text, "incoming")?.type, "clarify")
  assert.equal(incomingRequest("Undo shortlist", "incoming"), undefined)
  assert.equal(incomingRequest("Brighten the whole shoot", "incoming"), undefined)
})

test("Additions retain every member and skip the active frame. A first edit can only target that exact group", () => {
  const frames = Array.from({ length: 7 }, (_, i) => ({
    id: String(i),
    filename: i + ".ARW",
    pick: 1,
    edited: 1,
    rating: 0,
  }))
  const c = { sourceScope: "added:" + "f".repeat(64), ids: ["5", "2", "3", "4", "1", "6"] }
  const q = "Make these warmer"
  const r = incomingRequest(q, "incoming")
  assert.ok(r?.type === "adjust")
  const plan = incomingPlan(c, frames, r, ["Tint"], q)
  assert.equal(plan.target, "5")
  assert.equal(plan.intent, "adjust")
  assert.deepEqual(plan.group, c.ids)
  assert.deepEqual(plan.preserve, ["Tint"])
  assert.equal(plan.sourceScope, c.sourceScope)
  assert.throws(() => incomingPlan(c, frames, r, ["Temperature"], q))
  frames[6].edited = 0
  assert.equal(incomingPlan(c, frames, r, [], q).intent, "starter")
  for (const ids of [[], ["5", "5"], ["5", "missing"]])
    assert.throws(() => addedPhotos({ ...c, ids }, frames))
  assert.throws(() => addedPhotos({ ...c, sourceScope: "shortlist" }, frames))
  frames[6].pick = 0
  assert.throws(() => incomingPlan(c, frames, r, [], q))
})
