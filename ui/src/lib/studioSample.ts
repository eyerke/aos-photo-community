import type { ColorResult, ColorView, Refinement } from "./studioColor.ts"

export type SampleProof = ColorResult & { refined?: Refinement; unavailable?: string }
export const topics = {
  first: "Review first",
  review: "Still to review",
  reviewed: "Reviewed",
  differences: "All differences",
  faces: "Face brightness",
  darkFaces: "Darker faces",
  brightFaces: "Brighter faces",
  dark: "Darker overall",
  bright: "Brighter overall",
  light: "Light differences",
  color: "Color differences",
  missing: "No face reading",
  unknown: "Incomplete readings",
  held: "Held trials",
  included: "Included",
} as const
export type SampleTopic = keyof typeof topics
export type SampleNotes = { reviewed?: string | null; ignored?: string[] }

type FaceDifference = { index: number; offset: number; image?: string }
export function faceDifferences(faces: FaceDifference[], topic: SampleTopic) {
  if (topic === "darkFaces") return faces.filter(f => f.offset < 0)
  if (topic === "brightFaces") return faces.filter(f => f.offset > 0)
  return topic === "faces" || topic === "review" || topic === "differences" || topic === "first" ? faces : []
}

export function heldFaceIndices(trial: NonNullable<SampleProof["portrait"]>) {
  return trial.amounts.flatMap((amount, i) =>
    !amount && !trial.faceKeys[i] && trial.selected?.[i] && Math.abs(trial.after.faces[i]) >= 8 ? [i] : [],
  )
}

// The normal grid offers the newest alternative. A question about delivery
// must instead start from the existing XMP until a particular ticket is chosen.
export function plannedView(proof: SampleProof, choice?: string): ColorView | undefined {
  if (choice === undefined) return "Current XMP"
  if (choice && choice === proof.ticket) return "As Shot"
  if (choice && choice === proof.refined?.ticket) return "Refined"
  if (choice && choice === proof.balanced?.ticket) return "Balanced"
  if (choice && choice === proof.portrait?.ticket) return "Faces"
}

function reading(p: SampleProof, view?: ColorView) {
  switch (view) {
    case "Current XMP": return { light: p.currentLight, gap: p.currentGap }
    case "As Shot": return { light: p.cameraLight, gap: p.cameraGap }
    case "Refined": return { light: p.refined?.cameraLight, gap: p.refined?.cameraGap }
    case "Balanced": return { light: p.balanced?.after, gap: p.balanced?.colorAfter }
    case "Faces": return { light: p.portrait?.after, gap: p.portrait?.colorAfter }
    default: return {}
  }
}

function validOffsets(p: SampleProof, offsets?: number[]): offsets is number[] {
  return p.reason !== "detector" && Array.isArray(offsets) && offsets.every(Number.isFinite) &&
    (p.faces == null || offsets.length === p.faces) &&
    (!p.faceTargets || offsets.length === p.faceTargets.length)
}

// The inspector follows the visible tab, even for an unchosen alternative.
export function detectionCaption(p: SampleProof, view: ColorView, index: number) {
  const offsets = reading(p, view).light?.faces
  if (!validOffsets(p, offsets) || offsets[index] == null) return "No reading"
  const shift = offsets[index]
  if (Math.abs(shift) < 8) return "Similar light"
  return Math.abs(shift) + (shift < 0 ? " levels darker" : " levels brighter")
}

// Region keys belong to one proof only. A brush that is already available
// must remain visible until the user starts a fresh comparison.
export function canIgnore(p: SampleProof, index: number) {
  const id = p.faceTargets?.[index]?.id
  return !!id && p.faceTargets?.filter(t => t.id === id).length === 1 &&
    !p.portrait?.amounts[index] && !p.portrait?.faceKeys[index]
}

// Same thresholds as the comparison detail and the Adobe light check.
// A held trial concerns an attempt, never a diagnosis of the chosen photo.
export function sampleReading(p: SampleProof, choice?: string, notes: SampleNotes = {}) {
  const view = plannedView(p, choice)
  const { light, gap } = reading(p, view)
  const flags: Partial<Record<SampleTopic, string>> = {}
  const faces: FaceDifference[] = []
  const offsets = light?.faces
  const faceRead = validOffsets(p, offsets)
  const ignored = (p.faceTargets ?? []).flatMap((t, i) =>
    notes.ignored?.includes(t.id) && canIgnore(p, i) ? [t.id] : [])
  if (!faceRead || !offsets?.length || offsets.length === ignored.length)
    flags.missing = faceRead && ignored.length ? "All detections ignored" : "No face reading"
  else {
    for (const [index, offset] of offsets.entries()) {
      if (Math.abs(offset) < 8 || ignored.includes(p.faceTargets?.[index].id ?? "")) continue
      faces.push({ index, offset, image: p.faceTargets?.[index].image })
      const topic = offset < 0 ? "darkFaces" : "brightFaces"
      flags[topic] ??= "Face " + (index + 1) + " · " + Math.abs(offset) + (offset < 0 ? " levels darker" : " levels brighter")
    }
    const darker = faces.filter(f => f.offset < 0).length
    if (darker > 1) flags.darkFaces = darker + " darker faces"
    if (faces.length - darker > 1) flags.brightFaces = (faces.length - darker) + " brighter faces"
    flags.faces = flags.darkFaces && flags.brightFaces ? "Faces differ both ways" : flags.darkFaces || flags.brightFaces
  }
  const lightRead = !!light && Number.isFinite(light.gap) && Number.isFinite(light.shift)
  if (lightRead && light) {
    if (light.shift <= -7) flags.dark = "Darker overall"
    if (light.shift >= 7) flags.bright = "Brighter overall"
    flags.light = flags.dark || flags.bright || (light.gap >= 7 ? "Light differs" : undefined)
  }
  const colorRead = gap != null && Number.isFinite(gap)
  if (colorRead && gap >= 12) flags.color = "Color differs"
  if (!lightRead || !colorRead || !faceRead) flags.unknown = "Check by eye"
  if (p.portrait && heldFaceIndices(p.portrait).length) flags.held = "Partial face match"
  else if (p.faceNotice || Object.values(p.heldFaces ?? {}).some(Boolean)) flags.held = "Face trial held"
  else if (Object.values(p.heldLight ?? {}).some(Boolean)) flags.held = "Light trial held"
  else if (p.unavailable) flags.held = "Color trial held"
  flags.differences = flags.unknown || flags.faces || flags.light || flags.color
  if (view && notes.reviewed === (choice ?? null)) flags.reviewed = "Reviewed"
  else flags.review = flags.differences
  const label = view === "Faces" && p.portrait?.curveSource ? "Light + faces" : view
  if (choice && label) flags.included = label
  return { view, label, flags, colorRead, lightRead, faces, ignored,
    faceGap: Math.max(0, ...faces.map(f => Math.abs(f.offset))),
    lightGap: lightRead && light ? Math.max(light.gap, Math.abs(light.shift)) : 0,
    colorGap: colorRead ? gap : 0,
  }
}

// Compare like units only. Take turns between types of evidence so three
// similar lighting changes cannot crowd out a color or face discrepancy.
type Reading = ReturnType<typeof sampleReading>
type Reason = "unknown" | "faces" | "light" | "color"
export function reviewOrder<T extends { id: string }>(items: T[], readings: Record<string, Reading>) {
  // Form the queue before hiding reviewed versions. A review mark should
  // advance the current group, never reshuffle the other visible photos.
  const pending = items.filter(f => readings[f.id]?.flags.differences)
  const ranked = (key: Reason, strength: (r: Reading) => number) =>
    pending.filter(f => readings[f.id].flags[key])
      .sort((a, b) => strength(readings[b.id]) - strength(readings[a.id]))
  const groups: [Reason, T[]][] = [
    ["unknown", ranked("unknown", () => 1)],
    ["faces", ranked("faces", r => r.faceGap)],
    ["light", ranked("light", r => r.lightGap)],
    ["color", ranked("color", r => r.colorGap)],
  ]
  const ordered: T[] = []
  const reasons = new Map<string, Reason>()
  for (let round = 0; round < pending.length && ordered.length < pending.length; round++) {
    for (const [reason, group] of groups) {
      const next = group.find(f => !reasons.has(f.id))
      if (next) {
        reasons.set(next.id, reason)
        ordered.push(next)
      }
    }
  }
  return { ordered: ordered.filter(f => !readings[f.id].flags.reviewed), reasons }
}

export function sampleTrend(readings: Reading[]) {
  const measured = readings.filter(r => r.lightRead).length
  for (const key of ["dark", "bright"] as const) {
    const count = readings.filter(r => r.flags[key]).length
    if (count >= 3 && count * 2 > measured)
      return { topic: key, count, measured }
  }
}

export function sampleCoverage(r: ReturnType<typeof sampleReading>, topic: SampleTopic) {
  if (topic === "faces" || topic === "darkFaces" || topic === "brightFaces") return !r.flags.missing
  if (topic === "dark" || topic === "bright" || topic === "light") return r.lightRead
  if (topic === "color") return r.colorRead
  return true
}

// Read-only and local. Never turn a sentence in this box into an edit, a
// choice, another Adobe run, an agent message or a question about other photos.
export function sampleQuestion(text: string): SampleTopic | "all" | undefined {
  const q = text.toLowerCase().replace(/[’']/g, "").replace(/[^a-z0-9]+/g, " ").trim()
    .replace(/\b(?:dont|didnt|do not|doesnt|did not) match\b/g, "differ")
    .replace(/\bdid i (?:include|select|choose)\b/g, "included")
  if (!q || /\b(?:dont|not|except|exclude|without|never|shoot|gallery|shortlist|story|other)\b/.test(q)) return
  if (/\b(?:apply|delete|write|save|remove|fix|send|export|edit|change|make|brighten|darken|approve|undo|include|choose|select|match|adjust|add|discard|crop|straighten)\b/.test(q.replace("couldnt match", ""))) return
  if (/^(?:show (?:me )?)?(?:all|everything|all (?:photos|results|examples|options))$/.test(q)) return "all"
  if (/\b(?:all differences|every difference)\b/.test(q)) return "differences"
  if (/\b(?:mark|ignore|dismiss|return|restore|skip|unreview)\b/.test(q)) return
  const face = /\b(?:faces?|people|persons?)\b/.test(q)
  const dark = /\b(?:dark(?:er)?|dim(?:mer)?|underexposed|underexposure)\b/.test(q)
  const bright = /\b(?:bright(?:er)?|lighter|overexposed|overexposure)\b/.test(q)
  const color = /\b(?:colou?rs?|wb|white balance|casts?)\b/.test(q)
  const held = /\b(?:held|hold|skipped|failed|rejected|withheld|couldnt match)\b/.test(q)
  const missing = /\b(?:no|missing|missed|unverified|unknown|incomplete|couldnt|didnt detect)\b/.test(q)
  const included = /\b(?:included|chosen|chose)\b/.test(q)
  const light = /\b(?:exposure|brightness|light|lighting)\b/.test(q)
  if (Number(dark || bright || light) + Number(color) + Number(held) + Number(included) > 1) return
  if (held) return face || (missing && !q.includes("couldnt match")) ? undefined : "held"
  if (missing) return dark || bright || color || light || included ? undefined : face ? "missing" : "unknown"
  if (included) return face ? undefined : "included"
  if (color) return face ? undefined : "color"
  if (face) return dark === bright ? "faces" : dark ? "darkFaces" : "brightFaces"
  if (dark !== bright) return dark ? "dark" : "bright"
  if (light || (dark && bright)) return "light"
  if (/\b(?:reviewed|already checked|already seen)\b/.test(q)) return "reviewed"
  if (/\b(?:check|review|look at|start with|see|show me)\b.*\b(?:first|next)\b|^(?:where (?:do|should) i start|whats next|top three|priorities|review first)$/.test(q))
    return "first"
  if (/\b(?:attention|review|work|differ(?:ent|s|ences?)?|left|remaining|unresolved|check|needs? a look)\b/.test(q))
    return "review"
}
