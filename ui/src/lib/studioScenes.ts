// A scene belongs to the current live review, never a saved plan or a rehydrated chat.
export type SceneMatch = { id: string; role: string; cue?: string; review?: boolean }
type Tab = "matches" | "uncertain" | "chosen" | "browse"
export type Scene = {
  eligible: string[]
  matches: SceneMatch[]
  picked: string[]
  tab: Tab
  note?: string
  previous?: string[]
}

export function receptionReview(title: string, allowed: string[], found: SceneMatch[]): Scene | undefined {
  if (!/\breceptions?\b/i.test(title)) return
  const index = new Map(found.map((r) => [r.id, r]))
  const eligible = [...new Set(allowed)]
  const matches = eligible.flatMap((id) => {
    const row = index.get(id)
    return row ? [row] : []
  })
  if (!matches.length) return
  // A partial or old result cannot be interpreted as an affirmative recommendation.
  return { eligible, matches, tab: "matches", picked: suggested(matches) }
}

export function confident(row: SceneMatch) {
  return row.review === false && ["cake", "dining", "music"].includes(row.cue ?? "")
}

function suggested(matches: SceneMatch[]) {
  return matches.filter(confident).map((m) => m.id)
}

export function chooseScene(s: Scene, picked: string[], note?: string): Scene {
  return { ...s, previous: s.picked, picked, note }
}

function clock(input: string) {
  const match = /^(\d{1,2})(?::([0-5]\d))?\s*(am|pm)?$/.exec(input)
  if (!match) return
  const hour = Number(match[1])
  if (match[3] ? hour > 12 || hour === 0 : hour > 23 || !match[2]) return
  return (match[3] ? (hour % 12) + (match[3] === "pm" ? 12 : 0) : hour) * 60 + Number(match[2] ?? 0)
}

export function sceneCommand(
  s: Scene,
  query: string,
  rows: { id: string; captured_at?: string }[],
): Scene | undefined {
  const q = query
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ")
    .replace(/[.!?]+$/, "")
    .replace(/^(?:please )?/, "")
    .replace(/ please$/, "")
  if (/^(?:clear|deselect)(?: (?:my |the )?(?:selection|all|everything))?$/.test(q))
    return { ...chooseScene(s, []), tab: "matches" }
  if (/^(?:restore|reset)(?: (?:the )?(?:suggestions|matches|selection))$/.test(q))
    return { ...chooseScene(s, suggested(s.matches)), tab: "matches" }
  if (/^undo (?:that |the |last )?selection$/.test(q))
    return s.previous
      ? { ...s, picked: s.previous, previous: undefined, note: undefined }
      : { ...s, note: "No selection change to undo." }
  const view =
    /^(?:show|review|see|browse)(?: me)? (?:just |only )?(?:the |my )?(uncertain|unsure|other|all|selected|chosen|matches|suggestions|whole shoot|shoot)(?: photos| shots| frames)?$/.exec(
      q,
    )
  if (view) {
    const tab = ["uncertain", "unsure", "suggestions"].includes(view[1])
      ? "uncertain"
      : ["selected", "chosen"].includes(view[1])
        ? "chosen"
        : ["all", "matches"].includes(view[1])
          ? "matches"
          : "browse"
    return { ...s, tab, note: undefined }
  }
  // Follow-ups always narrow the current set, including manual removals.
  // Never infer that an unchecked neighbor should join a batch.
  const cue =
    /^(just|only|keep only|leave out|exclude|skip|remove|without) (?:the )?(?:wedding )?(cake(?: cutting)?|dancing|dance(?: floor)?|music|band|dinner|dining|tables?|nearby|uncertain)(?: (?:shots|photos|frames|pictures))?$/.exec(
      q,
    )
  const time =
    /^(?:(?:just|only|keep only) )?(?:(?:the )?(?:shots|photos|frames) )?(before|after|from|between) (.+)$/.exec(
      q,
    )
  const narrow = (ids: string[], note: string): Scene => ({
    ...chooseScene(
      s,
      ids,
      ids.length ? note : "None of your chosen photos matched. Try another filter or undo.",
    ),
    tab: ids.length ? "chosen" : "matches",
  })
  if (cue) {
    const key = cue[2].startsWith("cake")
      ? "cake"
      : /^(music|band|danc)/.test(cue[2])
        ? "music"
        : /^(din|table)/.test(cue[2])
          ? "dining"
          : cue[2]
    const ids = new Set(
      s.matches.filter((m) => (key === "uncertain" ? !confident(m) : m.cue === key)).map((m) => m.id),
    )
    const keep = ["just", "only", "keep only"].includes(cue[1])
    return narrow(
      s.picked.filter((id) => ids.has(id) === keep),
      (keep ? "Kept " : "Excluded ") +
        ({
          music: "music and dancing",
          cake: "wedding cake",
          dining: "dining and tables",
          nearby: "nearby",
          uncertain: "uncertain",
        }[key] ?? key) +
        " matches.",
    )
  }
  if (time) {
    const range = time[1] === "between" || time[1] === "from"
    const parts = time[2].split(time[1] === "between" ? " and " : " to ")
    const start = clock(parts[0])
    const end = clock(parts[1] ?? "")
    if (
      start === undefined ||
      (range ? parts.length !== 2 || end === undefined || start > end : parts.length !== 1)
    )
      return { ...s, note: "Selection unchanged. Try “after 6 pm” or “between 17:30 and 18:15”." }
    const times = new Map(rows.map((f) => [f.id, f.captured_at]))
    const dates = new Set<string>()
    const ids = s.picked.filter((id) => {
      const raw = times.get(id)?.match(/^(\d{4}-\d{2}-\d{2})[T ](\d\d:\d\d)/)
      const minute = raw && clock(raw[2])
      if (minute == null || !raw) return false
      dates.add(raw[1])
      return range
        ? minute >= start && minute <= end!
        : time[1] === "before"
          ? minute < start
          : minute > start
    })
    if (dates.size > 1)
      return { ...s, note: "These photos span multiple dates. Choose individual photos instead." }
    return narrow(ids, "Filtered by the camera clock, to the minute. Photos without a time are excluded.")
  }
  if (/^(?:only|just|leave out|exclude|skip|without|keep only)\b/.test(q))
    return { ...s, note: "I kept your selection. Try “only the cake” or “leave out dancing”." }
}
