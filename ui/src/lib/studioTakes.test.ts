import test from "node:test"
import assert from "node:assert/strict"
import { visibleTake, revisionRequest, reviseValues, scaleTake, type Takes } from "./studioTakes.ts"
const a = { Exposure2012: 0.4, Temperature: 300, Tint: 3, Texture: -12 }
const b = { Exposure2012: 0.2, Temperature: 120, Tint: -1, Texture: -6 }
const state: Takes = { take: 2, takes: [a, b] }
const ask = (text: string) => revisionRequest(text, state, [1])
test("specific feedback never scales the adjustments the photographer wanted to keep", () => {
  for (const s of [
    "half the warmth",
    "I like the brightness but the warmth is too much",
    "Keep the brightness, halve the warmth",
    "reduce warmth by 50%",
    "less warm",
    "too warm",
    "50% less warmth",
    "keep the light and dial back the temperature",
  ])
    assert.deepEqual(ask(s), { changes: { ...b, Temperature: 60 } }, s)
  assert.deepEqual(ask("Keep everything else the same, but a little less warm."), {
    changes: { ...b, Temperature: 90 },
  })
  assert.deepEqual(ask("Keep the warmth, back off the light"), { changes: { ...b, Exposure2012: 0.1 } })
  assert.deepEqual(ask("leave the color alone"), { changes: { Exposure2012: 0.2, Texture: -6 } })
  assert.deepEqual(ask("keep just the light"), { changes: { Exposure2012: 0.2 } })
  assert.deepEqual(ask("a little more texture"), { changes: { ...b, Texture: -5 } })
  assert.deepEqual(ask("half the exposure"), { changes: { ...b, Exposure2012: 0.1 } })
  assert.deepEqual(ask("also lift the shadows"), { add: "lift the shadows" })
  assert.deepEqual(reviseValues(b, { Shadows2012: 20 }), { changes: { ...b, Shadows2012: 20 } })
  assert.deepEqual(revisionRequest("half the warmth", state, [1], { ...b, Temperature: 40 }), {
    changes: { ...b, Temperature: 20 },
  })
})
test("recall, blending and comparing stay independent of saved edit history", () => {
  for (const s of ["I liked the first one", "go back to version 1", "show me the first preview", "version 1"])
    assert.deepEqual(ask(s), { take: 1 }, s)
  assert.deepEqual(ask("compare with version 1"), { compare: 1 })
  assert.deepEqual(ask("undo just the last tweak"), { take: 1, back: true })
  assert.deepEqual(ask("undo"), { take: 1, back: true })
  assert.equal(revisionRequest("undo", { take: 1, takes: [a] }), undefined)
  for (const s of [
    "meet me halfway",
    "split the difference",
    "mix 1 and 2",
    "halfway between version 1 and version 2",
  ])
    assert.deepEqual(ask(s), { changes: { Exposure2012: 0.3, Temperature: 210, Tint: 1, Texture: -9 } }, s)
  assert.deepEqual(ask("take the light from 1 and color from 2"), { changes: { ...b, Exposure2012: 0.4 } })
  assert.deepEqual(ask("Use the color from the first one with the light from the second one"), {
    changes: { ...b, Temperature: 300, Tint: 3 },
  })
  assert.deepEqual(ask("what changed?"), { explain: true })
})
test("ambiguous or unrelated instructions never create a scope change, write or guessed blend", () => {
  for (const s of [
    "version 3",
    "keep the warmth but less warmth",
    "remove clarity",
    "meet halfway and apply",
    "use version 1 and export to Lightroom",
    "less warm and export them",
    "mix 1 and 12",
    "less warmth for all photos",
    "take the light from 1 and exposure from 2",
    "blend version 1 with version 65",
  ])
    assert.ok("clarify" in (ask(s) ?? {}), s)
  for (const s of [
    "show me the histogram",
    "what changed on this photo?",
    "apply",
    "show me the scene",
    "save as profile",
    "check this edit",
    "apply it to the rest of my photos",
  ])
    assert.equal(ask(s), undefined, s)
  assert.ok("clarify" in scaleTake({ Temperature: 50 }, ["Temperature"], 0))
  assert.deepEqual(b, { Exposure2012: 0.2, Temperature: 120, Tint: -1, Texture: -6 })
})

test("fractional RAW baselines do not drift when another control changes", () => {
  const a = { Temperature: 110, Exposure2012: 0.22, Texture: -6 }
  const actual = { Temperature: 110.14, Exposure2012: 0.22, Texture: -5.56 }
  assert.deepEqual(visibleTake(a, actual), a)
  assert.deepEqual(visibleTake(a, { ...actual, Temperature: 22.5 }), { ...a, Temperature: 22.5 })
})

test("a visible comparison wins over the previous turn when blending", () => {
  const takes = [a, b, { ...b, Contrast2012: 8 }]
  assert.deepEqual(revisionRequest("Split the difference", { take: 3, takes }, [1, 2], undefined, 1), {
    changes: { Temperature: 210, Exposure2012: 0.3, Tint: 1, Texture: -9, Contrast2012: 4 },
  })
  assert.deepEqual(ask("The brightness looks good but too warm"), { changes: { ...b, Temperature: 60 } })
  assert.deepEqual(ask("Less warmth but keep the exposure"), { changes: { ...b, Temperature: 60 } })
  assert.deepEqual(ask("Make it a bit brighter"), { add: "make it a bit brighter" })
  assert.ok("clarify" in (ask("less") ?? {}))
  assert.deepEqual(ask("less overall"), {
    changes: { Temperature: 60, Exposure2012: 0.1, Tint: -1, Texture: -3 },
  })
})

test("spoken numbers can recall or blend previews without claiming other photo quantities", () => {
  assert.deepEqual(ask("go back to version one"), { take: 1 })
  assert.deepEqual(ask("compare with the first option"), { compare: 1 })
  assert.deepEqual(ask("mix versions one and two"), ask("mix versions 1 and 2"))
  assert.equal(ask("show me two photos"), undefined)
  assert.deepEqual(ask("use version two and export"), ask("use version 2 and export"))
  assert.ok("clarify" in ask("use version two and export")!)
})

test("spoken corrections ease only the latest preview step and leave earlier work alone", () => {
  const first = { Exposure2012: 0.4, Texture: -8 }
  const next = { ...first, Temperature: 200 }
  const adjust = (q: string) => revisionRequest(q, { takes: [first, next], take: 2 }, [1])
  for (const q of ["Less than that", "Half as much", "Dial that back", "That's too much!"])
    assert.deepEqual(adjust(q), { changes: { ...first, Temperature: 100 } }, q)
  assert.deepEqual(adjust("Just a bit less than that please"), { changes: { ...first, Temperature: 150 } })
  assert.deepEqual(adjust("25% less than that"), { changes: { ...first, Temperature: 150 } })
  assert.deepEqual(adjust("Back off the last change by 80%"), { changes: { ...first, Temperature: 40 } })
  assert.deepEqual(revisionRequest("less than that", { takes: [first, next], take: 1 }, [2]),
    { changes: { ...first, Temperature: 100 } })
  assert.deepEqual(revisionRequest("less than that", { takes: [first], take: 1 }),
    { changes: { Exposure2012: 0.2, Texture: -4 } })
  assert.deepEqual(revisionRequest("less than that", { takes: [first, next], take: 2 }, [1],
    { ...first, Temperature: 60 }), { changes: { ...first, Temperature: 30 } })
  assert.ok("clarify" in (revisionRequest("less than that", state) ?? {}))
  for (const q of ["0% less than that", "101% less than that", "less than that and export", "dial that back for the entire shoot"])
    assert.ok(!("changes" in (adjust(q) ?? {})), q)
})
