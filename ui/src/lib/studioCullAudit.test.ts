import test from "node:test"
import assert from "node:assert/strict"
import { auditFollowup, checkFlagPreview, auditQuestion, auditReport } from "./studioCullAudit.ts"
import { checkKeep, type KeepImpact } from "./shortlistKeep.ts"

test("A missed-photo question uses explicit culling scope, never a batch or edit", () => {
  for (const q of [
    "What did I miss in my cull?",
    "Check my cull",
    "Audit the shortlist",
    "Look for missed moments",
  ])
    assert.equal(auditQuestion(q, false), "all", q)
  for (const [q, focus] of [
    ["Show me missing 5-star photos", "stars"],
    ["What did I miss?", "all"],
    ["What should I check first?", "all"],
    ["Find uncovered bursts", "bursts"],
    ["Show me the time gaps", "time"],
  ]) {
    assert.equal(auditQuestion(q, false), undefined, q)
    assert.equal(auditQuestion(q, true), focus, q)
  }
  for (const q of [
    "Check my cull and apply",
    "Audit my edited frames",
    "Check the shortlist from the reception",
    "Find the missed photos of Chris",
    "Change the time gaps",
    "Add all of these",
  ])
    assert.equal(auditQuestion(q, true), undefined, q)
})

test("Audit caveats, overlaps and next review are explicit", () => {
  const s = {
    total: 120,
    flagged: 10,
    unscored: 5,
    fiveStarOutside: 5,
    gapPeriods: 4,
    untimed: 9,
    missingBursts: 2,
    ungrouped: 7,
    flaggedEyeWarnings: 1,
    flaggedEyesUncertain: 2,
    flaggedSoft: 3,
    candidates: 5,
    stars: 5,
    time: 2,
    bursts: 2,
  }
  const report = auditReport(s)
  assert.match(report, /start with 2 gaps in coverage/)
  assert.match(report, /5 photos to review/)
  assert.match(report, /5 unscored/)
  assert.match(report, /9 without time/)
  assert.match(report, /7 ungrouped/)
  assert.match(report, /2 with uncertain eyes/)
  assert.match(auditReport({ ...s, stars: 0, time: 0, bursts: 0, candidates: 0 }), /No eligible additions/)
})

test("Unknown, missing or contradictory required photos block confirmation", () => {
  const ids = new Set(["a", "b", "c", "d"])
  const request = { source: "stars" as const }
  const impact: KeepImpact = {
    ids: ["a", "b"],
    recovered_ids: ["a"],
    displaced_ids: ["c"],
    extra_ids: [],
    warning_ids: ["a"],
    exception_ids: [],
  }
  const plan = { selected_ids: ["a", "b"], warning_ids: ["a"], five_star_ids: ["a", "b"] }
  checkKeep(request, { ...plan, must_keep: impact }, ids)
  assert.throws(() => checkKeep(request, plan, ids))
  assert.throws(() => checkKeep(undefined, { ...plan, must_keep: impact }, ids))
  assert.throws(() =>
    checkKeep({ source: "photos", photos: ["a", "c"] }, { ...plan, must_keep: impact }, ids),
  )
  for (const bad of [
    { ids: ["a"] },
    { ids: ["a", "c"] },
    { ids: ["b", "b"] },
    { warning_ids: [] },
    { exception_ids: ["d"] },
    { displaced_ids: ["b"] },
    { recovered_ids: null },
    { extra_ids: ["b"] },
  ]) {
    assert.throws(() => checkKeep(request, { ...plan, must_keep: { ...impact, ...bad } }, ids))
  }
})

test("Spoken choices refer to displayed numbers or explicit selections across pages, never a commit", () => {
  const page = { visible: ["a", "b", "c", "d", "e"], marked: ["x", "b"], start: 1, total: 5 }
  for (const q of [
    "Bring back 2 and 4, keep me at 150.",
    "Put the second and the fourth back but keep the same count",
    "Swap in #2 & #4",
    "Bring back 2 and 4, keep 150 total",
    "Add #2 and #4 and keep it to 150",
    "Bring back the second one and fourth, don't change the count",
    "Include photos 2, 4 and stay at 150 photos",
  ]) {
    assert.deepEqual(auditFollowup(q, page, 150), { ids: ["b", "d"], exchange: true }, q)
  }
  assert.deepEqual(auditFollowup("Add the first and last", page, 150), { ids: ["a", "e"], exchange: false })
  assert.deepEqual(auditFollowup("Bring back my selection, keep it at 1,250", page, 1250), {
    ids: ["x", "b"],
    exchange: true,
  })
  const later = { ...page, marked: [], start: 7, total: 11 }
  assert.deepEqual(auditFollowup("Bring back 8 and 11", later, 150), { ids: ["b", "e"], exchange: false })
  assert.deepEqual(auditFollowup("Bring back all on this page", later, 150), {
    ids: page.visible,
    exchange: false,
  })
  for (const q of [
    "Keep 8",
    "Add 9",
    "Bring back all",
    "Add these",
    "Bring back 6",
    "Add the selected",
    "Swap in 1, 2",
    "Bring back 7 and 7",
    "Bring back 8, keep me at 723",
    "Bring back 8 and apply now",
    "Add 7 and delete the others",
    "Bring back 7, keep me at 1,50",
  ]) {
    const answer = auditFollowup(q, later, 150)
    assert.ok(answer && "error" in answer, q)
  }
  for (const q of [
    "Change exposure",
    "Keep 723 photos",
    "Edit 2 and 4",
    "Check my cull",
    "Undo shortlist",
    "Add warmth",
    "Apply now",
    "Flag DSC002.ARW",
  ])
    assert.equal(auditFollowup(q, page, 150), undefined, q)
})

test("A swap review needs a complete, unchanged, disjoint list of returning, outgoing and retained flags", () => {
  const photos = new Set(["a", "b", "c", "d", "e"])
  const p = {
    ids: ["a", "b"],
    before: 150,
    after: 150,
    leaving: ["c", "d"],
    retained: ["e", "e"],
    approval: "fresh",
    undo: null,
  }
  checkFlagPreview(p, 150, p.ids, true, photos)
  assert.throws(() => checkFlagPreview(p, 150, p.ids, false, photos))
  for (const wrong of [
    { after: 152 },
    { leaving: ["c"] },
    { leaving: ["c", "c"] },
    { retained: ["a", "e"] },
    { leaving: ["a", "c"] },
    { retained: ["e", "unknown"] },
    { retained: undefined },
    { ids: ["b", "a"] },
    { approval: "" },
    { retained: ["d", "e"] },
  ])
    assert.throws(() => checkFlagPreview({ ...p, ...wrong }, 150, p.ids, true, photos))
})
