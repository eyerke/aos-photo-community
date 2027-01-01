import test from "node:test"
import assert from "node:assert/strict"
import { receptionReview, sceneCommand, chooseScene } from "./studioScenes.ts"

const frames = [
  { id: "a", captured_at: "2026-01-03T17:59:00" },
  { id: "b", captured_at: "2026-01-03T18:01:05" },
  { id: "c", captured_at: "2026-01-03T18:04:15" },
  { id: "d" },
]
const matches = [
  { id: "a", role: "Wedding cake", cue: "cake", review: false },
  { id: "b", role: "Music", cue: "music", review: false },
  { id: "c", role: "Cake", cue: "cake", review: true },
  { id: "d", role: "Other" },
  { id: "ref", role: "Music", cue: "music", review: false },
]
const allowed = frames.map((f) => f.id)
const scene = receptionReview("reception", allowed, matches)!
test("scene review starts with direct evidence within the eligible snapshot", () => {
  assert.deepEqual(scene.picked, ["a", "b"])
  assert.deepEqual(
    scene.matches.map((f) => f.id),
    allowed,
  )
  assert.equal(receptionReview("flowers", allowed, matches), undefined)
  assert.equal(receptionReview("reception", [], matches), undefined)
  assert.deepEqual(receptionReview("reception", ["c", "c", "d"], matches)?.picked, [])
})
test("refining a review never adds unchecked neighbors or removed photos", () => {
  const cmd = (q: string, s = scene) => sceneCommand(s, q, frames)!
  const only = cmd("Please just the cake.")
  assert.deepEqual(only.picked, ["a"])
  assert.deepEqual(cmd("leave out dancing").picked, ["a"])
  assert.deepEqual(cmd("show uncertain photos", only).picked, ["a"])
  assert.equal(cmd("show uncertain photos", only).tab, "uncertain")
  assert.deepEqual(cmd("undo selection", only).picked, scene.picked)
  assert.deepEqual(cmd("only the cake", chooseScene(scene, ["b", "c"])).picked, ["c"])
  assert.deepEqual(cmd("restore suggestions", chooseScene(scene, ["c"])).picked, scene.picked)
  assert.deepEqual(cmd("just the band", only).picked, [])
  assert.deepEqual(cmd("only the cake and all other photos", only).picked, ["a"])
  assert.equal(cmd("show the histogram"), undefined)
})
test("clock filters distinguish noon, reject uncertain ranges and preserve manual removals", () => {
  const cmd = (q: string) => sceneCommand(scene, q, frames)!
  assert.deepEqual(cmd("only after 6 pm").picked, ["b"])
  assert.deepEqual(cmd("between 5:55 pm and 6 pm").picked, ["a"])
  assert.deepEqual(cmd("before 12pm").picked, [])
  assert.deepEqual(cmd("from 17:59 to 18:01").picked, ["a", "b"])
  assert.deepEqual(cmd("after 12am").picked, ["a", "b"])
  for (const q of [
    "after 6",
    "after 6:65 am",
    "between 7pm and 6pm",
    "before 13pm",
    "after 25:13",
    "from 6pm to 7pm or the rest",
  ]) {
    assert.match(cmd(q).note!, /unchanged/)
    assert.deepEqual(cmd(q).picked, scene.picked)
  }
  const next = [{ ...frames[0], captured_at: "2026-01-04T18:59:00" }, frames[1]]
  assert.match(sceneCommand(scene, "after 6 pm", next)!.note!, /multiple dates/)
})
