import { resolve, reusable, type Entry, type Kind, type Turn } from "./studioConversations.ts"
import { protection, scopedMatch, selectiveRequest, type Part } from "./studioBrief.ts"
import type { Frame } from "./studioTools.ts"
import { availablePhotos, type SavedPhotos } from "./studioSaved.ts"
import { versionRequest, type VersionDraft } from "./studioVersionMatch.ts"

export type LookRequest = {
  query: string
  part: Part
  kind?: Kind
  example?: number
  recent?: boolean
  take?: number
  against?: number
  here?: boolean
  target?: "single" | "selection"
}
export type SourceVersion = Pick<Entry, "id" | "version">
export type PreviewMove = { changes: Record<string, number>; frame: string }
export const sourceNames = { chat: "Chat", project: "Project", agent: "Assistant" }

export function borrowRequest(text: string): LookRequest | undefined {
  const q = text
    .trim()
    .replace(/^(?:(?:please|could you|can you) )+/i, "")
    .replace(/[.!?]+$/, "")
    .replace(/\s+/g, " ")
  const version = versionRequest(q)
  if (version) return version
  if (
    /^(?:show|find|browse|choose|open|try|use)(?: me)? (?:my |the |a )?(?:saved|other chat|another chat) looks?$/i.test(
      q,
    )
  )
    return { query: "", part: "all" }
  // Resolve an assistant by name through the same reviewed chooser. Keep
  // the original conversation and never turn "apply" into an approval.
  const assistant = q.match(
    /^(?:use|preview|try|apply) (?:my |the )?(.+?) (assistant|agent)( (?:to|on|for) (?:this photo|these photos|this one|the selection|my selection|this image|these images|this frame|this set|the group))?$/i,
  )
  if (assistant && !/\b(?:from|except|without|and|then|but|only|just)\b/i.test(assistant[1])) {
    return borrowRequest("Use the look from assistant called " + assistant[1] + (assistant[3] ?? ""))
  }
  const m = q.match(
    /^(?:match|use|borrow|preview|try|apply|copy|bring over) (?:just |only )?(?:(?:that|the|my|a|an) )?(look|style|edits?|settings|light(?:ing)?|colou?r|last (?:preview|adjustments?)|example(?: photo)? #?([1-9]\d?)) from (.+)$/i,
  )
  // A local example or attached reference belongs to the current brief.
  // Leave its destination and exclusions intact for the existing scope parser.
  if (!m || selectiveRequest(q) || scopedMatch(q)) return
  if (/^(?:(?:the|this|my) )?(?:example|reference|attached photo|current photo)\b/i.test(m[3])) return
  const suffix = m[3].match(
    / (?:to|on|for) (this photo|these photos|the selection|my selection|these|this one|this image|these images|this frame|this set|the group)$/i,
  )
  const name = suffix ? m[3].slice(0, suffix.index) : m[3]
  if (!name.trim()) return
  const match = name.match(
    /^(?:(?:my|the|that|a|an|another|other|my other|a different|that other|a saved|the other|the last) )?(chat|conversation|project|agent|assistant)(?: (?:named |called )?(.+))?$/i,
  )
  const named = match
    ? undefined
    : name.match(/^(?:(?:my|the) )?(.+) (chat|conversation|project|agent|assistant)$/i)
  const category = (match?.[1] || named?.[2])?.toLowerCase()
  const kind =
    category === "agent" || category === "assistant"
      ? "agent"
      : category === "project"
        ? "project"
        : category
          ? "chat"
          : undefined
  const query = (match ? (match[2] ?? "") : (named?.[1] ?? name)).replace(/^["“](.+)["”]$/, "$1")
  return {
    query,
    kind,
    part: /^light/i.test(m[1]) ? "light" : /^col/i.test(m[1]) ? "color" : "all",
    ...(suffix
      ? {
          target: /^this (?:photo|one|image|frame)$/i.test(suffix[1])
            ? ("single" as const)
            : ("selection" as const),
        }
      : {}),
    ...(m[2] ? { example: Number(m[2]) - 1 } : {}),
    ...(/^last /i.test(m[1]) ? { recent: true } : {}),
  }
}

function key(s: string) {
  return s.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().trim()
}
export function sources(items: Entry[], currentId: string, q: string, filter?: Kind) {
  const query = key(q)
  const candidates = items.filter((e) => e.id !== currentId && !e.archived && (!filter || e.kind === filter))
  return candidates
    .filter((e) => key(e.title).includes(query))
    .sort(
      (a, b) =>
        Number(key(b.title) === query) - Number(key(a.title) === query) ||
        Number(b.pinned) - Number(a.pinned) ||
        b.updated - a.updated,
    )
}

export function targetIssue(request: LookRequest, group: boolean) {
  if (request.target === "single" && group)
    return "You’re reviewing a set. Open one photo to try a look on that photo alone."
  if (request.target === "selection" && !group)
    return "Review a selection first so I know which photos to change."
  return ""
}

export function selectedSource(rows: Entry[], selected: string) {
  const chosen = rows.find((row) => row.id === selected)
  if (chosen) return chosen
  if (!rows.length || rows.slice(1).some((row) => key(row.title) === key(rows[0].title))) return
  return rows[0]
}
export function lastMoves(events: Turn[]): PreviewMove | undefined {
  for (let i = events.length - 1; i >= 0; i--) {
    const t = events[i]
    if (t.role === "studio" && t.frame && t.changes && reusable(t.changes))
      return { frame: t.frame, changes: t.changes }
  }
}
export function sourceBrief(row: Entry, items: Entry[]) {
  const context = resolve(row, items)
  if (row.archived || context.missing)
    throw Error("A linked project or assistant is unavailable. Restore it or choose another look.")
  if (context.blocked.length) throw Error("Clarify the settings to protect in the source instructions first.")
  return context
}
export function versions(layers: Entry[]): SourceVersion[] {
  return layers.map(({ id, version }) => ({ id, version }))
}
export function verifySource(stamp: SourceVersion[], rows: Entry[]) {
  const snapshot = new Map(rows.map((e) => [e.id, e]))
  if (
    !stamp.length ||
    stamp.some(({ id, version }) => {
      const current = snapshot.get(id)
      return !current || current.version !== version || current.archived
    })
  )
    throw Error("The saved look changed. Choose it again for a fresh preview.")
}

export function borrowTargets(target: SavedPhotos, frames: Frame[], reference?: string) {
  const eligible = availablePhotos(target, frames)
  if (
    !target.ids.length ||
    new Set(target.ids).size !== target.ids.length ||
    eligible.length !== target.ids.length ||
    target.count !== eligible.length
  )
    throw Error("A selected photo is unavailable. Check your selection again.")
  if (reference && !frames.some((f) => f.id === reference && f.edited && f.pick !== -1 && !f.misfire))
    throw Error("This reference is no longer available. Choose another example.")
  const ids = target.ids.filter((id) => id !== reference)
  if (!ids.length) throw Error("This is also the example. Choose a different photo to edit.")
  return ids
}
export function borrowHolds(target: SavedPhotos, current: string[], source: string[]) {
  return protection([...target.held, ...current, ...source], target.part)
}

export type LookPicker = { target: SavedPhotos; group: boolean; request: LookRequest; prompt?: string }
export type LookDraft = {
  comparison?: VersionDraft
  byPhoto?: boolean
  id: string
  versions: SourceVersion[]
  part: Part
  index?: number
  recent?: boolean
}
