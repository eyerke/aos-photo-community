import test from "node:test"
import assert from "node:assert/strict"
import {
  emptySetup,
  fresh,
  interpret,
  resolve,
  recognition,
  reusable,
  withParent,
} from "./studioConversations.ts"

test("plain style descriptions are bounded and unrelated instructions remain notes", () => {
  const style = interpret(
    "Warm and bright. Soft skin. Lift the shadows but protect highlights. Deliver to Maya.",
  )
  assert.deepEqual(style.changes, {
    Temperature: 180,
    Exposure2012: 0.18,
    Texture: -7,
    Clarity2012: -4,
    Shadows2012: 16,
    Highlights2012: -15,
  })
  assert.deepEqual(style.notes, ["deliver to maya"])
  assert.deepEqual(
    interpret("Don't make it warm and bright. Never lift shadows. Edit everything.").changes,
    {},
  )
  assert.deepEqual(interpret("Warm. Warm. Warm.").changes, { Temperature: 180 })
})
test("each layer overrides only its own dimensions and references keep their owner", () => {
  const agent = fresh("agent", {
    ...emptySetup,
    instructions: "Warm and bright",
    profile: "older",
    level: "guided",
    examples: [{ kind: "image", id: "a" }],
  })
  const project = fresh("project", {
    ...emptySetup,
    agent: agent.id,
    instructions: "Cool",
    level: "quiet",
    examples: [{ kind: "frame", id: "p" }],
  })
  const chat = withParent(project)
  chat.setup = { ...chat.setup, instructions: "Moody" }
  const settings = resolve(chat, [agent, project])
  assert.deepEqual(settings.changes, { Temperature: -180, Exposure2012: -0.18 })
  assert.equal(settings.profile, "older")
  assert.equal(settings.level, "quiet")
  assert.deepEqual(
    settings.examples.map((x) => x.owner),
    [project.id, agent.id],
  )
  assert.equal(resolve(chat, [{ ...agent, archived: 1 }, project]).missing, true)
  assert.equal(resolve(chat, [agent]).missing, true)
})
test("reopening an old preview never promotes unknown, excessive or invalid adjustments", () => {
  assert.equal(reusable({ Unknown: 1 }), undefined)
  assert.equal(reusable({ Temperature: 90, Texture: 100 }), undefined)
  assert.equal(reusable({ Tint: NaN }), undefined)
  assert.equal(reusable({}), undefined)
  assert.deepEqual(reusable({ Temperature: 800, Texture: -20 }), { Temperature: 800, Texture: -20 })
  assert.deepEqual(recognition("Match example 2"), { index: 1 })
  assert.deepEqual(recognition("preview my look."), { index: -1 })
  assert.equal(recognition("Match example 1 on every photo"), undefined)
  assert.equal(recognition("Preview my look then overwrite all the files"), undefined)
})
test("histograms can follow an assistant or be hidden in one chat", () => {
  const agent = fresh("agent", {
    ...emptySetup,
    instructions: "Always show me the histogram. Keep skin soft.",
  })
  const chat = withParent(agent)
  assert.equal(resolve(chat, [agent]).histogram, true)
  assert.equal(resolve(chat, [agent]).changes.Texture, -7)
  chat.setup.instructions = "Hide the histogram"
  assert.equal(resolve(chat, [agent]).histogram, false)
  assert.equal(interpret("Never show a histogram").histogram, undefined)
})

import {
  keepClause,
  heldNames,
  protection,
  partReply,
  selectiveRequest,
  ambiguousMatch,
} from "./studioBrief.ts"
test("natural instructions and protected controls combine independently of word order", () => {
  const phrase = "I like my photos a little brighter and warmer, with soft skin and rich colors."
  assert.deepEqual(interpret(phrase).changes, {
    Exposure2012: 0.09,
    Temperature: 180,
    Texture: -7,
    Clarity2012: -4,
    Vibrance: 9,
  })
  assert.deepEqual(interpret("Keep it light and airy but protect the highlights.").changes, {
    Exposure2012: 0.18,
    Highlights2012: -15,
  })
  assert.deepEqual(interpret("Don't change color. Warm and punchy.").changes, { Contrast2012: 10 })
  assert.deepEqual(interpret("Warm and punchy. Don't change color.").changes, { Contrast2012: 10 })
  assert.deepEqual(interpret("Make it warm but don't touch white balance.").changes, {})
  assert.deepEqual(interpret("Don't touch the outfits.").blocked, ["don't touch the outfits"])
  assert.deepEqual(keepClause("Keep my white balance as shot."), ["Temperature", "Tint"])
  assert.equal(heldNames(keepClause("Leave the colours unchanged")!), "color")
  const agent = fresh("agent", { ...emptySetup, instructions: "Warm. Keep exposure." })
  const project = fresh("project", {
    ...emptySetup,
    instructions: "Bright. Keep white balance.",
    agent: agent.id,
  })
  const chat = withParent(project)
  chat.setup.instructions = "Cool. Airy. Punchy."
  assert.deepEqual(resolve(chat, [agent, project]).changes, { Contrast2012: 10 })
})
test("one-photo matching names light or color and never discards a second instruction or expands scope", () => {
  assert.equal(selectiveRequest("Match just the lighting from example 2")?.index, 1)
  assert.equal(selectiveRequest("Use my look but leave the exposure alone")?.extra[0], "Exposure2012")
  assert.equal(selectiveRequest("Match example 2, but keep my colors.")?.extra.length, 4)
  assert.equal(selectiveRequest("Take the colours from this reference")?.reference, true)
  assert.equal(partReply("Just the lighting"), "light")
  assert.equal(partReply("Colors only"), "color")
  assert.equal(partReply("Full look"), "all")
  assert.equal(heldNames(protection([], "color")), "light, detail")
  for (const s of [
    "Match only color from example 2 on all photos",
    "Use my look but keep the flowers",
    "Match only the light from the reference then export",
    "Match example 1 but don't change the crop",
  ]) {
    assert.equal(selectiveRequest(s), undefined)
    assert.equal(ambiguousMatch(s), true)
  }
})

import { scopedMatch, canMatch } from "./studioBrief.ts"
test("only a single explicit destination can enter selective set review", () => {
  const request = scopedMatch("Edit all the reception photos like example 2, color only")
  assert.deepEqual(request, {
    set: { scope: "group", section: "reception" },
    index: 1,
    part: "color",
    extra: [],
    reference: false,
  })
  assert.deepEqual(scopedMatch("Use my look on the whole shoot")?.set, { scope: "shoot" })
  assert.equal(scopedMatch("Match only light from example 1 to my story")?.set.scope, "story")
  assert.equal(
    scopedMatch("Match this reference on flagged photos, keep my shadows")?.extra[0],
    "Shadows2012",
  )
  assert.equal(scopedMatch("Match my style across five-star photos")?.set.scope, "stars")
  for (const q of [
    "Use my look on the ceremony and reception",
    "Match only the color from example 3 to my story then export",
    "Match example 2 on every photo except the girls",
    "Edit the reception photos like example 2 and export",
    "Use my look on the ceremony, skip my favorites",
  ]) {
    assert.equal(scopedMatch(q), undefined)
    assert.equal(ambiguousMatch(q), true)
  }
  assert.equal(canMatch(keepClause("keep my colors")!, "color"), false)
  assert.equal(canMatch(keepClause("keep my colors")!, "light"), true)
})

import { setupRequest, draftFrom } from "./studioConversations.ts"
test("spoken setup is a draft and doesn't move a client's settings into an assistant", () => {
  const chat = fresh("chat", {
    ...emptySetup,
    profile: "private",
    instructions: "Warm.",
    examples: [{ kind: "frame", id: "abc" }],
  })
  const agent = setupRequest(
    "Create an assistant called Evening portraits. Keep white balance. Lift shadows.",
  )!
  assert.deepEqual(agent, {
    kind: "agent",
    title: "Evening portraits",
    instructions: "Keep white balance. Lift shadows.",
  })
  const candidate = draftFrom(chat, agent)
  assert.notEqual(candidate.id, chat.id)
  assert.deepEqual(candidate.setup.examples, [])
  assert.equal(candidate.setup.profile, "")
  const project = setupRequest("New project named “The reception”: Keep colors as-is.")!
  assert.equal(project.title, "The reception")
  assert.equal(project.kind, "project")
  const proposal = draftFrom(chat, setupRequest("For this chat, keep my colors.")!)
  assert.equal(proposal.id, chat.id)
  assert.equal(chat.setup.instructions, "Warm.")
  assert.deepEqual(interpret(proposal.setup.instructions).changes, {})
  assert.deepEqual(interpret("Bright. Keep the dress exactly as it is.").blocked, [
    "keep the dress exactly as it is",
  ])
  assert.deepEqual(interpret("Keep soft skin. Protect highlights.").blocked, [])
  assert.equal(setupRequest("Make the reception brighter"), undefined)
  assert.equal(setupRequest("Apply this to every project"), undefined)
  assert.equal(setupRequest("Create a profile called Wedding"), undefined)
  assert.throws(() => draftFrom(chat, { ...agent, instructions: "a".repeat(1601) }))
})
