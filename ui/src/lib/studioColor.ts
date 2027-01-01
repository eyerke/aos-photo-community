import { post } from "./studioTools.ts"

export const outcomes = {
  closer: "The camera’s white balance brings Adobe’s color closer to Studio.",
  similar: "The camera setting didn’t bring the color much closer.",
  farther: "The current setting is closer to Studio.",
  face: "The scene is closer, but a face moved further from Studio’s color.",
  mixed: "Some areas moved further from Studio’s color.",
  clipping: "The camera setting puts more detail at risk.",
  framing: "The framing differs too much for a reliable comparison.",
  detector: "I couldn’t check the faces in this photo.",
  detail: "There’s too little visible detail to compare reliably.",
} as const

export type LightReading = { gap: number; shift: number; faces?: number[] }
type LightCheck = {
  start: "current" | "camera" | "refined"
  gap: number
  attention: "face" | "brightness" | "difference"
}
export type LightTrial = {
  cameraFaceKey?: string
  before: LightReading
  after: LightReading
  camera: string
  ticket: string
  colorBefore: number
  colorAfter: number
  coverage: number
  hueBefore?: number
  hueAfter?: number
  curve: number[]
  mix?: [string, number, number] | null
  from: ColorView
}
export type FaceTrial = {
  curveSource?: "balanced" | "refined"
  selected?: boolean[]
  faceKeys: (string | null)[]
  from: ColorView
  before: LightReading & { faces: number[] }
  after: LightReading & { faces: number[] }
  amounts: number[]
  spill: number
  colorBefore: number
  colorAfter: number
  camera: string
  ticket: string
  crops: [string, string, string][]
}
export type ColorResult = {
  faceTargets?: { id: string; image: string }[]
  lightCheck?: LightCheck | null
  currentFaceKey?: string
  cameraFaceKey?: string
  portrait?: FaceTrial
  heldFaces?: Partial<Record<ColorView, string>>
  faceNotice?: { view: ColorView; text: string }
  currentLight?: LightReading
  cameraLight?: LightReading
  currentLightKey?: string
  cameraLightKey?: string
  balanced?: LightTrial
  heldLight?: Partial<Record<ColorView, string>>
  reason: keyof typeof outcomes
  ticket?: string
  refineKey?: string
  canRefineLight?: boolean
  canRefineShadows?: boolean
  current: string
  camera: string
  currentGap?: number
  cameraGap?: number
  currentCast?: string | null
  cameraCast?: string | null
  faces?: number | null
  coverage?: number
  clipping?: boolean
  risks?: { channel: string; end: "shadows" | "highlights"; before: number; after: number }[]
  trimmed?: boolean
}

export type Refinement = Omit<ColorResult, "current"> & {
  temperature: number
  tint: number
  ticket: string
  curve?: number[]
  shadowChannel?: "Red" | "Green" | "Blue"
}
export type ColorView = "Current XMP" | "As Shot" | "Refined" | "Balanced" | "Faces"
type Trial = { frame: string; lightCheck?: LightCheck | null } & (Refinement | { unavailable: string })
function permission(result?: ColorResult) {
  const allowCurve = result?.canRefineLight === true && !result.balanced
  const allowShadow = allowCurve && result.canRefineShadows === true
  return { allowCurve: allowCurve || undefined, allowShadow: allowShadow || undefined }
}

export function refinementHint(...results: (ColorResult | undefined)[]) {
  const choices = results.map(permission)
  if (choices.some(c => c.allowShadow))
    return "Photoshop checks white balance and can try editable curves for brightness and shadow detail. Up to six comparisons per photo on temporary copies."
  return choices.some(c => c.allowCurve)
    ? "Photoshop checks white balance and, if needed, an editable point curve. Up to five comparisons per photo on temporary copies."
    : "Photoshop checks white balance on temporary copies. Up to four comparisons per photo."
}

export async function refinePhoto(endpoint: string, id: string, key: string, result: ColorResult, version?: string) {
  const { allowCurve, allowShadow } = permission(result)
  const reply = await post<Trial>(endpoint, {
    action: version ? "refineColor" : "refine",
    frame: id,
    key,
    version,
    allowCurve,
    allowShadow,
    confirm: true,
  })
  if (
    reply.frame !== id ||
    ("unavailable" in reply
      ? !reply.unavailable
      : !reply.ticket ||
        !reply.camera ||
        reply.reason !== "closer" ||
        reply.clipping ||
        reply.risks?.length ||
        (reply.shadowChannel !== undefined && (
          !allowShadow || !reply.curve || !["Red", "Green", "Blue"].includes(reply.shadowChannel)
        )) ||
        !Number.isInteger(reply.temperature) ||
        !Number.isInteger(reply.tint) ||
        (reply.curve !== undefined && (
          !allowCurve || !Array.isArray(reply.curve) || reply.curve.length !== 9 ||
          !reply.curve.every(Number.isInteger) || !reply.curve.some(Boolean) ||
          !reply.currentLight || !reply.cameraLight || !(reply.cameraLight.gap < reply.currentLight.gap) ||
          reply.currentGap == null || reply.cameraGap == null || !(reply.cameraGap < reply.currentGap) ||
          reply.coverage == null
        )))
  )
    throw Error("The comparison changed. Reopen the photo to continue.")
  return reply
}

export async function checkFaces(
  endpoint: string,
  frame: string,
  key: string,
  origin: { version: string } | { sheet: string },
  from: ColorView,
  source: ColorResult & { refined?: Refinement },
  targets?: string[],
): Promise<ColorResult> {
  const start = source.portrait?.from ?? from
  const parent = start === "Balanced" ? source.balanced :
    start === "Refined" && source.refined?.curve ? source.refined : undefined
  const curve = start === "Balanced" ? "balanced" : parent ? "refined" : undefined
  const offsets = parent && ("after" in parent ? parent.after.faces : parent.cameraLight?.faces)
  if (curve && (!parent || !offsets?.length || (from !== "Faces" && key !== parent.cameraFaceKey)))
    throw Error("The starting preview changed. Reopen the comparison.")
  const selected = targets && source.faceTargets?.map(t => targets.includes(t.id))
  if (targets && (from === "Faces" || !targets.length || selected?.filter(Boolean).length !== targets.length))
    throw Error("The selected faces changed. Reopen the comparison.")
  const request = "version" in origin ? { version: origin.version, key } : { key: origin.sheet, faceKey: key }
  const r = await post<{ frame: string } & (FaceTrial | { unavailable: string; retryFaces?: boolean })>(endpoint, {
    action: "matchFaces",
    frame,
    targets,
    confirm: true,
    ...request,
  })
  if (r.frame !== frame) throw Error("The selected photo changed. Reopen the comparison.")
  if ("unavailable" in r && r.unavailable) {
    if (from === "Faces") throw Error(r.unavailable + " The previous preview is still selected.")
    if (selected && r.retryFaces)
      return { ...source, faceNotice: { view: from, text: r.unavailable } }
    return { ...source, heldFaces: { ...source.heldFaces, [from]: r.unavailable } }
  }
  if (
    "unavailable" in r ||
    r.curveSource !== curve ||
    (selected && (selected.length !== r.amounts?.length ||
      selected.some((on, i) => !on && (r.amounts[i] !== 0 || r.faceKeys?.[i] !== null)))) ||
    (curve && (r.ticket === parent?.ticket ||
      offsets?.length !== r.before?.faces?.length ||
      offsets?.some((offset, i) => offset !== r.before.faces[i]))) ||
    !r.ticket ||
    !r.camera ||
    !Array.isArray(r.amounts) ||
    !r.amounts.some(Boolean) ||
    !Array.isArray(r.faceKeys) ||
    r.faceKeys.length !== r.amounts.length ||
    !r.faceKeys.every((v) => v === null || (typeof v === "string" && !!v)) ||
    (from === "Faces" &&
      (!source.portrait ||
        source.portrait.ticket === r.ticket ||
        source.portrait.amounts.length !== r.amounts.length ||
        source.portrait.amounts.some((v, i) =>
          source.portrait?.faceKeys[i] === key ? Boolean(v) === Boolean(r.amounts[i]) : v !== r.amounts[i],
        ))) ||
    r.amounts.length > 8 ||
    !Number.isFinite(r.spill) ||
    !Number.isFinite(r.colorBefore) ||
    !Number.isFinite(r.colorAfter) ||
    !Array.isArray(r.crops) ||
    r.crops.length !== r.amounts.length ||
    !r.crops.every(
      (c) => Array.isArray(c) && c.length === 3 && c.every((x) => typeof x === "string" && x.length),
    ) ||
    ![r.before?.faces, r.after?.faces].every(
      (a) => Array.isArray(a) && a.length === r.amounts.length && a.every(Number.isFinite),
    ) ||
    r.amounts.some(
      (x, i) =>
        !Number.isInteger(x) ||
        Math.abs(x) > 50 ||
        (x !== 0 && Math.abs(r.before.faces[i]) <= Math.abs(r.after.faces[i])),
    )
  )
    throw Error("The face comparison changed. Reopen the photo.")
  return { ...source, faceNotice: undefined, portrait: { ...r, from: start, selected: selected ?? source.portrait?.selected } }
}

// The engine selects the starting version from this exact comparison.
// If its key or measurements are missing, never substitute another version.
export function lightTarget(result?: ColorResult & { refined?: Refinement }) {
  if (!result?.lightCheck || result.portrait || result.balanced || result.heldLight) return
  const { start, gap, attention } = result.lightCheck
  const rank = { face: 0, brightness: 1, difference: 2 }[attention]
  if (!Number.isFinite(rank) || !Number.isFinite(gap)) return
  const current = start === "current"
  const source = start === "refined" ? result.refined : result
  if (!source || (!current && (!source.ticket || source.reason !== "closer"))) return
  const from = { current: "Current XMP", camera: "As Shot", refined: "Refined" }[start]
  const reading = current ? source.currentLight : source.cameraLight
  const key = current ? source.currentLightKey : source.cameraLightKey
  if (!from || !key || reading?.gap !== gap) return
  return { from: from as ColorView, key, gap, rank, attention }
}

export async function checkLight(
  endpoint: string,
  frame: string,
  key: string,
  origin: { version: string } | { sheet: string; recommended?: true },
  from: ColorView,
  source: ColorResult,
): Promise<ColorResult> {
  const request = "version" in origin
    ? { version: origin.version, key }
    : { key: origin.sheet, lightKey: key, recommended: origin.recommended }
  const reply = await post<{ frame: string } & (LightTrial | { unavailable: string })>(endpoint, {
    action: "matchLight",
    frame,
    confirm: true,
    ...request,
  })
  if (reply.frame !== frame) throw Error("The selected photo changed. Reopen the comparison.")
  if ("unavailable" in reply && reply.unavailable)
    return { ...source, heldLight: { ...source.heldLight, [from]: reply.unavailable } }
  if (
    "unavailable" in reply ||
    !reply.camera ||
    !reply.ticket ||
    !Number.isFinite(reply.before?.gap) ||
    !Number.isFinite(reply.after?.gap) ||
    ("recommended" in origin && origin.recommended && reply.before.gap !== source.lightCheck?.gap) ||
    reply.before.gap <= reply.after.gap ||
    !Number.isFinite(reply.colorBefore) ||
    !Number.isFinite(reply.colorAfter) ||
    !Array.isArray(reply.curve) ||
    reply.curve.length !== 9 ||
    !reply.curve.every(Number.isInteger)
  )
    throw Error("The comparison changed. Reopen the photo.")
  return { ...source, balanced: { ...reply, from } }
}
// A closer color score can hide a darker subject under camera white balance.
// Mirror the three-level median tolerance used by the refinement check.
export function lightTradeoff(result: Pick<ColorResult, "reason" | "currentLight" | "cameraLight">) {
  const { currentLight: before, cameraLight: after } = result
  if (result.reason !== "closer" || !before || !after) return
  const face = after.faces?.some((n, i) => {
    const original = before.faces?.[i]
    return original != null && Math.abs(n) - Math.abs(original) > 3
  })
  if (face || after.gap - before.gap > 3)
    return face ? "a face differs more in brightness" : "brightness is further from Studio"
}

export function lightSummary(reading?: LightReading) {
  if (!reading) return ""
  const faces = reading.faces ?? []
  const near = faces.length && faces.every((n) => Math.abs(n) <= 6)
  const more = faces.length
    ? near
      ? faces.length === 1
        ? "The face is close in brightness."
        : "The faces are close in brightness."
      : faces.some((x) => x <= -8) && faces.some((x) => x >= 8)
        ? "Faces shifted in different directions."
        : faces.some((x) => x <= -8)
          ? faces.length === 1
            ? "The face looks darker."
            : "At least one face looks darker."
          : faces.some((x) => x >= 8)
            ? faces.length === 1
              ? "The face looks brighter."
              : "At least one face looks brighter."
            : ""
    : ""
  return [
    Math.abs(reading.shift) >= 7
      ? "The overall photo looks " + (reading.shift < 0 ? "darker" : "brighter") + " than Studio."
      : "",
    more,
  ]
    .filter(Boolean)
    .join(" ")
}
