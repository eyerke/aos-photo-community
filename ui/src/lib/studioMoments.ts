import type { Plan } from "./studioTools.ts"

export type RelatedScope = "shoot" | "shortlist" | "stars" | "edited" | "group"
export type RelatedSearch = {
  frame: string
  scope: RelatedScope
  group?: string[]
  mode: "similar" | "moment"
  other: boolean
  like: string[]
  avoid: string[]
}
const verbs = "(?:find|show(?: me)?|compare|see|look for|pull up|review|edit|match|bring up)"
const collection =
  "(?:in|across|from|on) (?:the |this |my |our )?(shortlist|(?:five|5)[ -]star photos|edits|edited photos|shoot|gallery)"
const photos = "(?:photos?|shots?|pictures?|frames?|ones|images?)"
function normal(text: string) {
  return text
    .trim()
    .toLowerCase()
    .replace(/[?.!]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:hey|please|could you|can you|studio)[, ]+)+/, "")
}
export function relatedQuestion(text: string): Pick<RelatedSearch, "mode" | "scope" | "other"> | undefined {
  let q = normal(text)
  const atEnd = new RegExp(" " + collection + "$")
  let part = q.match(atEnd)
  if (part) q = q.slice(0, -part[0].length)
  let other = / (?:from|on|with) (?:the |my |a )?(?:other|different|second) camera$/.test(q)
  if (other) q = q.replace(/ (?:from|on|with) (?:the |my |a )?(?:other|different|second) camera$/, "")
  if (other && !part) {
    part = q.match(atEnd)
    if (part) q = q.slice(0, -part[0].length)
  }
  if (
    /^what did (?:the |my )?(?:other|second) (?:photographer|shooter|camera) (?:get|shoot|capture)(?: (?:at|of|during) (?:this|that) moment)?$/.test(
      q,
    )
  ) {
    q = "same moment"
    other = true
  }
  q = q.replace(new RegExp("^" + verbs + " (?:the |my |all |all the )?"), "")
  const similar = new RegExp(
    "^(?:more like (?:this|that)(?: one| photo| shot| image)?|similar (?:photos|shots|images|frames|pictures)(?: to this(?: one)?)?|(?:more |other |another )?" +
      photos +
      " (?:like|similar to|that look like) (?:this|that)(?: one)?|what (?:else )?looks like this)$",
  )
  const moment = new RegExp(
    "^(?:(?:more |other )?" +
      photos +
      " (?:from|of|around) (?:this|that|the same) (?:moment|instant|scene)|(?:this|the same|same) moment(?: from another angle)?|(?:other angles|another angle|other views|alternate angles|different angles)(?: of (?:this|that|the same)(?: moment)?)?|(?:the )?rest of this (?:moment|scene|sequence)(?: like this(?: one)?)?|(?:this|the same) (?:scene|sequence) like this(?: photo)?)$",
  )
  const mode = similar.test(q) ? "similar" : moment.test(q) ? "moment" : undefined
  if (!mode) return
  const value = part?.[1]
  const scope =
    value === "shortlist"
      ? "shortlist"
      : value?.includes("star")
        ? "stars"
        : value?.startsWith("edit")
          ? "edited"
          : "shoot"
  return { mode, scope, other }
}

export function unresolvedRelated(text: string) {
  const q = normal(text)
  return (
    !relatedQuestion(q) &&
    /\b(?:same moment|other angles|another angle|different angles|alternate angles|(?:other|second) (?:photographer|shooter|camera) (?:get|shoot|capture)|rest of this (?:scene|sequence)|similar (?:photos|shots|images|frames|pictures)|more like (?:this|that)|(?:shots|pictures|photos|frames|images) (?:that look like|similar to) (?:this|that))\b/.test(
      q,
    )
  )
}
export function agentSearch(plan: Plan): RelatedSearch | undefined {
  if (
    plan.intent !== "related" ||
    !plan.target ||
    plan.scope !== "group" ||
    !plan.group?.length ||
    (plan.mode !== "moment" && plan.mode !== "similar")
  )
    return
  return {
    scope: "group",
    group: plan.group,
    frame: plan.target,
    mode: plan.mode,
    other: !!plan.other,
    like: plan.like ?? [],
    avoid: plan.avoid ?? [],
  }
}

export function apart(seconds: number | null) {
  if (seconds === null) return "Time unknown"
  if (seconds === 0) return "Same second"
  const n = Math.abs(seconds)
  const amount =
    n < 1
      ? "<1s"
      : n <= 90
        ? Math.floor(n) + "s"
        : n < 3600
          ? Math.floor(n / 60) + "m"
          : n < 86400
            ? Math.floor(n / 3600) + "h"
            : Math.floor(n / 86400) + "d"
  return amount + (seconds < 0 ? " earlier" : " later")
}
