// Recognize an explicit delivery count early so it cannot be mistaken for a
// story length, an edit amount, or an instruction to rerun the entire cull.
export function shortlistQuestion(text: string) {
  const q = text
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you|hey|now) )+/, "")
  if (
    /^(?:how many (?:photos|images|shots) should i (?:keep|deliver|flag)|(?:suggest|recommend) (?:a |the )?(?:shortlist size|cull target|number of photos to keep)|what(?:'s| is) (?:a |the )?(?:recommended|suggested) (?:shortlist size|cull target))\b/.test(
      q,
    )
  )
    return true
  if (/^give me (?:exactly )?[\d,]+(?: ?%| percent)?[.!?]?$/.test(q)) return true
  if (/^(?:(?:cull|shortlist|narrow|whittle|curate|choose|select|pick|flag|cut|trim|reduce|keep|give me|top|best|make|create|build|show me|find|preview) )[^.!?]*\d.*\b(?:and (?:keep|include|protect|save)|including|keeping|but keep|include) /.test(q))
    return true
  if (/^(?:cull|shortlist|choose|select|pick|keep|give me|preview|curate) .*\d.* (?:that tell (?:the |our |their )?story|(?:using|with) (?:story mode|wedding moments)|with storytelling)[.!?]?$/.test(q)) return true
  if (!/\d/.test(q) || /\b(?:story|stories|narrative|album|highlight reel)\b/.test(q)) return false
  if (/^(?:shortlist|cull|narrow|whittle|curate)\b/.test(q)) return true
  if (/^(?:choose|select|pick|flag) (?:the |my )?(?:top |best |exactly |up to |\d)/.test(q)) return true
  if (/^(?:cut|trim|reduce) .*(?:down )?to \d/.test(q)) return true
  if (/^(?:top|best) \d+/.test(q)) return true
  return (
    /^(?:(?:give|show) me|find|keep|preview|build|create|make) (?:the |my |a )?(?:best |top |shortlist|up to |exactly |\d+-photo shortlist|\d+(?:,\d{3})*(?: ?%| percent)? (?:photos?|images?|shots?|frames?|pictures?|across|from the whole day|with variety|spread|best|top)\b)/.test(
      q,
    ) && !/^(?:show me|find) (?:the |my )?\d+ (?:photos|images|frames|shots|pictures)[.!?]?$/.test(q)
  )
}

export function shortlistUndo(text: string, receipt: boolean) {
  return (
    /^(?:please )?(?:undo|restore|reverse) (?:(?:that|the|my) )?(?:last )?shortlist[.!?]?$/i.test(text) ||
    (receipt && /^(undo|undo that|go back one step)[.!?]?$/i.test(text))
  )
}

// A request for other *captures* must not invoke expression repair, story
// replacement or a new selection. Only explicit scope can open an existing flag.
export function alternativesQuestion(
  text: string,
): "flags" | "photo" | "clarify" | "eyes" | "long" | "groups" | undefined {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you|hey) )+/, "")
    .replace(/[.!?]+$/, "")
  if (/\b(?:story|stories|album|edit|edits|version|versions|swap faces?|repair)\b/.test(q)) return
  // "Both" never guesses a second photo. Open the named burst for comparison.
  if (
    /^(?:(?:let me|can i|i want to|help me) )?(?:keep|choose|save|flag) (?:both|more than one|several|multiple)(?: (?:photos?|frames?|expressions?|shots?))? (?:from|in|of) (?:this|the current) (?:burst|moment|sequence)$/.test(
      q,
    )
  )
    return "photo"
  if (
    /^(?:show me|find|review|compare) (?:the |my )?bursts where i (?:can|could|might want to) keep (?:both|more than one|several|multiple)(?: (?:photos?|frames?|expressions?|shots?))?$/.test(
      q,
    )
  )
    return "flags"
  if (
    /^(?:keep|choose|flag) (?:both|several|multiple|more than one) (?:photos?|frames?|expressions?|shots?) (?:from|in|of) .*\bbursts?\b/.test(
      q,
    )
  )
    return "clarify"
  if (
    /^(?:compare|show me|review|find) (?:the |my )?(?:long bursts|longer bursts)(?: in my shortlist)?$/.test(
      q,
    )
  )
    return "long"
  if (
    /^(?:compare|show me|review|find) (?:the |my )?(?:blink alternatives|possible blinks with alternatives|eye changes|open[ -]eye alternatives)(?: in my shortlist)?$/.test(
      q,
    )
  )
    return "eyes"
  if (
    /^(?:compare|review|check|show me|find) (?:the |my )?group (?:shots|photos|portraits|bursts)(?: in my shortlist)?(?: for (?:blinks|closed eyes))?$/.test(
      q,
    )
  )
    return "groups"
  if (/^(?:compare|review|check|show me|find) (?:the |my )?group (?:shots|photos|portraits|bursts)\b/.test(q))
    return "clarify"
  const topic =
    "(?:long(?:er)? bursts|blink alternatives|possible blinks with alternatives|eye changes|open[ -]eye alternatives|burst alternatives|alternatives|alternate frames|better (?:frames|expressions|shots)|other captures|near misses|close calls)"
  const command = "(?:(?:compare|show me|review|find|check|look for) (?:the |my )?)"
  if (
    new RegExp(
      "^" +
        command +
        topic +
        " (?:for|to|from|of|in) (?:this (?:photo|flag|frame|shot|one)|the current (?:photo|frame))$",
    ).test(q) ||
    /^(?:is there|do (?:we|i) have) a better (?:frame|shot|expression) (?:for this(?: photo| frame| one)?|in this burst)$/.test(
      q,
    )
  )
    return "photo"
  if (
    new RegExp(
      "^" + command + topic + " (?:in|for|to|from|across) (?:my |the )?(?:shortlist|flagged photos|flags)$",
    ).test(q) ||
    new RegExp(
      "^(?:review|check|scan) (?:my |the )?(?:flags|flagged photos|shortlist) for " + topic + "$",
    ).test(q) ||
    /^(?:compare|review|show me) (?:my |the )?(?:burst alternatives|close calls|near misses)$/.test(q)
  )
    return "flags"
  if (
    new RegExp("^" + command + topic + "\\b").test(q) ||
    /^(?:did i miss|is there) a better (?:shot|frame|expression)$/.test(q)
  )
    return "clarify"
}

// Whole-shoot, read-only diagnostic. Never treat a shift request as consent to apply a correction.
export function timeCheckQuestion(text: string) {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, " ")
    .replace(/^(?:(?:please|can you|could you|hey) )+/, "")
    .replace(/[.!?]+$/, "")
  return (
    /^(?:check|inspect|review|look for|show me|find) (?:for )?(?:my |the )?(?:split bursts|time jumps|capture times|camera times|camera clocks|clock jumps|clock issues|timestamp jumps)(?: (?:in|for|across) (?:this|the whole) shoot)?$/.test(
      q,
    ) || /^are (?:my |the )?(?:camera clocks|capture times|camera times) (?:off|out of sync|wrong)$/.test(q)
  )
}

export function cullStatusQuestion(text: string) {
  const q = text
    .trim()
    .toLowerCase()
    .replace(/[.!?]+$/, "")
    .replace(/\s+/g, " ")
  return /^(?:(?:show me|check|show) )?(?:(?:the|my) )?(?:cull(?:ing)? (?:status|results|model)|how did (?:the|my) cull go|is (?:the |my )?cull(?:ing)? (?:done|finished|running)|how many photos (?:were|are) (?:scored|flagged)|(?:which|what) model (?:did (?:you|studio) use (?:to cull|for (?:the )?culling)|(?:was|is) used (?:to cull|for culling)))(?: (?:in |on |for )?this shoot)?$/.test(
    q,
  )
}

export type CullStatus = {
  total: number
  scored: number
  flagged: number
  locked: number
  eyesUncertain: number
  busy: boolean
  lastCullRequest: string
  lastCompletedCull: { ranker: string; dinov2Frames: number | null }
}

export function cullReport(r: CullStatus) {
  const n = (count: number) => count.toLocaleString()
  const model = r.lastCompletedCull
  const progress =
    r.lastCullRequest === "error"
      ? "The latest cull failed."
      : r.lastCullRequest === "cancelled"
        ? "The latest cull was cancelled."
        : ["running", "queued"].includes(r.lastCullRequest)
          ? "Culling is in progress."
          : r.busy
            ? "A shoot task is still running."
            : ""
  const evidence =
    model.ranker === "unrecorded"
      ? r.scored
        ? "No model record for the last cull."
        : ""
      : "Last completed cull · " +
        (model.ranker === "unavailable" ? "Ranker unavailable" : model.ranker) +
        (model.dinov2Frames == null ? "" : " · " + n(model.dinov2Frames) + " with DINOv2")
  return [
    progress,
    "Whole shoot · " +
      n(r.scored) +
      " of " +
      n(r.total) +
      " scored · " +
      n(r.flagged) +
      " flagged · " +
      n(r.locked) +
      " locked",
    evidence,
    r.eyesUncertain ? "Eye checks were inconclusive on " + n(r.eyesUncertain) + "." : "",
    !r.busy && r.total && !r.scored ? "Ask “Cull this shoot” to review the scope first." : "",
  ]
    .filter(Boolean)
    .join("\n")
}
