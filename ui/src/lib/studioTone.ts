import type { Proof } from "./studioTools.ts"
import { preference, asCount } from "./studioTools.ts"

export type Tone = {
  scope: "story" | "shortlist" | "stars" | "group" | "shoot"
  sourceScope: "story" | "stars" | "shortlist" | null
  storyVersion: number | null
  side: "dark" | "bright"
  limit: number | null
  control: string
  total: number
  levels: Record<string, number>
  distribution: number[]
  skipped: {
    kept: number
    rejected: number
    unedited: number
    protected: number
    offline: number
    outside: number
  }
}

export type ToneResult = Pick<Proof, "count"> & { tone: Tone; skipped?: Proof["skipped"] }

// Route possible conditions locally before the generic "brighter"/"darker"
// shortcuts. Only the engine interprets the instruction and its scope.
export function lightCondition(text: string) {
  const q = text.toLowerCase().replace(/\s+/g, " ")
  if (
    !/\b(brighten|lighten|darken|dim|tone down|make|fix|correct|warm|cool|lift|open up|raise|increase|decrease|boost|lower|reduce|pull back|bring down|recover|adjust|edit|apply|add|change|give|exposure)\b/.test(
      q,
    )
  )
    return false
  if (/\b(darkest|brightest|dimmest|lightest)\b/.test(q)) return true
  return (
    /\b(photos|shots|pictures|images|frames|ones)\b/.test(q) &&
    (/\b(dark|dim|bright|(over|under)[ -]?exposed)\b/.test(q) ||
      /\b(brighter|darker|dimmer) (photos|shots|pictures|images|frames|ones)\b/.test(q))
  )
}

export const toneScope = {
  group: "Selection",
  shoot: "Whole shoot",
  stars: "Five stars",
  story: "Story",
  shortlist: "Shortlist",
}

export function toneReason(tone: Tone) {
  const dark = tone.side === "dark"
  if (tone.limit)
    return (
      "Ranked by average brightness, " +
      (dark ? "darkest" : "brightest") +
      " first. Up to " +
      tone.limit +
      (tone.limit === 1 ? " photo" : " photos") +
      ", even if the light is already right."
    )
  return (
    "Average brightness " +
    (dark ? "at or below 34%" : "at or above 68%") +
    " across the current edit. A photo can qualify even when the lighting is intentional."
  )
}

export function toneStatus(result: ToneResult) {
  const { tone, skipped } = result
  const counts = tone.skipped
  const labels = [
    [counts.outside, tone.limit ? "outside the top " + tone.limit : "outside the range"],
    [counts.rejected, "rejected or misfired"],
    [counts.kept, "marked to keep lighting"],
    [counts.unedited, "without an edit"],
    [counts.protected + (skipped?.protected || 0), "protected"],
    [counts.offline + (skipped?.unavailable || 0), "unavailable"],
    [skipped?.unchanged, "at the adjustment limit"],
  ]
  return labels
    .filter(([n]) => !!n)
    .map(([n, reason]) => n + " " + reason)
    .join(" · ")
}

export function toneSummary(result: ToneResult, followup?: string) {
  const { tone, count } = result
  const n = tone.total
  const status = toneStatus(result)
  if (!count) {
    const reason = n ? "No eligible matches in " + asCount(n) : "No photos here yet"
    return toneScope[tone.scope] + " · " + reason + ". " + (status ? status + ". " : "") + "No edits applied."
  }
  const direct = tone.side === "dark" ? "darkest" : "brightest"
  if (followup && /half|50%/i.test(followup))
    return "Same " + asCount(count) + ", half the adjustment. Nothing saved yet."
  if (followup)
    return (
      "Narrowed the preview to " +
      (count === 1 ? "the " + direct + " photo." : "the " + count + " " + direct + " photos.")
    )
  return (
    toneScope[tone.scope] +
    " · " +
    count +
    " of " +
    n +
    " ready to compare. " +
    (status ? status + ". " : "") +
    "No edits applied."
  )
}

export function toneCaption(tone: Tone, id: string, changes: Record<string, number>, before: boolean) {
  const move = changes[tone.control]
  if (before) return tone.levels[id] + "% average brightness"
  if (!move) return ""
  if (tone.control === "Exposure2012")
    return (move > 0 ? "+" : "") + move.toFixed(Number(move.toFixed(2)) === move ? 2 : 3) + " EV"
  return preference(tone.control, move, true)
}
