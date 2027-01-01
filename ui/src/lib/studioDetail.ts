import { percent } from "./studioMeter.ts"

export type End = "high" | "low"
export type Area = { left: number; top: number; right: number; bottom: number }
export type Point = { x: number; y: number }
export type Reading = {
  pixels: number
  meter: Record<"RGB" | "Red" | "Green" | "Blue" | "Light", [number, number]>
}
export type Question = { end: End; subject?: string; scan?: boolean; position?: "left" | "right" | number }

export function detailQuestion(text: string): Question | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[.?!]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:please |can you |could you )+/, "")
  if (
    /\b(?:then|edit|apply|export|remove|erase|crop|adjust|brighten|darken|all photos|whole shoot|every photo)\b/.test(
      q,
    )
  )
    return
  if (
    /^(?:what should (?:i|we) (?:check|look at)(?: (?:first|in this (?:photo|shot|frame)))?|where (?:am i|are we) losing detail|check (?:this|the) photo for clipping|show (?:me )?(?:the )?(?:areas to check|trouble spots))$/.test(
      q,
    )
  )
    return { end: "high", scan: true }
  const recover = q.match(
    /^(?:bring back|find|restore|recover|save|show me)(?: some| more| the)? (?:details?|texture) (?:in|on|from) (?:the |her |his |their |my |this |that )?(?:white |bright |wedding )?(dress|gown|veil|lace|sky|clouds|shirt|snow|flowers|window|highlights|area)$/,
  )
  if (recover) return { end: "high", subject: recover[1] }
  if (/^(?:find|show me) (?:the |all |their |our )?faces$/.test(q)) return { subject: "faces", end: "low" }
  const face = q.match(
    /^(?:check|inspect|meter|show me|is) (?:the )?(?:(left|right) face|face (?:on the (left|right)|#?([1-8])))(?: (?:too )?(dark|bright|clipped|blown out))?$/,
  )
  if (face)
    return {
      end: face[4] && face[4] !== "dark" ? "high" : "low",
      subject: "face",
      position: face[3] ? Number(face[3]) : (face[1] || face[2]) === "left" ? "left" : "right",
    }
  if (/^(?:show (?:me )?|open )?(?:the )?(?:spot meter|area meter|detail check)$/.test(q))
    return { end: "high" }
  if (
    !/^(?:am i|are (?:we|these|there|my|our|the|his|her|their)|is|have (?:i|we)|did (?:i|we)|do (?:i|we)|check|inspect|meter|measure|show me|where|how (?:much|bright|dark)|has|does)\b/.test(
      q,
    )
  )
    return
  const subject = q.match(
    /\b(?:dress|gown|suit|tuxedo|jacket|veil|lace|sky|clouds|shirt|hair|face|faces|cheeks|skin|flowers|window|eyes|forehead|snow|shoes|background|foreground|bouquet)\b/,
  )?.[0]
  const area = /\b(?:this|an|the|that|a) (?:area|part|spot|region)\b/.test(q)
  if (!area && !subject) return
  if (
    !/^(?:check|inspect|meter|measure)\b/.test(q) &&
    !/\b(?:black|white|detail|texture|clipping|clipped|blown|blow|blowing|dark|bright|exposure|highlights?|shadows?|darkest|brightest|crushed|crush|underexposed|overexposed|histogram)\b/.test(
      q,
    )
  )
    return
  if (
    /\b(?:swap|identity|retouch|blemishes|focus|sharp|smile|closed|blur|blinking|dust|red eyes?|selected|select|mask|replace|delete|smooth|copy|paste|sync|send|rate|rename)\b/.test(
      q,
    )
  )
    return
  const low = /\b(?:black|shadows?|dark|darkest|crush|crushed|underexposed)\b/.test(q)
  const high = /\b(?:bright|brightest|highlights?|white|blow|blown|blowing|overexposed)\b/.test(q)
  const defaultLow = /^(suit|tuxedo|hair|eyes|face|faces|cheeks|skin|jacket)$/.test(subject ?? "")
  return { subject, end: low || (!high && defaultLow) ? "low" : "high" }
}

const clamp = (v: number, max = 1) => Math.max(0, Math.min(v, max))
export function rectangle(a: Point, b: Point): Area {
  const w = Math.abs(b.x - a.x),
    h = Math.abs(b.y - a.y)
  if (w < 0.015 && h < 0.015) {
    const left = clamp(a.x - 0.075, 0.85),
      top = clamp(a.y - 0.075, 0.85)
    return { left, top, right: left + 0.15, bottom: top + 0.15 }
  }
  return {
    left: clamp(Math.min(a.x, b.x)),
    right: clamp(Math.max(a.x, b.x)),
    top: clamp(Math.min(a.y, b.y)),
    bottom: clamp(Math.max(a.y, b.y)),
  }
}

export function moveArea(box: Area, key: string, step: number): Area {
  const w = box.right - box.left,
    h = box.bottom - box.top
  const factor = key === "-" ? 0.8 : key === "+" || key === "=" ? 1.25 : 1
  const width = Math.min(1, Math.max(0.03, w * factor)),
    height = Math.min(1, Math.max(0.03, h * factor))
  const left = clamp(
    box.left + (w - width) / 2 + (key === "ArrowRight" ? step : key === "ArrowLeft" ? -step : 0),
    1 - width,
  )
  const top = clamp(
    box.top + (h - height) / 2 + (key === "ArrowDown" ? step : key === "ArrowUp" ? -step : 0),
    1 - height,
  )
  return { left, top, right: left + width, bottom: top + height }
}

export type Change = { meanAbsoluteRGB: number; percentChangedBy4: number } | null
export const barelyChanged = (change?: Change) =>
  change != null && change.meanAbsoluteRGB < 0.1 && change.percentChangedBy4 < 0.1

export function readDetail(data: Reading, end: End, prior?: Reading, change?: Change) {
  const index = end === "high" ? 1 : 0
  const val = data.meter.RGB[index]
  const before = prior?.meter.RGB[index]
  const edge = end === "high" ? "white" : "black"
  const colors = ["Red", "Green", "Blue"] as const
  const peak = colors.reduce((a, b) => (data.meter[a][index] >= data.meter[b][index] ? a : b))
  const single = data.meter[peak][index]
  if (before !== undefined) {
    if (barelyChanged(change)) return "This area barely changed. I’d keep Current for this detail."
    if (percent(before) === percent(val))
      return "No visible change in this reading. Compare the texture before choosing."
    if (
      Math.abs(val - before) < 0.05 ||
      (data.pixels === prior?.pixels && (Math.abs(val - before) * data.pixels) / 100 < 5)
    )
      return "The reading barely moved. Judge the texture at full size."
    if (val > before)
      return "More of this area is near " + edge + ". Try Current if you prefer the detail there."
    return (
      "Pixels near " +
      edge +
      " went from " +
      percent(before) +
      " to " +
      percent(val) +
      ". Check the rest of the photo before you apply."
    )
  }
  if (single >= val + 1 && single >= 2 * val)
    return (
      peak +
      " reaches the " +
      (index ? "bright" : "dark") +
      " end in " +
      percent(single) +
      " of this area. Check color detail separately."
    )
  if (!val)
    return "No pixels in this area are near " + edge + ". Look for the detail you care about at full size."
  if (val >= 10)
    return (
      "A large part of this patch is near " +
      edge +
      ". Toggle the overlay to check the texture. The RAW may hold more detail."
    )
  return "Check texture in the marked areas. The preview can’t tell how much detail the RAW can recover."
}

export function wholeEffect(before: Reading, after: Reading, end: End) {
  // Moving away from one extreme can push another part of the photo toward the other.
  const opposite = end === "high" ? 0 : 1
  const a = before.meter.RGB[opposite],
    b = after.meter.RGB[opposite]
  if (b - a < 0.05 || ((b - a) * after.pixels) / 100 < 5) return
  return (
    "Whole photo · Near " +
    (opposite ? "white" : "black") +
    " rises from " +
    percent(a) +
    " to " +
    percent(b) +
    "."
  )
}

export type SpotReading = Reading & { medianLight: number }
export type Spot = {
  kind: "face" | "cheek" | "light" | "dark" | "background" | "sky"
  label: string
  area: Area
  current: SpotReading
}
export type Follow = Spot & { trial?: SpotReading | null }

export function suggestedSpot(request: Question, spots: Spot[]): { spot: Spot; end: End } | undefined {
  if (request.scan) {
    // Suggest where to look first. Avoid ranking people by skin brightness.
    const cues = spots
      .flatMap((spot) =>
        (["low", "high"] as const).map((end, i) => {
          const { RGB, Red, Green, Blue } = spot.current.meter
          return { spot, end, score: Math.max(RGB[i], Math.max(Red[i], Green[i], Blue[i]) * 0.2) }
        }),
      )
      .sort((a, b) => b.score - a.score)
    const first = cues[0]
    if (first && first.score >= 1 && (first.spot.current.pixels * first.score) / 100 >= 10) return first
    return
  }
  if (!request.subject) return
  const group: Record<string, Spot["kind"]> = {
    dress: "light",
    gown: "light",
    suit: "dark",
    tuxedo: "dark",
    jacket: "dark",
    sky: "sky",
    clouds: "sky",
    face: "face",
    faces: "face",
    skin: "cheek",
    cheeks: "cheek",
    background: "background",
  }
  const kind = group[request.subject]
  const matches = spots.filter((spot) => spot.kind === kind)
  if (request.position) {
    if (matches.length < 2) return
    const index =
      typeof request.position === "number"
        ? request.position - 1
        : request.position === "left"
          ? 0
          : matches.length - 1
    return matches[index] ? { spot: matches[index], end: request.end } : undefined
  }
  // A specific person's face is ambiguous when the frame has several people.
  if (kind === "cheek" && spots.filter((s) => s.kind === "face").length > 1) return
  if (matches.length === 1 || (matches.length && request.subject === "faces"))
    return { spot: matches[0], end: request.end }
}

export function watchFaces(rows: Follow[], box: Area) {
  const impacts = rows
    .flatMap(({ kind, label, area, current, trial }) => {
      if (kind !== "face" || !trial) return []
      const x = (area.right + area.left) * 0.5,
        y = (area.bottom + area.top) * 0.5
      if (x >= box.left && x <= box.right && y >= box.top && y <= box.bottom) return []
      const delta = trial.medianLight - current.medianLight
      if (Math.abs(delta) < 8) return []
      return [{ label, delta, from: current.medianLight, to: trial.medianLight }]
    })
    .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta))
  if (!impacts.length) return
  const { label, delta, from, to } = impacts[0]
  if (impacts.length > 1 && impacts.every((r) => Math.sign(r.delta) === Math.sign(delta))) {
    const all = rows.filter((r) => r.kind === "face").length
    const subject = impacts.length === 2 && all === 2 ? "Both face areas" : impacts.length + " face areas"
    return (
      subject +
      " get " +
      (delta < 0 ? "darker" : "brighter") +
      ". " +
      label +
      " moves from " +
      Math.round((from * 100) / 255) +
      "% to " +
      Math.round((to * 100) / 255) +
      "% brightness."
    )
  }
  return (
    label +
    " also gets " +
    (delta < 0 ? "darker" : "brighter") +
    ". Median brightness moves from " +
    Math.round((from * 100) / 255) +
    "% to " +
    Math.round((to * 100) / 255) +
    "%."
  )
}
