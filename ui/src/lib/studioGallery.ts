import type { Axis, FaceCue } from "./studioLighting.ts"

export type GalleryScope = "shoot" | "edited" | "shortlist" | "stars"
type Drift = { frames: string[]; axis: Axis; difference: number; support: number }
export type Row = {
  id: string
  face?: number
  nearby?: number
  comparison?: { references: string[]; kind: "style" | "region" | "scene" | "context"; drift?: Drift }
}
export type Pair = {
  pair: boolean
  support: number
  neighbors: number
  axis: Axis
  difference: number
  frames: { id: string }[]
}
export type Gallery = {
  total: number
  scope: GalleryScope
  eligible: number
  read: number
  unmatched: number
  unedited: string[]
  incomplete: string[]
  versions: Record<string, string>
  rows: Row[]
  faces: {
    checks: (FaceCue & { reason: FixTopic })[]
    measured: number
    read: number
    total: number
    missing: number
    skipped: number
    unavailable: number
  }
  context?: { checks: Drift[]; compared: number }
  regionDrift?: { checks: Drift[]; compared: number }
  nearby: { styleBreaks?: string[][]; checks: Pair[]; compared: number; read: number; total: number; missing: number; skipped: number }
}

export const sections = {
  attention: "Review",
  consistency: "Consistency",
  pairs: "Pairs",
  kept: "Kept",
  incomplete: "Incomplete",
  unedited: "Unedited",
}
export type Section = keyof typeof sections
export function partition(g: Gallery) {
  const groups: Record<Section, Row[]> = {
    attention: [],
    consistency: [],
    pairs: [],
    kept: [],
    incomplete: g.incomplete.map((id) => ({ id })),
    unedited: g.unedited.map((id) => ({ id })),
  }
  for (const row of g.rows) {
    if (row.face !== undefined && g.faces.checks[row.face].kept) groups.kept.push(row)
    else if (row.face === undefined && row.nearby !== undefined && g.nearby.checks[row.nearby].pair)
      groups.pairs.push(row)
    else groups.attention.push(row)
  }
  // A second view of the same evidence. Prioritize the more specific cue,
  // never duplicate a photo or route a visual cue into automatic corrections.
  const seen = new Set(groups.kept.map((r) => r.id))
  function add([id, ...references]: string[], kind: "style" | "region" | "scene" | "context", drift?: Drift) {
    if (seen.has(id) || references.length !== 2) return
    seen.add(id)
    groups.consistency.push({ id, comparison: { references, kind, drift } })
  }
  for (const frames of g.nearby?.styleBreaks ?? []) add(frames, "style")
  for (const cue of g.regionDrift?.checks ?? []) add(cue.frames, "region", cue)
  for (const cue of g.nearby?.checks ?? []) {
    if (cue.pair || cue.support < 2 || !cue.frames) continue
    const frames = cue.frames.map((f) => f.id)
    add(frames, "scene", { ...cue, frames })
  }
  for (const cue of g.context?.checks ?? []) add(cue.frames, "context", cue)
  return groups
}

export function galleryQuestion(input: string): GalleryScope | undefined {
  const q = input
    .trim()
    .toLowerCase()
    .replace(/[?!.]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:hey |please |can you |could you )+/, "")
    .replace(
      /(?: before (?:i |we )?(?:send(?:ing)?(?: it| these| them)?(?: out)?|deliver(?:ing|y)?|export(?:ing)?|lightroom|handoff))$/,
      "",
    )
  if (
    /^(?:gallery (?:review|check|preflight|consistency)|check (?:my |the )?gallery consistency|preflight|final (?:review|check)|what (?:needs (?:my )?attention|should i (?:check|review|look at))|anything (?:i should (?:check|review)|to (?:check|review)))$/.test(
      q,
    )
  )
    return "shoot"
  const match = q.match(
    /^(?:check|preflight|review|double check|scan|what (?:needs (?:my )?attention|should i (?:check|review)) (?:in|on)|run (?:a )?(?:final check|gallery review|preflight) (?:on|for)) (?:my |the |this |our )?(gallery|whole shoot|shoot|shortlist|edits|edited (?:photos|images|gallery)|five[ -]star(?: photos| images)?|5[ -]star(?: photos| images)?)(?: for (?:delivery|lighting issues|lightroom|consistency|color consistency))?$/,
  )
  if (!match) return
  const name = match[1]
  return name === "shortlist"
    ? "shortlist"
    : name.includes("star")
      ? "stars"
      : name.startsWith("edit")
        ? "edited"
        : "shoot"
}

export const topics = {
  backlight: "Backlit faces",
  black: "Deep shadows",
  white: "Bright highlights",
  red: "Strong reds",
  warmth: "Warmth differences",
  light: "Brightness differences",
  tint: "Tint differences",
}
export type Topic = keyof typeof topics
export type View = Topic | Section
export type GalleryCard = {
  protect?: boolean
  faceOnly?: boolean
  focus?: View
  sid: string
  job: string
  scope: GalleryScope
  highlights: { topic: Topic; count: number; example: string; eligible: string[] }[]
}
export function groupTopics(g: Gallery, groups: ReturnType<typeof partition>) {
  const active = [...groups.attention, ...groups.pairs]
  const byTopic: Record<Topic, Row[]> = {
    backlight: [],
    black: [],
    white: [],
    red: [],
    warmth: [],
    light: [],
    tint: [],
  }
  for (const item of active) {
    if (item.face !== undefined) byTopic[g.faces.checks[item.face].reason].push(item)
    if (item.nearby !== undefined) byTopic[g.nearby.checks[item.nearby].axis].push(item)
  }
  const incomplete = new Set(g.incomplete)
  const highlights = (Object.keys(topics) as Topic[])
    .filter((key) => byTopic[key].length)
    .map((topic) => ({
      topic,
      count: byTopic[topic].length,
      example: byTopic[topic][0].id,
      eligible: byTopic[topic].flatMap((row) => {
        const cue = row.face !== undefined && g.faces.checks[row.face]
        return cue && cue.reason === topic && cue.editable && cue.source === "edit" && !incomplete.has(row.id)
          ? [row.id]
          : []
      }),
    }))
    .sort((a, b) => b.count - a.count)
  return { byTopic, highlights }
}

export function followGallery(text: string): View | undefined {
  const q = text
    .toLowerCase()
    .trim()
    .replace(/[?!.]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:please |can you |could you )/, "")
  const subject = q.match(
    /^(?:(?:show(?: me)?|open|see|review|let me see|pull up|what about|how about|take me to) )?(?:(?:the|those|just|only|all|my) )*(.+?)(?: only| please)?$/,
  )?.[1]
  if (!subject) return
  if (/^(?:gallery consistency|consistency|inconsistent photos|color shifts)$/.test(subject)) return "consistency"
  if (
    /^(?:backlit|backlight|backlighting|silhouettes)(?: faces| photos| shots| ones| portraits)?$/.test(
      subject,
    )
  )
    return "backlight"
  if (/^(?:deep shadows|crushed blacks|dark faces|shadows)$/.test(subject)) return "black"
  if (/^(?:highlights|bright highlights|blown highlights|hot highlights|bright faces)$/.test(subject))
    return "white"
  if (/^(?:strong reds|reds|red clipping)$/.test(subject)) return "red"
  if (
    /^(?:warmth|temperature|brightness|exposure|tint)(?: shifts| differences| changes| outliers| jumps)?$/.test(
      subject,
    )
  )
    return /^(?:warmth|temperature)/.test(subject) ? "warmth" : subject.startsWith("tint") ? "tint" : "light"
  if (/^(?:pairs|comparisons|side by sides)$/.test(subject)) return "pairs"
  if (/^(?:incomplete|missed|unchecked)(?: ones| photos| checks)?$/.test(subject)) return "incomplete"
  if (/^(?:unedited|kept)(?: ones| photos)?$/.test(subject))
    return subject.startsWith("kept") ? "kept" : "unedited"
  if (/^(?:them|those|review list|gallery results|flagged ones)$/.test(subject)) return "attention"
}

export type FixTopic = Exclude<FaceCue["reason"], "manual">
export type Care = "standard" | "highlights" | "face" | "faceDim"
export type CorrectionRequest = { topic: FixTopic; care: Care; expected: string[] } & (
  { parent: string } | { proposal: string }
)
export function fixTopic(view?: string): view is FixTopic {
  return view === "backlight" || view === "black" || view === "white" || view === "red"
}
export function shadowTopic(view: string) {
  return view === "black" || view === "backlight"
}

// Only the immediately preceding gallery can supply "those". Do not turn a
// subset, a negative, a missing referent or a second instruction into a batch.
export function galleryCorrection(input: string, card: GalleryCard): CorrectionRequest | string | undefined {
  const text = input
    .trim()
    .toLowerCase()
    .replace(/[’]/g, "'")
    .replace(/[!?.]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:hey |please |can you |could you )+/, "")
  const uncertain = "Choose one group of faces below. I’ll preview each change for you."
  const protection =
    /(?:,? (?:and |but |while )?(?:protect(?:ing)?|keep(?:ing)?|preserv(?:e|ing)|save|don't blow(?: out)?|without blowing(?: out)?) (?:the |my )?(?:highlights|bright areas|whites)(?: safe| intact| from clipping)?|,? (?:with )?highlight protection)$/
  const keepScene =
    /(?:,? (?:without (?:touching|changing|brightening|lifting)|(?:and |but )?(?:leave|keep|don't (?:touch|change|brighten))) (?:the |their |my )?(?:background|sky|rest of the photo)(?: alone| unchanged| as is| the same)?| (?:on |for )?(?:just |only )(?:the )?faces(?: only)?| (?:with )?(?:a )?face (?:fill|brush))$/
  const protectedText = text.replace(protection, "")
  const cleaned = /^(brighten|lighten|lift) (just |only )?(the )?faces$/.test(protectedText)
    ? protectedText
    : protectedText.replace(keepScene, "")
  const request = cleaned.replace(/^(brighten|lighten|lift) (?:just |only )?(?:the )?faces (?:in|on) /, "$1 ")
  const faceOnly = cleaned !== protectedText || request !== cleaned ||
    /^(?:brighten|lighten|lift) (?:just |only )?(?:the )?(?:backlit |those |these )?faces$/.test(request)
  const command = request.match(
    /^(fix|help me fix|brighten|lighten|lift|open up|balance|recover|bring up|tone down|soften|pull back|preview (?:changes|fixes|corrections) (?:for|on)|show (?:me )?(?:fixes|corrections) for|try more light on) (.+)$/,
  )
  if (!command) {
    if (faceOnly) return uncertain
    if (
      /\b(?:those|these|them|backlit ones)\b/.test(text) &&
      /\b(?:fix|apply|lighten|balance|brighten|correct|lift|adjust)\b/.test(text)
    )
      return uncertain
    return
  }
  const [, verb, subject] = command
  const target = /^(?:(?:just|only|all) )?(?:(?:those|these|them)(?: ones| photos| faces| shots)?|(?:the )?faces)$/.test(subject)
    ? card.focus
    : followGallery(subject)
  if (!target) {
    if (faceOnly) return uncertain
    if (/\b(?:those|these|them|ones|backlit|highlights|reds|deep shadows|crushed blacks)\b/.test(subject))
      return uncertain
    return
  }
  if (target === "attention" || target === "kept" || target === "incomplete" || target === "unedited") return uncertain
  if (!fixTopic(target))
    return "Choose the photo you prefer in a comparison first. I can preview face lighting for one group below."
  const group = card.highlights.find((h) => h.topic === target)
  if (!group)
    return "That issue didn’t appear in this review. Choose a group below or run another gallery check."
  const shade = shadowTopic(target)
  const dim = !shade && /^(tone down|pull back)$/.test(verb) &&
    (faceOnly || card.faceOnly || /\bfaces\b/.test(subject)) && text === protectedText
  if (
    (shade && /^(tone down|soften|pull back)$/.test(verb)) ||
    (!shade &&
      ((text !== request && !dim) || /^(brighten|lighten|lift|open up|bring up|try more light on)$/.test(verb)))
  )
    return uncertain
  if (!group.eligible.length) return "No editable previews in this group. Check the gallery again."
  return {
    parent: card.job,
    expected: group.eligible,
    topic: target,
    care: dim ? "faceDim" : shade && (faceOnly || card.faceOnly)
      ? "face"
      : shade && (text !== request || card.protect !== false) ? "highlights" : "standard",
  }
}
