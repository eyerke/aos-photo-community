import type { SavedPhotos } from "./studioSaved.ts"
import { keepClause, partReply, protection } from "./studioBrief.ts"
// Only inert text, frame identifiers and bounded adjustments cross the history boundary.
export type Kind = "chat" | "project" | "agent"
export type Example = { kind: "image" | "frame" | "look"; id: string }
export type Seed = {
  v: 1
  origin: "preview" | "applied"
  changes: Record<string, number>
  held: string[]
}
export type Setup = {
  seed?: Seed | null
  agent: string
  project: string
  profile: string
  instructions: string
  level: "" | "guided" | "balanced" | "quiet"
  examples: Example[]
}
export type Entry = {
  draft?: ReviewSummary
  id: string
  title: string
  version: number
  kind: Kind
  setup: Setup
  archived: number
  pinned: number
  count: number
  updated: number
  summary: string
  frame?: string
}
export type ReviewSummary = {
  rev: string
  count: number
  chosen: number
  skipped: number
  adjusted: number
}
export type Turn = {
  role: "studio" | "user"
  text: string
  frame?: string
  changes?: Record<string, number>
  versions?: import("./studioVersions.ts").SavedVersions
  selection?: SavedPhotos
}
export type Opened = Entry & { events: Turn[] }
export type Look = { id: string; name: string; version: number }
export const emptySetup: Setup = {
  agent: "",
  project: "",
  profile: "",
  instructions: "",
  level: "",
  examples: [],
}
export function fresh(kind: Kind = "chat", setup = emptySetup): Entry {
  return {
    id: Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, "0")).join(
      "",
    ),
    kind,
    setup,
    title: "",
    version: 0,
    archived: 0,
    pinned: 0,
    count: 0,
    updated: 0,
    summary: "",
  }
}
export function withParent(entry: Entry) {
  return fresh("chat", { ...emptySetup, [entry.kind]: entry.id })
}
export function heading(turns: Turn[]) {
  return (turns.find((t) => t.role === "user")?.text || "Studio conversation")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 72)
}
const bounds: Record<string, number> = {
  Exposure2012: 0.75,
  Temperature: 800,
  Tint: 12,
  Contrast2012: 25,
  Highlights2012: 35,
  Shadows2012: 35,
  Vibrance: 20,
  Texture: 20,
  Clarity2012: 20,
  Saturation: 15,
}
export function reusable(moves: Record<string, number>) {
  const pairs = Object.entries(moves)
  return pairs.length &&
    pairs.every(
      ([k, v]) =>
        Object.hasOwn(bounds, k) && Number.isFinite(v) && Math.abs(v) > 0 && Math.abs(v) <= bounds[k],
    )
    ? moves
    : undefined
}
// Only whole, affirmative style phrases are actionable. Freeform notes are never commands.
const phrases: [RegExp, Record<string, number>][] = [
  [/^(?:bright(?:er)?|light and airy|airy|lift exposure)$/, { Exposure2012: 0.18 }],
  [/^(?:darker|moody|deep exposure)$/, { Exposure2012: -0.18 }],
  [/^(?:warm(?:er)?(?: tones| colors)?|golden)$/, { Temperature: 180 }],
  [/^(?:cool(?:er)?(?: tones| colors)?)$/, { Temperature: -180 }],
  [/^(?:soft(?:er)? skin|skin soft|soften skin|smooth skin)$/, { Texture: -7, Clarity2012: -4 }],
  [/^(?:punchy|punchier|more contrast|rich contrast)$/, { Contrast2012: 10 }],
  [/^(?:soft(?:er)? contrast|gentle contrast|less contrast)$/, { Contrast2012: -7 }],
  [/^(?:muted(?: colors)?|less saturated|subtle colors)$/, { Vibrance: -8 }],
  [/^(?:vivid(?: colors)?|rich(?:er)? colors|more colorful)$/, { Vibrance: 9 }],
  [/^(?:recover|protect|preserve|lower) (?:the )?highlights$/, { Highlights2012: -15 }],
  [/^(?:lift|raise|brighten|open up) (?:the )?shadows$/, { Shadows2012: 16 }],
]
export function interpret(text: string) {
  const changes: Record<string, number> = {}
  const notes: string[] = []
  let histogram: boolean | undefined
  const protectedKeys = new Set<string>()
  const blocked: string[] = []
  for (const line of text
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/colour/g, "color")
    .replace(/\s+/g, (space) => (space.includes("\n") ? "\n" : " "))
    .split(/[\n.,;!]+/)
    .map((l) => l.trim())
    .filter(Boolean)) {
    if (
      /^(?:always )?(?:show|include|hide) (?:me )?(?:a |the )?(?:rgb )?histogram(?: (?:on|with) (?:each |every )?previews?)?$/.test(
        line,
      )
    ) {
      histogram = !line.includes("hide")
      continue
    }
    // Do not split a negated command into a list of affirmative changes.
    const sections = line
      .replace(/^(?:but |and |with )/, "")
      .split(/ (?:but |while |and (?=(?:keep|lock|don't|leave|preserve|never|do not) ))/)
    for (const section of sections) {
      const part = partReply(section)
      const protectedGroup = keepClause(section)
      if (protectedGroup || part) {
        for (const key of protectedGroup ?? protection([], part)) protectedKeys.add(key)
        continue
      }
      if (
        /\b(?:don't|do not|never|except|avoid|without|only|not|leave|no|unchanged|untouched)\b/.test(section)
      ) {
        notes.push(section)
        blocked.push(section)
        continue
      }
      const parts = section
        .replace(/\blight and airy\b/g, "airy")
        .replace(
          /^(?:i (?:like|want|prefer) (?:my )?(?:photos? |images? |portraits? )?(?:to (?:be |look ))?|give (?:me|it) )/,
          "",
        )
        .split(/ (?:and|with|&) /)
      const matches = parts.map((p) => {
        const phrase = p.replace(/^(?:always |please |keep (?:it |the )?|make (?:it |this )?|a )+/, "")
        const subtle = /^(?:little |bit |slightly |subtly |touch )/.test(phrase)
        const base = phrase.replace(/^(?:little |bit |slightly |subtly |touch )/, "")
        const rule = phrases.find(([regex]) => regex.test(base))
        return rule && { moves: rule[1], subtle }
      })
      if (matches.some((m) => !m)) {
        if (/\b(?:keep|preserve|protect|lock|exclude)\b/.test(section)) blocked.push(section)
        notes.push(section)
        continue
      }
      for (const match of matches) {
        if (!match) continue
        for (const [key, value] of Object.entries(match.moves)) {
          changes[key] = !match.subtle
            ? value
            : key === "Exposure2012"
              ? value / 2
              : Math.sign(value) * Math.round(Math.abs(value) / 2)
        }
      }
    }
  }
  const preserve = [...protectedKeys]
  for (const key of preserve) delete changes[key]
  return { changes, notes, histogram, preserve, blocked }
}
export function resolve(chat: Entry, items: Entry[]) {
  const get = (id: string, kind: Kind) => items.find((x) => x.kind === kind && !x.archived && x.id === id)
  const project = get(chat.setup.project, "project")
  const aid = chat.setup.agent || project?.setup.agent || ""
  const agent = get(aid, "agent")
  const layers = [agent, project, chat].filter((e): e is Entry => !!e)
  const changes: Record<string, number> = {}
  let profile = "",
    level: Setup["level"] = ""
  let histogram = false
  const locked = new Set<string>()
  const blocked: string[] = []
  for (const { setup } of layers) {
    // A saved slider adjustment is a starting value. A written instruction
    // overrides the same control, and protections win across all layers.
    if (setup.seed) {
      Object.assign(changes, setup.seed.changes)
      for (const key of setup.seed.held) locked.add(key)
    }
    const parsed = interpret(setup.instructions)
    Object.assign(changes, parsed.changes)
    for (const key of parsed.preserve) locked.add(key)
    blocked.push(...parsed.blocked)
    histogram = parsed.histogram ?? histogram
    profile = setup.profile || profile
    level = setup.level || level
  }
  const examples = layers
    .slice()
    .reverse()
    .flatMap((e) => e.setup.examples.map((x) => ({ ...x, owner: e.id })))
  const missing = !!((chat.setup.project && !project) || (aid && !agent))
  const preserve = [...locked]
  for (const key of preserve) delete changes[key]
  return { agent, project, profile, level, examples, missing, changes, layers, histogram, preserve, blocked }
}
export function recognition(text: string) {
  const q = text
    .toLowerCase()
    .trim()
    .replace(/[.!?]+$/, "")
  const match = q.match(
    /^(?:match|use|try|preview) (?:my |the )?(?:example|reference)(?: (?:photo )?#?([1-9]\d?))?$/,
  )
  if (match) return { index: Number(match[1] || 1) - 1 }
  if (
    /^(?:edit this(?: photo)?|(?:preview|try|use|apply) (?:my |the |this )?(?:(?:chat|project|assistant|agent) )?(?:look|style|instructions|settings)|edit this (?:for|with) (?:my|the|this) (?:assistant|project|agent))$/.test(
      q,
    )
  )
    return { index: -1 }
}

// Only explicit setup requests open a local draft. Never run the instructions
// as a command, attach the current image, or inherit client work into an agent.
export type SetupRequest = Pick<Entry, "kind" | "title"> & { instructions: string }
export function setupRequest(raw: string): SetupRequest | undefined {
  const q = raw.trim().replace(/^(?:(?:can you|could you|please) )+/i, "")
  const note = q.match(
    /^(?:for (?:this|our) (?:chat|conversation)|(?:add|save) (?:these |this )?instructions? (?:to|for) this chat)[,:]\s*([\s\S]+)$/i,
  )
  if (note) return { kind: "chat", instructions: note[1].trim(), title: "" }
  const create = q.match(
    /^(?:(?:create|start|set up|make) (?:me )?(?:(?:an?|my) )?(?:new )?|new )(?:custom )?(assistant|agent|project)(?: (?:called|named) (.+?))?(?:[.:]\s*|\s+[—-]\s+|$)([\s\S]*)$/i,
  )
  if (!create) return
  const title = (create[2] || "").trim().replace(/^["“](.+)["”]$/, "$1")
  return {
    kind: create[1].toLowerCase() === "project" ? "project" : "agent",
    title,
    instructions: create[3].trim(),
  }
}
export function draftFrom(current: Entry, request: SetupRequest) {
  const row = request.kind === "chat" ? current : fresh(request.kind)
  const instructions = [row.setup.instructions.trim(), request.instructions].filter(Boolean).join("\n")
  if (instructions.length > 1600 || request.title.length > 96)
    throw Error("Use a name up to 96 characters and a total of 1,600 characters for instructions.")
  return {
    ...row,
    title: row.title || request.title || (row.kind === "chat" ? "Editing notes" : ""),
    setup: { ...row.setup, instructions },
  }
}
