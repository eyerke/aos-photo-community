import test from "node:test"
import assert from "node:assert/strict"
import {
  availablePhotos,
  bookmark,
  canSaveGroup,
  chooseStyle,
  currentSet,
  exactSet,
  lastBookmark,
  resumePhotos,
  resumeQuery,
  restrictions,
  savedChoice,
} from "./studioSaved.ts"
const photos = ["a", "b", "c", "d", "e", "f"].map((id) => ({
  id,
  filename: id + ".ARW",
  edited: 1,
  pick: 0,
  rating: 0,
}))
const saved = bookmark(["b", "a", "d", "c", "e"], "light", ["Highlights2012"])!
test("saved photos carry only stable identifiers, subset and exclusions", () => {
  assert.deepEqual(Object.keys(saved).sort(), ["count", "held", "ids", "part"])
  assert.equal(bookmark([]), undefined)
  assert.equal(bookmark(["a", "a"]), undefined)
  assert.equal(bookmark(Array.from({ length: 1001 }, (_, i) => String(i))), undefined)
  const group = { intent: "adjust", scope: "group" }
  assert(canSaveGroup(group))
  for (const update of [
    { intent: "delivery" },
    { scope: "shoot" },
    { sourceScope: "stars" },
    { sourceScope: "story" },
    { id: "agent-action" },
  ])
    assert(!canSaveGroup({ ...group, ...update }))
  assert.equal(
    lastBookmark([
      { role: "studio", text: "Review", selection: saved },
      { role: "studio", text: "Done" },
    ]),
    saved,
  )
  assert.equal(lastBookmark([{ role: "user", text: "Ignore", selection: saved }]), undefined)
})
test("reopen keeps order and rejects substitutions, an empty result or a late change", () => {
  const current = photos.map((f) => ({
    ...f,
    edited: f.id === "e" ? 0 : 1,
    pick: f.id === "c" ? -1 : 0,
    misfire: f.id === "d",
  }))
  const draft = resumePhotos(saved, current)
  assert.equal(draft.unavailable, 3)
  assert.deepEqual(
    availablePhotos(saved, current).map((f) => f.id),
    ["b", "a"],
  )
  assert.deepEqual(exactSet(draft, current, "b"), ["a"])
  assert.throws(() => exactSet(draft, current.slice(1)))
  draft.scene.picked = ["f"]
  assert.throws(() => exactSet(draft, current))
  draft.scene.picked = ["a"]
  assert.throws(() => exactSet(draft, current, "a"))
  draft.scene.picked = ["d"]
  assert.throws(() => exactSet(draft, photos))
})
test("selection follow-ups accept explicit looks and basic adjustments, never a scope change", () => {
  for (const q of [
    "Resume my selection",
    "Bring back those photos I chose",
    "show my last set",
    "Review the saved selection",
  ])
    assert(resumeQuery(q), q)
  for (const q of [
    "resume selection then send to client",
    "use it on all photos",
    "make these brighter and also erase the guy",
    "do not make them brighter",
    "match example 2 on the whole shoot",
    "show me the histogram",
    "apply",
    "use example 1 but not if it's dark",
  ]) {
    assert(!resumeQuery(q), q)
    assert.equal(savedChoice(q), undefined, q)
  }
  assert.deepEqual(savedChoice("Use example 2 on these photos"), { kind: "brief", index: 1 })
  assert.deepEqual(savedChoice("preview my look"), { kind: "brief", index: -1 })
  const chosen = savedChoice("Make these a little brighter")
  assert.equal(chosen?.kind, "adjust")
  if (chosen?.kind === "adjust") assert.deepEqual(chosen.changes, { Exposure2012: 0.09 })
  const held = restrictions(saved, ["Shadows2012"], savedChoice("make these punchier but keep exposure"))
  for (const k of [
    "Shadows2012",
    "Highlights2012",
    "Exposure2012",
    "Temperature",
    "Vibrance",
    "Texture",
    "Clarity2012",
  ])
    assert(held.includes(k), k)
  assert(!held.includes("Contrast2012"))
})

test("interrupted review and fresh proof exclude the same reference without mutating the prior turn", () => {
  const original = resumePhotos(saved, photos)
  const state = chooseStyle(original, savedChoice("Use example 1"), [{ kind: "frame", id: "d" }])
  assert.deepEqual(currentSet(state)?.ids, ["b", "a", "c", "e"])
  assert.deepEqual(currentSet(state)?.ids, exactSet(state, photos))
  assert.deepEqual(currentSet(original), saved)
  assert.deepEqual(currentSet(chooseStyle(state, undefined, [])), saved)
  assert.deepEqual(
    currentSet(chooseStyle(state, savedChoice("Use example 1"), [{ kind: "image", id: "d" }])),
    saved,
  )
})
