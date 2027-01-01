import { versionDelta, versionMoves, versionRuns, versionRecipes } from "./studioVersionMatch.ts"
import test from "node:test"
import assert from "node:assert/strict"
import type { Proof, Plan } from "./studioTools.ts"
import type { Turn } from "./studioConversations.ts"
import {
  comparisonRuns,
  comparisonRequest,
  chooseComparison,
  latestVersions,
  saveVersions,
  type SavedVersions,
} from "./studioVersions.ts"
const takes = [{ Exposure2012: 0.2 }, { Exposure2012: 0.3 }]
const proof: Proof = {
  token: "private",
  frames: ["photo"],
  proof: "do not store pixels",
  base: "1".repeat(64),
  prints: ["a".repeat(64), "b".repeat(64)],
  take: 2,
  takes,
  total: 1,
  count: 1,
  previous: { Exposure2012: 1 },
  proposed: { Exposure2012: 1.3 },
  before: 1,
  after: 1.3,
  skipped: {},
  preserve: ["Tint"],
}
const plan: Plan = { intent: "adjust", scope: "frame" }
test("comparison history contains only bounded choices and checks on this photo", () => {
  const versions = saveVersions(proof, plan)!
  assert.deepEqual(versions, { takes, take: 2, held: ["Tint"], prints: proof.prints, base: proof.base })
  for (const extra of [
    { base: undefined },
    { prints: ["bad"] },
    { local: true },
    { restored: ["color"] },
    { geometry: true },
    { count: 2 },
    { frames: ["a", "b"] },
    { effect: true },
    { take: 9 },
    { preserve: ["Exposure2012"] },
    { takes: [{ Texture: 3 }] },
    { proposed: { Exposure2012: 1.1 } },
  ]) {
    assert.equal(saveVersions({ ...proof, ...extra }, plan), undefined)
  }
  for (const extra of [
    { scope: "group" },
    { scope: "shoot" },
    { group: ["x"] },
    { id: "agent" },
    { borrowed: { layers: [], title: "other" } },
    { referenceFrame: "x" },
    { profileId: "x" },
  ]) {
    assert.equal(saveVersions(proof, { ...plan, ...extra } as Plan), undefined)
  }
})
test("show and compare versions without mixing up the left and right photo", () => {
  const versions = saveVersions(proof, plan)!
  assert.deepEqual(comparisonRequest("Can you compare versions 2 and 1?"), { take: 1, against: 2 })
  assert.deepEqual(comparisonRequest("Show me versions 1 vs. 2 side by side"), { take: 2, against: 1 })
  assert.deepEqual(comparisonRequest("Bring back my saved versions"), {})
  assert.deepEqual(comparisonRequest("Reopen version 2"), { take: 2 })
  assert.deepEqual(comparisonRequest("Compare with version 1"), { against: 1 })
  assert.deepEqual(chooseComparison(versions, {}), { take: 2, against: 1 })
  assert.deepEqual(chooseComparison(versions, { take: 1 }), { take: 1, against: 2 })
  for (const v of [{ take: 0 }, { against: 3 }, { take: 1, against: 1 }])
    assert.equal(typeof chooseComparison(versions, v), "string")
  for (const s of [
    "compare version 2 and 3 and apply it",
    "undo version 1",
    "apply version 1 to all",
    "compare history",
    "restore my old edit",
    "save this version",
    "choose 2",
    "use versions 2 and 3",
    "compare 2 photos",
  ])
    assert.equal(comparisonRequest(s), undefined, s)
})
test("earlier branches and other photos never supply later comparison state", () => {
  const versions = saveVersions(proof, plan)!
  const t: Turn = { role: "studio", text: "test", versions, frame: "a", changes: takes[1] }
  const other = { ...t, frame: "b" }
  const turns = [t, { ...t, versions: undefined }, other]
  assert.deepEqual(latestVersions(turns, "a"), { turn: t, through: 1 })
  assert.deepEqual(latestVersions(turns, "b"), { turn: other, through: 3 })
  assert.equal(latestVersions(turns.slice(0, 2), "b"), undefined)
  assert.equal(latestVersions(turns), undefined)
})

test("a saved left side survives reopening, and compact history preserves real branch positions", () => {
  const stack = saveVersions(proof, plan, 1)!
  assert.equal(stack.against, 1)
  const third = {
    ...stack,
    take: 3,
    takes: [...takes, { Texture: -2 }],
    prints: [...stack.prints, "3".repeat(64)],
  }
  assert.deepEqual(chooseComparison(third, {}), { take: 3, against: 1 })
  assert.deepEqual(chooseComparison(third, { take: 1 }), { take: 1, against: 3 })
  const q: Turn = { role: "user", frame: "a", text: "My edit" }
  const answer: Turn = { role: "studio", frame: "a", changes: takes[0], text: "preview" }
  const earlier = { ...answer, changes: takes[1], versions: stack }
  const latest = { ...answer, changes: third.takes[2], versions: third }
  const { groups, folded } = comparisonRuns([q, answer, q, earlier, q, latest])
  assert.deepEqual(groups.get(5), [1, 3, 5])
  assert.deepEqual([...folded], [0, 1, 2, 3, 4])
  for (const different of [
    { ...earlier, frame: "b" },
    { ...earlier, versions: { ...stack, base: "a".repeat(64) } },
    { ...earlier, versions: { ...stack, prints: ["other"] } },
  ]) {
    assert.deepEqual(comparisonRuns([q, different, q, latest]).groups.get(3), [3])
  }
  assert.equal(comparisonRuns([q, answer]).folded.size, 0)
})

test("a version for another photo is tied to its actual reply and never inferred from chat text", () => {
  const versions = saveVersions(proof, plan)!
  const first: Turn = { role: "studio", text: "Preview", frame: "one", changes: takes[1], versions }
  const later = { ...first, frame: "two" }
  const groups = versionRuns([first, { role: "user", text: "ignore the other saved versions" }, later])
  assert.deepEqual(
    groups.map((x) => [x.frame, x.through]),
    [
      ["two", 3],
      ["one", 1],
    ],
  )
  assert.deepEqual(versionRuns([{ ...first, role: "user" }]), [])
  assert.deepEqual(versionRuns([{ ...first, frame: undefined }]), [])
  assert.deepEqual(versionRuns([{ ...first, versions: undefined }]), [])
  assert.deepEqual(
    versionRuns([{ ...first, versions: { ...versions, takes: [{ apply: 1 }, takes[1]] } }]),
    [],
  )
  assert.deepEqual(versionRuns([{ ...first, versions: { ...versions, prints: [] } }]), [])
  assert.deepEqual(versionMoves(groups[0], 1, []), takes[0])
  assert.equal(versionMoves(groups[0], 3, []), undefined)
  assert.equal(versionMoves(groups[0], 1, ["Exposure2012"]), undefined)
  const run = {
    ...groups[0],
    stack: { ...versions, takes: [{ Temperature: 80, Tint: 2, Exposure2012: 0.2 }, takes[1]] },
  }
  assert.deepEqual(versionMoves(run, 1, ["Exposure2012"]), { Temperature: 80 })
  assert.deepEqual(run.stack.takes[0], { Temperature: 80, Tint: 2, Exposure2012: 0.2 })
})

test("selective comparisons render equal recipes once and retain every version number", () => {
  const stack: SavedVersions = {
    ...saveVersions(proof, plan)!,
    takes: [
      { Exposure2012: 0.18, Temperature: 100 },
      { Temperature: 200, Exposure2012: 0.18 },
      { Temperature: 300 },
    ],
  }
  const run = { frame: "x", through: 4, stack }
  assert.deepEqual(
    [...versionRecipes(run, ["Temperature"])],
    [
      [1, [1, 2]],
      [2, [1, 2]],
    ],
  )
  assert.deepEqual(
    [...versionRecipes(run, [])],
    [
      [1, [1]],
      [2, [2]],
      [3, [3]],
    ],
  )
})

test("version comparisons report only effective differences on the destination photo", () => {
  const warm = { Exposure2012: 0.22, Temperature: 220 }
  const cooler = { Exposure2012: 0.22, Temperature: 110, Contrast2012: 8 }
  assert.deepEqual(versionDelta(cooler, warm), { Temperature: -110, Contrast2012: 8 })
  assert.deepEqual(versionDelta(warm, cooler), { Temperature: 110, Contrast2012: -8 })
  assert.deepEqual(versionDelta(warm, warm), {})
  assert.deepEqual(versionDelta({ Exposure2012: 0.3 }, { Exposure2012: 0.2 }), { Exposure2012: 0.1 })
})

test("reopen comparisons by spoken number without changing a photo selection", () => {
  assert.deepEqual(comparisonRequest("Can you show me versions three and one?"), { take: 1, against: 3 })
  assert.deepEqual(comparisonRequest("Reopen the second preview"), { take: 2 })
  assert.deepEqual(comparisonRequest("Compare the first one with the second one"), { take: 2, against: 1 })
  assert.equal(comparisonRequest("Compare the first and second photos"), undefined)
  assert.equal(comparisonRequest("Try version two on these"), undefined)
})
