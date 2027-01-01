import { spokenVersions } from "./studioTakes.ts"
import type { LookRequest } from "./studioBorrow.ts"
import { reusable, type Turn } from "./studioConversations.ts"
import { comparisonRuns, type SavedVersions } from "./studioVersions.ts"
import type { Part } from "./studioBrief.ts"

export type VersionRun = { frame: string; through: number; stack: SavedVersions }
export type VersionDraft = { through: number; take: number; sample: string; proof: string }

// A version belongs to a particular comparison, not to a filename, position
// in the library or the last reply. Never reconstruct moves from chat text.
export function versionRuns(events: Turn[]): VersionRun[] {
  const items: VersionRun[] = []
  for (const i of comparisonRuns(events).groups.keys()) {
    const { versions: stack, frame, role, selection } = events[i]
    if (
      !stack ||
      !frame ||
      role !== "studio" ||
      selection ||
      stack.takes.length < 2 ||
      stack.takes.length > 8 ||
      stack.prints.length !== stack.takes.length ||
      !stack.takes.every(reusable)
    )
      continue
    items.push({ through: i + 1, frame, stack })
  }
  return items
}

export function versionMoves(run: VersionRun, take: number, locked: string[]) {
  if (!Number.isInteger(take)) return
  const recipe = run.stack.takes[take - 1]
  if (!recipe || !reusable(recipe)) return
  const held = new Set([...run.stack.held, ...locked])
  return reusable(Object.fromEntries(Object.entries(recipe).filter(([k]) => !held.has(k))))
}

// Use the measured, per-photo slider differences. A clamped or excluded
// adjustment may have no visible effect even if the initial recipes differ.
export function versionDelta(right: Record<string, number>, left: Record<string, number>) {
  const changes: Record<string, number> = {}
  for (const key of new Set([...Object.keys(right), ...Object.keys(left)])) {
    const difference = Number(((right[key] ?? 0) - (left[key] ?? 0)).toFixed(3))
    if (difference) changes[key] = difference
  }
  return changes
}

// Selective matching often leaves the same moves in several versions.
// Keep the original numbers while sharing exactly equivalent render work.
export function versionRecipes(run: VersionRun, held: string[]) {
  const grouped = new Map<string, number[]>()
  const choices = new Map<number, number[]>()
  run.stack.takes.forEach((_, i) => {
    const changes = versionMoves(run, i + 1, held)
    if (!changes) return
    const key = JSON.stringify(changes, Object.keys(changes).sort())
    const indices = grouped.get(key) ?? []
    indices.push(i + 1)
    grouped.set(key, indices)
    choices.set(i + 1, indices)
  })
  return choices
}

// A bare "use version 2" stays with the current comparison. Moving a version
// somewhere else requires an explicit chat or destination and a fresh review.
export function versionRequest(input: string): LookRequest | undefined {
  // “Color from version two from the Version One chat” has two different
  // uses of “from”. The title must survive verbatim to disambiguate the source.
  const command = input.replace(/^(\w+ (?:just |only )?(?:the )?(?:light(?:ing)?|colou?r)) from /i, "$1 of ")
  const [head] = command.split(/ from /i, 1)
  const text = spokenVersions(head) + command.slice(head.length)
  const pair = text.match(
    /^(?:compare|show(?: me)?) (?:the )?(?:saved )?(?:versions?|previews?) #?(\d{1,2}) (?:and|with|against|vs\.?|versus) (?:version |preview )?#?(\d{1,2})( (?:from|to|on|for) .+)$/i,
  )
  if (pair) {
    const request = versionRequest("Try version " + pair[2] + pair[3])
    if (request) return { ...request, against: Number(pair[1]) }
    return
  }
  const ask = text.match(
    /^(?:match|use|borrow|preview|try|apply|copy|bring over) (?:(?:just |only )?(?:the )?(light(?:ing)?|colou?r) (?:of|from) )?(?:the )?(?:saved )?(?:version|preview) #?(\d{1,2})(.*)$/i,
  )
  if (!ask) return
  let rest = ask[3]
  let part: Part = ask[1] ? (/^l/i.test(ask[1]) ? "light" : "color") : "all"
  const end = rest.match(/,? (light(?:ing)?|colou?r) only$/i)
  if (end) {
    if (ask[1]) return
    part = /^l/i.test(end[1]) ? "light" : "color"
    rest = rest.slice(0, end.index)
  }
  const dest = rest.match(
    / (?:to|on|for) (this (?:photo|one|image|frame|picture)|(?:these|those)(?: photos| images)?|(?:the|my|this) (?:selection|set|group|selected photos))$/i,
  )
  if (dest) rest = rest.slice(0, dest.index)
  const title = rest.match(/^ from (.+)$/i)
  if ((rest && !title) || (!dest && !title)) return
  const here = !title || /^(?:this|the current) (?:chat|conversation)$/i.test(title[1])
  const query = here
    ? ""
    : title![1]
        .replace(/^(?:the |my )?(?:chat|conversation) (?:called |named )?/i, "")
        .replace(/^(?:the |my )?(.+) (?:chat|conversation)$/i, "$1")
        .replace(/^["“](.+)["”]$/, "$1")
        .trim()
  if (
    !here &&
    (!query ||
      /\b(?:except|without|then|and (?:apply|export|save|send)|(?:to|on|for) (?:all|the|these|my|this|every))\b/i.test(
        query,
      ))
  )
    return
  return {
    kind: "chat",
    query,
    take: Number(ask[2]),
    part,
    ...(here ? { here: true } : {}),
    ...(dest
      ? { target: /^this (photo|one|image|frame|picture)$/i.test(dest[1]) ? "single" : "selection" }
      : {}),
  }
}
