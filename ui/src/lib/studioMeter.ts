export const views = ["RGB", "Light", "Red", "Green", "Blue"] as const
export type Channel = (typeof views)[number]
type Color = Exclude<Channel, "RGB">
type FaceBrush =
  | { enabled: false }
  | { invalid: true }
  | {
      enabled: true
      studioEV: number
      xmpEV: number
      matched: boolean
      atApproval?: { studioGain: number; firstGain: number; matchedGain: number }
    }

export type Analysis = {
  lightroomColor?: "asShot" | "matched" | "balanced" | "faces" | "inactive" | null
  faceBrush?: FaceBrush | null
  filename: string
  camera: string
  lens: string
  aperture: number
  shutter: string | number
  iso: number
  channels: number[][]
  dark: number
  bright: number
  light?: number[]
  edges?: Record<Color, [number, number]>
  pixels?: number
  baseline?: Record<Channel, [number, number]>
  end?: "high" | "low"
  view?: Channel
  explain?: boolean
}

// A question about a handoff is never permission to render, write or apply.
export function handoffQuestion(text: string) {
  const q = text.toLowerCase().trim().replace(/[?!.,]+$/, "").replace(/\s+/g, " ")
  return (
    /^(?:will|does|would) (?:this|it|the face|this (?:edit|photo|face)|my edit) look (?:the same|different|brighter) in (?:lightroom(?: classic)?|lr|camera raw|acr)$/.test(q) ||
    /^(?:what|which) (?:face )?(?:brush|exposure|mask|ev|strength|setting) (?:does|will|would) (?:lightroom(?: classic)?|lr|camera raw|the xmp) (?:use|get|receive)$/.test(q) ||
    /^(?:why (?:is|was) (?:the |my |this )?(?:lightroom|lr|camera raw|xmp) (?:face )?(?:mask|exposure|brush|ev|strength) (?:weaker|lower|softer|different)|(?:show|explain) (?:me )?(?:my |the )?(?:lightroom|lr|xmp|camera raw) (?:face )?(?:brush|mask|exposure|strength))$/.test(q)
  )
}

export function explainBrush(brush: Analysis["faceBrush"]) {
  if (brush === undefined || (brush && "invalid" in brush))
    return "I couldn’t verify the face brush. Check this edit before sending it to Lightroom."
  if (!brush?.enabled)
    return (brush ? "Face light is turned off." : "There’s no Studio face brush on this photo.") +
      " Lightroom can still render color and brightness differently."
  const ev = (value: number) => (value < 0 ? "" : "+") + value.toFixed(2) + " EV"
  if (!brush.matched)
    return "The XMP would use the same face brush as Studio (" + ev(brush.studioEV) +
      ")" +
      (brush.studioEV < 0 ? ". Check the reduction in Lightroom. Adobe may render it differently."
        : ". Adobe can brighten the face more at the same setting. There’s no matched brush on this edit.")
  const m = brush.atApproval
  return "The XMP would use a softer face brush, " + ev(brush.xmpEV) + " instead of Studio’s " +
    ev(brush.studioEV) + "." +
    (m ? "\nWhen you approved it, Studio lifted face brightness by " + m.studioGain +
      " levels. Camera Raw lifted it by " + m.firstGain + " with the original brush and " +
      m.matchedGain + " with the softer one." : "") +
    "\nThat check covers the change in face brightness only. Color and overall brightness can still differ in Lightroom."
}

export type BrushCounts = { original: number; matched: number; disabled: number; invalid: number }

export type ColorCounts = { asShot: number; matched?: number; balanced?:number; faces?:number; inactive: number }
export function colorSummary(counts?: ColorCounts) {
  if (!counts || !(counts.asShot || counts.matched || counts.balanced || counts.faces || counts.inactive)) return ""
  const lines = []
  if (counts.asShot) lines.push(counts.asShot === 1 ? "1 photo uses As Shot." : counts.asShot + " photos use As Shot.")
  if (counts.matched) lines.push(counts.matched === 1 ? "1 photo uses refined color." : counts.matched + " photos use refined color.")
  if (counts.balanced) lines.push(counts.balanced === 1 ? "1 photo uses balanced light." : counts.balanced + " photos use balanced light.")
  if (counts.faces) lines.push(counts.faces === 1 ? "1 photo uses individual face adjustments." : counts.faces + " photos use individual face adjustments.")
  if (counts.inactive) lines.push(counts.inactive === 1 ? "1 earlier choice was superseded by newer settings." : counts.inactive + " earlier choices were superseded by newer settings.")
  return (counts.balanced || counts.faces ? "\nLight and color · " : "\nWhite balance · ") + lines.join(" ")
}

export function brushSummary(counts?: BrushCounts) {
  if (!counts) return ""
  const lines = []
  if (counts.original)
    lines.push(counts.original === 1 ? "1 face brush uses Studio’s strength." : counts.original + " face brushes use Studio’s strength.")
  if (counts.matched)
    lines.push(counts.matched === 1 ? "1 uses a matched Camera Raw setting." : counts.matched + " use matched Camera Raw settings.")
  if (counts.disabled) lines.push(counts.disabled + " turned off.")
  if (counts.invalid) lines.push(counts.invalid + " invalid and protected.")
  return lines.length ? "\nFace light · " + lines.join(" ") : ""
}

export function readinessQuestion(text: string) {
  const q = text.toLowerCase().trim().replace(/[?!.]+$/, "").replace(/\s+/g, " ")
    .replace(/\b(?:lr|lightroom classic)\b/g, "lightroom")
  const match = q.replace(/^can i send (.+) to lightroom$/, "are $1 ready for lightroom")
    .match(/^(?:is |are |check )?(?:(?:my|the|this) )?(shoot|whole shoot|photos|edits|story|shortlist|five[- ]star photos|5[- ]star photos) ready for lightroom$/)
  const request = q.match(/^(?:am i ready for lightroom|(?:check )?lightroom (?:readiness|preflight)|what (?:should|do) i (?:need to )?(?:double[- ]?)?check before (?:sending (?:these|photos) to |finishing in )?lightroom|which (?:face edits|faces|photos) should i check (?:before|in) lightroom)(?: (?:in|for|on) (?:my |the )?(shoot|whole shoot|story|shortlist|five[- ]star photos|5[- ]star photos))?$/)
  if (!match && !request) return
  // "Can I send" can imply authorization elsewhere. Here it only checks readiness.
  const group = match?.[1] || request?.[1]
  if (group === "story" || group === "shortlist") return group
  return group?.includes("star") ? "stars" : "shoot"
}

// Asking about clipping should never be interpreted as a request to change exposure.
export function meterQuestion(text: string) {
  const q = text
    .toLowerCase()
    .replace(/[?!.,]+$/, "")
    .replace(/\s+/g, " ")
    .trim()
  const graph =
    /^(?:please )?(?:can you |could you )?(?:show (?:me )?|check |explain |read |open )?(?:(?:the|its|this|my|a) )?(?:(?:red|green|blue|rgb|luma|luminance|light|brightness) )?(?:channel(?: histogram)?|histogram|clipping)(?: for (?:this|that)(?: one| photo| frame)?)?$/.test(
      q,
    )
  const edges =
    /^(?:am i (?:clipping|losing detail)(?: (?:in )?(?:the |my )?(?:highlights|shadows|blacks|whites|red channel|green channel|blue channel))?|(?:are|did) (?:i |the |my )?(?:(?:highlights|shadows|whites|blacks|reds|greens|blues) (?:clipping|clipped|crushed|blown(?: out)?)|blow (?:out )?(?:the |my )?highlights(?: out)?)|is (?:anything|this|it|the (?:red|green|blue) channel) (?:clipping|clipped|blown out)|(?:any|check for) clipping)$/.test(
      q,
    )
  if (!graph && !edges) return
  const view =
    views.find((v) => q.split(" ").some((w) => w === v.toLowerCase() || w === v.toLowerCase() + "s")) ??
    (/luma|luminance|brightness/.test(q) ? "Light" : "RGB")
  const end: Analysis["end"] = /\b(?:highlights|whites|blown|blow)\b/.test(q)
    ? "high"
    : /\b(?:shadows|blacks|crushed)\b/.test(q)
      ? "low"
      : undefined
  return { view, end, explain: edges || /explain|clipping/.test(q) }
}

export const percent = (v: number) =>
  (v > 0 && v < 0.01 ? "<0.01" : v < 100 && v > 99.99 ? ">99.99" : String(Number(v.toFixed(2)))) + "%"

export function interpret(data: Analysis, view: Channel) {
  const rgb = view === "RGB"
  const pair = rgb || !data.edges ? [data.dark, data.bright] : data.edges[view]
  const before = data.baseline?.[view]
  const high = data.end ? data.end === "high" : pair[1] > pair[0]
  const i = high ? 1 : 0
  const current = pair[i]
  const name = rgb ? (high ? "white" : "black") : high ? "255" : "0"
  const subject = rgb
    ? "All three colors"
    : view === "Light"
      ? "Brightness"
      : "The " + view.toLowerCase() + " channel"
  const fact =
    subject + (rgb ? " approach " : " approaches ") + name + " in " + percent(current) + " of this preview."
  const previous = before ? " Before the edit, it was " + percent(before[i]) + "." : ""
  if (rgb && data.edges) {
    const e = data.edges
    const peak = (["Red", "Green", "Blue"] as const).reduce((a, b) => (e[a][i] >= e[b][i] ? a : b))
    const single = e[peak][i]
    if (single - current >= 0.1 && single >= 2 * current) {
      return (
        fact +
        previous +
        " " +
        peak +
        " reaches that range in " +
        percent(single) +
        ". Check the " +
        peak.toLowerCase() +
        " channel for color detail."
      )
    }
  }
  if (!current) return "No pixels near " + name + " in this view." + previous
  return (
    fact +
    previous +
    (high
      ? " Check the brightest areas for texture you want to keep."
      : " Check shadow detail where it matters.")
  )
}
