import { watchFaces, wholeEffect, type Reading, type Follow } from "./studioDetail.ts"

export const lightingScopes = {
  shoot: "Whole shoot",
  edited: "Edited photos",
  story: "Saved story",
  shortlist: "Shortlist",
  stars: "Five stars",
}
export type LightingScope = keyof typeof lightingScopes | "photo" | "group"
export type Axis = "light" | "tint" | "warmth"
export type LightingTrial = {
  render: string
  image: string
  before: number | null
  after: number | null
  current: Reading
  whole: Reading
  effective: number
  slot: number
  delta: number
  tested: number
  preferred: boolean
  details: Follow[]
}

export function lightingQuestion(text: string): LightingScope | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[.?!]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:please |can you |could you )+/, "")
  const request = q.match(
    /^(?:(?:check|compare|review|audit|scan|look for|find|show me) (?:the |my |our )?(?:(?:inconsistent|uneven) )?(?:lighting|light|colors?|colour|tone|brightness|exposure|white balance)(?: (?:drift|changes|differences|consistency|inconsistencies|shifts|outliers))?|which photos (?:stand out|look (?:different|too dark|too bright))|(?:lighting|exposure|color) (?:check|outliers)) (?:across|in|throughout|for|on|between) (?:my |this |our |the |all )?(.+)$/,
  )
  const reverse = q.match(
    /^(?:check|scan|review|compare) (?:this |my |the |all )?(.+?) for (?:uneven |inconsistent |changes in )?(?:lighting|exposure|white balance|brightness|color|colour)(?: differences| shifts| drift| outliers)?$/,
  )
  const everyday = q.match(
    /^(?:do|does|are|is) (?:the |my |these |this |all )?(.+?) (?:all )?(?:look |feel )?(?:consistent|even|match|match in (?:brightness|color)|lit evenly|evenly lit|consistent in (?:brightness|color|exposure))$/,
  )
  const group = request?.[1] ?? reverse?.[1] ?? everyday?.[1]
  if (group && /^(?:whole |entire )?(?:set|gallery|shoot|photos|images|frames)$/.test(group)) return "shoot"
  if (group === "edits" || group === "edited photos") return "edited"
  if (group === "story" || group === "saved story") return "story"
  if (group === "shortlist") return "shortlist"
  if (group && /^(?:5|five)[ -]star (?:photos|images)$/.test(group)) return "stars"
  if (
    /^(?:check (?:my |the )?(?:gallery|shoot) lighting|lighting check|check lighting consistency|find (?:lighting|exposure|color) outliers)$/.test(
      q,
    )
  )
    return "shoot"
}

export function direction(axis: Axis, value: number) {
  return { light: ["darker", "brighter"], warmth: ["cooler", "warmer"], tint: ["greener", "more magenta"] }[
    axis
  ][Number(value > 0)]
}
export function evaluateTrial(t: LightingTrial) {
  const before = t.before,
    after = t.after
  const measured = before != null && after != null
  const closer =
    measured && t.preferred && Math.round(Math.abs(before) * 10) - Math.round(Math.abs(after) * 10) >= 5
  const summary = !measured
    ? "The framing no longer matches. Keep the current edit."
    : !closer
      ? "There’s no clear gain after checking the rest of the photo. I’d keep the current edit."
      : "The measured difference on the displayed references drops from " +
        Math.abs(before) +
        " to " +
        Math.abs(after) +
        "."
  const effects = [
    watchFaces(t.details, { left: 0, right: 0, top: 0, bottom: 0 }),
    wholeEffect(t.current, t.whole, "high"),
    wholeEffect(t.current, t.whole, "low"),
  ]
    .filter(Boolean)
    .join(" ")
  return { summary, effects, closer }
}

export type FaceMode = "all" | "shade" | "bright"
// Intercept even incomplete set requests before they reach a generic subject edit.
// The on-device planner must still recognize the entire instruction.
// An explicit creative choice on one attached photo is independent of a
// clipping warning. Sets only review detected warnings and never inherit it.
export function softerFaceRequest(text: string): "photo" | "set" | "clarify" | undefined {
  const q = text.trim().toLowerCase().replace(/’/g, "'").replace(/[.!?]+$/, "")
    .replace(/\s+/g, " ").replace(/^(?:(?:hey|please|can you|could you) )+/, "")
    .replace(/,? (?:and |but )?(?:without (?:changing|touching|darkening)|leave|keep|preserve|don't (?:change|touch|darken)) (?:the )?(?:backgrounds?|sky|warmth|color|rest of (?:the )?(?:photo|image|scene))(?: alone| unchanged| as is| the same)?$/, "")
  if (!/\bfaces?\b/.test(q) ||
    /\b(?:texture|skin smoothing|noise|focus|sharpness|clarity|redness|wrinkles)\b/.test(q)) return
  if (!/^(?:(?:just|only) )?(?:tone down|dim|darken|bring down|pull back|burn|reduce (?:the )?(?:brightness|light) on|soften (?:the )?highlights on|make .+ (?:less bright|darker)|(?:my|this|that|the|his|her|their|these|those) faces? (?:is|looks?|are) (?:a little |a bit |slightly )?too bright)\b/.test(q)) return
  if (/\bfaces\b/.test(q)) return "set"
  const one = q.replace(/^(?:just|only) /, "")
    .replace(/(?: in this photo| only)$/, "")
    .replace(/(?: a little| a bit| slightly)(?= (?:darker|less bright|too bright)|$)/, "")
    .replace(/(?:this|that|the|my|his|her|their) (?:bright |overexposed )?face\b/, "face")
  return /^(?:(?:tone down(?: (?:the )?highlights on)?|dim|darken|bring down|pull back|burn|reduce (?:the )?(?:brightness|light) on|soften (?:the )?highlights on) (?:just |only )?face|make (?:just |only )?face (?:less bright|darker)|face (?:is|looks) too bright)$/.test(one)
    ? "photo" : "clarify"
}

export function faceBrushRequest(text: string) {
  const q = text.trim().toLowerCase().replace(/\s+/g, " ").replace(/^(?:please |can you |could you |hey )+/, "")
  if (!/^(?:(?:only|just) )?(?:brighten|lighten|lift|fix|recover|dodge|bring up|add light to|make)\b/.test(q))
    return false
  if (!/\b(?:people|faces)\b/.test(q)) return false
  if (/\bmake\b/.test(q) && !/\b(?:brighter|lighter|less dark)\b/.test(q)) return false
  const explicit = /\b(?:only|just|both|dodge|these|those|selection|selected|results|group)\b/.test(q) ||
    (/\bfaces\b/.test(q) && /\b(?:sky|backgrounds?|rest of)\b/.test(q))
  if (!explicit && (faceLightQuestion(q) || unresolvedLightSet(q))) return false
  return explicit || /\b(?:faces|dark|shadow\w*|shade|backlit|shoot|shortlist|set|gallery|photos|shots|frames|images)\b/.test(q)
}

export function brushScope(value: unknown): value is Exclude<LightingScope, "photo" | "story"> {
  return value === "group" || value === "edited" || value === "shoot" || value === "shortlist" || value === "stars"
}

// A singular face refers to the attached photo only. Pronouns never
// determine a person's identity. The photographer chooses in a group.
export function faceFillQuestion(text: string) {
  const q = text.trim().toLowerCase().replace(/[’]/g, "'").replace(/[.!?]+$/, "")
    .replace(/\s+/g, " ").replace(/^(?:hey |please |can you |could you )+/, "")
    .replace(/(?:,? (?:but |and )?(?:without (?:changing|touching|brightening|blowing out)|leave|keep|don't (?:change|touch)) (?:the )?(?:background|sky|rest of the photo)(?: alone| unchanged| as is| the same)?)$/, "")
  if (/^bring (?:this|that|the|his|her|their|my) face out of (?:the )?(?:shadow|shadows)$/.test(q)) return true
  return /^(?:(?:brighten|lighten|lift|bring up|dodge|add (?:some |a little )?light to|fill (?:in )?(?:the )?shadows on) (?:just |only )?(?:this|that|the|his|her|their|my) (?:backlit |dark )?face(?: only| a little| in this photo)?|(?:make )?(?:this|the|his|her|their|my) face (?:a (?:bit|little) )?brighter|(?:try |preview )?(?:a )?face (?:brush|fill)(?: on this photo)?)$/.test(q)
}

export function intentionalLight(text: string): FaceMode | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[’]/g, "'")
    .replace(/[.?!]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^please /, "")
  if (
    /^(?:(?:this|that|the) (?:silhouette|backlight|shadow|shade) (?:is|was) (?:intentional|on purpose)|(?:this|that|the) shadows (?:are|were) (?:intentional|on purpose)|i (?:want|wanted|like) (?:the |this |that |a )silhouette|(?:keep|leave) (?:this|that|it|them) (?:in (?:the )?(?:shade|shadows?)|as a silhouette)|i (?:shot|made) (?:this|that|it) as a silhouette)$/.test(
      q,
    )
  )
    return "shade"
  if (
    /^(?:(?:this|that|the) (?:bright light|glow) (?:is|was)|(?:these|those|the) highlights (?:are|were)) (?:intentional|on purpose)$/.test(
      q,
    )
  )
    return "bright"
  if (
    /^(?:(?:keep|preserve) (?:this|that|the) light(?:ing)?(?: on this (?:photo|image|frame))?|(?:this|the|that) light(?:ing)? (?:is|was) (?:intentional|on purpose)|(?:leave|keep) (?:this|the) light(?:ing)? (?:alone|as (?:it is|is)))$/.test(
      q,
    )
  )
    return "all"
}
export type FaceSource = "edit" | "camera" | "story"
type Level = { dark: number; bright: number; red: number; median: number; upper: number }
export type FaceCue = {
  id: string
  kept?: string | null
  similar?: number[]
  source: FaceSource
  editable: boolean
  reason: "backlight" | "black" | "white" | "red" | "manual"
  kind: "shade" | "bright"
  reading: Level
  surround: number | null
  position: number
  faces: number
}
export type FaceView = {
  id: string
  kept?: string | null
  name: string
  image: string
  crop: string
  area: { left: number; right: number; top: number; bottom: number }
}
export type FaceTrial = {
  spill?: number
  mask?: string
  recoveryHeld?: FaceTrial["caution"]
  newClips?: number
  narrow?: boolean
  remaining?: FaceCue["reason"] | null
  protection?: {newWhite:number; whiteChange:number;channelChange:number;held:boolean}
  alternative?: FaceTrial
  image: string
  crop: string
  after: Level
  preferred: boolean
  otherShift: number
  caution: "faces" | "highlights" | "shadows" | "limited" | "spill" | null
  control: "Highlights2012" | "Shadows2012" | "Exposure2012" | "subject" | "faceFill"
  effective: number
  delta: number
  render: string
  tested: number
  meter: { RGB: number[] }
  trialMeter: { RGB: number[] }
}

const concern =
  "(face lighting|light on faces|lighting on faces|face exposure|backlit (?:faces|portraits|photos)|faces in (?:the )?(?:shadows?|shade)|(?:underexposed|overexposed|blown out|dark|bright|shadowed) faces|clipped faces|faces (?:that (?:look|are) )?too (?:dark|bright))"
const fixVerb = "(fix|balance|brighten|lift|recover|bring up|preview fixes for|show me fixes for|help me fix)"
// A partially understood set request must not fall through to a generic edit.
export function unresolvedLightSet(text: string) {
  const q = text
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you) )+/, "")
  return new RegExp("^" + fixVerb + " (?:the |any )?" + concern + "\\b").test(q) && !faceLightQuestion(text)
}
export function faceLightQuestion(
  text: string,
): { scope: LightingScope; faces: FaceMode; kept?: true; set?: true } | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[.?!]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you) )+/, "")
  // Require an explicit collection or a plural search. A question on a single photo stays in Detail.
  const scope =
    "(?:(?:my|our|the|this|these|all) )?((?:(?:whole|entire) )?(?:shoot|set|gallery)|photos|edits|edited photos|shortlist|(?:saved )?story|(?:5|five)[ -]star photos)"
  const kept = q.match(
    new RegExp(
      "^(?:show(?: me)?|review|revisit|find) (?:the |my )?(?:(?:face )?lighting (?:i|we) kept|kept (?:face )?lighting|photos where (?:i|we) kept (?:the )?light(?:ing)?|intentional (?:shadows|silhouettes|highlights))(?:(?: in| from| on) " +
        scope +
        ")?$",
    ),
  )
  if (kept) {
    const target = kept[1] ? lightingQuestion("check lighting across " + kept[1]) : "shoot"
    if (target)
      return {
        scope: target,
        faces: q.includes("highlights") ? "bright" : /shadows|silhouettes/.test(q) ? "shade" : "all",
        kept: true,
      }
  }
  const fix = q.match(
    new RegExp("^" + fixVerb + " (?:the |any )?" + concern + "(?: (?:in|across|on|from) " + scope + ")?$"),
  )
  if (fix) {
    const issue = fix[2]
    const target = fix[3] ? lightingQuestion("check lighting across " + fix[3]) : "edited"
    const mode = /bright|clipped|blown|overexposed/.test(issue)
      ? "bright"
      : /dark|backlit|shad|underexposed/.test(issue)
        ? "shade"
        : "all"
    if (
      !target ||
      target === "story" ||
      (!fix[3] && /^(face exposure|face lighting)$/.test(issue)) ||
      (/^(lift|brighten|bring up)$/.test(fix[1]) && mode !== "shade")
    )
      return
    return { scope: target, faces: mode, set: true }
  }
  const forward = q.match(
    new RegExp(
      "^(?:find|look for|check|scan for|show me|review|flag|audit) (?:the |any )?" +
        concern +
        "(?:(?: in| across| on| from) " +
        scope +
        ")?$",
    ),
  )
  const reverse = q.match(new RegExp("^(?:check|review|scan|search) " + scope + " for " + concern + "$"))
  const plain = q.match(
    /^(?:which photos (?:have|show)|where are|are there (?:any )?)\s*(?:the )?(faces in (?:the )?(?:shadows?|shade)|backlit (?:portraits|faces)|(?:dark|underexposed|overexposed|bright) faces|faces (?:too dark|too bright))$/,
  )
  const what = forward?.[1] ?? reverse?.[2] ?? plain?.[1] ?? (q === "face light check" ? "face lighting" : "")
  if (!what) return
  const group = forward?.[2] ?? reverse?.[1]
  const target = group ? lightingQuestion("check lighting across " + group) : "shoot"
  if (!target) return
  const faces = /bright|clipped|blown|overexposed/.test(what)
    ? "bright"
    : /dark|backlit|shad|underexposed/.test(what)
      ? "shade"
      : "all"
  return { scope: target, faces }
}

export function faceSetting(t: FaceTrial) {
  const value = t.effective
  const label = {
    Exposure2012: "Exposure",
    Shadows2012: "Shadows",
    Highlights2012: "Highlights",
    subject: "Subject light",
    faceFill: "Face brush",
  }[t.control]
  return (
    label +
    " " +
    (t.control === "subject"
      ? Math.round(value * 100) + "%"
      : (value > 0 ? "+" : "") + Number(value.toFixed(2)) +
          (t.control === "Exposure2012" || t.control === "faceFill" ? " EV" : ""))
  )
}

export function faceNote(cue: FaceCue, t: FaceTrial) {
  const changed = cue.reading.median + " to " + t.after.median
  const warning =
    t.caution &&
    {
      faces: "Another face or color channel could lose detail.",
      highlights: "More of the photo would approach pure white or clip a color channel.",
      shadows: "More of the photo would fall near black.",
      limited: "I couldn’t find a clear gain in this area.",
      spill: "Too much of the surrounding scene would change.",
    }[t.caution]
  if (t.control === "faceFill") {
    const other = cue.faces < 2 ? "" : t.otherShift === 0
      ? " Brightness stayed steady on the other measured faces."
      : " The largest change on another face was " + t.otherShift + (t.otherShift === 1 ? " level." : " levels.")
    return (warning ? warning + " " : "") + "This face moves from " + changed + "." + other +
      (t.spill === 0 ? " No change over 3 levels outside the brush area." :
        t.spill == null ? "" : " " + t.spill + "% of the surrounding area changed by over 3 levels.")
  }
  const affected =
    t.control === "subject"
      ? "The subject adjustment stays in Studio. It won’t transfer to Lightroom."
      : "This adjustment affects the whole photo."
  const others = t.otherShift >= 5 ? " Another face area shifts by " + t.otherShift + " levels." : ""
  return (
    (warning ? warning + " " : "") +
    "The face area moves from " +
    changed +
    " on a brightness scale of 0–255." +
    others +
    " " +
    affected
  )
}

// The same EV can move both faces by a similar amount while the original
// renders are far apart. Describe each gap against Studio, even if it flips.
export function faceRenderGap(studioBefore: number, studioAfter: number, before: number, after: number) {
  const values = [studioBefore, studioAfter, before, after]
  if (values.some(v => !Number.isInteger(v) || v < 0 || v > 255))
    throw Error("Check the face brightness readings again.")
  const first = before - studioBefore
  const last = after - studioAfter
  const describe = (d: number) => Math.abs(d) + (Math.abs(d) === 1 ? " level " : " levels ") +
    (d > 0 ? "brighter" : "darker")
  if (!first && !last) return "Both previews have the same face brightness before and after."
  if (!first) return "The face starts equally bright. Camera Raw finishes " + describe(last) + "."
  const start = "Camera Raw starts " + describe(first) + " than Studio"
  if (!last) return start + ". The final brightness matches."
  if (first === last) return "Camera Raw is " + describe(first) + " than Studio before and after."
  return start + " and finishes " + describe(last) + "."
}
