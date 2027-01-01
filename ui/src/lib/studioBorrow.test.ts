import test from "node:test"
import assert from "node:assert/strict"
import {
  borrowHolds,
  borrowRequest,
  targetIssue,
  borrowTargets,
  lastMoves,
  sourceBrief,
  sources,
  selectedSource,
  versions,
  verifySource,
} from "./studioBorrow.ts"
import { fresh, type Entry } from "./studioConversations.ts"
import { bookmark } from "./studioSaved.ts"

const row = (title: string, kind: Entry["kind"] = "chat"): Entry => ({ ...fresh(kind), version: 2, title })
const agent = {
  ...row("Wedding", "agent"),
  setup: { ...fresh().setup, instructions: "Lift shadows. Keep highlights." },
}
const project = {
  ...row("Bridal", "project"),
  setup: { ...fresh().setup, agent: agent.id, instructions: "Brighter. Keep my white balance." },
}
const source = { ...row("Été"), setup: { ...fresh().setup, project: project.id, instructions: "Soft skin." } }
const items = [source, project, agent]
test("specific requests stay local to named looks and never run freeform instructions", () => {
  assert.deepEqual(borrowRequest("Use example 2 from my Golden hour chat"), {
    query: "Golden hour",
    kind: "chat",
    example: 1,
    part: "all",
  })
  assert.deepEqual(borrowRequest('Try just the color from project "Welcome"'), {
    query: "Welcome",
    kind: "project",
    part: "color",
  })
  assert.deepEqual(borrowRequest("Use the last preview from that other chat"), {
    query: "",
    kind: "chat",
    part: "all",
    recent: true,
  })
  assert.deepEqual(borrowRequest("Match the lighting from my Wedding assistant."), {
    query: "Wedding",
    kind: "agent",
    part: "light",
  })
  assert.equal(borrowRequest("Show my saved looks")?.query, "")
  assert.equal(borrowRequest("Please use the look from my other chat")?.query, "")
  for (const q of [
    "Use example 1",
    "Match only the color from example 1 across the whole shoot",
    "Use the color from example 2",
    "Match the light from the reference photo",
    "Match only the lighting from my chat look",
    "Use the light from my reference on every photo except the flowers",
    "Use my look",
    "Try my project look",
    "Never copy my look",
    "Export the photos",
    "Create an assistant called Stylish",
    "Apply it",
    "Use the reference image",
    "Undo",
    "Show my chats",
  ])
    assert.equal(borrowRequest(q), undefined, q)
})
test("an explicit single or group destination must match the open review", () => {
  const single = borrowRequest("Use the look from my Golden hour chat on this photo")!
  const group = borrowRequest("Match the light from the Wedding assistant to my selection")!
  assert.equal(single.query, "Golden hour")
  assert.equal(group.query, "Wedding")
  assert.ok(targetIssue(single, true))
  assert.ok(targetIssue(group, false))
  assert.equal(targetIssue(single, false), "")
  assert.equal(targetIssue(group, true), "")
  assert.equal(targetIssue({ query: "", part: "all" }, true), "")
})
test("lookup excludes the current conversation and archives and keeps duplicates distinct", () => {
  const duplicate = row("ÉTÉ")
  assert.equal(selectedSource([source, duplicate], ""), undefined)
  assert.equal(selectedSource([source, duplicate], duplicate.id), duplicate)
  assert.equal(selectedSource([source, project], ""), source)
  const prior = { ...row("Été matin"), pinned: 1 }
  const archive = { ...row("Été"), archived: 1 }
  assert.deepEqual(sources([...items, duplicate, prior, archive], agent.id, "ete"), [
    source,
    duplicate,
    prior,
  ])
  assert.deepEqual(sources([...items, duplicate], source.id, "été", "chat"), [duplicate])
  assert.deepEqual(sources(items, source.id, "", "agent"), [agent])
})
test("a changed, archived or missing inherited source cannot be silently substituted", () => {
  const preview = sourceBrief(source, items)
  assert.equal(preview.changes.Texture, -7)
  assert.equal(preview.changes.Exposure2012, 0.18)
  const stamp = versions(preview.layers)
  assert.equal(stamp.length, 3)
  assert.doesNotThrow(() => verifySource(stamp, [...items].reverse()))
  for (const record of items) {
    const others = items.filter((e) => e !== record)
    assert.throws(() => verifySource(stamp, others))
    assert.throws(() => verifySource(stamp, [...others, { ...record, version: 3 }]))
    assert.throws(() => verifySource(stamp, [...others, { ...record, archived: 1 }]))
  }
  assert.throws(() => sourceBrief(source, [source, agent]))
  assert.throws(() => sourceBrief(source, [source, project]))
})
test("held slots survive from the source, destination, and the photo set", () => {
  const held = borrowHolds(
    bookmark(["a"], "light", ["Contrast2012"])!,
    ["Shadows2012"],
    sourceBrief(source, items).preserve,
  )
  assert.equal(new Set(held).size, held.length)
  for (const key of ["Texture", "Temperature", "Shadows2012", "Highlights2012", "Contrast2012"])
    assert(held.includes(key))
  assert(!held.includes("Exposure2012"))
})
test("a reference never receives its own look, and late membership changes stop a preview", () => {
  const set = bookmark(["a", "b"])!
  const photos = ["a", "b", "c"].map((id) => ({ id, filename: id, pick: 0, edited: 1, rating: 0 }))
  assert.deepEqual(borrowTargets(set, photos, "a"), ["b"])
  assert.deepEqual(borrowTargets(set, photos, "c"), ["a", "b"])
  assert.throws(() => borrowTargets(set, photos.slice(0, 2), "c"))
  assert.throws(() => borrowTargets(bookmark(["a"])!, photos, "a"))
  assert.throws(() => borrowTargets(set, photos.slice(1)))
  assert.throws(() => borrowTargets({ ...set, ids: ["b", "b"] }, photos))
  assert.throws(() => borrowTargets(set, [photos[0], { ...photos[1], pick: -1 }]))
})
test("only a bounded single-photo slider proposal may be reused", () => {
  const changes = { Exposure2012: 0.2 }
  assert.deepEqual(
    lastMoves([
      { role: "studio", text: "Previous", frame: "a", changes: { Temperature: 60 } },
      { role: "studio", text: "Example", frame: "b", changes },
      { role: "studio", text: "Unsupported", frame: "c", changes: { Exposure2012: 3 } },
      { role: "user", text: "Send this", frame: "x", changes },
    ]),
    { frame: "b", changes },
  )
  assert.equal(lastMoves([{ role: "studio", frame: "a", text: "Test", changes: { apply: 1 } }]), undefined)
})

test("using a named assistant still requires the saved-look chooser", () => {
  assert.deepEqual(borrowRequest("Try my Evening light assistant on this photo"), {
    query: "Evening light",
    kind: "agent",
    part: "all",
    target: "single",
  })
  assert.deepEqual(borrowRequest("Apply the Evening light assistant to my selection"), {
    query: "Evening light",
    kind: "agent",
    part: "all",
    target: "selection",
  })
  assert.equal(borrowRequest("Use this except the background and then my room assistant"), undefined)
  assert.equal(borrowRequest("Use my evening assistant and export"), undefined)
})

test("version transfers resolve chat and recipient before any instruction is planned", () => {
  assert.deepEqual(borrowRequest("Please try version 2 from the Sunset chat on my selection."), {
    kind: "chat",
    query: "Sunset",
    part: "all",
    take: 2,
    target: "selection",
  })
  assert.deepEqual(
    borrowRequest("Use just the colour from version #3 from chat “Late light” on this photo"),
    {
      kind: "chat",
      query: "Late light",
      take: 3,
      part: "color",
      target: "single",
    },
  )
  assert.deepEqual(borrowRequest("Copy version 2 to these, light only"), {
    kind: "chat",
    query: "",
    take: 2,
    here: true,
    part: "light",
    target: "selection",
  })
  assert.equal(borrowRequest("Use version 7 from this conversation")?.here, true)
  assert.equal(borrowRequest("Try version 9 from Fireside")?.take, 9)
  assert.equal(borrowRequest("Try version 2"), undefined)
  assert.equal(borrowRequest("Apply version 2 to the whole shoot except family"), undefined)
  assert.equal(borrowRequest("Try version 1 from Evening and export"), undefined)
  assert.equal(borrowRequest("Try version 1 from Evening on every photo"), undefined)
})

test("compare two options on a destination without stealing a live comparison", () => {
  assert.deepEqual(borrowRequest("Compare versions 1 and 3 from the Garden chat on this photo"), {
    kind: "chat",
    query: "Garden",
    part: "all",
    take: 3,
    against: 1,
    target: "single",
  })
  assert.deepEqual(borrowRequest("Show me version 4 vs. version 2 on my selection"), {
    kind: "chat",
    query: "",
    part: "all",
    here: true,
    take: 2,
    against: 4,
    target: "selection",
  })
  assert.equal(borrowRequest("Compare versions 2 and 3"), undefined)
})

test("spoken versions keep the project name, destination and protected scope intact", () => {
  const request = borrowRequest("Try version two from the Version One chat on my selection")
  assert.deepEqual(request, { kind: "chat", query: "Version One", part: "all", take: 2, target: "selection" })
  assert.deepEqual(
    borrowRequest("Please use the second version from the Version One chat on my selection."),
    request,
  )
  assert.deepEqual(
    borrowRequest("Use just the color from version two from the Version One chat on my selection"),
    {
      ...request,
      part: "color",
    },
  )
  assert.deepEqual(borrowRequest("Compare versions one and TWO from the Version One chat on my selection"), {
    ...request,
    against: 1,
  })
  assert.deepEqual(borrowRequest("Compare the first version with the third version on this photo"), {
    kind: "chat",
    query: "",
    here: true,
    target: "single",
    part: "all",
    against: 1,
    take: 3,
  })
  assert.equal(borrowRequest("Try version two"), undefined)
  assert.equal(borrowRequest("Compare versions one and three"), undefined)
  assert.equal(borrowRequest("Apply version two to the next eight photos"), undefined)
  assert.equal(borrowRequest("Try version two from Open shade then send to Lightroom"), undefined)
})
