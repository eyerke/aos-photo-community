export type NeutralPoint = { x: number; y: number }

// A question opens one proof, never a file write or an automatic Photoshop run.
export function xmpProofQuestion(text: string) {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[?!.,]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|studio|can you|could you|hey)[, ]+)+/, "")
    .replace(/\b(?:lr|lightroom classic|acr|camera raw|adobe camera raw)\b/g, "lightroom")
    .replace(/\b(?:this|my|the) (?:edit|image|frame|photo|picture)\b/g, "this")
  return [
    /^(?:show me )?(?:how (?:will |would |does )?(?:this|it) (?:will |would )?look|what (?:will |would |does )?(?:this|it) (?:will |would )?look like) in lightroom$/,
    /^(?:show(?: me)?|preview|proof|compare|check) (?:this|it) (?:in|against|with) lightroom$/,
    /^(?:show(?: me)?|preview|proof|compare|check) (?:my |the |this |planned )?(?:xmp|lightroom (?:preview|render|result|handoff|xmp))(?: (?:against|with) studio)?$/,
    /^(?:will|would|does) (?:this|it|the face|this face) look darker in lightroom$/,
  ].some((pattern) => pattern.test(q))
}

// Scope is deliberately one attached photo. Never route a delivery request
// or a set of files into a single-photo white balance comparison.
export function lightroomColorQuestion(text: string) {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[?!.,]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|studio|could you|can you|hey)[, ]+)+/, "")
    .replace(/\b(?:lr|lightroom classic|acr|camera raw|adobe)\b/g, "lightroom")
    .replace(/\bcolou?rs?\b/g, "color")
    .replace(/\bas[- ]shot\b/g, "as shot")
    .replace(/ (?:on|for) this (?:photo|frame)$/, "")
  return [
    /^(?:match|check|compare|fix|preview|balance) (?:the |my )?(?:faces?|face light|face brightness|light on (?:the )?faces)(?: (?:in|for))? lightroom$/,
    /^(?:why (?:are|is|do|does) )?(?:the |my |these |their |his |her )?faces?(?: are| is| looks?)? (?:so |too )?(?:dark|bright|darker|brighter|different|uneven) in lightroom$/,
    /^(?:match|compare|check|fix|review|preview|balance) (?:my |the )?(?:lightroom|xmp) (?:brightness|light|exposure|tones?|light and color|color and light)$/,
    /^(?:match|compare|check|fix|balance) (?:the |my )?(?:brightness|light|exposure|tones?|light and color) (?:in|for) lightroom$/,
    /^(?:why (?:is|does) )?(?:this|it|this photo|my photo|the photo)(?: looks?| is)? (?:so |too )?(?:dark|bright|flat|washed out|darker|brighter) in lightroom$/,
    /^(?:make|help me make) (?:this |the |my )?(?:photo |edit )?(?:look the same|match studio|look like studio) in lightroom$/,
    /^(?:make|help me make) (?:the |my )?lightroom (?:color |edit )?match (?:this |the |my )?studio(?: edit| preview)?$/,
    /^(?:why (?:is|are|do|does) )?(?:my |the |these |this )?(?:color|white balance|wb)(?: looks?| appears?| is| are)? (?:so |too )?(?:off|different|wrong|orange|warm|cold|cool|yellow|pink|green|blue|magenta) in lightroom$/,
    /^(?:check|compare|preview|show me) (?:the |my )?(?:as shot|camera|studio|lightroom|xmp)(?: (?:wb|white balance|color))? (?:vs\.?|against|with|to) (?:the |my )?(?:as shot|camera|studio|lightroom|xmp)(?: (?:wb|white balance|color))?$/,
    /^(?:check|compare|preview|show|review|match|refine|fine[- ]tune|reset|fix) (?:my |the )?(?:lightroom|xmp) (?:color|white balance|wb|cast)$/,
    /^(?:check|compare|preview|match|refine|fine[- ]tune|fix|show me) (?:my |the )?(?:color|white balance|wb|camera color|as shot) (?:in|for|with) lightroom$/,
    /^(?:why (?:is|does) )?(?:this|this photo|it|everything)(?: is| looks?|’s|'s)? (?:so |too )?(?:orange|warm|yellow|blue|cool|green|pink|different) in lightroom$/,
    /^(?:will|do) (?:my |the |these )?color (?:match|look the same) in lightroom$/,
    /^(?:try|use|compare|preview|show me) (?:the )?(?:camera(?:'s|’s)? (?:wb|white balance)|as shot (?:white balance|wb|color))$/,
  ].some((pattern) => pattern.test(q))
}

export function balanceQuestion(text: string, previewing = false) {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[?!.,]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|studio|could you|can you|hey)[, ]+)+/, "")
  if (/^(?:(?:i want|make|give|set|use|correct|fix|adjust) )?(?:(?:this|the|my) (?:photo|image|shot|picture) (?:be |have |to have |look )?)?(?:a |the )?(?:more )?(?:natural|neutral|accurate|true to life) (?:white balance|wb|colou?rs?)(?: (?:on|in|for) this (?:photo|image|picture|shot|frame))?$/.test(q)) return true
  // Feedback on a pending look belongs to the proposal and its scope picker.
  // The eyedropper can sample only the current saved edit.
  if (previewing && /\btoo\b/.test(q) && !q.startsWith("why ")) return false
  return /^(?:(?:(?:fix|set|correct|check|adjust|sample|help me (?:fix|set)) (?:the |my )?)?(?:white balance|wb|color cast|colour cast|mixed lighting)|(?:remove|reduce|get rid of) (?:the |this |a )?(?:(?:blue|yellow|orange|green|pink|purple|magenta|warm|cool) )?(?:colou?r )?cast|(?:why (?:is|does) )?(?:this|it|everything|this photo|the photo|this picture)(?:'s|’s| is| looks| look)? (?:so |too |really )?(?:yellow|orange|blue|warm|cool|green|pink|purple|magenta)|(?:use|show me|open) (?:the |a )?(?:white balance |wb )?(?:eyedropper|gray card|grey card|neutral picker)|(?:make|turn) (?:the )?whites? white(?: again)?)(?: (?:on|in|for) this (?:photo|shot|frame))?$/.test(
    q,
  )
}

export function moveNeutral(p: NeutralPoint, key: string, large = false): NeutralPoint {
  const delta = large ? 0.05 : 0.01
  const clamp = (v: number) => Math.max(0, Math.min(1, Math.round(v * 10000) / 10000))
  return {
    x: clamp(p.x + (key === "ArrowRight" ? delta : key === "ArrowLeft" ? -delta : 0)),
    y: clamp(p.y + (key === "ArrowDown" ? delta : key === "ArrowUp" ? -delta : 0)),
  }
}

export function castLabel(rgb: number[]) {
  const [r, g, b] = rgb,
    span = Math.max(...rgb) - Math.min(...rgb)
  if (span <= (r + g + b) * 0.015) return "Near neutral"
  if (g - Math.max(r, b) > span * 0.25) return "Green"
  if (Math.min(r, b) - g > span * 0.25) return "Magenta"
  return r > b ? "Warm" : "Cool"
}

export function adjustedLabel(before: number[], after: number[]) {
  const label = castLabel(after)
  return label !== "Near neutral" && label === castLabel(before) ? "Less " + label.toLowerCase() : label
}

export type ColorScope = "shoot" | "shortlist" | "story" | "stars"
export function colorSampleQuestion(text: string): ColorScope | undefined {
  const q = text
    .toLowerCase()
    .trim()
    .replace(/[?!.,]+$/, "")
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|studio|could you|can you|hey)[, ]+)+/, "")
    .replace(/\b(?:lr|lightroom classic|acr|camera raw|adobe)\b/g, "lightroom")
    .replace(/\bcolou?rs?\b/g, "color")
    .replace(/\b(?:white balance|wb)\b/g, "color")
    .replace(/\b(?:color and (?:light|brightness)|(?:light|brightness) and color|lighting|light|brightness|exposure)\b/g, "color")
    .replace(/\blook (?:too )?(?:dark|bright|darker|brighter|washed out) in lightroom$/, "look different in lightroom")
  const match =
    q.match(
      /^(?:show me )?which (?:photos|images|edits) (?:in|from) (?:the |this |my )?(shoot|gallery|wedding|shortlist|story|(?:five|5)[ -]star photos) (?:will|might|could) look different in lightroom$/,
    ) ??
    q.match(
      /^(?:compare|check|sample|preview|test|review) (?:the )?(?:lightroom|xmp) color (?:across|for|on|in) (?:my |the |this )?(?:whole |entire )?(shoot|gallery|wedding|shortlist|story|(?:five|5)[ -]star photos)$/,
    ) ??
    q.match(
      /^(?:check|compare|preview|test|review) (?:my |the |this )?(?:whole |entire )?(shoot|gallery|wedding|shortlist|story|(?:five|5)[ -]star photos) for (?:lightroom|xmp) color(?: shifts| changes| differences)?$/,
    ) ??
    q.match(
      /^(?:will|do|which of) (?:my |the |these )?(photos|images|edits) (?:look different|change color|match) in lightroom$/,
    )
  if (match)
    return match[1] === "shortlist" || match[1] === "story"
      ? match[1]
      : match[1].includes("star")
        ? "stars"
        : "shoot"
  if (
    /^(?:lightroom color (?:sample|check)|(?:show me |find )?which (?:photos|images|edits) (?:will|might|could) (?:look different|change color) in lightroom)$/.test(
      q,
    )
  )
    return "shoot"
}
