import test from "node:test"
import assert from "node:assert/strict"
import { chooseBurst, burstChanges, burstReceipt } from "./burstChoices.ts"

test("Keeping more than one shows the expanded count and never counts the same photo twice", () => {
  const one = chooseBurst({}, "a", "b", "extra")
  const both = chooseBurst(one, "a", "c", "extra")
  const switched = chooseBurst(both, "a", "b", "switch")
  assert.deepEqual(burstChanges(one, 2).request, { swaps: [], additions: [["a", "b"]], flagged_after: 3 })
  assert.equal(burstChanges(both, 2).after, 4)
  assert.deepEqual(burstChanges(switched, 2).request, {
    swaps: [["a", "b"]],
    additions: [["a", "c"]],
    flagged_after: 3,
  })
  assert.deepEqual(burstChanges(chooseBurst(switched, "a", "b", "extra"), 2).request, {
    swaps: [],
    additions: [
      ["a", "c"],
      ["a", "b"],
    ],
    flagged_after: 4,
  })
  assert.deepEqual(burstChanges(chooseBurst(switched, "a", "b", "current"), 2).request, {
    swaps: [],
    additions: [["a", "c"]],
    flagged_after: 3,
  })
  assert.deepEqual(burstChanges(chooseBurst(switched, "a", "c", "remove"), 2).request, {
    swaps: [["a", "b"]],
  })
  assert.deepEqual(chooseBurst(one, "a", "b", "extra"), {})
})
test("One replacement per flag, independent removal and accurate receipts", () => {
  const state = chooseBurst(
    chooseBurst(chooseBurst({}, "a", "b", "switch"), "d", "e", "extra"),
    "a",
    "c",
    "switch",
  )
  assert.deepEqual(burstChanges(state, 20).request, {
    swaps: [["a", "c"]],
    additions: [["d", "e"]],
    flagged_after: 21,
  })
  assert.deepEqual(burstChanges(chooseBurst(state, "a", "c", "remove"), 20).request, {
    swaps: [],
    additions: [["d", "e"]],
    flagged_after: 21,
  })
  assert.equal(
    burstReceipt({ added: 2, swapped: 1, undo: "t", flagged: 22 }),
    "Switched 1 photo · Added 2 photos · 22 flagged",
  )
  assert.equal(burstReceipt({ added: 1, swapped: 0, undo: "t", flagged: 21 }), "Added 1 photo · 21 flagged")
  assert.equal(burstReceipt({ swapped: 1, undo: "t", flagged: 20 }), "Switched 1 photo · 20 flagged")
})

import { namedBurst } from "./burstChoices.ts"
test("Studio understands named choices locally without misreading the order or accepting compound edits", () => {
  assert.deepEqual(namedBurst("Please keep both ATR00333 and ATR00334."), {
    intent: "both",
    names: ["ATR00333", "ATR00334"],
  })
  assert.deepEqual(namedBurst('Keep "Wedding 0321.ARW" & "Wedding 0322.ARW"'), {
    intent: "both",
    names: ["Wedding 0321.ARW", "Wedding 0322.ARW"],
  })
  const expected = { intent: "replace", names: ["DSC0005", "DSC0010.NEF"] }
  assert.deepEqual(namedBurst("Replace DSC0005 with DSC0010.NEF"), expected)
  assert.deepEqual(namedBurst("Use DSC0010.NEF instead of DSC0005"), expected)
  for (const q of [
    "Keep both IMG_012 and IMG_013 and export",
    "Replace DSC0223 with DSC0223",
    "Keep both ./IMG012 and IMG013",
    "Keep both IMG012, IMG013 and IMG014",
  ])
    assert.equal(namedBurst(q), "clarify", q)
  for (const q of [
    "Keep more than one expression from this burst",
    "Make my face brighter",
    "Keep both edits",
    "Keep 100 photos across the day",
    "Keep photos and videos",
    "Use a warmer look instead of teal",
  ])
    assert.equal(namedBurst(q), undefined, q)
})
