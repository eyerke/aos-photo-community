import test from "node:test"
import assert from "node:assert/strict"
import {
  cullReport,
  cullStatusQuestion,
  alternativesQuestion,
  shortlistQuestion,
  shortlistUndo,
  timeCheckQuestion,
} from "./studioShortlist.ts"

test("Ask locally about the exact shortlist before looking at stories or edit intent", () => {
  for (const text of [
    "Choose the best 100 photos from this shoot",
    "Shortlist 40",
    "Give me 1 photo from this shoot",
    "Choose 50 photos of the bride",
    "Top 150",
    "Give me 100 photos with variety",
    "Cull this wedding down to 100 photos",
    "Please keep up to 20% with variety",
    "Make a 40-photo shortlist",
    "Keep 20% from the whole day without blinks",
    "Shortlist 100 photos across the day",
    "Show me my best 40 photos",
    "Select the top 100 and export",
  ])
    assert.equal(shortlistQuestion(text), true, text)
  for (const text of [
    "Build a 40-photo story",
    "Find 10 photos",
    "Make it 10% brighter",
    "Select version 2",
    "Try profile 2 on the shortlist",
    "Edit 5-star photos",
    "Export the shortlist as 1200px JPEGs",
    "Make a 4x5 crop",
  ])
    assert.equal(shortlistQuestion(text), false, text)
})
test("A generic undo belongs to the most recent approval only", () => {
  assert.equal(shortlistUndo("Undo", false), false)
  assert.equal(shortlistUndo("Undo", true), true)
  assert.equal(shortlistUndo("Undo my last shortlist", false), true)
  assert.equal(shortlistUndo("Undo the lighting", true), false)
})

test("Alternatives compare captured frames on a specific flag or existing shortlist only", () => {
  for (const prompt of [
    "Compare burst alternatives",
    "Check my shortlist for better expressions",
    "Review the close calls",
    "Show me alternatives for my flagged photos",
  ])
    assert.equal(alternativesQuestion(prompt), "flags", prompt)
  for (const prompt of [
    "Is there a better frame for this?",
    "Compare alternatives for this photo",
    "Show me other captures from this frame",
  ])
    assert.equal(alternativesQuestion(prompt), "photo", prompt)
  for (const prompt of [
    "Compare alternatives from the reception",
    "Show me better expressions for my 5 stars",
    "Find better frames and export",
  ])
    assert.equal(alternativesQuestion(prompt), "clarify", prompt)
  for (const prompt of [
    "Compare nearby story alternatives",
    "Compare edits",
    "Swap this face",
    "Make a shortlist of 100",
    "Find a better exposure",
  ])
    assert.equal(alternativesQuestion(prompt), undefined, prompt)
})

test("Eye and long-burst requests never quietly include a narrower group", () => {
  assert.equal(alternativesQuestion("Show me possible blinks with alternatives"), "eyes")
  assert.equal(alternativesQuestion("Compare open-eye alternatives"), "eyes")
  assert.equal(alternativesQuestion("Review long bursts in my shortlist"), "long")
  assert.equal(alternativesQuestion("Review long bursts from the reception"), "clarify")
})

test("Check camera times is strictly a whole-shoot inspection", () => {
  for (const message of [
    "Check for split bursts",
    "Are my camera clocks off?",
    "Check my camera times",
    "Show me time jumps across the whole shoot",
  ])
    assert.ok(timeCheckQuestion(message))
  for (const message of [
    "Check for split bursts at the reception",
    "Check camera times and sync them",
    "Fix the camera clocks",
    "Review my shortlist",
    "Check my captured edits",
  ])
    assert.ok(!timeCheckQuestion(message))
})

test("Keep several expressions opens only the requested scope and never chooses a frame", () => {
  for (const q of [
    "Keep both photos in this burst",
    "Can I keep more than one expression from this moment?",
    "Let me keep several frames from the current burst",
  ])
    assert.equal(alternativesQuestion(q), "photo")
  assert.equal(alternativesQuestion("Show me bursts where I can keep both"), "flags")
  assert.equal(alternativesQuestion("Keep multiple shots from the reception bursts"), "clarify")
  for (const q of [
    "Keep both edits",
    "Keep both photos",
    "Save both versions of this burst",
    "Keep both shots in this story",
    "Keep both",
    "Keep 20 photos",
  ])
    assert.equal(alternativesQuestion(q), undefined)
})

test("Culling results distinguish the previous model from a stopped or partial run", () => {
  for (const q of [
    "What model did you use to cull this shoot?",
    "Show me the cull results",
    "How did the cull go?",
    "Is culling done?",
  ])
    assert.equal(cullStatusQuestion(q), true, q)
  for (const q of [
    "Cull this shoot",
    "Is culling done? Export the photos",
    "Show me cull results from the reception",
    "How many photos are flagged in the story?",
  ])
    assert.equal(cullStatusQuestion(q), false, q)
  const state = {
    total: 55,
    scored: 44,
    flagged: 10,
    locked: 2,
    eyesUncertain: 4,
    busy: false,
    lastCullRequest: "error",
    lastCompletedCull: { ranker: "LightGBM LambdaRank", dinov2Frames: 42 },
  }
  const report = cullReport(state)
  assert.match(report, /latest cull failed/)
  assert.match(report, /44 of 55 scored · 10 flagged/)
  assert.match(report, /Last completed cull · LightGBM LambdaRank · 42 with DINOv2/)
  assert.match(report, /inconclusive on 4/)
  assert.doesNotMatch(
    cullReport({
      ...state,
      lastCullRequest: "cancelled",
      lastCompletedCull: { ranker: "unrecorded", dinov2Frames: null },
    }),
    /DINO|LambdaRank/,
  )
})

test("Inspect only explicit whole-shoot group comparisons", () => {
  assert.equal(alternativesQuestion("Check group shots for blinks"), "groups")
  assert.equal(alternativesQuestion("Compare my group photos"), "groups")
  assert.equal(alternativesQuestion("Compare group shots from the reception"), "clarify")
  assert.equal(alternativesQuestion("Edit group shots"), undefined)
})

test("A spoken size, percentage or request for guidance opens local delivery review", () => {
  for (const q of ["Give me 723", "Give me 723 photos", "Cull to 25 percent", "How many photos should I keep?", "Please suggest a shortlist size"]) {
    assert.equal(shortlistQuestion(q), true, q)
  }
  assert.equal(shortlistQuestion("Give me a 4x5 crop"), false)
})

test("Explicit inclusions stay on the local shortlist route",()=>{
  for(const q of ["Give me 723 and keep my five stars","Cull to 25% including my saved story",
    "Give me 140 photos and include my story","Shortlist 80 and keep DSC0001.ARW and IMG_002.CR3",
    "Shortlist 20 including my story and export"])assert.equal(shortlistQuestion(q),true,q)
})

test("Story selection keeps numbered delivery requests separate from narrative requests", () => {
  assert.equal(shortlistQuestion("Cull to 781 photos that tell the story"), true)
  assert.equal(shortlistQuestion("Shortlist 25% using Story mode"), true)
  assert.equal(shortlistQuestion("Build a 40-photo story"), false)
})

test("Wedding coverage requires an explicit shortlist request", () => {
  assert.equal(shortlistQuestion("Cull to 781 photos with wedding moments"), true)
  assert.equal(shortlistQuestion("Show me the wedding moments"), false)
})
