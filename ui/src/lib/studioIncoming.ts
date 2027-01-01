import { savedChoice } from "./studioSaved.ts"
import type { Frame, Plan } from "./studioTools.ts"

type IncomingRequest =
  | { type: "inspect" }
  | { type: "adjust"; changes: Record<string, number>; preserve: string[] }
  | { type: "clarify" }
export type Incoming = { sourceScope: string; ids: string[] }

// "Those" is safe only immediately after showing the incoming photos. With
// a normal shortlist receipt it could mean the entire set, so ask first.
export function incomingRequest(
  text: string,
  receipt?: "incoming" | "shortlist",
): IncomingRequest | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/^please /, "")
    .replace(/[.!?]+$/, "")
  const explicit =
    /\b(?:(?:the |my )?(?:(?:newly|recently|just) (?:flagged|added) (?:photos?|images?|frames?|shots?)|(?:last|latest|new|recent) (?:shortlist )?additions|(?:photos?|images?|frames?|ones?|shots?) (?:that )?(?:we |you |i )?(?:just )?(?:brought back|swapped in|added to (?:my |the )?shortlist|added back)|(?:photos?|images?|frames?|ones?|shots?) (?:we |you |i )just added))\b/
  const relative = /\b(?:those|these|them)(?: (?:photos?|shots?|ones?|frames?))?\b/
  const specific = explicit.test(q)
  if (
    !specific &&
    (!receipt ||
      !relative.test(q) ||
      !/^(?:show|review|open|make|brighten|darken|warm|cool|edit|adjust|change|give|add|apply|soften|lift)\b/.test(
        q,
      ))
  )
    return
  if (!specific && receipt !== "incoming") return { type: "clarify" }
  const scoped = q.replace(specific ? explicit : relative, "@").replace(/\b(?:just|only) @/, "@")
  if (/^(?:show(?: me)?|review|open|inspect|see) @$/.test(scoped)) return { type: "inspect" }
  const direct: Record<string, string> = {
    "brighten @": "brighter",
    "darken @": "darker",
    "warm @": "warmer",
    "warm @ up": "warmer",
    "cool @": "cooler",
    "cool @ down": "cooler",
  }
  const phrase =
    direct[scoped] ?? scoped.match(/^make @ (.+)$/)?.[1] ?? scoped.match(/^(.+) (?:on|for) @$/)?.[1]
  const choice = phrase ? savedChoice(phrase) : undefined
  if (choice?.kind !== "adjust") return { type: "clarify" }
  return { type: "adjust", changes: choice.changes, preserve: choice.preserve }
}

export function addedPhotos(change: Incoming, frames: Frame[]) {
  const { ids, sourceScope } = change
  const available = new Map(frames.map((f) => [f.id, f]))
  if (
    !/^added:[a-f0-9]{64}$/.test(sourceScope) ||
    !Array.isArray(ids) ||
    !ids.length ||
    ids.length > 1000 ||
    new Set(ids).size !== ids.length
  )
    throw Error("Reopen the shortlist to check what changed.")
  return ids.map((id) => {
    const row = available.get(id)
    if (!row || row.pick !== 1 || row.misfire)
      throw Error("Those flags changed. Review the latest additions first.")
    return row
  })
}

export function incomingPlan(
  change: Incoming,
  frames: Frame[],
  request: Extract<IncomingRequest, { type: "adjust" }>,
  held: string[],
  query: string,
): Plan {
  const group = addedPhotos(change, frames)
  const preserve = [...new Set([...held, ...request.preserve])]
  if (Object.keys(request.changes).every((k) => preserve.includes(k)))
    throw Error("Those settings are protected in this chat.")
  return {
    intent: group.every((f) => f.edited) ? "adjust" : "starter",
    group: change.ids,
    target: change.ids[0],
    scope: "group",
    sourceScope: change.sourceScope,
    changes: request.changes,
    preserve,
    query,
  }
}
