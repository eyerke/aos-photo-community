import type { Tone } from "./studioTone.ts"
import { api } from "./api.ts"

export type Frame = {
  id: string
  filename: string
  edited: number
  pick: number
  rating: number
  captured_at?: string
  camera?: string
  lens?: string
  scene_id?: string
  misfire?: boolean
}
export type Choice = {
  proof?: string
  id: string
  filename: string
  role: string
  tags: string[]
  alternates: Choice[]
  swapped?: boolean
}
export type Story = {
  edition?: string | null
  version: number
  frames: Choice[]
  vision: number
  eligible: number
  missing: number
  seen: number
  canUndo: boolean
  feedback: number
}
export type Undo = { token: string; count: number; brushFrames?: string[] }
export type Summary = {
  total: number
  edited: number
  selected: number
  rejected: number
  frames: Frame[]
  limits: Record<string, number>
  undo: Undo | null
  pairs: { camera: string; lens: string; count: number }[]
}
export type Reference = { id: string; page: string; source: string; mono: boolean }
export type Library = { version: number; photos: Reference[]; canUndo: boolean }
export type Draft = { ticket: string; photos: Reference[]; page: string }
export type Plan = {
  revised?: boolean
  editRevision?: string
  cullRevision?: string
  additions?: string[]
  exchangeApproval?: string
  options?: {count:number;percent?:number;mustKeep?:import("./shortlistKeep.ts").MustKeep;method:"score"|"timeline"|"variety"|"story"|"wedding"|"personal";eyes:"include"|"avoid-warnings"}
  borrowed?: { title: string; layers?: import("./studioBorrow.ts").SourceVersion[] }
  preserve?: string[]
  matchPart?: import("./studioBrief.ts").Part
  topic?: string
  job?: string
  care?: string
  points?: { x: number; y: number }[]
  balanceVersion?: string
  other?: boolean
  like?: string[]
  avoid?: string[]
  remaining?: boolean
  intersect?: string[]
  query?: string
  reviewSet?: boolean
  starterReceipt?: string
  sourceScope?: string
  storyVersion?: number
  profileSet?: boolean
  briefSet?: boolean
  manualGroup?: boolean
  canvas?: {
    width: number
    height: number
    columns: number
    style: string
    gap: number
    border: number
    fit: string
    background: string
    format: string
  }
  finishCopy?: { noise: number; skin: number; filter: string; amount: number; format: string }
  afterExport?: Plan["delivery"]
  delivery?: { template: string; preset: string; start: number; edge?: number }
  profileId?: string
  name?: string
  changes?: Record<string, number>
  extras?: Record<string, number>
  perPhoto?: Record<string, Record<string, number>>
  image?: string
  referenceFrame?: string
  referenceId?: string
  strength?: number
  section?: string
  group?: string[]
  alreadyEdited?: string[]
  exclude?: string
  target?: string
  replacement?: string
  version?: number
  answer?: string
  id?: string
  intent: string
  count?: number
  control?: string
  scope?: string
  delta?: number
  mode?: string
}
export type Session = {
  library?: boolean
  shootName?: string
  details?: boolean
  previews?: boolean
  active: boolean
  shoot?: string
  until: number
  used: number
  pending: Plan[]
  config: object
}
export type Recipe = { id: string; name: string; mode: string; count: number }
export type Rule = {
  stamp: string
  source: string
  destinations: string[]
  mode: string
  count: number
  media: number
  ignored: number
  card: boolean
}
export type Run = {
  revision: number
  status: string
  note: string
  config?: Rule
  shoot?: string
  job?: string
}
export type Flows = { recipes: Recipe[]; state: Run }
export type Proof = Undo & {
  tone?: Tone
  resume?: {
    position: string
    marks: Record<string, {kind: "chosen" | "skipped" | "aside"; custom: boolean}>
  }
  proofVersions?: { take: number; available: number[] }
  base?: string
  prints?: string[]
  preserve?: string[]
  finishOmitted?: boolean
  take?: number
  takes?: Record<string, number>[]
  sample?: string
  samples?: string[]
  effect?: boolean
  restored?: string[]
  mask?: string
  local?: boolean
  geometry?: boolean
  proposed?: Record<string, number>
  previous?: Record<string, number>
  before: number
  after: number
  frames: string[]
  proof: string
  skipped: Record<string, number>
  weak?: boolean
  total: number
  references?: string[]
}
export type RunAction = (doIt: () => Promise<void>, working?: string) => void
export const tabs = {
  coverage: "Overview",
  story: "Story",
  adjust: "Adjust",
  looks: "Look Library",
  workflow: "Workflows",
  agents: "Agents",
}
export const labels: Record<string, string> = {
  portrait: "Make people stand out",
  grain: "Film texture",
  vignette: "Darker edges",
  crop: "Crop",
  straighten: "Straighten",
  subject: "Brighten people",
  background: "Dim the background",
  skin: "Soften skin",
  reference: "Match a photo",
  match: "Match reference brightness",
  Exposure2012: "Exposure",
  Temperature: "Warmth",
  Tint: "Tint",
  Contrast2012: "Contrast",
  Highlights2012: "Highlights",
  Shadows2012: "Shadows",
  Vibrance: "Vibrance",
  Texture: "Texture",
  Clarity2012: "Clarity",
  Saturation: "Saturation",
}
export const scopes: Record<string, string> = {
  group: "Chosen photos",
  frame: "This photo",
  scene: "This scene",
  story: "Story",
  shortlist: "Shortlist",
  stars: "Five stars",
  shoot: "Whole shoot",
}
export const steps: Record<string, string> = {
  import: "Import",
  cull: "Import → Cull",
  edit: "Import → Cull → Edit",
  story: "Import → Cull → Story",
  "edit-story": "Import → Cull → Edit → Story",
}
export function post<T>(url: string, body: object) {
  return api<T>("/studio/" + url, { method: "POST", body: JSON.stringify(body), cache: "no-store" })
}
export function refUrl(id: string, ticket?: string) {
  return "/engine/studio/ref/" + id + (ticket ? "?ticket=" + ticket : "")
}
export function storyUrl(sid: string, item: Choice, fallback: string) {
  return item.proof ? "/engine/studio/" + sid + "/story/" + item.id + "/proof/" + item.proof : fallback
}
export const asCount = (n: number) => n + " photo" + (n === 1 ? "" : "s")

export function actionName(p: Plan) {
  if (p.intent === "colorSet") return "Check Lightroom color · " + (scopes[p.scope ?? ""] ?? "Sample")
  if (p.intent === "balance" && p.mode === "lightroomProof") return "Preview the planned XMP · 1 photo"
  if (p.intent === "balance" && p.mode === "lightroomColor") return "Compare Lightroom color · 1 photo"
  if (p.intent === "balance") return "Review white balance · 1 photo"
  if (p.intent === "related")
    return (
      (p.mode === "moment" ? "Same moment" : "Similar photos") + " · Search " + asCount(p.group?.length ?? 0)
    )
  if (p.intent === "gallerySet") {
    const group = ({backlight:"Backlit faces",black:"Deep shadows",white:"Bright highlights",red:"Strong reds"} as Record<string,string>)[p.topic ?? ""]
    return (group ?? "Face lighting") + " · " + asCount(p.group?.length ?? 0) +
      (p.care === "faceDim" ? " · Soften face highlights" : p.care === "face" ? " · Face brush" : p.care === "highlights" ? " · Protect highlights" : "")
  }
  if (p.intent === "faceSet")
    return (p.care === "faceDim" ? "Soften bright faces · " : p.care === "face" ? "Review face brushes · " : "Review face lighting · ") + asCount(p.group?.length ?? 0)
  const scope = scopes[p.scope || "frame"]
  if (p.intent === "delivery") return "Review named export" + (p.group ? " · " + asCount(p.group.length) : "")
  if (p.intent === "layout") return "Prepare a photo layout"
  if (p.intent === "history") return "Open photo history"
  if (p.finishCopy) return "Review " + p.finishCopy.format.toUpperCase() + " retouch"
  if (p.reviewSet && p.group)
    return (
      (p.intent === "starter"
        ? "First edits"
        : p.control === "reference"
          ? "Match the look"
          : "Preview adjustments") +
      " · " +
      asCount(p.group.length)
    )
  if (p.intent === "profiles")
    return (
      (p.mode === "use" ? "Try profile" : "Create profile") +
      (p.name ? " · " + p.name : "") +
      (p.group ? " · " + asCount(p.group.length) : "")
    )
  if (p.intent === "group") return "Match a look · " + (p.section === "shoot" ? "whole shoot" : p.section)
  if (p.changes) return p.answer || "Adjust brightness and color"
  if (p.control === "psd") return "Layered Photoshop file"
  if (p.control === "soften") return "Touch up skin"
  if (p.control === "filter") return "Choose a filter"
  if (p.control === "blemish") return "Retouch a blemish"
  if (p.control === "denoise") return "Reduce noise"
  if (p.control === "dust") return "Review dust spots"
  if (p.control === "expression") return "Compare expressions"
  if (p.intent === "point") return p.control === "blink" ? "Choose open eyes" : "Open photo cleanup"
  if (p.answer) return p.answer
  if (p.control === "reference") return "Match a photo · " + p.strength + "%"
  if (p.control === "crop" || p.control === "straighten") return labels[p.control]
  switch (p.intent) {
    case "story":
      return "Build a " + p.count + "-photo story"
    case "workflow":
      return "Back up and " + steps[p.mode || "import"].toLowerCase()
    case "swap":
      return "Compare a story replacement"
    case "cull":
      return "Cull this shoot"
    case "shortlistPreview":
      return "Review " + (p.options?.method==="variety"?"up to ":"") + asCount(p.count??0) + " · " +
        (p.options?.method==="personal"?"Personal timeline":p.options?.method==="wedding"?"Wedding moments":p.options?.method==="story"?"Story":p.options?.method==="timeline"?"Timeline":p.options?.method==="variety"?"Variety":"Score") +
        (p.options?.mustKeep ? " · Required photos" : "")
    case "flagAdditions":
      if (p.exchangeApproval) return "Review swapping in " + asCount(p.additions?.length??0) + " at the same count"
      return "Review adding " + asCount(p.additions?.length??0) + " to the shortlist"
    case "burstChoice":
      return p.mode==="both"?"Keep both expressions · Add 1 photo":"Switch a flag · Same count"
    case "starter":
      return "Edit unedited photos · " + scope
    case "finish":
      return "Prepare Lightroom sidecars · " + scope
    default:
      return (
        (labels[p.control || ""] || "Adjust") +
        (p.control === "match" ? "" : " " + ((p.delta || 0) > 0 ? "+" : "") + (p.delta || 0)) +
        " · " +
        scope
      )
  }
}

export function changesFor(proof: Proof): Record<string, number> {
  return Object.fromEntries(
    Object.entries(proof.proposed || {})
      .map(([key, n]): [string, number] => [key, +(n - (proof.previous?.[key] ?? 0)).toFixed(2)])
      .filter(([, value]) => value !== 0),
  )
}
export function preference(key: string, n: number, detail = false) {
  if (detail) {
    const label = key === "Temperature" ? "Temperature" : (labels[key] ?? key)
    const unit = key === "Temperature" ? " K" : key === "Exposure2012" ? " EV" : ""
    return label + " " + (n > 0 ? "+" : "") + n + unit
  }
  const words: Record<string, string[]> = {
    Exposure2012: ["Darker", "Brighter"],
    Temperature: ["Cooler", "Warmer"],
    Tint: ["Less pink", "Less green"],
    Contrast2012: ["Softer light", "More depth"],
    Highlights2012: ["Softer bright areas", "Lighter bright areas"],
    Shadows2012: ["Deeper dark areas", "Lighter dark areas"],
    Vibrance: ["Calmer colors", "Richer colors"],
    Saturation: ["Less color", "More color"],
    Texture: ["Smoother detail", "Sharper detail"],
    Clarity2012: ["Softer edges", "Crisper edges"],
  }
  return words[key]?.[n > 0 ? 1 : 0] || labels[key] || key
}

export function inWords(changes: string[]) {
  const words: Record<string, [string, string]> = {
    Brightness: ["Darker", "Brighter"],
    Warmth: ["Cooler", "Warmer"],
    Contrast: ["Softer contrast", "Deeper contrast"],
    Clarity: ["Softer edges", "Crisper edges"],
    Texture: ["Smoother detail", "Stronger detail"],
    Tint: ["Less pink", "More pink"],
    Highlights: ["Softer highlights", "Brighter highlights"],
    Shadows: ["Deeper shadows", "More shadow detail"],
    Vibrance: ["Quieter colors", "Richer colors"],
    Saturation: ["Less color", "More color"],
  }
  const summary = changes.map((change) => {
    const pair = change.match(/^(\w+) ([+-])/)
    return pair && words[pair[1]] ? words[pair[1]][pair[2] === "+" ? 1 : 0] : change
  })
  return summary.slice(0, 3).join(" · ")
}
