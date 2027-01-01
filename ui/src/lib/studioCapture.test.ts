import { renderTrial } from "./studioTrial.ts"
import test from "node:test"
import assert from "node:assert/strict"
import { assistantFrom, assistantRequest, captureSeed, limitedTrial, testFrames } from "./studioCapture.ts"
import { fresh, resolve, withParent } from "./studioConversations.ts"
import { visibleTake } from "./studioTakes.ts"
test("only a direct request turns a known edit into an assistant draft", () => {
  for (const text of [
    "Make this my assistant",
    "Save this edit as a new assistant",
    "Create an assistant from this edit",
    "Could you turn this into a custom agent?",
  ])
    assert.deepEqual(assistantRequest(text), { title: "" }, text)
  assert.deepEqual(assistantRequest("Make this my assistant called “Evening light”."), {
    title: "Evening light",
  })
  for (const text of [
    "Don't save this as an assistant",
    "Save this as a profile",
    "Make an assistant called River",
    "Create an assistant from this edit and apply it",
    "Make my assistant warmer",
    "Use this assistant",
    "Save the assistant",
    "Save this photo",
    "Turn this into an assistant and delete the original",
  ])
    assert.equal(assistantRequest(text), undefined, text)
})
test("saving keeps the selected relative moves and protections, without inherited data", () => {
  const moves = visibleTake(
    { Exposure2012: 0.2, Contrast2012: 10, Temperature: 180 },
    { Exposure2012: 0.201, Contrast2012: 4, Temperature: 180 },
  )
  const seed = captureSeed(moves, ["Temperature", "Tint", "Temperature"], "preview")!
  assert.deepEqual(seed, {
    v: 1,
    origin: "preview",
    changes: { Exposure2012: 0.2, Contrast2012: 4 },
    held: ["Temperature", "Tint"],
  })
  const agent = assistantFrom("abcd", "  Room light ", seed)
  assert.equal(agent.title, "Room light")
  assert.deepEqual(agent.setup, { ...fresh().setup, seed })
  assert.throws(() => assistantFrom("abcd", " ", seed))
  assert.throws(() => assistantFrom("abcd", "Room", { ...seed, held: ["Exposure2012"] }))
  for (const move of [
    {},
    { Exposure2012: 1 },
    { Texture: Number.NaN },
    { delete: 1 },
    { Contrast2012: 0 },
    { Temperature: 180 },
  ])
    assert.equal(captureSeed(move as Record<string, number>, ["Temperature"], "applied"), undefined)
})
test("an assistant follows a project across new chats, with explicit overrides and protected controls", () => {
  const seed = captureSeed(
    { Highlights2012: -12, Exposure2012: 0.22, Contrast2012: 8 },
    ["Tint", "Temperature"],
    "applied",
  )!
  const agent = assistantFrom("abcd", "Evening light", seed)
  agent.setup.instructions = "Recover highlights."
  const project = fresh("project", {
    ...fresh().setup,
    agent: agent.id,
    instructions: "Warm. Keep contrast.",
  })
  const chat = withParent(project)
  chat.setup.instructions = "Darker."
  const context = resolve(chat, [project, agent])
  assert.deepEqual(context.changes, { Highlights2012: -15, Exposure2012: -0.18 })
  assert.deepEqual(new Set(context.preserve), new Set(["Contrast2012", "Temperature", "Tint"]))
  assert.deepEqual(resolve(withParent(agent), [agent]).changes, {
    Highlights2012: -15,
    Exposure2012: 0.22,
    Contrast2012: 8,
  })
  assert.equal(resolve(chat, [project]).missing, true)
})
test("tryouts use only another eligible photo in this shoot, ordered by proximity", () => {
  const frames = Array.from("abcdef", (id) => ({
    id,
    filename: id,
    pick: id === "b" ? -1 : 0,
    edited: id === "c" ? 0 : 1,
    misfire: id === "d",
    rating: 0,
  }))
  assert.deepEqual(
    testFrames(frames, "e").map((f) => f.id),
    ["f", "a"],
  )
  assert.deepEqual(testFrames(frames, "outside"), [])
  assert.deepEqual(testFrames(frames.slice(0, 4), "a"), [])
})

test("a matching scene outranks lens, camera and catalog distance for a test photo", () => {
  const frames = Array.from("abcde", (id) => ({
    id,
    filename: id,
    edited: 1,
    rating: 0,
    pick: 0,
    scene_id: id === "e" || id === "a" ? "s" : "x",
    lens: id === "c" || id === "d" || id === "a" ? "prime" : "other",
    camera: id === "d" || id === "a" ? "sony" : "other",
  }))
  const ids = frames.map((f) => f.id)
  assert.deepEqual(
    testFrames(frames, "a").map((f) => f.id),
    ["e", "d", "c", "b"],
  )
  assert.deepEqual(
    frames.map((f) => f.id),
    ids,
  )
})

test("slider rounding at exactly half a step is not a limit warning", () => {
  for (const sign of [-1, 1]) {
    const delta = { Exposure2012: sign * 0.22, Temperature: sign * 110 }
    for (const raw of [0.215, 0.225]) {
      assert.equal(limitedTrial(delta, { Exposure2012: sign * raw, Temperature: sign * 110.5 }), false)
    }
    assert.equal(limitedTrial(delta, { ...delta, Exposure2012: sign * 0.214 }), true)
    assert.equal(limitedTrial(delta, { ...delta, Temperature: sign * 109.49 }), true)
    assert.equal(limitedTrial(delta, { Temperature: sign * 110 }), true)
  }
})

test("only a transient busy response can retry a read-only assistant preview", async (t) => {
  const seed = { v: 1 as const, origin: "preview" as const, changes: { Temperature: 75 }, held: ["Texture"] }
  const result = { frame: "target", proof: "preview", effective: { Temperature: 75 } }
  let calls = 0,
    failures = 1,
    status = 409,
    message = "Preview busy. Try again in a moment."
  t.mock.method(globalThis, "fetch", async (_url: string, request: RequestInit) => {
    calls++
    assert.deepEqual(JSON.parse(String(request.body)), { action: "tryAssistant", frame: "target", seed })
    return calls <= failures ? Response.json({ detail: { message } }, { status }) : Response.json(result)
  })
  const check = (controller = new AbortController()) =>
    renderTrial("shoot", "target", seed, controller.signal)
  assert.deepEqual(await check(), result)
  assert.equal(calls, 2)
  failures = 9
  calls = 0
  const cancel = new AbortController()
  const stale = check(cancel)
  setTimeout(() => cancel.abort(), 35)
  await assert.rejects(stale, { name: "AbortError" })
  assert.equal(calls, 1)
  calls = 0
  await assert.rejects(check(), /Preview busy/)
  assert.equal(calls, 4)
  calls = 0
  status = 502
  await assert.rejects(check(), /Preview busy/)
  assert.equal(calls, 1)
  calls = 0
  status = 409
  message = "Photo changed"
  await assert.rejects(check(), /Photo changed/)
  assert.equal(calls, 1)
})
