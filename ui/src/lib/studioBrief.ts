// A match changes slider values, not a protected region of pixels. Treat
// protected controls as exclusions even when the source proposes them.
export type Part = "all" | "light" | "color"
const light = ["Exposure2012", "Highlights2012", "Shadows2012", "Contrast2012"]
const color = ["Temperature", "Tint", "Vibrance", "Saturation"]
const detail = ["Texture", "Clarity2012"]
const families = { light, color, detail }
const controls: Record<string, string> = {
  Exposure2012: "exposure",
  Highlights2012: "highlights",
  Shadows2012: "shadows",
  Contrast2012: "contrast",
  Temperature: "temperature",
  Tint: "tint",
  Vibrance: "vibrance",
  Saturation: "saturation",
  Texture: "texture",
  Clarity2012: "clarity",
}
export function protection(held: string[] = [], part: Part = "all") {
  const fields = part === "light" ? [...color, ...detail] : part === "color" ? [...light, ...detail] : []
  return [...new Set([...held, ...fields])]
}
export function heldNames(held: string[]) {
  const keys = new Set(held),
    names: string[] = []
  for (const [name, group] of Object.entries({ ...families, "white balance": ["Temperature", "Tint"] })) {
    if (group.every((k) => keys.has(k))) {
      names.push(name)
      for (const k of group) keys.delete(k)
    }
  }
  for (const key of keys) if (controls[key]) names.push(controls[key])
  return names.join(", ")
}
const normalize = (s: string) =>
  s
    .trim()
    .toLowerCase()
    .replace(/’/g, "'")
    .replace(/colour/g, "color")
    .replace(/as-is/g, "as is")
    .replace(/\s+/g, " ")
    .replace(/[.!?]+$/, "")
function keysFor(raw: string) {
  const item = raw.replace(/^(?:the |my |our |its |current |original |existing |same )+/, "")
  if (/^(?:colors?|tones? and colors?)$/.test(item)) return color
  if (/^(?:light|lighting|tone|tonality)$/.test(item)) return light
  if (/^(?:details?|fine detail)$/.test(item)) return detail
  if (/^(?:wb|white balance)$/.test(item)) return ["Temperature", "Tint"]
  if (/^(?:warmth|color temperature)$/.test(item)) return ["Temperature"]
  if (item === "brightness") return ["Exposure2012"]
  return Object.keys(controls).filter((k) => controls[k] === item)
}
export function keepClause(raw: string): string[] | undefined {
  const s = normalize(raw)
  const match = s.match(
    /^(?:(?:please |always )?(?:don't (?:touch|change|adjust|alter)|do not (?:touch|change|adjust|alter)|never (?:touch|change|adjust|alter)|without (?:touching|changing|adjusting)|leave|keep|lock|preserve|no changes to) )(.+?)(?: alone| untouched| unchanged| as is| as it is| the same| fixed| intact| as shot)?$/,
  )
  if (!match) return
  const groups = match[1].split(/ (?:and|&) /).map(keysFor)
  if (groups.some((g) => !g.length)) return
  return [...new Set(groups.flat())]
}
function family(s: string): Part {
  return /^col/.test(s) ? "color" : "light"
}
// Never discard a trailing scope, destination, exclusion or second action.
export function partReply(raw: string): Part | undefined {
  const q = normalize(raw)
  const match = q.match(
    /^(?:(?:please )?(?:match |use |copy |take |borrow |try |transfer )?)?(?:(?:just|only) (?:the )?(colors?|light(?:ing)?|tones?)|(?:the )?(colors?|light(?:ing)?|tones?) only)$/,
  )
  if (match) return family(match[1] || match[2])
  const simple = q.match(
    /^(?:please )?(?:match|use|copy|take|borrow|transfer) (?:the )?(colors?|light(?:ing)?|tones?)$/,
  )
  if (simple) return family(simple[1])
  if (/^(?:use |try |match )?(?:the )?(?:whole look|full look|both light and color|light and color)$/.test(q))
    return "all"
}
export type MatchRequest = { index?: number; part: Part; extra: string[]; reference: boolean }
export function selectiveRequest(raw: string): MatchRequest | undefined {
  const q = normalize(raw).replace(/^(?:can you |could you |please )/, "")
  const from = q.match(
    /^(?:match|use|take|copy|borrow|transfer) (?:(?:just|only) )?(?:the )?(colors?|light(?:ing)?|tones?)(?: only)? (?:from|of|in) (.+)$/,
  )
  const suffix = q.match(
    /^(?:match|preview|use|try|apply|edit with) (.+?)(?:,? (?:but |and )?|, )((?:(?:just|only|keep|leave|preserve|lock|don't|do not|without) ).+|(?:the )?(?:light(?:ing)?|colors?|tones?) only)$/,
  )
  if (!from && !suffix) return
  const source = (from?.[2] || suffix![1]).replace(/^(?:the |my |this )/, "")
  const example = source.match(/^(?:example|reference)(?: photo)?(?: #?([1-9]\d?))?$/)
  if (!example && !/^(?:(?:project|chat|assistant) )?(?:look|style)$/.test(source)) return
  const part = from ? family(from[1]) : partReply(suffix![2])
  const extra = suffix ? keepClause(suffix[2]) : undefined
  if (!part && !extra) return
  return {
    index: example ? Number(example[1] || 1) - 1 : -1,
    part: part || "all",
    extra: extra || [],
    reference: !!example && !example[1] && source.startsWith("reference"),
  }
}
export function ambiguousMatch(raw: string) {
  const q = normalize(raw)
  if (
    /\b(?:edit|make|apply|match|preview|use|try|copy|borrow|transfer|take)\b/.test(q) &&
    /\b(?:example(?: photo)? #?\d+|my (?:project |assistant |chat )?(?:look|style))\b/.test(q) &&
    /\b(?:on|across|to|except|then|excluding|without|like|for|skip|unless|and|but|before|after|also|plus|with)\b/.test(
      q,
    )
  )
    return true
  return (
    /\b(?:preview|match|use|apply|copy|borrow|try|transfer|take|edit)\b/.test(q) &&
    /\b(?:look|style|example|profile|reference)\b/.test(q) &&
    /\b(?:keep|leave|only|except|protect|skip|don't|never|just|without|preserve|do not|no changes)\b/.test(q)
  )
}

export function canMatch(base: string[], part: Part) {
  const avoid = new Set(protection(base, part))
  return Object.keys(controls).some((k) => !avoid.has(k))
}
export type MatchSet = { scope: "shoot" | "shortlist" | "stars" | "story" | "group"; section?: string }
function destination(s: string): MatchSet | undefined {
  if (
    /^(?:(?:the |this |my )?(?:entire |whole )?shoot|all (?:the )?(?:photos|images)|every (?:photo|image))$/.test(
      s,
    )
  )
    return { scope: "shoot" }
  const label = s.replace(/^(?:all )?(?:(?:of )?(?:the|my|this) )?/, "")
  if (label === "story" || label === "story photos") return { scope: "story" }
  if (/^flagged (?:photos|images)$/.test(label)) return { scope: "shortlist" }
  if (/^(?:five|5)[ -]star (?:photos|images)$/.test(label)) return { scope: "stars" }
  const section = label.match(
    /^(reception|ceremony|dancing|portraits?|details?|flowers?|groups?|cake|outdoors?|indoors?)(?: photos| images| shots| pictures)?$/,
  )
  if (section) return { scope: "group", section: section[1] }
}
// Only a complete source and a single known destination can reach set review.
export function scopedMatch(raw: string): (MatchRequest & { set: MatchSet }) | undefined {
  const q = normalize(raw).replace(/^(?:can you |could you |please )/, "")
  const inverse = q.match(/^(?:edit|make) (.+?) (?:look )?like (.+)$/)
  const forward = q.match(/^(.+?) (?:on|to|for|across) (.+)$/)
  if (!inverse && !forward) return
  let source = inverse ? "use " + inverse[2] : forward![1]
  const dest = inverse ? inverse[1] : forward![2]
  const [label, ...tail] = dest.split(/, */)
  if (tail.length > 1 || (tail.length && !partReply(tail[0]) && !keepClause(tail[0]))) return
  if (tail.length) source += ", " + tail[0]
  const set = destination(label)
  if (!set) return
  const choice = selectiveRequest(source)
  if (choice) return { ...choice, set }
  const full = source.match(
    /^(?:match|preview|use|try|apply|edit with) (?:(?:my|the|this) )?(?:(?:project|assistant|chat) )?(?:(look|style)|(example|reference)(?: photo)?(?: #?([1-9]\d?))?)$/,
  )
  if (!full) return
  return {
    index: full[1] ? -1 : Number(full[3] || 1) - 1,
    part: "all",
    reference: full[2] === "reference" && !full[3],
    extra: [],
    set,
  }
}
