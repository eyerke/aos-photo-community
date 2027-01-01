import test from "node:test"
import assert from "node:assert/strict"
import { brushFollowup, validateBrush } from "./studioBrushReview.ts"
import {
  brushScope,
  faceBrushRequest,
  faceFillQuestion,
  faceRenderGap,
  softerFaceRequest,
  faceLightQuestion,
  unresolvedLightSet,
} from "./studioLighting.ts"

test("A shadow brush preserves set references and requests to leave the scene alone", () => {
  for (const q of [
    "Lift only the people in shadow across the shoot",
    "Brighten just the faces in these photos",
    "Brighten faces in my selection",
    "Lift dark faces in my edited photos without changing the background",
    "Fix dark faces in my shortlist without changing the background",
    "Make just the faces a bit brighter in these photos",
    "Make the people in shadow brighter across the shoot",
    "Brighten dark faces in these photos",
    "Just lift the faces in those, leave the sky alone",
    "Fix both faces in this photo",
  ])
    assert.equal(faceBrushRequest(q), true, q)
  for (const k of ["group", "shoot", "edited", "shortlist", "stars"]) assert.equal(brushScope(k), true)
  for (const k of ["story", "context", "photo", "selection", undefined]) assert.equal(brushScope(k), false)
})

test("Single-face, whole-frame, unrelated edits and clarifications retain their routes", () => {
  for (const q of [
    "Brighten her face",
    "Fix dark faces except the bride",
    "Fix dark faces in my edited photos",
    "Brighten the people without changing the sky",
    "Make the faces in my group warmer",
    "Find backlit faces in my shortlist",
    "Check faces in my selection",
  ])
    assert.equal(faceBrushRequest(q), false, q)
  assert.equal(faceFillQuestion("Brighten her face"), true)
  assert.equal(faceFillQuestion("Bring his face out of the shadows without blowing out the sky"), true)
  assert.equal(faceFillQuestion("Brighten her face but keep the sky"), true)
  for (const q of ["Bring both faces out of shadow", "Brighten her face in all photos", "Brighten her face and change the sky"])
    assert.equal(faceFillQuestion(q), false, q)
  assert.equal(unresolvedLightSet("Fix dark faces except the bride"), true)
  assert.deepEqual(faceLightQuestion("Fix dark faces in my edited photos"), {
    scope: "edited",
    faces: "shade",
    set: true,
  })
})

test("Strength follows a brush receipt and cannot borrow another intent or a new subset", () => {
  for (const text of [
    "Can you make it a little softer?",
    "Tone it down",
    "Back it off a bit",
    "Not that much",
    "Just a bit less light",
    "Less light on the faces",
    "Soften the last face brush",
    "Make them gentler",
  ]) {
    assert.deepEqual(brushFollowup(text, true), { amount: "less", current: false }, text)
  }
  for (const text of [
    "Half as much light on the faces",
    "Reduce the light on his face by half",
    "Half as much",
    "Half as strong",
    "Cut it in half",
  ]) {
    assert.deepEqual(brushFollowup(text, true), { amount: "half", current: false }, text)
  }
  assert.deepEqual(brushFollowup("Half as much on this photo", true), { amount: "half", current: true })
  assert.deepEqual(brushFollowup("Soften the last face brush", false), { amount: "less", current: false })
  for (const text of ["A little less", "Make it softer", "Half as much"])
    assert.equal(brushFollowup(text, false), undefined)
  for (const text of [
    "Undo",
    "Less grain",
    "Softer skin",
    "Less red",
    "Which photos are the darkest?",
    "Lower exposure",
    "Soften the background",
  ])
    assert.equal(brushFollowup(text, true), undefined)
  for (const text of [
    "Less face light except for the bride",
    "Half as much on the sky and the face brush",
    "Less light on those three",
    "Half as much in the story",
  ])
    assert.equal(typeof brushFollowup(text, true), "string")
})

test("Only a smaller matching brush proof may be included", () => {
  const valid = {
    frame: "a",
    amount: "less" as const,
    old: 0.5,
    new: 0.32,
    ticket: "ticket",
    current: "a",
    preview: "b",
    detail: "c",
    afterDetail: "d",
    mask: "m",
  }
  assert.equal(validateBrush(valid, "a", "less"), valid)
  for (const fields of [
    { amount: "half" as const },
    { new: 0 },
    { new: 0.5 },
    { new: NaN },
    { old: 0 },
    { frame: "b" },
    { mask: "" },
    { ticket: "" },
  ])
    assert.throws(() => validateBrush({ ...valid, ...fields }, "a", "less"))
})

test("Softer face requests distinguish the attached photo, an explicit set and unclear requests", () => {
  for (const q of [
    "Her face looks a little too bright.",
    "Can you make his face a little less bright?",
    "Tone down just the face, keep the warmth",
    "Darken her face slightly without changing the background",
    "Soften the highlights on this face",
    "Tone down the highlights on her face",
    "Please burn the face",
  ]) assert.equal(softerFaceRequest(q), "photo", q)
  for (const q of ["Tone down bright faces in my edited photos", "Make faces a bit darker in those"])
    assert.equal(softerFaceRequest(q), "set", q)
  for (const q of ["Tone down her face and darken the sky", "Dim her face across this gallery"])
    assert.equal(softerFaceRequest(q), "clarify", q)
  for (const q of ["Make the faces a little warmer", "Soften faces", "Soften the last face brush", "Find overexposed faces"])
    assert.equal(softerFaceRequest(q), undefined, q)
})

test("A gentler negative brush always moves toward zero and never changes direction", () => {
  const proof = {
    frame: "A", amount: "half" as const, old: -0.14, new: -0.08, ticket: "review",
    current: "a", preview: "b", detail: "c", afterDetail: "d", mask: "m",
  }
  assert.equal(validateBrush(proof, "A", "half"), proof)
  assert.equal(validateBrush(proof, "A", "half", "Soften the last face brush"), proof)
  for (const q of ["Less light", "Too bright", "Reduce the face light", "A little less bright"])
    assert.throws(() => validateBrush(proof, "A", "half", q), /already darkens/)
  for (const value of [0, 0.08, -0.14, -0.22, NaN])
    assert.throws(() => validateBrush({ ...proof, new: value }, "A", "half"))
})

test("Camera Raw comparison separates the initial face brightness gap from the change in each renderer", () => {
  assert.equal(faceRenderGap(206, 198, 186, 181), "Camera Raw starts 20 levels darker than Studio and finishes 17 levels darker.")
  assert.match(faceRenderGap(173, 166, 147, 140), /26 levels darker than Studio before and after/)
  assert.match(faceRenderGap(140, 130, 139, 132), /1 level darker than Studio and finishes 2 levels brighter/)
  assert.match(faceRenderGap(120, 140, 120, 140), /same face brightness/)
  assert.match(faceRenderGap(120, 140, 120, 142), /starts equally bright/)
  assert.match(faceRenderGap(120, 140, 121, 140), /final brightness matches/)
  for (const value of [-1, 256, 10.5, NaN])
    assert.throws(() => faceRenderGap(90, 100, value, 101), /readings/)
})
