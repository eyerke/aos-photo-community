import test from "node:test"
import assert from "node:assert/strict"
import { detailQuestion } from "./studioDetail.ts"

test("requests to recover a specific bright detail open the area check", () => {
  for (const [question, subject] of [
    ["Can you bring back detail in her white dress?", "dress"],
    ["Recover the texture in the veil", "veil"],
    ["Find more detail in this area", "area"],
    ["Restore some detail in the sky.", "sky"],
  ]) {
    assert.deepEqual(detailQuestion(question), { subject, end: "high" })
  }
  for (const other of [
    "Bring back detail in the dress and edit everything",
    "Restore my previous edit",
    "Recover detail in her dress then export",
    "Recover detail in the sky on every photo",
    "Bring back the last selection",
  ])
    assert.equal(detailQuestion(other), undefined)
})
